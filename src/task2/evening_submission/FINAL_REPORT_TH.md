# Task 2: รุ่นส่งงาน ADVANC V10 และ KBANK V16

## โจทย์และสถานะการเลือก

ทำนายก่อน13:00 Asia/Bangkok ว่าราคาปิดทางการวันเดียวกันสูงกว่าราคาเปิดรอบบ่ายหรือไม่
ใช้ข้อมูลเช้าถึง12:30และอดีตที่เกิดแล้ว ราคาปิดสูงกว่าเป็นUP,เท่ากัน/ต่ำกว่าเป็นNot Up
ยังไม่มี official Open2 จึงใช้ราคาเปิดแท่งM1แรกในหน้าต่างเปิดบ่ายตามที่ผู้ใช้อนุมัติ
เป็น **provisional research** ไม่ใช่ระบบพร้อมซื้อขาย

ผู้ใช้เลือก ADVANC V10 `random_C2` และ KBANK V16 `stack_C01` หลังเปรียบเทียบ
Developmentหลายรุ่น เก็บคู่นี้เป็น coursework candidates โดยไม่เปลี่ยนผลหลักของ
การทดลองเดิมย้อนหลังและไม่อ้างว่าเป็น independent Test

## วิธีของแต่ละหุ้น

**ADVANC — V10 random_C2 (C=.1)**
รับ signed STFT spectrogramของ AM M5 ใช้ HannN8/hop2 (หน้าต่าง40นาที)
พร้อมlog-power/real/imaginaryและmask ความถี่เป็นchannels เวลาอยู่บนclockเดิม
ใช้512 fixed random convolution kernelsต่อseed,length/dilationที่ลงทะเบียนไว้
สกัดpositive proportion/max/supportรวม1029features แล้วTrain-only StandardScaler
และL2 Logistic Regression เฉลี่ยสามseed340/341/342
เป็นrandom spectral readout ไม่ใช่CNNที่เรียนkernelด้วยgradient และไม่ใช่AlexNet

**KBANK — V16 stack_C01 (C=.1)**
รับคะแนนจากCNNที่ใช้spectrogramจริงสามแบบ: M1ของKBANK,M5ของKBANK และ
M5 target+peerของADVANC แปลงprobabilityเป็นlogitลบlogitของknownTrain prior
แล้วใช้Train-only scalerกับL2 Logistic Regression
fitหัวจากhistorical OOS scores60วันแรก เลือกthresholdจาก60วันถัดไป
refitหัวด้วย120วันก่อนทำนายouter ตามprotocol V16เดิม
ไม่มีการใช้final encoderที่เห็นอนาคตย้อนทำนายfoldเก่า

## ผลย้อนหลังที่ใช้เลือกส่งงาน

Chronological walk-forwardสามช่วงรวม363วันต่อหุ้น:2023-09-01ถึง2025-02-25
วัน/labelsตรงกันกับbaseline ตัวอย่างUP113และNotUp250ต่อหุ้น

| รายการ | ADVANC V10 random_C2 | KBANK V16 stack_C01 |
|---|---:|---:|
| ถูก / ทั้งหมด | 251/363 | 254/363 |
| Accuracy | **69.15%** | **69.97%** |
| Always Not Up | 250/363 =68.87% | 250/363 =68.87% |
| เพิ่มจากbaseline | +1วัน /+0.28จุดเปอร์เซ็นต์ | +4วัน /+1.10จุดเปอร์เซ็นต์ |
| UPถูก / UPผิด | 2/1 | 10/6 |
| UP precision | 66.67% | 62.50% |
| UP recall | 1.77% | 8.85% |
| Confusion matrix `[[TN,FP],[FN,TP]]` | `[[249,1],[111,2]]` | `[[244,6],[103,10]]` |

เป็นผลของfixed candidateต่อเนื่องสามช่วง ไม่ใช่ผลของselectorที่ลงทะเบียนเป็นprimary
ผู้ใช้เลือกจากการเปรียบเทียบผลภายหลัง ความได้เปรียบมีจำนวนน้อยและไม่ยืนยันgeneralization
ห้ามนำคะแนนนี้ไปใช้รับประกันAccuracyของวันใหม่ หรือเรียกเป็นผลTestไม่เคยเปิดดู

## Final bundle และ threshold

exportเฉพาะcandidateที่ผู้ใช้เลือกจากfinal research bundlesเดิม โดยไม่fitใหม่
ไม่เปลี่ยนpreprocessor/weights/probability และใช้thresholdของcandidateนั้นที่เลือก
จากfinal historical inner validationเดิม **ทั้งคู่threshold1.01 จึงตอบNot Upทุกวัน**
Training max2025-02-25,selection max2025-02-24

ความต่างนี้เกิดเพราะ final innerกับouterสามช่วงใช้ประวัติคนละช่วง
จึงห้ามอ้างว่าfinal bundleไฟล์เดียวจะทำ69.15%/69.97%ได้ หรือเปลี่ยนthresholdเป็น.5
แล้วรายงานคะแนนwalk-forwardเดิมเป็นผลของกฎใหม่
หากต้องการรุ่นตอบUPมากขึ้น ต้องอนุมัติและประเมินการเปลี่ยนกฎแยกเป็นอีกงาน

## ป้องกัน leakage และ overfitting

คงtarget/cutoff/splits/seeds/thresholdprotocolเดิม และไม่เปิดข้อมูลประเมิน>=2025-02-26
ทุกlearned preprocessing fitจากTrainในprefixนั้นเท่านั้น
STFTคงช่องเวลาขาด ไม่interpolateหรือบีบช่วงขาด และใช้เฉพาะแท่งปิดสมบูรณ์
โมเดลพื้นฐานเลือกepochจากchronological early tail มีregularization/early stopping
V16ใช้OOS scoresในอดีตfitหัว ไม่ใช้in-sampleCNN scoreเลือกการกลับทิศย้อนหลัง

แม้มีมาตรการเหล่านี้ การเลือกรุ่นจากDevelopmentหลายรอบยังมีselection bias
โดยเฉพาะADVANCมีUPเพียง3ครั้ง จึงไม่ถือว่าชนะอย่างมั่นคงหรือพิสูจน์ว่าไม่overfit
ราคาเปิดและเวลาของsourceยังprovisional; sourceintervalsตรงกันไม่พิสูจน์ว่าเป็นOpen2จริง

## ที่มาและการตรวจชุดส่งงาน

- V10 source run: `outputs/task2/afternoon-spectral-v10/20261101T031529530982Z`
- V16 source run: `outputs/task2/afternoon-calibration-v16/20261101T045503227379Z`
- รุ่นและrunที่เลือกถูกตรึงใน [config](../../../configs/task2_evening_submission.yaml)
- [SOURCE_IMPORTS.json](SOURCE_IMPORTS.json) เก็บhashของsourceเดิมที่ต้องใช้
- package manifestเก็บhashของsource/model/config/runtimeและscoreจากคำทำนายเดิม
- ตรวจprobabilityต้นฉบับ/export/reloadหุ้นละ16แถว และsingle-row label-free interchange
- หน่วยทดสอบครอบคลุมfreezeโดยไม่เปลี่ยนthreshold,scorecounts,protected dates,
  label-free shapes และdeadline/completion guard;ตรวจในPython3.11environmentใหม่

ไฟล์โมเดล/คำทำนายอยู่ในZIPแยก ไม่commit artifactsหรือraw data
ขั้นถัดไปที่มีเหตุผลคือfreezeแล้วประเมินวันใหม่ที่ยังไม่เคยเห็นผลตามprotocolที่อนุมัติ
ไม่เริ่มปรับthresholdหรือเปิดTestใหม่ในงานส่งมอบนี้
