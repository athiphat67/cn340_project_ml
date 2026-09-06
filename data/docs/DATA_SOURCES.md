# Data sources

เอกสารนี้กำหนด source ที่ใช้อยู่จริงของโปรเจกต์ แยกตามหน้าที่ของข้อมูลเพื่อไม่ให้ live
deployment feed ปะปนกับ historical training data

## Current source policy

| งาน | Source | สถานะ | Contract |
|---|---|---|---|
| Live SET snapshot | Oanor SET API | baseline เดียวของ `deployment_test` | `ADVANC`, `KBANK`, REST `/v1/quote`, `codes` แบบ comma-separated |
| Historical daily OHLCV | Yahoo Chart | ใช้กับ historical pipeline เดิม | `KBANK.BK`, `ADVANC.BK`, interval `1d` |

Oanor เป็น source เดียวของ deployment probe เพราะสามารถตอบ quote ของหุ้นไทยทั้งสองตัวใน
batch เดียวและส่ง `meta.timestamp` สำหรับวัด freshness ได้ ([Oanor SET API](https://www.oanor.com/api/set-api))

## Oanor live contract

- Base URL: `https://api.oanor.com/set-api`
- Endpoint: `GET /v1/quote?codes=ADVANC,KBANK`
- Authentication: header `x-oanor-key`
- Response fields ที่ใช้: `data.quotes[].ticker`, `price`, `volume`, `meta.timestamp`
- ข้อมูลเป็น snapshot ไม่ใช่ historical 1-minute OHLCV
- การสร้าง candle 10m ต้องเก็บ snapshot ต่อเนื่องและไม่ใช้ partial candle
- key เก็บใน `.env` เท่านั้น; raw response, log และ cache ของ deployment probe ไม่ commit

รายละเอียดขั้นตอนทดสอบอยู่ที่ [`deployment_test/docs/README.md`](../../deployment_test/docs/README.md)
และ acceptance criteria อยู่ที่ [`deployment_test/docs/SCOPE.md`](../../deployment_test/docs/SCOPE.md)

## Historical daily contract

Historical pipeline ปัจจุบันใช้ Yahoo Chart สำหรับข้อมูลรายวันตาม configuration ใน
`configs/default.yaml` และ mapping ใน `configs/symbols.yaml` การใช้ส่วนนี้มีไว้เพื่อสร้างหรือ
ตรวจ historical master dataset ไม่ได้เป็น fallback ของ live deployment

- Canonical symbols: `ADVANC`, `KBANK`
- Provider symbols: `ADVANC.BK`, `KBANK.BK`
- Interval: `1d`
- Timezone: `Asia/Bangkok`
- Raw payload: `data/raw/yahoo/<run-id>/`
- Normalized output: `data/processed/daily/`

ตรวจ schema, checksum, chronological split และ data leakage ตามเอกสารของแต่ละ stage ก่อนนำ
historical output ไป train model

## Source changes

การเปลี่ยน live source, historical source, symbol mapping, interval หรือ timestamp semantics
ต้องอัปเดตเอกสารและทดสอบ contract ที่เกี่ยวข้องก่อนใช้งานจริง ห้ามเพิ่ม provider ใหม่ไว้เป็น
silent fallback โดยไม่ผ่าน source validation, quota check, license review และ freshness probe

Source candidates และ test artifacts ที่ไม่ได้อยู่ในตารางด้านบนถูกนำออกจาก repository แล้ว
เพื่อให้ baseline ของ deployment ชัดเจนและตรวจสอบซ้ำได้
