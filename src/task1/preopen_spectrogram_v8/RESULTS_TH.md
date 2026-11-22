# ผล V8: KBANK M1 ดีขึ้นใน Development แต่ยังไม่ผ่านเกณฑ์ยืนยัน

วันที่21ตุลาคม2026 — ทดลองครบตาม [แผนที่ตรึงก่อนฝึก](METHOD_TH.md)
สถานะ **PROVISIONAL / NOT LIVE / ยังไม่มีชุดที่เลือกส่งอาจารย์**
ไม่เปลี่ยน target, cutoff, splits, threshold หรือ source/config หลังดูผล

## ผลหลัก: ครบ400วันต่อหุ้น

target คือ `floor(raw official daily close in baht) % 2` ก่อน08:30 Asia/Bangkok
ประเมิน Development ชุดเดิม 2024-10-11..2026-06-11; จริงคู่212วัน คี่188วันต่อหุ้น
เป็น three-seed probability ensemble ที่ threshold0.5 ไม่เลือก seed จากผลย้อนหลัง
ทุกวันอยู่ในคะแนน รวมวันที่ minute support ไม่ครบ ไม่ใช่ independent sealed Test

| หุ้น | ผู้สมัครที่กำหนดก่อนฝึก | Accuracy | Balanced Accuracy | ทายคี่ /400 | คี่ที่ทายถูก /188 | Odd recall | AUC |
|---|---|---:|---:|---:|---:|---:|---:|
| ADVANC | daily_control (V7 CB-Focal) | 53.75% | 51.67% | 61 | 32 | 17.02% | .5291 |
| ADVANC | prior_m1 | 52.75% | 51.69% | 129 | 64 | 34.04% | .5372 |
| ADVANC | prior_m1_m5 | 51.00% | 50.07% | 138 | 65 | 34.57% | .4980 |
| KBANK | daily_control (V7 CB-Focal) | 53.00% | 50.00% | 0 | 0 | 0.00% | .4768 |
| KBANK | prior_m1 | 56.00% | 54.40% | 92 | 52 | 27.66% | .5068 |
| KBANK | prior_m1_m5 | 55.00% | 52.97% | 64 | 36 | 19.15% | .4840 |

KBANK M1 ไม่ตอบคู่ตลอด: คู่308วัน คี่92วัน คี่ถูก52ครั้ง/ผิด40ครั้ง
ทายถูก224/400 เทียบตอบคู่ทุกวัน212/400 เพิ่ม12ครั้ง (+3 percentage points)
แต่ยังพลาดวันคี่136/188 และ AUC ใกล้0.5 จึงไม่ใช่หลักฐานว่าเก่งอย่างน่าเชื่อถือแล้ว
ADVANC M1 คี่ถูกเพิ่มแต่ false-Odd เพิ่มจาก29เป็น65 ทำให้ Accuracy ลด1จุดเปอร์เซ็นต์
M5 ที่เพิ่มเข้ามาไม่ได้ช่วยเหนือ M1 ในรอบนี้ ไม่สรุปว่า M5 ไม่มีประโยชน์ทุกกรณี
ทั้งสองหุ้นยังไม่ถึงเป้า60% และไม่มี model promotion หรือเลือกชุดส่งใหม่

### Confusion matrix

แต่ละช่องเรียง `(จริงคู่ทายคู่, จริงคู่ทายคี่; จริงคี่ทายคู่, จริงคี่ทายคี่)`:

| หุ้น | daily_control | prior_m1 | prior_m1_m5 |
|---|---|---|---|
| ADVANC | (183,29;156,32) | (147,65;124,64) | (139,73;123,65) |
| KBANK | (212,0;188,0) | (172,40;136,52) | (184,28;152,36) |

### Baselines บนวันเดียวกัน

| Baseline | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| ตอบคู่ทุกวัน กำหนดไว้ล่วงหน้า | 53.00% | 53.00% |
| majority ที่ fit ใหม่เฉพาะแต่ละ outer train | 53.00% | 45.00% |
| คู่/คี่ของ official close วันก่อน | 51.25% | 47.75% |

จึงไม่ใช้การชนะ majority45% ของ KBANK มาอ้างว่าเก่งแล้ว โดยไม่เทียบ alwaysEven53%

## ความไม่แน่นอนและ qualification

paired moving-block bootstrap10sessions,1000repeats ตาม configเดิม
ตัวเลขด้านล่างเป็น **ความต่างของ Accuracy หน่วย percentage points**:

| หุ้น | เปรียบเทียบ | ความต่าง | Descriptive95% CI |
|---|---|---:|---:|
| ADVANC | M1 − daily_control | −1.00 | [−6.76,+5.00] |
| ADVANC | M1+M5 − daily_control | −2.75 | [−8.75,+2.75] |
| KBANK | M1 − daily_control/alwaysEven | +3.00 | [−2.76,+7.75] |
| KBANK | M1+M5 − daily_control/alwaysEven | +2.00 | [−3.00,+5.50] |

ทุก interval เทียบ daily control คร่อมศูนย์ และ Development ถูกใช้วิจัยหลายรอบแล้ว
ไม่ใช่ independent confirmation หรือหลักประกันการทายอนาคต

- ADVANC: มีผู้ผ่าน inner gate เพียง2/4outer folds; final inner candidate=None
- KBANK: มีผู้ผ่าน inner gate เพียง2/4outer folds; final inner candidate=prior_m1
- **primary selected Accuracy=null ทั้งคู่** ไม่มีคะแนน selected จากเฉพาะ fold ที่ผ่าน
- KBANK final inner เลือก M1 ได้ ไม่ได้แปลว่า full-coverage workflow ผ่านแล้ว
- ไม่ประกอบชุด ADVANC V7 +KBANK V8 จากตาราง outer แล้วเรียกว่าเป็นผล selection ที่ยืนยันแล้ว

เก็บโมเดล research ทั้ง6ชุด/18seed members; ยังไม่เลือกชุดส่งอาจารย์

### ความไวต่อ seed

Accuracy ของ seed340/341/342 ตามลำดับ ไม่คัด seed ที่ดีที่สุด:

| หุ้น | daily_control | prior_m1 | prior_m1_m5 |
|---|---|---|---|
| ADVANC | 53.25/52.25/54.00% | 51.00/53.25/52.50% | 48.50/51.75/50.50% |
| KBANK | 48.00/53.00/53.00% | 54.00/53.25/48.25% | 47.75/53.50/50.50% |

ensemble Accuracy ไม่ใช่ค่าเฉลี่ย Accuracy ของ seeds: เฉลี่ย probability ก่อน threshold
จึงอาจสูงกว่าแต่ละ seed ได้ ความผันผวนนี้ยังเป็นข้อจำกัด ไม่ใช้ผลแต่ละ seed ไปจูนต่อรอบนี้

## สิ่งที่ทำกับข้อมูล/ภาพ

ใช้ raw Parquet แบบ immutable เฉพาะ2021-01-04..2026-06-11 ผ่าน Arrow date predicate
ยังได้1,316rawsessions และ1,197eligibletargetdays/หุ้น ไม่เอาจำนวนแท่งรายนาทีไปนับเป็นวันอิสระ
CSV ไม่ถูกใช้ และยังไม่ได้ตรวจ CSV/Parquet value-equivalence

| หุ้น | M1 rows | M5 buckets | partial M5 buckets | official close ≠last minute close |
|---|---:|---:|---:|---:|
| ADVANC | 337,889 | 77,768 | 27,870 | 5วัน |
| KBANK | 356,854 | 77,937 | 18,347 | 8วัน |

M5 OHLC ตรงการ aggregate M1 ทุก bucket ที่ใช้ ไม่ใช่แหล่งข้อมูลอิสระ
minute high/low อยู่ใน official daily bounds ทั้งหมด แต่ไม่ใช้ last minute close แทน target
partial M5 อาจเป็น no-trade หรือ feed ขาด ยังไม่ถือว่าราคานั้นผิดหรือเติมราคาขึ้นเอง
spectral support ของ M5 เลือกแบบอนุรักษนิยมเฉพาะ bucket ที่มี M1ครบ5รายการ

สัญญาณ4ตัวจาก previous official session: log-return, log-range, sin/cos ของตำแหน่งราคา mod2
signal Standardization และ image Standardization fit TRAIN-valid support เท่านั้น
ภาพประกอบด้วย log-power/asinh(real)/asinh(imag) รวม12spectral channels +support mask1
ใช้ clock gridจริง ไม่บีบช่วงพัก/ข้อมูลหาย ไม่ interpolate ไม่ทำ raw numeric bypass

| Input | FFT จริง | Shape (channels,frequency,time) | Parameters/network |
|---|---|---|---:|
| daily_control | daily N16hop4 +N8hop2 | (30,9,39) | 1,281 |
| M1 | M1 N8hop2 | (13,5,200) | 633 |
| M1+M5 | M1 N8hop2 +M5 N4hop1 | (13,5,279) | 633 |

`minute_scales` เป็น config ที่ใช้จริงสำหรับ minute models;
`n_fft/scales/lookback` ที่ติดมาจาก daily template ไม่ถูกใช้กำหนด minute STFT/history
common daily warmup ยังคงเดิมเพื่อเทียบ cohort เท่ากัน ไม่ได้ใช้60minute rowsแทน60นาที

coverage ของ1,197ตัวอย่าง: M1 ไม่มี valid window หุ้นละ1วัน;
M5 ไม่มี valid window110วันADVANC/42วันKBANK ไม่ลบวันเหล่านี้ออกจาก cohort
valid-frame fraction M1=37.56%/47.28%, M5=22.24%/31.71% ตามลำดับ
mask ใช้หลังทุก conv/pooling; ถ้าทุก resolution ว่าง จะได้ learned intercept
จำนวน parameters ของ daily/minute ต่างกัน จึงไม่ใช่ capacity-matched feature-only attribution

ภาพ TRAIN-only ที่ตรวจดูแล้วอยู่ใน private artifact `training_spectrograms.png`
สีเทาคือ invalid support ไม่ใช่ราคาที่เติมมา; `image_diagnostic.json` บันทึก source/target dates

### Final refit epochs ต่อ seed340/341/342

| หุ้น | daily_control | prior_m1 | prior_m1_m5 |
|---|---|---|---|
| ADVANC | 4/28/2 | 2/95/83 | 1/1/7 |
| KBANK | 52/5/6 | 26/7/31 | 77/34/69 |

class counts finalTRAIN คู่/คี่: ADVANC642/555, KBANK607/590 เหมือนกันทุกผู้สมัคร
minimum-run12ไม่ใช่ข้อบังคับว่า best epoch ต้อง≥12; early-tail BCE เลือก best epoch แล้วrefitใหม่
CB-Focal gamma2 beta.999, weights จาก TRAINของรอบนั้น ไม่ใช้ early-tail/outer labelsมาคำนวณweights
คะแนน sigmoid ไม่ถือว่า calibrated probabilities

## ตรวจสอบแล้ว และ erratum ของ verifier

ผลจริง `verification.json`: **PASS_WITH_VERIFIER_ERRATUM** ไม่ใช่ PASS ของ frozen verifierเดิม

- คำนวณ32metric rows/12,800prediction rowsใหม่ ตรวจ30candidate-prefix scores
- ตรวจ60inner fits +24outer fits +6final fits; รวม90fits/540early+refitseed-network runs
- warnings ของfit=0; tiny32-example TRAIN-only memorizationครบ100%ทุกผู้สมัคร/หุ้น
  ตัวเลขtinyนี้ไม่ใช่ Accuracy ทำนายอนาคต
- ทั้ง6final models สร้าง Normalize ใหม่ตรงเดิม และ predict โดยเอา labels ออกได้เหมือนเดิม
- ไม่เปลี่ยน class weights, threshold, source/config85ไฟล์ที่ตรึงก่อนฝึก หรือ frozen V7 sources73ไฟล์
- ไม่มี sealed target/price rows ถูกนำเข้า pandasหรือใช้ประเมินโดย loaders ของ V8

ปัญหาตัวตรวจสอบเดิมอยู่ที่ terminal exact dictionary equality:
control probabilities เทียบ V7 ก่อน CSV ต่างสูงสุด5.551115123125783e-17
หลังอ่าน CSV ต่าง0.0 ทั้ง800symbol-days; ทั้งคู่ต่ำกว่าเกณฑ์เดิม1e-15
exact equality จึงผิดพลาดเฉพาะสรุป evidence ทั้งที่ทุก gateก่อนหน้านั้นผ่าน

ไม่แก้ codeที่ตรึงก่อนฝึกหรือหลักฐานเดิม แต่เพิ่ม [ตัวตรวจสอบหลังฝึก](verification/csv_roundtrip.py)
ที่มี source/test fingerprints แยกชัดเจน รันทุก gate เดิมจนถึงจุดexceptionนั้น
ยอมรับเฉพาะ errorจุดนั้นและตรวจ pre-/post-CSV ที่ toleranceเดิม
เทียบ worker predictionsทั้ง12,000แถวกับCSV: maxdifference5.551e-17 และ class decisionsเหมือนทุกแถว
`verification_erratum.json` บันทึก hash ของ original registration, manifest, weights, predictions,
summary และ code/testsของตัวแก้ไข ไม่อ้างว่าตัวแก้ไขนี้ถูกตรึงก่อนฝึก

testsที่รันผ่านรวม100tests: V8หลัก18, verifier erratum5, V4=20, V6=15, V7=17,
archived submission=25 รวมถึง synthetic end-to-end, causal shift, future poison,
TRAIN-only normalization/weights, gap/mask/padding, label-free inference และ overwrite guards
Python3.11 CI imports และ compileall ผ่าน; ไม่ได้ติดตั้ง clean environment ใหม่เพราะไม่ได้เปลี่ยนdependencies
ไม่อ้างว่ารัน full-repository test suite หรือ CI install jobครบทั้งหมด

Environment ของrun: Python3.11.9, PyTorch2.11.0+cu128, NumPy2.4.6, pandas3.0.6,
scikit-learn1.9.1, joblib1.6.0, PyArrow23.0.1, RTX4050LaptopGPU
ดูคำสั่งทำซ้ำและ terminal-verifier erratum ใน [README](README.md)

## ข้อจำกัดและงานถัดไปที่เสนอ — ยังไม่เริ่ม

ผู้ใช้อนุมัติให้สมมติ Asia/Bangkok แต่ raw MT5 timezone ยังไม่มีหลักฐานอิสระ
ทุก source rowยัง `source_timezone=null`; provider flags ไม่ใช่หลักฐานยืนยัน
historical availability18:00เป็นข้อสมมติ ไม่ใช่ publication proof
ยังไม่ใช้ pre2021 เพราะข้อขัดแย้งราคากับ daily sourceยังไม่ปิด
Development ถูกใช้วิจัยซ้ำ; Testเริ่ม2026-06-12ยังไม่เปิดใช้

เสนอให้ตรวจ timezone/price reconciliation เพื่อเพิ่มจำนวนวันฝึกที่เชื่อถือได้ก่อน
แล้วลงทะเบียนการทดลองใหม่ เช่น daily+minute image fusion โดยใช้ inner selectionเท่านั้น
ไม่จูน FFT/threshold/seedตามตาราง outer นี้ ไม่รับประกันว่าจะถึง60%
การเปิด Test หรือเปลี่ยน protocol ต้องได้อนุมัติต่างหาก

## ไฟล์และ Git

เพิ่ม package V8: `__init__.py`, `config.json`, `data.py`, `features.py`, `model.py`,
`training.py`, `experiment.py`, `audit.py`, `METHOD_TH.md`, `README.md`, `RESULTS_TH.md`
และ `verification/__init__.py`, `verification/csv_roundtrip.py`
เพิ่มtests `test_data_features.py`, `test_model_training.py`, `test_pipeline.py`,
`verification/test_csv_evidence.py` ใน tests/task1/preopen_spectrogram_v8
แก้เฉพาะสถานะใน rootREADME, Task1README และ archived CB-Focal submissionREADME
ไม่แก้ target/shared schema/splits/metrics/requirements หรือโค้ด/weights/selection.json ของรุ่นก่อน
คง working-tree changes อื่นของผู้ใช้ไว้

private ignored artifacts: `result/task1/task1-preopen-spectrogram-v8-prior-session-images/`
เก็บ registration/checkpoints/cleaning/weights/metrics/verification ไม่เพิ่มเข้า Git
sourceในTempไม่ได้ย้ายหรือแก้; หากหายต้องจัดหา bytesเดิมหรือทำ config/runใหม่
**ไม่มี commit, push, merge, PR หรือ remote changes**
