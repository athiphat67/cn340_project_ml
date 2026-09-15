# Data Discovery — KBANK และ ADVANC

เอกสารนี้บันทึกผลสำรวจข้อมูลจริงเพื่อเลือก source และสร้าง master dataset ขอบเขตปัจจุบันมีเฉพาะ `KBANK` และ `ADVANC`; ยังไม่มีการสร้าง feature, target หรือ train/validation/test split

วันที่ตรวจ: **2026-08-25**

Contract update: เมื่อ `2026-09-01` ทีมอนุมัติให้ใช้ intraday `10m` แทน `30m` สำหรับ master
dataset รุ่นถัดไป ข้อมูลสำรวจ `30m` ในเอกสารนี้เป็น historical evidence ที่ไม่ใช่ contract
ปัจจุบัน และยังต้องทำ discovery/source validation ใหม่สำหรับ `10m`

Timezone ที่ใช้แสดงผล: **Asia/Bangkok**

## คำถามที่ต้องตอบ

1. แต่ละ source ระบุหุ้นทั้งสองตัวด้วย symbol ใด
2. มีข้อมูล OHLCV รายวันและ intraday ย้อนหลังเพียงใด
3. timestamp, session, missing row และ corporate action แสดงอย่างไร
4. ข้อมูลผ่าน invariants ขั้นต่ำหรือไม่
5. source เหมาะกับ prototype หรือ daily coursework release ของโปรเจกต์

## ยืนยันตัวตนของหลักทรัพย์

SET ใช้ symbol `KBANK` สำหรับ KASIKORNBANK PUBLIC COMPANY LIMITED ในกลุ่ม Financials / Banking และใช้ `ADVANC` สำหรับ ADVANCED INFO SERVICE PUBLIC COMPANY LIMITED ในกลุ่ม Technology / Information & Communication Technology ([KBANK factsheet](https://www.set.or.th/en/market/product/stock/quote/KBANK/factsheet), [ADVANC factsheet](https://www.set.or.th/en/market/product/stock/quote/ADVANC/factsheet))

Canonical symbol ภายในโปรเจกต์จึงเป็น `KBANK` และ `ADVANC` ส่วน Yahoo Finance ใช้ `KBANK.BK` และ `ADVANC.BK` เป็น source symbol ต้องเก็บทั้งสองค่าเพื่อไม่ให้ suffix ของผู้ให้บริการปะปนกับรหัสหลักทรัพย์ของ SET

## Official SET sample inspection

ตรวจ sample file และ data specification ของ SET แล้วพบว่า:

- OAQ EOD API ใช้ `tradeDate`, `symbol`, `open`, `high`, `low`, `lastTradedPrice`, `turnoverQuantity`, `turnoverValue`, corporate-action code และสถานะหลักทรัพย์ โดยเรียกด้วย API key ([OAQ Data Specification V1.3](https://media.set.or.th/set/Documents/2023/Apr/07_1_OAQ_Specification.pdf))
- Historical trading sample ของ SET มี Trade Date, Stock Name, Prior/Open/High/Low/Closed Price, trading volume/value, Adjusted Factor, Par, Listed Shares และสถิติพื้นฐาน ([SET Historical Data Request](https://www.set.or.th/en/services/connectivity-and-data/data/historical))
- Security Profile and Corporate Action service แยก symbol, orderbook ID, par value, instrument state และเหตุการณ์ เช่น dividend, split/par change, rights offering และ symbol change ([Security Profile and Corporate Action Specification](https://media.set.or.th/set/Documents/2022/Jul/02_1_Reference_Data_Specification.pdf))

ข้อสรุป: schema ทางการมีข้อมูลมากกว่า OHLCV และรองรับการตรวจ corporate action/สถานะการซื้อขาย แต่การดึงข้อมูลจริงแบบต่อเนื่องต้องมี subscription หรือการติดต่อ SET ก่อน

## Yahoo Finance / yfinance audit

Yahoo ถูกตรวจในฐานะ practical source สำหรับ daily coursework release แต่ไม่ใช่ source ทางการของ SET การ audit เรียกข้อมูล chart ของ `KBANK.BK` และ `ADVANC.BK` โดยตรง แล้วตรวจ timestamp และค่า OHLCV โดยไม่เขียน dataset ลง repository

เอกสาร yfinance ระบุว่า intraday ย้อนหลังได้ไม่เกิน 60 วัน, `auto_adjust` มีค่าเริ่มต้นเป็น `True`, สามารถขอ corporate actions ได้ และ library นี้ไม่ได้รับการรับรองจาก Yahoo; ข้อมูลมีวัตถุประสงค์สำหรับ research/education และต้องตรวจข้อกำหนดการใช้งานของ Yahoo ([download API](https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html), [legal disclaimer](https://ranaroussi.github.io/yfinance/index.html))

### Daily: ช่วงย้อนหลัง 10 ปี

| Check | KBANK.BK | ADVANC.BK |
|---|---:|---:|
| Rows | 2,435 | 2,435 |
| ช่วงเวลา (Bangkok) | 2016-08-25 ถึง 2026-08-25 | 2016-08-25 ถึง 2026-08-25 |
| Null OHLCV rows | 0 | 0 |
| Duplicate timestamps | 0 | 0 |
| Zero-volume rows | 83 | 62 |
| Dividend events ที่ response ส่งกลับ | 20 | 20 |
| Rows ที่ adjusted close ต่างจาก close | 2,344 | 2,430 |
| วันที่มีข้อมูลเฉพาะหุ้นตัวเดียว | 0 | 0 |

Metadata ที่ response ส่งกลับระบุ exchange `SET`, currency `THB`, timezone `Asia/Bangkok` และ daily timestamp ปรากฏเวลา 10:00:00 ตามเวลา Bangkok ทุกแถว จึงต้องแปลง daily timestamp เป็น **trade date** ไม่ใช่ตีความเป็นราคาที่ทราบเวลา 10:00 น.

### OHLC invariant failures

พบวันที่ `close` อยู่นอกช่วง `[low, high]` ดังนี้:

| Symbol | Trade date | Open | High | Low | Close |
|---|---|---:|---:|---:|---:|
| KBANK.BK | 2021-03-01 | 143.50 | 144.50 | 142.00 | 141.50 |
| KBANK.BK | 2023-09-12 | 129.50 | 129.50 | 128.50 | 128.00 |
| KBANK.BK | 2023-10-11 | 126.50 | 128.00 | 126.00 | 128.50 |
| ADVANC.BK | 2023-07-18 | 222.00 | 224.00 | 221.00 | 225.00 |

ค่ากลุ่มนี้อาจมาจากการปรับราคาไม่สอดคล้องกันหรือปัญหาของ source ยังห้ามแก้เองจนกว่าจะเทียบกับข้อมูล SET ในวันเดียวกัน นี่เป็นเหตุผลที่ Yahoo ไม่ควรถูกยกระดับเป็น final source โดยไม่มี cross-source reconciliation

### 15-minute: ช่วงย้อนหลัง 60 วัน

| Check | KBANK.BK | ADVANC.BK |
|---|---:|---:|
| Response rows | 1,515 | 1,515 |
| Complete OHLCV rows | 1,161 | 1,161 |
| Rows ที่ OHLCV เป็น null | 354 | 354 |
| วันที่มี complete rows | 56 | 56 |
| Duplicate timestamps | 0 | 0 |

ข้อสังเกต:

- ในวันซื้อขายปกติพบ complete bars ประมาณ 21 แถว ตั้งแต่ 10:00 ถึง 16:15
- มี null grid ห้าแถวต่อวันช่วง 12:30–13:30 ซึ่งสอดคล้องกับช่วง intermission แต่ต้องอ้างอิง trading calendar ก่อนจำแนกเป็น missing โดยอัตโนมัติ
- Yahoo ส่ง bar ที่ label 13:45 ทั้งที่ SET ระบุ random opening ของ session บ่ายอยู่ช่วง 13:55–14:00 จึงต้องยืนยันว่า provider ใช้ label เป็นช่วงเริ่มหรือช่วงสิ้นสุดก่อนกำหนด cutoff
- วันที่ 2026-07-28, 2026-07-29 และ 2026-08-12 มี 26 null rows ทั้งวัน ต้องยืนยันกับปฏิทิน SET ก่อนจัดเป็น non-trading day
- แถวสุดท้ายของวันที่ตรวจเป็น partial bar ระหว่าง session และ timestamp ไม่ลงขอบ 15 นาที จึงต้องมีกฎห้าม ingest incomplete bar
- ข้อจำกัดย้อนหลัง 60 วันทำให้ Yahoo/yfinance ไม่เพียงพอสำหรับการ backfill intraday ระยะยาวของโปรเจกต์

SET ระบุว่าหุ้นไทยมีสอง trading sessions ต่อวัน: session แรกเปิดแบบสุ่มระหว่าง 09:55–10:00 ถึง 12:30 และ session สองเปิดแบบสุ่มระหว่าง 13:55–14:00 ถึง 16:30 ก่อน pre-close และ random close ระหว่าง 16:35–16:40 ([SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)) ขอบแท่งราคาและ cutoff จึงต้องออกแบบจาก session ทางการ ไม่ใช่อนุมานจาก Yahoo เพียงอย่างเดียว

## Source decision ณ ตอนนี้

| Source | บทบาทที่เสนอ | สถานะ |
|---|---|---|
| SET website | official validation สำหรับ EOD, current quote, calendar และ session | หน้าเว็บเรียก internal JSON endpoint สำหรับ EOD 6 เดือนซึ่งใช้ทำ local cross-check ได้ แต่ endpoint นี้ไม่มี public API contract และไม่มี `30m` |
| SET academic data request | candidate สำหรับ official EOD/intraday primary | ควรยื่นขอ; อาจสนับสนุนทั้งหมดหรือคิดราคาปกติ |
| SET OAQ / SMART Marketplace / Historical Data | แหล่งอ้างอิงหลักสำหรับราคา, session, corporate action และ reconciliation | ไม่มี subscription; paid products ใช้ไม่ได้ในขอบเขตปัจจุบัน |
| Settrade Open API | candidate สำหรับ realtime/historical market data ผ่าน broker | ไม่มี broker API entitlement |
| Yahoo Finance / yfinance | primary สำหรับ daily coursework `1d` 10 ปี; prototype สำหรับ `30m` ภายใน 60 วัน | ใช้ได้แบบมีข้อจำกัด; ไม่ใช่ production/final feed |
| SET/SEC/company filings | fundamentals และเวลาที่ข้อมูลถูกเผยแพร่ | พิจารณาหลัง price-source decision |

## Phase 2 free-access verification

วันที่ตรวจ: `2026-08-25`

Access record ของทีม:

- มี Oanor SET API Free subscription สำหรับการทดสอบ live snapshot; historical ingestion ยังคงใช้ Yahoo daily ตาม contract เดิม
- ไม่มี Settrade Open API entitlement
- จำกัดการพิจารณาไว้ที่ source ฟรี และไม่สมัครหรือซื้อบริการในการตรวจรอบนี้

ทดลองเรียก Yahoo chart response แบบไม่ใช้ credential สำหรับ `KBANK.BK` และ `ADVANC.BK`
ที่ interval `30m`/ช่วง `60d` และ `1d`/ช่วง `max` รวมสี่ combination โดยไม่เขียน response
ลงไฟล์ ทุก request จบด้วย HTTP `429 Too Many Requests` จึงไม่มี sample ใหม่สำหรับยืนยัน
row count, actual coverage หรือ bar semantics ในรอบนี้ เหตุการณ์นี้ยืนยันว่า endpoint ฟรีไม่มี
availability ที่พึ่งพาได้สำหรับงานเวลา `15:45` หากไม่มี cache และ fallback

เอกสาร `yfinance` ระบุว่า `30m` ย้อนหลังได้ไม่เกิน 60 วันและ implementation ดึง `15m`
มา resample เป็น `30m` ดังนั้น audit `15m` ก่อนหน้านี้ยังไม่ถือเป็นหลักฐานว่า canonical `30m`
ผ่าน bar-boundary/completeness gate ต้องทดสอบใหม่เมื่อ endpoint พร้อมใช้งาน
([download API](https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html),
[history implementation](https://github.com/ranaroussi/yfinance/blob/main/yfinance/scrapers/history.py)).

ไม่ได้ติดตั้ง `yfinance` หรือ dependency ใหม่ และไม่ได้ทดสอบบน Python 3.11 ใน repository;
PyPI ระบุ Python 3.11 compatibility สำหรับรุ่นปัจจุบัน แต่สถานะของโปรเจกต์ยังเป็น
`declared compatible, not verified`
([yfinance on PyPI](https://pypi.org/project/yfinance/)).

## Phase 2 multi-source pull และ comparison

วันที่ดึงรอบที่ใช้สรุปผล: `2026-08-25T10:52:49Z` (`17:52:49` เวลาไทย)

รัน source comparison เดิมที่ `data/raw/probe/source-comparison/20260825T105249Z/` โดยใช้
สคริปต์ทดลองในช่วงก่อนหน้า
และไม่ติดตั้ง dependency เพิ่ม Raw response ถูกเก็บแบบ timestamped และเปิดไฟล์ด้วยโหมด
ห้ามเขียนทับ โฟลเดอร์นี้ถูก `.gitignore` ป้องกันไม่ให้ commit ข้อมูล vendor

แหล่งที่ดึงได้จริงมีสามบทบาท:

1. Yahoo Chart endpoint สำหรับ historical `1d` และ `30m`
2. internal JSON endpoint ที่หน้า SET historical trading เรียก สำหรับ official `1d` 6 เดือน
3. Google Finance HTML สำหรับ current-quote cross-check เท่านั้น ไม่ใช้เป็น historical pipeline

การขอ Yahoo `range=max` พร้อม `interval=1d` คืน `dataGranularity=1mo` ในรอบสำรวจ
จึงห้ามใช้รูปแบบนั้น สคริปต์ใช้ `period1=0`, `period2=<retrieval time>` และ `interval=1d`
ซึ่ง response ยืนยัน `dataGranularity=1d`

### Coverage และ quality

| Symbol/source | Rows | ช่วงวันที่ | Null OHLCV | Duplicate | Zero volume | OHLC invariant failure |
|---|---:|---|---:|---:|---:|---:|
| KBANK Yahoo `1d` | 6,603 | 2000-01-04 ถึง 2026-08-25 | 0 | 0 | 194 | 3 |
| ADVANC Yahoo `1d` | 6,603 | 2000-01-04 ถึง 2026-08-25 | 0 | 0 | 167 | 1 |
| KBANK Yahoo `30m` | 768 (complete 616) | 2026-06-04 ถึง 2026-08-25 | 152 | 0 | 1 | 0 |
| ADVANC Yahoo `30m` | 768 (complete 616) | 2026-06-04 ถึง 2026-08-25 | 152 | 0 | 1 | 0 |
| KBANK SET `1d` | 117 | 2026-02-25 ถึง 2026-08-24 | 0 | 0 | 0 | 0 |
| ADVANC SET `1d` | 117 | 2026-02-25 ถึง 2026-08-24 | 0 | 0 | 0 | 0 |

OHLC invariant failures ของ Yahoo `1d` เป็นสี่แถวเดิมที่บันทึกไว้ข้างต้น ส่วน SET ไม่มี
failure ในช่วงที่ดึงมา Yahoo และ SET มีวันซ้อนทับ 117 วันต่อหุ้น และ `close` ตรงกัน
**117/117 วันสำหรับทั้ง KBANK และ ADVANC** โดยมี maximum absolute difference เท่ากับศูนย์

Yahoo `30m` มี complete bars 56 วันที่ข้อมูล 152 null ต่อหุ้นประกอบด้วย grid เวลา 12:30
และ 13:00 เกือบทุกวัน, วันหยุด 2026-07-28, 2026-07-29 และ 2026-08-12 ที่เป็น null ทั้งวัน
รวมถึง 2026-07-10 ที่ขาดเพิ่มหนึ่ง bar ข้อมูลของหุ้นสองตัวมีรูปแบบ null เหมือนกัน แต่ยังห้าม
สรุปว่า null ทุกแถวถูกต้องจนกว่าจะจับคู่กับ official SET calendar และยืนยันความหมายของ bar label

Google Finance แสดง quote ขณะดึงเป็น KBANK 253.00 บาท และ ADVANC 361.00 บาท ข้อมูลนี้เป็น
snapshot คนละ grain กับ official EOD จึงไม่ถูกนำไปคำนวณ daily-close agreement

### Source recommendation หลังเห็นข้อมูลจริง

- **`1d`:** Yahoo เหมาะที่สุดสำหรับ local coursework training เพราะย้อนหลังได้ยาวและ close
  ตรงกับ SET ทุกแถวที่ซ้อนทับ แต่ต้องใช้ SET เป็น official validation, แยกตรวจสี่แถว OHLC
  ผิดกฎ และยังต้องให้อาจารย์/ทีมยอมรับข้อจำกัดการใช้ Yahoo ก่อนยกระดับเป็น final source
- **`30m`:** รอบนี้มี Yahoo เป็น automated source เพียงรายเดียว จึงใช้สร้าง prototype ได้แต่ยัง
  เรียกว่า “ดีที่สุด” ไม่ได้ เพราะไม่มี independent intraday source สำหรับ comparison
- **SET:** เป็นแหล่งอ้างอิง official ที่ดีที่สุด แต่ coverage ฟรีเพียง 117 แถวใน response รอบนี้
- **Google Finance:** ใช้ sanity check ด้วยคนเท่านั้น ไม่ใช้สร้าง master dataset

## Phase 2 gate review — daily (`1d`) coursework release

```text
Phase: Phase 2 — Source evaluation and decision (1d scope)
Status: PASS_WITH_WARNINGS
Owner: big
Reviewer: Claude Code
Approved by: big
Reviewed at: 2026-08-25
Next phase authorized: yes for 1d; no for 30m final release
```

Decision:

- Historical `1d` primary source selected: Yahoo Chart endpoint using `KBANK.BK` and `ADVANC.BK`
- Dataset window selected: `2016-08-25` ถึง `2026-08-25` (ย้อนหลัง 10 ปี ณ วันที่ตัดสินใจ)
- Official validator: SET historical-trading response using canonical `KBANK` and `ADVANC`
- Manual quote cross-check: Google Finance
- Current Phase 3 scope: selected `1d` 10-year dataset only; do not create a `30m` master-dataset release from this gate

Evidence:

- Yahoo has 6,603 daily rows per symbol from `2000-01-04` through `2026-08-25`
- SET has 117 daily rows per symbol from `2026-02-25` through `2026-08-24`
- Yahoo and SET close values match 117/117 overlapping days for both symbols
- Raw response, source URLs, retrieval time and comparison summary are recorded in
  `data/raw/probe/source-comparison/20260825T105249Z/` (local ignored artifact)

Warnings and open issues:

- Yahoo has four unresolved OHLC invariant failures outside the free SET overlap window
- Team accepts storing raw Yahoo data inside the private repository for coursework; raw vendor
  files are not published or redistributed outside the team
- No independent fallback source covers the full selected 10-year range; this is an accepted
  documented exception for coursework and is not a production-reliability claim
- Volume policy: retain `Yahoo-reported daily volume` as provider data, do not claim equivalence
  with SET's all-trading-method volume, and do not use volume as a feature until independently
  reconciled
- `30m` remains blocked because no independent free fallback, contractual bar semantics, or stable
  pre-cutoff availability has been established

## Deferred decisions for `30m`

1. final primary/fallback source พร้อมสิทธิ์เก็บและใช้ข้อมูลในงานกลุ่ม
2. actual `30m` bar boundary, partial-bar behavior และ fallback เมื่อ Yahoo 429
3. volume scope และ corporate-action completeness ของ intraday source
4. Python 3.11 installation test ของ client ที่จะใช้จริง

## สิ่งที่ยังไม่ได้ทำ

- สร้าง raw comparison run แบบ local แล้ว แต่ไม่ได้ commit raw dataset
- ไม่ได้สร้าง master dataset
- ไม่ได้สร้าง feature หรือ target
- ไม่ได้แบ่ง train/validation/test
- ยังไม่ได้ตัดสินใจซื้อหรือสมัครบริการข้อมูลใด
- ไม่ได้ติดตั้ง `yfinance` หรือเพิ่ม dependency
- raw response ของ comparison run ถูกเก็บ local แล้ว แต่ไม่ commit หรือเผยแพร่

## Phase 3 raw-ingestion handoff

Phase 3 run `20260825T121909129585Z` ดึง Yahoo daily raw data ช่วง `2016-08-25` ถึง
`2026-08-25` สำเร็จทั้งสองหุ้น ได้ 2,435 แถวต่อหุ้น ไม่มี null OHLCV หรือ timestamp ซ้ำ
Raw response, per-symbol manifest, SHA-256 checksum และ retrieval log อยู่ใน
`data/raw/yahoo/<run-id>/` ซึ่งเป็น private ignored artifact ขั้นถัดไปคือ Phase 4 ตรวจ raw
quality และสร้าง anomaly ledger โดยยังห้าม normalize หรือแก้สี่ OHLC anomalies แบบเงียบ ๆ

## Phase 4 raw-validation handoff

Phase 4 validation `20260825T123355776656Z` ปิดแบบ `PASS_WITH_WARNINGS` จากทั้งหมด 4,870
แถว พบสี่ `OHLC_RANGE` failures ตรงกับ discovery เดิมและย้ายเข้า quarantine แล้ว ส่วน
zero-volume 145 แถวถูกเก็บเป็น `WARN` โดยไม่ตีความเป็น missing/no-trade จนกว่าจะ reconcile
กับ official SET calendar ใน Phase 6 Phase 5 ทำ normalization ต่อได้เฉพาะแถวที่ไม่อยู่ใน
quarantine และห้ามแก้ raw values

## Phase 5 normalization handoff

Phase 5 normalization run `20260825T125500000000Z` ปิดแบบ `PASS_WITH_WARNINGS` จาก input
4,870 แถว เหลือ canonical Parquet 4,866 แถว (KBANK 2,432; ADVANC 2,434) โดย exclude
quarantine ทั้งสี่แถวแบบ deterministic, ไม่ทำ imputation/forward-fill และเก็บ raw-to-
normalized lineage ครบทุกแถว ผลลัพธ์แยก raw price กับ `adjusted_close` และยังไม่มี feature
หรือ target

Warnings เดิมคือ zero-volume 145 แถว ซึ่งยังไม่ถูกตีความว่าเป็น no-trade หรือ missing
จนกว่าจะ reconcile กับ official SET calendar ใน Phase 6 ขั้นถัดไปคือ Phase 6 calendar,
corporate-action และ cross-source reconciliation ก่อนประกอบ master dataset

## Phase 6 reconciliation handoff

Phase 6 run `20260825T130000000000Z` ปิดแบบ `PASS_WITH_WARNINGS` ผลคือ OHLC anomalies 4
แถวถูกคงไว้ใน quarantine, SET close comparison มี overlap 117 แถวต่อ symbol และต่างกัน
0 แถว, และกำหนด source precedence เป็น Yahoo historical primary กับ SET validation sample

Zero-volume 145 แถวถูกแยกเป็น 14 symbol-rows ที่ตรงกับ known SET holidays และ 131 provider
warnings ที่ยัง unresolved โดยห้าม impute หรือเรียกว่า no-trade อัตโนมัติ นอกจากนี้พบ Yahoo
corporate-action events 40 รายการ แต่ยังไม่ยืนยันกับ SET rights/benefits ledger ครบถ้วน
ดังนั้นยังไม่อนุญาต final master dataset; หากทำ draft assembly ต้องพก warning ledger ไปด้วย

## Phase 7 draft-master handoff

Phase 7 dataset version `master-prices-v1-draft-20260825T131500000000Z` ปิดแบบ
`PASS_WITH_WARNINGS` โดยรวม canonical data ของ KBANK และ ADVANC เป็น long-format Parquet
4,721 แถว หลัง exclude zero-volume 145 แถวจาก model-ready draft แต่ยังเก็บ exclusion และ
upstream evidence ครบถ้วน

KBANK เหลือ 2,349 แถวและ ADVANC 2,372 แถว ทั้งคู่ยังครอบคลุม `2016-08-25` ถึง
`2026-08-25` Dataset ผ่าน schema, uniqueness, ordering, completeness, lineage และ checksum
checks แล้ว ไม่มี feature/target/split label ขั้นถัดไปทำ Phase 8 point-in-time acceptance ได้
แต่ยังห้ามประกาศ final release จนกว่าจะปิด corporate-action warning

## Phase 8 point-in-time handoff

Phase 8 acceptance run `20260825T133000000000Z` ปิดแบบ `PASS_WITH_WARNINGS` โดย replay
cutoff `2026-08-25 15:45 Asia/Bangkok` แล้วตัด daily row ของวันเดียวกันออกทั้ง KBANK และ
ADVANC ทำให้ใช้ได้ 4,719 จาก master draft 4,721 แถว และ latest available date เป็น
`2026-08-24` ทั้งสองหุ้น

ทุก leakage check ผ่าน รวม incomplete/future exclusion, historical truncation stability และ
blind-test boundary อย่างไรก็ตาม `retrieved_at` ของ historical backfill ไม่ใช่หลักฐาน availability
ณ วันที่เกิดข้อมูล และ `adjusted_close` ยังไม่ได้รับอนุญาตจนกว่าจะ verify corporate actions

## Phase 9 reproducibility handoff

Phase 9 release evidence `20260825T134500000000Z` ปิดแบบ `PASS_WITH_WARNINGS` โดย rebuild
Phase 7 draft จาก Phase 5/6 inputs แล้วได้ 4,721 แถว, schema/symbol counts เท่ากัน และ
Parquet SHA-256 ตรงกันแบบ byte-identical ที่
`39375fc4d6c0115f1068f16608cc7afdd01271cf4128a46d1f57b4262531192c`

Load smoke test, secret scan, input/output checksum และ config capture ผ่านทั้งหมด Phase 9
implementation ถูก commit ที่ `c81e071`; immutable artifact เดิมยังบันทึก pre-commit code label
ตามเวลาที่สร้าง และ draft ยังไม่ final เนื่องจาก corporate-action verification ยังไม่ครบ

## Phase 10 monitoring handoff

Baseline monitor `20260825T141500000000Z` เปรียบเทียบ Phase 3 raw กับ Yahoo snapshot
ก่อนหน้าครบ 4,870 overlap rows โดยไม่พบ duplicate, revised/backfilled, missing row หรือ schema
drift Raw checksum ตรง manifest, freshness ถึง `2026-08-25` ผ่าน และ Phase 9 release evidence
ยัง reproducible จึงไม่ต้องออก dataset version ใหม่ในรอบนี้

สถานะเป็น `PASS_WITH_WARNINGS` เพราะ Phase 4/6 และ Phase 9 draft ยังมี warning เดิมและยัง
ไม่ได้ final approval ไม่ใช่เพราะพบข้อมูลเปลี่ยนย้อนหลัง

## Final V1 handoff

วันที่ `2026-08-25` ผู้ใช้อนุมัติให้ออก Final Master Dataset V1 ด้วย exclusion-based policy
แทนการรอ corporate-action verification: ตัด OHLC-invalid 4 แถวและ zero-volume 145 แถว,
ตัด `adjusted_close` ออกจาก final schema และยอมรับช่องว่างที่บันทึกใน exclusion ledger
ผลลัพธ์มี 4,721 แถว (KBANK 2,349; ADVANC 2,372), status `PASS` และอยู่ใน
`data/processed/master/master-prices-v1/` พร้อม final report และ reproducibility evidence
