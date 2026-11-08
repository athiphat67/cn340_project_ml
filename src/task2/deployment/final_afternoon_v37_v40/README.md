# Final afternoon package — ADVANC V37 / KBANK V40

แพ็กเกจสำหรับ Data Engineer เชื่อม Live Prediction **เฉพาะ Afternoon**
Morningให้เพื่อนส่งแยก ไม่ใช้Morningcheckpointหรือcutoff09:59ในแพ็กเกจนี้

## โมเดลและสถานะที่ต้องทราบก่อนใช้

| หุ้น | สูตรที่ผู้ใช้เลือก | Final threshold | Train dates/rows |
|---|---|---:|---|
| ADVANC | V37 `B_USdirection_closed_C10` (C=1.0) | **0.50** |2021-01-04–2025-02-25 /994วัน|
| KBANK | V40 `C_joint_rbf_C10` (C=1.0) | **0.45** |2021-01-04–2025-02-25 /1002วัน|

นี่คือfinalrefitใหม่บนadmittedhistoryทั้งหมด ไม่ใช่เลือกไฟล์ของdevelopmentfoldมาเปลี่ยนชื่อ
threshold เริ่มต้นเลือกจาก chronological OOS 2×60 วันล่าสุดก่อน final refit
Release **1.0.1** เปลี่ยนเฉพาะ ADVANC เป็น **0.50 ตามคำสั่งผู้ใช้**; KBANK คง 0.45
ทุกscaler/PCA/normalization/centers/headถูกfitด้วยTrainของprefixนั้นเท่านั้น
KBANKfitauxiliarypeerCNN100epochs/seed340–342ที่แต่ละcutoffก่อนfitjointhead
ไม่เปิดstockrowsตั้งแต่2025-02-26เพื่อfit/select ไม่อ้างว่าฝึกถึงปัจจุบัน2026

**ADVANC: score_up >= 0.50 → Up; score_up < 0.50 → NotUp**
การเปลี่ยนนี้แทน threshold เดิม 1.01 โดยไม่ refit weights หรือ preprocessing
เป็นค่าที่ผู้ใช้กำหนด ไม่ใช่ค่าที่ชนะ validation และยังไม่มีผล accuracy ของ final model ที่ threshold นี้
บันทึก decision_validation ใน manifest/provenance คงผลเดิมที่ threshold 1.01 เพื่อรักษาประวัติ
คะแนนselectedfixedrecipesบนDevelopment363วันเดิมคือAccuracy69.42%ทั้งคู่,
BalancedAccuracy51.37%ADVANC/53.55%KBANK เป็นpost-hocselectionบนRepeatedDevelopment
**ไม่ใช่Accuracyของไฟล์finalหรือผลยืนยันวันใหม่** ดูmanifest/provenance
Finalpackageพร้อมintegration แต่ยังไม่มีforwardconfirmationด้านforecastskill

## Target และเวลา

```text
Official raw close ของวันนั้น > Open ของแท่ง M1 แรกช่วงบ่าย → Up=1
Official raw close เท่ากันหรือต่ำกว่า                         → NotUp=0
```

AfternoonOpenตามที่ผู้ใช้อนุมัติเป็นfirstobservedM1Openในช่วงเปิดบ่าย
ตั้งแต่2024-03-25เริ่มค้น13:55;ก่อนหน้านั้น14:25 ไม่ใช่PreviousCloseหรือOpen14:30บังคับ
ไม่ใช้ราคาปิดแท่ง16:29แทนOfficialClose และไม่ต้องส่งราคาบ่าย/targetเข้าตัวpredict
Sourceไม่ได้ยืนยันOfficialAuctionOpen2แยกต่างหาก;เก็บนิยามfirstM1นี้ตรงกับการฝึก

- Feature cutoff **12:30 Asia/Bangkok**
- เรียกforecast **12:30 <= as_of < 13:00** ของวันเดียวกัน
- ใช้เฉพาะbar_endและactualavailable_atไม่เกิน12:30
- ก่อนข้อมูลพร้อมหรือเลยdeadlineคืน`no_signal` ไม่สร้างforecastย้อนหลัง
- dateต้องอยู่ในSETtradingcalendarที่DataEngineerส่งให้ และหลังfinaltrainend

## ติดตั้งและตรวจแพ็กเกจ

Python3.11 CPU;runtimeแค่NumPy/Pandas/PyTorch ไม่ต้องติดตั้งscikit-learn,
CatBoost,PyArrowหรือโค้ดทดลองเดิมเพื่อpredict
NPZเป็นnumericarraysล้วน ใช้allow_pickle=False พร้อมJSONschema ไม่พึ่งcustompickleclasses
ไฟล์modelsมีfittednormalization/scaler/PCA/RBFcenters/headและCNNweightsครบ

```powershell
py -3.11 -m venv .venv-afternoon
.\.venv-afternoon\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-afternoon\Scripts\python.exe verify.py
```

รันจากfolderแพ็กเกจหลังแตกZIPได้เลย ไม่ต้องมีrepositoryหรือresearchoutputs
Morningของเพื่อนpinPyTorchคนละversion ให้ใช้environmentแยก หรือรันgoldenverification
ก่อนเปลี่ยนruntime ไม่อ้างว่าทดสอบทุกOS/PyTorchbuild

## Input contract

**M1 CSV/DataFrame**:
`symbol,timestamp,bar_end,available_at,open,high,low,close,is_complete,is_imputed`

- timestamp=barstart,bar_end=timestamp+1minute;wholeminute,ISOtimestampมีUTCoffset
- available_at=เวลาที่feedได้รับfinalizedversionนี้จริง;หากมีrevisionให้ส่งversionที่เห็นก่อนcutoff
- ต้องมีstockของโมเดลในวันเป้าหมาย10:00..12:29;KBANKใช้BBL/KKP/KTB/TISCOวันเดียวกันเพิ่ม
- รับเฉพาะcomplete/non-imputedOHLCที่positivefiniteและboundsถูกต้อง
- duplicate(symbol,timestamp)ถูกreject;future/unavailablebarsถูกตัดก่อนใช้ราคา
- ไม่ใช้Volume,Bid/OfferหรือThaiDailyOHLCที่inference;ห้ามtargetcolumnsในinput
- MissingM1คงnativeclockไว้ ไม่มีการinterpolateราคา;canonical150-slotmetadata
  peerที่หายให้zero17featuresเช่นเดิม;targetstockหายทั้งหมดคืน`no_signal`
- โมเดลเดิมยอมรับno-valid-STFTwindowโดยใช้learnedintercept/context;ผลคืนvalidframecount
  ให้DataEngineerบันทึกcoverage ไม่แอบสร้างแท่งหรือเลื่อนgap

**Public daily history** (validobservationsเรียงวันที่ ไม่มีbackfill):

| Source | Columns | หุ้นที่ต้องใช้ |
|---|---|---|
| SP500 |observed_date,close,available_at|ทั้งคู่|
| NASDAQCOM |observed_date,close,available_at|ทั้งคู่|
| VIX |observed_date,open,high,low,close,available_at|KBANK|

observed_dateเป็นวันที่ตลาดต้นทางแบบISOlocaldate ไม่มีtimezone;available_atเป็นactualreceiptinstant
ส่งอย่างน้อย21validsourceobservationsเพื่อให้rollingcontextครบ แนะนำ40observations
ราคาเป็นindexpoints ไม่ใช่percentreturn;VIXเป็นindexpointsก่อนหาร100ภายในfeaturebuilder
ไม่รวมrawFRED/Cboehistoryในpackage;DataEngineerจัดหาfeedที่มีสิทธิ์ใช้
Sourceอ้างอิงของการฝึก: FREDSP500/NASDAQCOMและCboeVIX

ADVANCใช้completedUSclose16:00NewYork+60minbuffer,DSTถูกต้อง และactualavailable_at<=cutoff
KBANKใช้conservativelag2calendar-daysพร้อมactualavailable_at<=cutoff
Quoteเก่ากว่า10วัน/warmupไม่ครบเป็นzero financialfeaturesพร้อมage/missingflags
โมเดลวิจัยใช้currenthistoricalvintageและassumedpublicationclock ไม่ใช่received-timearchive
Livefeedต้องส่งactualavailable_at ห้ามกำหนดให้เท่ากับclockสมมติโดยไม่มีหลักฐาน

**Calendar**:CSVคอลัมน์trade_dateเรียงuniqueISOdates ต้องมีวันเป้าหมาย ไม่มีprices/targets

## Feature names, order และ tensor

`manifest.json`ระบุorderedpeer68fields/public20fieldsครบ
ADVANCใช้เฉพาะ12publicfieldsของSP500/NASDAQ ไม่ใช้VIX
LookbackThaiM1=เช้าปัจจุบัน;publicrolling=1/5/20observations ไม่มีfutureThaihistory

Nativeinput `[N,2,31]`,mask`[N,31]`:partialM5grid09:55..12:25
แต่selected-versionใช้observations10:00..12:30จึงไม่เติม09:55จากแหล่งใหม่
signal0=adjacentobservedM5close logreturn×10000,signal1=partialM5 log(high/low)×10000
มีreturnเมื่อทั้งbucketปัจจุบันและก่อนหน้ามีobservationจริงเท่านั้น

Train-fittedsignalmean/std → periodicHannN8/hop2/rightoffset1/no-padding/no-detrending
→ log1p(power)/asinh(real)/asinh(imag) → Train-fittedpixelmean/std → supportchannel
Spectralshape **[N,7,5,12]**,dtypefloat32,channels:
`power(return,range),real(return,range),imag(return,range),support`
V37flatten420→storedstandardizer→64Gaussianunits+12scaledpublicfeatures→sigmoid
V40CNNinput **[N,9,5,12]** คือ6spectralchannels+2zeroqualityplaceholders+support
สามfrozenCNNencodersให้384features;รวมspectral420/peer68/public20 ผ่านstoredreducers
PCA8/8/6/public20และblock/sqrt(dim)→42features→64Gaussianunits+linearskip→sigmoid

**รักษาmask/Hann/PCAของselectedversionsเดิม** รวมknownearly-windowloss;
ไม่สลับใช้R03full-opening/STFT155minuteหรือแก้maskในadapter เพราะจะไม่ตรงweights
Rawfeatureinterchangeของpackageถูกเทียบ994/1002historicaldaysตรงเดิมทุกค่า

## เรียกใช้งาน

จากpackagefolder:

```powershell
python predict.py --symbol ADVANC --date 2025-02-27 --as-of 2025-02-27T12:45:00+07:00 --bars examples/bars.csv --calendar examples/calendar.csv --sp500 examples/SP500.csv --nasdaq examples/NASDAQCOM.csv
python predict.py --symbol KBANK --date 2025-02-27 --as-of 2025-02-27T12:45:00+07:00 --bars examples/bars.csv --calendar examples/calendar.csv --sp500 examples/SP500.csv --nasdaq examples/NASDAQCOM.csv --vix examples/VIX.csv
```

หรือจากrepository:

```python
from src.task2.deployment.final_afternoon_v37_v40.predict import predict, read_csv
result = predict("KBANK", bars, markets, "2025-02-27", "2025-02-27T12:45:00+07:00", calendar)
```

barsเป็นDataFrameพร้อมtimezone-awaretimestamps;marketsเป็นdictSP500/NASDAQCOM/VIX
calendarเป็นlist/SeriesของlocalISOdates;read_csvช่วยparseexplicitoffsetsให้ถูกต้อง
Outputมีstatus,score_up/probability_up,threshold,predicted_up,prediction,class_mapping,
candidate,model_stage,train_end,cutoff/as_of,observedcoverageและpubliclineage
Scoreเป็นsigmoidmodelscore ยังไม่อ้างindependentprobabilitycalibration

## Golden cases และการส่งต่อ

`tests/golden_cases.json`อ้างอิงsyntheticexamplesที่มีpost-cutoffpoisonbarด้วย
ADVANCexpectedscore0.3557516434,threshold0.50→NotUp
KBANKexpectedscore0.6464106350,threshold.45→Up
เทียบscoreด้วยabsolute tolerance1e−6 และmetadata/decisionตรงทุกfield
ตัวอย่างเป็นข้อมูลสังเคราะห์สำหรับadapter ไม่ใช่ราคาตลาดหรือผลทำนายจริง
`verify.py`ตรวจgoldens/poison/missingtarget/deadline/futurelabels/duplicates/modeltamper

DataEngineerรับผิดชอบrealfeed/SETcalendar/actualreceiptlogging/independentOfficialClose
และfirstafternoonM1settlement;ใช้marketdataก่อนcutoffจริงและบันทึกmissedslots
แพ็กเกจไม่ส่งorder ไม่fetchข้อมูลหรือเปลี่ยนthresholdอัตโนมัติ
ดูprovenanceสำหรับfinalfit/thresholdselection/raw-adapterverification/runtimechecks
