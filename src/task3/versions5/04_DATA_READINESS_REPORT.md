# Task 3 v5 — DATA READINESS Report and Phase 0 Re-run

- Protocol revision: `5.1-phase0`
- Data readiness run: `dq-20260910T0215`
- Phase 0 re-run: `phase0-target-screen-20260910T0215`
- Code digest (whole `pipeline/` package): `9a0c509d7e06d628…`
- Final test: `LOCKED_NOT_READ`, no sealed path loaded by either run

---

## 1. สรุปสั้น

แทรก phase `DATA READINESS` ไว้ก่อน baseline แล้ว ตามลำดับ
`PROTOCOL → DATA READINESS → SPLIT/MANIFEST FREEZE → BASELINE → TARGET SELECTION → …`
ผ่าน hard gate `DQ01`–`DQ10` ครบทั้ง 10 ข้อ

การตรวจย้อนกลับพบ **defect จริง 6 จุด** แก้แล้วทั้งหมด ที่สำคัญที่สุดคือ:
run เดิม (`20260910T0030`) นับ **4 session ที่ข้อมูล intraday เสียจริง** เป็นวันปกติ
และ gate สามตัว (`EXACT_FOLD_MANIFEST`, `FINAL_TEST_ISOLATION`, สถานะ `PASS` ของ run)
เป็นค่าคงที่ที่เขียนตายในโค้ด ไม่ใช่การตรวจจริง

ผลลัพธ์: eligible 1,124 → **1,119 session**, scored rows 745 → **741 rows**
คำแนะนำ target **ไม่เปลี่ยน** ยังเป็น `T1_GAP` ทั้ง KBANK และ ADVANC และตัวเลข RMSE
ขยับไม่เกิน 0.4% แปลว่าข้อสรุปเดิมทนต่อการทำความสะอาดข้อมูล

**ไม่พบ leakage** ในโค้ดหรือเอกสาร — การทดสอบ point-in-time 5 แบบรันบนข้อมูลจริงครบ 1,119 แถวต่อหุ้น และผ่านทั้งหมด

---

## 2. งานส่วนที่ 1 — DATA READINESS phase

### 2.1 ของใหม่ที่เพิ่มเข้ามา

| ไฟล์ | หน้าที่ |
|---|---|
| `pipeline/dayfacts.py` | สร้าง fact ต่อ (symbol, trade_date) และแยกชัดว่าอันไหน point-in-time อันไหน retrospective |
| `pipeline/dataquality.py` | gate `DQ01`–`DQ10`, distribution report, และ `derive_eligible_population()` ซึ่งเป็นนิยาม population เดียวที่ทั้ง DQ และ Phase 0 ใช้ร่วมกัน |
| `registries/scoring_manifest.json` | population ที่ freeze แล้ว พร้อม `eligible_dates_sha256` |
| `tests/test_task3_v5_dataquality.py` + `tests/task3_v5_fixtures.py` | 7 test ใหม่บน synthetic session |

คำสั่ง:

```bash
.venv/bin/python -m src.task3.versions5.pipeline.dataquality --config src/task3/versions5/configs/phase0.yaml --output-dir artifacts/task3/v5/data_readiness/<run-id>
```

### 2.2 กฎเหล็กที่ใช้ตลอด phase นี้

> เกณฑ์ที่ **ตัดวันออกจาก scoring population** ต้องคำนวณได้จากข้อมูลที่มีจริง ณ 15:59 เท่านั้น
> เกณฑ์ที่ต้องรอ official close หรือ official daily volume เป็น **diagnostic ห้ามตัดวัน**

เหตุผล: การเลือก population ด้วยข้อมูลอนาคตคือ look-ahead ในตัวมันเอง ถ้าตัดวันที่
`intraday volume ≠ daily volume` ออก ก็เท่ากับใช้ข้อมูลหลัง close มาเลือกว่าจะให้คะแนนวันไหน

ผลคือ threshold ที่ตัดวันมีแค่ 4 ตัว ทุกตัวคำนวณได้ตอน 15:59:

```yaml
max_origin_staleness_minutes: 15    # Age_t = 15:59 - bar_end(L_t)
max_first_bar_lateness_minutes: 30  # bar แรกช้ากว่า 10:01 กี่นาที
max_internal_gap_minutes: 30        # รูที่ยาวที่สุดใน continuous session ก่อน cutoff
min_bars_pre_cutoff: 30             # กัน realized_volatility / intraday_range เพี้ยน
```

ส่วน volume reconciliation (`intraday volume ÷ official daily volume`) เป็น **report only**
ใช้แค่ตอบว่า "วันนี้ตลาดหยุดจริง หรือ feed ล่ม" ไม่ได้ใช้ตัดวัน

### 2.3 ผล DQ01–DQ10

| Gate | ผล | หลักฐานเด่น |
|---|---|---|
| `DQ01` Source contract | **PASS** | sha256 ของทั้ง 3 source ตรงกับ config และ snapshot manifest; intraday ทุกแถวเป็น `1m` / `SET` / `THB`; timezone `Asia/Bangkok`; label release เป็น `master-prices-v1-2`, `raw_unadjusted`, approved |
| `DQ02` Schema & invariants | **PASS** | 586,746 intraday bars: OHLC violation 0, duplicate `(symbol,bar_start)` 0, duplicate `(symbol,bar_end)` 0, whole-row dup 0, NaN 0, ราคา ≤ 0 จำนวน 0, volume < 0 จำนวน 0, `bar_end = timestamp + 1min` ทุกแถว |
| `DQ03` Calendar & session | **PASS** | ปฏิทิน KBANK = ADVANC = 1,124 session; ทุก official session มี intraday fact; classify ครบทุกวัน |
| `DQ04` Intraday completeness | **PASS** | gap p50 = 2 นาที, p99 = 10 นาที, มี 8 symbol-day ที่ gap > 30 นาที และทุกครั้งเกิดพร้อมกันทั้งสองหุ้น → source-level ไม่ใช่ suspend รายตัว |
| `DQ05` Cutoff origin quality | **PASS** | staleness = 0 นาทีบน 2,126 จาก 2,248 symbol-day; ค่าที่พบมีแค่ {0,1,2,3,5,26,112} |
| `DQ06` Label quality | **PASS** | ไม่มี duplicate / null / ราคา ≤ 0 / off-tick; close อยู่ใน high–low ของตัวเองทุกแถว |
| `DQ07` Point-in-time | **PASS** | 5 การทดสอบบนข้อมูลจริง 1,119 แถว/หุ้น (ดู §2.6) |
| `DQ08` Cross-source alignment | **PASS** | **bar ATC = official close ตรงทศนิยมสุดท้าย 2,220 จาก 2,220 วันที่มี bar ATC** |
| `DQ09` Feature-history readiness | **PASS** | `ScorableStart = 2021-01-04`; ไม่มี F0 เป็น null; ไม่มีวันที่ `realized_volatility = 0` |
| `DQ10` Split & population integrity | **PASS** | fold ไม่ทับกัน เรียงตามเวลา อยู่ใน development ทั้งหมด ไม่แตะ final test; population เท่ากันทั้งสองหุ้น; `sealed_paths_loaded = []` |

### 2.4 หลักฐาน DQ08 ที่แข็งที่สุดของงานนี้

bar `closing_label` (ATC bar เวลา 16:36–16:41) ให้ราคาปิด **ตรงเป๊ะกับ official close ทุกวัน 2,220/2,220 วัน**

ข้อนี้ยืนยัน 6 อย่างพร้อมกันในการทดสอบเดียว: symbol mapping ตรง, trade_date ตรง, timezone ตรง,
currency/unit ตรง, decimal ตรง และ **price basis เป็น raw-unadjusted เหมือนกันทั้งสอง source**
ดีกว่า audit sample แบบสุ่มไม่กี่วันมาก เพราะครอบคลุม 99% ของ development window

### 2.5 การจำแนก session — "ตลาดหยุดจริง / suspend / data outage"

โปรเจกต์นี้ไม่มี SET half-day/halt calendar แบบ point-in-time ให้ใช้ จึงแยกด้วย
**volume reconciliation**: วันที่ตลาดหยุดจริงจะมี volume ครบตามที่ตลาดบันทึกก่อนหยุด
ส่วนวันที่ feed ล่มจะขาด volume ที่ตลาดบันทึกไว้

**5 session ที่ถูกตัดออก (จาก 1,124):**

| วันที่ | PIT class | Retrospective | เกิดอะไรขึ้น | volume ที่ feed จับได้ |
|---|---|---|---|---|
| `2021-03-31` | `STALE_ORIGIN` (26 นาที) | `DATA_FAILURE` | feed หยุดที่ 15:33 | KBANK 34%, ADVANC 75% |
| `2021-04-01` | `NO_ORIGIN` | `DATA_FAILURE` | มี 4 bar ทั้งวัน (16:28–16:36) ไม่มี bar ก่อน cutoff เลย | 8% / 18% |
| `2021-04-02` | `LATE_START+INTERNAL_OUTAGE` | `DATA_FAILURE` | feed กลับมาที่ 10:37 ขาดช่วงเปิดตลาด | 78% / 69% |
| `2022-04-18` | `LATE_START+INTERNAL_OUTAGE` | `DATA_FAILURE` | feed เริ่มที่ 11:25 | 62% / 44% |
| `2025-03-28` | `STALE_ORIGIN+INTERNAL_OUTAGE` (112 นาที) | `SHORT_SESSION_OR_HALT` | **ตลาดหยุดจริง** ที่ 14:07 (แผ่นดินไหวเมียนมา) | **99.96% / 99.98%** |

จุดที่ต้องเน้น: `2025-03-28` คือกรณีที่คุณถามถึงพอดี — **ไม่ใช่ data outage แต่เป็นการหยุดเทรดจริง**
เพราะ feed จับ volume ได้ 99.96% ของที่ตลาดบันทึก แต่ยังต้องตัดออกอยู่ดี เพราะ
official close วันนั้นถูกกำหนดตั้งแต่ 14:07 → gap = 0 โดยโครงสร้าง และ horizon กลายเป็น
`14:07 → close` ไม่ใช่ `15:59 → close` ตามสัญญาของโจทย์ ถ้าเก็บไว้ B0 จะได้แต้มฟรี
บนงานคนละงาน

อีกสี่วันเป็น feed outage ชัดเจน (`2021-03-31` ถึง `2021-04-02` คือ outage ต่อเนื่องช่วงเดียวกัน)

**สำคัญ:** ทั้ง 5 วันถูกตัดด้วยกฎ point-in-time ทั้งหมด (staleness / lateness / gap)
ไม่มีวันไหนถูกตัดด้วย volume reconciliation — volume ใช้แค่ *อธิบาย* ว่าเป็น halt หรือ outage

### 2.6 DQ07 — การทดสอบ leakage บนข้อมูลจริง

รันบน 1,119 แถวต่อหุ้น ไม่ใช่ fixture:

| Test | ผล |
|---|---|
| FULL vs TRUNCATED — สร้าง F0 จากตารางเต็ม เทียบกับตารางที่ตัด bar หลัง 15:59 ทิ้งก่อน | เท่ากันทุก column ทุกแถว |
| Future-bar perturbation — คูณราคา/volume ของ bar หลัง cutoff ด้วย 1000 | F0 ไม่ขยับเลย |
| Same-day label perturbation — บวก 100 บาทให้ official close | feature ฝั่ง intraday ไม่ขยับ, label ขยับ 100 ตามที่ควร |
| Rolling window exclusivity — คำนวณ `volatility_20d` ตรง ๆ จาก close วันที่ `t-20…t-1` | ตรงทุกวัน (atol 1e-12) |
| Cutoff boundary — `max_eligible_bar_end` | `15:59:00` พอดี (bar 15:58→15:59 ใช้ได้, bar 15:59→16:00 ห้าม) |

lookback ของ feature รายวันทุกตัวเป็น strictly prior: `previous_official_close` = 1,
`previous_day_return` = 2, `return_5d` = 6, `volatility_20d` = 20

### 2.7 Distribution — ตอบคำถาม "ทำไม B0 RMSE ดูดีจัง?"

**gap = official close − cutoff price (บาท), 1,119 session:**

| | KBANK | ADVANC |
|---|---|---|
| mean | +0.0139 | +0.0702 |
| std | **0.5346** | **0.9907** |
| median | 0.00 | 0.00 |
| P01 / P05 | −1.00 / −1.00 | −2.00 / −1.00 |
| P95 / P99 | +1.00 / +1.50 | +2.00 / +3.00 |
| min / max | −2.50 / +2.50 | −3.00 / +5.00 |
| **gap = 0 พอดี** | **40.5%** | **36.7%** |
| **ภายใน 1 tick** | **88.5%** (tick 0.50) | **89.1%** (tick 1.00) |
| **ภายใน 2 ticks** | **97.4%** | **97.8%** |

นี่คือคำตอบ: B0 RMSE = 0.4932 (KBANK) และ 1.0296 (ADVANC) ซึ่ง **เท่ากับ std ของ gap พอดี**
เพราะ B0 ทำนาย gap = 0 เสมอ และ gap จริงเป็น 0 อยู่แล้ว 37–40% ของวัน กับอยู่ภายใน 1 tick 89% ของวัน

แปลว่าโจทย์นี้คือ **ปัญหาระดับ ±1 tick** ไม่ใช่ปัญหาทำนายทิศทาง โมเดลที่จะชนะ B0 ต้อง
เอาชนะ noise floor ที่ถูกกำหนดโดยความละเอียดของ tick ไม่ใช่โดยความสามารถในการพยากรณ์
ถ้าใน Phase 4 เห็น RMSE ดีขึ้น 1–2% ต้องเช็กก่อนว่าเป็น signal จริงหรือแค่ shrink ไปหา 0

**origin staleness (นาที), 1,119 session ที่ผ่าน gate:**

| | KBANK | ADVANC |
|---|---|---|
| P50 / P90 / P95 / P99 | 0 / 0 / 0 / 1 | 0 / 0 / 1 / 2 |
| max | 2 | 5 |
| mean | 0.037 | 0.093 |

**ราคา (official close):** KBANK 102.0–170.5 (median 141.5), ADVANC 164.0–305.0 (median 213.0)

**Volume:** official daily volume ไม่มีวัน zero-volume เลย แต่ **MT5 real-volume field ของ intraday
เสียบางช่วง** — เป็นศูนย์ทั้งวัน 13 symbol-day (KBANK 10 วันปี 2021–2022, ADVANC 3 วันเดือน ก.ย. 2021)
และเล็กผิดปกติ (< 1% ของ official) อีก 28 symbol-day ช่วง ม.ค. 2021
`F0_V5_MINIMAL` ไม่มี feature ที่ใช้ volume จึงไม่กระทบ Phase 0 แต่ **Phase 3 family `F3` ต้อง gate ตรงนี้ก่อนใช้**

รายละเอียดทั้งหมดอยู่ใน `artifacts/task3/v5/data_readiness/dq-20260910T0215/data_quality_report.json`
และ fact รายวันอยู่ใน `session_facts.parquet` (2,248 แถว, 30 column)

### 2.8 การแยก DATA READINESS ออกจาก Phase 2

ตามที่คุณกำหนด — สองอย่างนี้แยกขาดจากกันในเอกสารแล้ว:

- **DATA READINESS (`MD`)** = ทำให้ dataset และ cleaning convention **คงที่** ก่อนเปรียบเทียบ method ใด ๆ
- **Phase 2 / `M2` (Data / Information Screening)** = **ทดลองเพิ่ม** SET index, sector, peers ทีหลัง
  โดยใช้ population และ folds จาก `MD` ที่ freeze แล้ว

---

## 3. งานส่วนที่ 2 — การตรวจย้อนกลับ (code + docs)

### 3.1 Defect ที่พบและแก้แล้ว

| # | ที่ | ปัญหา | ผลกระทบจริง | แก้เป็น |
|---|---|---|---|---|
| 1 | `phase0.py` | ไม่มี data-quality gate เลย นับ 4 วันที่ feed เสียเป็นวันปกติ | population ปนข้อมูลเสีย; `2025-03-28` อยู่ใน validation fold 4 และให้แต้มฟรีกับ B0 | เพิ่ม gate `DATA_READINESS`, ตัด 5 session |
| 2 | `phase0.py` | `"EXACT_FOLD_MANIFEST": {"passed": True}` เขียนตายในโค้ด ไม่เคยเทียบกับ `development_folds.json` | ถ้า eligibility เปลี่ยน fold จะเปลี่ยนเงียบ ๆ แต่ gate ยังบอก PASS | อ่าน manifest จริงและเทียบ train/validation boundary ทุก fold |
| 3 | `phase0.py` | `"FINAL_TEST_ISOLATION": {"sealed_path_loaded": False}` เป็น literal | claim การแยก final test ไม่มีหลักฐาน | เก็บ path ที่ load จริงแล้วกรอง `sealed`; เพิ่มเช็ก `scorable_end < final_test_start` |
| 4 | `phase0.py` | `verification["status"]` และ `run_manifest["status"]` เป็น `"PASS"` ตายตัว | ถ้า gate ใดพัง ไฟล์ยังรายงาน PASS | derive status จาก gate ทั้งหมด + `raise` เมื่อ fail (gate failure ≠ REJECT ตาม protocol §8) |
| 5 | `phase0.py` | `_select_targets` hardcode `range(1, 5)` ขณะที่ fold count มาจาก config | เปลี่ยน `validation_fold_count` แล้วเงียบ ๆ ผิด | อ่าน `config["folds"]["validation_fold_count"]` |
| 6 | `gates.py` | `filter_cutoff_eligible` / `derive_common_scorable_dates` เป็นนิยาม cutoff filter ชุดที่สอง ซ้ำกับ `features.py` | นิยาม eligibility สองที่ = drift risk | ลบทิ้ง เหลือ `derive_eligible_population()` ชุดเดียวที่ทั้ง DQ และ Phase 0 เรียก |

### 3.2 สิ่งที่เพิ่มเข้ามาเพื่อความตรวจสอบได้

- gate ใหม่ **`COMPARISON_POPULATION`** — ตรวจจริงว่า 40 cell (2 หุ้น × 4 target × 5 model)
  ให้คะแนนบนวันที่ชุดเดียวกันเป๊ะ ผลคือ 741 rows เท่ากันทุก cell และเท่ากันข้ามหุ้น
- **`code_sha256`** — digest ของทุก module ใน `pipeline/` บันทึกทั้งใน DQ report และ run manifest
  และ verify แล้วว่าตรงกันระหว่างสอง run
- **reproducibility** — รัน phase 0 สองครั้งจาก config เดียวกัน `predictions.parquet`,
  `metrics.json`, `target_recommendations.json` เหมือนกันระดับ byte

### 3.3 ผลตรวจ leakage — ไม่พบ

ตรวจครบทุกทางที่อนาคตจะรั่วเข้ามาได้:

| จุดตรวจ | ผล |
|---|---|
| Same-day official close เข้า feature ไหม | ไม่ — ไม่อยู่ใน `FEATURE_NAMES` และ perturbation test ยืนยัน |
| bar หลัง 15:59 มีผลต่อ feature ไหม | ไม่ — future-bar perturbation ×1000 ไม่ขยับค่าใด |
| rolling window เห็นวัน `t` ไหม | ไม่ — `volatility_20d` ตรงกับการคำนวณตรงจาก `t-20…t-1` |
| scaler / preprocessing fit ข้าม fold ไหม | ไม่ — `Pipeline` ใหม่ทุก fold, `fit(x_train)` เท่านั้น (มี unit test) |
| B1 ใช้ค่าเฉลี่ยจาก validation ไหม | ไม่ — `predict_training_mean` รับ `y_train` เท่านั้น |
| fold ทับกัน / ย้อนเวลา ไหม | ไม่ — `DQ10` ตรวจครบ |
| แตะ final test ไหม | ไม่ — `sealed_paths_loaded = []`, `scorable_end = 2025-08-25 < 2025-08-26` |
| eligibility ใช้ข้อมูลอนาคตไหม | ไม่ — เกณฑ์ตัดวันทุกตัวคำนวณได้ตอน 15:59; retrospective เป็น report only |
| ค่าเกณฑ์ถูกจูนหลังเห็นผลไหม | ไม่ — `max_origin_staleness` มาจากนิยาม horizon และค่าใดก็ได้ใน 6–25 นาทีให้ population เดียวกัน (รายงาน sensitivity ไว้ใน `DQ05.eligible_dates_by_threshold`) |

### 3.4 ข้อจำกัดที่บันทึกไว้ (ไม่ใช่ defect แต่ต้องรู้ก่อน Phase ถัดไป)

บันทึกใน `03_PROTOCOL.md` §9:

1. **`realized_volatility` ไม่ normalize** — เป็นผลรวมกำลังสองของ log return รายนาที
   ค่าจะโตตามจำนวน bar ซึ่งวิ่ง 120–279 bar/วัน วันที่สภาพคล่องต่ำจะได้ค่าต่ำโดยอัตโนมัติ
   Phase 3 ต้องตัดสินว่าจะหารด้วย √n หรือไม่
2. **MT5 real-volume field เสียบางช่วง** (ดู §2.7) — gate ก่อนใช้ใน `F3`
3. **Seam 2021-01-01** — daily history ก่อน seam มาจาก `yahoo_chart` ไม่ใช่ SETSMART
   ตรวจแล้วว่าระดับราคาต่อเนื่องและอยู่บน SET tick grid ทั้งสองฝั่ง จึงเป็น raw-unadjusted เหมือนกัน
   แต่ session ต้นปี 2021 สร้าง `volatility_20d` / `return_5d` จากแถวก่อน seam
4. **`zero_move_accuracy` ไม่มีความหมายก่อนปัดเป็น tick** — โมเดลต่อเนื่องแทบไม่มีทางทำนายเท่ากับ
   cutoff price พอดี รายงานเป็น diagnostic ไม่ใช้ใน gate ใด

---

## 4. งานส่วนที่ 3 — Phase 0 run ใหม่

### 4.1 Gate

| Gate | ผล |
|---|---|
| `PRICE_BASIS` | PASS — `raw_unadjusted` |
| `TIMESTAMP_SEMANTICS` | PASS — KBANK 302,675 แถว / ADVANC 284,071 แถว |
| `DATA_READINESS` | PASS — digest ตรงกับ `scoring_manifest.json` |
| `SCORABLE_START` | PASS — `2021-01-04`, 1,119 วัน |
| `EXACT_FOLD_MANIFEST` | PASS — เทียบกับ manifest จริง |
| `FINAL_TEST_ISOLATION` | PASS — `sealed_paths_loaded = []` |
| `COMPARISON_POPULATION` | PASS — 40 cell, 741 rows เท่ากันหมด |
| `RIDGE_TRAIN_ONLY_SCALING` | PASS — มี unit test |

### 4.2 Folds ใหม่ (expanding, purge = 0)

| Fold | Train | Validation | Train / Valid sessions |
|---|---|---|---|
| 1 | 2021-01-04 → 2022-08-04 | 2022-08-05 → 2023-05-11 | 378 / 186 |
| 2 | 2021-01-04 → 2023-05-11 | 2023-05-12 → 2024-02-08 | 564 / 185 |
| 3 | 2021-01-04 → 2024-02-08 | 2024-02-09 → 2024-11-13 | 749 / 185 |
| 4 | 2021-01-04 → 2024-11-13 | 2024-11-14 → 2025-08-25 | 934 / 185 |

### 4.3 Primary metric — pooled OOF price RMSE (บาท), 741 rows/cell

**KBANK**

| Target | B0 | B1 | B2_OLS | A0_RIDGE | A1_EXTRATREES |
|---|---|---|---|---|---|
| `T1_GAP` | **0.4932** | 0.4951 | 0.5022 | 0.5020 | 0.5110 |
| `T0_RAW_CLOSE` | 0.4932 | 14.1624 | 0.5022 | 0.5269 | 0.6518 |
| `T2_SIMPLE_RETURN` | 0.4932 | 0.4952 | 0.5032 | 0.5030 | 0.5104 |
| `T3_LOG_RETURN` | 0.4932 | 0.4952 | 0.5032 | 0.5030 | 0.5105 |

**ADVANC**

| Target | B0 | B1 | B2_OLS | A0_RIDGE | A1_EXTRATREES |
|---|---|---|---|---|---|
| `T1_GAP` | **1.0296** | 1.0296 | 1.0495 | 1.0486 | 1.0494 |
| `T0_RAW_CLOSE` | 1.0296 | 45.1572 | 1.0495 | 1.0965 | 10.1550 |
| `T2_SIMPLE_RETURN` | 1.0296 | 1.0285 | 1.0615 | 1.0598 | 1.0579 |
| `T3_LOG_RETURN` | 1.0296 | 1.0285 | 1.0610 | 1.0593 | 1.0574 |

### 4.4 เทียบกับ run ที่ถูก supersede (`20260910T0030`)

RMSE ทุกตัวขยับ **ไม่เกิน ±0.4%** และคำตัดสิน target ไม่เปลี่ยน:

| | RMSE ใหม่ | RMSE เดิม | Δ |
|---|---|---|---|
| KBANK `B0` | 0.4932 | 0.4926 | +0.13% |
| ADVANC `B0` | 1.0296 | 1.0275 | +0.21% |
| KBANK `A0_RIDGE` on `T1_GAP` | 0.5020 | 0.5018 | +0.04% |
| ADVANC `A0_RIDGE` on `T1_GAP` | 1.0486 | 1.0455 | +0.29% |

B0 แย่ลงนิดหน่อยเพราะตัดวันที่ตลาดหยุด (`2025-03-28`, gap = 0 โดยโครงสร้าง) ออกไป
ซึ่งเป็นทิศทางที่ถูกต้อง — B0 เคยได้แต้มฟรีจากวันนั้น

**ข้อสรุปสำคัญ:** การทำ DATA READINESS ไม่ได้พลิกผลใด ๆ แปลว่าข้อสรุปของ Phase 0 ทนต่อ
cleaning convention ซึ่งเป็นเงื่อนไขที่ต้องพิสูจน์ก่อนใช้ dataset เดียวกันเปรียบเทียบ model

### 4.5 Target recommendation

**`T1_GAP` ทั้ง KBANK และ ADVANC** — ไม่มี challenger ตัวไหนผ่านเกณฑ์ 2% แม้แต่ anchor เดียว
ที่จริง `T0_RAW_CLOSE` แย่ลงชัดเจน (Ridge −5.1% / ExtraTrees −25% สำหรับ KBANK)
ส่วน `T2` และ `T3` ต่างจาก `T1` ไม่ถึง 1% ในทุก anchor

สถานะ: `AWAITING_OWNER_FREEZE` — ตามกติกา owner เป็นคนอนุมัติ ผมไม่ freeze ให้เอง

### 4.6 ข้อสังเกตที่ต้องอ่านก่อนขึ้น Phase 1

**ไม่มีโมเดลไหนชนะ B0 เลยสักตัว** OOS R² เทียบ B0 ติดลบทั้งหมด (KBANK `T1_GAP`:
Ridge −0.036, ExtraTrees −0.074; ADVANC: Ridge −0.037, ExtraTrees −0.039)
directional accuracy อยู่ที่ 0.27–0.33 ขณะที่ B0 ได้ 0.39–0.43 (B0 ชนะเพราะทายว่า
"ไม่เปลี่ยน" และ 37–40% ของวัน gap เป็น 0 จริง ๆ)

ตาม `02_MILESTONES.md` §5 นี่ไม่ทำให้ M1 ตก — Phase 1 ไม่ได้บังคับว่า learned model
ต้องชนะ naive baseline แต่ต้องรายงานตามจริงและห้ามอ้างว่ามี predictive signal
ผลนี้สอดคล้องกับ §2.7: โจทย์เป็นปัญหา ±1 tick

---

## 5. สถานะและสิ่งที่รอ owner

| รายการ | สถานะ |
|---|---|
| DATA READINESS (`DQ01`–`DQ10`) | **PASS** — รอ owner accept |
| `scoring_manifest.json` (1,119 sessions) | **FROZEN** — รอ owner accept |
| `development_folds.json` | **FROZEN** (supersede ชุด 1,123 sessions) |
| Target `T1_GAP` ทั้งสองหุ้น | **AWAITING_OWNER_FREEZE** |
| Phase 1 Baseline | `NOT_STARTED` — เปิดได้เมื่อ owner freeze target |
| Final test `2025-08-26` → `2026-09-04` | **LOCKED_NOT_READ** |

การรัน:

```bash
.venv/bin/python -m pytest tests/test_task3_v5_*.py -q
```

25 passed
