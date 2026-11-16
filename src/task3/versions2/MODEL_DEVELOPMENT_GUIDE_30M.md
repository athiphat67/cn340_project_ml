# Model Development Guide — Task 3 · Experiment Version 2 (30-minute dataset)

- **Experiment version:** `task3-30m-v2`
- **Dataset under test:** `master-prices-30m-v1-1` (prototype, reference-consistent)
- **Label source:** `master-prices-v1-1` (approved daily master, SETSMART-authoritative)
- **สถานะเอกสาร:** protocol ฉบับ pre-registration — เขียนก่อนเริ่ม implementation, ก่อน train
  โมเดลใด ๆ และก่อนเปิดค่าใน test window
- **เขียนเมื่อ:** `2026-08-30`
- **ยังไม่มี code, ยังไม่มี artifact, ยังไม่มีผลการทดลอง** เอกสารนี้กำหนดกติกา ไม่ได้รายงานผล

> เอกสารนี้เป็น **source of truth ของ Experiment Version 2 เท่านั้น**
> Version 1 (daily `1d`) อยู่ที่ [`../versions1/MODEL_DEVELOPMENT_GUIDE.md`](../versions1/MODEL_DEVELOPMENT_GUIDE.md)
> และไม่ถูกแก้ไขโดยเอกสารนี้ ดู §1.3 Version boundary

---

## สารบัญ

| § | หัวข้อ |
|---|---|
| [1](#1-executive-summary) | Executive Summary |
| [2](#2-current-dataset-status-and-evidence) | Current Dataset Status and Evidence |
| [3](#3-research-question) | Research Question |
| [4](#4-in-scope--out-of-scope) | In Scope / Out of Scope |
| [5](#5-known-limitations-and-blocking-risks) | Known Limitations and Blocking Risks |
| [6](#6-forecasting-and-target-contract) | Forecasting and Target Contract |
| [7](#7-point-in-time-availability-contract) | Point-in-Time Availability Contract |
| [8](#8-modeling-unit-and-dataset-construction) | Modeling Unit and Dataset Construction |
| [9](#9-split-validation-and-test-seal-protocol) | Split, Validation and Test-Seal Protocol |
| [10](#10-train-only-eda) | Train-Only EDA |
| [11](#11-baselines) | Baselines |
| [12](#12-feature-engineering--phenomenon-protocol-and-feature-registry) | Feature Engineering — Phenomenon Protocol and Feature Registry |
| [13](#13-preprocessing) | Preprocessing |
| [14](#14-candidate-models-and-trial-budget) | Candidate Models and Trial Budget |
| [15](#15-development-loop) | Development Loop |
| [16](#16-metrics-and-acceptance-criteria) | Metrics and Acceptance Criteria |
| [17](#17-leakage-and-behavioral-audits) | Leakage and Behavioral Audits |
| [18](#18-external-validation-and-freeze-gate) | External Validation and Freeze Gate |
| [19](#19-one-shot-final-test) | One-Shot Final Test |
| [20](#20-robustness-and-slice-analysis) | Robustness and Slice Analysis |
| [21](#21-artifacts-and-reproducibility) | Artifacts and Reproducibility |
| [22](#22-implementation-map) | Implementation Map |
| [23](#23-phase-by-phase-exit-checklists) | Phase-by-Phase Exit Checklists |
| [24](#24-stop-rules-and-decision-tree) | Stop Rules and Decision Tree |
| [25](#25-definition-of-done) | Definition of Done |
| [26](#26-required-limitations-in-final-report) | Required Limitations in Final Report |

---

## 1. Executive Summary

### 1.1 การทดลองนี้คืออะไร

Version 1 ทดลองบน daily dataset แล้วพบว่า ณ เวลา cutoff `15:45` **ไม่มี bar ของวันที่กำลัง
ทำนายเลย** feature ทุกตัวจึงมาจากวันก่อนหน้า และผลคือไม่มีโมเดล ML ใดชนะ naive persistence

Version 2 เปลี่ยนสมมติฐานเดียว: ใช้ **30-minute bars** ทำให้มีข้อมูล **ของวันเดียวกัน 9–11 แท่ง**
ที่ปิดก่อน cutoff จริง คำถามคือข้อมูล intraday ชุดนี้ให้อะไรเพิ่มเหนือราคาล่าสุดก่อน cutoff หรือไม่

### 1.2 สิ่งที่ต้องเข้าใจก่อนอ่านต่อ

| ประเด็น | ข้อเท็จจริง |
|---|---|
| Cutoff ของ feature | `15:45` Asia/Bangkok |
| Deadline ส่ง prediction | ก่อน `16:00` (exclusive) — **ไม่ใช่ cutoff** |
| แท่งสุดท้ายที่ใช้ได้ | label `15:00` → `bar_end = 15:30` |
| แท่งที่ใช้ไม่ได้เด็ดขาด | label `15:30`, `16:00`, `16:30` |
| Target | official raw close จาก **daily master v1.1** ไม่ใช่แท่ง 30m ใด ๆ |
| หน่วยตัวอย่าง | `symbol × trade_date` — 9–11 แท่งยุบเป็น **1 แถว** |
| ขนาดข้อมูล | 313 prediction dates · 609 symbol-days |
| Confirmatory set | valid 62 วัน/หุ้น · test 63 วัน/หุ้น |

### 1.3 Version boundary

- Version 1 = daily `1d` บน `master-prices-v1-splits` โค้ดและเอกสารอยู่ที่ `src/task3/` (ระดับบน)
- Version 2 = 30m บน `master-prices-30m-v1-1` เอกสารและโค้ดอยู่ใต้ `src/task3/versions2/`
- **ห้ามนำ frozen baseline, MASE scale, fold boundaries, acceptance number หรือ selected model
  ของ V1 มาใช้กับ V2** ทุกอย่างต้องคำนวณใหม่จาก dataset ของ V2
- V2 ต้องไม่ทำให้ protocol ของ V1 เปลี่ยน (ดู §5.1 one-way boundary)

### 1.4 สิ่งที่เอกสารนี้ไม่รับประกัน

เอกสารนี้ **ไม่รับประกันว่า ML จะชนะ baseline** และไม่ได้ออกแบบมาให้ ML ชนะ กติกาถูกตั้งไว้เพื่อ
ให้คำตอบที่ได้เชื่อถือได้ไม่ว่าจะออกหัวหรือก้อย ถ้า baseline ชนะ นั่นคือผลการทดลองที่สมบูรณ์และ
ต้องรายงานตามจริง

> **ข้อควรระวังเรื่องกำลังของการทดสอบ (statistical power)** — valid และ test มีเพียง
> 62–63 วันต่อหุ้น การจะยืนยันว่า ML ดีกว่า baseline 2% ด้วย confidence interval ที่ไม่คร่อมศูนย์
> ต้องอาศัย effect ที่ใหญ่พอสมควร **ผลลัพธ์ "baseline ชนะ" จึงเป็นผลที่ควรคาดไว้เป็น default**
> ไม่ใช่ความล้มเหลวของการทดลอง ดู §16.5

---

## 2. Current Dataset Status and Evidence

### 2.1 สถานะที่ประกาศไว้ใน manifest

`data/final_data/master-prices-30m-v1-1/manifest.json` ประกาศ:

```json
"status": "REFERENCE_CONSISTENT_PROTOTYPE",
"source_gate": "prototype_only_30m_deferred",
"policy": "Days whose 30m rollup disagrees with the reference are dropped whole.
           No observed value is ever rewritten."
```

**นี่ไม่ใช่ independently verified production dataset** การที่ 30m ตรงกับ daily master
ไม่ใช่หลักฐานอิสระ เพราะ daily master คือสิ่งที่ใช้ตัดสินว่าวันไหนผ่านหรือไม่ผ่าน

### 2.2 ตัวเลขที่ยืนยันแล้ว

ทุกตัวเลขด้านล่างตรวจจาก manifest/acceptance evidence **และคำนวณซ้ำจาก parquet โดยอ่าน
เฉพาะคอลัมน์ปฏิทิน** (`timestamp`, `bar_end`, `trade_date`, `symbol`, `session`,
`is_complete`, `is_set_trading_window`) ไม่แตะ OHLC/volume

| รายการ | ค่า | หลักฐาน |
|---|---:|---|
| Intraday rows รวม | 8,005 | `manifest.json` · parquet metadata |
| KBANK rows | 3,976 | เดียวกัน |
| ADVANC rows | 4,029 | เดียวกัน |
| Symbol-days | 609 | `point_in_time_acceptance_report.json` |
| — KBANK | 303 | คำนวณจาก `trade_date` |
| — ADVANC | 306 | คำนวณจาก `trade_date` |
| Prediction dates (union) | 313 | `cutoff_replay_30m.json` |
| Window | `2025-04-28` → `2026-08-25` | `quality_vs_v1_1.json` |
| Feature-eligible rows | 6,178 | `point_in_time_acceptance_report.json` |
| Structurally excluded rows | 1,827 | เดียวกัน |
| Eligible bars ต่อ symbol-day | 9–11 (9→6 วัน, 10→509, 11→94) | `cutoff_replay_30m.json` + คำนวณเอง |
| Bars ต่อ symbol-day | 12→6 วัน, 13→509, 14→94 | `quality_vs_v1_1.json` |
| `is_complete = true` | 8,005 / 8,005 | คำนวณเอง |
| `is_set_trading_window = true` | 8,005 / 8,005 | คำนวณเอง |

การตรวจสอบความสอดคล้อง (reconciliation) ที่ผ่าน:

```text
609 × 3 labels (15:30, 16:00, 16:30)          = 1,827  = structurally excluded  ✓
8,005 − 1,827                                  = 6,178  = feature eligible       ✓
12×6 + 13×509 + 14×94                          = 8,005  = total rows             ✓
319 reference dates − 6 วันที่หายทั้งสองหุ้น    =   313  = prediction dates       ✓
303 + 306                                      =   609  = symbol-days            ✓
```

### 2.3 Bar grid และ label semantics

`calendar_and_grid_gate.json` ยืนยัน `bar_end_is_label_plus_one_interval = true`

> **`timestamp` คือ label ของแท่ง = เวลาเริ่ม · `bar_end = timestamp + 30 นาที`**
> การตัดสินว่าใช้ได้หรือไม่ ตัดสินด้วย **`bar_end` เท่านั้น ห้ามดู label**

| Label | `bar_end` | `session` | จำนวน | ใช้เป็น feature? |
|---|---|---|---:|---|
| `09:30` | `10:00` | `pre_open_am` | 609 | ✅ |
| `10:00`–`12:00` | `10:30`–`12:30` | `morning` | 3,045 | ✅ |
| `12:30` | `13:00` | `intermission` | 94 | ✅ (optional label) |
| `13:30` | `14:00` | `pre_open_pm` | 603 | ✅ (ขาด 6 วัน) |
| `14:00`, `14:30`, `15:00` | `14:30`, `15:00`, `15:30` | `afternoon` | 1,827 | ✅ |
| `15:30` | `16:00` | `afternoon` | 609 | ❌ `bar_end` หลัง cutoff |
| `16:00` | `16:30` | `afternoon` | 609 | ❌ `bar_end` หลัง cutoff |
| `16:30` | `17:00` | `pre_close` | 609 | ❌ เป็นแท่งที่ก่อร่าง target |

Label `13:00` ไม่ปรากฏเลยในชุดนี้ (0 แถว) ส่วน label `15:00` ปรากฏครบ **609/609 symbol-days**
ซึ่งเป็นเหตุผลที่ anchor ใน §6 นิยามได้อย่างไม่กำกวม

### 2.4 หลักฐานที่อนุมัติแล้วและที่ยัง deferred

`master-prices-30m-v1-1-acceptance/manifest.json` สถานะ `ACCEPTED_WITH_WARNINGS`

**Gates ที่ปิดแล้ว**

- SET holiday gate — ทุก trade date อยู่ในปฏิทินของ daily master v1.1
- Bar-label gate — label บน grid, `bar_end` = label + 30m, `session` ตรงกฎ normaliser
- Point-in-time gate — replay 313 วัน ผ่านครบ 11 check

**Gates ที่ยัง deferred — มีผลกับ scope โดยตรง**

| Gate | ผลที่ตามมา |
|---|---|
| Independent 30m source verification | **ห้ามอ้างว่า 30m ผ่านการตรวจสอบอิสระ** |
| iTick volume scope vs SET | **`volume` และ `turnover_value` ห้ามใช้เป็น feature** |

### 2.5 Fields at cutoff — สรุปจาก `fields_at_cutoff_matrix_30m.json`

| Field | สถานะ | ใช้เป็น feature ได้ไหม |
|---|---|---|
| `open`, `high`, `low` | `APPROVED` | ✅ เฉพาะแท่งที่ `bar_end <= cutoff` |
| `close` | `APPROVED_AS_FEATURE_ONLY` | ✅ เป็น feature เท่านั้น **ไม่ใช่ target** |
| `session`, `is_set_trading_window` | `APPROVED` | ✅ deterministic จาก label |
| `bar_end`, `is_complete` | `APPROVED_GATE` | ⚙️ เป็นตัวตัดสิน availability ไม่ใช่ feature |
| `trade_date` | `APPROVED` | ⚙️ grouping key |
| `timestamp` | `APPROVED_AS_IDENTIFIER` | ⚙️ join key เท่านั้น |
| `volume` | `NOT_APPROVED` | ❌ |
| `turnover_value` | `NOT_APPROVED` | ❌ |
| `retrieved_at` | `AUDIT_ONLY` | ❌ เป็นเวลา backfill ปี 2026 |
| `raw_record_id`, `raw_file`, `raw_sha256` | `APPROVED_AUDIT` | ❌ lineage เท่านั้น |
| `adjusted_close` | ไม่มีใน schema | ❌ |

### 2.6 Checksums ที่ต้อง pin

Dataset (`data/final_data/master-prices-30m-v1-1/checksums.json`):

| ไฟล์ | SHA-256 |
|---|---|
| `ADVANC.parquet` | `d9953a93385a27bfd0147483592c2b913fc5b0d2d6654afecf94cad1a6f0478c` |
| `KBANK.parquet` | `1919104c925a62550a7158f2ef5029e5d9412b65458e77ba6a1bb2b0eaffb486` |
| `manifest.json` | `e608d2c89c7313f703717f0532b5abd93b87fa53dcfa539d126e58699da6b0fb` |
| `quarantine_vs_reference.jsonl` | `7a5f6b4a07942f6b46f6a59b192afd07e53550f8642f2b3879a1ef087e9df582` |

Label source (`master_prices_v1_1.manifest.json`):

| ไฟล์ | SHA-256 |
|---|---|
| `master_prices_v1_1.parquet` | `afe92b55d9c5adb934b667fd0b3b2bc9c5cb0fce5a66e83e1dd0bc33dee24872` |

Phase F0 ต้องตรวจ checksum ทั้ง 5 ค่านี้ก่อนอ่านข้อมูลใด ๆ **ถ้าไม่ตรง ให้หยุดทันที** เพราะ
acceptance bundle pin checksum ไว้ — ถ้า release เปลี่ยน หลักฐาน acceptance ใช้ไม่ได้อีก

### 2.7 ข้อควรทราบเรื่องการเข้าถึงไฟล์

`data/final_data/**` ถูก `.gitignore` ทั้งหมด → dataset เป็น **local artifact เท่านั้น**
link ในเอกสารนี้ที่ชี้ไป `data/final_data/` จึงใช้ได้เฉพาะบนเครื่องที่มีข้อมูลแล้ว
ส่วน `data/processed/*` ก็ถูก ignore เช่นกัน artifact ของ V2 จึงอยู่ local เท่านั้น

---

## 3. Research Question

### 3.1 คำถามหลัก — มีข้อเดียว

> **ข้อมูลราคา 30 นาทีที่พร้อมใช้จริงก่อน cutoff `15:45` สามารถลด error ในการทำนาย
> Official SET Closing Price ของวันเดียวกัน สำหรับ KBANK และ ADVANC เมื่อเทียบกับ
> ราคาล่าสุดที่ eligible ก่อน cutoff ได้หรือไม่?**

### 3.2 การแปลงคำถามเป็นเกณฑ์ตัดสิน

ตอบว่า "ได้" ก็ต่อเมื่อ — **แยกรายหุ้น** — โมเดลผ่าน acceptance criteria ทั้งหมดใน §16.4
เทียบกับ baseline `B1 = last_eligible_close_t` บน sample keys ชุดเดียวกัน

ตอบว่า "ไม่ได้" เมื่อไม่มีโมเดลผ่านครบทุก gate → เลือก `B1` เป็นผลลัพธ์ และรายงานตามจริง

### 3.3 กติกาที่กันการบิดผลลัพธ์

- เป้าหมายคือ **ค้นหาความจริง ไม่ใช่บังคับให้ ML ชนะ**
- รายงานผล **แยก KBANK และ ADVANC เสมอ** ห้ามใช้ค่ารวมสองหุ้นกลบผลที่แพ้ในหุ้นใดหุ้นหนึ่ง
- ถ้าชนะหุ้นเดียว ให้รายงานว่า "ชนะเฉพาะหุ้นนั้น" ห้ามเขียนว่า "ML ชนะ baseline"
- การที่ baseline ชนะถือเป็น **ผลการทดลองที่สมบูรณ์และถูกต้อง** และเป็น deliverable ที่ยอมรับได้

---

## 4. In Scope / Out of Scope

### 4.1 In scope

| # | รายการ |
|---|---|
| 1 | KBANK และ ADVANC เท่านั้น |
| 2 | Dataset `master-prices-30m-v1-1` เท่านั้น (pin ด้วย checksum §2.6) |
| 3 | Official daily raw close จาก `master-prices-v1-1` เป็น label |
| 4 | Feature จากข้อมูลที่ `bar_end <= 15:45` เท่านั้น |
| 5 | Train-only EDA |
| 6 | Baselines B1–B4 (§11) |
| 7 | Feature engineering ขนาดเล็ก — 4 cumulative bundles, ≤ 24 registry features |
| 8 | Chronological / anchored rolling-origin validation |
| 9 | Model research แบบ bounded (§14 trial budget) |
| 10 | Model selection จาก pre-test evidence เท่านั้น |
| 11 | Leakage และ behavioral audit (§17) |
| 12 | External validation แบบจำกัดจำนวนครั้ง (§18) |
| 13 | Final historical holdout test — **one authorized workflow ครั้งเดียว** (§19) |
| 14 | Final report ว่า ML ชนะหรือแพ้ baseline |
| 15 | ข้อจำกัดของ prototype dataset (§26) |

### 4.2 Out of scope

| # | รายการ | เหตุผล |
|---|---|---|
| 1 | Task 1 และ Task 2 | คนละ target |
| 2 | Trading strategy optimization | ไม่มี decision rule ที่อนุมัติ |
| 3 | Portfolio construction | เหมือนกัน |
| 4 | Transaction-cost backtest | เว้นแต่มี explicit trading decision rule ที่อนุมัติภายหลัง |
| 5 | LSTM, Transformer, deep sequence models | `AGENTS.md` — ยังไม่เลือก ANN framework |
| 6 | ข่าว, fundamental, alternative data | ไม่มี point-in-time source |
| 7 | Volume / turnover-derived features | acceptance gate ยังไม่ปิด (§2.4) |
| 8 | Production deployment, serving/API | ไม่มี dataset evidence รองรับ |
| 9 | Monitoring, automated retraining | เหมือนกัน |
| 10 | Paper / shadow trading | เหมือนกัน |
| 11 | Blind deployment `2026-09-26` เป็นต้นไป | คนละ workflow ต้องอนุมัติแยก |
| 12 | การอ้างว่า 30m source ผ่าน independent verification | gate ยัง deferred |
| 13 | แก้ config, schema, split protocol, source contract | ต้องมี approval แยก (§5.4) |

---

## 5. Known Limitations and Blocking Risks

### 5.1 🔴 R1 — 30m window ทั้งก้อนอยู่ใน test window ของ daily V1.1

**ข้อเท็จจริงที่ตรวจแล้ว**

```text
daily v1.1 test window : [2025-02-26 , 2026-09-26)   ← V1 ยังไม่เคยเปิด
30m v1-1 window        : [2025-04-28 , 2026-08-25]   ← อยู่ข้างในทั้งหมด
→ 313 / 313 prediction dates ของ V2 อยู่ใน test window ของ V1
```

Target ของ V2 อ่าน `close` จาก daily master บนวันเดียวกันนั้น → **V2 สร้างไม่ได้เลยโดยไม่อ่าน
ค่าใน test window ของ V1** และไม่มีทางเลี่ยง เพราะ 30m ไม่มีข้อมูลก่อน `2025-04-28`

**การตัดสินใจที่อนุมัติแล้ว (`2026-08-30`) — one-way boundary**

- ✅ V2 เดินหน้าได้ทันที **ไม่ผูกกับสถานะของ V1** (V1 Phase 9 ยัง FAIL, Phase 10 ยังไม่เริ่ม)
- ✅ **ไม่แก้ไฟล์ของ V1 และไม่ตั้ง gate ใด ๆ บน V1**
- ✅ V2 มี test seal ของตัวเอง (§9) ซึ่งเป็นสิ่งที่ปกป้องความน่าเชื่อถือของผล V2 จริง ๆ
- 🚫 **V2 ห้ามอ่าน, อ้าง, หรือนำ model / result / frozen number ของ V1 มาใช้**
- 🚫 **ห้ามให้สิ่งที่พบใน V2 ย้อนกลับไปแก้ protocol, feature หรือ threshold ของ V1**
- ⚠️ **บันทึกไว้ตรง ๆ:** ถ้าวันหนึ่ง V1 เปิด test จริง V1 จะอ้างว่าเป็น untouched holdout
  100% ไม่ได้อีก เพราะช่วงวันเดียวกันถูกอ่านโดย V2 แล้ว — ข้อนี้ต้องปรากฏใน §26 ของ V2
  และ V1 ควรบันทึกเมื่อไปถึง Phase 10 ของตัวเอง (ไม่ใช่หน้าที่ของรอบนี้)

**เหตุผลที่ยอมรับความเสี่ยงนี้ได้:** test seal มีไว้กัน "เอา test ไป tune โมเดลตัวเดียวกัน"
V2 เป็นคนละ dataset คนละ feature space คนละ target parameterization ความเสี่ยงที่เหลือคือ
**analyst contamination** ซึ่งเป็น soft channel และ one-way boundary ด้านบนคือมาตรการควบคุม

### 5.2 🔴 R2 — Post-outcome sample selection

**ข้อเท็จจริง** — `manifest.json` ประกาศ policy ว่า

> *"Days whose 30m rollup disagrees with the reference are dropped whole."*

| รายการ | จำนวน | หลักฐาน |
|---|---:|---|
| Symbol-days ที่ถูกตัดเพราะ rollup ไม่ตรง reference | **29** | `manifest.json` · `quality_vs_v1_1.json` |
| — KBANK | 16 | นับจาก `missing_from_30m` |
| — ADVANC | 13 | เดียวกัน |
| วันที่หายทั้งสองหุ้นพร้อมกัน | 6 | `2025-07-09`, `2025-08-20`, `2025-11-10`, `2026-04-20`, `2026-06-24`, `2026-07-27` |
| Symbol-days ที่อยู่นอก reference window | 6 | `manifest.json` |
| Reference symbol-days ในหน้าต่างเดียวกัน | 638 | `quality_vs_v1_1.json` |
| **สัดส่วนที่ถูกตัด** | **29 / 638 ≈ 4.5%** | คำนวณ |

**ทำไมนี่เป็นความเสี่ยง** — full-day 30m rollup ที่ใช้ตัดสินว่า "วันนี้ตรง reference หรือไม่"
รวมแท่ง `15:30`, `16:00` และ `16:30` ซึ่ง **ปิดหลัง cutoff ทั้งสามแท่ง** การตัดวันจึงอาศัยข้อมูล
ที่ **ไม่รู้ ณ 15:45** ผลคือ evaluation อยู่บน subset ที่ถูกคัดด้วยข้อมูลปลายวัน

**แยกให้ชัด — สองเรื่องนี้คนละเรื่องกัน**

| | Feature leakage | Sample-selection bias |
|---|---|---|
| คำถาม | feature เห็นอนาคตไหม | **แถวไหนมีอยู่** ขึ้นกับอนาคตไหม |
| สถานะ | ✅ ปิดแล้วโดย PIT gates (§7) | ❌ **ยังเปิดอยู่** |
| ตรวจด้วย | §17.1 causal tests | ตรวจไม่ได้จากข้อมูลที่มี |

**ผลผูกพัน (blocking)**

- ผลการทดลองตอบได้เพียง **"performance บน accepted/available symbol-days"** เท่านั้น
- 🚫 **ห้ามอ้างว่า performance นี้แทน production population** หรือแทน "live performance"
- 🚫 ห้ามกู้หรือซ่อมวันที่ถูกตัดโดยเดา, interpolate หรือ forward-fill
- ✅ ต้องรายงานจำนวนวันที่ถูกตัดและเหตุผลใน final report (§26)
- ➡️ Remediation ในอนาคต (นอก scope รอบนี้): grade ใหม่โดยใช้เฉพาะแท่งก่อน cutoff ตัดสิน
  acceptance, หรือหา independent 30m source

### 5.3 🟠 R3–R7 — ข้อจำกัดอื่นที่ต้องรายงาน

| ID | ความเสี่ยง | ผลผูกพัน |
|---|---|---|
| **R3** | Source gate ของ 30m ยัง deferred — การตรงกับ daily master ไม่ใช่หลักฐานอิสระ | ห้ามอ้าง independent verification · ห้ามใช้ 30m close แทน official close |
| **R4** | `volume` / `turnover_value` ไม่ approved (ไม่ตรง 45 วัน, coverage ratio `0.67`–`1.93` ซึ่งไม่ใช่ตัวคูณคงที่) | ห้ามใช้เป็น feature และห้าม derive feature ใด ๆ จากสองฟิลด์นี้ |
| **R5** | `retrieved_at` เป็น backfill timestamp ปี 2026 | ไม่ใช่หลักฐานว่า record พร้อมใช้ในอดีต · ห้ามใช้เป็น feature |
| **R6** | **Statistical power ต่ำ** — valid/test มี 62–63 วันต่อหุ้น | ต้องรายงานความกว้างของ bootstrap CI ควบคู่ทุกครั้ง · "ไม่พบความต่าง" ≠ "ไม่มีความต่าง" |
| **R7** | ข้อมูลครอบคลุมเพียง ~16 เดือน (`2025-04-28`→`2026-08-25`) ≈ regime เดียว | ห้ามอ้าง robustness ข้าม market regime |

### 5.4 🟡 Prerequisites — inconsistency ใน repository (บันทึกไว้ ไม่แก้ในรอบนี้)

รายการนี้เป็น **approval gate** ต้องได้รับอนุมัติและแก้ก่อนเริ่ม Phase F1 ของ V2

| # | จุดที่ไม่ตรงกัน | Source of truth ที่ถูกต้อง | ผลถ้าไม่แก้ |
|---|---|---|---|
| P1 | [`configs/default.yaml`](../../../configs/default.yaml) ประกาศ `data.intervals: ["1d"]` และคอมเมนต์ว่า 30m ยัง deferred | contract Phase 1 อนุมัติทั้ง `30m` และ `1d` | V2 อ่าน config ไม่ได้ตรง ๆ · ต้องเพิ่ม `30m` และ block `evaluation_splits_30m` |
| P2 | [`configs/README.md`](../../../configs/README.md) เขียนว่า 30m "ไม่ควรนำมาใช้สร้าง master dataset ของ branch นี้" | เขียนไว้ตอน Phase 3 ก่อนมี 30m release | ข้อความขัดกับการมีอยู่ของ V2 |
| P3 | [`src/task3/versions1/README.md`](../versions1/README.md) ระบุว่า ณ `15:45` "ยังไม่มี bar ของวันที่กำลังทำนายเลย" | **จริงเฉพาะ daily** — 30m มี 9–11 แท่ง | ถ้าอ่านผิด V2 จะออกแบบ feature ผิดทั้งหมด |
| P4 | [`src/task3/versions1/p00_config.py`](../versions1/p00_config.py) บรรทัด 37 `DEFAULT_SPLIT_DIR` ชี้ `master-prices-v1-splits` (V1) | dataset ปัจจุบันคือ `master-prices-v1-1` | เป็นของ V1 · V2 ต้องไม่ reuse ค่านี้ |
| P5 | `master-prices-30m-v1-1-acceptance/manifest.json` เขียนว่า *"a **16:00** Asia/Bangkok cutoff replay"* | `point_in_time_acceptance_report.json` และ `cutoff_replay_30m.json` ในชุดเดียวกันเขียน **`15:45`** และอ้าง `configs/default.yaml` | ถ้ายึด 16:00 จะรับแท่ง `15:30` (bar_end 16:00) เข้ามาเป็น feature = **leakage** |
| P6 | ย้ายไฟล์ V1 (`p00_config.py` … `p09_audit.py`, `utils.py`, `*.md`, `eda_*`) ไป `src/task3/versions1/` | คำสั่งของผู้ใช้ `2026-08-30` | กระทบ import path, tests, CI, artifact paths → **ต้องเป็น approved round แยก** และหลังย้ายต้องอัปเดต relative link ใน §22 ของเอกสารนี้ |

**เอกสารอ้างอิงภายนอกที่ขัดกับ repository** — ไฟล์ workflow 19 phases ที่ผู้ใช้แนบมา
(`quantitative-ml-workflow-set-closing-price-kbank-advanc.md`) กำหนด information cutoff เป็น
**`16:00`** และรวม phase ด้าน backtest / paper trading / deployment / monitoring
เอกสารนั้นเป็น **บริบทอ้างอิงเท่านั้น** เมื่อขัดกับ repository ให้ยึด repository:
**cutoff = `15:45`, deadline = `16:00`** และ scope ตาม §4

---

## 6. Forecasting and Target Contract

### 6.1 Forecasting contract

| รายการ | ค่า | Source |
|---|---|---|
| Prediction time | `15:45:00` Asia/Bangkok | `configs/default.yaml` `prediction.scheduled_time` |
| Delivery deadline | ก่อน `16:00:00` (exclusive) | `prediction.deadline_exclusive` |
| Target trade date | `same_day` | `prediction.target_trade_date` |
| Horizon | จากแท่งสุดท้ายที่ eligible (`bar_end 15:30`) ถึง closing auction ของวันเดียวกัน | ตามนิยาม |
| Universe | `KBANK`, `ADVANC` | `configs/default.yaml` `data.symbols` |
| Currency | THB | `data.currency` |

> **cutoff กับ deadline ไม่ใช่สิ่งเดียวกัน** — `15:45` คือเวลาที่ข้อมูล *หยุดไหลเข้า feature*
> `16:00` คือเวลาที่ prediction ต้อง *ส่งเสร็จ* ระยะ 15 นาทีระหว่างสองเวลาคือเวลาประมวลผล
> ทุกที่ในเอกสารนี้ ถ้าเห็นเลข `16:00` ในบริบทของ availability ให้ถือว่าผิด

### 6.2 Reporting target — ห้ามเปลี่ยน

```text
official_close_t  =  master_prices_v1_1.parquet ⟨symbol, trade_date = t⟩ . close
unit              =  THB  (raw / unadjusted)
```

- 🚫 **ห้ามใช้ close ของแท่ง 30m ใด ๆ เป็น target** รวมทั้งแท่ง `16:30`
- Metric หลักทุกตัววัดบน **reconstructed price level หน่วย THB** ไม่ใช่บน gap
- Target join ต้องเป็น **one-to-one** (`pandas.merge(..., validate="one_to_one")`)
- ตรวจแล้ว: 609 symbol-days ของ 30m มี daily target row ครบทุกคีย์ (**0 keys ขาด**)

### 6.3 Anchor — `last_eligible_close_t`

```text
last_eligible_close_t = close ของแท่งที่มี bar_end สูงสุด ภายใต้เงื่อนไข
                          symbol = s
                          trade_date = t
                          is_complete = true
                          bar_end <= 15:45
```

**ข้อเท็จจริงสำคัญ:** label `15:00` (`bar_end = 15:30`) ปรากฏครบ **609/609 symbol-days**
→ anchor คือ close ของแท่ง `15:00` เสมอ ไม่มีเคส missing anchor
ถึงกระนั้น **implementation ต้องคำนวณจาก `max(bar_end)` จริง ไม่ hard-code label `15:00`**
และต้อง assert ว่า `bar_end == 15:30` ทุกแถว ถ้าไม่ตรง = dataset เปลี่ยน → หยุด

### 6.4 Modeling target — gap parameterization (primary)

```text
target_gap_t       =  official_close_t − last_eligible_close_t          ← สิ่งที่โมเดลเรียน
predicted_close_t  =  last_eligible_close_t + predicted_gap_t           ← สิ่งที่นำไปวัดผล
```

**เหตุผลที่เลือก gap เป็น primary**

1. โจทย์จริงคือ *"เพิ่มข้อมูลเหนือ last-price baseline ได้ไหม"* — gap ทำให้ baseline B1
   เท่ากับ "ทำนาย gap = 0" พอดี โมเดลจึงถูกบังคับให้แข่งกับ B1 โดยตรง
2. price level ของสองหุ้นต่างกันมากและมี trend — level model ต้องเสีย capacity ไปกับการ
   จำ level และมีปัญหา extrapolation เมื่อ valid/test มีราคาสูงกว่าช่วง train (V1 พบปัญหานี้ชัด)
3. gap ใกล้เคียง stationary มากกว่า level → expanding-window CV (§9.4) ใช้ได้อย่างถูกต้อง

**ความเสี่ยงของ gap parameterization ที่ต้องเฝ้า**

| ความเสี่ยง | วิธีตรวจ |
|---|---|
| โมเดลทำนาย gap ใกล้ศูนย์เสมอ → behavior อาจเทียบเท่า B1 แต่ดูเหมือนมี "โมเดล" | B1-equivalence diagnostic: `max(abs(predicted_gap)) < tolerance` (§17.2) |
| Reconstruction ผิดพลาดเงียบ ๆ | assert `abs(predicted_close − (anchor + predicted_gap)) < 1e-9` ทุกแถว |
| Error ถูกวัดบน gap แทน level แล้วดูดีเกินจริง | metric หลักต้องคำนวณบน level เท่านั้น (§16.1) |
| Gap scale ต่างกันระหว่างหุ้น | โมเดลแยกต่อ symbol เป็น primary (§8.3) |

**คุณสมบัติที่เป็นประโยชน์:** ถ้ามี leakage ของ `official_close_t` เข้า feature จริง
skill บน gap จะพุ่งไปใกล้ 1 อย่างผิดธรรมชาติ → gap parameterization ทำให้ leakage *มองเห็นง่ายขึ้น*
ผลใดที่ skill > 0.30 ให้ถือว่าเป็น leakage จนกว่าจะพิสูจน์ได้ว่าไม่ใช่ (§24.2)

### 6.5 Direct price-level model — diagnostic เท่านั้น

อนุญาตให้รัน **Ridge บน bundle F0 ที่ทำนาย `official_close_t` โดยตรง 1 trial**
เป็น **pre-registered diagnostic** เพื่อยืนยันข้อ 2 ข้างต้น (extrapolation)

- นับ 1 ช่องใน trial budget (§14.3)
- 🚫 ไม่ใช่ช่องทางเพิ่ม trial หลังเห็นผล
- 🚫 ห้ามเลือกเป็น production model ไม่ว่าผลจะออกมาอย่างไร

### 6.6 กฎการปัดเศษ

- 🚫 **ห้ามปัด prediction ก่อนคำนวณ metric ใด ๆ**
- Tick rounding (ปัดเข้า SET tick grid) ทำได้เฉพาะเป็น **diagnostic แยก** รายงานคู่กันได้
  แต่ห้ามใช้ตัดสิน acceptance

---

## 7. Point-in-Time Availability Contract

### 7.1 Availability rule — คัดลอกจาก `cutoff_replay_30m.json` ห้ามดัดแปลง

```text
available(bar, prediction_date) :=
      bar.is_complete
  AND bar.trade_date <= prediction_date
  AND ( bar.trade_date < prediction_date  OR  bar.bar_end <= cutoff )

cutoff = 15:45 Asia/Bangkok
```

### 7.2 สิ่งที่ rule นี้บังคับ

| ข้อ | ผล |
|---|---|
| ตัดสินราย **แท่ง** ด้วย `bar_end` | ไม่ใช่ตัดสินราย **วัน** ด้วย `trade_date` แบบ daily master |
| แท่งของวันก่อนหน้า | ใช้ได้ทั้งวัน (ทุก label รวม `16:30`) เพราะ `trade_date < prediction_date` |
| แท่งของวันเดียวกัน | ใช้ได้เฉพาะ `bar_end <= 15:45` → label `09:30`–`15:00` |
| `latest_admitted_bar_end` | `15:30` — ต้อง assert ตรงกับ acceptance evidence |
| Delivery margin | 15 นาที — `lag_0` และ `lag_5` ให้ผลเท่ากัน จึงใช้ `lag = 0` |

> ⚠️ **จุดที่พลาดง่ายที่สุดในเอกสารนี้** — แท่งของ *วันก่อนหน้า* ที่ label `16:30` ใช้ได้
> (มันปิดไปนานแล้ว) แต่แท่งของ *วันเดียวกัน* ที่ label `15:30` ใช้ไม่ได้ (bar_end 16:00
> ยังไม่เกิด ณ 15:45) การสับสนสองเคสนี้คือ leakage ที่ตรวจยากที่สุด

### 7.3 Late-data policy

- Research rule: `bar_end == cutoff` พอดี → **รับ** (lag 0)
- ไม่ใช้ safe-cutoff เพิ่ม เพราะแท่งสุดท้ายปิดตั้งแต่ `15:30` มี margin 15 นาทีอยู่แล้ว
- ถ้าอนาคตเปลี่ยน interval หรือ cutoff → เป็น protocol เปลี่ยน ต้องขึ้น experiment version ใหม่

### 7.4 Missing-day policy

- วันที่หายคือ **gap** ไม่ใช่ศูนย์ ไม่ใช่ค่าที่ต้องเติม
- 🚫 ห้าม forward-fill ข้ามวันที่หาย
- 🚫 ห้ามสร้างแถวสังเคราะห์ให้ครบปฏิทิน
- 6 symbol-days ที่ขาด label `13:30` (`2025-08-22`, `2026-02-06`, `2026-07-10` × 2 หุ้น)
  ยังคงอยู่ในชุดข้อมูลและใช้ได้ แต่จะมี `n_eligible_bars = 9` และ `has_bar_1330 = 0`
  ซึ่งเป็น **สถานะที่รู้ได้จริง ณ cutoff** จึงใช้เป็น feature ได้

---

## 8. Modeling Unit and Dataset Construction

### 8.1 หน่วยตัวอย่าง

```text
1 sample  =  1 (symbol, trade_date)
          ≠  1 bar
```

แท่ง 9–11 แท่งของวันเดียวกันถูกยุบเป็น **feature snapshot 1 แถว** ผลคือ:

| Split | Intraday rows | Eligible rows | **Model samples (symbol-days)** |
|---|---:|---:|---:|
| train | 4,733 | 3,656 | **359** |
| valid | 1,619 | 1,247 | **124** |
| test | 1,653 | 1,275 | **126** |
| **รวม** | **8,005** | **6,178** | **609** |

**นี่คือขนาดที่แท้จริงของการทดลอง** — ไม่ใช่ 8,005 แถว แต่คือ 609 ตัวอย่าง แบ่งเป็นสองหุ้น
เอกสารทุกที่ที่พูดถึง "ขนาดข้อมูล" ต้องอ้างตัวเลข symbol-day ไม่ใช่ bar count

### 8.2 Primary key และกติกาการสร้าง

- Primary key ของ feature snapshot: `(symbol, trade_date)` — ต้อง unique
- หนึ่ง output row ต่อ symbol × prediction date เสมอ
- การ aggregate แท่งเป็น snapshot ต้องเป็น **deterministic** และไม่ขึ้นกับลำดับแถว input
- Sample key set `K` ของแต่ละ split นิยามเป็น: คีย์ที่ (ก) มี daily target row,
  (ข) มีแท่ง anchor, (ค) คำนวณ feature ได้ครบทุกตัวโดยไม่ต้อง impute

> **กฎเหล็ก:** baseline และ model ทุกตัวต้องถูกประเมินบน `K` ชุดเดียวกัน
> ถ้า candidate ใดคำนวณ prediction ให้คีย์ใน `K` ไม่ได้ → **candidate นั้นถูกตัดสิทธิ์**
> ห้ามลดชุดคีย์ให้โมเดลตัวนั้นแทน (ไม่งั้นโมเดลจะดูดีเพราะทิ้งวันที่ยากไป)

### 8.3 Separate models vs pooled model

**Primary design = แยกโมเดลต่อ symbol**

เหตุผลจากหลักฐาน train-only และโครงสร้างข้อมูล:

1. **Price scale ต่างกันมาก** — V1 บันทึกไว้ว่า ADVANC มี validation close สูงสุด 304 บาท
   ขณะที่ KBANK อยู่คนละระดับ · gap scale จึงต่างกัน pooled model ตัวเดียวจะถูกครอบงำโดยหุ้น
   ที่ gap ใหญ่กว่า
2. **ต้องรายงานแยกหุ้นอยู่แล้ว** (§3.3) และ acceptance ตัดสินรายหุ้น (§16.4)
3. **Coverage ไม่เท่ากัน** — KBANK 303 วัน, ADVANC 306 วัน และมี 17 วันที่มีหุ้นเดียว

**Pooled เป็น pre-registered trial 1 ช่อง** — Ridge บน bundle ที่ชนะ, เพิ่ม `symbol` เป็น
one-hot feature, ประเมินแยกรายหุ้นเหมือนเดิม นับใน trial budget (§14.3)
🚫 การเลือกระหว่าง separate กับ pooled ต้องตัดสินจาก **train rolling-CV เท่านั้น**
ห้ามใช้ external validation หรือ test ตัดสิน

### 8.4 Coverage asymmetry — กติกา

- 🚫 **ห้าม inner join สอง symbol แล้วทิ้งวันที่มีหุ้นเดียว** ต้องเก็บไว้ทั้งหมด
- ตรวจแล้ว: มี **17 วันที่มีหุ้นเดียว** และ **ทั้ง 17 วันตกอยู่ใน train ทั้งหมด**
  → valid และ test มีครบสองหุ้นทุกวัน (62 และ 63 วันตามลำดับ)
- ต้องบันทึกรายการ 17 วันนี้ใน `split_manifest.json` พร้อมระบุว่าหุ้นไหนหาย
- **Fold dates ใช้ร่วมกันทั้งสอง symbol** (shared date boundaries) แต่ **แต่ละ symbol ใช้
  เฉพาะแถวที่มีอยู่จริง** และต้องบันทึก row count ต่อ fold ต่อ symbol

---

## 9. Split, Validation and Test-Seal Protocol

### 9.1 หลักการ

- 🚫 **ห้าม random split**
- Split ตัดที่ **unique prediction date** ไม่ใช่ที่ bar row
- ทุก symbol ใช้ **date boundary เดียวกัน**
- แท่งของวันเดียวกัน **ห้ามกระจายข้าม split** (ตัดที่ระดับวันจึงรับประกันข้อนี้โดยอัตโนมัติ)
- Test เป็นช่วง **ล่าสุด** และถูก seal ก่อนเริ่ม EDA และ feature research
- Historical rows ก่อน origin ใช้เป็น **causal context** ได้ (แต่ไม่เป็น sample)

### 9.2 Split boundaries — คำนวณจาก trade-date index โดยไม่อ่าน target

313 unique prediction dates แบ่ง 60 / 20 / 20:

| Split | Window (half-open บน `trade_date`) | Trade date แรก–สุดท้าย (inclusive) | Dates | Symbol-days | Intraday rows | Eligible rows |
|---|---|---|---:|---:|---:|---:|
| **train** | `[2025-04-28 , 2026-02-11)` | `2025-04-28` → `2026-02-10` | 188 | 359 | 4,733 | 3,656 |
| **valid** | `[2026-02-11 , 2026-05-20)` | `2026-02-11` → `2026-05-19` | 62 | 124 | 1,619 | 1,247 |
| **test** | `[2026-05-20 , 2026-08-26)` | `2026-05-20` → `2026-08-25` | 63 | 126 | 1,653 | 1,275 |

> ขอบเขตเขียนเป็น **half-open** `[start, end)` เพื่อกันความกำกวมของ off-by-one เวลา implement
> `2026-08-26` เป็นเพียง exclusive bound ไม่ใช่ trade date จริง — trade date สุดท้ายของ
> dataset คือ `2026-08-25`

Per-symbol day counts:

| Split | KBANK | ADVANC |
|---|---:|---:|
| train | 178 | 181 |
| valid | 62 | 62 |
| test | 63 | 63 |

ตรวจยอด: `359 + 124 + 126 = 609` ✓ · `4,733 + 1,619 + 1,653 = 8,005` ✓ ·
`3,656 + 1,247 + 1,275 = 6,178` ✓

**Blind-test boundary** — `2026-09-26` ไม่ถูกล่วงล้ำ เพราะ 30m จบที่ `2026-08-25`
(assert ว่า `max(trade_date) < 2026-09-26`)

### 9.3 เหตุผลที่เลือก 60/20/20

- ต้องการ confirmatory set สองชุดที่ **ไม่เล็กจนวัดอะไรไม่ได้** — 62–63 วันต่อหุ้น
  เป็นค่าต่ำสุดที่ยังทำ moving-block bootstrap (block 5 → ~12 blocks) ได้
- 70/15/15 จะเหลือ valid/test เพียง ~47 วัน ซึ่งทำให้ statistical gate ไร้ความหมาย
- แลกมาด้วย train ที่เล็ก (188 วัน) → เป็นเหตุผลที่ trial budget ต้องแคบ (§14)
- **ข้อจำกัดนี้ต้องรายงาน** ตาม R6 (§5.3)

### 9.4 Warm-up block

Feature ที่มี cross-day lookback ยาวสุดคือ rolling 20 trading days (§12.11)
จึงต้องมี warm-up ที่ **ทั้งสองหุ้นมีวันย้อนหลังครบ 20 วัน**

```text
L_max          = 20 trading days (ต่อ symbol)
warm-up block  = 23 union dates : 2025-04-28 .. 2025-06-04   (40 symbol-days)
train samples  = 165 union dates : 2025-06-05 .. 2026-02-10  (319 symbol-days)
                                                              ADVANC 161, KBANK 158
```

- แถวใน warm-up block เป็น **causal context เท่านั้น ไม่เป็น training sample**
- ตรวจแล้ว: `2025-06-05` เป็นวันแรกที่ **ทั้ง KBANK และ ADVANC** มี ≥ 20 วันย้อนหลัง
- `359 − 40 = 319` ✓
- valid และ test อยู่ห่างจาก warm-up มาก จึงไม่ได้รับผลกระทบ

### 9.5 Train rolling-origin folds — anchored expanding walk-forward

**เลือก anchored-expanding anchor = 62 dates, K = 4 folds**

| Fold | Fit window | Fit dates | Fit symbol-days | Fold-validation window | Val dates | Val symbol-days |
|---:|---|---:|---:|---|---:|---:|
| 1 | `2025-06-05` → `2025-09-08` | 62 | 115 | `2025-09-09` → `2025-10-15` | 26 | 52 |
| 2 | `2025-06-05` → `2025-10-15` | 88 | 167 | `2025-10-16` → `2025-11-24` | 26 | 50 |
| 3 | `2025-06-05` → `2025-11-24` | 114 | 217 | `2025-11-25` → `2026-01-06` | 26 | 52 |
| 4 | `2025-06-05` → `2026-01-06` | 140 | 269 | `2026-01-07` → `2026-02-10` | 25 | 50 |

ตรวจยอด: `62 + 26 + 26 + 26 + 25 = 165` ✓ · `115 + 52 + 50 + 52 + 50 = 319` ✓

**เหตุผลที่เลือกแบบนี้** — เปรียบเทียบทางเลือกบน 165–167 train sample dates:

| Design | min fit (symbol-days) | fit growth | val coverage | ปัญหา |
|---|---:|---:|---:|---|
| Expanding K=5 | 48 | 5.5× | 274 | fold 1 fit 24 วัน/หุ้น → GB/MLP แพ้เพราะข้อมูลไม่พอ |
| Expanding K=4 | 60 | 4.3× | 262 | fold 1 fit 30 วัน/หุ้น → ยังบางเกินไป |
| **Anchored A=62, K=4** ⭐ | **115** | **2.3×** | **204** | สมดุลที่สุด |
| Anchored A=83, K=3 | 156 | 1.7× | 166 | เหลือ 3 folds · stability gate อ่อน |
| Rolling w=66, K=4 | 122 | 1.1× | 198 | ไม่มี fold ใดเหมือน final fit (188 วัน) |

1. **fold 1 ต้องไม่ degenerate** — expanding ธรรมดา fit เพียง 30 วัน/หุ้น ทำให้ GB/RF/MLP
   แพ้เพราะ *ข้อมูลไม่พอ* ไม่ใช่เพราะ *feature ไม่มีสัญญาณ* → family selection เพี้ยน
2. **fit growth 2.3× ทำให้ fold เทียบกันได้** → stability gate (§16.4) มีความหมายจริง
3. **เป็น expanding ไม่ใช่ rolling** เพราะ fold 4 (140 วัน) ใกล้เคียง final fit (188 วัน)
   ที่สุด — rolling ไม่มี fold ใดที่เหมือนสภาพจริงตอน fit สุดท้าย
4. ข้อมูลกิน ~16 เดือน ≈ regime เดียว ข้อได้เปรียบของ rolling (ปรับตาม regime) จึงไม่มีผล

### 9.6 Purge / embargo — ใช้ `gap = 0`

**ไม่ต้องมี embargo** และห้ามใส่เพิ่มโดยไม่ขึ้น version ใหม่ เหตุผล:

```text
label ของวัน t     : เกิดที่ closing auction ของวัน t
feature ของวัน t+1 : เริ่มเก็บจากแท่ง 09:30 ของวัน t+1
→ ไม่มีช่วงเวลาซ้อนกันระหว่าง label window กับ feature window
```

horizon เป็น same-day และไม่ overlap ข้ามวัน จึงไม่เกิด label-leakage แบบที่ purging
ถูกออกแบบมาแก้ · cross-day features (เช่น rolling gap 20 วัน) ใช้เฉพาะ label ของ **อดีต**
ซึ่งรู้แล้วจริง ณ cutoff

### 9.7 Test seal

| กฎ | รายละเอียด |
|---|---|
| ก่อนถึง §19 | ตรวจ test ได้เฉพาะ **checksum, schema, row count, date boundary** |
| 🚫 ห้าม | อ่านค่า OHLC ใด ๆ ใน test window · สร้าง test feature · plot อะไรจาก test |
| Implementation | อ่าน parquet ด้วย PyArrow filter `trade_date < 2026-05-20` เสมอ |
| Guard | `SealedSplitError` ต้อง raise เมื่อมีการพยายามอ่านค่าใน test window |
| Attestation | ทุก phase ก่อน §19 ต้องเขียน `test_values_used: false`, `test_features_materialized: false` |
| ครั้งเดียว | test เปิดได้ **หนึ่งครั้ง** ตาม workflow §19 เท่านั้น |

### 9.8 Preprocessing fit scope

- Learned preprocessing (scaler, encoder, imputer, feature selector) **fit ภายใน fold-train
  เท่านั้น** สำหรับ CV และ fit บน train ทั้งชุดสำหรับ final fit
- valid/test ใช้ `transform` จาก preprocessing ที่ fit จากอดีตเท่านั้น
- ต้องมี `fit_scope_proof.json` บันทึก min/max `trade_date` ที่แต่ละ transformer เห็น

---

## 10. Train-Only EDA

### 10.1 กติกา

- EDA เต็มรูปแบบใช้ **train เท่านั้น** (`trade_date < 2026-02-11`)
- **external validation** ตรวจได้เฉพาะ diagnostic ที่ pre-register ไว้ล่วงหน้า:
  row count, symbol asymmetry, date range, จำนวนแถวที่อยู่นอกช่วง train
  🚫 ห้าม plot, ห้ามคำนวณ mean / return / gap / volatility / autocorrelation จาก valid
- **test** ตรวจได้เฉพาะ checksum, schema, count, boundary จนถึง §19
- EDA มีไว้ **ตั้ง bounded feature hypotheses** ไม่ใช่ค้นหา correlation สูงสุด
  🚫 ห้ามใช้ผล EDA เพื่อเพิ่ม feature เกิน budget ใน §12

### 10.2 คำถามที่ EDA ต้องตอบ

| # | คำถาม | Output |
|---|---|---|
| E1 | Date coverage และ symbol-day counts เป็นอย่างไร | ตาราง + timeline plot |
| E2 | Bars ต่อวัน และ eligible bars ต่อวัน กระจายอย่างไร | histogram |
| E3 | Label ใดขาดบ้าง และขาดกี่วัน | ตาราง (คาด: `13:30` ขาด 6 วัน, `12:30` มี 94 วัน) |
| E4 | Distribution ของ `last_eligible_close` แยกหุ้น | histogram + summary |
| E5 | Distribution ของ `target_gap` แยกหุ้น | histogram + summary + quantiles |
| E6 | `target_gap` ต่างกันตาม day-of-week / month หรือไม่ | boxplot + count ต่อกลุ่ม |
| E7 | `target_gap` ต่างกันตาม volatility regime หรือไม่ | boxplot ตาม tercile ของ pre-cutoff vol |
| E8 | Intraday path จนถึง cutoff หน้าตาอย่างไร | mean path + fan chart |
| E9 | มี outlier day ไหม และเป็นวันอะไร | ตาราง top-10 `\|gap\|` |
| E10 | Price level กับ target gap — อันไหน stationary กว่า | rolling mean/std ของทั้งสอง |
| E11 | `target_gap` มี autocorrelation ไหม (train-only) | ACF ถึง lag 10 + CI |
| E12 | Coverage asymmetry ระหว่างสองหุ้นเป็นอย่างไร | ตาราง 17 วันที่มีหุ้นเดียว |
| E13 | วันที่ถูก drop มีรูปแบบเวลาไหม (กระจุกช่วงไหน) | timeline ของ 29 วัน |
| E14 | Separate vs pooled — gap distribution ของสองหุ้นเหมือนกันพอจะ pool ไหม | overlay + scale comparison |

### 10.3 สิ่งที่ EDA ต้องสรุปให้ได้

1. `target_gap` มีขนาดประมาณเท่าไร (จะกำหนด practical threshold ได้อย่างมีเหตุผล)
2. มี structure ที่ feature bundle ไหนน่าจะจับได้ (จะยืนยันหรือปฏิเสธ F1/F2/F3)
3. หลักฐานสนับสนุน separate vs pooled (§8.3)
4. Outlier day ที่อาจครอบงำ MAE — ต้องรายงานแต่ **ห้ามลบทิ้ง**


### 10.4 Pre-D1 exploratory signal screen — บันทึกไว้เพื่อความโปร่งใส

รันเมื่อ `2026-08-30` บน **train เท่านั้น** (165 sample dates · 319 symbol-days) ก่อนเริ่ม D1
เพื่อตอบคำถามนำของ §12 ว่า *phenomenon อะไรมีอยู่จริงในข้อมูลก่อน `15:45`*
D1 ระบุไว้เองว่า feature hypothesis ต้องมาจาก train-only EDA (§15.1) การ screen นี้จึงอยู่ใน
ขอบเขตที่ protocol อนุญาต — แต่ **มีต้นทุน** ที่ต้องประกาศ

| รายการ | ค่า |
|---|---|
| Signals ที่ screen | 18 intraday + 7 SETSMART lag-1 + 3 index = **28** |
| การทดสอบทั้งหมด | 28 × 2 symbols = **56 correlation tests** |
| SE ของ `r` ที่ `n ≈ 160` | ≈ `0.08` |
| False positive ที่คาดที่ α = 0.05 · \|r\| > 0.16 | ~2–3 ตัว |
| Signals ที่ \|r\| > 0.20 ทั้งสอง symbol | **1 ตัว** (`last_bar_ret`) |

**ผลผูกพัน**

- ตัวเลขทั้งหมดเป็น **in-sample บน train** 🚫 ห้ามรายงานเป็น performance ในที่ใด
- ทุก feature ที่ถูกเลือกเพราะ screen นี้ ต้องประกาศ `screen_derived: true` (§12.10)
- 50 tests ต้องปรากฏใน multiple-testing ledger (§12.9) และใน §26
- 🚫 screen นี้ **ไม่ใช่หลักฐานว่ามี phenomenon** เป็นเพียงการจัดลำดับความน่าสนใจ ·
  หลักฐานเกิดจาก mechanism card + null tests (§12.8) + fold stability เท่านั้น
- ผลเชิงตัวเลขทั้งหมดอยู่ใน §12.3 และต้องถูก reproduce เป็น artifact
  `signal_screen_train.json` ใน D1

---

## 11. Baselines

### 11.1 Baseline ทั้งสี่

| ID | ชื่อ | สูตร | บทบาท |
|---|---|---|---|
| **B1** | Last eligible price | `pred = last_eligible_close_t` | ⭐ **primary baseline** |
| **B2** | Previous official close | `pred = official_close_{t−1}` | context baseline |
| **B3** | Historical gap | `pred = last_eligible_close_t + median(gap_{t−1..t−20})` | ตรวจว่ามี drift ที่ใช้ประโยชน์ได้ไหม |
| **B4** | Ridge control | Ridge บน bundle F0 (3 features) | ตรวจว่า pipeline ทำงานถูก |

### 11.2 รายละเอียดที่ต้องระวัง

**B1** — เท่ากับทำนาย `gap = 0` พอดี เป็นตัวที่ใช้ประกาศว่า "ML ชนะ" ได้เพียงตัวเดียว

**B2** — `official_close_{t−1}` คือ close ของ **trade date ก่อนหน้าของ symbol นั้นใน daily
master** ไม่ใช่ "วันปฏิทินก่อนหน้า" และไม่ใช่วันก่อนหน้าใน 30m release
🚫 ห้าม forward-fill ข้ามวันหยุด ให้ใช้ previous available trade date และบันทึก `prev_gap_days`
(ตรวจแล้ว: ADVANC `{1:227, 2:8, 3:51, 4:12, 5:2, 6:5}` · KBANK `{1:221, 2:10, 3:52, 4:12, 5:4, 6:3}`)

**B3** — ต้อง **shift ก่อน rolling** เสมอ:

```python
# ถูก — ใช้ gap ของอดีตล้วน
roll = gap.groupby(symbol).shift(1).rolling(20, min_periods=20).median()
# ผิด — รวม gap ของวันปัจจุบัน = leakage
roll = gap.groupby(symbol).rolling(20).median()
```

**B4** — ถ้า B4 ให้ผลแย่กว่า B1 อย่างมาก (skill < −0.10) แสดงว่า pipeline มีบั๊ก ให้หยุดตรวจ
ก่อนเดินต่อ · B4 ไม่ใช่ candidate model และห้ามเลือกเป็นผลลัพธ์

### 11.3 Sample-key parity — บังคับ

```text
assert keys(B1) == keys(B2) == keys(B3) == keys(B4) == keys(model) == K_split
```

ทุก baseline และทุกโมเดลถูกประเมินบน **สมาชิกชุดเดียวกันเป๊ะ ๆ**
B2 และ B3 ต้องการ lookback — คีย์ที่คำนวณไม่ได้ **ต้องถูกตัดออกจาก `K` ตั้งแต่แรก**
สำหรับทุกตัว ไม่ใช่ตัดเฉพาะของ B2/B3 (warm-up block ใน §9.4 รับประกันข้อนี้ใน train
ส่วน valid/test อยู่ไกลจาก warm-up จึงไม่มีปัญหา)

### 11.4 Metric freeze

หลังคำนวณ baseline ครั้งแรกบน train และ folds:

- Freeze `MASE scale` ต่อ symbol (§16.2) เขียนลง `baseline_metrics.json` พร้อม checksum
- 🚫 **ห้ามคำนวณ MASE scale ใหม่** ใน phase ถัด ๆ ไป
- Freeze implementation ของทุก metric (ไฟล์เดียว, มี unit test, checksum บันทึกไว้)

---

## 12. Feature Engineering — Phenomenon Protocol and Feature Registry

### 12.0 คำถามนำของ phase นี้

> **"ข้อมูลก่อน `15:45` มี phenomenon อะไร ที่อาจบอก movement จาก anchor (`bar_end 15:30`)
> ไปถึง official close ได้จริง?"**

คำถามนี้ **ไม่ใช่** "ควรใส่ indicator ตัวไหน" — การเติม RSI / MACD / Bollinger โดยไม่มีกลไก
รองรับ คือ random feature search ซึ่งบน 319 train symbol-days จะผลิต false discovery
เร็วกว่าผลิต signal จริง ([Bailey et al., 2015](https://papers.ssrn.com/sol3/Papers.cfm?abstract_id=2326253))

**ข้อเท็จจริงเชิงโครงสร้างที่ต้องรู้ก่อนตั้ง hypothesis ใด ๆ — ช่วงที่ทำนายยาวกว่าที่ชื่อบอก**

ตรวจจาก train bars ทั้งหมด (`2026-08-30`) พบ `bar_end` 14 ค่าต่อวัน:

```text
eligible (bar_end <= 15:45)                    |  หลัง anchor — ห้ามใช้
10:00 10:30 11:00 11:30 12:00 12:30 [13:00]    |  16:00  16:30  17:00
14:00 14:30 15:00 15:30  ← anchor              |
เฉลี่ย 10.18 แท่ง/วัน (9–11)                    |  3 แท่ง = ~1.5 ชั่วโมง
```

`target_gap` จึงเป็น **ผลรวมของการซื้อขายต่อเนื่องอีกประมาณ 1.5 ชั่วโมง บวกกับการประมูลปิด**
ไม่ใช่ "ผลของ closing auction" อย่างเดียว ผลผูกพันสามข้อ:

1. Hypothesis ที่อธิบายเฉพาะกลไก auction จะครอบคลุม target ได้เพียงบางส่วน
2. **ข่าวและ order flow ที่มาถึงหลัง `15:30` คือ noise floor ที่ทำนายไม่ได้โดยนิยาม** —
   ไม่มี feature ใดจากข้อมูลก่อน `15:45` เข้าถึงมันได้ ส่วนนี้กำหนดเพดานของ skill
3. ยิ่งช่วงเวลายาว สัดส่วนของ noise ยิ่งมาก → เพดานยิ่งต่ำ (ดู §12.3)

### 12.1 นิยามของ phenomenon — ต้องมีเจ้าของเสมอ

Feature จะเข้า registry ได้ ต้องมาพร้อม **mechanism card** ครบสี่ช่อง เขียน **ก่อน** สร้าง feature

| ช่อง | คำถามที่ต้องตอบ | ตัวอย่างที่ยอมรับได้ | ตัวอย่างที่ปฏิเสธ |
|---|---|---|---|
| **AGENT** | ใครคือคนที่ทำให้ราคาขยับ | market maker ที่ต้องคืนสถานะ inventory | "ตลาดมี momentum" |
| **PRESSURE** | แรงซื้อขายนั้นเกิดจากอะไร และเป็น transient หรือ persistent | ผู้ต้องการสภาพคล่องเร่ง execute ก่อนปิด = transient | "indicator บอกว่า overbought" |
| **PERSISTENCE** | ทำไมแรงนั้นถึงยังส่งผลข้ามไปถึงราคาปิด | inventory ถูกคืนภายในชั่วโมงสุดท้าย จึงเห็นเป็น reversal | "เพราะ backtest ได้ผลดี" |
| **OBSERVABLE** | ทำไมข้อมูลก่อน `15:45` ถึงมองเห็นแรงนั้น | last-bar return + spread สะท้อนแรงกดชั่วคราว | "ลองแล้ว correlation สูง" |

**กติกา** — mechanism card ที่ช่องใดช่องหนึ่งตอบว่า "เพราะข้อมูลบอกอย่างนั้น" ถือว่า **ไม่ผ่าน**
นั่นคือคำอธิบายของ correlation ไม่ใช่คำอธิบายของ phenomenon

### 12.2 Mechanism inventory — แหล่งที่มาที่เป็นไปได้ทั้งหมดของ `target_gap`

| ID | กลไก | AGENT | เห็นได้ก่อน `15:45` | ทำนายได้ | สถานะใน V2 |
|---|---|---|---|---|---|
| **M1** | **Transient liquidity demand** — ผู้ต้องการสภาพคล่องเร่งซื้อขายท้ายวัน ดันราคาออกจาก fair value ชั่วคราว แล้วราคาถูกดึงกลับเมื่อผู้รับความเสี่ยงคืนสถานะ | impatient traders ↔ market makers | ✅ last-bar move, spread | 🟡 บางส่วน | **หลัก** → P1 |
| **M2** | **Order-imbalance carry-over** — imbalance ที่ยังดูดซับไม่หมดก่อน `15:30` ไหลต่อถึงการปิด | สถาบันที่ execute แบบ schedule (VWAP/TWAP) | 🟡 เห็นได้เฉพาะร่องรอยบน price path — **ไม่มี order book ใน dataset** | 🟡 อ่อน | รอง → P2 |
| **M3** | **Index & fund flow at the close** — passive fund ต้องซื้อขายที่ราคาปิดในวัน rebalance | index fund, ETF, index arb | ✅ ปฏิทินรู้ล่วงหน้าเป็นสัปดาห์ | ✅ เฉพาะวัน event | ❌ n น้อยเกิน → P4 diagnostic |
| **M4** | **Post-anchor information arrival** — ข่าวบริษัท ข่าว macro order flow ใหม่ ที่มาถึงหลัง `15:30` | ทุกคน | ❌ **โดยนิยาม** | ❌ | **noise floor** |
| **M5** | **Tick discreteness & bid-ask bounce** — anchor close ตกที่ bid หรือ offer แบบสุ่ม และ gap ถูกบังคับเป็นจำนวนเต็มของ tick | ไม่ใช่ agent — เป็นกลไกของตลาด | ✅ | ⚠️ **สร้าง correlation ปลอมได้** | **null ที่ต้องปฏิเสธ** → §12.8 |
| **M6** | **Auction price discovery** — call auction รวม order book ที่กว้างและสมดุลกว่า continuous จึงพิมพ์ราคาที่ต่างจากการซื้อขายท้ายวัน | ทุกคน | 🟡 ทางอ้อม | 🟡 | รอง → P3 |

**ข้อสรุปเชิงออกแบบ** — จากหกกลไก มีเพียง **M1 และ M6** ที่ (ก) มีร่องรอยในข้อมูลก่อน `15:45`
(ข) ไม่ต้องใช้ order book และ (ค) มีตัวอย่างมากพอจะวัดได้ · M3 มีกลไกชัดที่สุดแต่ n น้อยเกินไป
· M4 คือเพดาน · M5 ต้องถูกปฏิเสธก่อนจะอ้างว่าพบ M1

### 12.3 หลักฐานที่มีอยู่แล้ว ณ ตอนเริ่ม D1 (train-only, `2026-08-30`)

**(ก) Target เป็นปัญหา ±1 tick ไม่ใช่ปัญหา regression ต่อเนื่อง**

ค่า tick มาจากตาราง SET: `100–200` → `0.50` · `200–400` → `1.00` · ใน train ราคา anchor
อยู่ในแถบเดียวตลอด (KBANK `152.00`–`196.00` · ADVANC `270.00`–`385.00`) แต่ **ห้ามฝัง tick
เป็นค่าคงที่ต่อ symbol** — ดูคำเตือนใน §12.11 ข้อ 5

| | ADVANC (tick `1.00`) | KBANK (tick `0.50`) |
|---|---:|---:|
| `gap == 0` พอดี | **31.1%** | **33.5%** |
| \|gap\| ≤ 1 tick | 79.5% | 83.5% |
| \|gap\| ≤ 2 ticks | 95.0% | 96.2% |
| MAE ของ B1 | `0.975` THB = **0.98 tick** | `0.437` THB = **0.87 tick** |
| ทิศทาง up / flat / down | 34.8 / 31.1 / 34.2 % | 35.4 / 33.5 / 31.0 % |

การกระจายเกือบสมมาตรและไม่มี drift — B1 แข็งแรงเพราะ **หนึ่งในสามของวัน gap เป็นศูนย์เป๊ะ**
`skill = 0.02` แปลว่าต้องทำ MAE ดีขึ้น **0.02 tick** ซึ่งเทียบเท่าการทายถูกเพิ่มราว 2% ของวัน
ว่าวันไหน "ไม่ขยับ" กับ "ขยับ 1 tick"

**(ข) ผล screen 18 signals × 2 symbols (§10.4) — เรียงตาม \|r\| เฉลี่ย**

| Signal | r KBANK | r ADVANC | fold sign consistency | skill ceiling |
|---|---:|---:|---|---:|
| **`last_bar_ret`** (แท่ง `15:00`→`15:30`) | **−0.217** | **−0.232** | **4/4 · 3/4** | 2.4% · 2.7% |
| `accel` (แท่งสุดท้าย − แท่งก่อนหน้า) | −0.152 | −0.135 | 3/4 · 3/4 | 1.2% · 0.9% |
| `momentum_decay` (afternoon − morning) | −0.061 | −0.151 | 3/4 · 3/4 | 0.2% · 1.1% |
| `anchor_pos_in_range` | +0.014 | −0.147 | สลับเครื่องหมายข้าม symbol | ~0 |
| `anchor_pos × last3_ret` | −0.062 | −0.032 | 3/4 · 2/4 | 0.2% |
| `late_vol_ratio` (vol 3 แท่งท้าย ÷ vol ก่อนหน้า) | +0.015 | −0.053 | 2/4 · 2/4 | ~0 |
| อีก 12 signals | ทั้งหมดมี \|r\| ≤ `0.17` และ **ไม่มีตัวใดผ่านทั้งสองเกณฑ์พร้อมกัน** (ขนาด \|r\| > `0.20` ทั้งสอง symbol · เครื่องหมายเสถียร ≥ 3/4 folds ทั้งสอง symbol) | | | |

`skill_ceiling = 1 − √(1−r²)` คือเพดานของ MAE skill เมื่อรู้ค่า `r` ประชากรและใช้ linear เต็มที่
**เพดานที่ดีที่สุดในข้อมูลชุดนี้คือ ~2.4–2.7% ซึ่งอยู่ที่เส้น practical threshold `0.02` พอดี**

**(ค) Effect ที่เหลือรอดตัวเดียว เป็นแบบ magnitude-conditional**

แยกตามขนาดการเคลื่อนไหวของแท่งสุดท้าย (หน่วย tick):

| \|last-bar move\| | ADVANC n / r | mean gap ถ้าแท่งสุดท้ายขึ้น | KBANK n / r | mean gap ถ้าแท่งสุดท้ายขึ้น |
|---|---|---|---|---|
| `0` tick (ไม่ขยับ) | 72 / — | mean gap `+0.18` tick | 83 / — | mean gap `+0.12` tick |
| `1` tick | 72 / `−0.086` | `−0.256` THB | 66 / `−0.331` | `−0.219` THB |
| `> 1` tick | **17** / `−0.569` | `−0.500` THB (ลง → `+1.364`) | **9** / `−0.278` | `−0.250` THB (ลง → `+0.200`) |

อ่านผลตรง ๆ:

- ความสัมพันธ์ **เป็นลบ = reversal** ไม่ใช่ continuation — ขัดกับสัญชาตญาณ "ราคาวิ่งแรงท้ายวันแล้วไปต่อ"
- effect **แรงขึ้นตามขนาดการเคลื่อนไหว** ซึ่งเข้ากับ M1 (transient pressure) มากกว่า M2
- แต่ effect ที่แรงที่สุดตั้งอยู่บน **17 และ 9 วันเท่านั้น** → estimate จะไม่เสถียรข้าม fold แน่นอน
  และ fold-stability gate (§16.4 Gate 3) จะเป็นข้อที่เข้มที่สุด
- ความสัมพันธ์เป็น **non-linear** → Ridge เชิงเส้นจะ underfit; ต้องมี feature ที่เข้ารหัสความ
  conditional นี้ตรง ๆ หรือปล่อยให้ tree จับ

**(ง) SETSMART EOD lag-1 ที่มีอยู่แล้ว — ไม่มีอะไร**

`spread_bps` (t−1) ให้ `r = −0.193` (ADVANC) / `−0.088` (KBANK) ไม่สอดคล้องข้าม symbol ·
`close_vs_vwap`, `tr_share`, `turnover`, `value_z20`, `hl_range` ทั้งหมด \|r\| < 0.13 ·
`nvdr_buy_value` / `nvdr_sell_value` / `nvdr_net_value` **null ทั้ง 319 แถวในหน้าต่าง V2**

### 12.4 กติกาเหล็ก

| # | กฎ |
|---|---|
| 1 | ใช้เฉพาะคอลัมน์ที่มีจริงใน schema (23 คอลัมน์ ดู §2.5) |
| 2 | ทุก feature ต้องมี: สูตร, source fields, unit, lookback, minimum source lag, availability rule |
| 3 | Rolling calculation ต้อง **shift ก่อน rolling** เมื่อใช้ค่าที่ derive จาก target |
| 4 | 🚫 ห้ามใช้ `official_close_t` ของวันเดียวกัน |
| 5 | 🚫 ห้ามใช้ full-day high / low / volume |
| 6 | 🚫 ห้ามใช้แท่งที่ `bar_end > 15:45` ของวันเดียวกัน |
| 7 | 🚫 ห้ามใช้แท่ง label `15:30`, `16:00`, `16:30` ของวันเดียวกัน (สามแท่งหลัง anchor) |
| 8 | 🚫 ห้ามใช้ `volume`, `turnover_value` (R4 — ยังไม่ approved) |
| 9 | 🚫 ห้ามใช้ `retrieved_at` |
| 10 | 🚫 ห้ามใช้ `adjusted_close` (ไม่มีใน schema อยู่แล้ว) |
| 11 | 🚫 ห้าม forward-fill วันหรือแท่งที่หาย |
| 12 | 🚫 ห้ามทำ target-conditioned imputation |
| 13 | Missing indicator ใช้ได้เฉพาะเมื่อสถานะ missing นั้น **รู้ได้จริง ณ cutoff** |
| 14 | Feature selection ทำบน **train folds เท่านั้น** — valid/test ห้ามใช้เลือก feature |
| **15** | **ทุก feature ต้องมี mechanism card (§12.1) ครบสี่ช่อง** — feature ที่อธิบาย AGENT ไม่ได้ ห้ามเข้า registry |
| **16** | **ทุก phenomenon ต้องมี mechanical null อย่างน้อยหนึ่งตัว และต้องปฏิเสธ null ให้ได้ก่อน** จึงจะอ้างว่าพบ phenomenon (§12.8) |
| **17** | **Feature ที่เกิดจาก screen ต้องประกาศ `screen_derived: true`** และถูกนับใน multiple-testing ledger (§12.9) |
| **18** | **Tick normalization ใช้ได้กับ feature space เท่านั้น** — target และ metric ยังเป็น THB ตาม §6 และ §16 การเปลี่ยนหน่วยของ target = protocol ใหม่ (§24.3 ข้อ 4) |

### 12.5 Phenomenon registry — ผูก mechanism เข้ากับ hypothesis

| P | Phenomenon | Mechanism | Hypotheses | Bundle | สถานะ |
|---|---|---|---|---|---|
| **P0** | Anchor & scale control | — | H00 | F0 | pre-registered |
| **P1** | **Late-session transient-pressure reversal** | M1 | H01 (agnostic) → **H04 (directional)** | F1, **F4** | H04 ใหม่ |
| **P2** | Intraday path shape / imbalance carry-over | M2 | H01, H02 | F1, F2 | pre-registered |
| **P3** | **Zero-gap regime — วันที่ราคาปิด "ไม่ขยับ"** | M6 + M1 | **H05** | ~~F4~~ | **DEMOTED ที่ D3 — ตก null N5** |
| **P4** | Regime persistence ของ gap | M1 สะสม | H03 | F3 | pre-registered |
| **P5** | Market-wide vs idiosyncratic reversal | M1 ระดับตลาด | **H06** | — (รอ pin) | **ข้อมูลพร้อมแล้ว** (`master-index-30m-v1`) · ยังไม่ pin เข้า experiment |
| **P6** | Index & fund flow calendar | M3 | **H07** | — | **diagnostic เท่านั้น** |
| **N** | Bid-ask bounce & tick rounding | M5 | ไม่ใช่ hypothesis | — | null ที่ต้องปฏิเสธ §12.8 |

**H04 — Late-session transient-pressure reversal** *(directional: ลบ)*
AGENT: ผู้ต้องการสภาพคล่องที่เร่ง execute ช่วงท้าย vs ผู้รับความเสี่ยงที่ปล่อยสภาพคล่อง ·
PRESSURE: transient — ราคาถูกดันออกจาก fair value เพื่อแลกกับความเร็ว ·
PERSISTENCE: inventory ถูกคืนภายในชั่วโมงสุดท้าย และ auction พิมพ์ราคาที่ใกล้ fair value กว่า ·
OBSERVABLE: การเคลื่อนไหวของแท่งสุดท้ายก่อน cutoff เป็นร่องรอยของแรงกดนั้น
**Expected:** `corr(last_bar_move, target_gap) < 0` และ **\|effect\| เพิ่มตามขนาดการเคลื่อนไหว**
**Falsification:** เครื่องหมายเป็นบวก · หรือเครื่องหมายไม่คงที่ ≥ 2/4 folds · หรือ **ปฏิเสธ N1 ไม่ได้**

**H05 — Zero-gap regime predictability**
AGENT: ไม่มีใคร — วันที่ไม่มีแรงซื้อขายส่วนเกิน ·
PRESSURE: ต่ำจนไม่ทำให้ auction เคลื่อนออกจากราคาสุดท้าย ·
PERSISTENCE: ความเงียบมี autocorrelation ภายในวัน ·
OBSERVABLE: จำนวนแท่งที่ราคาไม่เปลี่ยน, range แคบเป็น tick, realized vol ต่ำ
**Expected:** วันที่ `n_flat_bars` สูงและ `range_ticks` ต่ำ มีโอกาส `gap = 0` สูงกว่าค่าเฉลี่ยฐาน
(31–34%) อย่างมีนัย และการยิงตรงไปที่ `gap = 0` ในวันเหล่านั้นทำให้ MAE ดีกว่า B1
**Falsification:** อัตรา `gap = 0` ในกลุ่มเงียบ ไม่ต่างจากฐาน · หรือความต่างมาจาก N3 (stale bar)
**เหตุผลที่ hypothesis นี้คุ้มที่สุด:** มันโจมตี mass ตรงกลางของ distribution (หนึ่งในสามของวัน)
ไม่ใช่หาง ซึ่งเป็นที่เดียวที่ skill 2% หาได้จริงบนตัวอย่างขนาดนี้

**ผลจริงที่ D3 (`2026-08-30`) — ตก null N5 ทั้งสอง feature**

| Feature | r vs `\|gap\|` ADVANC | r KBANK | fold signs ADVANC | ผล |
|---|---:|---:|---|---|
| `n_flat_bars_pre_cutoff` | `−0.068` | `−0.087` | `[+1, −1, −1, +1]` | เครื่องหมายไม่คงที่ |
| `range_ticks` | `+0.215` | `+0.263` | `[−1, +1, −1, +1]` | เครื่องหมายไม่คงที่ · N4 ทำให้ ADVANC เหลือ `+0.022` |

`range_ticks` มี correlation รวมที่ดูใช้ได้ (`+0.26` บน KBANK) และผ่าน N2/N3/N4 ของ KBANK
**มีเพียง fold-stability null เท่านั้นที่จับได้** ว่ามันไม่เสถียร → ทั้งสอง feature ออกจาก
predictive bundle ทุกตัว เหลือเป็น diagnostic ตาม §12.8

**H06 — Market-wide vs idiosyncratic reversal** — *ข้อมูลพร้อมแล้ว ยังไม่ถูก pin*
AGENT: แรงกดชั่วคราวระดับตลาด ไม่ใช่ระดับหุ้น ·
PRESSURE: fund flow และ index arbitrage ที่ปิดสถานะพร้อมกันทั้งตลาดช่วงท้ายวัน ·
PERSISTENCE: กลไกเดียวกับ M1 แต่เกิดที่ระดับดัชนี จึงสะท้อนลงหุ้นสมาชิกพร้อมกัน ·
OBSERVABLE: การเคลื่อนไหวของดัชนีในแท่งสุดท้ายก่อน cutoff

**สถานะข้อมูล (`2026-08-30`)** — `data/final_data/master-index-30m-v1` ถูก cut แล้วจาก
iTick run `20260830T140740Z` มี `SET`, `SET50`, `SET100` · schema เหมือน
`master-prices-30m-v1-1` ทุกคอลัมน์ · ครอบคลุม prediction dates ของ reference **313/313**
· มีแท่ง anchor `bar_end 15:30` **312/313 วัน** (ขาดวันเดียวคือ `2025-06-26` ทั้งสามดัชนี)

**Expected:** ถ้า reversal เป็นของตลาด `index_last_bar_move` ต้องสัมพันธ์กับ `target_gap`
ในทิศ **ลบ** ขนาดใกล้เคียงกับ `last_bar_move` ของหุ้นเอง (`≈ −0.22`)

**ผล screen บน train (`2026-08-30`, 6 tests เพิ่มใน ledger)**

| วัด | ค่า |
|---|---|
| `corr` ระหว่างดัชนีทั้งสาม (last-bar move) | `0.948`–`0.969` — **collinear แทบสมบูรณ์** |
| `corr(stock last-bar move, index last-bar move)` | KBANK `0.26`–`0.29` · ADVANC `0.41`–`0.42` |
| **`corr(index last-bar move, stock gap_bps)`** | **ADVANC `+0.05`…`+0.07` · KBANK `+0.07`…`+0.10`** |

`SE(r) ≈ 0.079` ที่ `n ≈ 160` → ค่าที่สังเกตได้อยู่ห่างจากค่าที่ H06 ทำนาย (`−0.22`) ประมาณ
`3.6` SE · **H06 ถูก falsify ในทิศที่ทำนายไว้ ด้วยกำลังทางสถิติที่เพียงพอ**

**ข้อสรุป** — reversal ที่พบใน P1 เป็น **idiosyncratic ไม่ใช่ market-wide** · ผลพลอยได้ที่สำคัญ
คือ KBANK และ ADVANC นับเป็นหลักฐาน **สองชิ้นกึ่งอิสระ** ไม่ใช่ effect เดียวที่นับซ้ำ
ซึ่งทำให้หลักฐานของ P1 แข็งแรงกว่าที่ประเมินไว้ตอนแรก

**Caveat** — ตัวเลขนี้เป็น in-sample บน train ไม่มี fold CI · และในวันที่ดัชนีไม่มีแท่ง
`bar_end 15:30` (1 วัน) การคำนวณ screen หยิบคู่แท่งผิด · implementation จริงต้อง assert
`anchor bar_end == 15:30` แบบเดียวกับฝั่งหุ้น

> 🚫 **ยังใช้ใน experiment ไม่ได้จนกว่าจะ pin** — ตาม §15.4 ข้อ 3 การเพิ่ม source ต้อง
> ทำก่อน D1 เท่านั้น และต้อง (1) เพิ่ม checksum ของ `master-index-30m-v1` เข้า
> `PINNED_DATASET_CHECKSUMS` (2) rerun F0–F8 (3) bump experiment version เป็น
> `task3-30m-v2.1` · ถ้าเริ่ม D1 ไปแล้วค่อยเพิ่ม ต้องขึ้น V3 ทั้งชุด

**H07 — Index & fund flow calendar** *(diagnostic เท่านั้น)*
วัน index review effective / month-end / futures settlement มี n รวมไม่ถึง 10 ในหน้าต่าง train
🚫 ห้ามเป็น predictive feature · ✅ ใช้เป็น slice ใน §20 และเป็นคำอธิบายของ outlier day

### 12.6 Feature registry — pre-registered F0–F3 (ไม่แก้)

**F0 — Anchor (3)**

| Feature | สูตร | Source | Unit | Lookback |
|---|---|---|---|---|
| `last_eligible_close` | close ของแท่ง `max(bar_end)` ที่ `bar_end <= 15:45` | 30m `close` | THB | 0 |
| `prev_official_close` | close ของ previous trade date ของ symbol | daily `close` | THB | 1 trade date |
| `anchor_minus_prev_close` | `last_eligible_close − prev_official_close` | ทั้งสอง | THB | 1 |

**F1 — Intraday path และ returns (6)**

| Feature | สูตร | Unit | Lookback |
|---|---|---|---|
| `first_eligible_open` | open ของแท่ง label `09:30` | THB | 0 |
| `open_to_anchor_ret` | `last_eligible_close / first_eligible_open − 1` | ratio | 0 |
| `morning_ret` | `close(12:00) / first_eligible_open − 1` | ratio | 0 |
| `afternoon_to_anchor_ret` | `last_eligible_close / open(14:00) − 1` | ratio | 0 |
| `last_bar_ret` | `close(15:00) / close(14:30) − 1` | ratio | 0 |
| `last3_bar_ret` | `close(15:00) / close(13:30 หรือแท่งที่ 3 ก่อนหน้า) − 1` | ratio | 0 |

**F2 — Pre-cutoff range และ volatility (5)**

| Feature | สูตร | Unit | Lookback |
|---|---|---|---|
| `pre_cutoff_high` | `max(high)` เหนือแท่ง eligible ทั้งหมดของวันนั้น | THB | 0 |
| `pre_cutoff_low` | `min(low)` เหนือแท่ง eligible ทั้งหมดของวันนั้น | THB | 0 |
| `pre_cutoff_range_pct` | `(high − low) / last_eligible_close` | ratio | 0 |
| `pre_cutoff_realized_vol` | `std` ของ log-return ระหว่างแท่ง eligible ที่ติดกัน | ratio | 0 |
| `anchor_pos_in_range` | `(anchor − low) / (high − low)` | ratio `[0,1]` | 0 |

**F3 — Historical closing-gap state (3 predictive features)**

| Feature | สูตร | Unit | Lookback |
|---|---|---|---|
| `roll_gap_median_20` | `median` ของ `target_gap` **20 วันก่อนหน้า** (shift แล้ว) | THB | 20 |
| `roll_gap_std_20` | `std` ของ `target_gap` 20 วันก่อนหน้า (shift แล้ว) | THB | 20 |
| `roll_gap_pos_rate_20` | สัดส่วนวันที่ `gap > 0` ใน 20 วันก่อนหน้า (shift แล้ว) | ratio | 20 |

ข้อมูลต่อไปนี้ยังคงคำนวณและเก็บไว้เพื่อ QA, slice analysis และ missing-bar sensitivity
แต่ **ห้ามใช้เป็น predictive input ใน V2**: `prev_gap_days`, `dow`, `month_sin`,
`month_cos`, `n_eligible_bars`, `has_bar_1230`, `has_bar_1330`

### 12.7 BUNDLE_F4 — ส่วนขยายแบบมีเงื่อนไข (ใหม่)

Bundles ยังเป็น cumulative และยังต้องรัน F0–F3 ให้ครบก่อนตัดสินใด ๆ

```text
BUNDLE_F0 = F0                       ( 3 features)
BUNDLE_F1 = F0 + F1                  ( 9 features)
BUNDLE_F2 = F0 + F1 + F2             (14 features)
BUNDLE_F3 = F0 + F1 + F2 + F3        (17 features)   ← pre-registered เดิม จบที่นี่
BUNDLE_F4 = BUNDLE_F3 + F4           (21 features)   ← ใหม่ · conditional
BUNDLE_FOCUS = F0 + F4               ( 7 features)   ← ใหม่ · minimal test ของ P1+P3
```

**F4 — Transient pressure และ quiet-day state (4 predictive features)**

| Feature | สูตร | Phenomenon | Unit | Lookback |
|---|---|---|---|---|
| `last_bar_move_ticks` | `(anchor − close(14:30)) / tick_size(anchor)` | P1 / H04 | tick | 0 |
| `last_bar_move_ticks_capped` | `clip(last_bar_move_ticks, −3, +3)` | P1 / H04 | tick | 0 |
| `n_flat_bars_pre_cutoff` | จำนวนแท่ง eligible ที่ `close == close` ของแท่งก่อนหน้า | P3 / H05 | count | 0 |
| `range_ticks` | `(pre_cutoff_high − pre_cutoff_low) / tick_size(anchor)` | P3 / H05 | tick | 0 |

- `tick_size(·)` มาจาก **ตาราง tick ของ SET** ซึ่งเป็นกฎสาธารณะที่คงที่และรู้ได้ ณ cutoff
  ต้องเขียนเป็นฟังก์ชัน deterministic พร้อม unit test และบันทึก `tick_table_version` ใน registry
- `last_bar_move_ticks_capped` มีเหตุผลจาก §12.3(ค): effect แรงสุดตั้งอยู่บน 17 และ 9 วัน
  การ cap ที่ ±3 ticks จำกัดไม่ให้ไม่กี่วันครอบงำ coefficient ของ linear model
- 🚫 F4 **ห้ามมีมากกว่า 4 features** และห้ามเพิ่มหลังเริ่ม D2

**ขนาดจริงหลัง D3 (`2026-08-30`)** — H05 ถูก demote ทำให้ bundle ที่เข้า D5 หดลง
ตัวเลข pre-registered ไม่ถูกแก้ย้อนหลัง ทั้งสองชุดถูกบันทึกคู่กันใน `effective_bundles.json`

| Bundle | pre-registered | effective |
|---|---:|---:|
| `BUNDLE_F0`–`BUNDLE_F3` | 3 / 9 / 14 / 17 | ไม่เปลี่ยน |
| `BUNDLE_F4` | 21 | **19** |
| `BUNDLE_FOCUS` | 7 | **5** |

**เงื่อนไขก่อนสร้าง F4**

| # | เงื่อนไข |
|---|---|
| 1 | BUNDLE_F0–F3 ต้องรัน screen ครบและบันทึกผลแล้ว (S1) |
| 2 | Mechanism card ของ H04 และ H05 ต้องเขียนครบและ hash ก่อนสร้าง feature |
| 3 | ต้องมีงบเหลือหลังหักตาม §14.3 (ตัด tuning จาก 10 → 6) |
| 4 | ต้องผ่าน null tests §12.8 ถึงจะอยู่ใน predictive bundle ได้ |

### 12.8 Mechanical-null tests — N1–N5 (ใหม่ · บังคับ)

> **หลักการ** — correlation ที่พบใน §12.3 อาจเกิดจากกลไกของตลาดล้วน ๆ โดยไม่มี phenomenon ใด
> การอ้างว่า "พบ phenomenon" จึงต้องปฏิเสธคำอธิบายเชิงกลเหล่านี้ให้ได้ก่อน
> ผลทั้งหมดเขียนลง `mechanism_audit.json` และรันใน D3 คู่กับ causal tests §17.1

| # | Null — คำอธิบายที่ไม่ต้องมี phenomenon | วิธีปฏิเสธ | ถ้าปฏิเสธไม่ได้ |
|---|---|---|---|
| **N1** | **Bid-ask bounce** — `anchor` ตกที่ bid หรือ offer แบบสุ่ม ทำให้ `corr(last_bar_move, gap) < 0` เกิดขึ้นเองโดยไม่มีแรงกดใด | effect ต้องคงเครื่องหมายเดิมเมื่อจำกัดเฉพาะวันที่ \|last-bar move\| > 1 tick **และ** ต้องไม่หายไปเมื่อ control ด้วย `spread_bps` (t−1) | feature ถูกลดชั้นเป็น **diagnostic** ห้ามอยู่ใน predictive bundle |
| **N2** | **Tick rounding** — `gap` ถูกบังคับให้เป็นจำนวนเต็มของ tick การถดถอยบน THB จึงจับ quantization | ทำซ้ำการวิเคราะห์ในหน่วย tick — เครื่องหมายและลำดับความแรงต้องไม่เปลี่ยน | ต้องรายงานว่า effect เป็น artifact ของหน่วย และห้ามอ้างเป็น market phenomenon |
| **N3** | **Stale bar** — แท่งสุดท้ายไม่มีการซื้อขายจริง ราคาเป็นค่าเดิมที่ค้างอยู่ | แยกวันที่แท่งสุดท้ายมี `high == low` หรือ `close` ไม่เปลี่ยน ออกวิเคราะห์ต่างหาก และรายงานทั้งสองกลุ่ม | feature ต้องมี availability caveat และ H05 ต้องระบุว่าวัดความเงียบของตลาดหรือของ source |
| **N4** | **Few-day dominance** — effect ถูกขับด้วยวันจำนวนน้อยมาก | ตัด 5 วันที่ \|gap\| สูงสุดต่อ symbol ออก แล้ว effect ต้องคงเครื่องหมายเดิม · ต้องรายงาน `n_days_driving_effect` | ประกาศชัดว่า effect ขับด้วย n วัน และ CI ต้องสะท้อนความไม่แน่นอนนั้น |
| **N5** | **Screen selection** — effect เป็นผลของการเลือกที่ดีที่สุดจาก 50 tests (§10.4) | เครื่องหมายต้องคงที่ ≥ 3/4 folds **และ** mechanism card ต้องถูกเขียนและ hash ก่อนเห็นผล fold ที่เหลือ | นับเป็น exploratory finding เท่านั้น ห้ามอ้างใน conclusion ว่าเป็นหลักฐาน |

**กติกา** — N1–N5 เป็น **hard gate ของ feature ไม่ใช่ของ model** feature ที่ปฏิเสธ null ไม่ได้
ยัง build ได้และยังรายงานได้ แต่ **ต้องออกจาก predictive bundle** และย้ายไปเป็น diagnostic
ผลของ N1–N5 ต้องปรากฏใน final report ทุกกรณี ไม่ว่าจะผ่านหรือไม่

### 12.9 Multiple-testing ledger

ทุก signal ที่เคยถูกนำไป correlate กับ target บน train ต้องถูกบันทึกใน
`signal_screen_ledger.json` **ไม่ว่าจะถูกนำไปใช้หรือไม่**

```json
{
  "signal": "late_vol_ratio",
  "screened_at": "2026-08-30",
  "phase": "pre-D1",
  "target": "gap_bps",
  "r_by_symbol": {"KBANK": 0.015, "ADVANC": -0.053},
  "fold_sign_consistency": {"KBANK": 0.50, "ADVANC": 0.50},
  "promoted_to_registry": false,
  "reason": "no consistent sign; mechanism card fails PERSISTENCE"
}
```

| กติกา | ค่า |
|---|---|
| จำนวน signal ที่ screen ไปแล้ว | **28** (18 intraday + 7 SETSMART lag-1 + 3 index) = 56 tests |
| เพดานตลอดโปรเจกต์ | **40 signals** — เกินแล้วหยุด ไม่ขยาย |
| ต้องรายงานใน §26 | จำนวน screen ทั้งหมด ไม่ใช่เฉพาะที่ใช้ |

### 12.10 Registry schema

`feature_registry.json` ต้องมีต่อ feature:

```json
{
  "name": "last_bar_move_ticks",
  "bundle": "F4",
  "phenomenon_id": "P1",
  "hypothesis_ids": ["H04"],
  "mechanism": {
    "agent": "liquidity demanders vs risk-absorbing market makers",
    "pressure": "transient — price concession paid for immediacy before the close",
    "persistence": "inventory is unwound within the final session hour; the call auction prints closer to fair value",
    "observable": "the final pre-cutoff bar move is the trace of that concession"
  },
  "expected_sign": "negative",
  "null_tests": ["N1", "N2", "N4", "N5"],
  "screen_derived": true,
  "formula": "(last_eligible_close - close(14:30)) / tick_size(last_eligible_close)",
  "source_fields": ["30m.close@bar_end<=15:45"],
  "tick_table_version": "set-tick-2024-01",
  "unit": "tick",
  "lookback_trading_days": 0,
  "min_source_lag_days": 0,
  "availability_rule": "both bars close at or before 15:45; never uses official_close_t",
  "dtype": "float64",
  "na_policy": "row excluded from K if undefined; never imputed"
}
```

พร้อม `registry_sha256` ของทั้งไฟล์ ซึ่งต้องถูกอ้างในทุก experiment record

### 12.11 หมายเหตุการออกแบบที่ต้องบันทึก

1. `roll_gap_*` ทั้งสามตัวใช้ `target_gap` ของอดีต ซึ่งรู้แล้วจริง ณ cutoff (gap ของวัน `t−1`
   รู้ตั้งแต่ปิดตลาดวัน `t−1`) แต่ **ต้อง shift(1) ก่อน rolling เสมอ** และต้องมี unit test
   ยืนยัน (§17.1 check 7)
2. `prev_gap_days`, calendar และ availability fields เป็น diagnostic/slice variables เท่านั้น
3. **Division-by-zero policy** — ถ้า `pre_cutoff_high == pre_cutoff_low` ให้
   `pre_cutoff_range_pct = 0.0`, `anchor_pos_in_range = 0.5` และ `range_ticks = 0.0` ·
   เป็นกฎ deterministic ที่รู้ได้ ณ cutoff · ต้องบันทึกจำนวนเคสที่เกิด
4. ค่า availability ที่รู้ ณ `15:45` ใช้ได้สำหรับ QA และ sensitivity analysis เท่านั้น
5. **Tick size เป็นฟังก์ชันของราคา — และ ADVANC อยู่ใกล้ขอบแถบ**
   ต้องคำนวณ `tick_size` **รายแถวจาก `last_eligible_close`** เสมอ (รู้ได้ ณ cutoff)
   🚫 ห้ามคำนวณจาก `official_close` และ 🚫 ห้ามฝังเป็นค่าคงที่ต่อ symbol
   ในหน้าต่าง train ราคา anchor สูงสุดของ ADVANC คือ `385.00` ซึ่งห่างจากขอบ `400`
   (จุดที่ tick เปลี่ยนจาก `1.00` เป็น `2.00`) เพียง `15` THB · ถ้า valid หรือ test มีวันที่
   ราคาข้ามขอบนี้ feature หน่วย tick จะเปลี่ยน scale ทันที ต้องมี unit test ครอบขอบทุกแถบ
   และต้องนับจำนวนวันที่ข้ามแถบไว้ในรายงาน

### 12.12 กติกา keep / drop

ใช้กฎเดียวกับ §15.3 สำหรับทุก bundle · เพิ่มเงื่อนไขสำหรับ F4:

```text
keep(BUNDLE_F4) ⟺ median_skill(F4) − median_skill(F3) ≥ 0.005
              AND fold-level skill ของ F4 ไม่แย่ลงมากกว่า 1 fold
              AND null tests §12.8 ของทุก feature ใน F4 ผ่าน
```

ถ้า `BUNDLE_FOCUS` (7 features) ให้ skill ใกล้เคียงหรือดีกว่า `BUNDLE_F4` (21 features)
ให้เลือก `BUNDLE_FOCUS` ตามหลัก simplicity ใน §15.3 และบันทึกเหตุผล

---

## 13. Preprocessing

### 13.1 โครงสร้าง

ใช้ `sklearn.pipeline.Pipeline` + `ColumnTransformer` เสมอ — ไม่มีการ transform นอก Pipeline

```python
ColumnTransformer([
    ("cont", RobustScaler(),        CONTINUOUS),   # Ridge / MLP
    # Predictive V2 bundles contain numeric price/path/range/gap-state fields only.
])
```

| Model family | Continuous | Categorical | Binary |
|---|---|---|---|
| Ridge | `RobustScaler` | none in predictive bundle | none in predictive bundle |
| MLP | `RobustScaler` | none in predictive bundle | none in predictive bundle |
| RandomForest | **passthrough** | none in predictive bundle | none in predictive bundle |
| GradientBoosting | **passthrough** | none in predictive bundle | none in predictive bundle |

`RobustScaler` ไม่ใช่ `StandardScaler` เพราะ gap-derived features มี outlier day

### 13.2 นโยบายที่บังคับ

| # | กฎ |
|---|---|
| 1 | 🚫 ห้าม fit imputer / scaler / encoder บน valid หรือ test |
| 2 | 🚫 **ห้ามแทน NaN / inf ด้วย 0 แบบเงียบ ๆ** |
| 3 | **ไม่มี imputer ใน pipeline** — แถวที่คำนวณ feature ไม่ครบถูกตัดออกจาก `K` ตั้งแต่ §8.2 |
| 4 | ก่อน fit ทุกครั้ง: `assert np.isfinite(X).all()` — ถ้าไม่ผ่านให้ raise ไม่ใช่ซ่อม |
| 5 | ถ้ามี categorical field ใน pre-registered pooled diagnostic ให้ใช้ `handle_unknown="ignore"`; categorical และ availability fields ไม่อยู่ใน predictive bundle หลัก |
| 6 | Serialized pipeline (`joblib`) ต้อง reproduce prediction เดิม — `max\|Δ\| < 1e-12` |
| 7 | `fit_scope_proof.json` ต้องบันทึก min/max `trade_date` ที่แต่ละ transformer เห็น |
| 8 | 🚫 ห้าม fit preprocessing ครั้งเดียวแล้วใช้ซ้ำข้าม fold |

### 13.3 Outlier policy

- 🚫 **ห้ามลบ outlier day** — outlier คือส่วนหนึ่งของโจทย์
- `RobustScaler` จัดการผลกระทบต่อ scaling แล้ว
- ผลกระทบต่อ metric รายงานผ่าน median AE และ p90 AE (§16.2) และ slice `large-gap days` (§20)

---

## 14. Candidate Models and Trial Budget

### 14.1 Model families — สี่ family เท่านั้น

| Family | Class | เหตุผล |
|---|---|---|
| Ridge | `sklearn.linear_model.Ridge` | linear baseline · จำเป็นสำหรับ bundle screen |
| Gradient Boosting | `sklearn.ensemble.GradientBoostingRegressor` | non-linear, ทนกับ feature น้อย |
| Random Forest | `sklearn.ensemble.RandomForestRegressor` | bagging family (เลือกแทน Extra Trees) |
| MLP | `sklearn.neural_network.MLPRegressor` | ตอบ **ANN requirement** ของรายวิชา |

🚫 ไม่ใช้ LSTM / Transformer / deep sequence models ในเวอร์ชันนี้ (§4.2 · `AGENTS.md`)

### 14.2 ข้อกำหนดของ MLP

- ขนาดเล็ก: hidden layers ไม่เกิน `(64, 32)`
- **`early_stopping=False` บังคับสำหรับ V2** — ห้ามใช้ `validation_fraction` หรือ
  `n_iter_no_change` เป็น internal random validation เพราะไม่ใช่ chronological validation
- ใช้ fixed `max_iter` และเลือก `alpha`, architecture และ learning rate ด้วย outer anchored
  walk-forward เท่านั้น
- `alpha` (L2) ต้องอยู่ใน search space
- `max_iter` กำหนดชัด และ **ConvergenceWarning ต้องถูกบันทึกใน experiment log ไม่ใช่ปิดเสียง**

> **ANN เป็น requirement ของรายวิชา ไม่ใช่เหตุผลให้เลือก ANN**
> ถ้า MLP ไม่ผ่าน acceptance gates ให้รายงานว่า "ทดลอง ANN แล้วไม่ผ่าน" ตามจริง
> 🚫 ห้ามตีความว่า ANN ต้องถูกเลือกเพราะเป็น requirement

### 14.3 Trial budget — ต่อ symbol

| ขั้น | งบ | หมายเหตุ |
|---|---:|---|
| Bundle screen (Ridge + GradientBoosting, 1 config × 4 bundles F0–F3) | 8 | ทั้งสอง family เป็น sanity screen |
| Pooled-vs-separate (Ridge, bundle ที่ชนะ) | 1 | pre-registered (§8.3) |
| Price-level diagnostic (Ridge, F0) | 1 | pre-registered (§6.5) |
| **Phenomenon block (Ridge + GB × `BUNDLE_F4` และ `BUNDLE_FOCUS`)** | **4** | **conditional §12.7** — รันเฉพาะเมื่อผ่านเงื่อนไขทั้ง 4 ข้อ |
| Family screen (4 families × default config) | 4 | ใช้ bundle ที่ชนะ |
| Tuning (≤ 2 families × ≤ 3 configs) | ≤ 6 | **ลดจาก 10** เพื่อจ่ายค่า phenomenon block |
| **รวมสูงสุด** | **≤ 24 trials / symbol** | เพดานเดิม ไม่ขยาย |

**เหตุผลที่ตัด tuning 10 → 6 แทนการขยายเพดาน** — §12.3 แสดงว่าเพดานของ skill บนข้อมูลชุดนี้
อยู่ที่ ~2.4% การปรับ hyperparameter รอบที่ 4–10 บน `n = 319` เปลี่ยน MAE ได้น้อยกว่าการทดสอบ
ว่ามี phenomenon จริงหรือไม่มาก และการขยายเพดาน trial จะเพิ่ม multiple-testing risk โดยตรง
🚫 ถ้าเงื่อนไข §12.7 ไม่ผ่าน **ห้ามคืนงบ 4 trials นั้นให้ tuning** — ให้ปล่อยงบเหลือ

**กติกา**

- Model families ที่เข้า tuning: **ไม่เกิน 2 ต่อ symbol** เลือกจาก family screen (train-CV)
- Hyperparameter configurations: **ไม่เกิน 3 ต่อ family ที่เลือก** · **ไม่เกิน 6 รวม**
- Search space ต้อง **ordered และ freeze ไว้ล่วงหน้า** ใน `search_space.json`
- Stochastic models (RF, GB, MLP) ใช้ seeds `42, 43, 44` · deterministic (Ridge) รันครั้งเดียว
  และให้ seed std = 0 โดยนิยาม
- **Failed runs นับในงบ** (เช่น ConvergenceWarning, NaN loss, exception)
- 🚫 **ห้ามขยาย search space หลังเห็น external validation**

### 14.4 Experiment record — บังคับทุก trial

```json
{
  "experiment_id": "task3-30m-v2/<RUN_ID>/<symbol>/<family>/<config_id>/<seed>",
  "dataset_version": "master-prices-30m-v1-1",
  "dataset_sha256": {"KBANK.parquet": "...", "ADVANC.parquet": "..."},
  "label_dataset_sha256": "afe92b55...",
  "code_version": "<git rev>",
  "config_sha256": "...",
  "feature_bundle": "BUNDLE_F1",
  "feature_registry_sha256": "...",
  "research_hypothesis_ids": ["H01"],
  "research_hypotheses_sha256": "...",
  "fold_definitions_sha256": "...",
  "folds": [1, 2, 3, 4],
  "seed": 42,
  "params": {"alpha": 1.0},
  "runtime_seconds": 0.0,
  "status": "ok | failed",
  "metrics": {"mae_level": 0.0, "skill_vs_b1": 0.0, "...": 0.0},
  "artifact_sha256": {"model": "...", "oof": "..."},
  "validation_values_accessed": false,
  "test_values_accessed": false
}
```

---

## 15. Development Loop

### 15.1 วงจรการทำงาน

```text
        ┌──────────────────────────────────────────────────────────┐
        │  D0  freeze research hypothesis registry (§12.5)           │
        │  D1  mechanism card + registry entry + screen artifact     │
        │      ── feature ที่ไม่มี AGENT → ตกที่นี่ ไม่ต้องสร้าง        │
        │  D2  สร้าง feature bundle (cumulative, ตาม §12.6–12.7)     │
        │  D3  causal tests §17.1  ── FAIL → หยุด                    │
        │      + mechanical-null tests §12.8 ── FAIL → demote        │
        │  D4  ตรวจ cross-bundle sample-key parity                   │
        │  D5  bundle screen: Ridge + GB × bundles                   │
        │  D6  เลือก bundle จาก performance + stability + simplicity │
        │  D7  family screen / log ตาม §14.4                         │
        └───────────────┬──────────────────────────────────────────┘
                        │  ยังมีงบ bundle เหลือ และยังไม่ชน stop rule
                        └──► วนกลับ D1
                        │
                        ▼  งบหมด หรือชน stop rule
        D8  bounded tuning ตาม trial budget (§14.3)
        D9  freeze ONE primary finalist / symbol
            optional challenger = diagnostic only  ──► §18
```

### 15.2 กติกาของ loop

| # | กฎ |
|---|---|
| 1 | การวนซ้ำเกิดบน **train rolling-CV เป็นหลัก** |
| 2 | 🚫 **ห้ามดู test** ในทุกขั้นของ loop |
| 3 | 🚫 **ห้ามอ่าน external validation ซ้ำเพื่อไล่ปรับ feature** — valid เปิดครั้งเดียวใน §18 |
| 4 | ต้องรัน **pre-registered F0, F1, F2, F3 ให้ครบ** ก่อนใช้ S3; bundle เป็น cumulative และไม่สลับ subset ไปมา |
| 5 | ทุก trial ต้องบันทึกแม้จะล้มเหลว |
| 6 | ถ้าพบ leakage ใน D3 → หยุดทันที ย้อนไป §24.3 |
| 7 | D0 ต้องสร้าง registry ก่อน D1; hypothesis ที่ไม่อยู่ใน registry ห้ามนำมาเป็น predictive feature |
| 8 | Challenger ถ้ามี ต้องถูกระบุไว้ก่อน valid และห้ามใช้เลือกผล acceptance |
| **9** | **ลำดับบังคับใน D1 คือ mechanism card → registry entry → สร้าง feature** ห้ามสลับ · การสร้าง feature ก่อนแล้วค่อยหาเหตุผลย้อนหลัง คือ HARKing และเป็นเหตุให้ feature ถูกปฏิเสธ |
| **10** | **Null tests §12.8 เป็น gate ของ feature ไม่ใช่ของ model** — feature ที่ปฏิเสธ null ไม่ได้ ยังรายงานได้ แต่ต้องออกจาก predictive bundle |
| **11** | **ทุก signal ที่ correlate กับ target ต้องลง ledger (§12.9)** ไม่ว่าจะใช้หรือไม่ · เพดาน 40 signals ตลอดโปรเจกต์ |

### 15.3 การตัดสิน keep / drop bundle

Keep bundle ที่ใหญ่ขึ้นก็ต่อเมื่อ **train-CV median skill เพิ่มขึ้นอย่างเสถียร**:

```text
keep(F_{k+1})  ⟺  median_skill(F_{k+1}) − median_skill(F_k) ≥ 0.005
             AND  fold-level skill ของ F_{k+1} ไม่แย่ลงมากกว่า 1 fold
```

มิฉะนั้น drop และคง `F_k` เป็น bundle ที่ชนะ แต่การตัดสินนี้ทำได้ **หลังรันครบ F0–F3**
เท่านั้นสำหรับชุด pre-registered นี้ · สำหรับ `BUNDLE_F4` และ `BUNDLE_FOCUS` ใช้เงื่อนไข
เพิ่มเติมใน §12.12

**Simplicity tie-break** — ถ้า bundle เล็กให้ skill ต่างจาก bundle ใหญ่ไม่เกิน `0.005`
ให้เลือก **bundle ที่เล็กกว่าเสมอ** และบันทึกเหตุผล · บน `n = 319` train symbol-days
การเพิ่ม feature มีต้นทุน variance ที่ไม่ปรากฏใน train-CV แต่จะปรากฏใน valid

### 15.4 การจัดสรรเวลาแบบงาน Quant Research

> ตารางนี้เป็น **คำแนะนำด้าน project management ที่ปรับตามความเสี่ยงของ V2** ไม่ใช่
> acceptance gate, ไม่ใช่สถิติสำรวจอุตสาหกรรม และไม่เปลี่ยนลำดับ Phase, trial budget หรือ
> stop rules ที่ freeze ไว้แล้ว ให้ตีความเป็น effort points จากงบรวม 100 หน่วย ไม่ใช่จำนวนวันตายตัว

ในงาน quant จริง เวลาที่มีมูลค่าสูงมักอยู่ที่การยืนยันว่าคำถาม, ข้อมูล, เวลาเผยแพร่ข้อมูล,
baseline และวิธีประเมินถูกต้อง มากกว่าการเพิ่มจำนวนโมเดล งานวิจัยด้าน backtesting เตือนว่า
ข้อมูลการเงินมีจำกัดเมื่อเทียบกับความซับซ้อนของ ML และการลอง specification มากเกินไปทำให้
ผลที่ดูดีที่สุดมีโอกาสเป็น false discovery สูงขึ้น
([Arnott, Harvey & Markowitz, 2019](https://people.duke.edu/~charvey/Research/Published_Papers/P138_A_backtesting_protocol.pdf);
[Bailey et al., 2015](https://papers.ssrn.com/sol3/Papers.cfm?abstract_id=2326253))

**งบเวลาที่แนะนำสำหรับ V2**

| งาน | Phase ที่เกี่ยวข้อง | Effort | ให้เวลาพิเศษกับอะไร |
|---|---|---:|---|
| Independent-source discovery | ก่อน F0 / F0 | **10%** | หา 30m source ที่ตรวจสอบได้อิสระ, semantics ของ bar finalization, สิทธิ์ใช้งาน และ point-in-time availability |
| Data, contract และ test boundary | F0–F5 | **20%** | checksum, version boundary, cutoff `15:45`, label source, PIT replay, chronological split และ test seal |
| Train-only EDA, hypothesis และ causal features | F6–F7, D0–D7 | **30%** | อธิบายกลไกที่ feature อาจช่วย, ตรวจ availability ราย feature, shift-before-rolling และความเสถียรข้าม fold |
| Baseline, statistics และ effective challenge | F8, C1–C6 | **20%** | sample-key parity, B1 comparison, uncertainty/CI, acceptance gates, leakage audit และการท้าทายข้อสรุป |
| Model family และ tuning | D8–D9 | **10%** | เทียบ family ภายในงบ, ตรวจ seed stability และ freeze ก่อนเปิด valid — ไม่ขยาย search เพราะคะแนนยังไม่ดี |
| One-shot test, reproducibility และ reporting | T1–T8 | **10%** | ลำดับ `S < H < A`, checksum, access ledger, model card, limitations และคำสั่ง reproduce |

สัดส่วนนี้ **ไม่ใช่ลำดับการรัน** — ต้องทำ F0 → … → T7 ตามเดิม เหตุผลที่ data/PIT และ
hypothesis/features ได้เวลารวม 60% คือ V2 มีเพียง 609 symbol-days, ช่วงข้อมูลประมาณ 16 เดือน,
มี sample-selection bias ที่ยังเปิดอยู่ และ encoded feature width อาจสูงเมื่อเทียบกับจำนวน train
sample ต่อหุ้น การเพิ่ม architecture หรือ hyperparameter จึงเพิ่ม multiple-testing risk ได้เร็วกว่าที่
เพิ่มข้อมูลจริง แนวทาง empirical ML ใน finance ก็แยก train/validation/test ตามเวลาและสงวน test
ไว้ประเมินหลัง tuning
([Gu, Kelly & Xiu, 2020](https://academic.oup.com/rfs/article/33/5/2223/5758276))

**วิธีใช้เวลาสำหรับการค้นหาข้อมูลเพิ่ม**

1. Time-box งาน discovery ไว้ 10 effort points หรือหนึ่ง discovery sprint สั้น ๆ ก่อน F1
2. ให้คุณค่ากับ source ที่ยืนยัน OHLC และ `bar_end` ได้แบบ independent มากกว่า source ที่เพิ่ม
   จำนวนแถวแต่ไม่มีหลักฐานว่าแต่ละ bar พร้อมจริงเมื่อไร
3. ถ้าพบ source ที่ดีกว่า, เพิ่มช่วงข้อมูล หรือเปลี่ยนกติกาคัดวัน ให้หยุดและเสนอ
   **dataset/protocol version ใหม่** — ห้ามผสมเข้า V2 หลังเริ่มทดลอง
4. ถ้าไม่พบภายใน time-box ให้เดินหน้าด้วย prototype ปัจจุบันและคง limitations §26 ไว้ครบ

**กติกาการโยกเวลา**

- ห้ามดึงเวลาจาก F0–F5, C4–C6 หรือ T1–T8 ไปเพิ่ม tuning
- ถ้า hypothesis ใหม่เพิ่มสองรอบติดกันแล้วไม่ผ่าน S3 ให้นำเวลาที่เหลือไป audit, robustness และ reporting
  ไม่ใช่สร้าง feature แบบไม่มี hypothesis
- MLP ต้องถูกทดลองเพื่อปิด ANN requirement แต่ไม่มีสิทธิ์ได้เวลาเพิ่มเพียงเพราะเป็น ANN
- ในทีมการเงินจริง งาน validation, documentation, benchmarking และการสื่อสารข้อจำกัดเป็นส่วนหนึ่ง
  ของ model risk management ไม่ใช่งานเก็บท้ายโครงการ
  ([Federal Reserve SR 11-7](https://www.federalreserve.gov/boarddocs/srletters/2011/sr1107a1.pdf))

---

## 16. Metrics and Acceptance Criteria

### 16.1 Primary metric

```text
MAE_level = mean |  predicted_close_t  −  official_close_t  |     [THB]
            โดย predicted_close_t = last_eligible_close_t + predicted_gap_t
```

- คำนวณ **แยกต่อ symbol เสมอ**
- คำนวณบน **price level** ไม่ใช่บน gap
- 🚫 ห้ามปัดเศษก่อนคำนวณ (§6.6)

### 16.2 Secondary metrics

| Metric | นิยาม | บทบาท |
|---|---|---|
| `RMSE` | RMSE บน level | secondary |
| `MASE` | `MAE_level / scale`, `scale = mean \|target_gap\|` บน **train เท่านั้น** และ **freeze** | secondary |
| `skill_vs_b1` | `1 − MAE_model / MAE_B1` **บน split เดียวกัน** | ⭐ ตัวตัดสิน |
| `mae_gap` | MAE บน `target_gap` (algebraically identical to `MAE_level` หลัง reconstruction) | diagnostic only |
| `gap_bias` | `mean(predicted_gap − target_gap)` | diagnostic |
| `win_rate_vs_b1` | สัดส่วนวันที่ `abs(error_model) < abs(error_B1)` | diagnostic |
| `corr_gap` | correlation ระหว่าง `predicted_gap` กับ `target_gap` | diagnostic |
| `dir_acc_gap` | directional accuracy ของเครื่องหมาย gap | diagnostic |
| `median_ae` | median absolute error บน level | รายงานคู่ MAE |
| `p90_ae` | p90 absolute error บน level | รายงานคู่ MAE |
| `MAPE`, `R²` | — | **diagnostic เท่านั้น** |

### 16.3 คำเตือนการตีความ — บังคับให้ปรากฏในทุกรายงาน

| # | คำเตือน |
|---|---|
| 1 | **`MASE < 1` เพียงอย่างเดียวไม่พอ** — denominator เป็น train scale ไม่ใช่ same-split baseline การชนะวัดด้วย `skill_vs_b1` บน split เดียวกันเท่านั้น |
| 2 | **MAE ดีขึ้นเล็กน้อยแต่ CI คร่อมศูนย์ = ไม่ชนะอย่างน่าเชื่อถือ** |
| 3 | **MAPE ต่ำได้เพราะราคาหุ้นมี scale ใหญ่** ห้ามใช้ตัดสิน |
| 4 | **R² สูงได้จาก trend/autocorrelation ของ level** ห้ามใช้ตัดสิน |
| 5 | correlation ระหว่าง `predicted_close` กับ `last_eligible_close` ใกล้ 1 เป็นเรื่องปกติ ต้องดู `corr_gap` และ `skill_vs_b1` แทน |
| 6 | **validation ใช้เลือกโมเดล · test ห้ามใช้เลือก** |

> เนื่องจาก `predicted_close = anchor + predicted_gap` และ
> `official_close = anchor + target_gap` ทำให้ `MAE_level` และ `mae_gap` เท่ากันทางพีชคณิต
> เมื่อ reconstruction ถูกต้อง ดังนั้น `mae_gap` **ห้ามนับเป็นหลักฐานอิสระ** เพิ่มจาก MAE level
> ให้ใช้ `gap_bias` และ `win_rate_vs_b1` เพื่อเพิ่มข้อมูลด้าน error direction และรายวันแทน

### 16.4 Acceptance criteria — pre-register ก่อนเปิด external validation

โมเดลจะถือว่า "ชนะ baseline" ได้ **ต่อ symbol** ก็ต่อเมื่อผ่าน **ครบทั้ง 4 gate**

**Gate 1 — Statistical**

```text
d_t   = |e_B1,t| − |e_model,t|          เรียงตาม trade_date
method= circular moving-block bootstrap
        n_resamples = 2000, block_length = 5, seed = 42
        percentile CI 95%
PASS ⟺ lower bound ของ CI ของ mean(d_t)  >  0
```

**Gate 2 — Practical**

```text
PASS ⟺ validation skill_vs_b1  ≥  0.02      (MAE ดีกว่า B1 อย่างน้อย 2%)
```

**Gate 3 — Stability** (บน train folds §9.5)

```text
PASS ⟺ median skill ข้าม (fold × seed)                  ≥ 0.02
  AND  fold-level median skill เป็นบวก อย่างน้อย 3 จาก 4 folds
  AND  std ของ per-seed median-fold skill               ≤ 0.02
```

**Gate 4 — Audit**

```text
PASS ⟺ ทุก hard check ใน §17 มีสถานะ PASS
       (ข้อ 20, 21 และ 23 เป็น diagnostic ไม่ใช่ hard gate)
```

**ลำดับตัดสิน:** Gate 1 → 2 → 3 · จากนั้น primary ที่ผ่านจะถูก final-refit และต้องผ่าน
Gate 4 ใน C6 ก่อนเปิด test · **ไม่มี gate ใดทดแทนกันได้**

Gate 4 เป็น release/audit gate หลัง final refit ไม่ใช่รอบคัดเลือก primary หรือช่องทางเปรียบเทียบ
candidate เพิ่มเติมบน validation

**กติกาเพิ่ม**

- ตัดสิน **ต่อ symbol** ห้ามดู aggregate อย่างเดียว
- ถ้ามีหลาย candidate ผ่าน และ validation skill ต่างกัน < `0.002` → เลือกตัวที่ **ง่ายกว่า**
- **ถ้าไม่มี candidate ใดผ่านครบทุก gate → เลือก `B1` (last-price baseline) เป็นผลลัพธ์**
- 🚫 ห้ามปรับ threshold ย้อนหลัง · ห้ามเลือกจาก test

### 16.5 หมายเหตุเรื่อง statistical power — บังคับรายงาน

- valid มี 62 วัน/หุ้น · block length 5 → ~12 blocks เท่านั้น
- ต้องรายงาน **ความกว้างของ bootstrap CI** ควบคู่ทุกครั้ง
- ถ้า CI half-width กว้างกว่า practical threshold (2% ของ MAE) ให้ระบุชัดว่า
  **"การทดลองนี้ไม่มีกำลังพอจะยืนยัน effect ขนาด 2%"**
- 🚫 ห้ามตีความ "CI คร่อมศูนย์" ว่า "พิสูจน์แล้วว่า ML ไม่มีประโยชน์" — สรุปได้เพียงว่า
  **ไม่พบหลักฐานเพียงพอ** บนข้อมูลชุดนี้

---

## 17. Leakage and Behavioral Audits

ทุก check ต้องเป็น **automated test** ที่รันซ้ำได้ ผลเขียนลง `leakage_audit.json`

> §17 ตอบคำถามว่า **feature เห็นอนาคตหรือไม่** · คำถามที่ต่างออกไปคือ **correlation ที่พบอธิบายได้ด้วยกลไกของตลาดโดยไม่มี phenomenon หรือไม่** ซึ่งอยู่ใน mechanical-null tests §12.8 และเขียนลง `mechanism_audit.json` แยกไฟล์ · ทั้งสองชุดต้องรันใน D3 และไม่ทดแทนกัน

### 17.1 Data / point-in-time checks

| # | Check | PASS เมื่อ |
|---|---|---|
| 1 | Primary key uniqueness | `(symbol, trade_date)` ไม่ซ้ำ |
| 2 | One row per symbol × prediction date | row count == symbol-day count ของ split |
| 3 | Target join one-to-one | `merge(validate="one_to_one")` ไม่ raise |
| 4 | Target source | มาจาก `master_prices_v1_1.parquet`, sha256 == `afe92b55...` |
| 5 | Max feature `bar_end` | `max(bar_end) <= 15:45` ทุกแถวที่ใช้ |
| 6 | Latest admitted `bar_end` | == `15:30` ตรงกับ `cutoff_replay_30m.json` |
| 7 | Post-cutoff bars ไม่มีผล | ลบแท่ง `15:30/16:00/16:30` ออก → feature เหมือนเดิมทุกค่า |
| 8 | Same-day target ไม่มีผล | ลบ `official_close_t` ออกจาก input → feature เหมือนเดิม |
| 9 | Future truncation | ตัดทุกแถวหลัง `t` ทิ้ง → feature ของ `t` เหมือนเดิม (prefix equivalence) |
| 10 | Current-target mutation | เปลี่ยน `official_close_t` → feature ของ `t` เหมือนเดิม |
| 11 | Cross-symbol isolation | เปลี่ยนข้อมูล KBANK → feature ของ ADVANC เหมือนเดิม (และกลับกัน) |
| 12 | Row-order invariance | สลับลำดับแถว input → output เหมือนเดิมทุกค่า |
| 13 | Determinism | รันสองครั้ง → artifact sha256 เท่ากัน |
| 14 | ไม่มีวันสังเคราะห์ | row count == 359 / 124 / 126 ตาม §9.2 · ไม่มี forward-fill |
| 15 | Split disjoint | train ∩ valid ∩ test = ∅ และ union == 609 |
| 16 | ไม่มี blind-test row | `max(trade_date) < 2026-09-26` |
| 17 | Valid/test target ไม่ถูกอ่าน | access ledger บันทึก `false` ตลอดจนถึง §18/§19 |
| 18 | Fit scope | min/max `trade_date` ที่ transformer เห็น อยู่ใน fold-train เท่านั้น |

### 17.2 Model behavioral checks

| # | Check | PASS เมื่อ |
|---|---|---|
| 19 | **Shuffled target** | โมเดลที่ shuffle target แล้ว **ไม่มี skill เป็นบวกที่น่าเชื่อถือ**: `skill_shuffled ≤ 0.01` **และ** `\|corr_gap_shuffled\| ≤ 0.10` |
| 20 | Constant-price synthetic (**diagnostic**) | prediction finite และ deterministic, reconstruction ถูกต้อง และไม่ explode; **ไม่บังคับ `predicted_gap ≈ 0`** |
| 21 | Price-shift behavior (**diagnostic**) | บันทึกผลเมื่อบวก `+c` THB; ไม่เป็น hard gate เพราะ absolute-price features ทำให้ translation equivariance ไม่ใช่ invariant ของ model |
| 22 | Reconstruction | `abs(predicted_close − (anchor + predicted_gap)) < 1e-9` ทุกแถว |
| 23 | B1-equivalence diagnostic | ถ้า `max(abs(predicted_gap)) < tolerance` ให้รายงานว่า behavior เทียบเท่า B1; **ไม่ใช่ audit failure** |
| 24 | Finite และหน่วยถูก | prediction finite และอยู่ใน `[0.5 × anchor, 2 × anchor]` |
| 25 | Serialization round-trip | reload แล้ว prediction ต่างกัน `< 1e-12` |
| 26 | Sample-key parity | `keys(model) == keys(B1)` (set equality) |

> ⚠️ **บทเรียนจาก V1 — นิยาม shuffled-target gate ให้ถูก**
> V1 implement gate นี้เป็น `shuffled_mae >= unshuffled_mae` แบบไม่มี tolerance ซึ่งทำให้
> โมเดลที่ **ไม่มีสัญญาณเลย** สอบตกแบบสุ่ม เพราะ MAE สองค่าห่างกันด้วย noise
> **V2 ต้องไม่ใช้เกณฑ์นั้น** ให้ใช้เงื่อนไขเชิงเนื้อหาสองข้อใน check 19 เท่านั้น
> เหตุผลต้องบันทึกไว้ใน `leakage_audit.json`

ข้อ 20, 21 และ 23 เป็น diagnostic ต้องบันทึกผลและคำเตือนใน audit report แต่ไม่ทำให้ audit
fail โดยลำพัง; hard audit gate ใช้ข้อ 1–19, 22 และ 24–32

### 17.3 Boundary และ artifact checks

| # | Check | PASS เมื่อ |
|---|---|---|
| 27 | ไม่มี test-feature artifact ก่อน §19 | ไม่มีไฟล์ `features_test*` ใน artifact tree |
| 28 | ไม่มี test path ใน pre-test manifest | grep manifest ทุกไฟล์ไม่พบ path ของ test |
| 29 | Checksum consistency | sha256 ของ feature registry / model / config / data ตรงกับที่บันทึกไว้ |
| 30 | Test access attestation | `test_untouched_attestation.json` ถูกสร้างและผ่าน |
| 31 | Sealed evaluation manifest | เขียน **ก่อน** อ่าน test (เทียบ timestamp) |
| 32 | Prediction hashed before join | sha256 ของ prediction artifact ถูกบันทึกก่อน join actual |

**ข้อจำกัดที่ต้องบันทึก** — attestation เหล่านี้เป็นหลักฐานระดับ manifest/checksum
**ไม่ใช่ OS-level file-access audit** ต้องเขียนข้อจำกัดนี้ไว้ในไฟล์ attestation เอง

---

## 18. External Validation and Freeze Gate

### 18.1 บทบาทของสามชุดข้อมูล — ห้ามสับสน

| ชุด | ใช้ทำอะไร | เข้าถึงได้กี่ครั้ง |
|---|---|---|
| **Train rolling-CV** (4 folds) | feature/model iteration, bundle screen, tuning | ไม่จำกัด |
| **External validation** (62 วัน/หุ้น) | confirmation ของ primary ตาม pre-registered rule | **1 batch** |
| **Final test** (63 วัน/หุ้น) | รายงาน final generalization | **1 ครั้ง** |

### 18.2 ต้อง freeze ก่อนเปิด external validation

เขียน `freeze_manifest.json` พร้อม sha256 ของทุกรายการ **ก่อน** อ่าน valid:

1. Feature bundle ที่เลือก
2. **Primary model family ที่เลือก (1 ต่อ symbol)**
3. Hyperparameters ของ primary finalist (1 configuration ต่อ symbol)
4. Seeds (`42, 43, 44`)
5. Preprocessing specification
6. Baseline formulas (B1–B4) และค่าที่ freeze
7. Metric implementation (ไฟล์ + checksum)
8. Bootstrap method (circular moving-block, n=2000, block=5, seed=42)
9. Acceptance thresholds (§16.4)
10. Slice definitions (§20) — thresholds คำนวณจาก **train เท่านั้น**

อาจบันทึก challenger ได้ไม่เกิน 1 configuration ต่อ symbol เพื่อ diagnostic เท่านั้น
แต่ challenger ห้ามใช้เลือกผล validation, acceptance หรือ final refit

### 18.3 ขั้นตอนการเปิด validation

```text
1. เขียน freeze_manifest.json                    ← timestamp F
2. ตรวจว่า test artifacts ยังไม่มี (§17.3)
3. อ่าน valid หนึ่งครั้ง ประเมิน primary (และ challenger ถ้ามี) ← timestamp V  (ต้อง V > F)
4. เขียน validation_access_ledger.json
   { "batch": 1, "frozen_at": F, "accessed_at": V, "primary": "...", "challenger": "..." }
5. ใช้ acceptance criteria §16.4 ตัดสิน
6. เลือก ML หรือ B1 fallback
7. ถ้า primary ผ่าน ให้ทำ final refit ตาม §18.5; ถ้าไม่ผ่านให้ใช้ B1
8. รัน leakage/behavioral audit §17 หลัง refit หรือ fallback ถูก freeze
```

🚫 **ห้ามกลับไป search ใหม่หลังเห็น valid** ถ้าจำเป็นจริง ต้องประกาศเป็น **protocol deviation**
บันทึกจำนวนครั้งที่อ่าน valid และ **valid ไม่ถือเป็น unbiased confirmation อีกต่อไป**

### 18.4 ถ้า external validation ไม่ผ่าน

มีสองทางเลือกที่ต้อง **freeze ไว้ล่วงหน้าว่าจะเลือกทางไหน**:

| ทางเลือก | เมื่อไร | ผล |
|---|---|---|
| **V-A** เลือก `B1` แล้วเปิด test เพื่อรายงาน | เมื่อต้องการตัวเลข generalization ของ B1 | test ถูกใช้ไปแล้ว |
| **V-B** ไม่เปิด test เก็บไว้ให้ research version ใหม่ | เมื่อจะทำ V3 ต่อทันที | test ยัง untouched |

**การตัดสินใจที่ freeze สำหรับ V2: เลือก V-A**
เหตุผล: deliverable ของรายวิชาต้องมีตัวเลข test และ B1 เป็นผลลัพธ์ที่ถูกต้องเท่ากับ ML
🚫 **ห้ามใช้ test เป็นรอบ validation เพิ่ม ไม่ว่ากรณีใด**

### 18.5 Final refit policy — ต้องทำก่อนเปิด test

เมื่อ primary ผ่าน acceptance และถูกเลือกเป็น ML ให้ทำตามลำดับต่อไปนี้:

```text
Train-CV → freeze primary architecture, hyperparameters, features และ preprocessing
       → External validation (หนึ่ง batch)
       → FINAL REFIT บน Train + Validation
       → hash final artifact และบันทึก fit scope
       → behavioral/leakage audit
       → เปิด test ได้เมื่อ audit ผ่าน
```

- Final refit **อนุญาต** ให้ใช้ train และ validation รวมกัน เพราะ validation ทำหน้าที่เลือก/ยืนยัน
  เสร็จแล้ว และ test ยังไม่ถูกเปิด
- ห้ามเปลี่ยน feature bundle, architecture, hyperparameters, threshold, preprocessing หรือ seed
  policy ระหว่าง refit
- ต้องสร้าง `final_refit_model.joblib`, `final_refit_artifact.json` และ checksum ก่อน T1
- `final_refit_artifact.json` ต้องบันทึก train/valid date range, row counts, frozen configuration,
  input checksums และ `test_values_accessed: false`
- ถ้า primary ไม่ผ่านและเลือก B1 fallback ให้บันทึกชัดเจนว่าไม่มี ML final refit; B1 ใช้ตาม
  baseline policy ที่ freeze ไว้

---

## 19. One-Shot Final Test

### 19.1 ต้อง freeze เพิ่มก่อนเปิด test

นอกจาก §18.2 ต้องเพิ่ม:

11. Selected model **หรือ** baseline fallback (ระบุชัดเจนต่อ symbol)
12. `final_refit_artifact.json` และ checksum ของ final refit model ถ้าใช้ ML
13. Checksums: data / split / model / feature registry / config
14. Test command (คำสั่งเต็มพร้อม argument)
15. Output schema ของ prediction artifact
16. Test access log
17. Reporting template

### 19.2 ลำดับที่ห้ามสลับ

```text
T1  เขียน sealed_evaluation_manifest.json          ← timestamp S
      (ผูก checksum ทั้งหมด, ยังไม่แตะ test)
T2  สร้าง test features ด้วย causal replay
      อ่าน 30m test window + history ก่อนหน้า
      🚫 ไม่อ่าน official_close ของ test เลยในขั้นนี้
T3  เขียน prediction-only artifact (ไม่มีคอลัมน์ actual)
T4  hash prediction artifact → บันทึก sha256      ← timestamp H  (H > S)
T5  เปิดและ join test actual จาก daily master     ← timestamp A  (A > H)
T6  คำนวณ metrics + bootstrap CI + slices
T7  เขียน final_metrics.json, model_card.md, FINAL_REPORT_30M.md
T8  🚫 ห้าม retune
```

ต้อง assert `S < H < A` จาก timestamp จริงในไฟล์ — ถ้าลำดับผิด = protocol violation

### 19.3 หลังเปิด test แล้ว

| 🚫 ห้าม | ✅ ต้องทำ |
|---|---|
| retune hyperparameter | รายงานผลตามจริง แม้แพ้ |
| เปลี่ยน feature | รายงาน CI และ sample count ทุกตัวเลข |
| เปลี่ยน threshold | รายงาน limitations §26 ครบ |
| เลือกโมเดลใหม่ | บันทึกว่า test ถูกใช้แล้ว |
| สร้าง slice ใหม่เพื่อหาผลที่ดูดี | ใช้เฉพาะ slice ที่ freeze ใน §18.2 |

**ถ้าจะพัฒนาต่อหลังเปิด test** ต้องประกาศว่า test เดิม **ถูกใช้แล้ว** และสร้าง evaluation
version ใหม่ที่ **ห้ามเรียกว่า untouched holdout**

---

## 20. Robustness and Slice Analysis

### 20.1 Slices — freeze ก่อนเปิด test, thresholds จาก train เท่านั้น

| Slice | นิยาม |
|---|---|
| `by_symbol` | KBANK · ADVANC |
| `by_period` | รายเดือนภายใน test window |
| `by_volatility` | tercile ของ `pre_cutoff_realized_vol` — **percentile 33.3 / 66.7 จาก train** |
| `by_n_bars` | `n_eligible_bars` ∈ {9, 10, 11} |
| `by_missing_label` | `has_bar_1330` ∈ {0, 1} |
| `by_prev_gap` | `prev_gap_days` ∈ {1, 2–3, ≥4} |
| `by_gap_sign` | `target_gap > 0` vs `≤ 0` |
| `by_large_gap` | `\|target_gap\|` เกิน p90 ของ train |
| `by_last_bar_move` | `\|last_bar_move_ticks\|` ∈ {`0`, `1`, `> 1`} — ขอบเขตเป็นจำนวน tick จึง **ไม่ต้องประมาณจาก train** · ทดสอบ P1 นอก train โดยตรง · ต้องมี `BUNDLE_F4` |
| `by_quiet_day` | `n_flat_bars_pre_cutoff` ≥ median **จาก train** vs `<` median — ทดสอบ P3 · ต้องมี `BUNDLE_F4` |
| `by_index_event` | วัน index review effective / month-end (H07) — **เฉพาะเมื่อมีปฏิทิน** และเป็น descriptive เท่านั้น (n < 10) |

### 20.2 กติกาการรายงาน slice

- ✅ ทุก slice ต้องรายงาน **sample count คู่กับ metric เสมอ**
- 🚫 **ห้ามตีความ slice ที่มี sample < 10** ให้รายงานตัวเลขแต่เขียนกำกับว่า "ตัวอย่างน้อยเกินไป"
- 🚫 **ห้ามสร้าง slice ใหม่หลังเห็น test** เพื่อค้นหาผลที่ดูดี
- ⚠️ ด้วย test 63 วัน/หุ้น slice ส่วนใหญ่จะมี sample ระดับ 10–30 → ทุก slice เป็น
  **descriptive เท่านั้น ไม่ใช่หลักฐานเชิงสถิติ**

### 20.3 Robustness ที่อยู่ใน scope

| รายการ | วิธี |
|---|---|
| Fold stability | skill ต่อ fold × seed (§16.4 Gate 3) |
| Seed stability | std ของ per-seed median-fold skill |
| Feature ablation | ถอดทีละ bundle — **explanatory เท่านั้น** 🚫 ห้ามใช้เปลี่ยนโมเดลย้อนหลัง |
| Moving-block bootstrap | circular, n=2000, block=5, seed=42 |
| Performance slices | §20.1 |
| Missing-bar sensitivity | เทียบ `has_bar_1330 = 0` vs `= 1` |
| Separate-symbol reporting | ทุกตัวเลขแยกหุ้น |

🚫 **ไม่ทำ production stress testing เต็มรูปแบบ** (latency, load, failover) — นอก scope

---

## 21. Artifacts and Reproducibility

### 21.1 Namespace

```text
data/processed/task3_30m/<phase-slug>/<RUN_ID>/
```

- แยกจาก `data/processed/task3/` ของ V1 **โดยเด็ดขาด**
- `RUN_ID` = UTC timestamp `YYYYMMDDTHHMMSSffffffZ` (รูปแบบเดียวกับ data pipeline)
- 🚫 **ห้ามเขียนทับ artifact เดิม** — RUN_ID ใหม่เสมอ · จอง directory แบบ exclusive ก่อนเขียน
- ⚠️ `data/processed/*` ถูก `.gitignore` → artifact เป็น **local เท่านั้น**
  สิ่งที่ commit คือ code, tests และสรุปใน `PHASE_LOG_30M.md`

### 21.2 Artifact ที่ต้องมี

| Phase | Artifact |
|---|---|
| F0 | `prerequisite_check.json`, `dataset_checksums.json` |
| F1 | `contract_confirmation.json`, `target_spec.json` |
| F2 | `microstructure_notes.json` |
| F3 | `dataset_acceptance.json`, `known_limitations.json` |
| F4 | `pit_contract.json`, `cutoff_replay_v2.json` |
| F5 | `split_manifest.json`, `fold_definitions.json`, `test_seal_attestation.json` |
| F6 | `eda_report.json` + PNG 14 ภาพ |
| F7 | `label_validation.json` |
| F8 | `baseline_metrics.json`, `metric_freeze.json` |
| D | `research_hypotheses.jsonl`, `signal_screen_train.json`, `signal_screen_ledger.json`, `feature_registry.json`, `tick_table.json`, `features_train.parquet`, `mechanism_audit.json`, `cross_bundle_parity.json`, `experiments.jsonl`, `oof_predictions.parquet`, `model_checksums.json` |
| C | `freeze_manifest.json`, `features_valid.parquet`, `validation_predictions.parquet`, `validation_access_ledger.json`, `selected_model.json`, `final_refit_model.joblib`, `final_refit_artifact.json`, `leakage_audit.json`, `test_untouched_attestation.json`, `slice_spec.json` |
| T | `sealed_evaluation_manifest.json`, `predictions_test.parquet`, `final_metrics.json`, `model_card.md`, `FINAL_REPORT_30M.md` |

### 21.3 Header ที่ทุก artifact ต้องมี

```json
{
  "experiment_version": "task3-30m-v2",
  "run_id": "20260830T120000000000Z",
  "phase": "<phase-slug>",
  "dataset_version": "master-prices-30m-v1-1",
  "dataset_checksums": { "...": "..." },
  "label_dataset_version": "master-prices-v1-1",
  "label_dataset_sha256": "afe92b55...",
  "code_version": "<git rev>",
  "config_sha256": "...",
  "split_boundaries": { "train": "...", "valid": "...", "test": "..." },
  "feature_registry_version": "...",
  "model_params": { },
  "seed": 42,
  "created_at": "<ISO-8601 UTC>",
  "input_checksums": { },
  "output_checksums": { },
  "validation_values_accessed": false,
  "test_values_accessed": false
}
```

### 21.4 Reproducibility

- Python **3.11** (ตาม `.python-version` และ `AGENTS.md`)
- Dependencies เดิมทั้งหมด: `numpy`, `pandas`, `pyarrow`, `scikit-learn`, `PyYAML`,
  `python-dotenv`, `matplotlib`, `joblib` — **ไม่เพิ่ม dependency ใหม่**
  ถ้าจำเป็นต้องเพิ่มในอนาคต → บันทึกเป็น **future approval item** ตาม `AGENTS.md`
- Seed ทุกที่: `TASK3_SEED` แล้วค่อย `42`
- รันซ้ำด้วย input เดิม + seed เดิม → output checksum ต้องเท่าเดิม

---

## 22. Implementation Map

### 22.1 Module map — สถานะจริง ณ `2026-08-30`

```text
src/task3/versions2/
├── MODEL_DEVELOPMENT_GUIDE_30M.md   # เอกสารนี้ — source of truth
├── PHASE_LOG_30M.md                # ✅ บันทึกผลราย phase (artifact ถูก gitignore)
├── v2_00_config.py     ✅ config + paths + RUN_ID
├── v2_01_contract.py   ✅ F0-F1  prerequisite check, checksum pin, contract + target spec
├── v2_02_split.py      ✅ F2-F5  microstructure, acceptance, PIT replay, split manifest, folds
├── v2_03_eda.py        ✅ F6-F7  train-only EDA + 14 plots + label validation
├── v2_04_baselines.py  ✅ F8     B1-B4 + metric freeze
├── v2_foundation.py    ✅ runner F0→F8 + foundation freeze manifest
├── v2_utils.py         ✅ checksum, atomic write, run manifest (ไม่ import config)
├── research_hypotheses.jsonl       ✅ D0  H00-H07 · authored, append-only
├── signal_screen_ledger.jsonl      ✅ D1  28 signals / 56 tests (§12.9)
├── v2_05_features.py   ✅ D0-D4  mechanism card → registry → bundle → causal + null tests
├── v2_06_preprocess.py ✅ D      pipeline mapping + fit-scope proof (check 18)
├── v2_07_train.py      ✅ D5-D7  bundle screen, bundle decision, experiment log
├── v2_08_select.py     ✅ D8-D9  family screen, diagnostics, tuning, primary freeze
├── v2_09_validate.py   ✅ C1-C4  materialize valid, validation batch, acceptance decision
├── v2_10_refit.py      ✅ C5     train+valid final refit + artifact hash
├── v2_11_audit.py      ✅ C6     leakage + behavioral audit
└── v2_12_evaluate.py   ✅ T      sealed one-shot test + final report
```

`v2_00_config.py` เป็น **ที่เดียว** ที่อ่าน `configs/default.yaml`, `configs/symbols.yaml`
และ `.env` — module อื่นรับค่าผ่าน config object

> หมายเหตุ — โครงจริงยุบ F7 ไว้ใน `v2_03_eda.py` และ F8 อยู่ใน `v2_04_baselines.py`
> ซึ่งต่างจากแผนเดิมที่แยกเป็น `v2_04_target.py` + `v2_05_baselines.py` · เลขลำดับโมดูลที่เหลือ
> จึงเลื่อนตามที่แสดงข้างบน

### 22.2 อะไร reuse จาก V1 ได้ อะไรต้องเขียนใหม่

| V1 module | สถานะสำหรับ V2 |
|---|---|
| [`utils.py`](../versions1/utils.py) | ✅ **reuse ได้** — checksum, atomic write, run manifest เป็น cross-cutting |
| [`p06_preprocess.py`](../versions1/p06_preprocess.py) | 🟡 **reuse pattern** — โครง `Pipeline` + `ColumnTransformer` + fit-scope proof ใช้ต่อได้ แต่ column list ต่างกันหมด |
| [`p08_tune.py`](../versions1/p08_tune.py) | 🟡 **reuse bootstrap** — circular moving-block bootstrap ใช้ต่อได้ตรง ๆ |
| [`p07_train.py`](../versions1/p07_train.py) | 🟡 **reuse schema** ของ experiment log และ OOF artifact |
| [`p02_data.py`](../versions1/p02_data.py) | ❌ **เขียนใหม่** — อ่าน daily split parquet, ไม่รู้จัก bar/`bar_end` |
| [`p03_targets.py`](../versions1/p03_targets.py) | ❌ **เขียนใหม่** — ไม่มีแนวคิด anchor / `last_eligible_close` |
| [`p04_baselines.py`](../versions1/p04_baselines.py) | ❌ **เขียนใหม่** — baseline ของ V1 คือ `close_prev` ไม่ใช่ `last_eligible_close` |
| [`p05_features.py`](../versions1/p05_features.py) | ❌ **เขียนใหม่** — สมมติ 1 row = 1 symbol-day จาก daily parquet ทั้งหมด |
| [`p00_config.py`](../versions1/p00_config.py) | ❌ **เขียนใหม่** — `DEFAULT_SPLIT_DIR` ชี้ V1 และไม่มี concept ของ 30m |
| [`p09_audit.py`](../versions1/p09_audit.py) | ❌ **เขียนใหม่ shuffled gate** — เกณฑ์เดิมเข้มเกินไป (§17.2) |

> 🚫 **ห้ามสมมติว่า code ของ V1 compatible** — V1 ทำงานบนหน่วย "1 daily row"
> V2 ทำงานบนหน่วย "aggregation ของ 9–11 intraday bars" ซึ่งต่างกันในระดับโครงสร้าง

### 22.3 Pseudocode — causal feature snapshot

```python
def build_snapshots(bars, prediction_dates, cutoff=time(15, 45)):
    """bars: 30m rows ของ symbol เดียว เรียงตาม bar_end
    คืนค่า 1 แถวต่อ prediction_date. ไม่แตะ target เลย"""
    out = []
    for t in prediction_dates:
        # กติกา availability §7.1 — ตัดสินราย bar ด้วย bar_end
        avail = bars[
            bars.is_complete
            & (bars.trade_date <= t)
            & ((bars.trade_date < t) | (bars.bar_end.dt.time <= cutoff))
        ]
        same_day = avail[avail.trade_date == t]
        if same_day.empty:
            continue                       # เป็น gap ไม่ใช่ค่าที่ต้องเติม
        anchor_bar = same_day.loc[same_day.bar_end.idxmax()]
        assert anchor_bar.bar_end.time() == time(15, 30)   # §6.3

        row = {"symbol": ..., "trade_date": t,
               "last_eligible_close": anchor_bar.close,
               "n_eligible_bars": len(same_day)}
        row |= intraday_path_features(same_day)      # F1
        row |= range_and_vol_features(same_day)      # F2
        row |= context_features(avail, t)            # F3 — ใช้ประวัติ < t เท่านั้น
        out.append(row)
    return DataFrame(out)          # PK = (symbol, trade_date)
```

### 22.4 Pseudocode — anchored expanding folds

```python
def anchored_folds(sample_dates, anchor=62, k=4):
    """sample_dates = 165 union dates หลัง warm-up. คืน (fit_dates, val_dates)"""
    rest = len(sample_dates) - anchor
    base, extra = divmod(rest, k)
    a = anchor
    for i in range(k):
        b = a + base + (1 if i < extra else 0)
        yield sample_dates[:a], sample_dates[a:b]      # expanding: เริ่มที่ 0 เสมอ
        a = b
```

Fold boundaries ใช้ร่วมกันทั้งสอง symbol · แต่ละ symbol ใช้เฉพาะแถวที่มีอยู่จริง (§8.4)

### 22.5 Pseudocode — baseline comparison บน sample keys เดียวกัน

```python
def compare(pred_model, pred_b1, actual, keys):
    assert set(pred_model.index) == set(pred_b1.index) == set(keys)   # §11.3
    e_m, e_b = (pred_model - actual).abs(), (pred_b1 - actual).abs()
    mae_m, mae_b = e_m.mean(), e_b.mean()
    skill = 1 - mae_m / mae_b
    d = (e_b - e_m).sort_index()                # เรียงตาม trade_date
    lo, hi = circular_moving_block_bootstrap(
        d, n_resamples=2000, block_length=5, seed=42, ci=0.95)
    return dict(mae_model=mae_m, mae_b1=mae_b, skill=skill,
                ci_low=lo, ci_high=hi, ci_halfwidth=(hi - lo) / 2, n=len(d))
```

### 22.6 Pseudocode — sealed one-shot test

```python
def run_sealed_test(cfg):
    seal = write_sealed_manifest(cfg)                    # T1 — timestamp S
    assert not any_test_artifact_exists()                # §17.3 check 27
    feats = build_snapshots(load_bars(cfg.test_window),  # T2 — ไม่อ่าน target
                            cfg.test_dates)
    preds = cfg.selected_model.predict(feats)            # gap → level
    preds = feats.last_eligible_close + preds
    path = write_predictions_only(preds)                 # T3 — ไม่มีคอลัมน์ actual
    phash = sha256(path)                                 # T4 — timestamp H
    actual = read_official_close(cfg.test_dates)         # T5 — timestamp A
    assert seal.ts < phash.ts < actual.ts                # §19.2
    return compute_metrics_and_slices(preds, actual)     # T6
```

### 22.7 Pseudocode — mechanical-null tests (§12.8)

```python
def run_null_tests(feat, gap, anchor, spread_lag1, tick_size):
    """train-only. คืน dict ต่อ null พร้อมหลักฐานตัวเลข ไม่ใช่แค่ PASS/FAIL"""
    out = {}
    move_ticks = feat["last_bar_move_ticks"]
    r_all = corr(move_ticks, gap)

    # N1 bid-ask bounce — effect ต้องรอดเมื่อการเคลื่อนไหวใหญ่กว่า 1 tick
    big = move_ticks.abs() > 1.0
    r_big = corr(move_ticks[big], gap[big])
    r_ctrl = partial_corr(move_ticks, gap, control=spread_lag1)
    out["N1"] = dict(r_all=r_all, r_big=r_big, n_big=int(big.sum()),
                     r_controlled=r_ctrl,
                     rejected=sign(r_big) == sign(r_all) and abs(r_ctrl) >= 0.5 * abs(r_all))

    # N2 tick rounding — ทำซ้ำในหน่วย tick
    r_ticks = corr(move_ticks, gap / tick_size)
    out["N2"] = dict(r_thb=r_all, r_ticks=r_ticks,
                     rejected=sign(r_ticks) == sign(r_all))

    # N3 stale bar — แยกวันที่แท่งสุดท้ายไม่ขยับจริง
    stale = feat["last_bar_high"] == feat["last_bar_low"]
    out["N3"] = dict(n_stale=int(stale.sum()),
                     r_active=corr(move_ticks[~stale], gap[~stale]),
                     rejected=sign(corr(move_ticks[~stale], gap[~stale])) == sign(r_all))

    # N4 few-day dominance — ตัด 5 วันที่ |gap| สูงสุด
    keep = gap.abs().rank(ascending=False) > 5
    r_trim = corr(move_ticks[keep], gap[keep])
    out["N4"] = dict(r_trimmed=r_trim, n_days_driving_effect=int((~keep).sum()),
                     rejected=sign(r_trim) == sign(r_all))

    # N5 screen selection — เครื่องหมายต้องคงที่ >= 3/4 folds
    signs = [sign(corr(move_ticks[f], gap[f])) for f in FOLDS]
    out["N5"] = dict(fold_signs=signs,
                     rejected=max(signs.count(1), signs.count(-1)) >= 3)
    return out
```

`rejected=True` หมายถึง **ปฏิเสธ null ได้** = feature ยังอยู่ใน predictive bundle ต่อได้
`rejected=False` หมายถึงอธิบายด้วยกลไกล้วนได้ → **demote เป็น diagnostic** (§12.8)
ผลทุกตัวเขียนลง `mechanism_audit.json` และต้องปรากฏใน final report ไม่ว่าจะผ่านหรือไม่

---

## 23. Phase-by-Phase Exit Checklists

รูปแบบของทุก phase: **Objective · Inputs · Actions · Outputs · Required checks ·
Exit criteria · Failure/rollback · Valid/Test access**

### Foundation — ทำและ freeze ก่อน model iteration

**F0 — Prerequisites and Version Boundary**
*(เพิ่มจากรายการเดิม 8 ข้อ เพราะพบ inconsistency ใน repository §5.4)*

| | |
|---|---|
| Objective | ปิด prerequisite P1–P6 และยืนยัน checksum ก่อนแตะข้อมูล |
| Inputs | `configs/default.yaml`, dataset manifests, acceptance bundle |
| Actions | ตรวจ checksum 5 ค่า (§2.6) · ยืนยัน cutoff `15:45` จาก config · บันทึก P1–P6 |
| Outputs | `prerequisite_check.json`, `dataset_checksums.json` |
| Required checks | checksum ตรงทั้ง 5 · `prediction.scheduled_time == "15:45:00"` |
| Exit criteria | ทุก checksum ตรง **และ** P1–P5 ได้รับ approval หรือถูกบันทึกเป็น accepted deviation |
| Failure/rollback | checksum ไม่ตรง → **หยุดทันที** dataset เปลี่ยน = acceptance evidence ใช้ไม่ได้ |
| Valid/Test access | ❌ ไม่มี |

**F1 — Problem, Forecasting Contract and Target**

| | |
|---|---|
| Objective | ตรึง forecasting contract และนิยาม target/anchor |
| Inputs | F0 outputs, `configs/default.yaml`, §6 |
| Actions | เขียน contract · นิยาม `official_close_t`, `last_eligible_close_t`, `target_gap_t` |
| Outputs | `contract_confirmation.json`, `target_spec.json` |
| Required checks | cutoff ≠ deadline · target มาจาก daily master · anchor นิยามจาก `max(bar_end)` |
| Exit criteria | contract ผ่าน review และ freeze |
| Failure/rollback | ถ้า contract ขัดกับ config → หยุด ขอ approval |
| Valid/Test access | ❌ |

**F2 — Market Microstructure**

| | |
|---|---|
| Objective | บันทึกโครงสร้างเวลา SET ที่เกี่ยวกับโจทย์ |
| Inputs | [`data/raw/itick/README.md`](../../../data/raw/itick/README.md), SET trading hours |
| Actions | บันทึก session mapping, pre-close auction, random close 16:35–16:40 |
| Outputs | `microstructure_notes.json` |
| Required checks | session mapping ตรง `calendar_and_grid_gate.json` |
| Exit criteria | อธิบายได้ว่าทำไมแท่ง `16:30` เป็น target-forming ไม่ใช่ feature |
| Failure/rollback | ถ้า session mapping ไม่ตรง → หยุด ตรวจ dataset |
| Valid/Test access | ❌ |

**F3 — Dataset Acceptance and Known Limitations**

| | |
|---|---|
| Objective | รับ dataset พร้อมข้อจำกัด และบันทึก R1–R7 |
| Inputs | manifest, `quality_vs_v1_1.json`, acceptance bundle |
| Actions | ยืนยันตัวเลข §2.2 · บันทึก sample-selection risk (§5.2) |
| Outputs | `dataset_acceptance.json`, `known_limitations.json` |
| Required checks | reconciliation §2.2 ผ่านทุกบรรทัด · นับวันที่ถูกตัด = 29 |
| Exit criteria | R1–R7 ถูกบันทึกครบ พร้อมผลผูกพัน |
| Failure/rollback | ตัวเลขไม่ reconcile → หยุด |
| Valid/Test access | ❌ (นับ row/date เท่านั้น) |

**F4 — Point-in-Time Contract**

| | |
|---|---|
| Objective | ตรึง availability rule และ replay ยืนยัน |
| Inputs | §7, `cutoff_replay_30m.json` |
| Actions | implement rule §7.1 · replay 313 วัน · เทียบผลกับ acceptance evidence |
| Outputs | `pit_contract.json`, `cutoff_replay_v2.json` |
| Required checks | eligible = 6,178 · excluded = 1,827 · `latest_admitted_bar_end == 15:30` |
| Exit criteria | ตัวเลขตรง acceptance evidence ทุกตัว |
| Failure/rollback | ไม่ตรง → **หยุด** สงสัย implementation ผิดหรือ dataset เปลี่ยน |
| Valid/Test access | ❌ (นับแถวได้ ไม่อ่านค่า) |

**F5 — Split and Test-Seal Design**

| | |
|---|---|
| Objective | สร้าง split, folds, warm-up และ seal test |
| Inputs | trade-date index (calendar columns เท่านั้น) |
| Actions | คำนวณ split §9.2 · warm-up §9.4 · folds §9.5 · ตั้ง `SealedSplitError` |
| Outputs | `split_manifest.json`, `fold_definitions.json`, `test_seal_attestation.json` |
| Required checks | ยอดรวม 609 / 8,005 / 6,178 ✓ · folds รวม 165 dates / 319 sd ✓ · 17 วันหุ้นเดียวถูกบันทึก · `max(trade_date) < 2026-09-26` |
| Exit criteria | split disjoint และ exhaustive · test seal ทำงาน (มี test ยืนยันว่า raise) |
| Failure/rollback | ยอดไม่ตรง → หยุด ตรวจ index |
| Valid/Test access | ⚠️ metadata เท่านั้น (checksum/schema/count/boundary) |

**F6 — Train-Only EDA**

| | |
|---|---|
| Objective | ตอบ E1–E14 และตั้ง bounded feature hypotheses |
| Inputs | train split เท่านั้น (`trade_date < 2026-02-11`) |
| Actions | รัน EDA §10.2 · สรุปข้อ §10.3 |
| Outputs | `eda_report.json` + PNG |
| Required checks | ไม่มีการอ่าน valid/test values · ทุกกราฟมาจาก train |
| Exit criteria | E1–E14 ตอบครบ และมี hypothesis รองรับ bundle F1–F3 |
| Failure/rollback | ถ้าพบว่า EDA แตะ valid/test → ทิ้ง artifact ทั้ง run สร้าง RUN_ID ใหม่ |
| Valid/Test access | ⚠️ valid: เฉพาะ count/date-range ที่ pre-register · test: ❌ |

**F7 — Label Construction and Validation**

| | |
|---|---|
| Objective | สร้าง `target_gap` และตรวจความถูกต้องของ label |
| Inputs | 30m anchor + daily master close |
| Actions | join one-to-one · คำนวณ gap · ตรวจ reconstruction |
| Outputs | `label_validation.json` |
| Required checks | join 1:1 ไม่ raise · 0 คีย์ขาด target · `anchor + gap == official_close` ทุกแถว |
| Exit criteria | label ผ่านทุก check และ freeze |
| Failure/rollback | join ไม่ 1:1 → หยุด ตรวจ dataset |
| Valid/Test access | ⚠️ train เท่านั้นสำหรับสถิติ · valid/test นับแถวได้เท่านั้น |

**F8 — Baseline Implementation and Metric Freeze**

| | |
|---|---|
| Objective | สร้าง B1–B4 และ freeze metric |
| Inputs | F7 outputs, folds |
| Actions | คำนวณ B1–B4 บน train + folds · freeze MASE scale · freeze metric implementation |
| Outputs | `baseline_metrics.json`, `metric_freeze.json` |
| Required checks | sample-key parity §11.3 · B3 shift ก่อน rolling · B4 skill > −0.10 |
| Exit criteria | MASE scale และ metric implementation ถูก freeze พร้อม checksum |
| Failure/rollback | B4 แย่ผิดปกติ → หยุด ตรวจ pipeline ก่อนเดินต่อ |
| Valid/Test access | ❌ (baseline บน valid คำนวณใน C-phase) |

> **Foundation ไม่ใช่สิ่งที่แก้เพื่อไล่ตามคะแนน** — ถ้า target, cutoff, dataset, label หรือ
> split เปลี่ยน ต้องสร้าง **experiment version ใหม่** และขอ approval ใหม่

### Development — D-phases

**D0 — Research Hypothesis Registry**

| | |
|---|---|
| Objective | ตรึง phenomenon, mechanism card, expected direction และ falsification criteria ก่อน D1 |
| Inputs | `research_hypotheses.jsonl`, train-only EDA (§10), phenomenon registry §12.5 |
| Actions | เขียน H04–H07 ตาม §12.5 ลง registry · ตรวจ schema, unique IDs, feature mapping และสถานะ `UNTESTED` · ตรวจว่าทุก hypothesis มี mechanism card ครบสี่ช่อง (§12.1) |
| Outputs | `research_hypotheses.jsonl` ที่ถูก hash และอ้างใน experiment manifest |
| Required checks | ทุก predictive feature อยู่ใน hypothesis อย่างน้อยหนึ่งรายการ · ทุก hypothesis มี `expected_sign` และ `null_tests` · H06 เข้า registry ได้เฉพาะเมื่อ `master-index-30m-v1` ถูก pin และ F0–F8 rerun แล้ว มิฉะนั้นคง `conditional` · H07 เป็น `diagnostic_only` |
| Exit criteria | registry ผ่าน validation และ freeze ก่อนสร้าง D1 features |
| Failure/rollback | schema หรือ feature mapping ไม่ผ่าน → หยุด ไม่สร้าง experiment |
| Valid/Test access | ❌ |

**D1 — Mechanism Card, Registry Entry และ Screen Artifact** *(วนซ้ำต่อ bundle)*

| | |
|---|---|
| Objective | ประกาศกลไกและสูตรของทุก feature **ก่อน** เขียนโค้ดสร้าง feature |
| Inputs | phenomenon registry §12.5, train-only EDA, §12.3 evidence |
| Actions | เขียน mechanism card (AGENT · PRESSURE · PERSISTENCE · OBSERVABLE) · เขียน entry ลง `feature_registry.json` ครบทุก field §12.10 · reproduce การ screen ของ §12.3 ให้เป็น artifact |
| Outputs | `feature_registry.json`, `signal_screen_train.json`, `signal_screen_ledger.json` |
| Required checks | ทุก card ตอบ AGENT ได้โดยไม่อ้าง "เพราะข้อมูลบอกอย่างนั้น" · `registry_sha256` ถูกบันทึก · ledger ยังไม่ถึงเพดาน 40 (§12.9) |
| Exit criteria | registry ถูก hash **ก่อน** เริ่ม D2 |
| Failure/rollback | card ไม่ผ่าน → feature นั้นตกไป ไม่ต้องสร้าง · ไม่ใช่การหยุดทั้ง phase |
| Valid/Test access | ❌ |

**D2 — Bundle Build**

| | |
|---|---|
| Objective | สร้าง feature ตาม registry ให้ตรงสูตรทุกตัว |
| Inputs | `feature_registry.json` ที่ hash แล้ว, train + warm-up bars, ตาราง tick ของ SET |
| Actions | สร้าง `BUNDLE_F0` → `BUNDLE_F3` · สร้าง `BUNDLE_F4` และ `BUNDLE_FOCUS` เฉพาะเมื่อผ่านเงื่อนไขทั้ง 4 ข้อใน §12.7 |
| Outputs | `features_train.parquet`, `tick_table.json` |
| Required checks | จำนวน feature ต่อ bundle ตรงกับ §12.7 เป๊ะ · `tick_size` มี unit test · division-by-zero policy §12.11 ถูกบังคับใช้และนับเคส |
| Exit criteria | ทุก bundle สร้างครบและ checksum บันทึกแล้ว |
| Failure/rollback | จำนวน feature ไม่ตรง registry → หยุด ห้ามแก้ registry ย้อนหลังเพื่อให้ตรงโค้ด |
| Valid/Test access | ❌ |

**D3 — Causal Tests และ Mechanical-Null Tests**

| | |
|---|---|
| Objective | พิสูจน์ว่า feature เป็น causal **และ** ว่า phenomenon ไม่ใช่ artifact เชิงกล |
| Inputs | `features_train.parquet`, `feature_registry.json` |
| Actions | รัน causal tests §17.1 (check 1–18) · รัน null tests §12.8 (N1–N5) ต่อ feature ที่ `screen_derived: true` หรืออยู่ใน F4 |
| Outputs | `leakage_audit.json`, `mechanism_audit.json` |
| Required checks | §17.1 ผ่านทุกข้อ · ผล N1–N5 ถูกบันทึกครบ **ไม่ว่าผ่านหรือไม่** พร้อม `n_days_driving_effect` |
| Exit criteria | causal tests ผ่าน 100% · feature ที่ปฏิเสธ null ไม่ได้ ถูก **demote เป็น diagnostic** และถูกถอดออกจาก predictive bundle ก่อนไป D4 |
| Failure/rollback | causal test **FAIL ข้อใดข้อหนึ่ง → หยุดทันที** ไปที่ §24.3 · null test fail = demote ไม่ใช่หยุด |
| Valid/Test access | ❌ |

**D4 — Cross-Bundle Sample-Key Parity**

| | |
|---|---|
| Objective | ยืนยันว่าทุก bundle ถูกเปรียบเทียบกับชุดวันเดียวกันในทุก fold |
| Inputs | feature bundles, fold definitions |
| Actions | ตรวจ `keys(F0) == keys(F1) == keys(F2) == keys(F3)` และถ้ามี `== keys(F4) == keys(FOCUS)` ต่อ fold และ symbol |
| Outputs | `cross_bundle_parity.json` |
| Required checks | key count และ checksum เท่ากันทุก bundle; mismatch = FAIL |
| Exit criteria | parity ผ่านก่อน bundle screen |
| Failure/rollback | mismatch → หยุด ตรวจ warm-up/feature NA policy ห้าม drop เฉพาะ bundle |
| Valid/Test access | ❌ |

**D5–D7 — Bundle Screen, Fold Evaluation, Baseline Comparison and Log**

| | |
|---|---|
| Objective | วัด bundle ด้วย 4 folds และตัดสิน keep/drop |
| Inputs | bundles, fold definitions, B1 |
| Actions | รัน Ridge และ GradientBoosting บน `BUNDLE_F0`–`BUNDLE_F3` ครบทุก bundle · ถ้าเงื่อนไข §12.7 ผ่าน ให้รัน `BUNDLE_F4` และ `BUNDLE_FOCUS` ต่อ (phenomenon block, 4 trials) · fit ต่อ fold โดย preprocessing fit ใน fold-train · เทียบ B1 บน keys เดียวกัน · log ทุก trial |
| Outputs | `experiments.jsonl`, `oof_predictions.parquet` |
| Required checks | cross-bundle parity · sample-key parity · fit-scope proof · ทุก trial ถูก log · จำนวน trial ที่ใช้ตรงกับ §14.3 |
| Exit criteria | เลือก bundle จาก performance + fold stability + simplicity (§15.3) และบันทึกเหตุผล · ถ้า `BUNDLE_FOCUS` เสมอกับ `BUNDLE_F4` ภายใน `0.005` ให้เลือก `BUNDLE_FOCUS` |
| Failure/rollback | ถ้าใช้งบ bundle ครบ → หยุดวน ไป D8 |
| Valid/Test access | ❌ |

**D8 — Candidate Models**

| | |
|---|---|
| Objective | เทียบ 4 families บน bundle ที่ชนะ แล้ว tune ≤ 2 families |
| Inputs | bundle ที่ชนะ, `search_space.json` (freeze แล้ว) |
| Actions | family screen 4 trials · เลือก ≤ 2 families · tune **≤ 6 configs รวม** (§14.3) · seeds 42/43/44 |
| Outputs | `experiments.jsonl` (ต่อ), `model_checksums.json` |
| Required checks | งบ ≤ 24 trials/symbol · MLP `early_stopping=False` · failed runs ถูกนับ · ConvergenceWarning ถูก log |
| Exit criteria | ใช้งบครบหรือชน stop rule §24.1 |
| Failure/rollback | เกินงบ → หยุดทันที ไม่ขยาย search space · 🚫 ห้ามคืนงบ phenomenon block ที่ไม่ได้ใช้มาเป็น tuning |
| Valid/Test access | ❌ |

**D9 — Freeze Primary Finalist**

| | |
|---|---|
| Objective | freeze primary 1 configuration ต่อ symbol ก่อนแตะ valid |
| Inputs | train-CV ranking, `mechanism_audit.json` |
| Actions | เลือก primary ที่ train-CV เหมาะสมที่สุดต่อ symbol · optional challenger 1 ตัวเพื่อ diagnostic เท่านั้น · serialize · hash |
| Outputs | `freeze_manifest.json` (รายการ 1–10 ตาม §18.2) |
| Required checks | freeze timestamp ถูกบันทึก · checksum ครบ · **ไม่มี feature ที่ปฏิเสธ null ไม่ได้ (§12.8) หลงเหลืออยู่ใน predictive bundle ของ primary** |
| Exit criteria | `freeze_manifest.json` เขียนเสร็จ **ก่อน** เปิด valid |
| Failure/rollback | ถ้าเผลออ่าน valid ก่อน freeze → ประกาศ protocol deviation, valid ไม่ unbiased อีก |
| Valid/Test access | ❌ |

### Confirmation and Freeze — C-phases

**C1 — Freeze ทุกอย่าง** (รายการ 1–10 §18.2) · Exit: `freeze_manifest.json` ครบและ hash ตรง
· Rollback: ขาดข้อใด → เติมให้ครบก่อนเดินต่อ · Access: ❌

**C2 — Materialize Validation Features**

| | |
|---|---|
| Objective | สร้าง validation features หลัง D9 freeze และก่อนอ่านค่า valid |
| Inputs | frozen feature registry, primary configuration, valid bars |
| Actions | causal replay และเขียน `features_valid.parquet` หนึ่งครั้ง |
| Outputs | `features_valid.parquet` |
| Required checks | ไม่มี test feature artifact และ input/output checksum ตรง |
| Exit criteria | validation feature artifact ถูกสร้างหลัง freeze |
| Failure/rollback | mismatch หรือมี test access → protocol deviation, ห้ามเปิด test |
| Valid/Test access | ⚠️ valid features เท่านั้น; target values ยังไม่อ่าน |

**C3 — External Validation Batch**

| | |
|---|---|
| Objective | ประเมิน primary บน valid **หนึ่ง batch** |
| Inputs | frozen primary, optional diagnostic challenger, validation features |
| Actions | predict → reconstruct → metrics + bootstrap · เขียน access ledger · challenger ห้ามใช้เลือก acceptance |
| Outputs | `validation_predictions.parquet`, `validation_access_ledger.json` |
| Required checks | ledger `accessed_at > frozen_at` · ไม่มี test artifact (§17.3) |
| Exit criteria | อ่าน valid ครบ primary ใน batch เดียว |
| Failure/rollback | ถ้าต้องอ่านซ้ำ → protocol deviation, บันทึกจำนวนครั้ง |
| Valid/Test access | ✅ **valid: 1 batch** · test: ❌ |

**C4 — Acceptance Decision**

| | |
|---|---|
| Objective | ใช้ §16.4 ตัดสิน ML หรือ B1 |
| Actions | ตรวจ Gate 1→2→3 ต่อ symbol · รายงาน CI half-width (§16.5) · ส่ง primary ที่ผ่านไป C5; Gate 4 ทำใน C6 หลัง refit |
| Outputs | `selected_model.json` |
| Exit criteria | มีผลตัดสินชัดเจนต่อ symbol พร้อมเหตุผล |
| Failure/rollback | ไม่มีใครผ่าน → เลือก `B1` (ไม่ใช่ failure — เป็นผลลัพธ์) |
| Valid/Test access | ใช้ผลจาก C2 · test: ❌ |

**C5 — Final Refit**

| | |
|---|---|
| Objective | fit primary ที่ผ่านบน Train + Validation ก่อน test |
| Inputs | frozen primary, train features, validation features |
| Actions | refit configuration เดิมทั้งหมด · serialize · hash artifact |
| Outputs | `final_refit_model.joblib`, `final_refit_artifact.json` |
| Required checks | feature/hyperparameter/architecture/preprocessing/seed ไม่เปลี่ยน และ `test_values_accessed == false` |
| Exit criteria | artifact hash และ fit scope ถูกบันทึกก่อน audit |
| Failure/rollback | configuration drift หรือ test access → ห้ามเปิด test |
| Valid/Test access | ✅ train + valid; test target ❌ |

**C6 — Leakage and Behavioral Audit**

| | |
|---|---|
| Objective | รัน §17 ทั้งหมดกับ final refit model หรือ B1 fallback |
| Outputs | `leakage_audit.json`, `test_untouched_attestation.json` |
| Required checks | hard checks §17.1 (1–18), §17.2 (19, 22, 24–26), §17.3 (27–32); diagnostics 20/21/23 ต้องถูกบันทึก |
| Exit criteria | **ทุก hard check = PASS** |
| Failure/rollback | FAIL ข้อใด → **ห้ามเปิด test** ไป §24.3 |
| Valid/Test access | ❌ |

### One-Shot Final Test — T-phases

**T1** เขียน `sealed_evaluation_manifest.json` · Exit: manifest มี checksum ครบ + timestamp S
· Rollback: ยังไม่แตะ test เขียนใหม่ได้ · Access: ❌

**T2** สร้าง test features ด้วย causal replay · Required: `max(bar_end) <= 15:45`, ไม่อ่าน target
· Exit: 126 snapshot rows · Rollback: FAIL → หยุด · Access: ⚠️ test **features** เท่านั้น

**T3–T4** เขียน prediction-only artifact + hash · Required: ไม่มีคอลัมน์ actual
· Exit: sha256 บันทึกแล้ว (timestamp H > S) · Access: ❌ target

**T5–T6** เปิด test actual, join, คำนวณ metrics + CI + slices · Required: `S < H < A`
· Exit: `final_metrics.json` ครบทุก slice พร้อม sample count · Access: ✅ **test: 1 ครั้ง**

**T7** เขียน `model_card.md` + `FINAL_REPORT_30M.md` · Required: §26 ครบทุกข้อ
· Exit: รายงานผ่าน review · Access: ใช้ผลจาก T6

**T8** 🚫 ห้าม retune · ถ้าจะพัฒนาต่อ → ประกาศ test ถูกใช้แล้ว สร้าง evaluation version ใหม่

---

## 24. Stop Rules and Decision Tree

### 24.1 Stop rules — หยุดตามงบ

| # | หยุดเมื่อ |
|---|---|
| S1 | ใช้ feature bundles ครบ 4 bundles |
| S2 | ใช้ tuning budget ครบ (≤ 10 configs ต่อ symbol) |
| S3 | เพิ่ม feature hypothesis ใหม่ **สองรอบติดต่อกัน** แล้ว train-CV skill ไม่เพิ่มอย่างเสถียร (§15.3); ใช้ไม่ได้ตัด pre-registered F0–F3 ก่อนรันครบ |
| S4 | Gain ต่ำกว่า practical threshold (`0.02`) |
| S5 | ใช้ trial budget รวมครบ (≤ 24 ต่อ symbol) |
| S11 | Screen ledger ถึงเพดาน **40 signals** (§12.9) — หยุด screen ไม่ขยาย |

### 24.2 Stop rules — หยุดเพราะพบปัญหา

| # | หยุดทันทีเมื่อ |
|---|---|
| S6 | พบ **leakage** — causal test §17.1 FAIL ข้อใดข้อหนึ่ง |
| S7 | **Target ambiguity** — join ไม่ 1:1, หรือ anchor ไม่ใช่ `bar_end 15:30` |
| S8 | **Split contamination** — split ซ้อนกัน, มี blind-test row, test artifact โผล่ก่อนเวลา |
| S9 | **Artifact mismatch** — checksum ไม่ตรงที่บันทึกไว้ |
| S10 | **ผลดีเกินจริง** — `skill > 0.30` → สงสัย leakage ก่อนเสมอ ห้ามดีใจ ให้ audit |
| S12 | **ปฏิเสธ mechanical null ไม่ได้** (§12.8) — ไม่ใช่การหยุดทั้งโครงการ แต่ feature นั้น **ต้องออกจาก predictive bundle ทันที** และถูกลดชั้นเป็น diagnostic |

### 24.3 กติกาที่ห้ามละเมิด

| 🚫 | |
|---|---|
| 1 | **ห้ามวน "จนกว่าจะชนะ baseline"** |
| 2 | **ห้ามเปิด test เพื่อช่วยตัดสินว่าจะลอง feature อะไรต่อ** |
| 3 | ห้ามลด threshold ย้อนหลังหลังเห็นผล |
| 4 | ห้ามเปลี่ยน target, cutoff, split, metric หรือ acceptance rule ภายใน version เดิม — ต้องเริ่ม **protocol/version ใหม่** และขอ approval |

### 24.4 Decision tree

```text
                        ┌────────────────────────┐
                        │  Foundation F0–F8      │
                        └───────────┬────────────┘
                                    ▼
                        ┌────────────────────────┐
                        │  Development D0–D9     │◄──┐
                        └───────────┬────────────┘   │ ยังมีงบ
                                    ▼                │ และยังไม่ชน stop rule
                        ┌────────────────────────┐   │
                        │ causal tests §17.1     ├───┘
                        └───────────┬────────────┘
                        FAIL ───────┴─────── PASS
                          │                    │
                          ▼                    ▼
        ┌─────────────────────────┐   ┌────────────────────────┐
        │ STOP                    │   │ freeze primary D9      │
        │ สร้าง dataset/protocol   │   └───────────┬────────────┘
        │ version ใหม่             │               ▼
        │ rerun pre-test phases   │   ┌────────────────────────┐
        └─────────────────────────┘   │ materialize valid C2   │
                                      │ validation batch C3    │
                                      └───────────┬────────────┘
                                                  ▼
                                      ┌────────────────────────┐
                        │ acceptance C4 / §16.4   │
                                      │ ต่อ symbol             │
                                      └───────────┬────────────┘
                          ผ่านทุก gate ───────────┴─────── ไม่ผ่าน
                                  │                          │
                                  ▼                          ▼
                     ┌─────────────────────┐   ┌──────────────────────────┐
                     │ refit C5 + audit C6 │   │ select B1 baseline        │
                     └──────────┬──────────┘   │ (decision V-A: เปิด test) │
                     PASS ──────┴──── FAIL     └────────────┬─────────────┘
                       │             │                      │
                       │             ▼                      │
                       │   ┌──────────────────┐             │
                       │   │ STOP ห้ามเปิด test│             │
                       │   └──────────────────┘             │
                       └──────────────┬─────────────────────┘
                                      ▼
                        ┌──────────────────────────────┐
                        │ One-shot final test T1–T8    │
                        │ ครั้งเดียว · ห้าม retune       │
                        └──────────────┬───────────────┘
                                       ▼
                        ┌──────────────────────────────┐
                        │ FINAL_REPORT_30M.md          │
                        │ ML ชนะ / baseline ชนะ         │
                        │ + limitations §26 ครบ         │
                        └──────────────────────────────┘
```

---

## 25. Definition of Done

### 25.1 Guide (เอกสารนี้) เสร็จเมื่อ

- [x] Scope เหมาะกับ dataset ขนาดเล็ก (609 samples, 313 dates)
- [x] ไม่พยายามบังคับ ML ให้ชนะ — baseline fallback ถูกกำหนดล่วงหน้า
- [x] Baseline แข็งแรงและนิยามชัด (B1–B4, primary = B1)
- [x] Test ถูกปิดจนถึง final workflow (§9.7, §19)
- [x] Train-CV, external validation และ test มีหน้าที่แยกกัน (§18.1)
- [x] Trial budget และ stop rules ชัด (§14.3, §24)
- [x] MLP ใช้ time-safe training policy (`early_stopping=False`)
- [x] Pre-registered bundles ทั้ง 4 ถูกกำหนดให้รันครบก่อน bundle selection
- [x] Bundle selection ใช้ Ridge และ GradientBoosting ไม่ใช่ Ridge เพียงตัวเดียว
- [x] Research hypothesis registry และ cross-bundle sample-key parity ถูกกำหนด
- [x] ทุก feature ต้องมี mechanism card ครบสี่ช่องก่อนถูกสร้าง (§12.1, loop rule 9)
- [x] Mechanical-null tests N1–N5 ถูกกำหนดเป็น gate ของ feature (§12.8)
- [x] Multiple-testing ledger และเพดาน 40 signals ถูกกำหนด (§12.9, S11)
- [x] Phenomenon block ถูกจ่ายจากงบเดิม ไม่ขยายเพดาน 24 trials (§14.3)
- [x] Final refit บน train + valid และ primary finalist เดียวต่อ symbol ถูกกำหนด
- [x] Feature availability ผูกกับ `bar_end`/cutoff (§7.1, §12.4)
- [x] Volume/turnover ถูกห้ามตาม acceptance evidence (§2.4, R4)
- [x] Sample-selection bias ถูกเปิดเผย (§5.2)
- [x] Metric และ acceptance criteria ถูก freeze ก่อน test (§16.4, §18.2)
- [x] Baseline fallback ถูกกำหนด (§16.4, §18.4)
- [x] Implementation guidance สั้นแต่ทำตามได้ (§22)
- [x] ไม่มีข้ออ้าง production ที่ dataset evidence ไม่รองรับ (§4.2, §5)
- [x] ไม่มีความขัดแย้งกับ repository source-of-truth โดยไม่ถูกระบุ (§5.4)
- [x] ไม่มีการอ่าน test values ระหว่างจัดทำ guide

### 25.2 การทดลอง V2 เสร็จเมื่อ

- [x] Foundation F0–F8 ปิดครบ พร้อม artifact และ checksum
- [x] Feature registry, preprocessing, models, seeds, metrics ถูก freeze พร้อม hash
- [x] Development loop จบภายใน trial budget และมี experiment log ครบทุก trial
- [x] External validation อ่านหนึ่ง batch พร้อม access ledger และใช้ primary ที่ freeze แล้ว
- [x] Final refit policy ปิดก่อน test โดยไม่เปลี่ยน configuration (ทั้งสองหุ้นใช้ B1 จึงไม่มี ML refit)
- [x] Acceptance criteria ถูกใช้ตามที่ประกาศไว้ **ก่อน** เห็นผล
- [x] Leakage และ behavioral hard audit ผ่านครบ; diagnostics 20/21/23 ถูกบันทึกแยก
- [x] Mechanical-null tests N1–N5 ถูกรันและบันทึกครบ **ไม่ว่าผ่านหรือไม่** พร้อม `n_days_driving_effect` (§12.8)
- [x] Signal screen ledger ถูกรายงานเป็นจำนวนเต็ม ไม่ใช่เฉพาะ signal ที่ถูกใช้ (§12.9, §26.5)
- [x] Test เปิดครั้งเดียวตาม T1–T8 และลำดับ `S < H < A` ถูกยืนยัน
- [x] Final report รายงานผลตามจริงแยกรายหุ้น พร้อม CI และ sample count
- [x] Limitations §26 ปรากฏครบทุกข้อ
- [x] ไม่มี retune หลังเห็น test

สถานะปิดงาน `2026-08-30`: **PASS_WITH_REPORTING_CORRECTION** รายละเอียด correction อยู่ใน
`PHASE_LOG_30M.md` §12.2; ไม่มีการอ่าน test target เพิ่มและ artifact เดิมไม่ถูกเขียนทับ

---

## 26. Required Limitations in Final Report

Final report **ต้องมีทุกข้อต่อไปนี้** ห้ามตัดออกแม้ผลจะออกมาดี

### 26.1 ข้อจำกัดของ dataset

1. **Prototype status** — `master-prices-30m-v1-1` มีสถานะ `REFERENCE_CONSISTENT_PROTOTYPE`
   **ไม่ใช่ independently verified production dataset**
2. **Source gate ยัง deferred** — การที่ 30m ตรงกับ daily master **ไม่ใช่หลักฐานอิสระ**
   🚫 ห้ามอ้างว่า 30m ผ่านการตรวจสอบอิสระ
3. **Volume/turnover ไม่ถูกใช้** เพราะ scope ยังไม่ยืนยันกับ SET (ไม่ตรง 45 วัน,
   coverage ratio `0.67`–`1.93`) → ผลนี้ไม่ได้บอกว่า volume ไม่มีประโยชน์
4. **`retrieved_at` เป็น backfill timestamp ปี 2026** ไม่ใช่หลักฐานว่า record พร้อมใช้ในอดีต
5. **ช่วงข้อมูลสั้น** — `2025-04-28` → `2026-08-25` ≈ 16 เดือน ≈ regime เดียว
   🚫 ห้ามอ้าง robustness ข้าม market regime

### 26.2 Post-outcome sample selection — ต้องเขียนตรง ๆ

6. **29 symbol-days (≈ 4.5% ของ 638) ถูกตัดออก** เพราะ full-day 30m rollup ไม่ตรง daily
   reference (KBANK 16, ADVANC 13; 6 วันหายทั้งสองหุ้น) พร้อมอีก 6 symbol-days ที่อยู่นอก
   reference window
7. **การตัดวันใช้ข้อมูลที่ไม่รู้ ณ cutoff** เพราะ rollup รวมแท่ง `15:30`, `16:00`, `16:30`
8. **ผลการทดลองตอบได้เพียง performance บน accepted/available symbol-days**
   🚫 **ห้ามอ้างว่าแทน production population หรือ expected live performance**
9. แยกให้ชัดว่า **feature leakage** (ปิดแล้วโดย PIT gates) ต่างจาก **sample-selection bias**
   (ยังเปิดอยู่ และตรวจไม่ได้จากข้อมูลที่มี)

### 26.3 ข้อจำกัดของการประเมิน

10. **Statistical power ต่ำ** — valid/test มี 62–63 วันต่อหุ้น ต้องรายงาน bootstrap CI
    half-width ควบคู่ทุกตัวเลข · **"ไม่พบความต่าง" ≠ "ไม่มีความต่าง"**
11. **Slice ทั้งหมดเป็น descriptive** เพราะ sample ต่อ slice อยู่ระดับ 10–30
12. **Block length 5 ใน moving-block bootstrap เป็นสมมติฐาน** ไม่ใช่หลักฐานเด็ดขาด
13. **MAPE และ R² เป็น diagnostic** ไม่ได้ใช้ตัดสิน และห้ามยกมาอ้างว่าโมเดล "แม่น"
14. **ผลของ KBANK และ ADVANC สรุปไม่ได้ถึงหุ้นตัวอื่น**

### 26.4 Version boundary และ cross-version disclosure

15. **V2 ใช้วันที่อยู่ใน test window ของ daily V1.1 ทั้งหมด (313/313 วัน)** —
    ถ้า V1 เปิด test ในภายหลัง **V1 จะอ้างว่าเป็น untouched holdout 100% ไม่ได้อีก**
    (ดู §5.1) V2 ไม่ได้อ่านหรือใช้ model/result ใด ๆ ของ V1
16. **V1 และ V2 เปรียบเทียบตัวเลขกันตรง ๆ ไม่ได้** เพราะคนละ dataset คนละ split
    คนละ baseline คนละ MASE scale

### 26.5 ข้อจำกัดของ Feature Engineering

17. **Multiple testing จากการ screen** — มีการ correlate signal กับ target บน train รวม
    **56 การทดสอบ** (28 signals × 2 symbols) ก่อนเลือก feature เข้า registry ต้องรายงาน
    จำนวนนี้ และระบุว่า feature ใดเป็น `screen_derived: true` (§12.9)
18. **Effect ขับด้วยวันจำนวนน้อย** — reversal ที่แรงที่สุดตั้งอยู่บน **17 วัน (ADVANC)** และ
    **9 วัน (KBANK)** ที่การเคลื่อนไหวแท่งสุดท้าย > 1 tick · ต้องรายงาน
    `n_days_driving_effect` คู่กับทุกข้อสรุปเรื่อง P1
19. **แยก phenomenon จาก microstructure artifact ได้ไม่สมบูรณ์** — ไม่มี order book,
    ไม่มี tick-by-tick data, ไม่มี trade direction · N1 (§12.8) อาศัย closing spread ของ
    `t−1` เป็น proxy เท่านั้น 🚫 ห้ามอ้างว่าตัด bid-ask bounce ออกได้เด็ดขาด
20. **ช่วงที่ทำนายไม่ใช่ closing auction อย่างเดียว** — ระหว่าง anchor (`bar_end 15:30`)
    กับ official close มีการซื้อขายต่อเนื่องอีก 3 แท่ง (~1.5 ชั่วโมง) · ข่าวและ order flow
    ที่มาถึงหลัง `15:30` ทำนายไม่ได้โดยนิยาม และเป็นตัวกำหนดเพดานของ skill (§12.0)
21. **ข้อมูลดัชนีไม่มี value reference อิสระ** — `master-index-30m-v1` มีสถานะ
    `PROTOTYPE_NO_VALUE_REFERENCE_AVAILABLE` เพราะ repository ไม่มี daily index master
    ให้ตรวจ rollup แบบที่ price release ทำได้ · สิ่งที่ตรวจได้คือ bar-grid alignment เท่านั้น
    🚫 ห้ามอ้างว่าค่าดัชนีถูกตรวจสอบอิสระ · ถ้า H06 ไม่ถูก pin เข้า experiment ต้องเขียนว่า
    "แยก market จาก idiosyncratic ไม่ได้ด้วยข้อมูลที่ใช้จริง"
22. **Index/fund-flow calendar ไม่ถูกทดสอบเป็น predictive signal** — วัน rebalance
    effective มี n ไม่ถึง 10 ใน train จึงใช้เป็น slice diagnostic เท่านั้น (H07)
23. **Target เป็นปริมาณไม่ต่อเนื่อง** — `gap` เป็นจำนวนเต็มของ tick และเป็นศูนย์พอดี
    31–34% ของวัน · การรายงาน MAE เป็น THB ต้องมาพร้อมค่าในหน่วย tick เสมอ
    มิฉะนั้นผู้อ่านจะประเมินขนาดของ effect ผิด

### 26.6 ข้อความที่ห้ามปรากฏในรายงาน

| 🚫 ห้ามเขียน | ✅ เขียนแทนว่า |
|---|---|
| "โมเดลทำนายราคาปิดได้แม่นยำ" | "MAE บน accepted symbol-days เท่ากับ X THB (n = Y)" |
| "30m data ผ่านการตรวจสอบแล้ว" | "30m เป็น prototype · source gate ยัง deferred" |
| "พร้อม deploy" | "ไม่มี production/deployment evidence · อยู่นอก scope" |
| "ML ชนะ baseline" (เมื่อชนะหุ้นเดียว) | "ชนะเฉพาะ \<symbol\> · อีกตัวไม่ผ่าน gate" |
| "พิสูจน์แล้วว่า ML ไม่มีประโยชน์" | "ไม่พบหลักฐานเพียงพอบนข้อมูลชุดนี้ (power ต่ำ)" |
| "ผลนี้แทน live performance" | "ผลนี้จำกัดอยู่บน accepted symbol-days เท่านั้น" |

---

## เอกสารอ้างอิง

### Repository source of truth

- [`AGENTS.md`](../../../AGENTS.md) — approval workflow, ML correctness gates
- [`README.md`](../../../README.md) — project goal, target, split, metrics, leakage rules
- [`CONTRIBUTING.md`](../../../CONTRIBUTING.md) — Git workflow, dependency policy
- [`configs/default.yaml`](../../../configs/default.yaml) — contract v1.1, cutoff, targets
- [`configs/README.md`](../../../configs/README.md) — config policy
- [`data/README.md`](../../../data/README.md) — data contract, 30m acceptance summary
- [`data/raw/itick/README.md`](../../../data/raw/itick/README.md) — iTick schema, session/cutoff policy

### Task 3 Version 1 (อ้างอิงเพื่อเทียบ method — ห้ามนำตัวเลขมาใช้)

- [`../versions1/MODEL_DEVELOPMENT_GUIDE.md`](../versions1/MODEL_DEVELOPMENT_GUIDE.md)
- [`../versions1/ACCEPTANCE_CRITERIA.md`](../versions1/ACCEPTANCE_CRITERIA.md)
- [`../versions1/MODEL_SELECTION.md`](../versions1/MODEL_SELECTION.md)
- [`../versions1/PHASE_LOG.md`](../versions1/PHASE_LOG.md)
- [`../versions1/README.md`](../versions1/README.md)

### Dataset evidence (local artifacts — `data/final_data/**` ถูก `.gitignore`)

```text
data/final_data/master-prices-30m-v1-1/manifest.json
data/final_data/master-prices-30m-v1-1/quality_vs_v1_1.json
data/final_data/master-prices-30m-v1-1/checksums.json
data/final_data/master-prices-30m-v1-1/quarantine_vs_reference.jsonl
data/final_data/master-prices-30m-v1-1-acceptance/manifest.json
data/final_data/master-prices-30m-v1-1-acceptance/point_in_time_acceptance_report.json
data/final_data/master-prices-30m-v1-1-acceptance/cutoff_replay_30m.json
data/final_data/master-prices-30m-v1-1-acceptance/fields_at_cutoff_matrix_30m.json
data/final_data/master-prices-30m-v1-1-acceptance/leakage_risk_checklist_30m.json
data/final_data/master-prices-30m-v1-1-acceptance/calendar_and_grid_gate.json
data/final_data/master-prices-v1-1/FINAL_REPORT_V1_1.md
data/final_data/master-prices-v1-1/master_prices_v1_1.manifest.json
data/final_data/master-prices-v1-1/master_prices_v1_1.approval.json
```

### เอกสารบริบทภายนอก (ไม่ใช่ source of truth)

`quantitative-ml-workflow-set-closing-price-kbank-advanc.md` — workflow 19 phases
ใช้ cutoff `16:00` และรวม backtest/deployment/monitoring **ขัดกับ repository**
เมื่อขัดกันให้ยึด repository เสมอ (ดู §5.4)

### Quant research และ model-risk references

- Arnott, Harvey & Markowitz (2019),
  [*A Backtesting Protocol in the Era of Machine Learning*](https://people.duke.edu/~charvey/Research/Published_Papers/P138_A_backtesting_protocol.pdf)
- Bailey, Borwein, López de Prado & Zhu (2015),
  [*The Probability of Backtest Overfitting*](https://papers.ssrn.com/sol3/Papers.cfm?abstract_id=2326253)
- Gu, Kelly & Xiu (2020),
  [*Empirical Asset Pricing via Machine Learning*](https://academic.oup.com/rfs/article/33/5/2223/5758276)
- Board of Governors of the Federal Reserve System (2011),
  [*SR 11-7: Supervisory Guidance on Model Risk Management*](https://www.federalreserve.gov/boarddocs/srletters/2011/sr1107a1.pdf)
