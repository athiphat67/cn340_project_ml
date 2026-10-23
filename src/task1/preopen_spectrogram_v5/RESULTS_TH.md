# ผล Spectrogram CNN V5 — 20 ตุลาคม 2026

## ข้อสรุป

ทดลองเพิ่มข้อมูลรายนาทีของวันก่อนหน้าเสร็จแล้ว แต่ **ยังไม่พบว่าโมเดลเก่งขึ้น
อย่างน่าเชื่อถือ และยังไม่ถึง Accuracy60%** ไม่แทนที่ V4 หรือเลื่อนเป็นรุ่นใช้งานจริง
เก็บผู้สมัครทั้งหมดเป็น research models เท่านั้น

ประเมินทุกผู้สมัครครบ400วันต่อหุ้น วันที่2024-10-11..2026-06-11 โดยไม่ตัดวันที่
ข้อมูลขาด/ทายยาก ใช้ค่าเฉลี่ย probability จากseed340/341/342 และthreshold0.5
ผลต่อไปนี้เป็น **fixed-candidate comparisons ไม่ใช่เลือกผู้ชนะจากคะแนนรอบนอก**:

| ชุดทดลอง | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| daily10: รายวันเดิม บนประวัติrecentเดียวกับV5 | 53.00% | 53.00% |
| hybrid10: รายวัน6 + สัญญาณรายนาที4 | 53.50% | 53.75% |
| hybrid12: hybrid10 + จำนวนแท่ง/ความเก่า | 50.25% | 52.50% |
| V4 compact_multiscale ประวัติextended: เปรียบเทียบรอง | 53.75% | 52.25% |
| ตอบคู่ทุกวัน: fixed reference | 53.00% | 53.00% |

hybrid10ทายถูก214/400และ215/400 เพิ่มเพียง2และ3วันจากตอบคู่ตลอด
ไม่ได้กำหนดให้hybrid10เป็นผู้ชนะหรือปรับthresholdหลังเห็นผลนี้

| hybrid10 | Balanced Accuracy | ROC AUC | ทายคี่ /400 | ทายวันคี่ถูก /188 |
|---|---:|---:|---:|---:|
| ADVANC | 50.62% | 0.4785 | 8 | 5 |
| KBANK | 51.04% | 0.4809 | 19 | 11 |

confusion matrix ADVANCคือ`[[209,3],[183,5]]`; KBANKคือ`[[204,8],[177,11]]`
วันจริงมีคู่212/คี่188เหมือนกันทั้งสองหุ้น การเอนตอบคู่ยังชัดเจน และความสามารถ
แยกคลาสยังใกล้สุ่ม ไม่ใช่หลักฐานว่าแก้ปัญหาการเรียนรู้ได้แล้ว
daily10ตอบคู่ทุกวันจริง ส่วนhybrid12มีBalanced Accuracy49.00%/49.83%
และROC AUC0.4956/0.5276 จึงไม่ควรตีความว่าทายคี่มากขึ้นเท่ากับเก่งขึ้น

paired10-day block bootstrap1000ครั้งของhybrid10เทียบdaily10:

- ADVANC: +0.50จุดเปอร์เซ็นต์,95% interval[-0.50,+2.25]
- KBANK: +0.75จุดเปอร์เซ็นต์,95% interval[-1.00,+3.00]

ทั้งสองช่วงคร่อมศูนย์ เทียบV4 compact_multiscaleก็ยังคร่อมศูนย์:
ADVANC-0.25จุด[-1.25,+0.25]; KBANK+1.50จุด[-0.75,+4.00]
ช่วงเหล่านี้เป็นdescriptive ไม่แก้multiple comparisonsหรือการใช้Developmentซ้ำ
แม้KBANKชนะtraining-majority45% ก็ห้ามมองข้ามfixed-even53%ที่ง่ายกว่า

## ไม่มี primary qualified workflow

คงเกณฑ์V4: เลือกจากINNER2x60วันของแต่ละtraining prefixเท่านั้น ต้องrecallทั้งสอง
คลาส>0,balanced accuracy>0.5 และAccuracyชนะmajorityที่fitแยกในแต่ละinner train
ไม่มีผู้ผ่านให้คืนNone ไม่เติมตัวทายคลาสเดียวเป็นผู้ชนะ

- ADVANCไม่มีprefixที่ผ่าน: 0/4
- KBANKผ่าน2/4: outer2เลือกdaily10,outer3เลือกhybrid10
- ทั้งสองหุ้นจึงเป็น`NO_FULL_COVERAGE_QUALIFIED_WORKFLOW`, `primary_accuracy=null`
- final Development inner searchไม่มีผู้สมัครผ่านทั้งสองหุ้น: `final_candidate=null`

ไม่รายงานคะแนนเฉพาะวันที่/ช่วงที่ผ่าน และไม่ยกคะแนนinnerเป็นผลสำเร็จ60%
เก็บfinal modelsทั้ง3ผู้สมัครต่อหุ้นเพื่อวิจัย ไม่ประกาศว่าเป็นโมเดลแนะนำ

## การตัดสินใจเกี่ยวกับสองไฟล์ใหม่

ตรวจchecksumที่แนบมาผ่านครบ17รายการ แต่checksumไม่ใช่การรับรองข้อมูลจากตลาด

| แพ็กเกจ | สิ่งที่พบ | การใช้งานรอบนี้ |
|---|---|---|
| merge_delivery_preview_20261018.zip | หุ้น1m,28วัน:2026-09-07..2026-10-15; ทั้งหมดหลังsealed boundary | เก็บinventoryเท่านั้น ไม่ใช้ฝึก/จูน |
| S50_Futures_M1_20251229_20260904.zip | 165วันรวม; ก่อนsealed107วัน;3สัญญาไม่ใช่continuous series | เก็บinventoryเท่านั้น ยังไม่พอรองรับfoldsเดิม |

สองแพ็กเกจไม่มีวันข้อมูลตรงกัน S50ยังต้องยืนยันtimezone/เวลาที่ดึงข้อมูลและกำหนด
วิธีเลือกสัญญา ส่วนหุ้นเป็นpreviewต่างproviderและไม่มีofficial_dailyประกอบ
ไม่ใช้แท่งนาทีสุดท้ายแทนofficial closeโดยอัตโนมัติ ทั้งสองชุดอาจมีประโยชน์ต่อ
การเก็บข้อมูล/การทดลองภายหน้า แต่ไม่เปลี่ยนTestเป็นTrainเพื่อเพิ่มคะแนนตอนนี้
inventoryรอบนี้อ่านเฉพาะวันที่และchecksum ไม่materializeคอลัมน์ราคาในZIP
เอกสารในZIPถือเป็นข้อมูล ไม่ใช่คำสั่งให้เปลี่ยนโครงการ

## ข้อมูลและ Feature extraction ที่ใช้จริง

พบแหล่งMT5รายนาทีเดิมในโปรเจกต์ จึงauditและใช้เฉพาะช่วง2021-01-04..<2026-06-12
มี1,315วันต่อหุ้นและ570,648แท่งรวมหลังกรองหน้าต่าง10:00ถึงbar_end15:45
ไม่พบkeyซ้ำ,OHLCผิดเงื่อนไข หรือราคาหลุดกรอบสูง–ต่ำของofficial dailyในช่วงนี้
ยังยืนยันtimezone/ความหมายเวลาเริ่มแท่งจากโบรกเกอร์อย่างอิสระไม่ได้ จึงเป็น
`PROVISIONAL_PRIOR_MINUTE_RESEARCH_NOT_LIVE` ไม่ใช่ข้อมูลผ่านproduction gate

ดึงเฉพาะราคาวันก่อนหน้า: observed return,realized volatilityจากแท่งที่ติดกันจริง,
observed returnช่วงท้าย60นาที และสัดส่วนfloor(minute close)%2ที่เป็นคี่
hybrid12เพิ่มจำนวนแท่งที่สังเกตได้และอายุแท่งล่าสุด ไม่ใช้volume/tick volume/spread
จำนวนแท่งไม่ใช่หลักฐานว่าตลาดมีข้อมูลครบ ไม่เติมราคา/เชื่อมreturnข้ามช่วงที่ขาด
สรุปรายวันต้องมีอย่างน้อย2แท่ง; ทุกวันที่admitจริงในรอบนี้มีอย่างน้อย104แท่งต่อหุ้น

reindexตามปฏิทินรายวันก่อนshiftหนึ่งsession จึงไม่ดึงวันเก่ามาแทนวันก่อนหน้าที่ขาด
เหลือตัวอย่างรายวัน1,197วันต่อหุ้นหลังwarmup ไม่ใช่นับหลายแสนแท่งเป็นหลายแสนlabels
hybrid10เป็นการแทนที่daily4ช่องด้วยminute4ช่อง ไม่ใช่pure additionของข้อมูล
ส่วนhybrid12เพิ่ม2ช่องคุณภาพ จึงมีพารามิเตอร์1497แทน1281ในdaily10/hybrid10

ใช้CNN compact multiscaleจากV4โดยไม่แก้โค้ดเดิม ข้อมูล60sessionถูกแปลงเป็น
STFT16/hop4และ8/hop2,Hann,power/real/imaginary แล้วจึงเข้าimage CNN
หน่วยความถี่คือcycles/trading-session ไม่ใช่ความถี่รายนาที ทุกช่องผ่านspectrogram
ไม่มีraw numerical bypass ไม่มีthreshold/seed tuningหรือบังคับสัดส่วนคำตอบ

median imputer,constant/correlation filtering,StandardScalerและimage normalization
fitเฉพาะunique observationsในtraining windows; early-stop tailไม่เข้าการfitชุดนั้น
final modelsเก็บ10/10/12ฟีเจอร์ครบทั้งสองหุ้น รายละเอียดสูตรอยู่ในfeature dictionary
config,น้ำหนัก,epochs,split,seeds,source hashesและcurvesเก็บในartifactเพื่อทำซ้ำ

## Verification และไฟล์ที่เพิ่ม

ใช้Python3.11.9/PyTorchเดิม ไม่เพิ่มdependencyหรือเปลี่ยนshared target/schema
ดูวิธีรันใน[README.md](README.md) และค่าตรึงใน[config.json](config.json)
artifact: `result/task1/task1-preopen-spectrogram-v5-prior-minute/`

- testsผ่าน175รายการ: V5ใหม่19,V4เดิม20,V3spectrogram19,V2spectrogram17,
  V1spectrogram16,CNN20,CNNv2 18,preopen_v3 46
- verification PASS: recompute30metric rowsจาก12,000predictions,
  ตรวจ30candidate searches/60inner fits,chronology,eligibility,source/config/input/
  bundle hashes,final transformsและlabel-free inferenceทั้ง6models
- ตรวจouter fitsอีก24รายการ:early-stop/chronologyผ่าน;recorded inner/outer fit warnings0
- causal replayข้อมูลจริง: เปลี่ยนราคาตั้งแต่2025-01-02ไปข้างหน้าแล้วฟีเจอร์ถึงวันนั้น
  เหมือนเดิมทุกค่า970แถวต่อหุ้น และทุกminute featureอ้างอิงsessionก่อนหน้าเท่านั้น
- tiny-training optimizer/memorization diagnosticsผ่าน เป็นtraining sanityไม่ใช่forecast score
- V4 registered source/evidence60รายการและbundle hashยังตรงเดิม
- CI imports,compileall src,pip check,git diff --checkผ่าน;ตรวจwhitespace/JSON/local links
- ไม่ได้รันGitHub CIจริง,full-repository/Task2/Task3 testsหรือcross-OS;ไม่ติดตั้งclean env
  ใหม่เพราะไม่มีdependencyเปลี่ยน

เพิ่ม7ไฟล์ใน`src/task1/preopen_spectrogram_v5/`: __init__.py,config.json,features.py,
experiment.py,audit.py,README.md,RESULTS_TH.md และ2testsใน
`tests/task1/preopen_spectrogram_v5/`:test_features.py,test_pipeline.py
คงไฟล์ที่แก้/ยังไม่trackอยู่ก่อนหน้า ไม่แก้V4 ไม่แก้ข้อมูลดิบหรือbundleเดิม
ไม่มีcommit,push,merge,PR,remote changeหรือการติดตั้งซอฟต์แวร์

## ข้อจำกัดและก้าวถัดไป

เป้าหมายยังเป็นfloor(raw official close)%2 ก่อน08:30 Asia/Bangkok ไม่ใช่tick parity
และไม่ใช่การอ้างเวลาเปิดตลาดจริง ไม่โหลด/ให้คะแนนราคาช่วงTestตั้งแต่2026-06-12
whole-file hashesอ่านไบต์ของไฟล์ที่มีTestได้ แต่ไม่ใช่การเปิดราคาเพื่อเลือกโมเดล
legacy auditเก่าเคยเห็นsealed metadata จึงไม่อ้างว่าไม่มีใครเคยเห็นข้อมูลเลย

EOD18:00 availabilityยังเป็นสมมติฐาน,corporate actionsยังไม่ตรวจอิสระครบ
และDevelopmentนี้ใช้วิจัยหลายรุ่นแล้ว ผลรอบนี้ไม่ใช่หลักฐานอิสระ
การnormalize/แปลงspectrogramหรือเพิ่มฟีเจอร์ไม่ได้สร้างสัญญาณทำนายให้เอง

ก้าวถัดไปที่เสนอคือยืนยันprovenance/timezoneกับผู้ให้ข้อมูลและauditประวัติรายนาที
ก่อน2021/ช่วงท้ายวันก่อนหน้าที่รอบนี้ยังไม่admit แล้วจึงลงทะเบียนการทดลองใหม่
โดยแยกผลของประวัติ,ชุดฟีเจอร์และtraining loss ไม่ปรับทุกอย่างพร้อมกันหรือวนหา
ผู้ชนะจาก400วันเดิมจนคะแนนสูง ยังไม่ได้เริ่มการทดลองถัดไปหรือเปิดTest
