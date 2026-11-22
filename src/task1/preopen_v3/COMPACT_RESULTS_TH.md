# ผลทดลองลดเหลือ 2–3 features และ normalization

ผลยืนยันวันที่ 2026-10-16: ลดจำนวน feature ได้ แต่ **ยังไม่พบว่า normalization
ช่วยเพิ่ม accuracy อย่างสม่ำเสมอ** ชุดสามตัวให้ ADVANC 53.25% และ KBANK 48.25%
เท่ากันทั้งไม่ปรับสเกล, StandardScaler และ RobustScaler

## Feature ที่ใช้จริง

มี candidate predictors เพียงสามตัว และไม่ได้สร้าง 54 ตัวแล้วซ่อนส่วนที่เหลือ:

| ชื่อ | สูตรจาก session ก่อนวันเป้าหมาย | ใช้ในชุด |
|---|---|---|
| `position_mod2_sin` | `sin(pi*(previous_close % 2))` | 2 และ 3 ตัว |
| `position_mod2_cos` | `cos(pi*(previous_close % 2))` | 2 และ 3 ตัว |
| `atr_baht_20` | ค่าเฉลี่ย 20 sessions ของ `max(H-L,abs(H-Cprev),abs(L-Cprev))` | 3 ตัว |

sine/cosine แทนตำแหน่งราคาในรอบสองบาทที่คู่/คี่สลับกัน มีค่าใน [-1,1] อยู่แล้ว
ATR หน่วยบาทบอกขนาดการแกว่งเทียบกับช่วงหนึ่งบาทของ label
ราคายังเป็น raw official close และ target ยังคง `floor(close) % 2`;
normalization ทำกับ features ภายใน model pipeline ไม่ทำกับราคาที่ใช้สร้าง target

`previous_close`, `previous_integer_parity`, session dates และ cutoff metadata
มีไว้ตรวจเวลา/ทำ baseline ไม่ได้แอบเพิ่มเข้า ML เป็น predictor ตัวที่สี่

## วิธีทดลอง

- ใช้แหล่ง daily official, warm-up, 1,256 ตัวอย่างต่อหุ้น และ sealed boundary เดิม
- 2 feature profiles × 3 scalers × 4 model families รวม 24 ML candidates
  และ baseline อีกสองตัว ตรึงล่วงหน้าใน `config_compact.json`
- Scalers: passthrough, StandardScaler และ RobustScaler แบบ median/IQR
- แต่ละเงื่อนไข feature-count/scaler เลือก model ผ่าน inner validation ของตัวเอง
  ก่อนวัด outer 4 folds × 100 sessions บนวันเดียวกันทั้งหมด
- Fit imputer, constant/redundancy filter และ scaler เฉพาะ training fold
- model families/parameters, threshold 0.5, seed 340 และ gap 1 session คงเดิม
- เก็บ fixed-model results ด้วยเพื่อแยกผล scaler ใน model family เดียวกัน
- ไม่ materialize sealed labels เข้า pandas หรือประเมิน Test ตั้งแต่ 2026-06-12
  แต่มีการอ่าน source bytes ทั้งไฟล์เพื่อ checksum เช่นเดียวกับรุ่นเดิม

## Accuracy ของแต่ละเงื่อนไข — 400 วันต่อหุ้น

| จำนวน features | วิธีปรับสเกล | ADVANC | KBANK |
|---:|---|---:|---:|
| 2 | ไม่ปรับ | 53.00% | 49.25% |
| 2 | StandardScaler | 53.00% | 48.50% |
| 2 | RobustScaler | 53.00% | 44.00% |
| 3 | ไม่ปรับ | 53.25% | 48.25% |
| 3 | StandardScaler | 53.25% | 48.25% |
| 3 | RobustScaler | 53.25% | 48.25% |

ตารางนี้เป็นผลของ **การเลือก model ภายในแต่ละเงื่อนไขด้วย inner folds**
ไม่ใช่หยิบ model ที่ accuracy สูงสุดบน outer มาแสดง หลังเห็นตารางห้ามเลือกแถวที่สูงสุด
แล้วเรียกเป็น independent final-model score

ADVANC ลดเป็นสองตัวได้ accuracy เท่า majority baseline 53.00% จึงยังไม่ใช่หลักฐาน
ว่ามี predictive signal. ชุดสามตัวเพิ่มเพียงหนึ่งวันที่ทายถูกจาก 400 วันเป็น 53.25%
ส่วน KBANK ยังไม่มีเงื่อนไขใดในตารางถึง 50% Normalization ไม่ได้เพิ่มข้อมูลใหม่
และในกรณีนี้ไม่ได้แก้ปัญหาสัญญาณที่อ่อน

## เปรียบเทียบวิธีเลือกทั้งหมดกับ V3 รอบใหญ่

นอกจากตารางหกเงื่อนไข ยังประเมิน workflow ที่เลือกทั้งจำนวน features, scaler และ
model จาก inner folds พร้อมกัน เพื่อให้เทียบกับ workflow รอบใหญ่ได้โดยตรง:

| หุ้น | V3 รอบใหญ่ | Compact selected workflow | ผลต่าง |
|---|---:|---:|---:|
| ADVANC | 49.75% | 52.75% | +3.00 percentage points |
| KBANK | 48.50% | 47.25% | -1.25 percentage points |

คะแนน workflow นี้ต่างจากแต่ละแถวในตารางบน เพราะเลือกเงื่อนไขใหม่ในแต่ละ fold
ช่วง 95% ของ paired moving-block accuracy difference เทียบรอบใหญ่คือ ADVANC
ประมาณ -0.50 ถึง +7.00 points และ KBANK -6.50 ถึง +4.75 points ทั้งสองคร่อมศูนย์
จึงยังยืนยัน improvement ไม่ได้ แม้ ADVANC มี point estimate สูงขึ้น

training-majority baseline บน outer dates คือ ADVANC 53.00%, KBANK 45.00%
และ previous-integer-parity baseline คือ 51.25%/47.75% ตามลำดับ

## การแก้ปัญหาเชิงตัวเลขก่อนยืนยันผล

ผลเบื้องต้น `compact23-normalization-v1` **ถูกแทนที่** ด้วย v2 และไม่ใช้ตัดสินโมเดล
โดยเฉพาะตัวเลข ADVANC 54.75% ที่เคยแจ้งระหว่างทำงาน ไม่ใช่ผลที่ยืนยันแล้ว

สาเหตุคือ `sin(pi*price)` ของราคาจำนวนเต็มที่ควรเป็นศูนย์ มี floating-point residue
ต่างกันราว 1e-14 ตามระดับราคา RobustScaler มอง IQR ของเศษเหล่านั้นเป็น scale
ประมาณ 7.15e-14 และขยายค่า phase ที่มีความหมายจริงอย่างผิดสัดส่วน ทำให้ MLP
บางรอบไม่ converge และเปลี่ยนผลของบางโมเดล

แก้ด้วยการลด argument เป็น `price % 2` ก่อนทำ trigonometry และทำค่าที่ใกล้ศูนย์
ในระดับ machine epsilon ให้เป็นศูนย์ ไม่ได้ปัดราคา ไม่เปลี่ยน target และไม่ได้
เพิ่ม indicator/model/search จากผล outer รุ่น v2 รัน grid เดิมซ้ำและไม่มี convergence
failure ทั้ง inner และ outer ของทั้งสองหุ้น

มี regression test ครอบคลุมราคาจำนวนเต็มจำนวนมากปน half-baht ส่วนน้อย เพื่อยืนยัน
ว่า scaler ไม่ขยาย numerical residue อีก ผลในรายงานนี้ทั้งหมดมาจาก **v2 เท่านั้น**

## Bundle และวิธีใช้

Final refit ที่เลือกด้วย inner folds ของ Development ทั้งชุดใช้ **3 features ต่อหุ้น**:

- ADVANC: phase3 / Histogram Gradient Boosting / ไม่ปรับสเกล
- KBANK: phase3 / Histogram Gradient Boosting / ไม่ปรับสเกล

ชุด refit นี้ไม่ใช่ model เดียวที่สร้าง predictions ทุกแถวของ outer evaluation
และไม่ได้เลือกเพราะดูว่าแถวใดในตารางบนสูงสุด

```powershell
.\.venv\Scripts\python.exe -m src.task1.preopen_v3.train --config src/task1/preopen_v3/config_compact.json --without-minutes --output result/task1/task1-preopen-v3-compact23-normalization-v2
```

หาก output มีอยู่แล้วต้องเปลี่ยนชื่อ ไม่เขียนทับผลเก่า Bundle ใช้กับ `load_bundle`
และ `predict_preopen` เดิมได้ โดยส่ง daily history พร้อม available_at จริงสำหรับ live
ห้ามใช้ snapshot/model ของวันหลัง target day และต้องจบก่อน 08:30 Asia/Bangkok

ไฟล์ local หลักใน output:

- `normalization_summary.csv`: ตารางหกเงื่อนไขพร้อม metrics
- `normalization_paired_comparisons.csv`: normalized เทียบ unscaled พร้อม block intervals
- `candidate_summary.csv`: ทุก fixed model/profile/scaler ที่ประเมิน
- `reference_comparisons.json`: compact workflow เทียบรอบใหญ่แบบ paired
- `<SYMBOL>_inner_scores.csv` และ `manifest.json`: ย้อนดูการเลือกก่อนเห็น outer labels
- `feature_dictionary.csv` และ `feature_schema.json`: candidate สามตัวและ inputs ที่ใช้จริง
- `task1_preopen_bundle.joblib`: model และ preprocessing สำหรับทดลองต่อ

ผลเดิมทั้งรอบใหญ่และ v1 เบื้องต้นยังเก็บไว้ครบ Artifact อยู่ใน ignored result directory
ไม่มี commit, push หรือการเปลี่ยน remote ในงานรอบนี้

ไฟล์ที่แก้ในรอบนี้คือ `features.py`, `models.py`, `evaluate.py`, `train.py`,
`README.md`, `FEATURE_DICTIONARY_TH.md` และ `RESULTS_TH.md` ภายใต้ preopen_v3;
เพิ่ม `config_compact.json`, เอกสารนี้ และ `tests/task1/preopen_v3/test_compact.py`.
ไม่ได้แก้ preopen_v1/v2, raw data, requirements หรืองานที่แก้ค้างอยู่ของผู้ใช้

## Verification และข้อจำกัด

- V3 38 tests รวม 10 compact tests; preopen_v1 12, preopen_v2 2 และ target เดิม 5
- Python 3.11, import/syntax checks ตาม CI, git diff whitespace และ local doc links
- model/config/source checksums; จำนวน predictor ไม่เกินสาม; ทุก comparison มี 400 วัน
- train/refit จริงครบสองหุ้น และ replay predict โดยไม่อ่าน actual ของวันเป้าหมาย
- original V3 bundle ยังให้ replay predictions เดิมทุกค่า
- ไม่เพิ่ม dependency ไม่สร้าง clean environment ใหม่ และไม่รันทุก test ของ Task 2/3

Development นี้เคยผ่านการทดลองหลายรอบ จึงยังไม่ใช่ independent Test evidence
ข้อมูลย้อนหลังยังสมมุติ availability เวลา 18:00 และยังไม่ตรวจ raw corporate actions
ครบทุกเหตุการณ์ ผลที่ได้บอกว่าลด model inputs ได้ แต่ยังบอกไม่ได้ว่าโมเดลชนะ baseline
หรือพร้อมใช้ทำนายจริงอย่างแม่นยำ

ขั้นถัดไปที่มีเหตุผลคือพิจารณาเปลี่ยน predictor ตัวที่สามเพียงตัวเดียวภายใต้สมมติฐาน
ที่ระบุล่วงหน้าและแหล่งข้อมูลที่ตรวจเวลาได้ พร้อมข้อมูลประเมินใหม่ที่ยังไม่ใช้เลือกวิธี
ขั้นนั้นยังไม่ได้เริ่ม และยังไม่มีการเปิด sealed Test
