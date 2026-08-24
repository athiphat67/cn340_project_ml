# Data

โฟลเดอร์นี้เป็นศูนย์กลางจัดเก็บข้อมูลของโปรเจกต์ ตั้งแต่ข้อมูลดิบจนถึงผลการทำนาย โดยแบ่งข้อมูลตามสถานะเพื่อให้ตรวจสอบที่มาและทำซ้ำการทดลองได้

## Data flow

```text
Data source ภายนอก
        ↓
data/raw/          ข้อมูลต้นฉบับ ห้ามแก้ทับ
        ↓ validate / clean / normalize
data/processed/    ข้อมูลพร้อมสร้าง feature และ train model
        ↓
src/task1-3/       สร้าง feature, label, train และ evaluate
        ↓
data/predictions/  prediction และ actual ที่บันทึกภายหลัง
```

## โครงสร้างข้อมูล

| Folder | หน้าที่ | แก้ไขข้อมูลเดิมได้หรือไม่ |
|---|---|---|
| `raw/` | เก็บข้อมูลจากแหล่งข้อมูลภายนอกตามต้นฉบับ | ไม่ได้ |
| `processed/` | เก็บข้อมูลที่ผ่าน validation และ preprocessing | สร้าง version ใหม่เมื่อเปลี่ยนขั้นตอน |
| `predictions/` | เก็บผล prediction ของแต่ละ model/run | ไม่ควรเขียนทับผลเดิม |

## Data contract เบื้องต้น

ข้อมูลราคาหุ้นควรมีอย่างน้อยคอลัมน์ต่อไปนี้:

```text
timestamp, symbol, open, high, low, close, volume
```

กติกาของแต่ละคอลัมน์:

- `timestamp` ต้องระบุ timezone และเรียงจากอดีตไปอนาคต
- `symbol` ต้องเป็น `KBANK` หรือ `ADVANC` ตามข้อมูลที่ใช้
- `open`, `high`, `low`, `close`, `volume` ต้องเป็นตัวเลข
- ราคาต้องใช้หน่วยเดียวกันทั้ง pipeline
- ห้ามมี duplicate ของ `symbol + timestamp`

ถ้าใช้ข้อมูลภายนอก เช่น SET Index หรือหุ้นอีกตัวเป็น feature ต้องระบุ source และวิธีจับคู่ timestamp ให้ชัดเจน

## กติกาป้องกัน data leakage

- Feature ของ prediction รอบหนึ่งต้องใช้เฉพาะข้อมูลที่เกิดก่อนหรือเท่ากับ cutoff time
- Target ต้องเป็นข้อมูลอนาคตที่เราต้องการทำนาย และห้ามปะปนอยู่ใน feature
- การแบ่ง train/validation/test ต้องแบ่งตามเวลา ไม่สุ่มข้ามช่วงเวลา
- Indicator ที่มี rolling window ต้องคำนวณจากข้อมูลในอดีตเท่านั้น
- ห้ามใช้ `actual` ที่ทราบภายหลังมา train โมเดลของ prediction รอบเดิม

## Metadata ที่ต้องบันทึก

ทุกชุดข้อมูลหรือการทดลองควรระบุ:

- แหล่งที่มาและ URL/API ที่ใช้
- วันที่และเวลาที่ดาวน์โหลด
- ช่วงเวลาของข้อมูล
- interval เช่น `5min`, `15min` หรือ `1d`
- timezone
- ขั้นตอน preprocessing และ version
- ผู้รับผิดชอบหรือ commit ที่สร้างข้อมูล

## Naming convention

แนะนำให้ตั้งชื่อไฟล์ตามรูปแบบ:

```text
{symbol}_{interval}_{start-date}_{end-date}.csv
```

ตัวอย่าง:

```text
KBANK_15min_2025-01-01_2025-03-31.csv
ADVANC_1d_2024-01-01_2025-03-31.csv
```

## ข้อควรระวังในการใช้ Git

- ห้าม commit API key, token หรือข้อมูลใน `.env`
- หลีกเลี่ยงการ commit raw data หรือไฟล์ขนาดใหญ่โดยไม่ตกลงกับทีม
- ถ้าข้อมูลมีข้อจำกัดด้านลิขสิทธิ์ ให้เก็บเฉพาะ script สำหรับดาวน์โหลดและเอกสารวิธีเตรียมข้อมูล
- เมื่อแก้ preprocessing ให้สร้างไฟล์หรือ version ใหม่ เพื่อให้ผลการทดลองเดิมยังตรวจสอบได้
