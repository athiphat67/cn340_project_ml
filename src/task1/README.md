# Task 1 — Even/Odd Stock Price Classification

## Current status — V10 coursework choice (2026-10-23)

The user selected [preopen_spectrogram_v10](preopen_spectrogram_v10/README.md)
for coursework: ADVANC `m1_no_parity` (54.50%) and KBANK `prior_m1` (56.00%).
These are fixed-candidate chronological OOF results on 400 Development dates per
stock, not independent Test scores or scores from the final refit's training data.
Read the [Thai final report](preopen_spectrogram_v10/FINAL_REPORT_TH.md) and
[handoff / PowerShell guide](preopen_spectrogram_v10/COURSEWORK_HANDOFF_TH.md)
for the selected files, private artifacts, model inspection and explicit Git whitelist.

The coursework choice does not rewrite the 2026-10-22 frozen research decision:
both stocks qualified only 3/4 folds, primary selected Accuracy=null, no statistical
or live promotion. ADVANC's reduced mean Train–Validation gap comes with lower Odd
recall and an all-Even final fold. KBANK's chosen control is not width2, which
answered Even throughout 400 days. Verification PASS does not prove zero
overfitting or zero leakage. Same integer-baht target, strict pre-08:30 cutoff and
chronological Development protocol; sealed Test remains excluded.
Raw MT5 timezone is assumed Thai with user approval, not independently verified:
**PROVISIONAL / NOT LIVE**. Original [V10 results](preopen_spectrogram_v10/RESULTS_TH.md),
[V9 fusion research](preopen_spectrogram_v9/README.md) and
[V7 research](preopen_spectrogram_v7/README.md) remain unchanged historical evidence.
V7 is no longer the coursework choice. The historical `submission/` package below
has a different contract and is not a replacement for this assignment.

## Pre-open V3 — integer-baht target, approved 2026-10-16

For the newly agreed assignment, start with [preopen_v3/README.md](preopen_v3/README.md).
The target is **`floor(raw official same-day closing price in baht) % 2`**:
150.25 is Even, 151.50 is Odd and 506 is Even. Predictions must finish strictly
before **08:30 Asia/Bangkok** on the target date, using only already available
information. V3 recomputes all parity histories using this definition, uses
official previous-session daily OHLCV, and evaluates prespecified feature groups
with nested chronological Development folds. The sealed boundary remains
2026-06-12. Historical publication timing is assumed, not independently proven.

This user-approved variant is isolated from the older tick-parity implementations
below. Their target definitions, scores, bundles and 15:45 contracts are historical
and do not describe preopen_v3. See the [Thai results](preopen_v3/RESULTS_TH.md)
for the current experiment and limitations.

## Coursework handoff — selected per symbol, 2026-09-10

Start with [submission/README.md](submission/README.md) for the frozen selection,
model refit command, 1m input contract, prediction API, and GitHub handoff.
ADVANC uses V3.4.1 history selection (historical workflow Accuracy 57.33%);
KBANK uses V3.10 soft-gated forests (57.00%), each on 300 Development dates.
The final refit produces Extra Trees for ADVANC and two forests with a soft gate
for KBANK, trained only through 2026-06-11. These are coursework choices from
repeated Development research, not statistically promoted models or sealed Test
results. The original NO-GO decisions remain valid. Both require the existing
47-feature profile with seven-symbol 1m context; daily-only input is insufficient.
The historical sections below are retained for reproducibility.

## Current research decision — V3.12–V3.15, 70% not reached

The latest consolidated status is in the
[Thai report](TASK1_STATUS_2026-09-09_V4_TH.md). V3.12 added 322 eligible early
official-label examples while preserving all 7,560 original feature rows,
then tested matched history extension and six-model chronological stacking.
Primary accuracies were 50.00%/52.67% and 53.33%/52.67% (ADVANC/KBANK).
V3.13 tested context-dependent weights against a matched intercept-only gate;
its accuracy was 52.67%/53.67%. V3.14 tested daily online expert updates
(best 51.67%/52.33%); V3.15 tested nearest historical analogues using aggregate
and ordered-minute paths (joint 46.33%/53.33%). V3 remains the reference at
54.67%/54.67%.
No model is promoted; these runs do not score sealed Test beginning 2026-06-12.
These are exploratory results after repeated development research, not a proof
that no other model could improve on the existing data.

Data-access correction: legacy V3 `_label_audit` full-reads the official master
before filtering dates, so earlier blanket claims that sealed rows were never
materialized are not supported by that code. This is distinct from a sealed
score being used in selection. V3.12 uses Arrow predicates before pandas and
does not call that legacy function. See the latest report for the audit trail.

V6 historical order-book research needs additional eligible data. Its parser,
recorder, intake gate, and verifier are ready, but the public sample has only
3 of the configured 500 dates. The 15:45 task admits only information available
by 15:45; same-day closing-auction fields belong to the separate later-cutoff
contract. See the [cutoff-specific data requirements](DATA_REQUIREMENTS_1545_TH.md).

## V6 in progress — SET Tick order-book microstructure

V6 now supports both historical EMAPI TagWire and current ITCH schemas, with
isolated 15:45, 16:00, and pre-close contracts. The official public sample
passes state-reconstruction checks, but training remains correctly blocked at
3/500 required dates. See [`orderbook_v6/README.md`](orderbook_v6/README.md).

## Previous decision: V5 complete — blocked on order-book data

V3–V5 have now tested parity-flip pooling, one-minute closing dynamics, and
10m/30m SET/SET50/sector context on the same locked 300 Development dates per
symbol. The best honest nested result remains V3 at **54.67% Accuracy for both
ADVANC and KBANK**. V4 scored 52.33%/53.00%; V5 scored 48.00%/47.33%.
The 70% target was not reached, the sealed Test beginning 2026-06-12 remains
untouched, and no model was promoted. Further OHLCV/context tuning on this
reused cohort is stopped. See the [Thai current-status report](TASK1_STATUS_2026-09-08_TH.md),
the [V5 experiment](context_fusion_v5/README.md), and the registered
order-book acquisition contract in `configs/task1_orderbook_v6_contract.yaml`.

## Latest research: pooled parity-flip V3 — no promotion

The newest controlled run is in [`pooled_flip_v3/`](pooled_flip_v3/README.md).
It uses seven-symbol one-minute data, predicts the parity flip from the 15:45
state, and performs scenario/model selection only inside chronological inner
folds. On the original locked 300 Development dates, the honest `nested_joint`
Accuracy is **54.67% for ADVANC and 54.67% for KBANK**. The 80% gate was not
reached; confidence intervals include zero and the sealed Test beginning
2026-06-12 remains untouched. See the [Thai results](pooled_flip_v3/RESULTS_TH.md)
and [historical order-book data status](pooled_flip_v3/HISTORICAL_DATA_STATUS.md).

## Latest research: controlled 1m/5m/10m — not promoted

งานล่าสุดแยกอยู่ใน [`minute_research/`](minute_research/README.md):
ใช้ข้อมูล 1m แหล่งเดียวสร้างทุกความละเอียด ล็อกวัน outer evaluation เดิม
และเลือก model/profile/history ภายใน training folds เท่านั้น โดยไม่เปิด sealed Test
ผลหลักได้ Accuracy ADVANC **48.00%**, KBANK **50.00%** ยังไม่เหนือ baseline
อย่างน่าเชื่อถือ จึงไม่แทนที่โมเดลเดิม ดู [สรุปผลภาษาไทย](minute_research/RESULTS_TH.md)
และ [ข้อมูลภายนอกที่ยังต้องได้มา](minute_research/EXTERNAL_DATA_REQUIREMENTS.md)
หัวข้อ V2 และ canonical run ด้านล่างเป็นประวัติของ pipeline เดิม ไม่ใช่ผลรอบนี้

## Current implementation: V2

Task 1 รุ่นที่ใช้สำหรับงานใหม่อยู่ใน [`v2/`](v2/) และออกแบบใหม่แยกจาก
legacy pipeline เดิม โดยมีจุดสำคัญดังนี้:

- ใช้ target เดิมตาม official SET tick parity แต่สร้าง feature บน continuous
  tick lattice, intraday activity, Bayesian transition, volume proxy และ
  cutoff-safe market context
- ใช้ Development `2021-01-04..<2026-06-12` จาก `setsmart_eod` แหล่งเดียว
- ใช้ nested expanding walk-forward, block bootstrap, paired block
  randomization และ Holm multiple-testing correction
- ลด feature ภายในทุก training fold ด้วย ANOVA F, mutual information หรือ
  L1 ranking โดยให้โมเดลรับเพียง 4–16 feature จาก candidate pool 74 ตัว
- รองรับการ blend probability กับ Poisson-parity baseline โดยเลือกน้ำหนักจาก
  inner folds เท่านั้น
- ตัด iterative candidate ที่ไม่ converge ออกจาก champion ranking
- ไม่มี code path สำหรับประเมิน sealed Test ใน training command
- มี prediction command ที่สร้าง feature ได้โดยไม่มี target-day close

เอกสารหลัก:

- [`TASK1_V2_DESIGN.md`](TASK1_V2_DESIGN.md) — สมการ เหตุผลของ feature และ protocol
- [`FINAL_REPORT_V2.md`](FINAL_REPORT_V2.md) — ผล canonical Development run
- [`v2/experiment.yaml`](v2/experiment.yaml) — original V3 contract
- [`v2/experiment_reduced.yaml`](v2/experiment_reduced.yaml) — fold-local feature reduction
- [`v2/experiment_reduced_blend.yaml`](v2/experiment_reduced_blend.yaml) — canonical reduced/blended contract

Canonical run ปัจจุบันคือ `task1-v2-feature-reduced-blend-nested-v2` ผล outer OOF ยังไม่พบ
ML candidate ที่เหนือ probabilistic parity baseline อย่างมีนัยสำคัญ และ
Test/Holdout ยังคงไม่ถูกเปิดประเมิน ส่วนหัวข้อด้านล่างเก็บ legacy workflow และ
ประวัติการทดลองเดิมไว้เพื่อ audit/reproduction ไม่ควรตีความเป็น V2 protocol
เว้นแต่ระบุไว้ชัดเจน

## 1. ภาพรวม

Task 1 คือการสร้างระบบ Machine Learning สำหรับจำแนกว่าราคาปิดของหุ้นมีลำดับตาม tick ของ SET เป็นเลขคู่หรือเลขคี่

รองรับหุ้น:

- `KBANK`
- `ADVANC`

ประเภทปัญหา:

- Binary Classification
- Class `Even`
- Class `Odd`

เป้าหมายของ Task 1 คือการสร้าง pipeline ที่ทำซ้ำได้ ตรวจสอบย้อนหลังได้ ป้องกัน data leakage และสามารถสร้าง prediction จากข้อมูลใหม่ได้

กระบวนการหลักคือ:

```text
Master Dataset
    ↓
ตรวจสอบข้อมูล
    ↓
สร้าง Target
    ↓
สร้าง Feature
    ↓
แบ่ง Train / Validation / Test
    ↓
Train Models
    ↓
ปรับ Hyperparameter
    ↓
ประเมินและเลือกโมเดล
    ↓
สร้าง Prediction
```

---

## 2. Data Contract ที่ใช้

Task 1 ใช้ข้อมูลจาก Master Dataset ที่ผ่านการตรวจสอบแล้ว โดยข้อมูลควรมี field อย่างน้อยดังนี้:

| Field | ความหมาย |
|---|---|
| `symbol` | `KBANK` หรือ `ADVANC` |
| `trade_date` | วันที่ซื้อขาย |
| `timestamp` | เวลา bar สำหรับข้อมูล intraday |
| `open` | ราคาเปิดแบบ raw |
| `high` | ราคาสูงสุดแบบ raw |
| `low` | ราคาต่ำสุดแบบ raw |
| `close` | ราคาปิดแบบ raw |
| `volume` | ปริมาณการซื้อขาย |
| `interval` | เช่น `1d` หรือ `30m` |
| `is_complete` | bar ปิดสมบูรณ์แล้วหรือไม่ |
| `retrieved_at` | เวลาที่ดึงข้อมูล |

### กฎการใช้ข้อมูล

- ใช้ raw/unadjusted price ตาม contract
- ใช้เฉพาะ bar ที่ปิดสมบูรณ์แล้ว
- ข้อมูลต้องเรียงตามเวลา
- ตรวจสอบ duplicate, missing value และ anomaly ก่อนใช้งาน
- Feature ต้องสร้างจากข้อมูลที่มีอยู่ก่อน prediction cutoff
- ห้ามใช้ข้อมูลอนาคตหรือ target เป็น feature

---

## 3. Target Definition

Task 1 ใช้ raw closing price เพื่อสร้าง label `Even` หรือ `Odd` ตามจำนวน tick ของ SET

```text
tick_index = raw_close / official_SET_tick_size(raw_close)

tick_index % 2 = 0 → Even
tick_index % 2 = 1 → Odd
```

### กฎการสร้าง Target

1. ใช้ raw close เท่านั้น
2. ใช้ official SET tick-size rule
3. คำนวณโดยไม่สูญเสีย precision
4. `tick_index` ต้องเป็นจำนวนเต็ม
5. ห้ามปัดราคาเพื่อบังคับสร้าง label
6. หาก `tick_index` ไม่เป็นจำนวนเต็ม ให้หยุด pipeline และตรวจสอบข้อมูล
7. ต้องแสดงจำนวนตัวอย่างของ `Even` และ `Odd` ก่อน train

ตัวอย่างเชิงแนวคิด:

```text
raw_close = 50.50
tick_size = 0.25

tick_index = 50.50 / 0.25 = 202
202 % 2 = 0

label = Even
```

การคำนวณจริงต้องใช้วิธีที่รักษา precision ของราคาและ tick size

---

## 4. Prediction Cutoff

มาตรฐานของโปรเจกต์กำหนดให้สร้าง prediction เวลา:

```text
prediction_at = 15:45
deadline = ก่อน 16:00
timezone = Asia/Bangkok
```

Feature ที่ใช้ต้องเป็นข้อมูลที่มีอยู่จริงก่อนเวลา `15:45` เท่านั้น

ห้ามใช้:

- close ของวันเป้าหมาย
- target ของวันเป้าหมาย
- bar ที่ยังไม่ปิด
- ข้อมูลหลังเวลา `15:45`
- ข้อมูลที่ provider เผยแพร่ภายหลังแต่มี timestamp ย้อนหลัง

หากใช้ daily data ซึ่งยังไม่สามารถยืนยันข้อมูลก่อน cutoff ได้ ให้ระบุผลลัพธ์เป็น historical experiment และยังไม่สรุปว่าเป็น production-ready prediction

---

## 5. Task 1 Workflow

## Phase 0 — Contract Check

### เป้าหมาย

ตรวจสอบว่า dataset สามารถใช้กับ Task 1 ได้ก่อนเริ่มสร้าง target และ feature

### งานที่ต้องทำ

- ตรวจ symbol
- ตรวจ schema และ data types
- ตรวจ raw/adjusted price policy
- ตรวจ interval และ timezone
- ตรวจ `is_complete`
- ตรวจ coverage date
- ตรวจ data-quality report
- ตรวจ anomaly หรือ quarantined rows
- ตรวจ prediction cutoff

### Checklist

- [ ] Dataset มี version
- [ ] Schema ตรงตาม contract
- [ ] มี `KBANK` และ `ADVANC`
- [ ] ใช้ raw price
- [ ] มีวันที่หรือ timestamp ที่ถูกต้อง
- [ ] ข้อมูลเรียงตามเวลา
- [ ] รู้จัก duplicate และ missing value ทุกจุด
- [ ] รู้สถานะ anomaly
- [ ] ยืนยันข้อมูลที่ใช้ก่อน cutoff ได้

### Output

- Dataset acceptance summary
- Input schema validation result
- Open issues list
- Dataset version ที่ใช้ในการทดลอง

### Phase Gate

หาก schema, raw-price policy, timestamp หรือ cutoff ยังไม่ชัดเจน ให้หยุดก่อนเริ่ม train โมเดลจริง

---

## Phase 1 — Target Rule และ Baseline

### เป้าหมาย

สร้าง label อย่างถูกต้อง และสร้าง baseline สำหรับใช้เปรียบเทียบกับโมเดล Machine Learning

### งานที่ต้องทำ

1. Implement tick-size lookup
2. Implement target-label generation
3. ตรวจสอบว่า tick index เป็นจำนวนเต็ม
4. แสดง class distribution
5. สร้าง majority-class baseline
6. คำนวณ baseline metrics

### Baseline ที่แนะนำ

- Majority class
- Dummy Classifier
- Simple heuristic ที่สามารถอธิบายได้ หากมีเหตุผลรองรับ

### Checklist

- [ ] Target ใช้ raw close
- [ ] ใช้ official SET tick-size rule
- [ ] ไม่ปัดราคาเพื่อสร้าง label
- [ ] tick index เป็นจำนวนเต็ม
- [ ] มีจำนวน `Even/Odd` แยกตาม symbol
- [ ] มี majority baseline
- [ ] รายงาน Accuracy และ F1-score ของ baseline
- [ ] มี unit test สำหรับ target rule
- [ ] ตรวจตัวอย่าง label ด้วยมือ

### Output

- Target builder
- Labelled dataset หรือ target column
- Class distribution report
- Baseline metrics report
- Target-rule unit tests

### Phase Gate

หากมีเพียง class เดียว หรือ tick index ไม่ถูกต้อง ต้องหยุดและตรวจสอบข้อมูลก่อนดำเนินการต่อ

---

## Phase 2 — Feature Engineering

### เป้าหมาย

สร้าง feature ที่ใช้ข้อมูลในอดีตหรือข้อมูลที่มีอยู่ก่อน cutoff เท่านั้น

### Feature เริ่มต้นที่แนะนำ

#### Price Features

- Previous close
- Return ย้อนหลัง
- Open-close change
- High-low range
- Gap จาก previous close
- Moving average

#### Volume Features

- Volume
- Volume change
- Rolling average volume
- Relative volume

#### Volatility Features

- Rolling standard deviation
- Historical range
- Intraday volatility หากมีข้อมูล intraday

### กฎการสร้าง Feature

- ทุก feature ต้องมี availability time
- Rolling feature ต้องใช้ข้อมูลอดีตเท่านั้น
- ต้อง shift feature เมื่อจำเป็น
- ห้ามใช้ target ในการสร้าง feature
- ห้ามใช้ close ของวันเป้าหมายก่อน cutoff
- Scaler, imputer และ transformation ต้อง fit จาก train เท่านั้น

### Checklist

- [ ] ทุก feature มีคำอธิบาย
- [ ] ทุก feature ระบุช่วงเวลาที่ใช้
- [ ] ทุก feature ใช้ข้อมูลที่มีอยู่ก่อน cutoff
- [ ] ไม่มี target leakage
- [ ] Rolling calculation ไม่เห็นข้อมูลอนาคต
- [ ] Missing value หลัง feature engineering ถูกตรวจสอบแล้ว
- [ ] Feature pipeline ทำซ้ำได้
- [ ] มี test สำหรับ leakage-sensitive features

### Output

- Feature builder
- Feature dictionary
- Feature validation report
- Feature leakage test

### Phase Gate

หากไม่สามารถอธิบายได้ว่า feature แต่ละตัวมีอยู่เมื่อใด ห้ามนำ feature นั้นไปใช้ train

---

## Phase 3 — Time-based Split

### เป้าหมาย

แบ่งข้อมูลให้ใกล้เคียงกับการใช้งานจริง

```text
อดีต ───── Train ───── Validation ───── Test ───── อนาคต
```

### หน้าที่ของแต่ละชุด

- Train: ใช้ fit model
- Validation: ใช้เลือก model และ hyperparameter
- Test: ใช้รายงานผลสุดท้าย
- Blind test: ใช้ประเมินการใช้งานหลัง freeze model

### กฎการแบ่งข้อมูล

- ห้าม random split
- ห้าม shuffle ข้ามเวลา
- ห้ามมีข้อมูลซ้ำข้าม split
- Test ต้องอยู่หลัง validation
- บันทึกช่วงวันที่จริงของแต่ละ split
- บันทึกจำนวน class ในแต่ละ split

### Checklist

- [ ] Split เรียงตามเวลา
- [ ] ไม่มี overlap
- [ ] Test อยู่หลัง validation
- [ ] มีจำนวน rows แยกตาม split
- [ ] มีจำนวน `Even/Odd` แยกตาม split
- [ ] Preprocessing fit จาก train เท่านั้น
- [ ] บันทึก split configuration
- [ ] บันทึก random seed

### Output

- Split configuration
- Split summary
- Split validation report

### Phase Gate

หาก split มีข้อมูลอนาคตปะปน หรือ class สำคัญหายจาก validation/test ให้หยุดตรวจสอบก่อน train

---

## Phase 4 — Initial Model Training

### เป้าหมาย

ฝึกโมเดลหลายประเภทเพื่อสร้างจุดเปรียบเทียบ

### Models ที่ควรทดลอง

#### Logistic Regression

ใช้เป็น Machine Learning baseline ที่เรียบง่ายและอธิบายได้

#### Tree-based Model

เลือกอย่างน้อยหนึ่งโมเดล:

- Random Forest
- Gradient Boosting

#### Artificial Neural Network

ต้องมี ANN อย่างน้อยหนึ่งโมเดล เช่น:

- MLP Classifier
- Framework อื่นที่ทีมอนุมัติ

### Checklist

- [ ] Train Logistic Regression สำเร็จ
- [ ] Train Tree-based model สำเร็จ
- [ ] Train ANN สำเร็จ
- [ ] ทุกโมเดลใช้ข้อมูลชุดเดียวกัน
- [ ] มี validation prediction
- [ ] รายงาน Accuracy
- [ ] รายงาน F1-score
- [ ] รายงาน confusion matrix
- [ ] รายงาน balanced accuracy เมื่อจำเป็น
- [ ] เปรียบเทียบกับ baseline

### Output

- Initial model results
- Validation metrics table
- Confusion matrix
- Model configuration
- Training log

---

## Phase 5 — Hyperparameter Tuning

### เป้าหมาย

ปรับ hyperparameter เพื่อเพิ่มประสิทธิภาพ โดยไม่ใช้ test set ในการตัดสินใจ

### ตัวอย่าง Hyperparameters

#### Logistic Regression

- `C`
- `penalty`
- `class_weight`

#### Random Forest

- `n_estimators`
- `max_depth`
- `min_samples_split`
- `min_samples_leaf`
- `class_weight`

#### ANN

- จำนวน hidden layers
- จำนวน neurons
- activation function
- learning rate
- batch size
- max iterations
- regularization

### กฎการ Tuning

- ใช้ train/validation เท่านั้น
- ห้ามใช้ test set
- ต้องกำหนด search space
- ต้องบันทึกทุก experiment
- หากใช้ cross-validation ต้องใช้ time-series cross-validation
- ต้องตรวจผลลัพธ์ที่ดีผิดปกติว่าเกิดจาก leakage หรือไม่

### Checklist

- [ ] กำหนด search space
- [ ] กำหนด metric หลัก
- [ ] ไม่ใช้ test set
- [ ] บันทึกทุก run
- [ ] บันทึก hyperparameter
- [ ] บันทึก seed
- [ ] เปรียบเทียบกับ baseline
- [ ] ตรวจ train-validation gap
- [ ] ตรวจ data leakage

### Output

- Hyperparameter configuration
- Experiment results table
- Best validation configuration
- Tuning summary
- Leakage review

---

## Phase 6 — Model Selection

### เป้าหมาย

เลือกโมเดลที่เหมาะสมกับการใช้งาน ไม่ใช่เลือกจากคะแนนสูงสุดเพียงครั้งเดียว

### เกณฑ์การพิจารณา

- Validation F1-score
- Balanced accuracy
- Accuracy
- Precision และ recall
- ผลลัพธ์แยกตาม symbol
- ความเสถียรของผลลัพธ์
- Train-validation gap
- เวลาในการสร้าง prediction
- ความสามารถในการอธิบาย
- ความซับซ้อนของโมเดล

### Checklist

- [ ] มีการเปรียบเทียบทุก candidate
- [ ] วิเคราะห์ผลแยกตาม symbol
- [ ] วิเคราะห์ผลแยกตาม class
- [ ] ตรวจ train-validation gap
- [ ] ตรวจความเสถียรของผลลัพธ์
- [ ] ตรวจ inference time
- [ ] มีเหตุผลในการเลือกโมเดล
- [ ] บันทึก selected model configuration

### Output

- Model comparison report
- Model selection decision
- Selected model configuration
- Known limitations

---

## Phase 7 — Final Training และ Test Evaluation

### เป้าหมาย

ประเมินโมเดลสุดท้ายบน test set ที่ไม่เคยใช้เลือกโมเดลหรือปรับ hyperparameter

### งานที่ต้องทำ

1. Freeze feature set
2. Freeze preprocessing
3. Freeze hyperparameter
4. Train final model ตาม protocol
5. ประเมินบน test set
6. ห้ามปรับโมเดลจากผล test
7. บันทึกผลลัพธ์ทั้งหมด

### Checklist

- [ ] Feature set ถูก freeze
- [ ] Hyperparameter ถูก freeze
- [ ] Test set ไม่เคยใช้ tuning
- [ ] รายงานผลแยกตาม symbol
- [ ] รายงาน Accuracy
- [ ] รายงาน F1-score
- [ ] รายงาน confusion matrix
- [ ] รายงาน balanced accuracy หากจำเป็น
- [ ] เปรียบเทียบกับ baseline
- [ ] บันทึก dataset version
- [ ] บันทึก code version
- [ ] บันทึกข้อจำกัด

### Output

- Final model
- Final test metrics
- Final confusion matrix
- Final experiment report
- Reproducibility metadata

---

## Phase 8 — Prediction Pipeline

### เป้าหมาย

สร้าง pipeline ที่รับข้อมูลใหม่และสร้าง prediction ได้ตามเวลาที่กำหนด

### ขั้นตอนของ Prediction

1. โหลด model version ที่ถูกต้อง
2. โหลด preprocessing ที่ถูกต้อง
3. โหลดข้อมูลก่อน cutoff
4. ตรวจสอบ complete bar
5. สร้าง feature ด้วย logic เดียวกับ training
6. สร้าง prediction
7. บันทึก prediction metadata
8. เติม actual ภายหลังเพื่อประเมินผล

### Prediction Output ขั้นต่ำ

| Field | ความหมาย |
|---|---|
| `symbol` | หุ้น |
| `trade_date` | วันที่ทำนาย |
| `prediction_at` | เวลาที่สร้าง prediction |
| `predicted_class` | Even หรือ Odd |
| `model_version` | รุ่นของโมเดล |
| `dataset_version` | รุ่นของ dataset |
| `feature_version` | รุ่นของ feature |
| `actual_class` | ผลจริงภายหลังตลาดปิด |
| `is_correct` | ทำนายถูกหรือไม่ |

### Checklist

- [ ] Prediction สร้างเสร็จก่อน deadline
- [ ] ใช้ข้อมูลก่อน cutoff เท่านั้น
- [ ] ใช้ preprocessing เดียวกับตอน train
- [ ] ใช้ feature logic เดียวกับตอน train
- [ ] บันทึก model version
- [ ] บันทึก dataset version
- [ ] บันทึก prediction timestamp
- [ ] มีขั้นตอนเติม actual ภายหลัง
- [ ] ทดสอบแบบ blind ได้

### Output

- Prediction pipeline
- Prediction output
- Runtime report
- Blind-test procedure

---

## 6. Experiment Tracking

ทุก experiment ควรบันทึกข้อมูลอย่างน้อย:

- Experiment ID
- Task
- Symbol
- Dataset version
- Feature version
- Code version
- Train period
- Validation period
- Test period
- Random seed
- Model name
- Hyperparameters
- Metrics
- Leakage-check result
- Known limitations

ตัวอย่าง metadata:

```yaml
experiment_id: task1-kbank-001
task: task1
symbol: KBANK
dataset_version: master-v1
feature_version: feature-v1
model: mlp_classifier
random_seed: 42
train_period:
  start: "2016-01-01"
  end: "2023-12-31"
validation_period:
  start: "2024-01-01"
  end: "2024-12-31"
test_period:
  start: "2025-01-01"
  end: "2025-12-31"
metrics:
  accuracy: null
  f1_score: null
  balanced_accuracy: null
leakage_check: pending
```

---

## 7. Metrics

ต้องรายงานอย่างน้อย:

### Accuracy

สัดส่วน prediction ที่ถูกต้องทั้งหมด

### F1-score

ใช้ดูสมดุลระหว่าง precision และ recall โดยเฉพาะเมื่อจำนวน Even และ Odd ไม่เท่ากัน

### Confusion Matrix

ใช้ดูการทำนายถูกและผิดของแต่ละ class

### Balanced Accuracy

ควรรายงานเมื่อ class distribution ไม่สมดุล

ไม่ควรสรุปว่าโมเดลดีจาก Accuracy เพียงตัวเดียว

---

## 8. Data Leakage Prevention

ต้องตรวจสอบทุกครั้งว่า:

- Feature ไม่มี target ของอนาคต
- Feature ไม่มี close ของวันเป้าหมายก่อน cutoff
- Rolling feature ไม่มองอนาคต
- Scaler และ imputer fit จาก train เท่านั้น
- Test set ไม่ถูกใช้ tuning
- ไม่มี random split ข้ามเวลา
- ไม่มี incomplete bar
- ไม่มีข้อมูลหลัง cutoff
- ไม่มี actual ที่ถูกเติมกลับเข้า prediction ก่อนเวลา
- ข้อมูลภายนอกที่มี publication time ใช้เวลาที่เผยแพร่จริง

หากผลลัพธ์ดีผิดปกติ ต้องตรวจ data leakage ก่อนสรุปว่าโมเดลมีประสิทธิภาพสูง

---

## 9. Suggested Project Structure

```text
src/task1/
├── README.md
├── requirements_task1.txt
├── experiment.yaml
├── __init__.py
├── data.py
├── intraday.py
├── aggregate_10m_to_30m.py
├── target.py
├── features.py
├── split.py
├── models.py
├── pipeline.py
├── train.py
└── evaluate.py

tests/task1/
├── test_data.py
├── test_intraday.py
├── test_aggregate_10m_to_30m.py
├── test_target.py
├── test_features.py
├── test_split.py
├── test_models.py
├── test_pipeline.py
├── test_evaluate.py
└── test_train.py
```

หลักการออกแบบ:

- แยก target, feature, training และ evaluation ออกจากกัน
- ใช้ function ที่เรียกจาก script หรือ module ได้
- ไม่ให้ notebook เป็น implementation เพียงอย่างเดียว
- ไม่ hard-code symbol, date หรือ hyperparameter
- ใช้ configuration ร่วมกับ pipeline
- ใช้ pipeline เดียวกันสำหรับ KBANK และ ADVANC
- ลดการทำงานซ้ำระหว่าง symbol

---

## 10. Definition of Done

Task 1 ถือว่าเสร็จเมื่อ:

- [ ] Input dataset ผ่าน validation
- [ ] Target Even/Odd ถูกต้องตาม SET tick size
- [ ] มี unit test สำหรับ target
- [ ] มี baseline
- [ ] มี Logistic Regression
- [ ] มี Tree-based model
- [ ] มี ANN อย่างน้อยหนึ่งโมเดล
- [ ] ใช้ time-based split
- [ ] มี feature dictionary
- [ ] มี Accuracy, F1-score และ confusion matrix
- [ ] มี hyperparameter tuning
- [ ] ไม่ใช้ test set ในการเลือกโมเดล
- [ ] ผ่าน leakage check
- [ ] มี final test result
- [ ] มี prediction pipeline
- [ ] มี experiment metadata
- [ ] สามารถ reproduce ผลลัพธ์ได้
- [ ] มี known limitations
- [ ] เอกสารตรงกับ implementation จริง

---

## 11. Known Limitations

รายงานต้องระบุอย่างชัดเจน:

- Dataset ใช้ interval ใด
- ข้อมูลครอบคลุมช่วงเวลาใด
- ใช้ข้อมูลจาก source ใด
- มี anomaly หรือ missing data หรือไม่
- ผลลัพธ์เป็น historical experiment หรือ production-ready
- Prediction cutoff สามารถทำได้จริงหรือไม่
- มี class imbalance หรือไม่
- ผลลัพธ์อาจเปลี่ยนเมื่อ dataset version เปลี่ยน

ห้ามซ่อนข้อจำกัดเพื่อทำให้ผลการทดลองดูสมบูรณ์กว่าความเป็นจริง

---

## 12. วิธีใช้ Training Pipeline

ให้รันคำสั่งจาก project root และใช้ Python 3.11

### 12.1 ติดตั้ง dependency

```bash
python -m pip install -r requirements.txt
```

### 12.2 รันชุดทดสอบของ Task 1

```bash
python -m unittest discover -s tests/task1 -p "test_*.py"
```

ต้องให้ test ผ่านก่อนเริ่ม training run ที่จะนำผลไปใช้อ้างอิง

### 12.3 Train, Tune และเลือกโมเดลด้วย Validation

```bash
python -m src.task1.train --master-data "<path-to-approved-master-parquet>" --expected-sha256 "<approved-sha256>"
```

คำสั่งปกติจะทำงานดังนี้:

1. ตรวจ Parquet signature, checksum และ Data Contract
2. สร้าง target จาก official SET tick size ด้วย `Decimal`
3. สร้าง feature จาก completed daily row ก่อนวันเป้าหมายเท่านั้น
4. แบ่งช่วงเวลาตาม `configs/default.yaml`
5. Tune candidate ด้วย expanding-window `TimeSeriesSplit` ภายใน Train
6. เปรียบเทียบ Majority, Logistic Regression, Random Forest, Gradient Boosting และ MLP บน Validation
7. บันทึก selected model และผลการทดลอง โดยไม่ใช้ Test ในการ fit, tune, evaluate หรือเลือกโมเดล

ค่าของ feature window, search space, seed, จำนวน fold, metric หลัก และ selection gate แก้ได้ที่ `src/task1/experiment.yaml` โดยไม่ต้องแก้ source code

Candidate ML จะมีสิทธิ์ถูกเลือกต่อเมื่อ:

- คะแนน time-series CV ไม่ต่ำกว่า majority baseline ตาม margin ที่กำหนด
- คะแนน Validation ไม่ต่ำกว่า majority baseline ตาม margin ที่กำหนด
- train-validation gap ของ metric หลักไม่เกินค่าที่กำหนด ซึ่งค่าเริ่มต้นคือ `0.15`
- iterative optimizer เช่น Logistic Regression หรือ MLP converge สำเร็จทั้งตอน fit Train เต็มชุดและทุก train fold ของ time-series CV

หากไม่มี ML candidate ผ่านครบทุก gate ระบบจะเลือก majority baseline อย่างตรงไปตรงมา แทนการบังคับเลือกโมเดลที่ดูคะแนนดีเพียงครั้งเดียวแต่ไม่เสถียร

### 12.4 ตรวจผล Validation

แต่ละ run ถูกเก็บแยกใต้ `result/task1/<run-id>/` โดยค่าเริ่มต้น และจะไม่เขียนทับ
run เดิม หากไม่ได้ส่ง `--run-id` ระบบจะสร้าง ID จาก UTC timestamp และ checksum
ของ input; หากส่งชื่อซ้ำ ระบบจะหยุดแทนการเขียนทับ สามารถเปลี่ยนปลายทางเฉพาะ run
ด้วย `--output-root` โดยไม่เปลี่ยน experiment protocol

ผลเก่าที่อยู่ใต้ `outputs/task1/` ยังคงเป็นหลักฐานของ run เดิมและไม่ต้องย้ายหรือแก้ไข
รายละเอียดการจัดเก็บและตั้งชื่อ version อยู่ใน `result/README.md`

output สำคัญของแต่ละ run มีดังนี้:

| Output | ใช้ทำอะไร |
|---|---|
| `run_manifest.json` | Dataset/config/code checksum, environment, selected model และ audit metadata |
| `validation_metrics.csv` | เปรียบเทียบ metric, train-validation gap, convergence และ selection eligibility ของทุกโมเดล |
| `validation_predictions.csv` | Prediction และ probability รายแถวของทุกโมเดล |
| `cv_results.csv` | ผลทุก hyperparameter configuration ใน time-series CV |
| `intraday_cutoff_audit.csv` | เมื่อเปิด 30m: จำนวนแท่งที่ใช้/ตัดหลัง cutoff และเวลาแท่งล่าสุดแยกตาม symbol/date |
| `models/*.joblib` | Pipeline ที่รวม preprocessing และโมเดลที่ถูกเลือก |

ก่อนผ่าน Phase 6 ต้องตรวจว่า selected model ชนะ majority baseline อย่างมีเหตุผล, ผลทั้งสอง symbol สม่ำเสมอ, train-validation gap ไม่ผิดปกติ และไม่มีสัญญาณ leakage

### 12.5 Final Test แบบ explicit เท่านั้น

หลัง freeze feature, preprocessing, model family และ hyperparameter แล้ว จึงสร้าง run ใหม่ด้วย:

```bash
python -m src.task1.train --master-data "<path-to-approved-master-parquet>" --expected-sha256 "<approved-sha256>" --run-id "task1-final-v1" --evaluate-test
```

โหมดนี้เลือกโมเดลจาก Validation เช่นเดิม จากนั้น refit selected model ด้วย Train + Validation และประเมิน Test หนึ่งครั้ง ผลจะเพิ่มใน `test_metrics.csv` และ `test_predictions.csv` ห้ามย้อนกลับไปปรับโมเดลจากผล Test

### 12.6 ข้อจำกัดของข้อมูล V1

Master Dataset V1 ปัจจุบันเป็นข้อมูล `1d` ดังนั้น implementation นี้ใช้เฉพาะข้อมูลรายวันที่ปิดสมบูรณ์ก่อนวันเป้าหมาย ผลที่ได้เป็น historical experiment ที่ป้องกัน leakage แต่ยังไม่ใช่หลักฐานว่าใช้ข้อมูล ณ เวลา 15:45 ของวันเดียวกันได้จริง การรองรับ cutoff ดังกล่าวต้องรอข้อมูล intraday ที่ผ่าน contract ของทีมก่อน

---

## 13. เตรียมและใช้งานข้อมูล 30 นาที

โค้ดรองรับ `daily+30m` และค่าเริ่มต้นใน `experiment.yaml` ตอนนี้เปิดใช้
configuration แบบ Overnight Gap สำหรับรอบ provisional นี้ ส่วน upstream source
ยังระบุชัดเจนว่าเป็น local MT5 10m ที่แปลงเป็น 30m ไม่ใช่ official source

### 13.1 ไฟล์ที่ Task 1 คาดหวัง

ส่งเป็น canonical Parquet หนึ่งไฟล์ที่รวม `KBANK` และ `ADVANC` โดยอย่างน้อยต้องมี:

```text
timestamp, trade_date, symbol, source, source_symbol, market, currency,
interval, open, high, low, close, volume, is_complete, retrieved_at,
raw_record_id
```

กติกาที่เป็น blocking gate:

- `interval` ต้องเป็น `30m` เท่านั้น
- ต้องมีทั้ง `KBANK` และ `ADVANC`
- `timestamp` ต้อง timezone-aware และแปลงเป็น `Asia/Bangkok` ได้
- canonical `timestamp` ต้องหมายถึงเวลาเริ่มแท่ง
- `trade_date` ต้องตรงกับวันที่ตามเวลา Bangkok ของ `timestamp`
- primary key `symbol + interval + timestamp` ต้องไม่ซ้ำ
- `is_complete` ต้องเป็น `true` ทุกแถว
- ราคา OHLC ต้องเป็นค่าบวก, `volume >= 0` และช่วง OHLC ต้องถูกต้อง
- ไฟล์ต้องมีสถานะ upstream approved และผ่าน session/bar semantics กับ pre-cutoff availability review ของทีม
- ต้องมี checksum ที่ทีมอนุมัติ ห้ามใช้ชื่อไฟล์แทนการตรวจเนื้อหา

Task 1 ไม่ใช้ `retrieved_at` ของ historical backfill เป็นหลักฐานว่าข้อมูลพร้อมในอดีต การตั้ง `availability_approved: true` ทำได้หลัง upstream ยืนยันเวลาเผยแพร่ของ bar แล้วเท่านั้น

### 13.2 กฎ cutoff ที่ implementation บังคับ

สำหรับ canonical start timestamp:

```text
bar_end = timestamp + 30 minutes
usable  = is_complete และ bar_end <= prediction cutoff
```

cutoff อ่านจาก `configs/default.yaml` ปัจจุบันคือ `15:45 Asia/Bangkok` โดยไม่ hard-code ซ้ำใน Task 1 ตัวอย่างเช่นแท่งเริ่ม `15:00` และจบ `15:30` ใช้ได้ ส่วนแท่งเริ่ม `15:30` และจบ `16:00` ถูกตัดออก แม้ไฟล์จะระบุว่าแท่งนั้น complete ภายหลังแล้วก็ตาม

ทุก run แบบ 30m สร้าง `intraday_cutoff_audit.csv` เพื่อแสดง `source_rows`, `usable_rows`, `excluded_after_cutoff`, `first_bar_start` และ `last_bar_end` แยกตามหุ้นและวัน

### 13.3 ฟีเจอร์ที่เตรียมไว้

ฟีเจอร์ intraday ทุกตัวมี prefix `intraday_` และสร้างจากแท่งที่ผ่าน cutoff เท่านั้น เช่น:

- จำนวนแท่งที่ใช้และระยะเวลาจากแท่งล่าสุดถึง cutoff
- ราคาเปิดแท่งแรกและราคาล่าสุดก่อน cutoff
- return จากราคาเปิด, return ของแท่งล่าสุด และช่วง high-low
- realized volatility จาก return ระหว่างแท่ง
- cumulative volume แบบ log และ VWAP proxy
- ตำแหน่งราคาล่าสุดภายในช่วง intraday
- parity ของ tick ล่าสุดและ parity ของการเปลี่ยน tick ระหว่างวัน
- เมื่อเปิด `include_overnight_gap_feature`: ผลตอบแทนจากราคาปิดวันก่อนถึงราคาเปิด
  แท่งแรกของวัน (`overnight_gap_pct`) ซึ่งทราบก่อน cutoff
- เมื่อเปิด `include_sequence_features`: parity ของแท่งรองสุดท้าย, สัดส่วนแท่ง Odd,
  อัตราการสลับ parity, สัดส่วน Odd ในสามแท่งล่าสุด และระยะจาก VWAP proxy
- gap ระหว่างราคาล่าสุดก่อน cutoffกับ previous daily close

Target ยังคงสร้างจาก raw daily close ของวันเดียวกันหลังตลาดปิด ส่วน daily feature ยังใช้เฉพาะ completed daily row ก่อนวันเป้าหมาย

### 13.4 เปิดโหมด 30m หลังข้อมูลผ่าน approval

แก้เฉพาะส่วน Task 1 ใน `src/task1/experiment.yaml`:

```yaml
task1:
  intraday:
    enabled: true
    availability_approved: true
    bar_minutes: 30
    timestamp_semantics: start
    minimum_bars_per_day: 1
```

จากนั้นรัน Validation โดยยังไม่เปิด Test:

```bash
python -m src.task1.train \
  --master-data "<approved-daily-master.parquet>" \
  --expected-sha256 "<approved-daily-sha256>" \
  --intraday-data "<approved-30m-master.parquet>" \
  --expected-intraday-sha256 "<approved-30m-sha256>" \
  --experiment-config "src/task1/experiment.yaml" \
  --run-id "task1-30m-validation-v1"
```

บน Windows PowerShell สามารถเขียนคำสั่งบรรทัดเดียว หรือใช้ backtick ของ PowerShell แทน `\` สำหรับขึ้นบรรทัดใหม่

### 13.5 Coverage gate

การ join ใช้ `symbol + trade_date` แบบ inner join ดังนั้นจะเทรนเฉพาะวันที่มีทั้ง daily target/daily history และฟีเจอร์ 30m ที่ผ่าน cutoff ระบบยังคงใช้ boundary Train/Validation/Test เดิมและจะหยุดก่อน training เมื่อ:

- หุ้นตัวใดไม่มีข้อมูลใน split ใด split หนึ่ง
- split ใดมี target เพียง class เดียว
- Daily กับ 30m ไม่มีวันที่ตรงกัน
- ไม่มีวันใดมีจำนวนแท่งก่อน cutoff ถึง `minimum_bars_per_day`

ข้อมูล 30m ระยะสั้นที่อยู่เฉพาะช่วง Test จึงไม่สามารถนำไป tune ย้อนหลังได้ และระบบจะไม่ย้าย split เพื่อบังคับให้รันผ่าน การเปลี่ยน split ต้องผ่านการอนุมัติของทีม

### 13.6 Checklist เมื่อเพื่อนส่งไฟล์

- [ ] ยืนยันว่าเป็น canonical Parquet และ checksum ตรง
- [ ] ยืนยันว่าไฟล์มีสถานะ upstream approved
- [ ] ยืนยันว่า timestamp คือเวลาเริ่มแท่งตาม `Asia/Bangkok`
- [ ] ยืนยัน session mapping, missing-bar reason และ `is_complete`
- [ ] ยืนยันว่า bar พร้อมใช้งานจริงก่อน 15:45 ไม่ใช่อาศัย timestamp ย้อนหลัง
- [ ] ตรวจ coverage แยก symbol และ Train/Validation/Test
- [ ] เปิด `enabled` และ `availability_approved` หลัง approval เท่านั้น

### 13.7 แปลง local 10m เป็น provisional 30m

ใช้ `src/task1/aggregate_10m_to_30m.py` เมื่อได้รับ local 10m extension ที่ต้องการนำมา
ทดลองกับ pipeline 30m โดยไม่แก้ไข ZIP หรือ raw source เดิม ขั้นตอนนี้เป็นการสร้าง derived
dataset สำหรับ validation เท่านั้น และไม่ถือเป็นการอนุมัติ source contract ใหม่

กติกาการรวมแท่ง:

- อ่านเฉพาะ Parquet ของ `ADVANC` และ `KBANK` จาก ZIP และเก็บ checksum ของ ZIP/member ไว้ใน manifest
- รวม 10m จำนวน 3 แท่งที่ต่อเนื่องกัน ภายใน `symbol`, `trade_date` และ session เดียวกัน
- ใช้ `open` แท่งแรก, `high` ค่าสูงสุด, `low` ค่าต่ำสุด และ `close` แท่งสุดท้าย
- รวม `volume` และ `tick_volume` ด้วยผลบวกเพื่อเก็บ provenance เท่านั้น; volume จาก MT5
  ยังไม่ใช่ SET total volume และห้ามเลือกเป็น feature จนกว่าจะมี approval
- ไม่รวม `intermission`, `closing_label`, `outside_session` และกลุ่มที่มีแท่งไม่ครบ 3 แท่ง
- บันทึกจำนวนแท่งต้นทาง, ช่วงเวลา source และ audit ของกลุ่มที่ถูกตัดออกทุกกลุ่ม

ตัวอย่างคำสั่ง:

```powershell
python -m src.task1.aggregate_10m_to_30m `
  --input-zip "C:\path\to\master_10m_data.zip" `
  --output-parquet data/processed/task1-provisional/master_30m_from_10m.parquet `
  --manifest data/processed/task1-provisional/master_30m_from_10m.manifest.json `
  --audit data/processed/task1-provisional/master_30m_from_10m.audit.csv
```

ก่อนใช้ไฟล์ derived ในการทดลอง ต้องตรวจว่า validator ผ่าน, ทุก output row มี
`source_bar_count=3`, manifest มี `status=PROVISIONAL_ONLY`, checksum ตรง และ cutoff audit
ไม่พบการใช้ bar หลังเวลาที่อนุญาต จากนั้นจึงส่งไฟล์เข้า `train.py` ด้วย `--intraday-data`
และ `--expected-intraday-sha256` โดยใช้ Train/Validation เท่านั้น ห้ามใช้ผลรอบนี้เลือก Test
หรือแก้ default contract

Checklist ปิด phase:

- [ ] raw ZIP ไม่ถูกแก้ไข และมี ZIP/member checksum ใน manifest
- [ ] OHLC aggregation และจำนวน source bars ถูกตรวจสอบแล้ว
- [ ] กลุ่ม incomplete/session ที่ไม่เข้าเกณฑ์มี audit ครบและมีเหตุผล
- [ ] derived 30m ผ่าน canonical intraday validator และ cutoff audit
- [ ] volume ถูกระบุว่าเป็น MT5 provenance และไม่ถูกใช้เป็น feature โดยอัตโนมัติ
- [ ] ผลการ train ระบุชัดว่าเป็น Validation-only และ Test/Holdout ยัง untouched
- [ ] รัน `tests/task1` ให้ผ่าน
- [ ] รัน Validation และตรวจ `intraday_cutoff_audit.csv`
- [ ] เปรียบเทียบ daily-only baseline กับ daily+30m ด้วย metric และ split เดียวกัน
- [ ] Freeze feature/model/config ก่อนใช้ `--evaluate-test` หนึ่งครั้ง

---

## 14. Feature Reduction และ Recency Experiment

Feature reduction มีไว้ลด noise และความเสี่ยง overfitting ไม่ใช่ตัดฟีเจอร์จนคะแนน
Validation สูงที่สุดเพียงครั้งเดียว การเปรียบเทียบต้องใช้ Train, time-series CV และ
Validation เท่านั้น ห้ามดู Test/Holdout เพื่อเลือกคอลัมน์, lookback หรือโมเดล

### 14.1 ตัวควบคุมใน experiment config

| Config | ความหมาย | ค่าเริ่มต้น |
|---|---|---|
| `task1.features.parity_windows` | สร้างอัตรา Odd และอัตราการสลับ parity จาก daily close ที่จบก่อนวันเป้าหมาย | `[]` |
| `task1.features.selected_columns` | เลือกเฉพาะคอลัมน์ที่ระบุหลังสร้าง daily+intraday features | `null` หรือใช้ทั้งหมด |
| `task1.intraday.include_sequence_features` | เพิ่มสถิติลำดับ parity ของแท่ง 30 นาทีที่จบก่อน cutoff | `false` |
| `task1.intraday.include_overnight_gap_feature` | เพิ่ม `(first intraday open / previous daily close) - 1`; ไม่ได้อ้างว่ามี after-hours/pre-market trades | `false` |
| `task1.training.train_lookback_rows` | ใช้เฉพาะ Train ล่าสุดจำนวน N แถวต่อ symbol ระหว่าง fit/CV | `null` หรือใช้ Train ทั้งหมด |

ค่าเริ่มต้นทั้งหมดรักษาพฤติกรรม baseline เดิม หากระบุชื่อใน `selected_columns` ที่
pipeline ไม่ได้สร้าง ระบบจะหยุดทันทีแทนการข้ามคอลัมน์เงียบ ๆ ลำดับคอลัมน์ใน config
เป็น feature contract ที่ถูกบันทึกใน `run_manifest.json`

### 14.2 ชุด parity-reduced ที่ใช้ใน provisional experiment

ชุดทดลองปัจจุบันมี 15 ฟีเจอร์ โดย daily parity ทุกตัวใช้เฉพาะ close ของวันก่อนหน้า
และ intraday parity ทุกตัวใช้เฉพาะ complete bar ที่มี `bar_end <= 15:45`

Daily parity history:

- `previous_tick_parity`
- `previous_tick_change_parity`
- `odd_tick_ratio_{3,5,10,20}`
- `tick_switch_ratio_{3,5,10,20}`

Intraday parity sequence:

- `intraday_latest_tick_parity`
- `intraday_tick_change_parity`
- `intraday_penultimate_tick_parity`
- `intraday_odd_tick_ratio`
- `intraday_tick_switch_ratio`

นี่เป็น candidate profile สำหรับทดลอง ไม่ใช่การเปลี่ยน official feature contract
และไม่ใช่หลักฐานว่าแต่ละฟีเจอร์มี causal effect ต่อราคาปิด

### 14.3 ตัวอย่าง config

```yaml
task1:
  features:
    return_lags: [1, 2, 3, 5, 10, 20]
    rolling_windows: [3, 5, 10, 20, 60]
    parity_windows: [3, 5, 10, 20]
    selected_columns:
      - previous_tick_parity
      - previous_tick_change_parity
      - odd_tick_ratio_3
      - tick_switch_ratio_3
      # ระบุคอลัมน์ที่ freeze ไว้ให้ครบ

  intraday:
    enabled: true
    availability_approved: true
    include_sequence_features: true
    include_overnight_gap_feature: true

  training:
    cv_splits: 5
    selection_metric: balanced_accuracy
    train_lookback_rows: 120
```

`train_lookback_rows` เปลี่ยนเฉพาะช่วง Train ที่ใช้ fit และ time-series CV ไม่ย้าย
boundary ของ Train/Validation/Test และไม่อนุญาตให้ข้อมูลอนาคตไหลกลับมาใน Train
ค่าที่สั้นเกินไปอาจทำให้คะแนนผันผวน จึงต้องเปรียบเทียบหลายช่วงและตรวจ class count,
CV score, Validation score และ train-validation gap พร้อมกัน

### 14.4 ขั้นตอนตัดสินใจ

1. กำหนด feature profiles, lookback values และ model grid ก่อนอ่านผลรอบนั้น
2. สร้างฟีเจอร์แบบ point-in-time และรัน leakage tests
3. Tune hyperparameter ด้วย expanding-window CV ภายใน Train
4. ใช้ Validation เปรียบเทียบ profile และตรวจ robustness gate
5. เลือกชุดที่ให้ผลสม่ำเสมอทั้ง `KBANK` และ `ADVANC`; อย่าเลือกจาก symbol เดียว
6. Freeze รายชื่อฟีเจอร์, lookback, preprocessing, model family และ hyperparameter
7. ใช้ Test เพียงหนึ่งครั้งหลัง freeze และห้ามย้อนกลับมาปรับจากผล Test

### 14.5 Checklist ก่อนยอมรับชุดฟีเจอร์ที่ลดแล้ว

- [ ] รายชื่อคอลัมน์ถูกบันทึกใน config และ manifest
- [ ] ทุกคอลัมน์มี availability ก่อน cutoff ที่ตรวจสอบได้
- [ ] Mutation test ยืนยันว่าการแก้ข้อมูลหลัง cutoff/ในอนาคตไม่เปลี่ยนฟีเจอร์
- [ ] CV balanced accuracy สูงกว่า baseline อย่างมีเหตุผล
- [ ] Validation balanced accuracy ไม่ได้ดีเฉพาะ symbol เดียว
- [ ] Train-validation gap ไม่เกิน gate
- [ ] Prediction ไม่ยุบเหลือ class เดียวโดยไม่ตั้งใจ
- [ ] Test/Holdout ไม่ถูกใช้เลือก feature, lookback หรือ hyperparameter
- [ ] ระบุชัดเจนว่า prototype 30m ยังไม่ใช่ official source หาก upstream gate ยังไม่ผ่าน

### 14.6 Overnight Gap Experiment

`overnight_gap_pct` วัดการเปลี่ยนแปลงจาก completed daily close ของวันซื้อขายก่อนหน้า
ไปยังราคาเปิดแท่ง intraday แรกของวันเป้าหมาย:

```text
overnight_gap_pct = intraday_first_open / previous_close - 1
```

ข้อมูลปัจจุบันไม่มี after-hours หรือ pre-market trades โดยตรง ชื่อนี้จึงหมายถึง gap
ระหว่างสอง endpoint เท่านั้น ค่าเริ่มต้นใน `experiment.yaml` ตอนนี้ตั้งเป็น
versioned Overnight Gap configuration นี้แล้ว แต่ยังมีสถานะ `PROVISIONAL_ONLY`
เพราะ intraday source เป็นชุด 10m ที่แปลงเป็น 30m จาก local MT5 data

ผล provisional Validation เมื่อเพิ่มจาก 15 เป็น 16 ฟีเจอร์ โดยคง split, lookback 120,
model grid และ seed เดิม:

| Symbol | Profile | CV balanced accuracy | Validation accuracy | Validation balanced accuracy |
|---|---|---:|---:|---:|
| ADVANC | parity 15f | 0.5648 | 0.6735 | 0.6798 |
| ADVANC | parity 15f + overnight gap | 0.5497 | 0.6122 | 0.6171 |
| KBANK | parity 15f | 0.6230 | 0.6327 | 0.6774 |
| KBANK | parity 15f + overnight gap | 0.6148 | 0.6735 | 0.7086 |

Overnight Gap ช่วย KBANK บน Validation โดยได้ Accuracy `0.6735` และ Balanced Accuracy
`0.7086` แต่ ADVANC ลดลงเมื่อเทียบกับรุ่น 15 ฟีเจอร์ ดังนั้นค่าเริ่มต้นถูกตั้งกลับมาเป็น
รุ่น Overnight ตาม configuration ที่ผู้รับผิดชอบเลือกใช้งาน ส่วนผล 15 ฟีเจอร์และผล
Walk-forward ยังคงเก็บไว้เป็นหลักฐานเปรียบเทียบ ห้ามใช้ Test/Holdout ตัดสินผลย้อนหลัง

### 14.7 Walk-forward Optimization และผลรอบ extended Train

เมื่อข้อมูล 30m มี coverage ย้อนหลังมากกว่าช่วง Train เดิม ให้ใช้
`src/task1/optimize.py` กับ `split_walk_forward_extended.yaml` เพื่อค้นหา profile,
lookback และ model จาก Train เท่านั้น คำสั่งตัวอย่าง:

```powershell
python -m src.task1.optimize `
  --master-data data/processed/task1-provisional/master_prices_v1_1.parquet `
  --intraday-data data/processed/task1-provisional/master_30m_from_10m.parquet `
  --shared-config data/processed/task1-provisional/split_walk_forward_extended.yaml `
  --experiment-config data/processed/task1-provisional/experiment_walk_forward_search.yaml `
  --expected-intraday-sha256 "<derived-30m-sha256>" `
  --run-id task1-walk-forward-search-v1
```

รอบค้นหาใช้ lookback `120`, `250`, `500`, `full` และ profile 8 แบบ พบว่าชุดที่ชนะ
บน Train CV ไม่ได้ชนะบน Validation ปัจจุบัน จึงต้องแยก CV winner ออกจากรุ่นที่พร้อม
เลื่อนเป็น baseline เสมอ

ผล full model search ของ shared parity baseline บน extended Train:

| Symbol | Model | Features | Lookback | Validation accuracy | Validation balanced accuracy |
|---|---|---:|---:|---:|---:|
| ADVANC | Gradient Boosting | 15 | 120 | 0.6735 | 0.6798 |
| KBANK | Logistic Regression | 15 | 120 | 0.6327 | 0.6774 |

ผลนี้ยืนยันว่า optimizer-selected profile ที่ลดเหลือ ADVANC 13 ฟีเจอร์ และ KBANK
11 ฟีเจอร์ ไม่ควรถูกใช้แทน configuration ที่กำลังใช้งาน เพราะ Validation ลดลง
ส่วนรุ่น Overnight Gap ยังคงเป็นรุ่นที่เลือกใช้สำหรับรอบ provisional ปัจจุบัน

ไฟล์หลักของรอบค้นหาอยู่ใน
`result/task1/task1-walk-forward-search-v1/` ได้แก่ `screen_results.csv`,
`permutation_importance_summary.csv`, `selection.json` และ `validation_summary.csv`
ส่วน full baseline อยู่ใน `result/task1/task1-walk-forward-baseline15-v1/`

Checklist ปิดรอบ walk-forward:

- [ ] Search ใช้ Train/time-series CV เท่านั้น
- [ ] Feature และ lookback ของแต่ละ symbol ถูกบันทึกใน selection artifact
- [ ] Permutation importance ถูกคำนวณแยกตาม Fold และไม่ใช้ค่าจาก Fold เดียว
- [ ] Baseline ถูกเทรนด้วย split เดียวกับ candidate เพื่อเทียบอย่างยุติธรรม
- [ ] Validation ถูกใช้หลัง freeze search เพื่อรายงาน/ตัดสิน promotion
- [ ] Test/Holdout ยัง untouched และไม่มีการเปิด `--evaluate-test`
- [ ] MLP ที่ไม่ converge หรือมี train-validation gap สูงไม่ถูกเลือกเพียงเพราะ CV สูง

### 14.8 Normalize direct SET export 30m

เมื่อได้รับ `SET_DATA_EXPORT.zip` ที่มี direct 30m CSV ของ KBANK และ ADVANC ให้ใช้
ตัวแปลงนี้ โดยไม่แก้ไข ZIP ต้นฉบับ:

```powershell
python -m src.task1.normalize_set_export_30m `
  --input-zip "<path-to-SET_DATA_EXPORT.zip>" `
  --output-dir "data/processed/task1-set-export-30m-v1" `
  --run-id "set-export-30m-provisional-v1"
```

ตัวแปลงจะเลือกเฉพาะ direct 30m stock members, สร้าง canonical Parquet และเขียน
`manifest.json`, `quality.json`, `coverage.json`, `cutoff_audit.csv` และ `checksums.json`
ใน output directory เดียวกัน ไฟล์หลักที่ใช้กับ pipeline คือ
`master_30m_set_export.parquet`

ผลจาก `SET_DATA_EXPORT.zip` รอบนี้มี KBANK 22,765 แถว และ ADVANC 22,761 แถว
ครอบคลุม `2019-01-02` ถึง `2026-08-31` ทั้งสอง symbol โดยผ่าน duplicate, timezone,
timestamp alignment, OHLC และ volume non-negative checks แต่ยังมี warning เรื่อง
timestamp semantics, bar completion, volume semantics และจำนวนแท่งต่อวันที่แตกต่างกัน
จึงมีสถานะ `PASS_WITH_WARNINGS / PROVISIONAL_ONLY` และยังไม่ควรเรียกว่า official
30m release

ตัวอย่างการรัน Task 1 ด้วยข้อมูลที่ normalize แล้ว (ยังไม่ประเมิน Test):

```powershell
python -m src.task1.train `
  --master-data "data/processed/task1-provisional/master_prices_v1_1.parquet" `
  --intraday-data "data/processed/task1-set-export-30m-v1/master_30m_set_export.parquet" `
  --shared-config "data/processed/task1-provisional/split.yaml" `
  --experiment-config "src/task1/experiment.yaml" `
  --expected-intraday-sha256 "<canonical-30m-sha256>" `
  --run-id "task1-set-export-overnight-gap-validation-v1"
```
## SET_DATA_EXPORT market-context experiment

The optional context path uses direct 30-minute `SET`, `SET50`, `BANK`, and
`ICT` bars. Each intraday feature includes only bars whose computed `bar_end`
is at or before 15:45 Asia/Bangkok. Context overnight gap uses the prior
completed session close. The source does not document timestamp/completion
semantics, so this workflow and every result it creates remain
`PROVISIONAL_ONLY`.

Normalize the immutable ZIP:

```powershell
python -m src.task1.normalize_set_context_30m `
  --input-zip "C:\Users\Alt 3\Downloads\SET_DATA_EXPORT.zip" `
  --output-dir data\processed\task1-set-export-context-30m-v1
```

The Train-only search contract is
`experiment_set_export_context_walk_forward.yaml`. It compares 120, 250, 500,
1,000, and full-history lookbacks with five predeclared feature profiles. Its
winner is then checked with chronological Train out-of-fold threshold tuning.
Threshold choices never use Validation or Test labels.

The current per-symbol provisional champion contract is
`experiment_set_export_symbol_champion.yaml`:

- ADVANC: Random Forest, seven reduced parity/overnight features, 500 Train rows.
- KBANK: Logistic Regression, 16 Overnight Gap features, 120 Train rows.

The recorded Validation results are in
`result/task1/task1-set-export-symbol-champion-v1`. Review
`validation_metrics.csv`, `validation_error_analysis.csv`, and
`validation_regime_summary.csv`. Test/Holdout remains unevaluated.

## Historical GitHub release guide — legacy 30m provisional model

This older guide is preserved for audit. For the selected coursework handoff,
use [submission/README.md](submission/README.md).

This section describes the reproducible source release. The trained `.joblib`
files, generated `result/` files, and processed datasets remain local artifacts
according to `.gitignore`; they should not be committed unless the team
explicitly agrees on an artifact-storage policy.

### Current provisional champion

| Symbol | Model | Features | Train lookback | Validation accuracy | Validation balanced accuracy |
|---|---|---:|---:|---:|---:|
| ADVANC | Random Forest | 7 | 500 rows | 59.18% | 60.79% |
| KBANK | Logistic Regression | 16 | 120 rows | 57.14% | 63.05% |

The model selection metric is `balanced_accuracy`. The reported values are
Validation-only and are not a Test/Holdout result. The current release is
`PROVISIONAL_ONLY` because the source export does not formally document its
30-minute timestamp and bar-completion semantics.

### Reproduce the release locally

Place the approved/provisional input files in the paths below, then run from
the repository root with Python 3.11:

```powershell
python -m src.task1.normalize_set_context_30m `
  --input-zip "C:\path\to\SET_DATA_EXPORT.zip" `
  --output-dir "data\processed\task1-set-export-context-30m-v1"

python -m src.task1.train `
  --master-data "data\processed\task1-provisional\master_prices_v1_1.parquet" `
  --intraday-data "data\processed\task1-set-export-30m-v1\master_30m_set_export.parquet" `
  --market-context-data "data\processed\task1-set-export-context-30m-v1\market_context_30m_set_export.parquet" `
  --shared-config "data\processed\task1-set-export-context-30m-v1\split_walk_forward.yaml" `
  --experiment-config "src\task1\experiment_set_export_symbol_champion.yaml" `
  --run-id "task1-set-export-symbol-champion-v1"
```

The command does not evaluate Test/Holdout. It writes local artifacts under
`result/task1/`, including `validation_metrics.csv`, the selected models, the
cutoff audits, and the error/regime reports.

### What belongs in the GitHub commit

Commit the reusable implementation and experiment specification:

```text
src/task1/*.py
src/task1/README.md
src/task1/experiment_set_export_context_walk_forward.yaml
src/task1/experiment_set_export_threshold_selected.yaml
src/task1/experiment_set_export_symbol_champion.yaml
tests/task1/*.py
```

Do not add raw data, processed Parquet files, `.joblib` models, prediction
exports, Python caches, or secret API tokens. If the team later needs to share
the trained model itself, use an approved artifact registry or a deliberately
versioned release file with its checksum.

### Suggested commit sequence

Use small, reviewable commits:

```text
feat(task1): add cutoff-safe market context normalization
feat(task1): add train-only threshold tuning and diagnostics
test(task1): cover context leakage and threshold selection
docs(task1): document provisional champion and reproducibility
```

If the working tree already contains all four logical changes and the team
prefers one commit, use:

```text
feat(task1): add reproducible provisional ML champion pipeline
```

Before pushing, review the staged file list and confirm that no data, model,
secret, or unrelated teammate change is included:

```powershell
git status --short
git diff --check
git diff --cached --name-status
git diff --cached --stat
```

Then push the current branch and open a Pull Request for review:

```powershell
git push -u origin task/1-Plan
```

The push command is intentionally shown for the current branch; it does not
run automatically as part of this work.
