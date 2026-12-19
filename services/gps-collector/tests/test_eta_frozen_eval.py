"""Synthetic five-minute comparisons. The student supplies the real metric."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from sys import path as py_path
from unittest.mock import patch

py_path.insert(0, str(Path(__file__).resolve().parents[1]))
from ccny_gps import eta_frozen_eval as frozen
from ccny_gps.eta_research import Fix, Pass
from ccny_gps.eta_shadow import ShadowStore, METHOD_SPEED
from ccny_gps.storage import ObservationStore

BUS = "synthetic-private-bus"
ARRIVAL = datetime(2026, 11, 11, 1, tzinfo=timezone.utc)
AT = ARRIVAL - timedelta(minutes=5)


def stand_in(errors):
    return {"n": len(errors), "median_minutes": median(errors) if errors else None,
            "p90_minutes": max(errors, default=None)}


def forecast(at=AT, error=1, direction="NB", method=frozen.MODEL):
    return {"vehicle": BUS, "stop": "135", "direction": direction, "at": at,
            "observedAt": at, "eta": ARRIVAL + timedelta(minutes=error),
            "method": method, "enabled": False}


class FrozenTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.gps = str(Path(directory.name) / "gps.db")
        self.store = ObservationStore(self.gps)
        self.addCleanup(self.store.close)
        metric = patch.object(frozen, "error_summary", stand_in)
        metric.start()
        self.addCleanup(metric.stop)
        self.events = [Pass(BUS, "135", ARRIVAL, 8, 3)]
        self.fixes = [Fix(BUS, AT + timedelta(minutes=i), 40.812345, -73.945678)
                      for i in range(-1, 6)]

    def baseline(self, issued=AT, received=AT, error=2):
        self.store.conn.execute("""
            INSERT INTO forecast_comparisons
            (source,vehicle_id,stop_id,direction,forecast_generated_at,forecast_bucket,
             arrival_at,source_enabled,ingested_at)
            VALUES ('student_public',?,'135','NB',?,?,?,1,?)
        """, (BUS, issued.isoformat(), int(issued.timestamp()) // 30,
              (ARRIVAL + timedelta(minutes=error)).isoformat(), received.isoformat()))

    def score(self, rows, since=ARRIVAL.date(), until=None):
        directions = {(BUS, "135", e.timestamp): "NB" for e in self.events}
        return frozen.evaluate(self.events, directions, rows, self.fixes,
                               self.store.conn, since, until)

    def test_closest_only_and_public_output(self):
        self.baseline()
        result = self.score([forecast(AT - timedelta(seconds=15), 9), forecast(error=-1),
                             forecast(AT + timedelta(seconds=10), 7)])
        self.assertEqual(result["model_only_n"], 1)
        self.assertEqual(result["paired_n"], 1)
        self.assertEqual(result["paired_model"]["median_minutes"], 1)
        self.assertEqual(result["paired_baseline"]["median_minutes"], 2)
        self.assertEqual(result["model_minus_baseline_median_ci95_minutes"], [-1, -1])
        for private in (BUS, "40.812345", "-73.945678", ARRIVAL.isoformat(), AT.isoformat()):
            self.assertNotIn(private, json.dumps(result))

    def test_ineligible_forecasts(self):
        for row in (forecast(AT - timedelta(seconds=76)), forecast(AT + timedelta(seconds=76)),
                    forecast(ARRIVAL + timedelta(seconds=1)), forecast(direction="SB"),
                    forecast(method=METHOD_SPEED)):
            with self.subTest(row=row):
                self.assertEqual(self.score([row])["model_only_n"], 0)

    def test_missing_baseline_and_inclusive_edge(self):
        result = self.score([forecast(AT + timedelta(seconds=75))])
        self.assertEqual(result["model_only_n"], 1)
        self.assertEqual(result["paired_n"], 0)
        self.assertEqual(result["paired_model"]["n"], 0)

    def test_later_issue_or_receipt_cannot_displace_prior_baseline(self):
        later = AT + timedelta(seconds=1)
        self.baseline(later, later, 0)
        self.baseline(AT - timedelta(seconds=2), later, 0)
        self.assertEqual(self.score([forecast()])["paired_n"], 0)
        self.baseline(AT - timedelta(seconds=75), AT, 3)
        self.assertEqual(self.score([forecast()])["paired_baseline"]["median_minutes"], 3)

    def test_utc_bounds_and_local_service_day(self):
        self.baseline()
        day = ARRIVAL.date()
        tomorrow = day + timedelta(days=1)
        self.assertEqual(self.score([forecast()], tomorrow)["model_only_n"], 0)
        self.assertEqual(self.score([forecast()], day - timedelta(days=1), day)["paired_n"], 0)
        earlier = ARRIVAL - timedelta(hours=2)
        self.events.append(Pass(BUS, "135", earlier, 8, 3))
        self.fixes.extend(Fix(BUS, earlier - timedelta(minutes=i), 40.81, -73.94)
                          for i in range(6))
        at = earlier - timedelta(minutes=5)
        self.baseline(at, at)
        rows = [forecast(), forecast(at)]
        self.assertEqual(self.score(rows, day, tomorrow)["paired_n"], 1)
        result = self.score(rows, earlier.date(), tomorrow)
        self.assertEqual(result["paired_n"], 2)
        self.assertEqual(result["paired_service_days"], 1)

    def test_ambiguous_repeat_without_baseline(self):
        self.events.append(Pass(BUS, "135", ARRIVAL + timedelta(minutes=10), 8, 3))
        self.assertEqual(self.score([forecast()])["model_only_n"], 0)

    def test_long_gps_gap(self):
        self.fixes = self.fixes[-2:]
        self.assertEqual(self.score([forecast()])["model_only_n"], 0)

    def test_seeded_paired_interval(self):
        pairs = [(i, i+2) for i in range(10)]
        self.assertEqual(frozen.paired_ci(pairs), [-2, -2])
        varied = [(i, i*i) for i in range(40)]
        self.assertEqual(frozen.paired_ci(varied), frozen.paired_ci(varied))

    def test_empty_cli(self):
        shadow = self.gps + ".shadow"
        ShadowStore(shadow).close()
        output = io.StringIO()
        with patch("sys.argv", ["eval", "--db", self.gps, "--shadow-db", shadow,
                                "--since", "2026-11-11", "--until", "2026-11-12"]):
            with redirect_stdout(output):
                frozen.main()
        result = json.loads(output.getvalue())
        self.assertEqual(result["model_only_n"], 0)
        self.assertEqual(result["paired_n"], 0)
        self.assertEqual(result["paired_model"], stand_in([]))
        self.assertEqual(result["paired_baseline"], stand_in([]))
        self.assertIsNone(result["model_minus_baseline_median_ci95_minutes"])
