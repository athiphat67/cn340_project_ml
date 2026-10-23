# ผล V10 — ลดช่องว่างบางส่วน แต่ยังไม่ยืนยันว่าแก้ overfitting สำเร็จ

22 ตุลาคม 2026 — ฝึกครบตาม [แผนที่ตรึงก่อนฝึก](METHOD_TH.md) และ verification **PASS**
สถานะ **PROVISIONAL / NOT LIVE / ยังไม่มีชุดส่งที่เลือก**
PASS หมายถึงตรวจ implementation และหลักฐานผ่าน ไม่ใช่รับรองความแม่นยำในอนาคตหรือไม่มี memorization

## ข้อสรุปสำหรับทีม

- ADVANC ตัด sin/cos ตำแหน่งราคาวันก่อน เหลือ return/range สองสัญญาณ:
  Accuracy **54.50%** เทียบ M1 เดิม52.75% (+7วันที่ทายถูก/400)
  ค่าเฉลี่ย TRAIN53.81% / outer Validation54.50%; gap ลดจาก +7.24pp เป็น −0.69pp
- อย่างไรก็ตาม รุ่นนี้เอนตอบคู่มากขึ้นและจับวันคี่ถูกน้อยลง จึงไม่อ้างว่าจำแนกทั้งสองคลาสดีขึ้นทุกด้าน
  คะแนน54.50%ยังเท่ากับ fusion50/50 ใน [V9](../preopen_spectrogram_v9/RESULTS_TH.md)
  ไม่ใช่ทำคะแนนสูงกว่าทุกรุ่นเก่า และช่วงความไม่แน่นอนยังคร่อมศูนย์
- KBANK ยังไม่มีผู้สมัครใหม่เหนือ M1 เดิม **56.00%**; เพิ่ม weight decay ได้คำตอบคู่/คี่เหมือนเดิมครบ400วัน
  BCE ได้55.25%และ gap เฉลี่ยลดลง แต่ยังแพ้ control และมี gap สูงบางช่วง
- ลด CNN width เหลือ2ทำให้ KBANK ตอบคู่ตลอด400วัน แม้ gap แคบลง จึงไม่ถือว่าแก้ปัญหาสำเร็จ
- ทั้งสองหุ้นยังมีผู้ผ่าน inner selection เพียง3/4 outer folds: primary selected Accuracy=null
  ไม่รายงานเฉพาะช่วงที่ผ่าน ไม่เลือกชุดส่งจากตารางคะแนน และยังไม่ถึง60%
- ไม่พบการละเมิดตาม leakage checks ที่ทำ ภายใต้ timezone/availability assumptions เดิม
  ไม่พิสูจน์ว่าไม่มี leakage หรือการจำข้อมูลฝึกทุกชนิด และไม่เปิด sealed Test

## Contract และการอ่านคะแนน

target=`floor(raw official same-day close in baht) % 2`, คู่0/คี่1;150.25เป็นคู่,151.50เป็นคี่
ทำนายก่อน08:30 Asia/Bangkok ใช้ M1 ของ previous official session เท่านั้น
outer Development400วัน/หุ้น วันที่2024-10-11..2026-06-11 จริงคู่212/คี่188ทั้งสองหุ้น
threshold.5 และ seeds340/341/342ตรึงก่อนฝึก; เฉลี่ย scores ก่อน threshold ไม่เลือก seed ที่ชนะ
ไม่มีวันถูกตัดออกเพราะข้อมูลขาดหรือทายยาก
Development นี้ถูกใช้วิจัยหลายรอบแล้ว จึงไม่ใช่ผล Test อิสระ

## Accuracy ครบทั้ง7แบบ

| วิธี | ADVANC | KBANK |
|---|---:|---:|
| M1 control เดิม (`prior_m1`) | 52.75% | 56.00% |
| เปลี่ยนเป็น unweighted BCE | 52.00% | 55.25% |
| ลด width4→2 | 52.50% | 53.00% |
| weight decay .02→.05 | 52.75% | 56.00% |
| dropout .25→.40 | 51.25% | 54.25% |
| power-only ตัด real/imag | 52.25% | 52.50% |
| ตัด sin/cos ตำแหน่งราคา | 54.50% | 51.75% |
| ตอบคู่ตลอด (fixed baseline) | 53.00% | 53.00% |
| TRAIN-majority ที่ fit แยกแต่ละ fold | 53.00% | 45.00% |
| คู่คี่ราคาปิด official วันก่อน | 51.25% | 47.75% |

ตารางเป็น fixed-candidate comparisons ไม่ใช่คะแนน workflow ที่เลือกจาก outer หลังเห็นผล
ไม่ประกอบ ADVANC54.50%+KBANK56.00% แล้วอ้างว่าเป็นชุดส่งหรือ primary selected workflow ที่ผ่านครบทุกช่วง

### จำแนกทั้งคู่และคี่ได้แค่ไหน

| หุ้น | แบบ | Balanced Accuracy | AUC | ทายคี่/400 | คี่ถูก/188 | Odd recall |
|---|---|---:|---:|---:|---:|---:|
| ADVANC | M1 เดิม | 51.69% | .5372 | 129 | 64 | 34.04% |
| ADVANC | BCE | 49.30% | .5154 | 20 | 8 | 4.26% |
| ADVANC | width2 | 50.91% | .5040 | 94 | 46 | 24.47% |
| ADVANC | weight decay.05 | 51.69% | .5374 | 129 | 64 | 34.04% |
| ADVANC | dropout.40 | 50.22% | .5238 | 131 | 62 | 32.98% |
| ADVANC | power-only | 49.56% | .5056 | 21 | 9 | 4.79% |
| ADVANC | no-parity signals | 52.47% | .5218 | 64 | 35 | 18.62% |
| KBANK | M1 เดิม | 54.40% | .5068 | 92 | 52 | 27.66% |
| KBANK | BCE | 52.94% | .5057 | 45 | 27 | 14.36% |
| KBANK | width2 | 50.00% | .4448 | 0 | 0 | 0.00% |
| KBANK | weight decay.05 | 54.40% | .5066 | 92 | 52 | 27.66% |
| KBANK | dropout.40 | 52.08% | .5133 | 55 | 30 | 15.96% |
| KBANK | power-only | 49.62% | .4654 | 8 | 3 | 1.60% |
| KBANK | no-parity signals | 49.69% | .5008 | 63 | 29 | 15.43% |

ADVANC no-parity confusion `(จริงคู่ทายคู่, จริงคู่ทายคี่; จริงคี่ทายคู่, จริงคี่ทายคี่)`
= `(183,29;153,35)` เทียบ control `(147,65;124,64)`
false-Odd ลด65→29 แต่คี่ถูกลด64→35; ทายคู่336/400วัน ไม่ใช่คู่ตลอด แต่ยังเอียงมาก
จึงได้ถูกเพิ่ม7วันพร้อม Odd recall ลด34.04%→18.62% และ AUC ลด .5372→.5218

KBANK control `(172,40;136,52)` และ BCE `(194,18;161,27)`
width2 `(212,0;188,0)` คือกลับไปตอบคู่ตลอด ไม่เลือกเพียงเพราะ Train–Validation gap เล็ก
การเพิ่ม weight decay ไม่เปลี่ยน class decision รวมแม้ probabilities/weights บางส่วนเปลี่ยน
bootstrapช่วง[0,0]ของส่วนต่างนี้หมายถึงคำตอบที่ประเมินเหมือนกัน ไม่ใช่ความแม่นยำอนาคตแน่นอน

## Overfitting และ underfitting

TRAIN เป็น resubstitution score ของโมเดลแต่ละ prefix; ค่าเฉลี่ย macro จาก4 TRAIN windows ที่ทับซ้อนกัน
Validation คือ400วันที่อยู่นอก TRAIN ของ fold นั้น ไม่ใช้ TRAIN score เลือกโมเดล
gap เป็น diagnostic ไม่ใช่ metric ใหม่หรือหลักฐานแยก overfitting ออกจาก distribution shift ได้สมบูรณ์

| หุ้น | แบบ | เฉลี่ย TRAIN | outer Validation | TRAIN−Validation |
|---|---|---:|---:|---:|
| ADVANC | M1 เดิม | 59.99% | 52.75% | +7.24pp |
| ADVANC | BCE | 59.63% | 52.00% | +7.63pp |
| ADVANC | width2 | 52.00% | 52.50% | −0.50pp |
| ADVANC | weight decay.05 | 60.04% | 52.75% | +7.29pp |
| ADVANC | dropout.40 | 58.85% | 51.25% | +7.60pp |
| ADVANC | power-only | 53.41% | 52.25% | +1.16pp |
| ADVANC | no-parity signals | 53.81% | 54.50% | −0.69pp |
| KBANK | M1 เดิม | 58.35% | 56.00% | +2.35pp |
| KBANK | BCE | 54.09% | 55.25% | −1.16pp |
| KBANK | width2 | 50.89% | 53.00% | −2.11pp |
| KBANK | weight decay.05 | 58.36% | 56.00% | +2.36pp |
| KBANK | dropout.40 | 58.35% | 54.25% | +4.10pp |
| KBANK | power-only | 50.78% | 52.50% | −1.72pp |
| KBANK | no-parity signals | 56.44% | 51.75% | +4.69pp |

ลดความซับซ้อนช่วยลดช่องว่างบางแบบ แต่ลดมากไปอาจ underfit หรือกลับไปตอบคลาสเดียว
เพิ่ม dropout/weight decay ก็ไม่ได้ดีขึ้นโดยอัตโนมัติ และค่าเฉลี่ย gap ติดลบไม่ได้พิสูจน์ว่าไม่มี overfitting

### ADVANC: no-parity ยังมีปัญหารอบสุดท้าย

| fold | control TRAIN/Validation | no-parity TRAIN/Validation | no-parity BAcc | no-parity คี่ถูก/วันคี่ |
|---|---|---|---:|---:|
| 0 | 48.37% /53.00% | 51.63% /54.00% | 54.56% | 30/47 |
| 1 | 70.09% /53.00% | 54.24% /57.00% | 53.26% | 3/46 |
| 2 | 65.86% /55.00% | 54.62% /57.00% | 52.22% | 2/45 |
| 3 | 55.66% /50.00% | 54.74% /50.00% | 50.00% | 0/50 |

no-parity fold3ตอบคู่ตลอด100วัน แม้ภาพรวมตอบคี่64วัน จึงยังไม่แก้ class collapse ทุกช่วง
gap บวกสูงสุดของ no-parity ยัง +4.74pp เทียบ control +17.09pp
นี่สนับสนุนให้ศึกษารุ่นที่ง่ายลงต่อ แต่ไม่ใช่ยืนยันว่าโมเดลเก่งหรือไม่ memorize แล้ว

### KBANK: ค่าเฉลี่ย BCE ดูดี แต่บางช่วงยัง gap สูง

| fold | control TRAIN/Validation | BCE TRAIN/Validation | BCE BAcc |
|---|---|---|---:|
| 0 | 59.17% /56.00% | 48.74% /50.00% | 47.53% |
| 1 | 50.00% /63.00% | 49.67% /64.00% | 51.35% |
| 2 | 64.46% /48.00% | 61.75% /48.00% | 48.74% |
| 3 | 59.76% /57.00% | 56.20% /59.00% | 60.72% |

อย่ายกเฉพาะ64%: fold1จริงคู่63วัน/100 และ BCEทายวันคี่ถูกเพียง1/37
BCE fold2ยังมี gap +13.75pp แม้ค่าเฉลี่ยทั้ง4foldติดลบ
ชุด V10ยังมี gap สูงสุด ADVANC dropout +17.97pp และ KBANK dropout +17.05pp
จึงไม่สรุปว่าแก้ overfitting สำเร็จทั้งสองหุ้น

## ความไม่แน่นอนและการเลือกโมเดล

paired10-sessionblockbootstrap1,000ครั้ง หน่วยจุดเปอร์เซ็นต์;เป็น descriptive ไม่ใช่ independent confirmation

| เปรียบเทียบ | ส่วนต่าง Accuracy | ช่วง95% |
|---|---:|---:|
| ADVANC no-parity−M1เดิม | +1.75pp | [−2.50,+5.25] |
| ADVANC no-parity−ตอบคู่ตลอด | +1.50pp | [−2.25,+5.00] |
| KBANK BCE−M1เดิม | −0.75pp | [−4.00,+4.00] |
| KBANK BCE−ตอบคู่ตลอด | +2.25pp | [−1.25,+5.51] |
| KBANK M1เดิม−ตอบคู่ตลอด | +3.00pp | [−2.76,+7.75] |

ยังไม่มีหลักฐานเพิ่มขึ้นที่มั่นคง;CIไม่แก้ multiple comparisons หรือการใช้Developmentซ้ำ

- ADVANC outer inner-choices: None /power-only /dropout.40 /no-parity; final innerเลือกno-parity
- KBANK: width2 /no-parity /width2 /None; final innerเลือกM1เดิม
- ทั้งสองหุ้น qualified3/4folds, primary Accuracy=null;ไม่มีคะแนน selected แบบตัดช่วงที่ไม่ผ่านทิ้ง
- final inner choiceไม่ใช่การอนุมัติส่งงานหรือรับรองผลอนาคต
- เก็บ research modelsทั้ง14records ไม่มี live promotion/ชุดส่งที่เลือก

### Seed sensitivity: Accuracy340/341/342

| แบบ | ADVANC | KBANK |
|---|---|---|
| M1เดิม | 51.00/53.25/52.50% | 54.00/53.25/48.25% |
| BCE | 52.75/53.00/52.25% | 49.75/53.00/46.75% |
| width2 | 50.25/53.25/53.00% | 51.50/53.00/53.00% |
| weight decay.05 | 51.25/53.25/52.50% | 54.00/53.25/48.25% |
| dropout.40 | 50.25/52.00/49.75% | 53.75/53.00/51.50% |
| power-only | 53.00/52.75/51.00% | 51.50/54.25/42.50% |
| no-parity | 53.50/51.75/52.50% | 52.50/50.75/50.00% |

ensembleเป็น mean(scores)ก่อนthreshold ไม่ใช่ mean(Accuracy)
ไม่มีการเลือกเฉพาะseedที่ชนะ;ความผันผวนเหล่านี้เป็นอีกเหตุผลที่ยังไม่อ้างความแม่นยำอนาคต

## ตรวจ Data leakage และ negative control

checksที่ผ่านภายใต้ข้อสมมติเดิม:

1. Arrowกรองก่อนpandas; modelinputไม่รวมราคาตั้งแต่2026-06-12; previous-session joinและcutoff guardsเดิม
2. ทุกnormalizerและclassweights fitTRAINเท่านั้น; early-tailเลือกepochด้วยearly-TRAINnormalizer
3. tests futurefeature/label/targetpricepoison,maskinvariance,exactchannelablationและlabel-freeinference
4. verify fit_key/chronology/earlycurves/weights/seedmeans และ inner eligibility/choiceใหม่ทุกprefix
5. reconstruct finalnormalizersและlabel-free inference14models;ไม่มีrawnumericbypass
6. M1controlเทียบV8ครบ800symbol-days maxprobabilitydifference0.0 และclassตรงทุกวัน
7. ตรวจเพิ่มเติม: finalcontrolทั้ง2หุ้น/6seednetworksตรงV8ทุกtensor และnormalizerarraysตรงทั้งหมด
8. preregistered114source/config/method/references/test fingerprintsคงเดิม;V8/V9lineageไม่เปลี่ยน
9. frozen generated-artifacthash90ไฟล์ผ่าน; recompute64metricrows/25,600predictionrows/196gaprows

negativecontrolใช้M1control,เฉพาะlastINNERของfirstouterTRAIN;5TRAIN-labelpermutationsต่อหุ้น
seeds7340..7344,networkseed340,fixed20epochs ไม่เลือกepochจากheldout ไม่เปลี่ยนvalidationlabels

| หุ้น | held-out Accuracy5รอบ | เฉลี่ย Accuracy | เฉลี่ย BAcc | majority baseline |
|---|---|---:|---:|---:|
| ADVANC | 38.33/38.33/51.67/53.33/40.00% | 44.33% | 43.06% | 55.00% |
| KBANK | 50.00/46.67/48.33/56.67/55.00% | 51.33% | 51.33% | 50.00% |

5permutationsบน60held-outวันเป็น diagnostic ไม่ใช่ formal permutation test หรือp-value
KBANKเฉลี่ยเกิน50%เล็กน้อยและมีบางรอบ56.67% ไม่ใช่หลักฐานการเรียนรู้จริงหรือพิสูจน์leakage
ไม่ใช้negativecontrolเลือกโมเดล/เพิ่มepoch/ปรับthreshold และไม่ใช้ผลนี้รับรองว่าไม่มีmemorization

## ผลตรวจข้อมูลก่อนปี2021 — ยังไม่รับเข้าฝึก

Arrow QAเฉพาะ2017-01-01..<2021-01-04 ไม่แก้raw ไม่สร้างtargetเก่าเข้าmodelpacks

| หุ้น | M1rows | วันนาที | จับคู่dailyได้ | วันที่high/lowขัดแย้ง | จับคู่ไม่ได้ |
|---|---:|---:|---:|---:|---:|
| ADVANC | 222,700 | 908 | 907 | 11 | 1 |
| KBANK | 223,422 | 911 | 910 | 6 | 1 |

วันจับคู่ไม่ได้คือ2017-05-05ทั้งสองหุ้น ไม่สรุปสาเหตุว่าเป็นholiday/ข้อมูลหายโดยไม่มีหลักฐานเพิ่ม
รายการconflict ADVANC:2017-05-15,2017-08-28,2017-09-26,2017-11-21,2018-01-09,2018-03-06,
2020-03-09,2020-03-13,2020-03-23,2020-03-30,2020-06-08
KBANK:2017-05-15,2017-10-16,2017-11-21,2020-03-12,2020-03-13,2020-03-30

source_timezoneไม่เป็นnull0แถว แม้providertimezone_verifiedเป็นTrueทุกแถว
READMEผู้ส่งระบุrawCSVไม่มีtimezone metadata;การติดป้ายAsia/Bangkokไม่ใช่independentproof
เอกสารMetaQuotesPythonAPIอธิบายUTC แต่ไม่พิสูจน์timezoneของCSVexportนี้ จึงไม่เลื่อนเวลาเอง
ต้องตรวจexportprocedure/broker/timezone/calendar/corporateactionsเพิ่มเติมก่อนรับข้อมูลเก่า
rangeตรงกันเพียงอย่างเดียวไม่ใช่ผ่านทุกgate;ไม่ลบ17วันหรือแก้ราคาเพื่อให้ผ่าน

## ทำซ้ำ การตรวจสอบ และไฟล์

modeldataเดิม1,316recentrawsessions/หุ้น→1,197eligibleวัน/หุ้น;M1rows337,889ADVANC/356,854KBANK
modelรับ4M1signalsเป็น13channelsรวมmask;power-only5channels;no-parity2signalsเป็น7channels
feature_dictionaryมีdailycatalogจากcohortbuilderด้วย แต่dailyfeaturesไม่ได้เข้าM1CNNในรอบนี้
maskedCNN/optimizer/inferenceเดิม;STFTที่ใช้งานจริงคือminute_scales N8hop2 ไม่ใช่legacydailyN16ที่ติดมากับtemplate
scalersfitTRAINvalidsupportเท่านั้น ไม่normalizeด้วยทั้งdataset;ไม่มีgapfillหรือgapcompression

210mainfits=140inner+56outer+14final,3seeds×early/refit=1,260networkruns;negativecontrol10networksเพิ่มต่างหาก
finalselectedepochs340/341/342:

| แบบ | ADVANC | KBANK |
|---|---|---|
| M1เดิม | 2/95/83 | 26/7/31 |
| BCE | 6/1/6 | 23/12/22 |
| width2 | 11/13/5 | 2/57/12 |
| weight decay.05 | 2/95/83 | 26/7/31 |
| dropout.40 | 2/52/11 | 26/7/22 |
| power-only | 2/1/9 | 7/29/1 |
| no-parity | 6/26/1 | 96/51/85 |

verificationPASS:70candidate-prefixscores,140innerfits,56outerfits,14finalmodels,10negativecontrols,fitwarnings0
ไม่มีverifiererratumใหม่ และไม่ได้แก้source/parameterหลังเห็นouterผล
testsรอบนี้ผ่าน95รายการ:V10ใหม่17,V9เดิม18,V8เดิม18,V8verification5,V7เดิม17,V4เดิม20
Python3.11.9 CIimports/Task1imports,CUDAdetection,compileall,documentationlinks/whitespace,gitdiffcheckตรวจตามขอบเขต
ไม่ได้รันfull-repositorysuite/GitHubCIจริง/cleaninstall/crosshardware;ไม่มีdependencyเปลี่ยนและไม่ได้เปิดPR
environment:torch2.11.0+cu128,numpy2.4.6,pandas3.0.6,sklearn1.9.1,joblib1.6.0,pyarrow23.0.1,RTX4050LaptopGPU
คำสั่งทำซ้ำและข้อกำหนดinputใน[README](README.md);งานวิจัยใน[RELATED_WORK_TH.md](RELATED_WORK_TH.md)
สูตรCB-Focalที่reuseและงานCui2019อ้างอิงใน[V7relatedwork](../preopen_spectrogram_v7/RELATED_WORK_TH.md)

## ขอบเขตไฟล์และ Git

เพิ่ม `src/task1/preopen_spectrogram_v10/` 12ไฟล์:
`__init__.py`,`config.json`,`data_audit.py`,`features.py`,`training.py`,`experiment.py`,`audit.py`,
`METHOD_TH.md`,`RELATED_WORK_TH.md`,`references.bib`,`README.md`,`RESULTS_TH.md`
เพิ่ม `tests/task1/preopen_spectrogram_v10/` 4ไฟล์:
`test_data_audit.py`,`test_features_training.py`,`test_negative_control.py`,`test_pipeline.py`
แก้เฉพาะสถานะบนสุดของrootREADMEและTask1README รวม18ไฟล์ในขอบเขตนี้
ไม่แก้V8/V9/raw/master/requirements/target/cutoff/split/metrics และคงworking-treechangesอื่นไว้
ไม่มีstage/commit/push/merge/PRหรือremotechange
generatedprivateignoredartifactsอยู่`result/task1/task1-preopen-spectrogram-v10-controlled-m1/`

## งานถัดไปที่เสนอ — ยังไม่เริ่ม

1. ยังไม่เลือกชุดส่ง:ขอexportprocedure/rawtimezoneหลักฐานจากผู้ส่งและreconcile17conflicts/วันจับคู่ไม่ได้ก่อนเพิ่มhistory
2. ถ้าศึกษาADVANCno-parityต่อ ให้ถือเป็นleanresearchcandidate ไม่อ้างว่าชนะV9fusionหรือทำนายคี่ดีขึ้นแล้ว
3. KBANKเก็บM1เดิมเป็นreference ไม่เพิ่มdropout/ลดwidthต่อโดยสมมติว่าจะช่วยเสมอ
4. ต้องกำหนดindependentconfirmation/forward-evaluationprotocolและขออนุมัติก่อนใช้ข้อมูลที่ยังไม่เคยตัดสินใจด้วย
5. ไม่เปิดsealedTestมาจูนเพื่อให้ถึง60%;ไม่มีหลักฐานรับรองว่าจะไปถึงเป้าหมายด้วยข้อมูลชุดนี้
