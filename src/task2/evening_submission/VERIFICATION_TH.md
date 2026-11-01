# ผลตรวจชุดส่งงาน 2026-11-01

## ผ่านแล้ว

- สร้างenvironmentใหม่ด้วยPython3.11.9และติดตั้งจาก
  `src/task2/evening_submission/requirements.txt` สำเร็จ ไม่มีการinstall system software
- `pip check` ไม่มีbroken requirements;importsตามCIรวมถึงTorch/CatBoostผ่าน
- `compileall -q src` ผ่าน
- `pytest tests/task2 -q`: **11 passed**,5 deprecation warningsจากSciPy/L-BFGS-B
- เตรียมZIPด้วยenvironmentใหม่และโหลดclassทั้งหมดจากsourceของbranchส่งงาน
- ตรวจSHAของsource archivesก่อนอ่านmodels/signals/predictions
- ADVANC V10 random_C2:251/363,TP2/FP1;KBANK V16 stack_C01:254/363,TP10/FP6
  คำนวณใหม่จากCSVเดิมและเทียบbaseline250/363
- original/export/reload probabilitiesตรงกันหุ้นละ16แถว รวม32แถว
  และsingle-row label-free interchangeตรงกันอีกหุ้นละหนึ่งตัวอย่าง
- frozen final candidate/thresholdตรงตามต้นฉบับ:ทั้งคู่1.01 ไม่มีfit/tuneใหม่
- package`verify`PASSและ`results`แสดงhistorical scoreพร้อมfinal threshold
- ตรวจhashของsource/configแบบnormalize CRLF→LF เพื่อให้checkoutบนWindowsยังตรวจได้
  binary model/data artifact hashesยังเป็นbyte-exactตามเดิม
- หน่วยทดสอบครอบคลุมเวลาสิ้นสุดinferenceพร้อมbuffer,protected dates,
  การไม่รับlabelในinput และsourcehashหลังLF/CRLF conversion

## ข้อจำกัดการตรวจทั้งrepository

รัน`pytest tests -q`แล้ว แต่ **full suiteยังไม่ผ่านcollection:11 errors**
เป็นส่วนTask3ที่ไม่ได้แก้ในงานนี้:

- โมดูลเดิม `src.data_ingestion.normalize_itick_30m` ไม่มีในmain checkout
- `fcntl` เป็นโมดูลUnixที่ไม่มีบนWindows
- `pywt` และ `lightgbm` ไม่อยู่ในenvironmentเฉพาะTask2

ไม่ได้แก้Task3/requirementsกลางหรืออ้างว่าผ่านfull suite/remoteCI
เอกสารCIทดสอบบนUbuntu จึงต้องแยกจากการตรวจWindowsในเครื่องนี้
ไม่มีการเปิดPR/mergeในงานนี้

## ขอบเขตและการเก็บไฟล์

Branchแยกจาก`origin/main`ที่1148c4a ไม่เปลี่ยนworking treeเดิมของผู้ใช้
นำเฉพาะtransitive dependenciesเดิมของV10/V16มาตามรายการhashใน
[SOURCE_IMPORTS.json](SOURCE_IMPORTS.json) รวมถึงshared codeTask1ที่โมเดลต้องimport
Task1ที่เพิ่มมาจากcommitted sourceเดิม77eed88 ไม่ใช่งานTask1ที่ยังไม่commit
ไม่แก้Task1ไฟล์เดิมของmain ไม่มีTask3หรือraw dataในcommit

รายการไฟล์ที่อนุญาตให้stageอยู่ใน[GIT_SCOPE.txt](GIT_SCOPE.txt)
โมเดล/CSV/sample signals/manifest/checksumsเก็บในignored outputsและZIPแยก
ตรวจgit diff/statusและsource/runtimeในชุดส่งงานก่อนpublish
ผลนี้ยังไม่ใช่การรับรองopeningจริงหรือความแม่นยำในวันอนาคต
