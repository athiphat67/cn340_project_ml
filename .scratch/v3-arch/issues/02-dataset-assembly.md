# 02: Dataset assembly seam — features, target, VWAP, sample weights

**Type:** task
**Status:** ready-for-agent

**What to build:** the end-to-end behavior this ticket makes work, from the user's perspective:
given the 30m train/valid splits, assemble a per-symbol modeling dataset with one row per trading
day — features built only from bars up to the 16:00 cutoff, a leakage-safe cross-day target, a
per-day VWAP, and a sample-weight column — shared by training, reporting, and prediction.

**Blocked by:** #01 (v3 data foundation — 30m splits).

- [ ] 30m schema validation accepts the valid session grid (09:30–12:00, 14:00–16:00) and rejects
      lunch-break bars.
- [ ] One cumulative VWAP per trading day (over bars up to the cutoff) is injected into the combined
      splits frame.
- [ ] The cross-day target `close(day, 16:30) > close(prev_day, 16:30)` → Up(1) else Down(0) is
      computed on the combined train+valid frame so boundary rows see history; first row per symbol
      is NaN and dropped via complete cases.
- [ ] Features use only bars at/before the 16:00 cutoff; the 16:00–16:30 bar (the 16:30 target) is
      never a feature.
- [ ] The 13 grouped v2 features are recomputed from the 16:00 cutoff close, plus the two new Zone-B
      features `r_open_to_cutoff` and `vwap_drift`.
- [ ] A non-feature `sample_weight` column is produced as `abs(return) * exp(-lambda * (T - t))`.
- [ ] GRU windows stay Zone-A safe and never reach the target row; sample weights align with target rows.
- [ ] A leakage gate (feature-vs-label correlation / separation / train-vs-holdout drift) passes on
      the assembled dataset.
- [ ] The scaler is a train-only-fitted QuantileTransformer(normal); no scaling leak into validation.