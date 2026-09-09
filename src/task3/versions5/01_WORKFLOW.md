# Task 3 v5 — Controlled Research Workflow

## 1. Purpose

v5 เป็นการเริ่มงานวิจัยใหม่และรันหลักฐานใหม่ทั้งหมดสำหรับการทำนาย official close
ของ `KBANK` และ `ADVANC` จากข้อมูลที่พร้อมใช้จริง ณ prediction cutoff

เป้าหมายไม่ใช่ค้นหา combination ที่คะแนนดีที่สุดจาก full grid แต่ตอบคำถามทีละขั้นว่า:

1. Target representation ใดเหมาะกับโจทย์ภายใต้ metric ของรายวิชา
2. Information source ใดเพิ่ม signal
3. Feature family ใดเพิ่มประโยชน์จาก information ที่ยอมรับแล้ว
4. Model family ใดใช้ information set เดียวกันได้ดีที่สุด
5. Gain ยังคงอยู่หลัง tuning, ablation และ robustness หรือไม่
6. ระบบที่ freeze แล้วผ่าน untouched final test หรือไม่

Core principle:

```text
Research question
  → pre-declared experiment
  → implementation and run
  → validation evidence
  → human PROMOTE / PARK / REJECT
  → next experiment
  → freeze
  → one final test
```

ลำดับ phase ที่บังคับใช้:

```text
PROTOCOL
   ↓
DATA READINESS / QUALITY GATES   (DQ01-DQ10)
   ↓
SPLIT + SCORING MANIFEST FREEZE
   ↓
BASELINE
   ↓
TARGET SELECTION
   ↓
DATA / INFORMATION EXPERIMENTS
   ↓
FEATURE EXPERIMENTS
   ↓
MODEL EXPERIMENTS
```

Dataset และ cleaning convention ต้องถูก fix ก่อนเปรียบเทียบ method ใด ๆ มิฉะนั้นสิ่งที่ดูเหมือน
model improvement อาจเป็นผลของ preprocessing/data difference แทน ดังนั้น DATA READINESS
เป็น phase ของตัวเองและแยกขาดจาก Phase 2 (`Data / Information Screening`) ซึ่งเป็นการ
*ทดลองเพิ่ม* SET index, sector และ peers ในภายหลัง

## 2. Restart boundary

- ทุก experiment, prediction, metric, decision และ freeze ของ v5 ต้องสร้างใหม่ภายใต้ v5
- ห้ามนำผลหรืออันดับจาก v1–v4 มาเลือก target, data, feature, model หรือ threshold ของ v5
- เอกสารผล version ก่อนหน้าไม่ใช่ input ของกระบวนการตัดสิน v5
- Code เดิมอาจนำกลับมาใช้หลัง audit และ verification ใหม่ แต่การ reuse code ไม่เท่ากับ reuse evidence
- Raw data ที่เป็น immutable point-in-time input อาจใช้ได้เมื่อ protocol ระบุ version,
  availability และ checksum ชัดเจน; derived dataset ต้อง rebuild หรือ verify ตามกติกา v5
- ทุกสถานะเริ่มที่ `NOT_STARTED`; ไม่มี candidate เดิมถูกยกเป็น champion โดยอัตโนมัติ

## 3. Contracts ที่ใช้ตลอด v5

### 3.1 Output และ target representation

ผลลัพธ์ของ Task 3 ยังคงเป็น official close หน่วยบาทต่อหุ้น

Phase 0 อาจเปรียบเทียบ target representation ที่ลงทะเบียนล่วงหน้า เช่น raw close,
simple cutoff-to-close return และ log cutoff-to-close return โดยใช้ data, folds,
feature set และ anchor models เดียวกัน จากนั้น Human ต้องอนุมัติหนึ่ง representation และ freeze
ก่อนเริ่ม Phase 1

หาก representation ไม่ใช่ราคาโดยตรง ต้องกำหนด inverse transform แบบ deterministic
และประเมิน primary metric บนราคาปิดหน่วยบาทเสมอ

### 3.2 Metrics

Primary metric ตามข้อกำหนดของรายวิชาคือ:

```text
RMSE ของ predicted official close หน่วยบาท
```

คำนวณและตัดสินแยก `KBANK` กับ `ADVANC` บน prediction population เดียวกับ comparator
ต้องรายงานผลรวมข้าม development folds ภายในหุ้นแต่ละตัวและผล per-fold
ตามวิธี aggregation ที่ freeze ใน protocol

Secondary metrics อย่างน้อยประกอบด้วย:

- `OOS R²` เทียบ no-change/persistence baseline
- `MAE` ของราคาปิดหน่วยบาท
- Directional accuracy ของ cutoff-to-close move เมื่อ target/cutoff รองรับ
- Mean signed error, P95 absolute error และ error-in-ticks เมื่อ protocol อนุมัติสูตรแล้ว

OOS R² ใช้ตอบว่า candidate สร้าง squared-error gain เหนือ baseline ง่ายหรือไม่
แต่ไม่ใช้พลิกคำตัดสินที่ประกาศให้ RMSE เป็น primary หลังเห็นผล

### 3.3 Split และ test isolation

- ใช้ chronological split เท่านั้น ห้าม random split
- Development ใช้ walk-forward folds ที่ freeze และเหมือนกันสำหรับ experiment ที่เปรียบเทียบกัน
- Fit scaler, imputer, winsorization, feature selection และ learned preprocessing บน training fold เท่านั้น
- Group ตาม trading day และ purge/gap เมื่อ label windows อาจ overlap
- Final test เป็น future holdout ที่ล็อกไว้ ห้ามใช้เลือก target, data, feature, model,
  hyperparameter, threshold, pass criteria หรือ robustness rule
- ห้ามเปิด test contents แม้เพื่อ EDA, calibration, debugging หรือเช็กว่าระบบน่าจะผ่านหรือไม่

### 3.3.1 Data readiness

ก่อน baseline ใด ๆ ข้อมูลต้องผ่าน hard gates `DQ01`-`DQ10` (ดู `03_PROTOCOL.md` §2.1)
และผลลัพธ์ต้องถูก freeze เป็น `registries/scoring_manifest.json`

กฎเหล็กของ phase นี้: **เกณฑ์ที่ตัดวันออกจาก scoring population ต้องคำนวณได้จากข้อมูลที่มี
จริง ณ cutoff เท่านั้น** ตัวชี้วัดที่ต้องรอ official close หรือ official daily volume
(เช่น volume reconciliation) เป็น diagnostic เท่านั้น ห้ามใช้ตัดวัน เพราะการเลือก population
ด้วยข้อมูลอนาคตคือ look-ahead ในตัวมันเอง

### 3.4 Point-in-time และ leakage

ทุก feature ต้องมี actual availability timestamp ไม่เกิน cutoff ของ observation นั้น
ข้อมูลที่ publish ภายหลังห้ามอาศัย calendar date อย่างเดียวเพื่อถือว่าพร้อมใช้

Boundary ต้องเป็น argument บังคับของ loader และกรองก่อนข้อมูลเข้ากระบวนการ
rolling/expanding calculations ต้องไม่เห็นอนาคต และ gate ต้องรันหลังการตัดสิทธิ์ข้อมูลแล้ว

ก่อนรันจริงต้องมีอย่างน้อย:

- boundary tests รอบ cutoff และ split edges
- FULL-vs-TRUNCATED metamorphic equality test
- forbidden-future perturbation test
- training-only preprocessing test
- label availability test ทุก fold

### 3.5 Comparison population

Candidate และ parent/baseline ต้องถูก score บน symbol, dates, folds และ coverage เดียวกัน
กติกา missing prediction, fallback, eligibility, rounding และ minimum coverage
ต้องประกาศก่อนรัน ห้ามตัดวันที่ candidate แพ้ออกจากการเปรียบเทียบ

## 4. Experiment control

### 4.1 Pre-declaration

ทุก experiment ต้องมี spec ที่อนุมัติก่อนรัน ระบุอย่างน้อย:

- `experiment_id`, phase และ parent/champion
- research question และ economic rationale
- major hypothesis ที่เปลี่ยนเพียงหนึ่งแกน
- frozen target, data, features, model, folds และ metrics ที่ไม่เปลี่ยน
- exact config, seed และ compute budget
- pass/park/reject criteria
- expected artifacts และ failure handling

แก้ spec หลังเห็นผลไม่ได้ หากต้องเปลี่ยนให้สร้าง revision หรือ experiment ID ใหม่
และรักษาประวัติเดิมไว้

### 4.2 Champion–challenger

```text
Current champion
       │
       └── Challenger: change one major hypothesis
                    │
                 evaluate
             ┌──────┼──────┐
             │      │      │
          PROMOTE  PARK   REJECT
```

- `PROMOTE`: ผ่าน primary RMSE gate, stability/coverage gates และ Human อนุมัติ
- `PARK`: evidence mixed, model-dependent หรือมี economic rationale สำหรับ interaction check
- `REJECT`: ไม่ผ่านเกณฑ์หรือ complexity เพิ่มโดยไม่มี incremental benefit ที่พอ
- Technical failure ไม่ใช่ `REJECT`; ต้องแก้ defect หรือปิดเป็น failed run ตาม protocol
- เก็บทุก result รวม failure, PARK และ REJECT ห้ามลบเพื่อทำให้ history ดูดีขึ้น

### 4.3 Anchor models

Phase 2–3 ใช้ anchor models ที่ config คงที่สองประเภท:

1. `A0_RIDGE`: StandardScaler ที่ fit เฉพาะ training fold ตามด้วย Ridge config คงที่
2. `A1_EXTRATREES`: ExtraTrees แบบ fixed configuration และ frozen seed ต่อ fold

การใช้สอง anchor ลดความเสี่ยงที่ information/feature screening จะคัดเฉพาะสิ่งที่เหมาะกับ
model family เดียว ทั้งสองยังไม่ทำ heavy tuning ในช่วง screening

### 4.4 Adaptive budget

- ไม่ทำ full `Data × Feature × Model` grid
- ลงทะเบียน sibling challengers และ budget ก่อนเห็นผล sibling แรก
- เปลี่ยนหนึ่ง major hypothesis ต่อ confirmatory experiment
- จำกัด interaction experiments เฉพาะ PARK families ที่มีเหตุผลและ budget ล่วงหน้า
- ห้ามสร้าง descendants จากผลที่ไม่มีสิทธิ์เดินต่อ

## 4.5 DATA READINESS phase

### Question

ข้อมูลที่จะใช้เปรียบเทียบทุก method ถูกต้อง ครบ และเป็น point-in-time จริงหรือไม่?

### Work

1. รัน `pipeline.dataquality` บน PIT snapshot ของ v5
2. ผ่าน `DQ01`-`DQ10` ทั้งหมดเป็น HARD
3. Freeze `registries/scoring_manifest.json` และ `registries/development_folds.json`
4. รายงาน distribution ของ price, volume, gap target, origin staleness และ coverage

### Gate

Baseline, target selection และทุก experiment ถัดไปต้องอ่าน population จาก scoring manifest
เดียวกัน และ runner ต้อง re-derive population ใหม่แล้วเทียบ digest กับ manifest ทุกครั้ง
ถ้าไม่ตรงให้หยุดรัน

## 5. PHASE 0 — Research Protocol + Target Freeze

### Question

ระบบกำลังตอบคำถามอะไร และจะพิสูจน์อย่างไรโดยไม่ใช้ final test?

### Work

1. Freeze research question, symbols, prediction cutoff, deadline และ official-close output
2. Pin point-in-time input versions, availability rules และ permitted development period
3. Define chronological walk-forward folds และ lock final test จาก metadata โดยไม่เปิด contents
4. Predeclare target candidates และ target-selection experiment
5. Freeze primary `price RMSE`; define OOS R² และ secondary metrics
6. Define naive baselines, comparison population, leakage gates และ evidence schema
7. Run target screening เฉพาะ development folds ด้วย minimal fixed information/features
   และ fixed anchor models
8. Human เลือกและอนุมัติ target representation แล้ว freeze พร้อม inverse transform

### Gate

Phase 0 ผ่านเมื่อ protocol, test lock, leakage checks, metric implementation และ target decision
ได้รับอนุมัติและทำซ้ำได้ หากยังเลือก target ไม่ได้ให้ `PARK` research question หรือเปิด
predeclared additional evidence; ห้ามใช้ final test เป็นตัวตัดสิน

## 6. PHASE 1 — Baseline Pipeline

### Question

โจทย์ยากเพียงใด และ pipeline ง่ายที่สุดทำงานถูกต้องครบวงจรหรือไม่?

### Work

- สร้าง no-change/persistence baseline จาก cutoff price
- สร้าง historical-mean baseline ตาม target ที่ freeze โดย fit ต่อ training fold
- สร้าง `B2_OLS_F0` แบบ OLS + intercept + pseudoinverse โดยไม่ scaling/regularization
- รัน end-to-end: load → target → features → split → fit → predict → inverse → evaluate → record
- บันทึก per-fold predictions, RMSE, OOS R², secondary metrics, coverage และ timing
- ตรวจ reproducibility, input/config/code digests และ failure paths

### Gate

Phase 1 ผ่านเมื่อ baseline ทั้งระบบถูกต้อง ทำซ้ำได้ และเป็น reference configuration ที่ freeze
สำหรับ Phase 2 ไม่ได้บังคับว่า learned model ต้องชนะ naive baseline เพื่อให้ศึกษาความยากของโจทย์ต่อ
แต่ผลลัพธ์ต้องครบและไม่มี leakage

## 7. PHASE 2 — Data / Information Screening

### Question

แหล่งข้อมูลใดเพิ่ม predictive information เหนือ target-stock-only baseline?

### Ladder

```text
D0  Target-stock information
D1  + Market
D2  + Sector
D3  + Peers
D4  + Liquidity / volatility context
D5  + Macro / cross-asset เมื่อ availability และ horizon รองรับ
D6  + Text / events เฉพาะเมื่อ timestamp เชื่อถือได้
```

### Rules

- Freeze target, folds, metrics, standard transforms และสอง anchor models
- Challenger เปลี่ยน data family หลักเดียวตาม spec
- ใช้ transformation มาตรฐานเทียบกัน เช่น return/volatility/relative return
- Source ใหม่ต้องมี economic rationale, availability timestamp, coverage และ quality audit
- PROMOTE/PARK/REJECT แยกต่อหุ้นตามเกณฑ์ที่ลงทะเบียน
- ไม่ tune model หนักและไม่ค้น feature สูตรจำนวนมากใน Phase นี้

Phase จบด้วย frozen accepted information sources และรายการ PARK สำหรับ interaction check

## 8. PHASE 3 — Feature Family Screening

### Question

เมื่อ data sources คงที่แล้ว feature family ใดเพิ่ม incremental value?

### Families

```text
F0  Core price / return
F1  Momentum / reversal
F2  Volatility
F3  Liquidity / volume
F4  Market-relative
F5  Sector / peer-relative
F6  Fundamentals / macro เมื่อ horizon รองรับ
```

### Rules

- Freeze target, accepted data sources, folds, metrics และ anchor models
- Feature ทุกตัวต้องมีสูตร, lookback, minimum history, missing policy และ availability proof
- เปลี่ยน feature family หลักเดียวต่อ experiment
- Feature selection ที่เรียนรู้จากข้อมูลต้อง fit ภายใน training fold
- จำกัด interaction check ที่ลงทะเบียนสำหรับ PARK families; ไม่ทำทุก combination
- ยังไม่ tune anchor models หนัก

Phase จบด้วย frozen feature pool สำหรับ model comparison

## 9. PHASE 4 — Model Comparison

### Question

Model family ใดใช้ frozen information set ได้ดีที่สุดภายใต้ protocol เดียวกัน?

### Candidate families

```text
M0  Naive baselines
M1  Ridge / Elastic Net
M2  Random Forest
M3  XGBoost
M4  LightGBM
M5  Shallow neural network / MLP
M6  Sequence model เฉพาะเมื่อ sample size และ temporal representation รองรับ
```

ANN อย่างน้อยหนึ่งแบบต้องอยู่ใน comparison เพื่อให้ตรง requirement ของรายวิชา
ทุก model ใช้ target, data, feature pool, folds, scoring population และ evaluation เดียวกัน
ใช้ reasonable fixed/default budget ที่ลงทะเบียน ไม่ทำ broad tuning ใน Phase นี้

Phase จบด้วย ranking ตาม primary RMSE และเลือก 1–2 finalists โดยใช้ tie-break/stability gates
ที่ประกาศก่อนรัน

## 10. PHASE 5 — Finalist Tuning

### Question

การปรับ hyperparameter แบบจำกัดช่วย finalists โดยไม่ overfit validation หรือไม่?

### Rules

- Tune เฉพาะ 1–2 finalists ที่มีสิทธิ์จาก Phase 4
- Search space, optimizer/sampler, seed, trial budget และ early stopping ต้อง predeclare
- Objective หลักเป็น walk-forward price RMSE เดิม
- Preprocessing และ early-stopping data ต้องไม่ข้าม fold
- เปรียบเทียบ tuned model กับ untuned finalist และ current champion บน folds เดียวกัน
- ห้ามเพิ่ม data/feature family ใหม่ใน Phase นี้

Phase จบด้วยหนึ่ง proposed champion ต่อหุ้น หรือกฎ shared model ที่ protocol อนุมัติไว้ล่วงหน้า

## 11. PHASE 6 — Ablation, Interaction and Robustness

### Question

Gain ของ proposed champion มาจากส่วนใดและคงทนพอสำหรับ final freeze หรือไม่?

### Ablation

ทำ leave-one-family-out บน proposed champion:

```text
Champion
  ├── without Momentum
  ├── without Volatility
  ├── without Liquidity
  ├── without Market
  ├── without Sector
  └── without Peers
```

ทำเฉพาะ family ที่อยู่ใน champion จริง และวัด RMSE degradation เทียบ champion
Interaction checks เพิ่มได้เฉพาะรายการ PARK ที่ลงทะเบียนก่อน Phase 6 และมี budget จำกัด

### Robustness

- per-fold และ worst-fold performance
- predeclared calendar periods และ volatility/market regimes ภายใน development data
- residual/error distribution, bias และ tail error
- coverage, missingness, data quality และ fallback frequency
- feature-importance stability เมื่อความหมายของ model รองรับ
- sensitivity ต่อ reasonable hyperparameter perturbations
- leakage, timestamp และ reproducibility audit รอบสุดท้าย

Robustness ห้ามอ่าน final test และห้ามนิยาม regime/slice หลังเห็นผลเพื่อเลือกเฉพาะช่วงที่ชนะ

## 12. FREEZE checkpoint

หลัง Phase 6 ผ่าน Human ต้องอนุมัติ immutable final manifest ต่อระบบที่มีสิทธิ์ ระบุ:

```text
Research question and target representation
Data sources and exact versions
Feature definitions and ordering
Model family and hyperparameters
Preprocessing and fit policy
Cutoff, availability and fallback logic
Training/refit procedure
Primary and secondary metrics
Final-test population and evaluation command
Code, config and input digests
```

หากยังมี search, tuning, feature decision, threshold หรือ acceptance criterion ค้างอยู่
สถานะคือ `NOT_READY` และห้ามเปิด final test

## 13. PHASE 7 — One Untouched Final Test

### Rules

1. ตรวจ final manifest, digests, test authorization และ execution environment
2. เปิด final test ครั้งเดียวตาม read/evaluation plan ที่ freeze
3. Fit/refit และ predict เฉพาะ procedure ที่ manifest อนุญาต
4. รายงาน price RMSE เป็น primary แยกต่อหุ้น พร้อม OOS R², secondary metrics
   และ predeclared time slices; pooled-across-symbols ใช้ได้เฉพาะ diagnostic
5. รายงาน coverage, failures, assumptions และ deviations ทั้งหมด
6. Human รับรอง final interpretation และปิด v5 เป็น `DONE`

หากผลไม่ดีให้รายงานตามจริง ห้ามกลับไปปรับแล้วเรียกการอ่าน test เดิมซ้ำว่า final test
เมื่อพัฒนาต่อ test เดิมต้องถือเป็น development information และใช้ future holdout ใหม่

## 14. Human and AI responsibilities

Human เป็นเจ้าของ research question, target decision, allowed data, cutoff, split/test policy,
primary metric, pass criteria, budget, promotion/freeze และ final interpretation

AI ช่วย implement pipeline/features/models, สร้าง config, รัน folds, aggregate metrics,
ตรวจ inconsistency, สร้าง draft report และอัปเดต registry หลัง Human ตัดสิน

AI ห้ามเปลี่ยน target/metric/split/criteria เงียบ ๆ, ใช้ test เพื่อ tune, promote อัตโนมัติ,
เพิ่ม post-cutoff data, ลบ failed experiments หรือ rewrite history

## 15. Conditions before the first run

ห้ามเริ่ม Phase 0 experiment จนกว่า `03_PROTOCOL.md` และ registry ที่เกี่ยวข้องจะปิดอย่างน้อย:

- cutoff, target candidates และ inverse transforms
- exact development/test boundaries และ walk-forward folds
- price-RMSE aggregation และ OOS R² baseline formula
- baseline definitions และ comparison population
- leakage/availability/missing/fallback rules
- PROMOTE/PARK/REJECT thresholds และ tie-break
- experiment IDs, budgets, artifact paths และ owner approval fields

การอนุมัติ workflow นี้เป็นการอนุมัติลำดับวิจัย ไม่ใช่การอนุมัติค่าที่ยังเป็น `PENDING`
หรือการอนุญาตให้เปิด final test
