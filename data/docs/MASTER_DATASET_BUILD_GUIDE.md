# Master Dataset Build Guide — KBANK และ ADVANC

เอกสารนี้เป็นคู่มือควบคุมกระบวนการสร้าง **master dataset** สำหรับหุ้น `KBANK` และ `ADVANC` เพื่อให้ Task 1–3 ใช้ข้อมูลฐานเดียวกัน มีความหมายตรงกัน ตรวจสอบย้อนกลับได้ และไม่ใช้ข้อมูลที่ยังไม่เกิดขึ้น ณ เวลาทำนาย

Master dataset ในเอกสารนี้หมายถึงข้อมูลตลาดกลางที่ผ่านการตรวจสอบและ normalization แล้ว ไม่รวม task-specific feature, target, scaler, train/validation/test label หรือ model output ส่วนการสร้าง feature และ target ต้องทำใน pipeline ของแต่ละ task โดยอ้างอิง contract และ prediction cutoff ที่ทีมอนุมัติร่วมกัน

## เอกสารที่เกี่ยวข้อง

- [`README.md`](README.md) — โครงสร้าง data flow และกติกากลางของโฟลเดอร์ `data/`
- [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md) — discovery contract, canonical fields และ validation gates
- [`DATA_SOURCES.md`](DATA_SOURCES.md) — source inventory, access constraints และ source suitability
- [`DATA_DISCOVERY.md`](DATA_DISCOVERY.md) — ผลตรวจ sample data และประเด็นที่ยังต้องตัดสินใจ
- [`KNOWLEDGE.md`](KNOWLEDGE.md) — ความรู้ขั้นต่ำและ financial-data pitfalls
- [`raw/README.md`](raw/README.md) — กติกาการเก็บ raw data
- [`processed/README.md`](processed/README.md) — กติกาการเก็บ processed data
- [`predictions/README.md`](predictions/README.md) — กติกาการเก็บ prediction ภายหลัง

เอกสารนี้ทำหน้าที่เป็น runbook และ phase gate ส่วนรายละเอียด schema, source และผล discovery ให้ใช้เอกสารข้างต้นเป็น source of truth ห้ามคัดลอก decision ไปหลายแห่งจนมีความหมายขัดกัน

## ขอบเขตและหลักการ

- Canonical symbols คือ `KBANK` และ `ADVANC`; คำว่า `ADVANCE` ไม่ใช่ canonical symbol ของโปรเจกต์
- ตลาดคือ `SET`, สกุลเงินคือ `THB` และ timezone หลักคือ `Asia/Bangkok`
- Raw data เป็น immutable input ห้ามแก้ทับ
- การแก้ข้อมูลต้องเกิดใน processed version ใหม่และ trace กลับ raw record ได้
- ทุก field ต้องมีความหมายและเวลาที่ข้อมูลพร้อมใช้งานชัดเจน
- ห้ามใช้ incomplete bar หรือข้อมูลหลัง prediction cutoff
- ห้ามแก้, clamp, drop, fill หรือ overwrite ข้อมูลแบบไม่มีหลักฐาน
- Source, interval, cutoff, adjusted-price policy และ shared schema เป็น cross-team decisions ที่ต้องได้รับอนุมัติ
- Contract amendment `2026-09-01`: ทีมอนุมัติ `10m` แทน `30m` สำหรับ intraday master dataset; `1d` ยังคงอยู่ในขอบเขต
- ข้อมูลหรือ artifact ที่ติดข้อจำกัด license ห้าม commit หรือเผยแพร่จนกว่าทีมจะยืนยันสิทธิ์

## ภาพรวมกระบวนการ

```text
Phase 1  Contract
    ↓
Phase 2  Source decision
    ↓
Phase 3  Raw ingestion
    ↓
Phase 4  Raw validation
    ↓
Phase 5  Normalize and clean
    ↓
Phase 6  Reconcile calendar, corporate actions, and sources
    ↓
Phase 7  Assemble canonical master dataset
    ↓
Phase 8  Point-in-time and leakage acceptance
    ↓
Phase 9  Versioned release and reproducibility
    ↓
Phase 10 Refresh, monitoring, and change control
```

ทุก phase ต้องมีเจ้าของงาน ผู้ตรวจสอบ หลักฐาน output และสถานะ phase gate หาก checklist สำคัญยังไม่ครบ ห้ามประกาศว่า phase นั้นเสร็จหรือข้ามไป release ขั้นถัดไป

---

## Phase 1 — กำหนด Master Dataset Contract

### Contract amendment — 10m intraday timeframe

เมื่อ `2026-09-01` ทีมอนุมัติให้ใช้ interval `10m` แทน `30m` สำหรับการสร้าง intraday master
dataset ตั้งแต่นี้เป็นต้นไป โดย `1d` ยังเป็น interval ที่อนุมัติอยู่เดิม การสำรวจและ artifact
ของ `30m` ก่อนหน้านี้เป็น historical evidence เท่านั้น ไม่ใช่ input ของ release ใหม่ และต้อง
ทบทวน source, bar semantics, coverage และ cutoff readiness สำหรับ `10m` ก่อน ingestion

**Amendment gate:** contract ปัจจุบันคือ `1d`/`10m`; ห้ามสร้าง release ใหม่ด้วย `30m`
เว้นแต่ทีมจะอนุมัติ contract เพิ่มเติม

### วัตถุประสงค์

กำหนดให้ชัดเจนว่าแต่ละแถวและแต่ละ field หมายถึงอะไร ก่อนดาวน์โหลดข้อมูลที่จะใช้สร้าง master dataset

### งานที่ต้องทำ

1. ยืนยันขอบเขตหลักทรัพย์และ identifiers

   - Canonical symbols: `KBANK`, `ADVANC`
   - Market: `SET`
   - Currency: `THB`
   - Timezone: `Asia/Bangkok`
   - แยก canonical symbol ออกจาก provider symbol เช่น `KBANK.BK` และ `ADVANC.BK`

2. กำหนด grain ของหนึ่งแถว

   ```text
   Daily:
   หนึ่งแถว = หนึ่ง symbol × หนึ่ง trade_date

   Intraday:
   หนึ่งแถว = หนึ่ง symbol × หนึ่ง interval × หนึ่ง bar timestamp
   ```

3. กำหนด primary key

   ```text
   Daily:
   symbol + interval + trade_date

   Intraday:
   symbol + interval + timestamp
   ```

   หากเก็บหลาย source ใน table เดียวกัน ต้องเพิ่ม `source` ใน source-level key และกำหนดกฎเลือก canonical record แยกต่างหาก

4. ยืนยัน field ขั้นต่ำ

   ```text
   timestamp
   trade_date
   symbol
   source
   source_symbol
   market
   currency
   interval
   open
   high
   low
   close
   volume
   is_complete
   retrieved_at
   ```

5. ตัดสินใจเรื่องสำคัญ

   - ใช้ daily, intraday หรือทั้งสองแบบ
   - Historical start/end date
   - Prediction cutoff และ target time
   - Raw หรือ adjusted price
   - Corporate-action policy
   - Official trading-calendar source
   - Volume ครอบคลุม transaction ประเภทใด
   - นิยาม complete bar
   - กฎสำหรับ holiday, intermission, suspension และ no-trade
   - รูปแบบ storage เช่น Parquet หรือ CSV
   - Retention และ sharing policy

6. บันทึก data requirements ของ Task 1–3 แต่ยังไม่สร้าง target

   - Task 1 ต้องการหน่วยราคาและ rounding rule ใดสำหรับคู่/คี่
   - Task 2 เปรียบเทียบราคาใดกับราคาใดและ horizon เท่าใด
   - Task 3 ทำนาย raw หรือ adjusted price ณ เวลาใด

7. กำหนด decision governance

   - Decision owner
   - Reviewer
   - Approver
   - วันที่อนุมัติ
   - เหตุผลและหลักฐาน
   - เงื่อนไขที่ต้องกลับมาทบทวน

### Output ที่ต้องส่งมอบ

- Contract version ที่ทีมอนุมัติ
- Canonical schema และ data types
- Grain และ primary-key definition
- รายการ decision พร้อมเหตุผล
- รายการ open decisions
- Approval record

### Exit checklist

- [ ] ใช้ symbol `KBANK` และ `ADVANC` อย่างสม่ำเสมอ
- [ ] กำหนดความหมายของหนึ่งแถวแล้ว
- [ ] กำหนด required fields และชนิดข้อมูลแล้ว
- [ ] กำหนด primary key แล้ว
- [ ] กำหนด interval และ historical coverage แล้ว
- [ ] กำหนด timezone และ trading calendar แล้ว
- [ ] กำหนด cutoff และ complete-bar rule แล้ว
- [ ] กำหนด raw/adjusted-price policy แล้ว
- [ ] กำหนด corporate-action policy แล้ว
- [ ] กำหนด storage/license policy แล้ว
- [ ] ทีมอนุมัติ contract แล้ว
- [ ] ไม่มี critical decision ที่ยังเปิดอยู่

**Phase gate:** หาก checklist สำคัญไม่ครบ ให้กลับไปทำ discovery ต่อและห้ามสร้าง master dataset release

---

## Phase 2 — ประเมินและเลือกแหล่งข้อมูล

### วัตถุประสงค์

เลือก primary source และ fallback source ที่เหมาะกับการสร้างข้อมูลย้อนหลังและการทำนายจริง โดยไม่ถือว่าการเข้าถึง API เท่ากับได้รับสิทธิ์จัดเก็บหรือเผยแพร่ข้อมูล

### เกณฑ์ประเมิน

- ความเป็นแหล่งทางการและความน่าเชื่อถือ
- Coverage ของ KBANK และ ADVANC
- Historical depth และ interval ที่รองรับจริง
- Data latency และ availability ก่อน cutoff
- Timezone และ timestamp semantics
- Corporate-action และ trading-state coverage
- Missing-data และ revision behavior
- API/download stability และ specification version
- Rate limit และ retry behavior
- ค่าใช้จ่ายและ credential requirements
- สิทธิ์จัดเก็บ, share, commit และ redistribute
- Python 3.11 compatibility
- ความสามารถในการ reproduce

### Candidate sources

- SET OAQ สำหรับ official EOD candidate
- SET Tick Data สำหรับ official historical intraday candidate
- SET Historical Data Request สำหรับ official backfill candidate
- SET Security Profile and Corporate Action สำหรับ reference/corporate-action data
- Settrade Open API สำหรับ live/cutoff candidate เมื่อมี broker entitlement
- Oanor ใช้เฉพาะ live snapshot ใน `deployment_test`; ไม่ใช้สร้าง historical master dataset
- Yahoo Finance/Chart endpoint สำหรับ historical `1d` coursework release รอบนี้ โดยเลือกช่วงย้อนหลัง 10 ปี; ยังไม่ถือเป็น official production source จนกว่าจะปิดเรื่องสิทธิ์การใช้งาน
- SEC/issuer IR สำหรับ disclosure time และ corporate context ไม่ใช้แทน OHLCV source

### งานที่ต้องทำ

1. ทดลองดึง sample ของทั้งสองหุ้นด้วย parameter ที่ระบุชัดเจน
2. ตรวจ schema และ response metadata
3. ตรวจ earliest/latest available date และ actual row count
4. ตรวจ timezone, bar labels และเวลาที่ข้อมูลพร้อมใช้จริง
5. ตรวจ raw/adjusted behavior และ corporate-action options
6. ตรวจ missing rows, partial bars, rate limits และ provider outages
7. ตรวจ compatibility กับ Python 3.11 และ environment ของ repository
8. อ่าน product-specific terms และบันทึกสิทธิ์การเก็บ/แชร์ข้อมูล
9. เลือก source แยกตามหน้าที่

   ```text
   Historical EOD source
   Historical intraday source
   Live/cutoff source
   Corporate-action source
   Trading-calendar source
   Fallback source
   ```

### Output ที่ต้องส่งมอบ

- Source suitability matrix
- Primary/fallback source decision
- Source-specific symbol mapping
- Access and entitlement record
- License/retention classification
- Sample audit report
- Known limitations และ fallback conditions

### Exit checklist — current daily (`1d`) coursework release

- [x] Source รองรับทั้ง KBANK และ ADVANC ตาม package ที่ทีมเข้าถึงได้จริง
- [x] Coverage ตรงกับ contract: เลือกใช้ช่วง `2016-08-25` ถึง `2026-08-25` (ย้อนหลัง 10 ปี)
- [x] รู้ความหมายของ timestamp และ price fields สำหรับ daily data
- [x] ตรวจ adjusted-price และ corporate-action behavior แล้ว
- [x] ตรวจ access, cost และ rate limit แล้วสำหรับ local coursework pull
- [x] บันทึกข้อจำกัด Python 3.11 compatibility แล้ว (`declared compatible, not verified`)
- [x] เลือก primary source แล้ว: Yahoo Chart endpoint (`KBANK.BK`, `ADVANC.BK`)
- [x] กำหนด official validation source แล้ว: SET historical-trading response
- [x] ทีมยอมรับการจัดเก็บ raw ภายใน private repository สำหรับ coursework; ไม่เผยแพร่ต่อสาธารณะ
- [x] บันทึก documented exception ว่าไม่มี fallback ที่ครอบคลุม historical 10-year range และยอมรับความเสี่ยงนี้สำหรับ coursework release
- [x] กำหนด volume policy แล้ว: ใช้ `Yahoo-reported daily volume` เป็นข้อมูลจาก provider และไม่อ้างว่าเทียบเท่า SET ทุก trading method
- [x] ทีมอนุมัติ source decision แล้ว

**Phase gate:** Phase 2 ผ่านแบบ `PASS_WITH_WARNINGS` สำหรับ daily coursework release และอนุญาตเริ่ม Phase 3 ได้; ห้ามเผยแพร่ raw ต่อสาธารณะหรือใช้ source นี้เป็น production feed โดยไม่มีการทบทวนสิทธิ์และ fallback เพิ่มเติม

---

## Phase 3 — ออกแบบ Ingestion และเก็บ Raw Data

### วัตถุประสงค์

ดึงข้อมูลจาก source โดยรักษาข้อมูลต้นฉบับและ provenance ให้ครบถ้วน พร้อมรองรับการตรวจสอบและการรันซ้ำ

### งานที่ต้องทำ

1. กำหนดโครงสร้างจัดเก็บ เช่น:

   ```text
   data/raw/
   └── {source}/
       └── {interval}/
           └── {symbol}/
               ├── data files
               └── extraction manifest
   ```

2. กำหนด request parameters ทุกตัวอย่างชัดเจน

   - source endpoint/product
   - symbols
   - start/end
   - interval
   - timezone
   - adjustment flag
   - corporate-action flag
   - pagination/cursor
   - API/specification version

3. เก็บ response ดั้งเดิมโดยไม่แก้ค่า
4. บันทึก extraction manifest และ retrieval time
5. คำนวณ checksum ของ raw artifact
6. ทำ ingestion ให้ idempotent หรือมีกฎจัดการ overlap ชัดเจน
7. รองรับ retry, timeout, pagination และ partial response
8. บันทึก requested range เทียบกับ actual range
9. แยก credentials ไปไว้ใน environment variables และ redact secrets จาก logs
10. กำหนดวิธีจัดเก็บไฟล์ที่ห้าม commit ตาม license หรือขนาด

### Output ที่ต้องส่งมอบ

- Immutable raw files
- Extraction manifest
- Retrieval log
- Raw-file checksum
- Requested/actual coverage report
- Row counts และ ingestion status

### Exit checklist

- [x] มี raw data ครบทั้งสองหุ้น
- [x] Raw file ไม่ถูกแก้ไขหลังดาวน์โหลด และ ingestion ปฏิเสธการเขียนทับ run เดิม
- [x] ระบุ source, product และ retrieval time ได้
- [x] ระบุ request parameters ได้
- [x] มี SHA-256 checksum
- [x] มี requested และ actual date range
- [x] ไม่มี credential อยู่ในไฟล์หรือ log
- [x] การดึงข้อมูลซ้ำด้วย `run_id` เดิมไม่สร้าง duplicate
- [x] ตรวจพบและบันทึก partial extraction ได้
- [x] ปฏิบัติตาม private coursework storage policy

**Phase gate:** Raw artifact ที่ไม่มี provenance, checksum หรือ semantics ของ adjustment ต้องไม่เข้าสู่ normalization pipeline

---

## Phase 4 — ตรวจสอบคุณภาพ Raw Data

### วัตถุประสงค์

ตรวจหาปัญหาก่อน clean หรือ normalize โดยไม่แก้ค่าผิดปกติแบบเงียบ ๆ

### Validation groups

#### 1. Identity

- canonical symbol และ source symbol
- market และ currency
- source และ interval

#### 2. Schema

- required columns
- data types
- nullability
- decimal precision
- unexpected schema drift

#### 3. Time

- chronological ordering
- timezone awareness
- duplicate timestamp/trade date
- trading session และ intermission
- holidays, suspension และ no-trade
- incomplete/current bars

#### 4. Numeric invariants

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

Tick-size และ daily-price-limit checks ใช้เป็น warning หรือ hard gate ตาม contract ห้ามใช้เพื่อแก้ราคาอัตโนมัติ

#### 5. Coverage

- missing dates/bars
- zero-volume rows
- suspended/no-trade days
- unequal coverage ระหว่างสองหุ้น
- unexpected start/end gaps

#### 6. Source consistency

- raw/adjusted mismatch
- corporate-action dates
- unexpected price jumps
- provider metadata ไม่ตรงกับ request

### Severity

```text
PASS        ใช้งานต่อได้
WARN        ใช้งานได้แต่ต้องมีคำอธิบาย
FAIL        ห้ามเข้า master dataset
QUARANTINE  ต้องแยกตรวจสอบก่อนตัดสินใจ
```

### Output ที่ต้องส่งมอบ

- Validation report
- Dataset summary statistics
- Anomaly ledger
- Quarantined rows/files พร้อม reason code
- Coverage matrix
- PASS/WARN/FAIL status

### Exit checklist

- [x] Required fields ครบ
- [x] Source-level primary key ไม่ซ้ำ
- [x] Timestamp เรียงตามเวลาและ timezone ถูกต้อง
- [x] ตรวจ OHLC invariants แล้ว
- [x] แยก null bar และ zero volume แล้ว; ไม่อนุมาน no-trade/missing ก่อน Phase 6 calendar reconciliation
- [x] แยก incomplete/current daily bars แล้ว
- [x] ตรวจ schema drift แล้ว
- [x] ทุก anomaly มี status, reason และ evidence
- [x] แถว `FAIL` ทั้ง 4 แถวอยู่ใน quarantine และห้ามเข้า normalization
- [x] ไม่มีการ clamp, fill หรือ drop ค่าแบบไม่บันทึก

**Phase gate:** Dataset ที่มี unresolved schema, identity, timestamp หรือ OHLC failure ต้องถูก quarantine ไม่ใช่แก้ให้ผ่านแบบไม่มีหลักฐาน

---

## Phase 5 — Normalize และ Clean Data

### วัตถุประสงค์

แปลงข้อมูลจากแต่ละ provider เข้าสู่ canonical schema โดยรักษาความหมายเดิมและ trace กลับ raw record ได้

### งานที่ต้องทำ

- Map provider symbol เป็น canonical symbol
- Map provider columns เป็น canonical columns
- แปลง intraday timestamp เป็น `Asia/Bangkok`
- ใช้ `trade_date` เป็นแกนหลักของ daily data และไม่ตีความ provider timestamp เป็นเวลาที่รู้ daily close
- รักษา decimal precision จาก source
- Normalize interval names ตาม contract
- กำหนด `is_complete` ด้วยกฎที่อนุมัติ
- Deduplicate ด้วย deterministic rule
- เก็บ `source`, `source_symbol`, `retrieved_at` และ `raw_record_id`
- แยก raw และ adjusted series อย่างชัดเจน
- จัดการ missing ตาม reason code
- ไม่ forward-fill holiday, intermission หรือ suspension เป็นการซื้อขาย
- Sort ตาม symbol และเวลา
- รัน validation ซ้ำหลัง transformation

### Output ที่ต้องส่งมอบ

- Normalized dataset แยกตาม source
- Transformation manifest
- Column-mapping table
- Cleaning report
- Reject/quarantine report
- Raw-to-normalized lineage

### Exit checklist

- [x] Schema ตรงกับ contract
- [x] Canonical symbols ถูกต้อง
- [x] Timestamp และ trade date ถูกต้อง
- [x] Numeric precision ไม่สูญหาย
- [x] Raw และ adjusted prices ไม่ปะปนกัน
- [x] ทุกแถว trace กลับ raw record ได้
- [x] Deduplication rule ทำซ้ำได้
- [x] Missing-data handling มี reason และบันทึกไว้
- [x] ไม่มีการ forward-fill ช่วงที่ไม่ใช่การซื้อขายโดยอัตโนมัติ
- [x] Normalized data ผ่าน validation ซ้ำแล้ว

**Phase gate:** หาก transformation ไม่สามารถอธิบายหรือ reproduce ได้ ห้ามนำ output ไปประกอบ canonical master dataset

---

## Phase 6 — Reconcile กับ Calendar, Corporate Actions และ Source สำรอง

### วัตถุประสงค์

แยก market event จริงออกจาก data error และตรวจความสอดคล้องระหว่าง source ก่อนเลือก canonical record

### งานที่ต้องทำ

- Join official trading calendar
- จำแนก holiday, intermission, suspension, no-trade และ provider outage
- ตรวจ dividend, split, par change, XD/XR และ symbol/orderbook lifecycle
- เปรียบเทียบ sample กับ source ทางการ
- ตรวจราคาและ volume ในวันที่ผิดปกติ
- ตรวจความต่างของ volume semantics ระหว่าง source
- กำหนด source precedence และเงื่อนไข fallback
- บันทึกเหตุผลเมื่อ canonical value มาจาก fallback source
- เก็บข้อขัดแย้งใน anomaly ledger
- ห้ามเลือกค่า, clamp ราคา หรือแก้ manual โดยไม่มี evidence

### Output ที่ต้องส่งมอบ

- Trading-calendar table หรือ approved calendar reference
- Corporate-action ledger
- Cross-source reconciliation report
- Source-precedence/fallback rules
- Resolved/unresolved anomaly log

### Exit checklist

- [x] ทุก missing date/bar ถูกจำแนกหรือบันทึกว่า unresolved
- [ ] Corporate actions สำคัญได้รับการตรวจแล้ว
- [x] Price anomalies ถูกบันทึกเป็น quarantine หรือ cross-source evidence แล้ว
- [x] Volume semantics ได้รับการอธิบาย
- [x] Source precedence ได้รับการอนุมัติ
- [x] Fallback rule ชัดเจนและตรวจสอบได้
- [x] ไม่มี unresolved critical anomaly; unresolved zero-volume และ corporate-action verification ถูกยกระดับเป็น warnings
- [x] ไม่มีการแก้ราคาแบบ manual โดยไม่มีหลักฐาน

**Phase gate:** Unresolved critical anomaly หรือ corporate-action mismatch ต้องหยุด release จนกว่าจะ resolve, quarantine หรือได้รับ documented exception

---

## Phase 7 — ประกอบ Canonical Master Dataset

### วัตถุประสงค์

รวมข้อมูลของ KBANK และ ADVANC เป็น dataset กลางที่มี schema และ semantics เดียวกัน พร้อมให้ task pipelines นำไปสร้าง feature และ target แยกภายหลัง

### รูปแบบที่เสนอ

ใช้ long format:

```text
timestamp | trade_date | symbol | interval | open | high | low |
close | volume | source | is_complete | retrieved_at | ...
```

### งานที่ต้องทำ

- รวม normalized data ตาม canonical schema
- ใช้ source-precedence rule เลือก canonical record
- ตรวจ key uniqueness หลังรวม
- เรียงตาม symbol และเวลา
- ตรวจ coverage ของทั้งสองหุ้น
- ไม่สร้างแถวปลอมเพียงเพื่อให้ timestamp ของสองหุ้นเท่ากัน
- เพิ่ม dataset version และ source lineage
- แยก optional fields ออกจาก required fields
- ใช้ stable column order และ deterministic output ordering
- ไม่ใส่ task-specific features หรือ target
- ไม่ใส่ scaler, imputer หรือ learned preprocessing output
- ไม่ใส่ train/validation/test label

### Output ที่ต้องส่งมอบ

ตัวอย่าง artifact names:

```text
master_prices_v1.parquet
master_prices_v1.manifest.json
master_prices_v1.quality.json
```

พร้อม:

- Canonical master dataset
- Dataset manifest
- Data-dictionary version
- Quality summary
- Coverage summary
- Source-lineage summary

Artifact names และ storage location จริงต้องสอดคล้องกับ contract และ `.gitignore`; ชื่อตัวอย่างข้างต้นไม่ใช่การอนุญาตให้ commit vendor data

### Exit checklist

- [x] มีเฉพาะ KBANK และ ADVANC ในขอบเขต release
- [x] Schema ตรง contract
- [x] Canonical primary key ไม่ซ้ำ
- [x] เรียงข้อมูลตามเวลาแบบ deterministic
- [x] Required fields ไม่มี null ที่ไม่ได้รับอนุญาต
- [x] ไม่มี incomplete bar ที่ contract ห้ามใช้
- [x] ทุกแถวมี source lineage
- [x] ไม่มี feature, target หรือ learned transformation ปะปน
- [x] ทั้งสองหุ้นมี coverage ตามที่อนุมัติ
- [x] Master dataset ผ่าน validation suite

**Phase gate:** Dataset ที่ผ่าน schema check แต่ไม่มี lineage, version หรือ coverage evidence ยังไม่ถือเป็น master dataset release

---

## Phase 8 — Point-in-Time และ Data-Leakage Acceptance

### วัตถุประสงค์

พิสูจน์ว่า master dataset รองรับการจำลองข้อมูลที่มีอยู่จริง ณ prediction cutoff และไม่ทำให้ task pipelines เห็นอนาคตโดยไม่ตั้งใจ

### งานที่ต้องทำ

- ทดสอบ query แบบ `as_of cutoff`
- ยืนยันว่า incomplete/current bar ไม่ถูกใช้
- ตรวจว่า daily timestamp ไม่ถูกตีความเป็นเวลาที่รู้ closing price
- ตรวจ session และ cutoff สำหรับ intraday
- ตรวจ `retrieved_at` และ data-availability semantics
- หากมี fundamentals ให้ใช้ announcement/publication time ไม่ใช่ period-end date อย่างเดียว
- Truncate future observations แล้วตรวจว่าค่า historical records ไม่เปลี่ยน
- สร้าง cutoff replay อย่างน้อยหนึ่งวันสำหรับทั้งสองหุ้น
- จัดทำ fields-at-cutoff matrix ว่าฟิลด์ใดทราบแล้ว, ยังไม่ทราบ หรือใช้ไม่ได้

### Output ที่ต้องส่งมอบ

- Point-in-time acceptance report
- Cutoff replay samples สำหรับ KBANK และ ADVANC
- Leakage-risk checklist
- Approved fields-at-cutoff matrix

### Exit checklist

- [x] ระบุได้ว่าแต่ละ field รู้ได้เมื่อใด
- [x] Query ณ cutoff ไม่เห็นข้อมูลอนาคต
- [x] Incomplete bar ถูก exclude ตาม contract
- [x] Daily close ไม่ถูกใช้ก่อนตลาดปิด
- [x] Corporate/fundamental data ที่ไม่มี publication time ไม่ได้รับอนุญาตให้ใช้
- [x] Historical records ไม่เปลี่ยนเมื่อ truncate future data
- [x] Cutoff replay ผ่านทั้ง KBANK และ ADVANC
- [x] Reviewer อนุมัติ point-in-time behavior

**Phase gate:** หาก replay ใช้ข้อมูลที่ยังไม่พร้อม ณ cutoff ต้องแก้ contract, completeness rule หรือ pipeline ก่อน release

---

## Phase 9 — Version, Release และ Reproducibility

### วัตถุประสงค์

ออก master dataset เป็น version ที่ระบุตัวตน ตรวจสอบย้อนหลัง และสร้างใหม่ได้โดยใช้ input/config/code ที่บันทึกไว้

### งานที่ต้องทำ

- กำหนด dataset version และ release date
- Freeze contract และ build config ของ release
- บันทึก input/output checksums
- บันทึก source และ actual coverage
- บันทึก preprocessing/normalization version
- บันทึก build timestamp และ timezone
- บันทึก Python version, code version และ commit เมื่อมี
- กำหนดคำสั่ง build ที่ทำซ้ำได้
- ตรวจ schema, row counts และ quality thresholds หลัง rebuild
- ตรวจ license ก่อน commit, share หรือ archive
- เก็บ reusable code/config และ small summaries ใน Git แทน large/vendor artifacts

### Output ที่ต้องส่งมอบ

- Versioned master dataset
- Release manifest
- Validation/quality report
- Reproduction instructions
- Change log
- Approval record

### Exit checklist

- [x] Dataset มี version ชัดเจน
- [x] Input/output checksums ครบ
- [x] ระบุ source และ actual coverage ได้
- [x] ระบุ config และ code version ได้
- [x] Build ซ้ำแล้วได้ schema และ row counts ตามเกณฑ์
- [x] ไม่มี secret อยู่ใน artifact, config หรือ log
- [x] ตรวจ license และ storage policy แล้ว
- [x] Documentation ตรงกับ release จริง
- [x] Task teams สามารถโหลด dataset ได้
- [x] Release ได้รับการอนุมัติ

**Phase gate:** ห้ามเรียกไฟล์ว่า final/master release หากไม่มี manifest, validation evidence และ reproduction path

---

## Phase 10 — Refresh, Monitoring และ Change Control

### วัตถุประสงค์

ควบคุมการเพิ่มข้อมูลใหม่โดยไม่ทำลาย raw history และ reproducibility ของ release เดิม

### งานที่ต้องทำ

- กำหนด refresh schedule และ expected data-freshness SLA
- ดึงข้อมูลแบบ append โดยไม่แก้ raw เดิม
- ตรวจ overlap, duplicate และ late-arriving records
- ตรวจ revised/backfilled records จาก provider
- เปรียบเทียบ schema และ metadata กับ release ก่อนหน้า
- ตรวจ coverage, freshness และ missing recent sessions
- รัน validation และ reconciliation ใหม่
- สร้าง version ใหม่เมื่อข้อมูลหรือ logic เปลี่ยน
- บันทึก incident, provider outage และ manual backfill
- ขอ cross-team approval เมื่อเปลี่ยน source, schema, interval, cutoff, calendar หรือ adjustment policy

### Output ที่ต้องส่งมอบ

- Refresh report
- Data-freshness report
- Revision/backfill log
- Schema-drift report
- Incident record เมื่อมี
- New dataset version เมื่อจำเป็น
- Change-approval record

### Exit checklist

- [x] ข้อมูลใหม่ไม่เขียนทับ raw เดิม
- [x] ตรวจ duplicate และ overlap แล้ว
- [x] ตรวจ schema drift แล้ว
- [x] ตรวจ late/revised data แล้ว
- [x] ตรวจ data freshness แล้ว
- [x] Validation และ reconciliation เป็น non-blocking (`PASS_WITH_WARNINGS`)
- [x] Release เดิมยัง reproduce ได้
- [x] ไม่พบ contract change; change approval เป็น `NOT_REQUIRED`
- [x] สร้าง refresh manifest และ revision/change-control logs แล้ว

**Phase gate:** การ refresh ที่เปลี่ยน historical values, schema หรือ semantics ต้องออก version ใหม่และห้าม overwrite release เดิม

---

## Definition of Done ของ Master Dataset

Master dataset ถือว่าเสร็จเมื่อหลักฐานพิสูจน์ได้ครบทุกข้อ:

- [x] Contract, source และ storage/license policy ได้รับการอนุมัติ
- [x] มีข้อมูล KBANK และ ADVANC ครบตาม approved coverage
- [x] Raw data immutable และมี provenance/checksum
- [x] Validation, reconciliation และ point-in-time acceptance ผ่าน
- [x] ไม่มี unresolved critical anomaly ใน final rows; anomaly ที่ทราบถูก exclude พร้อม ledger
- [x] ไม่มี task-specific feature, target หรือข้อมูลอนาคตปะปน
- [x] มี dataset version, manifest และ output checksum
- [x] Build ซ้ำได้จาก input/config/code ที่บันทึกไว้
- [x] Task 1–3 สามารถใช้ dataset เดียวกันเป็นฐานได้
- [x] ไม่มี secret หรือข้อมูลที่ผิดสิทธิ์ถูก commit/เผยแพร่
- [x] Reviewer อื่นสามารถตรวจสอบและยืนยันผลได้จาก evidence ใน clean delivery folder

## สิ่งที่ห้ามทำ

- เริ่มสร้าง final dataset ก่อน contract และ source decision ได้รับการอนุมัติ
- ใช้ Yahoo Finance เป็น final source โดยไม่ตรวจ coverage, semantics, license และ official sample
- พึ่ง default ของ `auto_adjust` หรือ provider parameter ที่เปลี่ยนความหมายของราคา
- ผสม adjusted close กับ raw open/high/low โดยไม่ประกาศ semantics
- ตีความ daily timestamp เป็นเวลาที่ closing price พร้อมใช้งาน
- แทน missing ทุกชนิดด้วยศูนย์
- Forward-fill holiday, intermission, suspension หรือ provider outage เป็นการซื้อขาย
- ใช้ incomplete/current bar เป็น model input
- แก้, clamp, drop หรือ impute anomaly โดยไม่บันทึก
- เขียนทับ raw file หรือ dataset release เดิม
- ใส่ feature, target, scaler หรือ split labels ลง master dataset
- Join fundamental data ด้วย period-end date โดยไม่ใช้ publication time
- Commit API key, credential หรือ vendor data ที่ไม่มีสิทธิ์เผยแพร่
- ประกาศว่า dataset พร้อมใช้โดยไม่มี manifest และ validation evidence

## Phase Review Record

เมื่อปิดแต่ละ phase ให้บันทึกอย่างน้อย:

```text
Phase:
Status: PASS | PASS_WITH_WARNINGS | FAIL
Owner:
Reviewer:
Approved by:
Reviewed at:
Inputs:
Outputs:
Evidence/links:
Warnings:
Open issues:
Next phase authorized: yes | no
```

Warning ต้องมี owner และแผนจัดการ หาก warning มีผลต่อ schema, cutoff, source semantics, legal rights หรือ point-in-time correctness ให้ยกระดับเป็น blocking issue และห้ามอนุญาต phase ถัดไป

### Phase 2 review record — historical `1d` coursework release (`2026-08-25`)

บันทึกส่วนนี้เป็น historical record ก่อน contract amendment วันที่ `2026-09-01`; ใช้เป็นหลักฐาน
ของการประเมินเดิม ไม่ใช่ decision ปัจจุบันสำหรับ intraday

```text
Phase: Phase 2 — Source evaluation and decision (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Claude Code
Approved by: big
Reviewed at: 2026-08-25
Inputs: Yahoo Chart samples, SET historical-trading samples, Google Finance quote snapshots
Outputs: source suitability decision, symbol mapping, comparison audit, deferred 30m scope
Evidence/links: data/docs/DATA_DISCOVERY.md; data/docs/DATA_SOURCES.md; data/raw/probe/source-comparison/20260825T105249Z/
Warnings: four unresolved OHLC anomalies; no full-range fallback is accepted as a coursework exception; no final 30m source
Open issues: Phase 4 reconciliation/quarantine for the four OHLC anomalies; 30m independent fallback, bar semantics and pre-cutoff stability
Next phase authorized: yes for 1d; no for 30m final release
```

### Phase 3 review record — current `1d` coursework release

```text
Phase: Phase 3 — Raw ingestion (1d scope)
Status: PASS
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Inputs: configs/default.yaml; configs/symbols.yaml; Yahoo Chart endpoint
Outputs: immutable raw responses, per-symbol manifests, retrieval log and run manifest
Evidence/links: data/raw/yahoo/20260825T121909129585Z/ (private ignored artifact)
Coverage: KBANK 2,435 rows and ADVANC 2,435 rows; 2016-08-25 through 2026-08-25
Checks: no null OHLCV rows; no duplicate timestamps; raw SHA-256 values verified
Warnings: four known Yahoo OHLC anomalies must be reconciled or quarantined in Phase 4
Open issues: raw quality validation and anomaly ledger belong to Phase 4
Next phase authorized: yes for Phase 4 raw validation
```

### Phase 4 review record — current `1d` coursework release

```text
Phase: Phase 4 — Raw validation (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Inputs: Phase 3 run 20260825T121909129585Z
Outputs: validation report, summary statistics, coverage matrix, anomaly ledger and quarantine ledger
Evidence/links: data/raw/validation/20260825T123355776656Z/ (private ignored artifact)
Coverage: 4,870 rows total; 2,435 rows per symbol; no null OHLCV or duplicate timestamps
Quarantine: 4 OHLC_RANGE rows (KBANK 3; ADVANC 1)
Warnings: 145 ZERO_VOLUME rows (KBANK 83; ADVANC 62) retained for Phase 6 reconciliation
Open issues: time-aware tick-size check, official calendar/no-trade classification and cross-source anomaly reconciliation
Next phase authorized: yes for Phase 5, provided all four quarantine keys are excluded
```

### Phase 5 review record — current `1d` coursework release

```text
Phase: Phase 5 — Normalize and clean (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Inputs: Phase 3 run 20260825T121909129585Z; Phase 4 validation 20260825T123355776656Z
Outputs: canonical per-symbol Parquet, transformation manifest, column mapping, cleaning report, quarantine report and raw-to-normalized lineage
Evidence/links: data/processed/daily/20260825T125500000000Z/ (private ignored artifact)
Coverage: 4,870 input rows; 4,866 normalized rows; KBANK 2,432 and ADVANC 2,434
Checks: canonical schema, Asia/Bangkok timestamp, trade_date, precision-preserving decimals, deterministic deduplication, no imputation/forward-fill, lineage and post-transform Parquet readback
Warnings: four Phase 4 OHLC_RANGE rows excluded; 145 ZERO_VOLUME rows retained in the warning ledger
Open issues: calendar/no-trade classification, corporate actions and cross-source reconciliation belong to Phase 6
Next phase authorized: yes for Phase 6 reconciliation; no final master-dataset release yet
```

### Phase 6 review record — current `1d` coursework release

```text
Phase: Phase 6 — Calendar, corporate actions and source reconciliation (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Inputs: Phase 5 normalized release 20260825T125500000000Z; Phase 4 validation 20260825T123355776656Z; SET comparison sample 20260825T105249Z
Outputs: calendar reference, source reconciliation report, corporate-action ledger and anomaly-resolution ledger
Evidence/links: data/processed/reports/reconciliation-20260825T130000000000Z/ (private ignored artifact)
Checks: 4 OHLC failures remain quarantined, 117 SET overlap rows per symbol have zero close differences, source precedence and volume semantics are documented
Warnings: 145 zero-volume rows found; 14 symbol-rows match known 2026 SET holidays and 131 remain unresolved provider warnings; 40 Yahoo corporate-action events remain unverified against the complete official SET ledger
Open issues: full historical SET calendar/corporate-action verification and a policy decision for unresolved provider zero-volume rows
Next phase authorized: no final master-dataset release; draft assembly may proceed only with warnings preserved and no feature/target creation
```

### Phase 7 review record — current `1d` coursework release

```text
Phase: Phase 7 — Draft canonical master dataset (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Inputs: Phase 5 normalized release 20260825T125500000000Z; Phase 6 reconciliation 20260825T130000000000Z
Outputs: draft master Parquet, manifest, quality report, coverage report, lineage summary and exclusion ledger
Evidence/links: data/processed/master/master-prices-v1-draft-20260825T131500000000Z/ (private ignored artifact)
Coverage: KBANK 2,349 rows and ADVANC 2,372 rows; both cover 2016-08-25 through 2026-08-25
Checks: 4,721 rows; canonical schema; unique primary keys; deterministic order; no required nulls/incomplete bars/zero volume/downstream columns; output SHA-256 verified
Warnings: 145 zero-volume source rows excluded from the draft (131 provider-unresolved; 14 official-holiday symbol rows); official corporate-action verification remains incomplete
Open issues: complete corporate-action verification before final release
Next phase authorized: yes for Phase 8 point-in-time acceptance on this draft; no final dataset release yet
```

### Phase 8 review record — current `1d` coursework release

```text
Phase: Phase 8 — Point-in-time and data-leakage acceptance (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Inputs: Phase 7 draft master master-prices-v1-draft-20260825T131500000000Z
Outputs: point-in-time acceptance report, cutoff replay, leakage-risk checklist and fields-at-cutoff matrix
Evidence/links: data/processed/reports/acceptance-20260825T133000000000Z/ (private ignored artifact)
Replay: 2026-08-25 15:45 Asia/Bangkok; 4,719 of 4,721 rows available; same-day rows excluded for KBANK and ADVANC; latest available trade date is 2026-08-24 for both symbols
Checks: no same-day/future/incomplete rows, historical truncation stability passed, blind-test boundary respected and both symbol replays passed
Warnings: retrieved_at is a 2026 backfill audit timestamp rather than proof of original historical availability; adjusted_close is not approved until corporate actions are verified
Open issues: corporate-action verification and release reproducibility/version evidence
Next phase authorized: yes for Phase 9 draft version/reproducibility work; no final release yet
```

### Phase 9 review record — current `1d` coursework release

```text
Phase: Phase 9 — Draft version and reproducibility (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Codex
Approved by: not approved as final
Reviewed at: 2026-08-25
Inputs: Phase 5 normalized 20260825T125500000000Z; Phase 6 reconciliation 20260825T130000000000Z; Phase 7 master draft; Phase 8 acceptance 20260825T133000000000Z; configs/default.yaml; configs/symbols.yaml
Outputs: release manifest, reproducibility report, input/output checksums, load smoke test, reproduction instructions, changelog and rebuilt master
Evidence/links: data/processed/reports/release-20260825T134500000000Z/ (private ignored artifact); data/docs/REPRODUCIBILITY.md
Rebuild: 4,721 rows; schema and symbol counts match; canonical and rebuilt SHA-256 both 39375fc4d6c0115f1068f16608cc7afdd01271cf4128a46d1f57b4262531192c
Checks: deterministic rebuild, task load, secret scan, point-in-time acceptance, checksum/config capture all pass
Warnings: Phase 9 code is recorded as 3f49c01+uncommitted-phase9; corporate-action verification remains incomplete
Open issues: commit/version Phase 9 code and complete corporate-action verification before final approval
Next phase authorized: yes for draft Phase 10 refresh/change-control work; no final release yet
```

Phase 9 implementation was subsequently committed as `c81e071`; the generated release evidence
is retained immutably with its original pre-commit code label.

### Phase 10 review record — baseline `1d` monitor

```text
Phase: Phase 10 — Refresh monitoring and change control (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Codex
Approved by: big for Phase 10 execution; final release not approved
Reviewed at: 2026-08-25
Inputs: Phase 3 run 20260825T121909129585Z; prior Yahoo snapshot 20260825T105249Z; Phase 4 validation; Phase 6 reconciliation; Phase 9 release 20260825T134500000000Z
Outputs: refresh report/manifest, data-freshness report, revision/backfill log, schema-drift report, incident log and change-approval record
Evidence/links: data/processed/reports/monitoring-20260825T141500000000Z/ (private ignored artifact); data/docs/MONITORING.md
Checks: 4,870 overlap rows; raw checksums match; duplicate/revision/backfill/missing rows = 0; schema stable; freshness through 2026-08-25; previous release reproducible
Version decision: new_dataset_version_required=false; existing raw and release were not mutated
Warnings: Phase 4, Phase 6 and Phase 9 remain PASS_WITH_WARNINGS; release is not approved as final
Open issues: complete corporate-action verification and obtain final-release approval
Next phase authorized: yes for scheduled read-only monitoring; no final release yet
```

### Final V1 review record — historical exclusion-based `1d` release (`2026-08-25`)

บันทึกส่วนนี้เป็น historical record ก่อน contract amendment วันที่ `2026-09-01`; V1 ยังคงเป็น
daily-only release และไม่ได้สร้าง intraday dataset

```text
Phase: Final V1 — Approved master dataset (1d scope)
Status: PASS
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Inputs: Phase 7 draft master-prices-v1-draft-20260825T131500000000Z; Phase 8 acceptance 20260825T133000000000Z; Phase 9 evidence 20260825T134500000000Z; configs/default.yaml; configs/symbols.yaml
Outputs: master_prices_v1.parquet, manifest, quality, coverage, lineage, exclusions, checksums, reproduction, approval and FINAL_REPORT_V1.md
Evidence/links: data/processed/master/master-prices-v1/ (private ignored artifact); data/docs/REPRODUCIBILITY.md
Rows: raw 4,870; OHLC quarantine 4; zero-volume exclusions 145; final 4,721 (KBANK 2,349; ADVANC 2,372)
Policy: raw unadjusted OHLCV; adjusted_close omitted; no imputation/forward-fill; documented gaps accepted; 30m deferred
Checks: schema/key/order/completeness/lineage, positive volume, leakage acceptance and byte-identical rebuild pass
Warnings: none blocking under the approved exclusion policy
Open issues: corporate-action verification remains required before any adjusted-price dataset; production feed and 30m remain out of scope
Next phase authorized: yes for Task 1–3 feature/target pipelines using cutoff-safe daily rows
```

### Derived evaluation split review record

```text
Phase: Derived evaluation split — train/valid/test (1d scope)
Status: APPROVED
Owner: big
Reviewer: Codex
Approved by: big
Reviewed at: 2026-08-25
Policy: chronological trade_date split with shared boundaries; target before split; learned preprocessing fit on train only
Boundaries: train < 2023-08-26; valid 2023-08-26 to < 2025-02-26; test 2025-02-26 to < 2026-09-26; blind test starts 2026-09-26
Expected rows: train 3,404; valid 601; test 716; reserved blind rows 0 in current V1
Evidence/links: data/processed/master/master-prices-v1-splits/ (private ignored artifact); data/docs/REPRODUCIBILITY.md
Next phase authorized: yes for Task 1–3 model development
```
