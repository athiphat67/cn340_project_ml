# Processed Data

เก็บข้อมูลที่ผ่านการตรวจสอบและ normalize แล้ว แต่ยังไม่ถือเป็น canonical master dataset
จนกว่า Phase 6 reconciliation จะเสร็จ

ตัวอย่างการประมวลผล:

- แปลง timestamp และ timezone
- เรียงข้อมูลตามเวลา
- ตรวจสอบข้อมูลซ้ำและข้อมูลหาย
- จัดรูปแบบชื่อคอลัมน์ให้เป็นมาตรฐาน
- รวมข้อมูลหลายแหล่งตาม timestamp

## กติกา

- ต้องสามารถอธิบายได้ว่าข้อมูลมาจาก raw file ใด
- ห้ามสร้าง target ที่ใช้ข้อมูลอนาคตปะปนกับ feature
- เก็บ schema ของข้อมูล เช่น `timestamp`, `symbol`, `open`, `high`, `low`, `close`, `volume`
- หากเปลี่ยนขั้นตอน preprocessing ควรสร้าง version หรือไฟล์ใหม่ เพื่อให้ reproduce ผลได้

## Current Phase 5 release

Normalization run `20260825T125500000000Z` ใช้ Phase 3 raw run
`20260825T121909129585Z` และ Phase 4 validation
`20260825T123355776656Z` เป็น input ผลลัพธ์เป็น Parquet แยกตาม symbol:

- `yahoo_chart/1d/20260825T125500000000Z/KBANK.parquet` — 2,432 rows
- `yahoo_chart/1d/20260825T125500000000Z/ADVANC.parquet` — 2,434 rows
- ตัด quarantine `OHLC_RANGE` 4 rows; ไม่มี imputation, forward-fill หรือ deduplication
- ทุก row มี `raw_record_id`, `raw_file` และ `raw_sha256` สำหรับ traceability
- เก็บ raw price และ `adjusted_close` แยกคอลัมน์; ไม่สร้าง feature หรือ target
- ราคาเก็บ decimal precision สูงสุด 15 ตำแหน่งจาก source; volume ใช้ Yahoo-reported daily volume

หลักฐานประกอบอยู่ใน `transformation_manifest.json`, `column_mapping.json`,
`cleaning_report.json`, `quarantine_report.jsonl`, `lineage.jsonl` และ
`post_validation_report.json` ใน release directory
เดียวกัน ไฟล์ข้อมูลและ evidence เป็น ignored local artifacts; commit เฉพาะ code,
requirements และ documentation

## Phase 6 reconciliation status

Reconciliation run `20260825T130000000000Z` ปิดแบบ `PASS_WITH_WARNINGS` โดยตรวจ calendar,
corporate actions และ cross-source evidence แล้ว แต่ยังไม่ authorize final master dataset:

- 4 OHLC anomalies ยังคงถูก quarantine; ไม่มีการแก้ราคาแบบ manual
- 145 zero-volume rows: 14 symbol-rows ตรงกับ known SET holidays และ 131 rows ยังเป็น unresolved provider warnings
- SET sample overlap 117 rows ต่อ symbol มี close difference = 0
- Yahoo corporate-action events 40 รายการถูกเก็บเป็น discovery evidence แต่ยังไม่ verified กับ SET ครบถ้วน

หลักฐานอยู่ใน `data/processed/reconciliation/20260825T130000000000Z/` ได้แก่
`reconciliation_report.json`, `calendar_reference.json`, `source_reconciliation.json`,
`corporate_action_ledger.json` และ `anomaly_resolution.jsonl`
