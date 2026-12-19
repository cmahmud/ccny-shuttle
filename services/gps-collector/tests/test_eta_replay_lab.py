"""Synthetic private replay contracts."""

import sys
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ccny_gps import eta_replay_lab as lab
from ccny_gps.eta_research import STOP_COORDS, Segment

T = datetime(2026, 12, 8, 16, tzinfo=UTC)
S = timedelta(seconds=1)
R = lab.Range(T + 300 * S, T + 240 * S, T + 360 * S)
D = lab.Decision(lab.LONG, "synthetic", "NB", "145", T, T, T + S, R, R)


class ReplayTests(unittest.TestCase):
    def test_first_pass_direction_recording_gap_and_receipt(self):
        def fix(i, stop):
            return (
                "synthetic",
                (T + i * S).isoformat(),
                *STOP_COORDS[stop],
                (T + (i + 5) * S).isoformat(),
                "NB",
                "moving",
            )

        tracks = lab.Tracks(
            [
                fix(0, "marshak"),
                fix(120, "135"),
                fix(240, "145"),
                fix(360, "135"),
                fix(540, "145"),
            ]
        )
        end = T + lab.WINDOW
        self.assertIsNone(tracks.match(D, end - S))
        gap, score = tracks.match(D, end)
        self.assertFalse(gap)
        self.assertEqual(score.event[2], T + 240 * S)
        self.assertEqual(score.band, "4-8")
        self.assertIsNone(tracks.match(replace(D, direction="SB"), end))
        self.assertIsNone(tracks.match(replace(D, recorded=T + 240 * S), end))
        tracks.times[D.bus].remove(T + 120 * S)
        self.assertTrue(tracks.match(D, end)[0])

    def test_reference_must_already_be_available(self):
        self.assertEqual(
            lab.reference(
                [(T, T + S, T + S, None, None), (T - S, T, R.eta, R.low, R.high)], T
            ),
            R,
        )
        self.assertIsNone(lab.reference([(T - 46 * S, T, R.eta, None, None)], T))

    def test_daily_quantile_rejects_equal_and_late_receipt(self):
        row = lab.Score(("synthetic", "145", T + 240 * S), "4-8", T - S, R, R)
        late = [replace(row, ready=T + i * S, own=R.shift(900)) for i in range(40)]
        self.assertIsNone(lab.radius([row] * 29 + late, T, row.band))
        self.assertEqual(lab.radius([row] * 30 + late, T, row.band), 1)
        self.assertEqual(lab.tuned(D, 1), R)
        self.assertEqual(lab.tuned(D, 7).low, T)
        self.assertEqual(lab.tuned(D, None), R)

    def test_segment_receipt_weekday_fallback_and_separate_dwell(self):
        def sample(days, seconds, zone):
            at = T - days * lab.DAY
            leg = Segment(D.bus, "marshak", "145", "NB", seconds, at)
            visit = lab.Visit(
                D.bus, "marshak", at, at + zone * S, True, (), "exit", at + zone * S
            )
            return at + seconds * S, leg, visit

        rows = [
            sample(7 * (1 + i % 3), [200, 300, 400][i % 3], [50, 150, 50][i % 3])
            for i in range(12)
        ]
        other = [sample(1 + i % 3, 900, 50) for i in range(24)]
        late = [(T + i * S, *r[1:]) for i, r in enumerate(rows)]
        self.assertEqual(lab.segment_variant(D, R, late, T), (R, False, False))
        result, weekday, dwell = lab.segment_variant(D, R, rows + other + late, T)
        self.assertTrue(weekday and dwell)
        self.assertEqual(result.eta, R.eta + 200 * S)
        self.assertEqual(lab.segment_variant(D, R, other, T)[1:], (False, True))
        self.assertEqual(lab.segment_variant(D, R, rows[:11], T)[0], R)

    def test_stale_is_bounded_and_does_not_carry_old_reference(self):
        self.assertIsNone(lab.stale(D, T + 120 * S))
        old = lab.stale(D, T + 121 * S)
        self.assertIsNone(old.student)
        self.assertEqual(old.own.high, R.high + 121 * S)
        self.assertGreaterEqual(old.own.low, old.at)
        self.assertIsNone(lab.stale(replace(D, own=R.shift(900)), T + 301 * S))

    def test_bootstrap_keeps_bands_together(self):
        a = lab.Score(("synthetic", "145", T), "4-8", T, R, R.shift(60))
        b = replace(a, band="8+", own=R.shift(120))
        self.assertEqual(lab.bootstrap([a, b]), "–")
        self.assertEqual(
            lab.bootstrap([a, b, replace(a, event=("other", "145", T), own=a.student)]),
            "+0.00 to +0.00",
        )

    def test_end_to_end_first_issue_per_band(self):
        import sqlite3
        import tempfile
        from contextlib import closing

        from ccny_gps.eta_live_trial import SCHEMA
        from ccny_gps.eta_shadow import ShadowStore
        from ccny_gps.storage import ObservationStore

        with tempfile.TemporaryDirectory() as temp:
            source = str(Path(temp) / "source.db")
            output = str(Path(temp) / "output.db")
            ObservationStore(source).close()
            ShadowStore(output).close()
            with (
                closing(sqlite3.connect(source)) as db,
                closing(sqlite3.connect(output)) as shadow,
            ):
                shadow.executescript(SCHEMA)
                for i, stop in [
                    (0, "marshak"),
                    (90, "135"),
                    (180, "135"),
                    (270, "145"),
                ]:
                    t = (T + i * S).isoformat()
                    db.execute(
                        "INSERT INTO observations(source,vehicle_id,observed_at,received_at,latitude,longitude) VALUES(?,?,?,?,?,?)",
                        ("student_public", D.bus, t, t, *STOP_COORDS[stop]),
                    )
                    db.execute(
                        "INSERT INTO vehicle_context_history(source,vehicle_id,observed_at,direction,reported_status) VALUES(?,?,?,?,?)",
                        ("student_public", D.bus, t, "NB", "moving"),
                    )
                for i in [0, 10, 90]:
                    at = T + i * S
                    values = [
                        at,
                        at,
                        at + S,
                        R.eta,
                        R.low,
                        R.high,
                        at - S,
                        at - S,
                        R.eta,
                        R.low,
                        R.high,
                    ]
                    shadow.execute(
                        "INSERT INTO live_eta_trial VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            lab.LOCAL,
                            D.bus,
                            "NB",
                            "145",
                            *(v.isoformat() for v in values),
                        ),
                    )
                a = lab.replay(db, shadow, T + lab.DAY)
                self.assertEqual(a, lab.replay(db, shadow, T + lab.DAY))
                self.assertEqual(len(a["walk", "near"]), 2)
                self.assertEqual(
                    next(iter(a["walk", "near"].values())).ready, T + lab.WINDOW
                )
