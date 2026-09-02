# Pipeline Governance

package นี้สร้างหลักฐาน lineage ของแต่ละ run ส่วน ledger ที่ commit อยู่ใน
[`../../records/`](../../records/) และยังไม่มี writer ใน package นี้จนกว่าจะถึง M7

## ไฟล์ปัจจุบัน

| ไฟล์ | สถานะ | หน้าที่ |
|---|---|---|
| `manifest.py` | ใช้งานได้ | hash source code, สร้างและ validate `run_manifest.json` |
| `__init__.py` | ใช้งานได้ | export module `manifest` |
| `ledger.py` | ยังไม่มี | วางแผนสำหรับ append-only validation ledger ใน M7 |

## Manifest flow

```text
stage starts
  +-- utc_now() บันทึก started_at
  +-- code_files()/code_sha256() hash Python source
  +-- stage ทำงานและรวบรวม artifact hash
  +-- build_manifest()
        +-- run/config/parent identity
        +-- input + registry + code + environment hashes
        +-- cutoff/access mode
        +-- resolved parameters, seed, fold และ fit state
        +-- artifact hashes
  +-- validate_manifest()
  +-- io.writers.write_json()
```

manifest ของ `audit` ต้องมี `parent_run_id`; manifest ของ `build` ไม่มี parent ทุก manifest
ต้องบอกอย่างชัดเจนว่าส่วน model/fold ที่ยังไม่ applicable อยู่ในสถานะใด

`run_manifest.json` เป็น artifact ภายใน gitignored run directory ไม่ใช่สิ่งเดียวกับ ledger ใน
`records/` แต่ record ในอนาคตต้องอ้างถึง `RUN_ID` และ artifact hash จาก manifest นี้
