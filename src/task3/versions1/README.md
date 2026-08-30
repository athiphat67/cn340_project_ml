# Task 3 — Price Regression

งานนี้ใช้ทำนาย official raw closing price ของหุ้นในวันเดียวกับ prediction

คู่มือการพัฒนาโมเดลแบบเต็มอยู่ที่ [`MODEL_DEVELOPMENT_GUIDE.md`](MODEL_DEVELOPMENT_GUIDE.md)
และบันทึกผลของแต่ละ Phase อยู่ที่ [`PHASE_LOG.md`](PHASE_LOG.md)
ผล EDA ของ Phase 2 อยู่ที่ [`EDA_REPORT.md`](EDA_REPORT.md)
ผลการเลือก parameterization อยู่ที่ [`MODEL_SELECTION.md`](MODEL_SELECTION.md) และเกณฑ์
รับโมเดลที่ freeze แล้วอยู่ที่ [`ACCEPTANCE_CRITERIA.md`](ACCEPTANCE_CRITERIA.md)
เอกสารนี้เป็นสรุปขอบเขตและวิธีใช้งานโค้ด ไม่ใช่ที่เก็บกฎ — กฎอยู่ในคู่มือและ `AGENTS.md`

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา regression
- target คือ raw/unadjusted closing price หน่วยบาท
- สร้าง prediction เวลา `15:45` และต้องเสร็จก่อน `16:00` ตาม `Asia/Bangkok`
- ใช้ได้เฉพาะ feature และ bar ที่พร้อมจริง ณ `prediction_at`

> ผลของ Phase 1 ยืนยันแล้วว่า ณ `15:45` **ยังไม่มี bar ของวันที่กำลังทำนายเลย**
> feature ทุกตัวจึงต้องมาจาก daily bar ของวันก่อนหน้าที่ปิดสมบูรณ์แล้วเท่านั้น
> รายละเอียดและหลักฐานอยู่ใน [`PHASE_LOG.md`](PHASE_LOG.md)

## โมเดลที่ทดลองได้

- Baseline เช่น Linear Regression
- Tree-based model เช่น Random Forest หรือ Gradient Boosting
- ANN สำหรับ regression — ใช้ `sklearn.neural_network.MLPRegressor` เท่านั้น
  ยังไม่เลือก ANN framework จนกว่าทีมจะตกลงร่วมกัน ตาม `AGENTS.md`

## การประเมินผล

ใช้ MAE เป็น metric หลัก และรายงาน RMSE, MAPE หรือ R² เป็น metric ประกอบตามความเหมาะสม

ควรแสดงกราฟราคาจริงเทียบกับราคาที่โมเดลทำนาย และบันทึก prediction พร้อม model version ใน `data/predictions/`

## สถานะการพัฒนา

| Phase | งาน | Module | สถานะ |
|---|---|---|---|
| 0 | Project scaffolding | `p00_config.py`, `utils.py` | ✅ เสร็จ |
| 1 | Design และ problem framing | `p00_config.py --phase design` | ✅ เสร็จ |
| 2 | Data readiness และ EDA | `p02_data.py` | ✅ เสร็จ |
| 3 | Target definition | `p03_targets.py` | ✅ เสร็จ |
| 4 | Baseline และ target parameterization | `p04_baselines.py` | ✅ เสร็จ |
| 5 | Feature engineering | `p05_features.py` | ✅ เสร็จ |
| 6 | Preprocessing | `p06_preprocess.py` | ✅ เสร็จ |
| 7 | Training และ experiment tracking | `p07_train.py` | ✅ เสร็จ |
| 8 | Tuning และ model selection | `p08_tune.py` | ✅ เสร็จ |
| 9 | Leakage และ behavioral audit | `p09_audit.py` | ⚠️ implement แล้ว / gate ยังไม่ผ่าน |
| 10 | Final evaluation และ reporting | `p10_evaluate.py` | ⬜ ยังไม่เริ่ม |

Phase 1 ไม่มี module ของตัวเอง เพราะเป็นงานยืนยัน contract ที่ใช้ config อยู่แล้ว
จึงอยู่ใน `p00_config.py --phase design` และไม่มี `p01_*.py`

## Protocol Phase 5–10 ที่อนุมัติก่อน implementation

วันที่ `2026-08-26` ได้ review งานวิจัยและปรับเอกสาร Phase 5–10 ก่อนเขียนโค้ด โดยมีแกนหลัก:

- Phase 5 สร้างเฉพาะ train/valid features จาก causal history และตรึง cumulative bundles
  F0–F4; test features จะสร้างครั้งแรกใน Phase 10
- Phase 6 ใช้ Pipeline + ColumnTransformer: continuous ใช้ RobustScaler สำหรับ Ridge/MLP,
  calendar one-hot และ tree passthrough โดย fit learned preprocessing ภายใน fold เท่านั้น
- Phase 7 screen feature bundle ด้วย Ridge บน train folds ก่อนเทียบ Ridge/RF/GB/MLP,
  เก็บทุก trial และ OOF prediction; stochastic model ใช้ seeds 42/43/44
- Phase 8 ใช้ shared date-based expanding folds 5 ช่วง, จำกัด search 12 configurations ต่อ
  symbol จากไม่เกิน 2 families โดยรวม defaults แล้ว และ freeze finalists ไม่เกิน 2 ตัวก่อน
  ประเมิน valid ใน batch เดียว
- Acceptance ใช้ circular moving-block bootstrap 2,000 รอบ block 5, practical skill ≥ 2%
  และ stability gate; ถ้าไม่มีโมเดลผ่านให้ใช้ naive
- Phase 9 replay causal tests, ใช้ shuffled-delta/lag-copy diagnostics ที่เหมาะกับ delta และ
  ห้ามใช้ ablation เปลี่ยนโมเดลโดยไม่ย้อน protocol
- Phase 10 เป็น sealed historical-holdout workflow ผูก code/data/feature/model checksums,
  สร้าง test features ครั้งแรก และห้ามปรับโมเดลหลังเห็น test

รายละเอียดที่เป็น source of truth อยู่ใน [`MODEL_DEVELOPMENT_GUIDE.md`](MODEL_DEVELOPMENT_GUIDE.md)
และ [`ACCEPTANCE_CRITERIA.md`](ACCEPTANCE_CRITERIA.md) โดย Phase 5–9 implement แล้ว แต่
canonical Phase 9 run ยัง fail shuffled-target gate จึงยังห้ามเริ่ม Phase 10

## โครงสร้างโค้ด

```text
src/task3/versions1/
├── p00_config.py  # Phase 0-1 — โหลด config + .env, RUN_ID, seed, logging, paths, argparse
│                  #             และ workload ของ scaffold กับ design
├── p02_data.py    # Phase 2   — readiness ของ split ที่ release แล้ว + EDA บน train
├── p03_targets.py  # Phase 3   — สร้าง target level/delta จาก Master V1 ก่อนแบ่ง split
├── p04_baselines.py # Phase 4  — freeze baseline + เลือก level/delta ด้วย validation
├── p05_features.py  # Phase 5  — causal features + registry + cutoff/test-seal evidence
├── p06_preprocess.py # Phase 6 — Pipeline mapping + fold fit-scope proof
├── p07_train.py   # Phase 7    — bundle screen + candidate training + experiment tracking
├── p08_tune.py    # Phase 8    — bounded tuning + finalist freeze + validation selection
├── p09_audit.py   # Phase 9    — leakage, shuffled-target, lag-copy + behavioral audit
└── utils.py       # cross-cutting — checksum, JSON, atomic write, run manifest
                   #             ไม่ import config เพื่อกัน circular
```

ชื่อ module ขึ้นต้นด้วย `p<เลข Phase สองหลัก>_` เพื่อให้ `ls` เรียงตามลำดับการทำงาน
ใช้ `p` นำหน้าเพราะ Python import ชื่อที่ขึ้นต้นด้วยตัวเลขไม่ได้ — `00_config.py` จะทำให้
`from src.task3.versions1.00_config import ...` เป็น SyntaxError ส่วน `utils.py` ไม่ใส่เลข
เพราะเป็น cross-cutting ไม่ได้เป็นของ Phase ใด

`p00_config.py` เป็นที่เดียวที่อ่าน `configs/default.yaml`, `configs/symbols.yaml` และ `.env`
module อื่นต้องรับค่าผ่าน `Task3Config` ไม่อ่านไฟล์เอง

## วิธีรัน

ใช้ `.venv` ตัวเดียวที่ root ตาม [`CONTRIBUTING.md`](../../../CONTRIBUTING.md) §1 — ห้ามสร้าง venv ใน `src/task3/versions1/`

```bash
source .venv/bin/activate
python -m pip install -r src/task3/versions1/requirements_task3.txt
```

Phase 0 — เขียนหลักฐานว่า scaffold ทำงานได้:

```bash
python -m src.task3.versions1.p00_config --phase scaffold
```

Phase 1 — ยืนยัน contract และรายการฟิลด์ที่ใช้ได้ ณ cutoff:

```bash
python -m src.task3.versions1.p00_config --phase design
```

Phase 2 — ตรวจรับ dataset และทำ EDA เต็มรูปแบบบน train:

```bash
python -m src.task3.versions1.p02_data
```

Phase 3 — สร้าง target level และ delta จาก Final Master V1 ทั้งชุดก่อน apply split:

```bash
python -m src.task3.versions1.p03_targets
```

ผลลัพธ์อยู่ที่ `data/processed/task3/target/<RUN_ID>/` ประกอบด้วย `target_spec.json`,
`target_stats.json` และ `run_manifest.json` โดย `target_stats.json` เก็บ value statistics
เฉพาะ train/valid; test เก็บเฉพาะจำนวนแถวจนกว่าจะถึง Phase 10

`p02_data.py` **ปฏิเสธการอ่านค่าใน `test.parquet`** ด้วย `SealedSplitError` — test ถูกตรวจแค่
checksum, จำนวนแถวและ schema ซึ่งอ่านจาก metadata ของไฟล์ ค่าจริงจะเปิดดูครั้งแรกที่ Phase 10

`valid` ใช้ได้เฉพาะ readiness กับ diagnostic ที่ลงทะเบียนไว้ล่วงหน้า: row count/asymmetry,
min/max ของ `close` และจำนวน/สัดส่วนแถวที่อยู่นอกช่วง train ห้ามสร้างกราฟหรือคำนวณ
mean, return, delta, volatility และ autocorrelation จาก valid

| Argument เพิ่มของ `p02_data.py` | ค่า default |
|---|---|
| `--checksums` | `<split-dir>/split_checksums.json` |
| `--quality` | `<split-dir>/split_quality.json` |
| `--exclusions` | `data/final_data/master-prices-v1/master_prices_v1.exclusions.jsonl` |

Argument ที่ทุก module ใช้ร่วมกัน (ดูทั้งหมดด้วย `--help`):

| Argument | ค่า default | ใช้ทำอะไร |
|---|---|---|
| `--config` | `configs/default.yaml` | contract ของโปรเจกต์ |
| `--symbols-config` | `configs/symbols.yaml` | mapping ของ symbol |
| `--split-dir` | `data/final_data/master-prices-v1-splits` | dataset ที่ release แล้ว |
| `--output-root` | `data/processed/task3` | ที่เก็บ artifact |
| `--run-id` | สร้างใหม่ทุกครั้ง | ใช้ซ้ำ RUN_ID เดิม (จะชนไฟล์เดิมและ fail โดยตั้งใจ) |
| `--code-version` | git HEAD ปัจจุบัน | ค่าที่บันทึกใน manifest |
| `--seed` | `TASK3_SEED` แล้วค่อย `42` | seed ของทุก estimator |
| `--log-level` | `TASK3_LOG_LEVEL` แล้วค่อย `INFO` | ระดับ log |

## Artifact

```text
data/processed/task3/<phase-slug>/<RUN_ID>/
├── run_manifest.json           # ทุก phase ต้องมี — field ตามคู่มือ §C3
└── <ไฟล์ผลลัพธ์ของ phase นั้น>   # เช่น contract_confirmation.json ของ Phase 1
```

`RUN_ID` เป็น UTC timestamp รูปแบบ `YYYYMMDDTHHMMSSffffffZ` แบบเดียวกับ data pipeline
`data/processed/*` ถูก `.gitignore` ทั้งหมด artifact จึงอยู่ **local เท่านั้น** สิ่งที่ commit คือ
โค้ด เทสต์ และสรุปใน [`PHASE_LOG.md`](PHASE_LOG.md)

Phase 2 จอง run directory แบบ exclusive ก่อนเขียน และไฟล์ artifact รวม PNG ใช้การเขียน
แบบ exclusive การรัน Phase 2 ซ้ำด้วย `--run-id` เดิมจึงเกิด `FileExistsError`
ก่อนเปลี่ยนหลักฐานเดิม

Phase 3 อ่าน Final Master V1 และตรวจ SHA-256 จาก manifest/checksum ก่อนสร้าง target โดยไม่แก้
master dataset และไม่เขียน target columns กลับเข้า release เดิม

Phase 4 — สร้าง naive/drift/mean-delta baseline และเปรียบเทียบ level กับ delta:

```bash
python -m src.task3.versions1.p04_baselines
```

ผลลัพธ์อยู่ที่ `data/processed/task3/baseline/<RUN_ID>/` ประกอบด้วย
`baseline_metrics.json`, `parameterization_comparison.json` และ `run_manifest.json`
Phase นี้อ่านเฉพาะแถวก่อน test boundary ผ่าน Parquet filter และผลเลือกคือ `delta` สำหรับ
ทั้ง ADVANC และ KBANK ทั้งนี้ reference models ยังไม่ชนะ naive baseline

Phase 5 — สร้าง causal features จาก pre-test history และเขียนเฉพาะ train/valid artifacts:

```bash
python -m src.task3.versions1.p05_features
```

ผลลัพธ์อยู่ที่ `data/processed/task3/features/<RUN_ID>/` ประกอบด้วย registry, cumulative
bundles F0–F4, `features_train.parquet`, `features_valid.parquet`, cutoff proof, warm-up
report, test-seal attestation และ `run_manifest.json` ฟีเจอร์ทั้งหมดสร้างภายใน symbol จาก
แถวก่อนหน้าเท่านั้น; test features จะสร้างครั้งแรกใน Phase 10

Phase 6 — freeze preprocessing mapping และพิสูจน์ fit scope ของทุก fold:

```bash
python -m src.task3.versions1.p06_preprocess
```

ผลลัพธ์อยู่ที่ `data/processed/task3/preprocess/<RUN_ID>/` ประกอบด้วย
`preprocessing_spec.json`, `fit_scope_proof.json` และ `run_manifest.json` โดย Ridge/MLP
ใช้ `RobustScaler`, tree ใช้ continuous passthrough และทุกโมเดล one-hot ฟีเจอร์ปฏิทิน
learned transformer fit เฉพาะ fold-train หรือ final train; valid ใช้ transform เท่านั้น

Phase 7 — screen cumulative feature bundle แล้วเทรน candidate ด้วย train folds เท่านั้น:

```bash
python -m src.task3.versions1.p07_train
```

ผลลัพธ์อยู่ที่ `data/processed/task3/experiments/<RUN_ID>/` ประกอบด้วย
`experiments.jsonl`, OOF Parquet ต่อ trial, fitted Pipeline `.joblib`,
`model_checksums.json` และ `run_manifest.json` Phase นี้ทำ 5 bundle-screen trials และ
10 model/seed trials ต่อ symbol รวม 30 trials โดยไม่อ่าน external valid หรือ test

Phase 8 — tune สอง family ที่ดีที่สุดและเลือกโมเดลด้วย external valid หนึ่ง batch:

```bash
python -m src.task3.versions1.p08_tune
```

ผลลัพธ์อยู่ที่ `data/processed/task3/selection/<RUN_ID>/` ประกอบด้วย tuning/stability
report, finalist manifest, validation access ledger, train-only slice spec, serialized finalists,
validation predictions และ `selected_model.json` Search ใช้ 12 configurations ต่อ symbol
โดยนับ default จาก Phase 7 แล้ว freeze finalist ก่อนอ่าน valid สำหรับ canonical run ปัจจุบัน
ไม่มี ML finalist ผ่าน acceptance gates จึงเลือก naive persistence ให้ทั้ง ADVANC และ KBANK
โดยยังไม่อ่านหรือ materialize test features

Phase 9 — audit leakage และพฤติกรรมก่อนเปิด sealed test:

```bash
python -m src.task3.versions1.p09_audit
```

ผลลัพธ์อยู่ที่ `data/processed/task3/audit/<RUN_ID>/` เป็นรายงาน feature/causal audit,
shuffled target, lag-copy, behavioral tests, ablation และ test-untouched attestation
canonical run ปัจจุบันผ่านทุก gate ยกเว้น shuffled-target ของ ADVANC finalists: โมเดลที่
shuffle target ไม่มี positive skill และ delta correlation ใกล้ศูนย์ แต่ MAE กลับต่ำกว่า
unshuffled finalists ที่อ่อนอยู่แล้ว จึงคงสถานะ `FAIL` ตามเกณฑ์ที่ freeze และยังไม่เปิด test

## Environment variables

ไม่มี secret — Task 3 อ่านจากไฟล์ Parquet ที่ release แล้วจึงไม่ต้องใช้ credential ใด ๆ
คัดลอก [`.env.example`](.env.example) เป็น `src/task3/versions1/.env` เมื่อต้องการเปลี่ยนค่า

| ตัวแปร | ค่า default | ใช้ทำอะไร |
|---|---|---|
| `TASK3_SEED` | `42` | seed ที่ส่งต่อไป `random_state` ของทุก estimator |
| `TASK3_LOG_LEVEL` | `INFO` | ระดับ log ของ entry point |

## การทดสอบ

```bash
python -m unittest discover -s tests -v
```

เทสต์ของ Task 3 อยู่ที่ `tests/test_task3_p<NN>_*.py` ชื่อคู่กับ module ที่มันทดสอบ ใช้ `unittest` ตามไฟล์เทสต์เดิมของ repo
เทสต์ที่ต้องใช้ artifact จริงใน `data/` จะถูก skip อัตโนมัติเมื่อ checkout ไม่มีไฟล์เหล่านั้น

## สร้างภาพ EDA 14 ภาพ

โค้ดเดิมของ Phase 2 (`p02_data.py`) สร้าง EDA artifact สำหรับการตรวจรับข้อมูล ส่วน
`eda_14_plots.py` เป็นสคริปต์สำหรับสร้างภาพ 14 ภาพโดยเฉพาะ และเขียนไฟล์ลง
`src/task3/versions1/eda_images/` ซึ่งเป็นโฟลเดอร์ส่งมอบภาพ:

```bash
python -m src.task3.versions1.eda_14_plots
```

สามารถเปลี่ยนโฟลเดอร์ปลายทางได้ด้วย `--output-dir` และรันซ้ำได้ ไฟล์ PNG 14 ชื่อเดิมจะถูก
refresh โดยไม่ต้องแก้โค้ด:

```bash
python -m src.task3.versions1.eda_14_plots --output-dir src/task3/versions1/eda_images
```

กราฟเชิงสำรวจทั้งหมดคำนวณจาก `train.parquet` เท่านั้น เพื่อไม่เปิดเผยข้อมูลของ `test` ก่อน
Phase 10 และไม่ใช้ `valid` เพื่อชี้นำการเลือก feature ส่วนภาพ `13_split_overview_metadata.png`
ใช้เพียงจำนวนแถวจาก Parquet metadata และช่วงวันที่จาก config จึงไม่อ่านค่าใน `test` เช่นกัน

### รายการภาพ

| ไฟล์ | คำอธิบาย |
|---|---|
| `01_close_history_train.png` | ราคาปิดของแต่ละหุ้นตามเวลา |
| `02_ohlc_history_train.png` | Open, High, Low และ Close ตามเวลา |
| `03_volume_history_train.png` | ปริมาณการซื้อขายรายวัน |
| `04_moving_average_train.png` | ราคาปิดเทียบกับ trailing moving average 7 และ 30 แถว |
| `05_daily_return_history_train.png` | ผลตอบแทนรายวันเป็นเปอร์เซ็นต์ |
| `06_close_distribution_train.png` | การกระจายตัวของราคาปิด |
| `07_daily_return_distribution_train.png` | การกระจายตัวของผลตอบแทนรายวัน |
| `08_close_boxplot_by_year_train.png` | ช่วงราคาและ outlier แยกตามปี |
| `09_volume_vs_close_train.png` | ความสัมพันธ์เบื้องต้นระหว่าง volume กับราคาปิด |
| `10_correlation_heatmap_train.png` | Correlation ระหว่างตัวแปร OHLCV |
| `11_trading_gap_distribution_train.png` | จำนวนวันปฏิทินระหว่างแถวซื้อขายติดกัน |
| `12_missing_values_train.png` | จำนวน missing values ของแต่ละคอลัมน์ใน train |
| `13_split_overview_metadata.png` | จำนวนแถวและช่วงเวลาของ train/valid/test จาก metadata |
| `14_rolling_volatility_train.png` | ความผันผวน rolling 30 แถวของผลตอบแทน |

กราฟ `Actual vs Predicted` ยังไม่รวมในชุดนี้ เพราะโมเดล Task 3 และ prediction artifact ยัง
ไม่ถูกสร้าง กราฟดังกล่าวควรสร้างใน Phase 10 หลังเปิดค่า test ตาม evaluation protocol
แล้วเท่านั้น
