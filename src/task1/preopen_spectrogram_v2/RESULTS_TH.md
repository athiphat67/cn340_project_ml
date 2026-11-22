# ผลการทดลอง Spectrogram CNN v2 — 2026-10-18

## ข้อสรุป

ยังไม่ถึงเป้าหมาย Accuracy60% ทั้งสองหุ้น และยังยืนยันไม่ได้ว่าโมเดลเก่งขึ้นจริง
จึงไม่แทนที่โมเดลเดิมหรือเปิดใช้งานจริง ผลนี้เป็นผลวิจัยบน Development ที่เคยใช้
ทดลองหลายเวอร์ชันแล้ว ไม่ใช่ผลจาก Test อิสระ

| หุ้น | v1 เดิม | v2 adaptive หลัก | เปลี่ยนแปลง | Balanced Accuracy | ROC AUC |
| --- | ---: | ---: | ---: | ---: | ---: |
| ADVANC | 53.00% | 51.25% (205/400) | −1.75 จุดเปอร์เซ็นต์ | 49.01% | 0.4944 |
| KBANK | 47.00% | 50.50% (202/400) | +3.50 จุดเปอร์เซ็นต์ | 48.97% | 0.4844 |

ช่วงความไม่แน่นอน95% ของผลต่างเทียบ v1 จาก paired moving-block bootstrap
(บล็อก10วัน,1,000ครั้ง,seed340): ADVANC −6.25 ถึง +1.76 จุดเปอร์เซ็นต์;
KBANK −1.01 ถึง +8.75 จุดเปอร์เซ็นต์ ทั้งสองช่วงคร่อมศูนย์ จึงยังไม่มีหลักฐานชัด
ของการปรับปรุง ช่วงดังกล่าวก็ไม่ได้แก้ปัญหาการใช้ Development ซ้ำให้กลายเป็น
การยืนยันผลบนข้อมูลใหม่

โมเดลหลักยังเอนมาทำนายคู่: ADVANC ทายคี่12.75% และ KBANK24.50% ขณะที่
คำตอบจริงคี่47% ทั้งสองหุ้น ประกอบกับ Balanced Accuracy และ AUC ใกล้0.5
จึงยังไม่แสดงความสามารถแยกคลาสที่น่าเชื่อถือ การเพิ่มฟีเจอร์/normalize/แปลงภาพ
ไม่ได้รับประกันว่าจะสร้างสัญญาณทำนายที่ข้อมูลเดิมไม่มี

## นิยามและข้อมูลที่ใช้

ยังใช้ `floor(raw closing price in baht) % 2`: คู่=0 คี่=1 เช่น150.25→คู่,
151.75→คี่,500→คู่,506→คู่ ไม่หารด้วย tick size และไม่ปัดเป็นจำนวนเต็มใกล้ที่สุด
ทำนายก่อน08:30 Asia/Bangkok ตาม deadline ของโครงการ ไม่ใช่คำกล่าวอ้างเวลาเปิด
ตลาดจริง ใช้ข้อมูลที่รู้ได้ก่อนวันทำนายเท่านั้น

ข้อมูลดิบก่อน2026-06-12 มี2,379แถวต่อหุ้น สร้างสองชุดประวัติแยกกัน:

- recent: SETSMART ตั้งแต่2021-01-04 เหลือตัวอย่าง1,197วันต่อหุ้น
- extended: Yahoo ตั้งแต่2016-08-25 ต่อด้วย SETSMART เหลือ2,260วันต่อหุ้น

ประเมินย้อนหลังวันเดียวกัน400วันต่อหุ้น ระหว่าง2024-10-11–2026-06-11
แบ่งสี่ช่วง100วันตามเวลา gap1 แต่ละช่วงเลือกโมเดลด้วย inner validation ของ
ชุดฝึกตัวเอง ไม่ใช่เลือกจากคะแนนรอบนอก การทำนายเป็น one-day-ahead:
ฟีเจอร์อัปเดตจากข้อมูลที่รู้ได้ก่อนแต่ละวัน ไม่ใช่ทำนาย100วันทั้งหมดก่อนวันแรก
แม้จะคำนวณย้อนหลังเป็น batch เพื่อความเร็ว

การทดลองนี้ไม่ได้โหลดแถวราคาหรือคำนวณคะแนน Test ตั้งแต่2026-06-12
ตัวโหลดใช้ Arrow predicate ก่อนสร้างตารางราคา ส่วน checksum อ่านไบต์ของไฟล์
ต้นฉบับทั้งไฟล์ ตามรายละเอียดและข้อจำกัดใน [README.md](README.md)

## ผลของการปรับทีละขั้น

ทุกแถวต่อไปนี้ใช้วันประเมิน400วันเดียวกัน ไม่ใช่คะแนน inner ที่ใช้ค้นหา

| ขั้น/วิธี | ADVANC | KBANK |
| --- | ---: | ---: |
| round1: เลือกภาพ/หน้าต่าง/ความละเอียด/ประวัติ | 51.00% | 46.25% |
| round2: คัดฟีเจอร์8–12ตัว + Standard/Robust | 49.75% | 50.25% |
| round3: จูน learning rate/width/dropout/weight decay | 49.75% | 49.75% |
| round4: เพิ่ม/ตัดฟีเจอร์ทีละตัว = adaptive หลัก | 51.25% | 50.50% |
| phase: เลือกเฉพาะภาพที่มีส่วนจริง/จินตภาพ | 51.25% | 50.50% |
| power: เลือกเฉพาะภาพกำลังสัญญาณ | 53.00% | 47.00% |
| majority จาก recent training | 53.00% | 45.00% |
| majority จาก extended training | 53.00% | 47.00% |
| คู่คี่ของราคาปิดวันก่อน | 51.25% | 47.75% |
| scenario baseline จากการเปลี่ยนราคาในอดีต | 49.25% | 47.00% |
| conditional baseline จากคู่คี่ในอดีต | 48.25% | 50.25% |

KBANK ดีขึ้นในขั้นคัดฟีเจอร์และ scaler แต่ ADVANC กลับลดลง ขั้นดังกล่าวเปลี่ยน
ฟีเจอร์และ scaler ร่วมกัน จึงไม่สามารถระบุว่า normalization เพียงอย่างเดียวเป็น
สาเหตุของผลต่าง คะแนน inner ที่ดีที่สุดไม่ลดลงตามกติกาเก็บตัวเดิมไว้ แต่คะแนน
รอบนอกไม่จำเป็นต้องดีขึ้นเมื่อเพิ่มการค้นหา ดังที่เห็นใน round3 ของ KBANK

ผลแยก seed ของ adaptive (ไม่เลือก seed ย้อนหลัง): ADVANC50.75/51.25/53.50%;
KBANK54.00/54.25/49.00% สำหรับ seed340/341/342 ตามลำดับ ผลหลักเฉลี่ย
probability ของทั้งสาม seed ก่อนตัดสินที่0.5 ไม่ใช่เลือก seed ที่ได้คะแนนสูงสุด

## ชุดควบคุมการแปลงภาพ

ตรึง price10,Standard,lookback60,Hann16/hop4 และค่าฝึก default
เปรียบเทียบภาพโดยไม่เลือกผู้ชนะจากคะแนนรอบนอกนี้

| ประวัติ/ภาพ | ADVANC | KBANK |
| --- | ---: | ---: |
| recent / power | 53.00% | 47.00% |
| recent / complex | 51.50% | 48.75% |
| recent / combined | 53.00% | 51.75% |
| extended / power | 52.25% | 46.00% |
| extended / complex | 50.75% | 47.00% |
| extended / combined | 53.00% | 47.50% |

ผลต่างไม่สม่ำเสมอ ยังสรุปไม่ได้ว่าการเก็บเฟสช่วยทุกกรณี ตัวควบคุมนี้ตรึง
ฟีเจอร์และค่าฝึก แต่จำนวนช่องภาพทำให้จำนวนพารามิเตอร์ชั้นแรกต่างกันด้วย
จึงเป็นการเปรียบเทียบ pipeline ไม่ใช่การแยก causal effect ของเฟสโดยคุม
จำนวนพารามิเตอร์ให้เท่ากัน ไม่เปลี่ยน primary เป็นแถวที่ดูดีที่สุดในตารางนี้

## ความเสถียรข้ามช่วงเวลา

| ช่วงวันประเมิน (100วันต่อช่วง) | ADVANC adaptive | KBANK adaptive |
| --- | ---: | ---: |
| 2024-10-11–2025-03-10 | 49.00% | 53.00% |
| 2025-03-11–2025-08-13 | 47.00% | 47.00% |
| 2025-08-14–2026-01-09 | 55.00% | 49.00% |
| 2026-01-12–2026-06-11 | 54.00% | 53.00% |

บางตัวเลือกเคยได้ inner60–64.17% ระหว่างค้นหา แต่ไม่ใช่คะแนนส่งมอบและ
ไม่ใช้เป็นหลักฐานว่าบรรลุเป้าหมาย60% หลังค้นหาชุดสุดท้ายบน Development ทั้งหมด
inner ที่ดีที่สุดคือ ADVANC55.00% และ KBANK57.50% ซึ่งก็ไม่ใช่คะแนนของ
โมเดลสุดท้ายบนข้อมูลใหม่เช่นกัน

## โมเดลวิจัยที่บันทึกไว้

บันทึกน้ำหนักที่ฝึกใหม่บน Development ทั้งหมดหลังเลือกด้วย inner ของชุดนั้น
ไม่ได้นำโมเดลสุดท้ายนี้ย้อนกลับไปทายช่วงก่อนหน้าที่มันเห็นคำตอบแล้ว
ดังนั้น Accuracy ด้านบนวัด **กระบวนการเลือกและฝึกแบบเดินหน้า** ไม่ใช่ยืนยัน
accuracy ของน้ำหนักสุดท้ายด้วยข้อมูลอิสระ

| หุ้น/ชุด | ฟีเจอร์ที่คงไว้ | ภาพ | scaler/หน้าต่าง | epoch340/341/342 | พารามิเตอร์ต่อเครือข่าย |
| --- | ---: | --- | --- | --- | ---: |
| ADVANC adaptive = phase | 11 | complex22×9×12 | Robust/Hann16 hop4 | 2/5/6 | 2,193 |
| KBANK adaptive | 10 | power10×9×12 | Robust/rectangular16 hop4 | 1/3/1 | 1,329 |
| KBANK phase | 8 | combined24×9×12 | Robust/rectangular16 hop4 | 1/1/16 | 2,337 |

ทั้งหมดใช้ extended2,260ตัวอย่างต่อหุ้นและ lookback60, width8, kernel3,
weight decay0.02 KBANK adaptive ใช้ dropout0.10; อีกสองชุด0.25
learning rate0.001 ยกเว้น KBANK phase0.0003 จำนวนช่องภาพ22หรือ24ไม่ใช่
จำนวนฟีเจอร์หุ้นใหม่: complexใช้สองส่วนต่อฟีเจอร์ และ combinedใช้สามส่วน

ADVANC11ตัว:
`position_mod2_sin`, `position_mod2_cos`, `atr_baht_20`,
`previous_move_baht`, `conditional_odd_probability60`,
`empirical_odd_probability60`, `odd_balance20`, `parity_switch20`,
`boundary_up_atr20`, `boundary_down_atr20`, `previous_range_baht`

KBANK adaptive10ตัว:
`position_mod2_sin`, `position_mod2_cos`, `atr_baht_20`,
`previous_move_baht`, `previous_close_location`, `momentum5_atr20`,
`mean_abs_move20_baht`, `previous_range_baht`, `boundary_up_atr20`,
`boundary_down_atr20`

KBANK phase8ตัวคือแปดตัวแรกของรายการ ADVANC ด้านบน
รายละเอียดสูตรและเหตุผลอยู่ใน `feature_dictionary.csv` ของผลทดลอง
ฟีเจอร์ใหม่ conditional ใช้เฉพาะ transition ที่จบแล้วก่อนวันทำนาย พร้อม
Beta smoothing และ fallback ที่ระบุใน configuration ไม่ใช้คำตอบของวันทำนาย

## การตรวจสอบ

- Python3.11.9,PyTorch2.11.0+cu128,RTX4050; ไม่เพิ่ม dependency
- ชุดทดสอบใหม่17ข้อผ่านครบในคำสั่งเดียว และ regression เดิม100ข้อผ่าน
  (spectrogram v1=16,CNN=20,CNN v2=18,preopen v3=46) รวม117ข้อ
- ตรวจ current/future price mutation,volume independence,train-only scaling,
  unique-session fitting,STFT เทียบ PyTorch,ช่องภาพ/เครื่องหมาย,ค่าน้ำหนัก
  power control เทียบ v1 แบบตรงกัน,และ prediction ที่ไม่มี target label
- สัญญาณจำลองที่ต่างกันเฉพาะเครื่องหมาย: power แยกไม่ได้ แต่ complex CNN
  เรียนรู้แยกได้ การตรวจนี้เป็น sanity check ไม่ใช่ Accuracy หุ้น
- ตรวจ resume จริง: เก็บผลทำนาย ADVANC ทั้งสี่ช่วงและใช้57 inner trials
  จาก checkpoint ภายใต้ source/config/environment เดิม แล้วรันส่วนที่เหลือต่อ
- คำนวณ trial58–97 ของ final ADVANC ซ้ำอิสระบน GPU จำนวน40ตัวเลือก:
  probability,learning curves,epochs,diagnostics และการเลือกตรงกันทุกค่า
  รวมทั้ง checksum ของ JSON ทั้งไฟล์ ไม่ได้อ้างว่าเทียบ inner weights ที่ไม่ได้บันทึก
- ตรวจ artifact ผ่าน: คำนวณ metric50แถวซ้ำจาก prediction20,000แถว
  (รวมทุกวิธีควบคุม ไม่ใช่20,000วัน),ตรวจ inner842ครั้งและ inner fits1,684ครั้ง,
  ลำดับเวลาและ epoch ที่เลือก,source hashes35ไฟล์,ข้อมูลและ model checksums,
  paired intervals และสร้างตัวแปลงภาพจาก training ใหม่ให้ตรงกับของที่บันทึกไว้
- inner fit warnings0 ไม่มีการข้าม trial ที่ฝึกไม่สำเร็จ
- โหลดโมเดลทั้งสี่รายการและทำนายโดยไม่มี label ผ่าน เป็น smoke บนแถวฝึก
  **ไม่ใช่** ผลวัด accuracy ใหม่หรือการยืนยัน API ใช้งานจริงก่อน08:30
- CI imports และ syntax compilation ผ่านบน Python3.11; `pip check` ผ่าน
  ไม่ได้ติดตั้ง environment ใหม่ เพราะไม่มีการแก้ dependency
- `git diff --check`,whitespace ของไฟล์ใหม่11ไฟล์ และลิงก์ Markdown5จุดผ่าน
  Git status เทียบก่อนเริ่มมีเพิ่มเฉพาะ package และโฟลเดอร์ทดสอบใหม่นี้
  ไม่มีรายการเดิมถูกนำออก

ผลอยู่ใน `result/task1/task1-preopen-spectrogram-v2-adaptive/` ตาม `.gitignore`:
`summary.csv`, `predictions.csv`, `research_models.joblib`, `manifest.json`,
`registration.json`, `verification.json`, `parallel_repeatability.json`,
`feature_dictionary.csv`,ข้อมูลคุณภาพ,ภาพตัวอย่างจาก training และ search JSON
มี cache จากงานแยกใน `precompute_*` เพื่อเก็บร่องรอยการคำนวณ ไม่ใช่โมเดลอีก
ชุดที่ถูกเลือกด้วยคะแนนรอบนอก วิธีรันซ้ำปกติอยู่ใน [README.md](README.md)

## ไฟล์ที่เพิ่มและขอบเขต

เพิ่มเฉพาะ8ไฟล์ใน package นี้และ3ไฟล์ทดสอบ:

- `__init__.py`: package ของงานวิจัยแยก
- `config.json`: เมนูทดลองและกติกาค้นหาที่ล็อกก่อนฝึก
- `features.py`: conditional state แบบ causal,STFT แบบเก็บเครื่องหมาย และ train-only transform
- `model.py`: adapter ใช้ CNN2D/trainer เดิม ไม่มีทางลัดรับ raw price
- `experiment.py`: ค้นหาแบบ nested,checkpoint/resume,ฝึกและประเมินผล
- `audit.py`: ภาพจาก training,เปรียบเทียบกับ v1 และตรวจ artifacts
- `README.md`: วิธีทำ ขอบเขต ข้อจำกัด และคำสั่งทำซ้ำ
- `RESULTS_TH.md`: รายงานนี้
- `tests/task1/preopen_spectrogram_v2/test_features.py`: ฟีเจอร์และ causal preprocessing
- `tests/task1/preopen_spectrogram_v2/test_model.py`: เครือข่าย การทำซ้ำ และ toy sign sanity
- `tests/task1/preopen_spectrogram_v2/test_pipeline.py`: การค้นหา cache/contract และ synthetic end-to-end

ไม่แก้ legacy model,shared target/schema/split/metrics,requirements หรือข้อมูลดิบ
ไม่สร้าง commit,push,merge,PR หรือแก้บริการ/การตั้งค่าระยะไกล งานเดิมใน working tree
ยังอยู่ โมเดลทั้งหมดมีสถานะวิจัย ไม่ถูก promote

## ข้อจำกัดและขั้นถัดไปที่เสนอ

เวลาเผยแพร่ EOD18:00 เป็นสมมติฐาน ไม่ใช่หลักฐาน timestamp ย้อนหลัง
ปฏิทินก่อน2021อิง provider และไม่มี raw payload เดิมให้ยืนยัน corporate actions
อิสระ การ audit ก่อนหน้านี้เคยเปิด legacy metadata/diff ที่มีค่าบางส่วนของช่วง
sealed จึงไม่อ้างว่าไม่มีใครเคยเห็นค่าในช่วงนั้นเลย แต่ไม่ได้ใช้ค่าดังกล่าวค้นหา
หรือคิดคะแนนในงานนี้ ไม่มี live API ที่ตรวจนาฬิกา/ความพร้อมข้อมูลก่อน08:30

รอบนี้ทำครบขอบเขตทดลองที่อนุมัติแล้ว แต่เป้าหมาย60% **ยังไม่สำเร็จ**
ไม่แนะนำให้ใช้คะแนน400วันนี้เลือกปรับสูตรต่อไปเรื่อย ๆ เพราะจะทำให้การประเมิน
มองโลกดีเกินจริง ขั้นถัดไปควรตกลงชุดยืนยันอิสระ/การทำนายล่วงหน้า และตรวจว่า
มีข้อมูลก่อน cutoff ที่เพิ่มสัญญาณได้จริงหรือไม่ ก่อนกำหนดการทดลองรอบใหม่
การเปลี่ยนข้อมูล ฟีเจอร์นอกเมนู หรือ protocol เพิ่มเติมต้องขออนุมัติก่อนเริ่ม
