# Task 3 v4 — M1 implementation plan

สถานะ: **DRAFT — สำหรับ review ก่อนอนุมัติเขียนโค้ด/รัน audit**
วันที่: 2026-09-06 · อ้างอิง `v4-protocol-draft-13`, S17–S20

## ขอบเขตและหลักฐานที่ตรวจแล้ว

ใช้กติกาจาก [PROTOCOL.md](PROTOCOL.md) §3 และสถานะจาก [MILESTONES.md](MILESTONES.md)
รอบแรกเป็น S1 calibration เท่านั้น; `1min` หมายถึง bar resolution และ M1 หมายถึง milestone
งานนี้เตรียมเอกสารและ metadata inventory ไม่ใช่ผล Q02–Q09 หรือสิทธิ์อ่านแถวราคา

[Input manifest draft](registries/audit_s1_input_manifest.draft.json) ระบุ paths/checksums/schema
ของ intraday สี่หุ้น, Gold master และ Silver raw JSON สองหุ้น รวมเจ็ด input entries
ตรวจด้วย Python 3.11.15 และ PyArrow ที่มีอยู่แล้ว โดยอ่านเฉพาะ Parquet footer/schema,
selected lineage fields และ hash ไบต์แบบไม่ decode payload; ไม่อ่าน statistics ของราคา

- Parquet ทั้งห้าไฟล์มีหนึ่ง row group ต่อไฟล์ ยังพิสูจน์ bounded decode ไม่ได้: `Q01_BLOCKED`
- Silver JSON ยังไม่ parse payload/schema จึงไม่พร้อมอ่าน; checksum ของแต่ละไฟล์พบใน
  lineage ของหุ้นนั้น แต่รายการ paths และ hashes ไม่ใช่หลักฐานว่า index ตรงกัน
  ต้องยืนยัน path-to-hash binding จาก provenance เพิ่มเติมก่อนรับรอง Q02
- ชนิด timestamp ที่มี timezone ใน schema ไม่ใช่หลักฐานว่า timezone ของ raw source ถูกต้อง
- Manifest ยัง `DRAFT_NOT_EXECUTABLE`; source identifier ของ intraday, calendar/session evidence,
  Silver schema และ bounded input preparation ยัง pending

ทางแก้ Q01 ใช้ bounded S1 snapshot ตาม S20 และข้อกำหนดด้านล่าง การอนุมัติ specification
ไม่อนุญาตให้ agent decode ต้นฉบับเต็มเพื่อแบ่งไฟล์หรือให้ agent อื่นอ่านแทน

## Bounded S1 snapshot preparation specification

ผู้ดูแลข้อมูลเป็นผู้รันสคริปต์ที่ผ่าน review และรับรอง checklist ด้วยตนเอง สคริปต์ต้องรับ
`--input-manifest`, `--snapshot-config` และ `--output-root` แบบ explicit; ห้ามค้นหาไฟล์,
เลือก revision ล่าสุด, ดาวน์โหลด source หรือใช้ default date/symbol

ไฟล์ที่เสนอในรอบ implementation ถัดไป แต่ยังไม่สร้าง:

| Path ใต้ `src/task3/versions4/` | หน้าที่ |
|---|---|
| `pipeline/snapshot/__init__.py` | Snapshot package |
| `pipeline/snapshot/__main__.py` | CLI `validate`, `build`, `verify` สำหรับผู้ดูแลข้อมูล |
| `pipeline/snapshot/spec.py` | Validate exact manifest/config, S1 bounds, checksums และ Silver path/hash binding |
| `pipeline/snapshot/build.py` | สร้าง read units ใหม่โดยไม่เปลี่ยนค่า source fields |
| `pipeline/snapshot/verify.py` | ตรวจ bounds/schema/field equality/checksums และประกาศสถานะ |
| `configs/snapshot_s1.yaml` | S1 bounds, symbols, cutoff partitions, expected inputs และ output root |
| `registries/snapshot_s1_spec.json` | Small registry ของ schema, partitions และ required evidence โดยไม่มีราคา |

Output root คือ `data/processed/task3_v4/s1_audit_snapshot/<snapshot_id>/` โดย `snapshot_id`
ต้องไม่ซ้ำและ directory ต้องยังไม่มีอยู่ เริ่มด้วย marker `WRITING`; สำเร็จครบทุก gate จึงสร้าง
`READY.json` เป็นไฟล์สุดท้าย Failure สร้าง `FAILED.json` พร้อม stage/reason และห้าม resume หรือ
เปลี่ยนเป็น READY ใน directory เดิม Audit reader ต้องปฏิเสธ directory ที่ไม่มี READY หรือมี FAILED

Intraday output แยกตาม `source/symbol/trade_date/cutoff_partition` โดย partition ใช้ค่า
`AT_OR_BEFORE_15_59` กับ `AFTER_15_59` จาก timestamp/bar-end fields ที่ pin ใน config
ทั้งสอง partition ใช้ตรวจโครงสร้างของวันได้ แต่ origin reader มีสิทธิ์เปิดเฉพาะ partition แรก
การแบ่งนี้ไม่รับรอง timezone/bar-end semantics ซึ่งยังเป็น Q03 gate

Gold/Silver labels แยกตาม source/symbol/trade_date ไม่มีการ substitute source
Silver build ต้องหยุดก่อน decode หาก exact path-to-sha256 evidence ยังไม่ผ่าน สคริปต์เก็บทุก field
ที่จำเป็นต่อ Q02/Q05/Q08/Q09 และ lineage; ห้ามใช้ adjusted close, normalize, impute หรือ deduplicate

Verification ต้องสร้างเฉพาะ metadata/evidence ต่อไปนี้ โดยไม่เผยราคาและไม่คำนวณสถิติของแถว
นอก S1:

- snapshot ID/status, protocol/script/config/input hashes และ runtime versions
- source/symbol/date/partition bounds, row counts ของ output ที่อนุญาต และ schema fingerprints
- output-file hashes และ source-to-output lineage
- field-equality verdict สำหรับ selected rows พร้อม checked count; failure ใช้ opaque record key/reason
- zero out-of-bounds verdict และ metadata proof ว่า audit reader prune read units ก่อน decode ได้

ผู้ดูแลข้อมูลต้องยืนยัน checklist: exact inputs/checksums, S1 inclusive bounds,
แปด symbol-source streams (intraday สี่ symbols และ Gold/Silver อย่างละสอง target symbols), field preservation,
no out-of-bounds rows, READY marker และ verification PASS ทุกข้อ หาก source ใดล้มเหลว ให้ส่ง
FAILED report กลับมาโดยไม่แทน source หรือผ่อน bounds

ตัวอย่าง interface ซึ่งยังห้ามรันจนสคริปต์/config ได้รับอนุมัติ:

```bash
python3.11 -m src.task3.versions4.pipeline.snapshot validate \
  --input-manifest src/task3/versions4/registries/audit_s1_input_manifest.approved.json \
  --snapshot-config src/task3/versions4/configs/snapshot_s1.yaml
python3.11 -m src.task3.versions4.pipeline.snapshot build \
  --input-manifest src/task3/versions4/registries/audit_s1_input_manifest.approved.json \
  --snapshot-config src/task3/versions4/configs/snapshot_s1.yaml \
  --output-root data/processed/task3_v4/s1_audit_snapshot
python3.11 -m src.task3.versions4.pipeline.snapshot verify \
  --snapshot data/processed/task3_v4/s1_audit_snapshot/<snapshot_id>
```

ก่อนเขียนสคริปต์ ให้เพิ่ม synthetic tests สำหรับ checksum mismatch, ambiguous Silver mapping,
dates ก่อน/หลัง S1, unauthorized symbol/source, cutoff boundary, field mutation, duplicate snapshot ID,
FAILED/READY transitions และ audit-reader rejection ของ incomplete snapshot

## โครงไฟล์ที่เสนอสำหรับรอบ implementation

ไฟล์ด้านล่างยังไม่สร้าง ยกเว้น manifest draft ที่ลิงก์ไว้ข้างต้น:

| Path ใต้ `src/task3/versions4/` | หน้าที่ |
|---|---|
| `pipeline/__init__.py`, `pipeline/audit/__init__.py` | Package entry points |
| `pipeline/audit/__main__.py` | CLI subcommands `preflight` และ `run` |
| `pipeline/audit/manifest.py` | Validate config/manifest, hashes, approval revision และ scope |
| `pipeline/audit/reader.py` | Q01: ตรวจ metadata และอนุญาต decode เฉพาะ read units ที่พิสูจน์ bounds ได้ |
| `pipeline/audit/checks.py` | Q02–Q09 คืน structured results; ไม่แก้ source |
| `pipeline/audit/report.py` | เขียน JSON/Parquet/Markdown ใน run directory ใหม่ |
| `configs/audit_s1.yaml` | Bounds, symbols, source refs, cutoff, checks และ output root |

Tests ที่เสนอ: `tests/test_task3_v4_audit_boundary.py` และ `tests/test_task3_v4_audit_checks.py`
ใช้ fixtures สังเคราะห์เท่านั้น ตรวจ helper ที่ใช้ร่วมได้ก่อน implement โดยไม่คัดลอกโค้ด v3 อัตโนมัติ
ไม่เปลี่ยน shared dependencies หรือเพิ่ม dependency ในรอบนี้

## Interface และลำดับทำงาน

1. `validate_manifest(config, manifest)` ตรวจ required fields, pinned revisions, allowed scope,
   unresolved fields และ hash mismatch; ไม่ยอมรับ default date/source หรือร่างที่ยัง pending
2. `plan_read(input_spec, bounds)` อ่าน metadata เพื่อคืน explicit permitted read units หรือ blocker
   ห้าม `read_table`/`to_pandas` ก่อนผ่าน gate; overlapping/unknown bounds ต้อง fail closed
   Date pruning อย่างเดียวไม่แทน symbol/source allowlist หรือ point-in-time cutoff
3. `preflight` ตรวจ Q01 และ manifest เท่านั้น ไม่อ่านแถวจริง ไม่รายงาน PASS ของ Q02–Q09
4. `run` ต้องใช้ approved manifest/config พร้อม explicit run authorization แล้วตรวจ preflight ซ้ำ
   Q01 fail ให้หยุดทั้ง audit; hash/metadata เปลี่ยนต้อง invalidate แผนก่อนอ่าน
5. Reader ส่งข้อมูลตาม purpose: origin check เห็นเฉพาะ information set ก่อน cutoff;
   daily labels แยกจาก intraday ไม่ join เข้าฟีเจอร์ ไม่มี target/residual construction ใน audit
   Checks โครงสร้างรายวันอาจตรวจแท่งทั้งวันภายใน training date scope ที่อนุมัติ แต่ผลหลัง cutoff
   ห้ามเปลี่ยน origin หรืออนุมาน session; ขอบเขตแต่ละ check ต้องระบุใน read plan ก่อนรัน
6. Q02–Q09 ใช้ rule registry ใน protocol §3.5; unresolved timezone/session block เฉพาะ checks
   ที่พึ่งเวลา โครงสร้าง/invariants ทำต่อได้เมื่อ Q01 ผ่าน ระบุ dependency ที่ขาดทุกครั้ง
7. เขียน ledgers/report เท่านั้น ไม่สร้าง cleaned dataset; สรุป threshold/disposition เป็นข้อเสนอ
   จบตาม S18 ก่อน validation/M2 และไม่เลื่อน S0 เข้ามาอัตโนมัติ

## Config และ output contracts

Config ต้องมี `protocol_revision`, `manifest_path`, `scope`, inclusive start/end,
`intraday_symbols`, `label_symbols`, `cutoff`, `timezone`, `check_ids`, `output_root`
ค่ากติกาอ้าง S17–S18; ไม่เติม staleness threshold หรือ label lag ที่ยัง UNKNOWN
ก่อนสร้าง YAML จริงตรวจ consistency กับ manifest และ protocol ไม่เปลี่ยน root configs

ทุก run ใช้ ID ใหม่ เช่น UTC timestamp + random suffix และสร้าง directory แบบ exclusive;
ถ้ามีอยู่แล้วให้ error ไม่ overwrite/resume โดยปริยาย

| Output ใต้ `artifacts/task3/v4/m1/<run_id>/` | Schema ขั้นต้น |
|---|---|
| `manifest.json` | protocol revision, config/input hashes, source revision, bounds, run ID, code commit, dirty flag, hashes ของ source files ที่ใช้จริง และ runtime/package versions |
| `check_results.json` | check ID, scope, status (`PASS/FAIL/BLOCKED/NOT_RUN`), severity, checked/affected counts (null เมื่อไม่ได้ตรวจ), reason, evidence refs |
| `issues.parquet` | check ID, source ref, symbol, trade_date, raw record key, reason, proposed disposition |
| `coverage.parquet` | scope, symbol, trade_date, observed/expected counts (expected null หาก schedule ยังไม่ยืนยัน), gap reason |
| `origins.parquet` | symbol, trade_date, origin_bar_end, origin_age, available, reason/flags |
| `label_availability.parquet` | source ref, symbol, trade_date, available, availability_evidence, lag status |
| `common_dates.parquet` | symbol, trade_date, A1/A3 eligibility, common-date flag, exclusion reason, peer coverage status |
| `report.md` | Scope, Q01–Q09 status, blockers, coverage, threshold/disposition proposals และข้อจำกัด |

ใช้ JSON สำหรับ structured summaries, Parquet สำหรับ ledgers และ Markdown สำหรับคนอ่าน
Schema ที่ใช้จริงต้องระบุ types/nullability ก่อน implementation; ห้ามใส่แถวนอก scope ใน output/error
เก็บ revision ของโค้ดที่ dirty ด้วย hashes ไม่เปิด git diff/history ที่อาจแตะ embargo
ตรวจ `.gitignore`: output root อยู่ใต้ `artifacts/` ที่ถูก ignore แล้ว ไม่ใช้ `git add -f`

## Verification ที่ต้องผ่านก่อนอ่านข้อมูลจริง

- Read spy ยืนยันไม่มี data-read API ก่อน Q01 ผ่าน รวม null/missing scope และ hash mismatch
- Fixtures มีวันก่อน start, start, end, หลัง end และ symbol/source ที่ไม่ได้อนุญาต:
  อ่านได้เฉพาะ units ที่พิสูจน์ว่าอยู่ใน scope; mixed/unknown units ต้อง block ก่อน decode
- Perturb ข้อมูลนอก scope แล้วผลบน scope เดิมไม่เปลี่ยน; forbidden units ไม่ถูกอ่าน
- Cutoff ที่เท่ากับ 15:59 ใช้พิจารณาได้; หลัง cutoff ใช้เป็น origin ไม่ได้; ไม่มี safe origin ให้ unavailable
- Missing/timezone/session uncertainty ไม่ทำให้เกิด fabricated bars หรือ inferred session
- Duplicate ตรงกัน/ขัดกัน, nonfinite/nonpositive prices, OHLC invariant และ volume ติดลบ
- Missing labels และ source mismatch ไม่เกิด auto-substitution; A1/A3 common dates พร้อมเหตุผล
- Partial failure ระบุ NOT_RUN/BLOCKED ไม่ใช่ PASS; run ID ซ้ำไม่ overwrite output

คำสั่งต่อไปนี้เป็น **interface ที่เสนอ ยังรันไม่ได้จนสร้างและอนุมัติโค้ด/config**:

```bash
python3.11 -m pytest tests/test_task3_v4_audit_boundary.py tests/test_task3_v4_audit_checks.py -q
python3.11 -m compileall -q src/task3/versions4/pipeline
python3.11 -m src.task3.versions4.pipeline.audit preflight --config src/task3/versions4/configs/audit_s1.yaml
python3.11 -m src.task3.versions4.pipeline.audit run --config src/task3/versions4/configs/audit_s1.yaml
```

ก่อนจบ implementation ให้รัน import/syntax/tests ที่ CI กำหนดตาม CONTRIBUTING และตรวจว่า
ชุด tests ที่เลือกไม่เปิด embargoed artifacts; ไม่รัน real-input tests โดยอนุมานสิทธิ์จากชื่อ test
รอบเอกสารนี้ตรวจ JSON, ลิงก์, decisions, git diff/status เท่านั้น ไม่ต้องติดตั้ง dependency หรือรัน ML tests

## จุดตัดสินใจถัดไป

review ขอบเขตไฟล์/config/tests ของ snapshot implementation ก่อนอนุมัติเขียนสคริปต์
จากนั้นผู้ดูแลข้อมูลรันและส่ง READY/FAILED evidence กลับมาเพื่อปิด Q01 ก่อน real-data audit
สามารถอนุมัติ implementation ด้วย synthetic fixtures แยกจากการรัน snapshot จริงได้
แผนนี้ไม่อ้างว่าผ่าน M0/M1 และไม่ถือเป็นการอนุมัติคำสั่งรันจริง
