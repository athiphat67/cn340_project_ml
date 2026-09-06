# Master Dataset Contract v1.1 และ Data Dictionary

เอกสารนี้เป็น contract ที่ทีมอนุมัติใน Phase 1 สำหรับ master dataset ของ `KBANK` และ `ADVANC` โดยกำหนด schema, grain, เวลา, price policy และข้อกำหนดของ Task 1–3 ร่วมกัน ส่วนการเลือก source หลักและ source สำรองเป็น Phase 2 และต้องผ่าน phase gate ก่อนเริ่ม ingestion

คำว่า **ต้อง** หมายถึง validation gate; ถ้าไม่ผ่านให้ quarantine row หรือ dataset และบันทึกเหตุผล ห้ามแก้ค่าเงียบ ๆ

## Contract status

- Version: `1.1`
- Status: Phase 1 amended and approved
- Approved on: `2026-09-01`
- Owner: `big`
- Reviewer: `Claude Code`
- Approver: `big`
- Review trigger: เปลี่ยน symbol, interval, cutoff, target, price policy, schema, storage policy หรือช่วง blind test

## Canonical identifiers

| Field | KBANK | ADVANC |
|---|---|---|
| `symbol` | `KBANK` | `ADVANC` |
| `market` | `SET` | `SET` |
| `currency` | `THB` | `THB` |
| Yahoo `source_symbol` | `KBANK.BK` | `ADVANC.BK` |
| Timezone | `Asia/Bangkok` | `Asia/Bangkok` |

`symbol` เป็นรหัสกลางของโปรเจกต์ ส่วน `source_symbol` เป็นรหัสที่ผู้ให้บริการต้องการ ห้ามใช้สองฟิลด์นี้แทนกัน

## Contract decisions

- Grain ที่อนุมัติคือ `1d` และ `10m`; `10m` แทน `30m` ตามการอนุมัติแก้ไข contract ของทีมเมื่อ `2026-09-01`
- Historical coverage ใช้ช่วงที่ทีมอนุมัติสำหรับแต่ละ release และต้องบันทึก requested/actual range แยกตาม symbol กับ interval; current daily coursework release ใช้ `2016-08-25` ถึง `2026-08-25`
- Trading calendar อ้างอิงปฏิทินและ session ทางการของ SET
- Prediction รอบมาตรฐานทำเวลา `15:45:00` และต้องสร้างสำเร็จก่อน `16:00:00` ตาม `Asia/Bangkok`; เวลา `16:00:00` ไม่ได้รับอนุญาต
- Feature ของแต่ละรอบใช้ได้เฉพาะข้อมูลที่พร้อมจริง ณ `prediction_at` และ bar ที่ปิดสมบูรณ์แล้ว
- Blind test คือ `2026-09-26` ถึง `2026-10-25` รวมวันต้นและวันปลาย โดยประเมินเฉพาะวันซื้อขายของ SET
- Training data ต้องมี `trade_date < 2026-09-26`; ห้ามนำ actual ในช่วง blind test กลับมา train หรือปรับโมเดลระหว่างช่วงดังกล่าว
- Canonical OHLC และ target ใช้ราคา raw/unadjusted หน่วยบาท
- adjusted price และ adjustment factor ต้องเก็บแยกเมื่อ source มีให้ ห้าม overwrite raw price
- Corporate action เก็บเป็นเหตุการณ์หรือ factor แยก และห้ามแก้ raw record ย้อนหลัง
- Normalized/master dataset ใช้ Parquet; raw payload เก็บตามรูปแบบต้นฉบับ
- Raw และ processed data ห้าม commit หรือแชร์จนกว่า Phase 2 จะยืนยันสิทธิ์ retention และ redistribution

## Grain และ primary key

```text
Daily grain:
หนึ่งแถว = หนึ่ง symbol × หนึ่ง interval=1d × หนึ่ง trade_date
Primary key = symbol + interval + trade_date

Intraday grain:
หนึ่งแถว = หนึ่ง symbol × หนึ่ง interval=10m × หนึ่ง bar timestamp
Primary key = symbol + interval + timestamp
```

หาก table อยู่ในระดับ source ให้เพิ่ม `source` ใน key เมื่อประกอบ canonical master dataset ต้องเหลือ canonical record เดียวต่อ primary key และเก็บ provenance ของ record ที่เลือกไว้

## Required fields สำหรับ normalized master dataset

| Field | Type | Null | ความหมายและกฎ |
|---|---|---|---|
| `timestamp` | timezone-aware datetime | ไม่ได้สำหรับ intraday | เวลาเริ่มต้นของ bar ตาม `Asia/Bangkok`; ต้องเก็บ offset หรือ timezone |
| `trade_date` | date | ไม่ได้ | วันซื้อขายตาม SET; สำหรับ daily ให้ใช้ฟิลด์นี้เป็นแกนหลัก |
| `symbol` | string | ไม่ได้ | อนุญาตเฉพาะ `KBANK`, `ADVANC` |
| `source` | string | ไม่ได้ | ชื่อ provider/dataset เช่น `set_oaq`, `yahoo_finance` |
| `source_symbol` | string | ไม่ได้ | symbol ตาม source |
| `market` | string | ไม่ได้ | ต้องเป็น `SET` ในขอบเขตปัจจุบัน |
| `currency` | string | ไม่ได้ | ต้องเป็น `THB` ในขอบเขตปัจจุบัน |
| `interval` | string | ไม่ได้ | อนุญาต `1d` หรือ `10m`; interval อื่นเป็น contract change |
| `open` | decimal | ไม่ได้ใน complete bar | ราคาเปิดของ bar |
| `high` | decimal | ไม่ได้ใน complete bar | ราคาสูงสุดของ bar |
| `low` | decimal | ไม่ได้ใน complete bar | ราคาต่ำสุดของ bar |
| `close` | decimal | ไม่ได้ใน complete bar | ราคา raw/unadjusted ปิดหรือราคาสุดท้ายของ bar ตามนิยาม source |
| `volume` | integer หรือ decimal ตาม spec | ไม่ได้ใน complete bar | จำนวนหน่วยซื้อขาย; ต้องระบุว่า source รวม auction/trade report/odd lot หรือไม่ |
| `is_complete` | boolean | ไม่ได้ | `true` เมื่อ bar ปิดแล้วและผ่าน completeness rule |
| `is_set_trading_window` | boolean | ไม่ได้สำหรับ intraday `10m` | `true` เมื่อ bar label อยู่ในช่วง SET `09:30–16:30` รวม opening/closing labels |
| `retrieved_at` | timezone-aware datetime | ไม่ได้ | เวลาที่ดึงข้อมูล เพื่อ audit และ point-in-time analysis |

ควรใช้ decimal หรือ integer ที่รักษาค่าเดิมจาก source ห้ามลด precision ระหว่าง raw ingestion

สำหรับ `1d` ให้ใช้ `trade_date` เป็นแกนหลักและห้ามตีความ timestamp ที่ provider ฝังมาเป็นเวลาที่รู้ราคาปิด ส่วน `10m` ต้องมี timezone-aware `timestamp` และต้องยืนยันใน Phase 2 ว่า provider label หมายถึงเวลาเริ่มหรือเวลาสิ้นสุดของ bar

## Optional แต่ต้องเก็บหาก source มีให้

| Field | Type | เหตุผล |
|---|---|---|
| `adjusted_close` | decimal | แยกราคาปรับ corporate action ออกจาก `close` |
| `adjustment_factor` | decimal | ทำให้ตรวจย้อนกลับได้ว่าปรับราคาอย่างไร |
| `turnover_value` | decimal | ตรวจ volume/price และใช้เป็น liquidity information |
| `number_of_trades` | integer | แยก volume สูงจากจำนวน transaction |
| `previous_close` | decimal | ตรวจ change และ ceiling/floor |
| `corporate_action_code` | string | เช่น XD, XR, split/par change |
| `instrument_state` | string | halt, suspend, pause หรือสถานะอื่นจาก SET |
| `orderbook_id` | integer | ใช้ติดตามกรณีเปลี่ยน symbol/orderbook |
| `source_timezone` | string | ตรวจการแปลง timestamp |
| `raw_record_id` | string | trace กลับไปยัง raw payload/file |

SET OAQ นิยาม price, turnover, corporate-action และ instrument-state fields โดยตรง ([OAQ Data Specification V1.3](https://media.set.or.th/set/Documents/2023/Apr/07_1_OAQ_Specification.pdf)) ส่วนรายละเอียด symbol/orderbook และ corporate action อยู่ใน [Security Profile and Corporate Action Specification](https://media.set.or.th/set/Documents/2022/Jul/02_1_Reference_Data_Specification.pdf)

## Dataset-level metadata

ทุกไฟล์หรือ extraction run ต้องบันทึก:

- source name และ URL/API endpoint
- provider dataset/product name และ specification version
- retrieval timestamp
- requested และ actual date range
- requested และ actual interval
- timezone และ currency
- symbol mapping
- adjustment flags เช่น `auto_adjust`
- corporate-action option
- row count และ validation summary
- license/usage classification
- checksum ของ raw file เมื่อมีการจัดเก็บไฟล์
- code/config/commit ที่สร้างข้อมูล เมื่อ pipeline เริ่มใช้งาน

## Validation gates

### Identity และ schema

1. required fields ต้องมีครบ
2. `symbol`, `market`, `currency`, `interval` ต้องอยู่ในค่าที่อนุมัติ
3. ชนิดข้อมูลต้องแปลงได้โดยไม่สูญเสีย precision
4. key ภายใน source dataset คือ `source + symbol + interval + timestamp` สำหรับ intraday หรือ `source + symbol + interval + trade_date` สำหรับ daily และต้องไม่ซ้ำ

### Time

1. timestamp ต้องเรียงจากอดีตไปอนาคต
2. intraday timestamp ต้องเป็น timezone-aware `Asia/Bangkok`
3. daily row ต้องมี `trade_date`; ห้ามตีความเวลาที่ provider ฝังมาเป็นเวลาที่รู้ daily close
4. bar ต้องอยู่ใน session ที่อนุมัติ หรือมีสถานะอธิบายข้อยกเว้น
5. ห้ามใช้ incomplete/current bar เป็น input ของ prediction
6. missing timestamp ต้องจำแนกเป็น holiday, intermission, suspended/no-trade หรือ data loss ก่อนเติมค่า
7. `10m` bar จะเป็น complete ได้ต่อเมื่อ interval สิ้นสุดแล้ว source finalize ค่าแล้ว และ bar พร้อมใช้ไม่ช้ากว่า `prediction_at`
8. `1d` bar ของวันปัจจุบันห้ามเป็น feature ของ prediction เวลา `15:45` เพราะ official close ยังไม่เกิดขึ้น

SET กำหนดสอง trading sessions และมี random opening/closing time ([SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)) ดังนั้น validation ห้ามสมมติว่าทุกวันต้องเริ่มหรือจบตรงนาทีเดียวกัน

### Numeric invariants

สำหรับ complete OHLCV bar:

```text
open > 0
high > 0
low > 0
close > 0
volume >= 0
high >= max(open, close, low)
low <= min(open, close, high)
```

ราคาควรผ่าน tick-size rule ตามระดับราคา แต่ใช้เป็น warning ใน data-quality stage ก่อน เพราะ corporate action, auction หรือ source adjustment อาจต้องตรวจเพิ่มเติม SET เผยแพร่ tick size ตั้งแต่ 0.01 ถึง 2.00 บาทตามระดับราคา ([SET Tick Sizes](https://www.set.or.th/en/market/information/trading-procedure/price-bands-and-tick-sizes)) สำหรับการสร้าง target ของ Task 1 กฎนี้เป็น blocking gate: แถวที่หารด้วย official tick size ไม่ลงตัวห้ามนำไปปัดเพื่อสร้าง label

### Raw กับ adjusted price

1. `open`, `high`, `low`, `close` ใน canonical dataset ต้องเป็น raw/unadjusted; ห้ามใช้ชื่อเดียวกันกับ adjusted price
2. ถ้ามี `adjusted_close` ต้องเก็บ raw OHLC และ adjustment metadata ไว้ตรวจย้อนกลับ
3. ห้ามผสม adjusted close กับ unadjusted open/high/low โดยไม่ประกาศ semantics
4. corporate action ต้องเป็นข้อมูลแยกที่ join ตาม effective/sign date ได้
5. ค่า source ที่ไม่ผ่าน OHLC invariant ห้ามแก้ด้วยการ clamp; ต้องเทียบ source ทางการก่อน

### Missing และ zero volume

- null ทั้ง bar ไม่เท่ากับราคาเป็นศูนย์
- zero volume ไม่เท่ากับ missing row
- วันหยุดและช่วง intermission ไม่ควรถูก forward-fill เป็นการซื้อขาย
- suspended/no-trade day ต้องมี reason code ถ้าทราบ
- imputation ทุกชนิดเป็น preprocessing decision และต้อง fit/ออกแบบโดยไม่ใช้ข้อมูลอนาคต

## Point-in-time fields สำหรับ fundamental data

ถ้าเพิ่มงบการเงินหรือข้อมูลบริษัท ต้องมีอย่างน้อย:

- `period_end_date`
- `announced_at` หรือวันที่เผยแพร่ที่ตรวจสอบได้
- `retrieved_at`
- `revision/restatement_id` หรือ version
- `available_at_cutoff`

ห้าม join fundamental ด้วย `period_end_date` เพียงอย่างเดียว เพราะข้อมูลยังไม่เป็นที่รู้ในวันสิ้นงวด SET ระบุว่าข้อมูล financial statement อาจถูกปรับปรุงรายไตรมาสและมี restatement ได้ ([KBANK factsheet remarks](https://www.set.or.th/en/market/product/stock/quote/KBANK/factsheet), [ADVANC factsheet remarks](https://www.set.or.th/en/market/product/stock/quote/ADVANC/factsheet))

## Downstream target contract

Master dataset ไม่เก็บ target แต่ pipeline ของแต่ละ task ต้องสร้าง target จาก canonical raw close ดังนี้:

### Task 1 — Even/Odd ตามหน่วย tick

```text
tick_size = official SET tick size ที่ใช้กับ raw close ของวันนั้น
tick_index = raw_close / tick_size
Even เมื่อ tick_index mod 2 = 0
Odd  เมื่อ tick_index mod 2 = 1
```

ต้องคำนวณด้วย decimal แบบ exact และ `tick_index` ต้องเป็นจำนวนเต็ม ห้ามปัดค่าเพื่อบังคับสร้าง label

### Task 2 — Up/Not Up

```text
Up      เมื่อ raw_close วันนี้ > raw_close วันซื้อขายก่อนหน้า
Not Up  เมื่อ raw_close วันนี้ <= raw_close วันซื้อขายก่อนหน้า
```

วันซื้อขายก่อนหน้าต้องมาจากปฏิทิน SET ไม่ใช่การลบหนึ่งวันตามปฏิทินทั่วไป

### Task 3 — Same-day close regression

Target คือ official raw closing price หน่วยบาทของหุ้นเดียวกันและ `trade_date` เดียวกับ prediction

ทั้งสาม task สร้าง prediction เวลา `15:45` และ target จะทราบภายหลังตลาดปิด ห้ามนำ target ของวันนั้นเข้า feature

## Phase 2 dependencies

- source หลักและ fallback source
- source-specific symbol mapping ที่ใช้จริง
- actual historical start/end date แยกตาม `symbol × interval`
- timestamp/bar-label semantics และเวลาที่ source finalize bar
- volume scope: AOM, auction, trade report และ odd lot
- license, cost, access, retention และ redistribution classification
- source-specific corporate-action และ adjusted-price behavior

รายการนี้ไม่เปลี่ยน Phase 1 decisions แต่ต้องถูกปิดใน Phase 2 ก่อนดึง raw data สำหรับ production หรือสร้าง master dataset release
