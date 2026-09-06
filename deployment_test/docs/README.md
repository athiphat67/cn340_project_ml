# Deployment feed test

เครื่องมือนี้เป็น sandbox สำหรับพิสูจน์ว่า Oanor SET API ส่งข้อมูล quote สดของ
`ADVANC` และ `KBANK` ได้ทัน, ครบ, และมี fallback ก่อนนำไปผูกกับ model หรือ watcher จริง
เครื่องมือนี้ไม่เขียน `data/raw`, `data/processed` หรือ prediction ของโปรเจกต์

Oanor SET API เป็น snapshot quote API ไม่ใช่ historical 1-minute candle API โดย response
ที่สำคัญคือ `meta.timestamp`, `data.quotes[].ticker`, `price` และ `volume` ส่วน `open`,
`high`, `low` เป็นค่าของวันนั้น การสร้าง candle 10m จริงต้องให้ watcher เก็บ snapshot
ต่อเนื่อง แล้ว aggregate จาก `price` และตรวจ volume ตาม contract ของ source ก่อนนำไปใช้กับ model

## ติดตั้งด้วย Python 3.11

จาก repository root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python3.11 -m pip install --upgrade pip
python3.11 -m pip install -r deployment_test/requirements.txt
```

`requirements.txt` ของ sandbox อ้างอิง shared dependencies ของ repository แล้ว; REST ใช้
`urllib` จาก standard library

## ตั้งค่า secret และ config

สร้าง config local:

```bash
cp deployment_test/config.example.yaml deployment_test/config.local.yaml
```

ใน repository-root `.env` ให้เพิ่มค่า Oanor ที่สร้างจาก Developer Dashboard:

```dotenv
OANOR_SET_API_KEY=your_oanor_set_key
OANOR_SET_API_BASE_URL=https://api.oanor.com/set-api
```

ห้ามใส่ key ลงใน `config.local.yaml`, source code, log, capture หรือ Git. ทั้ง `.env` และ
output ใต้ `deployment_test/logs`, `cache`, `captures` ถูก ignore แล้ว

## คำสั่งใช้งาน

## โครงสร้าง fetcher

```text
deployment_test/
├── config.example.yaml       # Oanor endpoint, symbols, SET sessions, wall-clock policy
├── config.local.yaml         # local copy; ignored by Git
├── src/
│   ├── fetcher.py             # bounded polling loop and 10m candle builder
│   ├── oanor_client.py        # Oanor REST client and retry policy
│   ├── fetch_test.py          # preflight, probe, quality and fallback checks
│   ├── quality.py             # timestamp/OHLCV validation
│   ├── candles.py             # complete 10m aggregation only
│   └── storage.py             # logs and atomic CSV/cache writes
├── output/<run-id>/           # observations.csv and candles_10m.csv; ignored
├── captures/                  # raw Oanor response per request; ignored
├── cache/                     # last-good snapshot for fallback; ignored
└── logs/fetch_log.csv         # request metrics; ignored
```

สำหรับรอบทดสอบที่ต้องการยืนยันว่าได้ candle จริง แนะนำอย่างน้อย 20 นาที โดย fetcher จะยิง
ตาม wall-clock ที่วินาที `03` ของทุกนาที:

```bash
.venv/bin/python -m deployment_test.src.fetcher \
  --minutes 20 \
  --require-candle
```

`--require-candle` ทำให้ process จบด้วย exit code `2` ถ้ารอบนี้ไม่มี completed 10m candle
ของ symbol ใด symbol หนึ่ง ซึ่งเหมาะสำหรับเป็น gate ก่อน prediction โดยไม่ลบข้อมูลของ symbol
ที่พร้อมกว่า

ระบบจะยิง Oanor หนึ่ง request ต่อรอบ โดย request เดียวขอทั้ง `ADVANC` และ `KBANK`, บันทึก
raw response, เขียน metrics ลง `logs/fetch_log.csv`, เก็บ snapshot ที่ไม่ซ้ำ minute ลง
`output/<run-id>/observations.csv` และเขียนเฉพาะ candle 10m ที่มี minute observation ครบ
10 จุดและ bar ปิดแล้วลง `output/<run-id>/candles_10m.csv` กด `Ctrl-C` ได้หลังจบรอบใด ๆ
เพราะ output ถูกเขียนทุกครั้งหลัง fetch สำเร็จ

ไฟล์ output เป็น canonical long format รวมทั้งสอง symbol โดยใช้ `symbol` เป็นตัวแยก
ข้อมูล ส่วน log จะมีหนึ่งแถวต่อ symbol ต่อ request เพื่อให้ตรวจ synchronization ได้ง่าย
ถ้า symbol หนึ่งไม่มีข้อมูล อีก symbol ยังถูกเก็บและสร้าง candle ต่อได้; readiness และ fallback
จะถูกประเมินแยกต่อ symbol

คอลัมน์ `request_time` และ `received_time` เป็น UTC ส่วน `request_time_th` และ
`received_time_th` เป็นเวลาไทย `Asia/Bangkok` ที่มี offset ชัดเจนเป็น `+07:00`
เพื่อให้เทียบกับ cutoff `15:59` ได้โดยตรง

`candles_10m.csv` ใช้คอลัมน์ตาม canonical 10m master dataset ได้แก่ timestamp/bar_end,
trade_date, symbol, provenance, OHLCV, completeness และ verification flags ส่วน
`tick_volume`, `spread`, `source_timezone` ไม่มีใน Oanor จึงเก็บว่างตามข้อจำกัดของ source

ข้อควรระวัง: Oanor ส่ง snapshot ไม่ใช่ historical 1-minute bars ดังนั้น high/low ของ candle
เป็น high/low จากราคาที่ polling พบเท่านั้น และ `volume` คำนวณจากส่วนต่างของ snapshot volume
ที่ถือเป็น cumulative volume; ต้อง validate semantics นี้ตลอด full-session run ก่อนใช้สร้าง
feature จริง

ทดสอบ unit tests แบบไม่เรียก network:

```bash
python3.11 -m unittest discover -s deployment_test/tests -v
```

ตรวจ subscription และ schema ของทั้งสอง symbol ก่อนเสมอ:

```bash
python3.11 -m deployment_test.src.fetch_test --mode preflight
```

วัด REST สองรอบ, เทียบ response hash สำหรับ revision, และสร้างเฉพาะ 10-minute candles
ที่ปิดครบแล้ว:

```bash
python3.11 -m deployment_test.src.fetch_test --mode probe
```

หลังมี successful probe แล้ว ให้จำลอง provider ล่มและตรวจ fallback จาก last-good cache:

```bash
python3.11 -m deployment_test.src.fetch_test --mode fallback
```

ลำดับตรวจสอบที่แนะนำหลังล้าง runtime data ใหม่:

```bash
# 1) ตรวจ key, subscription, symbol และ schema
.venv/bin/python -m deployment_test.src.fetch_test --mode preflight

# 2) เก็บ snapshot ตาม wall-clock จนมี completed candle ของทั้งสอง symbol
.venv/bin/python -m deployment_test.src.fetcher \
  --minutes 20 --require-candle

# 3) บังคับจำลอง fetch failure; ต้องได้ FALLBACK ทั้งสอง symbol
.venv/bin/python -m deployment_test.src.fetch_test --mode fallback
```

ถ้า step 3 ได้ `FAILED` แปลว่ายังไม่มี completed candle ใน cache ห้ามนำข้อมูลไป predict
และถ้า step 2 ได้ exit code `2` ให้ตรวจ `observations.csv` ว่ามี source minute ขาดหรือไม่
ก่อนเริ่มรอบใหม่

ไม่มี WebSocket client ใน scope นี้ เพราะ Oanor SET API ที่ใช้เป็น REST snapshot API
หากต้องการ streaming ภายหลังต้องเลือก source ใหม่และทำ source approval แยก

หาก preflight ได้ `UNSUPPORTED_ENTITLEMENT` และ error เป็น `subscription is required` ให้เข้า
Marketplace ของ Oanor แล้วกด Subscribe ที่ SET API ก่อนสร้าง/เลือก key; การสร้าง key อย่างเดียว
ยังไม่เปิดสิทธิ์เรียก API

## ผลลัพธ์

ทุก request เขียน CSV ที่ `deployment_test/logs/fetch_log.csv` โดยมีอย่างน้อย
`request_time`, `request_time_th`, `received_time`, `received_time_th`, `latest_data_time`,
`latency_ms`, `row_count`, `unique_observation_count`, `poll_duplicate_count`,
`candle_count`, `candle_ready`, `status`, และ
`error_message` พร้อมรายการคอลัมน์ที่ provider ส่งมา, จำนวน missing/duplicate/invalid
OHLCV, out-of-session/future timestamp, retry, response hash, revision flag และ fallback state

- `captures/` เก็บ raw provider response ต่อ request เพื่อเทียบการแก้ย้อนหลัง
- `cache/last_good_<symbol>.json` เก็บ observation ล่าสุดและ candle ที่สร้างได้
- response hash ที่เปลี่ยนในข้อมูล timestamp เดิมต้องถูกตรวจจาก captures ก่อนนำ source
  ไปใช้จริง

ดูขอบเขต acceptance criteria และข้อจำกัดได้ที่ [SCOPE.md](SCOPE.md); บันทึกผลจริงลง
[summary.md](summary.md)
