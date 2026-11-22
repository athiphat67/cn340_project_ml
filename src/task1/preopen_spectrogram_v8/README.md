# V8 — previous-session M1/M5 spectrogram CNN

สถานะ: ทดลองครบแล้ว / PROVISIONAL / NOT LIVE / ยังไม่มีชุดที่เลือกส่งอาจารย์
ผู้ใช้อนุมัติสมมติ timezone ไทย แต่ยังไม่มีหลักฐานยืนยัน raw MT5 server timezone

M1 ได้ Development Accuracy ADVANC52.75% /KBANK56.00% ครบ400วันต่อหุ้น
KBANK ไม่ตอบคู่ตลอดแล้ว แต่ยังไม่ถึง60% และยังไม่ผ่าน full-coverage qualification
ดู confusion, baselines และ uncertainty ในรายงานผล ไม่เลือกชุดส่งจากตารางย้อนหลังนี้

อ่าน [แผนและวิธีการที่ตรึงก่อนฝึก](METHOD_TH.md) และ [ผลทดลอง](RESULTS_TH.md)
โค้ดแยก intake (`data.py`), extraction/normalize (`features.py`), CNN (`model.py`),
train/predict (`training.py`), selection (`experiment.py`) และตรวจผล (`audit.py`)
config อยู่ใน [config.json](config.json) ไม่แก้โค้ด/ผลรุ่นเดิม

## ทำซ้ำ

ใช้ Python3.11 และ environment ตาม [repository Quick Start](../../../README.md#quick-start)
ติดตั้ง requirements Task1 ที่มี PyTorch อยู่แล้ว ไม่มี dependency ใหม่
ต้องมี official daily master, สี่ Parquet ตาม config/hash และ V7 reference predictions
source files เป็นข้อมูลมีสิทธิ์ใช้งาน แยกส่งจาก Git และไม่แก้ raw เดิม
หากไฟล์ใน Temp ถูกลบ ต้องนำไฟล์ bytes เดิมกลับมา หรือใช้ config/run ใหม่ ไม่ข้าม hash guard

จาก repository root:

```powershell
.venv/cnn/Scripts/python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v8 -v
.venv/cnn/Scripts/python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v8/verification -v
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v8.experiment --prepare-only
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v8.experiment --resume --worker ADVANC
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v8.experiment --resume --worker KBANK
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v8.experiment --resume
```

สอง workers แยกหุ้นรันขนานได้; ขั้นสุดท้ายเรียกเมื่อทั้งคู่จบแล้วเท่านั้น
output directory ต้องใหม่ เว้นแต่ resume ด้วย source/config/environment เดิมครบ
run ที่มี `verification.json` แล้วจะไม่ถูกเขียนทับ
registration ตรึง source/tests/config/method ก่อนฝึก; checkpoint ต่อ candidate/fold
outer scores ถูกสรุปหลัง final inner/refit ทุกหุ้นครบ ไม่จูนต่อจาก outer ผลนี้

### Erratum ของตัวตรวจสอบ CSV ใน frozen run

ขั้นสุดท้ายของ run จริงพบ `Control evidence changed` เพราะ exact equality ของค่า
maximum difference ก่อน/หลัง CSV (`5.55e-17` กับ `0`) แม้ทั้งคู่ต่ำกว่าเกณฑ์เดิม1e-15
ไม่แก้ source85ไฟล์ที่ตรึงก่อนฝึก ไม่เปลี่ยนโมเดล/metric/threshold/คะแนน
ใช้ตัวตรวจสอบหลังฝึกที่แยก hash ไว้ใน `verification/`:

```powershell
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v8.verification.csv_roundtrip
```

ใช้เฉพาะ run ที่จบการฝึกแล้วแต่ล้มที่ terminal check นี้และยังไม่มี verification.json
ตัวแก้ไขยอมรับเฉพาะ exception จุดนั้น ตรวจ gates เดิมทุกข้อ และเทียบ worker predictions
ทั้ง12,000แถวกับ CSV ที่ toleranceเดิม รวมทั้งห้าม class decision เปลี่ยนแม้เพียงแถวเดียว
ผลจริงคือ `PASS_WITH_VERIFIER_ERRATUM`; รายละเอียดและ fingerprints แยกอยู่
`verification_erratum.json` ไม่ลงทะเบียนโมเดลย้อนหลังหรืออ้างว่า verifier นี้ตรึงก่อนฝึก

สำหรับ minute models ใช้ `minute_scales` เป็น FFT configuration ที่ทำงานจริง
`n_fft/scales/lookback` ที่ติดมากับ daily template ไม่ได้กำหนด minute STFT หรือ minute history
input_shape และสูตรจริงใน method/report แสดงขนาดที่ใช้ ไม่ใช่ daily N16

## หลักฐานและขอบเขตผล

generated artifacts อยู่ `result/task1/task1-preopen-spectrogram-v8-prior-session-images/`
registration, cleaning_report, sanity, search/checkpoints, predictions, summary,
research_models, manifest และ verification ถูก ignore ไม่เพิ่มข้อมูล/weights เข้า Git
load joblib เฉพาะ trusted local artifacts ไม่ใช่ไฟล์จากผู้ส่งที่ยังไม่ตรวจสอบ

`training.predict_members` / `predict_probability` รับ fitted research model, causal
pack และ indices ใช้ได้โดยไม่มี labels; ไม่ใช่ live prediction service
ต้องพิสูจน์ timezone/availability และออกแบบ forward evaluation ก่อนใช้งานจริง
ผล Development ไม่ใช่ผล sealed Test และเป้าหมาย60%ไม่ใช่สิ่งที่รับประกันได้
