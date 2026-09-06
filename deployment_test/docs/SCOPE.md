# Scope: Oanor SET deployment-feed probe

## Objective

วัดความพร้อมของ Oanor SET API สำหรับ live quote ของ `ADVANC` และ `KBANK`
เพื่อใช้ตัดสินใจก่อนสร้าง watcher/deployment จริง
ที่ต้องส่ง prediction ก่อน `15:59 Asia/Bangkok`

## In scope

- REST subscription preflight สำหรับทั้งสอง symbol ใน request เดียว
- bounded local fetcher สำหรับ polling snapshot และสร้าง canonical 10m candle
- observation ledger แยกจาก derived candle output เพื่อเตรียม downstream feature pipeline
- REST latency, provider freshness delay, schema, missing bars, duplicates, timestamp และ
  OHLCV consistency
- repeated requests, raw-response captures, response hash และ `revision_detected` เพื่อหา
  การแก้ย้อนหลัง
- การเปรียบเทียบเวลาที่ข้อมูลล่าสุดของ ADVANC กับ KBANK พร้อม log เดียวกัน
- retry เฉพาะ timeout/network/429/5xx
- last-good fallback แบบ local สำหรับ latest valid observation และ candle ที่สร้างได้
- wall-clock polling หนึ่ง request ต่อ minute boundary โดยไม่ผูกกับเวลาที่ request ก่อนหน้าเสร็จ
- การเก็บข้อมูลและ fallback แยกต่อ symbol; symbol หนึ่งล้มเหลวไม่ทำให้ข้อมูลของอีก symbol หาย
- output schema ที่ align กับ project-approved 10m master dataset

## Explicitly out of scope

- training, feature engineering, prediction หรือ submission จริง
- การแก้ source contract/canonical data pipeline ใน `src/data_ingestion`
- การเขียน raw data ลง `data/` หรือ upload ไป Supabase/Hugging Face
- การอ้างว่า Oanor free plan มี quota ตามตัวเลขหน้า marketplace โดยไม่ตรวจ account จริง
- feature engineering, target และ prediction pipeline

## Data rules

1. Oanor response เป็น snapshot; `meta.timestamp` คือเวลาที่ response ระบุ
2. `price` ใช้เป็นราคาที่สังเกตได้ และ `volume` ต้องตรวจว่าเป็นปริมาณสะสมก่อน aggregate
3. `open`, `high`, `low` จาก quote เป็นค่ารายวัน ห้ามนำไปใช้เป็น OHLC ของ candle 10m
4. candle deployment คือ `10min` และต้องสร้างจาก snapshot ที่ watcher เก็บต่อเนื่อง
5. candle จะถูกนำไป cache ได้เมื่อมี source minute ครบ 10 แถวและถึงเวลา bar end แล้ว
6. current partial candle, missing/duplicate rows, หรือ invalid OHLCV ต้องไม่เงียบหาย:
   ต้องแสดงใน log และทำให้สถานะเป็น `OK_WITH_WARNINGS` หรือ `FAILED`
7. เมื่อ fetch ล้มเหลว ให้ใช้ cache เฉพาะเมื่อมี last-good candle; มิฉะนั้นเป็น `FAILED`
8. Oanor snapshot ไม่ใช่ official minute bar; candle 10m เป็น polling-derived approximation
   และต้องไม่ถูกเรียกว่า official OHLCV โดยอัตโนมัติ
9. `--require-candle` เป็น readiness gate ก่อน prediction และต้องมี completed candle ของทุก symbol
   ที่อยู่ใน config; gate นี้ไม่หยุดการเก็บข้อมูลของ symbol ที่ยังพร้อมอยู่

## Status meanings

| Status | Meaning |
|---|---|
| `PRECHECK_OK` | Oanor ตอบ quote ของ symbol ที่ร้องขอและมี field ขั้นต่ำ |
| `PRECHECK_WARNINGS` | ได้ schema แต่แถวตอบกลับมีข้อสังเกต |
| `UNSUPPORTED_ENTITLEMENT` | key/subscription/symbol/endpoint ใช้ไม่ได้ จึงห้ามเปิด watcher |
| `OK` | fetch และ validation ผ่าน |
| `OK_WITH_WARNINGS` | fetch ได้ แต่พบ quality warning ต้อง review ก่อนใช้งาน |
| `FALLBACK` | fetch ล้มเหลวและใช้ last-good cache ได้ |
| `FAILED` | fetch ล้มเหลวและไม่มี fallback |

## Go/no-go ก่อน deployment

ให้เลือกเวลา fetch จริงหลังเก็บหลักฐานในวันซื้อขายอย่างน้อยหลายวัน โดยต้องยืนยันว่า:

- preflight ผ่านทั้ง ADVANC และ KBANK ใน Oanor account เดียวกัน
- p95 ของ `data_delay_seconds` และ latency มี buffer พอสำหรับ cutoff
- 10-minute candle ล่าสุดปิดครบก่อน snapshot และไม่ใช้ partial bar
- fallback มีอายุไม่เกินเกณฑ์ที่ทีมอนุมัติ และแสดง degraded status ชัดเจน
- repeated captures ไม่พบ revision ที่โมเดลรับมือไม่ได้
- quote snapshot ของทั้งสอง symbol มาจาก request เดียวกันและ timestamp อยู่ในเกณฑ์ที่รับได้

ข้อเสนอเวลาเริ่มทดลอง: เก็บ REST evidence ตลอด session; รอบ production ในอนาคตควร freeze
feature snapshot ราว `15:40`, ตรวจ/fallback รอบสุดท้าย `15:44`, predict `15:45`, และส่งให้
เสร็จก่อน `15:59` แต่เวลานี้เป็นสมมติฐานจนกว่าจะมี latency evidence จริง
