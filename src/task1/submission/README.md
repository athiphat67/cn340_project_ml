# Task 1 — ชุดส่งงานและเชื่อมต่อกับ Task อื่น

Final Report ฉบับส่งอาจารย์อยู่ที่ [../FINAL_REPORT_SUBMISSION.md](../FINAL_REPORT_SUBMISSION.md)

เลือกส่งงานวันที่ 10 กันยายน 2026: **ADVANC ใช้ workflow V3.4.1 history gate;
KBANK ใช้ V3.10 soft gate** โดยเลือกแยกหุ้นจาก Accuracy ของผลหลักที่ทายครบ
300 วันบน Development cohort เดิม ไม่ใช้คะแนน sealed Test เลือกโมเดล

| หุ้น | Workflow ที่เลือก | Accuracy | ถูก/ทั้งหมด | Balanced accuracy | V3 อ้างอิง |
|---|---|---:|---:|---:|---:|
| ADVANC | V3.4.1 history gate | 57.33% | 172/300 | 57.05% | 54.67% |
| KBANK | V3.10 soft gate | 57.00% | 171/300 | 57.09% | 54.67% |

เลือกเป็น **coursework submission** ตามคำขอให้เลือกตัวดีที่สุดเพื่อส่งอาจารย์
การเลือกข้ามเวอร์ชันครั้งนี้ดูผล Development ที่ใช้วิจัยซ้ำ จึงมี selection bias
และไม่ถือว่าเปลี่ยนผล NO-GO ทางสถิติของงานวิจัยเดิมเป็น PASS
ไม่รับรองว่าเหนือ V3 อย่างมีนัยสำคัญหรือว่าจะได้ 70% เมื่อใช้จริง
ยังไม่มีคะแนน Test ของชุดส่งงานนี้

ตัวเลขในตารางเป็นผลของ **กระบวนการเลือก/ฝึกในแต่ละ walk-forward fold**
ไม่ใช่ Test accuracy ของไฟล์โมเดลที่ refit ครั้งสุดท้าย
ไม่ใช้ผล Validation เก่าราว 67% หรือคะแนน fixed exploratory มาปะปนในตารางนี้

## โมเดลที่ refit เพื่อใช้งาน

| หุ้น | Estimator ในไฟล์ส่งงาน | Input | ข้อมูลฝึก |
|---|---|---|---|
| ADVANC | ExtraTreesClassifier: 192 trees, depth 8, min leaf 12; ทาย parity flip | pooled profile 47 features | ADVANC 1,154 วัน ถึง 2026-06-11 |
| KBANK | RandomForestClassifier สองตัว: 192 trees, depth 5, min leaf 20; binary flip + absolute tick movement แล้วรวมด้วย soft gate | pooled profile 47 features + gate ใช้ 2 ค่าจากชุดเดิม | 7 หุ้นรวม 7,560 แถว ถึง 2026-06-11 |

ADVANC ใช้ model/scenario ที่ V3 เลือกใน final Development inner folds ไว้แล้ว
จากนั้นใช้ history selector ของ V3.4.1 เลือก control/rolling/decay ตามกติกาเดิม
รอบ refit นี้เลือก `control` (ใช้ประวัติเต็ม) ไม่เลือกจากคะแนน training fit
KBANK เรียน soft gate จาก prediction ของ chronological inner OOF เท่านั้น
ทุกโมเดลใช้ seed 340, threshold 0.5 และ imputer/scaler ที่ fit จากแถวฝึก

`selection.json` ล็อกพารามิเตอร์ ผลหลัก จำนวนคำตอบถูก คะแนนราย fold
และ checksum ของหลักฐานเดิมไว้ อ่านได้โดยไม่ต้องมีโฟลเดอร์ผลทดลองทั้งหมด
MLP/ANN เคยถูกฝึกและเปรียบเทียบใน V3 แล้ว แต่ไม่ใช่ estimator สุดท้ายของสองหุ้นนี้
ดู implementation ที่ `../pooled_flip_v3/models.py` และ contract
`../../../configs/task1_pooled_flip_v3.yaml`

## ติดตั้งและสร้างโมเดลบนเครื่องเพื่อน

รันจาก repository root ด้วย Python 3.11:

```powershell
python -m pip install -r src/task1/requirements_task1.txt -c src/task1/submission/constraints.txt
python -m src.task1.submission.train --output result/task1/task1-coursework-v1
```

ก่อนฝึกต้องมีไฟล์ส่วนตัวสองไฟล์นี้ในเครื่อง (ไม่อยู่ใน Git):

```text
data/processed/task1-pooled-flip-v3/features.parquet
data/processed/task1-pooled-flip-v3/daily_reference.parquet
```

ใช้ frozen dataset เดิมเท่านั้น ตรวจ SHA-256 กับ `selection.json` ก่อนฝึก
ถ้าเก็บคนละที่ใช้ `--features PATH --daily PATH` ได้
คำสั่งไม่ต้องมี raw ZIP หรือ result ของงานวิจัยเก่า และไม่มีการอ่านคะแนน Test
ฝึกเฉพาะข้อมูลก่อน 2026-06-12; ไม่ใช้ historical master ที่มี sealed rows
คำสั่งปฏิเสธ output directory ที่มีอยู่เพื่อรักษา artifact เดิม

ผลลัพธ์:

```text
result/task1/task1-coursework-v1/
  task1_bundle.joblib   โมเดลทั้งสองหุ้นและ preprocessing
  manifest.json        รุ่น environment, input hashes, fit details, historical evidence
  feature_schema.json  ชื่อ input 47 ตัวและ class mapping
  verification.json    มีเมื่อรัน historical verification
```

บนเครื่องต้นทางสร้าง bundle นี้แล้ว หากทีมรับส่ง trained artifact ผ่านช่องทางส่วนตัว
ให้ส่ง `task1_bundle.joblib`, `manifest.json`, `feature_schema.json` ไปพร้อมกัน
ใช้ environment ตาม constraints และโหลดเฉพาะ joblib จากคนที่เชื่อถือได้
checksum ตรวจไฟล์เปลี่ยน ไม่ใช่ระบบยืนยันตัวตนผู้ส่ง
อีกทางคือส่ง dataset สองไฟล์ข้างต้นแล้วให้เพื่อน refit ด้วยคำสั่งเดียว

## API สำหรับเชื่อมกับ Task 2/3

```python
from src.task1.submission import load_bundle, build_snapshot, predict_features

bundle = load_bundle("result/task1/task1-coursework-v1")
snapshot = build_snapshot(
    bars=bars_1m_today,
    history=completed_cutoff_history,
    daily_history=completed_daily_closes,
    trade_date="2026-09-28",  # เปลี่ยนเป็นวันซื้อขายที่จะทำนายจริง
)
primary = snapshot[snapshot.symbol.isin(["ADVANC", "KBANK"])]
task1_result = predict_features(bundle, primary)
records = task1_result.to_dict("records")
```

API คืน DataFrame หนึ่งแถวต่อหุ้น ใช้ `symbol + trade_date` join กับผล Task อื่น:

| Field | ความหมาย |
|---|---|
| `task` | `task1` |
| `symbol`, `trade_date` | หุ้นและวันที่ทำนาย |
| `prediction_at` | cutoff 15:45 แบบมี timezone |
| `predicted_class` | 0 = Even, 1 = Odd |
| `predicted_label` | `Even` หรือ `Odd` |
| `probability_odd`, `probability_even` | ค่าประมาณของโมเดล รวมเป็น 1; ไม่ใช่การรับรองความมั่นใจ |
| `model_version`, `status` | รุ่นส่งงานและสถานะ Development-only |

เป้าหมายคือ **คู่/คี่ของ `official raw close / official SET tick size`**
เวลา 15:45 เป็นเวลาทำนาย ไม่ใช่เวลาราคาปิด และไม่ใช่ Task ทายขึ้น/ลง
ใช้เฉพาะแท่งที่จบไม่เกิน 15:45; caller ต้องจัดให้คำทำนายถูกสร้างก่อน 16:00
`prediction_at` เป็น cutoff ของข้อมูล ไม่ได้อ้างว่าเป็นเวลาที่โปรแกรมรันจริง

## ข้อมูลที่ต้องป้อนในวันทำนาย

**ต้องมีข้อมูล 1m ของ 7 หุ้น: ADVANC, KBANK, BBL, KTB, SCB, TRUE, TTB**
แม้ส่งผลเพียงสองหุ้น เพราะใช้ค่าบริบทข้ามหุ้นจากทุกตัวเหมือนตอนฝึก
ไม่สามารถเอา daily DataFrame ของสองหุ้นใส่แทนได้

| Input | คอลัมน์ขั้นต่ำ | กติกา |
|---|---|---|
| `bars` | symbol, bar_end, open, high, low, close | raw 1m, bar_end มี timezone; ถ้ามี timestamp ต้องเป็นเวลาเริ่มแท่ง |
| `history` | symbol, trade_date, cutoff_parity, target | เฉพาะวันก่อนหน้าที่รู้ official close แล้ว; 250 วันล่าสุดต่อหุ้นเพียงพอสำหรับหน้าต่างย้อนหลัง |
| `daily_history` | symbol, trade_date, close | raw daily close ของวันซื้อขายก่อนหน้า รวมครบ 7 หุ้น |

`trade_date` เป็น datetime แบบไม่มี timezone ที่เวลา 00:00
แท่งที่จบหลัง cutoff ถูกกรองก่อนอ่านราคา; ไม่เติมแท่งที่ขาด
schema ผิด, หุ้นไม่ครบ, วันซ้ำ, ราคาไม่อยู่บน tick grid หรือข้อมูล history มีวันปัจจุบัน
จะหยุดพร้อม error แทนการออกคำตอบที่ตรวจสอบไม่ได้
หากมี feature snapshot ที่คำนวณไว้แล้ว เรียก `predict_features` ได้โดยตรง
โดยต้องมี 47 features ตาม `feature_schema.json` และ metadata เวลา
ไม่มีความจำเป็นต้องส่ง target ของวันทำนาย; extra label columns ไม่ถูกป้อนให้โมเดล

หลังตลาดปิด ให้สร้าง `target` ด้วย `src.task1.target.close_tick_parity(official_close)`
แล้ว append `symbol, trade_date, cutoff_parity, target` จาก snapshot ครบ 7 หุ้นเข้า history
พร้อมเติม official daily close ที่ครบถ้วน เก็บ prediction เดิมไว้โดยไม่แก้ย้อนหลัง
frozen features.parquet ใช้เริ่มต้น history ได้ แต่ก่อนทำนายวันใหม่ต้องอัปเดต
วันซื้อขายที่ขาดให้ครบถึงวันก่อนหน้า ไม่ควรใช้ history ที่หยุดอยู่เดือนมิถุนายนกับเดือนกันยายน
ตัว adapter ตรวจวันที่และรูปแบบได้ แต่ไม่สามารถยืนยันเองว่าผู้จัดเตรียมส่ง history ครบทุกวัน

CLI เมื่อมี canonical Parquet พร้อมแล้ว:

```powershell
python -m src.task1.submission.predict_day --bundle result/task1/task1-coursework-v1 --bars path/to/bars_1m.parquet --history path/to/completed_history.parquet --daily-history path/to/completed_daily.parquet --date 2026-09-28 --output task1_predictions_2026-09-28.json
```

CLI เลือกวันที่และ cutoff ผ่าน Arrow predicates ก่อนโหลดข้อมูล และไม่เขียนทับ output เดิม
ไม่มีการเชื่อมต่อ data provider หรือดึงข้อมูลสดอัตโนมัติในชุดนี้

## ตรวจสอบ

```powershell
python -m pytest -q tests/task1/submission
python -m src.task1.submission.verify --bundle result/task1/task1-coursework-v1
```

pytest ใช้ข้อมูลสมมติ ไม่ต้องมี dataset ส่วนตัว (`pytest` เป็น test runner)
verify เป็นการตรวจบนเครื่องวิจัยที่มี artifacts เดิม:
refit/replay ทั้ง 5 folds ต่อหุ้น เทียบ probability กับหลักฐาน hash-pinned เดิม
และตรวจ label-free snapshot ตรงกับ 47 features เดิมบนสามวันก่อน sealed boundary
การตรวจ bundle ด้วยวันอนาคตสมมติเป็น smoke test เท่านั้น ไม่ใช่คะแนน Test
สำหรับเครื่องเพื่อนที่มีเฉพาะชุดส่งงาน ไม่จำเป็นต้องรัน verify ซึ่งต้องใช้ research artifacts เพิ่ม

## สิ่งที่จะ Push ขึ้น GitHub

คงโค้ดวิจัยที่ submission import ใช้ไว้ อย่าคัดลอกเฉพาะโฟลเดอร์ submission ออกเดี่ยว ๆ
คำสั่งนี้เป็นตัวอย่างให้เจ้าของงานตรวจรายการและรันเอง:

```powershell
git add src/task1 tests/task1 "configs/task1_*.yaml"
git diff --cached --name-status
git diff --cached --stat
git diff --check
```

ตรวจ staged files ก่อน commit: ควรเป็น source, tests, config และเอกสาร Task 1
อย่าใช้ `git add .` เพราะ working tree มีไฟล์ data ส่วนตัวอยู่นอก ignored directories
ห้ามเพิ่ม Parquet, ZIP, joblib, result generated, tmp หรือ secret
ไม่ต้องเปลี่ยน `.gitignore` เพื่อส่งโมเดล: ให้เพื่อน refit หรือส่ง artifact ส่วนตัวตามด้านบน

หลังตรวจรายการและผลทดสอบแล้ว ตัวอย่างสำหรับ branch ปัจจุบัน:

```powershell
git commit -m "feat(task1): package per-symbol coursework models and inference API"
git push -u origin task/1-Plan
```

ชุดงานนี้ไม่ได้ commit หรือ push อัตโนมัติ
ข้อจำกัดเดิมของ timezone/การปรับราคาย้อนหลังต้นทางยังอยู่ จึงใช้สถานะ coursework
และไม่อ้างว่าเป็นโมเดลพร้อมใช้งานจริงที่ผ่านการรับรองข้อมูลแล้ว
