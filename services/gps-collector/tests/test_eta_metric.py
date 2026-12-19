"""Tests for the hand-written headline metric in ccny_gps/eta_metric.py."""
import unittest
from pathlib import Path
from sys import path as py_path
py_path.insert(0,str(Path(__file__).resolve().parents[1]))
from ccny_gps.eta_metric import error_summary


class ErrorSummaryTests(unittest.TestCase):
    def test_no_trips_yet_returns_none_values(self):
        self.assertEqual(error_summary([]),
                         {"n":0,"median_minutes":None,"p90_minutes":None})

    def test_single_trip(self):
        self.assertEqual(error_summary([4.0]),
                         {"n":1,"median_minutes":4.0,"p90_minutes":4.0})

    def test_odd_count_median_is_middle_value(self):
        result=error_summary([3.0,1.0,2.0])
        self.assertEqual(result["n"],3)
        self.assertEqual(result["median_minutes"],2.0)
        # ceil(0.9*3)=3 -> 3rd smallest
        self.assertEqual(result["p90_minutes"],3.0)

    def test_even_count_median_averages_two_middle_values(self):
        result=error_summary([4.0,1.0,3.0,2.0])
        self.assertEqual(result["median_minutes"],2.5)
        # ceil(0.9*4)=4 -> 4th smallest
        self.assertEqual(result["p90_minutes"],4.0)

    def test_p90_is_nearest_rank_not_interpolated(self):
        errors=[float(x) for x in range(1,11)]   # 1..10
        result=error_summary(errors)
        self.assertEqual(result["median_minutes"],5.5)
        # ceil(0.9*10)=9 -> 9th smallest; interpolation would give 9.1
        self.assertEqual(result["p90_minutes"],9.0)

    def test_p90_with_twenty_trips(self):
        errors=[float(x) for x in range(20,0,-1)]  # 20..1, unsorted
        # ceil(0.9*20)=18 -> 18th smallest
        self.assertEqual(error_summary(errors)["p90_minutes"],18.0)

    def test_does_not_modify_callers_list(self):
        errors=[2.5,0.5,1.5]
        error_summary(errors)
        self.assertEqual(errors,[2.5,0.5,1.5])

    def test_negative_error_is_rejected(self):
        with self.assertRaises(ValueError):
            error_summary([1.0,-0.5,2.0])

    def test_zero_error_is_allowed(self):
        self.assertEqual(error_summary([0.0,0.0])["median_minutes"],0.0)


if __name__=="__main__":
    unittest.main()
