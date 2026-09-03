---
version: task3-v3
type: work-plan (NON-NORMATIVE)
author: Claude (drafted with Big)
owner: Big
last_updated: 2026-09-01
status: EDA-1 + EDA-2 (G0–G3) CLOSED 2026-09-01 — ผลอยู่ใน src/task3/versions3/eda/EDA_REPORT.md; EDA-3/EDA-4 (G4–G5) ยังไม่เริ่ม รอ builder
purpose: กำหนดขอบเขต EDA ที่ต้องทำก่อน/ระหว่าง implementation โดยไม่ทำลาย seal และ pre-registration
---

# Task 3 v3 — EDA & Data-Audit Plan

> **ไฟล์นี้ไม่ใช่ normative** · ไม่แก้กฎใน [`03_protocol`](03_protocol_task3_v3.md),
> [`03a`](03a_feature_registry_task3_v3.md), [`03b`](03b_walkforward_task3_v3.md) หรือ
> [`02_prediction_spec`](02_prediction_spec_task3_v3.md) · หน้าที่เดียวคือบอกว่า
> **ต้องตรวจอะไร ด้วยข้อมูลโซนไหน และผลลัพธ์ไปปลดล็อกข้อไหน**

## 0. ทำไม EDA รอบนี้ไม่ใช่ "ดู distribution"

Protocol v3 เขียนเสร็จโดยอ้างตัวเลขเชิงประจักษ์ไปแล้วนับสิบจุด (modal bars 25/28, structural break
`2024-03-25`, closing_label = official close 100.0%, RMSE random walk 0.604/1.122, zero-gap 37.5%/35.6%,
2 วัน short session, 15 วันแท่ง ≤ 28) — ข้อ 1.8 จัดสถานะทั้งหมดนี้เป็น
**`SEEN_UNVERIFIED_PRIOR_EVIDENCE`** และห้ามใช้เป็น acceptance evidence จนกว่าจะ reproduce ด้วย
pipeline/snapshot ที่ pin แล้ว

EDA รอบนี้จึงมีหน้าที่ **สองอย่างเท่านั้น**:

1. **Reproduce** ตัวเลขที่ protocol ใช้ตัดสินใจไปแล้ว — ถ้าตัวเลขไหนไม่ตรง กฎที่สร้างจากมันต้องแก้
   ก่อน freeze (fold table, circuit breaker, embargo)
2. **ปิดค่าที่ยัง `ยังไม่ถูกวัด`** ซึ่งข้อ 5.4 และ 3.10 บังคับให้บันทึกลง split registry ก่อน freeze

**ไม่ใช่หน้าที่ของ EDA รอบนี้:** หา feature ใหม่, เลือก feature, ดู feature importance, เทียบ
model — ข้อ 5.2 `L7` ห้าม feature selection ที่ดู target และข้อ 2.10 บังคับว่าการสำรวจหลังเห็น
validation ต้องติดป้าย post hoc

## 1. Visibility zones — กติกาแม่ของแผนนี้

| Zone | ช่วงวัน | N/symbol | เปิดได้แค่ไหน |
|---|---|---:|---|
| **A · FREE** | `S0_SILVER_TRAIN` ทั้งก้อน + `S1` training-only prefix `2021-01-04` → `2023-07-13` | 907/910 + 612 | **เปิดได้เต็มที่** — target, feature, ความสัมพันธ์, พล็อต |
| **B · COUNT_ONLY** | OOF 510 วัน (`V1`+`V2`+`V3`) | 510 | **count / flag / coverage / NaN rate เท่านั้น** · ห้ามดูค่า $y_{s,t}$, ห้าม feature-target |
| **C · SEALED** | `S2_SEALED` 242 วัน · `S3_DEAD_ZONE` · `S4_BLIND` | 242 / — / — | **ห้ามแตะทุกกรณี** รวม plot, metric, summary statistic และ **corporate-action event ที่ตกอยู่ในหน้าต่างนี้** |

**ที่มาของ Zone A:** ข้อ 6.4 ระบุ *training-only prefix (ไม่เคยถูกให้คะแนน) = 612 วัน* ·
เมื่อรวม `S0` แล้วได้ ~1,520 วัน/symbol ที่ดู target ได้โดย **ไม่กระทบ evaluation ใด ๆ เลย**
เพราะไม่มี OOF prediction แม้แถวเดียวอยู่ในช่วงนี้

**ที่มาของ Zone B:** ข้อ 3 และ 6 ใช้ date-level metadata (`trade_date`, `symbol`, `session`,
`source`) ทั่วทุก split ไปแล้วโดยประกาศชัดว่า *"ยังไม่มีการเปิดค่า target หรือ feature รายแถว"* —
EDA จึงเดินตามเส้นเดิมได้ แต่ห้ามข้าม

### 1.1 สิ่งที่ต้องทำก่อนเริ่ม EDA (governance)

1. เพิ่มแถวใน change log ข้อ 1.10: class = **Clarification**, เปลี่ยน visibility ของ
   *Row-level target, feature EDA และ feature-target analysis ของ v3* จาก `NOT_OPENED` เป็น
   **`OPENED_ZONE_A_ONLY_FOR_DATA_AUDIT`** พร้อมวันที่และเหตุผล
2. คง `S2_SEALED` = `SEALED_NEVER_OPENED` ไว้เหมือนเดิม — ทุก script ต้องมี assert ว่า
   `trade_date < 2025-08-26` ก่อนอ่านค่าใด ๆ นอกเหนือจากการนับวัน

   > **แก้ `2026-09-02` (leak remediation, protocol ข้อ 3.9).** ข้อนี้เคยเป็น
   > *ธรรมเนียมที่แต่ละ script ต้องจำเอง* และ `eda/common.py` ยังมีพารามิเตอร์
   > `seal=True/False` ให้ปิดได้ ตอนนี้:
   >
   > - `load_10m` / `load_labels` **ไม่มีพารามิเตอร์ `seal` แล้ว** — ไม่มีวิธีเขียน
   >   คำสั่งที่แปลว่า "เอา sealed row มาด้วย"
   > - ขอบเขตถูกส่งเป็น `filters=` เข้า Parquet scan และ I1–I3 ชี้ไปที่
   >   point-in-time snapshot ที่ row group ไม่คร่อม boundary · sealed row จึงถูก
   >   prune ทิ้ง ไม่ใช่ decode แล้วค่อยทิ้ง
   > - `load_ca_ledger` ตัด corporate-action event ที่ `event_date > 2025-08-25`
   >   (12 จาก 88 event) และ withhold `adjusted_price_parity` ซึ่งคำนวณคร่อม window
   >   — **นี่คือช่องที่แผนเดิมมองข้าม** ledger เป็น JSON ไม่ใช่ตารางรายวัน จึงไม่เข้า
   >   กฎ `trade_date` แต่การมี XD ในหน้าต่างที่ seal ก็เป็นข้อมูลของหน้าต่างนั้น
   > - การนับ `trade_date` อย่างเดียวยังข้าม boundary ได้เหมือนเดิม
     (`raw_trading_day_count`)
3. ทุก script ของ EDA เขียนผลลง `reports/task3/v3/eda/` และบันทึก input hash — ผล EDA ที่ไม่มี
   hash ของ I1–I5 กำกับ ใช้อ้างใน freeze record ไม่ได้

## 2. ลำดับเทียบกับ Phase 5 (implementation)

ข้อ 4.1 บังคับว่ามี **builder เดียว** และห้ามมี code path ที่สองสำหรับสร้าง feature หรือ $L_{s,t}$
แผนนี้จึงถูกแบ่งตามว่า *ต้องมี builder ก่อนหรือไม่*:

| Phase | กลุ่ม | ต้องมี builder? | ทำเมื่อไร |
|---|---|---|---|
| **EDA-1** | G0 Contract · G1 Cutoff mechanics · G2 Label/basis | ไม่ — อ่าน Parquet ตรง ๆ ได้ | **ก่อน** Phase 5 |
| **EDA-2** | G3 Target distribution (Zone A) | ไม่ — ต้องการแค่ $L$ กับ $P$ | **ก่อน** Phase 5 |
| **EDA-3** | G4 Feature feasibility | **ใช่** — feature ต้องมาจาก builder ตัวจริง | **ระหว่าง** Phase 5 · เป็น acceptance test ของ builder |
| **EDA-4** | G5 Slice sizing | **ใช่** | หลัง builder เสร็จ ก่อนรัน `C00` |

**ตอบคำถามตรง ๆ:** ไม่ต้องหยุดโปรเจกต์ไปทำ EDA เต็มรูปแบบก่อน Phase 5 · EDA-1/EDA-2 ทำก่อน
(2–3 วัน) เพราะมันอาจ**แก้ fold table และ circuit breaker** ซึ่งเป็น scientific change ที่แก้
หลังเขียนโค้ดแล้วแพงกว่ามาก · EDA-3/EDA-4 เป็นส่วนหนึ่งของ Phase 5 อยู่แล้ว

---

## 3. G0 — Contract verification · Zone: ทุก split (metadata) · ก่อน Phase 5

| ID | ตรวจอะไร | ค่าที่ protocol อ้าง | ถ้าไม่ตรง |
|---|---|---|---|
| `E0.1` | SHA-256 ของ I1–I5 | ข้อ 3.1 | หยุดทันที — snapshot ไม่ตรง contract (ข้อ 1.4) |
| `E0.2` | primary key `(symbol, interval, timestamp)` unique · grid `HH:00/10/20/30/40/50` (A2) · OHLC invariant (A3) | ข้อ 4.3 | A3 fail = integrity incident ข้อ 1.6 ไม่ใช่ drop เงียบ ๆ |
| `E0.3` | session taxonomy **4 ค่า** ต่อ symbol · `intermission` มี `bar_end = 14:00` เท่านั้น · จำนวน `closing_label` | KBANK: 36,423 / 30,686 / 584 / 2,269 (full range) · **[DONE]** ADVANC โครงสร้างเหมือนกันทุกประการ (4 ค่า, `intermission` ทุกแถว `bar_end=14:00`) — วัดบน `S0∪S1` เท่านั้น ตัวเลขเต็มดู `eda/output/g0_contract.json` | ผ่าน — ไม่ต้อง revisit ข้อ 4.11 |
| `E0.4` | eligibility reconciliation raw → final ตาม E1/E2/E3 | 10m: 2,277 / 2,280 · Silver: 907 / 910 · `S1`: 1,124 / 1,124 · `S2`: 242 / 242 | จำนวนแถวเปลี่ยนโดยไม่มีบรรทัดอธิบาย = ผิดข้อ 3.6 |
| `E0.5` | `calendar_authority` — นับวัน `CALENDAR_DERIVED` **ที่อยู่ใน `S1`** (`2021-01-04` → `2021-12-30`) | **[DONE]** 241 วัน ทั้ง ADVANC และ KBANK | บันทึกแล้ว — เติมเข้า split registry artifact ข้อ 3.10 ได้ |

> `E0.3` และ `E0.5` สำคัญกว่าที่เห็น: ตัวเลข session ทั้งหมดใน protocol เป็นของ **KBANK อย่างเดียว**
> แต่กฎถูกเขียนราวกับใช้ได้ทั้งสอง symbol

## 4. G1 — Cutoff & forecast-origin mechanics · Zone: ทุก split (metadata) · ก่อน Phase 5

**กลุ่มนี้มีความเสี่ยงสูงสุดต่อ fold table** — ถ้าผลไม่ตรง ข้อ 6.3 ต้องแก้ทั้งตาราง

| ID | ตรวจอะไร | ค่าที่ protocol อ้าง | ผลกระทบถ้าไม่ตรง |
|---|---|---|---|
| `E1.1` | **changepoint scan ของ bars-per-day** ตลอด `2017`→`2026` ต่อ symbol — `2024-03-25` เป็น break **เดียว** จริงหรือไม่ | ข้อ 2.2 pred spec: 29.9 → 33.0 แท่ง/วัน · แท่งบ่ายแรก `14:20` → `13:50` | **ถ้ามี break ที่สอง** (เช่นยุคโควิด) → fold table ข้อ 6.3 ที่ผูก $V_1/V_2/V_3$ กับวันนี้ผิดทั้งหมด และ `H-R2` เปลี่ยนความหมาย |
| `E1.2` | modal bars ก่อน cutoff **ต่อ regime ต่อ symbol** และเกณฑ์ 80% | A: 25 → 20 · B: 28 → 23 | เกณฑ์ที่ผิดทำให้ circuit breaker ข้อ 4.5 ยิงทุกวันหรือไม่ยิงเลย |
| `E1.3` | รายชื่อวันที่ปิดก่อน `scheduled_close` จาก $\operatorname{observed\_session\_close}(t)$ · แยกจาก `DATA_INCOMPLETE` | 2 วัน (`2021-03-31`, `2025-03-28`) เทียบ 15 วันที่แท่ง ≤ 28 · ทั้งสองไม่มีประกาศล่วงหน้า จึงเป็น `SHORT_SESSION_UNSCHEDULED` → **E4** | ถ้ามีมากกว่านี้มาก → จำนวนวันที่ถูกตัดด้วย E4 สูงขึ้น กระทบ fold table ข้อ 6.3 และ G1 gate ข้อ 7.1 (2) สำคัญขึ้น |
| `E1.4` | **distribution ของ `L_lag_bars`** — แท่ง `15:40` หายบ่อยแค่ไหน · กี่วันเกิน cap 6 แท่ง | **[DONE]** `L_lag_bars > 0` เกิดแค่ 0.05% ของวัน (ทั้งสอง symbol) · **ไม่มีวันไหนเกิน cap 6 แท่งเลย** | ผ่าน — horizon จริงยังคง 45–50 นาทีเกือบทุกวันตามที่ข้อ 2.1 อ้าง `f0c_L_lag_bars` ไม่ใช่ feature สำคัญ |
| `E1.5` | **missing-bar map** — heatmap `time-of-day × ปี` ว่าช่องเวลาไหนหายเป็นระบบ | **[DONE]** missing rate เฉลี่ย 0.31% ทั้งสอง symbol · **ช่อง `14:30` หายเป็นระบบ 4.1–4.4%** (~10 เท่าของช่องอื่น) เพราะต่อจากแท่ง intermission `14:00` | ยืนยันเป็น broker/reopen-lag limitation เชิงระบบ — บันทึกเป็น known limitation ตามข้อเสนอ ไม่ใช่ NaN สุ่ม |
| `E1.6` | ยืนยันว่าไม่มี bar ที่ `bar_end > c_t` รอดเข้ามาเมื่อกรองด้วย `bar_end` (ไม่ใช่ `timestamp`) | ข้อ 4.2 ขั้น 4 | เป็นการ dry-run ของ `T10-G1` ก่อนเขียน gate จริง |

## 5. G2 — Label, basis & corporate action · Zone: A + count ใน B · ก่อน Phase 5

| ID | ตรวจอะไร | ค่าที่ protocol อ้าง | สถานะ |
|---|---|---|---|
| `E2.1` | **rerun G4** — close ของแท่ง `closing_label` เทียบ official close ต่อ symbol ต่อยุค | 100.0% (SETSMART, n=1,363) · 99.9% (Yahoo) | pred spec ข้อ 7.1 บังคับ rerun ทุก data refresh · **ต่ำกว่า 99% = target definition ข้อ 4 ใช้ไม่ได้** · ทำได้ทั้ง Zone A/B เพราะเป็น aggregate ที่ไม่เปิดค่ารายแถว |
| `E2.2` | label join coverage · ขอบ `label_source` = `2021-01-04` พอดี | ข้อ 3.7 | ขอบเลื่อนแม้วันเดียว = Gold/Silver split ผิด |
| `E2.3` | `adjusted_price_parity` ของ I4 (raw = adjusted, 1,369 แถว) | ข้อ 3.3 ข้อ 5 | ยืนยันว่า **ไม่มี split/rights** จึงไม่ต้อง multiplicative adjustment |
| `E2.4` | **จำนวนวัน `XD_UNKNOWN`** ต่อ symbol ต่อ split | **[DONE]** 12 เหตุการณ์/symbol ทั้งหมด (10 อยู่ใน `S0∪S1`) — รายชื่อวันเต็มใน `eda/output/g2_label_basis.json` | ปิด BLOCKING ของข้อ 5 แล้ว — 10/12 เหตุการณ์ (ปี 2022–2026) มี candidate amount จาก third-party source (stockanalysis.com, offset 1 business day จาก official XD date แบบ consistent) รอ owner verify ก่อน patch เข้า I4 · เหตุการณ์ปี 2021 (2 ต่อ symbol) ยังหาไม่ได้ · **[STALE `2026-09-02`]** วัดก่อนกฎยุบป้าย benefit sign (ข้อ 3.3 กฎที่ 7) — หลังกฎใหม่ `XD_UNKNOWN` = 0 วัน และ `f0c_ca_window_open` prevalence = 0% |
| `E2.5` | **prevalence ของ `f0c_ca_window_open`** (หน้าต่าง **61 วัน** รอบ `XD_UNKNOWN`) | **[DONE]** สูตรจริงคือ causal window ย้อนหลัง (`t-60..t`) ไม่ใช่สมมาตร — วัดได้ **27.2% (ADVANC) / 27.8% (KBANK)** ของ `S0∪S1` | **เกินเพดาน imputation 20% ข้อ 5.12 จริง** ตามที่กังวลไว้ — ถ้า patch dividend amount 10/12 เหตุการณ์สำเร็จ prevalence จะลดเหลือ ~6% ทั้งสอง symbol (คำนวณแล้ว) ต้องตัดสินใจก่อนเข้า Phase 5 · **[STALE `2026-09-02`]** วัดก่อนกฎยุบป้าย benefit sign (ข้อ 3.3 กฎที่ 7) — หลังกฎใหม่ `XD_UNKNOWN` = 0 วัน และ `f0c_ca_window_open` prevalence = 0% |
| `E2.6` | XD event count แยก `XD_OFFICIAL` (≥`2021-02-19`) เทียบ `XD_UNVERIFIED` | 48 + 40 = 88 events | เป็น mandatory slice ข้อ 8.4 |

> `E2.4`+`E2.5` คือคู่ที่ผมคิดว่ามีโอกาสพลิกมากที่สุดในแผนนี้ — ถ้า `f0c_ca_window_open` prevalence
> สูง feature family ที่พึ่ง overnight return แทบใช้งานไม่ได้ และต้องกลับไปทบทวนข้อ 5.4 ก่อน freeze
> ไม่ใช่หลังจากเทรนแล้ว

## 6. G3 — Target distribution · **Zone A เท่านั้น** · ก่อน Phase 5

ทุกข้อในกลุ่มนี้รันบน `S0` + prefix 612 วัน **เท่านั้น** · script ต้อง assert
`trade_date <= 2023-07-13` ก่อนคำนวณอะไรก็ตามที่แตะ $P_{s,t}$

| ID | ตรวจอะไร | ทำไมต้องรู้ |
|---|---|---|
| `E3.1` | distribution ของ $y_{s,t}=P_{s,t}-L_{s,t}$ — mean, sd, skew, kurtosis, **สัดส่วนวัน $y=0$** แยก symbol/regime/era | prior evidence อ้าง zero-gap 37.5%/35.6% · ถ้าจริง หนึ่งในสามของวันคือวันที่ baseline ชนะโดยอัตโนมัติ และเพดานของ $R^2_{OS}$ ต่ำกว่าที่คิด |
| `E3.2` | $|y|$ ในหน่วย tick · tick-band mix ของ Zone A | ตรวจข้ออ้างข้อ 5.1 ว่า RMSE baseline ≈ 1 tick · ยืนยันมติ "ไม่ snap" ด้วยข้อมูลที่ reproduce เองได้ |
| `E3.3` | autocorrelation ของ $g_d=\ln(P_d/L_d)$ (lag 1–22) | เป็นเหตุผลตั้งต้นของ family `F1h` ทั้งสามตัว **และ**เป็นที่มาของ $E=22$ ข้อ 6.6 · ถ้า ACF = 0 ทุก lag ต้องบันทึกว่า `F1h` เป็น hypothesis ที่ prior หลักฐานอ่อน (ไม่ใช่ตัดออก — ตัดหลังเห็น validation ไม่ได้ แต่ตัดตอนนี้ยังได้) |
| `E3.4` | heteroskedasticity: $\operatorname{sd}(y)$ เทียบระดับราคา และเทียบ intraday RV | loss เป็น squared **บาท** (ข้อ 4.6) ราคา KBANK/ADVANC ขึ้นมาอยู่ 253/361 · ถ้า $\operatorname{sd}(y)$ โตตามราคา แถวยุคหลังครองน้ำหนักของ loss โดยอัตโนมัติ — ต้องรู้ก่อน ไม่ใช่ไปเจอตอนอ่าน residual |
| `E3.5` | $y$ ในวัน `SHORT_SESSION_UNSCHEDULED` / `XD` / `L_lag_bars>0` ที่อยู่ใน Zone A | ยืนยันคำเตือนข้อ 3.1 pred spec · ตั้งแต่ `2026-09-02` วัน `SHORT_SESSION_UNSCHEDULED` ถูกตัดด้วย E4 slice นี้จึงเป็นการยืนยัน**ว่าตัดถูก** ไม่ใช่ diagnostic ของแถวที่ยังให้คะแนน |

## 7. G4 — Feature feasibility · Zone A (ค่า) + Zone B (นับ) · ระหว่าง Phase 5

**ต้องรันผ่าน builder ตัวจริงเท่านั้น** (ข้อ 4.1) — ถือเป็น acceptance test ของ builder

| ID | ตรวจอะไร | เกณฑ์ตัดสิน |
|---|---|---|
| `E4.1` | **NaN / imputation rate ต่อ feature ต่อ split** ทั้ง 45 ตัว | ข้อ 5.12: เกิน **20%** ใน split ใด = data-quality finding ที่ต้องรายงาน · นับได้ใน Zone B โดยไม่ดูค่า |
| `E4.2` | `effective_start(s)` = วันทำการที่ 62 นับจาก universe start · เทียบกับ $W=61$ | ต้องเขียนลง `warmup_days` ของ split registry (ข้อ 3.10, 5.11) |
| `E4.3` | **collinearity / rank** ของ `FS1`–`FS3` บน Zone A: condition number, VIF, exact linear dependency | `f1_rv_ratio` = `f1_rv_6b`/`f0_rv_intraday`, `f2_rel_ret_intraday` = `f0_ret_open_L` − peer, `f2_resid_intraday` = `f0_ret_open_L` − β·peer — **สามตัวนี้เป็นฟังก์ชันของตัวอื่นโดยพีชคณิต** · กระทบ `B2_OLS_F0` (ต้องพึ่ง pseudoinverse จริงหรือไม่) และความหมายของ Ridge `alpha=10` |
| `E4.4` | scale/extreme profile ต่อ feature (Zone A) | ข้อ 4.7 ห้าม winsorize — ต้องรู้ว่า extreme หน้าตาอย่างไรก่อนป้อน `MLPRegressor`/`SVR` ที่ไวต่อ scale |
| `E4.5` | **F3 feasibility** — ทุกวันมี return ≥ 19 ตัวจริงหรือไม่ (window 16 bar) | ข้อ 5.10 อ้างว่า circuit breaker รับประกัน ≥ 20 bar · ถ้าไม่จริงในบางวัน ต้องมี branch ซึ่งข้อ 5.10 บอกว่าไม่ควรมี |
| `E4.6` | **F2 peer alignment** — `BBL`/`KTB` มีวันทำการตรงกับ `KBANK` ครบ 1,366 วันยุค Gold หรือไม่ · นับ peer overnight $|\text{ret}|>3\%$ (proxy วัน peer-XD) | ข้อ 5.11 อ้างว่าครบไม่ขาดแม้วันเดียว — **ยังไม่ verify** · ข้อ 5.4 บังคับให้มี diagnostic นี้ · ทำได้ก็ต่อเมื่อ I6/I7 ถูกรับเข้าข้อ 3.1 (ยัง `BLOCKED` ข้อ 5.14) |
| `E4.7` | dry-run `T10-G2` — FULL เทียบ TRUNCATED บน 200 วันสุ่ม/symbol | ข้อ 10.1 (3) · เจอ leak ตอนนี้ถูกกว่าเจอตอนรัน `C19` |

## 8. G5 — Slice sizing · Zone B (นับล้วน) · หลัง builder เสร็จ

นับ N ของทุก mandatory slice ในข้อ 8.4 บน OOF 510 วัน **โดยไม่ดูค่า error ใด ๆ**

| Slice | ทำไมต้องนับก่อน |
|---|---|
| `SHORT_SESSION`, `DATA_INCOMPLETE`, `XD_*`, ceiling/floor | ถ้า N = 2–3 slice นั้นรายงานได้แต่ **สรุปอะไรไม่ได้** — ต้องเขียนข้อจำกัดนี้ไว้ล่วงหน้า ไม่ใช่ค่อยแก้ตัวตอนรายงาน |
| `L_lag_bars = 0` เทียบ `> 0` | ถ้าฝั่ง `>0` เกือบว่าง `f0c_L_lag_bars` แทบไม่มีข้อมูล |
| tick band (จาก $L$) | ข้อ 8.3 ห้ามเฉลี่ยข้าม band — ต้องรู้ว่าแต่ละ band มีกี่วันใน OOF |
| `CALENDAR_DERIVED` / `feature_history_tier = MIXED` | ข้อ 6.9 อ้างว่า `MIXED` ไม่แตะ OOF เลย — ยืนยันด้วยการนับ |
| regime A/B ต่อ fold | ต้องได้ 171 / 170 / 171 พอดีตามข้อ 6.3 |
| fallback layer ต่อ fit block | ข้อ 4.9 บังคับรายงานความต่าง training/evaluation population |

---

## 9. Deliverables

| Artifact | เนื้อหา | ไปปลดล็อกอะไร |
|---|---|---|
| `reports/task3/v3/eda/EDA_REPORT.md` | ผล G0–G5 ทุกข้อ พร้อม input hash | ข้อ 1.8 — เปลี่ยน prior evidence จาก `SEEN_UNVERIFIED` เป็น reproduced |
| ค่าที่เติมลง split registry (ข้อ 3.10) | `warmup_days`, `xd_unknown_days`, modal bars/threshold, `excluded_dates[]`, `counts` | ข้อ 1.4 แถว `Split/fold registry`: `DEFINED_NOT_BUILT` → pinned |
| change log entries (ข้อ 1.10) | visibility change + ทุกตัวเลขที่ไม่ตรงกับที่ protocol อ้าง | ข้อ 1.5 freeze gate |
| decision memo | ข้อเสนอแก้ข้อ 5.14 (I6/I7), ข้อ 5.4 (XD_UNKNOWN), และ fold table ถ้า `E1.1` พลิก | owner approval |

## 10. เส้นที่ห้ามข้าม — สรุปสั้น

1. ห้ามอ่านค่าใด ๆ ของ `S2_SEALED` `2025-08-26` → `2026-08-25` — assert ในทุก script
2. ห้ามดู $y_{s,t}$ หรือความสัมพันธ์ feature–target บน OOF 510 วัน (Zone B)
3. ห้ามใช้ผล EDA เลือก/ตัด feature โดยอ้างว่า "มันไม่มีสัญญาณ" — ตัดได้เฉพาะเหตุผล
   **data quality / computability** และต้องบันทึกก่อน freeze (ข้อ 5.2 `L7`, ข้อ 2.10)
4. ห้ามใช้ผล EDA เปลี่ยน model registry ข้อ 11.1 หรือ hyperparameter
5. ทุกอย่างที่แตะค่า feature ต้องผ่าน builder ตัวเดียวกับที่ production ใช้ (ข้อ 4.1)

## 11. สรุปเวลาโดยประมาณ

| Phase | ขอบเขต | เวลา | บล็อกอะไรอยู่ |
|---|---|---|---|
| EDA-1 + EDA-2 | G0–G3 | ~2–3 วัน | ปลดล็อก freeze gate ข้อ 1.5 บางข้อ · อาจแก้ fold table |
| Phase 5 (builder) | implementation | — | ต้องมี G0–G2 ก่อน มิฉะนั้นเสี่ยงเขียนโค้ดบนสมมติฐานที่ผิด |
| EDA-3 + EDA-4 | G4–G5 | ~1–2 วัน | acceptance ของ builder ก่อนรัน `C00` |
