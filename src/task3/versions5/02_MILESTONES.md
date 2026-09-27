# Task 3 v5 — Milestones and Acceptance Criteria

## 1. Purpose

เอกสารนี้แปลง workflow ของ v5 เป็นงานส่งมอบที่ตรวจรับได้ ตั้งแต่ Phase 0 ถึง Phase 7
ทุก Phase ต้องมีหลักฐานใหม่ของ v5 และ owner acceptance ก่อนส่งต่อ

สูตร ค่าจริง boundaries และ thresholds อยู่ใน `03_PROTOCOL.md` และ registries
เอกสารนี้กำหนดว่าแต่ละ Phase ต้องพิสูจน์อะไร ไม่ใช้แทน protocol

## 2. Global completion rules

### 2.1 Status fields

| Field | Values | Meaning |
|---|---|---|
| `work_status` | `NOT_STARTED`, `IN_PROGRESS`, `AWAITING_ACCEPTANCE`, `DONE`, `REOPENED` | สถานะการทำงานของ revision |
| `readiness` | `NOT_READY`, `READY`, `LOCKED` | พร้อมเริ่ม Phase ถัดไปหรือ test ยังถูกล็อก |
| `decision` | `PENDING`, `PROMOTE`, `PARK`, `REJECT`, `FREEZE`, `REPORT_ONLY` | คำตัดสินของ experiment/Phase |
| `blockers` | รายการ issue, owner และ evidence ที่ต้องใช้ปิด | เหตุที่ยังส่งต่อไม่ได้ |

`DONE` หมายถึงงานตามขอบเขตถูกส่งมอบและรับรอง ไม่ได้แปลว่า challenger ชนะ
Phase อาจจบแบบ `DONE + READY + REJECT` เมื่อหลักฐานครบและ parent เดิมเดินต่อได้

### 2.2 Evidence rules

ทุก Phase ต้องเชื่อมต่อได้ระหว่าง:

- protocol/registry/spec revision ที่อนุมัติก่อนรัน
- experiment ID, run ID และ parent/champion
- code, config, input และ environment digests
- per-fold predictions, metrics, coverage และ failures
- decision แยกต่อหุ้นพร้อมเหตุผล
- owner acceptance และ timestamp

เก็บผล `PARK`, `REJECT`, failed และ inconclusive ทั้งหมด ห้ามเขียนทับ run เดิม

### 2.3 Frozen-input changes

หากพบ defect ใน target, split, leakage rule, data, code หรือ config ที่ downstream ใช้แล้ว:

1. หยุดงานที่ได้รับผลกระทบ
2. ทำ impact analysis
3. ระบุ evidence เดิมเป็น `INVALIDATED` เมื่อพิสูจน์ว่าใช้ต่อไม่ได้
4. สร้าง revision/run ใหม่โดยรักษาประวัติเดิม
5. ถอน readiness ของ Phase ที่พึ่งหลักฐานนั้น

การแก้ defect ไม่ทำให้ final test ที่เปิดแล้วกลับเป็น untouched

## 3. Milestone map and initial status

```text
M0  Protocol + Target Freeze
 ↓
MD  Data Readiness (DQ01-DQ10) + Scoring Manifest Freeze
 ↓
M1  Baseline Pipeline
 ↓
M2  Data / Information Screening
 ↓
M3  Feature Family Screening
 ↓
M4  Model Comparison
 ↓
M5  Finalist Tuning
 ↓
M6  Ablation / Interaction / Robustness
 ↓
MF  Final Freeze
 ↓
M7  One Untouched Final Test
```

| Milestone | Work status | Readiness | Decision | Evidence |
|---|---|---|---|---|
| `M0` | `DONE` (rev 5.2) | `READY` | `FREEZE` | Target `T3_LOG_RETURN` freeze 2026-09-10 บน `F0_V52_SCALE_FREE`; `registries/target_manifest_v52.json`; รุ่น 5.1 (`T1_GAP`) SUPERSEDED |
| `MD` | `DONE` | `READY` | `FREEZE` | `DQ01`-`DQ10` PASS; accept 2026-09-10; 1,119 sessions |
| `M1` | `DONE` (rev 5.2) | `READY` | `FREEZE` | rerun บน T3 + scale-free; ADVANC `B1_TRAIN_MEAN` ชนะ `B0` 0.11% ตัวเดียวในโปรเจกต์ **แต่ชัยชนะนี้หายไปภายใต้ T1** (run `v52-t1-20260910`) ใต้ T1 ไม่มีอะไรชนะ `B0`; run `v52-20260910` |
| `M2` | `DONE` (rev 5.2) | `READY` | `REJECT` | ทุก information family = `REJECT`, ADVANC sector/peer = `DATA_UNAVAILABLE`; accept 2026-09-10; champion `D0_TARGET_STOCK_ONLY`; ยืนยันซ้ำใต้ T1 (`v52-t1-20260910`); `registries/accepted_information_set_v52.json`; runs `m2-intraday-run-c/d-20260910` |
| `M3` | `DONE` | `READY` | `FREEZE` | owner accepted 2026-09-10; F0+F1 frozen for both symbols; F2/F3 REJECT; `registries/feature_registry_v52.json` |
| `M4` | `DONE` | `NOT_READY` | `REJECT` | Owner accepted 2026-09-11; ไม่มี finalist ทั้งสองหุ้นตามกฎเดิม; bounded M5-R exception was approved and recorded separately; `13_M4_MODEL_COMPARISON_REPORT.md` §7 |
| `M5` | `DONE` | `READY` | `PROMOTE` | Owner accepted nested/shrunk Ridge for both symbols 2026-09-11; runs `m5-tuning-run-a/b-20260911` PASS and reproduce exactly |
| `M6` | `DONE` | `READY` | `PROMOTE` | Owner accepted both `FREEZE_ELIGIBLE` candidates 2026-09-11; runs `m6-robustness-run-a/b-20260911` PASS and reproduce exactly |
| `MF` | `AWAITING_ACCEPTANCE` | `NOT_READY` | `PENDING` | Implementation committed; two development-only dry runs PASS 17/17 gates and reproduce; `final_system_manifest_v52.json` awaits owner freeze |
| `M7` | `NOT_STARTED` | `LOCKED` | `PENDING` | Final test ยังห้ามอ่าน |

## 4. M0 — Research Protocol and Target Freeze

### Objective

สร้างกติกาการวิจัยที่ตรวจสอบได้ ล็อก final test และเลือก target representation
ด้วย development evidence โดยไม่เปลี่ยน output requirement ที่ต้องรายงาน official close หน่วยบาท

### Entry gate

- `01_WORKFLOW.md` ได้รับอนุมัติ
- ระบุผู้มีสิทธิ์อนุมัติ target, protocol และ test opening
- ระบุขอบเขตข้อมูลที่อ่านได้เพื่อออกแบบและ calibration โดยไม่เปิด final test contents

### Required work

- เขียน research question, symbols, cutoff/deadline และ prediction semantics
- Pin data versions/checksums, availability contract และ immutable raw-input policy
- กำหนด chronological development/test boundaries, walk-forward folds, purge/gap และ minimum history
- Predeclare target candidates, common minimal features, anchor models และ target-selection budget
- Implement deterministic target/inverse transforms พร้อม round-trip/boundary tests
- กำหนด primary price RMSE; OOS R²/no-change baseline และ secondary metrics
- กำหนด comparison population, coverage, fallback, missing prediction และ rounding rules
- Implement leakage/metamorphic tests และ metric reference tests
- รัน target-selection experiments บน development folds เท่านั้น
- Human ตัดสิน target representation ต่อหุ้นหรือ shared rule ที่ predeclare แล้ว

### Deliverables

- Approved `03_PROTOCOL.md`
- Split, input, target, metric และ test-lock registries
- Target experiment specs/configs/results และ decision record
- Leakage/availability/metric verification report
- Frozen target manifest พร้อม inverse-transform definition

### Exit gate

- Target representation ได้รับอนุมัติและ freeze
- Primary/secondary metrics คำนวณถูกต้องและใช้ population เดียวกัน
- Development folds ทำซ้ำได้และ final test ยังไม่ถูกอ่าน
- Leakage gates ผ่านทุกกรณีบังคับ
- ไม่มีค่า `PENDING` ที่ Phase 1 ต้องใช้

### Failure path

หาก target evidence ไม่ชัดให้ใช้ `PARK` หรือ additional experiment ที่ลงทะเบียนไว้ล่วงหน้า
ห้ามเลือกจาก final test หากพบ leakage/metric defect ให้ `REOPENED` และ rerun เฉพาะขอบเขต
ที่ impact analysis ระบุ

## 4.5 MD — Data Readiness and Scoring Manifest Freeze

### Objective

ทำให้ dataset และ cleaning convention คงที่ก่อนเปรียบเทียบ method ใด ๆ เพื่อไม่ให้
ranking ปนกับ preprocessing choice

### Entry gate

- `03_PROTOCOL.md` §2.1-§2.3 อนุมัติแล้ว
- PIT snapshot สร้างแล้วและ sealed partition ยังไม่ถูกอ่าน

### Required work

- รัน `python -m src.task3.versions5.pipeline.dataquality`
- ผ่าน `DQ01`-`DQ10` ทั้งหมด
- Freeze `registries/scoring_manifest.json` และ `registries/development_folds.json`
- รายงาน distribution: price, volume, gap target, origin staleness, coverage ต่อปี/หุ้น/fold

### Deliverables

- `artifacts/task3/v5/data_readiness/<run-id>/data_quality_report.json`
- `artifacts/task3/v5/data_readiness/<run-id>/session_facts.parquet` (per symbol-day facts)
- `scoring_manifest.json` พร้อม `eligible_dates_sha256`
- รายการ session ที่ถูกตัดพร้อม class และเหตุผล

### Exit gate

- ทุก gate PASS
- ทุก runner ถัดไป re-derive population แล้ว digest ตรงกับ manifest
- เกณฑ์ที่ตัดวันทั้งหมดเป็น point-in-time; เกณฑ์ retrospective เป็น report เท่านั้น

## 5. M1 — Baseline Pipeline

### Objective

สร้าง reference pipeline ที่ง่าย ถูกต้อง ทำซ้ำได้ และวัดความยากของโจทย์ก่อนเพิ่มข้อมูลหรือ complexity

### Entry gate

- `M0 = DONE + READY` และ `MD = DONE + READY`
- Target, folds, metrics, leakage rules และ test lock freeze แล้ว
- Baseline specs/configs และ pass criteria ได้รับอนุมัติก่อนรัน

### Required work

- Implement no-change/persistence baseline
- Implement training-fold historical-mean baseline
- Implement `B2_OLS_F0` แบบ OLS + intercept + pseudoinverse โดยไม่ scaling/regularization
- รัน end-to-end สำหรับทั้งสองหุ้นบน development folds
- เก็บ predictions, price RMSE, OOS R², MAE, coverage, timing และ diagnostics
- ตรวจ deterministic replay, serialization, missing/fallback และ error handling

### Deliverables

- Baseline experiment specs/configs
- Per-fold predictions และ metrics
- Baseline comparison/reproducibility report
- Frozen baseline/reference manifest สำหรับ `M2`

### Exit gate

Pipeline ผ่าน leakage และ reproducibility gates, comparator population ตรงกัน,
evidence ครบทั้งสองหุ้น และ Human รับรอง reference baseline

Learned model ไม่จำเป็นต้องชนะ naive baseline เพื่อให้ milestone จบ แต่ failure ต้องถูกรายงาน
และห้ามอ้างว่ามี predictive signal

## 6. M2 — Data / Information Screening

### Objective

ทดสอบว่า market, sector, peers, liquidity/volatility context และ external information
เพิ่ม signal เหนือ reference information set หรือไม่

### Entry gate

- `M1 = DONE + READY`
- Data ladder, sources, order, economic rationale และ sibling budget predeclare แล้ว
- สอง anchor models และ standard transforms freeze แล้ว

### Frozen inputs

Target, folds, primary/secondary metrics, baseline definitions, feature transforms,
anchor-model configs, comparison population และ promotion rules

### Variable

หนึ่ง major data/information family ต่อ confirmatory experiment

### Required work

- Audit source provenance, actual availability timestamp, coverage และ quality ก่อนใช้
- Run registered challengers ตาม ladder โดยไม่ข้าม dependency
- Compare parent/challenger บน dates/folds เดียวกันด้วย anchor models ทั้งสอง
- Record per-symbol `PROMOTE`, `PARK` หรือ `REJECT`
- รักษา PARK list และ interaction rationale โดยไม่รัน full combination grid

### Deliverables

- Data-source contracts/manifests
- Experiment specs/configs/predictions/metrics
- Data-screening report และ registry decisions
- Frozen accepted information set สำหรับ `M3`

### Exit gate

ทุก predeclared branch มี terminal decision หรือ stopping-rule record, accepted sources
มี point-in-time proof และ Human freeze information set สำหรับ Phase ถัดไป

### Failure path

Source ที่ timestamp/quality พิสูจน์ไม่ได้ให้ `REJECT` หรือหยุดเป็น data failure
ห้ามเติมข้อมูลย้อนหลังหรือใช้ same-day release ที่ยังไม่พร้อม ณ cutoff

## 7. M3 — Feature Family Screening

### Objective

ทดสอบ incremental value ของ feature families บน information sources ที่ freeze แล้ว

### Entry gate

- `M2 = DONE + READY`
- Feature-family order, definitions, lookbacks, budget และ interaction policy predeclare แล้ว
- Feature builders และ training-only preprocessing tests พร้อมใช้

### Frozen inputs

Target, accepted data sources, folds, metrics, anchor models, comparison population และ gates

### Variable

หนึ่ง major feature family ต่อ confirmatory experiment

### Required work

- Run core, momentum/reversal, volatility, liquidity/volume และ relative-family challengers
- ตรวจ feature availability, minimum history, missing policy และ rolling causality
- Fit learned preprocessing/selection ภายใน training fold เท่านั้น
- Compare ด้วย anchor models ทั้งสองและเก็บ model-dependent outcomes
- บันทึก PARK candidates ที่มีเหตุผลสำหรับ interaction check จำกัดจำนวน

### Deliverables

- Approved feature registry
- Feature specs/configs และ availability verification
- Per-fold results พร้อม decisions
- Frozen feature pool สำหรับ `M4`

### Exit gate

ทุก family ที่อยู่ใน frozen pool มีสูตรและ point-in-time proof, branch decisions ครบ,
ไม่มี feature search ที่ค้าง และ Human รับรอง pool ที่ model ทุกตัวจะใช้ร่วมกัน

## 8. M4 — Model Comparison

### Objective

เปรียบเทียบ model families อย่างยุติธรรมบน target และ information set เดียวกัน

### Entry gate

- `M3 = DONE + READY`
- Model eligibility, fixed budgets, seeds, training/stopping rules และ finalist rule predeclare แล้ว
- ANN candidate ที่ตรง requirement ของรายวิชาถูกระบุแล้ว

### Frozen inputs

Target, data, features, folds, metrics, preprocessing semantics, comparison population และ baselines

### Variable

Model family และค่าตั้งต้นแบบ fixed/reasonable ภายใน budget ที่อนุมัติ

### Required work

- Evaluate regularized linear, Random Forest, XGBoost, LightGBM และ ANN/MLP ที่ eligible
- เพิ่ม sequence model เฉพาะเมื่อ protocol อนุมัติเหตุผลด้าน sample/representation ก่อนรัน
- ใช้ same folds, inputs และ scoring population ทุก model
- รายงาน price RMSE ranking, OOS R², per-fold stability, complexity และ runtime
- เลือก 1–2 finalists ตาม rule ที่ predeclare ไม่เลือกด้วย secondary metric ย้อนหลัง

### Deliverables

- Model specs/configs และ training records
- Comparable per-fold predictions/metrics
- Model-comparison report
- Finalist manifests พร้อมเหตุผล

### Exit gate

Candidate ที่ลงทะเบียนและ eligible มีผลครบ, ANN ถูกประเมิน, comparison ยุติธรรม
และ Human อนุมัติ finalists ตาม primary RMSE/stability rules

สถานะที่รับรองเมื่อ 2026-09-11: งานเปรียบเทียบ M4 ปิดแบบ `DONE + NOT_READY + REJECT`
เพราะไม่มี finalist ทั้งสองหุ้น ตาม `03_PROTOCOL.md` §10.5 จึงไม่ผ่าน gate ส่งต่อ M5
owner acceptance นี้คงกฎและผลเดิม และไม่ได้อนุมัติ tuning หรือเปิด final test

## 9. M5 — Finalist Tuning

### Objective

ปรับ hyperparameters ของ finalists แบบจำกัดโดยไม่ใช้ final test หรือเปลี่ยน information set

### Entry gate

- `M4 = DONE + READY`
- มี finalists ไม่เกินสองแบบต่อ decision unit ตาม protocol
- Search spaces, sampler, seed, objective, budget และ early-stopping rules freeze แล้ว

Exception approved 2026-09-11: because M4 closed with no finalists, M5-R may study
only Ridge and ExtraTrees as provisional research entrants under `03_PROTOCOL.md` §11.
This opens the registered bounded run without changing the M4 verdict. It does not
open the final test or authorize additional families or thresholds.

### Frozen inputs

Target, data, features, folds, primary metric, preprocessing, baselines และ finalist families

### Variable

เฉพาะ hyperparameters ที่อยู่ใน approved search space

### Required work

- Run tuning ด้วย walk-forward price RMSE objective
- เก็บทุก trial รวม pruned/failed trials
- Compare tuned result กับ untuned finalist/current champion บน folds เดียวกัน
- ตรวจ worst fold, coverage, runtime และ sensitivity รอบค่าที่เลือก
- Human เลือก proposed champion ต่อหุ้นตาม rule ที่กำหนดไว้

### Deliverables

- Search-space registry และ tuning configs
- Trial ledger, predictions และ metrics
- Tuning report และ proposed champion manifest

### Exit gate

Budget ถูกใช้ตามแผน ไม่มี test access, trial history ครบ และ proposed champion
ได้รับอนุมัติเข้า ablation/robustness

## 10. M6 — Ablation, Interaction and Robustness

### Objective

พิสูจน์ว่า proposed champion มี gain ที่อธิบายได้ ไม่พึ่ง fold/slice เดียว
และไม่มี integrity defect ก่อน final freeze

### Entry gate

- `M5 = DONE + READY`
- Proposed champion, ablation list, PARK interaction list, regime definitions และ gates freeze แล้ว
- Final test ยัง `LOCKED`

### Frozen inputs

Proposed champion procedure และ development evaluation protocol

### Allowed variations

- Leave-one-accepted-family-out ablations
- Predeclared limited interactions จาก PARK list
- Predeclared development periods/regimes
- Reasonable hyperparameter perturbations ที่ระบุไว้ล่วงหน้า

### Required work

- Run ablation เฉพาะ families ที่อยู่ใน champion จริง
- Run limited interaction checks โดยไม่เปิด search tree ใหม่
- Report pooled/per-fold/worst-fold และ regime results พร้อม sample counts
- Inspect residuals, bias, tail error, coverage, missingness และ fallback
- Audit data quality, availability, leakage, reproducibility และ environment
- ตัดสิน freeze eligibility แยกต่อหุ้นตาม criteria ที่ predeclare

### Deliverables

- Ablation/interaction results และ decisions
- Robustness, leakage และ data-quality reports
- Final candidate manifest ต่อหุ้น
- Draft final-test read/evaluation plan

### Exit gate

หลักฐานครบตาม plan, gain ไม่เกิดจาก rule violation, unresolved issues ไม่มีผลต่อ final system,
และ Human รับรอง candidate ที่มีสิทธิ์เข้าสู่ `MF`

หากไม่ผ่านให้รายงาน terminal outcome และไม่เปิด final test การกลับไปพัฒนาต้องสร้าง
predeclared experiment/revision ใหม่และทำ dependency ที่ได้รับผลกระทบซ้ำ

## 11. MF — Final Freeze

### Objective

ตรึงระบบทั้งหมดและพิสูจน์ว่าไม่มี decision เชิงพัฒนาค้างก่อนเปิด final test

### Entry gate

- `M6 = DONE + READY`
- Candidate ผ่าน freeze eligibility และ final-test plan พร้อมตรวจรับ

### Required work

- Freeze target/inverse transform, data versions, features, model, hyperparameters และ preprocessing
- Freeze cutoff/availability, refit/fallback, scoring population, metrics และ report template
- Pin code/config/input/environment digests และ exact execution command
- ตรวจว่า test boundary มาจาก approved metadata และ contents ยังไม่ถูกอ่าน
- Owner ลงนาม freeze และ authorization แยกสำหรับเปิด test

### Deliverables

- Immutable final manifest
- Final-test read/evaluation plan
- Reproducibility and readiness checklist
- Owner freeze/authorization record

### Exit gate

ไม่มีค่า search/threshold/acceptance ที่ยัง `PENDING`, digests ตรงกัน, dry run ผ่านด้วย fixture
หรือ development data และ final test ยังไม่ถูกเปิด จากนั้นจึงตั้ง `M7 = READY`

## 12. M7 — One Untouched Final Test

### Objective

ประเมินระบบที่ freeze บน future holdout ครั้งเดียวและรายงานตามจริง

### Entry gate

- `MF = DONE + READY + FREEZE`
- Final manifest/read plan/digests ตรงกันและมี explicit test-opening authorization
- ไม่มี development change หลัง freeze

### Required work

- บันทึกการเปิด test, reader scope และ run ID
- Execute exact frozen refit/predict/evaluate procedure
- Report primary price RMSE แยก KBANK/ADVANC
- Report OOS R², MAE และ approved secondary diagnostics
- Report pooled/per-fold หรือ time-slice results ตาม predeclared template พร้อม coverage/failures
- ตรวจ deviations จาก manifest และตีความผลโดย Human

### Deliverables

- Final-test predictions และ immutable run manifest
- Final metrics/evaluation report
- Deviation/failure report ถ้ามี
- Final v5 research report และ owner acceptance

### Exit gate

ผลถูกบันทึกครบไม่ว่าดีหรือไม่ดี ไม่มี post-test tuning และ Human รับรอง final report
จากนั้น v5 เป็น `DONE + REPORT_ONLY`

### Failure policy

ผลไม่ผ่านไม่อนุญาตให้ปรับแล้วอ่าน holdout เดิมซ้ำในฐานะ final test
หากพัฒนาต่อให้ประกาศ research version ใหม่และใช้ future holdout ใหม่

## 13. Decisions required before execution

รายการเหล่านี้ต้องปิดใน protocol/registry ก่อนงานที่พึ่งรายการนั้นเริ่ม:

| ID | Decision | Blocks |
|---|---|---|
| `D01` | Exact cutoff, deadline, official-close timestamp และ availability semantics | M0 data access |
| `D02` | Development/test dates, folds, purge/gap, minimum history และ missing trading days | M0 experiments |
| `D03` | Target candidates, common comparison design, inverse transforms และ freeze rule | M0 target selection |
| `D04` | Price-RMSE aggregation, OOS R² formula, secondary metrics, rounding และ tie-break | ทุก experiment |
| `D05` | Baseline definitions, comparison population, coverage, fallback และ no-prediction policy | M1 เป็นต้นไป |
| `D06` | PROMOTE/PARK/REJECT thresholds, stability/harm gates และ owner decision unit | M0–M6 decisions |
| `D07` | Data ladder, sources, availability/quality gates และ sibling budget | M2 |
| `D08` | Feature families, formulas/lookbacks, order และ interaction budget | M3/M6 |
| `D09` | Model eligibility, ANN design, fixed comparison budget และ finalist rule | M4 |
| `D10` | Tuning search spaces, trial budget, seeds และ early stopping | M5 |
| `D11` | Ablation list, regimes, slices, robustness gates และ freeze eligibility | M6 |
| `D12` | Registry/spec/config/artifact schemas, IDs, digests และ retention policy | ก่อน run แรก |
| `D13` | Final-test population, refit/read plan, authorization และ failure policy | MF/M7 |

การปิด decision ต้องมี owner, rationale, revision และ approval timestamp
ห้ามใช้ default เงียบ ๆ หรือเลือกค่าหลังเห็นผลของ experiment ที่ค่าดังกล่าวใช้ตัดสิน
