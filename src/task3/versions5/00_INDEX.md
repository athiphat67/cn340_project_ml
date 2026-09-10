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
| รายการ experiment และคำตัดสิน | `registries/experiment_registry.csv` |
| Hypothesis, parent, change และ pass criteria ก่อนรัน | `experiment_specs/EXP_*.md` |
| ค่าที่เครื่องอ่านเพื่อรัน | `configs/exp_*.yaml` |
| Predictions, metrics, models, plots และ run manifest | `artifacts/task3/v5/<experiment-id>/<run-id>/` |

หากเอกสารขัดกันให้หยุดรันและแก้ source of truth ที่เป็นเจ้าของเรื่องนั้นก่อน
config หรือ experiment spec ห้าม override protocol โดยเงียบ

## Workflow ย่อ

```text
PHASE 0  Protocol + Target Freeze          DONE  T1_GAP
   ↓
DATA READINESS  DQ01-DQ10 + Manifest Freeze  DONE  1,119 sessions
   ↓
PHASE 1  Baseline Pipeline                 DONE  champion = B0_NO_CHANGE
   ↓
PHASE 2  Data / Information Screening
   ↓
PHASE 3  Feature Family Screening
   ↓
PHASE 4  Model Comparison
   ↓
PHASE 5  Finalist Tuning
   ↓
PHASE 6  Ablation / Interaction / Robustness
   ↓
FREEZE    Target + Data + Features + Model + Hyperparameters + Procedure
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

## สถานะเริ่มต้น

| Phase | สถานะ |
|---|---|
| Phase 0 — Protocol + Target Freeze | `DONE` — target `T1_GAP` frozen 2026-09-10 |
| Data Readiness — DQ01-DQ10 | `DONE` — accepted 2026-09-10, 1,119 sessions |
| Phase 1 — Baseline | `DONE` — accept 2026-09-10, B0 เป็น champion ตั้งต้น |
| Phase 2 — Data / Information | `READY_TO_START` |
| Phase 3 — Feature Family | `NOT_STARTED` |
| Phase 4 — Model | `NOT_STARTED` |
| Phase 5 — Tuning | `NOT_STARTED` |
| Phase 6 — Ablation / Robustness | `NOT_STARTED` |
| Freeze checkpoint | `NOT_READY` |
| Phase 7 — Final Test | `LOCKED_NOT_READ` |

Phase 0 protocol, DATA READINESS gates (`DQ01`-`DQ10`) และ development target screen รันแล้ว
DQ ตัด 5 session ที่คุณภาพ point-in-time ไม่ผ่าน เหลือ eligible 1,119 จาก 1,124 session
Owner accept DATA READINESS และ freeze target `T1_GAP` ทั้งสองหุ้นแล้วเมื่อ 2026-09-10
โดยใช้ tie-break §8 เพราะไม่มี challenger ผ่านเกณฑ์ 2% และ T1/T2/T3 ทำนายตรงกันจนแยกไม่ออก
(r = 1.00000, ต่างกันเฉลี่ย < 1/25 tick) — บันทึกไว้ว่า T2/T3 ไม่ได้แพ้ทางหลักฐาน
Phase 1 เปิดได้แล้ว ส่วน final test ยังล็อกและไม่ถูก experiment loader อ่าน

| เรื่อง | Source of truth |
|---|---|
| Data readiness gates และ session classification | `03_PROTOCOL.md` §2.1-§2.3 |
| ผล DQ, distribution และ audit ย้อนกลับ | `04_DATA_READINESS_REPORT.md` |
| Scoring population ที่ freeze แล้ว | `registries/scoring_manifest.json` |
| Target ที่ freeze แล้ว + inverse transform | `registries/target_manifest.json` |
| Reference baseline ที่ M2 ต้องเทียบด้วย | `registries/baseline_reference_manifest.json` |
| ทะเบียน experiment และคำตัดสิน | `registries/experiment_registry.csv` |
| Folds ที่ derive จาก population นั้น | `registries/development_folds.json` |
| หลักฐาน DQ ของ run | `artifacts/task3/v5/data_readiness/<run-id>/` |
