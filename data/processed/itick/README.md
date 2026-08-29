# iTick 30-minute dataset (prototype)

ชุดนี้คือ normalized iTick K-line สำหรับ `ADVANC` และ `KBANK` บนตลาด `SET` ที่ความละเอียด
`30m` ใช้สำหรับทดลองสร้าง feature ได้ แต่ **ไม่ใช่ final master dataset** และห้ามนำไปอ้างว่า
เป็นข้อมูลทางการของ SET จนกว่า Phase 2 final-source gate จะผ่าน

## ที่อยู่และการอ่านไฟล์

Run ปัจจุบันอยู่ที่ `30m/20260826T143255Z-filtered/`:

```text
ADVANC.parquet  ADVANC.csv
KBANK.parquet   KBANK.csv
metadata.json
```

ใช้ Parquet สำหรับ pipeline และ CSV สำหรับการเปิดดูด้วย IDE/spreadsheet. CSV เก็บ timestamp
แบบ ISO-8601 พร้อม `+07:00` เพื่อไม่ให้ timezone หาย

```python
import pandas as pd

bars = pd.read_parquet("data/processed/itick/30m/20260826T143255Z-filtered/ADVANC.parquet")
regular = bars.loc[bars["is_regular_session"]].copy()
```

Raw input อยู่ที่ `data/raw/itick/20260826T143255Z/` และไม่ต้องแก้ไขหรือเขียนทับ

## Schema ที่ใช้

ฟิลด์ตาม master-data contract มีครบ: `timestamp`, `trade_date`, `symbol`, `source`,
`source_symbol`, `market`, `currency`, `interval`, `open`, `high`, `low`, `close`, `volume`,
`is_complete`, `retrieved_at`

ฟิลด์เสริมสำหรับ provenance และเวลา:

| Field | ความหมาย |
|---|---|
| `timestamp` | เวลา label ของ bar ใน `Asia/Bangkok` |
| `bar_end` | `timestamp + 30 minutes`; ใช้ตรวจว่า bar ปิดก่อน prediction cutoff |
| `turnover_value` | iTick `tu` (transaction amount) |
| `session` | การจัดกลุ่มช่วงเวลา SET โดยอิงเวลา label |
| `is_regular_session` | `true` เฉพาะ `morning` และ `afternoon` |
| `source_timezone` | `UTC`; iTick `t` เป็น Unix milliseconds UTC ก่อนแปลง |
| `raw_record_id`, `raw_file`, `raw_sha256` | trace กลับไปหา raw JSON ได้ |

ราคาเป็น raw/unadjusted THB. `v` ของ iTick เป็น transaction volume และ `tu` เป็น transaction
amount; scope ว่าครอบคลุม AOM/auction/trade report ครบเพียงใดยังไม่ได้ยืนยันกับ SET

## Timezone และ SET sessions

`timestamp` ใน Parquet เป็น timezone-aware `Asia/Bangkok` และ CSV แสดง offset `+07:00`.
ค่าทุก timestamp อยู่บนขอบ 30 นาที (`:00` หรือ `:30`). iTick ส่ง `t` เป็น epoch milliseconds;
pipeline แปลงจาก UTC ด้วย `ZoneInfo("Asia/Bangkok")`.

การจัด session อ้างอิง [SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours):

| `session` | ช่วง label เวลาไทย | ใช้เป็น regular feature หรือไม่ |
|---|---:|---|
| `pre_open_am` | 09:30–ก่อน 10:00 | ไม่ใช้โดยค่าเริ่มต้น |
| `morning` | 10:00–ก่อน 12:30 | ใช้ได้ |
| `intermission` | 12:30–ก่อน 13:30 | ไม่ใช้ |
| `pre_open_pm` | 13:30–ก่อน 14:00 | ไม่ใช้โดยค่าเริ่มต้น |
| `afternoon` | 14:00–ก่อน 16:30 | ใช้ได้ |
| `pre_close` | 16:30–ก่อน 17:00 | ไม่ใช้โดยค่าเริ่มต้น |
| `off_hour` / `outside_session` | เวลาอื่น | ไม่ใช้; เก็บไว้ audit |

SET เปิด regular morning แบบสุ่มระหว่าง 09:55–10:00, afternoon แบบสุ่มระหว่าง 13:55–14:00,
และปิดแบบสุ่มระหว่าง 16:35–16:40. ดังนั้น 10:00 และ 14:00 เป็นจุดเริ่ม regular grid ที่ปลอดภัย
สำหรับแท่ง 30 นาที แต่ session label ของ provider ยังเป็น **working assumption** ไม่ใช่การยืนยัน
จาก feed ทางการของ SET

## ใช้สร้าง feature อย่างปลอดภัย

สำหรับ prediction time `15:45 Asia/Bangkok` ให้ใช้เฉพาะ:

```python
cutoff = pd.Timestamp("2026-08-26 15:45", tz="Asia/Bangkok")
eligible = bars.loc[
    bars["is_regular_session"]
    & bars["is_complete"]
    & (bars["bar_end"] <= cutoff)
].copy()
```

ภายใต้ working assumption ว่า `timestamp` เป็นเวลาเริ่มแท่ง จะใช้ regular bar ของช่วงบ่ายได้ถึง
`15:00` (จบ 15:30) และต้องไม่ใช้ bar `15:30` (จบ 16:00) สำหรับ cutoff 15:45. ห้าม forward-fill
ช่วงพักกลางวัน วันหยุด หรือ bar ที่ไม่มีการซื้อขาย

## Checklist ของ run นี้

| Gate | ผล | หมายเหตุ |
|---|---|---|
| Raw immutable พร้อม manifest/checkpoint | ผ่าน | raw JSON แยก page และมี SHA-256 |
| Requested range 500 วันถูก filter ใน processed | ผ่าน | actual: 2025-04-16 ถึง 2026-08-26 |
| Schema contract และ provenance | ผ่าน | required fields + raw lineage ครบ |
| Timestamp `Asia/Bangkok` / `+07:00` | ผ่าน | source UTC ถูกแปลงแล้ว |
| เรียงเวลาและ primary-key duplicate | ผ่าน | 0 duplicate ต่อ symbol |
| OHLC invariant / volume ไม่ติดลบ | ผ่าน | 0 violation ใน run นี้ |
| Session classification เทียบ SET hours | ผ่านแบบมีเงื่อนไข | label-to-bar semantics ยังไม่ยืนยันจาก SET/iTick |
| Feature จาก regular, completed bars | ผ่านแบบมีเงื่อนไข | downstream ต้อง filter `is_regular_session` และ `bar_end <= cutoff` |
| SET holiday/calendar reconciliation | ยังไม่ผ่าน | ต้องแยก holiday, halt, no-trade และ provider gap |
| Volume scope และ auction/trade-report semantics | ยังไม่ผ่าน | ห้ามเทียบตรงกับ SET official volume |
| Independent SET 30m reconciliation | ยังไม่ผ่าน | ต้องมี official intraday source หรือ paid Tick Data |
| Final 30m master release | ไม่ผ่าน | contract ยังให้ iTick เป็น prototype only |

สรุป: ชุดนี้ **พร้อมสำหรับ prototype feature engineering และ local experimentation** หากใช้ filtering
rule ข้างต้น แต่ยังไม่พร้อมสำหรับ final reporting, official backtest หรือ release master dataset.

## Rebuild

หลังมี raw run ใหม่ ให้ normalize เป็น version ใหม่เสมอ:

```bash
venv/bin/python -m src.data_ingestion.normalize_itick_30m \
  --raw-run data/raw/itick/<run-id> \
  --output-root data/processed
```

ก่อน promote ไป downstream ให้ตรวจ `metadata.json`, row count, timezone, session distribution,
duplicates และ OHLCV validation อีกครั้ง
