# ผล V9 — ADVANC fusionเพิ่มเล็กน้อย แต่พบoverfittingบางช่วง

21ตุลาคม2026 — ฝึกและตรวจหลักฐานครบตาม[METHOD_TH.md](METHOD_TH.md)
สถานะ **PROVISIONAL / NOT LIVE / ยังไม่มีชุดส่งที่เลือก**
verification PASSหมายถึงตรวจimplementationและหลักฐานผ่าน ไม่ใช่รับรองว่าmodelเก่งหรือไม่overfit

## ข้อสรุป

- late50/50เพิ่มADVANC Accuracyจากdailycontrol53.75%เป็น54.50% (+3วันที่ทายถูก/400)
- KBANKfusion54.00%ยังด้อยกว่าM1เดิม56.00% รุ่นM1ยังเก็บครบ ไม่ถูกเขียนทับ
- jointly trained dualCNNได้ADVANC51.50% /KBANK49.00% ไม่แนะนำให้แทนรุ่นเดิม
- พบgeneralizationgapมากบางfold รวมทั้งในโมเดลควบคุม จึงอ้างว่าไม่มีoverfittingไม่ได้
- ไม่พบการละเมิดcausal/TRAIN-onlygatesในchecksที่ทำ ภายใต้ข้อสมมติtimezone/availabilityที่ยังไม่ยืนยันอิสระ
- ยังไม่ถึง60%, ไม่เลือกชุดส่งจากตารางouter, ไม่เปิดsealedTest และไม่มีcommit/push

## คะแนนครบ400วันต่อหุ้น

Development2024-10-11..2026-06-11เหมือนV8 จริงคู่212/คี่188ต่อหุ้น
target=`floor(raw official daily close in baht) % 2`; strictlyก่อน08:30 Asia/Bangkok
ทุกผู้สมัครเฉลี่ยscoreของseeds340/341/342ก่อนthreshold0.5 ไม่เลือกseed/thresholdจากผล
ไม่มีการตัดวันที่ข้อมูลขาดหรือทายยากออก คะแนนนี้ไม่ใช่independentTest

| หุ้น | ผู้สมัคร | Accuracy | Balanced Accuracy | ทายคี่ /400 | คี่ถูก /188 | Odd recall | AUC |
|---|---|---:|---:|---:|---:|---:|---:|
| ADVANC | daily_control (เดิม) | 53.75% | 51.67% | 61 | 32 | 17.02% | .5291 |
| ADVANC | prior_m1 (เดิม) | 52.75% | 51.69% | 129 | 64 | 34.04% | .5372 |
| ADVANC | late_mean50/50 | 54.50% | 52.08% | 38 | 22 | 11.70% | .5412 |
| ADVANC | dual_image_fusion | 51.50% | 49.55% | 70 | 32 | 17.02% | .5358 |
| KBANK | daily_control (เดิม) | 53.00% | 50.00% | 0 | 0 | 0.00% | .4768 |
| KBANK | prior_m1 (เดิม) | 56.00% | 54.40% | 92 | 52 | 27.66% | .5068 |
| KBANK | late_mean50/50 | 54.00% | 51.67% | 44 | 24 | 12.77% | .4984 |
| KBANK | dual_image_fusion | 49.00% | 46.98% | 66 | 25 | 13.30% | .4875 |

ADVANCfusionยังเอนตอบคู่362/400วัน ไม่ใช่ตอบคู่ตลอด แต่ไม่ใช่จับคี่เก่งขึ้น:
เมื่อเทียบdailycontrol false-Oddลด29→16 ขณะที่คี่ถูกลด32→22
Accuracyเพิ่มเพียง0.75percentagepoints และOddrecallลด17.02%→11.70%
จึงไม่อ้างว่าการแยกทั้งสองclassดีขึ้นทุกด้าน

KBANKM1ยังทายคี่92วันและคี่ถูก52ครั้งเหมือนV8 คะแนน56%ไม่ได้ถูกเพิ่มด้วยการเปลี่ยนวิธีประเมิน
M1AUC≈.507และมีความผันผวนตามช่วงเวลา ยังไม่พอรับรองความสามารถทำนายจริง

### Confusion matrix

เรียง `(จริงคู่ทายคู่, จริงคู่ทายคี่; จริงคี่ทายคู่, จริงคี่ทายคี่)`:

| หุ้น | daily_control | prior_m1 | late_mean | dual_image_fusion |
|---|---|---|---|---|
| ADVANC | (183,29;156,32) | (147,65;124,64) | (196,16;166,22) | (174,38;156,32) |
| KBANK | (212,0;188,0) | (172,40;136,52) | (192,20;164,24) | (171,41;163,25) |

| Baseline | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| alwaysEvenที่กำหนดก่อนรัน | 53.00% | 53.00% |
| majorityจากแต่ละouterTRAIN | 53.00% | 45.00% |
| คู่คี่ของofficialcloseวันก่อน | 51.25% | 47.75% |

ไม่ใช้การชนะKBANKmajority45%เพียงตัวเดียวเพื่ออ้างว่าmodelเก่ง ต้องเทียบalwaysEven53%ด้วย

## ตรวจ overfitting: พบความเสี่ยง ไม่ใช่ผ่านแล้วจบ

ตารางนี้ใช้ensembleTRAINresubstitutionAccuracyเทียบouterValidationAccuracy
TRAINเป็นค่าเฉลี่ยmacroของ4prefixesที่ทับซ้อนกัน ไม่ใช่ตัวอย่างทำนายอิสระ
Validationคือ400วันที่ไม่อยู่ในTRAINของfoldนั้น และเป็นคะแนนที่รายงานจริง
ไม่ได้ใช้TRAINscoreหรือoutergapไปปรับparametersในรอบนี้

| หุ้น | model | เฉลี่ยTRAIN | outerValidation | TRAIN−Validation |
|---|---|---:|---:|---:|
| ADVANC | daily_control | 63.76% | 53.75% | +10.01pp |
| ADVANC | prior_m1 | 59.99% | 52.75% | +7.24pp |
| ADVANC | late_mean | 65.74% | 54.50% | +11.24pp |
| ADVANC | dual_image_fusion | 62.58% | 51.50% | +11.08pp |
| KBANK | daily_control | 50.45% | 53.00% | −2.55pp |
| KBANK | prior_m1 | 58.35% | 56.00% | +2.35pp |
| KBANK | late_mean | 57.19% | 54.00% | +3.19pp |
| KBANK | dual_image_fusion | 58.79% | 49.00% | +9.79pp |

จุดที่น่ากังวลที่สุด: ADVANCouterfold1 (รอบที่2)

| model | TRAIN | Validation | gap |
|---|---:|---:|---:|
| daily_control | 80.02% | 54.00% | +26.02pp |
| prior_m1 | 70.09% | 53.00% | +17.09pp |
| late_mean | 80.69% | 56.00% | +24.69pp |
| dual_image_fusion | 81.70% | 51.00% | +30.70pp |

นี่เป็นสัญญาณgeneralizationproblem/overfitting ไม่ใช่หลักฐานdata leakageโดยตัวมันเอง
ไม่อ้างว่าmodelไม่มีการmemorizeใดๆ และไม่เลือกdualCNNเพราะมันแม่นTRAINสูง
earlystoppingจากearlier-tailBCEช่วยจำกัดการฝึก แต่ไม่รับประกันว่าจะgeneralizeต่อfutureperiodที่distributionเปลี่ยน
ช่องว่างติดลบก็ไม่ได้พิสูจน์ว่าดี เช่นclassproportionของวันValidationอาจเอื้อให้ตอบclassเดียว

KBANKM1เฉลี่ยgapเล็กแต่ยังไม่สม่ำเสมอ:

| outerfold | TRAIN Accuracy | Validation Accuracy | alwaysEvenในfoldนั้น | Validation BAcc |
|---|---:|---:|---:|---:|
| 0 | 59.17% | 56.00% | 53.00% | 55.72% |
| 1 | 50.00% | 63.00% | 63.00% | 50.00% |
| 2 | 64.46% | 48.00% | 49.00% | 48.70% |
| 3 | 59.76% | 57.00% | 47.00% | 58.11% |

รอบที่ได้63%คือทายคู่ตลอดในช่วงนั้น ไม่ถือเป็นหลักฐานว่าmodelเรียนรู้แยกคี่ได้ดี
เฉลี่ย56%จึงต้องอ่านพร้อมconfusion/recall/ความผันผวน ไม่เลือกเฉพาะfoldที่ดี
หลักฐานรายfoldทั้งหมดอยู่ในprivate `generalization_gaps.csv`112แถว ซึ่งverifierคำนวณใหม่แล้ว

## ตรวจ Data leakage

checksที่ทำและผ่าน:

1. กรองdaily/minuteราคาด้วยArrowก่อนpandasให้วันที่<2026-06-12; ตรวจimmutableinputSHA256ทั้ง5ไฟล์
2. previousofficialsessionjoinและbarendต้องก่อนdeadline; target/futurepricepoisonไม่เปลี่ยนภาพทั้งสองแขนง
3. scaler/filter/imputer/image-statisticsfitเฉพาะTRAIN; เลือกepochใช้early-TRAINtransform
4. classweightsfitTRAINlabelsของรอบนั้น; futurelabelpoisonไม่เปลี่ยนweights/states/diagnostics
5. latefusionยอมรับเฉพาะmodelsจากexactprefix/symbol/spec/seeds/TRAINlabelsเดียวกัน
   ห้ามเอาfinalmodelที่fitอนาคตแล้วมาทำนายfoldเก่า; ไม่มีlearnedmetamodel/weightsearch
6. ผลinferenceเหมือนเดิมเมื่อเอาlabelsออกทั้ง8finalmodelrecords
7. สร้างfinalnormalizersใหม่จากTRAINแล้วภาพตรงเดิมสำหรับ6trainablemodels
8. daily/M1controlOOFตรงV8ครบ800symbol-daysต่อworkflow maxdifference0.0และclassdecisionsตรง
   finalcontrolstatesทั้ง4ชุด/12seednetworksยังตรงV8ทุกtensorจากการตรวจเพิ่มเติม
9. source/config/tests/method/references100ไฟล์คงhashที่ตรึงก่อนฝึก และV8lineageคงเดิม
10. ตรวจchronology, cachedprefixguards, innerselection/eligibility, targets, metrics และgeneralizationgapsใหม่

ผลนี้หมายถึง **ไม่พบการละเมิดตามchecksและข้อสมมติที่ตรวจ** ไม่ใช่พิสูจน์ว่าไม่มีleakageทุกชนิด
rawMT5timezoneและhistoricalavailabilityยังไม่verifiedอิสระ จึงยังเป็นPROVISIONAL/NOT LIVE
TRAIN/Validationwindowsอาจใช้observationsอดีตร่วมกันอย่างcausal; ไม่มีวันเป้าหมายของValidationเข้าTRAINของfoldนั้น
minibatchshuffleทำเฉพาะภายในTRAIN ไม่ใช่randomtime-seriesdatasplit

## Negative control: สลับlabelเฉพาะTRAIN

ใช้lastINNERfoldของfirstouterTRAINprefixเท่านั้น trainถึง2024-07-11,
validation60วันถึง2024-10-09 ก่อนouterแรกเริ่ม2024-10-11
dualCNNnetworkseed340, fixed20epochs,5permutations/หุ้นseeds7340..7344
ไม่เลือกepochหรือweightจากheldoutlabels ไม่เปลี่ยนvalidationlabels/จำนวนclass
ตรวจhashของshuffledTRAINlabelsและheldoutlabelsให้reconstructได้
ไม่ใช่candidateและไม่ใช้ผลนี้จูนmainmodels

| หุ้น | Validation Accuracyทั้ง5รอบ | ค่าเฉลี่ยAccuracy | ค่าเฉลี่ยBAcc | majorityAccuracy |
|---|---|---:|---:|---:|
| ADVANC | 43.33/45.00/45.00/53.33/46.67% | 46.67% | 45.45% | 55.00% |
| KBANK | 51.67/45.00/61.67/45.00/45.00% | 49.67% | 49.67% | 50.00% |

TRAINที่สลับlabelยังได้ประมาณ58.91–64.90% แต่heldoutเฉลี่ยไม่เหนือbaselineอย่างเป็นระบบ
จึงไม่ใช้TRAINaccuracyเป็นหลักฐานว่าmodelทำนายได้จริง
KBANKมีรอบหนึ่ง61.67%ทั้งที่สลับlabel เป็นตัวอย่างว่าเลือกเฉพาะrunสูงสุดบนชุดเล็กอาจหลอกเราได้
ไม่อ้างว่าการได้61.67%ครั้งเดียวพิสูจน์leakageหรือทักษะการทำนาย
5permutationsบนholdoutเดียวและbudget20epochsนี้เป็นdiagnostic ไม่ใช่formalpermutationtest/p-value
และไม่ได้พิสูจน์ว่าmainmodelไม่มีleakage/memorizationทุกแบบ

## ความไม่แน่นอนและ selection

descriptivepaired10-sessionblockbootstrap1000repeats หน่วยpercentagepoints:

| หุ้น | เปรียบเทียบ | Accuracyต่าง | 95% CI |
|---|---|---:|---:|
| ADVANC | late−daily | +0.75pp | [−2.00,+3.25] |
| ADVANC | late−M1 | +1.75pp | [−3.50,+7.00] |
| ADVANC | late−alwaysEven | +1.50pp | [−1.00,+4.25] |
| KBANK | late−M1 | −2.00pp | [−5.25,+1.50] |
| KBANK | dual−M1 | −7.00pp | [−12.50,−1.00] |
| KBANK | dual−alwaysEven | −4.00pp | [−8.00,−0.75] |

ADVANCเล็กน้อยที่เพิ่มยังมีCIคร่อมศูนย์ ไม่ยืนยันว่าชนะอย่างน่าเชื่อถือ
KBANKdualมีผลแย่กว่าบนDevelopmentนี้ ไม่ใช้เป็นรุ่นแทนM1
intervalทั้งหมดเป็นdescriptiveบนDevelopmentที่ใช้วิจัยหลายครั้ง ไม่ใช่การยืนยันอิสระหรือการแก้multiple-comparisonsbias

- มีผู้ผ่านinnergate3/4outerfoldsทั้งสองหุ้น ยังไม่ครบ4/4
- primaryselectedAccuracy=nullทั้งคู่ ไม่คำนวณเฉพาะfoldที่ผ่าน
- finalinnercandidate: ADVANC=None, KBANK=prior_m1
- ไม่ประกอบADVANClate+KBANKM1จากตารางouterแล้วอ้างว่าเป็นผลworkflowที่ผ่านการคัดเลือกแบบครบถ้วน
- เก็บresearchmodelsทั้ง8records ไม่เลือกชุดส่ง/ไม่promote

### Seed sensitivity

Accuracyseeds340/341/342ตามลำดับ ไม่เลือกseedที่ชนะ:

| หุ้น | daily | M1 | late50/50 | dualCNN |
|---|---|---|---|---|
| ADVANC | 53.25/52.25/54.00% | 51.00/53.25/52.50% | 53.25/52.25/55.00% | 52.75/48.75/51.50% |
| KBANK | 48.00/53.00/53.00% | 54.00/53.25/48.25% | 52.50/53.75/54.50% | 53.00/47.75/51.00% |

ensembleคือmeanofprobabilitiesก่อนthreshold ไม่ใช่meanofaccuracies

## Reproducibility และ verification

ข้อมูลrecentเดิม1,316rawsessions/หุ้น →1,197eligibledays/หุ้น
M1rows=337,889ADVANC/356,854KBANK; M5อ่านQAเท่านั้นและไม่ใช้เป็นfeature
daily10features60sessionsแปลงN16hop4+N8hop2 เป็น(30,9,39)
M1สี่สัญญาณN8hop2 เป็น(13,5,200) โดย13รวมmask1; ไม่มีrawnumericbypass
dualconcat48+48imageembeddings→Linear96→1;1,913parameters
lateใช้สองnetworksรวม1,914parameters ไม่มีการfitเพิ่ม
lossCB-Focalgamma2beta.999, AdamWlr.001,dropout.25,wd.02,threshold.5,3seedsเดิม
epochsเลือกจากunweightedearly-tailBCE ไม่ใช้outerหรือTrainAccuracy

| หุ้น | finaldailyepochs | finalM1epochs | finaldualepochs |
|---|---|---|---|
| ADVANC | 4/28/2 | 2/95/83 | 1/27/1 |
| KBANK | 52/5/6 | 26/7/31 | 14/1/3 |

classcountsfinalTRAINคู่/คี่642/555ADVANC,607/590KBANK; lateใช้dependenciesเดียวกัน
bestepoch<12ทำได้เพราะmin-run12ไม่ใช่minimumของbestepoch
เก็บ18trainable-networkstates; lateอ้างอิงweightsเดิม ไม่ใช่เพิ่มอีก6networksที่fitใหม่

`verification.json` PASS:

- 40candidate-prefixscores,80innercandidate-records(60trainablefits),32outerrecords(24trainablefits)
- final8records=6trainablefits+2derivedlate; รวม90mainfits/540early+refitseed-networkruns
- 10negative-controlnetworksเพิ่มต่างหาก ไม่ใช้เลือกmodel
- คำนวณ42metricrows/16,800predictionrowsและ112Train–Validationgaprowsใหม่
- ตรวจ8label-freefinalreplays,6freshnormalizers,2controlworkflowsเทียบV8
- recordedfitwarnings=0; inputs/registered100sources/outputchecksumsผ่าน
- ไม่แก้source/parametersเมื่อเห็นouterผล; V9verifierใช้CSVtoleranceถูกต้องตั้งแต่ก่อนฝึก ไม่ต้องมีerratumใหม่

testsที่รันผ่านรอบนี้78รายการ: V9ใหม่18,V8เดิม18,V8verifier5,V7เดิม17,V4เดิม20
รวมsyntheticend-to-end, futurepoison, TRAIN-onlyfits, same-prefixdependencies,
label-freeinference, source/artifactintegrityและcompleted-runoverwriteguards
Python3.11CIimports,compileall,documentationpaths/whitespaceและgitdiffcheckตรวจตามขอบเขต
ไม่ได้รันfull-repositorysuite/GitHubCIจริง/cleaninstall/crosshardware เพราะไม่มีdependencyเปลี่ยนและไม่ได้เปิดPR

environmentPython3.11.9,torch2.11.0+cu128,NumPy2.4.6,pandas3.0.6,
scikit-learn1.9.1,joblib1.6.0,PyArrow23.0.1,RTX4050LaptopGPU
คำสั่ง[README](README.md); วิธี/ข้อสมมติ[METHOD](METHOD_TH.md); [งานวิจัย](RELATED_WORK_TH.md)
controlreproduction1e-15ผูกกับsourcebytes/software/hardwareเดิม ไม่ข้ามguardเมื่อenvironmentเปลี่ยน

## ข้อจำกัดและงานถัดไปที่เสนอ — ยังไม่เริ่ม

1. ไม่อ้างว่าแก้overfittingสำเร็จ: พบแล้วจริง จึงไม่เลือกdualCNNมาใช้
2. ไม่จูนregularization/epochs/weightsจากoutertableนี้ให้คะแนนสวยขึ้น
3. ถ้าจะเพิ่มtraininghistoryก่อน2021 ต้องตรวจpriceconflicts/ปฏิทิน/provenanceและtimezoneก่อนรับเข้าmodel
4. ถ้าจะทดลองregularizationหรือtrainingแบบใหม่ ให้กำหนดcandidate/budgetล่วงหน้าและเลือกจากinnerTRAINเท่านั้น
   แล้วต้องยืนยันด้วยข้อมูลที่ยังไม่ใช้ตัดสินใจ ไม่เรียกDevelopmentเดิมว่าหลักฐานอิสระ
5. เปิดsealedTest/เปลี่ยนprotocol/รับข้อมูลใหม่/เลือกชุดส่ง ต้องได้อนุมัติแยก

## ไฟล์ที่เปลี่ยนและ Git

เพิ่ม`src/task1/preopen_spectrogram_v9/`:
`__init__.py`, `config.json`, `features.py`, `model.py`, `training.py`, `diagnostics.py`,
`experiment.py`, `audit.py`, `METHOD_TH.md`, `RELATED_WORK_TH.md`, `references.bib`, `README.md`, `RESULTS_TH.md`
เพิ่ม`tests/task1/preopen_spectrogram_v9/`:
`test_features_model.py`, `test_training.py`, `test_leakage_diagnostics.py`, `test_pipeline.py`
แก้เฉพาะส่วนสถานะบนสุดของrootREADMEและTask1README รวม19ไฟล์ในขอบเขตงานนี้
ไม่แก้V7/V8/archivedsubmission/rawdata/requirements/target/schema/split/metric
คงworking-treechangesอื่นของผู้ใช้ไว้ ไม่มีstage/commit/push/merge/PRหรือremotechange
privateignoredartifactsอยู่`result/task1/task1-preopen-spectrogram-v9-image-fusion/`
