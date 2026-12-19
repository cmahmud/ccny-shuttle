"""Private, read-only replay of archived decisions. Prints only aggregate scores."""

import itertools
import sqlite3
from argparse import ArgumentParser
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from math import ceil
from random import Random
from statistics import fmean, median

from .eta_compare import HORIZONS, WINDOW_SECONDS, _match
from .eta_direction_context import directions_before_passages
from .eta_dwell import Visit, conditional_quantiles
from .eta_live_trial import (
    LOCAL,
    LONG,
    NY,
    calibrate,
    fit_profiles,
    predicted_lead_band,
)
from .eta_research import STOP_COORDS, Fix, distance_m, gps_passes, observed_segments
from .eta_shadow import METHOD_MEDIAN, METHOD_SPEED, Prediction

parse = datetime.fromisoformat
SPLIT = parse("2026-12-14T05:00:00+00:00")
END = parse("2026-12-18T23:59:00+00:00")
REPORT = parse("2026-12-11T02:30:00+00:00")
WINDOW = timedelta(minutes=45)
DAY = timedelta(days=1)


@dataclass(frozen=True)
class Range:
    eta: datetime
    low: datetime | None
    high: datetime | None

    def shift(self, seconds):
        delta = timedelta(seconds=seconds)
        return Range(self.eta + delta, self.low + delta, self.high + delta)

    def widen(self, at, seconds):
        delta = timedelta(seconds=seconds)
        return Range(self.eta, max(at, self.low - delta), self.high + delta)


@dataclass(frozen=True)
class Decision:
    model: str
    bus: str
    direction: str
    stop: str
    fix: datetime
    at: datetime
    recorded: datetime
    own: Range
    student: Range | None


@dataclass(frozen=True)
class Score:
    event: tuple
    band: str
    ready: datetime
    own: Range
    student: Range

    def error(self, field):
        return (getattr(self, field).eta - self.event[2]).total_seconds() / 60


class Tracks:
    def __init__(self, rows):
        self.times = defaultdict(list)
        self.receipts = defaultdict(list)
        self.fixes = []
        self.context = []
        for bus, observed, lat, lon, received, direction, status in rows:
            t = parse(observed)
            self.fixes.append(Fix(bus, t, lat, lon))
            self.context.append((bus, t, direction, status))
            self.times[bus].append(t)
            # Prefix maximum also guards against out-of-order delivery.
            prior = self.receipts[bus]
            prior.append(max(parse(received), t, prior[-1] if prior else t))
        self.events = gps_passes(self.fixes)
        self.directions = directions_before_passages(self.events, self.context)
        self.passes = defaultdict(list)
        for e in self.events:
            self.passes[e.vehicle_id, e.stop_id].append(e.timestamp)

    def available(self, bus, t):
        return self.receipts[bus][bisect_right(self.times[bus], t) - 1]

    def match(self, d, end):
        if not d.student or d.at + WINDOW > end:
            return None
        passes = self.passes[d.bus, d.stop]
        i = bisect_right(passes, d.at)
        if i == len(passes):
            return None
        actual = passes[i]
        event = (d.bus, d.stop, actual)
        if (
            actual <= d.recorded
            or actual > d.at + WINDOW
            or self.directions.get(event) != d.direction
        ):
            return None
        times = self.times[d.bus]
        part = [
            d.at,
            *times[bisect_right(times, d.at) : bisect_right(times, actual)],
            actual,
        ]
        gap = any((b - a).total_seconds() > 120 for a, b in itertools.pairwise(part))
        band = predicted_lead_band(d.at, d.own.eta)
        if not band:
            return None
        ready = max(d.at + WINDOW, self.available(d.bus, actual), d.recorded)
        return gap, Score(event, band, ready, d.own, d.student)


def reference(rows, at):
    for issued, ingested, eta, lo, hi in rows:
        if (
            issued <= ingested <= at <= issued + timedelta(seconds=45)
            and at < eta <= at + WINDOW
        ):
            return Range(eta, lo, hi)


def lookup(db, bus, stop, direction, at):
    rows = db.execute(
        """SELECT forecast_generated_at,ingested_at,arrival_at,earliest_at,latest_at
    FROM forecast_comparisons WHERE source='student_public' AND vehicle_id=? AND stop_id=? AND direction=?
    AND forecast_generated_at BETWEEN ? AND ? AND ingested_at<=?
    ORDER BY forecast_generated_at DESC LIMIT 12""",
        (
            bus,
            stop,
            direction,
            (at - timedelta(seconds=45)).isoformat(),
            at.isoformat(),
            at.isoformat(),
        ),
    )
    return reference(([parse(v) if v else None for v in row] for row in rows), at)


def archive(shadow, end):
    rows = shadow.execute(
        """SELECT model,vehicle_id,direction,stop_id,observed_at,issued_at,recorded_at,
    arrival_at,earliest_at,latest_at,reference_arrival_at,reference_earliest_at,reference_latest_at,
    reference_issued_at,reference_ingested_at FROM live_eta_trial WHERE issued_at<? ORDER BY issued_at,id""",
        (end.isoformat(),),
    )
    for model, bus, direction, stop, *values in rows:
        fix, at, stored, eta, lo, hi, ref, rl, rh, issued, received = [
            parse(v) if v else None for v in values
        ]
        student = reference([(issued, received, ref, rl, rh)], at) if ref else None
        yield Decision(
            model, bus, direction, stop, fix, at, stored, Range(eta, lo, hi), student
        )


def speeds(shadow, start, end, method=METHOD_SPEED):
    rows = shadow.execute(
        """SELECT source,vehicle_id,direction,stop_id,source_observed_at,generated_at,
    model,predicted_arrival_at,earliest_at,latest_at,training_samples,training_days,remaining_route_m,
    offroute_m,gps_age_s,recent_speed_mps FROM shadow_forecasts WHERE source='student_public'
    AND model=? AND generated_at>=? AND generated_at<? ORDER BY generated_at,id""",
        (method, start.isoformat(), end.isoformat()),
    )
    for row in rows:
        yield Prediction(
            *(parse(x) if i in (4, 5, 7, 8, 9) else x for i, x in enumerate(row))
        )


def last_profile(db, shadow, tracks):
    # Rebuild one scheduled report from the then-received prefix only.
    start = REPORT - 8 * DAY
    fixes = [
        f
        for f in tracks.fixes
        if f.timestamp < REPORT and tracks.available(f.vehicle_id, f.timestamp) < REPORT
    ]
    events = gps_passes(fixes)
    directions = directions_before_passages(
        events,
        [
            r
            for r in tracks.context
            if r[1] < REPORT and tracks.available(*r[:2]) < REPORT
        ],
    )
    own = [
        {
            "vehicle": p.vehicle_id,
            "stop": p.stop_id,
            "direction": p.direction,
            "at": p.generated_at,
            "observedAt": p.source_observed_at,
            "eta": p.predicted_arrival_at,
            "method": METHOD_SPEED,
            "earliest": p.earliest_at,
            "latest": p.latest_at,
        }
        for p in speeds(shadow, start, REPORT)
    ]
    rows = db.execute(
        """SELECT vehicle_id,stop_id,direction,forecast_generated_at,arrival_at,source_enabled
        FROM forecast_comparisons WHERE source='student_public' AND forecast_generated_at>=?
        AND forecast_generated_at<? AND ingested_at<? ORDER BY forecast_generated_at""",
        (start.isoformat(), REPORT.isoformat(), REPORT.isoformat()),
    )
    student = [
        {
            "vehicle": b,
            "stop": s,
            "direction": d,
            "at": parse(t),
            "eta": parse(a),
            "enabled": en,
            "earliest": None,
            "latest": None,
        }
        for b, s, d, t, a, en in rows
    ]
    matched, _ = _match(events, own, student, HORIZONS, WINDOW_SECONDS, directions)
    return fit_profiles(matched, REPORT)


def recover(db, shadow, tracks):
    profile = last_profile(db, shadow, tracks)
    for p in speeds(shadow, REPORT + timedelta(hours=12), END):
        result = calibrate(p, profile)
        if result:
            yield Decision(
                LOCAL,
                p.vehicle_id,
                p.direction,
                p.stop_id,
                p.source_observed_at,
                p.generated_at,
                p.generated_at,
                Range(
                    result.predicted_arrival_at, result.earliest_at, result.latest_at
                ),
                lookup(db, p.vehicle_id, p.stop_id, p.direction, p.generated_at),
            )


def segment_history(tracks):
    """Separate zone residence from post-exit road time without relying on untimed status receipts."""
    history = defaultdict(list)
    fixes = defaultdict(list)
    for f in tracks.fixes:
        fixes[f.vehicle_id].append(f)
    for leg in observed_segments(tracks.events):
        bus = leg.vehicle_id
        end = leg.timestamp + timedelta(seconds=leg.seconds)
        if end >= SPLIT:
            continue
        available = tracks.available(bus, end)
        visit = None
        if leg.origin == "marshak":
            prev = leg.timestamp
            i = bisect_right(tracks.times[bus], prev)
            for f in fixes[bus][i : bisect_right(tracks.times[bus], end)]:
                if (f.timestamp - prev).total_seconds() > 45:
                    break
                prev = f.timestamp
                if distance_m((f.lat, f.lon), STOP_COORDS["marshak"]) >= 65:
                    visit = Visit(
                        bus, "marshak", leg.timestamp, prev, True, (), "exit", available
                    )
                    break
            if not visit:
                visit = Visit(
                    bus, "marshak", leg.timestamp, prev, False, (), "gap", available
                )
        history[leg.origin, leg.destination, leg.direction].append(
            (available, leg, visit)
        )
    return history


def supported(rows):
    return (
        len(rows) >= 12
        and len({r[1].timestamp.astimezone(NY).date() for r in rows}) >= 3
    )


def segment_variant(d, base, history, cutoff):
    local = base.eta.astimezone(NY)
    rows = [r for r in history if r[0] < cutoff and cutoff - 28 * DAY <= r[1].timestamp]
    if not supported(rows):
        return d.own, False, False
    nearby = [
        r
        for r in rows
        if min(
            (r[1].timestamp.astimezone(NY).hour - local.hour) % 24,
            (local.hour - r[1].timestamp.astimezone(NY).hour) % 24,
        )
        <= 2
    ]
    weekday = [
        r for r in nearby if r[1].timestamp.astimezone(NY).weekday() == local.weekday()
    ]
    used_day = supported(weekday)
    chosen = weekday if used_day else nearby if supported(nearby) else rows
    seconds = median(r[1].seconds for r in chosen)
    # Fall back to a broader corridor before giving up on separating dwell.
    if rows[0][2]:
        for pool in (chosen, nearby, rows):
            if supported(
                [r for r in pool if r[2].completed and r[2].duration < r[1].seconds]
            ):
                chosen = pool
                used_day = pool is weekday
                break
    visits = [v for _, _, v in chosen if v]
    road = [
        r for r in chosen if r[2] and r[2].completed and r[2].duration < r[1].seconds
    ]
    dwell = conditional_quantiles(visits, 0) if supported(road) else None
    if dwell:
        seconds = (
            median(leg.seconds - v.duration for _, leg, v in road)
            + dwell["medianSeconds"]
        )
    eta = base.eta + timedelta(seconds=seconds)
    if not d.at < eta <= d.at + WINDOW:
        return d.own, False, False
    shifted = d.own.shift((eta - d.own.eta).total_seconds())
    return replace(shifted, low=max(d.at, shifted.low)), used_day, bool(dwell)


def radius(history, cutoff, band):
    errors = [s for s in history if s.ready < cutoff]
    local = [s for s in errors if s.band == band]
    values = sorted(
        abs(s.error("own")) for s in (local if len(local) >= 30 else errors)
    )
    return values[ceil(0.8 * len(values)) - 1] if len(values) >= 30 else None


def tuned(d, half):
    if half is None:
        return d.own
    width = timedelta(minutes=half)
    return Range(d.own.eta, max(d.at, d.own.eta - width), d.own.eta + width)


def stale(d, at):
    """Historical extrapolation only. Expire after five minutes without confirmation."""
    age = (at - d.fix).total_seconds()
    if not 120 < age <= 300 or d.own.eta <= at:
        return None
    return replace(d, at=at, recorded=at, own=d.own.widen(at, age), student=None)


def replay(db, shadow, end):
    rows = db.execute(
        """SELECT o.vehicle_id,o.observed_at,o.latitude,o.longitude,o.received_at,c.direction,c.reported_status
    FROM observations o LEFT JOIN vehicle_context_history c USING(source,vehicle_id,observed_at)
    WHERE o.source='student_public' AND o.observed_at<? AND o.received_at<? ORDER BY o.vehicle_id,o.observed_at""",
        (end.isoformat(), end.isoformat()),
    )
    tracks = Tracks(rows)
    history = segment_history(tracks)
    decisions = list(archive(shadow, end))
    original = {(d.bus, d.fix, d.direction) for d in decisions if d.model == LOCAL}
    if end > SPLIT:
        decisions.extend(
            d
            for d in recover(db, shadow, tracks)
            if (d.bus, d.fix, d.direction) not in original
        )
    scores = defaultdict(dict)
    bases = {
        (p.vehicle_id, p.source_observed_at, p.direction): p
        for method in (METHOD_MEDIAN, METHOD_SPEED)
        for p in speeds(shadow, parse("2026-11-30T05:00:00+00:00"), end, method)
    }
    local = {}
    widths = {}
    for d in sorted(decisions, key=lambda x: x.at):
        key = (d.bus, d.fix, d.direction)
        if d.model == LOCAL and key in original:
            local[key] = d
        phase = "test" if d.at >= SPLIT else "walk"
        # Issue a separate non-live estimate only after a known blackout.
        if d.model == LONG:
            at = d.fix + timedelta(seconds=121)
            t = tracks.times[d.bus]
            j = bisect_right(t, d.fix)
            if d.recorded <= at < end and (
                j == len(t) or tracks.receipts[d.bus][j] > at
            ):
                old = stale(d, at)
                if old:
                    scores[phase, "stale attempts"].setdefault((d.bus, at), None)
                    old = replace(
                        old, student=lookup(db, d.bus, d.stop, d.direction, at)
                    )
                    if old.student:
                        scores[phase, "stale references"].setdefault((d.bus, at), None)
                    pair = tracks.match(old, end)
                    if pair:
                        gap, s = pair
                        scores[phase, "stale-gap" if gap else "stale-clear"].setdefault(
                            (s.event, s.band), s
                        )
        pair = tracks.match(d, end)
        if not pair:
            continue
        gap, s = pair
        entry = s.event, s.band
        name = "near" if d.model == LOCAL else "far"
        if d.model == LONG:
            scores[phase, "all tracks"].setdefault(entry, s)
            scores[phase, "all tracks wide"].setdefault(
                entry, replace(s, own=d.own.widen(d.at, 180))
            )
        if gap:
            name += " gap"
        if entry in scores[phase, name]:
            continue
        scores[phase, name][entry] = s
        if d.model == LOCAL:
            if key in original and not gap:
                scores[phase, "issued"][entry] = s
            if gap:
                continue
            p = bases.get(key)
            if p and p.generated_at <= d.at and p.model == METHOD_SPEED:
                scores[phase, "speed"][entry] = replace(
                    s, own=Range(p.predicted_arrival_at, p.earliest_at, p.latest_at)
                )
        if d.model == LONG:
            # Apply to every issuance, before using the gap flag for stratification.
            scores[phase, name + " wide"][entry] = replace(
                s, own=d.own.widen(d.at, 180)
            )
            if gap:
                continue
            base = local.get(key)
            p = bases.get(key)
            if not base and p and p.generated_at <= d.at:
                base = replace(
                    d,
                    stop=p.stop_id,
                    own=Range(p.predicted_arrival_at, p.earliest_at, p.latest_at),
                )
            variant, weekday, dwell = d.own, False, False
            if base and base.at <= d.at:
                variant, weekday, dwell = segment_variant(
                    d,
                    base.own,
                    history[base.stop, d.stop, d.direction],
                    min(SPLIT, d.at),
                )
            scores[phase, "segment"][entry] = replace(s, own=variant)
            if weekday:
                scores[phase, "weekday used"][entry] = replace(s, own=variant)
            if dwell:
                scores[phase, "dwell used"][entry] = replace(s, own=variant)
        cutoff = min(
            SPLIT,
            d.at.astimezone(NY).replace(hour=0, minute=0, second=0, microsecond=0),
        )
        k = (cutoff, name, s.band)
        if k not in widths:
            widths[k] = radius(scores["walk", name].values(), cutoff, s.band)
        scores[phase, name + " 80"][entry] = replace(s, own=tuned(d, widths[k]))
    return scores


def metrics(rows, field):
    errors = [s.error(field) for s in rows]
    absolute = sorted(map(abs, errors))
    intervals = [
        (r.low <= s.event[2] <= r.high, (r.high - r.low).total_seconds() / 60)
        for s in rows
        for r in [getattr(s, field)]
        if r.low and r.high and r.low <= r.eta <= r.high
    ]
    values = [
        fmean(absolute),
        median(absolute),
        absolute[ceil(0.9 * len(rows)) - 1],
        fmean(errors),
    ]
    suffix = (
        "– –"
        if not intervals
        else f"{fmean(x[0] for x in intervals):.1%} {fmean(x[1] for x in intervals):.2f}"
    )
    if len(intervals) != len(rows):
        suffix += f" ({len(intervals)})"
    return " ".join(f"{x:.2f}" for x in values) + " " + suffix


def bootstrap(rows):
    clusters = defaultdict(list)
    for s in rows:
        clusters[s.event].append(abs(s.error("own")) - abs(s.error("student")))
    if len(clusters) < 2:
        return "–"
    pairs = [(sum(v), len(v)) for v in clusters.values()]
    rng = Random(1218)
    draws = []
    for _ in range(1000):
        totals, counts = zip(*rng.choices(pairs, k=len(pairs)))
        draws.append(sum(totals) / sum(counts))
    draws.sort()
    return f"{draws[24]:+.2f} to {draws[974]:+.2f}"


def report(scores):
    for (phase, name), entries in sorted(scores.items()):
        if name in ("stale attempts", "stale references"):
            print(f"\n{phase} · {name} = {len(entries)}.")
            continue
        if not entries:
            continue
        rows = list(entries.values())
        print(f"\n### {phase} · {name}\n")
        if name in ("segment", "near"):
            baseline = "far" if name == "segment" else "speed"
            other = scores[phase, baseline]
            paired = [
                replace(s, student=other[k].own)
                for k, s in entries.items()
                if k in other
            ]
            if paired:
                diff = fmean(
                    abs(s.error("own")) - abs(s.error("student")) for s in paired
                )
                print(
                    f"Paired against {baseline} on {len(paired)} rows, Δ MAE {diff:+.3f} min (95% CI {bootstrap(paired)}).\n"
                )
        print("| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |")
        print("|---|---:|---:|---:|---|---|---|")
        for label in ["all", "125", "135", "marshak", "145", "0-4", "4-8", "8+"]:
            group = [s for s in rows if label in ("all", s.event[1], s.band)]
            if not group:
                if label == "8+":
                    print("| 8+ | 0 | – | – | – | – | – |")
                continue
            days = {s.event[2].astimezone(NY).date() for s in group}
            print(
                f"| {label} | {len(group)} | {len({s.event for s in group})} | {len(days)} | {metrics(group, 'own')} | {metrics(group, 'student')} | {bootstrap(group)} |"
            )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("gps")
    parser.add_argument("shadow")
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args()
    with (
        closing(sqlite3.connect(f"file:{args.gps}?mode=ro", uri=True)) as db,
        closing(sqlite3.connect(f"file:{args.shadow}?mode=ro", uri=True)) as shadow,
    ):
        report(replay(db, shadow, END if args.final else SPLIT))
