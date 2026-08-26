# Phase Log — Task 3

บันทึกผลของแต่ละ Phase ตาม [`MODEL_DEVELOPMENT_GUIDE.md`](MODEL_DEVELOPMENT_GUIDE.md)
ไฟล์นี้ commit เพื่อให้ตรวจย้อนได้โดยไม่ต้องมี `data/processed/` ซึ่งถูก `.gitignore`

**วิธีอ่าน:** ทุกตัวเลขในไฟล์นี้คัดมาจาก `run_manifest.json` ของ run จริง ไม่ใช่ค่าที่พิมพ์เอง
`code_version` ที่ลงท้ายด้วย `+uncommitted` แปลว่า run นั้นเกิดบน working tree ที่ยังไม่ commit
คือ tree ที่ถูก commit พร้อมกับ entry นี้ การรันซ้ำจะได้ `run_id` ใหม่เสมอ และไฟล์ผลลัพธ์
จะเหมือนเดิมทุก byte ยกเว้นฟิลด์ `run_id` กับ `created_at`

---

## Phase 0 — Project Scaffolding

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T114425047167Z` |
| Phase slug | `phase-0-scaffold` |
| code_version | `c7ac7085fde6a1515efa1e0cbe46a36c7d31d27e+uncommitted` |
| Python | 3.11.15 |
| Seed | 42 (จาก `TASK3_SEED` — ไม่มี hard-code ในโค้ด) |
| Warnings | ไม่มี |
| Artifact | `data/processed/task3/scaffold/<RUN_ID>/run_manifest.json` |

**Input checksums**

```text
configs/default.yaml                  3572f6d43fb10716e9d7ead88069919f6a41a9d0241552c358019d92b40cbadf
configs/symbols.yaml                  df6cf6ca6da19a84f415df40ba2a493dd6ef7f8e40323432d5513b8a7e46b026
src/task3/requirements_task3.txt      eeb4f2b432bad9c0c9d9dc9b08aab0b06048cdeac3f15b9760ec3192319b6e48
```

`outputs` ว่างโดยตั้งใจ เพราะ run นี้ผลิตแค่ manifest ตัวเอง ซึ่ง self-hash ไม่ได้

**Checks ที่ผ่าน 6/6**

`python_3_11` · `shared_requirements_included` · `no_task3_only_dependency` ·
`config_readable` · `split_dir_present` · `split_files_present`

**สิ่งที่ Phase นี้วางไว้**

- `config.py` เป็นที่เดียวที่อ่าน config และ `.env` — module อื่นรับค่าผ่าน `Task3Config`
- `utils.py` เป็น dependency leaf ไม่ import `config.py` เพื่อกัน circular import
- `write_new` ใช้โหมด `x` ทุกจุด การเขียนทับ artifact เดิมจึง fail ทันที
- `build_run_manifest` ปฏิเสธ manifest ที่ status เป็น `PASS` ทั้งที่มี warning
- argparse ที่ใช้ร่วมกันพร้อมสำหรับทุก module ของ Phase ถัดไป

**Exit checklist:** ครบทุกข้อ รวม cross-cutting gate C1–C4 (ไม่มี dependency ใหม่
ไม่แตะ `requirements.txt` ไม่สร้าง venv ใน `src/task3/` ไม่แตะ `.env.example` ที่ root)

---

## Phase 1 — Design และ Problem Framing

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T114425178485Z` |
| Phase slug | `phase-1-design` |
| code_version | `c7ac7085fde6a1515efa1e0cbe46a36c7d31d27e+uncommitted` |
| Python | 3.11.15 |
| Warnings | ไม่มี |
| Artifact | `data/processed/task3/design/<RUN_ID>/contract_confirmation.json` + `run_manifest.json` |

**Input checksums**

```text
configs/default.yaml
  3572f6d43fb10716e9d7ead88069919f6a41a9d0241552c358019d92b40cbadf
configs/symbols.yaml
  df6cf6ca6da19a84f415df40ba2a493dd6ef7f8e40323432d5513b8a7e46b026
data/processed/acceptance/20260825T133000000000Z/fields_at_cutoff_matrix.json
  bbeeddfddc1feff61de1f2ac677daa1c1a8b25eeb033ab53372e975007539096
data/final_data/master-prices-v1-splits/train.parquet
  39b4f02fef25ef642dd3f282a0180881421fe336639ed3018cae27630d3d4620
```

`contract_confirmation.json` มี `run_id` อยู่ข้างใน checksum ของ output จึงต่างกันทุก run
ค่าที่ต้องตรงกันคือ checksum ของ **input** ด้านบน

**Contract ที่ยืนยันแล้ว — checks ผ่าน 12/12**

| เรื่อง | ค่าที่ยืนยัน |
|---|---|
| Target | `same_day_raw_close`, regression, หน่วย THB, price basis `raw` |
| Cutoff | `15:45:00` deadline exclusive `16:00:00`, `target_trade_date: same_day` |
| Complete bars | `require_complete_bars: true` |
| Splits | train `2016-08-25`→`2023-08-26` · valid →`2025-02-26` · test →`2026-09-26` ต่อกันไม่มีช่องว่าง |
| Blind test | เริ่ม `2026-09-26` ตรงกับวันสิ้นสุดของ test พอดี |
| Timezone | `Asia/Bangkok` |

**ฟิลด์ ณ cutoff `15:45` (จาก fields-at-cutoff matrix ที่ Phase 8 ของ data pipeline อนุมัติ)**

| กลุ่ม | ฟิลด์ | ใช้อย่างไร |
|---|---|---|
| ใช้ได้จาก bar วันก่อนหน้า | `open`, `high`, `low`, `close`, `volume` | เป็น feature ได้ ต้อง lag เท่านั้น |
| Join key | `trade_date` | ใช้ต่อแถว ต้องอยู่ก่อนวันที่ทำนาย |
| Gate | `is_complete` | ต้องเป็น true ก่อนแถวเข้าระบบ |
| Identifier | `timestamp` | ตัวระบุ ไม่ใช่เวลาที่ราคาปิดเป็นที่รู้ |
| Audit เท่านั้น | `retrieved_at`, `raw_record_id` | lineage ห้ามเป็น feature |
| ห้ามใช้ | `adjusted_close` | `NOT_APPROVED` และไม่มีใน schema ของ V1 (ตรวจจาก `train.parquet` จริง) |
| ไม่มีในชุดข้อมูล | `fundamental_fields` | ถ้าเพิ่มในอนาคตต้อง join ด้วย publication time ไม่ใช่ period end |

**ข้อค้นพบเพิ่มเติมของ run นี้**

schema จริงของ V1 มี 8 คอลัมน์ที่ matrix ไม่ได้จัดประเภทไว้ —
`symbol`, `interval`, `source`, `source_symbol`, `market`, `currency`, `raw_file`, `raw_sha256`
บันทึกไว้ในฟิลด์ `schema_fields_not_in_matrix` และถือเป็น metadata/lineage
**ไม่ใช่ feature** จนกว่าทีมจะจัดประเภทอย่างชัดเจน มีผลกับ Phase 5

**ข้อสรุปที่ตอกหมุดสำหรับ Phase ถัดไป**

1. ณ `15:45` ไม่มี bar ของวันที่กำลังทำนายเลยแม้แต่ราคาเปิด → **feature ทุกตัวเป็น lagged 100%**
2. แถวการซื้อขายไม่ได้ห่างเท่ากันทุกวัน lag จึงนับเป็น "แถวก่อนหน้า" ไม่ใช่ "วันปฏิทินก่อนหน้า"
3. `adjusted_close` เป็นทั้ง feature และ target ไม่ได้
4. หากใครแก้ `configs/default.yaml` Phase 1 จะ `FAIL` ทันที เพราะ `CONTRACT_EXPECTATIONS`
   ใน `config.py` เก็บค่าที่ทีมอนุมัติไว้ซ้ำโดยตั้งใจ ต้องอัปเดตพร้อมกันและแจ้งทีม

**Exit checklist:** ครบทุกข้อ — References ในคู่มือครอบคลุม baseline, metric และ leakage
อยู่แล้วตั้งแต่ commit `6759687` จึงไม่ได้แก้เพิ่ม

---

## Phase 2 ขึ้นไป

ยังไม่เริ่ม ดูขอบเขตแต่ละ Phase ใน [`MODEL_DEVELOPMENT_GUIDE.md`](MODEL_DEVELOPMENT_GUIDE.md)
