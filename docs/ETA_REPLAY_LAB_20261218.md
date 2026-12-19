# Private ETA replay · December 18, 2026

**Keep both point models. Retain bounded calibration reuse for the private trial. Public release remains NOT_APPROVED.**

The 12-hour rule produced zero scored calibrated pairs on the five reserved days. Reconstructing the last usable profile recovered four days before expiry, with 0.497 minutes lower paired MAE than raw speed (95% CI −0.57 to −0.43). This is a counterfactual estimate, not a backfill. The seven-day limit also applies when downstream forecasts use the calibrated first stop. This replay isolates the next-stop recovery and leaves the recorded downstream control unchanged.

| Held-out target | Pairs | MAE min | Student MAE min | Paired Δ MAE 95% CI | Coverage | Width min |
|---|---:|---:|---:|---:|---:|---:|
| Speed on recovered rows | 1,179 | 1.43 | 2.35 | −1.18 to −0.71 | 64.9% | 4.36 |
| Near, seven-day reuse | 1,179 | 0.94 | 2.35 | −1.69 to −1.19 | 90.2% | 3.92 |
| Near, 80% interval | 1,179 | 0.94 | 2.35 | −1.69 to −1.19 | 80.2% | 2.81 |
| Far, recorded | 356 | 1.23 | 2.22 | −1.20 to −0.81 | 56.2% | 4.19 |
| Far, segment | 356 | 1.20 | 2.22 | −1.25 to −0.82 | 58.7% | 4.19 |
| Far, 80% interval | 356 | 1.23 | 2.22 | −1.20 to −0.81 | 52.5% | 2.68 |
| Far, gapped only | 349 | 4.85 | 5.06 | −0.81 to +0.38 | 60.7% | 8.33 |
| Far, gapped only, wide | 349 | 4.85 | 5.06 | −0.81 to +0.38 | 81.4% | 14.32 |

- **Next experiment.** Test the narrower near interval prospectively. It hit the overall target while saving 1.11 minutes of width. Do not transfer that policy to downstream forecasts. Downstream coverage deteriorated sharply from development, and tuning made it worse.
- **Insufficient evidence for long leads.** Segment improved on far by 0.073 minutes during development and just 0.030 on holdout (paired Δ CI −0.07 to +0.00). Only seven downstream 8+ pairs remained, with MAE 3.60 versus 4.06 and unchanged 57.1% coverage. Only 12 holdout pairs used explicit dwell. The near 8+ band had 22 pairs and 50% coverage. Subset scores below are descriptive, with no causal attribution to weekday or dwell.
- **Keep gap abstention.** Wide restored coverage on gapped downstream rows at the cost of a 14.32-minute mean range. Its point-error difference from the student includes zero. Gapped near forecasts missed by 25.61 minutes on average. In the separate known-gap experiment, 11 development attempts and zero holdout attempts produced zero eligible fresh student references. A head-to-head estimate for stale reissuance is unavailable. Reusing an old student prediction would violate pairing.

## Design and reproduction

A local snapshot through 2026-12-18 23:59 UTC contains 94,854 fixes from November 9 onward, 314,921 comparison forecasts, 60,618 shadow forecasts and 21,135 private trial decisions. Earlier history supplies training. The prospective trial starts November 30. Walk-forward scores cover eight service days through December 10. December 14–18 are the last five New York service days with shadow decisions. The final cutoff truncates Friday. No trial rows were written.

From the collector package directory, run `python3 -m ccny_gps.eta_replay_lab GPS_DB SHADOW_DB` on private copies for development. Add `--final` to include the reserved days. Both databases open read-only. The final run followed development and synthetic checks. New segment fits and interval quantiles freeze at New York midnight December 14. Archived inputs remain the forecasts actually available at issuance, including any contemporaneous worker updates.

- **Pairing.** Wait 45 minutes. Take the first subsequent GPS geofence entrance within 45 minutes, after recording, with matching prior moving direction. Never skip an ambiguous first entrance to find a better match. Use the frozen same-direction, same-stop, same-vehicle student ETA generated within 45 seconds and ingested by issuance, still future within 45 minutes. Reconstructed decisions use the same reference lookup and assume recording at issuance. Keep the first eligible issuance per passage and predicted lead band. Lock each comparison to the parent model's issued band, including when a candidate changes the point estimate. Different targets and subsets have different references.
- **Near.** Use issued stop-calibrated rows where available. For missing outage rows, replay speed forecasts with a reconstructed December 11 02:30 UTC report, the half-hour before the last observed calibrated issuance on December 10 local time. This assumes that report succeeded. Historical artifacts are unavailable. Use the report's existing 3/5/10-minute matching and seven-day fitting logic on the already received prefix (389 global events over four days). Only reuse beyond 12 hours through age seven days. Never reset the clock. Speed is the uncorrected base on matched near rows. Issued is the original 12-hour policy.
- **Far.** The recorded downstream time-of-day trial is the control. Segment replaces the second leg using the contemporaneous first-stop estimate plus a 28-day corridor median. Prefer the same weekday within two hours, then the same time window across days, then the corridor, then the archived prediction. Require 12 legs and three days. At Marshak, use the narrowest supported pool with 12 completed exits across three days and estimable Kaplan–Meier quantiles from the dwell module. Add median zone residence to median post-exit road time, shifting the existing interval with the point. A gap over 45 seconds censors residence. This geometry proxy includes approach and exit, unlike reported stationary status. No separate receipt clock exists for status context. Direction attribution uses archived context aligned to GPS, whose independent delivery time cannot be verified. No future status is used as a departure feature.
- **Availability.** Require the maximum GPS receipt through each training leg endpoint strictly before the cutoff. Daily interval fits use only prior matured, received, continuous pairs. Use the empirical 80th percentile of absolute error for the issued band with at least 30 rows, otherwise pool bands within model, otherwise retain the existing range. Clip lower bounds at issuance. Training uses the archived predictions as issued, without reconstructing their internal input histories.
- **Gaps.** Standard scores exclude inter-fix gaps over 120 seconds between issue and passage. Gap tables apply the same pairing to excluded rows separately. All tracks removes that exclusion and deduplicates again, so counts need not add. Wide adds three minutes per side at every downstream issuance, clipped at issuance, without knowing future gaps. Separately, stale reissues the last downstream estimate at fix age 121 seconds only if no newer fix has arrived and the ETA remains future. Widen both ends by fix age, expire by five minutes, and require a new eligible comparison. This is historical extrapolation only.
- **Uncertainty.** Each model and student cell lists MAE, median absolute error, nearest-rank P90 absolute error, mean signed error (positive means late), proxy coverage and mean interval width, in minutes except coverage. Parentheses give interval n when incomplete. Confidence intervals use 1,000 seeded percentile resamples of entire passage events for model minus student MAE. A dash means insufficient events. Stop and band slices are marginal. Empty stops are omitted. Repeated bands remain correlated. Clustering does not address shared days, traffic or common GPS errors. GPS entrances are proxies, not observed boarding arrivals. The student reference is a comparator, not ground truth.

## Paired results by split, stop and lead

### test · all tracks

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 700 | 507 | 5 | 3.03 1.51 7.52 -1.77 58.7% 6.24 | 3.63 2.56 8.57 2.37 38.4% 5.81 | -0.90 to -0.29 |
| 125 | 165 | 165 | 5 | 4.82 3.47 9.98 -4.25 66.7% 9.94 | 6.51 5.81 11.30 5.19 37.6% 9.30 | -2.65 to -0.71 |
| marshak | 345 | 174 | 5 | 1.31 1.08 2.01 0.74 55.7% 4.03 | 1.99 1.68 3.29 1.42 21.4% 2.17 | -0.82 to -0.54 |
| 145 | 190 | 168 | 5 | 4.60 3.02 11.08 -4.18 57.4% 7.03 | 4.12 3.42 8.38 1.64 70.0% 9.40 | -0.18 to +1.18 |
| 0-4 | 173 | 173 | 5 | 1.02 0.99 1.61 0.93 49.1% 3.64 | 1.52 1.38 2.66 1.40 21.4% 1.74 | -0.63 to -0.39 |
| 4-8 | 332 | 332 | 5 | 3.23 1.66 8.09 -1.91 56.9% 5.66 | 3.31 2.63 6.59 1.44 44.0% 5.83 | -0.48 to +0.32 |
| 8+ | 195 | 195 | 5 | 4.49 3.06 9.64 -3.94 70.3% 9.52 | 6.05 5.27 11.03 4.82 44.1% 9.39 | -2.56 to -0.65 |

### test · all tracks wide

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 700 | 507 | 5 | 3.03 1.51 7.52 -1.77 90.4% 12.09 | 3.63 2.56 8.57 2.37 38.4% 5.81 | -0.90 to -0.29 |
| 125 | 165 | 165 | 5 | 4.82 3.47 9.98 -4.25 85.5% 15.94 | 6.51 5.81 11.30 5.19 37.6% 9.30 | -2.65 to -0.71 |
| marshak | 345 | 174 | 5 | 1.31 1.08 2.01 0.74 98.6% 9.73 | 1.99 1.68 3.29 1.42 21.4% 2.17 | -0.82 to -0.54 |
| 145 | 190 | 168 | 5 | 4.60 3.02 11.08 -4.18 80.0% 13.03 | 4.12 3.42 8.38 1.64 70.0% 9.40 | -0.18 to +1.18 |
| 0-4 | 173 | 173 | 5 | 1.02 0.99 1.61 0.93 99.4% 9.03 | 1.52 1.38 2.66 1.40 21.4% 1.74 | -0.63 to -0.39 |
| 4-8 | 332 | 332 | 5 | 3.23 1.66 8.09 -1.91 88.0% 11.66 | 3.31 2.63 6.59 1.44 44.0% 5.83 | -0.48 to +0.32 |
| 8+ | 195 | 195 | 5 | 4.49 3.06 9.64 -3.94 86.7% 15.52 | 6.05 5.27 11.03 4.82 44.1% 9.39 | -2.56 to -0.65 |

### test · dwell used

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 12 | 12 | 5 | 1.05 0.97 1.71 -0.67 100.0% 7.14 | 8.43 8.26 10.89 8.43 0.0% 7.88 | -8.37 to -6.27 |
| 145 | 12 | 12 | 5 | 1.05 0.97 1.71 -0.67 100.0% 7.14 | 8.43 8.26 10.89 8.43 0.0% 7.88 | -8.37 to -6.27 |
| 4-8 | 11 | 11 | 5 | 1.09 0.97 1.71 -0.67 100.0% 7.19 | 8.42 7.95 10.89 8.42 0.0% 7.85 | -8.41 to -6.13 |
| 8+ | 1 | 1 | 1 | 0.59 0.59 0.59 -0.59 100.0% 6.58 | 8.57 8.57 8.57 8.57 0.0% 8.20 | – |

### test · far

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 356 | 190 | 5 | 1.23 1.09 2.01 1.09 56.2% 4.19 | 2.22 1.72 3.96 2.10 21.3% 2.49 | -1.20 to -0.81 |
| 125 | 6 | 6 | 4 | 4.29 3.97 9.09 4.29 50.0% 10.16 | 11.11 10.12 17.50 11.11 0.0% 9.47 | -8.41 to -5.20 |
| marshak | 338 | 172 | 5 | 1.15 1.07 1.84 1.00 55.6% 3.98 | 1.85 1.63 3.21 1.72 22.5% 2.18 | -0.86 to -0.55 |
| 145 | 12 | 12 | 5 | 2.07 1.85 3.26 1.99 75.0% 7.14 | 8.43 8.26 10.89 8.43 0.0% 7.88 | -7.57 to -5.23 |
| 0-4 | 171 | 171 | 5 | 0.99 0.99 1.57 0.98 49.1% 3.62 | 1.49 1.35 2.61 1.47 21.6% 1.75 | -0.62 to -0.40 |
| 4-8 | 178 | 178 | 5 | 1.35 1.25 2.24 1.07 62.9% 4.53 | 2.59 2.19 4.82 2.37 21.9% 2.94 | -1.55 to -0.95 |
| 8+ | 7 | 7 | 4 | 4.06 2.64 9.09 4.06 57.1% 9.65 | 10.75 9.30 17.50 10.75 0.0% 9.29 | -8.12 to -5.38 |

### test · far 80

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 356 | 190 | 5 | 1.23 1.09 2.01 1.09 52.5% 2.68 | 2.22 1.72 3.96 2.10 21.3% 2.49 | -1.20 to -0.81 |
| 125 | 6 | 6 | 4 | 4.29 3.97 9.09 4.29 50.0% 10.75 | 11.11 10.12 17.50 11.11 0.0% 9.47 | -8.41 to -5.20 |
| marshak | 338 | 172 | 5 | 1.15 1.07 1.84 1.00 52.4% 2.49 | 1.85 1.63 3.21 1.72 22.5% 2.18 | -0.86 to -0.55 |
| 145 | 12 | 12 | 5 | 2.07 1.85 3.26 1.99 58.3% 4.02 | 8.43 8.26 10.89 8.43 0.0% 7.88 | -7.57 to -5.23 |
| 0-4 | 171 | 171 | 5 | 0.99 0.99 1.57 0.98 31.6% 1.59 | 1.49 1.35 2.61 1.47 21.6% 1.75 | -0.62 to -0.40 |
| 4-8 | 178 | 178 | 5 | 1.35 1.25 2.24 1.07 72.5% 3.41 | 2.59 2.19 4.82 2.37 21.9% 2.94 | -1.55 to -0.95 |
| 8+ | 7 | 7 | 4 | 4.06 2.64 9.09 4.06 57.1% 10.75 | 10.75 9.30 17.50 10.75 0.0% 9.29 | -8.12 to -5.38 |

### test · far gap

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 349 | 325 | 5 | 4.85 3.44 11.29 -4.64 60.7% 8.33 | 5.06 4.02 10.14 2.65 55.9% 9.15 | -0.81 to +0.38 |
| 125 | 159 | 159 | 5 | 4.84 3.47 10.99 -4.57 67.3% 9.93 | 6.33 5.46 11.20 4.96 39.0% 9.30 | -2.39 to -0.57 |
| marshak | 12 | 10 | 4 | 6.20 5.36 10.16 -6.20 41.7% 6.40 | 6.35 6.15 10.11 -6.35 0.0% 2.02 | -0.66 to +0.59 |
| 145 | 178 | 156 | 5 | 4.77 3.14 11.36 -4.59 56.2% 7.02 | 3.83 3.21 6.84 1.18 74.7% 9.50 | +0.22 to +1.63 |
| 0-4 | 2 | 2 | 2 | 3.63 3.63 5.01 -3.63 50.0% 4.77 | 4.27 4.27 5.83 -4.27 0.0% 0.88 | -0.83 to -0.44 |
| 4-8 | 159 | 159 | 5 | 5.27 4.04 11.82 -5.13 49.1% 6.97 | 4.09 3.21 8.83 0.43 68.6% 8.97 | +0.54 to +1.89 |
| 8+ | 188 | 188 | 5 | 4.50 3.09 9.98 -4.23 70.7% 9.52 | 5.88 5.11 10.90 4.60 45.7% 9.40 | -2.24 to -0.54 |

### test · far gap wide

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 349 | 325 | 5 | 4.85 3.44 11.29 -4.64 81.4% 14.32 | 5.06 4.02 10.14 2.65 55.9% 9.15 | -0.81 to +0.38 |
| 125 | 159 | 159 | 5 | 4.84 3.47 10.99 -4.57 85.5% 15.93 | 6.33 5.46 11.20 4.96 39.0% 9.30 | -2.39 to -0.57 |
| marshak | 12 | 10 | 4 | 6.20 5.36 10.16 -6.20 66.7% 12.29 | 6.35 6.15 10.11 -6.35 0.0% 2.02 | -0.66 to +0.59 |
| 145 | 178 | 156 | 5 | 4.77 3.14 11.36 -4.59 78.7% 13.02 | 3.83 3.21 6.84 1.18 74.7% 9.50 | +0.22 to +1.63 |
| 0-4 | 2 | 2 | 2 | 3.63 3.63 5.01 -3.63 50.0% 10.12 | 4.27 4.27 5.83 -4.27 0.0% 0.88 | -0.83 to -0.44 |
| 4-8 | 159 | 159 | 5 | 5.27 4.04 11.82 -5.13 75.5% 12.97 | 4.09 3.21 8.83 0.43 68.6% 8.97 | +0.54 to +1.89 |
| 8+ | 188 | 188 | 5 | 4.50 3.09 9.98 -4.23 86.7% 15.52 | 5.88 5.11 10.90 4.60 45.7% 9.40 | -2.24 to -0.54 |

### test · far wide

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 356 | 190 | 5 | 1.23 1.09 2.01 1.09 99.4% 9.91 | 2.22 1.72 3.96 2.10 21.3% 2.49 | -1.20 to -0.81 |
| 125 | 6 | 6 | 4 | 4.29 3.97 9.09 4.29 83.3% 16.16 | 11.11 10.12 17.50 11.11 0.0% 9.47 | -8.41 to -5.20 |
| marshak | 338 | 172 | 5 | 1.15 1.07 1.84 1.00 99.7% 9.68 | 1.85 1.63 3.21 1.72 22.5% 2.18 | -0.86 to -0.55 |
| 145 | 12 | 12 | 5 | 2.07 1.85 3.26 1.99 100.0% 13.14 | 8.43 8.26 10.89 8.43 0.0% 7.88 | -7.57 to -5.23 |
| 0-4 | 171 | 171 | 5 | 0.99 0.99 1.57 0.98 100.0% 9.02 | 1.49 1.35 2.61 1.47 21.6% 1.75 | -0.62 to -0.40 |
| 4-8 | 178 | 178 | 5 | 1.35 1.25 2.24 1.07 99.4% 10.53 | 2.59 2.19 4.82 2.37 21.9% 2.94 | -1.55 to -0.95 |
| 8+ | 7 | 7 | 4 | 4.06 2.64 9.09 4.06 85.7% 15.65 | 10.75 9.30 17.50 10.75 0.0% 9.29 | -8.12 to -5.38 |

### test · near

Paired against speed on 1179 rows, Δ MAE -0.497 min (95% CI -0.57 to -0.43).

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 1179 | 806 | 4 | 0.94 0.63 2.14 -0.07 90.2% 3.92 | 2.35 1.79 4.37 2.19 40.7% 3.64 | -1.69 to -1.19 |
| 125 | 352 | 166 | 4 | 1.29 1.08 2.74 -0.33 84.1% 4.28 | 3.19 2.35 4.67 2.99 29.8% 3.18 | -2.68 to -1.24 |
| 135 | 162 | 162 | 4 | 0.46 0.25 1.01 -0.27 83.3% 1.46 | 1.62 1.47 2.45 1.48 23.5% 1.73 | -1.46 to -0.94 |
| marshak | 470 | 311 | 4 | 0.86 0.65 1.97 0.10 93.8% 3.70 | 2.01 1.64 4.42 1.96 45.1% 3.66 | -1.37 to -0.95 |
| 145 | 195 | 167 | 4 | 0.88 0.49 1.96 0.15 98.5% 5.83 | 2.24 1.83 3.47 1.91 64.1% 6.00 | -1.61 to -1.14 |
| 0-4 | 806 | 806 | 4 | 0.79 0.55 1.69 -0.31 90.3% 3.48 | 1.90 1.47 3.57 1.72 41.3% 3.12 | -1.29 to -0.95 |
| 4-8 | 351 | 351 | 4 | 1.17 0.93 2.32 0.33 92.6% 4.85 | 3.26 2.64 5.19 3.16 39.3% 4.76 | -2.56 to -1.71 |
| 8+ | 22 | 22 | 4 | 2.40 2.56 3.47 2.30 50.0% 5.18 | 4.20 2.71 5.04 4.05 40.9% 4.63 | -4.69 to -0.05 |

### test · near 80

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 1179 | 806 | 4 | 0.94 0.63 2.14 -0.07 80.2% 2.81 | 2.35 1.79 4.37 2.19 40.7% 3.64 | -1.69 to -1.19 |
| 125 | 352 | 166 | 4 | 1.29 1.08 2.74 -0.33 68.2% 3.30 | 3.19 2.35 4.67 2.99 29.8% 3.18 | -2.68 to -1.24 |
| 135 | 162 | 162 | 4 | 0.46 0.25 1.01 -0.27 92.0% 2.35 | 1.62 1.47 2.45 1.48 23.5% 1.73 | -1.46 to -0.94 |
| marshak | 470 | 311 | 4 | 0.86 0.65 1.97 0.10 84.0% 2.71 | 2.01 1.64 4.42 1.96 45.1% 3.66 | -1.37 to -0.95 |
| 145 | 195 | 167 | 4 | 0.88 0.49 1.96 0.15 82.6% 2.56 | 2.24 1.83 3.47 1.91 64.1% 6.00 | -1.61 to -1.14 |
| 0-4 | 806 | 806 | 4 | 0.79 0.55 1.69 -0.31 81.9% 2.31 | 1.90 1.47 3.57 1.72 41.3% 3.12 | -1.29 to -0.95 |
| 4-8 | 351 | 351 | 4 | 1.17 0.93 2.32 0.33 75.2% 3.65 | 3.26 2.64 5.19 3.16 39.3% 4.76 | -2.56 to -1.71 |
| 8+ | 22 | 22 | 4 | 2.40 2.56 3.47 2.30 95.5% 7.64 | 4.20 2.71 5.04 4.05 40.9% 4.63 | -4.69 to -0.05 |

### test · near gap

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 105 | 97 | 4 | 25.61 33.14 41.83 -25.61 2.9% 4.92 | 24.33 32.97 41.26 -23.64 18.1% 3.19 | +0.80 to +1.77 |
| 125 | 2 | 2 | 2 | 20.01 20.01 36.04 -20.01 0.0% 4.02 | 18.07 18.07 36.09 -18.07 50.0% 4.68 | -0.05 to +3.93 |
| 135 | 3 | 3 | 2 | 15.58 17.65 24.61 -15.58 0.0% 1.28 | 14.92 17.49 24.05 -14.92 0.0% 0.90 | +0.16 to +1.26 |
| marshak | 12 | 7 | 4 | 8.84 8.90 16.05 -8.84 8.3% 4.39 | 7.14 6.73 15.68 -7.00 25.0% 4.57 | +0.59 to +2.76 |
| 145 | 88 | 85 | 4 | 28.36 35.47 42.05 -28.36 2.3% 5.14 | 27.14 35.31 41.79 -26.33 17.0% 3.05 | +0.67 to +1.83 |
| 0-4 | 95 | 95 | 4 | 27.52 34.24 41.88 -27.52 1.1% 4.87 | 26.33 34.10 41.40 -25.76 13.7% 2.80 | +0.69 to +1.77 |
| 4-8 | 10 | 10 | 3 | 7.43 7.92 11.06 -7.43 20.0% 5.46 | 5.36 4.19 8.42 -3.45 60.0% 6.96 | +0.62 to +3.48 |
| 8+ | 0 | – | – | – | – | – |

### test · segment

Paired against far on 356 rows, Δ MAE -0.030 min (95% CI -0.07 to +0.00).

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 356 | 190 | 5 | 1.20 1.09 1.93 1.00 58.7% 4.19 | 2.22 1.72 3.96 2.10 21.3% 2.49 | -1.25 to -0.82 |
| 125 | 6 | 6 | 4 | 4.11 3.59 8.64 4.11 50.0% 10.16 | 11.11 10.12 17.50 11.11 0.0% 9.47 | -8.69 to -5.22 |
| marshak | 338 | 172 | 5 | 1.15 1.09 1.89 1.01 57.4% 3.98 | 1.85 1.63 3.21 1.72 22.5% 2.18 | -0.85 to -0.54 |
| 145 | 12 | 12 | 5 | 1.05 0.97 1.71 -0.67 100.0% 7.14 | 8.43 8.26 10.89 8.43 0.0% 7.88 | -8.37 to -6.27 |
| 0-4 | 171 | 171 | 5 | 0.99 0.99 1.59 0.99 51.5% 3.62 | 1.49 1.35 2.61 1.47 21.6% 1.75 | -0.62 to -0.39 |
| 4-8 | 178 | 178 | 5 | 1.30 1.19 2.22 0.92 65.7% 4.53 | 2.59 2.19 4.82 2.37 21.9% 2.94 | -1.61 to -0.98 |
| 8+ | 7 | 7 | 4 | 3.60 2.30 8.64 3.44 57.1% 9.65 | 10.75 9.30 17.50 10.75 0.0% 9.29 | -8.69 to -5.58 |

### test · speed

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 1179 | 806 | 4 | 1.43 1.34 2.97 1.08 64.9% 4.36 | 2.35 1.79 4.37 2.19 40.7% 3.64 | -1.18 to -0.71 |
| 125 | 352 | 166 | 4 | 1.56 1.35 3.31 1.05 69.9% 5.44 | 3.19 2.35 4.67 2.99 29.8% 3.18 | -2.40 to -1.02 |
| 135 | 162 | 162 | 4 | 1.44 1.53 2.01 1.32 37.0% 2.66 | 1.62 1.47 2.45 1.48 23.5% 1.73 | -0.44 to +0.02 |
| marshak | 470 | 311 | 4 | 0.94 0.47 2.22 0.61 80.2% 3.35 | 2.01 1.64 4.42 1.96 45.1% 3.66 | -1.25 to -0.90 |
| 145 | 195 | 167 | 4 | 2.39 2.10 3.70 2.08 42.1% 6.24 | 2.24 1.83 3.47 1.91 64.1% 6.00 | -0.07 to +0.36 |
| 0-4 | 806 | 806 | 4 | 1.13 1.01 2.16 0.72 65.3% 3.66 | 1.90 1.47 3.57 1.72 41.3% 3.12 | -0.94 to -0.61 |
| 4-8 | 351 | 351 | 4 | 1.99 1.89 3.58 1.75 65.0% 5.83 | 3.26 2.64 5.19 3.16 39.3% 4.76 | -1.73 to -0.91 |
| 8+ | 22 | 22 | 4 | 3.73 3.99 4.90 3.73 50.0% 6.69 | 4.20 2.71 5.04 4.05 40.9% 4.63 | -3.32 to +1.24 |

### test · weekday used

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 310 | 158 | 4 | 1.15 1.09 1.86 0.99 59.4% 3.96 | 1.85 1.68 3.21 1.72 20.6% 2.18 | -0.85 to -0.56 |
| marshak | 310 | 158 | 4 | 1.15 1.09 1.86 0.99 59.4% 3.96 | 1.85 1.68 3.21 1.72 20.6% 2.18 | -0.85 to -0.56 |
| 0-4 | 156 | 156 | 4 | 1.00 1.00 1.60 1.00 53.2% 3.60 | 1.53 1.41 2.62 1.52 19.9% 1.80 | -0.67 to -0.42 |
| 4-8 | 154 | 154 | 4 | 1.30 1.19 2.22 0.98 65.6% 4.32 | 2.18 2.02 3.96 1.94 21.4% 2.56 | -1.08 to -0.67 |
| 8+ | 0 | – | – | – | – | – |

### walk · all tracks

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 1201 | 899 | 8 | 3.23 1.54 7.80 -2.41 74.7% 7.45 | 3.65 2.33 8.33 2.00 37.5% 5.83 | -0.68 to -0.18 |
| 125 | 305 | 305 | 8 | 5.27 4.25 10.95 -4.60 66.9% 10.40 | 6.07 5.69 12.09 4.26 40.0% 9.00 | -1.50 to -0.09 |
| marshak | 537 | 309 | 8 | 1.14 0.71 1.76 0.02 81.0% 4.16 | 2.06 1.66 3.32 1.17 18.8% 1.74 | -1.04 to -0.81 |
| 145 | 359 | 285 | 8 | 4.63 3.72 9.98 -4.17 71.9% 9.87 | 3.97 3.43 7.96 1.31 63.2% 9.26 | +0.10 to +1.20 |
| 0-4 | 309 | 309 | 8 | 0.73 0.40 1.10 -0.15 91.9% 3.58 | 1.66 1.43 2.69 1.14 20.4% 1.51 | -1.05 to -0.82 |
| 4-8 | 463 | 463 | 8 | 3.41 1.66 7.91 -2.21 68.3% 7.50 | 3.38 2.46 7.35 1.16 40.0% 5.68 | -0.26 to +0.34 |
| 8+ | 429 | 429 | 8 | 4.85 3.87 10.25 -4.24 69.2% 10.19 | 5.38 4.80 10.72 3.53 47.1% 9.12 | -1.06 to +0.03 |

### walk · all tracks wide

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 1201 | 899 | 8 | 3.23 1.54 7.80 -2.41 91.8% 13.25 | 3.65 2.33 8.33 2.00 37.5% 5.83 | -0.68 to -0.18 |
| 125 | 305 | 305 | 8 | 5.27 4.25 10.95 -4.60 84.6% 16.40 | 6.07 5.69 12.09 4.26 40.0% 9.00 | -1.50 to -0.09 |
| marshak | 537 | 309 | 8 | 1.14 0.71 1.76 0.02 98.1% 9.71 | 2.06 1.66 3.32 1.17 18.8% 1.74 | -1.04 to -0.81 |
| 145 | 359 | 285 | 8 | 4.63 3.72 9.98 -4.17 88.6% 15.87 | 3.97 3.43 7.96 1.31 63.2% 9.26 | +0.10 to +1.20 |
| 0-4 | 309 | 309 | 8 | 0.73 0.40 1.10 -0.15 99.0% 8.79 | 1.66 1.43 2.69 1.14 20.4% 1.51 | -1.05 to -0.82 |
| 4-8 | 463 | 463 | 8 | 3.41 1.66 7.91 -2.21 92.4% 13.50 | 3.38 2.46 7.35 1.16 40.0% 5.68 | -0.26 to +0.34 |
| 8+ | 429 | 429 | 8 | 4.85 3.87 10.25 -4.24 86.0% 16.19 | 5.38 4.80 10.72 3.53 47.1% 9.12 | -1.06 to +0.03 |

### walk · dwell used

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 20 | 18 | 7 | 0.92 0.81 1.93 0.01 100.0% 9.52 | 7.65 7.27 8.90 7.65 10.0% 9.43 | -7.46 to -6.09 |
| 145 | 20 | 18 | 7 | 0.92 0.81 1.93 0.01 100.0% 9.52 | 7.65 7.27 8.90 7.65 10.0% 9.43 | -7.46 to -6.09 |
| 4-8 | 16 | 16 | 7 | 0.99 0.87 2.26 0.03 100.0% 9.57 | 7.74 7.51 10.89 7.74 6.2% 9.12 | -7.65 to -5.83 |
| 8+ | 4 | 4 | 3 | 0.65 0.66 1.22 -0.04 100.0% 9.28 | 7.29 6.94 8.72 7.29 25.0% 10.67 | -7.26 to -6.06 |

### walk · far

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 569 | 347 | 8 | 0.98 0.75 1.99 0.64 80.7% 4.58 | 2.36 1.80 4.12 2.26 18.8% 2.35 | -1.57 to -1.19 |
| 125 | 27 | 27 | 8 | 3.63 3.40 7.98 1.98 66.7% 9.73 | 10.34 9.22 17.92 10.34 11.1% 8.93 | -8.85 to -4.69 |
| marshak | 522 | 302 | 8 | 0.77 0.68 1.57 0.48 82.0% 4.12 | 1.74 1.63 3.12 1.63 19.5% 1.74 | -1.10 to -0.87 |
| 145 | 20 | 18 | 7 | 2.91 2.78 4.17 2.91 65.0% 9.52 | 7.65 7.27 8.90 7.65 10.0% 9.43 | -5.48 to -4.12 |
| 0-4 | 302 | 302 | 8 | 0.50 0.40 1.02 0.09 93.4% 3.56 | 1.50 1.43 2.63 1.37 20.5% 1.50 | -1.11 to -0.89 |
| 4-8 | 236 | 236 | 8 | 1.26 1.14 2.11 1.14 66.1% 5.21 | 2.46 2.12 4.20 2.38 17.4% 2.55 | -1.43 to -1.00 |
| 8+ | 31 | 31 | 8 | 3.56 3.04 5.76 2.12 67.7% 9.67 | 9.95 8.72 14.81 9.95 12.9% 9.15 | -8.19 to -4.58 |

### walk · far 80

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 569 | 347 | 8 | 0.98 0.75 1.99 0.64 71.9% 2.60 | 2.36 1.80 4.12 2.26 18.8% 2.35 | -1.57 to -1.19 |
| 125 | 27 | 27 | 8 | 3.63 3.40 7.98 1.98 25.9% 3.75 | 10.34 9.22 17.92 10.34 11.1% 8.93 | -8.85 to -4.69 |
| marshak | 522 | 302 | 8 | 0.77 0.68 1.57 0.48 76.2% 2.49 | 1.74 1.63 3.12 1.63 19.5% 1.74 | -1.10 to -0.87 |
| 145 | 20 | 18 | 7 | 2.91 2.78 4.17 2.91 20.0% 4.08 | 7.65 7.27 8.90 7.65 10.0% 9.43 | -5.48 to -4.12 |
| 0-4 | 302 | 302 | 8 | 0.50 0.40 1.02 0.09 76.8% 1.75 | 1.50 1.43 2.63 1.37 20.5% 1.50 | -1.11 to -0.89 |
| 4-8 | 236 | 236 | 8 | 1.26 1.14 2.11 1.14 72.0% 3.56 | 2.46 2.12 4.20 2.38 17.4% 2.55 | -1.43 to -1.00 |
| 8+ | 31 | 31 | 8 | 3.56 3.04 5.76 2.12 22.6% 3.62 | 9.95 8.72 14.81 9.95 12.9% 9.15 | -8.19 to -4.58 |

### walk · far gap

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 644 | 565 | 8 | 5.20 4.04 10.96 -5.02 68.3% 9.99 | 4.77 3.92 9.61 1.78 54.0% 8.87 | +0.02 to +0.86 |
| 125 | 280 | 280 | 8 | 5.42 4.32 11.22 -5.18 66.4% 10.44 | 5.65 5.19 10.98 3.67 42.9% 9.00 | -0.92 to +0.44 |
| marshak | 24 | 17 | 8 | 9.45 6.40 15.50 -9.45 37.5% 6.33 | 8.81 7.38 14.75 -8.65 12.5% 1.91 | +0.03 to +1.20 |
| 145 | 340 | 268 | 8 | 4.72 3.76 10.01 -4.57 72.1% 9.88 | 3.77 3.10 7.53 0.96 66.2% 9.25 | +0.41 to +1.48 |
| 0-4 | 8 | 8 | 5 | 9.43 3.97 40.69 -9.43 37.5% 4.33 | 7.87 1.92 38.40 -7.52 12.5% 2.13 | +0.91 to +2.12 |
| 4-8 | 236 | 236 | 8 | 5.50 4.17 11.70 -5.41 68.2% 9.81 | 4.25 3.27 8.90 -0.03 62.7% 8.70 | +0.73 to +1.77 |
| 8+ | 400 | 400 | 8 | 4.94 3.93 10.34 -4.70 69.0% 10.21 | 5.02 4.42 9.80 3.03 49.8% 9.11 | -0.62 to +0.46 |

### walk · far gap wide

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 644 | 565 | 8 | 5.20 4.04 10.96 -5.02 85.1% 15.98 | 4.77 3.92 9.61 1.78 54.0% 8.87 | +0.02 to +0.86 |
| 125 | 280 | 280 | 8 | 5.42 4.32 11.22 -5.18 83.9% 16.44 | 5.65 5.19 10.98 3.67 42.9% 9.00 | -0.92 to +0.44 |
| marshak | 24 | 17 | 8 | 9.45 6.40 15.50 -9.45 58.3% 12.03 | 8.81 7.38 14.75 -8.65 12.5% 1.91 | +0.03 to +1.20 |
| 145 | 340 | 268 | 8 | 4.72 3.76 10.01 -4.57 87.9% 15.88 | 3.77 3.10 7.53 0.96 66.2% 9.25 | +0.41 to +1.48 |
| 0-4 | 8 | 8 | 5 | 9.43 3.97 40.69 -9.43 62.5% 9.42 | 7.87 1.92 38.40 -7.52 12.5% 2.13 | +0.91 to +2.12 |
| 4-8 | 236 | 236 | 8 | 5.50 4.17 11.70 -5.41 85.2% 15.81 | 4.25 3.27 8.90 -0.03 62.7% 8.70 | +0.73 to +1.77 |
| 8+ | 400 | 400 | 8 | 4.94 3.93 10.34 -4.70 85.5% 16.21 | 5.02 4.42 9.80 3.03 49.8% 9.11 | -0.62 to +0.46 |

### walk · far wide

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 569 | 347 | 8 | 0.98 0.75 1.99 0.64 99.6% 10.16 | 2.36 1.80 4.12 2.26 18.8% 2.35 | -1.57 to -1.19 |
| 125 | 27 | 27 | 8 | 3.63 3.40 7.98 1.98 92.6% 15.73 | 10.34 9.22 17.92 10.34 11.1% 8.93 | -8.85 to -4.69 |
| marshak | 522 | 302 | 8 | 0.77 0.68 1.57 0.48 100.0% 9.66 | 1.74 1.63 3.12 1.63 19.5% 1.74 | -1.10 to -0.87 |
| 145 | 20 | 18 | 7 | 2.91 2.78 4.17 2.91 100.0% 15.52 | 7.65 7.27 8.90 7.65 10.0% 9.43 | -5.48 to -4.12 |
| 0-4 | 302 | 302 | 8 | 0.50 0.40 1.02 0.09 100.0% 8.76 | 1.50 1.43 2.63 1.37 20.5% 1.50 | -1.11 to -0.89 |
| 4-8 | 236 | 236 | 8 | 1.26 1.14 2.11 1.14 100.0% 11.21 | 2.46 2.12 4.20 2.38 17.4% 2.55 | -1.43 to -1.00 |
| 8+ | 31 | 31 | 8 | 3.56 3.04 5.76 2.12 93.5% 15.67 | 9.95 8.72 14.81 9.95 12.9% 9.15 | -8.19 to -4.58 |

### walk · issued

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 2128 | 1444 | 8 | 0.96 0.68 2.18 -0.14 89.5% 4.25 | 2.13 1.78 4.13 1.95 37.0% 3.44 | -1.27 to -1.07 |
| 125 | 637 | 306 | 8 | 1.17 0.91 2.53 -0.21 85.4% 4.26 | 2.69 2.27 4.97 2.59 27.3% 3.04 | -1.74 to -1.30 |
| 135 | 292 | 292 | 8 | 0.43 0.28 0.88 -0.14 88.4% 1.68 | 1.57 1.43 2.56 1.42 15.4% 1.42 | -1.25 to -1.04 |
| marshak | 816 | 536 | 8 | 1.03 0.73 2.31 -0.26 91.3% 4.88 | 1.94 1.68 3.96 1.69 39.0% 3.38 | -1.06 to -0.75 |
| 145 | 383 | 310 | 8 | 0.89 0.58 2.04 0.24 93.5% 4.81 | 2.04 1.69 3.30 1.85 65.3% 5.77 | -1.36 to -0.94 |
| 0-4 | 1444 | 1444 | 8 | 0.82 0.56 1.83 -0.34 90.5% 3.89 | 1.75 1.46 3.47 1.59 36.8% 2.95 | -1.02 to -0.84 |
| 4-8 | 651 | 651 | 8 | 1.18 0.93 2.38 0.15 89.7% 4.98 | 2.87 2.52 5.11 2.64 37.5% 4.46 | -1.86 to -1.51 |
| 8+ | 33 | 33 | 8 | 2.82 2.87 4.00 2.82 42.4% 5.17 | 4.14 3.28 8.11 4.00 36.4% 4.91 | -2.46 to -0.30 |

### walk · near

Paired against speed on 2128 rows, Δ MAE -0.483 min (95% CI -0.54 to -0.43).

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 2128 | 1444 | 8 | 0.96 0.68 2.18 -0.14 89.5% 4.25 | 2.13 1.78 4.13 1.95 37.0% 3.44 | -1.27 to -1.07 |
| 125 | 637 | 306 | 8 | 1.17 0.91 2.53 -0.21 85.4% 4.26 | 2.69 2.27 4.97 2.59 27.3% 3.04 | -1.74 to -1.30 |
| 135 | 292 | 292 | 8 | 0.43 0.28 0.88 -0.14 88.4% 1.68 | 1.57 1.43 2.56 1.42 15.4% 1.42 | -1.25 to -1.04 |
| marshak | 816 | 536 | 8 | 1.03 0.73 2.31 -0.26 91.3% 4.88 | 1.94 1.68 3.96 1.69 39.0% 3.38 | -1.06 to -0.75 |
| 145 | 383 | 310 | 8 | 0.89 0.58 2.04 0.24 93.5% 4.81 | 2.04 1.69 3.30 1.85 65.3% 5.77 | -1.36 to -0.94 |
| 0-4 | 1444 | 1444 | 8 | 0.82 0.56 1.83 -0.34 90.5% 3.89 | 1.75 1.46 3.47 1.59 36.8% 2.95 | -1.02 to -0.84 |
| 4-8 | 651 | 651 | 8 | 1.18 0.93 2.38 0.15 89.7% 4.98 | 2.87 2.52 5.11 2.64 37.5% 4.46 | -1.86 to -1.51 |
| 8+ | 33 | 33 | 8 | 2.82 2.87 4.00 2.82 42.4% 5.17 | 4.14 3.28 8.11 4.00 36.4% 4.91 | -2.46 to -0.30 |

### walk · near 80

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 2128 | 1444 | 8 | 0.96 0.68 2.18 -0.14 80.9% 2.95 | 2.13 1.78 4.13 1.95 37.0% 3.44 | -1.27 to -1.07 |
| 125 | 637 | 306 | 8 | 1.17 0.91 2.53 -0.21 74.3% 3.42 | 2.69 2.27 4.97 2.59 27.3% 3.04 | -1.74 to -1.30 |
| 135 | 292 | 292 | 8 | 0.43 0.28 0.88 -0.14 94.2% 2.26 | 1.57 1.43 2.56 1.42 15.4% 1.42 | -1.25 to -1.04 |
| marshak | 816 | 536 | 8 | 1.03 0.73 2.31 -0.26 81.5% 2.90 | 1.94 1.68 3.96 1.69 39.0% 3.38 | -1.06 to -0.75 |
| 145 | 383 | 310 | 8 | 0.89 0.58 2.04 0.24 80.4% 2.83 | 2.04 1.69 3.30 1.85 65.3% 5.77 | -1.36 to -0.94 |
| 0-4 | 1444 | 1444 | 8 | 0.82 0.56 1.83 -0.34 81.3% 2.47 | 1.75 1.46 3.47 1.59 36.8% 2.95 | -1.02 to -0.84 |
| 4-8 | 651 | 651 | 8 | 1.18 0.93 2.38 0.15 83.4% 3.99 | 2.87 2.52 5.11 2.64 37.5% 4.46 | -1.86 to -1.51 |
| 8+ | 33 | 33 | 8 | 2.82 2.87 4.00 2.82 12.1% 3.37 | 4.14 3.28 8.11 4.00 36.4% 4.91 | -2.46 to -0.30 |

### walk · near gap

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 249 | 205 | 8 | 20.12 13.43 40.34 -20.11 9.2% 4.04 | 18.48 9.01 40.30 -17.17 26.5% 4.07 | +1.28 to +2.02 |
| 125 | 18 | 12 | 7 | 12.90 4.63 35.22 -12.90 22.2% 4.05 | 12.29 3.89 30.86 -9.66 16.7% 2.94 | -0.94 to +2.07 |
| 135 | 5 | 5 | 3 | 28.00 36.14 42.04 -28.00 0.0% 1.17 | 26.95 34.86 41.68 -26.95 0.0% 0.95 | +0.43 to +1.86 |
| marshak | 38 | 22 | 8 | 6.75 4.28 14.56 -6.72 42.1% 5.70 | 5.36 2.95 11.27 -4.36 39.5% 4.59 | +0.59 to +2.16 |
| 145 | 188 | 166 | 8 | 23.30 30.84 41.55 -23.30 1.6% 3.78 | 21.50 30.90 41.46 -20.22 25.5% 4.15 | +1.36 to +2.28 |
| 0-4 | 170 | 170 | 8 | 26.08 33.33 41.59 -26.08 4.7% 3.61 | 24.91 32.83 41.60 -24.26 15.9% 2.65 | +0.77 to +1.56 |
| 4-8 | 78 | 78 | 8 | 6.98 6.35 14.20 -6.97 19.2% 4.97 | 4.30 3.45 9.13 -1.56 50.0% 7.14 | +1.78 to +3.48 |
| 8+ | 1 | 1 | 1 | 31.50 31.50 31.50 -31.50 0.0% 5.25 | 30.75 30.75 30.75 -30.75 0.0% 4.83 | – |

### walk · segment

Paired against far on 569 rows, Δ MAE -0.073 min (95% CI -0.12 to -0.04).

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 569 | 347 | 8 | 0.91 0.72 1.80 0.56 82.8% 4.58 | 2.36 1.80 4.12 2.26 18.8% 2.35 | -1.66 to -1.26 |
| 125 | 27 | 27 | 8 | 3.43 2.86 7.14 2.13 81.5% 9.73 | 10.34 9.22 17.92 10.34 11.1% 8.93 | -8.89 to -4.96 |
| marshak | 522 | 302 | 8 | 0.78 0.69 1.58 0.50 82.2% 4.12 | 1.74 1.63 3.12 1.63 19.5% 1.74 | -1.09 to -0.87 |
| 145 | 20 | 18 | 7 | 0.92 0.81 1.93 0.01 100.0% 9.52 | 7.65 7.27 8.90 7.65 10.0% 9.43 | -7.46 to -6.09 |
| 0-4 | 302 | 302 | 8 | 0.50 0.38 1.05 0.11 93.0% 3.56 | 1.50 1.43 2.63 1.37 20.5% 1.50 | -1.11 to -0.89 |
| 4-8 | 236 | 236 | 8 | 1.15 1.11 1.95 0.96 69.5% 5.21 | 2.46 2.12 4.20 2.38 17.4% 2.55 | -1.59 to -1.08 |
| 8+ | 31 | 31 | 8 | 3.07 2.84 6.22 1.85 83.9% 9.67 | 9.95 8.72 14.81 9.95 12.9% 9.15 | -8.57 to -5.21 |

### walk · speed

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 2128 | 1444 | 8 | 1.45 1.33 2.83 1.08 67.5% 4.91 | 2.13 1.78 4.13 1.95 37.0% 3.44 | -0.77 to -0.60 |
| 125 | 637 | 306 | 8 | 1.55 1.26 3.21 1.21 78.5% 6.83 | 2.69 2.27 4.97 2.59 27.3% 3.04 | -1.33 to -0.92 |
| 135 | 292 | 292 | 8 | 1.50 1.57 2.03 1.40 34.2% 2.68 | 1.57 1.43 2.56 1.42 15.4% 1.42 | -0.16 to +0.02 |
| marshak | 816 | 536 | 8 | 1.00 0.58 2.27 0.43 80.8% 3.58 | 1.94 1.68 3.96 1.69 39.0% 3.38 | -1.06 to -0.82 |
| 145 | 383 | 310 | 8 | 2.17 2.05 3.60 2.00 46.2% 6.28 | 2.04 1.69 3.30 1.85 65.3% 5.77 | -0.09 to +0.32 |
| 0-4 | 1444 | 1444 | 8 | 1.15 1.08 2.23 0.75 65.7% 4.02 | 1.75 1.46 3.47 1.59 36.8% 2.95 | -0.69 to -0.52 |
| 4-8 | 651 | 651 | 8 | 1.95 1.91 3.65 1.65 72.0% 6.72 | 2.87 2.52 5.11 2.64 37.5% 4.46 | -1.08 to -0.77 |
| 8+ | 33 | 33 | 8 | 4.18 4.19 5.32 4.18 54.5% 8.57 | 4.14 3.28 8.11 4.00 36.4% 4.91 | -1.08 to +1.08 |

walk · stale attempts = 11.

### walk · weekday used

| Slice | n | Events | Days | Model | Student | Δ MAE 95% CI |
|---|---:|---:|---:|---|---|---|
| all | 456 | 265 | 8 | 0.75 0.67 1.54 0.46 84.2% 3.89 | 1.82 1.77 3.15 1.72 16.2% 1.75 | -1.21 to -0.95 |
| marshak | 456 | 265 | 8 | 0.75 0.67 1.54 0.46 84.2% 3.89 | 1.82 1.77 3.15 1.72 16.2% 1.75 | -1.21 to -0.95 |
| 0-4 | 265 | 265 | 8 | 0.49 0.35 1.06 0.09 94.0% 3.35 | 1.57 1.51 2.71 1.45 18.1% 1.51 | -1.20 to -0.96 |
| 4-8 | 191 | 191 | 8 | 1.11 1.07 1.87 0.98 70.7% 4.64 | 2.17 2.11 3.58 2.09 13.6% 2.09 | -1.26 to -0.87 |
| 8+ | 0 | – | – | – | – | – |
