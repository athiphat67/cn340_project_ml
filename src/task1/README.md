# Task 1 — Even/Odd Stock Price Classification

## 1. ภาพรวม

Task 1 คือการสร้างระบบ Machine Learning สำหรับจำแนกว่าราคาปิดของหุ้นมีลำดับตาม tick ของ SET เป็นเลขคู่หรือเลขคี่

รองรับหุ้น:

- `KBANK`
- `ADVANC`

ประเภทปัญหา:

- Binary Classification
- Class `Even`
- Class `Odd`

เป้าหมายของ Task 1 คือการสร้าง pipeline ที่ทำซ้ำได้ ตรวจสอบย้อนหลังได้ ป้องกัน data leakage และสามารถสร้าง prediction จากข้อมูลใหม่ได้

กระบวนการหลักคือ:

```text
Master Dataset
    ↓
ตรวจสอบข้อมูล
    ↓
สร้าง Target
    ↓
สร้าง Feature
    ↓
แบ่ง Train / Validation / Test
    ↓
Train Models
    ↓
ปรับ Hyperparameter
    ↓
ประเมินและเลือกโมเดล
    ↓
สร้าง Prediction
```

---

## 2. Data Contract ที่ใช้

Task 1 ใช้ข้อมูลจาก Master Dataset ที่ผ่านการตรวจสอบแล้ว โดยข้อมูลควรมี field อย่างน้อยดังนี้:

| Field | ความหมาย |
|---|---|
| `symbol` | `KBANK` หรือ `ADVANC` |
| `trade_date` | วันที่ซื้อขาย |
| `timestamp` | เวลา bar สำหรับข้อมูล intraday |
| `open` | ราคาเปิดแบบ raw |
| `high` | ราคาสูงสุดแบบ raw |
| `low` | ราคาต่ำสุดแบบ raw |
| `close` | ราคาปิดแบบ raw |
| `volume` | ปริมาณการซื้อขาย |
| `interval` | เช่น `1d` หรือ `30m` |
| `is_complete` | bar ปิดสมบูรณ์แล้วหรือไม่ |
| `retrieved_at` | เวลาที่ดึงข้อมูล |

### กฎการใช้ข้อมูล

- ใช้ raw/unadjusted price ตาม contract
- ใช้เฉพาะ bar ที่ปิดสมบูรณ์แล้ว
- ข้อมูลต้องเรียงตามเวลา
- ตรวจสอบ duplicate, missing value และ anomaly ก่อนใช้งาน
- Feature ต้องสร้างจากข้อมูลที่มีอยู่ก่อน prediction cutoff
- ห้ามใช้ข้อมูลอนาคตหรือ target เป็น feature

---

## 3. Target Definition

Task 1 ใช้ raw closing price เพื่อสร้าง label `Even` หรือ `Odd` ตามจำนวน tick ของ SET

```text
tick_index = raw_close / official_SET_tick_size(raw_close)

tick_index % 2 = 0 → Even
tick_index % 2 = 1 → Odd
```

### กฎการสร้าง Target

1. ใช้ raw close เท่านั้น
2. ใช้ official SET tick-size rule
3. คำนวณโดยไม่สูญเสีย precision
4. `tick_index` ต้องเป็นจำนวนเต็ม
5. ห้ามปัดราคาเพื่อบังคับสร้าง label
6. หาก `tick_index` ไม่เป็นจำนวนเต็ม ให้หยุด pipeline และตรวจสอบข้อมูล
7. ต้องแสดงจำนวนตัวอย่างของ `Even` และ `Odd` ก่อน train

ตัวอย่างเชิงแนวคิด:

```text
raw_close = 50.50
tick_size = 0.25

tick_index = 50.50 / 0.25 = 202
202 % 2 = 0

label = Even
```

การคำนวณจริงต้องใช้วิธีที่รักษา precision ของราคาและ tick size

---

## 4. Prediction Cutoff

มาตรฐานของโปรเจกต์กำหนดให้สร้าง prediction เวลา:

```text
prediction_at = 15:45
deadline = ก่อน 16:00
timezone = Asia/Bangkok
```

Feature ที่ใช้ต้องเป็นข้อมูลที่มีอยู่จริงก่อนเวลา `15:45` เท่านั้น

ห้ามใช้:

- close ของวันเป้าหมาย
- target ของวันเป้าหมาย
- bar ที่ยังไม่ปิด
- ข้อมูลหลังเวลา `15:45`
- ข้อมูลที่ provider เผยแพร่ภายหลังแต่มี timestamp ย้อนหลัง

หากใช้ daily data ซึ่งยังไม่สามารถยืนยันข้อมูลก่อน cutoff ได้ ให้ระบุผลลัพธ์เป็น historical experiment และยังไม่สรุปว่าเป็น production-ready prediction

---

## 5. Task 1 Workflow

## Phase 0 — Contract Check

### เป้าหมาย

ตรวจสอบว่า dataset สามารถใช้กับ Task 1 ได้ก่อนเริ่มสร้าง target และ feature

### งานที่ต้องทำ

- ตรวจ symbol
- ตรวจ schema และ data types
- ตรวจ raw/adjusted price policy
- ตรวจ interval และ timezone
- ตรวจ `is_complete`
- ตรวจ coverage date
- ตรวจ data-quality report
- ตรวจ anomaly หรือ quarantined rows
- ตรวจ prediction cutoff

### Checklist

- [ ] Dataset มี version
- [ ] Schema ตรงตาม contract
- [ ] มี `KBANK` และ `ADVANC`
- [ ] ใช้ raw price
- [ ] มีวันที่หรือ timestamp ที่ถูกต้อง
- [ ] ข้อมูลเรียงตามเวลา
- [ ] รู้จัก duplicate และ missing value ทุกจุด
- [ ] รู้สถานะ anomaly
- [ ] ยืนยันข้อมูลที่ใช้ก่อน cutoff ได้

### Output

- Dataset acceptance summary
- Input schema validation result
- Open issues list
- Dataset version ที่ใช้ในการทดลอง

### Phase Gate

หาก schema, raw-price policy, timestamp หรือ cutoff ยังไม่ชัดเจน ให้หยุดก่อนเริ่ม train โมเดลจริง

---

## Phase 1 — Target Rule และ Baseline

### เป้าหมาย

สร้าง label อย่างถูกต้อง และสร้าง baseline สำหรับใช้เปรียบเทียบกับโมเดล Machine Learning

### งานที่ต้องทำ

1. Implement tick-size lookup
2. Implement target-label generation
3. ตรวจสอบว่า tick index เป็นจำนวนเต็ม
4. แสดง class distribution
5. สร้าง majority-class baseline
6. คำนวณ baseline metrics

### Baseline ที่แนะนำ

- Majority class
- Dummy Classifier
- Simple heuristic ที่สามารถอธิบายได้ หากมีเหตุผลรองรับ

### Checklist

- [ ] Target ใช้ raw close
- [ ] ใช้ official SET tick-size rule
- [ ] ไม่ปัดราคาเพื่อสร้าง label
- [ ] tick index เป็นจำนวนเต็ม
- [ ] มีจำนวน `Even/Odd` แยกตาม symbol
- [ ] มี majority baseline
- [ ] รายงาน Accuracy และ F1-score ของ baseline
- [ ] มี unit test สำหรับ target rule
- [ ] ตรวจตัวอย่าง label ด้วยมือ

### Output

- Target builder
- Labelled dataset หรือ target column
- Class distribution report
- Baseline metrics report
- Target-rule unit tests

### Phase Gate

หากมีเพียง class เดียว หรือ tick index ไม่ถูกต้อง ต้องหยุดและตรวจสอบข้อมูลก่อนดำเนินการต่อ

---

## Phase 2 — Feature Engineering

### เป้าหมาย

สร้าง feature ที่ใช้ข้อมูลในอดีตหรือข้อมูลที่มีอยู่ก่อน cutoff เท่านั้น

### Feature เริ่มต้นที่แนะนำ

#### Price Features

- Previous close
- Return ย้อนหลัง
- Open-close change
- High-low range
- Gap จาก previous close
- Moving average

#### Volume Features

- Volume
- Volume change
- Rolling average volume
- Relative volume

#### Volatility Features

- Rolling standard deviation
- Historical range
- Intraday volatility หากมีข้อมูล intraday

### กฎการสร้าง Feature

- ทุก feature ต้องมี availability time
- Rolling feature ต้องใช้ข้อมูลอดีตเท่านั้น
- ต้อง shift feature เมื่อจำเป็น
- ห้ามใช้ target ในการสร้าง feature
- ห้ามใช้ close ของวันเป้าหมายก่อน cutoff
- Scaler, imputer และ transformation ต้อง fit จาก train เท่านั้น

### Checklist

- [ ] ทุก feature มีคำอธิบาย
- [ ] ทุก feature ระบุช่วงเวลาที่ใช้
- [ ] ทุก feature ใช้ข้อมูลที่มีอยู่ก่อน cutoff
- [ ] ไม่มี target leakage
- [ ] Rolling calculation ไม่เห็นข้อมูลอนาคต
- [ ] Missing value หลัง feature engineering ถูกตรวจสอบแล้ว
- [ ] Feature pipeline ทำซ้ำได้
- [ ] มี test สำหรับ leakage-sensitive features

### Output

- Feature builder
- Feature dictionary
- Feature validation report
- Feature leakage test

### Phase Gate

หากไม่สามารถอธิบายได้ว่า feature แต่ละตัวมีอยู่เมื่อใด ห้ามนำ feature นั้นไปใช้ train

---

## Phase 3 — Time-based Split

### เป้าหมาย

แบ่งข้อมูลให้ใกล้เคียงกับการใช้งานจริง

```text
อดีต ───── Train ───── Validation ───── Test ───── อนาคต
```

### หน้าที่ของแต่ละชุด

- Train: ใช้ fit model
- Validation: ใช้เลือก model และ hyperparameter
- Test: ใช้รายงานผลสุดท้าย
- Blind test: ใช้ประเมินการใช้งานหลัง freeze model

### กฎการแบ่งข้อมูล

- ห้าม random split
- ห้าม shuffle ข้ามเวลา
- ห้ามมีข้อมูลซ้ำข้าม split
- Test ต้องอยู่หลัง validation
- บันทึกช่วงวันที่จริงของแต่ละ split
- บันทึกจำนวน class ในแต่ละ split

### Checklist

- [ ] Split เรียงตามเวลา
- [ ] ไม่มี overlap
- [ ] Test อยู่หลัง validation
- [ ] มีจำนวน rows แยกตาม split
- [ ] มีจำนวน `Even/Odd` แยกตาม split
- [ ] Preprocessing fit จาก train เท่านั้น
- [ ] บันทึก split configuration
- [ ] บันทึก random seed

### Output

- Split configuration
- Split summary
- Split validation report

### Phase Gate

หาก split มีข้อมูลอนาคตปะปน หรือ class สำคัญหายจาก validation/test ให้หยุดตรวจสอบก่อน train

---

## Phase 4 — Initial Model Training

### เป้าหมาย

ฝึกโมเดลหลายประเภทเพื่อสร้างจุดเปรียบเทียบ

### Models ที่ควรทดลอง

#### Logistic Regression

ใช้เป็น Machine Learning baseline ที่เรียบง่ายและอธิบายได้

#### Tree-based Model

เลือกอย่างน้อยหนึ่งโมเดล:

- Random Forest
- Gradient Boosting

#### Artificial Neural Network

ต้องมี ANN อย่างน้อยหนึ่งโมเดล เช่น:

- MLP Classifier
- Framework อื่นที่ทีมอนุมัติ

### Checklist

- [ ] Train Logistic Regression สำเร็จ
- [ ] Train Tree-based model สำเร็จ
- [ ] Train ANN สำเร็จ
- [ ] ทุกโมเดลใช้ข้อมูลชุดเดียวกัน
- [ ] มี validation prediction
- [ ] รายงาน Accuracy
- [ ] รายงาน F1-score
- [ ] รายงาน confusion matrix
- [ ] รายงาน balanced accuracy เมื่อจำเป็น
- [ ] เปรียบเทียบกับ baseline

### Output

- Initial model results
- Validation metrics table
- Confusion matrix
- Model configuration
- Training log

---

## Phase 5 — Hyperparameter Tuning

### เป้าหมาย

ปรับ hyperparameter เพื่อเพิ่มประสิทธิภาพ โดยไม่ใช้ test set ในการตัดสินใจ

### ตัวอย่าง Hyperparameters

#### Logistic Regression

- `C`
- `penalty`
- `class_weight`

#### Random Forest

- `n_estimators`
- `max_depth`
- `min_samples_split`
- `min_samples_leaf`
- `class_weight`

#### ANN

- จำนวน hidden layers
- จำนวน neurons
- activation function
- learning rate
- batch size
- max iterations
- regularization

### กฎการ Tuning

- ใช้ train/validation เท่านั้น
- ห้ามใช้ test set
- ต้องกำหนด search space
- ต้องบันทึกทุก experiment
- หากใช้ cross-validation ต้องใช้ time-series cross-validation
- ต้องตรวจผลลัพธ์ที่ดีผิดปกติว่าเกิดจาก leakage หรือไม่

### Checklist

- [ ] กำหนด search space
- [ ] กำหนด metric หลัก
- [ ] ไม่ใช้ test set
- [ ] บันทึกทุก run
- [ ] บันทึก hyperparameter
- [ ] บันทึก seed
- [ ] เปรียบเทียบกับ baseline
- [ ] ตรวจ train-validation gap
- [ ] ตรวจ data leakage

### Output

- Hyperparameter configuration
- Experiment results table
- Best validation configuration
- Tuning summary
- Leakage review

---

## Phase 6 — Model Selection

### เป้าหมาย

เลือกโมเดลที่เหมาะสมกับการใช้งาน ไม่ใช่เลือกจากคะแนนสูงสุดเพียงครั้งเดียว

### เกณฑ์การพิจารณา

- Validation F1-score
- Balanced accuracy
- Accuracy
- Precision และ recall
- ผลลัพธ์แยกตาม symbol
- ความเสถียรของผลลัพธ์
- Train-validation gap
- เวลาในการสร้าง prediction
- ความสามารถในการอธิบาย
- ความซับซ้อนของโมเดล

### Checklist

- [ ] มีการเปรียบเทียบทุก candidate
- [ ] วิเคราะห์ผลแยกตาม symbol
- [ ] วิเคราะห์ผลแยกตาม class
- [ ] ตรวจ train-validation gap
- [ ] ตรวจความเสถียรของผลลัพธ์
- [ ] ตรวจ inference time
- [ ] มีเหตุผลในการเลือกโมเดล
- [ ] บันทึก selected model configuration

### Output

- Model comparison report
- Model selection decision
- Selected model configuration
- Known limitations

---

## Phase 7 — Final Training และ Test Evaluation

### เป้าหมาย

ประเมินโมเดลสุดท้ายบน test set ที่ไม่เคยใช้เลือกโมเดลหรือปรับ hyperparameter

### งานที่ต้องทำ

1. Freeze feature set
2. Freeze preprocessing
3. Freeze hyperparameter
4. Train final model ตาม protocol
5. ประเมินบน test set
6. ห้ามปรับโมเดลจากผล test
7. บันทึกผลลัพธ์ทั้งหมด

### Checklist

- [ ] Feature set ถูก freeze
- [ ] Hyperparameter ถูก freeze
- [ ] Test set ไม่เคยใช้ tuning
- [ ] รายงานผลแยกตาม symbol
- [ ] รายงาน Accuracy
- [ ] รายงาน F1-score
- [ ] รายงาน confusion matrix
- [ ] รายงาน balanced accuracy หากจำเป็น
- [ ] เปรียบเทียบกับ baseline
- [ ] บันทึก dataset version
- [ ] บันทึก code version
- [ ] บันทึกข้อจำกัด

### Output

- Final model
- Final test metrics
- Final confusion matrix
- Final experiment report
- Reproducibility metadata

---

## Phase 8 — Prediction Pipeline

### เป้าหมาย

สร้าง pipeline ที่รับข้อมูลใหม่และสร้าง prediction ได้ตามเวลาที่กำหนด

### ขั้นตอนของ Prediction

1. โหลด model version ที่ถูกต้อง
2. โหลด preprocessing ที่ถูกต้อง
3. โหลดข้อมูลก่อน cutoff
4. ตรวจสอบ complete bar
5. สร้าง feature ด้วย logic เดียวกับ training
6. สร้าง prediction
7. บันทึก prediction metadata
8. เติม actual ภายหลังเพื่อประเมินผล

### Prediction Output ขั้นต่ำ

| Field | ความหมาย |
|---|---|
| `symbol` | หุ้น |
| `trade_date` | วันที่ทำนาย |
| `prediction_at` | เวลาที่สร้าง prediction |
| `predicted_class` | Even หรือ Odd |
| `model_version` | รุ่นของโมเดล |
| `dataset_version` | รุ่นของ dataset |
| `feature_version` | รุ่นของ feature |
| `actual_class` | ผลจริงภายหลังตลาดปิด |
| `is_correct` | ทำนายถูกหรือไม่ |

### Checklist

- [ ] Prediction สร้างเสร็จก่อน deadline
- [ ] ใช้ข้อมูลก่อน cutoff เท่านั้น
- [ ] ใช้ preprocessing เดียวกับตอน train
- [ ] ใช้ feature logic เดียวกับตอน train
- [ ] บันทึก model version
- [ ] บันทึก dataset version
- [ ] บันทึก prediction timestamp
- [ ] มีขั้นตอนเติม actual ภายหลัง
- [ ] ทดสอบแบบ blind ได้

### Output

- Prediction pipeline
- Prediction output
- Runtime report
- Blind-test procedure

---

## 6. Experiment Tracking

ทุก experiment ควรบันทึกข้อมูลอย่างน้อย:

- Experiment ID
- Task
- Symbol
- Dataset version
- Feature version
- Code version
- Train period
- Validation period
- Test period
- Random seed
- Model name
- Hyperparameters
- Metrics
- Leakage-check result
- Known limitations

ตัวอย่าง metadata:

```yaml
experiment_id: task1-kbank-001
task: task1
symbol: KBANK
dataset_version: master-v1
feature_version: feature-v1
model: mlp_classifier
random_seed: 42
train_period:
  start: "2016-01-01"
  end: "2023-12-31"
validation_period:
  start: "2024-01-01"
  end: "2024-12-31"
test_period:
  start: "2025-01-01"
  end: "2025-12-31"
metrics:
  accuracy: null
  f1_score: null
  balanced_accuracy: null
leakage_check: pending
```

---

## 7. Metrics

ต้องรายงานอย่างน้อย:

### Accuracy

สัดส่วน prediction ที่ถูกต้องทั้งหมด

### F1-score

ใช้ดูสมดุลระหว่าง precision และ recall โดยเฉพาะเมื่อจำนวน Even และ Odd ไม่เท่ากัน

### Confusion Matrix

ใช้ดูการทำนายถูกและผิดของแต่ละ class

### Balanced Accuracy

ควรรายงานเมื่อ class distribution ไม่สมดุล

ไม่ควรสรุปว่าโมเดลดีจาก Accuracy เพียงตัวเดียว

---

## 8. Data Leakage Prevention

ต้องตรวจสอบทุกครั้งว่า:

- Feature ไม่มี target ของอนาคต
- Feature ไม่มี close ของวันเป้าหมายก่อน cutoff
- Rolling feature ไม่มองอนาคต
- Scaler และ imputer fit จาก train เท่านั้น
- Test set ไม่ถูกใช้ tuning
- ไม่มี random split ข้ามเวลา
- ไม่มี incomplete bar
- ไม่มีข้อมูลหลัง cutoff
- ไม่มี actual ที่ถูกเติมกลับเข้า prediction ก่อนเวลา
- ข้อมูลภายนอกที่มี publication time ใช้เวลาที่เผยแพร่จริง

หากผลลัพธ์ดีผิดปกติ ต้องตรวจ data leakage ก่อนสรุปว่าโมเดลมีประสิทธิภาพสูง

---

## 9. Suggested Project Structure

```text
src/task1/
├── README.md
├── requirements_task1.txt
├── experiment.yaml
├── __init__.py
├── data.py
├── target.py
├── features.py
├── split.py
├── models.py
├── pipeline.py
├── train.py
└── evaluate.py

tests/task1/
├── test_data.py
├── test_target.py
├── test_features.py
├── test_split.py
├── test_models.py
├── test_pipeline.py
├── test_evaluate.py
└── test_train.py
```

หลักการออกแบบ:

- แยก target, feature, training และ evaluation ออกจากกัน
- ใช้ function ที่เรียกจาก script หรือ module ได้
- ไม่ให้ notebook เป็น implementation เพียงอย่างเดียว
- ไม่ hard-code symbol, date หรือ hyperparameter
- ใช้ configuration ร่วมกับ pipeline
- ใช้ pipeline เดียวกันสำหรับ KBANK และ ADVANC
- ลดการทำงานซ้ำระหว่าง symbol

---

## 10. Definition of Done

Task 1 ถือว่าเสร็จเมื่อ:

- [ ] Input dataset ผ่าน validation
- [ ] Target Even/Odd ถูกต้องตาม SET tick size
- [ ] มี unit test สำหรับ target
- [ ] มี baseline
- [ ] มี Logistic Regression
- [ ] มี Tree-based model
- [ ] มี ANN อย่างน้อยหนึ่งโมเดล
- [ ] ใช้ time-based split
- [ ] มี feature dictionary
- [ ] มี Accuracy, F1-score และ confusion matrix
- [ ] มี hyperparameter tuning
- [ ] ไม่ใช้ test set ในการเลือกโมเดล
- [ ] ผ่าน leakage check
- [ ] มี final test result
- [ ] มี prediction pipeline
- [ ] มี experiment metadata
- [ ] สามารถ reproduce ผลลัพธ์ได้
- [ ] มี known limitations
- [ ] เอกสารตรงกับ implementation จริง

---

## 11. Known Limitations

รายงานต้องระบุอย่างชัดเจน:

- Dataset ใช้ interval ใด
- ข้อมูลครอบคลุมช่วงเวลาใด
- ใช้ข้อมูลจาก source ใด
- มี anomaly หรือ missing data หรือไม่
- ผลลัพธ์เป็น historical experiment หรือ production-ready
- Prediction cutoff สามารถทำได้จริงหรือไม่
- มี class imbalance หรือไม่
- ผลลัพธ์อาจเปลี่ยนเมื่อ dataset version เปลี่ยน

ห้ามซ่อนข้อจำกัดเพื่อทำให้ผลการทดลองดูสมบูรณ์กว่าความเป็นจริง

---

## 12. วิธีใช้ Training Pipeline

ให้รันคำสั่งจาก project root และใช้ Python 3.11

### 12.1 ติดตั้ง dependency

```bash
python -m pip install -r requirements.txt
```

### 12.2 รันชุดทดสอบของ Task 1

```bash
python -m unittest discover -s tests/task1 -p "test_*.py"
```

ต้องให้ test ผ่านก่อนเริ่ม training run ที่จะนำผลไปใช้อ้างอิง

### 12.3 Train, Tune และเลือกโมเดลด้วย Validation

```bash
python -m src.task1.train --master-data "<path-to-approved-master-parquet>" --expected-sha256 "<approved-sha256>"
```

คำสั่งปกติจะทำงานดังนี้:

1. ตรวจ Parquet signature, checksum และ Data Contract
2. สร้าง target จาก official SET tick size ด้วย `Decimal`
3. สร้าง feature จาก completed daily row ก่อนวันเป้าหมายเท่านั้น
4. แบ่งช่วงเวลาตาม `configs/default.yaml`
5. Tune candidate ด้วย expanding-window `TimeSeriesSplit` ภายใน Train
6. เปรียบเทียบ Majority, Logistic Regression, Random Forest, Gradient Boosting และ MLP บน Validation
7. บันทึก selected model และผลการทดลอง โดยไม่ใช้ Test ในการ fit, tune, evaluate หรือเลือกโมเดล

ค่าของ feature window, search space, seed, จำนวน fold, metric หลัก และ selection gate แก้ได้ที่ `src/task1/experiment.yaml` โดยไม่ต้องแก้ source code

Candidate ML จะมีสิทธิ์ถูกเลือกต่อเมื่อ:

- คะแนน time-series CV ไม่ต่ำกว่า majority baseline ตาม margin ที่กำหนด
- คะแนน Validation ไม่ต่ำกว่า majority baseline ตาม margin ที่กำหนด
- train-validation gap ของ metric หลักไม่เกินค่าที่กำหนด ซึ่งค่าเริ่มต้นคือ `0.15`
- iterative optimizer เช่น Logistic Regression หรือ MLP converge สำเร็จทั้งตอน fit Train เต็มชุดและทุก train fold ของ time-series CV

หากไม่มี ML candidate ผ่านครบทุก gate ระบบจะเลือก majority baseline อย่างตรงไปตรงมา แทนการบังคับเลือกโมเดลที่ดูคะแนนดีเพียงครั้งเดียวแต่ไม่เสถียร

### 12.4 ตรวจผล Validation

แต่ละ run ถูกเก็บแยกใต้ `outputs/task1/<run-id>/` และจะไม่เขียนทับ run เดิม โดยมี output สำคัญดังนี้:

| Output | ใช้ทำอะไร |
|---|---|
| `run_manifest.json` | Dataset/config/code checksum, environment, selected model และ audit metadata |
| `validation_metrics.csv` | เปรียบเทียบ metric, train-validation gap, convergence และ selection eligibility ของทุกโมเดล |
| `validation_predictions.csv` | Prediction และ probability รายแถวของทุกโมเดล |
| `cv_results.csv` | ผลทุก hyperparameter configuration ใน time-series CV |
| `models/*.joblib` | Pipeline ที่รวม preprocessing และโมเดลที่ถูกเลือก |

ก่อนผ่าน Phase 6 ต้องตรวจว่า selected model ชนะ majority baseline อย่างมีเหตุผล, ผลทั้งสอง symbol สม่ำเสมอ, train-validation gap ไม่ผิดปกติ และไม่มีสัญญาณ leakage

### 12.5 Final Test แบบ explicit เท่านั้น

หลัง freeze feature, preprocessing, model family และ hyperparameter แล้ว จึงสร้าง run ใหม่ด้วย:

```bash
python -m src.task1.train --master-data "<path-to-approved-master-parquet>" --expected-sha256 "<approved-sha256>" --run-id "task1-final-v1" --evaluate-test
```

โหมดนี้เลือกโมเดลจาก Validation เช่นเดิม จากนั้น refit selected model ด้วย Train + Validation และประเมิน Test หนึ่งครั้ง ผลจะเพิ่มใน `test_metrics.csv` และ `test_predictions.csv` ห้ามย้อนกลับไปปรับโมเดลจากผล Test

### 12.6 ข้อจำกัดของข้อมูล V1

Master Dataset V1 ปัจจุบันเป็นข้อมูล `1d` ดังนั้น implementation นี้ใช้เฉพาะข้อมูลรายวันที่ปิดสมบูรณ์ก่อนวันเป้าหมาย ผลที่ได้เป็น historical experiment ที่ป้องกัน leakage แต่ยังไม่ใช่หลักฐานว่าใช้ข้อมูล ณ เวลา 15:45 ของวันเดียวกันได้จริง การรองรับ cutoff ดังกล่าวต้องรอข้อมูล intraday ที่ผ่าน contract ของทีมก่อน
