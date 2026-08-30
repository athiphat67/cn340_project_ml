# iTick 30-minute SET dataset

คู่มือนี้เป็นคู่มือปฏิบัติการฉบับเดียวสำหรับ local agent ที่ต้องสร้าง raw และ processed master
dataset ของ `ADVANC`/`KBANK` ที่ interval `30m`. ไม่จำเป็นต้องนำ raw dataset จากเครื่องอื่นมา
เพราะ raw เป็นข้อมูล private และแต่ละเครื่องควรใช้ token ของตัวเอง

ข้อมูลที่ได้พร้อมใช้สร้าง feature ในระดับ prototype หลังผ่าน pipeline นี้ แต่ยังไม่ใช่ข้อมูลทางการ
ของ SET และห้ามใช้แทน official SET close โดยไม่ทำ reconciliation เพิ่ม

## คำสั่งเดียว: raw → clean master

ตั้งค่า token เฉพาะใน `.env` (ห้าม commit):

```env
ITICK_API_TOKEN=your-token
ITICK_API_BASE_URL=https://api-free.itick.org/stock/kline
```

จาก repository root ให้เตรียม environment และตรวจว่ามี token โดยไม่พิมพ์ token ออกมา:

```bash
cp .env.example .env
# เปิด .env ด้วย editor แล้วเติม ITICK_API_TOKEN ของเครื่องนี้
awk -F= '/^ITICK_API_TOKEN=/{print "ITICK_API_TOKEN is configured"}' .env
```

รันจาก repository root:

```bash
venv/bin/python -m src.data_ingestion.fetch_itick \
  --download --normalize \
  --symbols ADVANC KBANK \
  --intervals 30m \
  --lookback-days-download 500
```

`--download` จะเขียน raw API JSON ไปที่ `data/raw/itick/<run-id>/` และ `--normalize` จะสร้าง
master dataset เดียวที่ `data/processed/itick/`. หาก run หยุดกลางคัน ให้ใช้ `--resume-dir`
ชี้ไปยัง run เดิม; ห้ามแก้ไขหรือลบ page ที่ดาวน์โหลดแล้ว. หากต้อง rebuild หลังมี processed
อยู่แล้ว ให้ใช้ output root ใหม่เพื่อรักษา immutability แล้วตรวจ metadata ก่อนนำไปใช้.

Free plan จำกัด 5 requests/minute; downloader จึงใช้ delay 12 วินาทีและ limit 500 โดยค่าเริ่มต้น
พร้อม retry เฉพาะ timeout, HTTP 429 และ 5xx. หากหยุดระหว่างทาง ให้ใช้ `--resume-dir` ชี้ไปยัง
raw run เดิม แล้วรัน `--download --normalize` ซ้ำ

## Output และสิทธิ์การแก้ไข

```text
data/raw/itick/<run-id>/                 # immutable API JSON, manifest, checkpoint
data/processed/itick/
├── ADVANC.parquet / ADVANC.csv           # clean normalized bars ทั้งหมด
├── KBANK.parquet / KBANK.csv
├── metadata.json
└── quarantine.jsonl
```

Raw JSON ห้ามแก้ไขหรือเขียนทับ. Probe responses อยู่แยกใน `data/raw/probe/itick-probe/` และ
ไม่ใช้เป็น input ของ canonical dataset. Processed canonical dataset จะสร้างจาก raw run เดียวที่บันทึกใน
`metadata.json`; หากเปลี่ยน raw input หรือกติกา ต้องใช้ output root ใหม่. ทั้ง raw, CSV และ
Parquet ถูก `.gitignore`; commit เฉพาะโค้ดและ README นี้. ห้ามส่ง token, `.env` หรือ dataset
ให้ผู้อื่นจนกว่าจะยืนยันเงื่อนไข retention/redistribution ของ iTick

ชุด canonical ปัจจุบันเริ่ม `2025-04-28`: แถวก่อนหน้านั้น 8 วันถูก quarantine เพราะ volume และ
turnover ผิดปกติอย่างรุนแรง. แถว label นอก `09:30–16:30` จำนวน 34 แถวในช่วง `2025-05-06..14`
ก็ถูก quarantine เช่นกัน; raw เดิมยังคงอยู่และเหตุผลอยู่ใน `quarantine.jsonl`.

## Fields ที่พร้อมใช้

| Field | ความหมาย |
|---|---|
| `timestamp` | bar label, timezone-aware `Asia/Bangkok` |
| `bar_end` | `timestamp + 30 minutes` |
| `trade_date` | วันที่ตามเวลาไทย |
| `symbol`, `source_symbol` | `ADVANC` หรือ `KBANK` |
| `source`, `market`, `currency`, `interval` | `itick`, `SET`, `THB`, `30m` |
| `open`, `high`, `low`, `close`, `volume` | raw/unadjusted OHLCV จาก iTick |
| `turnover_value` | iTick `tu` (transaction amount) |
| `session`, `is_set_trading_window`, `is_complete` | กติกาเวลาและความพร้อมใช้ |
| `retrieved_at`, `raw_record_id`, `raw_file`, `raw_sha256` | provenance และ audit |

`t` ของ iTick เป็น Unix milliseconds UTC; pipeline แปลงเป็น `Asia/Bangkok` (`+07:00`). CSV
ยังเก็บ ISO-8601 พร้อม `+07:00`. `v` คือ transaction volume และ `tu` คือ transaction amount.

## เวลา SET และ feature cutoff

SET มี pre-open 09:30, regular session เช้าเริ่มแบบสุ่ม 09:55–10:00 ถึง 12:30, pre-open บ่าย
13:30, regular session บ่ายเริ่มแบบสุ่ม 13:55–14:00 ถึง 16:30, pre-close และ off-hour จนถึง
17:00 ตาม [SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours).

| `session` | ใช้ใน canonical dataset |
|---|---|
| `pre_open_am` (09:30), `morning`, `intermission`, `pre_open_pm`, `afternoon`, `pre_close` (16:30) | เก็บเมื่อ label อยู่ระหว่าง 09:30–16:30 |
| `off_hour`, `outside_session` | quarantine; ไม่เข้าสู่ canonical dataset |

Canonical dataset ชุดเดียวเก็บ label ทุกแท่งตั้งแต่ `09:30` ถึง `16:30` รวมทั้งสองขอบ เพื่อรักษาราคาเปิด,
ราคาปิดและ volume รายวัน. ทุกแถวใน canonical dataset ผ่าน quality policy แล้ว ส่วนการเลือกแถวตาม
เวลาที่รู้ข้อมูลได้จริงให้ feature pipeline ใช้ `is_complete` และ `bar_end <= prediction_at` เอง.

ตัวอย่างการเลือกข้อมูลสำหรับ prediction เวลา `15:45` (ไม่ใช่ส่วนหนึ่งของ cleaning และเปลี่ยนเวลาได้):

```python
features = df[
    df["is_set_trading_window"]
    & df["is_complete"]
    & (df["bar_end"] <= prediction_at)
]
```

ห้ามใช้แท่ง `16:30` เป็น feature ของ prediction ก่อนตลาดปิด แม้แท่งนี้จะอยู่ใน master แล้วก็ตาม;
แท่งนี้มีไว้สำหรับ close/target และ daily aggregation. กฎนี้เป็น point-in-time rule ของ downstream
ไม่ใช่เหตุผลที่จะลบข้อมูลออกจาก master

## Quality checklist

| Gate | Pipeline ทำอะไร | สถานะ |
|---|---|---|
| Raw immutable + manifest/checkpoint | เก็บ response แยก page พร้อม SHA-256 | ผ่าน |
| Requested range | filter ใน processed เท่านั้น | ผ่าน |
| Timezone | UTC → `Asia/Bangkok` และเก็บ offset | ผ่าน |
| Session | เก็บทุก label 09:30–16:30; ข้างนอก quarantine | ผ่าน |
| Duplicate | dedup ตาม symbol + timestamp | ผ่าน |
| OHLCV | required fields, positive price, OHLC range, non-negative volume | ผ่าน; แถวผิดปกติไป `quarantine.jsonl` |
| Feature readiness | กรองภายหลังด้วย `is_complete` และ `bar_end <= prediction_at` | ให้ downstream กำหนด |
| SET holiday/halt/no-trade reconciliation | ยังไม่มี official calendar feed | ยังไม่ผ่าน |
| iTick bar-label/finalization semantics | ยังไม่มี confirmation ทางการ | ยังไม่ผ่าน |
| SET 30m independent reconciliation / volume scope | ต้องใช้ official intraday source | ยังไม่ผ่าน |
| Final 30m master release | Phase 2 source gate ยัง deferred | ไม่ผ่าน |

ดังนั้น dataset นี้พร้อมสำหรับ prototype feature engineering ภายใต้ filtering rule ข้างต้น แต่ไม่พร้อม
สำหรับ official backtest, final reporting หรือ master release
