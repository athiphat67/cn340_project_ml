# Task 3 v3 Registries

โฟลเดอร์นี้เก็บ machine-readable policy/population artifacts ที่ pipeline pin ด้วย SHA-256 และ
one-shot builder ของ registry เหล่านั้น Registry เป็น input ของ pipeline ไม่ใช่ run artifact

## ไฟล์และสถานะ

| Artifact | Builder/ต้นทาง | หน้าที่ |
|---|---|---|
| `split_registry.json` + `.sha256` | `build_split_registry.py` | split population, fold/fit-block schedule, eligible/excluded dates, counts และ input lineage |
| `session_schedule_registry.json` + `.sha256` | `build_session_schedule.py` | scheduled close regime และ special session ซึ่งเป็นแหล่งเดียวของ `c_t` |
| `completeness_policy.json` + `.sha256` | `build_completeness_policy.py` | expected bar grid, completeness ratio และ lag cap |
| `pit_snapshot_manifest.json` + `.sha256` | `pipeline/io/snapshot.py` | source/output lineage และ zone ของ point-in-time snapshot I1-I3 |

feature registry ไม่อยู่ที่นี่ แต่อยู่ที่ [`../docs/feature_registry.yaml`](../docs/feature_registry.yaml)
เพราะสร้างคู่กับเอกสาร feature normative

M6 สร้าง fold registry แล้วและเก็บเป็น `policy`, `folds`, `fit_blocks`, `confirmation` และ
`deployment` ภายใน `split_registry.json` ตามข้อ 6.12; frozen config จึง pin `split` และ `fold`
ไปยังไฟล์และ SHA-256 เดียวกัน

## Runtime flow

```text
configs/frozen_task3_v3.yaml
  +-- registry path + expected SHA-256
        |
        +-- pipeline.io.registries.load_*()
              +-- verify file hash
              +-- validate schema/version/policy
              +-- คืน typed registry object
                    |
                    +-- stages/build.py
                    +-- stages/audit.py
```

## One-shot builders

รันจาก repository root เฉพาะเมื่อได้รับอนุมัติให้สร้าง registry ใหม่:

```bash
python -m src.task3.versions3.registries.build_split_registry
python -m src.task3.versions3.registries.build_session_schedule
python -m src.task3.versions3.registries.build_completeness_policy
```

- `build_split_registry.py` โหลด frozen inputs, reconcile counts กับ protocol แล้ว derive M6 fold
  จาก date-only eligible population และ target-derived lookback ใน feature registry
- `build_session_schedule.py` เขียน document ที่ review แล้ว; แก้เมื่อมี point-in-time schedule source ใหม่
- `build_completeness_policy.py` วัด modal bar grid จากข้อมูลที่ pin แล้ว
- builder เหล่านี้เป็น one-shot maintenance command ที่ลบ artifact/sidecar ปัจจุบันก่อนเขียนชุดใหม่
  จึงต้องตรวจ target และได้รับอนุมัติการเปลี่ยน registry ก่อนรัน

## กติกาการเปลี่ยน

- ห้ามแก้ JSON หรือ `.sha256` sidecar ด้วยมือ
- ห้าม rerun builder เพื่อทำให้ config ผ่านเฉย ๆ
- split, schedule/cutoff และ completeness policy เป็น ML correctness boundary การเปลี่ยนต้องได้รับ
  การอนุมัติและอัปเดตเอกสารที่เกี่ยวข้อง
- หลังสร้าง artifact ใหม่ ต้อง review content, lineage และ diff ก่อนอัปเดต pin ใน frozen config
