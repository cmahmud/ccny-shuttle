# Frozen five-minute ETA evaluation

Choose the dates before looking at the scores. From the repository root,
after completing the student exercise in `eta_metric.py`, run

```sh
cd services/gps-collector
python3 -m ccny_gps.eta_frozen_eval --db GPS.sqlite3 --shadow-db SHADOW.sqlite3 \
  --since 2026-11-01 --until 2026-12-01
```

Replace the example dates and paths with your own. The window includes
midnight UTC on the first date and excludes midnight UTC on the last date.
Omit `--until` to include all later passages in the database. Filter by passage
time so a forecast made just before the window can still count.

A trip means one GPS-inferred stop passage by one vehicle, not a full loop.
Actual arrival comes from the same third-party GPS feed used for predictions.
It is a proxy, not independent ground truth or proof of boarding.

- Use only `route_fraction_median_v1`. Pick the forecast closest to five
  minutes before arrival, within 75 seconds either way. Count it once so
  frequent updates cannot give a trip extra weight.
- Reject direction conflicts and ambiguous repeat visits within 30 minutes
  to avoid mixing loops. Reject GPS gaps over 120 seconds between forecast
  and passage because the bus may have arrived during the gap.
- Count all eligible passages in `model_only_n`, including paired ones.
  For the baseline, take the newest student tracker forecast for the same
  bus, stop and direction issued in the preceding 75 seconds, including
  the model issuance time. It must already have been received by then.
  This prevents the baseline from using later observations.

Quote the median absolute errors in minutes from `paired_model` and
`paired_baseline` over `paired_n` trips. Both use exactly the same passages.
The JSON also gives the 90th percentile and the number of New York service
dates represented, so readers can see large misses and how many days contributed.

The 95% bootstrap interval uses 2,000 samples with replacement (seed 1701).
Each draw keeps both errors for a passage together. Subtract the baseline
median from the model median in each sample and take the 2.5th and 97.5th
percentiles. Negative values favor the model. Trips on the same day may be
correlated, so a short collection period limits what the interval tells us.
