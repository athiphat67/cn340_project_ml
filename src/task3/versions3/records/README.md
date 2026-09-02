# Governance Records

โฟลเดอร์นี้เก็บ governance records ขนาดเล็กที่ commit เข้า Git ต่างจาก run artifacts ใน
`artifacts/task3/v3/<RUN_ID>/` ซึ่งถูก `.gitignore`

record ที่ขาด required field หรืออ้าง artifact hash ที่หาไม่พบถือเป็น `INVALID` ห้ามสร้างข้อมูล
ย้อนหลังเพื่อเติมช่องว่างภายหลัง

## หน้าที่ของไฟล์

| ไฟล์ | ผู้เขียน | กติกา |
|---|---|---|
| `validation_ledger.jsonl` | M7 `govern/ledger.py`, หนึ่งบรรทัดต่อ config ก่อนอ่าน metric | append only; ห้ามแก้หรือลบบรรทัดเดิม |
| `incident_ledger.jsonl` | stage หรือ investigation ที่พบ gate/boundary failure | append only; เก็บ gate id, RUN_ID, first bad key, expected/actual, hashes, root cause และ disposition |
| `blind_prediction_ledger.jsonl` | M10 `deploy-predict`, หนึ่งบรรทัดต่อ trading day ก่อน 16:00 | append only; prediction ที่ lock แล้วห้ามแก้ |
| `freeze_record.yaml` | owner ที่ Phase 6 ไป Phase 7 | ตั้งใจยังไม่มีไฟล์จนกว่า champion จะถูก freeze; placeholder เปล่าจะทำลาย gate |

`.jsonl` ที่ว่างหมายถึง “ยังไม่มี record” และถูก commit เพื่อแยกจากกรณีไฟล์หาย

## Flow

```text
develop stage
  +-- append validation record ก่อนอ่าน metric

gate/boundary incident
  +-- append incident record พร้อม RUN_ID + artifact hash

owner freezes champion
  +-- create freeze_record.yaml
        +-- confirm-predict จึงเปิดทำงานได้

deploy-predict
  +-- lock prediction
  +-- append blind prediction record ก่อน deadline
```

ปัจจุบัน validation ledger มี 22 records: 11 ACCESS + 11 OUTCOME สำหรับ baseline OOF จริง
(`PASS` 10 runs, `INVALID` 1 infrastructure attempt ที่เก็บไว้ตาม append-only rule) และถูก commit
ก่อนเริ่ม config ถัดไปทุกครั้ง · CLI `develop` implement แล้วแต่ยังไม่ได้รัน candidate จริง จึงยังไม่มี
record `C05+` เพิ่มใน ledger ดู contract ที่
[`../pipeline/govern/README.md`](../pipeline/govern/README.md)
