---
version: task3-v3
last_updated: 2026-09-03
purpose: entry point ของ task3-v3 — อ่านไฟล์นี้ก่อนเปิดไฟล์อื่นเสมอ
---

# Task 3 v3 — Index

**อ่านไฟล์นี้ก่อน** แล้วค่อยเปิดเฉพาะไฟล์ที่เกี่ยวกับคำถามตรงหน้า ·
ห้ามโหลดทั้งชุดเพื่อหาข้อเดียว

## สถานะ baseline และ metric

baseline `C00–C04` ของ Task 3 v3 **เขียนและรัน governed OOF จริงแล้ว** บน ADVANC/KBANK
และ candidate `C05 / ADVANC / A` รันจริงแล้ว 510 OOF rows · ได้ `R²_OS=2.43%`, bootstrap
95% CI `[-0.58%, 5.95%]` จึงเป็น `INCONCLUSIVE` ตาม protocol · run ใหม่ 7 ตัวใน
validation-ledger sequence 25–38 มี algorithmic results แล้วแต่ถูก `QUARANTINED` จาก champion
selection เพราะไม่มี per-config ledger commit ตามข้อ 11.3 · ยังไม่มี `DEV_CHAMPION`

## ไฟล์ไหนตอบอะไร

| ไฟล์ | ขนาด | ตอบคำถามว่า | เปิดเมื่อ |
|---|---:|---|---|
| [`02_prediction_spec_task3_v3.md`](02_prediction_spec_task3_v3.md) | ~52 KB | **ทำนายอะไร** — target, information set $F_t$, timeline, rounding, edge case, evaluation ที่อาจารย์กำหนด | ถามเรื่องนิยามปัญหา, cutoff, blind window, tick, baseline ที่ต้องมี |
| [`03_protocol_task3_v3.md`](03_protocol_task3_v3.md) | ~163 KB | **ทำยังไง (แกนหลัก)** — หัวข้อ 1–12 ครบ: governance ถึง inference, leakage tests, model ladder, reproducibility และ handoff | ถามเรื่องกฎการทดลอง/ตัดสิน/ใช้งานทั้งหมด |
| [`03a_feature_registry_task3_v3.md`](03a_feature_registry_task3_v3.md) | ~57 KB | **หัวข้อ 5 — feature มีอะไรบ้าง** สูตร, lookback, กลไก, budget, ban list | ถามเรื่อง feature ตัวใดตัวหนึ่ง หรือ budget/drop order |
| [`03b_walkforward_task3_v3.md`](03b_walkforward_task3_v3.md) | ~56 KB | **หัวข้อ 6 — แบ่งข้อมูลยังไง** fold table, purge/embargo, refit schedule, as-of assertion | ถามเรื่อง fold, leakage เชิงเวลา, การ refit |
| [`feature_registry.yaml`](feature_registry.yaml) | ~9 KB | **index เครื่องอ่านได้** ของ feature ทั้ง 45 ตัว | pipeline validation, เช็ค cap/family เร็ว ๆ |
| [`../research/section2_economic_mechanism_research.md`](../research/section2_economic_mechanism_research.md) | ~24 KB | หลักฐานเชิงเศรษฐศาสตร์ที่หนุนหัวข้อ 2 | ต้องอ้างอิงวรรณกรรม |
| [`../research/section9_12_methodology_research.md`](../research/section9_12_methodology_research.md) | ~24 KB | primary-source research ที่หนุนข้อ 9–12; ไม่ใช่ normative protocol | ตรวจที่มาของ inference, leakage, model และ reproducibility |
| [`../research/alternative_feature_extraction_quant_kbank_advanc.md`](../research/alternative_feature_extraction_quant_kbank_advanc.md) | ~64 KB | คลัง feature ทางเลือกที่ยังไม่ถูกเลือก | หา feature เพิ่ม / ตอบว่าทำไมไม่เอาตัวนั้น |

`core_structure.md` = implementation — **ไม่ใช่** source of truth ของกฎ

## ตัวเลขที่ปิดไปแล้ว — อย่าถามซ้ำ

| เรื่อง | ค่าที่ตรึงแล้ว | ที่มา |
|---|---|---|
| Symbol | `KBANK`, `ADVANC` · **คนละโมเดล** ไม่ pool | 02 หัวข้อ 1 |
| Target | official SET close วันเดียวกัน ส่งก่อน 16:00 · โมเดลเรียน closing-gap | 02 หัวข้อ 1 |
| Blind window | **45–50 นาที** (ไม่ใช่ 36–41) | 02 หัวข้อ 2.1 |
| Structural break ตารางเวลา | `2024-03-25` (`session_schedule_v` A→B) | 02 หัวข้อ 2.2, 03 หัวข้อ 3 |
| Rounding | **ส่ง raw 2 ทศนิยม — ไม่ snap ลง tick grid** (tick ใหญ่กว่า signal) | 02 หัวข้อ 5.1 |
| Label quality break | Silver (Yahoo) ก่อน `2021-01-04` · Gold (SETSMART) ตั้งแต่นั้น | 03 หัวข้อ 3 |
| Split S0 SILVER_TRAIN | universe start → `2020-12-30` · ห้ามให้คะแนน | 03 หัวข้อ 3 |
| Split S1 GOLD_DEV | `2021-01-04` → `2025-08-25` · budget **20 configs/symbol** · eligible **1,121/symbol** (E4 ตัด 2 วัน) · OOF **510** | 03 หัวข้อ 3, 03b หัวข้อ 6.4 |
| Cutoff $c_t$ | `min(15:59, scheduled_close − 10m)` จาก **session-schedule registry** · ห้าม derive จาก bar | 02 หัวข้อ 3.1, 03 หัวข้อ 4.2 |
| วันปิดเร็วที่ไม่มีประกาศ | `2021-03-31`, `2025-03-28` → **E4** ตัดทั้งวัน + fallback ชั้น 3 | 03 หัวข้อ 3.6 |
| I1–I3 | point-in-time snapshot `data/final_data/task3-v3-pit-snapshot/` (row group ไม่คร่อม seal) · ต้นฉบับไม่ถูกแก้ | 03 หัวข้อ 3.1, 3.9 |
| Split S2 SEALED | `2025-08-26` → `2026-08-25` · เปิดครั้งเดียวหลัง freeze | 03 หัวข้อ 3 |
| Split S3 DEAD_ZONE | `2026-08-26` → `2026-09-25` · ห้ามประเมินผล | 03 หัวข้อ 3 |
| Feature cap | F0 5 · F0C 6 · F1 21 · F2 8 · F3 5 = **45** · F2 เฉพาะ `KBANK` | 03a หัวข้อ 5.6–5.11 |
| Inference | paired stationary bootstrap **10,000** ครั้ง · expected block **22 วัน** · DM–HLN เป็น diagnostic | 03 หัวข้อ 9 |
| Model ladder | KBANK สูงสุด **20 configs** · ADVANC สูงสุด **18** · `base_seed=3403` | 03 หัวข้อ 11–12 |
| Out of scope | volume, order book, execution price, transaction cost | 02 หัวข้อ 1 |

## กติกาการดูแลหัวข้อ 7–12

1. **section ละไม่เกิน ~25 KB** — เกินเมื่อไรให้แตกเป็น `03c`, `03d`, … ทันที
   (หัวข้อ 5 กับหัวข้อ 6 บวมถึง 60/55 KB ก่อนถูกแยก — อย่าให้ซ้ำ โดยเฉพาะหัวข้อ 10 และหัวข้อ 11)
2. **ห้ามเขียนตารางสรุปที่ทวนนิยามซ้ำ** — ถ้าอยากได้ตารางรวม ให้ไปเป็น YAML/CSV แล้วลิงก์
3. **ตัวเลขที่ใช้ซ้ำหลายที่ ให้อยู่ที่เดียว** แล้วที่อื่นอ้างถึง — เพิ่มลงตารางข้างบนนี้ด้วย
4. เลขหัวข้อ (`5.x`, `6.x`) **ไม่เปลี่ยน** แม้ย้ายไฟล์ — อ้างอิงเดิมต้องใช้ได้เสมอ

## สถานะ

- **`2026-09-03` — `NC3` ผ่านทั้งสอง symbol · negative control ครบข้อ 10.3**
  เพิ่ม placebo runner (`runner.run_nc3_placebo` + `records/build_nc3_control.py`) และ
  `run_role` ใน ledger · รัน 40 placebo (20 shift/symbol, 22k วัน, refit 24 blocks,
  OOF 510 แถวชุดเดิม) ได้ `NOT_SUPPORTED` **ทั้ง 40 ตัว** ไม่มีตัวไหน `DEV_ELIGIBLE` และ
  ไม่มีตัวไหน pooled `R²_OS` เป็นบวก · ADVANC champion +9.28% เทียบ placebo ดีที่สุด −0.91%,
  KBANK +12.94% เทียบ −0.26% · **ปิดคำถามเรื่อง leakage ของ KBANK `C15` ได้** ·
  incident `GOV-10.3_NC_BEFORE_FREEZE` บันทึกว่า freeze ถูกเขียนก่อน NC3 รัน แก้โดยรันทันที
  ไม่เขียนทับ record · `S2_SEALED` คง `SEALED_NEVER_OPENED`
- **`2026-09-03` — selection ข้อ 9.1 และ freeze champion ข้อ 11.4 เสร็จ · ประตู 6→7 ผ่าน**
  เพิ่ม `pipeline/govern/freeze.py` + `records/build_freeze_record.py` เป็น one-shot governed
  builder (ข้อ 12.2 ตรึง stage list จึงไม่เพิ่ม stage) · เลือกด้วยกฎล้วนไม่มี tie-break:
  **ADVANC `C08/B`** Ridge `FS1` RMSE 1.1839287 (`R²_OS` 9.28%) และ **KBANK `C15/A`**
  Extra Trees `FS3` RMSE 0.4827046 (`R²_OS` 12.94%) · eligible ฝั่งละ 7 · margin ~0.0032 บาท ·
  เขียน `records/freeze_record.yaml` แบบ write-once ซึ่งปลดล็อก `confirm-predict` ·
  ADVANC champion มาจาก lineage ก่อน F2/F3 แต่ build `FS1` ใหม่ใต้ code ปัจจุบันได้ sample hash
  ตรงทุกไบต์ · **`S2_SEALED` คง `SEALED_NEVER_OPENED`** · M10 ยังไม่ implement
- **`2026-09-03` — registry ที่ applicable รันครบ: `C09–C19` ปิดคิว ยังไม่เลือก champion**
  unblock `F2`/`F3` โดย pin `I6`/`I7` (BBL/KTB) เข้า point-in-time snapshot และ
  `PyWavelets==1.9.0` ใน Task 3 lock · build+audit `FS2` (KBANK) และ `FS3` (ADVANC+KBANK)
  `verdict: PASS` ทั้งคู่ blocking failures = 0 · รัน `C09–C19` ครบ 20 governed runs
  ทุกตัวได้ 510 OOF rows และ G3/G4/G5 `PASS` โดย commit ledger ทุก config boundary ·
  `H*` ตรึงจากกฎข้อ 11.1: ADVANC `B` (1.1930654 < 1.1984884), KBANK `A`
  (0.4996620 < 0.5065750) · point estimate ดีที่สุด ADVANC `C08/B` RMSE 1.1839 และ KBANK
  `C15/A` RMSE 0.4827 (`R²_OS` 12.94%) · budget เต็มพอดี KBANK 20/20 และ ADVANC 18/18
  จึงถึง stop rule ข้อ 11.2 · **ไม่เปิด `S2_SEALED` ไม่เลือกและไม่ freeze champion**
- **`2026-09-03` — ปิด incident commit-cadence เป็น procedural deviation**
  owner อนุมัติ final disposition: ledger append-before-metric ทำถูกทุก run สิ่งที่พลาดคือ
  Git commit boundary อย่างเดียว · ยก `QUARANTINED` และคืนสิทธิ์ champion selection ให้ทั้ง
  7 runs โดยไม่แก้ผลเดิมและไม่ rerun · incident ยังเปิดเผยถาวรใน `incident_ledger.jsonl`
- **`2026-09-03` — quarantine 7 candidate runs จาก ledger commit-cadence incident**
  ADVANC C06–C08 และ KBANK C05–C08 รันครบ 510 OOF rows/run และ G3/G4/G5 ผ่าน;
  algorithmic decision มี 3 `DEV_ELIGIBLE` และ 4 `INCONCLUSIVE` แต่ ledger records 25–38
  ถูก commit รวมใน `cb959d7` หลังรันทั้งคิว ขัดกับข้อ 11.3 · เก็บ artifact/ledger
  เดิมแบบ immutable, append incident 7 records, ไม่เปิด `S2_SEALED`, ห้ามใช้ผลเลือก champion
  จนกว่า owner final disposition จะปิด
- **`2026-09-02` — M9 ลงและรัน governed candidate C05/ADVANC/A จริงแล้ว**
  เพิ่ม registry/fit ของ `C05–C19`, stage `develop`, 24-block candidate artifacts, paired stationary
  bootstrap 10,000/block 22, eligibility/selection, DM–HLN/Holm และ M9 gates · fixture tests ผ่าน;
  run `20260902T164733Z-develop-8e6b70e7` ผ่าน G3/G4/G5, ได้ 510 OOF rows,
  `R²_OS=2.43%` และ CI `[-0.58%, 5.95%]` จึง `INCONCLUSIVE` · `C06–C08` ยังไม่รัน,
  `C09–C19` fail closed ตาม F2/F3 blockers (ปลดแล้วเมื่อ `2026-09-03`) · ไม่เปิด `S2_SEALED`
  และยังไม่ freeze champion
- **`2026-09-02` — M7–M8 ลงและรัน baseline จริงครบแล้ว**
  เพิ่ม ledger, baseline `C00–C04`, 24-block runner, row losses, metric panel 7 กลุ่ม และ mandatory
  slices · governed OOF run ครบ 10 configs × 510 แถว, `T10-G3/G4/G5: PASS` ทุก run, artifact
  sidecar ตรวจผ่าน · C04 มี RMSE ต่ำสุดทั้ง ADVANC/KBANK · ledger มี 10 PASS และเก็บ 1 INVALID
  infrastructure attempt แบบ append-only; `S2_SEALED` ไม่ถูกเปิด · รายละเอียดอยู่ใน `core_structure.md`
- **`2026-09-02` — M6 ลงแล้ว: fold machinery และ registry ผ่านการรันจริง**
  `pipeline/evaluate/folds.py` สร้าง 3 folds / 24 fit blocks / OOF 510 วันต่อ symbol จาก eligible
  date-level population; `purge=0`, `embargo=22`, `fit_block_days=22`, assertions `V1–V8` ผ่าน ·
  split/fold registry ใช้ SHA-256 เดียวกัน `5fbf672d…d5c9a5` · `T10-G3/G4` ผ่านด้วย coverage
  `M6_SCOPE` บน parent `20260902T095823Z-build-38db1fa8` ->
  `20260902T100651Z-audit-f83b843d`; `metrics_opened: false`
- **`2026-09-02` — M5 ลงแล้ว: stage `audit` รันจริงและผ่าน**
  `pipeline/gates/{leakage,controls,report}.py` + `stages/audit.py` ·
  `T10-G0/G1/G2/G3/G5/G6` + `NC1/NC2` = `PASS` ทั้งสอง symbol,
  `PS-G3` soft stop ไม่ติด, `T10-G4`/`NC3`/`NC4` = `NOT_APPLICABLE` (รอ M6/M9) ·
  parent `20260902T052613Z-build-183c3b44` -> `20260902T074346Z-audit-b0cfccd5`
  (`verdict: PASS`, `metrics_opened: false`) · **ประตูจบ Phase 5 ผ่านแล้ว** ·
  ดูรายละเอียดที่ `core_structure.md` หัวข้อ 10 บล็อก M5
- **`2026-09-02` — leak remediation ลงแล้ว** (cross-team data/split change, owner-confirmed):
  cutoff เป็น schedule-driven, exclusion **E4**, I1–I3 ย้ายไป point-in-time snapshot,
  ขอบเขต seal เป็น argument บังคับ, EDA ไม่มี `seal` flag, `tests/test_task3_v3_seal.py` +
  pytest ใน CI · `S2_SEALED` คง `SEALED_NEVER_OPENED` (ยังไม่มี train/model selection)
  · ดู changelog ข้อ 1.10 ของ 03
- 02 — `READY TO FREEZE` (คำถามอาจารย์ปิดครบ 8/8)
- 03 หัวข้อ 1–12 — normative draft ครบ · รอ owner/Claude review, dependency และ implementation gates
- freeze target: as soon as gates pass · progress presentation `2026-09-14` · blind deployment `2026-09-26`
