# Task 3 v3 Documentation

โฟลเดอร์นี้เก็บ source of truth ของ prediction protocol และ machine-readable feature index
เริ่มอ่านที่ [`00_INDEX.md`](00_INDEX.md) แล้วเปิดเฉพาะเอกสารที่ตอบคำถามตรงหน้า

## หน้าที่ของไฟล์

| ไฟล์ | Authority | ตอบคำถามหลัก |
|---|---|---|
| [`00_INDEX.md`](00_INDEX.md) | navigation/status | ตอนนี้อะไรตรึงแล้ว อะไรยังรอ implementation |
| [`02_prediction_spec_task3_v3.md`](02_prediction_spec_task3_v3.md) | normative | ทำนายอะไร, cutoff, target, timeline และ blind window |
| [`03_protocol_task3_v3.md`](03_protocol_task3_v3.md) | normative | กฎการทดลอง, governance, evaluation และ reproducibility |
| [`03a_feature_registry_task3_v3.md`](03a_feature_registry_task3_v3.md) | normative | สูตร feature, lookback, cap, scope และ ban list |
| [`03b_walkforward_task3_v3.md`](03b_walkforward_task3_v3.md) | normative | split, fold, purge, embargo, fit block และ as-of assertions |
| [`feature_registry.yaml`](feature_registry.yaml) | machine-readable index | mapping feature id/family/cap ที่ pipeline validate |
| [`04_eda_audit_plan_task3_v3.md`](04_eda_audit_plan_task3_v3.md) | audit plan | EDA checks และ evidence ที่ต้องผลิต |
| [`core_structure.md`](core_structure.md) | implementation design | package layout, module boundary, stage และ artifact path |

งานวิจัยประกอบถูกแยกไปที่ [`../research/`](../research/) เพราะใช้สนับสนุนเหตุผล แต่ไม่ใช่
normative protocol

## Authority order

```text
prediction/protocol/feature/walk-forward documents
                       |
                       +--> scientific rules
                               |
feature_registry.yaml ---------+--> pipeline validation
core_structure.md ----------------> implementation layout
README files ---------------------> navigation และคำอธิบาย flow
```

ถ้า implementation หรือ YAML ขัดกับ normative document ให้หยุดงานส่วนนั้นและแก้ความไม่ตรงกัน
อย่างเปิดเผย ห้ามเปลี่ยน protocol ตามโค้ดแบบเงียบ ๆ

## Writing rule

ห้ามใช้อักขระ Unicode `U+00A7` ใน `versions3` ให้ใช้ `หัวข้อ` หรือ `Section` แล้วตรวจด้วย

```bash
rg -n --hidden '\x{A7}' src/task3/versions3
```
