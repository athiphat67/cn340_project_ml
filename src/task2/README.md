# Task 2 — Up/Not Up Classification

งานนี้ใช้ทำนายว่าราคาปิดของวันเป้าหมายจะสูงกว่าราคาปิดของวันซื้อขายก่อนหน้าหรือไม่

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา binary classification
- ใช้ official raw closing price หน่วยบาท
- สร้าง prediction เวลา `15:45` และต้องเสร็จก่อน `16:00` ตาม `Asia/Bangkok`

## นิยาม target

```text
raw close วันนี้ > raw close วันซื้อขายก่อนหน้า  → Up
raw close วันนี้ ≤ raw close วันซื้อขายก่อนหน้า → Not Up
```

วันซื้อขายก่อนหน้าต้องอ้างอิงปฏิทิน SET วันหยุดและวันหยุดสุดสัปดาห์ไม่ใช่แถวอ้างอิง

## การประเมินผล

รายงาน Accuracy, F1-score, confusion matrix และผลแยกตามช่วงเวลา หาก class ไม่สมดุลควรพิจารณา balanced accuracy เพิ่ม

การแบ่ง train/validation/test ต้องเรียงตามเวลาเพื่อป้องกัน data leakage

## Backward feature selection (RFE)

v3 pipeline รองรับการเลือกฟีเจอร์แบบถอยหลัง (เริ่มจากฟีเจอร์ครบชุด แล้วค่อย ๆ ตัดออก):

- ตั้งค่าผ่าน `features.selection` ใน `v3_arch/config_task2_v3.yaml` (เปิดใช้เมื่อ `enabled: true`) ทำงานแยกตาม (symbol, model)
- แต่ละรอบตัดฟีเจอร์ที่มีน้ำหนักต่ำสุดออก โดยจัดอันดับด้วย Logistic Regression ที่ fit เฉพาะ data train (`weighted_ranking: true` จะใช้ sample weight) แล้วประเมิน candidate subset ด้วยโมเดลจริง (MLP หรือ GRU) ตัวเดียว seed เดียว ไม่ใช้ weight บน validation ด้วย balanced accuracy ที่ threshold คงที่ 0.5
- เลือก subset ที่มีคะแนนดีที่สุด และถ้าคะแนนเสมอกันจะเลือก subset ที่เล็กกว่า (`adopt-if->=`); เลือกจากคะแนนสูงสุดเท่าที่เคยพบตลอดการสแกน หยุดที่ `min_features` (ค่าเริ่มต้น 3)
- ใช้ train/valid ตามลำดับเวลาโดยไม่แตะ test split
- ผลลัพธ์ถูกแคชไว้ใน `reports_dir/feature_selection_{symbol}_{model}.json`; แคชจะใช้ซ้ำได้เมื่อสัญญาณของ config ที่เกี่ยวข้องเปลี่ยนไปเท่านั้น — การแก้ features/training/model_cfg/preprocessing/data, การ refresh ไฟล์ split, device หรือการเปลี่ยน symbol/model จะทำให้ต้องคำนวณใหม่ (เปิด `cache: false` เพื่อไม่ให้อ่านหรือเขียนแคชเลย)
- เมื่อเปิดใช้ selection (รันด้วย `config_task2_v3_fsel.yaml` ที่มี `features.selection.enabled: true` อยู่ใน v3_arch) รอบสุดท้าย (train ensemble แบบ weighted + threshold sweep) จะรันบน subset ที่เลือก และบันทึก `n_features`, `selection_method` ลง leaderboard

## Three-model expanding-window comparison

The leakage-audited comparison evaluates the v3 MLP, L2 Logistic Regression,
and HistGradientBoosting separately for KBANK and ADVANC. Logistic Regression
lives in `logreg_arch/`; HistGradientBoosting lives in `histgb_arch/`. Both use
the v3 data, feature, target, weighting, and evaluation contracts.

Run the structural cutoff and target-alignment audit first:

```powershell
python -m v3_arch.run_leakage_audit --symbol KBANK
python -m v3_arch.run_leakage_audit --symbol ADVANC
```

Run one candidate, including backward feature selection, 50 Optuna trials,
three expanding folds, diagnostic controls, and final development refitting:

```powershell
python -m v3_arch.comparison --symbol KBANK --model logreg
```

Run all six symbol/model combinations and generate the combined report:

```powershell
python -m v3_arch.run_comparison
```

Regenerate only the Markdown and CSV summaries from the six existing JSON
records, without retraining:

```powershell
python -m v3_arch.run_comparison --report-only
```

Run these commands from `src/task2` (from the repository root, use
`Push-Location src/task2` first). The MLP JSON records and combined summaries
are written under `v3_arch/reports`; Logistic Regression records are under
`logreg_arch/reports`; HistGradientBoosting records are under
`histgb_arch/reports`. Final development bundles use the matching package's
`artifacts` directory. Generated JSON records and bundles remain local; the
combined Markdown/CSV summary and structural-audit Markdown files are kept for
review.

The folds train on the original 70% split and then grow through three disjoint
5% development-validation blocks. Inner chronological validation selects
features, hyperparameters, thresholds, and MLP epoch counts. The final 15% of
the master history is not evaluated by this workflow.

## Final historical test (consumed 2026-09-12)

The v3 historical holdout has now been evaluated once. Its fixed boundaries are
2025-03-26 through 2026-08-28 for KBANK and 2025-03-27 through 2026-08-28 for
ADVANC. Two incomplete sessions (2025-03-28 and 2025-04-02) were rejected for
each symbol without shifting the boundaries, leaving 340 KBANK and 339 ADVANC
scored days. These boundaries and the separate live period are frozen in
`v3_arch/final_test_protocol.json`.

The development workflow compares MLP, L2 Logistic Regression, and
HistGradientBoosting. It selects features, hyperparameters, and thresholds only
from chronological development data; the threshold sweep is 0.01 through 0.99
in 0.01 steps. The final evaluator preserves the validation-selected winner,
scores all six frozen symbol/model combinations, compares the winners with the
development-majority and previous-direction baselines, and reports a 95%
moving-block-bootstrap interval using five-day blocks and 10,000 iterations.

The report is [`FINAL_TEST_REPORT.md`](FINAL_TEST_REPORT.md), with parameters,
artifact hashes, and per-class metrics in
[`FINAL_TEST_PROVENANCE.md`](FINAL_TEST_PROVENANCE.md). Local predictions
and the receipt plus durable consumed marker are written under
`v3_arch/predictions/` and
`v3_arch/reports/`; these generated audit artifacts are intentionally ignored by
Git. Verify their hashes without rescoring:

```powershell
python -m v3_arch.run_final_test --verify-existing
```

Do not run the evaluator again or use the descriptive test ranking to replace a
development winner. Any model, preprocessing, feature, target, threshold, or
evaluation change retires this holdout from final-test status.

## Next-session open-to-close target (`next_day_arch` and all CNN workflows)

The separate [`next_day_arch/`](next_day_arch/) package now defaults to
`Up(d) = final_close(d+1) > open(d+1)`, with ties mapping to Not Up. Predictions keep
the 16:00 cutoff and completed bars through 15:30. It reuses the v3 15-feature
construction, adds lagged 3- to 60-session official-close and peer-stock candidates, and compares
the same three model families without changing the consumed v3 same-day
workflow.

The comparison preserves the same 70% train, 15% validation, and
15% historical-test protocol as v3. All model decisions use the first 85%
through eight purged expanding development windows; the final 15% is scored
only after specifications are frozen. Outcome dates are the next observed trading session after prediction dates;
existing split boundaries remain fixed. Logistic Regression tunes scaling and
regularization, performs development-only backward elimination, and calibrates its threshold to the
median training score from the same fitted model.

The archived next-session results used a different target and do not apply to
the corrected next-session open-to-close experiment. Under that old target, Logistic Regression won for both
symbols. KBANK used four 20- to 60-session regime features, with 0.5479 mean
and 0.5058 worst development balanced accuracy, and scored 0.5392 on the
descriptive historical test. ADVANC used two own-stock and two lagged KBANK
peer features, with 0.5482 mean and 0.5324 worst development balanced accuracy,
but scored 0.4929 on test. KBANK was therefore a paper-trading candidate under
the old target; ADVANC was `no_trade`. These gates
are not transferred to the corrected target. Neither is eligible for live
orders until unseen forward and cost/slippage validation succeeds.

Run implementation verification from `src/task2`:

```powershell
python -B -m pytest next_day_arch/tests -q -p no:cacheprovider
```

See [`next_day_arch/README.md`](next_day_arch/README.md) for full campaign
commands, the target contract, separate artifact locations and interpretation
limits. Latest-day inference refits exclude that day's closing outcome. Legacy
helper defaults remain available for archived reproduction; all active CNN
configurations explicitly select the corrected target. New
next-session open-to-close model scores require a separate fresh training/evaluation campaign.

The corrected target is also used by `cnn_arch`, `spectral_v2_arch`, and
`paper_cnn_arch`. Neural training uses CUDA by default. Model architectures,
feature representations, cutoff, split boundaries, and trial budgets stay fixed.
The prior same-day results are archived and cannot be reused for the new target.
The spectral workflow requires a newly trained, target-matched residual CNN
reference; old reference labels and bundles are rejected. CNN evaluation remains
development-only, without historical-test scoring.

## After-close next-session morning campaign

The separate [morning campaign](noon_arch/README.md) predicts whether the next
observed trading session's 12:29 close exceeds its first eligible morning open.
Prediction uses the entire completed current session, including closing records;
tomorrow's prices are labels only. Strict source-derived targets are shared by
MLP, Logistic Regression, HistGradientBoosting, Tatane CNN and Proposed CNN at
30, 15, 10, 5 and 1 minutes, with independent tuning at every duration and fixed
trading-time lookbacks. Selection uses mean development balanced accuracy,
then mean accuracy and stability. Existing experiments remain separate and
historical-test scoring is outside this campaign.

## Dual-metric morning CNN experiments

The separate [dual-metric campaign](dual_metric_arch/README.md) compares original
Tatane/Proposed CNNs, smaller Tatane heads, a causal temporal CNN and explicit
CNN/tabular probability blends. It keeps the after-close morning target and
fixed outer dates, but selects exact frozen ensembles and decisions against
both balanced accuracy and ordinary accuracy. Matching-input Logistic Regression
receives comparable decision selection; original references remain visible.
Execution completion, descriptive performance passes and independent confirmation
are distinct. Historical-test scoring and deployment remain outside the campaign.
