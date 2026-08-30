# Model Development Guide — Task 3 (Price Regression)

เอกสารนี้เป็นคู่มือสร้างโมเดลของ **Task 3 เท่านั้น** โดยแบ่งงานเป็น Phase ตาม lifecycle ของโปรเจกต์
ตั้งแต่วางโครงโค้ดจนถึงรายงานผลบน test set

โครงสร้างและระดับความเข้มงวดของเอกสารนี้อ้างอิง [`data/docs/MASTER_DATASET_BUILD_GUIDE.md`](../../../data/docs/MASTER_DATASET_BUILD_GUIDE.md)
ซึ่งใช้สร้าง Final Master Dataset V1 มาแล้ว ส่วนการจัดหมวดความรู้อ้างอิงหลักสูตร
[Made With ML](https://madewithml.com/) โดย **ไม่ได้ลอกลำดับบทเรียนมาเป็น Phase ตรง ๆ**
เหตุผลอยู่ในหัวข้อ [การอ้างอิง Made With ML](#การอ้างอิง-made-with-ml)

## สถานะ

| รายการ | ค่า |
|---|---|
| Task | 3 — Regression |
| Symbols | KBANK, ADVANC |
| Input dataset | `master-prices-v1-splits` (derived จาก Final Master V1) |
| ขอบเขตเอกสาร | Phase 0 ถึง Phase 10 — จบที่ **test reporting** |
| นอกขอบเขต | blind-test deployment (`2026-09-26` ถึง `2026-10-25`), serving, monitoring |
| สร้างเมื่อ | 2026-08-26 |

> เอกสารนี้จบที่การรายงานผลบน test set งาน deployment รอบจริงเวลา `15:45` และ blind test
> จะถูกกำหนดเป็นเอกสารแยกเมื่อทีมเปิด scope นั้น

---

## เอกสารที่เกี่ยวข้อง

อ่านก่อนเริ่มงานใน Phase ที่เกี่ยวข้อง ห้ามคัดลอกกฎจากเอกสารเหล่านี้มาเขียนซ้ำที่นี่
ให้อ้างอิงกลับไปที่ต้นทางแทน ตามหลัก "keep each rule in one authoritative place" ใน `AGENTS.md`

| เอกสาร | ใช้ตอน |
|---|---|
| [`README.md`](../../../README.md) | ภาพรวมโจทย์ §1, การแบ่งข้อมูลและ metric §4, กติกา leakage §5 |
| [`AGENTS.md`](../../../AGENTS.md) | approval workflow, ML correctness gates, secrets/data policy |
| [`CONTRIBUTING.md`](../../../CONTRIBUTING.md) | §7 กติกา ML, §8 artifacts, §9 dependency, §10 experiment log |
| [`src/task3/versions1/README.md`](README.md) | ขอบเขตและนิยาม target ของ Task 3 |
| [`data/README.md`](../../../data/README.md) | data contract, V1 evaluation split, กติกา leakage |
| [`data/docs/DATA_DICTIONARY.md`](../../../data/docs/DATA_DICTIONARY.md) | schema, validation gates, downstream target contract §183 |
| [`data/docs/KNOWLEDGE.md`](../../../data/docs/KNOWLEDGE.md) | ความรู้ระดับโปรเจกต์และ financial-data pitfalls |
| [`configs/README.md`](../../../configs/README.md) | กติกาการใช้ config และค่าที่ต้องตกลงร่วมกัน |
| `data/final_data/master-prices-v1/FINAL_REPORT_V1.md` | ข้อจำกัดของ dataset ที่ยอมรับแล้ว (local, ไม่ tracked) |

---

## ขอบเขตและหลักการ

### หลักการที่ใช้ตลอดเอกสาร

1. **ความถูกต้องสำคัญกว่าคะแนน** — ผลที่สูงแต่ตรวจสอบไม่ได้ถือว่าใช้ไม่ได้
2. **เริ่มจากง่ายที่สุดก่อน** — baseline ต้องเสร็จและ freeze ก่อนเทรนโมเดลใด ๆ
3. **ประกาศเกณฑ์ก่อนเห็นผล** — acceptance rule ต้อง commit ก่อนเริ่ม Phase 7
4. **test set แตะครั้งเดียว** — เปิดได้เมื่อ Phase 9 ผ่านเท่านั้น
5. **ทุก Phase ต้องทิ้งหลักฐาน** — artifact ที่มี run id, checksum และ status
6. **ผลดีเกินคาดคือสัญญาณอันตราย** — ต้องสอบสวน leakage ก่อนสรุปว่าดีขึ้น

### สิ่งที่เอกสารนี้ไม่ครอบคลุม

- Task 1 (even/odd) และ Task 2 (up/not up) — มีเอกสารของตัวเอง
- การสร้างหรือแก้ master dataset — จบไปแล้วใน `MASTER_DATASET_BUILD_GUIDE.md`
- `30m` interval — ยัง deferred ตาม Phase 2 ของ data pipeline
- Model serving, CI/CD, production monitoring
- Blind-test deployment

---

## ภาพรวมกระบวนการ

```text
                    ┌──────────────────────────────────────────────┐
                    │  Cross-Cutting Requirements                  │
                    │  Utilities · Testing · Reproducibility · Env │
                    │  ตรวจซ้ำในทุก Phase ไม่ใช่ทำครั้งเดียวจบ         │
                    └──────────────────────────────────────────────┘
                                       ║
   ┌───────────────────────────────────╨────────────────────────────────────┐
   │                                                                        │
Phase 0     Phase 1     Phase 2     Phase 3     Phase 4     Phase 5
Scaffold →  Design  →   Data     →  Target   →  Baseline →  Feature
            & Framing   Readiness   Definition  & Target    Engineering
                        & EDA                   Decision
                                                    │
   ┌────────────────────────────────────────────────┘
   │
Phase 6     Phase 7     Phase 8     Phase 9        Phase 10
Preprocess→ Training →  Tuning   →  Leakage &   →  Final Evaluation
            & Tracking  & Select    Behavioral     & Reporting
                                    Audit ⚠️
                                    (gate ก่อนเปิด test)
```

| Phase | ชื่อ | Gate สำคัญ |
|---|---|---|
| 0 | Project Scaffolding | โครง module + CLI + env scope |
| 1 | Design และ Problem Framing | ยืนยัน contract และข้อจำกัด cutoff |
| 2 | Data Readiness และ Exploration | checksum ตรง + ห้ามเปิด test |
| 3 | Target Definition | ประกาศ level และ delta ทั้งสองแบบ |
| 4 | Baseline และ Target Parameterization Decision | freeze เกณฑ์ + ตัดสิน level/delta ด้วย valid |
| 5 | Feature Engineering | ทุก feature มี lag ≥ 1 พิสูจน์ได้ |
| 6 | Preprocessing | fit ด้วย train เท่านั้น |
| 7 | Model Training และ Experiment Tracking | มี ANN ครบ requirement |
| 8 | Tuning และ Model Selection | เลือกด้วย valid เท่านั้น |
| 9 | Leakage และ Behavioral Audit | **ต้อง PASS ก่อนแตะ test** |
| 10 | Final Evaluation และ Reporting | test เปิดครั้งเดียว |

---

## Cross-Cutting Requirements

> **ส่วนนี้สำคัญที่สุดของเอกสาร**
>
> Utilities, Testing, Reproducibility และ Environment scope **ไม่ใช่ Phase**
> เพราะไม่ใช่งานที่ทำครั้งเดียวแล้วจบ แต่เป็นเงื่อนไขที่ต้องเป็นจริง **ทุก Phase**
>
> ทุก Phase ตั้งแต่ 0 ถึง 10 มีบรรทัด `Cross-cutting gate` อยู่ใน Exit checklist
> ห้ามปิด Phase ใดโดยที่ gate นี้ยังไม่ผ่าน และห้ามผลักงานเหล่านี้ไปทำท้ายโปรเจกต์

### C1. Utilities

อ้างอิง Made With ML §5 — Logging, Documentation, Styling, Pre-commit

| เรื่อง | กติกาในโปรเจกต์นี้ |
|---|---|
| **Logging** | ใช้ `logging` จาก standard library ตั้งค่าที่ `src/task3/versions1/p00_config.py` เขียน log ที่ระดับ workflow (entry point) ไม่ใช่ใน helper function ตามหลักของ Made With ML ที่ว่า ถ้ารู้สึกอยากใส่ log ใน utility function แปลว่า function นั้นควรถูกแตกย่อย |
| **สิ่งที่ต้อง log ทุก run** | `run_id`, ชื่อ workload, input path, จำนวนแถวเข้า/ออก, status, เวลาที่ใช้ |
| **สิ่งที่ห้าม log** | ค่าใด ๆ จาก `.env`, path ที่มี credential, ข้อมูลที่ระบุตัวบุคคล |
| **Documentation** | docstring + type hints ทุก public function — "Code tells you how, comments tell you why" |
| **Styling** | ตามสไตล์ `src/data_ingestion/` ที่มีอยู่: `from __future__ import annotations`, type hints เต็ม, ใช้ `pathlib.Path` ไม่ใช่ str, module docstring บรรทัดแรก |
| **Pre-commit** | repo **ยังไม่มี** pre-commit hook และ CI รันแค่ `compileall -q src` การเพิ่ม `pre-commit`/`ruff`/`black` เป็น dependency change ต้องผ่าน `CONTRIBUTING.md` §9 ห้ามเพิ่มเงียบ ๆ |

**ตรวจทุก Phase:** ทุก public function ที่เพิ่มมี docstring และ type hints · entry point เขียน log `run_id` · `git diff --check` สะอาด

### C2. Testing

อ้างอิง Made With ML §6 — Testing Code / Data / Models

Made With ML แบ่งการทดสอบเป็น 3 ชั้น เราใช้ครบทั้ง 3 ชั้น แต่ **เปลี่ยนเครื่องมือให้ตรงกับ repo**
เพราะเครื่องมือที่คอร์สใช้เป็น dependency ใหม่ทั้งหมด

| ชั้น | Made With ML ใช้ | โปรเจกต์นี้ใช้ | เหตุผล |
|---|---|---|---|
| **Code** | `pytest` + fixtures + parametrize + coverage | `unittest` ใน `tests/test_task3_*.py` | repo มีเทสต์ 11 ไฟล์ที่ใช้ `unittest` ทั้งหมด และ import แบบ `from src.<pkg>.<module> import <fn>` การเปลี่ยนไป pytest เป็น dependency change |
| **Data** | Great Expectations | assertion function ใน `src/task3/versions1/p02_data.py` + เทสต์คู่ | Great Expectations เป็น dependency ใหม่ |
| **Models** | behavioral testing: invariance / directional / minimum functionality | **ใช้แนวคิดตรง ๆ** ดู Phase 9 | แปลงเป็นเวอร์ชัน regression ได้ดี |

**กติกา:**

- ทุก Phase ที่ผลิตโค้ดต้องมีเทสต์ในคอมมิตเดียวกัน ห้ามค้างไว้ทำท้ายโปรเจกต์
- ใช้รูปแบบ Arrange-Act-Assert
- เมื่อเจอ bug ให้เขียนเทสต์ที่จับ bug นั้นก่อนแก้ เพื่อกันการกลับมาเกิดซ้ำ
- Data test ต้องรันกับข้อมูลจริงอย่างน้อยหนึ่งครั้งต่อ Phase ไม่ใช่กับ fixture อย่างเดียว

**คำสั่งที่ต้องรันก่อนปิดทุก Phase:**

```bash
python -m unittest discover -s tests -v
```

⚠️ **CI ปัจจุบันไม่ได้รันเทสต์** — [`.github/workflows/ci.yml`](../../../.github/workflows/ci.yml) ทำเพียง
install dependencies, verify imports และ `compileall -q src` ดังนั้นการรันเทสต์เป็นความรับผิดชอบ
ของผู้พัฒนาก่อนเปิด Pull Request การเพิ่ม test job เข้า CI เป็นข้อเสนอที่ควรยกให้ทีมพิจารณา

**ตรวจทุก Phase:** โค้ดใหม่มีเทสต์คู่ · `python -m unittest discover -s tests` ผ่านทั้งหมด · เทสต์ไม่ต้องต่อเน็ตและไม่แก้ไฟล์ในโปรเจกต์

### C3. Reproducibility

อ้างอิง Made With ML §7 — Versioning

Made With ML บอกว่า reproducibility ต้อง version ทั้ง **code, data และ models** ไม่ใช่แค่โค้ด
เราแมปเป็นวิธีที่ใช้ได้จริงในโปรเจกต์นี้โดยไม่เพิ่ม dependency

| ชั้น | Made With ML | โปรเจกต์นี้ |
|---|---|---|
| Code | Git | Git — บันทึก commit hash เป็น field `code_version` ในทุก artifact |
| Data | DVC / GitLFS / S3 | **SHA-256 ของ input** บันทึกใน manifest (วิธีเดียวกับ data pipeline เดิม) |
| Models | MLflow model registry | `.joblib` เก็บ local (gitignored) + บันทึก checksum และ metrics ใน manifest ที่ commit |

**`run_manifest.json` — ทุก Phase ต้องเขียน มี field ขั้นต่ำ:**

```json
{
  "run_id": "20260826T093000000000Z",
  "phase": "phase-5-features",
  "code_version": "<git rev-parse HEAD>[+uncommitted]",
  "python_version": "3.11.x",
  "config_sha256": "<sha256 ของ configs/default.yaml>",
  "inputs": { "<path>": "<sha256>" },
  "outputs": { "<filename>": "<sha256>" },
  "seed": 42,
  "status": "PASS | PASS_WITH_WARNINGS | FAIL",
  "warnings": []
}
```

**RUN_ID:** UTC timestamp รูปแบบ `YYYYMMDDTHHMMSSffffffZ` แบบเดียวกับ data pipeline
สร้างครั้งเดียวต่อการรันหนึ่งครั้งและใช้เป็นชื่อโฟลเดอร์ output

**Seed:** อ่านจาก config ทุกจุด ห้าม hard-code ในโค้ด กำหนดผ่าน `src/task3/versions1/p00_config.py`
และส่งต่อไปยัง `random_state` ของทุก estimator

**ตรวจทุก Phase:** เขียน `run_manifest.json` ครบ field · input SHA-256 ตรงกับ Phase ก่อนหน้า · รันซ้ำด้วย run id ใหม่แล้วได้ผลเหมือนเดิม (ยกเว้นเวลาและ run id)

### C4. Environment และ Dependency Scope ของ Task 3

> **กฎนี้เข้มงวดเป็นพิเศษ** — Task 3 ต้องไม่ทำให้ Task 1 และ Task 2 พัง

#### Virtual environment

ใช้ `.venv` **ตัวเดียวที่ root ของ repository** ตาม [`CONTRIBUTING.md`](../../../CONTRIBUTING.md) §1
**ห้ามสร้าง venv แยกใน `src/task3/versions1/`** เพราะจะทำให้คำสั่งใน Quick Start ของ `README.md` ใช้ไม่ได้
และทำให้ import `from src.task3.versions1....` ในเทสต์ที่ root ทำงานไม่ตรงกัน

```bash
source .venv/bin/activate
python -m pip install -r src/task3/versions1/requirements_task3.txt
```

#### Dependency

| ประเภท | ใส่ที่ไหน |
|---|---|
| Dependency ที่ทุก task ใช้ร่วม | `requirements.txt` — **Task 3 ห้ามแก้ไฟล์นี้ฝ่ายเดียว** ต้องแจ้งทีมก่อน |
| Dependency ที่ Task 3 ใช้คนเดียว | `src/task3/versions1/requirements_task3.txt` **ใต้บรรทัด** `# Add Task 3-only dependencies below this line.` |

ไฟล์ `src/task3/versions1/requirements_task3.txt` ขึ้นต้นด้วย `-r ../../../requirements.txt` อยู่แล้ว
จึงติดตั้ง shared dependencies ให้อัตโนมัติ **ห้ามลบบรรทัดนั้น**

ขั้นตอนบังคับก่อนเพิ่ม dependency ใด ๆ (ตาม `CONTRIBUTING.md` §9):

1. ตรวจก่อนว่า standard library หรือ package ที่มีอยู่แล้วทำงานนั้นได้ไหม
2. ระบุว่าเป็น shared หรือ task-only
3. เพิ่มลงไฟล์ที่ถูกต้อง
4. สร้าง venv ใหม่แล้วทดสอบติดตั้งจากไฟล์ requirements
5. อธิบายเหตุผลใน Pull Request
6. ยืนยันว่า Task 1 และ Task 2 ยัง install และ import ได้

**สิ่งที่มีอยู่แล้วและเพียงพอสำหรับ Task 3 ทั้งหมด:**
`numpy`, `pandas`, `pyarrow`, `scikit-learn`, `PyYAML`, `python-dotenv`, `matplotlib`, `joblib`

**ANN ใช้ `sklearn.neural_network.MLPRegressor`** — ไม่ต้องเพิ่ม dependency
`AGENTS.md` และ `CONTRIBUTING.md` §9 ระบุตรงกันว่า **ห้ามเลือกหรือเพิ่ม ANN framework
จนกว่าทีมจะตกลงร่วมกัน** ดังนั้น PyTorch, TensorFlow และ Keras อยู่นอกขอบเขตจนกว่าจะมีมติทีม

#### Secrets และ environment variables

| ไฟล์ | ใช้ทำอะไร |
|---|---|
| `src/task3/versions1/.env.example` | เก็บ **ชื่อ** ตัวแปรและค่าตัวอย่างที่ไม่เป็นความลับของ Task 3 เท่านั้น |
| `src/task3/versions1/.env` | ค่าจริงในเครื่องผู้พัฒนา — ถูก `.gitignore` ห้าม commit |
| `.env.example` ที่ root | ตัวแปรระดับ repo — **Task 3 ห้ามเพิ่มตัวแปรของตัวเองที่นี่** |

- โหลดด้วย `python-dotenv` ใน `src/task3/versions1/p00_config.py` เท่านั้น ไม่กระจายไปหลายไฟล์
- ห้ามพิมพ์ค่า secret ลง log, error message, เทสต์ หรือ artifact
- ห้ามใส่ API key หรือ secret ใน YAML — `configs/README.md` ระบุไว้ชัด
- Task 3 ตามสถาปัตยกรรมปัจจุบัน **ไม่ต้องใช้ credential ใด ๆ** เพราะอ่านจากไฟล์ Parquet ที่ release แล้ว
  ถ้าอนาคตต้องใช้ ให้เพิ่มชื่อตัวแปรใน `src/task3/versions1/.env.example` พร้อมคำอธิบาย
- ถ้าเผลอ commit secret ให้หยุดใช้ทันที แจ้งทีม และ revoke หรือ rotate การลบไฟล์ออกจาก
  commit ล่าสุดไม่ได้ลบ secret ออกจาก history ที่ push ไปแล้ว

#### ขอบเขตไฟล์ที่ Task 3 แก้ได้

| แก้ได้ | ต้องขออนุมัติทีมก่อน |
|---|---|
| `src/task3/versions1/**` | `configs/default.yaml` — กระทบทุก task |
| `tests/test_task3_*.py` | `requirements.txt` — shared |
| `data/processed/task3/**` (local) | `src/data_ingestion/**` — pipeline ที่ปิดงานแล้ว |
| | `data/final_data/**` — release ที่อนุมัติแล้ว ถือเป็น read-only |

**ตรวจทุก Phase:** ไม่มี dependency ใหม่ที่ไม่ผ่านอนุมัติ · ไม่แตะ `requirements.txt` และ `configs/` โดยไม่ได้รับอนุมัติ · ไม่มี secret ใน diff · Task 1 และ Task 2 ยัง import ได้

---

## การอ้างอิง Made With ML

### ทำไมไม่เรียงบทเรียนเป็น Phase ตรง ๆ

หลักสูตร Made With ML เรียงตาม **ลำดับการสอน** ไม่ใช่ลำดับการทำงานจริง ถ้านำมาเรียงเป็น Phase
ตรง ๆ จะได้คู่มือที่ผิดสำหรับโปรเจกต์นี้อย่างน้อย 3 จุด:

1. **Utilities, Testing และ Reproducibility ถูกสอนเป็นหมวดท้าย ๆ** แต่ในงานจริงต้องทำตั้งแต่
   บรรทัดแรก ถ้ารอทำท้ายโปรเจกต์จะได้โค้ดที่เทสต์ไม่ได้และทำซ้ำไม่ได้ จึงยกออกมาเป็น
   [Cross-Cutting Requirements](#cross-cutting-requirements)
2. **หมวด Data ในคอร์สคือการสร้าง dataset** แต่โปรเจกต์นี้ data pipeline ปิดงานไปแล้ว
   (Final Master V1 อนุมัติ `2026-08-25`) Phase Data ของเราจึงเป็นการ **ตรวจรับ** ไม่ใช่สร้าง
3. **หมวด Production อยู่นอกขอบเขต** ที่ทีมกำหนดไว้ว่าเอกสารนี้จบที่ test reporting

### บทเรียนที่ใช้และใช้ที่ไหน

| Made With ML Lesson | ใช้ใน Phase | ใช้แนวคิดอะไร |
|---|---|---|
| Design › Setup | 0 | โครง repo และ environment |
| Developing › **Scripting** | 0 | notebook → script: stateless, linear execution, testable; layout `config` / `data` / `train` / `tune` / `evaluate` / `utils` |
| Developing › **CLI** | 0 | ทุก workload เรียกจาก command line ได้ ทำให้ execution ทำซ้ำและตรวจสอบย้อนหลังได้ |
| Design › **Systems design** | 1, 4 | คำถามที่ต้องตอบก่อนสร้าง, เชื่อม objective กับ metric ที่วัดได้, หลัก **"Manual before ML"** |
| Data › **Preparation** | 2 | บทบาทของ train/validation/test และคำเตือนเรื่อง random shuffle กับ time series |
| Data › **Exploration** | 2 | EDA มีหน้าที่ตอบว่าข้อมูลเพียงพอต่อโจทย์หรือไม่ และต้องทำซ้ำเมื่อ distribution เปลี่ยน |
| Data › **Preprocessing** | 5, 6 | แยก **global** (ไม่ขึ้นกับ split) ออกจาก **local** (เรียนค่าจาก train เท่านั้น) — เป็นเส้นแบ่ง leakage ที่สำคัญที่สุด |
| Model › **Training** | 4, 7 | ไล่จาก random → rule-based → simple ML → complex; เพิ่มความซับซ้อนเพื่อ *แก้ข้อจำกัดที่ระบุได้* เท่านั้น; "keep the model constant and iterate on the dataset" |
| Model › **Tracking** | 7 | track parameters, metrics, artifacts เพื่อ organization, reproducibility และ iteration |
| Model › **Tuning** | 8 | "just because something is a hyperparameter doesn't mean we need to tune it" |
| Model › **Evaluation** | 10 | coarse-grained → fine-grained → **slicing** → interpretability; behavioral testing เป็นชั้นหนึ่งของ evaluation |
| Testing › **Code / Data / Models** | Cross-cutting C2 + Phase 9 | 3 ชั้นการทดสอบ และ behavioral testing (invariance / directional / minimum functionality) |
| Utilities › Logging, Documentation, Styling, Pre-commit | Cross-cutting C1 | — |
| Reproducibility › **Versioning** | Cross-cutting C3 | version ทั้ง code, data และ models ไม่ใช่แค่โค้ด |

### บทเรียนที่จงใจไม่ใช้

| บทเรียน | เหตุผล |
|---|---|
| Data › Distributed (Ray Data) | ข้อมูล 4,721 แถว ประมาณ 1 MB — `pandas` เพียงพอ การเพิ่ม Ray คือความซับซ้อนที่ไม่แก้ปัญหาใด |
| Model › Serving | นอกขอบเขต — เอกสารนี้จบที่ test reporting |
| Production › Jobs & Services, CI/CD, Monitoring, Data engineering | นอกขอบเขต และ data monitoring ทำไปแล้วใน Phase 10 ของ data pipeline |
| Foundations › CNN, RNN, Embeddings, Attention, Transformers | ไม่เกี่ยวกับ tabular regression ขนาด 4.7K แถว |
| Foundations › PyTorch | ยังเลือก ANN framework ไม่ได้จนกว่าทีมจะอนุมัติ |

### เครื่องมือที่ยืมแนวคิดแต่ไม่ติดตั้ง

ทุกตัวด้านล่างเป็น dependency ใหม่ซึ่งต้องผ่าน `CONTRIBUTING.md` §9 เราจึง **ใช้แนวคิด
แต่ implement ด้วยของที่มีอยู่**

| Made With ML ใช้ | เราใช้แทน |
|---|---|
| MLflow (experiment tracking) | `experiments.jsonl` — 1 บรรทัด 1 run พร้อม field ครบตาม `CONTRIBUTING.md` §10 |
| Ray Tune + HyperOptSearch | shared date-based expanding splitter + bounded grid search ที่เขียนเอง |
| Great Expectations | assertion function + `unittest` |
| Typer | `argparse` (แบบเดียวกับ `src/data_ingestion/*.py`) |
| DVC | SHA-256 checksum ใน manifest |

---

## ต้องเขียน code ที่ไหน

โครงสร้าง module ปรับจาก Made With ML › Scripting ให้เข้ากับรูปแบบของ `src/data_ingestion/`
ที่มีอยู่แล้วในโปรเจกต์

```text
src/task3/versions1/
├── __init__.py
├── p00_config.py      # Phase 0-1  configs/default.yaml + .env, seed, paths, RUN_ID, logging
├── p02_data.py        # Phase 2    โหลด split + readiness/checksum checks
├── p03_targets.py     # Phase 3    target level + delta + reconstruct
├── p04_baselines.py   # Phase 4    naive / drift / mean-delta + parameterization decision
├── p05_features.py    # Phase 5    feature engineering + registry + cutoff proof
├── p06_preprocess.py  # Phase 6    sklearn Pipeline (fit train เท่านั้น)
├── p07_train.py       # Phase 7    เทรน candidates + experiments.jsonl
├── p08_tune.py        # Phase 8    date-based rolling-origin search + model selection
├── p09_audit.py       # Phase 9    leakage + behavioral tests
├── p10_evaluate.py    # Phase 10   test evaluation + slices + plots + report
└── utils.py           # cross-cutting  json_bytes, file_sha256, write_new, run_manifest

tests/
├── test_task3_p00_config.py
├── test_task3_p02_data.py
├── test_task3_p03_targets.py
├── test_task3_p04_baselines.py
├── test_task3_p05_features.py
├── test_task3_p06_preprocess.py
├── test_task3_p07_train.py
├── test_task3_p08_tune.py
├── test_task3_p09_audit.py
└── test_task3_p10_evaluate.py
```

**กติกาการตั้งชื่อ:** module ของ Phase ไหนขึ้นต้นด้วย `p<เลข Phase สองหลัก>_` เพื่อให้
`ls src/task3/versions1/` เรียงตามลำดับการทำงานจริง ใช้ `p` นำหน้าเพราะ **Python import ชื่อ module
ที่ขึ้นต้นด้วยตัวเลขไม่ได้** — `00_config.py` จะทำให้ `from src.task3.versions1.00_config import ...`
เป็น SyntaxError ส่วน `utils.py` ไม่ใส่เลขเพราะเป็น cross-cutting ไม่ได้เป็นของ Phase ใด

### กติกาของ module

- ทุก module มี `main()` และ `argparse` เพื่อให้เรียกจาก command line ได้
  ตามรูปแบบเดียวกับ `src/data_ingestion/split_master_dataset.py`
- `p00_config.py` เก็บเฉพาะ setup ที่ใช้ร่วมกันหลาย workload ไม่ใช่ config เฉพาะงานใดงานหนึ่ง
- `utils.py` มีไว้กัน circular import — ฟังก์ชันที่หลาย module ใช้ร่วมกันอยู่ที่นี่
- ห้ามให้ logic ที่ต้องทำซ้ำอยู่ใน notebook อย่างเดียว ตาม `src/README.md`
- `p11_predict.py` **ยังไม่สร้างในขอบเขตนี้** จะเพิ่มเมื่อทีมเปิด scope blind-test deployment

### รูปแบบการเรียก

```bash
python -m src.task3.versions1.p<NN>_<module> --config configs/default.yaml --code-version "$(git rev-parse --short HEAD)"
```

### ที่เก็บ artifact

```text
data/processed/task3/<phase-slug>/<RUN_ID>/
```

`.gitignore` ครอบ `data/processed/*` ทั้งหมด artifact จึงอยู่ **local เท่านั้น**
สิ่งที่ commit คือ **โค้ด, เทสต์, config และสรุปแบบ markdown** ตาม `CONTRIBUTING.md` §8
ที่ระบุว่าให้ commit reusable code และสรุปขนาดเล็ก ไม่ใช่ model หรือ output ขนาดใหญ่

---

# Phase 0 — Project Scaffolding

## 1. ต้องทำอะไร

- สร้าง `src/task3/versions1/__init__.py`, `p00_config.py`, `utils.py`
- `p00_config.py` ต้องทำได้: อ่าน `configs/default.yaml` และ `configs/symbols.yaml`, โหลด `.env`
  ของ Task 3, สร้าง `RUN_ID`, กำหนด `SEED`, ตั้งค่า logging, ให้ path ของ input/output
- `utils.py` ต้องมี: `file_sha256`, `json_bytes`, `write_new` (ห้ามเขียนทับไฟล์เดิม),
  `build_run_manifest`
- วางโครง `argparse` ให้ทุก module ที่จะสร้างในภายหลัง
- ตรวจว่า `src/task3/versions1/requirements_task3.txt` ยังมี `-r ../../../requirements.txt` และ
  ยังไม่มี dependency เพิ่ม

## 2. ทำไปเพื่ออะไร

เพื่อให้ทุก Phase ถัดไปมี "ที่เขียนโค้ด" ที่ชัดเจน และรันซ้ำได้จาก command line ตั้งแต่วันแรก

Made With ML ระบุเหตุผล 3 ข้อที่ต้องย้ายจาก notebook มาเป็น script: **stateless** (ไม่พึ่ง
global memory), **linear execution** (ไม่มีปัญหารัน cell สลับลำดับ) และ **testability**
ถ้าไม่วางโครงตั้งแต่ต้น โค้ดจะโตในรูปแบบที่เทสต์ไม่ได้ แล้วต้องรื้อทีหลัง

การมี `RUN_ID` และ `run_manifest` ตั้งแต่ Phase 0 ทำให้ requirement เรื่อง reproducibility
เป็นเรื่องอัตโนมัติ ไม่ใช่เรื่องที่ต้องจำ

## 3. บทเรียนจาก Made With ML

- **Developing › Scripting** — เหตุผลของการเลิกใช้ notebook เป็น production logic และ layout
  ของ package (`config.py`, `data.py`, `train.py`, `tune.py`, `evaluate.py`, `utils.py`)
  คอร์สอธิบายว่า `config` เก็บ setup ที่ใช้ร่วม ส่วน `utils` มีไว้กัน circular dependency
- **Developing › CLI** — การทำให้ workload เรียกได้จาก terminal ทำให้คนที่ไม่รู้โครงสร้างโค้ด
  ก็ใช้งานได้ และทำให้ execution ทำซ้ำและ audit ได้
  (คอร์สใช้ Typer เราใช้ `argparse` ตามเหตุผลใน [เครื่องมือที่ยืมแนวคิดแต่ไม่ติดตั้ง](#เครื่องมือที่ยืมแนวคิดแต่ไม่ติดตั้ง))
- **Utilities › Logging** — ตั้งค่า logging แบบ dictionary ที่จุดเดียว และ log ที่ระดับ workflow
- **Design › Setup** — ยืนยัน Python 3.11 และ environment ก่อนเริ่ม

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/__init__.py` | ทำให้ package import ได้ |
| `src/task3/versions1/p00_config.py` | โหลด YAML + `.env`, `RUN_ID`, `SEED`, logging, paths |
| `src/task3/versions1/utils.py` | checksum, json, atomic write, run manifest |
| `tests/test_task3_p00_config.py` | ทดสอบการอ่าน config, การสร้าง RUN_ID, seed |

## 5. Output ที่ต้องได้

- `src/task3/versions1/{__init__,config,utils}.py` (commit)
- `tests/test_task3_p00_config.py` (commit)
- `data/processed/task3/scaffold/<RUN_ID>/run_manifest.json` — พิสูจน์ว่า pipeline เขียน manifest ได้

## 6. Exit checklist

- [ ] `python -c "import src.task3.versions1.p00_config"` ทำงานบน Python 3.11
- [ ] `python -m compileall -q src` ผ่าน (เป็นเช็คเดียวกับที่ CI รัน)
- [ ] เรียก `--help` ของ module ได้และแสดง argument ครบ
- [ ] `SEED` และ path ทั้งหมดอ่านจาก config ไม่มี hard-code ในโค้ด
- [ ] logging เขียน `run_id` ได้จริง ทดสอบด้วยการรันหนึ่งครั้ง
- [ ] `write_new` ปฏิเสธการเขียนทับไฟล์ที่มีอยู่แล้ว (มีเทสต์ยืนยัน)
- [ ] `run_manifest.json` มี field ครบตาม [C3](#c3-reproducibility)
- **Cross-cutting gate**
  - [ ] C1 — docstring และ type hints ครบทุก public function
  - [ ] C2 — `python -m unittest discover -s tests` ผ่านทั้งหมด
  - [ ] C3 — เขียน `run_manifest.json` ได้
  - [ ] C4 — ไม่มี dependency ใหม่ · ไม่แก้ `requirements.txt` · ไม่สร้าง venv ใน `src/task3/versions1/` · ไม่แตะ `.env.example` ที่ root

---

# Phase 1 — Design และ Problem Framing

## 1. ต้องทำอะไร

- อ่านและยืนยัน contract ทั้ง 5 ข้อจาก `configs/default.yaml`:
  1. target: `targets.task3` = `same_day_raw_close`, price basis `raw`, หน่วย THB
  2. cutoff: `prediction.scheduled_time` = `15:45:00`, deadline exclusive `16:00:00`
  3. split boundaries ใน `data.evaluation_splits`
  4. `prediction.require_complete_bars` = `true`
  5. blind test เริ่ม `2026-09-26`
- อ่าน **fields-at-cutoff matrix** ที่ Phase 8 ของ data pipeline อนุมัติไว้ ที่
  `data/processed/acceptance/<RUN_ID>/fields_at_cutoff_matrix.json`
- สรุปข้อจำกัดที่มีผลต่อการออกแบบ feature ให้ทีมเข้าใจตรงกัน
- ตั้ง reference list สำหรับงาน regression

## 2. ทำไปเพื่ออะไร

Made With ML › Systems design บอกว่าต้องตอบคำถามพื้นฐานให้ได้ก่อนลงมือสร้าง ไม่อย่างนั้น
จะสร้างสิ่งที่ใช้ไม่ได้ในสภาพจริง คำถามที่ต้องตอบสำหรับ Task 3 คือ

- ทำนายอะไร — ราคาปิด raw ของวันเดียวกับที่ทำนาย หน่วยบาท
- ด้วยข้อมูลที่มีจริง ณ เวลาไหน — `15:45` ตามเวลา `Asia/Bangkok`
- วัดผลด้วยอะไร — MAE เป็นหลัก, RMSE เป็นรอง
- เทียบกับอะไรจึงจะบอกได้ว่าดี — naive baseline (ดู Phase 4)

**ข้อค้นพบที่สำคัญที่สุดของ Phase นี้:** fields-at-cutoff matrix ระบุว่าฟิลด์ `open`, `high`,
`low`, `close`, `volume` ทั้งหมดมีสถานะ `available_when: next_prediction_day` พร้อมกฎว่า
`"Use only from completed prior daily bars."` และ `close` มีหมายเหตุชัดเจนว่า
`"Same-day official close is unavailable at the 15:45 prediction cutoff."`

แปลว่า **ณ เวลา 15:45 เราไม่มีข้อมูลของวันที่กำลังทำนายเลยแม้แต่ราคาเปิด** เพราะ dataset
เป็น daily bar และ bar ของวันนั้นยังไม่สมบูรณ์ (`is_complete` เป็น gate ที่ต้องเป็น true)
ทุก feature ของ Task 3 จึงต้องมาจากแถวก่อนหน้าเท่านั้น ข้อจำกัดนี้เป็นตัวกำหนดทั้ง Phase 5

นอกจากนี้ `adjusted_close` มีสถานะ `NOT_APPROVED` พร้อมกฎว่าห้ามใช้เป็น feature หรือ target
จนกว่า corporate-action ledger จะครบ และฟิลด์นี้ถูกตัดออกจาก schema ของ V1 ไปแล้ว

## 3. บทเรียนจาก Made With ML

- **Design › Systems design** — กรอบคำถามก่อนสร้าง: มีข้อมูลอะไรและสม่ำเสมอไหม, metric ไหน
  สะท้อนสิ่งที่เราสนใจจริง, จะประเมินอย่างไร, มี data leak หรือไม่ คอร์สย้ำหลัก
  **"Manual before ML"** คือให้พิสูจน์ด้วยระบบง่าย ๆ ก่อนเพิ่มความซับซ้อน — หลักนี้กลายเป็น
  Phase 4 ของเรา
- **Design › Product** — เชื่อมเป้าหมายเชิงคุณภาพเข้ากับ metric เชิงปริมาณที่โมเดล optimize ได้

## 4. เขียน code ที่ไหน

Phase นี้ **ไม่มีโค้ดใหม่** เป็นงานอ่านและยืนยัน อาจเขียน script สั้น ๆ ใน `src/task3/versions1/p00_config.py`
เพื่อ dump ค่า contract ออกมาเป็น JSON สำหรับตรวจสอบ

## 5. Output ที่ต้องได้

- `data/processed/task3/design/<RUN_ID>/contract_confirmation.json` — ค่าที่อ่านได้จาก config
  พร้อม `config_sha256` และรายการฟิลด์ที่ใช้ได้/ไม่ได้ ณ cutoff
- หัวข้อ [References](#references) ในเอกสารนี้ (commit)

## 6. Exit checklist

- [ ] ระบุได้ว่า ณ `15:45` ฟิลด์ใดใช้ได้และใช้ไม่ได้ พร้อมอ้างอิงไฟล์ต้นทาง
- [ ] `contract_confirmation.json` ตรงกับ `configs/default.yaml` ทุกค่า
- [ ] ยืนยันว่า `adjusted_close` เป็น `NOT_APPROVED` และไม่มีใน schema ของ V1
- [ ] ยืนยันว่าไม่มี fundamental field ใน dataset — ถ้าจะเพิ่มในอนาคตต้องใช้ publication time ไม่ใช่ period end
- [ ] reference list ครอบคลุมอย่างน้อย 3 ด้าน: baseline, metric และ leakage
- [ ] ทีมเข้าใจตรงกันว่า feature ทั้งหมดจะเป็น lagged
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่านตามนิยามในหัวข้อ Cross-Cutting Requirements

---

# Phase 2 — Data Readiness และ Exploration

## 1. ต้องทำอะไร

### 2.1 Readiness — ตรวจรับข้อมูล

- โหลด `data/final_data/master-prices-v1-splits/{train,valid,test}.parquet`
- ตรวจ SHA-256 ของทั้ง 3 ไฟล์กับ `split_checksums.json`
- ตรวจจำนวนแถวกับ `SPLIT_REPORT.md`: train 3,404 · valid 601 · test 716
- ตรวจ schema 18 คอลัมน์ และตรวจว่า **ไม่มี** คอลัมน์ `adjusted_close`, `target`, `feature`, `split`
- ตรวจว่า `interval` เป็น `1d` ทั้งหมด และ `is_complete` เป็น `true` ทั้งหมด
- ตรวจว่าไม่มีแถวที่ `trade_date` >= `2026-09-26` (เขตของ blind test)

### 2.2 Exploration — EDA เต็มรูปแบบบน train เท่านั้น

- การกระจายของราคาปิดและผลตอบแทนรายวัน แยกตาม symbol
- โครงสร้างช่องว่าง: `prev_gap_days` = จำนวนวันระหว่างแถวปัจจุบันกับแถวก่อนหน้า
- เปรียบเทียบลักษณะของ KBANK และ ADVANC
- ตรวจว่า price level กับ price delta มีพฤติกรรมต่างกันอย่างไร เพื่อเตรียมข้อมูลให้ Phase 3 และ 4
- `valid` อนุญาตเฉพาะ diagnostic ที่ลงทะเบียนไว้ล่วงหน้า: จำนวนแถวแยก symbol,
  ความไม่สมมาตรของ trade date, min/max ของ `close` และจำนวน/สัดส่วนแถวที่อยู่นอกช่วง train
- บันทึกความต่างของช่วงราคา train/valid เป็น known limitation โดยห้ามคำนวณ mean, return,
  delta, volatility, autocorrelation หรือสร้างกราฟจาก `valid`

> **ห้ามเปิดดูค่าใน `test.parquet`**
>
> `valid` เปิดดู readiness และ diagnostic ที่ลงทะเบียนไว้ด้านบนเท่านั้น ส่วน `test` ให้ตรวจได้แค่
> checksum, จำนวนแถวและ schema ห้ามพล็อตกราฟหรือดูสถิติของค่าใน test
>
> เหตุผล: การมองกราฟ test แล้วเลือก feature คือ leakage ที่ผ่านสมองคน ซึ่ง automated test
> จับไม่ได้และย้อนกลับไม่ได้ด้วย เมื่อเห็นแล้วเห็นเลย

## 2. ทำไปเพื่ออะไร

**Readiness** — เพื่อพิสูจน์ว่าเราใช้ข้อมูลชุดเดียวกับที่ทีม release และอนุมัติจริง ไม่ใช่ไฟล์ที่
ถูกแก้ระหว่างทาง นี่เป็นเงื่อนไขของการทำซ้ำได้ ถ้า checksum ไม่ตรง ผลการทดลองทั้งหมด
หลังจากนี้อ้างอิงอะไรไม่ได้

**Exploration** — Made With ML ระบุว่า EDA มีหน้าที่ตอบว่า *ข้อมูลเพียงพอต่อโจทย์หรือไม่*
ไม่ใช่แค่ทำกราฟให้สวย และต้องทำซ้ำเมื่อ distribution เปลี่ยน ซึ่งตรงกับสถานการณ์ของเรา
เพราะช่วงราคาของแต่ละ split ต่างกันมาก

## 3. บทเรียนจาก Made With ML

- **Data › Preparation** — บทบาทของ train/validation/test และคำเตือนไม่ให้ใช้ random shuffle
  กับข้อมูลที่มีลำดับเวลา ซึ่ง `data/KNOWLEDGE.md` ของเราบันทึกไว้แล้ว
- **Data › Exploration** — EDA ตอบคำถามว่าข้อมูลพอไหม และต้องทำซ้ำเมื่อ distribution เปลี่ยน
- **Testing › Data** — ตรวจข้อมูลด้วยชุดความคาดหวังที่เขียนเป็นโค้ด (schema, uniqueness,
  type, null) ก่อนส่งต่อไปยังขั้นถัดไป เราเขียนเป็น assertion + `unittest` แทน Great Expectations

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p02_data.py` | `load_split()`, `verify_checksums()`, `assert_schema()`, `compute_gaps()` |
| `tests/test_task3_p02_data.py` | ทดสอบว่า assertion จับ schema ผิด, checksum ไม่ตรง และแถว blind test ได้ |

## 5. Output ที่ต้องได้

- `data/processed/task3/eda/<RUN_ID>/data_readiness.json` — checksum, counts, schema, status
- `data/processed/task3/eda/<RUN_ID>/eda_train_summary.json` — สถิติของ train แยกตาม symbol
- `data/processed/task3/eda/<RUN_ID>/gap_distribution.json`
- `data/processed/task3/eda/<RUN_ID>/plots/*.png`
- `src/task3/versions1/EDA_REPORT.md` (commit) — สรุปสั้น พร้อมข้อสังเกตที่มีผลต่อการออกแบบ

## 6. Exit checklist

- [ ] SHA-256 ของ 3 ไฟล์ตรงกับ `split_checksums.json`
- [ ] จำนวนแถวตรงกับ `SPLIT_REPORT.md` (3,404 / 601 / 716)
- [ ] schema ครบ 18 คอลัมน์ และไม่มี `adjusted_close` / `target` / `feature` / `split`
- [ ] `interval` เป็น `1d` และ `is_complete` เป็น `true` ทั้งหมด
- [ ] ไม่มีแถวที่ `trade_date` อยู่ในเขต blind test
- [ ] **`grep -rn "test" src/task3/versions1/ | grep -i parquet` ยืนยันว่าไม่มีโค้ดใน Phase นี้อ่านค่าใน `test.parquet`** และผ่าน code review อีกชั้น
- [ ] มีตาราง gap distribution แยกตาม symbol
- [ ] บันทึกความต่างของช่วงราคาระหว่าง split ไว้เป็น known limitation พร้อมตัวเลข
- [ ] valid มีเฉพาะ row-count/asymmetry และ close-range diagnostic ที่ลงทะเบียนไว้ ไม่มีกราฟ
  หรือสถิติ mean/return/delta/volatility/autocorrelation
- [ ] บันทึกว่า valid ของสองหุ้นมีจำนวนแถวไม่เท่ากัน พร้อมอธิบายว่ามาจาก exclusion ที่ไม่สมมาตร
- [ ] ระบุแล้วว่าจะสร้าง 1 โมเดลต่อ symbol รวม 2 โมเดล ไม่ pool ข้าม symbol
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 3 — Target Definition

## 1. ต้องทำอะไร

### 3.1 Reporting target — ห้ามเปลี่ยน

```text
y_t = close_t          หน่วย: บาท (THB)
```

ตรงตาม `configs/default.yaml` → `targets.task3` (`same_day_raw_close`, price basis `raw`)
**metric ทุกตัวรายงานบนสเกลนี้เสมอ** ไม่ว่าโมเดลจะเรียนอะไรภายใน

### 3.2 Modeling parameterization — ประกาศทั้งสองแบบ

เตรียมทั้งสองแบบให้พร้อมใช้ โดย **ยังไม่ตัดสินว่าจะใช้แบบไหน** การตัดสินเกิดที่ Phase 4
ด้วยตัวเลขจาก validation

```text
Level:
    target     = close_t
    prediction = model(features)

Delta:
    target     = close_t - close_(t-1)
    prediction = close_(t-1) + model(features)
```

### 3.3 แหล่ง input ที่บังคับ

> **ต้องสร้าง target จาก Final Master V1 ทั้งชุดก่อน แล้วจึง apply split boundary**
> ห้ามสร้าง target แยกจากไฟล์ `train.parquet` / `valid.parquet` / `test.parquet` ทีละไฟล์

```text
ถูก:  data/final_data/master-prices-v1/master_prices_v1.parquet
      → เรียงตามเวลาภายในแต่ละ symbol
      → สร้าง close_(t-1), delta
      → apply boundary จาก configs/default.yaml
      → ได้ target ของ train / valid / test

ผิด:  โหลด train.parquet, valid.parquet, test.parquet แยกกัน แล้วสร้าง delta ในแต่ละไฟล์
```

**เหตุผล:** ถ้าสร้างแยกทีละไฟล์ **แถวแรกของ valid และของ test จะไม่มี `close_(t-1)`**
เพราะแถวก่อนหน้าอยู่คนละไฟล์ ผลคือจะได้อย่างใดอย่างหนึ่งใน 2 กรณี ซึ่งผิดทั้งคู่:

1. แถวแรกของ valid/test ถูกตัดทิ้ง — เสียข้อมูลที่ใช้ได้จริง และทำให้จำนวนแถวไม่ตรงกับ
   `SPLIT_REPORT.md`
2. `delta` ของแถวนั้นถูกคำนวณผิดหรือถูกเติมค่า — ทำให้ target ผิดตั้งแต่ต้นทาง

**นี่ไม่ใช่ leakage** เพราะ `close_(t-1)` เป็นข้อมูลอดีตที่ทราบแล้วจริง ณ เวลาทำนาย
การที่แถวแรกของ valid ใช้ราคาปิดของวันสุดท้ายใน train คือสิ่งที่เกิดขึ้นจริงในการทำนายรอบนั้น
หลักการเดียวกันนี้ใช้กับ feature ใน [Phase 5](#52-ลำดับการสร้างที่ถูกต้อง) ด้วย

**ผลที่ตามมา:** มีเพียง **แถวแรกสุดของแต่ละ symbol ในทั้ง dataset** เท่านั้นที่ไม่มี
`close_(t-1)` คือ 2 แถว (KBANK 1 + ADVANC 1) ซึ่งอยู่ต้น train ไม่ใช่ต้น valid หรือ test

ต้อง verify ว่า input SHA-256 ตรงกับ `master_prices_v1.parquet` และ boundary ที่ apply แล้ว
ให้จำนวนแถวตรงกับ `SPLIT_REPORT.md` ทุก split

### 3.4 งานที่ต้องทำ

- โหลด master V1 ทั้งชุดและ verify checksum
- เขียนฟังก์ชันสร้าง target ทั้งสองแบบบน series ที่ต่อเนื่อง
- เขียนฟังก์ชัน reconstruct จาก delta กลับเป็นราคา และทดสอบว่าได้ค่าเดิมทุกแถว
- `close_(t-1)` ต้องเป็นแถวก่อนหน้า **ภายใน symbol เดียวกัน** และเป็นแถวที่มีอยู่จริงใน dataset
- apply split boundary **หลัง** สร้าง target แล้ว และตรวจจำนวนแถวกับ `SPLIT_REPORT.md`
- แถวแรกสุดของแต่ละ symbol ไม่มี `close_(t-1)` ต้องตัดออกและบันทึกจำนวน
- บันทึกสถิติของ delta แยกตาม symbol และ split เพื่อใช้ใน Phase 4

## 2. ทำไปเพื่ออะไร

เพื่อแยกให้ชัดระหว่าง **สิ่งที่เราสัญญาว่าจะทำนาย** (contract) กับ **วิธีที่โมเดลเรียนรู้**
(parameterization)

ราคาหุ้นเป็นข้อมูลที่ระดับของมันเปลี่ยนไปตามเวลา การให้โมเดลเรียน "ราคา" ตรง ๆ กับการให้เรียน
"ส่วนต่างของราคา" เป็นสองปัญหาที่มีความยากต่างกันมาก แต่ทั้งสองแบบให้ผลลัพธ์สุดท้ายเป็นราคา
เป็นบาทเหมือนกัน จึงเปรียบเทียบกันได้อย่างยุติธรรม

**การเปลี่ยน parameterization ไม่ใช่การเปลี่ยน target contract** — `targets.task3` ใน
`configs/default.yaml` ไม่ถูกแก้ สิ่งที่เปลี่ยนคือรูปแบบภายในของโมเดล เทียบได้กับการ scale
feature ก่อนเข้าโมเดลแล้ว inverse กลับ

อย่างไรก็ตาม เพื่อความโปร่งใส ให้ถือว่าการเลือก parameterization เป็นเรื่องที่ต้องบันทึกและ
แจ้งทีม ตาม `CONTRIBUTING.md` §7 ที่ระบุว่าการเปลี่ยน protocol ต้องได้รับความเห็นชอบและ
อัปเดตเอกสาร

## 3. บทเรียนจาก Made With ML

- **Design › Systems design** — การเชื่อม objective เข้ากับ metric ที่โมเดล optimize ได้จริง
  คอร์สแยก **capability** (สิ่งที่โมเดล optimize เช่น loss) ออกจาก **alignment**
  (สิ่งที่เราต้องการจริง เช่น MAE บนราคา) การมี reporting target แยกจาก modeling target
  คือการทำให้ความต่างนี้ชัดเจนและวัดได้
- **Data › Preprocessing** — target transformation เป็น global operation ที่คำนวณจากข้อมูล
  ในแถวและแถวก่อนหน้าเท่านั้น ไม่ได้เรียนค่าจากทั้ง dataset จึงทำก่อน split ได้

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p03_targets.py` | `build_target_level()`, `build_target_delta()`, `reconstruct_from_delta()`, `target_stats()` |
| `tests/test_task3_p03_targets.py` | ทดสอบ reconstruct ตรง 100%, ทดสอบว่าไม่ข้าม symbol, ทดสอบว่าแถวแรกของ valid/test ยังมี `close_(t-1)` เมื่อสร้างจาก master ทั้งชุด, ทดสอบการตัดแถวแรกสุดของ symbol |

## 5. Output ที่ต้องได้

- `data/processed/task3/target/<RUN_ID>/target_spec.json` — นิยาม, สูตรทั้งสองแบบ,
  จำนวนแถวที่ตัด, reporting metric scale
- `data/processed/task3/target/<RUN_ID>/target_stats.json` — สถิติของ delta แยก symbol และ split

## 6. Exit checklist

- [ ] reporting target = `close_t` หน่วยบาท ตรงกับ `configs/default.yaml` → `targets.task3`
- [ ] **สร้าง target จาก master V1 ทั้งชุดก่อน apply boundary** และ verify input SHA-256
- [ ] จำนวนแถวของแต่ละ split หลัง apply boundary ตรงกับ `SPLIT_REPORT.md`
- [ ] แถวแรกของ valid และของ test **มี** `close_(t-1)` ครบ — มีเทสต์ยืนยันว่าไม่ถูกตัดทิ้ง
- [ ] มีทั้ง level และ delta พร้อมใช้ และยังไม่ตัดสินว่าจะใช้แบบไหน
- [ ] `reconstruct_from_delta()` คืนค่าเท่าราคาเดิมทุกแถว มีเทสต์ยืนยัน
- [ ] `close_(t-1)` ไม่ข้าม symbol — มีเทสต์ยืนยันด้วยข้อมูลสองหุ้นที่วันซ้อนกัน
- [ ] จำนวนแถวที่ตัด (แถวแรกของแต่ละ symbol) ถูกบันทึกพร้อมเหตุผล
- [ ] บันทึกไว้แล้วว่าแถวก่อนหน้าอาจห่างมากกว่าหนึ่งวันทำการ และจะจัดการใน Phase 5 ด้วย `prev_gap_days`
- [ ] แจ้งทีมเรื่องการเตรียมสอง parameterization และบันทึกใน `MODEL_SELECTION.md` ภายหลัง
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 4 — Baseline และ Target Parameterization Decision

> Phase นี้ทำสองอย่างที่ต้องเสร็จก่อนเทรนโมเดลจริง: **สร้างเส้นชัย** และ **เลือก parameterization**

## 1. ต้องทำอะไร

### 4.1 สร้าง baseline

| Baseline | นิยาม |
|---|---|
| **Naive (persistence)** | `ŷ_t = close_(t-1)` — ทำนายว่าราคาไม่เปลี่ยน |
| **Drift** | `ŷ_t = close_(t-1) + ค่าเฉลี่ยการเปลี่ยนแปลงต่อวันที่คำนวณจาก train` |
| **Mean-delta** | `ŷ_t = close_(t-1) + mean(Δ) ของ train` |

คำนวณ MAE, RMSE, MAPE บน train และ valid แยกตาม symbol — **ยังไม่แตะ test**

### 4.2 นิยาม MASE และ Skill Score

ต้องแยกสองตัวชี้วัดนี้ออกจากกันให้ชัด เพราะตอบคนละคำถามและคำนวณคนละแบบ

#### MASE — ตัวหารมาจาก train เท่านั้น

ตาม Hyndman & Koehler (2006) ตัวหารของ MASE คือ **in-sample one-step naive MAE
ที่คำนวณจาก training period เท่านั้น** และคำนวณ **แยกต่อ symbol**

```text
scale_symbol = mean( abs( close_train[t] - close_train[t-1] ) )      # train เท่านั้น

MASE_train = MAE_train / scale_symbol
MASE_valid = MAE_valid / scale_symbol      # ใช้ scale ตัวเดิมจาก train
MASE_test  = MAE_test  / scale_symbol      # ใช้ scale ตัวเดิมจาก train
```

> **ห้ามใช้ MAE ของ naive ใน valid หรือ test เป็นตัวหารของ split ตัวเอง**
>
> ถ้าทำแบบนั้น ตัวหารจะเปลี่ยนไปทุก split ทำให้ค่า MASE ของแต่ละ split เทียบกันไม่ได้
> และไม่ใช่ MASE ตามนิยามมาตรฐาน

**กติกาการคำนวณ `scale_symbol`:**

- คำนวณจาก `close` ของ train **หลัง** apply การตัดแถวทั้งหมดแล้ว บน series ที่เรียงตามเวลา
- คำนวณแยกต่อ symbol เสมอ — KBANK และ ADVANC มีระดับราคาต่างกันมาก
- ผลต่างคิดจากแถวที่ติดกันใน dataset ซึ่งอาจห่างกันมากกว่าหนึ่งวันทำการ ให้บันทึกไว้เป็น
  ข้อจำกัดของค่า scale
- **คำนวณครั้งเดียวใน Phase 4 แล้ว freeze** เก็บลง `baseline_metrics.json` และใช้ค่าเดิมนี้
  ตลอดทั้ง Phase 7, 8 และ 10 ห้ามคำนวณใหม่

การอ่านค่า: `MASE < 1` แปลว่าดีกว่าความยากพื้นฐานที่วัดจาก train ไม่ได้แปลว่าชนะ naive
บน split นั้นโดยตรง คำถามหลังนี้ตอบด้วย skill score ด้านล่าง

#### Skill Score — เทียบกับ naive บน split เดียวกัน

```text
skill_split = 1 - ( MAE_model_split / MAE_naive_split )
```

- `skill > 0` — ชนะ naive บน split นั้น
- `skill = 0` — เสมอ naive
- `skill < 0` — แพ้ naive

ตัวนี้ใช้ตอบคำถาม "โมเดลชนะการทายว่าราคาไม่เปลี่ยนหรือไม่" และเป็นตัวที่ใช้ใน
acceptance criteria ของ §4.4

**ต้องรายงานทั้งสองค่าเสมอ** — MASE เพื่อเทียบข้าม split และข้าม symbol,
skill score เพื่อตัดสินว่าชนะ baseline บน split นั้นจริงไหม

### 4.3 ตัดสิน Target Parameterization ด้วยตัวเลข

รันเปรียบเทียบ level กับ delta ภายใต้เงื่อนไขที่คุมตัวแปรได้:

**กติกาการรัน**

1. ใช้ feature ชุดเดียวกัน, split เดียวกัน และ seed เดียวกันทั้งสองแบบ
2. ใช้โมเดลอ้างอิงชุดเดียวกัน อย่างน้อย: Linear Regression และ Random Forest
3. เปรียบเทียบด้วย **ราคาที่ reconstruct กลับมาแล้วเสมอ** ไม่เทียบบนสเกลของ target
   ที่ต่างกัน

```text
MAE(predicted_close, actual_close)
RMSE(predicted_close, actual_close)
MASE เทียบกับ lag-1 naive
```

4. บันทึกเพิ่มเติมทุกครั้ง: **ค่าสูงสุดที่โมเดลทำนายได้** เทียบกับ **ค่าสูงสุดจริงใน validation**
   และ **ค่าสูงสุดของ target ใน train** เพื่อดูว่าเกิดปัญหา extrapolation หรือไม่

**กติกาการเลือก**

1. รันโมเดลชุดเดียวกันด้วย feature, split และ seed เดียวกัน
2. เปรียบเทียบ level กับ delta บน **validation** เท่านั้น
3. ถ้า level เกิดปัญหา extrapolation หรือมี MAE แย่กว่าอย่างชัดเจน → เลือก delta
4. ถ้าผลใกล้กัน → เลือกวิธีที่ง่ายและเสถียรกว่า
5. ถ้าโมเดลที่ดีที่สุดยังแพ้ naive → รายงานตรง ๆ ว่ายังไม่ชนะ baseline ห้ามตกแต่ง

### 4.4 Freeze acceptance criteria

เขียน `src/task3/versions1/ACCEPTANCE_CRITERIA.md` แล้ว commit **ก่อน** เริ่ม Phase 7

> **Protocol amendment 2026-08-26:** canonical Phase 4 run ใช้ paired row bootstrap เป็น
> diagnostic ตาม implementation เดิม หลัง research review และก่อน implement Phase 5
> ทีมแทน statistical gate สำหรับ Phase 8 ด้วย moving-block bootstrap ด้านล่าง
> baseline values และ delta decision เดิมไม่เปลี่ยน ส่วนฟังก์ชันใหม่จะ implement/test ใน Phase 8

> **สิ่งที่ freeze คือ *กฎและพารามิเตอร์ของกฎ* ไม่ใช่ *ผลลัพธ์***
>
> กฎอ้างอิงค่าที่จะวัดได้จริงใน Phase 8 ได้ ตราบใดที่ **ตัวกฎ, ค่าขีดแบ่ง, จำนวน fold,
> จำนวน seed และวิธีทดสอบ** ถูกกำหนดครบตั้งแต่ Phase 4 และไม่ถูกแก้ภายหลัง
> การเขียนกฎที่อ้างการวัดใน Phase 8 จึงไม่ใช่ตรรกะวน แต่ต้องระบุพารามิเตอร์ให้ครบตอนนี้

#### เกณฑ์ที่ต้องกำหนดเป็นตัวเลข

**1. เกณฑ์นัยสำคัญทางสถิติ — circular moving-block bootstrap**

ใช้ absolute error รายแถวของโมเดลเทียบกับของ naive บน valid แบบจับคู่ (paired)

```text
d_i = |e_naive_i| - |e_model_i|          # บวก = โมเดลดีกว่าในแถวนั้น

bootstrap difference series ตามลำดับ trade_date ภายใน symbol:
  B          = 2000 รอบ
  block      = 5 trading rows แบบ circular moving blocks
  seed       = 42 จาก frozen protocol
  ระดับ CI   = 95%  (percentile 2.5 และ 97.5)

ผ่านเกณฑ์เมื่อ: ขอบล่างของ CI ของ mean(d_i) > 0
```

ใช้ bootstrap ที่เขียนด้วย `numpy` — **ไม่เพิ่ม dependency** contiguous block ช่วยรักษา
serial dependence ระยะสั้นได้ดีกว่า row-wise resampling แต่ block length 5 ยังเป็นสมมติฐาน
ที่ freeze ไว้ จึงต้องรายงานข้อจำกัดและผ่านข้อ 2 กับข้อ 3 ควบคู่กัน

**2. เกณฑ์นัยสำคัญเชิงปฏิบัติ — ค่าขีดแบ่งที่ตายตัว**

```text
skill_valid = 1 - (MAE_model_valid / MAE_naive_valid)

ผ่านเกณฑ์เมื่อ: skill_valid >= 0.02      # ดีกว่า naive อย่างน้อย 2%
```

เหตุผลที่ต้องมีข้อนี้เพิ่มจากข้อ 1: การชนะที่ 0.2% อาจมีนัยทางสถิติแต่ไม่มีความหมายทางปฏิบัติ
และไม่คุ้มกับความซับซ้อนที่เพิ่มขึ้น

**3. เกณฑ์ความเสถียร — วัดใน Phase 8 ด้วยโปรโตคอลที่กำหนดไว้ตรงนี้**

```text
โปรโตคอลที่ freeze ตั้งแต่ตอนนี้:
  splitter          = shared date-based expanding window ตามตาราง Phase 8 §8.1
  n_splits          = 5
  seeds             = 42, 43, 44 สำหรับ stochastic models
  สถิติที่ใช้ตัดสิน  = median ของ skill ข้าม fold x seed

ผ่านเกณฑ์เมื่อ:
  median(skill) >= 0.02
  และ median skill ข้าม seed เป็นบวกในอย่างน้อย 4 จาก 5 fold
  และ std ของ per-seed median-fold skill <= 0.02
```

**4. ลำดับการตัดสิน**

โมเดลจะถูกเลือกได้ต่อเมื่อ **ผ่านครบทั้งข้อ 1, 2 และ 3** ถ้าผ่านไม่ครบให้ถือว่าไม่ชนะ baseline

#### สิ่งที่ต้องระบุใน `ACCEPTANCE_CRITERIA.md`

- ค่า MAE ของ naive บน train และ valid แยกตาม symbol
- ค่า `scale_symbol` ที่ freeze แล้วตาม §4.2 แยกตาม symbol
- เกณฑ์ทั้ง 4 ข้อข้างบนพร้อมพารามิเตอร์ครบ (B, block length, seed, ระดับ CI,
  ค่าขีดแบ่ง, date folds และจำนวน seed)
- parameterization ที่เลือกพร้อมหลักฐาน
- สิ่งที่จะทำถ้าไม่มีโมเดลใดผ่านเกณฑ์ — คือเลือก naive เป็น production model และรายงานตรง ๆ
- ข้อความยืนยันว่าเอกสารนี้จะไม่ถูกแก้หลัง Phase 7 เริ่ม และจะตรวจด้วย `git log`

## 2. ทำไปเพื่ออะไร

**Baseline** — เพื่อให้มีเส้นชัยที่ freeze ไว้ก่อนเห็นผลโมเดล ป้องกันการย้ายเส้นชัยทีหลัง
ซึ่งเป็นวิธีที่คนหลอกตัวเองได้ง่ายที่สุดในงาน ML

naive baseline สำคัญเป็นพิเศษกับราคาหุ้นรายวัน เพราะราคาพรุ่งนี้ใกล้เคียงราคาวันนี้มาก
โมเดลที่ได้ MAE ดูดีอาจแค่เรียนรู้ที่จะ "ทำนายราคาเมื่อวาน" ซึ่งไม่ได้เพิ่มคุณค่าอะไร
ถ้าไม่มี baseline เทียบ เราจะแยกสองกรณีนี้ไม่ออก

**Parameterization decision** — เพื่อให้การเลือกเป็นเรื่องของหลักฐาน ไม่ใช่ความเชื่อ
และเพื่อให้มีข้อมูลตอบคำถามว่า "ทำไมไม่ทำนายราคาตรง ๆ" ได้ด้วยตัวเลขจาก validation ของเราเอง

### เหตุผลเชิงกลไกที่ต้องตรวจ extrapolation

**Random Forest และ Decision Tree** มีข้อจำกัดด้านการ extrapolate โดยโครงสร้าง เพราะ
prediction คือค่าเฉลี่ยของ training targets ที่ตกใน leaf เดียวกัน ค่าที่ทำนายได้จึงอยู่ในช่วง
ของ target ที่เห็นตอน train เสมอ ไม่ว่าจะปรับ hyperparameter อย่างไร

**Gradient Boosting เป็น additive model** — prediction คือผลรวมของ base learners หลายตัว
จึง **ไม่ได้ถูกจำกัดโดยโครงสร้างแบบเดียวกับ Random Forest** พฤติกรรมจริงขึ้นกับ implementation,
learning rate และจำนวน estimators **ห้ามเหมารวมว่า bounded เหมือน Random Forest**
ให้ตรวจสอบจากผลการทดลองจริงในหัวข้อ 4.3 ข้อ 4

**Linear model** extrapolate ได้ตามนิยาม แต่มีความเสี่ยงของตัวเอง คือถ้าความสัมพันธ์
เปลี่ยนไปตามเวลา การ extrapolate อาจพาไปผิดทางได้ไกล

### เหตุผลที่ delta มักช่วย และข้อควรระวัง

delta มัก **มี distribution ที่เสถียรกว่า price level** เพราะเป็นค่าที่แกว่งรอบศูนย์แทนที่จะ
ไต่ระดับไปตามเวลา แต่ **ต้องตรวจสอบด้วย validation และ drift analysis** ไม่ควรสรุปว่า
delta เป็น stationary โดยอัตโนมัติ — ความผันผวนของ delta เองก็เปลี่ยนไปตามช่วงเวลาได้
(volatility clustering) ให้ตรวจสถิติของ delta แยกตาม split ใน Phase 3 ประกอบการตัดสินใจ

## 3. บทเรียนจาก Made With ML

- **Model › Training** — คอร์สไล่ baseline จาก random → rule-based → simple ML → complex
  และย้ำว่า *"Ideally, we would start with the simplest possible baseline and slowly add
  complexity"* naive baseline ของเราเทียบได้กับ rule-based baseline ในคอร์ส
- **Design › Systems design** — หลัก **"Manual before ML"** คือพิสูจน์ด้วยระบบง่ายที่สุดก่อน
  Phase นี้คือการทำตามหลักนั้นอย่างเป็นระบบ
- **Model › Evaluation** — กำหนดลำดับความสำคัญของ metric ตั้งแต่ต้น และอย่า optimize
  metric เดียวจนเกินพอดี

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p04_baselines.py` | `naive()`, `drift()`, `mean_delta()`, `train_scale()`, `mase()`, `skill_score()`, `paired_bootstrap_ci()`, `compare_parameterization()` |
| `tests/test_task3_p04_baselines.py` | ทดสอบว่า `mase()` ใช้ตัวหารจาก train เท่านั้น, ทดสอบ `skill_score()`, ทดสอบ `paired_bootstrap_ci()` ว่าให้ผลเดิมเมื่อ seed เดิม, ทดสอบว่า naive ไม่ fit อะไรจาก valid, ทดสอบ edge case แถวแรก |

## 5. Output ที่ต้องได้

- `data/processed/task3/baseline/<RUN_ID>/baseline_metrics.json` — ต่อ baseline × symbol × split (train, valid)
- `data/processed/task3/baseline/<RUN_ID>/parameterization_comparison.json` — level vs delta
  พร้อม MAE, RMSE, MASE, ค่าสูงสุดที่ทำนายได้, ค่าสูงสุดจริง และ ค่าสูงสุดของ target ใน train
- `src/task3/versions1/ACCEPTANCE_CRITERIA.md` (commit) — เกณฑ์ที่ freeze แล้ว

## 6. Exit checklist

- [ ] มี MAE ของ naive บน train และ valid ครบทั้งสอง symbol
- [ ] `scale_symbol` คำนวณจาก **train เท่านั้น** แยกต่อ symbol และ freeze ลง `baseline_metrics.json`
- [ ] มีเทสต์ยืนยันว่า `mase()` ไม่ได้ใช้ naive MAE ของ valid หรือ test เป็นตัวหาร
- [ ] `skill_score()` ถูกนิยามแยกจาก MASE และมีเทสต์
- [ ] canonical Phase 4 `paired_bootstrap_ci()` ผ่านเทสต์เดิม และ amendment ระบุชัดว่า
      `moving_block_bootstrap_ci()` ต้อง implement/test ใน Phase 8 ก่อนใช้ตัดสิน
- [ ] เกณฑ์ทั้ง 4 ข้อใน §4.4 ระบุพารามิเตอร์ครบเป็นตัวเลข ไม่มีคำที่ไม่มีนิยามเช่น "อย่างมีนัย"
- [ ] baseline ไม่ได้ fit ค่าใด ๆ จาก valid หรือ test
- [ ] เปรียบเทียบ level กับ delta ด้วย feature, split และ seed เดียวกัน
- [ ] เปรียบเทียบบน **ราคาที่ reconstruct แล้ว** ทั้งสองแบบ
- [ ] บันทึกค่าสูงสุดที่โมเดลทำนายได้เทียบกับค่าสูงสุดจริงและ target สูงสุดใน train
- [ ] ตรวจพฤติกรรม extrapolation ของ Gradient Boosting จากผลจริง ไม่ใช่จากการอนุมาน
- [ ] เลือก parameterization ตามกติกา 5 ข้อ พร้อมเขียนเหตุผลเป็นข้อความ
- [ ] มีคำเตือนในเอกสารว่า R² และ MAPE บน price level ตีความผิดได้ง่าย เพราะราคามีแนวโน้ม
- [ ] `ACCEPTANCE_CRITERIA.md` commit แล้ว **ก่อน** เริ่ม Phase 7
- [ ] ไม่มีตัวเลขจาก test set ปรากฏใน output ของ Phase นี้
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 5 — Feature Engineering

## 1. ต้องทำอะไร

### 5.1 กฎเหล็ก

> **feature ของแถว `t` ต้องคำนวณจากแถวที่มี `trade_date` น้อยกว่า `t` เท่านั้น ไม่มีข้อยกเว้น**
>
> รวมถึง `open_t`, `high_t`, `low_t`, `volume_t` ของแถวเดียวกันด้วย เพราะ fields-at-cutoff
> matrix ระบุว่าฟิลด์เหล่านี้ใช้ได้ก็ต่อเมื่อมาจาก *completed prior daily bars*

### 5.2 ลำดับการสร้างที่ถูกต้อง

```text
ถูกใน Phase 5:
      อ่านเฉพาะแถวก่อน test boundary → เรียงตามเวลาในแต่ละ symbol → สร้าง lag/rolling
      → ตัด warm-up → apply train/valid boundary → ได้ features_{train,valid}

ผิด:  โหลด train.parquet / valid.parquet / test.parquet แยกกัน → สร้าง feature ในแต่ละไฟล์
ผิด:  อ่านหรือ materialize feature ของ test ก่อนผ่าน Phase 9
```

**เหตุผล:** ถ้าสร้าง feature แยกทีละไฟล์ แถวต้น ๆ ของ valid และ test จะมองไม่เห็นแถวท้าย
ของ split ก่อนหน้า ทำให้ lag/rolling แถวต้น valid เป็น NaN แล้วมักจบด้วยการที่มีคน
เติมค่าผิดวิธีหรือทิ้งข้อมูลที่ควรใช้ได้

**นี่ไม่ใช่ leakage** เพราะ lag และ rolling มองย้อนหลังอย่างเดียว การที่แถวแรกของ valid
ใช้ราคาปิดของวันสุดท้ายใน train เป็นสิ่งที่เกิดขึ้นจริงในการทำนายรอบนั้น ๆ อยู่แล้ว

**สิ่งที่เป็น leakage** คือการ **เรียนค่า** จากทั้ง dataset เช่น fit scaler ด้วย mean/std
ของทุก split ซึ่งอยู่ใน Phase 6 และมีกฎคุมแยกต่างหาก

ใน Phase 5 อนุญาตให้ valid ใช้ historical context จากท้าย train แต่ยัง **ห้ามอ่านค่า test**
เมื่อถึง Phase 10 จึงเรียกฟังก์ชัน feature เดิมบน history ที่พร้อม ณ prediction origin เพื่อสร้าง
test feature เป็นครั้งแรก ฟังก์ชันต้อง deterministic และไม่เรียนค่าจากข้อมูล

Made With ML แยกสองอย่างนี้ไว้ชัดว่าเป็น **global** กับ **local** transformation

### 5.3 Feature bundles ที่ freeze ก่อนทดลอง

ใช้ bundle แบบสะสมเพื่อวัดคุณค่าที่เพิ่มขึ้นทีละสมมติฐานและป้องกัน indicator zoo

| Bundle | เพิ่มจาก bundle ก่อนหน้า | สถานะ |
|---|---|---|
| F0 | `close_lag_1` | control ที่เทียบตรงกับ naive |
| F1 | `close_lag_{2,5,10}`, `close_delta_{1,5}`, `return_{1,5}`, `close_ma_{5,20}`, `close_to_ma_{5,20}` | core: price, momentum, trend |
| F2 | `return_std_{5,20}`, `range_1`, `body_1` | core: volatility และ prior-day OHLC shape |
| F3 | `prev_gap_days`, `day_of_week`, `month` | core: calendar/context |
| F4 | `volume_lag_1`, `volume_change_1`, `volume_to_ma_20` | experimental: volume |

`close_lag_1` คือชื่อมาตรฐานใน feature registry ของค่าเดียวกับ `close_prev` ที่ Phase 4 ใช้
จึงต้องมีเทสต์ยืนยันว่าทั้งสองนิยามให้ค่าเท่ากันทุกแถว

สูตร rolling ทุกตัวต้อง shift ก่อน rolling เช่น
`close_ma_20 = close.shift(1).rolling(20).mean()` ภายใน symbol ส่วน return ใช้เฉพาะ
completed bars เช่น `return_5 = close_(t-1) / close_(t-6) - 1` การเพิ่ม feature หรือ bundle
นอกตารางนี้หลังเริ่มทดลองนับเป็น protocol change ต้องมี hypothesis, approval และ trial ใหม่

การคัด bundle ทำใน Phase 7 ด้วย Ridge ตัวเดียวบน train rolling-origin เท่านั้น เลือก bundle
ต่อ symbol จาก median skill; ถ้าต่างกันน้อยกว่า `0.002` ให้เลือก bundle ที่ง่ายกว่า ห้ามดู valid
เพื่อออกแบบหรือคัด feature

#### 5.3.1 Frozen feature formulas

`k` และ `w` หมายถึงจำนวน **trading rows ภายใน symbol** ไม่ใช่จำนวนวันปฏิทิน

| Feature | Formula ที่ origin `t` | `min_source_lag` | `lookback_rows` | Unit/type |
|---|---|---:|---:|---|
| `close_lag_k` | `close_(t-k)` | `k` | 1 | THB/continuous |
| `close_delta_k` | `close_(t-1) - close_(t-k-1)` | 1 | `k+1` | THB/continuous |
| `return_k` | `close_(t-1) / close_(t-k-1) - 1` | 1 | `k+1` | ratio/continuous |
| `close_ma_w` | mean ของ `close_(t-1)` ถึง `close_(t-w)` | 1 | `w` | THB/continuous |
| `close_to_ma_w` | `close_(t-1) / close_ma_w - 1` | 1 | `w` | ratio/continuous |
| `return_std_w` | sample std (`ddof=1`) ของ prior `w` one-row returns | 1 | `w+1` | ratio/continuous |
| `range_1` | `(high_(t-1)-low_(t-1)) / close_(t-1)` | 1 | 1 | ratio/continuous |
| `body_1` | `(close_(t-1)-open_(t-1)) / open_(t-1)` | 1 | 1 | ratio/continuous |
| `volume_lag_1` | `volume_(t-1)` | 1 | 1 | shares/continuous |
| `volume_change_1` | `volume_(t-1) / volume_(t-2) - 1` | 1 | 2 | ratio/continuous |
| `volume_to_ma_20` | `volume_(t-1) / mean(volume_(t-1)..volume_(t-20)) - 1` | 1 | 20 | ratio/continuous |
| calendar allowlist | สูตรตามตารางด้านล่าง | 0 | 0 หรือ 1 | categorical/context |

ค่าหารทุกตัวใช้ denominator policy ใน §5.4 และ rolling ต้องใช้ full window (`min_periods=w`)
ห้ามเปลี่ยน `ddof`, window หรือสูตรหลังเริ่ม bundle screening โดยไม่บันทึกเป็น trial ใหม่

#### 5.3.2 กฎ lag — แยกเป็นสองชั้น

feature แบ่งเป็นสองชั้นที่มีกฎต่างกัน ทุกตัวต้องประกาศ `feature_class` ใน registry

**ชั้นที่ 1 — `market_data` (ค่าที่มาจากข้อมูลตลาด)**

ทุกตัวที่คำนวณจาก `open`, `high`, `low`, `close`, `volume` ต้องมี
`min_source_lag >= 1`
เพราะ fields-at-cutoff matrix ระบุว่าฟิลด์เหล่านี้ใช้ได้เฉพาะจาก completed prior daily bars

**ชั้นที่ 2 — `calendar` (ค่าที่มาจากปฏิทินและโครงสร้างของ dataset)**

อนุญาตให้ `min_source_lag = 0` ได้ เพราะทราบค่าได้ ณ เวลา `15:45` โดยไม่ต้องรู้ราคาของวันนั้น
แต่ต้องอยู่ใน **allowlist ที่ปิดตาย** ด้านล่างเท่านั้น การเพิ่มรายการใหม่เข้า allowlist
ต้องผ่าน review และบันทึกเหตุผลว่าทำไมจึงทราบค่าได้ก่อน cutoff

| feature | ทราบได้อย่างไร ณ 15:45 |
|---|---|
| `day_of_week` | มาจาก `trade_date` ของวันที่ทำนาย ซึ่งเป็นวันที่ปัจจุบัน ทราบจากปฏิทิน |
| `month` | เช่นเดียวกับข้างบน |
| `prev_gap_days` | = `trade_date` ของวันที่ทำนาย ลบด้วย `trade_date` ของแถวล่าสุดที่มีอยู่ ทั้งสองค่าทราบแล้ว ณ 15:45 โดยไม่ต้องรู้ราคาวันนี้ |

> **ข้อควรระวังของ `prev_gap_days`:** ค่านี้ใช้ `trade_date` ของแถวปัจจุบัน ซึ่งเป็นข้อมูล
> ปฏิทิน ไม่ใช่ข้อมูลตลาด แต่ต้องระวังไม่ให้นิยามเพี้ยนไปเป็น "ระยะห่างถึงแถวถัดไป"
> ซึ่งจะมองอนาคตทันที ต้องมีเทสต์ยืนยันทิศทางของการคำนวณ

**กฎรวมที่ตรวจอัตโนมัติ:**

```text
สำหรับทุก feature f ใน registry:
    ถ้า f.feature_class == "market_data":  ต้อง f.min_source_lag >= 1
    ถ้า f.feature_class == "calendar":     ต้อง f.name อยู่ใน CALENDAR_ALLOWLIST
    ทุกกรณี:                                ต้อง f.available_at_cutoff == true
```

ห้ามใช้ field เดียวชื่อ `min_lag` แทนสองความหมาย ตัวอย่าง `return_1` ใช้ source ล่าสุดที่ lag 1
แต่ต้องใช้ source 2 observation จึงต้องบันทึก `min_source_lag=1` และ `lookback_rows=2`

### 5.4 ข้อควรระวังเฉพาะ dataset นี้

- **คำนวณภายใน symbol เสมอ** ใช้ `groupby('symbol')` ห้ามให้ rolling window ข้ามหุ้น
- **แถวก่อนหน้าไม่ใช่ "เมื่อวาน" เสมอไป** — dataset นี้ตัดแถวที่คุณภาพไม่ผ่านออกไปแล้ว 149 แถว
  รวมกับวันหยุดตลาด ทำให้ระยะห่างระหว่างแถวมีตั้งแต่ 1 วันจนถึงกว่าหนึ่งสัปดาห์
  จึงต้องมี `prev_gap_days` เพื่อให้โมเดลรู้ว่าข้อมูลก่อนหน้าเก่าแค่ไหน
- **ตัดแถว warm-up** ที่เป็น NaN ตาม window ที่ยาวที่สุด และบันทึกจำนวนที่ตัดต่อ symbol
- **หารอย่างปลอดภัย** — denominator ต้องเป็น finite และมากกว่า 0 มิฉะนั้นให้ได้ NaN,
  บันทึกจำนวน และหยุด Phase 5 ห้ามแทนด้วยศูนย์หรือ epsilon โดยเงียบ
- **ห้ามใช้ `adjusted_close`** — ไม่มีใน schema และมีสถานะ `NOT_APPROVED`
- **ห้ามใช้ `retrieved_at`** เป็น feature — เป็น audit timestamp ของการ backfill ไม่ใช่
  หลักฐานว่าข้อมูลพร้อมใช้ ณ เวลานั้น
- **ห้ามใช้ `raw_record_id`, `raw_file`, `raw_sha256`** — เป็นฟิลด์ lineage ไม่ใช่ feature

### 5.5 Feature registry

ทุก feature ต้องลงทะเบียนพร้อมข้อมูล:

```json
{
  "name": "close_ma_20",
  "feature_class": "market_data",
  "formula": "close.shift(1).rolling(20).mean() ภายใน symbol",
  "min_source_lag": 1,
  "lookback_rows": 20,
  "unit": "THB",
  "semantic_type": "continuous",
  "group_key": "symbol",
  "bundles": ["F1", "F2", "F3", "F4"],
  "status": "core",
  "source_fields": ["close"],
  "available_at_cutoff": true,
  "rationale": "ระดับราคาเฉลี่ยระยะกลางเพื่อจับ mean reversion"
}
```

registry ต้องมี field ตามตัวอย่างครบและมี SHA-256 ผูกกับทุก experiment

### 5.6 Causal test suite

ก่อนออกจาก Phase 5 ต้องผ่านเทสต์เชิงเหตุและผลต่อไปนี้:

1. **prefix equivalence** — feature ของ prefix ต้องเท่ากับแถวเดียวกันเมื่อคำนวณจากข้อมูลยาวกว่า
2. **future mutation** — เปลี่ยนค่าทุกแถวหลัง `t` แล้ว feature ถึง `t` ต้องไม่เปลี่ยน
3. **current-row mutation** — เปลี่ยน OHLCV แถว `t` แล้ว market feature ของ `t` ต้องไม่เปลี่ยน
4. **cross-symbol isolation** — เปลี่ยน ADVANC แล้ว feature KBANK ต้องไม่เปลี่ยน และกลับกัน
5. **input-order invariance** — สลับลำดับ input แล้วผลหลัง sort key ต้องเท่าเดิม
6. **train-to-valid carryover** — แถวแรก valid ใช้ history ท้าย train ได้โดยไม่อ่านอนาคต
7. **finite output** — หลัง warm-up ต้องไม่มี NaN หรือ infinity และ denominator audit ต้องผ่าน
8. **test seal** — Phase 5 ต้องไม่อ่านหรือสร้าง artifact ที่มี test rows

## 2. ทำไปเพื่ออะไร

เพื่อให้ทุก feature **พิสูจน์ได้** ว่ามีอยู่จริงก่อนเวลา `15:45` ไม่ใช่เชื่อว่ามี

`AGENTS.md` กำหนดเป็น correctness gate ว่า "Build every feature from information available
at or before the prediction cutoff" และ "Ensure rolling and expanding calculations cannot
access future rows" — feature registry กับ `cutoff_proof.json` คือหลักฐานที่ทำให้ตรวจข้อนี้ได้
โดยไม่ต้องอ่านโค้ดทั้งหมดใหม่ทุกครั้ง

## 3. บทเรียนจาก Made With ML

- **Data › Preprocessing** — คอร์สแยก **preparation** (จัดระเบียบ ทำความสะอาด สร้าง feature)
  ออกจาก **transformation** (encode, scale) และระบุว่าขั้นตอนที่เป็น **global**
  ไม่ขึ้นกับ split ส่วนขั้นตอนที่เป็น **local** เรียนค่าจาก train เท่านั้น
  lag และ rolling ของเราเป็น global จึงทำก่อน split ได้ ส่วน scaling เป็น local
  อยู่ใน Phase 6
- **Model › Training** — คอร์สแนะให้ลอง *"keep the model constant and iterate on the dataset"*
  คือปรับปรุง feature โดยตรึงโมเดลไว้ ซึ่งมักได้ผลมากกว่าการเปลี่ยนโมเดลไปเรื่อย ๆ

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p05_features.py` | `build_features()`, `feature_registry()`, `verify_cutoff()`, `drop_warmup()` |
| `tests/test_task3_p05_features.py` | causal test suite ตาม §5.6, กฎ registry, warm-up และ test seal |

## 5. Output ที่ต้องได้

- `data/processed/task3/features/<RUN_ID>/feature_registry.json`
- `data/processed/task3/features/<RUN_ID>/features_{train,valid}.parquet` — **ไม่มี test**
- `data/processed/task3/features/<RUN_ID>/feature_bundle_spec.json`
- `data/processed/task3/features/<RUN_ID>/cutoff_proof.json` — ผลตรวจอัตโนมัติทุก feature
- `data/processed/task3/features/<RUN_ID>/warmup_exclusions.json`
- `data/processed/task3/features/<RUN_ID>/test_seal_attestation.json`

## 6. Exit checklist

- [ ] ทุกรายการใน registry มี field ครบ รวม `min_source_lag`, `lookback_rows`, unit,
      semantic type, group key, bundle และ status และผ่านกฎ §5.3.2
      **ตรวจด้วยโค้ดอัตโนมัติ ไม่ใช่ตรวจด้วยตา**
- [ ] feature ที่เป็น `market_data` ทุกตัวมี `min_source_lag >= 1`
- [ ] feature ที่เป็น `calendar` ทุกตัวอยู่ใน allowlist และมีเหตุผลกำกับว่าทราบค่าได้ก่อน cutoff อย่างไร
- [ ] `prev_gap_days` มีเทสต์ยืนยันว่าคำนวณจากแถวก่อนหน้า ไม่ใช่แถวถัดไป
- [ ] ไม่มี feature ใดอ้างอิง `open`, `high`, `low`, `close`, `volume` ของแถวตัวเอง
- [ ] ไม่มี `adjusted_close`, `retrieved_at`, `raw_record_id`, `raw_file`, `raw_sha256` ใน registry
- [ ] feature คำนวณภายใน symbol — ทดสอบด้วยการสลับลำดับ symbol ใน input แล้วผลต้องไม่เปลี่ยน
- [ ] `prev_gap_days` มีอยู่จริงและค่าสูงสุดตรงกับที่พบใน Phase 2
- [ ] จำนวนแถว warm-up ที่ตัดถูกบันทึกแยกตาม symbol
- [ ] prefix/future/current-row mutation, cross-symbol, input-order และ carryover tests ผ่าน
- [ ] ไม่มี NaN/infinity หลัง warm-up และ denominator audit ผ่าน
- [ ] ยืนยันว่าสร้าง feature จาก pre-test history ก่อน apply train/valid boundary
      และ boundary หลังตัดยังตรงกับ `configs/default.yaml`
- [ ] จำนวนแถวหลังตัด warm-up ในแต่ละ split ถูกบันทึกและอธิบายส่วนต่างจาก Phase 2 ได้
- [ ] ทุก feature มี `rationale` ที่อธิบายว่าใส่มาทำไม ไม่ใช่ใส่เพราะทำได้
- [ ] ไม่มีการอ่านหรือ materialize test feature และมี test-seal attestation
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 6 — Preprocessing

## 1. ต้องทำอะไร

### 6.1 ใช้ Pipeline เสมอ

ห่อ preprocessing กับ model ไว้ใน `Pipeline` เดียวกันทุกครั้ง และใช้ transformer ตามชนิดข้อมูล:

| Feature/model | Transformation |
|---|---|
| continuous → Ridge/MLP | `RobustScaler` fit เฉพาะ training partition เพื่อเก็บ outlier จริงไว้แต่ลดอิทธิพลของ scale |
| calendar categorical → ทุก model | `OneHotEncoder(handle_unknown="ignore")`; ห้าม encode weekday/month เป็น ordinal ต่อเนื่อง |
| continuous → RF/GB | passthrough; tree ไม่ต้อง scale |

ใช้ `ColumnTransformer` เพื่อบังคับ mapping นี้จาก `semantic_type` ใน registry ห้ามเลือก scaler
จากผล valid ถ้าจะเพิ่ม preprocessing variant ต้องนับเป็น tuning trial และขอแก้ protocol

### 6.2 นโยบาย missing value

หลังตัด warm-up ใน Phase 5 แล้ว **ไม่ควรเหลือ NaN**

ถ้ายังเหลือ ให้ **หยุดและหาสาเหตุ ห้าม impute เงียบ ๆ** นโยบายนี้สอดคล้องกับ dataset V1
ที่เลือกตัดแถวคุณภาพไม่ผ่านออกแทนการเติมค่า และกับ `data/KNOWLEDGE.md` ที่ระบุว่า
missing กับ zero เป็นคนละเหตุการณ์ ห้ามแทนด้วยค่าเดียวกัน

### 6.3 นโยบาย outlier

**ไม่ตัด outlier ของราคา** เพราะวันที่ราคาเคลื่อนไหวรุนแรงในข้อมูลนี้เป็น market event จริง
ไม่ใช่ error ของข้อมูล การตัดออกจะทำให้โมเดลไม่เคยเห็นสภาวะที่สำคัญที่สุด

ให้ **บันทึกไว้** ใน `preprocessing_spec.json` ว่าพบวันที่ผลตอบแทนสูงผิดปกติกี่วัน และตัดสินใจ
เก็บไว้ด้วยเหตุผลอะไร

เพราะ V1 ยังไม่มี adjusted close ต้องระบุด้วยว่า extreme move อาจเป็น market event หรือ
corporate action ที่ยังแยกไม่สมบูรณ์ ห้าม winsorize หรือตัดแถวโดยไม่มี policy ที่อนุมัติใหม่

### 6.4 Seed

`random_state` ของทุก estimator อ่านจาก config ผ่าน `src/task3/versions1/p00_config.py` ห้าม hard-code

### 6.5 Fit scope และ feature selection

- ใน rolling-origin แต่ละ fold ให้ fit scaler, encoder และ feature selector ด้วย fold-train เท่านั้น
- final candidate ก่อนเข้า valid ให้ refit ด้วย train ทั้งหมดหนึ่งครั้ง แล้ว transform valid เท่านั้น
- หากเพิ่ม feature selection ต้องอยู่ใน Pipeline และ fit ใหม่ทุก fold ห้ามเลือก feature ล่วงหน้า
  จากข้อมูล train ทั้งหมดหรือ valid
- บันทึก row count, ช่วงวันที่ และ SHA-256 ของ fit indices แทนการอาศัยเพียง
  `n_samples_seen_` ซึ่ง transformer บางชนิดไม่มี attribute นี้

## 2. ทำไปเพื่ออะไร

เพื่อกันไม่ให้สถิติของ valid และ test รั่วเข้าไปอยู่ในโมเดล

ถ้า fit scaler เช่น `RobustScaler` ด้วยข้อมูลทั้งหมด center และ scale ที่ได้จะมีข้อมูลของอนาคตอยู่ด้วย
โมเดลจะดูดีเกินจริงบน validation แล้วพังตอนใช้งานจริง นี่เป็น leakage รูปแบบที่พบบ่อยที่สุด
และตรวจจับยากที่สุดเพราะไม่มีอะไรผิดพลาดให้เห็น

`CONTRIBUTING.md` §7 และ `AGENTS.md` ระบุตรงกันว่า "fit scalers, encoders, imputers,
feature selectors, and learned preprocessing on training data only"

## 3. บทเรียนจาก Made With ML

- **Data › Preprocessing** — จุดสำคัญที่สุดของบทนี้คือความต่างระหว่าง global กับ local
  โดยคอร์สเตือนตรง ๆ ว่าขั้นตอนแบบ local เช่น standardization ต้อง **split ก่อน**
  เพื่อกัน leakage
- **Data › Preprocessing** — คอร์สยังแนะให้ห่อ preprocessing ทั้งหมดเป็นฟังก์ชันเดียวที่ใช้ได้
  ทั้ง train, validation และ inference เพื่อความสม่ำเสมอ ซึ่งตรงกับการใช้ `Pipeline`
- **Testing › Data** — ตรวจข้อมูลหลัง preprocessing ด้วยชุดความคาดหวังก่อนส่งเข้าโมเดล

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p06_preprocess.py` | `build_pipeline()`, `assert_no_nan()`, `fit_scope_proof()` |
| `tests/test_task3_p06_preprocess.py` | ทดสอบ fit scope ต่อ fold, mapping continuous/calendar/tree, transform ไม่ fit ซ้ำ และ serialize/deserialize |

## 5. Output ที่ต้องได้

- `data/processed/task3/preprocess/<RUN_ID>/preprocessing_spec.json` — scaler ที่ใช้,
  encoder, column mapping, นโยบาย missing/outlier และ seed
- `data/processed/task3/preprocess/<RUN_ID>/fit_scope_proof.json` — row count, date range,
  fit-index checksum ต่อ fold และ final train fit

## 6. Exit checklist

- [ ] scaler, encoder และ learned selector fit เฉพาะ fold-train หรือ final train เท่านั้น
- [ ] fit-scope proof มี row count, date range และ checksum ตรงกับ split ที่อนุญาต
- [ ] valid ผ่าน `transform` อย่างเดียว; Phase นี้ไม่อ่าน test
- [ ] ไม่เหลือ NaN หรือมีคำอธิบายที่ทีมยอมรับ
- [ ] ไม่มีการตัด outlier ของราคา และมีบันทึกเหตุผล
- [ ] calendar ใช้ one-hot; continuous ใช้ RobustScaler สำหรับ Ridge/MLP และ passthrough สำหรับ tree
- [ ] `random_state` อ่านจาก config ทุกจุด
- [ ] Pipeline serialize แล้วโหลดกลับมาให้ผลเท่าเดิม มีเทสต์ยืนยัน
- [ ] `preprocessing_spec.json` ระบุครบว่าใช้ scaler อะไรกับโมเดลกลุ่มไหน
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 7 — Model Training และ Experiment Tracking

## 1. ต้องทำอะไร

### 7.1 Candidate models — อย่างน้อย 4 ตัวต่อ symbol

| ลำดับ | Model | บทบาท |
|---|---|---|
| 1 | Ridge | regularized linear baseline เทียบกับ naive |
| 2 | Random Forest Regressor | tree-based candidate |
| 3 | Gradient Boosting Regressor | tree-based candidate แบบ additive |
| 4 | **MLPRegressor** | **ANN ตาม requirement ของรายวิชา** |

ใช้ **delta เท่านั้น** ตาม decision ที่ freeze ใน Phase 4 ห้ามรัน level ซ้ำเพื่อเลือกโมเดล
เพราะจะเพิ่ม researcher degrees of freedom โดยไม่จำเป็น

ก่อนเปรียบเทียบ model family ให้ screen F0–F4 ด้วย Ridge configuration เดียวบน 5 train folds
ตาม Phase 8 เลือก bundle ด้วยกติกา §5.3 แล้ว freeze ต่อ symbol จากนั้น candidate ทั้ง 4 ตัว
ต้องใช้ bundle เดียวกันของ symbol นั้นและ default configuration ลำดับแรกใน §8.2
เพื่อให้เปรียบเทียบ model family ได้ตรงไปตรงมา

### 7.2 ANN

ใช้ `sklearn.neural_network.MLPRegressor` ซึ่งมาพร้อม `scikit-learn` ใน `requirements.txt` อยู่แล้ว

ในเอกสารนี้ **ANN เป็นหนึ่งใน candidate algorithms เท่ากับตัวอื่น** ไม่ได้มีสถานะพิเศษในการ
เลือกโมเดล requirement ของรายวิชาคือ *ต้องมี ANN อย่างน้อย 1 โมเดลในการทดลอง*
ไม่ใช่ *ต้องเลือก ANN เป็นโมเดลสุดท้าย* ถ้า ANN แพ้โมเดลอื่นบน validation ก็ไม่ถูกเลือก
และรายงานตามจริง

> การเพิ่ม PyTorch, TensorFlow หรือ Keras อยู่นอกขอบเขต — `AGENTS.md` และ
> `CONTRIBUTING.md` §9 ระบุตรงกันว่าห้ามเลือกหรือเพิ่ม ANN framework จนกว่าทีมจะตกลงร่วมกัน

### 7.3 ความเสถียร

โมเดลที่มี randomness (Random Forest, Gradient Boosting, MLP) ต้องรันอย่างน้อย **3 seed**
แล้วรายงาน mean ± std ห้ามเลือกโมเดลจาก run ที่ดีที่สุดเพียงครั้งเดียว
ตาม `CONTRIBUTING.md` §10

### 7.4 Experiment log

ทุก trial รวม bundle/model ที่แพ้ต้องเขียนหนึ่งบรรทัดใน `experiments.jsonl` ห้ามบันทึกเฉพาะ
ผู้ชนะ โดยเพิ่ม lineage ที่ทำให้สร้าง OOF prediction เดิมได้:

```json
{
  "run_id": "...",
  "hypothesis": "ทำไมถึงลอง configuration นี้",
  "trial_sequence": 1,
  "parent_trial_id": null,
  "task": "task3",
  "symbol": "KBANK",
  "code_version": "...",
  "feature_bundle": "F2",
  "features": ["close_lag_1", "..."],
  "feature_registry_sha256": "...",
  "preprocessing_spec_sha256": "...",
  "parameterization": "delta",
  "train_period": ["2016-08-25", "2023-08-25"],
  "valid_period": ["2023-08-26", "2025-02-25"],
  "seed": 42,
  "model": "RandomForestRegressor",
  "hyperparameters": {"n_estimators": 300},
  "baseline_metrics": {"naive_mae": 0.0},
  "candidate_metrics": {"mae": 0.0, "rmse": 0.0, "mase": 0.0},
  "cv_boundaries": [{"fold": 1, "train_end": "2017-10-18", "valid_start": "2017-10-19"}],
  "oof_predictions_sha256": "...",
  "limitations": "..."
}
```

### 7.5 Trial budget และ OOF artifacts

- bundle screen: F0–F4 อย่างละหนึ่ง Ridge configuration ต่อ symbol
- initial model comparison: Ridge deterministic 1 run; RF, GB และ MLP อย่างละ seeds
  `42, 43, 44` รวม 10 model-seed runs ต่อ symbol
- ทุก run ใช้ train rolling-origin และเก็บ out-of-fold (OOF) prediction พร้อม `trade_date`
- Phase 8 search ได้ไม่เกิน 12 hyperparameter configurations ต่อ symbol และไม่เกิน 2 families
  โดย **รวม** default configurations ที่ยกมาจาก Phase 7 แล้ว
- ถ้าจะเกิน budget ต้องบันทึกเหตุผลและขออนุมัติก่อนเห็นผลเพิ่ม

## 2. ทำไปเพื่ออะไร

เพื่อเปรียบเทียบ candidate อย่างเป็นระบบและให้เพื่อนร่วมทีมทำซ้ำได้

Made With ML ระบุประโยชน์ของ experiment tracking ไว้ 3 ข้อ: **organization** (ทุกอย่างอยู่ที่เดียว),
**reproducibility** (สร้างผลเดิมขึ้นมาใหม่ได้) และ **iterative improvement** (เห็นพัฒนาการ
ข้ามเวลาและข้ามไอเดีย) ถ้าไม่บันทึก การทดลองที่ทำไปจะกลายเป็นความทรงจำที่เชื่อถือไม่ได้

## 3. บทเรียนจาก Made With ML

- **Model › Training** — เพิ่มความซับซ้อนโดย *addressing limitations* และ *motivating
  representations* เท่านั้น ไม่ใช่เพิ่มเพราะโมเดลใหม่ดูน่าสนใจกว่า
  ในทางปฏิบัติแปลว่า: ถ้าจะเทรน MLP ต้องบอกได้ว่ามันแก้ข้อจำกัดอะไรของ Linear Regression
- **Model › Training** — *"keep the model constant and iterate on the dataset"*
  ลองปรับปรุง feature โดยตรึงโมเดลก่อน มักได้ผลกว่าการไล่เปลี่ยนโมเดล
- **Model › Tracking** — บันทึก parameters, metrics, artifacts และ metadata ให้ครบ

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p07_train.py` | `train_candidate()`, `run_experiments()`, `append_experiment_log()` |
| `tests/test_task3_p07_train.py` | ทดสอบว่า experiment log มี field ครบ, ทดสอบว่า seed ถูกส่งต่อ, ทดสอบว่าไม่มีการอ่าน test |

## 5. Output ที่ต้องได้

- `data/processed/task3/experiments/<RUN_ID>/experiments.jsonl` — หนึ่งบรรทัดต่อหนึ่ง run
- `data/processed/task3/experiments/<RUN_ID>/oof_predictions/*.parquet`
- `data/processed/task3/experiments/<RUN_ID>/models/*.joblib` — local เท่านั้น
- `data/processed/task3/experiments/<RUN_ID>/model_checksums.json`

## 6. Exit checklist

- [ ] มี ANN อย่างน้อย 1 โมเดลต่อ symbol — ตอบ requirement ของรายวิชา
- [ ] มี candidate ครบอย่างน้อย 4 ตัวต่อ symbol
- [ ] ทุก run มี field ครบตาม `CONTRIBUTING.md` §10 รวมถึง `hypothesis` และ `limitations`
- [ ] bundle ถูก screen ด้วย Ridge บน train เท่านั้นและ freeze ก่อนเทียบ model family
- [ ] เก็บทุก trial รวม trial ที่แพ้ พร้อม trial sequence, parent, fold boundaries และ checksums
- [ ] OOF prediction ครบทุก fold และ checksum ตรงกับ experiment log
- [ ] โมเดลที่มี randomness รันอย่างน้อย 3 seed และรายงาน mean ± std
- [ ] **ไม่มี run ใดอ่าน `test.parquet`** — ตรวจด้วย grep และ code review
- [ ] เทรนแยกต่อ symbol ครบทั้ง KBANK และ ADVANC
- [ ] ทุก run เทียบกับ naive baseline ในบรรทัดเดียวกัน ไม่ต้องเปิดไฟล์อื่นก็เห็น
- [ ] ไม่มี dependency ใหม่ถูกเพิ่ม
- [ ] ถ้าผลดีขึ้นผิดปกติ มีบันทึกว่าตรวจ leakage แล้วก่อนสรุปว่าดีขึ้น
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 8 — Tuning และ Model Selection

## 1. ต้องทำอะไร

### 8.1 Cross-validation ที่ถูกต้องสำหรับ time series

ใช้ **shared date-based expanding-window rolling origin 5 folds** บน train ทั้งสอง symbol
แทน `TimeSeriesSplit` ตามจำนวนแถว เพื่อให้ fold แทนช่วงตลาดเดียวกันและไม่ถือว่า observation
มีระยะเวลาห่างเท่ากันโดยปริยาย

> **ห้ามใช้ `KFold`, `ShuffleSplit` หรือ `cross_val_score` แบบ default**
> เพราะจะสุ่มข้อมูลข้ามเวลา ทำให้โมเดลเห็นอนาคตขณะฝึก

ขอบเขตวันที่ freeze จาก union ของ train dates; แต่ละ symbol ใช้เฉพาะแถวที่มีอยู่จริงในช่วงนั้น
และต้องบันทึก row count ต่อ fold:

| Fold | Train | Fold-validation |
|---|---|---|
| 1 | `2016-08-25`–`2017-10-18` | `2017-10-19`–`2018-12-17` |
| 2 | `2016-08-25`–`2018-12-17` | `2018-12-18`–`2020-02-14` |
| 3 | `2016-08-25`–`2020-02-14` | `2020-02-17`–`2021-04-21` |
| 4 | `2016-08-25`–`2021-04-21` | `2021-04-22`–`2022-06-24` |
| 5 | `2016-08-25`–`2022-06-24` | `2022-06-27`–`2023-08-25` |

ใช้ `gap=0` เพราะ target เป็น one-step delta และ feature ทุกตัวใช้ completed prior bars;
ถ้าเปลี่ยน horizon หรือมี overlapping target ต้องทบทวน gap ใหม่ก่อนทดลอง

### 8.2 เลือกเฉพาะ hyperparameter ที่มีผลจริง

Made With ML เตือนว่า *"just because something is a hyperparameter doesn't mean we need
to tune it"* ให้เลือก tune เฉพาะตัวที่มีผลต่อ capacity และ regularization เช่น
`max_depth`, `min_samples_leaf`, `n_estimators`, `alpha`, `hidden_layer_sizes`
และตั้งค่าเริ่มต้นที่สมเหตุสมผลก่อนเริ่ม search

Search budget คือ 6 ordered configurations ต่อ family และเลือกเข้า Phase 8 ไม่เกิน 2 families
จาก initial train-CV ranking รวมไม่เกิน 12 configurations ต่อ symbol configuration แรกคือ
default ที่ใช้ใน Phase 7 และ **นับรวม budget**:

| Family | Frozen ordered configurations (1 → 6) | ค่าที่ตรึงร่วม |
|---|---|---|
| Ridge | `alpha = [1, 0.01, 0.1, 10, 100, 1000]` | default solver |
| RF | `(max_depth,min_samples_leaf) = [(8,5),(None,5),(4,5),(8,10),(4,10),(None,10)]` | `n_estimators=500`, `max_features=1.0`, bootstrap |
| GB | `(n_estimators,learning_rate,max_depth,min_samples_leaf) = [(200,.05,2,5),(100,.05,2,5),(300,.03,2,5),(200,.05,1,5),(200,.05,3,5),(200,.05,2,10)]` | squared-error loss |
| MLP | `(hidden_layer_sizes,alpha,learning_rate_init) = [((32,),1e-3,1e-3),((64,),1e-3,1e-3),((32,16),1e-3,1e-3),((64,32),1e-3,1e-3),((32,),1e-4,1e-3),((32,),1e-3,1e-4)]` | ReLU, Adam, `max_iter=1000`, `tol=1e-4`, `early_stopping=False` |

เลือก top 2 families จาก median train-fold skill ของ default configuration; ถ้าต่างกันน้อยกว่า
`0.002` ใช้ลำดับความง่าย Ridge → GB → RF → MLP ห้ามขยาย grid หลังเห็นผล ถ้า MLP มี
`ConvergenceWarning` ต้อง log เป็น failed fit และเลือกเป็น finalist ได้ต่อเมื่อทุก fold/seed converge

### 8.3 กติกาการเลือกโมเดล

1. ใช้ train folds เลือก bundle, family และ hyperparameter ทั้งหมด ห้ามใช้ external valid ใน search
2. tune ไม่เกิน budget §7.5 และเก็บทุก trial รวม trial ที่แพ้
3. freeze finalist ไม่เกิน 2 configurations ต่อ symbol ก่อนอ่าน valid พร้อม model/preprocess/
   feature checksums และ validation access ledger ซึ่งต้องรวมการใช้ valid ใน canonical Phase 4 ด้วย
4. ประเมิน finalists บน valid ใน batch เดียว แล้วใช้ gate ที่ freeze ใน
   `ACCEPTANCE_CRITERIA.md`: circular moving-block bootstrap, practical skill และ train-fold stability
5. ผู้ชนะต้องผ่านครบทุก gate; ถ้าหลายตัวผ่านและ skill ต่างกันน้อยกว่า `0.002`
   ให้เลือกตัวที่ง่ายกว่า KBANK และ ADVANC เลือกคนละอัลกอริทึมได้
6. ห้ามกลับไป search ใหม่หลังเห็น valid หากทำ ต้องประกาศเป็น protocol deviation,
   นับ valid peek และผล valid เดิมใช้ยืนยันแบบ unbiased ไม่ได้อีก

### 8.4 ถ้าไม่มีโมเดลใดชนะ naive

**ให้บันทึกตามจริงและเลือก naive เป็น production model**

นี่เป็นผลลัพธ์ที่ยอมรับได้และเป็นเรื่องปกติสำหรับราคาหุ้นรายวัน ซึ่งมีพฤติกรรมใกล้เคียง
random walk **ห้ามย้อนกลับไปงัดข้อมูล test เพื่อหาโมเดลที่ดูดีกว่า** และห้ามเปลี่ยน
acceptance criteria ที่ freeze ไว้แล้วใน Phase 4

## 2. ทำไปเพื่ออะไร

เพื่อให้การเลือกโมเดลเป็นไปตามกฎที่ประกาศไว้ล่วงหน้า ไม่ใช่ตามตัวเลขที่ถูกใจ

`AGENTS.md` กำหนดเป็น gate ว่า "Use validation data for model and hyperparameter selection"
และ "Reserve test data for final reporting; do not tune against it" การแยกสองอย่างนี้คือ
สิ่งเดียวที่ทำให้ตัวเลขใน Phase 10 มีความหมาย

## 3. บทเรียนจาก Made With ML

- **Model › Tuning** — เลือก tune เฉพาะ hyperparameter ที่มีอิทธิพลจริง, ตั้งค่าเริ่มต้น
  ที่ดีเพื่อรับประกันว่าอย่างน้อยมีหนึ่ง configuration ที่ใช้ได้, และ track ทุก trial เพื่อเทียบกัน
  (คอร์สใช้ Ray Tune + HyperOpt เราใช้ date-based rolling-origin + bounded grid search ตามเหตุผลใน
  [เครื่องมือที่ยืมแนวคิดแต่ไม่ติดตั้ง](#เครื่องมือที่ยืมแนวคิดแต่ไม่ติดตั้ง))
- **Model › Evaluation** — อย่า over-optimize metric เดียว ให้ดูภาพรวมประกอบ

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p08_tune.py` | `time_series_search()`, `select_model()`, `stability_report()` |
| `tests/test_task3_p08_tune.py` | ทดสอบว่า splitter ไม่สุ่มข้ามเวลา, ทดสอบกติกาการเลือก, ทดสอบกรณีแพ้ naive |

## 5. Output ที่ต้องได้

- `data/processed/task3/selection/<RUN_ID>/tuning_report.json` — ทุก configuration ที่ลอง
- `data/processed/task3/selection/<RUN_ID>/stability_report.json` — mean ± std ข้าม fold และ seed
- `data/processed/task3/selection/<RUN_ID>/validation_access_ledger.json`
- `data/processed/task3/selection/<RUN_ID>/finalist_manifest.json`
- `data/processed/task3/selection/<RUN_ID>/slice_spec.json` — freeze volatility thresholds จาก
  train ต่อ symbol ที่ percentile 33.3/66.7 และ gap bins `1`, `2–3`, `>=4` วัน
- `data/processed/task3/selection/<RUN_ID>/selected_model.json` — โมเดลที่เลือกต่อ symbol
- `src/task3/versions1/MODEL_SELECTION.md` (commit) — สรุปการเลือกพร้อมเหตุผลเชิงข้อความ

## 6. Exit checklist

- [ ] ใช้ shared date-based folds ตามตารางและมีเทสต์ยืนยันว่า train มาก่อน fold-validation
- [ ] feature/preprocessing selection ถูก fit ภายใน fold และ search ใช้ train เท่านั้น
- [ ] trial ไม่เกิน budget หรือมี approval ที่บันทึกก่อนทดลองเพิ่ม
- [ ] finalist ไม่เกิน 2 ตัวต่อ symbol และ freeze ก่อน valid; finalist valid evaluation
      ถูกอ่านเป็น batch เดียวและ ledger รวม canonical Phase 4 access
- [ ] `slice_spec.json` freeze train-only volatility thresholds และ gap bins ก่อน Phase 10
- [ ] การเลือกอ้างอิงเฉพาะ train และ valid — **ไม่มีตัวเลข test ปรากฏในเอกสารนี้**
- [ ] รายงาน MASE ของโมเดลที่เลือกทั้งสอง symbol
- [ ] มีรายงานความเสถียรข้าม fold และข้าม seed
- [ ] circular moving-block bootstrap รักษาลำดับใน block, reproducible ที่ seed 42
      และมีเทสต์ synthetic dependent series
- [ ] มีเหตุผลการเลือกเป็นข้อความ ไม่ใช่แค่ตารางตัวเลข
- [ ] ถ้าแพ้ naive มีบันทึกตรง ๆ และเลือก naive เป็น production model
- [ ] `ACCEPTANCE_CRITERIA.md` ที่ freeze ไว้ใน Phase 4 ไม่ถูกแก้ระหว่างทาง — ตรวจด้วย `git log`
- [ ] เลือกครบทั้งสอง symbol
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 9 — Leakage และ Behavioral Audit

> ⚠️ **Phase นี้เป็น gate** — ต้องได้สถานะ `PASS` ก่อนจึงจะเปิด `test.parquet` ได้
> ถ้าไม่ผ่าน ให้กลับไปแก้ที่ Phase 5 หรือ 6 แล้วทำ Phase 7–8 ใหม่

## 1. ต้องทำอะไร

### 9.1 Feature-level audit

ไล่ตรวจ feature ทีละตัวเทียบกับ fields-at-cutoff matrix จาก Phase 1 บันทึกว่า feature นั้น
ใช้ฟิลด์อะไร lag เท่าไร และฟิลด์นั้นมีสถานะอะไร ณ cutoff

จากนั้น replay causal test suite §5.6 กับ feature code และ selected bundle จริง หาก registry,
feature checksum หรือผล causal test ไม่ตรง Phase 5 ให้ fail ทันที

### 9.2 Shuffled-target test

สลับ target แบบสุ่มแล้วเทรนใหม่ด้วย configuration เดิม

- ใช้ permutation seed 42 บน train target ภายใน symbol; feature, folds และ preprocessing เดิม
- ประเมิน reconstructed close และ predicted delta แยกกัน
- **คาดหวัง:** shuffled model ไม่มี positive skill เทียบ naive, correlation ระหว่าง
  `predicted_delta` กับ `actual_delta` ใกล้ศูนย์ และแย่กว่า unshuffled model
- ห้ามคาดว่า reconstructed-price MAE ต้อง "พุ่งแบบสุ่ม" เพราะโมเดลที่เรียน shuffled delta
  อาจทำนายใกล้ศูนย์ แล้ว reconstruct กลับมาใกล้ naive โดยธรรมชาติ
- ถ้า shuffled model ยังมี positive skill ที่มีนัยหรือใกล้ unshuffled ผิดปกติ ให้ fail และหาสาเหตุ

### 9.3 Lag-1 copy test

เทียบ prediction ของโมเดลกับ naive baseline โดยตรง

- คำนวณ correlation ระหว่าง `prediction` กับ `close_(t-1)`
- คำนวณ MAE ระหว่าง `prediction` กับ `close_(t-1)`
- คำนวณ MAE ของ `predicted_delta`, correlation ระหว่าง predicted/actual delta,
  delta sign accuracy และสัดส่วนแถวที่ prediction เท่ากับ naive ภายใน tolerance

correlation ของ **price prediction** กับ `close_(t-1)` ใกล้ 1 เป็นสิ่งที่คาดได้จากระดับราคา
และยังสรุป skill ไม่ได้ ให้ใช้ predicted-delta metrics กับ MAE skill เป็นตัววินิจฉัยหลัก
ถ้า predicted delta เกือบศูนย์และ prediction เท่ากับ naive เกือบทั้งหมด ให้รายงานว่าโมเดล
เป็น lag-copy โดยพฤติกรรม แม้ price correlation จะดูสูง

### 9.4 Behavioral testing

ปรับจาก Made With ML › Testing › Models ให้เป็นเวอร์ชัน regression

| ประเภท | นิยามในคอร์ส | เวอร์ชัน Task 3 | สถานะ |
|---|---|---|---|
| **Invariance** | การรบกวนเล็กน้อยที่ไม่ควรมีผล ต้องไม่เปลี่ยน prediction | สลับลำดับแถวที่ไม่เกี่ยวข้องกันใน input, หรือเปลี่ยน metadata ที่ไม่ใช่ feature → prediction ต้องเท่าเดิมทุกหลัก | **gate** |
| **Minimum functionality** | input ง่าย ๆ ต้องให้ผลที่ถูกต้องพื้นฐาน | ป้อนช่วงที่ราคาคงที่หลายวันติดกัน → prediction ต้องใกล้เคียงราคาเดิมภายใน tolerance ที่ประกาศไว้ | **gate** |
| **Directional** | การเปลี่ยนที่มีความหมาย ต้องส่งผลไปในทิศที่คาดได้ | ดู §9.4.1 — ใช้ **level shift ที่สอดคล้องกันทั้ง series** และตัดสินที่ทิศทางรวม ไม่ใช่รายตัวอย่าง | **diagnostic** |

#### 9.4.1 Directional test ที่ถูกต้อง

**สิ่งที่ห้ามทำ:** เพิ่ม `lag_close_1` ขึ้น 10 บาทโดยตรึง `ret_1`, `ma_20`, `std_5` ไว้เท่าเดิม

เหตุผลที่ผิด 2 ข้อ:

1. **input ไม่สอดคล้องกันทางกายภาพ** — ถ้าราคาปิดล่าสุดเปลี่ยน ผลตอบแทนและค่าเฉลี่ย
   เคลื่อนที่ต้องเปลี่ยนตามด้วย การตรึงไว้สร้าง input ที่เป็นไปไม่ได้จริง โมเดลจึงถูกทดสอบ
   บนบริเวณที่มันไม่เคยเห็นและไม่มีทางเจอในการใช้งานจริง
2. **โมเดลที่ถูกต้องไม่จำเป็นต้อง monotonic ในทุก feature** — โมเดลอาจเรียนรู้พฤติกรรม
   mean reversion ที่ทำให้ราคาสูงผิดปกติในบริบทหนึ่งนำไปสู่การทำนายที่ต่ำลง ซึ่งเป็น
   พฤติกรรมที่มีเหตุผล การบังคับ monotonicity จึงเป็นการทดสอบสมมติฐานที่เราไม่ได้ตั้งไว้

**สิ่งที่ทำแทน — coherent level shift**

```text
1. เลือกช่วงข้อมูลจริงจาก validation
2. บวกค่าคงที่ c (เช่น +10 บาท) เข้าไปใน close, open, high, low ของ "ทั้ง series"
3. คำนวณ feature ใหม่ทั้งหมดจาก series ที่ shift แล้ว ด้วยโค้ดเดิม
4. ทำนายใหม่
```

การ shift แบบนี้ทำให้ feature ที่เป็นระดับราคา (`lag_close_*`, `ma_*`) เลื่อนตามไป `c`
ส่วน feature ที่เป็นอัตราส่วน (`ret_*`, `range_1`) เปลี่ยนเล็กน้อยตามธรรมชาติของสูตร
ซึ่งเป็นพฤติกรรมที่ถูกต้อง ไม่ต้องบังคับให้คงที่

**เกณฑ์การอ่านผล**

```text
สัดส่วนตัวอย่างที่ prediction เพิ่มขึ้นเมื่อ shift ด้วย c > 0
    >= 0.90   → ปกติ
    0.50-0.90 → บันทึกเป็นข้อสังเกต ให้ตรวจว่ามาจาก mean reversion ที่อธิบายได้หรือไม่
    <  0.50   → FAIL — โมเดลตอบสนองสวนทางอย่างเป็นระบบ ต้องหาสาเหตุ
```

ตัวอย่างเดี่ยวที่สวนทางไม่ถือว่า fail — ตัดสินที่พฤติกรรมรวมเท่านั้น

**เพิ่มเติมสำหรับ delta parameterization:** ภายใต้ delta ที่ประกอบกลับด้วย
`ŷ = close_(t-1) + Δ̂` การ shift ทั้ง series ด้วย `c` ควรทำให้ prediction เลื่อนไปใกล้ `c`
ให้รายงาน distribution ของ equivariance error
`(ŷ_shifted - ŷ_original) - c` ได้แก่ mean, median, MAE และ percentile 95
ไม่ใช่รายงานเฉพาะสัดส่วนทิศทาง

### 9.5 Ablation

ถอด feature กลุ่มสำคัญออกทีละกลุ่มแล้วดูว่าผลเปลี่ยนอย่างไร

ถ้าถอด feature กลุ่มหนึ่งออกแล้วผลตกอย่างรุนแรงผิดปกติ ให้ตรวจว่ากลุ่มนั้นมี leakage หรือไม่

ผล ablation ใน Phase 9 เป็น **คำอธิบายเท่านั้น** ห้ามใช้เปลี่ยน selected bundle/model
ถ้าผลทำให้ต้องเปลี่ยนการเลือก ให้ย้อน Phase 5–8, นับเป็น trial ใหม่ และ external valid เดิม
ไม่ถือเป็น unbiased confirmation อีก

### 9.6 Boundary re-check

- ตรวจว่า artifact ของ Phase 5–9 ไม่มีแถว `trade_date >= 2025-02-26` ซึ่งเป็น test boundary
- ตรวจว่าไม่มี blind-test row ที่ `trade_date >= 2026-09-26` ปะปนใน artifact ใด
- ตรวจว่า boundary ที่ใช้จริงยังตรงกับ `configs/default.yaml`
- ตรวจว่า train กับ valid ไม่มี `trade_date` ซ้อนทับกัน และไม่มีการสร้าง test feature
- ตรวจ filesystem access log/manifest ว่าไม่เคยอ่าน test values ไม่ใช่ตรวจเพียงว่า output ไม่มี test
- บันทึกข้อจำกัดว่า V1 ไม่มี adjusted close และ volume/corporate-action ambiguity ยังมีอยู่

## 2. ทำไปเพื่ออะไร

เพื่อพิสูจน์ว่าผลที่ได้ไม่ได้มาจาก leakage **ก่อน** ที่จะใช้ test set เพราะ test ใช้ได้ครั้งเดียว
ถ้าเปิดไปแล้วพบว่ามี leakage เราจะไม่มี holdout ที่สะอาดเหลืออีก

`AGENTS.md` ระบุว่า "Investigate unexpectedly strong results for leakage before treating
them as an improvement" — Phase นี้ทำให้ข้อนั้นเป็นขั้นตอนที่มีหลักฐาน ไม่ใช่คำแนะนำลอย ๆ

## 3. บทเรียนจาก Made With ML

- **Testing › Models** — behavioral testing มองโมเดลเป็น black box แล้วทดสอบพฤติกรรม
  ด้วย invariance, directional และ minimum functionality การทดสอบแบบนี้จับปัญหาที่ metric
  รวมจับไม่ได้
- **Model › Evaluation** — behavioral testing เป็นชั้นหนึ่งของ evaluation ไม่ใช่ของแถม
  และควรวิเคราะห์กรณีที่ผิดพลาดอย่างเป็นระบบ
- **Testing › Code** — เมื่อเจอปัญหา ให้เขียนเทสต์ที่จับปัญหานั้นไว้เพื่อกันการเกิดซ้ำ

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p09_audit.py` | `audit_features()`, `shuffled_target_test()`, `lag1_copy_test()`, `behavioral_tests()`, `ablation()` |
| `tests/test_task3_p09_audit.py` | ทดสอบว่า audit จับ leakage สังเคราะห์ได้จริง เช่น ใส่ feature ที่เป็น `close_t` แล้วต้องถูกจับ |

## 5. Output ที่ต้องได้

- `data/processed/task3/audit/<RUN_ID>/leakage_audit.json` — ต้องมี `"status": "PASS"`
- `data/processed/task3/audit/<RUN_ID>/shuffled_target_report.json`
- `data/processed/task3/audit/<RUN_ID>/lag_copy_report.json`
- `data/processed/task3/audit/<RUN_ID>/behavioral_tests.json`
- `data/processed/task3/audit/<RUN_ID>/ablation_report.json`
- `data/processed/task3/audit/<RUN_ID>/test_untouched_attestation.json` — บันทึกยืนยันว่า
  ยังไม่เคยอ่านค่าใน `test.parquet`

## 6. Exit checklist

- [ ] ทุก feature ถูก map กับ fields-at-cutoff matrix ครบ ไม่มีตัวไหนตกสำรวจ
- [ ] causal test suite จาก Phase 5 ผ่านซ้ำกับ selected bundle และ checksum ตรงกัน
- [ ] shuffled-target ไม่มี positive skill, delta correlation ใกล้ศูนย์ และแย่กว่า unshuffled
- [ ] lag-1 copy report มี price และ delta diagnostics พร้อม MAE skill เทียบ naive
- [ ] behavioral test ผ่านครบทั้ง 3 ประเภท
- [ ] coherent shift รายงาน equivariance error ครบ ไม่ใช่ดูเฉพาะทิศทาง
- [ ] ablation ใช้เพื่ออธิบายเท่านั้น หรือถ้าทำให้เปลี่ยน selection ได้ย้อน Phase 5–8 และบันทึก deviation
- [ ] ไม่มี test/blind-test row ปะปน และ boundary ตรงกับ config
- [ ] train กับ valid ไม่ซ้อนกัน และยังไม่มี test feature artifact
- [ ] `leakage_audit.json` มีสถานะ `PASS`
- [ ] **`test_untouched_attestation.json` ยืนยันว่ายังไม่เคยรัน test** ← เงื่อนไขเปิด Phase 10
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

# Phase 10 — Final Evaluation และ Reporting

## 1. ต้องทำอะไร

### 10.1 Sealed historical-test evaluation

ก่อนเปิด test ต้องสร้าง `sealed_evaluation_manifest.json` จากสิ่งที่ freeze แล้วทั้งหมด:

- clean code commit และ command ของ evaluation entry point
- SHA-256 ของ test file/data release, feature registry และ selected bundle
- SHA-256 ของ serialized preprocessing/model ต่อ symbol
- hyperparameters, seeds, target/reconstruction spec, metric/slice spec และ naive baseline values
- หลักฐาน Phase 9 PASS และ test-untouched attestation

จากนั้นทำ **หนึ่ง authorized evaluation workflow**: โหลด historical test, สร้าง test feature
ด้วยฟังก์ชัน deterministic เดิมเป็นครั้งแรกโดยใช้เฉพาะ history ที่พร้อม ณ origin, โหลด frozen
pipeline, predict แล้วจึง join actual เพื่อวัดผล ทุกขั้นเขียน access log และ checksum

การ replay ต้องอนุญาตให้แถว test ก่อนหน้าเป็น completed history ของแถว test ถัดไป แต่ห้ามให้
OHLCV ของ origin ปัจจุบันหรืออนาคตเข้า feature ของ origin นั้น

> **ห้ามกลับไปแก้โมเดลหลังเห็นผล test**
>
> ถ้าจำเป็นต้องแก้จริง ๆ ผลนั้นจะไม่ใช่ผล test ที่สะอาดอีกต่อไป ต้องประกาศชัดเจนในรายงานว่า
> test ถูกใช้ในการปรับปรุงกี่รอบ และผลที่รายงานมีสถานะเป็น validation ไม่ใช่ holdout

### 10.2 Metrics

| Metric | บทบาท |
|---|---|
| **MAE** | metric หลักตาม `README.md` §4 |
| **RMSE** | metric รอง ไวต่อความคลาดเคลื่อนขนาดใหญ่ |
| **MAPE** | ประกอบการวิเคราะห์ |
| **R²** | ประกอบการวิเคราะห์ |
| **MASE** | ใช้ `scale_symbol` ที่ freeze จาก train ตาม §4.2 — เทียบข้าม split และข้าม symbol ได้ |
| **Skill score** | `1 - MAE_model/MAE_naive` บน test — **ตัวชี้ขาดว่าชนะ naive หรือไม่** |
| **Delta MAE/correlation** | วัดความสามารถที่เพิ่มจาก `close_(t-1)` โดยไม่ถูก price persistence บัง |
| **Error-difference CI** | circular moving-block bootstrap ตาม acceptance protocol; รายงาน uncertainty ไม่ใช้ tune |

คำนวณ naive baseline บน test ใน Phase นี้เพื่อใช้เป็นตัวหารของ **skill score** เท่านั้น

> **MASE ต้องใช้ `scale_symbol` ที่ freeze ไว้จาก train ตั้งแต่ Phase 4** ห้ามคำนวณตัวหารใหม่
> จาก naive MAE ของ test มิฉะนั้นค่าจะเทียบกับ valid ไม่ได้ และไม่ใช่ MASE ตามนิยาม

> **คำเตือนการตีความ:** R² บน price level มักสูงเกือบ 1 เสมอ เพราะราคามีแนวโน้มระยะยาว
> ซึ่งอธิบายความแปรปรวนได้เกือบทั้งหมดโดยไม่ต้องมีความสามารถในการทำนายจริง
> **ห้ามใช้ R² สูงเป็นหลักฐานว่าโมเดลดี** เช่นเดียวกับ MAPE ที่ตีความข้ามหุ้นได้ยากเพราะ
> ระดับราคาต่างกัน ให้ยึด MAE และ MASE เป็นหลัก

### 10.3 Slice analysis

Made With ML ย้ำว่าอย่าดูแต่ค่ารวม ให้ดูผลแยกตาม subset ที่สำคัญ **บังคับทำอย่างน้อย 5 มุม**
ทุก slice ต้องรายงานจำนวนแถวควบคู่ metric และห้ามนิยาม threshold หลังเห็น test

| Slice | เหตุผล |
|---|---|
| ต่อ symbol | KBANK และ ADVANC มีพฤติกรรมต่างกันชัดเจน |
| ต่อปี | ดูว่าผลเสื่อมลงตามเวลาหรือไม่ |
| ต่อขนาด `prev_gap_days` | แถวที่ตามหลังช่องว่างยาวควรทำนายยากกว่า |
| ต่อระดับความผันผวน | ใช้ threshold ของ `return_std_20` ที่ freeze จาก train; ห้ามหา quantile ใหม่จาก test |
| แยกวันที่ราคาขึ้นกับราคาลง | ดูว่าโมเดลมี bias ไปทางใดทางหนึ่งหรือไม่ |

นิยาม volatility เป็น low/mid/high จาก train percentiles 33.3/66.7 ต่อ symbol และ
`prev_gap_days` ใช้ bins `1`, `2–3`, `>=4` ตาม `slice_spec.json` ที่ freeze ใน Phase 8

### 10.4 กราฟ — อย่างน้อย 4 แบบ

1. Actual เทียบ predicted ตามเวลา แยกตาม symbol
2. Scatter ของ predicted เทียบ actual พร้อมเส้น y = x
3. Residual ตามเวลา เพื่อดู drift
4. การกระจายของ residual

### 10.5 Model card

ต่อ symbol ต้องมี: โมเดลที่เลือก, parameterization, feature set, hyperparameters, seed,
metric บน valid และ test, uncertainty, ข้อจำกัด และเงื่อนไขที่ไม่ควรนำไปใช้

### 10.6 ที่เก็บและ schema ของ prediction

> ต้องตรงกับ [`data/predictions/README.md`](../../../data/predictions/README.md) และ
> [`src/task3/versions1/README.md`](README.md) ซึ่งระบุตรงกันว่า prediction เก็บที่ `data/predictions/`
> ไม่ใช่ `data/processed/`

**ที่เก็บ:** `data/predictions/` ตามรูปแบบชื่อไฟล์ที่เอกสารต้นทางยกตัวอย่างไว้

```text
data/predictions/KBANK_regression_predictions.csv
data/predictions/ADVANC_regression_predictions.csv
```

**Schema — ต้องมีครบตามที่ `data/predictions/README.md` กำหนด**

| คอลัมน์ | ที่มา | สถานะ |
|---|---|---|
| `timestamp` | เวลาอ้างอิงของ prediction พร้อม timezone | บังคับตามเอกสารต้นทาง |
| `symbol` | `KBANK` หรือ `ADVANC` | บังคับ |
| `task` | `task3` | บังคับ |
| `prediction` | ราคาที่ทำนาย หน่วยบาท | บังคับ |
| `actual` | ราคาปิดจริง เติมเมื่อทราบผล | บังคับ |
| `model_name` | เช่น `RandomForestRegressor` | บังคับ |
| `model_version` | run identifier หรือ `code_version` | บังคับ |
| `created_at` | เวลาที่สร้าง prediction | บังคับ |
| `trade_date` | วันซื้อขายของแถว | เพิ่มเติม ใช้ join กับ master |
| `parameterization` | `level` หรือ `delta` | เพิ่มเติม |

**กติกาการเขียนไฟล์** ตาม `data/predictions/README.md`:

- เขียน prediction-only artifact และ SHA-256 **ก่อน** join actual เพื่อพิสูจน์ว่าค่าทำนาย
  ไม่ถูกแก้หลังเห็นคำตอบ จากนั้นจึงสร้าง evaluation copy ที่มี `actual` ตาม schema
- **ห้ามแก้ผล prediction เดิมทับโดยไม่มีหลักฐาน** เมื่อเปลี่ยนโมเดลให้สร้างไฟล์หรือ
  version ใหม่ ไม่ใช่เขียนทับของเดิม
- `data/predictions/*` ถูก `.gitignore` ยกเว้น `README.md` ไฟล์ prediction จึงอยู่ local
  ส่วนสรุปผลไปอยู่ใน `FINAL_REPORT_TASK3.md` ที่ commit
- บันทึก SHA-256 ของไฟล์ prediction ลงใน manifest ของ Phase 10 เพื่อให้ตรวจย้อนหลังได้

### 10.7 Limitations ที่ต้องเขียนตามจริง

- ความต่างของช่วงราคาระหว่าง split และผลต่อความสามารถในการ extrapolate
- dataset มีช่องว่างจาก exclusion 149 แถว ไม่รับประกันว่ามีครบทุกวันทำการ
- ยังไม่มีการปรับ corporate action — `adjusted_close` ถูกตัดออกจาก V1
- `30m` ยัง deferred จึงไม่มีข้อมูล intraday มาช่วย
- `retrieved_at` เป็น audit timestamp ไม่ใช่หลักฐานความพร้อมใช้ในอดีต
- ถ้าโมเดลแพ้ naive ให้เขียนตรง ๆ ว่าแพ้ พร้อมตัวเลข
- ผลใน Phase นี้คือ **historical holdout evaluation** ไม่ใช่ blind deployment test;
  ช่วง blind test เริ่ม `2026-09-26` และต้องมี protocol แยกก่อนใช้งานจริง

## 2. ทำไปเพื่ออะไร

เพื่อรายงานผลตามจริงและอธิบายได้ว่าโมเดลทำงานได้ดีตรงไหนและพังตรงไหน

Made With ML › Evaluation ระบุว่าการดูแต่ metric รวมทำให้พลาดจุดอ่อนที่สำคัญ การทำ
fine-grained analysis และ slicing คือสิ่งที่แยกรายงานที่ใช้ตัดสินใจได้ ออกจากรายงานที่มีแค่ตัวเลขเดียว

## 3. บทเรียนจาก Made With ML

- **Model › Evaluation** — ไล่จาก coarse-grained → fine-grained → **slicing** →
  interpretability คอร์สย้ำว่าให้ตรวจ per-class และ per-slice ไม่ใช่แค่ค่ารวม และให้วิเคราะห์
  กรณีที่ผิดพลาดอย่างเป็นระบบ สำหรับ regression เราแปลง per-class เป็น per-slice
- **Utilities › Documentation** — เอกสารคือการลงทุนระยะยาว รายงานต้องอ่านรู้เรื่อง
  โดยไม่ต้องเปิดโค้ด
- **Reproducibility › Versioning** — รายงานต้องผูกกับ code version, data checksum และ
  model checksum เพื่อให้ตรวจย้อนหลังได้

## 4. เขียน code ที่ไหน

| ไฟล์ | หน้าที่ |
|---|---|
| `src/task3/versions1/p10_evaluate.py` | sealed workflow, causal test-feature replay, metrics/slices/plots/model card |
| `tests/test_task3_p10_evaluate.py` | ทดสอบสูตร metric, frozen slice thresholds, test access guard และ artifact immutability |

## 5. Output ที่ต้องได้

- `data/processed/task3/final/<RUN_ID>/test_metrics.json`
- `data/processed/task3/final/<RUN_ID>/slice_metrics.json`
- `data/processed/task3/final/<RUN_ID>/sealed_evaluation_manifest.json`
- `data/processed/task3/final/<RUN_ID>/test_access_log.json`
- `data/processed/task3/final/<RUN_ID>/prediction_only/*.csv`
- **`data/predictions/KBANK_regression_predictions.csv`**
  และ **`data/predictions/ADVANC_regression_predictions.csv`** — schema ตาม §10.6
- `data/processed/task3/final/<RUN_ID>/plots/*.png`
- `data/processed/task3/final/<RUN_ID>/model_card_{KBANK,ADVANC}.json`
- `src/task3/versions1/FINAL_REPORT_TASK3.md` (commit) — รูปแบบเดียวกับ `FINAL_REPORT_V1.md`
  ของ data pipeline

## 6. Exit checklist

- [ ] sealed manifest ถูกเขียนก่อนเปิด test และผูก clean code/data/feature/preprocess/model checksums
- [ ] test ถูกเปิดใน authorized workflow เดียว มีหลักฐานใน access log และ manifest
- [ ] test features ถูกสร้างครั้งแรกใน Phase นี้ด้วย causal replay และ checksum ถูกบันทึก
- [ ] โมเดลที่ใช้คือโมเดลเดียวกับที่ระบุใน `selected_model.json` — ตรวจด้วย checksum
- [ ] รายงาน MAE, RMSE, MAPE, R², MASE, delta diagnostics และ block-bootstrap CI ครบ
- [ ] เทียบกับ naive บน test อย่างชัดเจนและระบุตรง ๆ ว่าชนะหรือแพ้
- [ ] slice analysis ครบทั้ง 5 มุม ทุก slice มี sample size และใช้ threshold ที่ freeze จาก train
- [ ] กราฟครบ 4 แบบ แยกตาม symbol
- [ ] model card ครบทั้งสอง symbol
- [ ] prediction เขียนลง `data/predictions/` ด้วย schema ครบทุกคอลัมน์บังคับตาม §10.6
- [ ] prediction-only artifact ถูก hash ก่อน join actual และ evaluation copy ตรงกับ prediction เดิม
- [ ] ไม่มีการเขียนทับไฟล์ prediction เดิม
- [ ] limitations เขียนครบตามหัวข้อ §10.7 รวมถึงกรณีที่ผลไม่ดี
- [ ] มีคำเตือนการตีความ R² และ MAPE ในรายงาน
- [ ] ไม่มีการแก้โมเดลหลังเห็นผล test หรือถ้ามี ได้ประกาศไว้ชัดเจนในรายงาน
- [ ] รายงานผูกกับ `code_version`, dataset checksum และ model checksum
- [ ] ระบุชัดว่าผลนี้เป็น historical holdout ไม่ใช่ blind deployment test
- **Cross-cutting gate**
  - [ ] C1 · C2 · C3 · C4 ผ่าน

---

## Definition of Done ของ Task 3

Task 3 ถือว่าเสร็จตามขอบเขตเอกสารนี้เมื่อครบทุกข้อ:

- [ ] Phase 0 ถึง 10 ปิดครบ ทุก Phase มี exit checklist ที่ติ๊กครบและมี artifact
- [ ] มีโมเดลที่เลือกแล้วสำหรับ KBANK และ ADVANC พร้อมเหตุผล
- [ ] มี ANN อย่างน้อย 1 โมเดลในการทดลอง ตาม requirement ของรายวิชา
- [ ] `leakage_audit.json` มีสถานะ `PASS`
- [ ] `FINAL_REPORT_TASK3.md` มีผลบน test พร้อมเทียบ naive และ slice analysis
- [ ] `python -m unittest discover -s tests` ผ่านทั้งหมด
- [ ] `python -m compileall -q src` ผ่าน
- [ ] ไม่มี dependency ใหม่ที่ไม่ได้รับอนุมัติ และ Task 1 กับ Task 2 ยังทำงานได้
- [ ] `git status --short` ไม่มีไฟล์ที่ไม่เกี่ยวข้องกับงานนี้
- [ ] เอกสารที่เกี่ยวข้องถูกอัปเดตให้ตรงกับผลจริง

---

## References

### หลักการทำนายและ baseline

- Hyndman, R.J. & Athanasopoulos, G. *Forecasting: Principles and Practice* (3rd ed).
  https://otexts.com/fpp3/ — โดยเฉพาะ Ch.5 The forecaster's toolbox (naïve method)
  และ 5.8 Evaluating point forecast accuracy
- Hyndman, R.J. & Koehler, A.B. (2006). "Another look at measures of forecast accuracy."
  *International Journal of Forecasting* — ที่มาของ MASE และคำอธิบายข้อจำกัดของ MAPE

### Data leakage และ validation

- Kaufman, S., Rosset, S. & Perlich, C. (2012). "Leakage in Data Mining: Formulation,
  Detection, and Avoidance." *ACM TKDD*
- scikit-learn — `TimeSeriesSplit` (ใช้อ้างอิงข้อสมมติเรื่อง equally spaced samples) และ `Pipeline`
  https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html
- Künsch, H.R. (1989). "The Jackknife and the Bootstrap for General Stationary Observations."
  *The Annals of Statistics* — ที่มาของ moving-block bootstrap สำหรับ dependent observations
- López de Prado, M. (2018). *Advances in Financial Machine Learning*, Wiley — Ch.7
  cross-validation สำหรับข้อมูลการเงิน

### ความคาดหวังต่อผลลัพธ์

- Makridakis, S., Spiliotis, E. & Assimakopoulos, V. (2018). "Statistical and Machine
  Learning forecasting methods: Concerns and ways forward." *PLOS ONE*
- Makridakis, S. et al. (2020). "The M4 Competition: 100,000 time series and 61 forecasting
  methods." *International Journal of Forecasting*
- Gu, S., Kelly, B. & Xiu, D. (2020). "Empirical Asset Pricing via Machine Learning."
  *Review of Financial Studies*

### MLOps และกระบวนการ

- Made With ML — https://madewithml.com/ โดยเฉพาะ Design › Systems design,
  Data › Preparation / Exploration / Preprocessing, Model › Training / Tracking / Tuning /
  Evaluation, Developing › Scripting / CLI, Utilities, Testing, Reproducibility › Versioning

### เอกสารตลาด

- ดู [`data/docs/KNOWLEDGE.md`](../../../data/docs/KNOWLEDGE.md) สำหรับ SET specification, trading hours,
  tick size และ corporate action

---

## ภาคผนวก — ข้อมูลอ้างอิงของ dataset

ตัวเลขด้านล่างมาจาก Final Master Dataset V1 และไฟล์ split ที่ release แล้ว ใช้เป็นค่าอ้างอิง
ในการตรวจสอบ Phase 2

### จำนวนแถว

| Split | KBANK | ADVANC | รวม |
|---|---:|---:|---:|
| train | 1,702 | 1,702 | 3,404 |
| valid | 289 | 312 | 601 |
| test | 358 | 358 | 716 |
| **รวม** | **2,349** | **2,372** | **4,721** |

### Boundaries

| Split | ตั้งแต่ | ถึง (exclusive) |
|---|---|---|
| train | 2016-08-25 | 2023-08-26 |
| valid | 2023-08-26 | 2025-02-26 |
| test | 2025-02-26 | 2026-09-26 |
| blind test | 2026-09-26 | — |

### Checksum อ้างอิง

```text
master_prices_v1.parquet
f1e3f2e6d2e759ae275771bf044fc86f4d235a1b2e8e9d402288e20e3190d223
```

ไฟล์ split ตรวจกับ `data/final_data/master-prices-v1-splits/split_checksums.json`

### ข้อจำกัดของ dataset ที่ยอมรับแล้ว

- ตัดแถว OHLC ที่ผิดกฎ 4 แถว และ zero-volume 145 แถว รวม 149 แถว โดยไม่มี imputation
- ไม่รับประกันว่ามีแถวครบทุกวันทำการ ระยะห่างระหว่างแถวจึงไม่คงที่
- `adjusted_close` ถูกตัดออกจาก schema เพราะ corporate-action verification ยังไม่ครบ
- `30m` ยัง deferred
- ใช้ Yahoo historical daily เป็น primary source และตรวจกับ SET เฉพาะช่วงซ้อนทับ
  117 แถวต่อ symbol จึงเหมาะกับงาน coursework ไม่ใช่ production market feed

### หมายเหตุเรื่องสถิติของ test set

เอกสารนี้ **ไม่ระบุค่าสถิติหรือ metric ใด ๆ ที่คำนวณจาก test set** โดยเจตนา ค่าเหล่านั้น
จะปรากฏครั้งแรกใน output ของ Phase 10 เท่านั้น เพื่อไม่ให้ตัวเลขจาก test มีอิทธิพลต่อการ
ตัดสินใจใน Phase 3 ถึง 8
