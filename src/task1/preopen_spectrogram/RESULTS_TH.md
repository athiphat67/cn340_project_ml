# ผลการทดลอง CNN จาก spectrogram ของฟีเจอร์ราคา

สถานะ: รันครบและตรวจ artifacts ผ่าน เมื่อ2026-10-17 — ไม่promoteแทนรุ่นเดิม

## คำตอบหลัก

CNN รับ spectrogram ได้ Accuracy **ADVANC 53.00% และ KBANK 47.00%**
บน 400 วันต่อหุ้น ระหว่าง 2024-10-11 ถึง 2026-06-11
ยังไม่มีหลักฐานให้ promote แทนรุ่นเดิม และไม่ใช่ผล Test อิสระ

| Workflow ที่กำหนดไว้ก่อนรัน | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| Selected spectrogram CNN | 53.00% | 47.00% |
| Selected 1D CNN บนฟีเจอร์ราคาเดียวกัน | 53.00% | 48.25% |
| Training-majority เริ่มปี2021 | 53.00% | 45.00% |
| Training-majority เริ่มปี2016 | 53.00% | 47.00% |
| ทายตาม integer parity วันก่อน | 51.25% | 47.75% |

ผลหลักของ CNN คือกระบวนการเลือก profile/scaler/history/STFT ด้วย inner
validation ในแต่ละช่วงเวลา ไม่ใช่หยิบคะแนน outer ที่สูงที่สุด และไม่ใช่
Accuracy ในอนาคตของโมเดลที่ refit จากข้อมูล Development ทั้งหมด

| Metric ของ selected spectrogram | ADVANC | KBANK |
|---|---:|---:|
| ทายถูก / ทั้งหมด | 212 / 400 | 188 / 400 |
| Balanced accuracy | 50.00% | 45.09% |
| ROC AUC | 0.5017 | 0.4302 |
| Brier score | 0.249347 | 0.252915 |
| สัดส่วนที่ทาย Odd | 0.00% | 18.50% |

ทั้งสองหุ้นมีคำตอบจริง Even212/Odd188 วัน ADVANC ทาย Even ทุกวัน:
53% จึงไม่ได้แสดงความสามารถจำแนกที่เหนือการทายคลาสส่วนใหญ่ ความน่าจะเป็น
ไม่ได้คงที่ แต่มีค่าประมาณ0.444..0.494 ต่ำกว่าเกณฑ์0.5 ทั้งหมด
KBANK confusion matrix ตามแถว actual Even/Odd และคอลัมน์ predicted Even/Odd
คือ `[[163,49],[163,25]]` ไม่ใช่ทาย Odd ทุกวันแม้accuracyเท่ากับสัดส่วนOdd

## ข้อมูลมากขึ้นหมายถึงอะไร

| ต่อหุ้น | ประวัติปี2021 | ประวัติปี2016 |
|---|---:|---:|
| แถวรายวันก่อนเขตTest | 1,316 | 2,379 |
| ตัวอย่าง Development หลังสะสมประวัติ60วัน | 1,197 | 2,260 |
| ตัวอย่างฝึกใน outer แรก | 796 | 1,859 |
| วันประเมิน outer | 400 | 400 |

60วันคือความยาวinputต่อหนึ่งตัวอย่าง ไม่ใช่ขนาดชุดฝึกทั้งหมด
Yahoo2016-08-25..2020-12-30 เพิ่ม1,063วันต่อหุ้น; SETSMARTเริ่ม2021-01-04
ทั้งสองช่วงประวัติสร้างฟีเจอร์แยกกันและสะสมประวัติตามกติกาเดิม
วันเริ่มตัวอย่างที่ใช้ได้คือ2021-07-02และ2017-02-17 ตามลำดับ
ไม่เติมราคาหรือวันซื้อขายที่หายเพื่อเพิ่มตัวอย่าง

| เลือกผู้สมัครด้วยinner ภายในประวัติที่ระบุ | ADVANC | KBANK |
|---|---:|---:|
| 1D เริ่มปี2021 | 55.25% | 47.75% |
| 1D เริ่มปี2016 | 54.00% | 48.00% |
| Spectrogram เริ่มปี2021 | 53.00% | 47.00% |
| Spectrogram เริ่มปี2016 | 53.00% | 53.00% |

ตารางนี้เป็นเงื่อนไขแยกที่ลงทะเบียนไว้ ไม่ใช้เลือกhistoryจากouterย้อนหลัง
KBANKภาพประวัติยาวได้53% แต่ทายEvenทุกวัน (balanced accuracy50%, AUC0.4845)
จึงไม่ใช่หลักฐานว่าจับสัญญาณคู่/คี่ได้ดี และไม่เปลี่ยนผลหลัก47%เป็น53%
เพียงเพราะเห็นouterแล้ว ทั้งสองhistoryมีtraining-majorityที่ทายต่างกันได้
จึงต้องรายงานbaselineของแต่ละhistoryแยก ไม่เรียกสัดส่วนEven53%ว่าเป็น
training-majorityของKBANKโดยอัตโนมัติ

## Matched controls: เปลี่ยนรูปแบบข้อมูลบน profile/scaler/history เดียวกัน

กำหนดprice10/Standard/L60 ก่อนfit; ภาพใช้N16/hop4

| Fixed workflow | ADVANC | KBANK |
|---|---:|---:|
| 1D เริ่มปี2021 | 53.50% | 50.75% |
| Spectrogram เริ่มปี2021 | 53.00% | 47.00% |
| 1D เริ่มปี2016 | 54.00% | 51.00% |
| Spectrogram เริ่มปี2016 | 52.25% | 46.00% |

นี่เป็นการเทียบpipeline ไม่ได้ควบคุมparameter countและทุกinductive bias
ให้เท่ากัน: 1Dมีlatest-state skip ส่วน2Dไม่มี และ2Dมีtrain-only image scaling
จึงไม่ควรสรุปว่าSTFTเพียงอย่างเดียวเป็นสาเหตุของส่วนต่างทั้งหมด

## ความเสถียรและความไม่แน่นอน

| Outer block / 100วัน | ADVANC ภาพ | ADVANC 1D | KBANK ภาพ | KBANK 1D |
|---|---:|---:|---:|---:|
| 0 | 53% | 52% | 53% | 46% |
| 1 | 54% | 57% | 39% | 50% |
| 2 | 55% | 53% | 49% | 47% |
| 3 | 50% | 50% | 47% | 50% |

Paired moving-block bootstrap10วัน/1,000รอบ/seed340:

| ภาพลบตัวเปรียบเทียบ | ADVANC ส่วนต่าง [95% interval] | KBANK ส่วนต่าง [95% interval] |
|---|---:|---:|
| Selected 1D | 0.00 [-3.75,+2.25] pp | -1.25 [-7.75,+4.75] pp |
| Majority เริ่มปี2021 | 0.00 [0.00,0.00] pp | +2.00 [-2.50,+6.50] pp |
| Majority เริ่มปี2016 | 0.00 [0.00,0.00] pp | 0.00 [-6.50,+7.25] pp |

ADVANCช่วง[0,0]เกิดจากทายคลาสเหมือนbaselineทุกวัน ไม่ใช่ความมั่นใจว่าทำนายเก่ง
ส่วนKBANKภาพประวัติยาว-สั้น +6.00pp มีinterval[+2.00,+11.51] แต่เป็น
conditional comparisonบนDevelopmentที่ใช้ซ้ำ ไม่แก้multiple comparisons
และแบบประวัติยาวทายEvenทุกวัน จึงไม่ใช่statistical promotionหรือผลTest
ตัวเลขCIเป็นdescriptive marginal intervals ไม่ได้ลบresearch-reuse bias

## วิธีที่ทำและสิ่งที่ยังสรุปไม่ได้

รายละเอียดที่ทำซ้ำได้อยู่ใน [README](README.md) และ [config](config.json)

- 36ผู้สมัคร: 2histories x 3profiles x 2scalers x (1D + STFT16 + STFT32)
- ฟีเจอร์price8คือsin/cosตำแหน่งราคา, ATR20, signed baht move,
  close location, momentum5/ATR20, mean absolute move20, prior high-low range
  price10เพิ่มระยะขอบจำนวนเต็ม/ATRสองด้าน; price12เพิ่มtick sizeและscenario probability
- ไม่มีvolumeหรือข้อมูลหลัง08:30เข้าสู่โมเดล ทุกสูตรใช้ข้อมูลผ่านt-1
- median/constant-correlation filter/scaler fitเฉพาะunique training-input sessions
  จำนวนchannelsจริงอาจต่ำกว่า8/10/12 และบันทึกชื่อไว้ทุกfit
- STFTแยกแต่ละfeature, periodic Hann, no padding/detrending,
  log1p(power/window energy), right-aligned, ความถี่เป็นcycles/trading-session
  ไม่ใช้ภาพRGB กราฟ ตัวหนังสือ หรือlabelเป็นinput
- N16/h4มี9x12bins; N32/h8มี17x4bins หน้าต่างหลังไม่ทิ้ง4วันล่าสุด
- เพิ่มtrain-only image-channel scaling; 2D CNNสองConv/GELU/dropout blocks
  ไม่มีraw-price bypass และไม่ใช้pretrained image weights
- ทั้งสามseed340/341/342เฉลี่ยprobability ไม่เลือกseedจากคะแนนouter
- outer4x100, inner2x60, gap1, threshold.5, accuracyหลักและbalanced accuracyแก้tie
- หยุดฝึกจากtailภายในtraining แล้วfitpreprocessingและnetworkใหม่ด้วยtrainingทั้งหมด
  ประวัติยาวมีtailใหญ่กว่าตามfraction ruleเดียวกัน ไม่ใช่controlled row-count effectล้วนๆ

ภาพกำลังสูญเสียเฟส/เครื่องหมาย: สัญญาณxกับ-xให้ภาพกำลังเหมือนกัน
จึงอาจสูญเสียข้อมูลที่เกี่ยวกับคู่/คี่ แม้ภาพดูมีลวดลาย ทั้งนี้ยังไม่ใช่
การพิสูจน์ว่านี่เป็นสาเหตุเดียวของผลหุ้นที่อ่อน ไม่อ้างว่าspectrogramทุกแบบใช้ไม่ได้
และไม่เพิ่มhybrid/phase channelsหรือปรับthresholdหลังเห็นผลโดยไม่มีการทดลองใหม่

## Final models / การตรวจสอบ

โมเดลต่อไปนี้เลือกใหม่ด้วยinnerบนDevelopmentทั้งหมด ไม่ใช่เลือกจากตารางouter
ทุกตัวฝึกถึง2026-06-11 และมี3seed states; ยังไม่ทราบAccuracyบนอนาคตของตัวfinal

| หุ้น / รูปแบบ | History | Profile | Scaler | Input ต่อหนึ่งตัวอย่าง | Parameters/seed | Epochsของ340/341/342 |
|---|---|---|---|---|---:|---|
| ADVANC 2Dภาพ | ปี2021 | price8 | Standard | 8x9x12; N16/h4 | 1,185 | 1/6/1 |
| KBANK 2Dภาพ | ปี2016 | price10 | Standard | 10x9x12; N16/h4 | 1,329 | 1/3/1 |
| ADVANC 1D | ปี2021 | price10 | Standard | 10x60 | 475 | 12/22/13 |
| KBANK 1D | ปี2016 | price10 | Standard | 10x60 | 475 | 30/23/13 |

รอบfinalนี้price8และprice10เก็บchannelsครบตามprofile ลำดับและรายชื่อจริงอยู่ใน
manifest ส่วนจำนวนที่เหลือในfoldอื่นอาจต่างกันตามconstant/correlation filtering
2D CNNทั้งคู่มีwidth8/kernel3/dropout.25/AdamW decay.02 และไม่มีทางรับราคาดิบข้ามภาพ

หลักฐานในโฟลเดอร์ผลลัพธ์:

- [Summaryทุกworkflow](../../../result/task1/task1-preopen-spectrogram-v1/summary.csv)
- [Registrationก่อนฝึก](../../../result/task1/task1-preopen-spectrogram-v1/registration.json)
- [Verificationอัตโนมัติ](../../../result/task1/task1-preopen-spectrogram-v1/verification.json)
- [Independent verification](../../../result/task1/task1-preopen-spectrogram-v1/independent_verification.json)
- [Research bundle](../../../result/task1/task1-preopen-spectrogram-v1/research_models.joblib)
- [ภาพตัวอย่างADVANC](../../../result/task1/task1-preopen-spectrogram-v1/ADVANC_training_spectrogram.png)
- [ภาพตัวอย่างKBANK](../../../result/task1/task1-preopen-spectrogram-v1/KBANK_training_spectrogram.png)

ตรวจผ่าน:

- Python3.11.9, PyTorch2.11.0+cu128, CUDA/RTX4050Laptop; ไม่มีdependencyใหม่
- 16testsใหม่ + 20CNNเดิม + 18CNNv2 + 46V3 = **100testsไม่ซ้ำ** ผ่าน
- STFTตรงกับtorch.stft,แกนความถี่/การแยกchannel/right alignmentถูกต้อง
- เปลี่ยนราคาของtarget/futureไม่เปลี่ยนinputก่อนหน้า; เปลี่ยนvolumeทั้งประวัติไม่เปลี่ยนinput
- unique-session imputer/Standard/Robustและimage mean/std fittrainingเท่านั้น
- future rows/labelsไม่เปลี่ยนweights/early stopping; 1D optimizerตรงlegacyแบบbitwiseบนCPU
- 2Dฝึกซ้ำบนGPUด้วยseedเดียวกันได้weights/loss/epochตรงกันในenvironmentนี้
- toy imageที่มีสัญญาณชัดเรียนรู้ได้ เป็นplumbing testไม่ใช่คะแนนหุ้นและไม่เข้าสู่datasetจริง
- รันจริง360candidate records,720inner fits; ไม่มีfit warnings; ตรวจepochจากloss curvesซ้ำผ่าน
- source/config27hashesตรงregistration; checksuminput/bundleตรง; metadataในbundleตรงmanifest
- recompute38metric rowsจาก15,200prediction records และpaired intervalsตรงรายงาน
- rebuildprice feature artifactsทั้งสองhistoryได้ตรง;ตรวจfloor labelข้ามcohorts6,914รายการ
  (รวมวันที่ซ้อนกันระหว่างcohorts ไม่ใช่6,914ตัวอย่างอิสระ)
- rebuildpreprocessingของfinal4โมเดลจากtrainingจริงได้ตรงทุกค่า;12seed states finiteและโหลดnetworkได้
- label-free historical replayสำหรับ2026-06-12เวลา08:00ใช้ข้อมูลถึงJune11เท่านั้น
  ไม่มีtarget-day actualถูกโหลดหรือให้คะแนน; วันซื้อขายเป็นassumed sessionในsmokeนี้
- CI import check, pip check, compileallและgit diff --checkผ่าน
- ภาพตัวอย่างtraining-prefixของทั้งสองหุ้นเปิดตรวจแล้ว ไม่ใช้ภาพที่มีคำตอบเป็นCNN input

ไม่ได้รันfull-repository/Task2/Task3 tests,ไม่ได้รันGitHub CIจริงหรือทดสอบข้ามOS/GPU
ไม่ได้ติดตั้งclean environmentใหม่เพราะไม่มีdependencyเปลี่ยน และไม่ได้ให้คะแนนTest
ผลreplayไม่ใช่live deployment:ไม่มีการตรวจนาฬิกาปัจจุบัน/ปฏิทินจริง/available_atจริงแบบproduction

## ข้อจำกัดและการส่งมอบ

- Developmentถูกใช้ทำวิจัยซ้ำแล้ว ผลนี้ไม่ใช่Testอิสระและไม่ควรใช้รับรองความแม่นยำในอนาคต
- loaderรอบนี้กรองเขตTestก่อนpandasและไม่ให้คะแนนTest แต่auditก่อนเริ่มงาน
  เคยอ่านlegacy diffที่มีบางรายการในเขตTest จึงไม่อ้างว่าไม่เคยmaterializeเลย
- เวลาเผยแพร่dailyสมมุติ18:00 ไม่ใช่หลักฐานavailable_atย้อนหลัง
- ปฏิทินก่อนปี2021อิงprovider; rawต้นทางไม่อยู่ในเครื่อง ตรวจcorporate actionsซ้ำไม่ได้ครบ
- raw/unadjusted basisอิงrelease provenance ไม่ใช้adjusted closeสร้างคำตอบ
- หน้าต่างซ้อนกันไม่ใช่ตัวอย่างอิสระเพิ่มเติม; bootstrapไม่แก้ปัญหาข้อมูลถูกใช้วิจัยซ้ำ
- bundleเป็นresearch inference ไม่มีlive clock guardหรือproduction deployment
- ไม่เปลี่ยนไฟล์เดิม ไม่เพิ่มdependency ไม่commit/push/mergeหรือเปลี่ยนremote

ไฟล์ใหม่8ไฟล์อยู่ในpackageนี้: `__init__.py`, `config.json`, `features.py`,
`model.py`, `experiment.py`, `audit.py`, `README.md`, `RESULTS_TH.md`
และ3ไฟล์ใน`tests/task1/preopen_spectrogram/`: `test_features.py`,
`test_model.py`, `test_pipeline.py` รวม11ไฟล์

ขั้นถัดไปที่เสนอหลังส่งผล: ยืนยันกับอาจารย์ว่ารูปแบบภาพเวลา-ความถี่นี้ตรงโจทย์
แล้วจึงวางการทดลองเก็บเฟส/สถานะราคาล่าสุด หากจะทำต่อ ต้องขออนุมัติขอบเขตใหม่
