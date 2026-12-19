"""One five-minute ETA comparison per inferred stop passage."""
import argparse
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta, timezone
import json
import random
import sqlite3
from statistics import median
from zoneinfo import ZoneInfo

from .eta_compare import (
    MAX_PAIR_TIMESTAMP_DIFFERENCE_SECONDS, _ForecastWindow, evaluate_pairs,
    read_shadow_rows, timeparse,
)
from .eta_direction_context import read_event_directions
from .eta_metric import error_summary
from .eta_research import gps_passes, read_fixes
from .eta_shadow import METHOD_MEDIAN

MODEL = METHOD_MEDIAN
BASELINE = "student_public"
LEAD_MINUTES = 5
WINDOW_SECONDS = 75
MAX_GPS_GAP_SECONDS = 120
BOOTSTRAP_RESAMPLES = 2000
SEED = 1701
NY = ZoneInfo("America/New_York")


def paired_ci(pairs):
    """Resample whole trips so both medians use the same observations."""
    if not pairs:
        return None
    rng = random.Random(SEED)
    differences = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        sample = rng.choices(pairs, k=len(pairs))
        model, baseline = zip(*sample)
        differences.append(median(model) - median(baseline))
    differences.sort()
    # Nearest-rank endpoints of the central 95%.
    return [differences[int(p * BOOTSTRAP_RESAMPLES) - 1] for p in (0.025, 0.975)]


def prior_baseline(db, own):
    # The standard reader drops ingested_at. Check when we actually had the ETA.
    at = own["at"].astimezone(timezone.utc)
    start = at - timedelta(seconds=MAX_PAIR_TIMESTAMP_DIFFERENCE_SECONDS)
    rows = db.execute("""
        SELECT forecast_generated_at, ingested_at, arrival_at, source_enabled
        FROM forecast_comparisons
        WHERE source=? AND vehicle_id=? AND stop_id=? AND direction=?
          AND forecast_generated_at BETWEEN ? AND ?
        ORDER BY forecast_generated_at DESC
    """, (BASELINE, own["vehicle"], own["stop"], own["direction"],
          start.isoformat(), at.isoformat()))
    for issued, received, arrival, enabled in rows:
        try:
            issued, received, arrival = map(timeparse, (issued, received, arrival))
        except (ValueError, TypeError):
            continue
        if issued <= received <= at:
            return {"vehicle": own["vehicle"], "stop": own["stop"],
                    "direction": own["direction"], "at": issued,
                    "eta": arrival, "enabled": bool(enabled)}
    return None


def evaluate(events, directions, shadow, fixes, db, since, until=None):
    times = defaultdict(list)
    for fix in fixes:
        times[fix.vehicle_id].append(fix.timestamp)
    for timestamps in times.values():
        timestamps.sort()

    forecasts = defaultdict(list)
    for row in shadow:
        if row["method"] == MODEL:
            forecasts[row["vehicle"], row["stop"]].append(row)
    tracks = defaultdict(list)
    for event in events:
        tracks[event.vehicle_id, event.stop_id].append(event)

    eligible = 0
    pairs = []
    days = set()
    for key, track in tracks.items():
        window = _ForecastWindow(forecasts[key])
        track.sort(key=lambda event: event.timestamp)
        for i, event in enumerate(track):
            arrival = event.timestamp
            day = arrival.astimezone(timezone.utc).date()
            if day < since or (until and day >= until):
                continue
            direction = directions.get((event.vehicle_id, event.stop_id, arrival))
            target = arrival - timedelta(minutes=LEAD_MINUTES)
            candidates = [row for row in window.near(target, WINDOW_SECONDS)
                          if direction is None or row["direction"] == direction]
            if not candidates:
                continue
            own = min(candidates, key=lambda row: abs(row["at"] - target))
            # Check continuity from issuance through arrival, as in eta_live_trial.
            timestamps = times[event.vehicle_id]
            start = bisect_right(timestamps, own["at"])
            end = bisect_right(timestamps, arrival)
            interval = [own["at"], *timestamps[start:end], arrival]
            if any((b-a).total_seconds() > MAX_GPS_GAP_SECONDS
                   for a, b in zip(interval, interval[1:])):
                continue
            baseline = prior_baseline(db, own)

            # evaluate_pairs checks ambiguous loops only after finding a pair.
            # With no baseline, self-match for eligibility only. Keep neighbors
            # even outside the date range so boundary trips get the same check.
            neighbors = track[max(0, i-1):i+2]
            result = evaluate_pairs(neighbors, [own], [baseline or own],
                                    horizons=(LEAD_MINUTES,), window_seconds=WINDOW_SECONDS,
                                    event_directions=directions)
            if not result["paired"][MODEL]["pairedSamples"]:
                continue
            eligible += 1
            if baseline is None:
                continue
            # The comparison report rounds its means. Keep full precision here.
            model_error = abs((own["eta"] - arrival).total_seconds()) / 60
            baseline_error = abs((baseline["eta"] - arrival).total_seconds()) / 60
            pairs.append((model_error, baseline_error))
            days.add(arrival.astimezone(NY).date())

    return {
        "model": MODEL, "baseline": BASELINE,
        "since": since.isoformat(), "until": until.isoformat() if until else None,
        "model_only_n": eligible, "paired_n": len(pairs), "paired_service_days": len(days),
        "paired_model": error_summary([m for m, b in pairs]),
        "paired_baseline": error_summary([b for m, b in pairs]),
        "model_minus_baseline_median_ci95_minutes": paired_ci(pairs),
    }


def report(gps_db, shadow_db, since, until=None):
    fixes = read_fixes(gps_db)
    events = gps_passes(fixes)
    directions = read_event_directions(gps_db, events)
    with closing(sqlite3.connect(f"file:{gps_db}?mode=ro", uri=True)) as db:
        return evaluate(events, directions, read_shadow_rows(shadow_db), fixes, db, since, until)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--shadow-db", required=True)
    parser.add_argument("--since", required=True, type=date.fromisoformat)
    parser.add_argument("--until", type=date.fromisoformat, help="Exclusive UTC date")
    args = parser.parse_args()
    print(json.dumps(report(args.db, args.shadow_db, args.since, args.until)))


if __name__ == "__main__":
    main()
