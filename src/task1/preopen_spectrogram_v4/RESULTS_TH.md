# ผลทดลอง Spectrogram CNN V4 — 2026-10-18

การทดลองที่ตรึงไว้และการตรวจ artifact จบครบ สถานะ verification PASS
แต่ **ยังไม่ถึง Accuracy60% และยังไม่มี qualified workflow ครบ400วันสำหรับทั้งสองหุ้น**
ไม่แนะนำให้เลื่อนโมเดลนี้เป็นรุ่นใช้งานจริงหรือแทนที่รุ่นเดิม

## สิ่งที่เปลี่ยนและผลหลัก

ลดขนาด CNN จาก2769เหลือ1281พารามิเตอร์ต่อ network พร้อมอ่านตำแหน่งเวลาและ
ความถี่แบบ3x3และเฟรมล่าสุด ทดลอง STFT16, STFT8 และสองสเกลที่ใช้ encoder ร่วมกัน
เพิ่มเกณฑ์ INNER validation ตามที่ผู้ใช้อนุมัติ ไม่เปลี่ยนนิยามคู่คี่หรือ threshold
ดูรายละเอียดใน [README.md](README.md) และ [config.json](config.json)

ประเมินผู้สมัครทุกตัวครบ400วันต่อหุ้น ตั้งแต่2024-10-11ถึง2026-06-11
ทุกตัวใช้ price10, Standard normalization, extended history,60-session inputs,
Hann, combined power/real/imaginary images, seeds340/341/342เฉลี่ย probability
ไม่มี raw numerical bypass และไม่ตัดวันที่ทายยากออก

| ผู้สมัครที่ตรึงไว้ | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| control_N16 เดิม | 53.00% | 47.50% |
| compact_N16 | 51.50% | 53.00% |
| compact_N8 | 52.75% | 53.00% |
| compact_multiscale | 53.75% | 52.25% |
| previous_v2 adaptive เดิม | 51.25% | 50.50% |
| previous_v3 selected เดิม | 53.00% | 47.25% |
| majority จาก extended training ของแต่ละfold | 53.00% | 47.00% |
| ทายเหมือน integer parity วันก่อน | 51.25% | 47.75% |

ตารางนี้เป็นผล fixed-candidate/descriptive comparisons ไม่ใช่การเลือกแถวที่มี
outer Accuracy สูงสุดเป็นผู้ชนะ ผลหลัก `selected` ตามกติกาใหม่ไม่มีคะแนนรวม:
ทั้ง ADVANC และ KBANK มีผู้ผ่าน INNER เพียง3จาก4outer training prefixes
จึงระบุ `NO_FULL_COVERAGE_QUALIFIED_WORKFLOW`, `primary_accuracy=null`
ไม่ได้รายงาน Accuracyเฉพาะ300วันที่มีผู้ผ่านหรือเติมตัวตอบคลาสเดียวเป็นผู้ชนะสำรอง

| Outer fold / วันประเมิน | ADVANC เลือกจาก INNER | KBANK เลือกจาก INNER |
|---|---|---|
| 0: 2024-10-11..2025-03-10 | compact_multiscale | compact_N16 |
| 1: 2025-03-11..2025-08-13 | compact_multiscale | compact_N16 |
| 2: 2025-08-14..2026-01-09 | ไม่มีตัวผ่าน | ไม่มีตัวผ่าน |
| 3: 2026-01-12..2026-06-11 | compact_N8 | control_N16 |

เกณฑ์ดู combined INNER OOF120วัน: recallทั้งสองคลาส>0, balanced accuracy>50%,
Accuracyชนะmajorityที่ fitจากtrainingของแต่ละinner fold แล้วจัดอันดับเฉพาะตัวผ่าน
ตัวอย่าง KBANK compact_N8ในprefix outer2ได้ INNER62.50% แต่ยังไม่ผ่านเพราะ
ทายคู่ทั้งหมดและไม่รู้จักวันคี่ คะแนนนี้ไม่ใช่ outer Accuracyหรือผลสำเร็จตามเป้า60%

## ยังเอนตอบคู่มากหรือไม่

ทั้งสองหุ้นมีจริงคู่212วันและจริงคี่188วัน ดังนั้นการตอบคู่ตลอดได้53%ในชุดนี้
ตัวเลขนี้เป็น fixed-constant reference ไม่ใช่การเลือกคลาสจากouterแล้วนำไป deploy
Training-majority KBANKได้47%เพราะtrainingของfoldนั้นมีOddมากกว่า
จึงต้องไม่เห็นการขยับจาก47%เป็น53%แล้วสรุปว่าจำแนกได้ดีขึ้นทันที

| หุ้น / ผู้สมัคร | Balanced accuracy | AUC | จำนวนทายคี่ /400 | ทายวันคี่ถูก /188 |
|---|---:|---:|---:|---:|
| ADVANC control_N16 | 50.000% | 0.4925 | 0 | 0 |
| ADVANC compact_N16 | 48.886% | 0.5095 | 26 | 10 |
| ADVANC compact_N8 | 50.035% | 0.5104 | 19 | 9 |
| ADVANC compact_multiscale | 51.039% | 0.4989 | 19 | 11 |
| KBANK control_N16 | 47.461% | 0.4737 | 198 | 88 |
| KBANK compact_N16 | 50.391% | 0.4664 | 26 | 13 |
| KBANK compact_N8 | 50.000% | 0.4449 | 0 | 0 |
| KBANK compact_multiscale | 49.292% | 0.4445 | 3 | 0 |

ADVANC compact_multiscaleทายถูก215/400 เพิ่มเพียง3วันจากตอบคู่ตลอด
confusion matrix `[[204,8],[177,11]]`, recallคี่5.85%, recallคู่96.23%
paired block-bootstrap95% intervalของส่วนต่างเทียบcontrol/majorityคือ
[-0.50,+2.75]จุดเปอร์เซ็นต์ ครอบคลุมศูนย์ จึงยังไม่ยืนยัน improvement

KBANK compact_N16ทายถูก212/400 เท่ากับตอบคู่ตลอด แม้มีคำตอบคี่บ้าง:
confusion matrix `[[199,13],[175,13]]`, recallคี่6.91%, recallคู่93.87%
compact_N8ได้53%จากตอบคู่ทุกวันจริง ส่วนmultiscaleทายคี่3วันแต่ผิดทั้งหมด
จึงยังแก้ปัญหาการเอนคลาสและความสามารถจำแนกที่ต่ำไม่ได้อย่างน่าเชื่อถือ
ส่วนต่าง compact_N16-control +5.50จุด มี95% interval[-0.25,+12.25]
และเทียบ previous_v3 +5.75จุด มีinterval[-0.25,+12.25] ต่างครอบคลุมศูนย์
ใช้ paired moving-block bootstrap10วัน,1000draws,seed340
ช่วงเหล่านี้ไม่แก้ multiple comparisons หรือทำ Developmentที่ใช้ซ้ำให้เป็น Testใหม่

## ระบบฝึกเรียนรู้ได้จริงหรือไม่

Gradientและparameter-update checksผ่านทั้ง control_N16และcompact_multiscale
ของ ADVANC/KBANK แต่ละกรณีใช้32ตัวอย่างแรกแบบเลือก16ต่อคลาสจากfirst outer
TRAINING prefixเท่านั้น จัดเรียงวันที่แล้ว fit preprocessingเฉพาะตัวอย่างนั้น

ทั้ง4กรณีจำข้อมูลฝึกขนาดเล็กได้100%; final training lossประมาณ8.32e-7ถึง4.25e-6
นี่เป็นการตรวจ optimizer/gradientและcapacityในเงื่อนไขนี้ **ไม่ใช่ Accuracyทำนายหุ้น**
ใช้1000epochs,lr0.01,dropout0,weight decay0เพื่อdiagnosticเท่านั้น
การฝึกหลักยังใช้hyperparametersและearly stoppingเดิม ไม่ใช้ค่าdiagnosticเหล่านี้
ผลนี้ไม่พิสูจน์ว่าการตั้งค่าฝึกหลักเหมาะสมที่สุดหรือมีสัญญาณgeneralizeเพียงพอ

## โมเดลที่บันทึกไว้

Final Development inner searchเลือก ADVANC compact_multiscale (inner55.00%)
และ KBANK control_N16 (inner51.6667%) คะแนนนี้ไม่ใช่คะแนนอิสระของน้ำหนักfinal
และไม่ได้ลบข้อจำกัดว่ากระบวนการผ่านเพียง3/4outer prefixes
เก็บfinal research modelsทั้ง4ผู้สมัครต่อหุ้น ไม่กำหนดตัวที่ไม่ผ่านเป็นlive winner

ทุกfinal modelใช้2260ตัวอย่างต่อหุ้นและเก็บ10ฟีเจอร์จริงหลังtrain-only filtering
ข้อมูลตัวอย่าง2017-02-17..2026-06-11;60วันคือinput lookback ไม่ใช่จำนวนtraining rows
ภาพsingle N16คือ30x9x12, N8คือ30x5x27, multiscale packingคือ30x9x39
จำนวน30คือ3Fourier componentsจาก10ฟีเจอร์ ไม่ใช่30underlying features

| Final research model | ADVANC selected epochs 340/341/342 | KBANK selected epochs 340/341/342 |
|---|---|---|
| control_N16 | 3/2/2 | 1/1/4 |
| compact_N16 | 3/1/1 | 1/1/1 |
| compact_N8 | 6/18/7 | 1/1/1 |
| compact_multiscale | 3/7/6 | 1/1/1 |

ค่าepoch1เป็นepochที่early stoppingเลือกได้ แม้รันเพื่อตรวจvalidationหลายepoch
ไม่ใช่หลักฐานโดยตัวมันเองว่าควรเพิ่มepochs การเปลี่ยนwidthและreadoutพร้อมกัน
เทียบcontrolเป็นpipeline comparison ไม่ใช่การแยกสาเหตุเชิงcausal
หลายสเกลใช้encoderร่วมและเฉลี่ยembeddings ไม่มีพารามิเตอร์เพิ่มจากsingle compact

## การตรวจสอบและการทำต่อจาก checkpoint

Artifact path: `result/task1/task1-preopen-spectrogram-v4/`
มีregistration,cleaning/feature quality,feature dictionary,sanity reports,
inner predictions/loss curves,outer checkpoints,worker bundles,final research bundle,
predictions.csv,summary.csv,manifest.json และverification.jsonสถานะPASS

- หลังผู้ใช้หยุดเพราะtoken ได้หยุดเฉพาะworkersที่เริ่มเอง แล้วใช้`--resume`
  กลับมาทำต่อโดยsource/config/input/environmentตรงregistrationเดิม
- รันtestsซ้ำครบ156รายการผ่าน: V4ใหม่20, V3spectrogram19, V2spectrogram17,
  V1spectrogram16,CNN20,CNNv2 18,preopen_v3 46
- Artifact verificationคำนวณmetrics40แถวจากpredictions16000แถวใหม่
  ตรวจ40candidate evaluations,80inner fits,chronology/early-stop/eligibility,
  recorded fit warnings0,source/config/evidence hashes60รายการ,raw/model hashes,
  ทั้ง8final model transform reconstructionsและlabel-free inference smoke
- control_N16 probabilityตรงกับV3 N16_originalครบ800stock-days
  ต่างสูงสุด5.551115123125783e-17 อยู่ในtolerance1e-15
- `gpu_repeatability.json` PASS: ฝึก ADVANC outer1/compact_multiscaleซ้ำแบบserial
  ทั้ง2inner fits/3seeds เทียบกับtrialที่ทำต่อหลังresumeแบบparallel
  probability120แถว,curves,epochs,diagnosticsและeligibilityตรงกันทั้งหมด
  ไม่ได้เทียบน้ำหนักinnerเพราะไม่ได้เก็บไว้
- source/evidenceของรุ่นV1/V2/V3เดิมตรวจhashผ่านรวม108รายการ ไม่แก้โค้ดรุ่นเดิม
- Python3.11.9,CI imports,compileall src,pip check,git diff --checkผ่าน
  ไม่มีdependencyใหม่ จึงไม่ได้ติดตั้งclean environmentใหม่
  ไม่ได้รันGitHub CIจริง,full-repository/Task2/Task3 testsหรือทดสอบข้ามOS

ไฟล์งานV4ที่เพิ่มภายใต้ขอบเขตเดิมมี10ไฟล์ใน `src/task1/preopen_spectrogram_v4/`:
__init__.py,config.json,features.py,model.py,training.py,diagnostics.py,experiment.py,
audit.py,README.md,RESULTS_TH.md และ4ไฟล์ใน `tests/task1/preopen_spectrogram_v4/`:
test_features.py,test_model.py,test_training.py,test_pipeline.py
รอบresumeนี้ไม่แก้source/configที่ตรึงไว้ อัปเดตเฉพาะรายงานRESULTS_TH.md
ไม่มีcommit/push/merge/PR,ติดตั้งซอฟต์แวร์,เปลี่ยนremoteหรือลบงานเดิม

## ข้อจำกัดและข้อเสนอถัดไป

ยังใช้ `floor(raw official close)%2`,even0/odd1 ก่อน08:30 Asia/Bangkok
ไม่เพิ่มvolume/context/intraday,ไม่บังคับสัดส่วนคำตอบ,ไม่เลื่อนthreshold0.5หรือเลือกseed
ย้อนหลัง และไม่เปิด/ให้คะแนน Testตั้งแต่2026-06-12
การhashทั้งไฟล์ไม่ใช่การmaterializeราคาTest

Developmentนี้ใช้วิจัยหลายรอบแล้ว การออกแบบV4ได้รับอิทธิพลจากผลรุ่นก่อน
จึงไม่อ้างเป็นindependent confirmation แม้จะไม่ใช้outerfeedbackระหว่างรันV4
ข้อมูลEOD18:00ยังเป็นสมมติฐานเวลาเผยแพร่,calendarก่อน2021เป็นprovider-inferred,
corporate actionsยังไม่ตรวจอิสระ และlegacy auditเคยเห็นsealed-period metadata
จึงไม่อ้างว่าไม่เคยมีเครื่องมือหรือบุคคลเห็นค่าช่วงsealedเลย

ข้อสรุปคือแก้การรายงาน/การคัดเลือกที่อาจยกconstant classifierเป็นผู้ชนะได้แล้ว
และบางผู้สมัครตอบทั้งสองคลาส แต่ยังไม่พบความสามารถทำนายที่เชื่อถือได้หรือถึง60%
ข้อเสนอถัดไปคือauditข้อมูล/สัญญาณก่อนเพิ่มสถาปัตยกรรม: ตรวจแหล่งข้อมูลintraday
ของADVANC/KBANKในวันก่อน,coverage,missing/duplicates,session completenessและ
เวลาที่รู้ข้อมูลได้จริง แล้วจึงตัดสินใจว่าจะสกัดฟีเจอร์ใด ไม่รับข้อมูลเข้าโมเดลล่วงหน้า
งานรอบใหม่และindependent evaluationต้องขออนุมัติแยก ยังไม่ได้เริ่มขั้นถัดไป
