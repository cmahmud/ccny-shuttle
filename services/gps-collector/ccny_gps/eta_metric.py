"""Headline ETA error metric for the frozen evaluation.

YOU WRITE THIS ONE BY HAND. The tests in tests/test_eta_metric.py define
exactly what it must do; run them with:

    python3 -m unittest services/gps-collector/tests/test_eta_metric.py -v

Spec for error_summary(errors):

- `errors` is a list of ABSOLUTE ETA errors in minutes, one per trip
  (|predicted arrival - actual arrival|). Every value must be >= 0.
- Return a dict with exactly three keys:
    "n"              -> how many errors were given (int)
    "median_minutes" -> the median of the errors
    "p90_minutes"    -> the 90th-percentile error (see below)
- Median: the usual definition. Odd count -> the middle value after
  sorting. Even count -> the average of the two middle values.
- P90 uses the "nearest-rank" rule: sort the errors, then take the value
  at 1-based position ceil(0.9 * n). In words: the smallest error such
  that at least 90% of trips were at or below it. It is always one of the
  real errors, never an average of two.
- Empty list -> {"n": 0, "median_minutes": None, "p90_minutes": None}.
  Do not raise; an evaluation with no trips yet is a normal state.
- Any negative value -> raise ValueError. A negative number means someone
  passed a signed error by mistake, and silently using it would make the
  model look better than it is.
- Do not change the caller's list (sort a copy).
- Do not round; reports round when they display.
"""


def error_summary(errors: list[float]) -> dict:
    raise NotImplementedError("Write this by hand; see the spec above.")
