# Task 3 v4 — M1 implementation plan

สถานะ: **§2 snapshot และ §3–§8 audit เขียนโค้ดครบแล้ว (2026-09-06)**
Snapshot `s1_calib_002` = `READY` · audit รันแล้วตามคำสั่งเจ้าของ "ปิดจบ M1"
ผลและข้อเสนอ threshold อยู่ใน run directory · **การรับรอง M1 (S16) ยังเป็นการตัดสินของเจ้าของ**
วันที่: 2026-09-06 · อ้างอิง [`PROTOCOL.md`](PROTOCOL.md) `v4-protocol-draft-20`, S17–S20, S25 และ Q01–Q10

เอกสารนี้แปลง §3 ของ protocol เป็น interface, schema และ test ที่เขียนโค้ดได้ทันที
ทุกข้อกำหนดอ้าง rule ID กลับไปที่ protocol ไม่สร้างกติกาใหม่ที่นี่
**ขอบเขต = M1 เท่านั้น** (snapshot preparation + training audit ของ S1) ไม่รวม M2 pipeline
สถานะ milestone อยู่ใน [MILESTONES.md](MILESTONES.md) · สูตร feature อยู่ใน [FEATURES.md](FEATURES.md)

## 0. สถานะ decision ที่เอกสารนี้ขึ้นกับ

ข้อเสนอห้าข้อ **อนุมัติแล้วตาม S25 (2026-09-06)** · ข้อที่แตะ M1 มีข้อเดียว:

| ข้อเสนอ | แตะ M1 ไหม |
|---|---|
| 1 — Q10 CA ledger ทาง (ก) | **ใช่** — §2.3 และ §6 เขียนตามทางนี้ · S25 เพิ่มขั้นที่ 4 (ตรวจ CA ที่ไม่ใช่เงินสด) |
| 2 — warm-up ไม่ข้ามโซน | ไม่ · เป็นเรื่อง fit block ของ M2 · M1 ต้องรายงาน first usable training date ต่อ arm |
| 3 — rounding mode | ไม่ · M1 ไม่ทำ prediction |
| 4 — common fallback | ไม่ · M1 ไม่ score |
| 5 — `N_min` เทียบ `W` | ไม่ · M1 ไม่ fit |

จึงเขียน M1 ต่อได้โดยไม่ต้องรอสี่ข้อหลัง

## 1. สถานะ input และเหตุผลที่ต้องมี snapshot

[Input manifest draft](registries/audit_s1_input_manifest.draft.json) ระบุ paths/checksums/schema
ของ intraday สี่หุ้น, Gold master และ Silver raw JSON สองหุ้น รวมเจ็ด entries
ตรวจด้วย Python 3.11 + PyArrow โดยอ่านเฉพาะ Parquet footer/schema, selected lineage fields
และ hash ไบต์แบบไม่ decode payload; ไม่อ่าน statistics ของราคา

- Parquet ทั้งห้าไฟล์มี **หนึ่ง row group ต่อไฟล์** จึง prune ก่อน decode ไม่ได้ → `Q01_BLOCKED`
- Silver JSON เป็นไฟล์เดียวคลุม 2016–2026 (คร่อม S2) build จึงต้องตัดตาม S1 bounds ก่อนเสมอ
  **path↔hash ปิดแล้ว 2026-09-06 (S20 ข้อ 7):** recompute sha256 ของไฟล์ที่ path นั้น → ตรงกับ manifest,
  เป็นสมาชิก `raw_sha256` ของ symbol ตัวเอง และไม่มี symbol อื่นอ้างซ้ำ
  ลำดับใน list ใช้เป็นหลักฐานไม่ได้จริง — hash ของ `response.json` อยู่ index 0 แต่ path อยู่ index 1
- ชนิด timestamp ที่มี timezone ใน schema **ไม่ใช่** หลักฐานว่า timezone ของ raw source ถูกต้อง
- Manifest ยัง `DRAFT_NOT_EXECUTABLE`

**ทางแก้เดียวที่อนุมัติ** คือ bounded S1 snapshot ตาม S20 · การอนุมัติ specification นี้
ไม่อนุญาตให้ agent decode ต้นฉบับเต็มเพื่อแบ่งไฟล์ หรือให้ agent อื่นอ่านแทน

## 2. Bounded S1 snapshot preparation

ผู้ดูแลข้อมูลเป็นผู้รันสคริปต์ที่ผ่าน review และรับรอง checklist ด้วยตนเอง
สคริปต์รับ `--input-manifest`, `--snapshot-config`, `--output-root` แบบ explicit
**ห้าม** ค้นหาไฟล์, เลือก revision ล่าสุด, ดาวน์โหลด source หรือใช้ default date/symbol

### 2.1 ไฟล์

| Path ใต้ `src/task3/versions4/` | หน้าที่ |
|---|---|
| `pipeline/snapshot/__init__.py` | package |
| `pipeline/snapshot/__main__.py` | CLI `validate` / `build` / `verify` |
| `pipeline/snapshot/spec.py` | validate manifest/config, S1 bounds, checksums, Silver path↔hash binding |
| `pipeline/snapshot/build.py` | สร้าง read units โดยไม่เปลี่ยนค่า field ใด |
| `pipeline/snapshot/verify.py` | ตรวจ bounds/schema/field equality/checksums แล้วประกาศสถานะ |
| `configs/snapshot_s1.yaml` | bounds, symbols, cutoff partitions, expected inputs, output root |
| `registries/snapshot_s1_spec.json` | schema/partitions/required evidence — ไม่มีราคา |

### 2.2 Output layout

Root = `data/processed/task3_v4/s1_audit_snapshot/<snapshot_id>/` · `snapshot_id` ต้องไม่ซ้ำ
และ directory ต้องยังไม่มีอยู่ · เริ่มด้วย marker `WRITING` → ผ่านทุก gate จึงเขียน `READY.json`
เป็นไฟล์สุดท้าย · ล้มเหลวเขียน `FAILED.json` พร้อม stage/reason
**ห้าม resume, ห้ามเปลี่ยน FAILED เป็น READY ใน directory เดิม**
Audit reader ต้องปฏิเสธ directory ที่ไม่มี `READY.json` หรือมี `FAILED.json`

| Partition | Path pattern | เปิดโดย purpose |
|---|---|---|
| Intraday | `intraday/source=<s>/symbol=<sym>/trade_date=<d>/cutoff_partition=<p>/` | `p = AT_OR_BEFORE_15_59` → `ORIGIN` + `STRUCTURE` · `p = AFTER_15_59` → `STRUCTURE` เท่านั้น |
| Gold label | `labels_gold/symbol=<sym>/trade_date=<d>/` | `LABEL` |
| Silver label | `labels_silver/symbol=<sym>/trade_date=<d>/` | `LABEL` |
| CA ledger | `ca/symbol=<sym>/` | `CA` |

`cutoff_partition` คำนวณจาก field ที่ pin ใน config (`bar_end`) โดยเทียบ **เวลาในวัน**
แท่งที่ `bar_end == 15:59:00` อยู่ใน `AT_OR_BEFORE_15_59` เพราะเป็น candidate origin ตาม protocol §2.3 (M1-29)
**การแบ่งนี้เป็นการจัดเก็บ ไม่รับรอง time semantics** — Q03 ยังเป็น gate (S20 ข้อ 6)

`build` จบที่สถานะ `WRITING` พร้อม `build_report.json` · `verify` เป็นตัวเขียน `READY.json`/`FAILED.json`
หลังผ่าน gate ครบ จึงไม่มีทางที่ `READY` จะถูกเขียนโดยไม่ผ่าน verification

### 2.3 CA ledger เข้ามาที่นี่ ไม่ใช่ input ใหม่

Yahoo `response.json` ที่เป็น Silver label source **คือไฟล์เดียวกับ** ที่มี
`chart.result[0].events.dividends` builder จึง emit `ca/` partition ระหว่างที่เปิดไฟล์นั้นอยู่แล้ว
ไม่เพิ่ม input entry และไม่เปิดไฟล์รอบสอง

- กรอง `dividends` ให้เหลือเฉพาะ ex-date ใน S1 bounds ก่อนเขียน — เก็บ epoch เดิมไว้ด้วย
  เพื่อให้ Q10 ตรวจ timezone ได้โดยไม่ต้องกลับไปอ่าน source
- ~~SETSMART cross-check (`prior`, `dividendYield`) มาจาก Gold partition ที่ build อยู่แล้ว~~
  **ผิด — แก้ 2026-09-06:** `master_prices_v1_1.parquet` ไม่มี `prior`/`dividendYield`/ชุด adjusted
  ทั้ง Q10 ขั้น 2 (cross-check) และขั้น 4 (non-cash ตาม S25) จึงต้องใช้ raw SETSMART
  `eod_N`/`eod_Y` ซึ่งเพิ่มเป็น input roles `setsmart_eod_raw`/`setsmart_eod_adjusted`
  และ build เป็น partition `ca_setsmart/symbol=<sym>/adjusted=<N|Y>/`
- ห้ามคำนวณ `δ_t` ตอน build — build คัดลอกค่าอย่างเดียว การอนุมานเป็นงานของ Q10

### 2.4 กติกาการเขียน

Gold/Silver แยกตาม source/symbol/trade_date · ไม่มีการ substitute source
Silver build **หยุดก่อน decode** หาก exact path→sha256 evidence ยังไม่ผ่าน
กติกา binding (S20 ข้อ 7): recompute sha256 ของไฟล์ที่ path นั้น → ต้องตรงกับ manifest,
ต้องเป็นสมาชิก `raw_sha256` ของ symbol ตัวเอง และต้องไม่มี symbol อื่นอ้าง digest เดียวกัน
**ห้ามจับคู่จากลำดับ list ทุกกรณี** (M1-24)
เก็บทุก field ที่ Q02/Q05/Q08/Q09/Q10 ต้องใช้ + lineage
**ห้าม** ใช้ adjusted close, normalize, impute, deduplicate, เติมแท่ง หรือแปลง timezone

### 2.5 Verification evidence (ไม่เผยราคา ไม่คำนวณสถิตินอก S1)

- snapshot ID/status, protocol/script/config/input hashes, runtime versions
- source/symbol/date/partition bounds, row counts ของ output ที่อนุญาต, schema fingerprints
- output-file hashes และ source→output lineage
- field-equality verdict ของ selected rows + checked count · failure ใช้ opaque key/reason
- zero out-of-bounds verdict และ metadata proof ว่า audit reader prune read units ก่อน decode ได้

**เกณฑ์ `READY`:** ครบทุกข้อข้างบน + ไม่มี output row นอก S1 · `READY` เป็นเงื่อนไขก่อน audit
**ไม่ใช่ M1 PASS** · source ใดล้มเหลวให้ block เฉพาะ source นั้น ไม่ประกาศพร้อมทั้งชุด

### 2.6 Checklist ของผู้รัน

exact inputs/checksums · S1 inclusive bounds · **สิบสอง symbol-source stream** (intraday 4 symbols +
Gold 2 + Silver 2 + SETSMART `eod_N` 2 + `eod_Y` 2) โดย CA partition ของ Yahoo
มาจากไฟล์ Silver เดิม ไม่ใช่ stream แยก ·
field preservation · no out-of-bounds rows ·
`READY.json` · verification PASS ทุกข้อ · ล้มเหลวให้ส่ง FAILED report กลับ **ไม่แทน source ไม่ผ่อน bounds**

`--input-manifest` ต้องเป็น `audit_s1_input_manifest.approved.json` ซึ่งเจ้าของเป็นผู้สร้างจาก draft
โดยตั้ง `status: APPROVED`, `row_read_authorized: true` และ `protocol_revision` ให้ตรงกับ config
`validate` ปฏิเสธ draft ทุกกรณี · `--output-root` ต้องตรงกับ `output_root` ใน config ไม่งั้นหยุด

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

### 2.7 สิ่งที่ implementation ตัดสินต่างจากร่างเดิม

| หัวข้อ | ร่างเดิม | ที่ทำจริง | เหตุผล |
|---|---|---|---|
| `registries/snapshot_s1_spec.json` | เก็บ schema ด้วย | เก็บ partitions/permissions/required evidence; schema อ้าง manifest + `SILVER_SCHEMA`/`CA_SCHEMA` | ไม่ให้ field list มีสองแหล่งที่ drift ออกจากกัน |
| `READY.json` | "build เขียนเป็นไฟล์สุดท้าย" | `verify` เป็นผู้เขียนหลังผ่าน gate | build ไม่มีสิทธิ์ประกาศ READY ด้วยตัวเอง |

## 3. โครงไฟล์ของ audit

| Path ใต้ `src/task3/versions4/` | หน้าที่ |
|---|---|
| `pipeline/__init__.py`, `pipeline/audit/__init__.py` | package |
| `pipeline/audit/__main__.py` | CLI `preflight` / `run` |
| `pipeline/audit/config.py` | dataclass ของ config + loader |
| `pipeline/audit/manifest.py` | validate config/manifest, hashes, approval revision, scope |
| `pipeline/audit/reader.py` | Q01 gate + read plan + purpose-scoped open |
| `pipeline/audit/checks.py` | Q02–Q09 |
| `pipeline/audit/ca.py` | Q10 |
| `pipeline/audit/report.py` | เขียน JSON/Parquet/Markdown ลง run directory ใหม่ |
| `configs/audit_s1.yaml` | ค่าตาม §5 |

ใช้ dependency เดิมและ Python 3.11 (S19 ข้อ 9) · ไม่เพิ่ม dependency ในรอบนี้
เรียก pytest ด้วย `python -m pytest` เสมอ (bare `pytest` import `src` ไม่ได้)

## 4. Interface

### 4.1 Types

```python
Purpose = Literal["STRUCTURE", "ORIGIN", "LABEL", "CA"]
Status  = Literal["PASS", "FAIL", "BLOCKED", "NOT_RUN"]
Severity= Literal["BLOCKER", "QUARANTINE", "REPORT"]

@dataclass(frozen=True)
class AuditConfig:          # §5
    protocol_revision: str; scope: str; manifest_path: Path; snapshot: Path
    audit_train_start: date; audit_train_end: date; timezone: str; cutoff: time
    intraday_symbols: tuple[str, ...]; label_symbols: tuple[str, ...]
    check_ids: tuple[str, ...]; output_root: Path; fail_fast_checks: tuple[str, ...]

@dataclass(frozen=True)
class ReadUnit:
    unit_id: str; source: str; symbol: str; trade_date: date
    cutoff_partition: str | None; path: Path; sha256: str

@dataclass(frozen=True)
class ReadPlan:
    purpose: Purpose; units: tuple[ReadUnit, ...]; proof: dict   # bounds ที่พิสูจน์จาก metadata

@dataclass(frozen=True)
class Blocker:
    check_id: str; reason_code: str; detail: str

@dataclass(frozen=True)
class CheckResult:
    check_id: str; scope: dict; status: Status; severity: Severity
    checked_count: int | None; affected_count: int | None
    blocked_by: tuple[str, ...]; reason: str | None; evidence_refs: tuple[str, ...]
```

### 4.2 ฟังก์ชัน

```python
# config.py / manifest.py
def load_config(path: Path) -> AuditConfig
def validate_manifest(cfg: AuditConfig, manifest: dict) -> Blocker | None
    # required fields, pinned revisions, allowed scope, unresolved fields, hash mismatch
    # ปฏิเสธ default date/source และ manifest ที่ยัง DRAFT_NOT_EXECUTABLE

# reader.py
def assert_snapshot_ready(snapshot: Path) -> Blocker | None
def plan_read(cfg: AuditConfig, purpose: Purpose) -> ReadPlan | Blocker
    # อ่าน partition metadata เท่านั้น · unit ที่ bounds พิสูจน์ไม่ได้ → fail closed
    # purpose=ORIGIN คืนเฉพาะ cutoff_partition == "AT_OR_BEFORE_15_59"
def open_unit(plan: ReadPlan, unit_id: str) -> pa.Table
    # raise ถ้า unit_id ไม่อยู่ใน plan · เป็นทางเดียวที่ decode ได้

# checks.py / ca.py
def run_check(check_id: str, ctx: CheckContext) -> tuple[CheckResult, list[pa.Table]]

# report.py
def new_run_dir(output_root: Path) -> Path      # exclusive create, ไม่ overwrite/resume
def write_run(run_dir: Path, results, ledgers) -> None
```

### 4.3 ลำดับ

1. `load_config` → `validate_manifest` → fail = หยุด ไม่รายงาน PASS ของ check ใด
2. `assert_snapshot_ready` → ไม่มี `READY.json` หรือมี `FAILED.json` = หยุด
3. `preflight` = ข้อ 1–2 + Q01 เท่านั้น · **ไม่อ่านแถวจริง** และไม่รายงานผล Q02–Q10
4. `run` ต้องมี approved manifest/config + explicit run authorization แล้วรัน preflight ซ้ำ
   Q01 fail → หยุดทั้ง audit (S19 ข้อ 8) · hash/metadata เปลี่ยน → invalidate plan ก่อนอ่าน
5. Reader ส่งข้อมูลตาม purpose เท่านั้น · daily labels ไม่ join เข้า intraday
   **ไม่มี target/residual/model score ใน audit** (§3.5)
6. Q03 ยังไม่ผ่าน → block เฉพาะ check ที่พึ่งเวลา · โครงสร้าง/invariant ทำต่อได้ (S18 ข้อ 7)
   ระบุ `blocked_by` ทุกครั้ง
7. เขียน ledger/report เท่านั้น · **ไม่สร้าง cleaned dataset** · threshold/disposition เป็นข้อเสนอ
8. จบรอบตาม S18 ข้อ 12 ก่อนแตะ validation หรือ M2 · ไม่เลื่อน S0 เข้ามาเอง

## 5. Config contract

`configs/audit_s1.yaml` — ทุก key บังคับ ไม่มี default:

```yaml
protocol_revision: v4-protocol-draft-19
scope: S1_CALIBRATION
manifest_path: src/task3/versions4/registries/audit_s1_input_manifest.approved.json
snapshot: data/processed/task3_v4/s1_audit_snapshot/<snapshot_id>
audit_train_start: 2021-01-04      # S17
audit_train_end:   2023-07-14      # S17
bounds_inclusive: true
timezone: Asia/Bangkok
cutoff: "15:59:00"                 # S04
intraday_symbols: [ADVANC, BBL, KBANK, KTB]   # S08
label_symbols:    [KBANK, ADVANC]             # §2.2
label_sources: {gold: setsmart_eod, silver: yahoo_chart}
check_ids: [Q01, Q02, Q03, Q04, Q05, Q06, Q07, Q08, Q09, Q10]
fail_fast_checks: [Q01]
output_root: artifacts/task3/v4/m1
```

S26 เพิ่มสามคีย์บังคับ: `session_schedule` (ตาราง SET ที่เจ้าของอนุมัติ),
`calendar_evidence` และ `close_corroboration` (ทั้งคู่ชี้ที่ `setsmart_eod_raw`)
พร้อมคีย์ทางเลือก `accepted_values` ที่ชี้ไปยัง `registries/m1_accepted_values.json`

**ห้ามมี key เหล่านี้ใน config:** `staleness_threshold`, `label_lag`, `min_coverage`
ทั้งสามเป็น **ผลลัพธ์ของ M1** ไม่ใช่ input · ถ้าโผล่ใน config แปลว่ามีคนเดาค่ามาแล้ว → loader ต้อง reject
ค่าที่เจ้าของอนุมัติแล้วเข้ามาทาง `accepted_values` เท่านั้น ไม่ใช่พิมพ์ตรงใน config

## 6. Check implementation map

| Check | Purpose ที่ใช้ | Ledger ที่เขียน | Fail แล้วเกิดอะไร |
|---|---|---|---|
| Q01 reader bounds | — (metadata) | `check_results` | หยุดทั้ง audit |
| Q02 schema/lineage | ทุก purpose | `issues` | BLOCK เฉพาะส่วนที่ตรวจไม่ได้ |
| Q03 timezone/session | `STRUCTURE` + calendar evidence | `issues` | BLOCK source/วันที่เกี่ยว → Q06/Q07/Q10 เป็น `BLOCKED` |
| Q04 keys/order/dup | `STRUCTURE`, `LABEL` | `issues` | quarantine dup ที่ขัดกัน · exact dup รอ disposition |
| Q05 OHLC/volume invariant | `STRUCTURE`, `LABEL` | `issues` | quarantine รายการผิด |
| Q06 coverage/gaps | `STRUCTURE` (ต้องมี Q03) | `coverage` | REPORT · `UNKNOWN_GAP` เมื่อยืนยันไม่ได้ |
| Q07 origin/`origin_age` | `ORIGIN` (ต้องมี Q03) | `origins` | บันทึก unavailable · **ห้ามใช้ threshold ที่ยังไม่อนุมัติ** |
| Q08 label provenance | `LABEL` | `label_availability` | ไม่แทน source · lag ไม่ทราบคง pending |
| Q09 A1/A3 common dates | `LABEL` | `common_dates` | REPORT readiness |
| Q10 CA ledger | `CA` + `LABEL` (ต้องมี Q03) | `ca_ledger` | BLOCK เฉพาะ symbol/ช่วงที่ยืนยัน ex-date ไม่ได้ |

**Q10 มีสามขั้น** ตาม protocol §3.5:
1. แปลง Yahoo `date` (epoch) → วันตามปฏิทิน Asia/Bangkok แล้วเทียบกับ trading calendar ของ Q03
   แปลงไม่ได้ / ไม่ตรงวันทำการ → `XD_UNKNOWN` ไม่เดา
2. Cross-check S1 ด้วย SETSMART: `delta_from_prior = close[t-1] − prior[t]`
   ตรงกับ `amount` ในความคลาดที่ประกาศไว้ → `MATCH` · ไม่ตรง → `MISMATCH` → `XD_UNKNOWN`
   *สมมติฐานเรื่องความหมายของ `prior` ต้องพิสูจน์ในขั้นนี้ ถ้าพังให้รายงานว่า cross-check ใช้ไม่ได้
   แล้วใช้ Yahoo อย่างเดียว — ไม่ใช่เหตุให้ทิ้ง Q10*
3. วันที่ไม่มี event ใน ledger **ไม่ใช่** หลักฐานว่าไม่มีปันผล — สรุปได้เฉพาะช่วงที่ ledger ครอบคลุม
   และผ่านขั้น 1–2 เท่านั้น นอกช่วงนั้นเป็น `XD_UNKNOWN`
4. **CA ที่ไม่ใช่เงินสด (S25):** ทั้งสอง source มีชุด raw และ adjusted จากรอบดึงเดียวกัน —
   S1 ใช้ `eod_Y / eod_N`, S0 ใช้ `adjclose / close` · ปันผลเงินสดทำให้อัตราส่วนขยับเล็กน้อย
   split/stock dividend ทำให้กระโดดเป็นเศษส่วนชัด · วันที่ขยับเกินกว่า `δ` อธิบายได้ → `CA_UNKNOWN`
   snapshot ต้องเก็บทั้งสองชุดให้ `CA` purpose อ่านได้ · ไม่ต้องเพิ่ม input ใหม่

## 7. Output schemas

Run directory = `artifacts/task3/v4/m1/<run_id>/` · `run_id` = UTC timestamp + random suffix
สร้างแบบ exclusive · มีอยู่แล้ว = error ไม่ overwrite/resume · `artifacts/` ถูก `.gitignore` แล้ว
ไม่ใช้ `git add -f` · เก็บเฉพาะสรุปขนาดเล็กในเอกสาร (S18 ข้อ 10)

`manifest.json` — protocol revision, config/input hashes, source revisions, bounds, run ID,
code commit + dirty flag, hashes ของ source ที่ใช้จริง, runtime/package versions
`check_results.json` — array ของ `CheckResult` (§4.1) เขียนตรงตาม field

| Ledger | Column : type : null |
|---|---|
| `issues.parquet` | `check_id` str NN · `rule_id` str NN · `source_ref` str NN · `symbol` str NN · `trade_date` date32 NULL · `record_key` str NN (opaque) · `reason_code` str NN · `observed` str NULL *(เฉพาะแถวใน S1)* · `proposed_disposition` str NULL |
| `coverage.parquet` | `scope` str NN · `symbol` str NN · `trade_date` date32 NN · `observed_bars` int32 NN · `expected_bars` int32 NULL *(null จนกว่า Q03 ผ่าน)* · `coverage_ratio` float64 NULL · `gap_reason` str NULL · `gap_minutes` int32 NULL |
| `origins.parquet` | `symbol` str NN · `trade_date` date32 NN · `origin_bar_end` ts[ns,Asia/Bangkok] NULL · `origin_age_sec` int32 NULL · `origin_age_tm` int32 NULL *(null จนกว่า Q03 ผ่าน)* · `origin_available` bool NN · `reason_code` str NULL |
| `label_availability.parquet` | `source_ref` str NN · `symbol` str NN · `trade_date` date32 NN · `label_present` bool NN · `availability_evidence` str NULL · `lag_status` str NN `{KNOWN,UNKNOWN}` · `lag_days` int32 NULL |
| `common_dates.parquet` | `symbol` str NN · `trade_date` date32 NN · `a1_eligible` bool NN · `a3_eligible` bool NN · `common` bool NN · `exclusion_reason` str NULL · `peer_coverage_ok` bool NULL |
| `ca_ledger.parquet` | `symbol` str NN · `ex_date` date32 NULL · `raw_epoch` int64 NN · `amount_thb` float64 NN · `source_ref` str NN · `source_field` str NN · `delta_from_prior` float64 NULL · `adj_ratio` float64 NULL · `noncash_suspect` bool NN · `cross_check` str NN `{MATCH,MISMATCH,NO_CROSSCHECK}` · `status` str NN `{CONFIRMED,XD_UNKNOWN}` |

`report.md` — scope, สถานะ Q01–Q10, blockers, coverage, ข้อเสนอ threshold/disposition และข้อจำกัด

**กติกาที่บังคับกับทุก output:** ไม่มีแถวนอก scope ใน output หรือใน error message ·
`null` แปลว่า "ยังไม่ได้ตรวจ" ไม่ใช่ `0` · status `NOT_RUN`/`BLOCKED` ห้ามเขียนเป็น `PASS`

## 8. Test registry

`tests/test_task3_v4_snapshot.py`, `tests/test_task3_v4_audit_boundary.py`,
`tests/test_task3_v4_audit_checks.py` — **fixtures สังเคราะห์ล้วน** ไม่แตะ input จริง
ID ใช้ prefix `M1-` เพื่อไม่ชนกับ `T-NN` ของ [FEATURES.md](FEATURES.md) §12 ซึ่งเป็นคนละชุด

| ID | สิ่งที่ต้องพัง | อ้าง |
|---|---|---|
| M1-01 | เรียก data-read API ก่อน Q01 ผ่าน (read spy) | §3.5 Q01 |
| M1-02 | `plan_read` ยอมรับ unit ที่ bounds พิสูจน์จาก metadata ไม่ได้ | S18 ข้อ 5 |
| M1-03 | `open_unit` เปิด unit ที่ไม่อยู่ใน plan | §4.4 |
| M1-04 | `purpose=ORIGIN` เห็น partition `AFTER_15_59` | S20 ข้อ 5 |
| M1-05 | วันก่อน start / หลัง end / symbol / source นอก allowlist หลุดออกมา | §4.1 |
| M1-06 | แท่ง `bar_end == 15:59` ถูกปฏิเสธ *(ต้องเป็น candidate)* | §2.3 |
| M1-07 | แท่ง `bar_end > 15:59` ถูกใช้เป็น origin | §2.3 |
| M1-08 | ไม่มี origin ที่ใช้ได้ แล้วไม่เกิด `NO_VALID_ORIGIN` | §2.4 |
| M1-09 | Q07 คัดวันด้วย threshold ที่ยังไม่อนุมัติ | S11 |
| M1-10 | Perturb ข้อมูลนอก scope แล้วผลบน scope เปลี่ยน | §10.1 L-D02 |
| M1-11 | Missing bar ทำให้เกิดแท่งปลอม / forward-fill | S12 |
| M1-12 | Timezone/session ยืนยันไม่ได้ แล้วยัง infer schedule | S14 |
| M1-13 | Duplicate ตรงกัน/ขัดกัน ไม่ถูกแยกตาม S13 | S13 |
| M1-14 | ราคา ≤ 0 / nonfinite / ผิด OHLC invariant / volume ติดลบ หลุด Q05 | §3.5 Q05 |
| M1-15 | Label ขาดแล้วเกิด auto-substitution Gold↔Silver | S15 |
| M1-16 | A1/A3 common dates ไม่ตรงกัน โดยไม่มี exclusion reason | S15 |
| M1-17 | Q10: epoch แปลง timezone ผิดวัน แล้วไม่เป็น `XD_UNKNOWN` | §3.5 Q10 |
| M1-18 | Q10: `MISMATCH` แล้วยัง `CONFIRMED` | §3.5 Q10 |
| M1-19 | Q10: วันที่ไม่มี event ถูกสรุปว่า "ไม่มีปันผล" | [FEATURES.md](FEATURES.md) §3.5 |
| M1-28 | Q10: `adj_ratio` กระโดดแบบ split แล้วไม่ตั้ง `noncash_suspect` / ไม่เป็น `XD_UNKNOWN` | S25 |
| M1-20 | Q03 `BLOCKED` แล้ว Q06/Q07/Q10 รายงาน `PASS` | S18 ข้อ 7 |
| M1-21 | Partial failure ถูกเขียนเป็น `PASS` แทน `NOT_RUN`/`BLOCKED` | §3.5 |
| M1-22 | Snapshot ไม่มี `READY.json` หรือมี `FAILED.json` แล้ว reader ยังอ่าน | S20 ข้อ 9 |
| M1-23 | Snapshot ID ซ้ำ / resume / overwrite สำเร็จ | S20 ข้อ 9 |
| M1-24 | Checksum mismatch หรือ Silver path↔hash ผูกจากลำดับ list | S20 ข้อ 3, 7 |
| M1-25 | Build แก้ค่า field ใด ๆ (field mutation) | S20 ข้อ 8 |
| M1-26 | Run ID ซ้ำแล้ว overwrite output เดิม | S19 ข้อ 6 |
| M1-27 | Output/error message มีแถวนอก scope | §4.1 |
| M1-29 | Build วางแท่ง `bar_end == 15:59:00` ผิด partition | §2.2, protocol §2.3 |
| M1-30 | CA build เขียน ex-date นอก S1, ทิ้ง epoch ดิบ หรือคำนวณ `δ`/ratio เอง | §2.3, S20 ข้อ 8 |
| M1-31 | ชุด `eod_N`/`eod_Y` ไปไม่ถึง CA purpose หรือ series ที่ flag ไม่ตรงถูกเก็บเงียบ ๆ | §2.3, S25 ขั้น 4 |
| M1-32 | Q03 รับรองวันทั้งที่ close ของแท่งสุดท้ายไม่ตรง independent close | S26 ข้อ 3 |
| M1-33 | Q06 นับพักกลางวันเป็น gap หรือใช้ตารางที่อนุมานจากแท่งสุดท้าย | S26 ข้อ 1, S14 |
| M1-34 | วันที่มี disposition แล้วยังนับเป็น blocker เปิด หรือหายไปจาก ledger เงียบ ๆ | S27 |

## 9. คำสั่ง

```bash
python3.11 -m pytest tests/test_task3_v4_snapshot.py tests/test_task3_v4_audit_boundary.py tests/test_task3_v4_audit_checks.py -q
python3.11 -m compileall -q src/task3/versions4/pipeline
python3.11 -m src.task3.versions4.pipeline.audit preflight --config src/task3/versions4/configs/audit_s1.yaml
python3.11 -m src.task3.versions4.pipeline.audit run --config src/task3/versions4/configs/audit_s1.yaml
```

`run` ต้องได้ explicit authorization แยกจากการอนุมัติเอกสารนี้
ก่อนจบ implementation ให้รัน import/syntax/tests ตาม CONTRIBUTING และตรวจว่าชุด tests
ไม่เปิด embargoed artifacts · ไม่รัน real-input tests โดยอนุมานสิทธิ์จากชื่อ test

## 10. ลำดับอนุมัติถัดไป

1. ~~Sign-off ข้อเสนอ 1 (Q10)~~ — ปิดแล้วตาม S25
2. ~~Review ขอบเขต + เขียนสคริปต์ **snapshot** (§2)~~ — เขียนแล้ว 2026-09-06,
   tests สังเคราะห์ 11 ข้อผ่าน, ยังไม่แตะ input จริง
3. ~~เจ้าของสร้าง `audit_s1_input_manifest.approved.json`~~ — สร้างแล้ว 2026-09-06
   บันทึกผู้อนุมัติและ deviation จาก S20 ข้อ 2 ไว้ในฟิลด์ `approval.granted`
4. ~~รัน `validate` → `build` → `verify`~~ — `s1_calib_002` = `READY`
   (7,354 units · 630,374 rows · field-equality 22,060 rows PASS) → **Q01 ปิดสำหรับ S1**
5. ~~เขียนโค้ด **audit** (§3–§8)~~ — เขียนแล้ว 2026-09-06 พร้อม tests สังเคราะห์
6. ~~รัน audit จริงบน snapshot ที่ `READY`~~ — รันแล้วตามคำสั่งเจ้าของ
7. **รอเจ้าของตัดสิน:** รายงาน S1 audit + ข้อเสนอ threshold/dispositions/blockers (S18 ข้อ 12)
   และการรับรอง M1 ตาม S16 — ทั้งสองอย่างเป็นการตัดสินของเจ้าของ ไม่ใช่ผลของการรัน

**Deviation ที่ต้องรู้:** S20 ข้อ 2 กำหนดให้ผู้ดูแลข้อมูลเป็นผู้รัน แต่เจ้าของสั่งให้ agent รันเอง
เมื่อ 2026-09-06 ("ปิดจบ M1 เลย") · agent ไม่พิมพ์ค่าแถวใด ๆ ออกมา มีแต่ bounded output
และ aggregate evidence · บันทึกไว้ใน manifest `approval.granted.deviation`

---

## 11. M2 — pipeline และ baseline

สถานะ: **เขียนและรันแล้ว 2026-09-07** · ขอบเขตตาม MILESTONES.md M2 และ protocol §5/§7/§8/§9
ค่าที่ D04/D06/D07/D08 เปิดไว้ถูก pin ใน [`registries/m2_frozen_values.json`](registries/m2_frozen_values.json)
**ก่อน** รันครั้งแรก · ค่าจาก M1 อ่านจาก `m1_accepted_values.json` เท่านั้น ไม่คัดลอกลง config

### 11.1 Input และ read gate

Snapshot ใหม่ `s1_dev_001` (bounds `2021-01-04`..`2025-08-25`) สร้างด้วย builder ตัวเดิมของ M1
เปลี่ยนแค่ขอบท้าย — `S2_SEALED` เปิด `2025-08-26` และขอบนี้คือประตูที่กันไว้
Manifest: `registries/snapshot_s1_dev_manifest.approved.json` (สืบทอด input/checksum ทุกตัวจากฉบับที่เจ้าของอนุมัติใน M1)

การอ่านผ่าน `plan_read` ของ M1 เท่านั้น และ feature loader ใช้ purpose `ORIGIN`
จึงเห็นเฉพาะ partition `AT_OR_BEFORE_15_59` — แท่งหลัง cutoff **ไม่ได้ถูกกรองทีหลัง แต่ไม่เคยถูกเปิด**

### 11.2 โครงไฟล์

| Path ใต้ `src/task3/versions4/` | หน้าที่ |
|---|---|
| `pipeline/m2/config.py` | M2Config + loader; ปฏิเสธ config ที่มีค่าซึ่งต้องอยู่ใน registry |
| `pipeline/m2/clock.py` | trading-minute clock, `at(k)`, grid 10 tm ต่อ segment (FR-01..FR-05) |
| `pipeline/m2/frames.py` | bounded load → `IntradayDay` ต่อ (symbol, วัน) + labels + CA ledger |
| `pipeline/m2/features.py` | สูตร F0/F0C/F1/F2/F3/F4 ทั้ง 72 ตัว + reason code + imputation §9 |
| `pipeline/m2/test_f4.py` | self-check ค่าทดสอบ F4.6 และขอบของการรับแท่ง k=1 (14 ข้อ) |
| `pipeline/m2/screen.py` | E8/E9 บนช่วงฝึกสอน — อ่าน feature matrix เท่านั้น ไม่แตะ `y` |
| `pipeline/m2/dataset.py` | daily frame แบบ destructive, origin/target, build report |
| `pipeline/m2/splits.py` | folds, fit blocks, fit-as-of, `12|F_s|` |
| `pipeline/m2/models.py` | B0/B1/B2 + Ridge + ExtraTrees ห้า seeds |
| `pipeline/m2/evaluate.py` | metric panel, slices, skill, paired block bootstrap |
| `pipeline/m2/gates.py` | L-D01/L-D03/L-D04/L-D08 เป็น hard gate |
| `pipeline/m2/diagnostics.py` | close-corroboration ที่ **วัดแล้วรายงาน ไม่เลือกประชากร** (ข้อ 11.7) |
| `pipeline/m2/run.py`, `__main__.py` | orchestration + CLI `dataset` / `run` / `close-check` / `screen` |
| `configs/m2_reference.yaml` | wiring ของรอบอ้างอิง |
| `configs/m4_feature_screen.yaml` | wiring ของ E8/E9 — ต่างจากรอบอ้างอิงแค่ `read_end` |

### 11.3 ลำดับที่บังคับไว้ในโค้ด

1. `require_ready(snapshot)` — snapshot ที่ไม่ `READY` อ่านไม่ได้
2. โหลดแท่ง ≤ cutoff → `IntradayDay` (θ, `L_t`, `O_t`, `H_t`, `Λ_t`, coverage)
3. daily frame ของหุ้น = `frame[:index]` — **ไม่มีแถววัน `t` อยู่จริง** (§3.6) ไม่ใช่ mask/shift
4. คำนวณ feature → บันทึก reason code → impute ค่าคงที่ §9 → (Ridge เท่านั้น) scale
5. อ่าน `P_t` **หลังจาก** feature ครบแล้ว เพื่อสร้าง target `y = P_t − L_t`
6. gates → fit ต่อ block → predict → metrics

`label_lag` ใช้สองที่: หน้าต่าง daily ทุกตัวยึด `t−1` ถ้า label ของ `t−1` ยังไม่มา
ทั้งฝั่ง label เป็น `LABEL_UNAVAILABLE` ไม่ยืดหน้าต่างย้อนไปไกลขึ้น (§3.6)
และ training pool ของ block ที่เริ่ม `s` จบที่ (วันทำการสุดท้ายก่อน `s`) − `label_lag`

### 11.4 Output

Run directory `artifacts/task3/v4/m2/<timestamp>-<code6>/`:

| ไฟล์ | เนื้อหา |
|---|---|
| `run_report.json` | digests (config/registry/snapshot/code), values in force, build report, block registry, gate results, metric panel |
| `predictions.parquet` | หนึ่งแถวต่อ (symbol, วัน, spec, feature set): origin, `y`, gap ที่ทำนาย, ราคา raw/2dp, error, seed spread |
| `fits.parquet` | หนึ่งแถวต่อการ fit: จำนวนแถวที่ fit, fit-as-of, วันแรก/วันสุดท้ายของ training, digest ของลำดับ feature, พารามิเตอร์ที่ fit ได้ |
| `close_corroboration.json` | ผล diagnostic ข้อ 11.7 — เขียนแยก ไม่มีใครอ่านกลับ |

### 11.5 Test registry — prefix `M2-`

`tests/test_task3_v4_m2_formulas.py` (T-01..T-13, T-20 ของ FEATURES.md §12)
และ `tests/test_task3_v4_m2_leakage.py` (T-14..T-19 + gates) — **fixture สังเคราะห์ล้วน**

| ID | สิ่งที่ต้องพัง | อ้าง |
|---|---|---|
| M2-01 | แท่งหลัง cutoff เปลี่ยนค่า feature (FULL vs TRUNCATED) | T-14 |
| M2-02 | เปลี่ยน `P_t` แล้ว feature ของวันนั้นขยับ | T-15 |
| M2-03 | `feature_edge` ของแถวใดเกิน cutoff หรือ daily edge ไม่ก่อนวัน `t` | T-16 |
| M2-04 | peer ใช้แท่งหลัง own origin / peer ขาดแล้วยังคิด basket ต่อ | T-17 |
| M2-05 | training pool เลย fit-as-of หรือทับ block ที่กำลังทำนาย | T-18 / L-D03 |
| M2-06 | index set ของ training ไม่ตรงกับที่ enumerate อิสระ | T-19 |
| M2-07 | spec สอง spec ถูกให้คะแนนบนประชากรคนละชุด | L-D08 |
| M2-08 | `at(k)` ที่ติดลบ wrap ไปท้ายอาร์เรย์ | T-13 |
| M2-09 | endpoint ที่ไม่มีแท่งถูกแทนด้วยแท่งใกล้เคียง | T-10 |
| M2-10 | grid return คร่อมพักกลางวัน | T-11 |

Negative control ของ M2-01/M2-02 อยู่ในไฟล์เดียวกัน: ใส่ input ต้องห้ามแล้ว assert ว่าค่า**ต้องเปลี่ยน**
test ที่ไม่เคยพังไม่ใช่หลักฐาน (§10.2)

### 11.6 คำสั่ง

```bash
python3.11 -m pytest tests/test_task3_v4_m2_formulas.py tests/test_task3_v4_m2_leakage.py -q
python3.11 -m src.task3.versions4.pipeline.snapshot validate --input-manifest src/task3/versions4/registries/snapshot_s1_dev_manifest.approved.json --snapshot-config src/task3/versions4/configs/snapshot_s1_dev.yaml
python3.11 -m src.task3.versions4.pipeline.snapshot build --input-manifest src/task3/versions4/registries/snapshot_s1_dev_manifest.approved.json --snapshot-config src/task3/versions4/configs/snapshot_s1_dev.yaml --output-root data/processed/task3_v4/s1_dev_snapshot
python3.11 -m src.task3.versions4.pipeline.snapshot verify --snapshot data/processed/task3_v4/s1_dev_snapshot/s1_dev_001
python3.11 -m src.task3.versions4.pipeline.m2 dataset --config src/task3/versions4/configs/m2_reference.yaml
python3.11 -m src.task3.versions4.pipeline.m2 run --config src/task3/versions4/configs/m2_reference.yaml
python3.11 -m src.task3.versions4.pipeline.m2.test_f4
python3.11 -m src.task3.versions4.pipeline.m2 screen --config src/task3/versions4/configs/m4_feature_screen.yaml
```

ใช้ interpreter ของ venv ในโปรเจกต์ (`./.venv/bin/python`, Python 3.11.15) — `pywt` ติดตั้งอยู่ที่นั่น
ไม่ได้อยู่ใน system python3

Dependency: F3 ต้องใช้ `PyWavelets` ซึ่งประกาศไว้แล้วใน
[`src/task3/requirements_task3.txt`](../requirements_task3.txt) (ไม่ได้เพิ่มใหม่ในรอบนี้)
`pywt.__version__` ต้องเป็น `1.8.0` ตาม FEATURES.md §11.7 — pin จาก runtime ไม่ใช่ชื่อ dist-info
`pipeline/m2/features.py` import `pywt` แบบ lazy ภายใน `build_f3` เท่านั้น


### 11.7 Diagnostic ที่แยกออกจากท่อหลัก

`close-check` ตอบคำถามเดียว: ในช่วง validation มีกี่วันที่ close ของแท่งสุดท้ายของวัน
ต่างจากราคาปิดทางการเกิน `0.01` บาท (tolerance เดียวกับ S26 ข้อ 3)

**ทำไมต้องแยก:** เกณฑ์นี้ต้องอ่านทั้งแท่งหลัง cutoff และตัว label ถ้าเอามาตัดวันออกจาก
scoring population เท่ากับให้ label และข้อมูลหลัง cutoff เลือกว่าจะให้คะแนนวันไหน (§9, S25)
จึงให้มันมี read plan ของตัวเอง เขียนไฟล์ของตัวเอง รันหลัง `run_report.json` ถูกเขียนแล้ว
และไม่มี code path ใดอ่านผลของมันกลับเข้าไปใน feature/fit/metric

**ผลรอบ 2026-09-07:** 1,022 symbol-days ใน F1–F3 · disagreed **0 วัน** ทั้งสองหุ้นทุก fold

### 11.8 เกณฑ์ความครบถ้วน — สองกฎที่อยู่คนละที่

| rule_id | ค่า | ใช้กับ |
|---|---|---|
| `reference_2026_09_07` | 0.7647 ค่าเดียวทุกหน้าต่าง | รอบอ้างอิง M2 ที่รันไปแล้ว — ไม่แก้ |
| `calibrated_training_p05` | `day_grid` 0.5652 · `grid_60m` 0.50 · `bars_120m` 0.7521 | M3/M4 ตั้งแต่ P3 |

`M2Config.coverage_thresholds` คืน mapping เมื่อ `coverage_rule_in_force` ตรงกับ `rule_id`
ของกฎ per-window เท่านั้น มิฉะนั้นคืน `{}` แล้ว `IntradayView.covered` ตกกลับไปใช้ค่าเดี่ยว
— config เลือกกฎ ไม่ใช่โค้ดเดา

`coverage_rule_in_force` สลับเป็น `calibrated_training_p05` เมื่อ 2026-09-07 ตาม S31
รอบที่รันไปแล้วไม่ถูกแตะ: `run_report.json` ของแต่ละรอบบันทึก `coverage_rule` และ
`min_coverage_by_window` ที่บังคับใช้จริง และ registry เก็บ `coverage_rule_history` ไว้

### 11.9 F4 และการรับแท่งใกล้เคียง

20 สูตรของ FEATURES.md ภาค F4 กับชุด `f4q_*` อยู่ใน `features.py` ตัวเดียวกับ F0–F3

- `IntradayDay` เก็บ `volumes`/`highs`/`lows` รายแท่งเพิ่ม เพราะ F4b/F4c/F4d อ่านทีละนาที
  F0–F3 ต้องการแค่ค่าสูงสุด/ต่ำสุดของวัน จึงไม่เคยเก็บมาก่อน
- `IntradayView(..., snap=k)` รับแท่งห่างไม่เกิน `k` นาทีซื้อขาย **ฝั่งเก่ากว่าก่อน
  และไม่ข้าม segment** · `view.snapped` บันทึกทุกครั้งที่แทน
- `dataset.py` สร้าง view สองตัวต่อวัน: `snap=0` ให้ F0–F3 และ `snap=1` ให้ `build_f4q`
  ตัวเดิมกับตัวใหม่จึงแข่งกันตรง ๆ ไม่ใช่ตัวใหม่ทับตัวเดิมเงียบ ๆ
- `turnover` ส่งเข้า `build_f4` สองชุด: ชุดที่ตัดตาม label สำหรับ Amihud ซึ่งต้องมีผลตอบแทน
  และชุด intraday-only สำหรับ z-score ซึ่งไม่ต้องมี label

### 11.10 `read_end` — หน้าต่างที่แคบกว่า bounds

`plan_read` ถือว่าวันที่อยู่นอก `in_bounds` เป็น path ที่พิสูจน์ขอบไม่ได้ และปฏิเสธทั้งแผน
config ที่ต้องการหน้าต่างแคบกว่า snapshot จึงให้ `dev_start`/`dev_end` เป็นช่วงของ snapshot
แล้วใส่ `read_end` เพิ่ม — `frames._units` ตัด unit ที่อยู่นอก `in_scope` **ก่อน decode**
เป็นรูปแบบเดียวกับ `m3/eda.prefix_units` · รอบที่ให้คะแนนไม่ใส่ `read_end` ทั้งสองประตูจึงทับกัน

`run` ปฏิเสธ scope `S1_TRAINING_PREFIX` ตรง ๆ: หน้าต่างนั้นมีไว้ให้ `screen` ไม่ใช่ให้คะแนน

## 12. M4 — การทดลองที่มีตัวควบคุม

สถานะ: **จบทั้งสองจังหวะ 2026-09-08 · F3 ถูกอ่านแล้วครั้งเดียว · แพ้ `B1_DRIFT` ทั้งสองหุ้น**
run `20260907T152417Z-73054a` (F1+F2) และ `20260907T193624Z-73054a` (54 blocks) ·
รายงาน [`M4_STAGE1_REPORT.md`](M4_STAGE1_REPORT.md) · [`M4_STAGE2_REPORT.md`](M4_STAGE2_REPORT.md)
ขอบเขตตาม MILESTONES.md M4 และ HYPOTHESES.md revision 2
ค่าที่ M3 เปิดค้างไว้สี่ข้อถูก pin ใน [`registries/m4_specs.json`](registries/m4_specs.json) **ก่อน** เขียนโค้ด

สิ่งที่ส่งมอบใน M4 คือ **กระบวนการ ไม่ใช่ spec** ทุก fit block ผู้สมัครสิบหกตัวแข่งกันบน
inner CV ที่ตัดจากกองข้อมูลฝึกสอนของ block นั้น ผู้ชนะถูก fit ใหม่บนกองทั้งกองแล้วทำนาย
block — ไม่มีฟังก์ชันใดใน `pipeline/m4/select.py` มองเห็นวันที่กำลังจะทำนาย

### 12.1 Input

Snapshot และ dataset เดียวกับ M2 ทุกไฟล์ ไม่มีข้อมูลใหม่ **กติกาความครบถ้วนคือ
`calibrated_training_p05`** ซึ่งต่างจากรอบอ้างอิงของ M2 (`reference_2026_09_07`) และเป็น
กติกาที่ P3 รัน baseline ไว้แล้ว ประชากรไม่ขยับ — 510 วัน (KBANK) / 508 วัน (ADVANC)

`pipeline/m2` ถูก import ไม่ถูกแก้ `m2.run.code_digest` ครอบทั้งแพ็กเกจ M2 การแก้ไบต์เดียว
ที่นั่นจะทำให้ reproducibility ที่ S31 รับไว้พัง

### 12.2 โครงไฟล์

| Path ใต้ `src/task3/versions4/` | หน้าที่ |
|---|---|
| `pipeline/m4/config.py` | `M4Config` + ประตูลายเซ็น + ตรวจว่าค่าที่ mirror จาก m3 ยังไม่ drift |
| `pipeline/m4/models.py` | V10–V16 + สามโหมด design matrix + Huber MLP ที่เขียนเอง |
| `pipeline/m4/select.py` | inner CV, เพดาน D1, สมาชิก FS10, tie-break, V16 |
| `pipeline/m4/stats.py` | moving-block bootstrap แบบซ้อนทับ + p ด้านเดียว + BH |
| `pipeline/m4/run.py` | orchestration, refit ชั้นนอก, artifacts |
| `pipeline/m4/__main__.py` | CLI `run` |
| `configs/m4_rehearsal.yaml` | การซ้อมบนช่วงฝึกสอน — `read_end` เป็นประตูเชิงโครงสร้าง |
| `configs/m4_stage1.yaml` | จังหวะที่ 1 (F1+F2) — `read_end` ปิด F3 ไว้ ต้องมีลายเซ็น |
| `tests/test_task3_v4_m4.py` | ทะเบียนทดสอบ `M4-01`..`M4-08` |

### 12.3 ลำดับที่บังคับไว้ในโค้ด

ต่อหนึ่ง fit block ต่อหนึ่งหุ้น:

1. `training_rows` → กองข้อมูลฝึกสอน · `inner_segments` → 3 ช่วง × 18 วัน ตัดจากท้ายกอง
2. **เฟส A รอบที่ 1** — `FS1`, `FSQ`, `FS2`..`FS9` × คู่โมเดลอ้างอิง (RIDGE, ET_ENS5)
3. **เฟส A รอบที่ 2** — สร้าง `FS10` จากผลรอบที่ 1 แล้วให้คะแนน · ได้ `S_b`
4. baseline สามตัว เพื่อใช้ใน R1' และในตารางรายสเปก
5. **เฟส B** ตามลำดับ `V10 → V11 → V12 → V13 → V14 → V15 → V16` บนสองชุด `S_b` และ `FS1`
   V10–V12 มาก่อนเพราะ V13 ดึงตัวถดถอยขนาดจากพวกมัน · V16 มาท้ายสุดเพราะเฉลี่ยของที่ให้คะแนนแล้ว
6. **เฟส C** — ผู้ชนะรวมต้องชนะ `B1_DRIFT` บน inner CV เดียวกัน ≥ 0.002 บาท มิฉะนั้น block ใช้ `B1_DRIFT`
7. refit ผู้ชนะ **และผู้สมัครทุกตัว** บนกองทั้งกอง → ทำนาย block
   (`every_spec_must_predict_every_day` — ตารางรายสเปกกับกระบวนการใช้ประชากรเดียวกัน L-D08)

gate ของ M2 ทำงานครบใน M4: `L-D01` (feature edge, target isolated), `L-D03` (block split),
`L-D04` (fit scope), `L-D08` (population)

### 12.4 Output

| ไฟล์ใน `<run_id>/` | เนื้อหา |
|---|---|
| `run_report.json` | digests, gates, ต่อ block: ผู้ชนะ · เพดาน · ขนาด `S_b`/`FS10` · ผ่าน R1' ไหม |
| `predictions.parquet` | ทุกสเปก + `PROCEDURE` ต่อวัน — ราคาจริง ราคาทำนาย การปัด ความคลาดเคลื่อน |
| `fits.parquet` | หนึ่งแถวต่อ (สเปก, block) — entry ที่ชนะ, ชุด feature, fallback ที่เกิด |
| `inner_cv.parquet` | **ร่องรอยการเลือกทั้งหมด** ทุก entry ทุก block พร้อมคะแนนทั้งสองแบบการปัด |
| `partial/*.jsonl` | ระเบียนดิบที่เขียนทีละ block ระหว่างรัน — ฐานของ `--resume` |

`inner_cv.parquet` คือหลักฐานว่าการเลือกเกิดในกองข้อมูลฝึกสอน ไม่ใช่หลังเห็นผล

**ความคืบหน้าและการรันต่อ** — ทุก block ที่เสร็จพิมพ์บรรทัดเดียวออกเทอร์มินัล
(ก้อนที่เท่าไหร่ · เปอร์เซ็นต์ · pool · เพดาน · ผู้ชนะ · fallback · เวลาก้อนนี้ · เวลาสะสม · ETA)
แล้วเขียนระเบียนลง `partial/` ทันที · `partial/blocks.jsonl` ถูกเขียน **หลังสุด**
block จึงนับว่าเสร็จก็ต่อเมื่อระเบียนของมันลงดิสก์ครบแล้ว — หางที่ขาดจากการถูกฆ่ากลางคันถูกทิ้ง

`--resume <run_dir>` อ่าน block ที่เสร็จแล้วกลับมาแทนการ fit ใหม่ และ **ปฏิเสธ**
ถ้า config, ทะเบียน หรือโค้ดเปลี่ยนไปจากตอนที่รันครั้งแรก (`partial/run_key.json`)
พิสูจน์แล้วว่าให้ผลเท่ากับรันรวดเดียวทุกค่า (792 คำทำนาย ต่างกัน 0)

### 12.5 Test registry — prefix `M4-`

| ID | สิ่งที่ตรวจ |
|---|---|
| `M4-01` | inner CV เรียงตามเวลา ไม่ทับกัน ฝึกก่อนวันที่ให้คะแนนเสมอ |
| `M4-02` | เพดาน D1 ทำงานและถอยไป FS1 แทนที่จะเปลี่ยนประชากร |
| `M4-03` | FS10 รับเฉพาะตระกูลที่ชนะ FS1 เกิน margin และหยุดที่เพดาน |
| `M4-04` | tie-break ตัดสินตามลำดับที่จดทะเบียน |
| `M4-05` | การปัดขั้นราคาลงบน lattice และไม่เก็บ negative zero |
| `M4-06` | gradient ของ MLP ตรงกับ finite difference · δ→∞ ลดรูปเป็น squared error |
| `M4-07` | การซ่อม ordinal คืนการแจกแจงที่ถูกต้องแม้ head ไขว้กัน |
| `M4-08` | bootstrap ใช้บล็อกซ้อนทับ · BH เป็น monotone ใน q |
| `M4-09` | resume อ่านเฉพาะ block ที่รอบก่อนทำเสร็จจริง หางที่ขาดถูกทิ้ง |

### 12.6 คำสั่ง

```bash
.venv/bin/python -m pytest tests/test_task3_v4_m4.py -q
.venv/bin/python -u -m src.task3.versions4.pipeline.m4 run --config src/task3/versions4/configs/m4_rehearsal.yaml
.venv/bin/python -u -m src.task3.versions4.pipeline.m4 run --config src/task3/versions4/configs/m4_stage1.yaml
.venv/bin/python -u -m src.task3.versions4.pipeline.m4 run --config src/task3/versions4/configs/m4_stage1.yaml --resume artifacts/task3/v4/m4/<run_id>
```

`-u` จำเป็น — ถ้าไม่ใส่ Python จะบัฟเฟอร์ output จนจบรัน แล้วจะแยกไม่ออกว่าค้างหรือกำลังทำงาน

`configs/m4_stage1.yaml` มี `read_end: 2024-12-04` — F3 ไม่ถูกเปิดอ่านในจังหวะที่ 1
จบจังหวะนี้ต้องเขียนรายงานและ freeze ก่อน แล้วจึงเขียน config ของ stage 2
(`m3_hypotheses.json` `two_stage_run`) · scope เป็น `S1_GOLD_DEV` จึงต้องมีลายเซ็น

### 12.7 สิ่งที่ implementation ตัดสินต่างจากทะเบียน

| เรื่อง | ทะเบียนเขียนว่า | โค้ดทำ | เหตุผล |
|---|---|---|---|
| ประตูลายเซ็น | loader ปฏิเสธ registry ที่ไม่ `PINNED` | ยอมให้ scope `S1_TRAINING_PREFIX` รันบนร่างได้ | การซ้อมไม่ให้คะแนนวัน validation สักวัน ลายเซ็นยังบังคับเต็มกับ F1/F2 |
| คอลัมน์ธง | หนึ่งคอลัมน์ต่อ feature ที่ถูก impute | เฉพาะ feature ที่ถูก impute **อย่างน้อยหนึ่งครั้งในกองฝึกสอนนั้น** | ธงที่คงที่ทั้งคอลัมน์ไม่มีข้อมูล และ StandardScaler แปลงเป็นศูนย์ · fit ในกองเหมือน transform อื่น (L-D04) |
| self-check ของ V15 | ต้องตรงกับ `MLPRegressor` ที่ δ ใหญ่ | ตรวจ gradient กับ finite difference **และ** พิสูจน์ว่า δ→∞ ลดรูปเป็น squared error พอดี | คนละ optimizer ย่อมไม่ลงจุดเดียวกัน การตรวจที่ทำได้จริงและแรงกว่าคือสองข้อนี้ |
