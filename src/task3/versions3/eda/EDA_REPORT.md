---
plan: docs/04_eda_audit_plan_task3_v3.md
scope: EDA-1 + EDA-2 (G0-G3) — ก่อน Phase 5, ไม่ต้องมี builder
status: EDA-1 + EDA-2 (G0–G3) CLOSED 2026-09-01 — เข้า change log ข้อ 1.10 แล้ว (`docs/03_protocol_task3_v3.md`) · เหลือ 2 open items รอ owner (ดูส่วน 4)
generated_by: src/task3/versions3/eda/run_all.py
---

# Task 3 v3 — EDA-1 + EDA-2 Report (G0–G3)

## 0. ขอบเขตและกติกาที่บังคับใช้จริง

- **Seal compliance (แก้ `2026-09-02` — rerun ทั้งชุดหลัง leak remediation):** ทุก loader ใน
  `common.py` ตัด `trade_date` ที่ `> 2025-08-25` (`S1_GOLD_DEV` วันสุดท้าย) โดยส่งขอบเขตเป็น
  `filters=` เข้า Parquet scan และ I1–I3 ชี้ไปที่ point-in-time snapshot ที่ row group
  ไม่คร่อม boundary — sealed row จึงถูก prune ไม่ใช่ decode แล้วค่อยทิ้ง · **พารามิเตอร์
  `seal` ถูกลบออกจาก loader ทั้งหมด** ไม่มีวิธีเขียนคำสั่งที่แปลว่า "เอา sealed row มาด้วย" ·
  `load_ca_ledger` ตัด corporate-action event ที่ `event_date > 2025-08-25` (12 จาก 88) และ
  withhold `adjusted_price_parity` ซึ่งคำนวณคร่อม window · การนับ `trade_date` ล้วน ๆ ผ่าน
  `raw_trading_day_count()` / narrow pyarrow column read ยังข้าม boundary ได้ (อนุญาตตามข้อ
  1.1 (2) ของแผน)

  > **รายงานฉบับ `2026-09-01` ใช้ ledger ทั้งก้อน** ซึ่งมี event ถึง `2026-08-20` และใช้บล็อก
  > `adjusted_price_parity` ที่เทียบ 1,369 แถวคร่อมหน้าต่างที่ seal · ข้อ 10 และ 11 ด้านล่าง
  > แก้ตามนั้นแล้ว ตัวเลขอื่นไม่กระทบ — `f0c_ca_window_open` prevalence และ `XD_UNKNOWN`
  > ใน `S0∪S1` เท่าเดิมทุกตัว เพราะทั้งสองกรองที่ `S1_END` อยู่แล้ว
- **Cutoff:** $c_t$ ในรายงานฉบับนี้มาจาก session-schedule registry ตาม protocol ข้อ 4.2
  ที่แก้เมื่อ `2026-09-02` ไม่ใช่จาก $\max(\operatorname{bar\_end})$ ของวันนั้นอีกต่อไป
- ผลลัพธ์นี้จึงครอบคลุม **G0–G2 บน `S0∪S1` เท่านั้น** (ไม่ใช่ full 2017–2026 ตามที่ E1.1/E1.5
  ของแผนต้องการเป๊ะ) — เป็นข้อจำกัดที่ตั้งใจเพื่อไม่เสี่ยงเปิด seal โดยไม่ตั้งใจ ไม่ใช่ข้อจำกัดทางเทคนิค
- **G3 บังคับ Zone A เท่านั้น** (`S0` + `S1` prefix ถึง `2023-07-13`) — ตรวจแล้วด้วย `assert` ในโค้ด
- **G4/G5 ไม่ได้ทำ** — ต้องมี builder ก่อน (ตามแผนเอง อยู่ใน EDA-3/EDA-4 หลัง Phase 5)
- โค้ดทั้งหมด: `src/task3/versions3/eda/{common,g0_contract,g1_cutoff_mechanics,g2_label_basis,g3_target_distribution,run_all}.py`
- ผลดิบ (JSON + parquet): `src/task3/versions3/eda/output/` · กราฟ: `src/task3/versions3/eda/figures/`

---

## 1. สรุปการค้นพบ — เรียงตามความสำคัญ

### 🔴 ต้องตัดสินใจก่อน freeze

1. **`f0c_ca_window_open` prevalence = 27.2% (ADVANC) / 27.8% (KBANK)** (`E2.5`, แก้ไขแล้ว — ดูหมายเหตุ) —
   ใน `S0∪S1` **เกินเพดาน imputation 20% ของข้อ 5.12 อยู่แล้ว ก่อนรวม NaN จากสาเหตุอื่นด้วยซ้ำ**
   feature family ที่พึ่ง overnight return (`f0_ret_prev_open` และลูกทุกตัว) มีปัญหาจริงตามที่แผน
   กังวลไว้ในหมายเหตุท้าย G2 — **ต้องตัดสินใจก่อนเข้า Phase 5**
   > แก้ไข: รอบแรกคำนวณด้วยหน้าต่างสมมาตร ±30 วันปฏิทิน ได้ 19% ซึ่งผิดสูตร — สูตรจริงในทะเบียน feature
   > (`docs/03a` บรรทัด 177) คือ `int(any(xd_unknown[t-60:t]))` เป็น **causal window ย้อนหลัง 60 วันทำการ
   > + วันปัจจุบัน (61 วัน)** ไม่ใช่สมมาตร — คำนวณใหม่ตามสูตรจริงแล้วได้ 27.2%/27.8% ตามนี้
   >
   > **อัปเดตหลัง investigate ต้นตอ (2026-09-01):** ไปหาจำนวนเงินปันผลของ 12 เหตุการณ์ `XD_UNKNOWN`/symbol
   > จากแหล่งภายนอกแล้ว — ดูรายละเอียดเต็มในส่วน 1.5 ด้านล่าง สรุปสั้น: **หาเจอ candidate 10/12
   > เหตุการณ์ต่อ symbol** (ปี 2022–2026) จาก third-party source ที่ไม่ใช่ SET โดยตรง (เว็บ set.or.th
   > เป็น JS SPA, WebFetch/browser เข้าไม่ได้) **ยังไม่ยืนยันกับ SET อย่างเป็นทางการ** ถ้ายืนยันแล้ว
   > apply patch ได้จริง prevalence จะลดจาก 27% เหลือ **~6%** (คำนวณแล้ว, ต่ำกว่าเพดาน 20%) — เหตุการณ์
   > ปี 2021 (2 ต่อ symbol) ยังหาไม่เจอจากแหล่งที่มี ต้องหาต่อหรือยอมรับเป็น residual limitation

2. **Circuit breaker regime A พลาด 1 วัน:** protocol อ้างว่า regime A มีวัน fail เกณฑ์ 80% เพียง
   `2022-04-18` (1 วัน) แต่ EDA พบ **2 วัน** — เพิ่ม `2021-04-01` ทั้งสอง symbol (`E1.2`) และวันนี้
   หนักกว่า `2022-04-18` มาก: **มีเพียง 1 raw bar ทั้งวัน และ 0 bar ผ่าน availability gate ก่อน
   cutoff เลย** (`n_bars_before_cutoff = 0`) ขณะที่ `2022-04-18` ยังมี 16/20 bar ผ่าน · เป็น broker/feed
   outage ที่กระทบทั้งสอง symbol พร้อมกัน ไม่ใช่เหตุการณ์เฉพาะหุ้น — ต้องอัปเดตตาราง E1.2 ในโปรโตคอล
   และตรวจว่า fallback ladder ชั้น 2/3 (ข้อ 4.5) รองรับกรณี 0-bar ได้จริง

3. **F1h autocorrelation อ่อนกว่าที่ hypothesis ต้องการ** (`E3.3`) — จาก 22 lag มีเพียง 3 lag
   (ADVANC) / 4 lag (KBANK) ที่เกิน 95% CI ซึ่งใกล้เคียงอัตรา false-positive จากสุ่ม (~1.1/22 ที่ 5%)
   ไม่มี pattern ของ decay ที่ชัดเจนแบบ momentum จริง — ตามกฎข้อ 2.10/plan E3.3 ต้องบันทึกว่า `F1h`
   เป็น hypothesis ที่ **prior evidence อ่อน** ก่อนเข้า Phase 5 (ยังไม่ตัดออก แต่ต้องตั้งความคาดหวังต่ำ)

### 🟡 ยืนยันตัวเลขที่ protocol อ้าง (reproduced)

4. **Zero-gap rate reproduce ได้ตรงเมื่อจับคู่ population ให้ถูก** (`E3.1`) — protocol อ้าง 37.5%
   (KBANK) / 35.6% (ADVANC) จากยุค Gold ล้วน · EDA บน `Gold_S1_prefix` (n=611, era เดียวกัน) ได้
   **37.15% (KBANK) / 34.37% (ADVANC)** ใกล้กันมาก ยืนยันตัวเลขเดิม แต่ตัวเลข "all Zone A" รวม
   Silver จะต่ำกว่า (30.5–31.5%) เพราะ Silver (Yahoo daily) มี zero-gap ต่ำกว่า Gold
   (27.7–27.9% vs 34–37%) — เป็นหลักฐานเชิงปริมาณเพิ่มเติมว่า label source เป็น confound จริง
   ตามที่ข้อ 3.7 เตือนไว้

5. **E0.4 reconciliation ตรงกับ protocol ทุกตัวเลข** — `S0` raw 908/911 (ADVANC/KBANK) ลดเหลือ
   eligible 907/910 พอดี 1 วันตามการตัด `2017-05-05` (no-label day) ที่ protocol อ้างไว้ · `S1`
   1,124/1,124 ไม่มีการตัดเพิ่ม · `S2` 242/242 (นับผ่าน trade_date-only read เท่านั้น ไม่แตะค่าอื่น) ·
   `label_no_feature_count` 156 (ADVANC) / 153 (KBANK) ตรงเป๊ะ

6. **E0.3 session taxonomy ของ ADVANC วัดได้ครั้งแรก** (ก่อนหน้านี้ protocol มีแต่ตัวเลข KBANK) —
   โครงสร้างเหมือนกัน 4 ค่า, `intermission` มี `bar_end=14:00` ทุกแถวจริงทั้งสอง symbol

7. **E1.3 วันปิดเร็วตรงเป๊ะ — และตอนนี้เป็น exclusion ไม่ใช่ flag** — พบ 2 วันตรงกับที่
   protocol อ้าง: `2021-03-31` (regime A, จบ 15:40) และ `2025-03-28` (regime B, จบ 14:10)
   ทั้งสอง symbol ไม่มีวันอื่นปิดก่อน `16:30` เลย · ทั้งสองวัน **ไม่มีประกาศล่วงหน้า** ใน
   session-schedule registry จึงเป็น `SHORT_SESSION_UNSCHEDULED` → ตัดด้วย **E4**
   (protocol ข้อ 3.6) และตกไป fallback ชั้น 3 · S1 eligible ต่อ symbol 1,123 → **1,121**
   · `2021-03-31` เป็นเคสที่อธิบายว่าทำไมต้อง fail closed แบบ explicit: lag เพียง 1 แท่ง
   ซึ่งอยู่ในเพดาน 6 แท่ง ถ้าปล่อยให้ ladder จัดการเอง วันนั้นจะผ่านทุก gate
   ขณะที่ forecast origin ถืออยู่คือราคาปิด

8. **E2.1 closing_label vs official close** — SETSMART (Gold) 100.0% match ทั้งสอง symbol ตรงกับ
   protocol เป๊ะ · Yahoo (Silver): ADVANC 100.0%, **KBANK 99.89%** (1 mismatch พบแล้ว: `2017-09-18`
   closing_label=216.00 vs official=214.00 ต่างกัน 2 บาท) — ใกล้เคียงตัวเลข 99.9% ที่ protocol อ้าง
   และตอนนี้รู้วันที่ชัดเจนแล้ว

9. **E2.2 label_source boundary สะอาด** — สลับจาก `yahoo_chart` เป็น `setsmart_eod` พอดีวันที่
   `2021-01-04` ไม่มี off-by-one ทั้งสอง symbol

10. **E2.3 adjusted_price_parity — `WITHHELD_UNTIL_SEAL_OPENS`** (แก้ `2026-09-02`) ·
    ฉบับ `2026-09-01` รายงาน PASS จาก ledger (1,369 แถว raw=adjusted ทั้งสอง symbol) แต่
    1,369 แถว/symbol = `S1` (1,124) + หน้าต่างที่ seal (242) บวกเศษ · **verdict นั้นจึงเป็น
    ข้อความเกี่ยวกับแถวใน `S2_SEALED`** ตอนนี้ loader withhold บล็อกนี้จนกว่าจะเปิด seal
    ตามข้อ 3.9 · ผลที่ตามมา: **ข้ออ้าง "ไม่มี split/rights ใน window" ยังไม่มีหลักฐานที่
    อ่านได้ก่อน freeze** — ต้อง re-derive จากเฉพาะช่วง `S0∪S1` หรือรอเปิด sealed window
    (open item เพิ่ม, ดูส่วน 4)

11. **E2.6 XD event count — นับเฉพาะหน้าต่างที่มองเห็นได้** (แก้ `2026-09-02`) · ledger ทั้งก้อน
    มี 88 event (48 official + 40 unverified) ตรงกับ protocol แต่ 12 event มี `event_date`
    หลัง `2025-08-25` · การมีอยู่และวันที่ของ XD ในหน้าต่างที่ seal เป็นข้อมูลราย row ของ
    หน้าต่างนั้น จึงถูกตัดออก · **นับได้ตอนนี้: 40 official + 36 unverified = 76** ·
    diagnostic เดิมยังอยู่แต่ตัวเลขเปลี่ยน: yahoo event **20/36** รายการมีวันที่ตกอยู่ใน
    "official era" (≥`2021-02-19`) ซ้อนทับกับช่วงที่ควรใช้ `benefit_sign` เป็นหลัก —
    ควรชี้แจงใน protocol ว่า yahoo event ที่ซ้อนทับนี้ตีความอย่างไร (ยืนยันซ้ำ หรือ conflict)
    · ตัวเลข 88 ยังใช้อ้างอิงได้ในฐานะ *ขนาดของ ledger* แต่ **ไม่ใช่** ตัวเลขที่เทียบได้กับ
    การนับก่อน freeze

12. **E1.4/E1.6 clean** — `L_lag_bars > 0` เกิดขึ้นเพียง 0.05% ของวัน ไม่มีวันไหนเกิน cap 6 bar เลย
    (`E1.4`) · dry-run cutoff filter ไม่มี bar หลุดผ่าน `bar_end > c_t` แม้แถวเดียว (`E1.6`, 0/2032
    และ 0/2035 วัน) — ยืนยันตรรกะ cutoff ที่จะใช้ใน builder ถูกต้อง

### 🟢 ปิดค่าที่ "ยังไม่ถูกวัด"

13. **E0.5 CALENDAR_DERIVED ใน S1 ปี 2021 = 241 วัน** ทั้งสอง symbol (ช่วง `2021-01-04` →
    `2021-12-30`, ก่อน official calendar เริ่ม `2022-01-03`) — เดิม protocol ระบุว่า "ยังไม่มีตัวเลข"

14. **E1.1 changepoint** — ไม่พบ break ที่สองในประวัติ (ไม่มีช่วงโควิดหรืออื่นติด top-5 candidate)
    candidate ที่แรงสุดอยู่ที่ `~2024-03-07` และ `~2024-04-22` ซึ่งขนาบ `2024-03-25` แบบสมมาตร
    (สมเหตุสมผลตาม smoothing window 40 วันที่ใช้) — **ไม่มีหลักฐานคัดค้าน** ว่า `2024-03-25` เป็น
    break เดียว แต่วิธีนี้เป็น proxy ไม่ใช่ statistical changepoint test แบบเป็นทางการ

15. **E1.5 missing-bar heatmap** — missing rate เฉลี่ยต่ำมาก (0.31% ทั้งสอง symbol) แต่ **ช่อง
    `14:30` หายเป็นระบบ** (4.4% ADVANC, 4.1% KBANK) สูงกว่าช่องอื่นเกือบ 10 เท่า — สอดคล้องกับการที่
    `14:00` เป็นแท่ง intermission (T2 random open) ทำให้แท่งถัดไปหลังเปิดบ่ายบางครั้งมาไม่ทัน grid
    ควรบันทึกเป็น known limitation เชิงระบบ ไม่ใช่ NaN สุ่ม

16. **E2.4 XD_UNKNOWN นับได้แล้ว** — ต่อ symbol: 32 `is_xd` dates รวม, 12 เป็น `XD_UNKNOWN`
    (ไม่มี amount จับคู่), 10 อยู่ใน `S0∪S1` — รายชื่อวันเต็มอยู่ใน `output/g2_label_basis.json`

17. **E3.2 tick-band mix ใน Zone A** — ADVANC มี 2 band (0.5, 1.0), **KBANK มีถึง 3 band**
    (0.25/0.5/1.0) แม้อยู่ใน Zone A เท่านั้น ยืนยันว่ากฎ "ห้ามเฉลี่ยข้าม tick band" (ข้อ 8.3) มีผลจริง
    แม้ในช่วง training ก็ตาม · RMSE ในหน่วย tick (~1.1–1.2 ที่ band 1.00) ใกล้เคียงตัวเลข 1.10/1.22
    ที่ protocol อ้างจาก validation

18. **E3.4 heteroskedasticity อ่อนแต่มีทิศทางเดียวกับที่กังวล** — corr(|y|, price level) = 0.15
    (ADVANC) / 0.19 (KBANK), corr(|y|, intraday RV) = 0.12 / 0.08 — เป็นบวกอ่อน ๆ ไม่รุนแรง แต่ Zone A
    หยุดที่ `2023-07-13` จึงยังไม่เห็นราคาปัจจุบัน (253/361) เต็มที่ — ผลนี้อาจ**ประเมิน heteroskedasticity
    ต่ำกว่าจริง** ใน OOF ล่าสุด ต้องระวังตอนดู residual จริง

---

## 1.5 Dividend-amount investigation (เติมค่าให้ 12 เหตุการณ์ `XD_UNKNOWN`/symbol)

**เป้าหมาย:** หาจำนวนเงินปันผล (`δ`) ของเหตุการณ์ XD ที่รู้วันที่ (จาก SET official benefit_sign)
แต่ไม่รู้จำนวน เพื่อเติมใน I4 ให้สูตร `ρ_d = ln((P_d+δ_d)/P_{d-1})` (`docs/03a` บรรทัด 117, 157)
คำนวณได้แทนที่จะเป็น `NaN` — **ไม่กระทบ seal** เพราะเป็นข้อเท็จจริงบริษัทในอดีต ไม่ใช่ราคา/target

**สิ่งที่ลองแล้ว:**
1. `set.or.th` (แหล่งที่ ledger เองอ้างไว้เป็น `official_reference`) — ถูก block ที่ระดับ browser
   policy และเป็น JS SPA ที่ `WebFetch` render ไม่ได้ (ได้แค่ shell หน้าเปล่า)
2. `WebSearch` หา mirror อื่น → เจอ `stockanalysis.com/quote/bkk/{SYMBOL}/dividend/` ซึ่งมีตารางวันที่
   + จำนวนเงินให้โดยตรง (server-rendered, `WebFetch` อ่านได้)

**ผลที่ได้ (ยังไม่ verify กับ SET อย่างเป็นทางการ — ใช้เป็น candidate เท่านั้น):**

พบว่าวันที่ของ `stockanalysis.com` เร็วกว่าวันที่ `benefit_sign` ใน ledger แบบ **สม่ำเสมอ 1 วันทำการ**
ทุกเหตุการณ์ที่จับคู่ได้ (เช่น ledger `2022-04-19` ↔ source `2022-04-18`, ledger `2026-03-02` (จันทร์)
↔ source `2026-02-27` (ศุกร์)) — pattern นี้สม่ำเสมอมากพอที่จะเชื่อว่าเป็นเหตุการณ์เดียวกัน ต่างกันแค่
convention การนับวันของสองแหล่ง ไม่ใช่คนละเหตุการณ์:

| Symbol | ledger event_date (`XD_UNKNOWN`) | candidate amount (บาท) | source date |
|---|---|---:|---|
| ADVANC | 2021-02-22 | **ไม่พบ** (source ไม่มีข้อมูลก่อนปี 2022) | — |
| ADVANC | 2021-08-17 | **ไม่พบ** | — |
| ADVANC | 2022-02-21 | 4.24 | 2022-02-18 |
| ADVANC | 2022-08-22 | 3.45 | 2022-08-19 |
| ADVANC | 2023-02-23 | 4.24 | 2023-02-22 |
| ADVANC | 2023-08-21 | 4.00 | 2023-08-19 |
| ADVANC | 2024-02-20 | 4.61 | 2024-02-19 |
| ADVANC | 2024-08-20 | 4.87 | 2024-08-19 |
| ADVANC | 2025-02-21 | 5.74 | 2025-02-20 |
| ADVANC | 2025-08-20 | 6.89 | 2025-08-19 |
| ADVANC | 2026-03-02 | 27.41 | 2026-02-27 |
| ADVANC | 2026-08-20 | 8.69 | 2026-08-19 |
| KBANK | 2021-04-21 | **ไม่พบ** | — |
| KBANK | 2021-09-09 | **ไม่พบ** | — |
| KBANK | 2022-04-19 | 2.75 | 2022-04-18 |
| KBANK | 2022-09-08 | 0.50 | 2022-09-07 |
| KBANK | 2023-04-18 | 3.50 | 2023-04-17 |
| KBANK | 2023-09-14 | 0.50 | 2023-09-13 |
| KBANK | 2024-04-23 | 6.00 | 2024-04-22 |
| KBANK | 2024-09-12 | 1.50 | 2024-09-11 |
| KBANK | 2025-04-18 | 8.00 | 2025-04-17 |
| KBANK | 2025-05-16 | 2.50 | 2025-05-15 |
| KBANK | 2025-09-11 | 2.00 | 2025-09-10 |
| KBANK | 2026-04-22 | 12.00 | 2026-04-21 |

**ผลกระทบที่คำนวณแล้ว (ถ้า patch 10/12 เหตุการณ์นี้เข้า I4):** `f0c_ca_window_open` prevalence
ใน `S0∪S1` ลดจาก 27.2%/27.8% เหลือ **6.0%/6.0%** (ADVANC/KBANK) — ต่ำกว่าเพดาน 20% สบาย ๆ เหตุการณ์
ปี 2021 ที่เหลือ (2 ต่อ symbol) ทำให้ prevalence เหลือ residual 6% แทนที่จะเป็น 0% เพราะ
`stockanalysis.com` ไม่มีข้อมูลก่อนปี 2022 (paywall)

**⚠️ เหตุผลที่ยังไม่ patch เข้า I4 จริง (`data/processed/reconciliation/.../corporate_action_ledger.json`):**

1. I4 เป็น **immutable pinned input** มี SHA-256 ผูกไว้ในข้อ 3.1 — การแก้ค่าต้องผ่าน data snapshot
   policy ข้อ 1.4 (สร้าง snapshot ใหม่ + hash ใหม่ + change log) ไม่ใช่แก้ไฟล์เดิมเงียบ ๆ
2. `stockanalysis.com` **ไม่ใช่แหล่งทางการ** — เป็น third-party aggregator ที่ยังไม่เคย verify
   ความถูกต้องมาก่อน (ต่างจาก `setsmart_historical_trading` และ `yahoo_chart` ที่ ledger เดิมใช้)
   การ offset 1 วันทำการที่สม่ำเสมอเป็นสัญญาณที่ดี แต่ไม่ใช่หลักฐานยืนยัน 100%
3. โปรโตคอลเองเข้มงวดเรื่องนี้อยู่แล้ว (`AMOUNT_UNVERIFIED` แม้แต่ยุค Gold) — การเติมแหล่งใหม่ที่ไม่ผ่าน
   verify เข้าไปแทนตรง ๆ จะขัดกับหลักการเดียวกันที่ทำให้ EDA รอบนี้ตรวจสอบเข้มงวดตั้งแต่แรก

**ข้อเสนอ:** ให้ owner (Big) ยืนยันตัวเลข 10 รายการนี้กับ SET โดยตรงอีกที (เช่น เข้า `set.or.th` ผ่าน
browser ส่วนตัวที่ไม่ติด policy block หรือ SETSMART ที่มี license) ก่อน apply — ใช้เวลาไม่นานเพราะมี
candidate ให้ตรวจทานแล้ว ไม่ต้องเริ่มจากศูนย์

---

## 2. รายละเอียดผลลัพธ์ต่อ ID

ดูตัวเลขเต็มใน `output/g0_contract.json`, `output/g1_cutoff_mechanics.json`,
`output/g2_label_basis.json`, `output/g3_target_distribution.json` และกราฟใน `figures/`:

| ไฟล์ | เนื้อหา |
|---|---|
| `e11_changepoint_{SYM}.png` | bars/day time series + rolling median + candidate breaks |
| `e14_lag_bars_{SYM}.png` | histogram ของ `L_lag_bars` |
| `e15_missing_heatmap_{SYM}.png` | missing-bar rate, time-of-day × ปี |
| `e31_y_dist_{SYM}.png` | histogram ของ $y=P-L$, Zone A |
| `e33_acf_{SYM}.png` | ACF ของ $g=\ln(P/L)$ lag 1–22, Zone A |
| `e34_heteroskedasticity_{SYM}.png` | scatter $|y|$ vs price level และ vs intraday RV |

## 3. สิ่งที่ปิดแล้ว (ทำในรอบนี้)

- [x] เพิ่มแถว change log ข้อ 1.10 ใน `docs/03_protocol_task3_v3.md` — เปิด visibility
  `Row-level target/feature EDA v3` → `OPENED_ZONE_A_ONLY_FOR_DATA_AUDIT` พร้อมอ้างอิงรายงานนี้
- [x] แก้ตาราง circuit breaker ข้อ 4.5 ใน `docs/03_protocol_task3_v3.md` — regime A จาก 1 เป็น 2 วัน
  fail พร้อมหมายเหตุ `2021-04-01` เป็น near-total data outage
- [x] บันทึก `F1h` เป็น hypothesis ที่ prior evidence อ่อน — อยู่ใน finding #3 และ change log แล้ว
- [x] เติมตัวเลขที่ "ยังไม่ถูกวัด" ทั้งหมดใน `docs/04_eda_audit_plan_task3_v3.md` (E0.3, E0.5, E1.4,
  E1.5, E2.4, E2.5) ให้เป็น `[DONE]` พร้อมค่าจริง
- [x] investigate ต้นตอ `f0c_ca_window_open` prevalence — หา candidate dividend amount ได้ 10/12
  เหตุการณ์/symbol (ส่วน 1.5) แสดงให้เห็นว่า prevalence ลดจาก 27% → ~6% ได้ถ้า verify แล้ว apply

## 4. Open items ที่เหลือ — ต้องมีคนตัดสินใจ/ทำต่อ (ไม่ใช่สิ่งที่ EDA ปิดเองได้)

1. **Owner ต้องยืนยันตัวเลขปันผล 10 รายการ/symbol กับ SET โดยตรง** (ส่วน 1.5) ก่อนสร้าง I4 snapshot
   ใหม่ตาม data snapshot policy ข้อ 1.4 — EDA หา candidate ให้แล้ว ยังไม่ apply เพราะไม่ใช่แหล่งทางการ
2. **เหตุการณ์ปี 2021 (2 ต่อ symbol) ยังหาจำนวนเงินไม่เจอ** จากแหล่งที่ลองแล้ว — ต้องหาต่อ (เช่น
   SETSMART ที่มี license, หรือรายงานประจำปีบริษัท) หรือยอมรับเป็น residual limitation ที่ prevalence
   เหลือ ~6% แทน 0%
3. **ยังไม่ได้ตรวจว่า builder/fallback ladder รองรับกรณี `n_bars_before_cutoff = 0`** (`2021-04-01`)
   ได้จริง — ต้องทำตอนเขียน Phase 5 ไม่ใช่ตอน EDA
4. **`warmup_days` ($W=61$) ยังไม่เข้า split registry artifact** เพราะเป็นค่าจาก feature registry
   ไม่ใช่สิ่งที่ EDA-1/2 วัดเอง — เข้า EDA-3/EDA-4 (G4–G5) ตอนมี builder
5. ~~`adjusted_price_parity` ต้อง re-derive~~ — **ปิดแล้ว `2026-09-02`** · ตรวจแล้วว่า
   reconciliation snapshot เก็บแต่ค่าสรุป ไม่ได้เก็บ series raw/adjusted รายแถว การ re-derive
   แบบ bounded จึงต้องดึงข้อมูลใหม่ · แต่ไม่มีกฎใดใน protocol พึ่งผลนั้น — no-adjustment ถูก
   บังคับโดย ledger ข้อ 6 อยู่แล้ว จึงลดสถานะ parity เป็น **diagnostic ที่ยังตรวจไม่ได้**
   และแก้ protocol ข้อ 3.4 ให้ no-adjustment เป็น *decision* ไม่ใช่ *finding*
6. ~~session-schedule registry ยังไม่มี `special_sessions`~~ — **ปิดเป็น residual limitation
   `2026-09-02`** · ใน backtest คิดเป็น 2 วัน/2,280 (0.09%) ไม่คุ้มกับต้นทุน governance และ
   การเติมย้อนหลังคือ leak ตัวเดิม (`SpecialSession` ปฏิเสธ `as_of >= trade_date`) · จุดที่
   สำคัญจริงคือหน้าต่าง blind — ตรวจแล้วบันทึกไว้ใน `blind_window_check` ของ registry:
   `2026-09-26` → `2026-10-25` มีวันหยุดเต็มวัน 3 วันจาก I5 (`10-13`, `10-16`, `10-23`)
   และ **ไม่พบ half-day** แต่ I5 เป็นปฏิทินวันหยุดเต็มวันโดยโครงสร้าง ส่วน SET holiday API
   ตอบ HTTP 403 กับ environment นี้ ⇒ **owner ต้องเปิดปฏิทิน SET ดูเองก่อน `2026-09-26`**
   ถ้ามี half-day ให้เพิ่มเข้า `special_sessions` พร้อม `as_of` = วันที่ SET ประกาศจริง
   แล้ว rebuild + re-pin registry
