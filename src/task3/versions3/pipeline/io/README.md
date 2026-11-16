# Pipeline I/O

package `io` เป็นขอบเขตระหว่างไฟล์บน disk กับ pure logic ใน `build/` ทุก reader ตรวจ pin หรือ
รับ object จาก config ที่ผ่านการตรวจแล้ว และทุก writer ป้องกันการ overwrite

## หน้าที่ของไฟล์

| ไฟล์ | หน้าที่ | Output หลัก |
|---|---|---|
| `loaders.py` | resolve I1-I5, verify pin, อ่าน bars/labels/holiday/CA ledger และบังคับ date bound | bounded DataFrame หรือ ledger dict |
| `calendar.py` | trading-day authority, session regime, scheduled close, cutoff และ early-close detection | `SessionSchedule`, `TradingCalendar`, `c_t` |
| `registries.py` | โหลด/validate split, feature, session schedule และ completeness registries รวมทั้ง logic ของ one-shot builder | immutable registry object |
| `snapshot.py` | สร้างและตรวจ point-in-time snapshot ของ I1-I3 โดยไม่ให้ row group คร่อม seal boundary | zoned Parquet files และ snapshot manifest |
| `writers.py` | atomic JSON/text/Parquet write, deterministic schema และ SHA-256 sidecar | `WriteResult(path, sha256)` |
| `__init__.py` | ประกาศ public submodules | package exports |

## Read flow

```text
frozen_task3_v3.yaml
  |
  +-- config.load_frozen_config()
  +-- FrozenConfig.verify_pins()
  |
  +-- loaders.resolve_input()/verified_path()
  |     +-- resolve path จาก repo root
  |     +-- verify SHA-256
  |
  +-- load_bars()/load_labels()/load_ca_ledger()
        +-- resolve_bound(max_trade_date, sealed_access)
        +-- push date filter เข้า source scan
        +-- normalize dtype/schema
```

reader ที่แตะ row-level data ต้องได้รับขอบเขตวันชัดเจน ค่าเกิน `SEAL_BOUNDARY` ต้องใช้
`SealedAccess` ที่ stage ซึ่งได้รับอนุญาตสร้างขึ้น การมี `trade_date` filter หลังอ่านทั้งไฟล์ไม่ถือว่า
เพียงพอ เพราะ sealed row อาจถูก decode ไปแล้ว

## Registry flow

```text
config registry pin
  +-- load_*_registry(path, expected_sha256)
        +-- verify digest
        +-- parse JSON/YAML
        +-- validate version/schema/count/policy
        +-- คืน typed registry object
```

`stages.build.registry_handles()` รวม registry ที่ build และ audit ต้องใช้ เพื่อให้ทั้งสอง stage
อ่าน artifact ด้วยกติกาเดียวกัน

## Write flow

```text
DataFrame/dict/text
  +-- guard_new_file()
  +-- serialize ไป temporary file ใน directory เดียวกัน
  +-- os.replace() ไป path ปลายทาง
  +-- คำนวณ SHA-256
  +-- เขียน <artifact>.sha256
```

`write_parquet()` ใช้ schema ที่ประกาศเมื่อ frame มี formal contract เช่น `SAMPLE_FRAME`
ส่วน feature audit frame ใช้ Arrow type inference เพราะมี dynamic columns ตาม feature registry

## Point-in-time snapshot

`snapshot.py` เป็น utility แยกจาก stage `build` และจะสร้าง snapshot/manifest ชุดใหม่แทนชุดเดิม
จึงต้องรันเฉพาะเมื่อได้รับอนุมัติ data change แล้ว:

```bash
python -m src.task3.versions3.pipeline.io.snapshot
```

มันอ่าน source I1-I3, sort ตาม key, แยก PRE_SEAL/SEALED และเขียน row groups ที่ไม่คร่อม
boundary จากนั้น `verify_snapshot()` ตรวจ source digest, output digest, row count, schema และ zone
ก่อน frozen config จะ pin snapshot เหล่านี้

ห้าม rebuild snapshot หรือ registry เพียงเพื่อให้ hash ตรงกับ config หากไม่มีการอนุมัติการเปลี่ยน
data/split protocol
