---
version: task3-v3
last_updated: 2026-09-01
purpose: implementation design ของ Phase 5-6 — code layout, interface, command, artifact path
authority: implementation only — กฎเชิงวิทยาศาสตร์ทั้งหมดอยู่ที่ 03_protocol_task3_v3.md
status: DRAFT — โครงสร้างพร้อมให้ owner เติมรายละเอียดต่อ
---

# Task 3 v3 — Core Structure

เอกสาร implementation ของ `task3-v3` ตามที่ [`03_protocol_task3_v3.md`](03_protocol_task3_v3.md)
ข้อ 1.1 และ 1.3 มอบหมายไว้ · ครอบคลุม **Phase 5 (Pipeline Implementation)** และ
**Phase 6 (Model Experimentation)**

---

## 0. Scope และ authority

| เรื่อง | เจ้าของ |
|---|---|
| directory layout, module/function name, CLI implementation, artifact path, test layout | **เอกสารนี้** |
| target, cutoff, information set, metric ที่อาจารย์กำหนด | [`02_prediction_spec`](02_prediction_spec_task3_v3.md) |
| sample/split/feature/baseline/model/evaluation/inference procedure | [`03_protocol`](03_protocol_task3_v3.md) + [`03a`](03a_feature_registry_task3_v3.md) + [`03b`](03b_walkforward_task3_v3.md) |
| machine-readable feature index | [`feature_registry.yaml`](feature_registry.yaml) |

กฎเหล็ก 3 ข้อ:

1. **เอกสารนี้ห้ามนิยามกฎวิทยาศาสตร์ซ้ำ** — อ้างเลขข้อของ protocol เท่านั้น · ถ้าโค้ดกับ protocol
   ขัดกัน ให้ protocol ชนะและหยุดงานส่วนนั้นทันที (protocol ข้อ 1.3)
2. **ค่าคงที่เชิงกฎห้าม hardcode** — split, fold, feature cap, threshold ต้องอ่านจาก artifact
   (`split_registry`, `fold_registry`, `feature_registry.yaml`) เสมอ (ข้อ 3.10, 4.5, 6.12)
3. **stage semantics, input/output และลำดับตามข้อ 12.2 ห้ามเปลี่ยน** — เอกสารนี้เปลี่ยนได้เฉพาะ
   ว่าโค้ดวางที่ไหนและเรียกกันอย่างไร

---

## 1. Repository layout

```
src/task3/versions3/
├── docs/                        # normative — ไม่มีโค้ด
├── eda/                         # Phase 3-4 (เสร็จแล้ว) — read-only reference
├── research/
├── pipeline/                    # <<< Phase 5-6 code ทั้งหมด · [Mn] = module ตามหัวข้อ 10
│   ├── __init__.py              # [M0]
│   ├── runtime.py               # [M0] env/locale/tz/float64/n_jobs guard
│   ├── errors.py                # [M0] exception taxonomy หัวข้อ 11
│   ├── schemas.py               # [M0] dataclass/dtype ของ frame ทุกตัวในหัวข้อ 5
│   ├── contracts.py             # [M0] canonicalize, sha256, pin verification
│   ├── config.py                # [M0] โหลด+validate frozen.yaml
│   ├── paths.py                 # [M0] RUN_ID dir, artifact naming, no-overwrite guard
│   ├── seeds.py                 # [M0] derive_seed() จุดเดียวของทั้งระบบ
│   ├── seal.py                  # [M0] seal boundary + SealedAccess token (ข้อ 3.9)
│   ├── cli.py                   # [M4] arg parsing + stage dispatch + exit code
│   ├── __main__.py              # [M4] entry point ข้อ 12.2
│   ├── io/
│   │   ├── loaders.py           # [M1] อ่าน I1-I5 · ขอบเขตวันบังคับ + push เข้า scan
│   │   ├── calendar.py          # [M1] trading-day authority, SessionSchedule, c_t
│   │   ├── registries.py        # [M1] split/fold/feature/session-schedule reader
│   │   ├── snapshot.py          # [M1] สร้าง/ตรวจ point-in-time snapshot ของ I1-I3
│   │   └── writers.py           # [M1] atomic write + sha256 sidecar
│   ├── build/
│   │   ├── cutoff.py            # [M2] ขั้น 2-5 ของข้อ 4.2 (c_t จาก schedule, E4)
│   │   ├── origin.py            # [M2] tau*, L, L_lag_bars (ข้อ 4.4)
│   │   ├── completeness.py      # [M2] circuit breaker + fallback ladder (ข้อ 4.5)
│   │   ├── features/
│   │   │   ├── registry.py      # [M3] validate cap/ban/symbol scope, ประกอบ FS0-FS3
│   │   │   ├── f0.py  f0c.py  f1.py   # [M3] สูตรข้อ 5.6-5.8
│   │   │   └── f2.py  f3.py           # [M3] stub — คง BLOCKED (ข้อ 5.9, 5.10, 5.14)
│   │   ├── target.py            # [M4] y, rounding, label join (ขั้น 8)
│   │   ├── transforms.py        # [M4] scaler/PCA + fit-scope guard (ข้อ 4.8)
│   │   └── sample.py            # [M4] builder เดียวของโปรเจกต์ (ข้อ 4.1)
│   ├── gates/
│   │   ├── leakage.py           # [M5] T10-G0 .. T10-G6
│   │   ├── controls.py          # [M5] NC1 .. NC4
│   │   └── report.py            # [M5] gate_report.json
│   ├── evaluate/
│   │   ├── folds.py             # [M6] fold table, purge/embargo, fit block, V1-V8
│   │   ├── baselines.py         # [M7] B0_RW, B1_DRIFT, B2_OLS_F0
│   │   ├── runner.py            # [M7] fit-block loop -> prediction + row score
│   │   ├── metrics.py           # [M8] metric panel ข้อ 8.3
│   │   ├── slices.py            # [M8] mandatory slices ข้อ 8.4
│   │   ├── inference.py         # [M9] bootstrap + DM-HLN ข้อ 9
│   │   └── models.py            # [M9] C05-C19 -> estimator factory
│   ├── govern/
│   │   ├── manifest.py          # [M4] run_manifest.json (ข้อ 12.3)
│   │   └── ledger.py            # [M7] append-only validation ledger (ข้อ 11.3)
│   └── stages/
│       ├── build.py             # [M4]
│       ├── audit.py             # [M5]
│       ├── develop.py           # [M9]
│       └── confirm_predict.py  confirm_score.py  deploy_predict.py   # [M10] Phase 7-8
├── records/                     # governance records ที่ต้อง commit (ข้อ 12.3)
│   ├── validation_ledger.jsonl
│   ├── incident_ledger.jsonl
│   ├── freeze_record.yaml
│   └── blind_prediction_ledger.jsonl
├── registries/                  # registry artifact + one-shot builder ของมันเอง
│   ├── split_registry.json          # + .sha256 sidecar (ข้อ 3.10)
│   ├── session_schedule_registry.json  # + .sha256 · แหล่งเดียวของ c_t (ข้อ 4.2)
│   ├── completeness_policy.json        # + .sha256 · expected(t)/0.8/lag cap (ข้อ 4.4, 4.5)
│   ├── pit_snapshot_manifest.json      # lineage ของ I1-I3 snapshot (ข้อ 3.1, 3.9)
│   ├── build_split_registry.py         # one-shot · ไม่ใช่ stage ของ pipeline
│   ├── build_session_schedule.py       # one-shot · แก้เมื่อ SET ประกาศตารางใหม่เท่านั้น
│   └── build_completeness_policy.py    # one-shot · วัด modal bars/grid ใหม่เมื่อ regime เปลี่ยน
└── configs/
    └── frozen_task3_v3.yaml

artifacts/task3/v3/<RUN_ID>/     # gitignored, immutable (นอก src/)
tests/test_task3_v3_*.py         # ตามธรรมเนียม tests/ ของ repo
tests/fixtures/task3_v3/         # synthetic fixture ของ gate/negative control
```

> **`versions3/src/` ที่ว่างอยู่ตอนนี้ต้องลบ** — module path ในข้อ 12.2 คือ
> `src.task3.versions3.pipeline` โฟลเดอร์ `src/` ซ้อนจะทำให้ import path ไม่ตรง (ดูหัวข้อ 12)

---

## 2. Layered architecture

| ชั้น | package | import ได้จาก | ห้าม import |
|---:|---|---|---|
| L0 | `runtime, errors, schemas, contracts, config, paths, seeds` | ไม่มี (stdlib + numpy/pandas) | ทุกชั้นบน |
| L1 | `io/` | L0 | build, evaluate, gates, stages |
| L2 | `build/` | L0, L1 | evaluate, gates, stages |
| L3 | `evaluate/` | L0, L1, L2 | gates, stages |
| L4 | `gates/` | L0-L3 | stages |
| L5 | `stages/`, `cli` | L0-L4 | — |

กฎ:

- **dependency ทางเดียวลงล่างเท่านั้น** · circular import = build failure ไม่ใช่เรื่องสไตล์
- `build/` และ `evaluate/` ต้องเป็น **pure function ต่อ input ที่ส่งเข้าไป** — ห้ามอ่าน global
  state, ห้ามอ่านไฟล์เอง, ห้ามเขียนไฟล์เอง · I/O ทั้งหมดอยู่ที่ L1 และ L5 เท่านั้น
  (เหตุผล: gate `T10-G2/G3/G6` ต้อง call ซ้ำด้วย input ที่ perturb แล้วเทียบ bit-by-bit)
- `stages/` เป็นที่เดียวที่รู้จัก `RUN_ID` และ path จริง

---

## 3. Module map

| Module | หน้าที่ | protocol เจ้าของ | output |
|---|---|---|---|
| `runtime.py` | ตั้ง `LC_ALL=C`, `PYTHONUTF8=1`, TZ, `float64`, `n_jobs=1`, assert Python 3.11 | 12.1 | — |
| `contracts.py` | canonical JSON/YAML, `sha256_file`, verify pin register | 1.4, 12.1 | hash dict |
| `config.py` | โหลด `frozen.yaml`, validate schema, คืน `FrozenConfig` immutable | 12.2 | config hash |
| `paths.py` | สร้าง `RUN_ID` dir, ตั้งชื่อ artifact, ปฏิเสธการเขียนทับ | 12.3 | path |
| `seeds.py` | `derive_seed()` จาก canonical string | 12.1 | uint32 |
| `seal.py` | boundary เดียวของระบบ · `resolve_bound()` บังคับให้ทุก reader ระบุขอบเขต · `SealedAccess` เป็นทางเดียวที่ข้าม boundary ได้ | 3.9 | bound + access mode |
| `io/loaders.py` | อ่าน I1-I5 พร้อม assert hash ก่อนคืนค่า · push ขอบเขตวันเข้า Parquet scan · ตัด I4 ตาม `event_date` | 3.1, 3.9 | raw frame |
| `io/calendar.py` | trading day, `SessionSchedule`, `cutoff_for()`, `observed_session_close()`, `unscheduled_early_close()` | 3.2, 4.2 | calendar frame |
| `io/registries.py` | อ่าน split/fold/feature/session-schedule registry + assert hash · build split registry | 3.10, 6.12, 5.5, 4.2 | registry object |
| `io/snapshot.py` | สร้าง snapshot ของ I1-I3 ที่ row group ไม่คร่อม seal boundary · `verify_snapshot()` assert ว่าต้นฉบับไม่ถูกแก้ | 3.1, 3.9 | manifest |
| `io/writers.py` | เขียน Parquet/JSON แบบ atomic + `.sha256` sidecar | 12.3 | artifact + hash |
| `build/cutoff.py` | ขั้น 2-5: `c_t` จาก schedule, E4 verdict, **drop** `bar_end > c_t`, gate A1-A4 (ทุก gate รันหลัง drop) | 4.2, 4.3 | bar frame ที่ถูกตัดแล้ว |
| `build/origin.py` | หา `tau*`, `L`, `L_lag_bars` | 4.4 | `OriginInfo` |
| `build/completeness.py` | `expected(t)` ตาม regime/short session, circuit breaker, fallback ladder | 4.5 | verdict + flag |
| `build/features/*.py` | สูตร F0/F0C/F1/F2/F3 ทีละ family | 5.6-5.10 | dict feature |
| `build/features/registry.py` | validate cap 5/6/21/8/5, ban list, symbol scope, ประกอบ FS0-FS3 | 5.5, 5.11, 5.13 | feature list |
| `build/target.py` | `y = P - L`, rounding 2 ตำแหน่ง, join label เป็นขั้นสุดท้าย | 4.6 | label column |
| `build/transforms.py` | fit เฉพาะ training partition, transform ทุก partition | 4.8 | fitted transform |
| `build/sample.py` | orchestrate ขั้น 1-8 ตามลำดับ normative | 4.1, 4.2 | `SampleFrame` |
| `evaluate/folds.py` | fold table 3 folds, purge/embargo `E=22`, fit block `B=22`, assertion V1-V8 | 6.3-6.8 | `FitBlock` iterator |
| `evaluate/baselines.py` | B0/B1/B2 ใน interface เดียวกับ model | 7.1 | estimator |
| `evaluate/models.py` | map `config_id` -> estimator + resolved params (`C00-C04` ส่งต่อให้ `baselines.py`) | 11.1 | estimator |
| `evaluate/runner.py` | loop 24 fit block, fit/predict, ประกอบ OOF | 6.7, 8.2 | prediction + score frame |
| `evaluate/metrics.py` | metric panel ครบข้อ 8.3 | 8.1, 8.3 | metric dict |
| `evaluate/slices.py` | slice บังคับทั้งหมด + complement | 8.4 | slice table |
| `evaluate/inference.py` | paired stationary bootstrap 10,000 / block 22, DM-HLN | 9.2, 9.3 | interval + p |
| `gates/leakage.py` | T10-G0 .. G6 | 10.1 | `GateResult[]` |
| `gates/controls.py` | NC1 .. NC4 | 10.2 | `GateResult[]` |
| `govern/ledger.py` | append-only ledger, ห้ามแก้/ลบบรรทัดเดิม | 11.3 | jsonl record |
| `govern/manifest.py` | ประกอบ `run_manifest.json` + sidecar | 12.3 | manifest |

---

## 4. Stage workflow

entry point เดียวตามข้อ 12.2:

```bash
python -m src.task3.versions3.pipeline <stage> --config configs/frozen_task3_v3.yaml --run-id <RUN_ID>
```

```
build ──> audit ──> develop ──> confirm-predict ──> confirm-score
                                                          │
                                                          └──> deploy-predict (รายวัน)
```

ทุก stage รับ `--parent-run-id` (ยกเว้น `build`) และต้อง assert hash ของ artifact พ่อก่อนเริ่ม

| Stage | input | ขั้นตอนหลัก | artifact ที่ผลิต | exit gate |
|---|---|---|---|---|
| `build` | I1-I5, split registry, feature registry | verify pin -> loop วัน eligible -> `build_sample()` -> เขียน sample/feature | `sample_<sym>.parquet`, `features_<sym>.parquet`, `build_report.json` | hash I1-I5 ตรง · row count ตรง `counts` ของ split registry · ไม่มี banned column |
| `audit` | artifact ของ `build` (ทุก symbol ของ run นั้น) | รัน `T10-G0/G1/G2/G3/G5/G6` + `PS-G3` (soft) + `NC1/NC2` · `G2/G6/NC2` **build ซ้ำ** จาก input ที่ perturb แล้วเทียบทีละบิต | `gate_report.json` | blocking gate `PASS` ครบ · **ยังไม่เปิด metric ใด ๆ** (`metrics_opened: false`) |
| `develop` | artifact ของ `build`+`audit`, fold registry | ต่อ config: append ledger -> loop 24 fit block -> predict -> row score -> metric -> bootstrap | `predictions_*.parquet`, `row_scores_*.parquet`, `metrics_*.json`, `models/`, `transforms/` | `T10-G4/G5` ต่อ block · ledger record ต้องมีก่อนอ่าน metric · budget ไม่เกิน 20/18 |
| `confirm-predict` | champion ที่ freeze แล้ว | fit `R2` -> ทำนาย `S2` ครบ 242 วัน -> lock ไฟล์ + hash **ก่อนแตะ label** | `s2_predictions.parquet` + `.sha256` | `freeze_record.yaml` มีอยู่ · label ยังไม่ถูกอ่าน |
| `confirm-score` | prediction ที่ lock แล้ว | verify hash -> join label -> metric -> inference ข้อ 9 -> final decision | `s2_scores.parquet`, `confirmation_report.json` | hash prediction ตรงกับตอน lock · เปิดได้ครั้งเดียว |
| `deploy-predict` | `--trade-date`, model `R3` | ตรวจ calendar/freshness/hash -> build ถึง cutoff -> gate+fallback -> raw prediction 2 ตำแหน่ง -> lock ก่อน 16:00 | `blind/<date>/prediction.json` + sidecar | เขียนก่อน 16:00 · ห้ามแก้หลัง lock |

**fail-closed:** ทุก stage ที่ gate ไม่ผ่านหรือ hash ไม่ตรงต้อง raise และ **ไม่เขียน artifact ที่
ไม่สมบูรณ์ทิ้งไว้** · ห้าม overwrite `RUN_ID` เดิมทุกกรณี

---

## 5. In-flight data contracts

frame ที่ส่งข้ามโมดูล ประกาศเป็น dtype schema ใน `schemas.py` และ validate ที่ขอบของทุกชั้น

| Frame | key | คอลัมน์หลัก | ผู้ผลิต -> ผู้ใช้ |
|---|---|---|---|
| `BarFrame` | `(symbol, trade_date, bar_end)` | `timestamp, bar_end, session, open, high, low, close` | `io/loaders` -> `build/cutoff` |
| `OriginInfo` | `(symbol, trade_date)` | `c_t, tau_star, L, L_lag_bars, n_bars_before_cutoff, expected_bars` | `build/origin` -> features, target |
| `SampleFrame` | `(symbol, trade_date)` | `feature_edge_ts, L, y, P, f0_*, f0c_*, f1_*, f2_*, f3_*`, flags (`session_schedule_v, session_flag (SHORT_SESSION / SHORT_SESSION_UNSCHEDULED), DATA_INCOMPLETE, XD_*, label_source, feature_history_tier, fallback_layer, tick_band`), `split_id` | `build/sample` -> runner, gates |
| `FoldFrame` | `(symbol, fold_id, block_id)` | `train_start, train_end, embargo_end, valid_start, valid_end, n_train, n_valid` | `evaluate/folds` -> runner |
| `PredictionFrame` | `(symbol, trade_date, config_id, model_variant)` | `y_hat, P_hat_raw, P_hat_snap, fallback_flag, block_id, run_id` | `runner` -> metrics, gates |
| `ScoreFrame` | เท่ากับ `PredictionFrame` | + `y, P, L, P_hat_B0, fold/block/split, signed error, paired B0 losses, staleness, tick และ pre-registered slice flags` | `runner` -> metrics, slices, inference |

กฎ:

- ทุก frame เป็น `float64` และ **ห้ามมีคอลัมน์ที่ไม่ประกาศใน schema** — คอลัมน์เกิน = `SchemaError`
- `SampleFrame` ห้ามมี `closing_label`, `P` ก่อนขั้น 8 หรือ column ใน ban list ข้อ 5.13
- `feature_edge_ts <= c_t` เป็น assertion ที่ต้อง run ทุกครั้งที่สร้าง frame ไม่ใช่เฉพาะตอน audit

---

## 6. Artifact และ naming convention

```
artifacts/task3/v3/<RUN_ID>/
├── run_manifest.json
├── run_manifest.sha256
├── sample_KBANK.parquet(.sha256)
├── features_KBANK.parquet(.sha256)
├── predictions_KBANK_C07_A.parquet(.sha256)
├── row_scores_KBANK_C07_A.parquet(.sha256)
├── metrics_KBANK_C07_A.json
├── transforms/<symbol>_<config_id>_<block_id>.joblib
├── models/<symbol>_<config_id>_<block_id>.joblib
└── gate_report.json
```

- `RUN_ID` = `<UTC ISO basic>-<stage>-<code_hash8>` เช่น `20260905T031200Z-develop-9f31ab02`
- artifact **immutable**: `writers.py` เขียนลง `.tmp` แล้ว `os.replace`; ถ้าไฟล์ปลายทางมีอยู่แล้ว
  ให้ raise `ArtifactExistsError` เสมอ
- `run_manifest.json` ต้อง pin: task/symbol/stage/config, timestamps/cutoff, hash ของ
  data/registry/code/env, fold/block, fit/predict key + count, seeds, resolved params,
  fallback/imputation rate, artifact SHA-256 และ `parent_run_id` (ข้อ 12.3)
- **records ที่ commit** อยู่ที่ `src/task3/versions3/records/` เท่านั้น · `artifacts/` ทั้งก้อน gitignored

---

## 7. Config layer

`configs/frozen_task3_v3.yaml` เก็บเฉพาะ **pointer + policy** ไม่เก็บกฎ:

```yaml
protocol_version: task3-v3
python: "3.11"
registries:
  split:            {path: ..., sha256: ...}
  fold:             {path: ..., sha256: ...}
  feature:          {path: docs/feature_registry.yaml, sha256: ...}
  session_schedule: {path: registries/session_schedule_registry.json, sha256: ...}
  completeness:     {path: registries/completeness_policy.json, sha256: ...}
inputs:            # I1-I5 path + sha256 (ตรงกับข้อ 3.1) · I1-I3 = point-in-time snapshot
runtime:  {tz: Asia/Bangkok, n_jobs: 1, dtype: float64}
seeds:    {base_seed: 3403}
symbols:  [KBANK, ADVANC]
```

- **ห้ามใส่** วันที่ split, ขอบ fold, threshold 0.8, feature cap, hyperparameter ของ C00-C19
  ลงใน config — ค่าพวกนี้อยู่ที่ registry artifact และ protocol
- `config.py` canonicalize (sorted key, UTF-8, LF) แล้ว hash · config hash ต่าง = คนละ run

---

## 8. Determinism plumbing

```python
# seeds.py — จุดเดียวที่สร้าง seed ได้ในทั้งโปรเจกต์
def derive_seed(symbol: str, config_id: str, model_variant: str,
                block_id: str, stage: str, *, base_seed: int = 3403) -> int:
    """SHA-256 ของ 'task3-v3|symbol|config_id|model_variant|block_id|stage' -> uint32 (ข้อ 12.1)"""
```

- estimator ที่มี `random_state` ต้องรับค่าจาก `derive_seed()` เท่านั้น · ห้าม `np.random.seed()`
  ระดับ global และห้าม default seed ในโมดูลอื่น
- `runtime.enforce()` ถูกเรียกเป็นบรรทัดแรกของ `cli.main()` และ assert ว่า env ตรงข้อ 12.1
  ก่อน import ตัวหนักใด ๆ
- ทั้ง base seed และ derived seed ต้องลง manifest ทุก block

---

## 9. Test architecture

ไฟล์เทสอยู่ที่ `tests/` ตามธรรมเนียม repo · รันด้วย `python -m pytest` (bare `pytest` import `src` ไม่ได้)

| ชั้น | ไฟล์ | ครอบคลุม | ผูกกับ gate |
|---|---|---|---|
| T1 unit | `test_task3_v3_foundation.py` | canonicalize/sha256, config validate, RUN_ID path, `derive_seed()` | 12.1 |
| T1 unit | `test_task3_v3_io.py` | hash assert ตอนโหลด I1-I5, calendar, registry reader | 3.1, 3.2 |
| T1 unit | `test_task3_v3_build.py` | `c_t`, drop by `bar_end`, A1-A4, `expected(t)`, tick, rounding | — |
| T1 unit | `test_task3_v3_features.py` | สูตรแต่ละ family, cap/ban/symbol scope, FS0-FS3 | 5.11, 5.13 |
| T1 unit | `test_task3_v3_folds.py` | **[DONE M6]** generator 3 folds/24 fit blocks, OOF 510, policy derivation และ `V1–V8` | 6.3–6.8, `T10-G4` |
| T2 metamorphic | `test_task3_v3_seal.py` | **[DONE M2]** FULL vs TRUNCATED ที่ seal boundary, perturb/ลบ row ใน `S2_SEALED`, perturb/ลบ bar หลัง cutoff, ledger ที่ถูกตัด, snapshot row-group audit | 3.9, 4.2, `T10-G0`, `T10-G2` |
| T2 metamorphic | `test_task3_v3_invariance.py` | **[DONE M5]** perturbation ทั้งสามแบบของ `T10-G2`, การเทียบค่าที่ข้าม representation, verdict ของ gate เมื่อค่าขยับ, และ acceptance `build`+`audit` บน fixture | `T10-G2`, `T10-G3`, `T10-G6` |
| T2 metamorphic | `test_task3_v3_fit_scope.py` | **[DONE M6]** perturb non-input rows นอก training บน 24 fit blocks -> transform ไม่เปลี่ยน · `coverage: M6_SCOPE` | `T10-G3` |
| T3 fixture gate | `test_task3_v3_baselines.py` | **[DONE M7]** B0/B1/B2, deterministic model artifact, append-only permit, 24-block fit scope, exact OOF keys, label perturbation, fallback และ row score · `coverage: M7_SCOPE` | 7.3, `T10-G3/G4/G5` |
| T3 fixture gate | `test_task3_v3_metrics.py` | **[DONE M8]** worked metric panel 7 กลุ่ม, signed-error assertion, `R2_OS`, binary complements, empty buckets และ unavailable-ledger slices | 8.3, 8.4 |
| T3 fixture gate | `test_task3_v3_models.py`, `test_task3_v3_inference.py` | **[DONE M9 CODE]** C05-C19 registry/blockers, exact-scope candidate artifacts, stationary bootstrap, eligibility/selection และ zero denominator | 9, 11 |
| T4 negative control | `test_task3_v3_controls.py` | `NC1` canary ทั้งห้า, `NC2` as-of perturbation, report/verdict/incident และ NC3 result gate; NC3 real run รอ champion, NC4 รอ F2/F3 | 10.2, 10.3 |
| T5 acceptance | `test_task3_v3_develop.py` | **[DONE M9 FIXTURE]** develop lineage/CLI, ledger ACCESS→OUTCOME, 24 model/transform artifacts และ fixture bootstrap | 9, 11.3, 12.2 |
| T5 acceptance | `test_task3_v3_cli.py` | รัน `build` บน fixture เล็ก, no-overwrite, manifest ครบ field, rebuild hash ตรง · acceptance ของ `audit` อยู่ใน `_invariance.py` | 12.2, 12.3 |

- fixture สังเคราะห์ทั้งหมดอยู่ที่ `tests/fixtures/task3_v3/universe.py` — universe เดียวที่ทุก
  suite ใช้ร่วมกัน · **ห้าม** fixture ที่มาจาก row-level ของ `S2_SEALED`
- T2/T4 ต้องเขียนให้ **แดงก่อน** แล้วค่อย implement — เป็นหลักฐานว่า gate จับได้จริง

---

## 10. Build order และ exit criteria

### Build dependency chain

```
M0 Foundation ─> M1 Contract & Load ─> M2 Spine ─> M3 Features ─> M4 Sample assembly
                                                                        │
                        ┌───────────────────────────────────────────────┘
                        v
                   M5 Audit  ══════ ประตูจบ Phase 5 ══════
                        │
                        v
M6 Folds ─> M7 Scoring engine ─> M8 Measurement ─> M9 Decision  ══ ประตูเข้า Phase 6 ══
                                                        │
                                                        └─> M10 Confirm/Deploy (Phase 7-8)
```

artifact ที่แต่ละ module ผลิต:

```
M1 -> split_registry.json      [split ชั้นที่ 1 — ขอบวัน S0-S4]
M2 -> spine frame              [1 แถว/(symbol, วัน) — ยังไม่มี feature ไม่มี label]
M4 -> stage `build`            [sample_<sym>.parquet + run_manifest.json]
M5 -> stage `audit`            [gate_report.json]
M6 -> fold_registry.json       [split ชั้นที่ 2 — fold/block ภายใน S1]
M7 -> predictions/row_scores   [แตะ OOF ครั้งแรกของโปรเจกต์]
M9 -> stage `develop`          [metrics + inference + ledger ครบ]
```

### รายละเอียดต่อ module

**M0 — Foundation** · layer L0 · ไม่มี dependency

```
pipeline/__init__.py  runtime.py  errors.py  schemas.py  contracts.py  config.py  paths.py  seeds.py
tests/test_task3_v3_foundation.py
```

- ต้องมาก่อนเพราะ: ไม่มีโมดูลใดเขียน artifact ได้ถ้ายัง hash / derive seed / validate schema ไม่ได้
- DoD: verify hash I1-I5 แล้ว fail-closed ได้จริง · `derive_seed()` ให้ค่าเดิมทุกครั้ง · T1 เขียว

**M1 — Contract & Load** · L1 · ต้องมี M0

```
pipeline/io/loaders.py  calendar.py  registries.py  snapshot.py  writers.py
tests/test_task3_v3_io.py
```

- ผลิต **`split_registry` artifact** (ตอนนี้ยัง `NOT_CREATED`) — ข้อ 3.10 ห้าม hardcode split
- สร้างได้ตั้งแต่ตอนนี้เพราะ registry ใช้ **date-level metadata เท่านั้น** ไม่แตะค่าในแถว จึงไม่ละเมิด seal
- DoD: field ครบข้อ 3.10 · pin SHA-256 เข้า register ข้อ 1.4 แล้ว

**M2 — Point-in-time spine** · L2 · ต้องมี M1

```
pipeline/build/cutoff.py  origin.py  completeness.py
tests/test_task3_v3_build.py
```

- ต้องมาก่อน feature เพราะข้อ 4.2 ขั้น 1-6 ต้องจบก่อนขั้น 7 · feature เห็นได้เฉพาะแท่งที่รอดขั้น 4-5
- ขั้น 4 ต้อง **drop จริง** ไม่ใช่ mask และกรองด้วย `bar_end` เท่านั้น
- DoD: reproduce วัน fail ทั้ง 3 วันของข้อ 4.5 ได้ตรง รวมกรณี `n_bars_before_cutoff = 0` (`2021-04-01`)

**M3 — Features** · L2 · ต้องมี M2

```
pipeline/build/features/registry.py   # ทำก่อน
pipeline/build/features/f0.py  f0c.py  f1.py
pipeline/build/features/f2.py  f3.py  # stub — คง BLOCKED
tests/test_task3_v3_features.py
```

- ลำดับภายใน: `registry.py` -> `f0` -> `f0c` -> `f1` เพราะ `B2_OLS_F0` ใช้ F0 ตรง ๆ และ `FS0 = F0 + F0C`
- DoD: cap 5/6/21 ผ่าน · ban list ข้อ 5.13 ผ่าน · `FS0`-`FS1` ประกอบได้ · F2/F3 ยัง `BLOCKED`

**M4 — Sample assembly + stage `build`** · L2+L5 · ต้องมี M3

```
pipeline/build/target.py  transforms.py  sample.py
pipeline/govern/manifest.py
pipeline/stages/build.py  pipeline/cli.py  pipeline/__main__.py
tests/test_task3_v3_cli.py
```

- `manifest.py` อยู่ที่นี่ ไม่ใช่ท้ายสุด — stage `build` เขียน `run_manifest.json` ตั้งแต่รันครั้งแรก
- `cli.py` / `__main__.py` เกิดที่นี่เพราะเป็น stage แรกที่ต้องเรียกจาก command line
- `transforms.py` **เขียน**ที่นี่ แต่ทดสอบ `T10-G3` เต็มรูปได้หลัง M6
- DoD: `sample_<sym>.parquet` + manifest ครบ field ข้อ 12.3 · รันซ้ำแล้ว hash ตรง

**M5 — Audit + stage `audit`** · L4+L5 · ต้องมี M4 · **[DONE]**

```
pipeline/gates/leakage.py  controls.py  report.py  __init__.py
pipeline/stages/audit.py
tests/test_task3_v3_invariance.py  test_task3_v3_controls.py
tests/fixtures/task3_v3/universe.py
```

- รัน `T10-G0/G1/G2/G3/G5/G6` + `PS-G3` (soft) + `NC1/NC2` โดย **ยังไม่เปิด metric ใด ๆ**
  (ข้อ 12.2) · `T10-G4`, `NC3`, `NC4` รายงาน `NOT_APPLICABLE` พร้อมชื่อ module ที่จะทำ
- **gate ไม่ raise** — คืน `GateResult` ให้ stage เขียน `gate_report.json` ก่อน แล้วค่อยหยุด run
  (ข้อ 10.3 ต้องการหลักฐาน ไม่ใช่ traceback) · fail = exit 3 และ `verdict: INVALID`
- `coverage` แยก `FULL`, `M5_SCOPE`, `M6_SCOPE`, `M7_SCOPE`, `M9_SCOPE` และ `deferred` —
  M7 ตรวจ baseline และ M9 ตรวจ candidate model/transform, exact OOF population และ fallback แล้ว
- `G2` build ซ้ำจาก input 3 แบบ: `SEALED_ROWS_APPENDED` และ `PERTURBED_POST_CUTOFF`
  เทียบ **ทุกคอลัมน์**, `DELETED_POST_CUTOFF` เทียบ model input และบังคับทิศทางเดียว
  ของ `DATA_INCOMPLETE`/`fallback_layer` · `bar_end`/`timestamp`/`session` ห้าม perturb
  เพราะเป็นที่มาของ observed close ที่ข้อ 3.6 ใช้ตัดวันทิ้ง (E4)
- `G6` เขียน artifact ที่ build ซ้ำลง scratch dir ด้วย writer ตัวเดิม แล้วเทียบ **sha256
  ของไฟล์** กับที่ manifest ของ parent บันทึกไว้
- audit ครอบ **ทุก symbol ของ run ที่ audit** เสมอ (`--symbol` ถูกปฏิเสธ) และรับขอบเขต
  `max_trade_date` จาก manifest ของ parent ไม่ใช่จาก command line
- DoD: **ประตูจบ Phase 5** — gate ทุกตัว `PASS` ทั้งสอง symbol ·
  ผลรันจริง `2026-09-02`: parent `20260902T052613Z-build-183c3b44` ->
  `20260902T074346Z-audit-b0cfccd5` · `verdict: PASS`, `phase5_exit: PASS`

**M6 — Fold machinery** · L3 · ต้องมี M5 · **[DONE]**

```
pipeline/evaluate/folds.py
tests/test_task3_v3_folds.py  test_task3_v3_fit_scope.py
```

- ผลิต **`fold_registry` artifact** — คนละตัวกับ `split_registry` ของ M1
- DoD: OOF union = 510 rows/symbol · assertion `V1`-`V8` ผ่าน · `T10-G3` ผ่าน fit-block/transform
  scope จริง (`M6_SCOPE`); fitted baseline และ prediction ตรวจต่อใน M7 ด้วย `M7_SCOPE`
- ผลรันจริง `2026-09-02`: registry `5fbf672d…d5c9a5` · parent
  `20260902T095823Z-build-38db1fa8` -> `20260902T100651Z-audit-f83b843d` ·
  `T10-G3/G4: PASS (M6_SCOPE)`, `metrics_opened: false`

**M7 — Scoring engine** · L3 · ต้องมี M6 · **[DONE]**

```
pipeline/govern/ledger.py        # ทำก่อน baselines เสมอ
pipeline/evaluate/baselines.py  runner.py
tests/test_task3_v3_baselines.py
```

- นี่คือจุดแรกที่ **แตะ OOF** · ข้อ 11.3 บังคับให้มี ledger record ก่อนอ่าน metric ledger จึงต้องเสร็จก่อน
- DoD: fixture gate ข้อ 7.3 ผ่าน · `T10-G4/G5` ผ่านทุก block · ledger append-only ใช้งานได้จริง
- implementation: `C00–C04` ตรง baseline registry, refit แยก 24 blocks, prediction และ row score
  510 แถว, model hash แบบ deterministic, permit ถูกตรวจจาก ledger จริง และ coverage `M7_SCOPE`
- governed run จริงครบ `C00–C04` แยก ADVANC/KBANK, 510 rows/config และ commit ledger ก่อน config
  ถัดไปทุกครั้ง · มี infrastructure attempt แรกของ ADVANC C00 เป็น `INVALID` เพราะชื่อ model file
  รับ `FB1.1` ไม่ได้ แล้ว rerun tuple/code hash เดิมหนึ่งครั้งด้วยชื่อ `FB1_1` สำเร็จ; history ไม่ถูกลบ

**M8 — Measurement** · L3 · ต้องมี M7 · **[DONE: POINT ESTIMATES]**

```
pipeline/evaluate/metrics.py  slices.py
tests/test_task3_v3_metrics.py
```

- DoD: metric panel ข้อ 8.3 ครบ 7 กลุ่ม · slice ข้อ 8.4 ครบพร้อม complement · ไม่มีแถวถูกซ่อน
- `error = P - P_hat_raw`, row loss จับคู่ B0, `RMSE_raw` รวมจาก 510 rows โดยตรง และ slice ว่าง/
  external ledger ที่ไม่มีถูกเขียน `NA_EMPTY`/`NOT_AVAILABLE`; M9 นำ row loss นี้ไป bootstrap/selection

| Symbol | C00 RW | C01 Drift A | C02 Drift B | C03 OLS A | C04 OLS B |
|---|---:|---:|---:|---:|---:|
| ADVANC RMSE / `R2_OS` | 1.2430 / 0.00% | 1.2441 / -0.17% | 1.2459 / -0.47% | 1.2193 / +3.78% | **1.2153 / +4.42%** |
| KBANK RMSE / `R2_OS` | 0.5173 / 0.00% | 0.5173 / 0.00% | 0.5181 / -0.29% | 0.5075 / +3.78% | **0.5073 / +3.85%** |

**M9 — Decision + stage `develop`** · L3+L5 · ต้องมี M8

```
pipeline/evaluate/inference.py  models.py
pipeline/stages/develop.py
```

- DoD: **ประตูเข้า Phase 6** — bootstrap 10,000 ครั้ง block 22 reproducible ด้วย seed ตรึง ·
  `models.py` คืน resolved params ตรงตารางข้อ 11.1 ทุกตัว
- **Implementation status `2026-09-03` (registry ครบ):** `C00–C19` ที่ applicable รันครบ
  ทั้งสอง symbol — KBANK 20 configs, ADVANC 18 configs (`C09–C10` = `NOT_APPLICABLE`) ·
  ทุก run 510 OOF rows และ G3/G4/G5 `PASS` · `C09` เป็นต้นไป commit ledger ที่ per-config
  boundary จริง · incident commit-cadence ปิดเป็น procedural deviation แล้ว จึงไม่มี run ใด
  ถูก `QUARANTINED` อีก · `H*` ตรึงแล้ว: ADVANC `B`, KBANK `A` ·
  point estimate ดีที่สุด ADVANC `C08/B` (RMSE 1.1839) และ KBANK `C15/A` (RMSE 0.4827) ·
  **`DEV_CHAMPION` freeze แล้ว (`2026-09-03`)**: ADVANC `C08/B` (Ridge FS1, RMSE 1.1839287)
  และ KBANK `C15/A` (Extra Trees FS3, RMSE 0.4827046) · selection ข้อ 9.1 อยู่ใน
  `govern/freeze.py` เป็น one-shot builder ไม่ใช่ stage ใหม่ เพราะข้อ 12.2 ตรึง stage list ·
  **NC3 รันแล้วและ `PASS` ทั้งสอง symbol** — placebo 40 ตัว `NOT_SUPPORTED` ทั้งหมด
  ไม่มีตัวไหนได้ pooled `R²_OS` เป็นบวก · `NC1`–`NC4` จึงครบตามข้อ 10.3 (ดู incident
  `GOV-10.3_NC_BEFORE_FREEZE` เรื่องลำดับ) · DM–HLN ข้อ 9.3 ยังไม่รัน

**M10 — Confirm & Deploy** · Phase 7-8 · **นอกขอบเขตเอกสารนี้** จองไฟล์ไว้เท่านั้น

```
pipeline/stages/confirm_predict.py  confirm_score.py  deploy_predict.py
```

**ข้อควรระวังเรื่องลำดับ:**

- **มี registry 2 ตัว ไม่ใช่ตัวเดียว** — `split_registry` (M1, ขอบวัน S0-S4) ต้องมีก่อนสร้าง sample
  ส่วน `fold_registry` (M6, fold/block ใน S1) ต้องมีก่อน fit เท่านั้น อย่ารวมเป็นขั้นเดียว
- `govern/manifest.py` อยู่ M4 แต่ `govern/ledger.py` อยู่ M7 — คนละจุด อย่ารวมเป็น module เดียว
- ทุก module เขียนเทสของตัวเองให้เขียวก่อนขึ้น module ถัดไป · T2/T4 ต้องแดงก่อน implement (หัวข้อ 9)

### Phase 6 — ลำดับการรัน

1. `C00` -> `C01-C02` -> `C03-C04` (baseline ก่อนเสมอ)
2. `C05-C08`, `C11-C12` -> ตัดสิน `H*` ต่อ symbol -> ตรึงถาวร
3. `C13-C19` ตามลำดับ registry · `C09-C10` เฉพาะ KBANK และเฉพาะเมื่อ I6/I7 ถูก pin
   (ครบแล้ว `2026-09-03`; ลำดับที่รันจริงคือ `C09`, `C10`, `C11-C12` ทั้งสอง symbol,
   ตรึง `H*`, แล้ว `C13`->`C19` โดยรัน ADVANC ก่อน KBANK ในทุก config)
4. ทุก config: **append ledger ก่อนอ่าน metric** และ commit ledger ก่อนรัน config ถัดไป
5. หยุดเมื่อ registry ครบ / budget เต็ม (KBANK 20, ADVANC 18) / integrity blocker

### เกณฑ์ข้ามเฟส

| ประตู | เงื่อนไข |
|---|---|
| 5 -> 6 | `build`+`audit` ผ่านทั้ง 2 symbol · G0-G3 + NC1-NC2 `PASS` · manifest reproducible 2 ครั้ง hash ตรง · ยังไม่เคยอ่าน metric ใด |
| 6 -> 7 | registry รันครบตาม budget · ledger ครบทุก config · G4/G5 ผ่านทุก block · `freeze_record.yaml` ลงนาม · **ผ่านครบทั้ง 4 ข้อเมื่อ `2026-09-03`** |
| 7 | เปิด `S2_SEALED` ครั้งเดียวผ่าน `confirm-predict` -> `confirm-score` เท่านั้น |

---

## 11. Fail-closed policy

```python
# errors.py
class Task3Error(Exception): ...
class ContractError(Task3Error): ...      # hash/schema/pin ไม่ตรง        -> exit 2
class GateFailure(Task3Error): ...        # T10-G* หรือ NC* ไม่ผ่าน        -> exit 3
class BudgetError(Task3Error): ...        # เกิน 20/18 configs             -> exit 4
class LedgerError(Task3Error): ...        # จะอ่าน metric โดยไม่มี record   -> exit 5
class ArtifactExistsError(Task3Error): ...# พยายามเขียนทับ                 -> exit 6
```

- `FALLBACK_RW` / `FALLBACK_PREVCLOSE` **ไม่ใช่ error** — เป็น flag ในแถวและต้องถูกนับใน metric
  ข้อ 8.3 item 7
- error ทุกตัวต้องพก `gate_id`, `run_id`, `first_bad_key`, `expected`, `actual` เพื่อเข้า
  incident ledger ได้ตรงตามข้อ 10.3
- logging: บรรทัดเดียวต่อเหตุการณ์ เป็น JSON, เขียนคู่กับ artifact ใน `RUN_ID` dir

---

## 12. Open implementation decisions

| # | เรื่อง | สถานะ |
|---|---|---|
| 1 | ลบโฟลเดอร์ว่าง `src/task3/versions3/src/` — ขัดกับ module path ข้อ 12.2 | รอ owner ยืนยัน |
| 2 | split/fold registry สร้างร่วมไฟล์และ pin hash เดียวกันแล้ว (M6) · 3 folds / 24 fit blocks / OOF 510 | ปิดแล้ว `2026-09-02` |
| 3 | PyWavelets dependency approval -> `F3`/`FS3`/`C11-C19` | ปิดแล้ว `2026-09-03`: `PyWavelets==1.9.0` เป็น Task 3-only dependency ใน `src/task3/requirements_task3.txt` + hash pin ใน v3 lock · `F3` implement เป็น causal `16/db2/J=2/symmetric` |
| 4 | I6/I7 (peer source ของ F2) -> `F2`, `FS2`, `C09-C10` | ปิดแล้ว `2026-09-03`: BBL/KTB เข้า point-in-time snapshot และ pin ใน frozen config · peer bar ถูกตัดด้วย $c_t$ ของ symbol เป้าหมาย และอ่านผ่าน `BAR_COLUMNS` จึงยัง withhold volume |
| 5 | `requirements-lock-task3-v3.txt` — **สร้างแล้ว `2026-09-02`** จาก .venv ของโปรเจกต์ (CPython 3.11.15, macOS arm64) pin SHA-256 ครบ 25 distribution + sidecar · ตรวจด้วย `pip install --require-hashes` ผ่าน | ต้องสร้างใหม่ถ้าเปลี่ยน dependency หรือย้าย platform |
| 6 | รูปแบบ serialization ของ model artifact | ปิดแล้ว M7: `joblib` โดยตรึง pickle protocol 5, `compress=0` และ hash bytes ของ artifact |
| 7 | `zero_volume_bars` (diagnostic ข้อ 4.3) **ไม่ถูกเก็บ** — `io/loaders.BAR_COLUMNS` ไม่ส่ง `volume` เข้า pipeline เป็น defence in depth ของ ban list ข้อ 5.13 · build report เขียน `NOT_AVAILABLE` ตรง ๆ | ยอมรับตามนี้ · จะเก็บได้ต้องผ่อนขอบ loader ซึ่งไม่คุ้มกับ diagnostic ตัวเดียว |
| 8 | Arrow type ของ artifact มาจาก `schemas.ARROW_BY_FAMILY` แล้ว (ไม่ให้ pyarrow infer) · frame ที่ยังไม่มี schema ประกาศ (`features_<sym>.parquet`) ยังเขียนแบบ infer | ปิดเมื่อมีเหตุให้ประกาศ frame นั้น |
| 9 | signed `error` ไม่ตรงกัน: protocol ข้อ 8 นิยาม `P - P_hat` (บวก = ทำนายต่ำ) แต่ `schemas.SCORE_FRAME` เดิมระบุ `P_hat - P` | ปิดแล้ว `2026-09-02` โดย owner อนุมัติให้แก้ schema/runner/test ตาม protocol ก่อน M8 |

---

## Changelog

| วันที่ | การเปลี่ยนแปลง |
|---|---|
| 2026-09-01 | สร้างเอกสาร — โครง layer/module/stage/artifact/test/build order สำหรับ Phase 5-6 |
| 2026-09-02 | ปิดงานค้าง 4 ข้อ — (1) Arrow type ของ artifact มาจาก `schemas.ARROW_BY_FAMILY` ไม่ใช่ inference (`decimal128(38,15)` สำหรับ L/P/y) (2) เพิ่ม open decision #7-#8 (3) เพิ่ม `records/` + README + ledger เปล่า 2 ไฟล์ (`freeze_record.yaml` ยังไม่มีโดยตั้งใจ) (4) สร้าง `requirements-lock-task3-v3.txt` + sidecar |
| 2026-09-02 | ข้อ 3.3 กฎที่ 7 (ยุบป้าย benefit sign สองวัน) — แก้ `build/sample.py` `corporate_actions()` · `XD_UNKNOWN` เหลือ 0 วัน · imputation สูงสุดเหลือ 2.0% · build report เพิ่ม `zero_variance_features` และ `n_collapsed_sign_echoes` · เพิ่ม `records/incident_ledger.jsonl` (การอ่าน I4 นอก bounded reader ระหว่างสืบสวน) |
| 2026-09-02 | M4 implement แล้ว (`build/target.py`, `transforms.py`, `sample.py`, `govern/manifest.py`, `stages/build.py`, `cli.py`, `__main__.py`) · เพิ่ม **completeness policy registry** เป็น artifact ที่ 3 เพราะข้อ 4.5 สั่งให้ modal count/threshold ถูก *บันทึก* ไม่ใช่ hardcode และไม่มี registry เดิมรับค่านี้ · stage `build` ผ่านทั้ง 2 symbol (ADVANC 1,968 / KBANK 1,971 แถว ตรง `counts` ของ split registry) รันซ้ำ hash ตรงทุกไฟล์ |
| 2026-09-02 | M6 implement แล้ว (`evaluate/folds.py`, `test_task3_v3_folds.py`, `test_task3_v3_fit_scope.py`) · registry derive 3 folds/24 fit blocks จาก eligible dates และ pin hash เดียวกับ split · แก้ Model A S0 fit population เป็น eligible 847/850 (label-covered ยังคง 907/910) · audit จริงผ่าน `T10-G3/G4` โดยไม่เปิด metric |
| 2026-09-02 | M7 implementation ลงแล้ว (`govern/ledger.py`, `evaluate/baselines.py`, `evaluate/runner.py`, M7 leakage gates และ `test_task3_v3_baselines.py`) · baseline `C00–C04` refit ตาม 24 fit blocks, exact OOF 510, row score หลัง prediction, model artifact hash deterministic และ ledger permit fail closed |
| 2026-09-02 | M8 point estimates ลงแล้ว (`evaluate/metrics.py`, `slices.py`, `test_task3_v3_metrics.py`) · owner อนุมัติแก้ signed error เป็น `P-P_hat` · governed baseline OOF run 10 configs ผ่าน G3/G4/G5 ครบ, artifact 29 ไฟล์/run ตรวจ sidecar ผ่าน, ledger commit แยกก่อน config ถัดไป · C04 RMSE ต่ำสุดทั้งสอง symbol · S2 ไม่ถูกเปิด |
| 2026-09-02 | M9 implementation + governed C05 run ลงแล้ว (`evaluate/models.py`, `inference.py`, `stages/develop.py`) · `C05 / ADVANC / A` ผ่าน G3/G4/G5, 510 OOF rows, model/transform อย่างละ 24 และ artifact 53 รายการตรวจ sidecar ผ่าน · `RMSE=1.2279`, `R²_OS=2.43%`, bootstrap 95% CI `[-0.58%, 5.95%]` จึง `INCONCLUSIVE` · ยังไม่ freeze champion และไม่เปิด S2 |
| 2026-09-03 | รัน ADVANC C06–C08 และ KBANK C05–C08 ครบ 7 candidate runs; algorithmic decisions มี 3 `DEV_ELIGIBLE` และ 4 `INCONCLUSIVE` แต่ ledger records 25–38 ถูก commit รวมใน `cb959d7` หลังรันทั้งคิว ขัดกับข้อ 11.3 · append incident 7 records และ `QUARANTINED` ผลจาก champion selection รอ owner final disposition · ไม่ลบ ledger/artifact, ไม่ rerun และไม่เปิด S2 |
| 2026-09-03 | ปลด blocker `F2`/`F3` แล้วรัน `C09–C19` จนครบ registry — pin `I6`/`I7` (BBL/KTB) เข้า point-in-time snapshot, `PyWavelets==1.9.0` เข้า `src/task3/requirements_task3.txt` + v3 lock, implement `F2` (peer ตัดด้วย $c_t$ ของ symbol เป้าหมาย) และ `F3` (causal `16/db2/J=2/symmetric`), `NC4` เลิก defer · build+audit `FS2`/`FS3` `PASS` · 20 governed develop runs ทุกตัว 510 OOF rows และ G3/G4/G5 `PASS` commit ledger ทุก config · `H*` ตรึง ADVANC `B` / KBANK `A` · budget เต็ม KBANK 20/20 และ ADVANC 18/18 · ยังไม่เลือก/freeze champion และไม่เปิด `S2_SEALED` |
| 2026-09-03 | selection ข้อ 9.1 + freeze ข้อ 11.4 — เพิ่ม `pipeline/govern/freeze.py` และ `records/build_freeze_record.py` เป็น one-shot governed builder (ข้อ 12.2 ตรึง stage list จึงไม่เพิ่ม stage) · เลือกโดยกฎล้วน ไม่มี tie-break: ADVANC `C08/B` RMSE 1.1839287 และ KBANK `C15/A` RMSE 0.4827046 margin ~0.0032 บาททั้งคู่ · เขียน `records/freeze_record.yaml` ครั้งเดียวห้ามทับ · ประตู 6→7 ผ่านครบ · `S2_SEALED` ยังคง `SEALED_NEVER_OPENED` |
| 2026-09-03 | NC3 shifted-target control — เพิ่ม `runner.run_nc3_placebo` (circular shift เฉพาะ `y` โดย feature/row identity/ลำดับแถวไม่เปลี่ยน จึงยังผ่าน fit-scope hash) และแยก block loop เป็น `_fit_and_predict_blocks` ให้ candidate กับ placebo ใช้ร่วมกัน · เพิ่ม `run_role` ใน ledger (นอก identity digest จึงไม่กระทบ `identity_sha256` เดิม) และ `freeze.candidate_results` กรอง negative control ออกจาก selection · รัน 40 placebo ได้ `NOT_SUPPORTED` ทั้งหมด `NC3` `PASS` · บันทึก incident `GOV-10.3_NC_BEFORE_FREEZE` เรื่อง freeze ก่อน NC3 |
