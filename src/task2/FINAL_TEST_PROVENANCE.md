# Task 2 v3 Final-Test Audit Supplement

This supplement records compact audit metadata that is too detailed for the
main result table. It was assembled from the frozen records and receipt after
the one-shot evaluation; no labels were reopened and no predictions or scores
were recomputed. The historical test is separate from the planned live period
of 2026-09-26 through 2026-10-25.

## Provenance

- Base Git commit: `122217cf226680e43739640dc38d74472b98088b`
- Configuration SHA-256: `e2068366467a6591730e0c5d0d1b89279068a8f4c223bb88ca70411fa74ac1b6`
- Post-run frozen-protocol SHA-256: `9b390aecd4b97f42e1e97e25b877fb8b26b9cbc0521d03f91ca5d83763d69eec`
- Post-run verified split manifest SHA-256: `b880bb3bc08a075825566f2f6091063e2e0c0f6d201f880b323240a3e3291bfa`
- Receipt-recorded materialized test file SHA-256: `1edbdd25a1a55c13b4ab8965693585c19747584a5d7f62aaed8edbfcc0e75f99`
- Receipt-recorded semantic test-row SHA-256: `fcbd32871ed8daf09e58044e2a839838fe91f6d85471ed66e51c3e505bf7da55`
- Post-run verified KBANK source-master SHA-256: `c812b9f4d6ffab5949dbc3034d0f413cff4a85f7629a6716230efcabd8fc4db6`
- Post-run verified ADVANC source-master SHA-256: `25598d49aa6d3bc8cda2aa9aec5e3b0da6ee6f22e7cde8476195f33953057a12`

The evaluator ran from a dirty working tree based on the commit above. The
exact pre-evaluation source-tree hash was not captured, so the commit alone is
not a complete code provenance identifier. This limitation was discovered in
post-run review. The implementation now records dirty state, executed source
file hashes, manifest hash, and raw-source hashes for future runs.

The original evaluation also completed before the fail-closed consumed marker
was implemented. A retroactive marker now prevents any further scoring, but it
cannot prove that the holdout was claimed before the original label access.

## Frozen candidates

| Symbol | Model | Threshold | Seeds | Selected features | Parameters |
|---|---|---:|---|---|---|
| ADVANC | HistGradientBoosting | 0.94 | 42, 43, 44 | `r20`, `gap`, `gap_atr`, `r_open_to_cutoff` | `learning_rate=0.0540723`; `max_iter=187`; `max_leaf_nodes=41`; `max_depth=7`; `min_samples_leaf=42`; `l2_regularization=2.49871e-05`; `max_features=0.9` |
| ADVANC | L2 Logistic Regression | 0.66 | 42 | `gap_atr`, `r_open_to_cutoff`, `vwap_drift` | `C=49.9331`; `class_weight=None`; `max_iter=2000` |
| ADVANC | MLP | 0.51 | 42, 43, 44 | `dist_sma20`, `rsi14`, `gap`, `gap_atr`, `gap_rv_ratio`, `r_open_to_cutoff`, `vwap_drift` | `lr=0.000789542`; `weight_decay=6.73653e-05`; `batch_size=32`; `dropout=0.191141`; `hidden_units=64`; `max_epochs=200`; `patience=20`; `focal_gamma=2.0` |
| KBANK | HistGradientBoosting | 0.90 | 42, 43, 44 | `r1`, `r2`, `r5`, `r20`, `dist_sma20`, `rv5`, `vol_z20`, `vol_trend5`, `gap`, `gap_atr`, `gap_rv_ratio`, `r_open_to_cutoff`, `vwap_drift` | `learning_rate=0.139454`; `max_iter=256`; `max_leaf_nodes=23`; `max_depth=3`; `min_samples_leaf=14`; `l2_regularization=0.000429401`; `max_features=0.9` |
| KBANK | L2 Logistic Regression | 0.49 | 42 | `gap_rv_ratio`, `r_open_to_cutoff`, `vwap_drift` | `C=0.984674`; `class_weight=None`; `max_iter=2000` |
| KBANK | MLP | 0.55 | 42, 43, 44 | `gap_atr`, `gap_rv_ratio`, `r_open_to_cutoff`, `vwap_drift` | `lr=0.00220137`; `weight_decay=0.000228054`; `batch_size=128`; `dropout=0.221876`; `hidden_units=64`; `max_epochs=200`; `patience=20`; `focal_gamma=2.0` |

The MLP scheduler settings were `enabled=true`, `t_0=10`, `t_mult=2`, and
`eta_min=0.0` for both symbols.

## Frozen artifact hashes

| Symbol | Model | Development-record SHA-256 | Model-bundle SHA-256 |
|---|---|---|---|
| ADVANC | HistGradientBoosting | `bf5af239dd7fd079895299bab7897e132c9202259da0097d2e3c53b4da6cbc63` | `5e89eaf369803f74dc706694e46c1ef437d892622d75f609ab9997f16cd990ef` |
| ADVANC | L2 Logistic Regression | `bcca912e122fc7617e86d65458efea20d5e26bbcfd3039a96cc5bea1d41e819c` | `13d44cdc3c62f5c656b0c5cedc872d55a0e346d2251157fc44e1d84aa7445d2c` |
| ADVANC | MLP | `ab71009897bddb46b2dfcf520b99b1beaeab7f569afd18230ce0579de5cdd1e3` | `1ebd0999c56f77fa023425bccf6198a760aa9557d0d8945b91f404efae6dc432` |
| KBANK | HistGradientBoosting | `278c08ec59d69eb0401e165a56febaa7289f08531a7bbc3a2e822e1f184aa3d4` | `85227697a5754790cd6fafef807c75794127b61076207581c688f1922dec4766` |
| KBANK | L2 Logistic Regression | `b648d1f182d3c54f62fe31c42bc52240144f5aa63f31eb2ee62363e2def0979b` | `330ee3772b43194e61582ad221a1790411b81f96b70948a5292c2c2487dbb1e0` |
| KBANK | MLP | `cd3a1bd93789f995f73d50ae224740124b7b40f77f05cdb046487ca4d22dd37f` | `3e7104bd844b57f7d615c17ddb4cbebcf08949b12f2f924475d333f18189edb2` |

## Per-class test metrics

| Symbol | Model | Precision Down | Recall Down | Precision Up | Recall Up |
|---|---|---:|---:|---:|---:|
| ADVANC | HistGradientBoosting | 0.8543 | 0.8995 | 0.8643 | 0.8067 |
| ADVANC | L2 Logistic Regression | 0.8325 | 0.9206 | 0.8846 | 0.7667 |
| ADVANC | MLP | 0.8715 | 0.8254 | 0.7938 | 0.8467 |
| KBANK | HistGradientBoosting | 0.9394 | 0.8516 | 0.8457 | 0.9367 |
| KBANK | L2 Logistic Regression | 1.0000 | 0.4011 | 0.5918 | 1.0000 |
| KBANK | MLP | 0.9438 | 0.8297 | 0.8278 | 0.9430 |
