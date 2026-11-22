# ผล Pre-open CNN V2 ระยะแรก

สถานะ: จบ registered experiment และตรวจ artifacts ผ่าน — ไม่ promote แทนรุ่นเดิม

ขอบเขตที่อนุมัติ: features8-12, normalization, CNN เดิมย้อนหลัง5/10/20/60วัน
และตรวจหลักฐานข้อมูลเสริม โดยไม่เปิด sealed Test และไม่แก้รุ่นเดิม
วิธีทดลองและข้อจำกัดอยู่ใน [README](README.md) และ [config](config.json)

บันทึกผลทุกเงื่อนไขควบคุม การเปรียบเทียบ baseline และผลตรวจหลังรันสำเร็จแล้ว
ไม่เลือกคะแนน outer ที่ดีที่สุดมาแทนผลของ workflow ที่เลือกด้วย inner validation

## ผลหลักบนวันเดียวกัน400วันต่อหุ้น

ช่วง outer Development: 2024-10-11..2026-06-11 ใช้ target
`floor(raw official close) % 2`, Even=0/Odd=1 และ cutoffก่อน08:30เหมือนเดิม
นี่คือคะแนนของ **กระบวนการเลือกโมเดลด้วย inner validation** ไม่ใช่คะแนน
Test ของโมเดล final-refit และไม่ใช่คะแนนที่สูงที่สุดจากทุกตารางย่อย

| Workflow | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| CNN V2 stage1 ที่เลือกด้วย inner | 51.00% | 45.75% |
| CNN V1 เดิม บน400วันเดียวกัน | 52.75% | 47.00% |
| Tabular control ที่เลือกด้วย inner | 53.75% | 48.75% |
| Training-majority | 53.00% | 45.00% |
| ทายตาม integer parity วันก่อน | 51.25% | 47.75% |

CNN ใหม่ทายถูก204/400และ183/400วัน ลดลงจากรุ่นเดิม7และ5วันตามลำดับ
จึงไม่แนะนำแทนรุ่นเดิมจากผลรอบนี้ และไม่ได้เปลี่ยน bundle เดิมอัตโนมัติ

| Metric ของ selected CNN | ADVANC | KBANK |
|---|---:|---:|
| Balanced accuracy | 48.53% | 45.57% |
| ROC AUC | 0.5184 | 0.4511 |
| Brier score | 0.25005 | 0.25521 |
| สัดส่วนที่ทายOdd | 9.00% | 47.25% |

ทั้งสองหุ้นมีactual Odd47% ใน400วันเดียวกัน คะแนนaccuracyอย่างเดียวจึงไม่พอ
paired95% intervalของส่วนต่างCNNใหม่-เดิมเป็น[-6.25,+3.51]จุดเปอร์เซ็นต์สำหรับ
ADVANC และ[-6.76,+4.00]สำหรับKBANK ไม่ได้ยืนยันข้อได้เปรียบของรุ่นใหม่

| Outer fold | ADVANC CNN | KBANK CNN |
|---:|---:|---:|
| 0 | 52% | 46% |
| 1 | 53% | 39% |
| 2 | 48% | 49% |
| 3 | 51% | 49% |

## แยกผล features, normalization และ lookback

ตารางต่อไปนี้เป็น matched descriptive controls ที่ระบุไว้ก่อนfit:
ใช้ architecture/optimizer/seeds/วันประเมินเหมือนกันและเปลี่ยนทีละปัจจัย
ไม่ใช้เลือกผู้ชนะจาก outer แล้วย้อนกลับไปอ้างเป็นผลหลัก

### เปลี่ยน profile เท่านั้น — Standard, L20

| Profile | ADVANC | KBANK |
|---|---:|---:|
| original8 | 51.25% | 47.00% |
| boundary8 | 52.00% | 48.00% |
| boundary10 | 54.50% | 47.25% |
| boundary12 | 54.50% | 48.25% |

สำหรับ ADVANC จุดประมาณของ boundary10/12 สูงกว่าoriginal8 3.25จุดเปอร์เซ็นต์
แต่ไม่ได้แปลว่าความสามารถเพิ่มขึ้นแน่นอน: paired block-bootstrap95% interval
ของ boundary10-original8 คือ[-1.50,+9.00]จุดเปอร์เซ็นต์ และ boundary12 คือ
[-0.50,+8.25] ทั้งคู่คร่อมศูนย์ ขณะที่KBANKส่วนต่างเล็กและไม่เสถียร
boundary10ของADVANCแม้accuracy54.50% แต่ balanced accuracy52.65% และ
AUC0.507 ยังไม่ใช่หลักฐานว่าจำแนกคู่/คี่ได้ดีอย่างสม่ำเสมอ

### เปลี่ยน scaler เท่านั้น — boundary10, L20

| Scaler | ADVANC | KBANK |
|---|---:|---:|
| none | 54.00% | 48.50% |
| Standard | 54.50% | 47.25% |
| Robust | 50.50% | 44.00% |

การ Normalize ไม่ได้รับประกันว่าaccuracyเพิ่มขึ้น และnoneที่นี่ไม่ได้หมายถึง
ข้อมูลดิบไม่ผ่านfeature engineering: phase/ATR/log-relative featuresยังใช้เหมือนเดิม

### เปลี่ยน lookback เท่านั้น — boundary10, Standard

| Sessions | ADVANC | KBANK |
|---:|---:|---:|
| 5 | 52.50% | 49.00% |
| 10 | 52.50% | 46.50% |
| 20 | 54.50% | 47.25% |
| 60 | 53.75% | 46.75% |

ไม่เห็นหลักฐานว่าหน้าต่างยาวที่สุดหรือสั้นที่สุดเหมาะกับทั้งสองหุ้นเสมอ
ค่าreference boundary10/Standard/L20 ปรากฏซ้ำในสามตารางโดยตั้งใจ
เป็นโมเดลเดียวกัน ไม่ใช่สามการทดลองอิสระ

## ความเสถียรและการอ่านผลอย่างระมัดระวัง

| Seed / ensemble ของ workflow ที่เลือก | ADVANC | KBANK |
|---|---:|---:|
| 340 | 54.00% | 50.25% |
| 341 | 55.25% | 47.00% |
| 342 | 53.25% | 43.50% |
| เฉลี่ยprobabilitiesทุกseedตามแผน | 51.00% | 45.75% |

การเฉลี่ยprobabilitiesไม่รับประกันว่าaccuracyจะสูงกว่าทุกสมาชิก แต่ห้ามเลือก
seed341ของADVANCหรือ340ของKBANKจากคะแนนouterย้อนหลังมาประกาศเป็นรุ่นที่ดีที่สุด
การเลือกโมเดลและการรวมseedsเป็นจุดที่ควรตรวจต่อ ไม่ใช่ยืนยันสาเหตุจากตารางนี้อย่างเดียว
ตัวอย่างKBANK fold1: innerทายOdd56.67% แต่outerทายOdd86% และaccuracyลดเหลือ39%
อาจเกี่ยวกับการฝึกซ้ำ/การปรับสเกล/การเปลี่ยนdistribution ต้องมีการทดลองควบคุมก่อนสรุป

ไฟล์ generated `ablation_comparisons.json` เก็บ contrastsที่เปลี่ยนทีละปัจจัยครบ
8คู่ต่อหุ้น คำนวณแบบdescriptiveหลังเห็นคะแนน ไม่ใช้เลือกโมเดลหรือปรับconfig
ใช้block10sessions,1,000repeats,seed340ตามวิธีเดิม intervalsเป็นmarginal/uncorrected
ไม่แก้multiple comparisonsหรือปัญหาการใช้Developmentซ้ำ ผลfeature contrastsทุกคู่
คร่อมศูนย์ ไม่ควรนำไปอ้างstatistical promotionหรือความแม่นยำในอนาคต

## โมเดล final-refit สำหรับงานวิจัย

เลือกจากfull-Development innerเท่านั้น ไม่ใช่แถวouterที่คะแนนสูงที่สุด

| หุ้น | Profile / ช่องที่เก็บจริง | Scaler | Lookback | Epochs ของ seeds340/341/342 | Parameters ต่อseed |
|---|---|---|---:|---|---:|
| ADVANC | boundary10 / 10 | Standard | 60 | 10 / 3 / 43 | 475 |
| KBANK | boundary12 / 12 | Robust | 60 | 36 / 31 / 30 | 525 |

ADVANCใช้ phase sine/cosine, ATR20, signed previous baht move,
relative log volume20, Odd balance20, upper/lower boundary distanceต่อATR20,
prior tick size และempirical Odd scenario probability60
KBANKเพิ่ม mean absolute baht move20 และprevious high-low rangeในหน่วยบาท
ชื่อ/สูตร/availabilityเต็มอยู่ใน `feature_dictionary.csv` และsource/config

ช่วงตรวจtrainingต้นของKBANK tick sizeเป็นค่าคงที่ แต่full-Developmentมีการเปลี่ยน
tick bandแล้ว คอลัมน์นี้จึงถูกเก็บในfinal modelตามการfitตัวกรองจริง ไม่ได้ฝืนเก็บ
ให้ครบจำนวน ทั้งสองหุ้นเฉลี่ยprobabilitiesทั้งสามseedsตามแผน

เก็บใน `result/task1/task1-preopen-cnn-v2-stage1/research_models.joblib`
สถานะ `EXPLORATORY_STAGE1_RESEARCH_ONLY_NOT_LIVE` ไม่ใช่live deployment
ไม่ใช้คะแนนของโมเดลเฉพาะในตารางนี้อ้างแทนnested workflowหรือTest
โหลดเฉพาะjoblibที่เชื่อถือได้และใช้source/environmentที่ตรงกับmanifest

## ผลตรวจหลังจบการทดลอง

- Python3.11.9, PyTorch2.11.0+cu128; ใช้ environment เดิม ไม่เพิ่ม dependency
- tests ใหม่18, regression CNNเดิม20 และ V3เดิม46 ผ่าน รวม84 tests
- syntax ทั้ง `src`, imports ตาม CI และ `pip check` ผ่าน
- raw Development ผ่าน2,632แถว, quarantine0; common labels1,197ต่อหุ้น
- วัน/หุ้น/fold/target ของ outer ตรงกับผล CNNเดิมครบ400วันต่อหุ้น
- input poolรวม15ชื่อ แต่แต่ละ profile ใช้8/10/12ช่อง ไม่ใช่ใช้15ช่องพร้อมกัน
- ช่อง scenario60 มี missing1จาก1,256 input sessions ต่อหุ้น เนื่องจาก warmup
  ใช้ train-only median imputation ไม่ลดวันประเมินเพื่อหลีก missing
- synthetic equivalence test: original8 ให้ weights และ probabilities ตรงกับ V1
  แบบ bitwise บน CPUภายใต้ seed/config เดียวกัน ไม่อ้าง bitwise ข้ามอุปกรณ์
- เปลี่ยน features/labels หลัง training แล้ว weights, early-stopping epochs
  และ learning curves ไม่เปลี่ยน; ทดสอบบนข้อมูลจำลอง ไม่แก้ข้อมูลจริง
- future-price perturbationเปลี่ยนfractional phaseด้วย ไม่ใช้การเพิ่มจำนวนคู่บาท
  อย่างเดียวซึ่งจะทำให้พิกัดmodulo2เหมือนเดิมและอาจปกปิดleakage
- code/config hashes21ไฟล์, raw checksum, bundle checksum และmetadataตรงกัน
- candidate records560รายการครบ ไม่มีfailureหรือinner warnings
- predictions7,600แถวต่อหุ้น =19workflows x400วัน, keyไม่ซ้ำ,
  probabilityfiniteใน[0,1] และไม่มีวันที่ถึงsealed boundary
- คำนวณmetrics38แถวและpaired comparisonsใหม่ ตรงกับsummary/manifest
- ตรวจ labels2,394รายการอิสระด้วย `floor(raw_close)%2` ตรงกันทั้งหมด
  โดยArrowกรองวันที่ก่อนอ่านraw close และไม่อ่านราคาของsealed dates
- final imputer/scalerตรงกับunique input-session rowsที่ฝึกจริง,
  น้ำหนักทุกseedfiniteและโหลดstateเข้าnetworkได้
- historical input-only replay2026-06-12 ใช้historyถึง2026-06-11;
  feature packsมี`y=None`และสร้างpredictionได้ ไม่โหลดactualของวันเป้าหมาย
  ผลอยู่ใน `research_replay_smoke.json` ไม่ใช่live predictionหรือTest score
- QAสรุปอยู่ใน `verification.json`, contrasts16คู่อยู่ใน `ablation_comparisons.json`
- whitespace ของ10ไฟล์ในขอบเขต และ local documentation links ผ่าน

ไม่ได้รันfull-repository/Task2/Task3 testsหรือGitHub CIจริง และไม่ได้ตรวจข้ามOS/GPU
เพราะไม่เปลี่ยนส่วนเหล่านั้นหรือdependency; รันchecksของCIในเครื่องและtargeted
CNN/V3 regression testsตามขอบเขต ไม่อ้างว่าผ่านplatformที่ไม่ได้ทดสอบ

## ข้อมูลเสริม

ตรวจเฉพาะ manifests ของ SET/SET50/BANK/ICT ไม่อ่านราคาบริบทมาฝึก
ทั้ง30mและ10mยังเป็น `PROVISIONAL_ONLY` และใช้ `start_assumed`:
30mเก็บใน `output.timestamp_semantics`, 10mเก็บใน
`protocol.timestamp_semantics` (ตรวจโครงสร้างด้วยมือประกอบด้วย)
structured audit ของ10mจึงแสดงช่อง timestamp เป็นnullจากตำแหน่งkeyที่ต่างกัน
แต่ไม่เคยถูก admit ไม่ว่าจะมีflagใด และไม่มีผลต่อ features/model
ยังไม่มีข้อมูล US/FX/corporate actions ที่ผ่านหลักฐาน point-in-time ใน inputs
จึงไม่ดาวน์โหลด ไม่เดาเวลาเผยแพร่ และไม่เติม features เหล่านี้ในระยะแรก

Historical daily availability18:00ยังเป็นสมมติฐานเดิม ไม่ใช่ publication proof
ไม่มี sealed Test score, commit, push, merge หรือการเปลี่ยน remote

## ขอบเขตไฟล์และขั้นถัดไป

เพิ่มเฉพาะ7ไฟล์ในpackageนี้ (`__init__`, `config`, `audit`, `features`,
`experiment`, `README`, `RESULTS_TH`) และ3ไฟล์tests (`test_audit`,
`test_features`, `test_experiment`) ไม่แก้shared dependencies/raw/รุ่นเดิม
งานที่มีอยู่ก่อนในworking treeถูกเก็บไว้ ไม่ได้stage/commit/push

ระยะนี้ยังไม่ทดลองTCN, density forecasting, calibrationหรือlive adapter
จุดที่ควรตรวจต่อคือความเสถียรของการเลือกconfigurationและการรวมseedsก่อน
เพิ่มความลึกCNN รวมถึงหาcontextที่พิสูจน์availabilityก่อน08:30ได้จริง
เป็นข้อเสนอสำหรับขอบเขตใหม่ ต้องขออนุมัติก่อน ไม่ใช่สิ่งที่ทำแล้วหรือรับประกันว่าจะดีขึ้น
