# Task 2 ช่วงบ่าย — คู่มือรุ่นส่งงาน

ผู้ใช้เลือกรุ่น **ADVANC: V10 `random_C2`** และ **KBANK: V16 `stack_C01`**
Branch: `task2-evening/Plan` เป็นการทำนายรอบบ่ายก่อน13:00 ไม่ใช่การทำนายตอนเย็น
ชื่อ branch ไม่เปลี่ยน cutoff ของงาน

อ่าน [รายงานส่งงาน](FINAL_REPORT_TH.md), [การส่งต่อไฟล์/คำสั่ง Git](HANDOFF_TH.md)
และ [commit message ที่ใช้ได้กับ --file](COMMIT_MESSAGE.md)

## ต้องรู้ก่อนใช้คะแนน

Accuracyย้อนหลังคือ69.15%และ69.97%บน Development363วันต่อหุ้น
เป็นผลของ candidateคงที่ใน walk-forwardสามช่วง โดยโมเดล/thresholdเปลี่ยนตามข้อมูลอดีต
ไม่ใช่ Accuracyของ final bundleไฟล์เดียวบน independent Test
การเลือกคู่นี้หลังเห็นผลหลายรุ่นเป็น retrospective selection ตามคำสั่งผู้ใช้

**Final thresholdของทั้งคู่ยังเป็น1.01ตาม validationเดิม จึงตอบ Not Up ทุกวัน**
ไม่เปลี่ยนเป็น.5หรือใช้ thresholdจาก outerเพื่อทำให้ตอบ UP แล้วนำคะแนนเดิมมาอ้าง
ถ้าจะเปลี่ยนกฎ ต้องเป็นการทดลองใหม่และแยกคะแนนใหม่ออกจากรายงานนี้

## 1. เปิดโฟลเดอร์ส่งงานในเครื่องนี้

คำสั่งทั้งหมดเป็น Windows PowerShell ไม่ต้อง activate environment:

```powershell
Set-Location -LiteralPath 'C:\Users\Alt 3\.codex\worktrees\task2-evening-plan\cn340_project_ml'
git branch --show-current
```

ต้องเห็น `task2-evening/Plan` งานเดิมยังอยู่ที่
`C:\Users\Working\cn340\cn340_project_ml` โดยไม่ถูกย้ายหรือลบทิ้ง

## 2. ติดตั้งบนเครื่องใหม่

ใช้ Python3.11 และ requirementsเฉพาะชุดนี้เพื่อให้ pickle/numerical runtimeตรงต้นฉบับ
PyTorchCPUเป็น frameworkที่ใช้ในงานเดิม ไม่ได้เลือก frameworkใหม่
CatBoostจำเป็นต่อ import graphของ pipelineเดิม แม้ final readoutเป็น Logistic Regression
เวอร์ชันหลัก pinใน [constraints](constraints.txt); dependenciesกลางยังใช้ไฟล์เดิม

```powershell
py -3.11 -m venv outputs/task2/evening-submission-env/.venv
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m pip install -r src/task2/evening_submission/requirements.txt
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m pip check
```

ในเครื่องนี้มี environmentที่ติดตั้งและตรวจไว้แล้วใน
`outputs/task2/evening-submission-env/.venv` ใช้คำสั่งส่วนถัดไปได้ทันที
ไม่จำเป็นต้องรันคำสั่งสร้าง environmentซ้ำ

## 3. ตรวจชุดโมเดลและดูคะแนนที่บันทึกไว้

ชุดสำเร็จอยู่ที่ `outputs/task2/evening-submission-20261101`
และ ZIPชื่อเดียวกัน มีโมเดลสองไฟล์,manifest/checksums,คำทำนายย้อนหลัง726แถว
และตัวอย่างsignal/metadataแบบไม่มี label
ไฟล์เหล่านี้ถูก Gitignore จึงต้องส่ง ZIPแยกจาก branch

```powershell
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m src.task2.evening_submission verify --package outputs/task2/evening-submission-20261101
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m src.task2.evening_submission results --package outputs/task2/evening-submission-20261101
Get-FileHash -Algorithm SHA256 -LiteralPath '.\outputs\task2\evening-submission-20261101.zip'
```

`verify`ต้องได้ PASS:ตรวจhash/source/runtime,คำนวณ Accuracyจากคำทำนายเดิมซ้ำ
และเทียบ probabilityของ label-free historical exampleกับโมเดลต้นฉบับ
ตัวอย่างเป็นแถวฝึกในอดีตที่ใช้ smoke test ไม่ใช่คำทำนายวันใหม่หรือคะแนนทดสอบ
`results`แสดงทั้ง historical accuracyและfinal thresholdให้เห็นพร้อมกัน

## 4. สร้างชุดใหม่จาก archiveที่มีอยู่เดิม

ส่วนนี้ไม่ trainใหม่ ไม่ tune ไม่เปิดTest ต้องมี V10/V16และV15 signal cacheเดิม
ใช้ pathที่ระบุแน่นอนและตรวจchecksums ไม่เลือกโฟลเดอร์จากเวลาแก้ไขล่าสุด
ถ้า destinationมีอยู่แล้ว คำสั่งจะหยุดเพื่อไม่เขียนทับ

```powershell
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m src.task2.evening_submission prepare --config configs/task2_evening_submission.yaml --archive-root 'C:\Users\Working\cn340\cn340_project_ml' --output outputs/task2/evening-submission-rebuilt
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m src.task2.evening_submission verify --package outputs/task2/evening-submission-rebuilt
```

เครื่องที่ cloneใหม่ไม่มี historical cachesโดยอัตโนมัติ ให้รับ ZIPสำเร็จแล้วใช้ข้อ3
การรัน experimentเดิมซ้ำต้องมี raw/processed/cacheตามconfigsเดิมด้วย
source training runnersที่เก็บไว้คือ
`src.task2.afternoon_spectral_v10.experiment` และ
`src.task2.afternoon_calibration_v16.experiment`
V16ต้องมี historical OOS scoresและbase bundlesจาก V9/V15ตามhashในconfig
ZIPส่งงานไม่ได้แทนชุดข้อมูลฝึกทั้งหมด

## 5. ทำนายข้อมูลใหม่

มี CLI `predict`สำหรับ signalและmetadataที่เตรียมจากข้อมูลจริงแล้ว
ระบบไม่มี live feedหรือการดึงราคาอัตโนมัติ
ต้องเป็นวันหลัง2025-02-25 และเรียกจริงตั้งแต่12:30จนก่อน13:00เวลาไทย
ใช้เวลาปัจจุบันของเครื่อง ไม่มี flagให้ backdate และมี bufferก่อนdeadline5วินาที

metadataเป็นJSONหนึ่งแถว:

```json
{
  "symbol": "KBANK",
  "trade_date": "YYYY-MM-DD",
  "feature_max_bar_end": "YYYY-MM-DDT12:30:00+07:00",
  "daily_history_date": "วันซื้อขายก่อนหน้าในรูป YYYY-MM-DD",
  "morning_observed_bars": 150
}
```

ค่า150เป็นเพียงตัวอย่าง ต้องใส่จำนวนแท่งจริง ไม่ใส่target/ราคาเปิดบ่าย/ราคาปิดวันนี้
NPZใช้keys `am__values`, `am__mask`, `am__source_dates` และ prefix `pm`, `am5`,
`peer5`แบบเดียวกัน แต่ละarrayมีหนึ่งแถว:

| View | รูปร่างvalues | ความหมาย |
|---|---|---|
| am | `[1,2,155]` | M1วันนี้09:55–12:30 |
| pm | `[1,2,165]` | M1ของวันก่อน13:55–16:40; guardอ่านsource date |
| am5 | `[1,2,31]` | M5ของหุ้นเป้าหมายวันนี้09:55–12:30 |
| peer5 | `[1,2,31]` | M5อีกหุ้นวันนี้; KBANKต้องใช้ADVANC |

สองchannelคือ log close-to-close returnและlog(high/low)หน่วยbps
maskเป็นbool`[1,slots]`ตรงช่องเวลาจริง ห้ามเลื่อนหรือเติมช่วงขาด
source_datesเป็นdatetime64หนึ่งค่า; peer5มี`peer5__source_symbols`เป็นชื่อหุ้นอีกตัวด้วย
M1ใช้ `clock_signal` ใน `afternoon_spectrogram_v4/data.py`,M5ใช้ `clock` ใน
`afternoon_spectrogram_v9/data.py`; ต้องใช้เฉพาะแท่งสมบูรณ์ตามcutoff
ตัวอย่าง NPZในpackageแสดงโครงสร้างได้ แต่เป็นวันเก่า จึงใช้เป็น forecastinputไม่ได้

เมื่อจัดทำสองไฟล์จริงใน `outputs/task2/today-inputs` แล้วจึงคัดลอกคำสั่งนี้:

```powershell
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m src.task2.evening_submission predict --package outputs/task2/evening-submission-20261101 --symbol KBANK --metadata outputs/task2/today-inputs/KBANK.json --signals outputs/task2/today-inputs/KBANK.npz
```

เปลี่ยนทั้งsymbolและชื่อinputเป็นADVANCสำหรับอีกหุ้น ผลเป็น JSON ไม่เขียนทับผลเดิม
final threshold1.01ทำให้คำตอบเป็นNot Up ตามต้นฉบับแม้ probabilityเปลี่ยนไปตามinput
เวลา/วันหุ้น/source peer/การมีข้อมูลทันcutoffตรวจได้ตามmetadataที่ส่งมา
ผู้จัดทำinputยังต้องยืนยันprovenanceของsignalจริง ไม่ใช่เพียงตั้งmetadataให้ดูถูกต้อง

## 6. ทดสอบโค้ด

```powershell
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m pytest tests/task2 -q
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m compileall -q src
git diff --check
```

การรัน`pytest tests -q`ทั้งrepositoryต้องมีdependenciesของTask3ด้วย
full-suite collectionยังติดโมดูลเดิมของTask3,LightGBM/PyWaveletsและ`fcntl`ที่ไม่มีบนWindows
ดูผลตรวจที่ [VERIFICATION_TH.md](VERIFICATION_TH.md) ไม่ถือว่าผ่านremoteCI
