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

## iTick 30m prototype

รายละเอียดการใช้งาน, timezone/session policy และ checklist อยู่ที่
[`itick/README.md`](itick/README.md).

Run `20260826T143255Z-filtered` สร้างจาก raw iTick run `20260826T143255Z` สำหรับ
`ADVANC` และ `KBANK` โดยใช้ raw K-line fields (`t,o,h,l,c,v,tu`) และเก็บ Parquet พร้อม
metadata/lineage กลับไปยัง raw file และ SHA-256 เดิม

- `t` จาก iTick เป็น Unix milliseconds ที่ตีความเป็น UTC แล้วแปลงเป็น `Asia/Bangkok`
- `timestamp` เป็นเวลาเริ่มต้นของ bar และ `bar_end` เพิ่ม 30 นาทีเพื่อใช้ตรวจ completeness
- เก็บ `session`, `is_regular_session` และ bar นอก regular session ไว้ ไม่ลบทิ้งเงียบ ๆ
- filter เฉพาะ requested range 500 วันใน processed; raw ยังคงข้อมูลเดิมทั้งหมด
- output: `data/processed/itick/30m/20260826T143255Z-filtered/{ADVANC,KBANK}.parquet`
- สถานะ `PASS_WITH_WARNINGS`: iTick ยังเป็น prototype และ 30m ยังไม่ผ่าน Phase 2 final-source gate

การจัด session อ้างอิงเวลา SET: pre-open, morning, intermission, afternoon, pre-close และ
off-hour ตาม [SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)
จึงต้องใช้เฉพาะ `is_regular_session=true` เมื่อ downstream ต้องการ regular AOM session
และต้องตรวจ bar-label/finalization เพิ่มก่อนใช้กับ prediction cutoff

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

## Phase 7 draft master dataset

Dataset version `master-prices-v1-draft-20260825T131500000000Z` สร้าง model-ready draft
จาก Phase 5 normalized data และ Phase 6 exclusion policy:

- input 4,866 rows; output 4,721 rows
- KBANK 2,349 rows; ADVANC 2,372 rows
- exclude zero-volume 145 rows โดยเก็บ `exclusions.jsonl` ไว้ตรวจย้อนหลัง
- coverage ของทั้งสอง symbol ยังเป็น `2016-08-25` ถึง `2026-08-25`
- primary key ไม่ซ้ำ, required fields ไม่เป็น null, ทุกแถว complete และ volume > 0
- ไม่มี feature, target, split label หรือ learned preprocessing
- output SHA-256: `39375fc4d6c0115f1068f16608cc7afdd01271cf4128a46d1f57b4262531192c`

Artifact อยู่ใน `data/processed/master/master-prices-v1-draft-20260825T131500000000Z/`
และยังเป็น private ignored draft เนื่องจาก corporate-action verification ยังไม่ครบ

## Phase 8 point-in-time acceptance

Acceptance run `20260825T133000000000Z` replay cutoff `2026-08-25 15:45 Asia/Bangkok`
กับ Phase 7 draft แล้ว:

- master 4,721 rows; query ณ cutoff คืน 4,719 rows
- same-day daily rows ของ KBANK และ ADVANC ถูก exclude รวม 2 rows
- latest available trade date ของทั้งสองหุ้นคือ `2026-08-24`
- ไม่พบ future/incomplete row และ historical rows ไม่เปลี่ยนหลัง truncate future
- blind-test boundary `2026-09-26` ไม่ถูกล่วงล้ำ
- `retrieved_at` เป็น audit timestamp เท่านั้น และ `adjusted_close` ยังไม่ approved สำหรับ feature/target

Evidence อยู่ใน `data/processed/acceptance/20260825T133000000000Z/` และ Phase 9
reproducibility work ทำต่อได้บน draft แต่ final release ยังถูก block ด้วย corporate-action warning

## Phase 9 reproducibility evidence

Release evidence `20260825T134500000000Z` rebuild master draft จาก normalized และ
reconciliation inputs เดิมแล้ว:

- canonical rows = rebuilt rows = 4,721
- schema และ symbol counts ตรงกัน
- canonical/rebuilt SHA-256 ตรงกันที่ `39375fc4d6c0115f1068f16608cc7afdd01271cf4128a46d1f57b4262531192c`
- task-team load smoke test, secret scan, input/output checksum และ config capture ผ่าน
- reproduction instructions และ changelog ถูกสร้างใน release evidence directory

Artifact อยู่ใน `data/processed/releases/20260825T134500000000Z/`; สถานะยังเป็น
`PASS_WITH_WARNINGS` และ `release_approved=false`

## Phase 10 refresh monitoring baseline

Monitor run `20260825T141500000000Z` เปรียบเทียบ Phase 3 immutable raw กับ Yahoo snapshot
ก่อนหน้าโดยไม่ fetch หรือแก้ raw/release เดิม:

- overlap 4,870 rows; duplicate, revised, backfilled และ missing rows = 0
- raw SHA-256 ของ KBANK และ ADVANC ตรง Phase 3 manifest
- schema/metadata ไม่ drift และ freshness ถึง `2026-08-25` ผ่าน SLA
- Phase 4 validation, Phase 6 reconciliation และ Phase 9 reproducibility evidence ยัง non-blocking
- `new_dataset_version_required=false` และ contract-change approval เป็น `NOT_REQUIRED`

Evidence อยู่ใน `data/processed/monitoring/20260825T141500000000Z/` แบบ private ignored
artifact รายละเอียดการรันและ change-control policy อยู่ใน `data/MONITORING.md`

## Final Master Dataset V1

Final version `master-prices-v1` ได้รับอนุมัติเมื่อ `2026-08-25` และถูกสร้างจาก Phase 7 draft
ที่ผ่าน Phase 8 leakage acceptance และ Phase 9 deterministic rebuild โดย final schema ใช้ raw
unadjusted OHLCV และตัด `adjusted_close` ออก จำนวนคงเหลือ 4,721 แถวหลัง exclusion ที่บันทึกไว้
ครบ โฟลเดอร์ส่งมอบแบบ clean อยู่ที่ `data/final_data/master-prices-v1/`; raw, processed draft
และ evidence เดิมไม่ถูกลบหรือเขียนทับ
