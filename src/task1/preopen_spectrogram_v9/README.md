# V9 — Daily + M1 Spectrogram Image Fusion

สถานะทดลองครบและverification PASS / PROVISIONAL / NOT LIVE / ยังไม่มีชุดส่งที่เลือก
คง target floor(raw official close)%2 ก่อน08:30 Asia/Bangkok และ Testเริ่ม2026-06-12เดิม
อ่าน[METHOD_TH.md](METHOD_TH.md), [งานวิจัย](RELATED_WORK_TH.md), [ผล](RESULTS_TH.md)

late50/50ได้ADVANC54.50% /KBANK54.00%; M1controlยัง52.75% /56.00%ตรงV8ทุกวัน
dualCNNได้51.50% /49.00%และพบoverfittingบางช่วง จึงไม่เปลี่ยนไปใช้รุ่นนี้
PASSคือผ่านการตรวจimplementation/หลักฐาน ไม่ใช่ผ่านเกณฑ์modelpromotionหรือพิสูจน์ว่าไม่มีoverfitting

## โครงสร้าง

reuseimmutableloaders/featureformulasของV8; `features.py`จับคู่TRAIN-onlytransforms
`model.py`ใช้สองencodersเดิมกับjointhead; `training.py`แยกfit/predict/late-prefixguard
`diagnostics.py`ทำgradient/labelshufflecontrols; `experiment.py`ทำnestedchronologicalselection
`audit.py`ตรวจsource/input/fit/metrics/gapsและcontrolsreproduction
ไม่มีdependencyใหม่ ใช้Python3.11และPyTorchจากrequirements Task1เดิม

## รันจาก repository root

ต้องมีdailymaster, สี่ParquetตามV8config/hash, V8researchrunพร้อมverification/erratumlineage
ข้อมูลในTempเป็นimmutableinput ถ้าถูกลบต้องจัดหาbytesเดิม ไม่ข้ามchecksumguard
ไม่แนบrawdata/modelsลงGit; loadjoblibเฉพาะtrustedlocalartifacts

```powershell
.venv/cnn/Scripts/python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v9 -v
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v9.experiment --prepare-only
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v9.experiment --resume --worker ADVANC
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v9.experiment --resume --worker KBANK
.venv/cnn/Scripts/python.exe -B -m src.task1.preopen_spectrogram_v9.experiment --resume
```

workersแยกหุ้นรันขนานได้ เรียกขั้นสุดท้ายหลังทั้งคู่จบแล้ว
ครั้งแรกoutputต้องใหม่; resumeต้องsource/config/environment/referencehashตรงทั้งหมด
runที่มีverification.jsonแล้วไม่ถูกoverwrite; sources/tests/config/method/referencesตรึงก่อนฝึก
V9ตัวตรวจสอบใหม่ใช้toleranceอย่างถูกต้องตั้งแต่ก่อนรัน ไม่แก้V8frozenverifier
reproducecontrolระดับ1e-15ต้องhardware/softwareเดิม อย่าลดtoleranceให้ผ่านโดยไม่audit

## ผลและข้อจำกัด

privateignoredoutputsอยู่`result/task1/task1-preopen-spectrogram-v9-image-fusion/`
มีregistration, cleaning, sanity, negativecontrols, checkpoints, predictions, summary,
generalization_gaps, researchmodels, manifestและverification
TrainAccuracy/labelshuffleเป็นdiagnosticsไม่ใช่forecastAccuracy
generalization_gaps.csvแสดงgapทุกรอบ มีบางช่วงTRAINสูงกว่าvalidationมาก
จึงไม่อ้างว่าearlystoppingหรือnegativecontrolsรับประกันว่าโมเดลไม่memorize
scoresจากfocalsigmoidไม่ถือว่าcalibratedprobabilities
timezoneMT5/availabilityยังเป็นข้อสมมติที่อนุมัติไว้ ไม่ใช่หลักฐานอิสระ
Developmentถูกใช้วิจัยซ้ำ ไม่ใช่independentTest และไม่รับประกัน60%
API`training.predict_members/predict_probability`ใช้researchpacksที่สร้างcausallyได้โดยไม่มีlabels
ยังไม่ใช่livepredictionserviceหรือชุดส่งที่เลือก
