# Task 3 v3 Pipeline

package นี้เป็นแกน execution ของ `task3-v3` ตั้งแต่ตรวจ runtime, โหลด config และข้อมูลแบบ
point-in-time, สร้าง sample, ตรวจ leakage ไปจนถึงเขียน artifact ที่มี SHA-256 sidecar

กฎเชิงวิทยาศาสตร์อยู่ใน [`../docs/`](../docs/) ส่วน README นี้อธิบายว่า implementation
ปัจจุบันเดินผ่านไฟล์ใด เรียก function ใด และส่งข้อมูลต่อกันอย่างไร

## สถานะ stage

| Stage | สถานะ | Entry implementation | ผลลัพธ์หลัก |
|---|---|---|---|
| `build` | ใช้งานได้ | [`stages/build.py`](stages/build.py) | sample, feature audit frame, build report, manifest |
| `audit` | ใช้งานได้ | [`stages/audit.py`](stages/audit.py) | gate report และ manifest ที่ผูกกับ parent build |
| `develop` | ใช้งานได้ | [`stages/develop.py`](stages/develop.py) | prediction, row score, metric/inference และ fitted artifact |
| `confirm-predict` | ยังไม่ implement | รอ M10 | locked S2 prediction |
| `confirm-score` | ยังไม่ implement | รอ M10 | S2 score และ confirmation report |
| `deploy-predict` | ยังไม่ implement | รอ M10 | blind daily prediction |

`cli.py` รู้จักชื่อ stage ทั้งหมดตาม protocol แต่จะปฏิเสธ stage M10 ที่ยังไม่ implement ด้วย
`ContractError`

## Entry flow

```text
python -m src.task3.versions3.pipeline <stage> ...
  |
  +-- pipeline/__main__.py
        |
        +-- cli.main()
              |
              +-- runtime.enforce()       ตรวจ Python/runtime ก่อน import pandas/BLAS
              +-- build_parser()          parse stage และ arguments
              +-- _dispatch()
                    |
                    +-- build  -> stages.build.run()
                    +-- audit   -> _dispatch_audit() -> stages.audit.run()
                    +-- develop -> _dispatch_develop() -> stages.develop.run()
                    +-- stage M10 -> ContractError จนกว่า module จะถูก implement
```

เหตุผลที่ `runtime.enforce()` มาก่อน import module ของ stage คือ thread-count environment
variables ต้องถูกตรึงก่อน backend เชิงตัวเลขถูกโหลด

## หน้าที่ของไฟล์ระดับ package

| ไฟล์ | หน้าที่ | ผู้เรียกหรือผู้ใช้หลัก |
|---|---|---|
| `__init__.py` | ประกาศ `TASK_ID` และ `PROTOCOL_VERSION` | config, seed และ module อื่นทั้ง package |
| `__main__.py` | ทำให้ package รันด้วย `python -m` ได้ | Python module runner |
| `cli.py` | parse argument, ตรวจ argument เฉพาะ stage, dispatch และแปลง error เป็น JSON/exit code | `__main__.py` |
| `runtime.py` | ตรึง timezone, locale, dtype, `n_jobs`, Python version และสร้าง runtime fingerprint | CLI และ manifest |
| `errors.py` | exception taxonomy แบบ fail closed พร้อม incident fields และ exit code | ทุก layer |
| `config.py` | โหลดและ validate frozen YAML เป็น `FrozenConfig` immutable รวมถึงห้ามย้ายกฎวิทยาศาสตร์มาไว้ใน config | stage ทั้งสอง |
| `contracts.py` | canonical JSON/YAML, SHA-256, pin parsing และ pin verification | config, registry, writer, manifest |
| `paths.py` | หา repo/artifact root, สร้างและ parse `RUN_ID`, ตั้งชื่อ artifact, ป้องกัน overwrite | CLI, stages, writers |
| `seeds.py` | derive deterministic seed จาก symbol/config/variant/block/stage | model fit, bootstrap และ negative control |
| `seal.py` | กำหนด seal boundary และบังคับ read bound ผ่าน `resolve_bound()`/`SealedAccess` | loaders และ stage ที่เปิด seal ในอนาคต |
| `schemas.py` | ประกาศ dtype/column contract ของ frame และ ban list | builders, writers, gates |

package ย่อย:

- [`io/`](io/) รับผิดชอบการอ่าน/เขียนและ registry adapter
- [`build/`](build/) รับผิดชอบ pure sample construction
- [`evaluate/`](evaluate/) รับผิดชอบ fold registry, baseline/candidate fit, row-level scoring,
  metric และ dependent inference
- [`gates/`](gates/) รับผิดชอบ leakage gate และ negative control
- [`govern/`](govern/) รับผิดชอบ manifest และ governance artifact
- [`stages/`](stages/) เป็น orchestration layer ที่รู้จัก path และ `RUN_ID`

## Flow ของ stage `build`

### 1. CLI และ runtime

1. `__main__.py` เรียก `cli.main()`
2. `runtime.enforce()` ตรวจ Python 3.11 และตรึง runtime
3. `cli._dispatch()` ตรวจว่า `build` ไม่มี `--parent-run-id`
4. dispatch ไป `stages.build.run()`

### 2. ตรวจ config, input และ registry

```text
stages/build.py
  +-- config.load_frozen_config()
  |     +-- contracts.load_yaml()
  |     +-- validate protocol/runtime/pointers
  |     +-- canonical config hash
  |
  +-- FrozenConfig.verify_pins()
  |     +-- contracts.verify_pins()       ตรวจ I1-I5 และ registry ที่ pin แล้ว
  |
  +-- registry_handles()
        +-- io.registries.load_split_registry()
        +-- io.registries.load_feature_registry()
        +-- io.registries.load_session_schedule()
        +-- io.registries.load_completeness_policy()
```

ทุก pin ต้องตรงก่อนอ่าน row ของ dataset หาก hash หรือ contract ผิด pipeline จะหยุดทันที

### 3. จอง run directory

`govern.manifest.code_sha256()` hash source code แล้ว `paths.make_run_id()` สร้างชื่อรูปแบบ
`<UTC>-build-<code_hash8>` จากนั้น `paths.create_run_dir()` สร้าง directory แบบ exclusive
ถ้า directory มีอยู่แล้วจะหยุดด้วย `ArtifactExistsError`

### 4. โหลดข้อมูลแบบ bounded

`io.loaders` โหลดข้อมูลโดยบังคับ `max_trade_date` และ push date filter เข้า Parquet scan:

| Input | Loader | ใช้ทำอะไร |
|---|---|---|
| I1/I2 | `load_bars()` | 10-minute bars ของแต่ละ symbol |
| I3 | `load_labels()` | official daily close สำหรับ target |
| I4 | `load_ca_ledger()` | corporate action และ XD state |
| I5 | pin/calendar registry | ตรวจ calendar lineage และ split population |

ค่าเริ่มต้นของ `build` คือ `SEAL_BOUNDARY = 2025-08-25` จึงไม่เปิด row-level data ของ S2

### 5. สร้าง sample ต่อ symbol

`stages.build.run()` เรียก `build.sample.build_sample()` แยก `ADVANC` และ `KBANK`

```text
build_sample()
  |
  +-- features.registry.compose_feature_set()
  |     เลือก feature ตาม registry, symbol scope และ cap
  |
  +-- corporate_actions()
  |     collapse sign echo และเตรียม XD/dividend state
  |
  +-- day_states()
  |     +-- cutoff.day_cutoff()           หา c_t จาก session schedule
  |     +-- cutoff.available_bars()       drop bar หลัง c_t แล้วตรวจ availability
  |     +-- origin.forecast_origin()      หา tau*, L และ L_lag_bars
  |
  +-- daily_series()
  |     เตรียม daily history ที่ใช้สร้าง feature โดยไม่รวมวันอนาคต
  |
  +-- eligible_days()
  |     เลือกวันตาม split registry, exclusion และ max_trade_date
  |
  +-- loop ทีละ trade_date
  |     +-- สร้าง FeatureContext จาก visible bars + history ก่อนวันนั้น
  |     +-- features.registry.build_feature_values()
  |     +-- completeness.completeness_verdict()
  |     +-- assert feature_edge_ts <= c_t
  |     +-- ประกอบ row และ raw feature audit row
  |
  +-- transforms.impute_constants()
  |     เติม missing ด้วยค่าคงที่ที่ protocol อนุญาตและบันทึก mask
  |
  +-- target.join_label()                 join P และสร้าง y = P - L เป็นขั้นสุดท้าย
  +-- schemas.SAMPLE_FRAME.validate()
  +-- _build_report()                     ตรวจ row count เทียบ split registry
```

จุดสำคัญคือ label ถูก join หลัง feature construction เสร็จแล้ว และทุก feature มี
`edge_ts` เพื่อพิสูจน์ว่าไม่ใช้ข้อมูลหลัง cutoff

### 6. เขียน artifact และ manifest

stage รอให้ทุก symbol build สำเร็จก่อนเริ่มเขียน จากนั้นใช้ `io.writers` เขียนแบบ atomic:

```text
artifacts/task3/v3/<BUILD_RUN_ID>/
  +-- sample_ADVANC.parquet(.sha256)
  +-- sample_KBANK.parquet(.sha256)
  +-- features_ADVANC.parquet(.sha256)
  +-- features_KBANK.parquet(.sha256)
  +-- build_report.json(.sha256)
  +-- run_manifest.json(.sha256)
```

- `sample_<symbol>` คือ model-ready frame พร้อม target และ metadata
- `features_<symbol>` คือ raw feature value, per-feature `edge_ts` และ imputation mask สำหรับ audit
- `build_report` เก็บ row count, fallback, imputation และ diagnostics
- `run_manifest` pin config/input/registry/code/runtime/artifact hash และ resolved parameters

## Flow ของ stage `audit`

`audit` รับ `--parent-run-id` ของ build หนึ่ง run และ audit ทุก symbol ใน parent นั้นพร้อมกัน
ห้ามลดเหลือ symbol เดียว และห้ามกำหนด `--max-trade-date` ใหม่

### 1. โหลดและยืนยัน parent

```text
cli._dispatch_audit()
  +-- ตรวจ --parent-run-id
  +-- stages.audit.run()
        +-- parse parent RUN_ID และบังคับ stage = build
        +-- load config + verify pins + load registries
        +-- _read_manifest()
        +-- _read_parent()
              +-- อ่าน sidecar ตาม manifest
              +-- อ่าน sample/features ของทุก symbol
```

ค่า `feature_set` และ `max_trade_date` มาจาก parent manifest เพื่อให้ replay ใช้ parameter
เดียวกับ build ต้นฉบับ

### 2. Gate ที่ตรวจจาก parent artifact ได้ทันที

| Gate/control | implementation | สิ่งที่ตรวจ |
|---|---|---|
| T10-G0 | `leakage.gate_contract()` | manifest, pin, sidecar, schema และ population contract |
| T10-G1 | `leakage.gate_cutoff()` | cutoff, feature edge และ post-cutoff exclusion |
| T10-G3 | `leakage.gate_fit_scope()` | fit scope ของ standardizer/PCA บน 24 fit blocks จริง; M7 มี `gate_m7_fit_scope()` สำหรับ fitted baseline |
| T10-G4 | `leakage.gate_time_split()` | `V1–V8`, chronology และ OOF union 510 วัน; M7 มี `gate_m7_time_split()` สำหรับ prediction จริง |
| T10-G5 | `leakage.gate_target_and_fallback()` | target identity และ fallback contract |
| PS-G3 | `leakage.correlation_audit()` | soft stop หาก feature คล้าย label ผิดปกติ |
| NC1 | `controls.nc1_forbidden_canary()` | forbidden column canary ต้องถูกปฏิเสธ |

### 3. Rebuild, replay และ perturbation

`audit` โหลด bounded source อีกครั้งและเรียก builder ตัวเดียวกับ `build`

```text
original input
  +-- rebuild เหมือนเดิม ----------------> T10-G6 byte reproducibility
  +-- append sealed rows -----------------+
  +-- perturb post-cutoff bars -----------+--> T10-G2 invariance
  +-- delete post-cutoff bars ------------+
  +-- perturb future หลัง as-of -----------> NC2 future perturbation
```

`_replay()` เขียนไฟล์ลง temporary directory ด้วย writer ตัวเดียวกับ stage build แล้วเทียบ
SHA-256 ของ bytes ไม่ได้เทียบเพียงค่าภายใน DataFrame ส่วน `_variant_builds()` สร้าง sample
จาก input ที่เปลี่ยนเฉพาะข้อมูลซึ่งไม่ควรมีผลต่ออดีต

NC3 รายงาน `NOT_APPLICABLE` จนกว่าจะมี provisional champion; เมื่อมีผล shifted-target placebo
ครบ 20 ชุด control จะหยุด selection หากชุดใดผ่าน eligibility · NC4 ไม่รอ dependency แล้ว
(`2026-09-03`) และตรวจจริงสองอย่างที่เคย defer ไว้: wavelet FULL-vs-TRUNCATED equality ของ F3
กับ unadjusted peer-XD diagnostic ของ F2 · ที่ stage `develop` NC4 ยังรายงาน `NOT_APPLICABLE`
เพราะหลักฐานทั้งสองเป็นของ stage `audit` และถูกสืบทอดผ่าน `inherited_phase5`

## M6 fold machinery

`evaluate/folds.py` เป็น pure layer ที่รับ eligible trading dates จาก split registry แล้ว derive
fold/fit-block ตามข้อ 6.3–6.8 โดยไม่อ่านไฟล์เอง Registry builder เป็นผู้ส่งเฉพาะ date-level metadata
เข้าไปและเขียนผลกลับใน split registry ไฟล์เดียวกัน จากนั้น `audit` ใช้ section นี้ตรวจ `T10-G3/G4`
ก่อนมี model fit หรือ metric ใด ๆ

### 4. รายงานผล

`gates.report.build_report()` รวมผล gate, กำหนด blocking verdict และยืนยัน
`metrics_opened: false` จากนั้น stage เขียน

```text
artifacts/task3/v3/<AUDIT_RUN_ID>/
  +-- gate_report.json(.sha256)
  +-- run_manifest.json(.sha256)
```

manifest ของ audit มี `parent_run_id` และ hash ของ parent artifact ถ้า blocking gate ไม่ผ่าน
รายงานหลักฐานจะถูกเขียนก่อน `assert_all_pass()` raise `GateFailure`

## M7 baseline scoring API

baseline callable ที่ใช้สร้าง governed C00–C04 เดิมยังคงเดิม:

```text
govern.ledger.append_access()       -> ValidationPermit
evaluate.runner.run_oof_predictions()
                                      -> 510 predictions + 24 fitted records
evaluate.runner.build_row_scores() -> 510 row-level errors
gates.leakage.gate_m7_*()          -> G3/G4/G5, coverage M7_SCOPE
govern.ledger.append_outcome()      -> append evidence; ไม่ rewrite ACCESS
```

prediction ถูกสร้างก่อน join `y/P`; learned baseline fit เฉพาะ training partition ของแต่ละ block
และ runner จะไม่ทำงานหาก permit ไม่ตรงกับ ledger/config hash

## M8 measurement API

`evaluate.metrics.metric_panel()` คำนวณ point-estimate panel 7 กลุ่มจาก 510 OOF rows โดยไม่
macro-average block/fold; `evaluate.slices.mandatory_slices()` รายงาน complement, empty bucket และ
known limitation ครบ

## M9 candidate และ stage `develop`

`evaluate.models` มี registry `C05–C19` และ estimator factory ตาม protocol; candidate ทุกตัว refit
ใหม่ใน 24 blocks และ learned standardizer/PCA ถูกผูกกับ exact training scope ของ block นั้น
`models.BLOCKED_DEPENDENCIES` ว่างตั้งแต่ `2026-09-03` จึง runnable ทั้ง `C05–C19`; ก่อนหน้านั้น
`C09–C19` ถูกปฏิเสธก่อนแตะ OOF เพราะ F2/F3 ยัง blocked · `C13–C19` ต้องส่ง `--model-variant`
เป็น `H*` ที่ตรึงไว้ต่อ symbol (ADVANC `B`, KBANK `A`) เพราะ registry เก็บ `H*` ไว้เป็น
placeholder ไม่ใช่ค่าคงที่

stage รับ input เป็น passed `AUDIT_RUN_ID`, หนึ่ง symbol, config/variant, actor และ reason แล้วทำงานดังนี้:

```text
audit manifest + gate report + build sample
  -> verify lineage/sidecars/pins
  -> append ACCESS ใน validation ledger
  -> fit/predict 24 blocks -> 510 OOF predictions
  -> M9 G3/G4/G5
  -> join labels เป็น row scores
  -> metric panel + slices
  -> paired stationary bootstrap 10,000 ครั้ง, block 22
  -> DEV_ELIGIBLE / INCONCLUSIVE / NOT_SUPPORTED
  -> write artifacts + append OUTCOME
```

output ต่อ run คือ prediction/row-score/metric/gate report, model + transform อย่างละ 24 ไฟล์ และ
manifest พร้อม hash/seed/resolved params · run หนึ่ง config ยังไม่ใช่การเลือก champion ทั้ง registry;
DM–HLN และ NC3 ทำหลัง provisional champion freeze

## Data และ artifact flow รวม

```text
frozen config
  +-- input pins -----> io/loaders --------+
  +-- registry pins --> io/registries -----+--> build/sample --> build artifacts
  +-- runtime policy -> runtime -----------+                         |
                                                                  parent
                                                                    |
source input -- rebuild/perturb --> gates + controls <---------------+
                                     |
                                     +--> audit artifacts
                                             |
                                             +--> develop -> OOF/model/metric/inference
```

I/O อยู่ที่ `io/` และ `stages/` ส่วน `build/` รับ object ที่เตรียมแล้วและไม่รู้จัก path หรือ
`RUN_ID` ทำให้ gates สามารถเรียก builder ซ้ำด้วย input ที่ perturb ได้

## Error และ immutability contract

| Exit code | ความหมาย |
|---:|---|
| 0 | สำเร็จ |
| 1 | unexpected error |
| 2 | config/hash/schema/runtime contract ผิด |
| 3 | blocking gate ไม่ผ่าน |
| 4 | model config budget เกิน; ใช้ใน stage อนาคต |
| 5 | ledger/permit contract ผิด; `develop` จะหยุดก่อน score |
| 6 | artifact หรือ `RUN_ID` มีอยู่แล้ว |

writer ใช้ temporary file แล้ว `os.replace()` และสร้าง `.sha256` sidecar ทุก artifact
ไม่มี stage ใดได้รับอนุญาตให้ overwrite artifact เดิม

## คำสั่งใช้งาน

รันจาก repository root:

```bash
python -m src.task3.versions3.pipeline build \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml
```

จำกัด build เพื่อ debug เฉพาะ symbol ได้ แต่ audit ของ run นั้นจะตรวจ symbol ทั้งหมดที่ parent
manifest ระบุ:

```bash
python -m src.task3.versions3.pipeline build \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml \
  --symbol ADVANC
```

รัน audit:

```bash
python -m src.task3.versions3.pipeline audit \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml \
  --parent-run-id <BUILD_RUN_ID>
```

รัน candidate หนึ่ง tuple (คำสั่งนี้เขียน ledger และแตะ development OOF จริง):

```bash
python -m src.task3.versions3.pipeline develop \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml \
  --parent-run-id <AUDIT_RUN_ID> \
  --symbol ADVANC \
  --config-id C05 \
  --model-variant A \
  --actor <NAME> \
  --reason "pre-registered C05 development run"
```

คำสั่งนี้ถูกรันจริงแล้วสำหรับ `C05 / ADVANC / A` เป็น run
`20260902T164733Z-develop-8e6b70e7`; G3/G4/G5 ผ่าน แต่ bootstrap CI คร่อมศูนย์จึงมีสถานะ
`INCONCLUSIVE` · ณ `2026-09-03` registry ที่ applicable รันครบแล้ว: KBANK `C00–C19`
20 configs และ ADVANC 18 configs · candidate 28 outcomes เป็น `DEV_ELIGIBLE` 14,
`INCONCLUSIVE` 11 และ `NOT_SUPPORTED` 3 · ทุก run มี 510 OOF rows และ G3/G4/G5 `PASS`
โดย `C09` เป็นต้นไป commit ledger ที่ per-config boundary จริง · ยังไม่เลือก champion ·
ดูตารางผลหลักที่
[`../README.md#ผล-governed-development-c00c19`](../README.md#ผล-governed-development-c00c19)

ดู argument ทั้งหมดด้วย

```bash
python -m src.task3.versions3.pipeline --help
```

## อ่านต่อ

- [`build/README.md`](build/README.md) อธิบาย sample construction และ feature flow
- [`io/README.md`](io/README.md) อธิบาย input boundary, registry และ writer
- [`gates/README.md`](gates/README.md) อธิบาย gate/control แต่ละตัว
- [`stages/README.md`](stages/README.md) อธิบาย orchestration และ parent-child run
- [`govern/README.md`](govern/README.md) อธิบาย manifest และ lineage
