# Task 3 v3 Configuration

โฟลเดอร์นี้เก็บ frozen configuration ที่ใช้เริ่ม pipeline ปัจจุบันมีไฟล์เดียวคือ
`frozen_task3_v3.yaml`

## หน้าที่ของ config

config เก็บเฉพาะ pointer และ execution policy:

- protocol version และ Python version
- path กับ SHA-256 ของ input I1-I5
- path กับ SHA-256 หรือสถานะของ registries
- runtime policy: timezone, dtype และ `n_jobs`
- base seed และรายชื่อ symbol

config ไม่ใช่ที่เก็บ split dates, fold rules, feature caps, completeness threshold, metric,
model budget หรือ hyperparameters ค่าเหล่านี้ต้องมาจาก registry artifact หรือ normative protocol

## Load flow

```text
frozen_task3_v3.yaml
  +-- pipeline.config.load_frozen_config()
        +-- ตรวจ required sections
        +-- ปฏิเสธ rule-bearing keys
        +-- validate Python/runtime/base seed
        +-- parse input และ registry pins
        +-- canonical hash
        +-- FrozenConfig immutable
              +-- verify_pins() ก่อน stage อ่านข้อมูล
```

## ใช้งาน

รันจาก repository root:

```bash
python -m src.task3.versions3.pipeline build \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml
```

## กติกาการแก้

- ห้ามเปลี่ยน hash เพื่อกลบ pin mismatch โดยไม่สืบสวนว่า input หรือ registry เปลี่ยนเพราะอะไร
- การเปลี่ยน input, target, split, cutoff, metric หรือ registry เป็น protocol/data change ที่ต้องได้รับ
  อนุมัติก่อน
- ห้ามใส่ secret หรือ credential ลง YAML
- หลัง M6 ค่า `split` และ `fold` ต้องชี้ไฟล์เดียวกันและมี SHA-256 เดียวกัน; สถานะ
  `DEFINED_NOT_BUILT` ใช้ได้เฉพาะ fixture หรือขั้น bootstrap ก่อนสร้าง registry ครั้งแรก

รายละเอียด validator อยู่ที่ [`../pipeline/config.py`](../pipeline/config.py) และภาพรวม flow อยู่ที่
[`../pipeline/README.md`](../pipeline/README.md)
