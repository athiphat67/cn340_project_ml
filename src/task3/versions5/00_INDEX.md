# Task 3 v5 — Research Index

เอกสารชุดนี้เป็นจุดเริ่มต้นใหม่ของ Task 3 v5 สำหรับ `KBANK` และ `ADVANC`
ทุก experiment ของ v5 ต้องรันใหม่ตาม protocol ของ v5 และห้ามนำคะแนนหรือคำตัดสินจาก
version ก่อนหน้ามาใช้เป็นหลักฐานของ v5

นำ code เดิมกลับมาใช้ได้เฉพาะส่วนที่ตรวจสอบแล้วว่าเป็น point-in-time, ไม่มี leakage,
ทำตาม interface ของ v5 และมีผล verification ใหม่ภายใต้ v5 เท่านั้น

## ลำดับอ่านเอกสาร

```text
00_INDEX.md
"มีเอกสารและหลักฐานอะไร อยู่ที่ไหน?"
        ↓
01_WORKFLOW.md
"งานวิจัยเดินจาก Phase 0 ถึง Phase 7 อย่างไร?"
        ↓
02_MILESTONES.md
"แต่ละ Phase ต้องส่งมอบและผ่านเงื่อนไขอะไร?"
        ↓
03_PROTOCOL.md
"ค่าจริง สูตร split กติกา leakage และเกณฑ์ตัดสินคืออะไร?"
        ↓
04_DATA_READINESS_REPORT.md
"ข้อมูลผ่าน DQ01-DQ10 อย่างไร ตัดวันไหนออกเพราะอะไร และ Phase 0 run ใหม่ได้ผลอะไร?"
        ↓
05_M2_DATA_ACQUISITION.md
"M2 ต้องการข้อมูลอะไร มีอะไรใช้ได้จริง และควรหาอะไรเพิ่ม?"
        ↓
06_V52_REVISION.md
"revision 5.2 เปลี่ยน target และ feature อะไร ด้วยหลักฐานอะไร และหลักฐานเดิมอันไหนยังใช้ได้?"
        ↓
07_M2_INTRADAY_DATA_READINESS.md
"peer 1m/5m ที่ส่งมา ตัวไหนผ่าน gate และเข้าใช้ใน M2 ได้บ้าง?"
        ↓
08_M2_INTRADAY_SCREEN_REPORT.md
"ข้อมูล intraday ของตลาดและกลุ่ม เพิ่ม signal หรือไม่?"
        ↓
09_TARGET_POLICY.md
"T0-T3 ตัวไหนดีเสียอย่างไร และทำไมต้องเก็บไว้ทั้งสี่ตัว?"
        ↓
10_M3_FEATURE_PLAN.md → 11_M3_FEATURE_SCREEN_REPORT.md
"M3 ล็อกสมมติฐานอะไร และ feature family ใดผ่าน gate?"
        ↓
12_M4_MODEL_PLAN.md (APPROVED) → 13_M4_MODEL_COMPARISON_REPORT.md
"M4 เทียบโมเดลอะไร ด้วยกฎใด และผลออกมาอย่างไร?"
        ↓
14_M5_TUNING_PLAN.md (APPROVED) → 15_M5_TUNING_REPORT.md
"M5-R tune และ shrink provisional procedures อย่างไร และตัวใดผ่าน outer gates?"
        ↓
16_M6_ROBUSTNESS_PLAN.md (APPROVED) → 17_M6_ROBUSTNESS_REPORT.md
"M6 ทดสอบ ablation, target sensitivity, regime harm และ operational robustness แล้วได้ผลอะไร?"
        ↓
18_MF_FINAL_FREEZE_PLAN.md (APPROVED) → 19_MF_FINAL_FREEZE_REPORT.md
"ระบบ final ตรึงอะไร dry-run ผ่านหรือไม่ และมีหลักฐานอะไรให้ owner ตรวจรับ?"
        ↓
registries/ + experiment_specs/ + configs/
"อะไรได้รับอนุมัติก่อนรัน และ experiment เปลี่ยนอะไร?"
        ↓
artifacts/task3/v5/
"run สร้างหลักฐานและผลอะไร?"
```

## Source of truth

| เรื่อง | Source of truth |
|---|---|
| ลำดับ Phase และกติกาการเดินงาน | `01_WORKFLOW.md` |
| Objective, entry/exit gate และ deliverables | `02_MILESTONES.md` |
| Target, cutoff, split, metrics, leakage และ test policy ที่อนุมัติแล้ว | `03_PROTOCOL.md` |
| ข้อดีข้อเสียของ target แต่ละตัว และกติกาว่าห้ามลบตัวไหน | `09_TARGET_POLICY.md` |
| รายการ experiment และคำตัดสิน | `registries/experiment_registry.csv` |
| Hypothesis, parent, change และ pass criteria ก่อนรัน | `experiment_specs/EXP_*.md` |
| ค่าที่เครื่องอ่านเพื่อรัน | `configs/exp_*.yaml` |
| Predictions, metrics, models, plots และ run manifest | `artifacts/task3/v5/<experiment-id>/<run-id>/` |

หากเอกสารขัดกันให้หยุดรันและแก้ source of truth ที่เป็นเจ้าของเรื่องนั้นก่อน
config หรือ experiment spec ห้าม override protocol โดยเงียบ

## Workflow ย่อ

```text
PHASE 0  Protocol + Target Freeze          DONE  T3_LOG_RETURN (rev 5.2; 5.1 was T1_GAP)
   ↓
DATA READINESS  DQ01-DQ10 + Manifest Freeze  DONE  1,119 sessions
   ↓
PHASE 1  Baseline Pipeline                 DONE  champion = B0_NO_CHANGE (rev 5.2)
   ↓
PHASE 2  Data / Information Screening      DONE  ทุก family REJECT; champion = D0_TARGET_STOCK_ONLY
   ↓
PHASE 3  Feature Family Screening          DONE  F0+F1 frozen for both symbols
   ↓
PHASE 4  Model Comparison                  DONE  ไม่มี finalist; NOT_READY for M5
   ↓
PHASE 5  Finalist Tuning                 DONE  M5_RIDGE for both symbols
   ↓
PHASE 6  Ablation / Interaction / Robustness  DONE  both FREEZE_ELIGIBLE
   ↓
FREEZE    Target + Data + Features + Model + Hyperparameters + Procedure  AWAITING OWNER
   ↓
PHASE 7  One Untouched Final Test
   ↓
DONE
```

## Metric contract ระดับสูง

- Primary metric คือ `RMSE` ของ official close หน่วยบาท คำนวณแยก `KBANK` และ `ADVANC`
- `OOS R²` เทียบ no-change baseline ต้องรายงานเป็น secondary diagnostic
- รายงาน `MAE`, directional accuracy และ diagnostics ที่ protocol อนุมัติเพิ่มเติม
- หาก model เรียนรู้ return target ต้อง inverse-transform เป็นราคาปิดก่อนคำนวณ primary RMSE
- Secondary metric ห้ามใช้เปลี่ยนผู้ชนะย้อนหลังเมื่อ primary RMSE ไม่ผ่านเกณฑ์ที่ประกาศไว้

รายละเอียดสูตร aggregation, fold weighting, missing predictions, rounding และ tie-break
ต้องปิดใน `03_PROTOCOL.md` ก่อนรัน experiment แรก

## โครงสร้าง v5 ที่ตั้งใจใช้

```text
src/task3/versions5/
├── 00_INDEX.md
├── 01_WORKFLOW.md
├── 02_MILESTONES.md
├── 03_PROTOCOL.md
├── registries/
│   └── experiment_registry.csv
├── experiment_specs/
│   ├── EXP_001_*.md
│   └── ...
├── configs/
│   ├── exp_001.yaml
│   └── ...
└── pipeline/
    ├── dayfacts.py      per symbol-day quality facts
    ├── dataquality.py   DQ01-DQ10 gates + scoring manifest
    ├── snapshot.py      development/sealed PIT split
    ├── features.py      F0_V5_MINIMAL
    ├── folds.py         expanding-window folds
    ├── models.py        targets, baselines, anchors
    ├── evaluation.py    price-space metrics
    ├── models_m4.py     M4 candidate procedures (Track A + Track B)
    ├── phase4_v52.py    M4 model-comparison runner
    └── phase0.py        target-selection runner

artifacts/task3/v5/
└── <experiment-id>/<run-id>/
```

ใช้ `experiment_specs/` แทน `experiments/` เพราะชื่อ `experiments/` ถูก `.gitignore`
ของ repository ละเว้นอยู่ Generated results ไม่อยู่ใต้ source tree; ให้เขียนลง
`artifacts/task3/v5/` ซึ่งถูก ignore และให้ commit เฉพาะ code, config, registry,
experiment specification และ summary ขนาดเล็กที่จำเป็น

`pipeline/` ควรมี interface สำหรับ build data, construct target/features, train,
evaluate และบันทึก evidence โดย config เป็นตัวเลือกพฤติกรรม ไม่สร้างสคริปต์เฉพาะกิจซ้ำ
หนึ่งชุดต่อ experiment

## สถานะปัจจุบัน

| Phase | สถานะ |
|---|---|
| Phase 0 — Protocol + Target Freeze | `DONE` — v5.2 target `T3_LOG_RETURN` owner accepted 2026-09-10 as a structural choice |
| Data Readiness — DQ01-DQ10 | `DONE` — accepted 2026-09-10, 1,119 sessions unchanged in v5.2 |
| Phase 1 — Baseline | `DONE` — accepted 2026-09-10, B0 is the reference champion |
| Phase 2 — Data / Information | `DONE` — accepted 2026-09-10; D0 frozen |
| Phase 3 — Feature Family | `DONE` — accepted 2026-09-10; F0+F1 frozen for both symbols |
| Phase 4 — Model | `DONE` — owner accepted 2026-09-11; no finalist under the original rule; bounded M5-R exception recorded separately |
| Phase 5 — Tuning | `DONE / READY` — owner accepted nested/shrunk Ridge for both symbols 2026-09-11 |
| Phase 6 — Ablation / Robustness | `DONE / READY` — owner accepted both freeze-eligible candidates 2026-09-11 |
| Freeze checkpoint | `AWAITING_ACCEPTANCE / NOT_READY` — implementation and two development dry runs PASS; candidate manifest awaits owner freeze |
| Phase 7 — Final Test | `LOCKED_NOT_READ` |

Phase 0, DATA READINESS และ Phase 1 ของ revision 5.2 ได้รับการยืนยันเมื่อ 2026-09-10
โดย owner เลือก `T3_LOG_RETURN` เป็น structural choice แม้กฎ target screen ยังแนะนำ `T1_GAP`
ตามที่เปิดเผยใน `06_V52_REVISION.md` M2 ตรวจ daily families และ intraday ladder แล้ว
intraday peer DQ รับ 11 จาก 16 source; ทุก branch ที่ทดสอบได้เป็น `REJECT` และ branch sector/peer
ของ ADVANC เป็น `DATA_UNAVAILABLE` จึงเสนอให้ freeze `D0_TARGET_STOCK_ONLY` สำหรับ M3
owner รับผลใน `08_M2_INTRADAY_SCREEN_REPORT.md` แล้ว M3 จึงรันสาม family ที่อนุมัติบน D0;
`F1_MOMENTUM_REVERSAL` ผ่าน gate ทั้งสองหุ้น และ owner รับผลพร้อม freeze F0+F1
เมื่อ 2026-09-10 ตาม `11_M3_FEATURE_SCREEN_REPORT.md`

M4 ได้รับอนุมัติเต็ม scope เมื่อ 2026-09-10 (Track A 10 ตัว + Track B 3 ตัว, optional ปิดทั้งคู่)
รันสองรอบและได้ผลเหมือนกันทุกแถว ทุก verification gate ผ่าน แต่ **ไม่มี candidate ใดผ่านกฎ finalist**
ทุกตัวตกที่ gate เดียวกันคือ MAE ห้ามแย่ลงเกิน 1% ซึ่งตัวที่ดีที่สุดยังแย่ลง 5.00%
owner รับผลและปิด M4 ตามกฎเดิมเมื่อ 2026-09-11: ไม่มี finalist ทั้งสองหุ้น และ B0 ยังคงเป็น
reference champion จากนั้น owner อนุมัติ bounded M5-R exception แยกต่างหากเพื่อทดสอบ nested
Ridge/ExtraTrees tuning กับ price-space shrinkage โดยไม่ย้อนแก้คำตัดสิน M4 M5-R รันสองรอบ
ผ่าน verification และ reproduce ตรงกัน แล้ว owner รับ `M5_RIDGE` สำหรับทั้งสองหุ้นเมื่อ
2026-09-11 ตาม `15_M5_TUNING_REPORT.md` M6 ผ่าน robustness gates และ owner รับ candidate
ทั้งสองตัวเข้าสู่ MF จากนั้น MF implementation และ development dry run สองรอบผ่านแล้ว;
candidate manifest รอ owner freeze ตาม `19_MF_FINAL_FREEZE_REPORT.md` และ final test ยังล็อก
ไม่ถูกอ่าน

| เรื่อง | Source of truth |
|---|---|
| Data readiness gates และ session classification | `03_PROTOCOL.md` §2.1-§2.3 |
| ผล target-stock DQ | `04_DATA_READINESS_REPORT.md` |
| ผล peer intraday DQ | `07_M2_INTRADAY_DATA_READINESS.md` |
| ผล M2 intraday screen | `08_M2_INTRADAY_SCREEN_REPORT.md` |
| แผนและผล M3 feature screen | `10_M3_FEATURE_PLAN.md`; `11_M3_FEATURE_SCREEN_REPORT.md` |
| แผน M4 ที่อนุมัติแล้ว | [12_M4_MODEL_PLAN.md](12_M4_MODEL_PLAN.md) |
| Preregistration ของ M4 | `experiment_specs/EXP_M4_MODEL_COMPARISON_V52.md` |
| กฎ M4 ที่บังคับใช้ (anchors เป็น candidate ได้, Track B, Hurdle, finalist rule, thread) | `03_PROTOCOL.md` §10 |
| ผลและคำตัดสิน M4 | [13_M4_MODEL_COMPARISON_REPORT.md](13_M4_MODEL_COMPARISON_REPORT.md) |
| แผนและผล M5 constrained tuning | [14_M5_TUNING_PLAN.md](14_M5_TUNING_PLAN.md); [15_M5_TUNING_REPORT.md](15_M5_TUNING_REPORT.md) |
| แผนและผล M6 robustness | [16_M6_ROBUSTNESS_PLAN.md](16_M6_ROBUSTNESS_PLAN.md); [17_M6_ROBUSTNESS_REPORT.md](17_M6_ROBUSTNESS_REPORT.md) |
| แผนและ readiness report ของ MF final freeze | [18_MF_FINAL_FREEZE_PLAN.md](18_MF_FINAL_FREEZE_PLAN.md); [19_MF_FINAL_FREEZE_REPORT.md](19_MF_FINAL_FREEZE_REPORT.md) |
| Forward/backward/pair feature diagnostics (report-only) | [21_DIAGNOSTIC_FEATURE_SELECTION.md](21_DIAGNOSTIC_FEATURE_SELECTION.md) |
| Frozen feature pool สำหรับ M4 | `registries/feature_registry_v52.json` |
| Scoring population ที่ freeze แล้ว | `registries/scoring_manifest_v52.json` |
| Target ที่ freeze แล้ว + inverse transform | `registries/target_manifest_v52.json` |
| Reference baseline ที่ M2 ต้องเทียบด้วย | `registries/baseline_reference_manifest.json` |
| ทะเบียน experiment และคำตัดสิน | `registries/experiment_registry.csv` |
| Folds ที่ derive จาก population นั้น | `registries/development_folds.json` |
| หลักฐาน DQ ของ run | `artifacts/task3/v5/data_readiness/<run-id>/` |
