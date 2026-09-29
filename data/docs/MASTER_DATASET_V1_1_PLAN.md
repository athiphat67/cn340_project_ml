# Master Dataset V1.1 — Build Plan

แผนการสร้าง **`master-prices-v1-1`** ซึ่งเปลี่ยน authoritative source จาก Yahoo Chart มาเป็น
SETSMART ตาม Hybrid source plan ใน [`SETSMART_SOURCE_EVALUATION.md`](SETSMART_SOURCE_EVALUATION.md)

เอกสารนี้จัดตาม **10 Data Phase** ที่ทีมกำหนด และเป็น *execution plan* ของ release เดียว
ส่วน [`MASTER_DATASET_BUILD_GUIDE.md`](MASTER_DATASET_BUILD_GUIDE.md) ยังเป็น runbook และ phase
gate ถาวรของทุก release ที่ไม่ถูกแทนที่ ถ้าสองเอกสารขัดกันให้ยึด build guide

| รายการ | ค่า |
|---|---|
| Status | **Built** — release `master-prices-v1-1` ออกแล้ว 2026-08-29; acceptance gate ทั้ง 14 ข้อผ่าน |
| Target version | `master-prices-v1-1` |
| Baseline | `master-prices-v1` (4,721 แถว) |
| Planned on | 2026-08-29 |
| Owner / Approver | big |

## สารบัญ

- [0. v1 → v1.1 เปลี่ยนอะไร](#0-v1--v11-เปลี่ยนอะไร)
- [1. Data Acquisition / Ingestion](#data-phase-1--data-acquisition--ingestion)
- [2. Raw Data Storage](#data-phase-2--raw-data-storage)
- [3. Schema & Data Type Check](#data-phase-3--schema--data-type-check)
- [4. Data Quality Check](#data-phase-4--data-quality-check)
- [5. Time Alignment](#data-phase-5--time-alignment)
- [6. Cleaning & Preprocessing](#data-phase-6--cleaning--preprocessing)
- [7. Corporate Action Adjustment](#data-phase-7--corporate-action-adjustment)
- [8. Merge / Integrate Data](#data-phase-8--merge--integrate-data)
- [9. Define Observation Window](#data-phase-9--define-observation-window)
- [10. Final Dataset Validation](#data-phase-10--final-dataset-validation)
- [ลำดับการทำงานจริง](#ลำดับการทำงานจริง)
- [ความเสี่ยงและข้อตัดสินใจที่ยังค้าง](#ความเสี่ยงและข้อตัดสินใจที่ยังค้าง)

---

## 0. v1 → v1.1 เปลี่ยนอะไร

| | v1 | **v1.1** |
|---|---|---|
| Source | `yahoo_chart` อย่างเดียว | `setsmart_eod` ตั้งแต่ 2021-01-01 + `yahoo_chart` backfill ก่อนหน้า |
| แถวรวม | 4,721 | **4,858** (+137) |
| แถวต่อ symbol | KBANK 2,349 / ADVANC 2,372 | **2,429 เท่ากันทั้งคู่** |
| `continuity_guarantee` | `false` | `true` สำหรับช่วง ≥ 2021-01-01 |
| Zero-volume exclusions | 145 แถว | **0** สำหรับช่วง ≥ 2021-01-01 |
| Label Task 1 ที่ผิด | 8 วัน | 0 |
| ปฏิทินการซื้อขาย | อนุมานจาก provider | ทางการจาก SET ตั้งแต่ 2021-01-01 |

### Data Phase ของทีม ↔ runbook เดิม

| Data Phase (เอกสารนี้) | Build guide phase | Module |
|---|---|---|
| 1 Acquisition | Phase 3 Raw ingestion | `fetch_setsmart_eod`, `fetch_yahoo_daily` |
| 2 Raw storage | Phase 3 | `data/raw/` policy |
| 3 Schema check | Phase 4 Raw validation | `validate_setsmart_eod` **(ใหม่)** |
| 4 Quality check | Phase 4 | `validate_setsmart_eod` **(ใหม่)** |
| 5 Time alignment | Phase 6 Reconcile | `reconcile_phase6` |
| 6 Cleaning | Phase 5 Normalize | `normalize_setsmart_eod` **(ใหม่)** |
| 7 Corporate action | Phase 6 | `reconcile_phase6` |
| 8 Merge | Phase 7 Assemble | `merge_sources` **(ใหม่)** + `build_master_dataset` |
| 9 Observation window | Phase 1 Contract | `configs/default.yaml` |
| 10 Final validation | Phase 8–9 Acceptance และ release | `point_in_time_acceptance`, `finalize_master_dataset` |

**ต้องเขียนใหม่ 3 module** นอกนั้นใช้ของเดิมได้ทั้งหมดเพราะ CLI ของ downstream module
เป็น source-agnostic อยู่แล้ว

---

## Data Phase 1 — Data Acquisition / Ingestion

**วัตถุประสงค์** ดึงข้อมูลจากทุก source ให้ครบตามที่ contract ต้องการ โดยไม่แตะต้นฉบับ

**สถานะ: เสร็จแล้ว ✅**

| Source | ช่วง | สถานะ |
|---|---|---|
| `setsmart_eod` flag `N` (canonical) | 2021-01-04 → 2026-08-28, 1,369 แถว/symbol | ✅ `20260829T150131010845Z` |
| `setsmart_eod` flag `Y` | เท่ากัน | ✅ run เดียวกัน |
| `setsmart_historical_trading` (.xlsx) | เท่ากัน | ✅ ดึงมาแล้ว ยังไม่ parse เข้า run ถาวร |
| `yahoo_chart` | 2016-08-25 → 2026-08-25 | ✅ `20260825T121909129585Z` (ของเดิม) |

**งานที่เหลือ**

1. รัน parser เก็บ Historical Trading เข้า run ถาวรเพื่อดึง `benefit_sign` (XD flag) มาใช้ใน Phase 7

   ```bash
   python -m src.data_ingestion.daily.parse_setsmart_historical_trading \
     --input ~/Downloads/HistoricalTrading.xlsx ~/Downloads/HistoricalTrading-2.xlsx
   ```

2. **ตัดสินใจว่าจะดึง SET index รายวันเพิ่มหรือไม่** (ดู Data Phase 8)

**Gate** ทุก request ต้อง `status: ok`, `rows > 0`, `null_ohlc_rows = 0`, `duplicate_trade_dates = 0`

---

## Data Phase 2 — Raw Data Storage

**วัตถุประสงค์** เก็บ payload ต้นฉบับแบบ immutable ให้ย้อนตรวจได้ทุกแถว

**สถานะ: เสร็จแล้ว ✅ — policy เดิมใช้ได้ ไม่ต้องแก้**

```text
data/raw/setsmart_eod/1d/{SYMBOL}/{run_id}/eod_{N|Y}_{start}_{end}.json
data/raw/setsmart_eod/1d/_runs/{run_id}/manifest.json + retrieval_log.jsonl
data/raw/setsmart_historical_trading/{run_id}/{SYMBOL}_{N|Y}.xlsx
data/raw/yahoo_chart/1d/{SYMBOL}/{run_id}/response.json
```

**กติกาที่บังคับใช้แล้ว**

- `write_new()` เปิดไฟล์ด้วย mode `xb` เขียนทับไม่ได้โดยโครงสร้าง
- ทุก payload มี `raw_sha256` และทุกแถวใน dataset ปลายทางอ้าง `raw_file` + `raw_sha256`
- `data/raw/*` และ `data/final_data/**` อยู่ใน `.gitignore`
- SETSMART อยู่ภายใต้ personal-use licence — ห้าม push หรือส่งต่อ

**สิ่งที่ต้องเพิ่มใน v1.1** บันทึก `licence: personal_use_only` ลงใน manifest ของ release
เพื่อให้คนที่หยิบ dataset ไปใช้เห็นเงื่อนไขโดยไม่ต้องเปิดเอกสารอื่น

---

## Data Phase 3 — Schema & Data Type Check

**วัตถุประสงค์** ยืนยันว่า payload จาก SETSMART มี field ครบ ชนิดถูก และหน่วยตรงกับ contract

**สถานะ: ต้องเขียนใหม่ — `src/data_ingestion/daily/validate_setsmart_eod.py`**

ตอนนี้ `fetch_setsmart_eod.inspect_setsmart_response()` ตรวจได้ระดับหนึ่งแล้ว
(field ครบ, symbol ตรง, flag ตรง, ช่วงวันถูก, ไม่ซ้ำ, เรียงถูก) แต่ Phase 4 ของ build guide
ต้องการ **validation artifact แยกที่ตรวจซ้ำจาก payload บนดิสก์** ไม่ใช่ผลพลอยได้ตอน fetch

**สิ่งที่ต้องตรวจ**

| ตรวจ | เกณฑ์ |
|---|---|
| Field ครบ | 22 field ตาม API Specification V1.0 |
| Datatype | `date` เป็น `YYYY-MM-DD`; ราคาและ volume แปลงเป็น `Decimal` ได้ |
| `securityType` | ต้องเป็น `CS` ทุกแถว |
| หน่วยราคา | THB ต่อหุ้น — เทียบ `close` กับ `bvps × pbv` เป็น sanity check |
| หน่วย volume | หุ้น ไม่ใช่ k.Shares — ตรวจว่า `totalVolume ≥ aomVolume` |
| Timezone | API ส่ง `date` ไม่มี time → สร้าง `timestamp` ที่ `10:00 Asia/Bangkok` เหมือน v1 |
| Precision | ห้ามผ่าน `float` ทุกกรณี ให้ parse จาก text เป็น `Decimal` โดยตรง |

> **ประเด็นที่ต้องระวัง** JSON ของ SETSMART ส่งตัวเลขเป็น JSON number ซึ่ง `json.loads`
> จะแปลงเป็น `float` ทันที ต้องใช้ `json.loads(payload, parse_float=Decimal)` มิฉะนั้น
> `close = 129.5` อาจกลายเป็นค่าที่ไม่ตรงและทำให้ tick parity ของ Task 1 เพี้ยน
> นี่คือข้อกำหนดใน `DATA_DICTIONARY.md` ที่ว่า "ต้องคำนวณแบบ decimal โดยไม่สูญเสีย precision"

**Gate** ทุกข้อผ่าน มิฉะนั้น quarantine ทั้ง run และบันทึกเหตุผล ห้ามแก้ค่าเงียบ ๆ

---

## Data Phase 4 — Data Quality Check

**วัตถุประสงค์** จับความผิดปกติของข้อมูลก่อนเข้าสู่ normalization

**สถานะ: ต้องเขียนใหม่ — รวมอยู่ใน `validate_setsmart_eod.py`**

| การตรวจ | เกณฑ์ | ผลคาดหมายจากข้อมูลจริง |
|---|---|---|
| Missing values | `open/high/low/close/totalVolume` ห้าม null | ✅ 0 แถว (ตรวจแล้ว) |
| Duplicate rows | `symbol + trade_date` ต้องไม่ซ้ำ | ✅ 0 |
| ราคาติดลบหรือศูนย์ | ทุกราคา > 0 | ต้องยืนยัน |
| **OHLC logic** | `low ≤ open ≤ high`, `low ≤ close ≤ high`, `high ≥ low` | ต้องยืนยัน |
| Volume | `totalVolume ≥ 0`, `totalVolume ≥ aomVolume`, `trVolume` null = ไม่มี big lot → map เป็น 0 | ✅ zero-volume 0 แถว |
| Timestamp ซ้ำหรือขาด | เทียบกับปฏิทิน SET | ดู Data Phase 5 |
| ราคากระโดดผิดปกติ | `\|close/prior − 1\| > 30%` (ceiling ของ SET) ให้ flag ไม่ใช่ลบ | ต้องยืนยัน |
| `prior` สอดคล้อง | `prior` ของวัน T ควรเท่ากับ `close` ของวันทำการก่อนหน้า ยกเว้นวัน XD | ต้องยืนยัน |

**ข้อแตกต่างสำคัญจาก v1** เกณฑ์ `PROVIDER_ZERO_VOLUME_UNRESOLVED` **ไม่ถูกใช้กับ SETSMART**
เพราะ SETSMART ไม่ส่งแถวของวันที่ไม่ใช่วันทำการ ดังนั้น volume เป็นศูนย์จึงแปลว่า
"ไม่มีการซื้อขายจริงในวันนั้น" ซึ่งเป็นข้อเท็จจริง ไม่ใช่ข้อบกพร่องของ provider
การคง gate เดิมไว้จะทำให้ v1.1 ทิ้งข้อมูลด้วยเหตุผลที่ไม่จริงซ้ำรอย v1

**การตรวจ `prior` เป็นของใหม่ที่ v1 ไม่มี** และมีค่ามาก เพราะเป็นการตรวจความต่อเนื่องของ
ราคาแบบ end-to-end ที่ provider เองยืนยัน ถ้า `prior[T] ≠ close[T-1]` แปลว่ามีวันหายหรือ
มี corporate action

---

## Data Phase 5 — Time Alignment

**วัตถุประสงค์** ให้ทุกแถวอยู่บนปฏิทินการซื้อขายเดียวกันและเรียงตามเวลาอย่างถูกต้อง

**สถานะ: ใช้ `reconcile_phase6` เดิม แต่เปลี่ยนแหล่งอ้างอิงปฏิทิน**

**การเปลี่ยนแปลงหลักของ v1.1** ปฏิทินการซื้อขายตั้งแต่ 2021-01-01 ยึด **รายการวันที่ที่
SETSMART ส่งมา** เป็นความจริง ไม่ต้องอนุมานจาก volume อีกต่อไป

**กฎ**

1. เรียงตาม `trade_date` จากอดีตไปอนาคต ทุก symbol
2. วันที่อยู่ใน SETSMART = วันทำการ วันที่ไม่อยู่ = ไม่ใช่วันทำการ **ไม่มีข้อยกเว้น**
3. แถวจาก Yahoo ที่ตรงกับวันที่ SETSMART ไม่มี ต้องตัดทิ้งพร้อม reason code ใหม่
   `NON_TRADING_DAY_PER_SET_CALENDAR` — คาดว่าจะเจอ 7 วัน × 2 symbol
   (`2026-05-01, 05-04, 06-01, 06-03, 07-28, 07-29, 08-12`)
4. **ทั้งสอง symbol ต้องมีจำนวนแถวเท่ากันทุกช่วงเวลา** เพราะ SET ใช้ปฏิทินเดียว
   นี่เป็น invariant ใหม่ที่ v1 ไม่มี และเป็นตัวจับ bug ที่ทรงพลังที่สุดตัวหนึ่ง
5. `timestamp` ใช้ `10:00 Asia/Bangkok` ต่อเนื่องจาก v1 (เวลาเปิดตลาด) และต้องมี tz เสมอ

**ช่วงก่อน 2021 ยังไม่มีปฏิทินทางการ** — ตรวจแล้วพบว่า Yahoo ให้ 1,063 วันเท่ากันทั้งสอง
symbol ซึ่งสอดคล้องกันเอง จึงยอมรับได้สำหรับ backfill แต่ต้องบันทึกใน manifest ว่าช่วงนี้
`calendar_source: provider_inferred` ไม่ใช่ `set_official`

**Intraday** ไม่อยู่ในขอบเขต v1.1 — `30m` ยัง deferred ตาม config เดิม

---

## Data Phase 6 — Cleaning & Preprocessing

**วัตถุประสงค์** แปลงทั้งสอง source ให้อยู่ใน schema เดียวกันโดยไม่ทำลายข้อมูลต้นฉบับ

**สถานะ: ต้องเขียนใหม่ — `src/data_ingestion/daily/normalize_setsmart_eod.py`**

เขียนตาม pattern ของ `normalize_yahoo_daily.py` โดยรับ manifest ของ Phase 1 กับ validation
artifact ของ Phase 3–4 แล้วเขียน Parquet ที่ normalize แล้ว

**Field mapping**

| canonical | SETSMART | หมายเหตุ |
|---|---|---|
| `trade_date` | `date` | |
| `timestamp` | สร้างเอง | `trade_date` @ `10:00 Asia/Bangkok` |
| `symbol` / `source_symbol` | `symbol` | เท่ากันทั้งคู่ |
| `source` | คงที่ `setsmart_eod` | |
| `open/high/low/close` | เหมือนกัน จาก flag `N` | `decimal128(38,15)` |
| `volume` | `totalVolume` | `decimal128(30,6)` |
| `is_complete` | คงที่ `true` | EOD ปิดแล้วเสมอ |
| `retrieved_at`, `raw_record_id`, `raw_file`, `raw_sha256` | จาก manifest | |

**Field เสริมที่เก็บเพิ่มใน v1.1** `prior`, `average`, `aom_volume`, `aom_value`,
`tr_volume`, `tr_value`, `total_value`, `pe`, `pbv`, `bvps`, `dividend_yield`, `market_cap`,
`volume_turnover`, `adjusted_price_flag`

> **ข้อเสนอ** เก็บ field เสริมไว้ในตารางแยก `master_prices_v1_1_statistics.parquet`
> ที่ join ด้วย `symbol + trade_date` แทนการยัดลงตารางหลัก เพื่อให้ **schema ของตารางหลัก
> เหมือน v1 เป๊ะ** — Task 1–3 ที่เขียนไว้แล้วจะไม่ต้องแก้โค้ดแม้แต่บรรทัดเดียว
> และ feature ใหม่ค่อยเลือกหยิบจากตารางเสริมทีหลัง

**นโยบาย missing และ outlier**

- **ห้าม fill, interpolate หรือ clamp ทุกกรณี** — คงกติกาเดิมของ v1
- แถวที่ไม่ผ่าน gate ให้ quarantine ลง `exclusions.jsonl` พร้อม reason code ไม่ใช่แก้ค่า
- `trVolume`/`trValue` ที่เป็น null คือ "ไม่มี trade report" → normalize เป็น `0` ไม่ใช่ null
  เพราะเป็นข้อเท็จจริงที่รู้ ไม่ใช่ข้อมูลที่ขาด
- `pe`, `pbv`, `dividendYield` ที่ null ให้คง null ตาม spec (P/E ติดลบไม่คำนวณ)

---

## Data Phase 7 — Corporate Action Adjustment

**วัตถุประสงค์** ไม่ให้ราคากระโดดปลอมจาก split, par change หรือ rights issue

**สถานะ: ตรวจแล้ว — เป็น no-op สำหรับสองหลักทรัพย์นี้ ✅**

หลักฐานสองทางที่สอดคล้องกัน:

1. **SETSMART `adjustedPriceFlag=N` กับ `=Y` ให้ค่าเท่ากันทุกแถว** ตรวจครบ 1,369 วัน ×
   2 symbol ไม่มีวันไหนที่ `open/high/low/close/totalVolume/aomVolume` ต่างกันเลย
2. **Yahoo event feed รายงาน `splits = 0`** สำหรับทั้ง KBANK และ ADVANC ตลอด 2016–2026
   มีแต่ `dividends` 20 ครั้งต่อ symbol

สรุป: KBANK และ ADVANC **ไม่มี split, par change หรือ rights issue เลยตลอด 10 ปี**
และ SET ไม่ปรับราคาย้อนหลังสำหรับ cash dividend ดังนั้น **raw = adjusted ทั้ง window**

**สิ่งที่ต้องทำจริงจึงเป็นการยืนยันและบันทึก ไม่ใช่การแปลง**

1. Assert ใน `reconcile_phase6` ว่า flag `N` และ `Y` ยังเท่ากัน — ถ้าวันใดต่างกันแปลว่ามี
   capital change เกิดขึ้นใหม่ ให้ **fail แล้วหยุด** เพื่อบังคับให้ทบทวน adjustment policy
2. เก็บ `benefit_sign` (XD) จาก Historical Trading export เป็นตาราง corporate-action แยก
   24 เหตุการณ์ต่อ symbol — ใช้เป็น feature และใช้อธิบายกรณี `prior[T] ≠ close[T-1]`
3. ห้ามแก้ raw record ย้อนหลังตาม `DATA_DICTIONARY.md`

**นี่คือความเสี่ยงที่ถูกปิดไปแล้ว** ไม่ใช่งานที่ต้องทำ ซึ่งลดงาน v1.1 ลงมาก

---

## Data Phase 8 — Merge / Integrate Data

**วัตถุประสงค์** รวมสอง source ให้เหลือ canonical record เดียวต่อ primary key

**สถานะ: ต้องเขียนใหม่ — `src/data_ingestion/master/merge_sources.py`**

**กฎการเลือก record** (ตาม `SETSMART_SOURCE_EVALUATION.md` หัวข้อ 6.3)

```text
ถ้า trade_date >= 2021-01-01:
    ใช้ setsmart_eod เท่านั้น
    ถ้ามีแถว yahoo_chart วันเดียวกัน -> ทิ้ง แต่บันทึกผลเทียบไว้เป็นหลักฐาน
    ถ้า yahoo_chart มีวันที่ setsmart ไม่มี -> NON_TRADING_DAY_PER_SET_CALENDAR
ถ้า trade_date < 2021-01-01:
    ใช้ yahoo_chart เท่านั้น
ห้าม interpolate ข้ามรอยต่อทุกกรณี
```

**Output ที่ต้องมี** รายงานเทียบ overlap 2021-01-01 → 2026-08-25 ซึ่งคาดว่าจะได้:

- KBANK: 80 วันที่ Yahoo ขาด, 6 วันที่ `close` ไม่ตรง
- ADVANC: 57 วันที่ Yahoo ขาด, 3 วันที่ `close` ไม่ตรง

ตัวเลขนี้ถูกยืนยันแล้วกับ API จริง ถ้า merge แล้วได้ตัวเลขอื่นแปลว่ามี bug

**Dataset เสริมที่ยังไม่ตัดสินใจ**

| Dataset | ได้จาก | ประโยชน์ | ข้อเสนอ |
|---|---|---|---|
| SET / SET50 index รายวัน | Excel Link หรือ web export | market factor, beta, excess return | **ไม่ทำใน v1.1** — ตัดสินใจ 2026-08-29 ให้ขอบเขตเป็น KBANK และ ADVANC เท่านั้น |
| Trading summary by customer type | SETSMART menu | foreign/institution/retail flow | เลื่อนไป v1.2 |
| Financial data รายไตรมาส | API | fundamentals | **เลื่อน** ต้องแก้ปัญหา `dateAsof` ก่อน |
| Macro (นโยบายดอกเบี้ย, FX) | นอก SETSMART | context | นอกขอบเขต |

> ถ้าจะรวม index เข้ามา ต้อง join แบบ `left join on trade_date` โดยยึดปฏิทินของหุ้นเป็นหลัก
> และห้ามให้แถวหุ้นหายเพราะ index ขาด

---

## Data Phase 9 — Define Observation Window

**วัตถุประสงค์** นิยามให้ชัดว่า 1 แถวคืออะไร และ dataset ครอบคลุมช่วงไหน

**สถานะ: ไม่เปลี่ยนจาก v1 ยกเว้น source precedence**

```text
1 แถว = 1 symbol × interval=1d × 1 trade_date
Primary key = symbol + interval + trade_date
```

| รายการ | ค่า |
|---|---|
| Interval | `1d` เท่านั้น (`30m` ยัง deferred) |
| Historical window | `2016-08-25` → `2026-08-25` (คงเดิม) |
| Seam | `2021-01-01` |
| train | `2016-08-25` → `2023-08-25` |
| valid | `2023-08-26` → `2025-02-25` |
| test | `2025-02-26` → `2026-09-25` |
| blind test | `2026-09-26` → `2026-10-25` |
| Prediction cutoff | สร้างเสร็จก่อน `16:00:00` Asia/Bangkok |

**Config ที่ต้องแก้** เพิ่ม `data.setsmart_source` และ `data.source_precedence` ตามที่เสนอไว้
ใน `SETSMART_SOURCE_EVALUATION.md` หัวข้อ 9 พร้อมขึ้น `contract.version` เป็น `1.1`

**การแบ่ง split ไม่เปลี่ยน** เพื่อให้เทียบผลกับ v1 ได้ตรง ๆ — ถ้าเปลี่ยนขอบเขต split ด้วย
จะแยกไม่ออกว่าผลที่ดีขึ้นมาจากข้อมูลที่ดีขึ้นหรือมาจาก split ที่ต่างไป

---

## Data Phase 10 — Final Dataset Validation

**วัตถุประสงค์** ยืนยันว่า dataset พร้อมส่งเข้า Feature Engineering

**สถานะ: ใช้ `point_in_time_acceptance` + `finalize_master_dataset` เดิม เพิ่ม gate ใหม่**

### Schema ที่ต้องได้

ตารางหลัก `master_prices_v1_1.parquet` — **เหมือน v1 ทุก field ไม่มีการเพิ่มหรือลด**

```text
timestamp      timestamp[us, tz=Asia/Bangkok]  not null
trade_date     date32                          not null
symbol         string                          not null   KBANK | ADVANC
source         string                          not null   setsmart_eod | yahoo_chart
source_symbol  string                          not null
market         string                          not null   SET
currency       string                          not null   THB
interval       string                          not null   1d
open           decimal128(38,15)               not null
high           decimal128(38,15)               not null
low            decimal128(38,15)               not null
close          decimal128(38,15)               not null
volume         decimal128(30,6)                not null
is_complete    bool                            not null
retrieved_at   timestamp[us, tz=UTC]           not null
raw_record_id  string                          not null
raw_file       string                          not null
raw_sha256     string                          not null
```

ตารางเสริม `master_prices_v1_1_statistics.parquet` — join ด้วย `symbol + trade_date`

### Acceptance gates

| # | Gate | เกณฑ์ |
|---|---|---|
| 1 | จำนวนแถว | รวม **4,858** — KBANK 2,429 และ ADVANC 2,429 |
| 2 | **สอง symbol แถวเท่ากัน** | `count(KBANK) == count(ADVANC)` |
| 3 | Primary key | `symbol + interval + trade_date` ไม่ซ้ำ |
| 4 | ไม่มี null | ทุก field ที่ประกาศ `not null` |
| 5 | OHLC logic | `low ≤ min(open,close)` และ `high ≥ max(open,close)` ทุกแถว |
| 6 | ราคาเป็นบวก | ทุกราคา > 0 |
| 7 | Source precedence | ทุกแถว `trade_date ≥ 2021-01-01` ต้องมี `source = setsmart_eod` |
| 8 | Seam | ไม่มีแถว `yahoo_chart` ที่ `trade_date ≥ 2021-01-01` และไม่มี `setsmart_eod` ก่อนหน้า |
| 9 | ความต่อเนื่อง | ไม่มีวันทำการ SET ที่ขาดในช่วง ≥ 2021-01-01 |
| 10 | Point-in-time | ทุกแถวมี `retrieved_at` ที่เกิดหลัง `trade_date` และไม่มีข้อมูลหลัง cutoff |
| 11 | Leakage | ไม่มีแถวที่ `trade_date ≥ 2026-09-26` ในชุด train |
| 12 | Task 1 label | คำนวณ `tick_index` ได้เป็นจำนวนเต็มทุกแถว และมีทั้งสองคลาส |
| 13 | Checksum | reproduce dataset ซ้ำได้ SHA-256 ตรงกัน |
| 14 | Licence | manifest ระบุ `personal_use_only` และ dataset ไม่ถูก track ใน git |

### หลักฐานที่ต้องออก

```text
data/final_data/master-prices-v1-1/
├── master_prices_v1_1.parquet
├── master_prices_v1_1_statistics.parquet
├── master_prices_v1_1.manifest.json
├── master_prices_v1_1.quality.json
├── master_prices_v1_1.coverage.json
├── master_prices_v1_1.lineage.json          <- source precedence + seam
├── master_prices_v1_1.exclusions.jsonl
├── master_prices_v1_1.checksums.json
├── master_prices_v1_1.reproduction.json
├── master_prices_v1_1.approval.json
├── v1_vs_v1_1_diff.json                     <- ใหม่
└── FINAL_REPORT_V1_1.md
```

**`v1_vs_v1_1_diff.json` เป็นของใหม่ที่จำเป็น** ต้องระบุทุกแถวที่เพิ่ม ทุกแถวที่หายไป และทุก
แถวที่ค่าเปลี่ยน พร้อมเหตุผล เพื่อให้ Task 1–3 รู้ว่าผลที่เปลี่ยนไปมาจากข้อมูลจุดไหน

### ผลกระทบต่อ Task 1–3 ที่ต้องแจ้ง

- **Task 1** label เปลี่ยน 8 วัน (train 4, valid 4) และได้ข้อมูลเพิ่ม 137 วัน
- **Task 2** ทิศทางราคาเปลี่ยนในวันที่ `close` แก้และวันข้างเคียง ต้องคำนวณ target ใหม่ทั้งหมด
- **Task 3** ค่า target regression เปลี่ยนใน 9 วัน — naive baseline ยังชนะอยู่ ห้าม refit
  บน valid ชุดใหม่เพื่อไล่ตามผล เพราะจะเป็นการใช้ validation set ไปกับการเลือกโมเดลซ้ำ
- valid split ใหญ่ขึ้น **27.0% (KBANK) และ 17.6% (ADVANC)** → **metric เดิมเทียบกับใหม่ตรง ๆ ไม่ได้**
  ต้องรายงานทั้งสองชุดคู่กันในรายงานสุดท้าย
  (ตัวเลขที่วางแผนไว้เดิม 21.3%/15.0% ต่ำกว่าจริง; ค่าที่วัดจาก split จริงคือ 289→367 และ 312→367)

---

## ลำดับการทำงานจริง

| ลำดับ | งาน | Module | ประเภท |
|---|---|---|---|
| 0 | ~~อนุมัติ contract v1.1 + แก้ config~~ | `configs/` | ✅ เสร็จ 2026-08-29 |
| 1 | Parse Historical Trading เข้า run ถาวร | `parse_setsmart_historical_trading` | ✅ พร้อม |
| 2 | Validate SETSMART raw | `validate_setsmart_eod` | **เขียนใหม่** |
| 3 | Normalize SETSMART | `normalize_setsmart_eod` | **เขียนใหม่** |
| 4 | Merge สอง source | `merge_sources` | **เขียนใหม่** |
| 5 | Reconcile ปฏิทินและ corporate action | `reconcile_phase6` | ปรับ |
| 6 | Assemble master draft | `build_master_dataset` | ใช้เดิม |
| 7 | Point-in-time acceptance | `point_in_time_acceptance` | ใช้เดิม |
| 8 | Release evidence | `release_master_dataset` | ใช้เดิม |
| 9 | Finalize v1.1 | `finalize_master_dataset_v1_1` | **เขียนใหม่** — finalizer เดิม hardcode ชื่อไฟล์ v1, `continuity_guarantee: false` และไม่มี gate 7-9, 12, 14 |
| 10 | Split ใหม่ | `split_master_dataset` | ปรับ — เพิ่ม `--master-prefix` |
| 11 | อัปเดตเอกสาร | `DATA_SOURCES.md`, `REPRODUCIBILITY.md`, `MONITORING.md` | เขียน |

**ทุก module ใหม่ต้องมี unit test ตาม pattern เดิม** — suite ขยายจาก 65 เป็น **100 test** และผ่านทั้งหมด

---

## ความเสี่ยงและข้อตัดสินใจที่ยังค้าง

| # | ประเด็น | ผลกระทบ | ข้อเสนอ |
|---|---|---|---|
| 1 | `json.loads` แปลงราคาเป็น `float` | Task 1 label เพี้ยนแบบเงียบ | บังคับ `parse_float=Decimal` และเขียน test ยืนยัน |
| 2 | Schema ตารางหลักถ้าเปลี่ยน Task 1–3 ต้องแก้โค้ด | งานบานปลาย | แยก field เสริมเป็นตารางที่สอง |
| 3 | ปฏิทินก่อน 2021 ไม่มีแหล่งทางการ | ตรวจไม่ได้ 100% | บันทึก `calendar_source: provider_inferred` และยอมรับ |
| 4 | Metric v1 กับ v1.1 เทียบตรง ๆ ไม่ได้ | สรุปผลผิด | รายงานคู่กันเสมอ ระบุขนาด valid ทั้งสองเวอร์ชัน |
| 5 | หน้าต่าง 5 ปีเลื่อนเมื่อขึ้นปี 2027 | ข้อมูล 2021 หายถาวร | raw archive แล้ว ✅ แต่ต้อง backup นอกเครื่องด้วย |
| 6 | ~~จะรวม SET index หรือไม่~~ | — | **ปิดแล้ว 2026-08-29 — ไม่รวม `merge_sources` จึงจัดการแค่สอง price source** |
| 7 | blind test ยังไม่ถึง (2026-09-26) | ต้อง refresh dataset อีกรอบ | วางแผน daily refresh ด้วย SETSMART ใน `MONITORING.md` |

---

## Definition of Done

- [x] Contract v1.1 อนุมัติและ config แก้แล้ว
- [x] 3 module ใหม่เขียนเสร็จพร้อม unit test และ suite ทั้งหมดผ่าน (100 test)
- [x] Acceptance gate ทั้ง 14 ข้อผ่าน
- [x] `v1_vs_v1_1_diff.json` และ `FINAL_REPORT_V1_1.md` ออกครบ
- [x] Reproduce ซ้ำได้ checksum ตรง (`56671b4c…` ทั้ง canonical และ rebuild)
- [x] เอกสาร `DATA_SOURCES.md`, `REPRODUCIBILITY.md`, `MONITORING.md` อัปเดตแล้ว
- [ ] แจ้ง Task 1–3 เรื่อง label ที่เปลี่ยนและขนาด valid ที่ต่างไป

## ผลที่ได้จริง

| รายการ | ค่า |
|---|---|
| Release | `data/final_data/master-prices-v1-1/` |
| แถว | 4,858 (KBANK 2,429 / ADVANC 2,429) |
| Parquet SHA-256 | `afe92b55d9c5adb934b667fd0b3b2bc9c5cb0fce5a66e83e1dd0bc33dee24872` |
| ตารางเสริม | `master_prices_v1_1_statistics.parquet` 2,732 แถว |
| แถวจาก `setsmart_eod` | 2,732 (1,366 ต่อ symbol) |
| แถวจาก `yahoo_chart` | 2,126 (1,063 ต่อ symbol) |
| Exclusion | superseded 2,726 / non-trading day 14 / นอก window 6 |
| เทียบ v1 | เพิ่ม 137 แถว, ไม่มีแถวหาย, `close` เปลี่ยน 9 แถว, label Task 1 เปลี่ยน 8 แถว |
| Task 1 label | even 2,536 / odd 2,322 |
| Splits | `data/final_data/master-prices-v1-1-splits/` train 1,703 / valid 367 / test 359 ต่อ symbol |

**ข้อสังเกตสำหรับ refresh รอบหน้า** gate 1 รับ `--expected-rows` เป็น argument ไม่ได้ hardcode
4,858 เพราะเมื่อดึงข้อมูลถึง blind test window (`2026-09-26` ถึง `2026-10-25`) จำนวนแถวจะเพิ่ม
การ hardcode จะทำให้ gate fail ทั้งที่ข้อมูลถูก
