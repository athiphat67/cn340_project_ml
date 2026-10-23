# V10 — แผน M1 ที่กำหนดก่อนฝึก

ผู้ใช้อนุมัติ22ตุลาคม2026: ตรวจข้อมูลและลดoverfittingด้วยการทดลองแบบควบคุม
เก็บV8/V9ไว้ ไม่เปลี่ยนsharedtarget/schema/split/metrics/dependencies ไม่commit/push
สถานะPROVISIONAL / NOT LIVE; ไม่มีการรับรอง60%หรือเลือกชุดส่งอัตโนมัติ

## Contract และข้อมูล

- ทำนายADVANC/KBANKก่อน08:30 Asia/Bangkokอย่างเคร่งครัด
- target=`floor(raw official same-day close in baht) % 2`, คู่0/คี่1
- modelinputใช้previousofficialsessionM1เท่านั้น ไม่เอาราคาวันเป้าหมายมาเป็นfeature
- ฝึกจาก2021-01-04..<2026-06-12ตามV8;1,197eligibleวัน/หุ้น
- sealedTestตั้งแต่2026-06-12ยังไม่เปิด; Arrowกรองก่อนpandas
- rawทั้ง5ไฟล์ตามV8hashimmutable; CSVไม่ใช้; M5เป็นderivedQAไม่ใช่featureรอบนี้
- timezoneไทยยังเป็นuser-approved assumption; source_timezoneต้นทางnull
- priorEOD18:00availabilityเป็นข้อสมมติ ไม่ใช่historicalpublicationproof

## ตรวจข้อมูลเก่า แยกจากการฝึก

อ่านเฉพาะ2017-01-01..<2021-01-04ด้วยArrowpredicateก่อนpandas
เปรียบเทียบM1high/lowกับdailyhigh/low เก็บรายการวันที่ขัดแย้งและวันที่จับคู่ไม่ได้
บันทึกtimezoneflagsแยกจากต้นทางจริง รวมhashREADMEของผู้ส่ง
ไม่เติมราคา ไม่ลบวันขัดแย้ง ไม่แก้source ไม่สรุปว่าราคาผิดที่แหล่งใด
ไม่เพิ่มวันฝึกแม้บางวันrangeตรงกัน: ยังต้องตรวจcalendar/corporateactions/provenanceเพิ่มเติม
ไม่มีpre2021rowเข้าmodelpacksและไม่อ่านsealedpriceเพื่อQA
MetaQuotesPythonAPIเอกสารระบุUTC แต่ผู้ส่งใช้tab-delimitedCSVexportที่ไม่ระบุtimezone
เอกสารAPIจึงไม่ใช่หลักฐานว่าCSVนี้เป็นUTC และไม่ใช่เหตุให้เลื่อนเวลาอัตโนมัติ

## เจ็ดผู้สมัคร — ไม่ทำ Cartesian grid หรือผสมผู้ชนะ

แต่ละแถวเทียบกับM1controlโดยเปลี่ยนเพียงปัจจัยที่ระบุ:

| id | สิ่งที่เปลี่ยนจากcontrol | ช่องภาพรวมmask | parameters |
|---|---|---:|---:|
| prior_m1 | V8M1เดิมทุกขั้นตอน | 13 | 633 |
| m1_bce | unweightedBCEแทนCB-Focal;gamma/beta=0ไม่ใช้ | 13 | 633 |
| m1_width2 | CNNwidth4→2 | 13 | 281 |
| m1_weight_decay005 | AdamWweight_decay.02→.05 | 13 | 633 |
| m1_dropout040 | dropout.25→.40 | 13 | 633 |
| m1_power_only | เก็บlogpower ตัดreal/imagช่องภาพ | 5 | 345 |
| m1_no_parity | ตัดsin/cospositionmod2 เหลือlogreturn/logrange | 7 | 417 |

ช่องน้อยลงทำให้convparametercountลดด้วย ไม่อ้างว่าแยกrepresentationจากcapacityได้สมบูรณ์
M1controlต้องreproduceV8OOFครบ800symbol-daysในtolerance1e-15และclassตรงทุกวัน
V9sources/artifactsต้องคงเดิม แต่ไม่อ่านคะแนนเพื่อปรับcandidates

## ภาพและ preprocessing

reuseV8periodicHannSTFT N8hop2 ไม่มีpadding/centering/เติมgap/บีบช่วงพัก
clock09:55..16:40, spectralshapeF5×T200
signals=logreturn_bps/logrange_bps/sin(pi*close%2)/cos(pi*close%2)ตามสูตรV8
เก็บmaskเดิม ช่องภาพinvalidเป็น0หลังnormalizeและmaskหลังconvolution/pooling
No-supportวันยังอยู่ในคะแนนทั้งหมด ใช้learnedintercept ไม่ลบวันทายยาก
signalmean/stdและpixelmean/stdfitเฉพาะTRAINvalidsupport ไม่ฟิตvalidation/test
power/no-parityเป็นการตัดช่องแบบกำหนดก่อนฝึก ไม่เลือกfeatureจากouter
ทุกsignalใช้วันที่ก่อนtargetday; target/futurepoisonไม่ควรเปลี่ยนภาพที่สร้างไว้แล้ว

## ฝึกและเลือก

reuseV8optimizer/trainingloop/inferenceและmaskedCNNเดิม ไม่เพิ่มframework
controlและทุกแถวยกเว้นBCEใช้CB-Focalgamma2beta.999;weightsfitTRAINlabelsเท่านั้น
AdamWlr.001,batch256,clip1,max100epochs,min-run12,patience12,min_delta1e-4
early-tail15%minimum60+gap1;เลือกbestepochจากunweightedBCEด้วยearly-TRAINnormalizer
จากนั้นfitnormalizerใหม่บนfullTRAINprefixและrefitnetworkจากศูนย์ตามbestepochของแต่ละseed
earlystoppingมีอยู่แล้ว ไม่อ้างว่าเพิ่งเพิ่มหรือรับประกันว่าจะไม่memorize
seeds340/341/342ตรึง;meanprobabilitiesแล้วthreshold.5 ไม่เลือกseed/threshold

outer4×100วันเดิม2024-10-11..2026-06-11,inner2×60วัน+gap1
choose/eligibilityเดิม: recallทั้งสองclass>0,BAcc>50%,Accuracy>TRAINmajorityตามinnergate
ไม่มีผู้ผ่านคืนNone ไม่เติมconstantfallback;primaryมีได้เมื่อครบ4outerfoldผ่านทั้งหมด
คงAccuracyเป็นmetricหลักเดิม ไม่เปลี่ยนselectionให้ตามgapหรือBCE/AUCจากouter
gap/seedvariance/recallเป็นdiagnostics ไม่ใช้ปรับparametersหลังเห็นouter
รายงานfixedcandidateครบ400วันทุกตัว แม้ไม่ผ่านqualification

budget210mainfits=140inner+56outer+14final,แต่ละfit3seeds×early/refit=1,260networkruns
บันทึกcheckpointทุกcandidateภายในblockและทุกfinalmodelเพื่อresumeexactprefix
ก่อนสรุปoutermetricsต้องฝึกinner/outer/final/negativecontrolทั้งสองหุ้นครบ
บันทึกsource/config/method/references/tests/input/environmentก่อนฝึก ห้ามเปลี่ยนกลางรัน

## ป้องกัน leakage และตรวจ overfitting

1. tests: TRAIN-onlynormalization,futurefeature/labelpoison,maskinvariance,label-freeinference
2. ตรวจclassweights/earlycurves/chronology/fit_key/normalizerdatesใหม่ทุกfit
3. singlegradientstepบน32balancedfirstouterTRAINexamplesทั้ง7แบบ ไม่ใช้tiny100%เป็นผลforecast
4. TRAINresubstitutionAccuracy/BCEเทียบvalidationทุกinner/outerprefix;ไม่ใช้TrainAccuracyเลือกโมเดล
5. M1controlnegativecontrol5permutations/หุ้นเฉพาะlastINNERของfirstouterTRAIN
   seeds7340..7344,networkseed340,fixed20epochs;shuffleTRAINเท่านั้นheldoutlabelsไม่เปลี่ยน
   ไม่ใช่candidate/formalpermutationtest และไม่ใช้ผลจูนparameters
6. verifierตรวจprediction/metrics/seedmeans/selection/gaps/oldQA/fingerprints/controlreproductionใหม่
7. finalnormalizersreconstructจากTRAINและinferenceเมื่อlabels=Noneต้องตรงเดิม

## รายงานและหยุด

Accuracy/BAcc/confusion/recall/AUCครบทุกcandidateและseed;baselinealwaysEven/TRAINmajority/previousparity
paired10-sessionblockbootstrap1000repeatsต่อcandidate-controlและalwaysEvenเป็นdescriptiveเท่านั้น
ไม่แก้multiplecomparisonbiasหรือDevelopmentreuseด้วยCIเหล่านี้
gapแคบอย่างเดียวไม่ใช่สำเร็จ เพราะconstant/underfitmodelก็gapแคบได้
หากผลแย่ให้รายงาน ไม่เพิ่มepoch/architecture/threshold/featuresearchหลังเห็นouter
ยังไม่ประกาศว่าข้อมูลมีสัญญาณพอทำนายคู่คี่ล่วงหน้าหรือรับประกัน60%
เปลี่ยนprotocol/รับข้อมูลเก่า/เปิดTest/เลือกชุดส่งต้องขออนุมัติแยก

แหล่งวิจัยและขอบเขตการประยุกต์: [RELATED_WORK_TH.md](RELATED_WORK_TH.md)
