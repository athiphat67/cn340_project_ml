# ADVANC / KBANK Local 10M Master Dataset

ไฟล์ชุดนี้เป็น **local derived master dataset** สำหรับงาน CN340 สร้างจากไฟล์ M10 ของ
MetaTrader 5 ที่อยู่ในโปรเจกต์ validation ปัจจุบัน ไม่ใช่ official SET master dataset

## Contract note

เอกสารใน `CN340_stock/data/docs` อนุมัติ interval `1d` และ `30m` สำหรับ canonical master
dataset แต่ยังไม่ได้อนุมัติ `10m` ดังนั้นชุดนี้เป็น **10m extension สำหรับ local validation และ
model development** โดยประกาศข้อยกเว้นไว้อย่างชัดเจน ไม่ควรอ้างเป็น production/final SET feed
จนกว่าจะมีการอนุมัติ contract ใหม่และมี official intraday source

## Files

| File | Rows | Coverage |
|---|---:|---|
| `ADVANC_10M_20170412_20260828.csv` | 69,861 | 2017-04-12 ถึง 2026-08-28 |
| `ADVANC_10M_20170412_20260828.parquet` | 69,861 | 2017-04-12 ถึง 2026-08-28 |
| `KBANK_10M_20170407_20260828.csv` | 69,962 | 2017-04-07 ถึง 2026-08-28 |
| `KBANK_10M_20170407_20260828.parquet` | 69,962 | 2017-04-07 ถึง 2026-08-28 |

CSV เหมาะสำหรับเปิดตรวจด้วยคนหรือโปรแกรมทั่วไป ส่วน Parquet รักษา timezone และชนิดข้อมูล
ได้ดีกว่า จึงแนะนำให้ใช้ Parquet ใน pipeline

## Source and transformation policy

- Source: MetaTrader 5 tab-delimited M10 export
- Canonical symbols: `ADVANC`, `KBANK`
- Market/currency: `SET` / `THB`
- Timezone: `Asia/Bangkok`; MT5 CSV ไม่มี timezone metadata จึงเป็น timezone ที่กำหนดโดย pipeline
- `timestamp` คือเวลาเริ่มต้นของ bar และ `bar_end` คือค่าที่คำนวณเป็น `timestamp + 10 minutes`
- หนึ่ง input row ที่ผ่าน clean gates ถูกเก็บเป็นหนึ่ง output row ไม่มี resampling, forward-fill หรือ imputation
- ไม่แก้ค่า OHLC, volume หรือ tick volume และไม่ลบ row แบบเงียบ ๆ
- Build เป็น fail-closed: ถ้าพบ parse error, duplicate key, bar นอก SET window, OHLCV invariant ผิด หรือ incomplete bar จะหยุดและไม่เขียน release ใหม่
- `retrieved_at` เป็นเวลา build dataset เพราะ source CSV ไม่ได้บันทึกเวลาที่ดึงจาก MT5; ไม่ใช่หลักฐานว่า provider มีข้อมูลพร้อม ณ เวลานั้น
- `source_timezone` เป็นค่าว่าง เพราะไฟล์ต้นฉบับไม่มี timezone metadata
- source file hash ถูกเก็บใน `raw_sha256` และผูกกับทุกแถวผ่าน `raw_record_id`

## Column dictionary

| Column | ความหมาย |
|---|---|
| `timestamp` | เวลาเริ่มต้นของแท่ง 10 นาทีแบบ timezone-aware ใน `Asia/Bangkok` |
| `bar_end` | เวลาโดยประมาณที่แท่งสิ้นสุด คำนวณจาก `timestamp + 10 minutes` |
| `trade_date` | วันที่ของ bar หลังแปลงเป็นเวลาไทย ใช้เป็นวันซื้อขายสำหรับการ group รายวัน |
| `symbol` | รหัสหุ้นกลางของโปรเจกต์: `ADVANC` หรือ `KBANK` |
| `source` | แหล่งข้อมูล: `metatrader5` |
| `source_symbol` | รหัสหุ้นจาก source; MT5 export นี้ไม่มี suffix จึงเท่ากับ `symbol` |
| `market` | ตลาด: `SET` |
| `currency` | สกุลเงินราคา: `THB` |
| `interval` | ความถี่ของข้อมูล: `10m`; เป็น local contract extension |
| `open` | ราคาเปิดของ bar หน่วยบาท แบบ raw/unadjusted |
| `high` | ราคาสูงสุดของ bar หน่วยบาท แบบ raw/unadjusted |
| `low` | ราคาต่ำสุดของ bar หน่วยบาท แบบ raw/unadjusted |
| `close` | ราคาปิด/ราคาสุดท้ายของ bar หน่วยบาท แบบ raw/unadjusted |
| `volume` | ค่า MT5 `<VOL>` ตามที่ broker/source รายงาน ไม่ใช่การรับรองว่าเท่ากับ SET total volume |
| `tick_volume` | ค่า MT5 `<TICKVOL>` จำนวน tick/การเปลี่ยนแปลงที่ broker รายงาน ไม่ใช่จำนวนหุ้นที่ซื้อขาย |
| `spread` | ค่า MT5 `<SPREAD>` ตาม source; หน่วยขึ้นกับ broker symbol specification |
| `session` | ป้ายช่วงเวลา: `morning`, `intermission`, `afternoon`, `closing_label` หรือ `outside_session` |
| `is_set_trading_window` | `true` เมื่อ bar label อยู่ในกรอบ SET 09:30–16:40 เวลาไทย รวม random opening/closing labels; ไม่ใช่หลักฐานว่าเป็น continuous trading ทุกนาที |
| `is_complete` | `true` เมื่อ bar ในไฟล์ historical นี้ถือว่าปิดแล้ว ณ เวลา build; ไม่มี current bar ใน input ชุดนี้ |
| `source_timezone` | timezone ของ source; ว่างเพราะ MT5 CSV ไม่มี metadata นี้ |
| `retrieved_at` | เวลา build/ingest dataset แบบ `Asia/Bangkok` เนื่องจาก source retrieval time ไม่ได้อยู่ใน CSV |
| `raw_record_id` | รหัส trace กลับไปยัง symbol, timestamp และ hash ของไฟล์ต้นทาง |
| `raw_file` | ชื่อไฟล์ MT5 ต้นทาง |
| `raw_sha256` | SHA-256 ของไฟล์ MT5 ต้นทางทั้งไฟล์ |

## Clean/master gates ที่ผ่านตอนสร้าง

- Required fields ครบและ Parquet schema ระบุ type ชัดเจน
- Primary key เชิง intraday (`symbol + interval + timestamp`) ไม่ซ้ำ
- timestamp เรียงตามเวลา
- `open`, `high`, `low`, `close` เป็นบวก
- OHLC invariant ผ่าน: `high >= max(open, close, low)` และ `low <= min(open, close, high)`
- `volume >= 0`
- ทุกแถวอยู่ใน SET broad label window 09:30–16:40 ซึ่งรองรับ random closing labels ตามกฎตลาด
- ทุกแถว historical และ `is_complete = true`
- ไม่มี parse error, duplicate, invalid OHLC หรือแถวที่ถูก quarantine ใน input รอบนี้
- ไม่มีการสร้าง bar เพิ่มเพื่อชดเชย missing timestamp

ผล clean รอบนี้: `excluded_rows = 0` สำหรับ ADVANC และ KBANK เพราะ input ผ่านทุก gate อยู่แล้ว
การที่ไม่มี bar บางเวลาไม่ได้ถูกเติมเข้า dataset; ต้องตรวจด้วย SET calendar/session metadata
แยกต่างหากก่อนสรุปว่าเป็น missing data จริง

## วิธีใช้งาน

### Python + pandas

```python
import pandas as pd

advanc = pd.read_parquet("data/ADVANC_10M_20170412_20260828.parquet")
kbank = pd.read_parquet("data/KBANK_10M_20170407_20260828.parquet")

advanc["timestamp"] = pd.to_datetime(advanc["timestamp"])
advanc = advanc.sort_values("timestamp")
close = advanc.set_index("timestamp")["close"]
```

### PyArrow

```python
import pyarrow.parquet as pq

table = pq.read_table("data/ADVANC_10M_20170412_20260828.parquet")
print(table.schema)
```

## ข้อควรระวังสำหรับ missing bar

อย่านับทุก timestamp ที่ไม่อยู่ใน grid เดียวกันเป็น data loss ทันที เพราะ SET มี random opening/
closing และ intermission ส่วนไฟล์ MT5 มี timestamp template ของ broker เอง ควรตรวจร่วมกับ
official SET trading calendar/session metadata ก่อนสรุป missing จริง

## ข้อควรระวังสำหรับ volume

`volume` ในชุดนี้คือ MT5 `<VOL>` ไม่ใช่ `tick_volume` และไม่ควรสมมติว่าเท่ากับ volume จาก SET
หรือ source อื่นโดยไม่ตรวจหน่วยและ scope ของรายการซื้อขายก่อน โดยเฉพาะ ADVANC มีช่วงประวัติที่
ค่า MT5 volume ต่ำกว่า master ประมาณ 100 เท่า จึงควรตรวจ scale ตามช่วงเวลาแทนการใช้ global factor

## Provenance

สร้างจากไฟล์:

- `ADVANC_M10_201704120950_202608281630.csv`
- `KBANK_M10_201704070950_202608281630.csv`

กฎและข้อจำกัดอ้างอิงจากเอกสารใน `CN340_stock/data/docs/` ได้แก่
`DATA_DICTIONARY.md`, `DATA_DISCOVERY.md`, `DATA_SOURCES.md`, `KNOWLEDGE.md`,
`MASTER_DATASET_BUILD_GUIDE.md`, `MONITORING.md` และ `REPRODUCIBILITY.md`
