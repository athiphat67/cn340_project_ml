# ผล V7: ประยุกต์งานวิจัยกับ Spectrogram CNN — 21 ตุลาคม 2026

## ข้อสรุปสำหรับนำไปอัปเดตอาจารย์

ค้นและอ่านงานต้นฉบับ พร้อมนำแนวคิดมาสร้างและฝึก V7 เสร็จแล้ว แต่ **ยังไม่ถึง
Accuracy 60% และยังไม่พบการพัฒนาที่น่าเชื่อถือพอให้แทนโมเดลเดิม**
ADVANC เริ่มทายคี่ได้มากขึ้นเมื่อใช้ Class-Balanced Focal Loss แต่ผลเหนือการตอบคู่
ตลอดเพียง 3 วันจาก 400 วัน ส่วน KBANK ค่าเฉลี่ยสาม seed ยังตอบคู่ทุกวัน
ที่ threshold 0.5 ไม่ประกาศผู้ชนะจากคะแนนรอบนอกและไม่เลื่อนรุ่นเป็นโมเดลใช้งานจริง

เอกสารสำหรับอ้างอิง: [RELATED_WORK_TH.md](RELATED_WORK_TH.md)
และ [references.bib](references.bib) แยกสิ่งที่ paper ทดสอบจริงออกจากสิ่งที่เรา
ประยุกต์ ไม่มี paper ในชุดนี้พิสูจน์การทำนายคู่คี่ของ ADVANC/KBANK ก่อน 08:30

## ผลประเมินจริงบน Development เดิม

ทุกผู้สมัครทำนายครบ 400 วันต่อหุ้น วันที่ 2024-10-11 ถึง 2026-06-11
ค่าเฉลี่ย sigmoid จาก seed 340/341/342, threshold 0.5 ตรึงก่อนฝึก
ตารางนี้เป็น fixed-candidate comparisons ไม่ใช่การเลือกโมเดลจาก outer scores
และไม่ใช่ผลจาก Test อิสระที่ไม่เคยใช้พัฒนา

| วิธี | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| BCE control: daily10 เดิม | 53.00% | 53.00% |
| Frequency gates + BCE | 53.00% | 53.00% |
| Focal Loss, gamma 2 | 50.75% | 53.00% |
| Class-Balanced Focal, gamma 2 / beta 0.999 | 53.75% | 53.00% |
| ตอบคู่ตลอด: fixed reference | 53.00% | 53.00% |
| ทายเหมือนคู่คี่วันก่อน | 51.25% | 47.75% |
| Majority ที่ fit จากแต่ละ outer train | 53.00% | 45.00% |

ราคาจริงใน 400 วันเป็นคู่ 212 วัน / คี่ 188 วัน เหมือนกันทั้งสองหุ้น
ผล V5 hybrid10 ที่เคยรายงานคือ 53.50% / 53.75% ซึ่งใช้ข้อมูลรายนาทีเพิ่มเติม
จึงไม่ใช่ control ที่ input เหมือนกันกับ V7 รอบนี้ และรอบนี้ยังไม่แสดงว่าดีกว่า
แนวทางก่อนอย่างสม่ำเสมอ ไม่เลือกย้อนไปใช้คะแนนสูงสุดจากทุกรุ่น

| หุ้น / วิธี | Balanced Accuracy | ROC AUC | ทายคี่ /400 | ทายวันคี่ถูก /188 |
|---|---:|---:|---:|---:|
| ADVANC BCE | 50.00% | 0.4814 | 0 | 0 |
| ADVANC frequency gates | 50.00% | 0.4837 | 0 | 0 |
| ADVANC focal | 48.48% | 0.5169 | 49 | 20 |
| ADVANC class-balanced focal | 51.67% | 0.5291 | 61 | 32 |
| KBANK BCE | 50.00% | 0.4563 | 0 | 0 |
| KBANK frequency gates | 50.00% | 0.4566 | 0 | 0 |
| KBANK focal | 50.00% | 0.4665 | 0 | 0 |
| KBANK class-balanced focal | 50.00% | 0.4768 | 0 | 0 |

ADVANC class-balanced focal มี confusion matrix `[[183,29],[156,32]]`
เรียงแถว/คอลัมน์ Even,Odd ทายวันคี่ถูกเพิ่ม 32 วัน แต่เสียวันคู่ไป 29 วัน
จึงได้ถูก 215/400 เทียบ 212/400 ของการตอบคู่ตลอด ไม่ใช่แก้ปัญหาสำเร็จแล้ว
Odd recall ยังเพียง 17.02% ส่วน focal อย่างเดียวทายถูก 203/400
การทายคี่มากขึ้นจึงไม่เท่ากับเก่งขึ้นเสมอ

paired moving-block bootstrap: 10 sessions/block, 1,000 ครั้ง เทียบ BCE control:

| หุ้น / วิธี | ส่วนต่าง Accuracy (จุดเปอร์เซ็นต์) | ช่วง 95% |
|---|---:|---:|
| ADVANC frequency gates | 0.00 | [0.00, 0.00] |
| ADVANC focal | -2.25 | [-6.50, +1.01] |
| ADVANC class-balanced focal | +0.75 | [-2.75, +4.50] |
| KBANK ทั้งสามวิธี | 0.00 | [0.00, 0.00] |

ช่วงของ ADVANC class-balanced focal คร่อมศูนย์ จึงยังไม่เป็นหลักฐานชัดว่าดีกว่า
ช่วง [0,0] เกิดจากคำตอบคู่/คี่เหมือน control ทุกวัน ไม่ได้หมายความว่ารู้
Accuracy อนาคตแน่นอน ช่วงเหล่านี้ไม่แก้ multiple comparisons หรือการใช้
Development ซ้ำ แม้ KBANK ชนะ training-majority 45% ก็ยังไม่ชนะ fixed-even 53%

## การคัดเลือกรุ่นยังไม่ผ่านครบทุกช่วง

คงกติกา V4: เลือกจาก inner validation 2x60 วันเท่านั้น ต้อง recall ทั้งสองคลาส >0,
balanced accuracy >0.5 และ Accuracy สูงกว่า majority ที่ fit จาก inner train
แต่ละช่วง ไม่มีผู้ผ่านให้คืน None ไม่เติมโมเดลทายคลาสเดียวเป็น fallback

- ADVANC ผ่าน 3/4 training prefixes: เลือก CB-focal, focal, focal, None ตามลำดับ
- KBANK ผ่าน 1/4: None, None, BCE control, None
- ทั้งคู่มี `primary_accuracy=null`, `NO_FULL_COVERAGE_QUALIFIED_WORKFLOW`
- final inner search บน Development ทั้งหมดไม่มีผู้สมัครผ่านทั้งสองหุ้น
  จึงมี `final_candidate=null` เก็บทั้ง 8 models เป็น research-only

ไม่รายงานคะแนนเลือกเฉพาะสามช่วงที่ ADVANC ผ่าน หรือยกคะแนน inner เป็นผลสำเร็จ
final inner ของ ADVANC CB-focal มี Accuracy 53.33% เท่ากับ majority แม้
Balanced Accuracy 51.23% จึงยังไม่ผ่านเงื่อนไขที่ต้องชนะ baseline

## งานวิจัยถูกนำไปใช้ตรงไหน

รายละเอียดแหล่งต้นฉบับ DOI สูตร และข้อจำกัดอยู่ใน related work ที่ตรึงก่อนฝึก

1. Jia, Gao, Deng (2022): งานหุ้น Shanghai Composite ใช้ time-frequency/CNN
   ทำนายการเปลี่ยนราคาและวัด MAE เราทดลอง trainable frequency emphasis
   ด้วย positive gates สามย่าน ไม่อ้างว่าเป็นการทำซ้ำ filter bank/preweights เดิม
2. Lin et al. (ICCV 2017): binary Focal Loss ลด contribution ของตัวอย่างที่
   จำแนกง่าย ตรึง gamma 2 ไม่เพิ่ม RetinaNet หรือคัดลอก alpha 0.25 มาใช้เอง
3. Cui et al. (CVPR 2019): คำนวณน้ำหนักแปรผกผัน effective class counts
   จาก labels ของ training fit นั้นเท่านั้น normalize ผลรวมน้ำหนักให้เป็น 2
   แล้วประกอบกับ focal ไม่ใช้ validation labels คำนวณน้ำหนัก
4. Yao et al. (WWW 2019): ประกอบเหตุผลของ multi-resolution time-frequency
   ที่มีอยู่แล้ว ไม่อ้างว่า compact CNN ของเราคือ STFNet
5. Bailey et al. (2017): ประกอบวินัยควบคุมการเลือกผล backtest ไม่ได้คำนวณ PBO/CSCV

นี่เป็น controlled adaptations ไม่ใช่ replication ของ benchmarks ต้นฉบับ
หรือหลักฐานว่าคะแนน MAE/AP/sensor classification จะถ่ายทอดมาเป็น parity Accuracy
ไม่มีการเพิ่มผู้สมัคร ปรับ gamma/beta/threshold หรือเลือก seed หลังเห็น outer scores

## ข้อมูล ฟีเจอร์ และขั้นฝึกที่ใช้จริง

ใช้ SETSMART daily เดิม 2021-01-04 ถึง 2026-06-11 จำนวน 1,316 แถวต่อหุ้น
รับ 2,632/2,632 แถว ไม่มี quarantine หรือซ่อมราคา เหลือตัวอย่างหลัง warmup
1,197 วันต่อหุ้น: target dates 2021-07-02 ถึง 2026-06-11
Arrow กรองก่อน materialize เป็น pandas โดยไม่โหลดราคาตั้งแต่ Test boundary
2026-06-12 การ hash ไฟล์ทั้งก้อนไม่ใช่การเปิดราคา/ให้คะแนน Test

รอบนี้ใช้เฉพาะ daily ที่เคย admit แล้ว ไม่ใช้ MT5, S50, สอง ZIP ใหม่ หรือ
Yahoo ก่อน 2021 ไม่ถือว่าคำถาม timezone ของ V6 ที่ยังไม่มีคำตอบเป็นการอนุมัติ
ความขัดแย้งของข้อมูลเก่าที่ V6 พบยังไม่ได้รับการแก้ไข

target คง `floor(raw_official_close_in_baht) % 2`: คู่ 0 / คี่ 1
เช่น 150.25 คู่, 151.50 คี่, 506 คู่ ไม่หารด้วย tick size หรือปัดราคา
cutoff คง strictly before 08:30 Asia/Bangkok เป็น deadline โครงการ
ไม่ได้อ้างว่าเป็นเวลาเปิดตลาดจริง

ไม่เพิ่มจำนวนฟีเจอร์: ใช้ price10 เดิมทุกตัว และ final models เก็บครบ 10 ฟีเจอร์:

- `position_mod2_sin`, `position_mod2_cos`: ตำแหน่งราคาก่อนหน้าในคาบสองบาท
- `atr_baht_20`, `mean_abs_move20_baht`, `previous_range_baht`: ระดับความผันผวน
- `previous_move_baht`, `momentum5_atr20`: การเคลื่อนไหวก่อนหน้า
- `previous_close_location`: ตำแหน่ง close ภายในช่วง high-low ก่อนหน้า
- `boundary_up_atr20`, `boundary_down_atr20`: ระยะถึงขอบเปลี่ยน parity เทียบ ATR

สูตรรายช่องอยู่ใน artifact `feature_dictionary.csv` ทั้งหมดใช้ข้อมูลที่รู้แล้ว
ก่อน cutoff ไม่มี raw numerical bypass เข้า CNN

ขั้นตอนคงเดิม: 60 completed-session signals → train-only median imputation /
constant-correlation filtering / Standard scaling → Hann STFT 16/hop4 และ
8/hop2 → log power กับ signed asinh real/imaginary channels → train-only image
normalization → compact shared CNN → sigmoid score
หน่วยความถี่คือ cycles/trading-session ไม่ใช่ Hz หรือ minute frequency
ภาพสอง scale ถูกแยก crop ก่อน convolution จึงไม่ให้ padding/รอยต่อเข้าตัวกรอง

gates ใช้ `3*softmax(a)`, เริ่ม [1,1,1], ย่านต่ำกว่า 0.125, 0.125..<0.25,
0.25..0.5 cycles/session ร่วมกันทั้งสอง scale ใช้ train gradients เท่านั้น
final networks มี 1,281 parameters; gated มี 1,284 ไม่ตีความ gates เป็น
causal feature importance เพราะ CNN อาจชดเชยน้ำหนักกันได้

outer expanding 4x100 วัน, inner 2x60, gap 1 session, early tail 15% (อย่างน้อย 60)
fit preprocessing ของ early training แยกจาก early tail; เลือก epochs ด้วย
unweighted BCE เหมือนกันทุกวิธี แล้วฝึกใหม่จาก seed บน training prefix เต็ม
AdamW lr 0.001 / weight decay 0.02 / dropout 0.25 / batch 256 / max 100 epochs
และ optimizer/stop settings อื่นคงจาก config เดิม
Focal sigmoid outputs ไม่ถือว่า calibrated probabilities โดยอัตโนมัติ

สัดส่วน Train ไม่ได้เป็น long-tail รุนแรง: final ADVANC คู่642/คี่555,
KBANK คู่607/คี่590 น้ำหนัก CB [Even,Odd] เท่ากับ [0.94684,1.05316] และ
[0.98963,1.01037] ตามลำดับ การเพิ่ม class weighting จึงไม่ใช่ยารับประกันแก้ all-even

ผล individual seeds ไม่เหมือน ensemble: KBANK seed340 มีคำตอบคี่ แต่ Accuracy
เพียง 46.75–49.00% ตามวิธี ส่วน seed341/342 ตอบคู่ตลอด การเฉลี่ยสาม seed จึง
ยังได้ all-even ที่ threshold เดิม ไม่เลือก seed340 เพื่อให้ดูว่ามีคำตอบสองคลาส
เช่นเดียวกันไม่เลือก ADVANC focal seed340 ที่ได้ 55% แทน ensemble ที่ลงทะเบียนไว้

## Verification และขอบเขตไฟล์

artifact: `result/task1/task1-preopen-spectrogram-v7-research-loss/`
ดู config และคำสั่งทำซ้ำใน [README.md](README.md)

- tests ผ่าน 207 ข้อ: V7 ใหม่17, V6 15, V5 19, V4 20, spectrogram V3 19,
  spectrogram V2 17, spectrogram V1 16, CNNv2 18, CNN 20, preopen_v3 46
- CPU regression: BCE states, curves, epochs ตรง historical runtime ทุกค่า
- control จริงเทียบ V5 daily10 ครบ800 stock-days ต่าง probability สูงสุด
  `5.551115123125783e-17` ผ่าน tolerance `1e-15`
- verification PASS: คำนวณ38 metric rows ใหม่จาก15,200 predictions,
  ตรวจ40 candidate searches /80 inner fits /32 outer fits และ chronology
- ตรวจ training-only class weights, scaler reconstruction และ label-free inference
  ของ final models ทั้ง8; source/config/literature/tests ตรึง73 hashes;
  immutable input/bundle hashes ผ่าน; recorded fit warnings 0
- tiny32-example diagnostics ทั้ง8ผ่าน finite gradients/parameter updates และจำ
  training examples ได้100% เป็น sanity check ไม่ใช่ Accuracy พยากรณ์
- ตรวจ actual fold dates ซ้ำ; ตรวจ V4/V5/V6 source hashes เดิม60/61/65รายการ
  ไม่เปลี่ยน และ bundle V4/V5 ยังตรงเดิม
- Python3.11.9, CI imports, `compileall -q src`, `pip check`, `git diff --check`
  ผ่าน พร้อมตรวจ JSON, BibTeX braces, whitespace และ local Markdown links
- ไม่ได้รัน GitHub CI จริง, full-repository/Task2/Task3 tests หรือ cross-OS
  ไม่ติดตั้ง clean environment ใหม่เพราะไม่มี dependency เปลี่ยน

เพิ่ม11ไฟล์ใน `src/task1/preopen_spectrogram_v7/`: `__init__.py`, `config.json`,
`losses.py`, `model.py`, `training.py`, `experiment.py`, `audit.py`,
`RELATED_WORK_TH.md`, `references.bib`, `README.md`, `RESULTS_TH.md`
เพิ่ม3ไฟล์ใน `tests/task1/preopen_spectrogram_v7/`: `test_losses_model.py`,
`test_training.py`, `test_pipeline.py` ไม่แก้ shared target/schema/metrics/dependencies
หรือไฟล์เดิมที่ผู้ใช้แก้ค้างไว้ ผลฝึก/น้ำหนัก/curves อยู่ใน ignored artifacts
README/รายงานผลเป็นเอกสารหลังรัน ไม่แก้ source/literature ที่ตรึงก่อนฝึก

ไม่มี commit, push, merge, PR, remote change, package install, raw overwrite
หรือ model promotion

## ข้อจำกัดและขั้นถัดไปที่เสนอ

Development ชุดนี้ใช้พัฒนาหลายรุ่นแล้ว ไม่ใช่ independent confirmation
prior EOD18:00 availability ยังเป็นสมมติฐาน ไม่ใช่หลักฐานเวลาประกาศย้อนหลัง
corporate actions ยังไม่ได้ตรวจอิสระครบ legacy audit เก่าเคยเห็น sealed metadata
จึงไม่อ้างว่าไม่มีใครเคยเห็นข้อมูลเลย รอบ V7 นี้ไม่โหลด/ให้คะแนนราคา Test
การ normalize หรือแปลงเป็นภาพไม่สร้าง predictive information ขึ้นมาเอง

ข้อเสนอถัดไปคือยืนยัน provenance/timezone ของ MT5 แล้วลงทะเบียนทดลองภาพจาก
valid minute windows ของวันก่อนหน้า โดยยังประเมินครบทุกวันและไม่เติมราคาให้
สัญญาณดูต่อเนื่อง ต้องได้รับคำตอบเรื่องข้อมูล/สมมติฐานก่อนเริ่ม ไม่ขยาย grid
loss หรือวนเลือกผลสูงสุดจาก400วันเดิมเพื่อไล่60% รอบใหม่นี้ยังไม่ได้เริ่ม
