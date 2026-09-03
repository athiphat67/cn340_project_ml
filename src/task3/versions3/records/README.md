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

ปัจจุบัน validation ledger มี **78 records: 39 ACCESS + 39 OUTCOME** ครอบคลุม registry ที่
applicable ครบทั้งหมด — KBANK `C00–C19` (20 configs) และ ADVANC `C00–C08` + `C11–C19`
(18 configs; `C09–C10` เป็น `NOT_APPLICABLE`) · baseline OOF มี `PASS` 10 runs และ `INVALID`
1 infrastructure attempt ที่เก็บไว้ตาม append-only rule · candidate 28 outcomes แบ่งเป็น
`DEV_ELIGIBLE` 14, `INCONCLUSIVE` 11 และ `NOT_SUPPORTED` 3 · ทุก run ที่ไม่ใช่ `INVALID`
มี 510 OOF rows และ G3/G4/G5 `PASS` · incident ledger มี 9 records: incident เดิม 1,
incident cadence 7 และ **final disposition 1 record** ที่ปิด `GOV-11.3_LEDGER_COMMIT_CADENCE`
เป็น procedural deviation และคืนสิทธิ์ champion selection ให้ทั้ง 7 runs โดยไม่แก้ผลเดิม ·
governed run ตั้งแต่ `C09` เป็นต้นไป commit ledger ที่ per-config boundary จริงตามข้อ 11.3 ·
`freeze_record.yaml` **ยังไม่ถูกสร้าง** เพราะยังไม่มี `DEV_CHAMPION` · ดูตารางผลเต็มที่
[`../README.md#ผล-governed-development-c00c19`](../README.md#ผล-governed-development-c00c19)
และดู contract ที่ [`../pipeline/govern/README.md`](../pipeline/govern/README.md)
