# Thai Stock Machine Learning Project

> **เริ่มที่นี่ (สำหรับอาจารย์):** รันระบบทำนายทั้งหมดบนเครื่องด้วย Docker Desktop คำสั่งเดียว
>
> ```bash
> docker compose -f deploy/local_pack/compose.yaml up -d --build
> ```
>
> แล้วเปิด http://localhost:7860 · วิธีใช้ทั้งหมดอยู่ใน **[PROFESSOR_GUIDE.md](PROFESSOR_GUIDE.md)**
> (ไม่ต้องทำตาม Quick Start ด้านล่าง ส่วนนั้นสำหรับสมาชิกทีมที่พัฒนาโมเดล)

โปรเจกต์นี้เป็นงาน Machine Learning สำหรับทำนายหุ้นไทย 2 ตัว ได้แก่ **KBANK** และ **ADVANC** โดยออกแบบให้สามารถทดลองหลาย dataset, feature และ algorithm แล้วคัดเลือกโมเดลที่เหมาะสมที่สุดสำหรับการทำนายจริง

เป้าหมายของโปรเจกต์ไม่ใช่เพียงการสร้างโมเดลที่มีคะแนนสูงบนข้อมูลย้อนหลัง แต่ต้องสร้างกระบวนการที่อธิบายได้ ทำซ้ำได้ และใช้ข้อมูลที่มีอยู่จริงก่อนเวลาทำนาย โดยเฉพาะการป้องกัน **data leakage** ในข้อมูลประเภท time series

## Quick Start

โปรเจกต์นี้ใช้ **Python 3.11** ก่อนเริ่มให้ตรวจสอบว่าเครื่องมี Python เวอร์ชันที่ถูกต้อง:

```bash
python3.11 --version
```

### macOS / Linux

```bash
git clone https://github.com/athiphat67/cn340_project_ml.git
cd cn340_project_ml

python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.tasks.txt
```

### Windows PowerShell

```powershell
git clone https://github.com/athiphat67/cn340_project_ml.git
cd cn340_project_ml

py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.tasks.txt
```

สำหรับการพัฒนาระบบที่ใช้งานอยู่ ให้ติดตั้ง dependencies กลางและ requirements ของ Task 2 หรือ Task 3 ตามงานที่ทำ:

```bash
python -m pip install -r src/task2/requirements_task2.txt
python -m pip install -r src/task3/requirements_task3.txt
```

สำหรับงาน `task3-v3` ที่ต้องการ environment เดิมทุก byte (reproducibility ข้อ 12.1) ให้ติดตั้งจาก lock
ที่ pin SHA-256 ของทุก distribution แทน — ไฟล์นี้ผูกกับ CPython 3.11 บน macOS arm64:

```bash
python -m pip install --require-hashes -r requirements-lock-task3-v3.txt
```

เลือกเฉพาะ requirements ของ task ที่รับผิดชอบ จากนั้นตรวจสอบ environment ด้วยคำสั่ง:

```bash
python -c "import joblib, matplotlib, numpy, pandas, sklearn, yaml; from dotenv import load_dotenv; print('Environment ready')"
```

เมื่อทำงานเสร็จ สามารถออกจาก virtual environment ด้วยคำสั่ง `deactivate`

## ระบบทำนาย live (ส่วน data engineering)

ระบบที่ส่งมอบคือ Docker pack ที่รันทั้งหมดบนเครื่องเดียว (ฐานข้อมูล, API และหน้าเว็บ)
ทำนายครบ 8 slot ต่อวัน: Task 2/Task 3 × รอบเช้า/บ่าย × ADVANC/KBANK

| ต้องการ | ดูที่ |
|---|---|
| เปิดใช้ระบบ | [`deploy/local_pack/`](deploy/local_pack/) |
| ไฟล์ไหนคือตัวหลัก ไฟล์ไหนเป็น legacy | [`src/live_fetcher/README.md`](src/live_fetcher/README.md) |
| สัญญาข้อมูลและรอบเวลา | [`docs/LIVE_PREDICTION_CONTRACT.md`](docs/LIVE_PREDICTION_CONTRACT.md) |
| เว็บรีวิวบน Vercel (อ่านอย่างเดียว) | [`docs/REVIEW_DASHBOARD_DEPLOY_HANDOFF.md`](docs/REVIEW_DASHBOARD_DEPLOY_HANDOFF.md) |
| เอกสารเก่าก่อนเดือนธันวาคม 2026 | [`docs/archive/`](docs/archive/) |

## 1. โจทย์ของโปรเจกต์

ระบบที่ใช้งานอยู่ทำนายหุ้นแต่ละตัวด้วย 2 งาน:

| Task | ประเภทปัญหา | ผลลัพธ์ที่ต้องการ |
|---|---|---|
| Task 2 | Binary Classification | ราคาหุ้นจะสูงขึ้นหรือไม่ (`Up`/`Not Up`) |
| Task 3 | Regression | ราคาหุ้นเป้าหมาย |

เงื่อนไขสำคัญของรายวิชา:

- Algorithm ต้องอยู่ในกลุ่ม Machine Learning
- ต้องมี Artificial Neural Network (ANN) อย่างน้อย 1 โมเดล
- สามารถทดลองโมเดลได้หลายตัว แล้วเลือกโมเดลที่ดีที่สุด
- การทำนายรอบมาตรฐานทำเวลา **15:59 น.** และต้องเสร็จก่อน **16:00 น.** ตามเวลาไทย
- ต้องทดสอบการทำนายจริงแบบ blind deployment ในช่วง **26 กันยายน – 25 ตุลาคม 2026**

ดังนั้นระบบปัจจุบันมีผลลัพธ์เชิงตรรกะ 4 ชุด คือ 2 task สำหรับ KBANK และ 2 task สำหรับ ADVANC ทั้งสองงานใช้โค้ดและ pipeline ร่วมกันได้

Task 2 จำแนก `Up` กับ `Not Up` เทียบ raw close ของวันซื้อขายก่อนหน้า และ Task 3 ทำนาย raw close หน่วยบาทของวันเดียวกัน Task 1 เป็นงานเก่าที่เก็บไว้เป็นหลักฐาน coursework และไม่อยู่ในระบบ runtime, scheduling, API หรือ dashboard ปัจจุบัน

## 2. โครงสร้าง repository

```text
cn340_project_ml/
├── configs/
│   ├── default.yaml
│   ├── symbols.yaml
│   └── README.md
├── data/
│   ├── raw/
│   ├── processed/
│   ├── predictions/
│   └── README.md
├── src/
│   ├── task1/
│   ├── task2/
│   ├── task3/
│   └── README.md
├── .env.example
├── .gitignore
└── README.md
```

### `configs/`

เก็บค่าที่ใช้ควบคุมการทดลอง เช่น symbol, data interval, cutoff time, timezone, feature และช่วงเวลาประเมินผล

ไม่ควร hard-code ค่าที่เปลี่ยนบ่อยไว้ใน source code และห้ามเก็บ API key ใน YAML ให้ใช้ `.env` แทน

ดูรายละเอียดเพิ่มเติมที่ [`configs/README.md`](configs/README.md)

### `data/`

เก็บข้อมูลตามลำดับการประมวลผล:

- `raw/` — ข้อมูลต้นฉบับจากแหล่งภายนอก ห้ามแก้ทับ
- `processed/` — ข้อมูลที่ผ่านการตรวจสอบและ preprocessing
- `predictions/` — ผล prediction, actual, model version และ timestamp

ดู data contract และกติกาการจัดการข้อมูลที่ [`data/README.md`](data/README.md)

`src/task1/` ยังคงเป็นไฟล์ coursework เก่าเพื่อเก็บประวัติ แต่ไม่ใช่ส่วนหนึ่งของระบบที่ใช้งานอยู่

### `src/task2/`

โค้ดสำหรับจำแนกว่าราคาปิดจะสูงกว่าวันซื้อขายก่อนหน้าหรือไม่ (`Up`/`Not Up`)

ดูรายละเอียดที่ [`src/task2/README.md`](src/task2/README.md)

### `src/task3/`

โค้ดสำหรับทำนายราคาหุ้น เป็น regression

ดูรายละเอียดที่ [`src/task3/README.md`](src/task3/README.md)

## 3. กลยุทธ์การทดลองโมเดล

โปรเจกต์ควรเริ่มจากโมเดลที่เรียบง่ายเพื่อใช้เป็น baseline แล้วค่อยเพิ่มความซับซ้อน

### Classification

- Logistic Regression เป็น baseline
- Random Forest หรือ Gradient Boosting เป็น tree-based candidate
- ANN แบบ MLP เป็นโมเดลที่ตอบ requirement ของโปรเจกต์

### Regression

- Linear Regression เป็น baseline
- Random Forest หรือ Gradient Boosting เป็น tree-based candidate
- ANN สำหรับ regression

อาจทดลองโมเดลเพิ่มเติม เช่น LSTM ได้ภายหลัง แต่ควรทำ baseline ให้เสร็จก่อน เพราะข้อมูลการเงินมี noise สูงและโมเดลที่ซับซ้อนไม่ได้แปลว่าจะดีกว่าเสมอไป

การเลือกโมเดลจะทำแยกตาม `symbol × task` โดยเลือกจากผลบน validation และรายงานผลบน test set ที่ไม่ถูกใช้ปรับโมเดล

## 4. การแบ่งข้อมูลและการประเมินผล

เนื่องจากข้อมูลหุ้นเป็น time series ห้ามแบ่งข้อมูลด้วย random split แบบทั่วไป

```text
อดีต ─────────────────────────────────── อนาคต
|--------- Train ---------|-- Validation --|---- Test ----|
```

แนวทางที่ใช้:

- Train ใช้สร้างโมเดล
- Validation ใช้เลือก feature, hyperparameter และ model
- Test ใช้ประเมินผลครั้งสุดท้าย
- หากทำได้ ให้ใช้ walk-forward validation เพื่อให้ใกล้เคียงการใช้งานจริง

### Current V1 split

สำหรับ Final Master Dataset V1 ใช้ boundary เดียวกันทั้ง KBANK และ ADVANC:

- Train: `2016-08-25` ถึง `2023-08-25`
- Valid: `2023-08-26` ถึง `2025-02-25`
- Test: `2025-02-26` ถึง `2026-08-25`
- Blind test: ตั้งแต่ `2026-09-26` เป็นต้นไป

การ split ใช้ `trade_date` แบบ chronological และไม่ใส่คอลัมน์ `split` กลับเข้า master dataset
ไฟล์แยกและ evidence อยู่ใน `data/processed/master/master-prices-v1-splits/` เมื่อสร้างแล้ว

### Metrics

Classification:

- Accuracy
- F1-score
- Confusion matrix
- Balanced accuracy หาก class ไม่สมดุล

Regression:

- RMSE ของราคาปิดหน่วยบาทเป็น metric หลัก โดยตัดสินแยกต่อหุ้น
- MAE เป็น metric รองสำหรับวัดขนาดความคลาดเคลื่อนเฉลี่ย
- MSE skill เทียบ baseline B0, B1 และ B2 สำหรับวัดคุณค่าที่เพิ่มจาก baseline
- P95 absolute error สำหรับวัดความเสียหายในวันที่โมเดลพลาดมาก
- Mean signed error สำหรับตรวจ bias ว่าโมเดลทำนายสูงหรือต่ำกว่าจริงอย่างเป็นระบบ
- Error in ticks และสัดส่วน prediction ที่คลาดเคลื่อนไม่เกิน 1 tick สำหรับวัดผลตามขั้นราคา

การเปรียบเทียบ candidate กับ baseline ต้องใช้วันประเมินชุดเดียวกัน และรายงานทั้งคะแนนรวมกับคะแนนราย fold
โดย secondary metrics ใช้ประกอบการวิเคราะห์ ไม่ใช้เปลี่ยนผู้ชนะที่ตัดสินด้วย primary metric หลังเห็นผล

นอกจาก metric ควรรายงานผลแยกตามหุ้นและ task รวมถึงกราฟ prediction เทียบกับ actual สำหรับ regression

#### Live dashboard

Dashboard metrics use canonical recorded outputs, the frozen task targets, and per-task formulas
defined in [Live Prediction Contract](docs/LIVE_PREDICTION_CONTRACT.md#dashboard-evaluation-contract).
The default view is all available history; rolling and custom ranges are optional. Missing
provenance, incomplete reads, or unavailable matched B0 anchors must remain visible as unknown or
incomplete rather than being presented as verified live performance.

#### Operational readiness snapshot (2026-10-18)

Metrics instrumentation completed a full read-only history check (168 prediction rows, 0 outcome
rows), but evaluation data readiness is **blocked**: no verified SET closes or matched actuals were
available, and all 168 historical prediction records had missing or invalid slot identity. Those
unresolved records are excluded from coverage; they are not zero-scoring predictions. The dashboard
reports unavailable metrics instead of a zero score. Whole-history delivery coverage also remains
unknown without a historical activation and schedule ledger; do not estimate it from the current
eight-slot schedule or apply that schedule retroactively to historical days. The current importer and
workflow source do not prove that an import ran or that the workflow is deployed. The importer
defaults to a dry run; `--apply` writes outcomes and requires separate operational approval. The
dashboard has no independent release-event evidence, so persisted timestamps cannot verify user
delivery, and Task 3 OOSR2 remains unavailable without a matching recorded B0 cutoff anchor.

## 5. การป้องกัน Data Leakage

เรื่องนี้เป็นเงื่อนไขสำคัญของโปรเจกต์:

- Feature ต้องใช้เฉพาะข้อมูลที่มีอยู่ก่อนเวลาทำนาย
- Target ของอนาคตห้ามอยู่ใน input
- ห้ามใช้ข้อมูลจาก test set เพื่อเลือกโมเดลหรือปรับ hyperparameter
- ห้ามสุ่มข้อมูล time series ข้ามช่วงเวลา
- Rolling indicator ต้องคำนวณโดยไม่มองข้อมูลอนาคต
- เมื่อทำนายจริง ห้ามนำ actual ที่เพิ่งทราบมาแก้ prediction เดิม
- บันทึก cutoff time และ model version ทุกครั้งที่สร้าง prediction
- สร้าง target ก่อน apply date split; โดยเฉพาะ Task 2 ต้องคงข้อมูลวันซื้อขายก่อนหน้าไว้สำหรับ label
- fit scaler, encoder และ imputer ด้วย train เท่านั้น

### บทเรียนจาก leak remediation ของ Task 3 v3 (`2026-09-02`)

สามข้อนี้เป็นรูปแบบที่ตรวจไม่เจอด้วยการอ่านโค้ดทีละบรรทัด ให้ใช้เป็น checklist:

1. **ขอบเขตเวลาต้องเป็น argument บังคับ ไม่ใช่ default** — loader ที่เขียนว่า
   `max_date=None` แปลว่า "อ่านทั้งหมด" ทำให้การกันข้อมูลอนาคตขึ้นกับการที่ผู้เรียก
   *จำได้* ทุกครั้ง · และต้องกรอง **ตอนอ่าน** (predicate pushdown) ไม่ใช่หลัง
   `to_pandas()` — ไม่งั้นค่าที่ห้ามเห็นเข้ามาอยู่ในโปรเซสไปแล้ว
2. **ค่าที่ derive จากข้อมูลของทั้งวัน ห้ามย้าย cutoff** — `session_close` ที่คำนวณจาก
   `max(bar_end)` ทำให้ cutoff ของวันหนึ่งขึ้นกับแท่งที่จบหลัง cutoff นั้นเอง ค่าแบบนี้
   ใช้ **ตัดทั้งแถวทิ้ง** ได้ (fail closed) แต่ใช้กำหนดว่าจะเห็นข้อมูลถึงไหนไม่ได้
3. **gate ทุกตัวต้องรันหลังการตัดข้อมูล** — validation ที่รันบน frame เต็มทำให้ทั้งความ
   สำเร็จของ run และข้อความ error ขึ้นกับแถวที่ run นั้นไม่มีสิทธิ์เห็น

การทดสอบที่จับสิ่งเหล่านี้ได้คือ metamorphic test ไม่ใช่ unit test: ป้อน FULL กับ
TRUNCATED แล้วผลต้องเท่ากันทุกบิต และ perturb ข้อมูลที่ห้ามเห็นแล้วผลต้องไม่ขยับ ·
ตัวอย่างที่รันได้จริงอยู่ที่ [`tests/test_task3_v3_seal.py`](tests/test_task3_v3_seal.py)

## 6. Git และการทำงานร่วมกัน

- `main` ต้องเป็น branch ที่ทุกคนสามารถ clone และเข้าใจได้
- สร้าง branch ตามงาน เช่น `feature/task2-baseline` หรือ `feature/ann-model`
- Pull Request ควรระบุสิ่งที่เปลี่ยนแปลง วิธีทดสอบ และผล metric ที่เกี่ยวข้อง
- ห้าม commit secret, API key และข้อมูลดิบขนาดใหญ่
- การเปลี่ยนแปลง target, data schema, feature กลาง หรือ evaluation protocol ต้องแจ้งทีมก่อน
- ทุกคนควรอ่าน README ของ folder ที่ตนเองรับผิดชอบก่อนเริ่มแก้ไข

## 7. Deliverables

### Presentation ครั้งที่ 1

- Problem definition
- Data source และ data schema
- Feature ที่จะใช้
- โมเดลและเหตุผลที่เลือก
- วิธีแบ่งข้อมูลและ metric
- วิธีป้องกัน data leakage
- Timeline การทดสอบจริง

### Final Presentation

- ผลการทดลองเปรียบเทียบโมเดล
- โมเดลที่เลือกสำหรับแต่ละหุ้นและ task
- ผล prediction จริงรายวัน
- Metric และกราฟ actual เทียบ prediction
- ปัญหา ข้อจำกัด และแนวทางพัฒนาต่อ

## สถานะปัจจุบัน

Phase 1 master-dataset contract ได้รับอนุมัติเดิมเมื่อ `2026-08-25` และแก้ไขเมื่อ `2026-09-01` โดยกำหนด interval `10m`/`1d` (`10m` แทน `30m`), target ทั้ง 3 task, prediction เวลา `15:45`, deadline ก่อน `16:00`, raw-price policy และ blind-test window แล้ว

Phase 2 ปิดแบบ `PASS_WITH_WARNINGS` สำหรับ **daily (`1d`) coursework release**: เลือกใช้ Yahoo เป็น primary source สำหรับข้อมูลย้อนหลัง 10 ปีของ `KBANK` และ `ADVANC` (`2016-08-25` ถึง `2026-08-25`) และใช้ SET ตรวจสอบราคาปิดในช่วงที่ซ้อนทับกัน โดยทีมยอมรับการเก็บ raw ใน private repository, ยอมรับการไม่มี fallback และกำหนด volume เป็น `Yahoo-reported daily volume`; ส่วน `10m` ได้รับอนุมัติเป็น intraday scope ใหม่ แต่ยังไม่มี final release

Phase 3 ปิดสถานะ `PASS`: เก็บ Yahoo daily raw data แบบ immutable ได้ 2,435 แถวต่อหุ้น พร้อม
manifest, retrieval log, requested/actual coverage และ SHA-256 checksum

Phase 4 ปิดสถานะ `PASS_WITH_WARNINGS`: ตรวจ raw 4,870 แถว, quarantine สี่ OHLC failures
และเก็บ zero-volume 145 แถวเป็น warning โดยไม่แก้ raw ขั้นถัดไปคือ Phase 5 normalization ซึ่ง
ต้อง exclude quarantine ทั้งสี่แถวและรักษา lineage กลับไปยัง raw record

Phase 5 ปิดสถานะ `PASS_WITH_WARNINGS`: normalize เป็น canonical Parquet แล้ว 4,866 แถว
(KBANK 2,432; ADVANC 2,434), exclude quarantine 4 แถว, ไม่มี imputation/forward-fill/
deduplication และมี raw-to-normalized lineage ครบ ขั้นถัดไปคือ Phase 6 reconcile calendar,
corporate actions และ cross-source ก่อนสร้าง master dataset

Phase 6 ปิดสถานะ `PASS_WITH_WARNINGS`: SET sample overlap 117 แถวต่อ symbol มี close
difference เป็นศูนย์ และ source precedence ถูกบันทึกแล้ว แต่ zero-volume 131 แถวยัง unresolved
และ corporate-action events 40 รายการยังไม่ verified กับ SET ครบ จึงยังไม่สร้าง final master dataset

Phase 7 ปิดสถานะ `PASS_WITH_WARNINGS`: สร้าง model-ready draft master dataset 4,721 แถว
(KBANK 2,349; ADVANC 2,372), exclude zero-volume 145 แถวพร้อม reason ledger และผ่าน
schema/key/order/completeness/lineage/checksum validation แล้ว Phase 8 ทำต่อได้บน draft นี้
แต่ final release ยังรอ corporate-action verification

Phase 8 ปิดสถานะ `PASS_WITH_WARNINGS`: cutoff replay เวลา `15:45 Asia/Bangkok` ผ่านทั้งสองหุ้น,
ตัด same-day daily rows ออกและใช้ข้อมูลล่าสุดถึง `2026-08-24` โดยไม่เห็น future/incomplete rows
Phase 9 reproducibility work ทำต่อได้ แต่ final release ยังรอ corporate-action verification

Phase 9 ปิดสถานะ `PASS_WITH_WARNINGS`: rebuild master draft ได้ 4,721 แถวด้วย schema,
symbol counts และ SHA-256 ตรงกับ canonical artifact แบบ byte-identical พร้อม load/secret/
checksum checks และ reproduction instructions แล้ว แต่ release ยังไม่ approved เป็น final

Phase 10 baseline monitor `20260825T141500000000Z` ปิดสถานะ `PASS_WITH_WARNINGS`:
ตรวจ overlap 4,870 แถวแล้วไม่พบ duplicate, revision/backfill, missing row หรือ schema drift,
freshness ถึง `2026-08-25` ผ่าน และ Phase 9 release ยัง reproducible จึงยังไม่ต้องออก dataset
version ใหม่ คำเตือนเดิมจาก Phase 4/6, corporate actions และ final approval ยังคงอยู่

Final Master Dataset V1 ได้รับอนุมัติเมื่อ `2026-08-25` ด้วย exclusion-based policy และส่งมอบ
ใน `data/processed/master/master-prices-v1/` จำนวน 4,721 แถว (KBANK 2,349; ADVANC 2,372)
โดยตัด OHLC-invalid 4 แถวและ zero-volume 145 แถวออกแบบ traceable, ไม่ทำ imputation และ
ตัด `adjusted_close` ออกจาก final schema เนื่องจาก corporate-action verification ยังไม่ครบ
Release มีสถานะ `PASS`, ผ่าน leakage/reproducibility gates และมี `FINAL_REPORT_V1.md` พร้อม
manifest, quality, coverage, lineage, exclusions, checksums, approval และ reproduction evidence
