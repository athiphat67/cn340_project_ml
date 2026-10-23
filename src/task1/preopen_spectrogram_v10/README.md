# V10 — controlled M1 spectrogram regularization and ablations

สถานะวันที่ 23 ตุลาคม 2026: **ผู้ใช้เลือกส่งรายวิชา / PROVISIONAL / NOT LIVE**

ชุดส่งคือ ADVANC `m1_no_parity` (Development Accuracy 54.50%) และ KBANK `prior_m1`
(56.00%) บน chronological OOF 400 วันต่อหุ้น ไม่ใช่ Test อิสระหรือคะแนน Train ของ final refit
อ่าน [Final report ภาษาไทย](FINAL_REPORT_TH.md) และ
[คู่มือส่งงาน/โหลดโมเดล/คำสั่ง PowerShell](COURSEWORK_HANDOFF_TH.md)
สำหรับไฟล์ที่ต้อง push และโมเดล/หลักฐานผลที่ต้องส่งแยก ไม่ส่ง datasets/weights เข้า Git

target `floor(raw official close) % 2` ก่อน 08:30 Asia/Bangkok;
sealed Test เริ่ม 2026-06-12 เดิม การเลือกส่งรายวิชาไม่ได้เปลี่ยน gate ผลวิจัยเดิม
หรือ promote โมเดลใช้งานจริง เอกสารผล/manifest วันที่ 22 ตุลาคมคงเดิมเป็นบันทึกก่อนเลือกส่ง
อ่าน [วิธีที่ตรึงก่อนฝึก](METHOD_TH.md), [งานวิจัย](RELATED_WORK_TH.md), [ผลเดิม](RESULTS_TH.md)

ADVANCno-parityได้54.50%เทียบM1เดิม52.75%;TRAIN–Validationgapเฉลี่ยลดลง
แต่Oddrecallลด34.04%→18.62%,foldสุดท้ายยังตอบคู่ตลอด และคะแนนเท่ากับV9fusionเดิม
KBANKไม่มีแบบใหม่เหนือM1เดิม56.00%;width2กลับไปตอบคู่ตลอด400วัน
ทั้งสองหุ้นqualified3/4folds,primaryselectedAccuracy=null ไม่promoteหรืออ้างว่าแก้overfittingสมบูรณ์
verifierตรวจ800controlsymbol-daysตรงV8,14label-freereplays,196gaprowsและoldQAใหม่
ผ่าน95tests;114registeredsourcehashesและ90generatedartifacthashesคงเดิม

ใช้V8maskedM1CNN/optimizer/inferenceเดิม แยก7one-factorcandidatesตามconfig
ไม่มีdependencyใหม่ ไม่แก้V8/V9/rawdata/target/split/metrics; รอบจัดเอกสารยังไม่ได้commit/push
pre2021อ่านเพื่อQAเท่านั้น ไม่เพิ่มวันฝึก;timezoneและhistoricalavailabilityยังไม่ยืนยันอิสระ

## โครงสร้าง

- `data_audit.py`: Arrow-filteredoldhistoryrange/calendar/provenanceinventory
- `features.py`: deterministiccomponent/signalablationของTRAIN-onlyV8transform
- `training.py`: fitadapter,one-stepgradientและTRAIN-labelshufflediagnostics;reuseV8trainingloop/inference
- `experiment.py`: frozenregistration,per-candidatecheckpoints,nestedselection,workers
- `audit.py`: deferredmetrics,seed/gap/fit/selection/normalizer/label-free/controlverification
- [config.json](config.json): sevenfixedcandidates ไม่มีCartesiansearch

## รันจาก repository root ด้วย Python3.11

ใช้environmentตาม[Quick Start](../../../README.md#quick-start)และrequirementsTask1เดิม
ต้องมีimmutableinputsตามV8config/hash,READMEของผู้ส่ง,V8/V9completedresearchartifacts
joblibเป็นtrustedlocalartifactsเท่านั้น ห้ามloadไฟล์modelที่ยังไม่ตรวจสอบจากผู้ส่ง

```powershell
.venv/cnn/Scripts/python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v10 -v
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v10.experiment --prepare-only
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v10.experiment --resume --worker ADVANC
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v10.experiment --resume --worker KBANK
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v10.experiment --resume
```

workersแยกหุ้นรันขนานได้;คำสั่งสุดท้ายสรุปหลังทั้งสองworkerฝึกครบเท่านั้น
resumeต้องsource/config/tests/method/references/input/environment/referencehashตรงทั้งหมด
runที่มีverification.jsonแล้วไม่ถูกoverwrite ไม่แก้sourceกลางรันให้คะแนนผ่าน
outputsถูกignoreอยู่`result/task1/task1-preopen-spectrogram-v10-controlled-m1/`
README/RESULTSเป็นรายงานหลังฝึก ไม่รวมในsourcefreeze;method/references/testsตรึงก่อนฝึก
trainvalidationgap/negativecontrolsเป็นdiagnostics ไม่ใช่หลักฐานว่าไม่มีmemorization/leakageทั้งหมด
Developmentใช้วิจัยซ้ำ ไม่ใช่independentTestและไม่รับประกัน60%
