# V9: แผนที่ตรึงก่อนฝึก — Daily + M1 Image Fusion

## ขอบเขตที่ผู้ใช้อนุมัติ

ทำต่อจากV8 โดยเปรียบเทียบ4ผู้สมัครที่กำหนดก่อนรัน ไม่เปลี่ยน target:
`floor(raw official daily close in baht) % 2`, คู่0/คี่1, ก่อน08:30 Asia/Bangkok
ใช้ข้อมูลที่ทราบได้ก่อน cutoff เท่านั้น; official previous daily และ previous-session M1
ไม่ใช้ราคาวันเป้าหมาย ไม่แก้ source V7/V8 ไม่เพิ่มdependency/ANNframework ไม่commit/push

เวลาไทยของrawMT5ยังเป็น user-approved provisional assumption ไม่ใช่หลักฐานอิสระ
historical daily availability18:00ยังเป็นข้อสมมติ ไม่ใช่publication proof
ใช้ช่วง2021-01-04..<2026-06-12เท่านั้น ไม่รับข้อมูลก่อน2021 ไม่เปิด sealed Test
rawทั้ง5ไฟล์(daily+4Parquet) immutableและตรวจSHA256; Arrowกรองก่อนpandas
M5ยังอ่านเพื่อตรวจintake/aggregationตามV8 แต่ไม่เป็นinputของผู้สมัครV9

## สมมติฐานและผู้สมัคร

V8 M1เห็นเส้นทางภายในวันก่อนหน้า ส่วนdailyเห็นบริบท60sessions
การรวมสองระดับอาจช่วยได้ เป็นสมมติฐาน ไม่ใช่ข้อสรุปจากการเห็น56%
V8ผลชั้นนอกถูกเห็นแล้ว จึงยอมรับชัดว่าV9บนDevelopmentเดิมยังเป็นexploratory research

1. `daily_control`: V8dailycontrolทุกขั้นตอน ต้องreproduceOOFprobabilitiesเดิม
2. `prior_m1`: V8M1ทุกขั้นตอน ต้องreproduceOOFprobabilitiesเดิม
3. `late_mean`: ค่าเฉลี่ยscore50/50ของสองโมเดลที่fitด้วยTRAINprefixเดียวกัน
   ไม่มีlearner, gate, calibration, threshold/weight search หรือเพิ่มparameters
4. `dual_image_fusion`: สองCNNencodersเดิม ตัดclassificationheadsออก
   concatenate48+48imageembeddingsแล้วLinear96→1 ฝึกjointlyจากศูนย์

dailyencoder=V4compactCNN width4 kernel3x3สองชั้น; minuteencoder=V8maskedCNN
dropout.25, weight_decay.02, jointmodel1,913parameters;
lateensembleสองmodelรวม1,914parameters จึงใกล้กันในจำนวนparameters ไม่เพิ่มMLPขนาดใหญ่
ทั้งสองแขนงรับภาพเท่านั้น ไม่ใส่labelหรือrawnumericbypassเข้าclassifier
ไม่ใช้finalmodelที่เคยfitอนาคตแล้วมาทำนายfoldเก่า
fit_keyผูกกับsymbol, exactindices/dates/TRAINlabels, spec, seeds, trainingconfig
latefusionต้องใช้dependenciesที่fit_keyตรงprefixนั้นและบันทึกdiagnosticfingerprints

## Feature extraction และ normalization

ใช้สูตรและpreprocessingที่ตรึงในV8เดิม ไม่เพิ่มfeature search
daily10featuresแปลงHann STFT N16hop4 +N8hop2 เป็น(30,9,39)
M1สี่สัญญาณ: logreturn, logrange, sin/cospositionmod2; STFT N8hop2 เป็น(13,5,200)
12spectralchannels+1supportmask; clock09:55..16:40 ไม่ffill/interpolate/บีบlunch gaps
ทุกwindowต้องมีobservationsต่อเนื่องและreturnpredecessorจริง
invalidpixelsเป็นศูนย์หลังnormalizeและmaskedหลังconv/pooling ไม่ใช่ราคาที่เติม
วันที่ไม่มีsupportยังอยู่ในทุกคะแนน

fit scaler/featurefilter/imputer/image-statisticsเฉพาะTRAINของรอบนั้น
ช่วงเลือกepochใช้เฉพาะearly-train; early-tailไม่fitpreprocessor
เมื่อเลือกepochแล้วfitpreprocessorใหม่บนfullTRAINprefixและrefitnetworkใหม่
dualtransformเรียกparenttransformsตรงๆ ไม่copyสูตร/เปลี่ยนตัวแปรเพื่อให้คะแนนดีขึ้น
เวลาทำนายไม่ต้องใช้labels

## Training และ selection เดิม

CB-Focal gamma2 beta.999; alphaจากTRAINlabelsของรอบนั้นเท่านั้น
AdamWlr.001, max100epochs, batch256, gradientclip1, min-run12/patience12/min_delta1e-4
early-tail15% minimum60rows +gap1; เกณฑ์เลือกepochเป็นunweightedBCEเท่ากันทุกmodel
bestepochอาจน้อยกว่า12: min-runคือเวลาที่ทดลองก่อนหยุด ไม่ใช่ข้อบังคับbestepoch
seeds340/341/342ตายตัว; เฉลี่ยprobabilitiesก่อนthreshold0.5 ไม่เลือกseedหรือจูนthreshold
focal sigmoidเป็นscore ไม่สมมติว่าcalibratedprobability

ใช้1,197eligibleexamples/หุ้นและouter4x100วันเดิม2024-10-11..2026-06-11
inner2x60วัน+gap1; TRAINเรียงเวลา ไม่randomsplit
เลือกจากinnerAccuracy/BAcc/registeredorderเท่านั้น
ต้องrecallทั้งสองclass>0, BAcc>50%, Accuracy>majorityที่fitแต่ละinnertrainตามgateเดิม
หากไม่มีผู้ผ่านให้None ไม่ใช้constantfallback
primaryselectedAccuracyมีได้ต่อเมื่อครบ4foldผ่านทุกfold ไม่รายงานเฉพาะfoldที่ผ่าน
fixedcandidatesทั้ง4รายงานครบ400วันต่อหุ้นเสมอ

ฝึกcontrolsและdualเพียงครั้งเดียวต่อprefixแล้วสร้างlateจากdependenciesตรงprefix
20innerblocks(2หุ้นx5prefixesx2fold)มี60trainablefits+20derivedlate records
outerมี24trainablefits+8derivedlate; finalมี6trainablefits+2derivedlate
รวม90trainablecandidatefits/540early+refitseed-networkruns ไม่ใช่ให้lateเรียนซ้ำจากlabels
checkpointแต่ละinnerblock/outerfold/worker พร้อมresumeguardและsource/config/environmenthash
ก่อนสรุปoutermetrics ทั้งสองหุ้นต้องฝึกinner/outer/finalและnegativecontrolsครบแล้ว

## ตรวจ Data leakage และ Overfitting

1. Tests: poisoned target/futurepricesไม่เปลี่ยนภาพทั้งสองแขนง; futurelabelsไม่เปลี่ยนfit
2. Tests/verification: exactTRAIN/early-trainnormalizerdates, classweights, chronology,
   wrong/future-prefixlate dependency rejection และlabel-freeinference
3. Optimizationdiagnostic: backward/optimizerหนึ่งstepบน32TRAINexamplesแรกที่balanced
   ตรวจgradients/parameterupdatesfinite ไม่ใช้การจำ32ข้อเป็นAccuracyทำนายอนาคต
4. บันทึกTRAINpredictionsและunweightedBCE/Accuracy แล้วรายงานเทียบvalidation
   แยกinnerและouter; outergapสรุปหลังทุกfittingครบ ไม่ใช้ปรับepoch/architecture
5. NegativecontrolเฉพาะlastINNERfoldของfirstouterTRAINprefix:
   สลับlabelsเฉพาะTRAINด้วยseeds7340..7344, validationlabelsคงเดิม
   ใช้dualmodel, networkseed340, fixed20epochs ไม่มีearlytail/การเลือกepochจากheldout
   fitnormalizersเฉพาะTRAINเดิม; จำนวนclassคงเดิม; บันทึกhashlabelsและrecompute
   5runs/หุ้น เป็นdiagnosticไม่ใช่candidate ไม่เลือกmodel/threshold/epochsจากผลนั้น
   rawAccuracyอาจเกิน50เพราะimbalance/periodshift; ดูBAccและmajorityควบคู่
6. ตรวจcontrolsOOFทั้งdaily/M1เทียบV8ครบ800symbol-daysต่อworkflowภายใน1e-15
   classdecisionsต้องตรง; การเทียบevidenceก่อน/หลังCSVใช้tolerance ไม่exactdictแบบbugV8
7. ตรวจsource/config/input/outputfingerprints และคำนวณmetrics, choices, TRAIN/validationgapsใหม่

การผ่านchecksไม่เท่ากับพิสูจน์ว่าไม่เกิดleakageทุกชนิด หรือไม่มีการmemorizeใดๆ
TrainAccuracyเป็นresubstitutiondiagnostic ไม่ใช่forecastscore ไม่ใช้เลือกmodel
overfittingกับleakageไม่เหมือนกัน: ถ้าTRAINสูงแต่validationไม่ดี ต้องรายงาน ไม่ยกTRAINมาขาย
validationดีบนDevelopmentที่ใช้ซ้ำก็ยังไม่ใช่independentconfirmation

## Reporting และการหยุด

รายงานAccuracy/BAcc/confusion/Oddrecall/AUC/seedvariabilityครบ400วัน/หุ้น
baselines=alwaysEven, fold-trainedmajority, previousintegerparity
pairedblockbootstrap10sessions1000repeatsเทียบfusionกับdaily/M1/alwaysEven
CIเป็นdescriptive ไม่แก้ผลoptimismจากการวิจัยซ้ำหรือหลายการทดลอง
ไม่จูนต่อหลังเห็นoutertableรอบนี้ ไม่รับประกัน60% ไม่เลือกชุดส่งอัตโนมัติ
ถ้าผลnegativecontrolหรือคะแนนสูงผิดปกติให้ตรวจเหตุผลก่อนอ้างเป็นความสำเร็จ
การเปิดTest/เปลี่ยนprotocol/รับข้อมูลก่อน2021ต้องได้อนุมัติแยก
งานวิจัยและขอบเขตการประยุกต์อยู่ใน[RELATED_WORK_TH.md](RELATED_WORK_TH.md)
