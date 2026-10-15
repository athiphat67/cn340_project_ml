# Data sources for KBANK and ADVANC

เอกสารนี้เป็นผลสำรวจและบันทึก source decision สำหรับหุ้น **KBANK** และ **ADVANC** ณ วันที่
25 สิงหาคม 2026 โดย `1d` ปิด source gate แบบ `PASS_WITH_WARNINGS` สำหรับ coursework release;
ส่วน `30m` ยังเป็น deferred prototype และยังไม่ใช่ final source

หลักฐานในเอกสารนี้ให้ลำดับความสำคัญกับ SET, Settrade, SEC Thailand และเว็บไซต์
Investor Relations ของผู้ออกหลักทรัพย์ ส่วน Yahoo Finance/yfinance ถูกจัดเป็น
third-party candidate สำหรับงานทดลองเท่านั้น

## Live deployment source

`deployment_test` ใช้ Oanor SET API เป็น source สำหรับ live snapshot ของ `ADVANC` และ
`KBANK` เท่านั้น ไม่ใช้เป็น historical training source หรือ silent fallback ของ Yahoo/SETSMART.
Oanor ส่ง snapshot ล่าสุดผ่าน REST และต้องเก็บ snapshot ต่อเนื่องเองก่อน aggregate เป็น candle
10 นาที; key อยู่ใน `.env` และ runtime evidence อยู่ในไฟล์ที่ `.gitignore` ป้องกันไว้

รายละเอียด contract และ acceptance criteria อยู่ที่
[`deployment_test/docs/README.md`](../../deployment_test/docs/README.md) และ
[`deployment_test/docs/SCOPE.md`](../../deployment_test/docs/SCOPE.md)

## Live dashboard daily history

The dashboard reads one visible table page from each public SET
historical-trading page for `ADVANC` and `KBANK`, storing those values under
`set_web_daily` in `daily_market_history`. The importer uses the rendered table
only, not the page's internal JSON endpoint. Rows support display history only;
they do not replace or join `settrade_web` quote snapshots or prediction inputs.
The hosted dashboard must have access protection enabled before serving these
stored rows.

## ข้อสรุปเบื้องต้น

| ความต้องการ | Candidate ที่เหมาะที่สุด | สถานะการใช้งาน |
|---|---|---|
| EOD OHLCV แบบทางการ | SET SMART Marketplace: OAQ หรือ Historical Data Request | Candidate สำหรับ final; ต้องยืนยัน package, ราคา และสิทธิ์เก็บ/แชร์ข้อมูล |
| Intraday ย้อนหลังแบบทางการ | SET SMART Marketplace: Tick Data | Candidate สำหรับ final; มีค่าใช้บริการและเงื่อนไขห้ามเผยแพร่ต่อโดยไม่ได้รับอนุญาต |
| Snapshot ระหว่างวันแบบทางการ | SET SMART Marketplace Market Data API | Candidate สำหรับ production; ต้องมี API key และ subscription |
| Feed สำหรับ prediction ระหว่างวัน | Settrade Open API | Candidate เชิงปฏิบัติเมื่อสมาชิกทีมมีบัญชีกับโบรกเกอร์ที่รองรับและได้รับ market-feed permission |
| Corporate actions | SET SMART Marketplace Security Profile & Corporate Action | แหล่งหลักที่เสนอสำหรับ final |
| Fundamentals แบบ structured | SETSMART Fundamental Data API | Candidate สำหรับ final; ผูกกับ package SETSMART |
| Filings และเวลาที่เปิดเผยข้อมูล | SEC iDISC / SEC Open Data และ issuer IR | แหล่งหลักสำหรับตรวจสอบงบ, One Report, MD&A และวันเผยแพร่ |
| ทดลอง pipeline อย่างรวดเร็ว | Yahoo Finance ผ่าน yfinance | Prototype เท่านั้นจนกว่าจะผ่านการเทียบกับ SET และตรวจสิทธิ์ใช้งาน |

ข้อเสนอข้างต้นเป็นการประเมินจาก coverage, ความเป็นเจ้าของข้อมูล และข้อจำกัดการเข้าถึง
ไม่ใช่การอนุมัติ source ของทีม

## Source decision ที่ใช้จริงใน Master Dataset V1.1

ตัดสินและอนุมัติแล้วเมื่อ `2026-08-29` สำหรับ contract version `1.1` แทนที่ V1 ที่ใช้ Yahoo
อย่างเดียว หลักฐานเชิงตัวเลขอยู่ใน [`SETSMART_SOURCE_EVALUATION.md`](SETSMART_SOURCE_EVALUATION.md)
และแผนสร้างอยู่ใน [`MASTER_DATASET_V1_1_PLAN.md`](MASTER_DATASET_V1_1_PLAN.md)

| ช่วงวัน | Source | ฐานะ | เหตุผล |
|---|---|---|---|
| `2021-01-01` เป็นต้นไป | `setsmart_eod` (Investor package) | **authoritative** | ทางการ ครบทุกวันทำการ และให้ปฏิทิน SET ที่ถูกต้อง |
| `2016-08-25` ถึง `2020-12-31` | `yahoo_chart` | backfill | SETSMART Investor package เก็บย้อนหลังแค่ 5 ปี ไปไม่ถึง |

กฎการเลือก record อยู่ใน `data.source_precedence` ของ `configs/default.yaml` โดยกฎแรกที่ตรงชนะ
และ **ห้าม interpolate ข้ามรอยต่อ `2021-01-01` ทุกกรณี**

### สิ่งที่ SETSMART แก้ได้ซึ่ง Yahoo แก้ไม่ได้

| ประเด็น | Yahoo (V1) | SETSMART (V1.1) |
|---|---|---|
| ปฏิทินการซื้อขาย | อนุมานจาก volume | รายการวันที่ทางการจาก SET |
| วันที่ Yahoo ส่งมาแต่ SET ไม่ได้เปิด | ปนอยู่ในชุดข้อมูล 7 วัน/symbol | ตัดออกด้วย `NON_TRADING_DAY_PER_SET_CALENDAR` |
| วันที่ใช้ไม่ได้เพราะ zero-volume | KBANK 80 วัน / ADVANC 57 วัน | 0 วัน |
| `close` ที่ไม่ตรงกับ SET | KBANK 6 วัน / ADVANC 3 วัน | เป็นค่าอ้างอิง |
| Label Task 1 ที่ผิด | 8 วัน | 0 |
| จำนวนแถวต่อ symbol | 2,349 / 2,372 (ไม่เท่ากัน) | 2,429 เท่ากันทั้งคู่ |

### Corporate action

`adjustedPriceFlag=N` เท่ากับ `=Y` ทุกแถวครบ 1,369 วัน × 2 symbol และ Yahoo รายงาน `splits = 0`
ตลอด 2016-2026 จึงสรุปว่า **KBANK และ ADVANC ไม่มี split, par change หรือ rights issue เลย**
ราคา raw จึงเท่ากับ adjusted และไม่ต้องปรับย้อนหลัง `benefit_sign` (XD) 24 เหตุการณ์ต่อ symbol
เก็บไว้ใน corporate-action ledger ของ Phase 6 เป็น feature และหลักฐาน

ความเท่ากันนี้ถูกบังคับเป็น gate ใน `reconcile_phase6` ถ้าวันใดต่างกันจะ **fail แล้วหยุด** เพื่อ
บังคับให้ทบทวน adjustment policy ก่อน release ไม่ใช่เดินหน้าเงียบ ๆ

### ข้อจำกัดที่รับไว้

- SETSMART Investor package เก็บย้อนหลัง 5 ปีและ window เลื่อนทุกมกราคม ข้อมูลปี 2021 จะหลุด
  เมื่อขึ้นปี 2027 raw payload archive ไว้แล้วแต่ต้อง backup นอกเครื่องด้วย
- ปฏิทินก่อน `2021-01-01` ยังเป็น `provider_inferred` ไม่มีแหล่งทางการยืนยัน
- SETSMART อยู่ภายใต้ licence `personal_use_only` — **ห้าม commit, push หรือส่งต่อ** ทั้ง raw
  payload และ dataset ที่ได้

## Symbol mapping

| ระบบ | KASIKORNBANK | ADVANCED INFO SERVICE | หลักฐาน/หมายเหตุ |
|---|---|---|---|
| SET / SMART Marketplace / Settrade | `KBANK` | `ADVANC` | SET แสดงชื่อย่อบน [KBANK Factsheet](https://www.set.or.th/en/market/product/stock/quote/KBANK/factsheet) และ [ADVANC Factsheet](https://www.set.or.th/en/market/product/stock/quote/ADVANC/factsheet) |
| SEC iDISC | `KBANK` | `ADVANC` | SEC ใช้ symbol เดียวกับ SET ใน [KBANK publications](https://market.sec.or.th/public/idisc/en/FinancialReport/ALL-0000000022) และ [ADVANC company profile](https://market.sec.or.th/public/idisc/en/companyprofile/listed/ADVANC) |
| Yahoo Finance / yfinance | `KBANK.BK` | `ADVANC.BK` | หน้า source คือ [KBANK.BK](https://finance.yahoo.com/quote/KBANK.BK/) และ [ADVANC.BK](https://finance.yahoo.com/quote/ADVANC.BK/); mapping และ metadata ผ่าน audit เบื้องต้นแล้วใน [`DATA_DISCOVERY.md`](DATA_DISCOVERY.md) |
| ภายใน project | `KBANK` | `ADVANC` | ให้ normalize provider symbol กลับเป็น SET symbol; คำว่า “ADVANCE” ไม่ใช่ symbol ที่ SET ใช้ |

อย่าใช้เพียง ticker string เป็น primary key ระยะยาว เพราะ SET ระบุว่าเมื่อ symbol เปลี่ยนจะมี
order-book ID ใหม่ และ corporate-action feed มีข้อมูลการเปลี่ยน symbol
([Security Profile and Corporate Action Specification](https://media.set.or.th/set/Documents/2022/Jul/02_1_Reference_Data_Specification.pdf)).

## 1. SET public website

หน้า quote ของ SET ยืนยันว่าหลักทรัพย์ทั้งสองมี price, historical trading, financial
statements, news, rights and benefits และ factsheet:

- [KBANK historical trading](https://www.set.or.th/en/market/product/stock/quote/KBANK/historical-trading)
- [ADVANC historical trading](https://www.set.or.th/en/market/product/stock/quote/ADVANC/historical-trading)
- [KBANK rights and benefits](https://www.set.or.th/en/market/product/stock/quote/KBANK/rights-benefits)
- [ADVANC rights and benefits](https://www.set.or.th/en/market/product/stock/quote/ADVANC/rights-benefits)

หน้า historical trading ระบุ coverage บนหน้าเว็บว่า 6 เดือน และมีคอลัมน์ Date, Open,
High, Low, Close, Change, % Change, Volume และ Value โดยหมายเหตุของ SET ระบุว่า volume
และ value รวมทุก trading method แต่ราคาเป็น auto-matching price
([ตัวอย่างหน้า KBANK](https://www.set.or.th/en/market/product/stock/quote/KBANK/historical-trading)).
หน้าเหล่านี้จึงเหมาะกับ manual sanity check และการตรวจ symbol แต่ coverage สั้นและหน้าเว็บ
เป็น dynamic จึงไม่ควรใช้ scraping เป็น production ingestion contract

เนื้อหาบนเว็บไซต์ SET ใช้ได้ตามเงื่อนไขทั่วไปเพื่อการดู/ดาวน์โหลดส่วนบุคคลและไม่ใช่เชิงพาณิชย์;
การทำสำเนา ส่งต่อ หรือแจกจ่ายต้องตรวจเงื่อนไขและอาจต้องขออนุญาตเป็นลายลักษณ์อักษร
([SET Terms and Conditions](https://www.set.or.th/en/terms-and-conditions)). เงื่อนไขของ
product subscription อาจต่างจากเงื่อนไขหน้าเว็บทั่วไปและต้องตรวจในสัญญาของ product นั้น

**ความเหมาะสม:** ใช้ตรวจสอบและอ้างอิงได้ดี แต่ไม่ใช่ตัวเลือกหลักสำหรับสร้างชุดข้อมูลอัตโนมัติ
ระยะยาว

## 2. SET SMART Marketplace และ SETSMART

SET ระบุว่า SMART Marketplace ให้ข้อมูล SET/TFEX ผ่าน API และครอบคลุม historical
intraday, real-time/delayed snapshots, EOD, reference/corporate actions และ company
fundamentals ([SMART Marketplace overview](https://www.set.or.th/en/services/connectivity-and-data/data/smart-marketplace)).

### 2.1 Market Data API: real-time และ delayed snapshot

Market Data API ใช้ REST/JSON, ส่ง `api-key` ใน header และกรองด้วย `stockSymbol` ได้
เอกสารระบุ field สำคัญ เช่น timestamp แบบ ISO-8601 พร้อม offset, symbol, prior, open,
high, low, last, average และ accumulated volume/value
([Market Data API Specification](https://media.set.or.th/set/Documents/2023/Apr/06_1_Market_Data_API_Service_Specification.pdf)).
บริการมีทั้ง real-time และ delay 15 นาที; หน้าสินค้าสาธารณะระบุ 15,000 บาท/เดือนสำหรับ
real-time แบบ personal/internal use ส่วนค่าบริการ delayed และ redistribution ให้ติดต่อ SET
([SMART Marketplace Market Data](https://www.set.or.th/app/online-data/market-data?lang=en)).

ข้อจำกัดสำคัญคือ API นี้คืน **latest snapshot** ไม่ใช่ historical bars โดยตัวมันเอง หากจะใช้
สร้าง intraday bars ต้องเก็บ snapshot อย่างถูกสิทธิ์และออกแบบเรื่อง missed polls; ถ้าต้องการ
ประวัติ intraday ทางการควรดู Tick Data แทน

**ความเหมาะสม:** ดีสำหรับ production snapshot ก่อน cutoff แต่ไม่ใช่แหล่ง backfill หลัก

### 2.2 Historical Intraday Tick Data

Tick Data ของ SET มี trading ticker, bids/offers และ SET index intraday files ข้อมูลหุ้น
ย้อนหลังเริ่มตั้งแต่กันยายน 2012 รับได้ด้วยการ download หรือ API และจัดเป็น 1 ไฟล์ต่อ 1 วัน
([SMART Marketplace Tick Data](https://www.set.or.th/app/online-data/tick-data?lang=en)).
หน้า product ระบุชัดว่า package ปกติเป็น personal/internal use; หากต้องการ redistribution
ต้องติดต่อ `infoproducts@set.or.th` และค่าบริการขึ้นกับรายการ/ช่วงเวลาที่สมัคร
([SMART Marketplace Tick Data](https://www.set.or.th/app/online-data/tick-data?lang=en)).

Tick Data เป็นข้อมูลระดับ event/tick ไม่ใช่ OHLCV สำเร็จรูป การสร้าง 1m/5m/15m bars ต้อง
กำหนด session, auction, trade report, timestamp boundary และ aggregation rule ในขั้น data
contract ภายหลัง

**ความเหมาะสม:** แหล่งทางการที่แข็งแรงที่สุดสำหรับ intraday backtest หากทีมรับค่าใช้บริการ
และเงื่อนไขการใช้งานได้

### 2.3 Equity EOD (OAQ)

OAQ ส่งข้อมูลสิ้นวันผ่าน REST/JSON โดยใช้ `tradeDate` และ `api-key` หน้า product ระบุว่าเป็น
closing price และ key statistics ของหลักทรัพย์/ดัชนี พร้อมข้อมูล investor type
([OAQ product](https://www.set.or.th/app/online-data/oaq-data?lang=en)).

เอกสาร OAQ v1.3 ระบุ field สำหรับแต่ละหลักทรัพย์ ได้แก่ `symbol`, `previousClose`,
`lastTradedPrice`, `high`, `low`, `open`, `average`, `turnoverQuantity`,
`turnoverValue`, corporate-action/sign fields, EPS, DPS, P/E, P/BV, dividend yield,
listed shares, market cap และ ISIN
([OAQ Specification v1.3](https://media.set.or.th/set/Documents/2023/Apr/07_1_OAQ_Specification.pdf)).

จุดที่ต้องบันทึกไว้สำหรับ data contract ภายหลัง:

- OAQ ใช้ชื่อ `lastTradedPrice` ไม่ใช่ `close`; ห้าม rename เป็น `close` ก่อนยืนยัน semantic
- `turnoverQuantity` รวม auction, auto-match และ trade report ตาม specification
- corporate-action code และ trading signs อยู่ใน EOD record แต่ไม่ทดแทน full corporate-action feed
- API ส่งข้อมูลทั้งตลาดใน `securityList`; pipeline ต้อง filter `KBANK` และ `ADVANC` พร้อมเก็บ metadata ของ trade date/data round

ค่าบริการและสิทธิ์ redistribution บนหน้าสาธารณะแสดงไม่ครบทุกประเภท จึงต้องขอ quotation
และ terms จาก SET ก่อนเลือก final source

**ความเหมาะสม:** candidate หลักสำหรับ EOD final dataset

### 2.4 Fundamental Data API

SET ระบุว่า Fundamental Data API มี historical EOD price/statistics, financial statements
และ key financial ratios ใน JSON สมาชิก SETSMART ใช้ API ได้โดยไม่เสียเพิ่มจาก package และ
ดูย้อนหลังได้เท่ากับ package ที่สมัคร
([SMART Marketplace Fundamental Data](https://www.set.or.th/app/online-data/fundamental-data?lang=en)).
หน้า SETSMART ระบุว่า Investor package มีประวัติ 5 ปี ราคา 250 บาท/เดือน ส่วน package
องค์กรมี coverage และราคาต่างออกไป
([SETSMART product comparison](https://www.set.or.th/en/services/connectivity-and-data/data/web-based)).

**ความเหมาะสม:** เหมาะกับ fundamentals แบบ structured และ EOD history ระดับโปรเจกต์เมื่อ
coverage 5 ปีเพียงพอ; ต้องตรวจ API schema, restatement handling และสิทธิ์แชร์ artifact

### 2.5 Security Profile และ Corporate Action

SMART Marketplace มี API JSON สำหรับ security profile ของวันซื้อขายถัดไปและ corporate
actions ของบริษัทจดทะเบียน
([Security Profile & CA product](https://www.set.or.th/app/online-data/reference-data?lang=en)).
Specification ครอบคลุม new list/delist, symbol/name/market/sector change, par split,
capital changes, cash/stock dividend, XR, XM, XE และ benefit อื่น พร้อม effective/sign date,
announcement date และ ratio/price fields ตามประเภทเหตุการณ์
([Security Profile and Corporate Action Specification](https://media.set.or.th/set/Documents/2022/Jul/02_1_Reference_Data_Specification.pdf)).
ค่าบริการ personal/internal และ redistribution ต้องติดต่อ SET
([product page](https://www.set.or.th/app/online-data/reference-data?lang=en)).

**ความเหมาะสม:** แหล่งหลักที่เสนอสำหรับ event ledger และตรวจการปรับราคา

### 2.6 Historical Data Request และ SETSMART website

SET มี one-time Historical Data Request โดยตรง แหล่งนี้ระบุว่าข้อมูล trading/statistics
รายหลักทรัพย์มีตั้งแต่ 30 เมษายน 1975, corporate actions ตั้งแต่ 1990 และ financial
statements ตั้งแต่ 1997; ราคาและรูปแบบส่งมอบต้องติดต่อ Data Product Department
([Historical Data Request](https://www.set.or.th/en/services/connectivity-and-data/data/data-request)).
วันที่ดังกล่าวเป็น availability ของฐาน SET โดยรวม ไม่ได้แปลว่า KBANK/ADVANC มีข้อมูลก่อน
วัน listed หรือครบทุก field ตลอดช่วง

SETSMART website เหมาะกับการสำรวจด้วยคนและ export/check ข้อมูล แต่ไม่ควรแทน reproducible
API pipeline หาก API package ที่ตรงงานมีให้ใช้

**ความเหมาะสม:** Historical Data Request เหมาะกับ official backfill แบบครั้งเดียว;
SETSMART เหมาะกับ exploration และ cross-check

## 3. Settrade Open API

Settrade Open API เป็น SDK สำหรับ algo trading และ market data ผู้ใช้ต้องเปิดบัญชีกับ
โบรกเกอร์ที่รองรับ เข้าผ่าน Streaming และสร้าง App ID/App Secret; สิทธิ์ API ขึ้นกับโบรกเกอร์
([Getting Started](https://developer.settrade.com/open-api/document/getting-start)).
เอกสารปัจจุบันแสดง SDK สำหรับ Python และมี sandbox สำหรับทดสอบก่อนใช้งานจริง
([Settrade Open API](https://developer.settrade.com/open-api/)).

Market-data SDK รองรับ realtime price subscription และ candlestick functions; release note
ของ Python SDK 2.2.0 ระบุการเพิ่ม candlestick สำหรับ SET/sector index และช่วง 2h/4h รวมถึง
flags เช่น SP/XD/NG ใน quote
([release notes](https://developer.settrade.com/open-api/release-note)). ตัวอย่าง
`subscribe_price_info` คืน symbol, high, low, last, projected open, total volume/value และ
market status
([API reference](https://developer.settrade.com/open-api/api-reference/reference/sdkv2/python/market-mqtt-realtime-data/2_subscribePriceInfo)).

ข้อจำกัดที่ยังต้องพิสูจน์ก่อนเลือก:

- historical candlestick depth, retention และ rate limit ไม่ได้ยืนยันจาก public page ที่ตรวจพบ
- market-feed permission และค่าใช้บริการขึ้นกับโบรกเกอร์
- compatibility กับ Python 3.11 ของ repository ยังต้องทดสอบ; เอกสาร migration ของ SDK v2
  ที่เผยแพร่ระบุช่วง Python ถึง 3.10
  ([Python v2 changelog](https://developer.settrade.com/open-api/release-note/changelog-python-v2))
- ต้องตรวจสิทธิ์การเก็บและส่งต่อข้อมูลกับโบรกเกอร์/Settrade ไม่ควรถือว่าการมี API key เท่ากับ
  ได้สิทธิ์ redistribute

**ความเหมาะสม:** candidate ที่ดีสำหรับ live prediction และ prototype intraday เมื่อมีสิทธิ์;
ยังไม่ควรเป็น historical source หลักจนกว่าจะทดสอบ coverage และ environment จริง

## 4. SEC Thailand Open Data และ company filings

SEC Open Data ให้ทั้ง downloadable files, visualization และ APIs และหน้า platform ระบุว่า
ข้อมูลเปิดให้ใช้ได้ฟรีทั้งเชิงพาณิชย์และส่วนบุคคล โดยมี One Report API สำหรับข้อมูล
56-1 One Report
([SEC Open Data](https://secopendata.sec.or.th/),
[SEC announcement](https://www.sec.or.th/TH/Pages/News_Detail.aspx?SECID=12926)).
SEC เคยประกาศย้าย developer portal มาอยู่บน platform ใหม่นี้ตั้งแต่ 12 มกราคม 2026
และยุติ portal เดิมวันที่ 30 มิถุนายน 2026
([official legacy migration notice](https://api-portal.sec.or.th/changes)). อย่างไรก็ตาม
host ของ portal เดิม resolve ไม่ได้ในการตรวจลิงก์วันที่ 25 สิงหาคม 2026 จึงเก็บลิงก์นี้ไว้
เป็นหลักฐานย้อนหลังเท่านั้น; implementation ใหม่ควรเริ่มจาก portal ที่เชื่อมจาก SEC Open Data

SEC iDISC ยืนยันว่า KBANK และ ADVANC มี company filings, financial statements, Form 56-1
และ annual reports:

- [KBANK publication documents](https://market.sec.or.th/public/idisc/en/FinancialReport/ALL-0000000022)
- [ADVANC company profile and disclosure links](https://market.sec.or.th/public/idisc/en/companyprofile/listed/ADVANC)
- [SEC listed-company index](https://market.sec.or.th/public/idisc/en/company/listed)

SEC/issuer filings ไม่ใช่แหล่ง OHLCV แต่สำคัญสำหรับ fundamentals, filing receipt date,
financial-statement status, consolidated/company scope, MD&A และ revision history
([ตัวอย่าง KBANK financial statements](https://market.sec.or.th/public/idisc/en/FinancialReport/FS-0000000022)).

สำหรับ ML ต้อง join fundamental feature ด้วย **วันที่/เวลาที่ตลาดได้รับหรือเผยแพร่ข้อมูล**
ไม่ใช่เพียงวันสิ้นงวด เพื่อป้องกัน look-ahead bias การใช้ SEC API จริงต้องเก็บ response
metadata, filing date และ version/revision ไว้ด้วย

**ความเหมาะสม:** แหล่งหลักสำหรับ filings และ disclosure timing; ไม่ใช้แทน price feed

## 5. Issuer investor-relations sources

### 5.1 KASIKORNBANK

KBank IR รวม monthly/quarterly/annual reports, One Report, financial highlights, SET letters,
EPS/dividend และ historical trading
([KBank IR home](https://www.kasikornbank.com/en/IR/)). แหล่งที่เกี่ยวข้องโดยตรง:

- [Financial reports](https://www.kasikornbank.com/en/IR/FinanInfoReports/Pages/financial-reports.aspx)
- [Financial highlights](https://www.kasikornbank.com/en/IR/FinanInfoReports/Pages/financial-summary.aspx)
- [EPS and dividend](https://www.kasikornbank.com/en/IR/GeneralInformation/Pages/earnings-dividend.aspx)
- [KBank historical trading](https://www.kasikornbank.com/en/ir/generalinformation/pages/stock.aspx)

หน้า historical trading ของ issuer เป็น summary รายเดือน ไม่ใช่ daily/intraday OHLCV จึง
เหมาะกับ cross-check ระดับเดือนมากกว่าการ train model

### 5.2 ADVANCED INFO SERVICE

AIS IR มี quarterly financial statements, auditor reports, notes, MD&A, operating data และ
company snapshots
([AIS quarterly results](https://investor.ais.co.th/en/document/quarterly-results)) พร้อม
annual reports/One Report
([AIS annual reports](https://investor.ais.co.th/en/document/annual-reports)) และประวัติ
XD/record/payment date กับ dividend per share
([AIS dividend history](https://investor.ais.co.th/en/shareholder-information/dividend-policy-and-payments)).

Issuer IR เป็น first-party สำหรับคำอธิบายธุรกิจและเอกสารที่บริษัทเผยแพร่ แต่ส่วนใหญ่เป็น
HTML/PDF download ไม่ใช่ stable data API และสิทธิ์ redistribution ของเอกสาร/ตัวเลขต้องตรวจ
แยกต่างหาก

**ความเหมาะสม:** ใช้ตรวจ filings, operating metrics และ corporate-event context; ไม่ใช้เป็น
OHLCV master source

## 6. Yahoo Finance และ yfinance (third-party candidate)

`yfinance` เป็น open-source client ที่ดึงข้อมูลจาก Yahoo Finance และไม่ได้เป็นผลิตภัณฑ์ที่
Yahoo รับรอง เอกสารโครงการระบุว่ามีไว้เพื่อ research/education และ Yahoo Finance data API
มีเจตนาให้ใช้ส่วนบุคคล
([yfinance legal disclaimer](https://ranaroussi.github.io/yfinance/index.html)). Yahoo เอง
ระบุว่าการดาวน์โหลด historical CSV บนหน้าเว็บอาจต้องใช้ Gold subscription และบาง instrument
ดาวน์โหลดไม่ได้เพราะข้อจำกัด licensing
([Yahoo Finance Help](https://help.yahoo.com/kb/finance/download-historical-data-yahoo-finance-sln2311.html)).

ข้อดีเชิงทดลอง:

- `yf.download` รองรับ OHLCV หลาย ticker, date range และ intervals ตั้งแต่ 1m ถึง 3mo
- intraday history จำกัดอยู่ใน 60 วันล่าสุด
- `actions=True` ขอ dividend/split data ได้
- `auto_adjust` มีค่าเริ่มต้นเป็น `True` ในเอกสารปัจจุบัน จึงต้องกำหนดอย่างชัดเจนเพื่อไม่ให้
  raw/adjusted price ปะปนกัน

รายละเอียดทั้งหมดข้างต้นมาจาก
[yfinance.download API](https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html).

หากใช้ใน discovery ให้เริ่มด้วย candidate symbols `KBANK.BK` และ `ADVANC.BK`, ตั้ง
`auto_adjust=False`, `actions=True`, เก็บ timezone/metadata และเปรียบเทียบ EOD sample กับ
SET ก่อน การตั้งค่านี้เป็นข้อเสนอสำหรับการ audit ไม่ใช่ source decision

**ความเหมาะสม:** เร็วและสะดวกสำหรับ prototype แต่ไม่เหมาะเป็นแหล่ง final โดยอัตโนมัติ
เพราะไม่ใช่ feed ทางการของ SET, intraday history สั้น, schema/default เปลี่ยนได้ และสิทธิ์ใช้
ข้อมูลจำกัด การ commit หรือเผยแพร่ข้อมูลที่ดาวน์โหลดต้องตรวจ terms ก่อนทุกครั้ง

## Source suitability matrix

| Source | EOD OHLCV | Intraday | Corporate actions | Fundamentals/filings | API/download | Prototype | Final project |
|---|---:|---:|---:|---:|---|---|---|
| SET public quote pages | 6 เดือนบนหน้าเว็บ | Snapshot หน้า quote | Rights/benefits page | Financial pages/factsheet | Web, dynamic | ดีสำหรับ audit | ไม่เป็น ingestion หลัก |
| SMART Marketplace OAQ | ใช่ | ไม่ใช่ historical | มี sign/code บางส่วน | Statistics บางส่วน | REST JSON + API key | ดีถ้ามีสิทธิ์ | แนะนำเป็น EOD candidate |
| SMART Marketplace Tick Data | สร้างได้จาก tick | ใช่ ตั้งแต่ ก.ย. 2012 สำหรับ SET โดยรวม | ไม่ใช่ full CA ledger | ไม่ใช่ | Daily files/API | แพง/หนักเกินจำเป็นสำหรับ early prototype | แนะนำเป็น intraday candidate |
| SMART Marketplace Security Profile & CA | ไม่ใช่ | ไม่ใช่ | ใช่ | Reference data | REST JSON | ใช้เมื่อเริ่ม audit CA | แนะนำเป็น CA candidate |
| SETSMART Fundamental API | ใช่ตาม package | ไม่ใช่จุดหลัก | ต้องเสริม CA feed | ใช่ | REST JSON + SETSMART membership | ดี | แนะนำถ้า coverage/package เพียงพอ |
| SET Historical Data Request | ใช่ | สอบถามตาม product | ใช่ | ใช่ | One-time request/files | ไม่คล่องสำหรับ iteration | ดีสำหรับ official backfill |
| Settrade Open API | candlestick ตามสิทธิ์ | Realtime/candlestick | Quote flags บางส่วน | ไม่ใช่จุดหลัก | SDK + broker credentials | ดีเมื่อมีบัญชี | ดีสำหรับ live feed หลังพิสูจน์สิทธิ์/coverage |
| SEC Open Data / iDISC | ไม่ใช่ | ไม่ใช่ | Disclosures บางประเภท | ใช่ | API/web/PDF | ดี | แนะนำสำหรับ filing timeline |
| KBank/AIS IR | ไม่ใช่ OHLCV master | ไม่ใช่ | Dividend/context | ใช่ | Web/PDF | ดีสำหรับ cross-check | แนะนำเป็น issuer cross-check |
| Yahoo Finance/yfinance | ใช่ | สูงสุด 60 วันตาม yfinance docs | Dividend/split | มีบาง field แต่ไม่ใช่ source หลัก | Python client/web | primary สำหรับ current daily coursework; intraday prototype | ต้องมี official validation และทบทวนสิทธิ์ก่อน production/final |

## Current coursework data policy

1. ใช้ SET symbol `KBANK` และ `ADVANC` เป็น canonical symbols เสมอ
2. ตั้งแต่ V1.1 ใช้ `setsmart_eod` เป็น authoritative source ตั้งแต่ `2021-01-01` และใช้
   `yahoo_chart` เป็น backfill เฉพาะช่วงก่อนหน้าเท่านั้น ไม่ใช้ Yahoo เป็น prototype อีกต่อไป
   สำหรับช่วงที่ SETSMART ครอบคลุม
3. ขอราคา/สิทธิ์จาก SET สำหรับ OAQ, Tick Data และ Security Profile & CA ก่อนตัดสินใจ interval
4. ตรวจว่าทีมมี Settrade Open API ผ่านโบรกเกอร์หรือไม่ และทดสอบ Python 3.11, candlestick
   retention, rate limit และ cutoff-time reliability ใน sandbox
5. ใช้ SEC iDISC/Open Data และ issuer IR เป็น source ของ filing time และ corporate context
6. ห้ามเผยแพร่หรือ commit raw vendor data จนกว่าจะอ่าน product-specific terms และทีมอนุมัติ

## สิ่งที่ยังไม่ยืนยันและต้องตอบใน real-data discovery

- ราคาเสนอขายและสิทธิ์เก็บ/แชร์ข้อมูลของ OAQ, Tick Data, Corporate Action และ Historical
  Data Request สำหรับนักศึกษา/กลุ่มโปรเจกต์นี้โดยเฉพาะ
- coverage จริงของ `KBANK` และ `ADVANC` ใน package ที่ทีมเข้าถึงได้ ไม่ใช่ coverage สูงสุดของ
  ฐานข้อมูลโดยรวม
- schema, timezone, missing rows, duplicates และ adjustment behavior ของแต่ละ source
- ความตรงกันของ volume ระหว่าง auto-match, auction, trade report และ all trading methods
- historical depth/rate limit ของ Settrade candlestick และการรองรับ Python 3.11 จริง
- Yahoo audit ยืนยัน mapping, exchange `SET`, currency `THB` และ timezone `Asia/Bangkok`
  เบื้องต้นแล้ว แต่ยังต้องตรวจ earliest available EOD, corporate-action completeness และ
  rate-limit behavior; ดูค่าที่ตรวจจริงและ OHLC anomalies ใน [`DATA_DISCOVERY.md`](DATA_DISCOVERY.md)
- publication timestamp/revision policy ของ fundamental records จาก SET, SEC และ issuer IR

จนกว่ารายการเหล่านี้จะได้รับการตรวจด้วยข้อมูลจริง เอกสารนี้ทำหน้าที่เป็น source inventory
และ shortlist เท่านั้น

## Phase 2 — ผลวิจัยแหล่งข้อมูลฟรี ณ 25 สิงหาคม 2026

ส่วนนี้ประเมินเฉพาะสิทธิ์ที่ทีมมีจริงในปัจจุบัน: ไม่มี SETSMART/SMART Marketplace
subscription, ไม่มี broker API entitlement และไม่ซื้อบริการเพิ่ม คำว่า “ฟรี” ในส่วนนี้หมายถึง
ไม่มีค่าบริการ ณ จุดใช้งาน ไม่ได้แปลว่าได้รับสิทธิ์เก็บ แชร์ หรือเผยแพร่ข้อมูลโดยอัตโนมัติ

### ข้อสรุป

| หน้าที่ | ตัวเลือกที่ใช้ได้โดยไม่จ่าย | คำตัดสินสำหรับโปรเจกต์ |
|---|---|---|
| Historical `1d` | Yahoo Chart endpoint; SET website ย้อนหลัง 6 เดือน | **อนุมัติสำหรับ current coursework release แบบมี warnings:** ใช้ Yahoo เป็น historical source และ SET ตรวจเทียบราคาปิด |
| Historical `30m` | Yahoo ผ่าน `yfinance` ภายใน 60 วันล่าสุด | ใช้ทดลอง short-window ได้เท่านั้น; **ไม่มีแหล่งฟรีที่ผ่าน final-source gate** |
| Live/cutoff 15:45 | Yahoo intraday; หน้า quote ของ SET สำหรับตรวจด้วยคน | ยังไม่ผ่าน production gate เพราะ delay/bar completion/rate limit และสิทธิ์ automation ไม่ได้รับการรับรอง |
| Corporate actions | Yahoo dividend/split; SET Rights & Benefits สำหรับตรวจเทียบ | ใช้เป็น discovery/cross-check; ยังไม่ใช่ structured final ledger |
| Trading calendar/session | หน้า holiday และ trading-hours ของ SET | ใช้ SET เป็น official primary ได้ |
| Official backfill | ยื่นขออนุเคราะห์ข้อมูลวิจัยจาก SET | เป็นทางเลือกที่ควรทำทันที แต่ SET อาจสนับสนุนทั้งหมดหรือคิดราคาปกติ จึงยังไม่นับเป็น free entitlement |

ดังนั้น Phase 2 ปิดแบบ `PASS_WITH_WARNINGS` ได้เฉพาะ **daily (`1d`) coursework release**;
`30m` ยังคง **BLOCKED FOR FINAL SOURCE** และห้ามนำไปประกอบ master dataset release ของ branch นี้
จนกว่าจะมี independent fallback, bar semantics, pre-cutoff availability และสิทธิ์ใช้งานครบถ้วน

### SET: สิ่งที่ใช้ฟรีได้จริง

เอกสารเปรียบเทียบทางการของ SET ระบุว่า SET website เข้าใช้ได้โดยไม่มีค่าใช้จ่าย มีราคา
และสถิติรายวันย้อนหลัง 6 เดือน, ราคาหลักทรัพย์แบบ real-time, factsheet, ข่าว/สิทธิประโยชน์
และข้อมูลบริษัทบางส่วน แต่ฟังก์ชัน export Excel, screening และ API อยู่ฝั่ง SETSMART ที่คิด
250 บาทต่อเดือน
([SET Website vs SETSMART comparison](https://media.set.or.th/set/Documents/2023/Sep/SET-Website-%26-SETSMART-Data-and-Function-Comparison.pdf),
[SETSMART packages](https://www.set.or.th/en/services/connectivity-and-data/data/web-based)).

หน้า historical trading ของ [KBANK](https://www.set.or.th/en/market/product/stock/quote/KBANK/historical-trading)
และ [ADVANC](https://www.set.or.th/en/market/product/stock/quote/ADVANC/historical-trading)
ระบุช่วงย้อนหลัง 6 เดือนและ schema `Date, Open, High, Low, Close, Change, % Change,
Volume, Value` โดย SET ระบุว่าราคาเป็น auto-matching price แต่ volume/value รวมทุกวิธีซื้อขาย
หน้าเว็บนี้ให้ `trade_date` ระดับวัน ไม่ได้ให้ timestamp ของแท่งหรือ historical `30m` bars

หน้าเว็บฟรีจึงเหมาะเป็น official reference สำหรับ symbol, current quote, 6-month EOD sample,
session/calendar และ manual reconciliation แต่ไม่เหมาะเป็น automated master-dataset ingestion:

- ไม่มี documented public free API สำหรับ OHLCV และไม่มี `30m` history
- หน้าเว็บเป็น dynamic และ SET ไม่เผยแพร่ numeric rate limit หรือ SLA สำหรับการดึงอัตโนมัติ
- ไม่มี adjusted OHLC series; เหตุการณ์ต้องตรวจเพิ่มจากหน้า Rights & Benefits ของ
  [KBANK](https://www.set.or.th/en/market/product/stock/quote/KBANK/rights-benefits) และ
  [ADVANC](https://www.set.or.th/en/market/product/stock/quote/ADVANC/rights-benefits)
- SMART Marketplace API จริงต้อง login/API key และ product entitlement; ตัวอย่างเช่น API
  real-time ระบุ 15,000 บาท/เดือน ส่วน delayed 15 นาทีให้ติดต่อ SET จึงไม่ใช่ free source
  ([SET Market Data API product](https://www.set.or.th/app/online-data/market-data?lang=en),
  [API specification](https://media.set.or.th/set/Documents/2023/Apr/06_1_Market_Data_API_Service_Specification.pdf))

ข้อกำหนดเว็บไซต์ SET อนุญาตให้ดู/ดาวน์โหลด/พิมพ์เพื่อใช้ส่วนตัวและไม่ใช่เชิงพาณิชย์ แต่ห้าม
จัดเก็บหรือดาวน์โหลดเพื่อส่งต่อ เผยแพร่ ทำซ้ำ หรือโอนให้บุคคลภายนอกโดยไม่ได้รับความยินยอม
เป็นลายลักษณ์อักษร ดังนั้นห้าม commit หรือส่งต่อ raw SET website data ใน repository จนกว่า
SET จะยืนยันสิทธิ์สำหรับกลุ่มโปรเจกต์
([SET website terms, ข้อ 1.3](https://www.set.or.th/th/terms-and-conditions)).

### SET: ช่องทางนักศึกษาที่อาจฟรี

SET เปิดให้ผู้ทำวิจัยยื่นขออนุเคราะห์ข้อมูล โดยต้องมีหนังสือจากคณะรับรองโดยอาจารย์ที่ปรึกษา,
แบบฟอร์มระบุข้อมูลที่ต้องการ และ research proposal; SET ระบุเวลาพิจารณาประมาณ 2 สัปดาห์
และระบุชัดว่าผลอาจเป็นการสนับสนุนค่าใช้จ่ายทั้งหมดหรือคิดราคาปกติ
([SET research-data request process](https://www.set.or.th/th/education-research/research/database/setsmart/approval-process)).

หากยื่นคำขอ ควรระบุอย่างน้อย `KBANK`/`ADVANC`, raw daily OHLCV และ tick/intraday data
สำหรับสร้าง `30m`, coverage ถึงก่อน blind deployment, timestamp/session metadata,
corporate actions และสิทธิ์ให้สมาชิกทีมเก็บ/ใช้/ส่งผลงานต่ออาจารย์ ทางเลือกนี้จะเป็น official
primary source ได้ต่อเมื่อ SET อนุมัติ coverage และเงื่อนไขดังกล่าวเป็นลายลักษณ์อักษร

### Yahoo Finance / yfinance: สิ่งที่ใช้ฟรีได้จริง

Yahoo ให้ดู historical price/dividend/split บนเว็บ แต่การดาวน์โหลด CSV อย่างเป็นทางการต้องมี
Yahoo Finance Gold และบาง instrument ดาวน์โหลดไม่ได้เพราะ licensing
([Yahoo Finance Help](https://help.yahoo.com/kb/finance/download-historical-data-yahoo-finance-sln2311.html)).
`yfinance` เป็น open-source client ที่ไม่ต้องใช้ API key ในตัวอย่างการใช้งาน แต่ผู้พัฒนา
ประกาศชัดว่าไม่ได้รับการรับรองจาก Yahoo, มีไว้สำหรับ research/education และ Yahoo Finance
API มีเจตนาให้ใช้ส่วนบุคคลเท่านั้น
([yfinance disclaimer](https://ranaroussi.github.io/yfinance/index.html)).

สำหรับ `KBANK.BK` และ `ADVANC.BK`:

- `1d`: API รองรับ `period="max"`; direct-response audit ที่บันทึกใน
  [`DATA_DISCOVERY.md`](DATA_DISCOVERY.md) ยืนยันข้อมูลอย่างน้อย 10 ปี
  (`2016-08-25` ถึง `2026-08-25`) สำหรับทั้งสองหุ้น แต่ยังไม่ยืนยัน earliest row ของ
  `period="max"` และ Yahoo ไม่รับประกัน start date ราย instrument
- `30m`: เอกสารกำหนดให้ intraday ย้อนหลังได้ไม่เกิน 60 วัน และ implementation ของ
  `yfinance` ขอ Yahoo ที่ `15m` แล้ว resample เป็น `30m`; จึงไม่ใช่ exchange-native `30m`
  bars และต้อง audit ขอบแท่ง/พักเที่ยง/partial bar เอง
  ([download API](https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html),
  [history implementation](https://github.com/ranaroussi/yfinance/blob/main/yfinance/scrapers/history.py))
- schema หลักคือ `Open, High, Low, Close, Adj Close, Volume`; `actions=True` ขอ dividend
  และ split ได้ แต่ไม่ทดแทน full SET corporate-action feed
- `auto_adjust=True` เป็นค่าเริ่มต้นและจะปรับ OHLC; โปรเจกต์ที่ใช้ raw close ต้องกำหนด
  `auto_adjust=False`, `back_adjust=False`, `repair=False` อย่างชัดเจน และเก็บ action fields
  แยกจากราคา
- `download` ใช้ timezone-aware index สำหรับ intraday โดยค่าเริ่มต้น แต่ daily ข้าม timezone
  จะ ignore timezone โดยค่าเริ่มต้น จึงต้องเก็บ `trade_date` สำหรับ `1d` และบังคับ
  `Asia/Bangkok` สำหรับ intraday; semantics ว่า label คือ bar start/end ไม่ได้เป็น contractual
  Yahoo specification จึงต้องพิสูจน์ก่อนใช้ cutoff 15:45

`yfinance` รุ่นล่าสุดที่ตรวจบน PyPI คือ `1.6.0` (13 สิงหาคม 2026), ระบุ Python 3.11 ใน
classifiers และแจก pure-Python wheel จึงมีแนวโน้มเข้ากับ Python 3.11 แต่ repository นี้ยัง
ไม่ได้ติดตั้งหรือรันทดสอบรุ่นดังกล่าว จึงบันทึกสถานะเป็น **declared compatible, not verified**
([yfinance on PyPI](https://pypi.org/project/yfinance/),
[project metadata](https://github.com/ranaroussi/yfinance/blob/main/pyproject.toml)).

Yahoo ไม่เผยแพร่ numeric quota/SLA สำหรับ endpoint ที่ `yfinance` ใช้ และ source code ของ
`yfinance` มีเส้นทาง error สำหรับ HTTP 429/`YFRateLimitError`; ค่า retries เริ่มต้นเป็น 0
ดังนั้น production job ต้อง fail closed, cache ผลที่ดึงสำเร็จ, retry แบบมีขอบเขต และมี manual
SET cross-check โดยห้ามสมมติว่าข้อมูลจะพร้อมเสมอก่อน 15:45
([request handling](https://github.com/ranaroussi/yfinance/blob/main/yfinance/data.py),
[retry configuration](https://ranaroussi.github.io/yfinance/advanced/config.html)).

ข้อสำคัญคือ Apache-2.0 ครอบคลุม **ตัว library** ไม่ได้ให้สิทธิ์ใน market data ขณะที่ Yahoo
Terms ห้าม automated collection โดยไม่มี express prior permission และ yfinance เองระบุ
personal-use only ทีมจึงอนุมัติเฉพาะการเก็บ raw ภายใน private repository สำหรับ coursework
และไม่เผยแพร่ต่อสาธารณะหรือ redistribute นอกทีม
([Yahoo Terms of Service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html),
[yfinance on PyPI](https://pypi.org/project/yfinance/)).

### Source decision ภายใต้ข้อจำกัด “ฟรีเท่านั้น”

1. ใช้ SET website เป็น official **validation source** และ primary สำหรับ calendar/session;
   ไม่ scrape เป็น ingestion pipeline
2. ใช้ Yahoo Chart endpoint เป็น primary เฉพาะ daily `1d` 10-year coursework release
   ตาม scope ที่ทีมอนุมัติ; raw data อยู่ใน private repository และไม่เผยแพร่ต่อสาธารณะ
3. ไม่ประกาศ Yahoo เป็น production/final feed และไม่ขยายการใช้ raw นอก private coursework
   โดยไม่มีการทบทวนสิทธิ์เพิ่มเติม
4. ยื่นขออนุเคราะห์ข้อมูลจาก SET เป็นทางเลือกสำหรับการยกระดับ official EOD/intraday source
   ในอนาคต และค่อยทบทวน source precedence เมื่อได้รับข้อมูลจริง
5. คง `30m` เป็น deferred scope และไม่อ้างว่าเป็น final dataset จาก Yahoo รอบนี้

**Phase-gate status:** `PASS_WITH_WARNINGS` สำหรับ current daily coursework release; `30m` ยัง
`BLOCKED FOR FINAL SOURCE`.

## Phase 2 — alternative free providers นอก SET/Yahoo

ตรวจเมื่อ **25 สิงหาคม 2026** สำหรับโปรเจกต์รายวิชาแบบไม่คิดค่าบริการ โดยไม่สมัครบัญชี,
ไม่ใช้ API key และไม่ดึง raw data การพบชื่อหุ้นบนหน้าเว็บไม่ได้แปลว่า endpoint และ free tier
นั้นใช้ได้จริง จึงแบ่งสถานะดังนี้:

- **verified** — เอกสารทางการยืนยันทั้ง coverage ของหุ้น/ตลาดและสิทธิ์ใน free tier สำหรับ
  interval ที่ระบุ แต่ยังต้องทดสอบ response และเทียบ SET ก่อนรับเป็น source
- **needs-account-test** — มี free tier และ endpoint ที่อาจใช้ได้ แต่ต้องใช้ account/key เพื่อ
  ยืนยัน symbol, entitlement, schema, history และ data quality
- **unsupported** — เอกสารทางการระบุว่า endpoint ต้องจ่ายเงิน, ไม่มี public data API,
  ห้าม machine use หรือไม่มีหลักฐานทางการพอให้ถือว่ารองรับหุ้นไทย

### Comparison matrix

| Provider | สถานะ | หลักฐาน SET / `KBANK` / `ADVANC` | ฟรี `1d` | ฟรี `30m` | Account / quota / delay | Python 3.11 และสิทธิ์ข้อมูล |
|---|---|---|---|---|---|---|
| **EODHD** | **verified สำหรับ `1d` เท่านั้น** | หน้า exchange ทางการระบุ Thailand, MIC `XBKK`, timezone `Asia/Bangkok` และมี `KBANK.BK`/`ADVANC.BK` | ได้ 1 ปีย้อนหลัง | ไม่ได้ | ต้องมี free API token; 20 calls/day; EOD จึงไม่ใช่ feed เวลา 15:45 | REST JSON/CSV และมีตัวอย่าง Python; individual plans เป็น personal use จึงเก็บ local ได้ตาม plan แต่ยังห้าม commit/share raw จนกว่าจะยืนยันสิทธิ์กลุ่ม |
| **Alpha Vantage** | **needs-account-test สำหรับ `1d`** | อ้าง global equities แต่ไม่พบ primary source ที่ map หุ้นสองตัวหรือ SET โดยตรง | ล่าสุด 100 rows ด้วย free key; 25 calls/day | ไม่ได้ — intraday เป็น premium | ต้องสมัคร free key; daily free เป็น historical ไม่ใช่ live 15:45 | REST พร้อมตัวอย่าง Python; terms ให้ personal, non-commercial และ license โอนไม่ได้ จึงต้องถามเรื่องใช้ร่วมกันในกลุ่มก่อน share raw |
| **Marketstack** | **needs-account-test สำหรับ `1d`** | อ้าง worldwide EOD แต่ไม่พบ official symbol page ของหุ้นสองตัว | 1 ปี, 100 requests/month | ไม่ได้ — intraday เป็น paid และระบุ US/IEX | ต้องสมัคร free key; EOD เท่านั้น | REST ใช้จาก Python ได้; free plan ไม่มี commercial use และสิทธิ์ redistribution ไม่ปรากฏว่าให้ จึงเก็บ local เท่านั้นจนกว่าจะยืนยัน |
| **Financial Modeling Prep (FMP)** | **unsupported สำหรับ free tier** | ไม่พบ official result ที่ยืนยัน SET หรือหุ้นสองตัว และ pricing วาง Global Coverage ไว้ใน Ultimate | ไม่ยืนยัน free SET coverage | ไม่ได้ — Intraday Charts อยู่ Premium และ global `1min` อยู่ Ultimate | free 250 calls/day ใช้ทดสอบ Basic endpoints; ไม่ได้ให้ global entitlement โดยอัตโนมัติ | REST ใช้จาก Python ได้ แต่ free tier ไม่ผ่าน coverage gate; การ display/redistribute ต้องมีข้อตกลงเฉพาะ |
| **Twelve Data** | **unsupported สำหรับ free tier** | ยืนยัน `XBKK` แต่ exchange page ระบุ `Pro+`/`Venture+` และให้เพียง reference-data endpoint/trial symbol | ไม่ฟรีสำหรับ SET | ไม่ฟรีสำหรับ SET แม้ API ทั่วไปรองรับ `30min` | Basic ฟรี 8 credits/minute, 800/day แต่มีเพียง 3 markets; SET ไม่อยู่ใน Basic | REST/Python ใช้ได้เมื่อมี entitlement; individual pricing จำกัด personal/internal/non-commercial |
| **Finnhub** | **unsupported** | ไม่พบ Thailand ใน official international-stock coverage | Stock Candles เป็น premium | Stock Candles เป็น premium; `30` เป็น resolution ที่ endpoint รองรับเมื่อมีสิทธิ์ | ทุก request ต้อง token; international realtime เป็น Enterprise และ pricing ระบุตลาดต่างประเทศเพียง TSX/LSE/Euronext/Deutsche Börse | มี official Python client แต่ไม่มี no-cost OHLCV path ที่ยืนยัน SET |
| **Stooq** | **unsupported / unverified** | ไม่พบ official coverage page ที่ map SET, `KBANK` หรือ `ADVANC` | ไม่ยืนยัน | ไม่ยืนยัน | ไม่พบ documented public API, quota, delay หรือ SLA สำหรับ use case นี้ | การใช้ unofficial CSV URL/library จะเป็นการเดา coverage และสิทธิ์ จึงไม่ผ่าน gate |
| **Google Finance / `GOOGLEFINANCE`** | **verified สำหรับ manual audit; unsupported เป็น pipeline** | มีหน้า official `KBANK:BKK` และ `ADVANC:BKK` โดยตรง | Sheets รองรับ daily/weekly แต่ไม่รองรับ automated export | ไม่ได้ | quote อาจ delay สูงสุด 20 นาที; historical data ใช้ผ่าน Sheets API/Apps Script ไม่ได้ | ใช้ตรวจด้วยคนได้ แต่ต่อ Python master-dataset pipeline ไม่ได้ตามข้อจำกัดทางการ |
| **TradingView** | **unsupported** | แม้หน้า chart อาจแสดง SET แต่ไม่มี public data API | ไม่ได้ผ่าน official API | ไม่ได้ผ่าน official API | REST API มีไว้ให้ broker integration ไม่ใช่ให้ผู้ใช้ดึง market data | terms กำหนด display-only และห้าม non-display/machine processing จึงใช้ train ML ไม่ได้ |
| **Investing.com** | **unsupported** | หน้าเว็บไม่ใช่ API coverage proof | ไม่ได้ผ่าน official API | ไม่ได้ผ่าน official API | ไม่พบ public market-data API สำหรับงานนี้ | terms ห้าม automated extraction, scraping, downloading/copying และห้ามเก็บ/redistribute market information โดยไม่ได้รับอนุญาต |

### หลักฐานราย provider

#### EODHD

EODHD เป็นตัวเลือกใหม่ที่ชัดที่สุดสำหรับ daily: หน้า
[Thailand Exchange (`BK`)](https://eodhd.com/exchange/BK) ระบุประเทศ Thailand, MIC `XBKK`,
timezone `Asia/Bangkok` และรายชื่อ active tickers มีทั้ง `KBANK.BK` และ `ADVANC.BK`; หน้า
[KBANK.BK](https://eodhd.com/financial-summary/KBANK.BK) ยืนยันชื่อบริษัท, สกุล THB และ exchange
code โดยตรง เอกสาร [Quick Start](https://eodhd.com/financial-apis/quick-start-with-our-financial-data-apis)
ระบุว่า free plan ต้องสมัครเพื่อรับ token, จำกัด 20 calls/day และเปิด EOD history สำหรับ any
ticker ย้อนหลัง 1 ปีเท่านั้น พร้อมตัวอย่างเรียก REST จาก Python

ข้อจำกัดคือ free plan ไม่ได้ระบุสิทธิ์ intraday; เอกสารแนะนำ paid plan เมื่อต้องการ API อื่น
และหน้า [personal vs commercial license](https://eodhd.com/financial-apis/commercial-vs-personal-license-use)
ระบุว่า pricing packages เป็น personal use การทดสอบในอนาคตจึงต้องยืนยันว่า account ของผู้เรียน
อนุญาตให้สมาชิกทีมใช้ output ร่วมกันและแนบ summary ในรายงานได้ โดยไม่ commit raw vendor data

#### Alpha Vantage

[Time Series documentation](https://www.alphavantage.co/documentation/) ระบุว่า
`TIME_SERIES_DAILY` คืน raw daily OHLCV: free key ใช้ `compact` ได้เพียง 100 แถว ส่วน
`outputsize=full` และ `TIME_SERIES_INTRADAY` รวม `30min` เป็น premium
[Support](https://www.alphavantage.co/support/) ระบุ standard free limit 25 requests/day และ
อาจให้ unlimited calls แก่ educational/open-source project ที่ผ่านการตรวจ แต่ไม่ใช่สิทธิ์อัตโนมัติ

เอกสารอ้าง global equities แต่บังคับให้ค้น symbol ผ่าน `SYMBOL_SEARCH`; เนื่องจากไม่มี official
หน้า public ที่ยืนยัน SET/หุ้นสองตัว และเราไม่ใช้ key ในรอบนี้ จึงยังห้ามสมมติ symbol suffix
ข้อกำหนด [Terms of Service](https://www.alphavantage.co/terms_of_service/) ให้ license แบบ
personal/non-commercial, non-sublicensable และ non-transferable จึงต้องยืนยันการใช้เป็นกลุ่มด้วย

#### Marketstack และ FMP

[Marketstack pricing](https://marketstack.com/pricing) ระบุ free plan 100 requests/month,
EOD และ history 1 ปี ส่วน intraday อยู่ paid plans และมาจาก IEX สำหรับ US tickers จึงไม่แก้
โจทย์ `30m` หุ้นไทย แม้หน้าแรกจะอ้าง worldwide EOD แต่ไม่มี official public result ของ
`KBANK`/`ADVANC` จึงต้องทดสอบด้วย free key ก่อน

[FMP historical-market pricing](https://site.financialmodelingprep.com/datasets/market-data-historic)
ระบุ Basic ฟรี 250 calls/day และ EOD endpoints สำหรับทดลอง แต่ Intraday Charts อยู่ Premium,
US Coverage เริ่มที่ Starter, UK/Canada อยู่ Premium และ Global Coverage อยู่ Ultimate
แม้ documentation จะมี `historical-chart/30min` ก็ไม่ได้แปลว่า free key มี SET entitlement
เมื่อไม่มี official result ยืนยันสอง symbol จึงตัด FMP ออกจาก free candidate ส่วนการ display
หรือ redistribute ยังต้องมีข้อตกลงเฉพาะตาม pricing/licensing

#### Twelve Data และ Finnhub

หน้า [Twelve Data: Stock Exchange of Thailand](https://twelvedata.com/exchanges/XBKK?group=core)
ยืนยัน MIC `XBKK`, session/timezone และระบุ tier `Pro+`/`Venture+`; free
[Basic pricing](https://twelvedata.com/pricing) มี 8 API credits/minute, 800/day แต่เพียง 3
markets และ SET page แสดงเพียง reference-data endpoint ถึงแม้
[`/time_series`](https://twelvedata.com/docs/market-data/real-time-price) จะรองรับ `30min`
โดยทั่วไป จึงไม่มีหลักฐานว่า Basic ให้ OHLCV ของหุ้นไทย

[Finnhub API docs](https://www.finnhub.io/docs/api/stock-candles) ระบุ Stock Candles เป็น
premium, resolution รองรับ `30`/`D` แต่บาง interval ขึ้นกับ exchange และ international realtime
ต้อง Enterprise ขณะที่ [pricing](https://www.finnhub.io/pricing-stock-api-market-data) ระบุตลาด
ต่างประเทศเฉพาะ TSX, LSE, Euronext และ Deutsche Börse ไม่พบ SET จึงไม่ใช่ free candidate

#### Google Finance, TradingView และ Investing.com

Google Finance มีหน้า official ของ [KBANK:BKK](https://www.google.com/finance/quote/KBANK:BKK)
และ [ADVANC:BKK](https://www.google.com/finance/quote/ADVANC:BKK) จึงใช้ manual cross-check ได้
แต่เอกสาร [`GOOGLEFINANCE`](https://support.google.com/docs/answer/3093281?hl=en) รองรับ historical
แค่ daily/weekly, เตือนว่า quote อาจ delay สูงสุด 20 นาที และห้ามเข้าถึง historical output ผ่าน
Sheets API หรือ Apps Script จึงไม่เหมาะกับ Python ingestion

TradingView ระบุชัดว่า [ไม่มี API สำหรับดึง data/indicator](https://www.tradingview.com/support/solutions/43000474413-i-need-access-to-your-api-in-order-to-get-data-or-indicator-values/)
และ [Terms](https://www.tradingview.com/policies/) จำกัด market data เป็น display-only พร้อมห้าม
algorithmic/machine/non-display processing ส่วน [Investing.com Terms](https://cdn.investing.com/about-us/terms_and_conditions.pdf)
ข้อ 10 และ 14 ห้าม automated extraction/scraping รวมถึงการ copy, store และ redistribute market
information โดยไม่ได้รับอนุญาต ทั้งสองจึงห้ามใช้เป็นทางลัดด้วย unofficial scraper

### Recommendation หลังสำรวจเพิ่ม

1. หากต้องการสำรอง `1d` แบบมี official API ให้ทดสอบ **EODHD ก่อน** เพราะยืนยันสอง symbol และ
   free entitlement ได้ตรงที่สุด แต่ได้เพียง 1 ปีและยังต้องยืนยันสิทธิ์ใช้เป็นกลุ่ม
2. ทดสอบ Alpha Vantage หรือ Marketstack ได้เป็นลำดับรองเมื่อทีมยอมสมัคร free account;
   ต้อง query symbol search ก่อน ห้ามเดา suffix และห้ามถือ marketing คำว่า global เป็น coverage proof
3. ยัง **ไม่พบ no-cost source สำหรับ historical/live `30m` ของ SET ที่ผ่านทั้ง coverage,
   automation และ license gate** จาก provider ชุดนี้
4. Google Finance ใช้ตรวจด้วยคนเพิ่มจาก SET ได้ แต่ห้ามนำมาแทน ingestion API; TradingView,
   Investing.com และ unofficial Stooq scraping ไม่ควรใช้
5. Phase gate จึงยังเป็น `BLOCKED FOR FINAL 30m SOURCE`; สำหรับ `1d` มี EODHD เป็น
   `ACCOUNT TEST CANDIDATE` เพิ่ม แต่ทีมเลือก Yahoo สำหรับ current 10-year coursework release
   โดยยังต้องคง warning เรื่อง source/license และ fallback

## Phase 2 gate decision สำหรับ branch นี้

- Scope ที่ผ่าน: historical `1d` ย้อนหลัง 10 ปีของ `KBANK` และ `ADVANC` (`2016-08-25` ถึง `2026-08-25`)
- Historical primary source ที่เลือก: Yahoo Chart endpoint (`KBANK.BK`, `ADVANC.BK`)
- Official validation: SET historical-trading response (`KBANK`, `ADVANC`)
- Manual cross-check: Google Finance
- Status: `PASS_WITH_WARNINGS`
- Phase 3 authorized: เริ่มสร้าง raw/ingestion สำหรับ `1d` ได้ โดยต้องเก็บ provenance และ quarantine anomaly
- Storage policy: ทีมยอมรับ raw ภายใน private repository สำหรับ coursework เท่านั้น; ไม่เผยแพร่ต่อสาธารณะ
- Fallback policy: ไม่มี fallback ที่ครอบคลุม 10 ปี และยอมรับเป็น documented exception ของ coursework
- Volume policy: เก็บเป็น `Yahoo-reported daily volume`; ไม่อ้างว่าเทียบเท่า SET ทุก trading method
- `30m`: deferred ไปทำ Phase 2 version ใหม่โดยเพื่อน ไม่รวมใน current Phase 3 release
- Phase 3 evidence: run `20260825T121909129585Z` ดึง `1d` ได้ 2,435 แถวต่อหุ้น พร้อม manifest และ SHA-256 checksum
- Phase 4 evidence: validation `20260825T123355776656Z` quarantine OHLC failures 4 แถวและบันทึก zero-volume warnings 145 แถว
- Phase 5 evidence: normalization `20260825T125500000000Z` ได้ canonical Parquet 4,866 แถวหลัง exclude quarantine 4 แถว; zero-volume warnings ยังรอ Phase 6 reconciliation
- Phase 6 evidence: reconciliation `20260825T130000000000Z` เทียบ SET overlap 117 แถวต่อ symbol โดย close difference เป็นศูนย์; zero-volume 131 symbol-rows และ corporate-action events 40 รายการยังต้อง verify เพิ่มเติม
- หลักฐานรายละเอียดและวันที่ตรวจอยู่ใน [`DATA_DISCOVERY.md`](DATA_DISCOVERY.md)
