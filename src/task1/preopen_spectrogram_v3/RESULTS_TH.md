# ผลทดลอง pre-open spectrogram CNN V3 — 2026-10-18

สถานะ `EXPLORATORY_CONTROLLED_READOUT_CNN_NOT_LIVE`; การตรวจ artifact ผ่าน PASS
แต่ **ยังไม่ถึงเป้าหมาย Accuracy60% และไม่แนะนำให้แทน V2 ด้วย V3**
ไม่ได้เปลี่ยนระบบเดิมหรือเลื่อนโมเดลนี้เป็น live predictor

## ผลหลักที่ validation เลือก

ใช้ 400 วันต่อหุ้น ตั้งแต่2024-10-11 ถึง2026-06-11, chronological outer4x100,
inner2x60, gap1, threshold0.5, เฉลี่ย probability ของ seeds340/341/342
เลือกผู้ชนะจาก inner validation แยกหุ้นและแยกทุก outer training prefix
ไม่ได้เลือกแถวที่มี outer Accuracy สูงที่สุดหลังเห็นผล

| Workflow | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| V1 ผลหลักเดิม | 53.00% | 47.00% |
| V2 adaptive ผลหลักเดิม | 51.25% | 50.50% |
| V3 selected ผลหลักรอบนี้ | 53.00% | 47.25% |
| Majority extended baseline | 53.00% | 47.00% |
| Previous integer parity baseline | 51.25% | 47.75% |

ADVANC ทายถูก212/400 แต่ทาย **คู่ทุกวัน** เหมือน majority baseline และ V1
จึงไม่ใช่หลักฐานว่าจำแนกคู่/คี่ได้เก่งขึ้น Balanced accuracy50.00%, AUC0.499197,
Brier0.249028, confusion matrix `[[212,0],[188,0]]`

KBANK ทายถูก189/400, Balanced accuracy46.8035%, AUC0.480430,
Brier0.249971, ทายคี่42.75%, confusion matrix `[[115,97],[114,74]]`
แถวคือจริงคู่/คี่ คอลัมน์คือทายคู่/คี่ ทั้งสองหุ้นมีจริงคู่212 และจริงคี่188 วัน

V3 selected เทียบ V2: ADVANC+1.75 จุดเปอร์เซ็นต์, paired block-bootstrap95% CI
[-1.75625,+6.25]; KBANK-3.25 จุดเปอร์เซ็นต์, CI[-9.50,+3.50]
ใช้บล็อก10วันและ1,000รอบ ช่วงเหล่านี้ครอบคลุมศูนย์ ไม่ยืนยัน improvement
และไม่ใช่หลักฐานความแม่นยำในอนาคต

## การทดลองสี่แบบที่ตรึงตัวแปร

ตรึง price10, Standard normalization, extended history, lookback60,
periodic Hann, combined power/real/imaginary images และ training settings เดิม
ไม่ค้นฟีเจอร์/scaler/history/threshold หรือเปลี่ยน seed ตามคะแนน

| แบบ | FFT / hop | ADVANC | KBANK |
|---|---|---:|---:|
| ตัวควบคุม readout เดิม | 16 / 4 | 53.00% | 47.50% |
| readout เดิม หน้าต่าง STFT สั้นลง | 8 / 2 | 53.75% | 47.25% |
| readout3ย่านความถี่ | 16 / 4 | 53.50% | 46.25% |
| readout3ย่านความถี่ หน้าต่างสั้นลง | 8 / 2 | 52.25% | 46.25% |

53.75% คือ215/400ของ fixed N8_original ไม่ใช่ผลหลักของขั้นตอนคัดเลือก nested
คะแนนเพิ่ม3วันจากตัวควบคุม; paired95% CI ของส่วนต่าง[-0.75,+2.75]จุดเปอร์เซ็นต์
ส่วน readout ใหม่ที่ FFT16 เพิ่มเพียง2วันใน ADVANC และลด KBANK1.25จุดเปอร์เซ็นต์
ที่ FFT8 readout ใหม่ลด ADVANC1.50 และ KBANK1.00จุดเปอร์เซ็นต์
ช่วงความเชื่อมั่นของการเทียบ readout ทุกคู่นี้แตะหรือครอบคลุมศูนย์
จึงยังไม่มีหลักฐานเพียงพอว่าการอ่านย่านความถี่แบบใหม่นี้ช่วย
ไม่อาจสรุปว่าทุกโครงสร้าง CNN หรือทุกฟีเจอร์ไม่มีสัญญาณจากผลสี่แบบนี้

การเพิ่มย่านอ่านผลเพิ่มน้ำหนัก32ตัว (2769เป็น2801เมื่อมี10ฟีเจอร์)
จึงเป็นการเปรียบเทียบ pipeline ไม่ใช่ causal experiment ที่จับคู่จำนวนพารามิเตอร์
ใช้ adaptive bands ซึ่งอาจซ้อนทับกัน ไม่ได้เก็บทุกตำแหน่งในภาพ

## ความเสถียรและโมเดลสำหรับทำวิจัยต่อ

| Seed ภายใต้ workflow selected | ADVANC | KBANK |
|---|---:|---:|
| 340 | 53.00% | 53.50% |
| 341 | 49.50% | 52.75% |
| 342 | 53.00% | 48.00% |

ห้ามเลือก seed340ของ KBANK หลังเห็นตารางแล้วอ้างว่าได้โมเดลที่ดีขึ้น
สำหรับ KBANK seeds340/341/342 ทายคี่0.50%/0.25%/89.50% ตามลำดับ
แสดงความไม่เสถียรของการตัดสินใจระหว่าง seeds แม้รันซ้ำทางคอมพิวเตอร์ได้ตรงกัน
ความทำซ้ำได้ไม่เท่ากับความแม่นยำหรือความเสถียรข้าม seeds

Outer selection ของ ADVANC ตามลำดับ4บล็อก:
N8_original, N16_frequency_bands, N16_original, N16_original
KBANK เลือก N8_original ทั้ง4บล็อก

Final Development inner search เลือก ADVANC N8_original และ KBANK N16_original
inner Accuracy55.00%/51.6667% ตามลำดับ **ไม่ใช่คะแนนอิสระของโมเดล final**
ฝึกด้วย2260ตัวอย่างต่อหุ้น วันที่2017-02-17..2026-06-11
เก็บครบ10ฟีเจอร์หลัง train-only filtering ทั้งสองหุ้น
input ADVANC30x5x27, KBANK30x9x12; 30คือ Fourier-component channels ไม่ใช่30ฟีเจอร์
epochsที่เลือกแยก seeds: ADVANC4/4/9 และ KBANK1/1/4, 2769พารามิเตอร์ต่อ network

## การตรวจสอบและไฟล์

รายละเอียดการรันและนิยามอยู่ใน [README.md](README.md) และ [config.json](config.json)
artifact อยู่ที่ `result/task1/task1-preopen-spectrogram-v3/`
มี registration, cleaning/feature quality, feature dictionary, inner predictions,
learning curves, outer checkpoints, predictions.csv, summary.csv, manifest,
research_models.joblib และ verification.json

- V3 tests19รายการผ่าน รวม GPU deterministic backward, CPU bitwise legacy trainer
  และ full-control fit, train-only normalization, future/volume mutation invariance,
  inferenceที่ไม่ใช้ y และ synthetic end-to-end verification/resume guards
- Regression tests117รายการผ่าน: V2spectrogram17, V1spectrogram16, CNN20,
  CNNv2 18, preopen_v3 46; รวมกับ V3เป็น136รายการ
- Artifact verifier คำนวณ metrics24แถวจาก predictions9,600แถวใหม่
  ตรวจ40candidate records,80inner fits, chronological/early-stop bounds,
  inner warnings0, source/config/evidence hashes46รายการ, raw/model hash,
  final train-only transform reconstruction และ label-free inference smoke
- ตัวควบคุม N16_original เทียบ matched_combined_extendedของ V2 ครบ800stock-days
  probabilityต่างสูงสุด5.551115123125783e-17 ภายใน tolerance1e-15
- `gpu_repeatability.json` PASS: ฝึก ADVANC outer0/N8_frequency_bands ซ้ำแบบ serial
  ทั้ง2inner fitsและ3seeds เทียบกับ parallel run ได้ probabilities, curves, epochs
  และ diagnostics ตรงกันทั้งหมด ไม่ได้เทียบน้ำหนัก inner เพราะไม่ได้เก็บไว้
- ตรวจ hash ของ source/evidence เดิม V1/V2 ผ่าน62รายการ ไม่มีการแก้รุ่นเดิม
- Python3.11.9, CI imports, compileall src, pip check, git diff --check ผ่าน
  ไม่มี dependencyใหม่ จึงไม่ได้ติดตั้ง environmentใหม่

เพิ่มเฉพาะ8ไฟล์ใน `src/task1/preopen_spectrogram_v3/`:
__init__.py, config.json, model.py, training.py, experiment.py, audit.py,
README.md, RESULTS_TH.md และ3ไฟล์ใน `tests/task1/preopen_spectrogram_v3/`:
test_model.py, test_training.py, test_pipeline.py
ไม่มี commit/push/merge/PR หรือการเปลี่ยน remote และไม่ได้ลบงานเดิม

## ข้อจำกัดและขั้นถัดไปที่เสนอ

เป้าหมายยังคง `floor(raw official close)%2`, even0/odd1 และก่อน08:30 Bangkok
ใช้เฉพาะข้อมูลก่อน cutoff; ไม่เปลี่ยน target, split, metric หรือ threshold
ไม่ได้เปิดหรือให้คะแนน Test ตั้งแต่2026-06-12 การ hashทั้งไฟล์ไม่ใช่การโหลดราคา Test
นี่คือ Development ที่ใช้วิจัยหลายรอบ ไม่ใช่ข้อมูลอิสระใหม่
ประวัติการ audit เดิมเคยเห็น metadata/diff ที่มีค่าจากช่วง sealed
จึงไม่อ้างว่าไม่เคยมีใคร/เครื่องมือเห็นค่าจากช่วงนั้นเลย
เวลา EOD18:00 ยังเป็นสมมติฐาน ไม่ใช่หลักฐานเวลาเผยแพร่จริง
calendarก่อน2021เป็น provider-inferred และ corporate actions ยังไม่ตรวจอิสระ

พบ manifest ของ intraday context30m/10m (SET/SET50/BANK/ICT)
แต่ flagsการยืนยันเวลาเผยแพร่ยังเป็นfalseและยังไม่รับเข้าโมเดล
การมี manifest ไม่ยืนยันว่ามีประวัติ intraday ADVANC/KBANK ที่พร้อมใช้
รอบนี้ตรวจเพียงการมีไฟล์/hash/flags ไม่ได้ตรวจราคา คุณภาพรายแท่ง หรือ timestamp จริง

ข้อเสนอรอบถัดไปคือ audit ข้อมูล intraday ของวันก่อนสำหรับหุ้นเป้าหมายโดยตรง:
ที่มา ระยะย้อนหลัง missing/duplicate/session completeness และเวลาที่รู้ข้อมูลได้จริง
แล้วจึงตัดสินใจว่าควรออกแบบสัญญาณใดเพิ่ม ไม่ปรับ CNN/ฟีเจอร์ต่อโดยอาศัย outer
คะแนนชุดเดิมอย่างไม่สิ้นสุด งานรอบใหม่นี้และ independent evaluation ต้องขออนุมัติแยก
