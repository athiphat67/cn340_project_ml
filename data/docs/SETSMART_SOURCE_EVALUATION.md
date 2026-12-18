# SETSMART source evaluation และ Hybrid source plan

เอกสารนี้บันทึกผลประเมิน **SETSMART (SET Market Analysis and Reporting Tool)** ในฐานะ
authoritative source ของ `KBANK` และ `ADVANC` เทียบกับ Yahoo Chart ที่ Final Master Dataset V1
ใช้อยู่ ณ วันที่ **29 สิงหาคม 2026**

เอกสารนี้เป็นภาคต่อของ [`DATA_SOURCES.md`](DATA_SOURCES.md) ซึ่งจัดให้ SETSMART เป็นเพียง
*candidate* เพราะยังไม่มีสิทธิ์เข้าถึง เอกสารนี้ปิดช่องว่างนั้นด้วยหลักฐานจาก subscription จริง

> **ห้ามเผยแพร่เอกสารนี้ออกนอกทีม** เนื้อหาอ้างอิงตัวเลขจากฐานข้อมูล SETSMART ซึ่งอยู่ภายใต้
> personal-use licence ดูหัวข้อ [8. Licence และ storage policy](#8-licence-และ-storage-policy)

## 1. สถานะ

| รายการ | ค่า |
|---|---|
| Status | **Approved** — อนุมัติ contract v1.1 เมื่อ 2026-08-29 และ apply config แล้ว |
| Evaluated on | 2026-08-29 |
| Evaluator | Claude Code |
| Approver | big |
| Subscription | SETSMART for Investor, 250 บาท/เดือน |
| Baseline ที่ใช้เทียบ | `data/final_data/master-prices-v1/master_prices_v1.parquet` |
| Evidence input | SETSMART Historical Trading export (KBANK, ADVANC) ดึงเมื่อ 2026-08-29 03:20:08 |

## 2. ข้อสรุป

**เลือก Hybrid source plan** โดยให้ SETSMART เป็น authoritative source ตั้งแต่ `2021-01-01`
เป็นต้นไป และคง Yahoo Chart ไว้เป็น backfill เฉพาะ `2016-08-25` ถึง `2020-12-31`

เหตุผลหลักคือ SETSMART ครอบคลุม **valid, test และ blind test ครบ 100%** ทำให้ทุกวันที่มีผลต่อ
การประเมินเป็นข้อมูลทางการของตลาด ส่วนช่วงที่ยังใช้ Yahoo อยู่นั้นถูกใช้เพื่อ fit เท่านั้น

รายละเอียดการเปรียบเทียบทางเลือกอยู่ใน [6. Hybrid source plan](#6-hybrid-source-plan)

## 3. SETSMART: package และช่องทางเข้าถึง

### 3.1 Package

SETSMART มี 4 tier ([SET web-based data service](https://www.set.or.th/en/services/connectivity-and-data/data/web-based)):

| Tier | ค่าบริการ | historical depth |
|---|---|---|
| **Investor** (ที่ทีมใช้) | 250 บาท/เดือน หรือ 2,400 บาท/ปี | **5 ปี** |
| Corporate Professional | USD 420/เดือน/user | 5 ปี |
| Corporate Advance | USD 750/เดือน/user | ตั้งแต่ปี 1975 |
| Corporate Multi-Market | USD 1,000/เดือน/user | SET ตั้งแต่ 1975, TFEX ตั้งแต่ 2006 |

Investor tier ให้ historical depth เท่ากับ Corporate Professional ต่างกันที่ real-time refresh,
TFEX และจำนวน user ([SETSMART FAQs v1.3, ข้อ 4 และ 7](https://www.setsmart.com))

### 3.2 ช่องทางดึงข้อมูล

| | Web export (.xlsx) | Excel Link | REST API |
|---|---|---|---|
| Automation | ไม่ได้ | ต้องเปิด Excel Online | **ได้** |
| Reproducible ตาม `REPRODUCIBILITY.md` | ไม่ได้ | ไม่ได้ | **ได้** |
| จำนวน field ต่อวัน | **35** | ราคาและสถิติ | 22 |
| NVDR, bid/offer, trading sign, beta, PEG | **มี** | ไม่มี | ไม่มี |
| ข้อจำกัดต่อครั้ง | 1 symbol | 25,000 records | ช่วงเวลา 6 ปี |
| ค่าใช้จ่ายเพิ่ม | ไม่มี | ไม่มี | **ไม่มี** |

API key สร้างเองได้ที่ `Tools > API Service` โดยไม่ต้องสมัครบริการเพิ่ม
([SET: how to subscribe listed company fundamental data](https://www.set.or.th/app/online-data/fundamental-data?lang=en))

**ทั้งสองช่องทางเสริมกัน ไม่ใช่แทนกัน** — API ใช้เป็น ingestion path หลักเพราะทำซ้ำได้
ส่วน web export ใช้ดึง 8 field ที่ API ไม่มี

### 3.3 API endpoints

```text
GET https://www.setsmart.com/api/listed-company-api/eod-price-by-symbol
    ?symbol={SET symbol}&startDate=YYYY-MM-DD&endDate=YYYY-MM-DD&adjustedPriceFlag={Y|N}
GET https://www.setsmart.com/api/listed-company-api/eod-price-by-security-type
    ?securityType={All|CS|...}&date=YYYY-MM-DD&adjustedPriceFlag={Y|N}
GET https://www.setsmart.com/api/listed-company-api/financial-data-and-ratio-by-symbol
    ?symbol={SET symbol}&startYear=YYYY&startQuarter={1-4}&endYear=YYYY&endQuarter={1-4}
GET https://www.setsmart.com/api/listed-company-api/financial-data-and-ratio-all-symbols

Header: api-key: <SETSMART_API_KEY>
```

อ้างอิง: Company Fundamental Data — API Specification V1.0 (effective 2023-12-13)

**SETSMART symbol เท่ากับ SET symbol ตรง ๆ** จึงไม่ต้องเพิ่ม symbol mapping ใหม่ ต่างจาก Yahoo
ที่ต้องใช้ `KBANK.BK` / `ADVANC.BK`

## 4. หลักฐานเปรียบเทียบกับ Final Master Dataset V1

ช่วงที่เทียบได้คือ `2021-01-04` ถึง `2026-08-25` (สิ้นสุดตาม `end_date` ของ master release)
ในช่วงนี้ SETSMART รายงานวันทำการ **1,366 วัน เท่ากันทั้งสอง symbol** ซึ่งเป็นพฤติกรรมที่ถูกต้อง
เพราะ SET ใช้ปฏิทินเดียวกันทุกหลักทรัพย์

> ตัวเลขในหัวข้อนี้ถูก **ตรวจซ้ำเมื่อ 2026-08-29 กับ EOD API โดยตรง** ด้วย `adjustedPriceFlag=N`
> ซึ่งเป็น canonical price basis ตาม contract ผลตรงกับ Historical Trading export ทุกตัวเลข
> (run `data/raw/setsmart_eod/1d/_runs/20260829T150131010845Z`)

### 4.1 วันทำการจริงที่หายไปจาก master

| Symbol | SETSMART | master V1 | **หายไป** | train | valid | test |
|---|---|---|---|---|---|---|
| KBANK | 1,366 | 1,286 | **80** | 1 | 78 | 1 |
| ADVANC | 1,366 | 1,309 | **57** | 1 | 55 | 1 |

สาเหตุแยกได้เป็นสองกลุ่ม:

- **76 วัน (KBANK) และ 55 วัน (ADVANC)** ถูก quarantine ด้วย reason code
  `PROVIDER_ZERO_VOLUME_UNRESOLVED` ใน `master_prices_v1.exclusions.jsonl` เพราะ Yahoo รายงาน
  `volume = 0` SETSMART ยืนยันว่าทุกวันเหล่านั้นมีการซื้อขายจริง เช่น KBANK `2024-03-15`
  ปิดที่ 125 บาท ด้วย total volume 10,606,140 หุ้น
- **4 วัน (KBANK) และ 2 วัน (ADVANC)** Yahoo ไม่ส่ง record มาเลย

**ผลกระทบที่หนักที่สุดอยู่ที่ valid split** ซึ่งขาดไป **21.3% สำหรับ KBANK** (78 จาก 367 วัน)
และ **15.0% สำหรับ ADVANC** (55 จาก 367 วัน) นี่คือชุดที่ใช้เลือกโมเดลของทั้งสาม task

การกระจายของ label Task 1 บนวันที่หายไปค่อนข้างสมดุล (KBANK Even 45 / Odd 35, ADVANC Even 30 /
Odd 27) จึงไม่พบ selection bias ที่ชัดเจนต่อ class distribution ปัญหาหลักคือ **ขนาดของ
validation set** ไม่ใช่ความเอนเอียงของ label

### 4.2 วันหยุด SET ที่ Yahoo สร้าง record ปลอมขึ้นมา

7 วันต่อไปนี้มี record ใน Yahoo แต่ไม่มีใน SETSMART และตรงกับวันหยุดของไทยทั้งหมด:

```text
2026-05-01, 2026-05-04, 2026-06-01, 2026-06-03, 2026-07-28, 2026-07-29, 2026-08-12
```

zero-volume gate ของ pipeline จับได้ทั้ง 7 วัน ถือว่า **gate ทำงานถูกต้อง** แต่ gate เดียวกัน
นี้เองที่ทำให้วันทำการจริงในข้อ 4.1 หลุดไปด้วย เพราะแยกไม่ออกว่า `volume = 0` มาจากวันหยุด
หรือมาจากข้อบกพร่องของ provider — SETSMART แก้ปัญหานี้ที่ต้นทางเพราะไม่ส่งวันที่ไม่ใช่วันทำการ

### 4.3 Closing price ที่ไม่ตรงกัน และผลต่อ Task 1

ในวันที่มีข้อมูลทั้งสองฝั่ง close ตรงกัน 99.5% (KBANK) และ 99.8% (ADVANC) ส่วนที่ไม่ตรง:

| Symbol | trade_date | split | Yahoo close | SET close | ผลต่อ `tick_index mod 2` |
|---|---|---|---|---|---|
| KBANK | 2023-06-20 | train | 130.0 | 129.5 | Even → **Odd** |
| KBANK | 2023-06-26 | train | 130.0 | 129.5 | Even → **Odd** |
| KBANK | 2023-07-03 | train | 131.0 | 131.5 | Even → **Odd** |
| KBANK | 2023-08-29 | valid | 132.0 | 132.5 | Even → **Odd** |
| KBANK | 2023-10-18 | valid | 127.0 | 126.5 | Even → **Odd** |
| KBANK | 2023-11-23 | valid | 131.5 | 132.0 | Odd → **Even** |
| ADVANC | 2021-03-01 | train | 165.5 | 167.5 | Odd → Odd (ไม่พลิก) |
| ADVANC | 2023-06-20 | train | 218.0 | 219.0 | Even → **Odd** |
| ADVANC | 2023-10-18 | valid | 224.0 | 225.0 | Even → **Odd** |

**8 จาก 9 กรณีทำให้ label ของ Task 1 พลิก** โดย 4 กรณีอยู่ใน valid split ค่า tick size
คำนวณตามบันไดของ SET (`100–200` บาท ใช้ tick `0.50`, `≥ 200` บาท ใช้ tick `1.00`) ตามนิยามใน
[`src/task1/README.md`](../src/task1/README.md)

Task 1 จำแนกคู่/คี่ของ tick index ความคลาดเคลื่อนเพียง 1 tick จึงเปลี่ยน ground truth ทันที
โดยไม่มีสัญญาณเตือนใด ๆ ใน pipeline ปัจจุบัน — ตรวจพบได้ก็ต่อเมื่อมี official source มาเทียบ

หมายเหตุ: export ที่ใช้ตั้ง `Adjusted Price = Yes` แต่ยังตรงกับ raw close ของ Yahoo ถึง 99.5%
เพราะ **adjusted price ของ SET ปรับเฉพาะ par change, split และ XR ไม่ปรับ cash dividend**
ซึ่งต่างจากนิยาม adjusted close ของ Yahoo

### 4.4 สรุปผลต่อความน่าเชื่อถือของ release ปัจจุบัน

| ประเด็น | ผล |
|---|---|
| วันทำการที่กู้คืนได้ | **137 วัน** (KBANK 80, ADVANC 57) |
| label Task 1 ที่ต้องแก้ | **8 วัน** (valid 4, train 4) |
| record ปลอมที่ยืนยันว่าต้องตัดทิ้ง | 7 วัน × 2 symbol |
| ความสมบูรณ์ของ valid split | เพิ่มจาก 78.7% เป็น 100% (KBANK) และ 85.0% เป็น 100% (ADVANC) |

`continuity_guarantee: false` ใน `master_prices_v1.coverage.json` จะกลายเป็น `true` ได้จริง
สำหรับช่วงตั้งแต่ 2021-01-01 เมื่อเปลี่ยนมาใช้ SETSMART

## 5. Field mapping

### 5.1 SETSMART EOD API → master dataset contract

| contract field | SETSMART API | หมายเหตุ |
|---|---|---|
| `trade_date` | `date` | `YYYY-MM-DD` ตรงตามสัญญา |
| `symbol` | `symbol` | เท่ากับ canonical symbol |
| `source` | คงที่ `setsmart_eod` | |
| `source_symbol` | `symbol` | ซ้ำกับ `symbol` โดยตั้งใจ |
| `open` / `high` / `low` | `open` / `high` / `low` | ดึงด้วย `adjustedPriceFlag=N` เป็น canonical |
| `close` | `close` | สเปกระบุว่าเป็น **last executed price** |
| `volume` | `totalVolume` | ดู 5.3 |
| `interval` | คงที่ `1d` | |
| `market` / `currency` | คงที่ `SET` / `THB` | API ไม่ส่งมา ให้มาจาก `symbols.yaml` |

field เสริมที่ควรเก็บแยกจาก canonical column: `prior`, `average`, `aomVolume`, `aomValue`,
`trVolume`, `trValue`, `totalValue`, `pe`, `pbv`, `bvps`, `dividendYield`, `marketCap`,
`volumeTurnover`, `securityType`, `adjustedPriceFlag`

### 5.2 Historical Trading export → field ที่ API ไม่มี

export มี 35 คอลัมน์ โดย 9 คอลัมน์ต่อไปนี้ไม่มีใน API:

```text
Bid, Offer, NVDR Buy Value, NVDR Sell Value, NVDR Net Value,
PEG, Beta, ROI, Trading Sign, Benefit Sign
```

**แต่ไม่ใช่ทุกคอลัมน์ที่มีข้อมูลจริง** ผลตรวจจาก export ของ 2026-08-29 (1,369 แถวต่อ symbol):

| คอลัมน์ | ความสมบูรณ์ | ข้อสรุป |
|---|---|---|
| `Bid`, `Offer` | 100% | ใช้ได้ทันที เป็น spread feature |
| `PEG` | 100% | ใช้ได้ |
| `Benefit Sign` | 24 แถวต่อ symbol ทั้งหมดเป็น `XD` | **ใช้ได้และมีค่ามาก** — คือ ex-dividend flag ระดับแถว |
| `Trading Sign` | ว่างทั้งหมด | KBANK และ ADVANC ไม่เคยติด SP/H ในช่วงนี้ ถือว่าปกติ |
| `TR Volume`, `TR Value` | 47.8% (KBANK), 35.1% (ADVANC) | null แปลว่าไม่มี trade report วันนั้น ต้อง map เป็น 0 ไม่ใช่ missing |
| `NVDR Buy/Sell/Net Value` | **ว่างทั้งหมด** | ดู open item ข้อ 7 |
| `Beta`, `ROI` | **ว่างทั้งหมด** | FAQ ข้อ 7 ระบุว่า TRI และ BETA อยู่ใน package **Advance** เท่านั้น ไม่รวมใน Investor tier |
| `AUM` | ว่างทั้งหมด | เป็นฟิลด์ของกองทุนและ ETF ไม่ใช้กับหุ้นสามัญ |

`Benefit Sign` เป็นของที่มีค่าที่สุดในกลุ่มนี้ เพราะให้ ex-dividend date ระดับแถวโดยตรง
ตรงกับข้อกำหนดใน `DATA_DICTIONARY.md` ที่ให้เก็บ corporate action เป็นเหตุการณ์แยกและห้ามแก้
raw record ย้อนหลัง

ส่วน NVDR นั้น summary block ที่หัวไฟล์ **รายงานยอดรวมไว้** (KBANK 52,587.61 M.Baht,
ADVANC 26,057.91 M.Baht) แต่คอลัมน์รายวันกลับว่าง จึงยังสรุปไม่ได้ว่าเป็นข้อจำกัดของ package
หรือเป็น option ของหน้า export ที่ยังไม่ได้เลือก ต้องตรวจในระบบก่อน

### 5.3 หน่วยและ semantic ที่ต้องตัดสินใจ

- export รายงาน volume เป็น **k.Shares** และ value เป็น **M.Baht** ต้องคูณ 1,000 และ 1,000,000
  ก่อนเทียบกับ contract ที่ใช้หน่วยหุ้นและบาท
- SETSMART แยก volume เป็นสามนิยาม: `aomVolume` (auto-matching), `trVolume` (trade report /
  big lot) และ `totalVolume` ปัจจุบัน contract ใช้ `volume_semantics: yahoo_reported_daily_volume`
  ซึ่งใกล้เคียง `totalVolume` แต่ไม่เท่ากันเป๊ะ (KBANK `2026-08-25`: Yahoo 11,428,759 /
  total 11,428,860 / AOM 11,424,800)
- **ข้อเสนอ:** ตั้ง `volume` canonical เป็น `totalVolume` เพื่อความต่อเนื่องกับ baseline เดิม
  และเก็บ `aom_volume` แยกไว้ให้ feature engineering เลือกใช้ เพราะ auto-matching volume คือ
  ส่วนที่สะท้อน order flow จริง ส่วน trade report เป็นรายการนอกกระดาน

## 6. Hybrid source plan

### 6.1 การแบ่งช่วง

```text
2016-08-25 ─────────────── 2020-12-31 │ 2021-01-01 ──────────────────────► ปัจจุบัน
        source = yahoo_chart           │            source = setsmart_eod
        (backfill, train เท่านั้น)      │        (authoritative ทุก split)
                                    seam
```

| Split | ช่วง | source |
|---|---|---|
| train | 2016-08-25 → 2023-08-25 | yahoo_chart ถึง 2020-12-31 จากนั้น setsmart_eod |
| valid | 2023-08-26 → 2025-02-25 | setsmart_eod ทั้งหมด |
| test | 2025-02-26 → 2026-09-25 | setsmart_eod ทั้งหมด |
| blind test | 2026-09-26 → 2026-10-25 | setsmart_eod ทั้งหมด |

### 6.2 ทำไมไม่เลือกทางอื่น

| ทางเลือก | ข้อดี | ข้อเสียที่ทำให้ไม่เลือก |
|---|---|---|
| **Hybrid** | คง 10 ปีเต็ม, ทุก split ที่ประเมินเป็นข้อมูลทางการ, schema รองรับอยู่แล้ว | มี seam ที่ต้องระวังตอนทำ rolling feature |
| Full swap | source เดียว provenance สะอาดที่สุด | เสีย train ไป 4.4 ปี เหลือ ~640 วัน/symbol; Task 1 ใกล้ random อยู่แล้ว ยิ่งข้อมูลน้อยยิ่งเสียเปรียบ |
| Validation-only | งานน้อยที่สุด | blind test ยังพึ่ง Yahoo ทั้งที่มีหลักฐานว่าสร้างวันปลอมและ close ผิด ความเสี่ยงนี้กู้คืนไม่ได้ |

Hybrid ไม่ขัดกับ contract เพราะ `DATA_DICTIONARY.md` กำหนดไว้แล้วว่า *"หาก table อยู่ในระดับ
source ให้เพิ่ม `source` ใน key เมื่อประกอบ canonical master dataset ต้องเหลือ canonical record
เดียวต่อ primary key และเก็บ provenance ของ record ที่เลือกไว้"* schema ปัจจุบันมีคอลัมน์
`source` และ `source_symbol` อยู่แล้ว

### 6.3 กฎการเลือก record

1. ถ้ามี record จาก `setsmart_eod` สำหรับ `symbol + interval + trade_date` ให้ใช้ record นั้นเสมอ
2. ใช้ `yahoo_chart` เฉพาะเมื่อ `trade_date < 2021-01-01`
3. **ปฏิทินการซื้อขายยึดตาม SETSMART ตั้งแต่ 2021-01-01** วันที่ Yahoo มีแต่ SETSMART ไม่มี
   ถือเป็น record ปลอมและต้องตัดทิ้งพร้อมบันทึกเหตุผล
4. ทุก record ต้องเก็บ `raw_file` และ `raw_sha256` ของ payload ต้นทางตามเดิม
5. ห้ามเติมช่องว่างข้ามรอยต่อด้วยการ interpolate

### 6.4 ผลต่อ feature engineering

feature ที่ใช้ rolling window คร่อม `2021-01-01` จะผสมสอง source ในหน้าต่างเดียวกัน ต้อง:

- บันทึก flag ระดับแถวว่า window ของแถวนั้นคร่อม seam หรือไม่
- รายงานจำนวนแถวที่คร่อม seam ในผลการทดลอง
- แถวที่คร่อม seam อยู่ใน train ทั้งหมด (valid เริ่ม 2023-08-26) จึงไม่กระทบผลประเมิน

## 7. ข้อจำกัดและกับดัก

1. **หน้าต่าง 5 ปีเลื่อนไปข้างหน้า และขอบเขตคมมาก** — ทดสอบด้วย binary search บน API เมื่อ
   2026-08-29 พบว่า `startDate` ที่เก่าที่สุดที่รับได้คือ **`2021-01-01` พอดี** ส่วน `2020-12-31`
   ถูกปฏิเสธ ที่สำคัญคือ **API ไม่ตัดช่วงให้ แต่ปฏิเสธทั้ง request** ถ้า `startDate` หลุดหน้าต่าง
   แม้ช่วงที่ขอจะคาบเกี่ยวกับข้อมูลที่มีสิทธิ์อยู่ก็ตาม เมื่อขึ้นปี 2027 ข้อมูลปี 2021 จะหลุดออกจาก
   package **ต้อง archive ทันที** และเก็บ raw payload ไว้ถาวรตามนโยบาย `data/raw/`
2. **`adjustedPriceFlag=N` และ `=Y` ให้ค่าเท่ากันทุกประการในช่วงนี้** — ตรวจครบทั้ง 1,369 วัน
   ของทั้งสอง symbol ไม่พบวันที่ `open`, `high`, `low`, `close`, `totalVolume` หรือ `aomVolume`
   ต่างกันแม้แต่วันเดียว แปลว่า KBANK และ ADVANC ไม่มี par change, split หรือ XR ในช่วง 2021–2026
   (SET ไม่ปรับราคาย้อนหลังสำหรับ cash dividend) ยังคงเก็บทั้งสอง flag ต่อไปตาม contract
   `retain_adjusted_fields_when_available: true` เพราะถ้ามี capital change ในอนาคตทั้งสองชุดจะแยกกันทันที
3. **`dateAsof` ของ financial data คือวันสิ้นงวดบัญชี ไม่ใช่วันประกาศงบ** — join ตรง ๆ คือ
   look-ahead leakage ทันที ตัวอย่างในไฟล์ sample: PTT Q4/2019 มี `dateAsof = 2019-12-31`
   แต่ประกาศจริงในเดือนกุมภาพันธ์ 2020 ถ้าจะใช้ fundamentals ต้อง lag ด้วยวันประกาศจริงและ
   ต้องผ่าน `point_in_time_acceptance.py` ก่อน
4. **EOD API ไม่ใช่ feed สำหรับเวลา prediction** — prediction รอบมาตรฐานทำที่ `15:45` แต่ SET
   ปิดหลังจากนั้น ข้อมูล EOD จึงใช้ได้กับ feature ถึง `T-1` และใช้บันทึก actual ของ blind test
   เท่านั้น ซึ่งตรงกับ design ปัจจุบันอยู่แล้ว ยังต้องวัดเวลาจริงว่าข้อมูลของวัน `T` พร้อมกี่โมง
5. **ข้อจำกัด 6 ปีต่อ request ไม่มีผลกับ Investor tier** — เพราะหน้าต่างที่มีสิทธิ์ยาวแค่ 5.6 ปี
   จึงดึงทั้งช่วงจบใน request เดียว (1,369 แถว) โค้ดยังแบ่ง chunk ไว้เผื่อ package ที่ลึกกว่า
   นอกจากนี้ `endDate` ที่เลยข้อมูลล่าสุดไม่ error แต่จะ **ตัดให้เงียบ ๆ** ถึงวันที่มีข้อมูลจริง
6. **request ที่ถูกปฏิเสธกลับมาเป็น HTTP 500 ไม่ใช่ 4xx** — body เป็น
   `{"status":"fail","message":"Invalid Date"}` `fetch_setsmart_eod.py` จึงตรวจ envelope นี้และ
   ไม่ retry เพราะ retry แก้อะไรไม่ได้
7. **web export ได้ทีละ 1 symbol** — ต้องดึงแยกไฟล์และ parser ต้องอ่าน symbol จาก header ของไฟล์
   ไม่ใช่จากชื่อไฟล์ เพราะชื่อไฟล์ที่ดาวน์โหลดมาเป็น `HistoricalTrading.xlsx` และ
   `HistoricalTrading-2.xlsx` ซึ่งไม่บอก symbol

## 8. Licence และ storage policy

ข้อตกลงการรับบริการ SETSMART สำหรับ **บุคคลธรรมดา** ระบุว่า:

- ใช้เพื่อ **personal use** เท่านั้น และ **ห้ามเผยแพร่ต่อบุคคลที่สาม** (ข้อ 1)
- มีสิทธิ์เพียง ดู ดาวน์โหลด และพิมพ์ เพื่อประโยชน์ส่วนตัวที่ไม่ใช่เชิงพาณิชย์ และ
  **ห้ามทำสำเนา จัดเก็บ หรือดาวน์โหลดเพื่อวัตถุประสงค์ในการส่ง โอน เผยแพร่ ทำซ้ำ หรือโอนให้
  บุคคลภายนอก** เว้นแต่ได้รับความยินยอมเป็นลายลักษณ์อักษรล่วงหน้าจากตลาดหลักทรัพย์ฯ (ข้อ 3)
- ข้อมูลให้ตามสภาพ ไม่รับประกันความครบถ้วนถูกต้อง (ข้อ 4)

**สิ่งที่ทำได้ในโปรเจกต์นี้**

- เก็บ raw payload และ derived dataset ใน repository ส่วนตัวที่เป็น private
- ใช้ train, evaluate และรายงานผลเชิงสถิติ
- ส่ง source code, metric, model และรายงานให้ผู้สอน

**สิ่งที่ห้ามทำ**

- push ข้อมูลขึ้น repository สาธารณะ หรือเปลี่ยน repository นี้เป็น public
- แนบไฟล์ dataset ไปกับรายงานหรือส่งต่อให้บุคคลภายนอกทีม
- วางตารางราคาจริงลงในเอกสารที่เผยแพร่ต่อ

**สถานะปัจจุบัน**

| การควบคุม | สถานะ |
|---|---|
| `github.com/athiphat67/cn340_project_ml` | private |
| `data/raw/*`, `data/processed/*`, `data/final_data/**` | อยู่ใน `.gitignore` แล้ว |
| ไฟล์ที่ถูก track ใน `data/` | เอกสาร `.md` เท่านั้น |
| API key | ต้องอยู่ใน `.env` เท่านั้น ห้ามใส่ใน YAML หรือ manifest |

`storage_policy` ของ source ใหม่จึงเป็น `private_coursework_repository` เช่นเดิม แต่เพิ่ม
`redistribution: prohibited_without_written_permission`

## 9. Contract change proposal

**อนุมัติแล้วเมื่อ 2026-08-29 และ apply ลง config เรียบร้อย** ขอบเขตที่อนุมัติคือ
`KBANK` และ `ADVANC` เท่านั้น ไม่รวม SET index หรือ dataset เสริมอื่น

สิ่งที่เพิ่มเข้า `configs/default.yaml` (additive ไม่แตะ `historical_source` เดิม):

```yaml
data:
  setsmart_source:
    name: "setsmart_eod"
    endpoint: "https://www.setsmart.com/api/listed-company-api/eod-price-by-symbol"
    interval: "1d"
    adjusted_price_flags: ["N", "Y"]
    canonical_adjusted_price_flag: "N"
    max_years_per_request: 6
    package_history_years: 5
    volume_semantics: "setsmart_total_volume"
    storage_policy: "private_coursework_repository"
    redistribution: "prohibited_without_written_permission"
    api_key_env: "SETSMART_API_KEY"
  source_precedence:
    - source: "setsmart_eod"
      start_date: "2021-01-01"
    - source: "yahoo_chart"
      start_date: "2016-08-25"
      end_date_exclusive: "2021-01-01"
```

สองคีย์ที่เพิ่มจากข้อเสนอเดิมหลังทดสอบกับ API จริง:

- `coverage` — SETSMART มีช่วงของตัวเองแยกจาก `historical_coverage` เพราะย้อนถึงแค่ 2021
- `package_history_start` — loader จะ raise ทันทีถ้า `start_date` เก่ากว่านี้ แทนที่จะปล่อยให้
  โดน HTTP 500 จาก provider

`configs/symbols.yaml` เพิ่ม `source_symbols.setsmart_eod` แบบระบุตรง ๆ แม้ค่าจะเท่ากับ
canonical symbol เพื่อไม่ให้ต้องเดาจาก default ในโค้ด

รายการที่ review พร้อมกันเพราะเป็น contract change:

- `contract.version` ขึ้นเป็น `1.1`
- `volume_semantics` ของ canonical column
- `continuity_guarantee` ที่จะเปลี่ยนเป็น `true` สำหรับช่วงตั้งแต่ 2021-01-01
- นิยาม exclusion: `PROVIDER_ZERO_VOLUME_UNRESOLVED` จะไม่ถูกใช้กับ SETSMART record

## 10. Open items

| # | รายการ | ผู้รับผิดชอบ |
|---|---|---|
| 1 | ~~ยืนยันว่า `Tools > API Service` เปิดให้ Investor tier สร้าง api-key ได้~~ | **ปิดแล้ว 2026-08-29 — ได้ key และดึงข้อมูลสำเร็จ** |
| 2 | ~~ทดสอบว่าช่วงก่อน 2021-01-01 ทำได้จริงหรือถูกบล็อก~~ | **ปิดแล้ว 2026-08-29 — ถูกบล็อก ขอบเขตคือ `2021-01-01` พอดี** |
| 3 | วัดเวลาที่ข้อมูล EOD ของวัน `T` พร้อมใช้งานจริง | big |
| 4 | ตัดสินใจว่าจะใช้ `totalVolume` หรือ `aomVolume` เป็น canonical | ทีม |
| 5 | ประเมินว่าจะดึง Trading Summary by Customer Type และ Broker Trading เพิ่มหรือไม่ | ทีม |
| 6 | rebuild master dataset เป็น v1.1 หลัง approval | Claude Code |
| 7 | ตรวจว่าคอลัมน์ NVDR รายวันมี option ให้เปิดในหน้า export หรืออยู่คนละเมนู | big |
| 8 | ยืนยันว่า Beta และ ROI ไม่รวมใน Investor tier จริง หากต้องใช้ต้องหา proxy เอง | big |

## 11. วิธีทำซ้ำหลักฐาน

```bash
python -m src.data_ingestion.daily.parse_setsmart_historical_trading \
  --input ~/Downloads/HistoricalTrading.xlsx ~/Downloads/HistoricalTrading-2.xlsx
```

คำสั่งนี้ archive ไฟล์ต้นฉบับพร้อม SHA-256 ไว้ที่ `data/raw/setsmart_historical_trading/<run_id>/`
และเขียน Parquet ที่ normalize หน่วยแล้วไว้ที่ `data/processed/setsmart_historical_trading/<run_id>/`

จากนั้นเทียบกับ master release ด้วย parquet ที่ได้ โดยใช้ `trade_date` เป็น key และเทียบ
`close` กับ `master_prices_v1.parquet` วันที่อยู่ใน SETSMART แต่ไม่อยู่ใน master คือช่องว่าง
ตามข้อ 4.1 และวันที่อยู่ใน `exclusions.jsonl` แต่ไม่อยู่ใน SETSMART คือ record ปลอมตามข้อ 4.2

## 12. เอกสารอ้างอิง

- Company Fundamental Data — API Specification V1.0, SET, effective 2023-12-13
- Company Fundamental Data — Retrieving Data via Excel and Postman, SET
- FAQs SETSMART v1.3, 24 ธันวาคม 2025
- ข้อตกลงการรับบริการ SETSMART / Terms and Conditions for SETSMART
- [SET: SETSMART overview](https://www.set.or.th/th/education-research/research/database/setsmart/overview)
- [SET: web-based data service](https://www.set.or.th/en/services/connectivity-and-data/data/web-based)
- [SET: how to subscribe listed company fundamental data](https://www.set.or.th/app/online-data/fundamental-data?lang=en)

## Live dashboard use

The live dashboard history is a separate source from this document's SETSMART
API evaluation. It reads the visible table from the public SET historical-trading
pages for `ADVANC` and `KBANK`, storing values under `set_web_daily` in
`daily_market_history`. It does not use a SETSMART key or the page's internal
JSON endpoint. Keep this display path behind access protection before serving
stored rows; it is separate from polling observations and model inputs.
