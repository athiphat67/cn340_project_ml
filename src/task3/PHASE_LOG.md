# Phase Log — Task 3

บันทึกผลของแต่ละ Phase ตาม [`MODEL_DEVELOPMENT_GUIDE.md`](MODEL_DEVELOPMENT_GUIDE.md)
ไฟล์นี้ commit เพื่อให้ตรวจย้อนได้โดยไม่ต้องมี `data/processed/` ซึ่งถูก `.gitignore`

**วิธีอ่าน:** ทุกตัวเลขในไฟล์นี้คัดมาจาก `run_manifest.json` ของ run จริง ไม่ใช่ค่าที่พิมพ์เอง
canonical run ที่ commit แล้วใช้ working tree สะอาด ส่วน local verification run ที่เกิดก่อน
commit จะระบุ `+uncommitted` ตรง ๆ การรันซ้ำจะได้ `run_id` ใหม่เสมอ และไฟล์ผลลัพธ์จะเหมือนเดิม
ทุก byte ยกเว้นฟิลด์ `run_id` กับ `created_at`

---

## Phase 0 — Project Scaffolding

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T114829729160Z` |
| Phase slug | `phase-0-scaffold` |
| code_version | `3e9b90fd64c770d8bf690e553364e52f8894be43` |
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

- `p00_config.py` เป็นที่เดียวที่อ่าน config และ `.env` — module อื่นรับค่าผ่าน `Task3Config`
- `utils.py` เป็น dependency leaf ไม่ import `p00_config.py` เพื่อกัน circular import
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
| RUN_ID | `20260826T114829864327Z` |
| Phase slug | `phase-1-design` |
| code_version | `3e9b90fd64c770d8bf690e553364e52f8894be43` |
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
   ใน `p00_config.py` เก็บค่าที่ทีมอนุมัติไว้ซ้ำโดยตั้งใจ ต้องอัปเดตพร้อมกันและแจ้งทีม

**Exit checklist:** ครบทุกข้อ — References ในคู่มือครอบคลุม baseline, metric และ leakage
อยู่แล้วตั้งแต่ commit `6759687` จึงไม่ได้แก้เพิ่ม

---

## Phase 2 — Data Readiness และ Exploration

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T120029078042Z` |
| Phase slug | `phase-2-eda` |
| code_version | `12a0ce957770b87ef7edae874df87006d04900c6` |
| Python | 3.11.15 |
| Warnings | ไม่มี |
| Module | `src/task3/p02_data.py` |
| รายงานฉบับเต็ม | [`EDA_REPORT.md`](EDA_REPORT.md) |
| Artifact | `data/processed/task3/eda/<RUN_ID>/` |

**Input checksums**

```text
configs/default.yaml
  3572f6d43fb10716e9d7ead88069919f6a41a9d0241552c358019d92b40cbadf
data/final_data/master-prices-v1-splits/train.parquet
  39b4f02fef25ef642dd3f282a0180881421fe336639ed3018cae27630d3d4620
data/final_data/master-prices-v1-splits/valid.parquet
  6ef485358ea1821314ebe48a5f439af1ef27102e380c5655e9330924f584f33d
data/final_data/master-prices-v1-splits/test.parquet
  4354f660ade6d343ca425f5a59c5bd25659965e051ed8e3333a5450fe636ccd6
data/final_data/master-prices-v1-splits/split_checksums.json
  be2c7f2d122d28e679d7ac40acfc93d7b8b37e1385f9a695548d3f18c443e466
data/final_data/master-prices-v1-splits/split_quality.json
  02745c2a68b02f6479bf66246298bfd2fcee374c6caeb4473892943c274ed60d
data/final_data/master-prices-v1/master_prices_v1.exclusions.jsonl
  9ff1f0da24706ac7a0733ea985a221dd127fcf38950cce3557dc4180eaff03c1
```

checksum ของ 3 split ที่ run นี้คำนวณได้ ตรงกับที่ประกาศไว้ใน `split_checksums.json` ทั้งสามไฟล์

**Output checksums**

```text
data_readiness.json                        937cba5c117856691e2cb5a32b1981b8825acaf01710c80e08833b5cbd9122c1
eda_train_summary.json                     1a3845ebcc9619749a4af420416a91ff4fe5058aa0bcee3f171e914e7c89fe5d
gap_distribution.json                      913bba9dc4735f34bf667cdbb1aa7afae1e9d96a00064153514f1938061943d5
plots/close_history_train.png              b1ef3e7e7983051b2a1b1caf6fb52783c5c774e0c662bf3f48fc4f8edc10da0c
plots/close_distribution_train.png         7f3cb2b94bb584723fcace6dea9b9330306c0c64267b1c27a1ab188a0a47d86d
plots/daily_return_distribution_train.png  2b362ca5a29233a94c6312f0c0baff54d349466c53285d0f6614b66c9a79c4a6
plots/gap_distribution_train.png           4c3b62c052a19b7204cd3ba61d279e2f3015719061eabf20ebded26ef350a953
plots/level_vs_delta_train.png             87eac0b762d8daa637e94a4a31131190de5fab60519f93ccb530588fa64c9531
```

ต่างจาก Phase 1 ตรงที่ output ของ Phase นี้ **ไม่มี `run_id` อยู่ข้างใน** และ figure ถูกบันทึก
โดยไม่ฝัง metadata ของเวลา checksum ด้านบนจึงเป็นค่าคงที่ที่ตรวจซ้ำได้ การรันซ้ำจะได้ไฟล์
เหมือนเดิมทุก byte ยกเว้น `run_id` กับ `created_at` ใน `run_manifest.json` — ยืนยันแล้วด้วย
การรัน 2 ครั้งแล้ว `cmp` ทุกไฟล์รวม PNG

**Checks ที่ผ่าน 28/28**

| ระดับ | จำนวน | ครอบคลุม |
|---|---:|---|
| ระดับไฟล์ (metadata) | 4 × 3 split | checksum · schema ตรงลำดับ · ไม่มีคอลัมน์ต้องห้าม · จำนวนแถวจาก footer |
| ระดับค่า | 8 × 2 split | จำนวนแถวที่โหลด · แยกตาม symbol · `interval` เป็น `1d` · `is_complete` เป็น true · ไม่มีแถวในเขต blind test · primary key ไม่ซ้ำ · ไม่มี null · มีครบสอง symbol |

ระดับค่ารันเฉพาะ `train` และ `valid` — `test` ไม่ถูกเปิดอ่าน

**test ถูกปิดผนึกในระดับโค้ด ไม่ใช่ข้อตกลง**

`load_split()` ยก `SealedSplitError` เมื่อถูกขอ `test` มีเทสต์ยืนยันว่า `SEALED_SPLITS == ("test",)`
และ `price_ranges()` ไม่เคยรายงาน split ที่ถูกปิดผนึก

```bash
grep -rn "test" src/task3/*.py | grep -i parquet
```

คืนบรรทัดเดียวคือ docstring ที่อธิบายการปิดผนึก ไม่มีบรรทัดใดอ่านค่าใน `test.parquet`

check ระดับค่าของ test ไม่ได้รันซ้ำ แต่ **รับมาจาก release** โดยอ้าง `split_quality.json`
ของ artifact เดียวกัน บันทึกไว้ที่ `data_readiness.json` → `sealed_splits.test.inherited_checks`
เมื่อ checksum ของไฟล์ตรง ก็เป็นไฟล์เดียวกับที่ผ่าน check เหล่านั้นจริง

**ข้อค้นพบที่มีผลต่อ Phase ถัดไป**

1. **ราคา ADVANC ใน valid 113 จาก 312 แถว (36.2%) สูงกว่าค่าสูงสุดที่ train เคยเห็น**
   (train max 240.00 · valid max 304.00 · อัตราส่วน 1.267) ส่วน KBANK อยู่ในช่วงของ train
   ทั้งหมด — Random Forest ที่ทำนายระดับราคาตรง ๆ มีข้อจำกัดด้าน extrapolation นี่คือเหตุผลหลัก
   ที่ Phase 3 ต้องเตรียม parameterization ทั้งสองแบบ และ Phase 4 ต้องเลือกด้วยตัวเลขจาก validation
2. `close` มี autocorrelation lag 1 ที่ 0.9978 (KBANK) และ 0.9919 (ADVANC) ส่วน `delta`
   อยู่ที่ 0.0173 และ −0.0527 — baseline "ราคาปิดเมื่อวาน" จะแข็งแรงมาก
3. `prev_gap_days` สูงสุด 6 วัน (สงกรานต์ 2022 แถวถัดไปคือ `2022-04-18`) มัธยฐาน 1 วัน
   และ 4.06% ของแถวมี gap เกิน 3 วัน — lag ทุกตัวต้องนับเป็นแถว ไม่ใช่วันปฏิทิน
4. valid มี ADVANC 312 แถว KBANK 289 แถว ต่างกัน 23 แถว กระทบกับ 25 วันที่มีข้อมูล
   symbol เดียว — reconcile กับ exclusion ledger ได้ 23 วัน อีก 2 วัน (`2023-09-12`,
   `2023-10-11`) มาจากแถว OHLC ผิดกฎ 4 แถวที่ quarantine ตั้งแต่ upstream
   ห้ามสร้าง feature ที่อ้างอิงราคาของอีก symbol ในวันเดียวกัน
5. ตัดสินแล้วว่า **สร้าง 1 โมเดลต่อ symbol รวม 2 โมเดล ไม่ pool ข้าม symbol** — ระดับราคา
   คนละช่วง (valid: KBANK 119–164 · ADVANC 195–304) และ std ของผลตอบแทนรายวันต่างกัน
   (1.90% กับ 1.27%)

**เทสต์:** `tests/test_task3_p02_data.py` 31 เทสต์ · ทั้ง repo 84 เทสต์ผ่านทั้งหมด
เทสต์ที่ต้องใช้ artifact จริงจะ skip เองเมื่อ checkout ไม่มีไฟล์ release

**Exit checklist:** ครบทุกข้อ รวม cross-cutting gate C1–C4 (ไม่มี dependency ใหม่ —
`matplotlib` อยู่ใน `requirements.txt` ที่ root อยู่แล้ว · ไม่แตะ `requirements.txt` ·
ไม่สร้าง venv ใน `src/task3/` · ไม่แตะ `.env.example` ที่ root)

### Remediation หลัง Phase 2 audit — 2026-08-26

- ตอกหมุด policy ว่า EDA เต็มรูปแบบและกราฟใช้ `train` เท่านั้น ส่วน `valid` ใช้เฉพาะ
  row count/asymmetry, min/max ของ `close` และจำนวน/สัดส่วนแถวที่อยู่นอกช่วง train
- นำ mean และ trade-date range ของ valid ออกจาก `price_ranges` และบันทึก allowlist ไว้ใน
  `data_readiness.json` → `inspection_policy.valid.allowed_diagnostics`
- `price_ranges()` ปฏิเสธ sealed split แม้ถูกส่งเข้ามาโดยตรง
- Phase 2 จอง run directory แบบ exclusive ก่อนเขียน และ PNG เขียนผ่าน `write_new()`
  การใช้ RUN_ID เดิมจึงไม่สามารถเปลี่ยนรูปหรือ artifact เดิมได้
- Verification จาก working tree: Phase 2 tests 34/34 และทั้ง repo 87/87 ผ่าน · `compileall`
  และ `git diff --check` ผ่าน · รัน Phase 2 กับ release จริงได้ `PASS` · การรัน RUN_ID เดิม
  ได้ `FileExistsError` และ SHA-256 ของ PNG ทั้ง 5 ไฟล์ไม่เปลี่ยน

canonical run และ checksum ที่บันทึกด้านบนยังเป็นหลักฐานของ code version เดิม การบันทึก
canonical run ใหม่ต้องทำหลัง remediation ถูก commit เพื่อให้ `code_version` อ้างอิงได้ตรงตัว

---

## บันทึกการเปลี่ยนชื่อ module (2026-08-26)

หลังปิด Phase 2 เปลี่ยนชื่อไฟล์ให้ขึ้นต้นด้วยหมายเลข Phase เพื่อให้ `ls src/task3/`
เรียงตามลำดับการทำงานจริง

| เดิม | ใหม่ |
|---|---|
| `src/task3/config.py` | `src/task3/p00_config.py` |
| `src/task3/data.py` | `src/task3/p02_data.py` |
| `tests/test_task3_config.py` | `tests/test_task3_p00_config.py` |
| `tests/test_task3_data.py` | `tests/test_task3_p02_data.py` |

`utils.py` ไม่เปลี่ยนเพราะเป็น cross-cutting ไม่ได้เป็นของ Phase ใด และไม่มี `p01_*.py`
เพราะ Phase 1 ใช้ `p00_config.py --phase design`

ใช้ `p` นำหน้าเพราะ **Python import ชื่อ module ที่ขึ้นต้นด้วยตัวเลขไม่ได้** —
`00_config.py` จะทำให้ `from src.task3.00_config import ...` เป็น SyntaxError

**ผลต่อ run ที่บันทึกไว้ด้านบน:** `code_version` ของ Phase 0-2 ชี้ไปยัง commit ก่อนการ
เปลี่ยนชื่อ การ checkout commit เหล่านั้นจะได้ไฟล์ชื่อเดิม ซึ่งถูกต้องแล้ว — manifest บันทึก
โค้ดที่รันจริง ไม่ใช่ชื่อไฟล์ปัจจุบัน input checksum ทุกตัวไม่เปลี่ยน เพราะเป็น checksum ของ
dataset ไม่ใช่ของโค้ด และ output checksum ก็ไม่เปลี่ยนเพราะ payload ไม่มีชื่อ module อยู่ข้างใน

ยืนยันแล้วด้วยการรัน `python -m src.task3.p02_data` หลังเปลี่ยนชื่อ แล้วเทียบ `outputs`
ใน manifest กับ run `20260826T120029078042Z` — **ตรงกันทั้ง 8 ไฟล์** การเปลี่ยนชื่อจึงไม่มีผล
ต่อพฤติกรรมของโค้ด

---

## Phase 3 — Target Definition

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T133625972073Z` |
| Phase slug | `phase-3-target-definition` |
| code_version | `7e4ee636a6762a338c2eec1fd58efb9dfa85b0b7+uncommitted` |
| Python | 3.11 |
| Warnings | ไม่มี |
| Module | `src/task3/p03_targets.py` |
| Artifact | `data/processed/task3/target/20260826T133625972073Z/` |

### Contract และวิธีสร้าง

- Reporting target ยังคงเป็น `y_t = close_t` บน raw price scale หน่วย THB ตาม config
  (`same_day_raw_close`)
- สร้าง `close_prev`, `target_level` และ `target_delta` จาก Final Master V1 ทั้งชุดก่อน
  apply chronological split boundary
- `close_prev` ใช้แถวซื้อขายก่อนหน้าใน symbol เดียวกัน ไม่ใช่การลบวันปฏิทิน
- เตรียมทั้ง level และ delta แต่ยังไม่เลือก parameterization; การเลือกทำใน Phase 4 ด้วย valid
- `target_stats.json` เปิด value statistics เฉพาะ train/valid ส่วน test บันทึกเฉพาะ row counts
  เพื่อไม่เปิดเผย test distribution ก่อน Phase 10

### Input และจำนวนแถว

Master V1 checksum ที่ตรวจตรงทั้ง manifest และ checksums release:

```text
data/final_data/master-prices-v1/master_prices_v1.parquet
f1e3f2e6d2e759ae275771bf044fc86f4d235a1b2e8e9d402288e20e3190d223
```

| Split | Source rows | Usable target rows | Dropped rows |
|---|---:|---:|---:|
| train | 3,404 | 3,402 | 2 |
| valid | 601 | 601 | 0 |
| test | 716 | 716 | 0 |
| **รวม** | **4,721** | **4,719** | **2** |

สองแถวที่ตัดคือแถวแรกของ `KBANK` และ `ADVANC` ใน Master V1 ซึ่งไม่มี previous trading
row และทั้งคู่อยู่ใน train แถวแรกของ valid และ test ยังคงมี `close_prev` จากแถวก่อนหน้า
ข้าม boundary ได้ครบ

### Validation และ artifacts

ตรวจผ่าน **9/9 checks** ได้แก่ target columns, level formula, same-symbol lag, delta formula,
การตัดเฉพาะแถวแรกของแต่ละ symbol, ตำแหน่งแถวที่ตัด, split counts, boundary carry-over และ
reconstruction โดย `reconstruction_max_abs_error = 0.0`

```text
target_spec.json  56a84ebc4984f6ee409c42ad86dbdfea46880fbc660a9104333a3c4c0ea8ef75
target_stats.json 2e3c4adaa6cc93bb776dad8cfa66664b9c88ad8aacf5cd99bbe6719f53a5e106
```

`target_spec.json` เก็บสูตร, reporting scale, split policy, dropped-row reason, leakage
guards และ validation evidence ส่วน `target_stats.json` เก็บสถิติ delta แยก symbol สำหรับ
train/valid เพื่อใช้ตัดสินใจใน Phase 4

**Exit checklist:** ผ่านตาม contract ของ Phase 3 และ cross-cutting gates ที่ตรวจใน working
tree: มี docstring/type hints, ไม่มี dependency ใหม่, master ไม่ถูกแก้, target ถูกสร้างก่อน
split และมี unit/integration tests ใน `tests/test_task3_p03_targets.py`

Phase ถัดไปคือ **Phase 4 — Baseline และ Target Parameterization Decision**

---

## Phase 4 — Baseline และ Target Parameterization Decision

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T135434776969Z` |
| Phase slug | `phase-4-baseline-and-parameterization` |
| code_version | `3d34c315a51c6b75fda92a970e1092f76842682e+uncommitted` |
| Python | 3.11.15 |
| Seed | 42 |
| Test values used | **false** |
| Module | `src/task3/p04_baselines.py` |
| Artifact | `data/processed/task3/baseline/20260826T135434776969Z/` |

### Frozen baseline

baseline ทุกตัว fit เฉพาะ train แยกต่อ symbol และรายงาน train/valid เท่านั้น MASE ใช้
train-only scale เดิมตลอด ส่วน skill score เทียบ MAE กับ naive บน split เดียวกัน

| Symbol | MASE scale | Naive train MAE | Naive valid MAE | Best non-naive baseline valid MAE |
|---|---:|---:|---:|---:|
| ADVANC | 1.7727807172 | 1.77278072 | 2.40705128 | 2.41160743 (mean-delta) |
| KBANK | 1.8565549677 | 1.85655497 | 1.29930796 | 1.30430604 (mean-delta) |

drift และ mean-delta แพ้ naive บน valid ทั้งสอง symbol จึงเก็บ naive เป็นเส้นชัยหลัก

### Parameterization decision

เปรียบเทียบ Level กับ Delta ด้วย `close_prev`, split, seed และ reference models ชุดเดียวกัน
(Linear Regression, Random Forest, Gradient Boosting) โดยวัด reconstructed raw close

| Symbol | Median valid MAE level | Median valid MAE delta | Delta gain | เลือก |
|---|---:|---:|---:|---|
| ADVANC | 16.20984297 | 2.87783659 | 82.25% | delta |
| KBANK | 1.38901093 | 1.31313449 | 5.46% | delta |

ADVANC ยืนยันปัญหา extrapolation ของ tree บน level: actual valid สูงสุด 304 บาท แต่ Random
Forest level ทำนายสูงสุด 234.33775339 บาท เทียบกับ delta ที่ reconstruct ได้สูงสุด
300.53875554 บาท Gradient Boosting แสดงพฤติกรรมจริงคล้ายกันใน run นี้ แต่ไม่ได้สรุปว่า
ถูก bound โดยโครงสร้างเดียวกับ Random Forest

reference model ที่ดีที่สุดยังแพ้ naive: Linear delta มี skill `-0.02402378` สำหรับ ADVANC
และ `-0.00067506` สำหรับ KBANK paired-bootstrap CI ก็ยังมีขอบล่างไม่เกินศูนย์ จึงยังไม่มี
production model ที่ผ่านเกณฑ์

### Frozen acceptance protocol

> บันทึกประวัติ: รายการด้านล่างคือ protocol รุ่นแรกที่บันทึกพร้อม canonical Phase 4 run
> และถูกแทนสำหรับ Phase 5–10 โดย amendment วันที่ `2026-08-26` ด้านท้ายเอกสาร
> ก่อนเริ่ม implement Phase 5 และก่อนเริ่ม Phase 7 ผล baseline/parameterization เดิมไม่เปลี่ยน

- paired bootstrap 2,000 รอบ, seed 42, CI 95%, ขอบล่างต้องมากกว่า 0
- validation skill ต้องอย่างน้อย 0.02
- `TimeSeriesSplit(n_splits=5)`, seeds 42/43/44, median skill ≥ 0.02,
  skill บวกอย่างน้อย 4/5 folds และ seed skill std ≤ 0.02
- ต้องผ่านครบทุก gate ไม่เช่นนั้นใช้ naive เป็น production fallback

รายละเอียด freeze อยู่ใน `ACCEPTANCE_CRITERIA.md` และผลการตัดสินอยู่ใน
`MODEL_SELECTION.md` เอกสารทั้งสองถูกสร้างก่อนเริ่ม Phase 5–8

### Artifacts และ verification

```text
baseline_metrics.json                068bf25be6c65d54df9e337d34e3670a83e5ff642e33468cc36e859a32d9f0ff
parameterization_comparison.json     c4d5263cd9579efe888be1f2accb52b33990ab8c8c966f68e7692d7e53b31476
```

Phase 4 ใช้ PyArrow row filter `trade_date < 2025-02-26` ซึ่งเป็น test boundary ก่อนแปลงเป็น
pandas และ manifest
บันทึก `test_values_used: false` ไม่มีตัวเลขจาก test ใน output

**Verification:** Phase 4 tests 12/12 ผ่าน, ทั้ง repository 108/108 ผ่าน, `compileall`, CLI
`--help`, artifact checksum และการตรวจ split policy ผ่านทั้งหมด

Phase ถัดไปคือ **Phase 5 — Feature Engineering** โดยยังคงปิดผนึก test

---

## Protocol amendment ก่อน Phase 5 — 2026-08-26

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **APPROVED — documentation only** |
| Phase implementation | **ยังไม่เริ่ม** |
| Test values used | **false** |
| ไฟล์ที่ปรับ | `MODEL_DEVELOPMENT_GUIDE.md`, `ACCEPTANCE_CRITERIA.md`, `README.md`, `PHASE_LOG.md` |

หลัง review หลัก forecasting/regression สำหรับ time series ได้แก้ protocol ก่อนเริ่มสร้าง feature
โดยไม่แก้ baseline values, target `delta`, split config, code, data หรือ artifact เดิม

### สิ่งที่ supersede protocol รุ่นแรก

- Phase 5 ไม่ materialize test features; ใช้ causal feature bundles F0–F4 และ registry ที่แยก
  `min_source_lag` จาก `lookback_rows` พร้อม causal mutation/isolation tests
- preprocessing แยก continuous/calendar/tree ด้วย Pipeline และ fit ภายใน fold เท่านั้น
- feature screening ใช้ Ridge บน train folds; candidate คือ Ridge, RF, GB และ MLP;
  เก็บทุก trial/OOF prediction และ freeze ordered search space ไม่เกิน 12 configurations
  ต่อ symbol จากไม่เกิน 2 families โดยรวม defaults แล้ว
- แทน row-count `TimeSeriesSplit` ด้วย shared date-based expanding folds 5 ช่วงตาม
  `ACCEPTANCE_CRITERIA.md`
- แทน paired row bootstrap ด้วย circular moving-block bootstrap 2,000 รอบ,
  block 5 trading rows, seed 42, CI 95%
- freeze finalists ไม่เกิน 2 configurations ต่อ symbol ก่อนประเมิน external valid ใน batch เดียว
- Phase 9 เปลี่ยน shuffled-target expectation ให้เหมาะกับ delta reconstruction, เพิ่ม
  predicted-delta/lag-copy/equivariance diagnostics และกำหนด ablation เป็น explanatory only
- Phase 10 เป็น sealed historical-holdout workflow: freeze checksums ก่อนเปิด test,
  สร้าง test feature ครั้งแรก, แยก prediction-only hash ก่อน join actual และห้าม retune

### Frozen train folds รุ่นที่ใช้ต่อ

| Fold | Train end | Fold-validation |
|---|---|---|
| 1 | `2017-10-18` | `2017-10-19`–`2018-12-17` |
| 2 | `2018-12-17` | `2018-12-18`–`2020-02-14` |
| 3 | `2020-02-14` | `2020-02-17`–`2021-04-21` |
| 4 | `2021-04-21` | `2021-04-22`–`2022-06-24` |
| 5 | `2022-06-24` | `2022-06-27`–`2023-08-25` |

เอกสาร amendment นี้เกิดก่อนเห็นผล feature/candidate model ใหม่ จึงไม่เปลี่ยน canonical
Phase 4 decision: ADVANC และ KBANK ใช้ delta และ reference model ยังไม่ชนะ naive
ขั้นถัดไปยังคงเป็น **Phase 5 implementation** หลัง review diff และอนุมัติ scope แยกต่างหาก

---

## Phase 5 — Feature Engineering

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T190000000000Z` (local verification run) |
| Phase slug | `phase-5-features` |
| Python | 3.11.15 |
| code_version | `baeb8bdadc4138453a1c8ac1e389bf298c67b1d6+uncommitted` |
| Evaluated splits | `train`, `valid` เท่านั้น |
| Test values used | `false` |
| Artifact | `data/processed/task3/features/<RUN_ID>/` |

Phase 5 implement `p05_features.py` ตาม protocol ที่ freeze แล้ว: อ่าน Master V1 ด้วย filter
`trade_date < 2025-02-26`, เรียงตาม `symbol × trade_date`, สร้าง feature จาก prior rows
เท่านั้น, ตัด warm-up หลังสร้าง feature แล้วจึง apply train/valid boundary

**ผลจาก run จริง**

- registry มี 22 features และ cumulative bundles F0–F4
- ตัด warm-up 21 แถวต่อ symbol
- เหลือ train 3,362 แถว และ valid 601 แถว
- เขียน `features_train.parquet` กับ `features_valid.parquet` เท่านั้น
- เขียน `cutoff_proof.json`, `warmup_exclusions.json` และ `test_seal_attestation.json`
- test features ไม่ถูก materialize และไม่มี test rows ใน artifact

**Verification**

- `tests/test_task3_p05_features.py`: 12/12 ผ่าน
- Final Master V1 CLI run: PASS
- causal checks: prefix, future mutation, current-row mutation, cross-symbol isolation,
  input-order invariance, train-to-valid carryover, finite output และ cutoff/test seal ผ่าน
- review fix ยืนยัน exact `min_source_lag`, denominator เป็น blocking gate, target ใช้ logic
  กลางจาก Phase 3, `prev_gap_days` train maximum เท่ากับ Phase 2 ที่ 6 วัน และ cutoff proof
  มีผลตรวจครบทั้ง 22 features

---

## Phase 6 — Preprocessing

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260826T191000000000Z` (local verification run) |
| Phase slug | `phase-6-preprocessing` |
| Python | 3.11.15 |
| code_version | `baeb8bdadc4138453a1c8ac1e389bf298c67b1d6+uncommitted` |
| Input Phase 5 | `20260826T190000000000Z` |
| Test values used | `false` |

Phase 6 ใช้ feature registry เป็นตัวกำหนด column mapping: continuous 20 ตัวและ calendar
categorical 2 ตัว (`day_of_week`, `month`) Ridge/MLP ใช้ `RobustScaler`; Random Forest และ
Gradient Boosting ใช้ continuous passthrough; ทุก family ใช้
`OneHotEncoder(handle_unknown="ignore")` กับ calendar

**Fit-scope evidence**

- 5 shared date-based expanding folds × 2 symbols × 2 preprocessing strategies = 20 fold fits
- final train 2 symbols × 2 strategies = 4 fits ก่อน transform-only external valid
- ทุก fit บันทึก row count, date range และ SHA-256 ของ `symbol × trade_date` indices
- ไม่มี imputation, feature selection, winsorization หรือตัด outlier
- train-only Tukey outer-fence diagnostic พบ extreme returns 10 แถวใน ADVANC และ 25 แถว
  ใน KBANK; เก็บ train ครบ 1,681 แถวต่อ symbol
- `test.parquet` และ test features ไม่ถูกอ่านหรือ materialize

**Artifacts**

```text
preprocessing_spec.json   59fd5fb997c64b31ac24c8110e909fa3e66900d888e733e3b4b642ac1349a939
fit_scope_proof.json      bb2b3dadb6f12aafda1601b00ed2412b32e50e647e4437a97a0ca87aa6ac848d
```

**Verification:** `tests/test_task3_p06_preprocess.py` 8/8 ผ่าน, Pipeline serialize/load
ให้ prediction เท่าเดิม, transform ไม่ refit scaler/encoder, unknown calendar ไม่ทำให้ fail
และ bundle F0–F2 ที่ไม่มี calendar สร้าง Pipeline จาก selected registry ได้โดยไม่รับ feature เกิน

---

## Phase 7 — Training และ Experiment Tracking

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260827T080027710718Z` (local verification run) |
| Phase slug | `phase-7-training-and-experiment-tracking` |
| Python | 3.11.15 |
| code_version | `ab12b31110806961b130624a6a16956a232c2ce7+uncommitted` |
| Parameterization | `delta` |
| External valid values used | `false` |
| Test values used | `false` |

Phase 7 ใช้ Ridge screen cumulative bundles F0–F4 แยกต่อ symbol บน 5 shared date-based
expanding folds แล้ว freeze bundle ก่อนเทียบ Ridge, Random Forest, Gradient Boosting และ MLP
โมเดล stochastic รัน seeds 42/43/44 และทุก trial fit preprocessing ภายใน fold ผ่าน Pipeline

**Bundle screen — median train-fold skill เทียบ naive**

| Symbol | F0 | F1 | F2 | F3 | F4 | เลือก |
|---|---:|---:|---:|---:|---:|---|
| ADVANC | -0.005204 | -0.008931 | -0.008889 | -0.038511 | -0.041834 | F0 |
| KBANK | -0.004772 | -0.023454 | -0.025784 | -0.047596 | -0.077677 | F0 |

F0 (`close_lag_1`) ได้คะแนนดีที่สุดทั้งสอง symbol จึงเลือกโดยไม่ต้องใช้ simplicity tie-break
feature ที่เพิ่มใน F1–F4 ยังไม่แสดง incremental value บน train folds

**Initial model comparison**

- ทำ 5 bundle trials + 10 model/seed trials ต่อ symbol รวม 30 trials
- candidate ทุก family มี median fold skill ติดลบทุก seed จึงยังไม่มีหลักฐานว่าชนะ naive
- Ridge เป็นอันดับแรกของทั้งสอง symbol; MLP เป็นอันดับถัดไป ส่วน RF/GB แย่กว่า
- ทั้ง 30 final-train fits ผ่าน ไม่มี `ConvergenceWarning`
- OOF แต่ละ trial มี 1,419 แถว ครบ folds 1–5 ไม่มี key ซ้ำ และ delta reconstruct กลับ raw close ได้ตรง

**Artifacts และ verification ของ run จริง**

```text
experiments.jsonl      e19cb6339d7ec20f68407a85f4077e65e3cb55da9aebd263dcc054fbdd7e4973
model_checksums.json   6685994fdf4a2c43dfa73a1583af54faf4f19ddf2397f334d03db4794416053f
models/*.joblib        30 files
oof_predictions/*.parquet  30 files
```

ตรวจ SHA-256 ของ output ทั้ง 62 รายการตรง manifest, OOF completeness/reconstruction ผ่าน
และ manifest ไม่มี `features_valid.parquet` หรือ `test.parquet` ใน input paths
`tests/test_task3_p07_train.py` ผ่าน 4/4 และทั้ง repository ผ่าน 132/132 tests;
`compileall`, CLI `--help` และ `git diff --check` ผ่าน

Phase ถัดไปคือ **Phase 8 — Tuning และ Model Selection** โดยใช้ผล train-CV นี้กำหนด
ไม่เกิน 2 model families ต่อ symbol และยังไม่เปิด external valid จนกว่า finalists จะ freeze

---

## Phase 8 — Tuning และ Model Selection

| รายการ | ค่า |
|---|---|
| สถานะ | ✅ **PASS** |
| RUN_ID | `20260827T091539899271Z` (local verification run) |
| Phase slug | `phase-8-tuning-and-model-selection` |
| Python | 3.11.15 |
| code_version | `e82efa9532df81155809d2617cdbef52028fbedc+uncommitted` |
| Parameterization | `delta` |
| External valid access | หนึ่ง batch หลัง freeze finalists |
| Test values used | `false` |

Phase 8 เลือก Ridge และ MLP เป็น top 2 families ของทั้งสอง symbol จาก Phase 7 จากนั้นใช้
frozen ordered search space 6 configurations ต่อ family รวม 12 configurations ต่อ symbol
โดย default configuration จาก Phase 7 นับรวม budget Search และ preprocessing fit ใช้ train
rolling-origin 5 folds เท่านั้น ไม่มี valid อยู่ใน hyperparameter search

**Finalists ที่ freeze จาก train-CV**

| Symbol | Finalist | Train-CV median skill | Positive folds | Seed-skill std |
|---|---|---:|---:|---:|
| ADVANC | Ridge `alpha=1000` | -0.00435579 | 1/5 | 0.00000000 |
| ADVANC | MLP `(64,32)`, `alpha=0.001`, lr `0.001` | -0.00622651 | 1/5 | 0.00178200 |
| KBANK | Ridge `alpha=1000` | -0.00193283 | 0/5 | 0.00000000 |
| KBANK | MLP `(64,)`, `alpha=0.001`, lr `0.001` | -0.00310138 | 0/5 | 0.00149723 |

ทุก finalist fit สำเร็จทุก fold/seed และไม่มี `ConvergenceWarning` แต่ median skill ต่ำกว่า
stability threshold `0.02` และ positive folds ต่ำกว่า 4/5 จึงไม่ผ่าน stability gate

**External validation และ acceptance gates**

| Symbol | Finalist | Valid MAE | Skill | Bootstrap 95% CI | Statistical | Practical | Stability |
|---|---|---:|---:|---|---|---|---|
| ADVANC | Ridge | 2.43005100 | -0.00955514 | [-0.03934219, -0.00723468] | fail | fail | fail |
| ADVANC | MLP | 2.57522450 | -0.06986690 | [-0.27414145, -0.06876463] | fail | fail | fail |
| KBANK | Ridge | 1.29998004 | -0.00051726 | [-0.00304860, 0.00168815] | fail | fail | fail |
| KBANK | MLP | 1.30126390 | -0.00150537 | [-0.00871490, 0.00491360] | fail | fail | fail |

ไม่มี finalist ผ่านครบสาม gate จึงเลือก naive persistence ตาม frozen fallback:

| Symbol | Selected | Valid MAE | Valid MASE | Valid skill |
|---|---|---:|---:|---:|
| ADVANC | NaivePersistence | 2.40705128 | 1.35778287 | 0.00000000 |
| KBANK | NaivePersistence | 1.29930796 | 0.69984890 | 0.00000000 |

Finalist manifest ถูกเขียนและ hash เวลา `2026-08-27T09:15:54.665258+00:00` ก่อนอ่าน valid
เวลา `2026-08-27T09:15:54.665655+00:00` Validation ถูกอ่านหนึ่ง batch 312 แถว ADVANC และ
289 แถว KBANK ไม่มี protocol deviation ส่วน `slice_spec.json` freeze percentile 33.3/66.7
ของ `return_std_20` จาก train และ gap bins `1`, `2–3`, `>=4` แล้ว

**Artifacts**

```text
tuning_report.json              90ce65b66ac6ae0bf7778b7e09137445d86ab0394deade3f5fbceae3747090a2
stability_report.json           4b3ebb34cd86533fd7355ea835a22d52592c70803956e1cc54069264cbaff7c3
validation_access_ledger.json   af66aac95cf62e54b80638919e8633e05157833dca28bace352397194fc01c5f
finalist_manifest.json          6fc556654c166a07af5785e22893e544d3c0966e01d98d1f75cc859de2a7901d
slice_spec.json                 c2f7abdf790fa10e1d9c6c30c9019356a7c4481bbd2eb4db5842d4fd06be19b0
selected_model.json             5458f90813923a0bc74f580207999f5f8ad2b99036e42c09fcc49944952aa4b8
```

ตรวจ SHA-256 ของ output ทั้ง 14 รายการตรง manifest ไม่มี `test.parquet` ใน input paths และ
manifest บันทึก `test_values_used: false`, `test_features_materialized: false`
`tests/test_task3_p08_tune.py` ผ่าน 11/11, Task 3 ผ่าน 119/119 และทั้ง repository ผ่าน 143/143;
`compileall`, CLI `--help` และ `git diff --check` ผ่าน

Phase ถัดไปคือ **Phase 9 — Leakage และ Behavioral Audit** โดยต้อง audit selected naive
fallback และ frozen ML finalists ตาม protocol ก่อนเปิด test ใน Phase 10

---

## Phase 9 — Leakage และ Behavioral Audit

| รายการ | ค่า |
|---|---|
| สถานะ | ❌ **FAIL — ห้ามเริ่ม Phase 10** |
| RUN_ID | `20260827T114157417765Z` (canonical local verification run) |
| Phase slug | `phase-9-leakage-and-behavioral-audit` |
| Selected model gate | naive persistence ทั้ง ADVANC และ KBANK |
| Test values used | `false` |
| Test features materialized | `false` |

Phase 9 map feature registry ครบ 22/22 ตัวกับ fields-at-cutoff matrix และ replay causal suite
ผ่านครบ: prefix equivalence, future/current mutation, cross-symbol isolation, input-order
invariance, train-valid carryover, finite output, registry checksum และ Phase 5 validation replay
ตรงกัน Boundary re-check ตรวจ 3,963 train/valid rows และ Parquet outputs ที่ manifest ประกาศ
จาก Phase 5, 7, 8 ครบ 36 files โดยวันที่ล่าสุดคือ `2025-02-25` ซึ่งยังอยู่ก่อน test boundary
`2025-02-26`; train/valid ไม่ซ้อนกันและไม่มี blind-test row

**Shuffled-target gate — จุดที่ไม่ผ่าน**

| Symbol | Finalist | Shuffled skill | Delta corr | Shuffled MAE | Unshuffled MAE | ผล |
|---|---|---:|---:|---:|---:|---|
| ADVANC | Ridge | -0.00321494 | -0.04070186 | 2.41478981 | 2.43005100 | fail |
| ADVANC | MLP | -0.02895533 | 0.03138257 | 2.47674825 | 2.57522450 | fail |
| KBANK | Ridge | -0.00520838 | -0.04427901 | 1.30607525 | 1.29998004 | pass |
| KBANK | MLP | -0.01001943 | -0.03663159 | 1.31232628 | 1.30126390 | pass |

ทั้งสี่ shuffled models ไม่มี positive skill และ `abs(delta correlation) <= 0.10` แต่ ADVANC
สองตัว fail เงื่อนไข `shuffled_mae >= unshuffled_mae` เพราะ unshuffled finalists เดิมแย่กว่า
โมเดลที่ shuffle แล้ว จึงไม่ลด threshold ย้อนหลังและคง Phase 9 เป็น FAIL แม้ลักษณะนี้ไม่ได้
ชี้ leakage โดยตรง Selected naive behavioral gate ผ่าน invariance, constant-price tolerance
และ coherent `+10 THB` shift 100% พร้อม equivariance error เป็นศูนย์ทั้งสอง symbol; frozen
finalists ทั้งสี่ก็ผ่าน behavioral diagnostics ส่วน ablation เป็น `NOT_APPLICABLE` เพราะ F0
มีเพียง `close_lag_1` และการถอดออกจะเหลือ input ว่าง

**Artifacts**

```text
leakage_audit.json
shuffled_target_report.json
lag_copy_report.json
behavioral_tests.json
ablation_report.json
test_untouched_attestation.json
run_manifest.json
```

`test_untouched_attestation.json` ผ่านตามหลักฐาน manifest/checksum/access attestation และ
บันทึกข้อจำกัดชัดเจนว่าไม่ใช่ OS-level historical access audit Master V1 ถูกอ่านผ่าน PyArrow
filter `trade_date < 2025-02-26` และ materialize สูงสุดถึง `2025-02-25` เท่านั้น

ต้อง review สาเหตุ/นิยาม shuffled-target gate และรับอนุมัติแนวทางแก้ก่อนทำ run ใหม่;
ห้ามเปิด test หรือเริ่ม Phase 10 ขณะที่ `leakage_audit.json` ยังเป็น `FAIL`
