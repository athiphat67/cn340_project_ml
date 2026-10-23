# ผลทดลอง Pre-open CNN — 2026-10-17

โจทย์ที่อนุมัติ: ทำนาย ADVANC/KBANK ก่อน 08:30 ว่า
`floor(raw official closing price) % 2` เป็น Even=0 หรือ Odd=1
เป็น CNN ใหม่แยกจาก bundle เดิม ไม่เปลี่ยน shared target ของ Task2/3

## วิธีทดลองที่ตรึงไว้ก่อนดูคะแนน

อ่าน [วิธีสร้าง features, normalization, CNN และ nested evaluation](README.md)
มี 24 CNN candidates, tabular controls18, seeds340/341/342 เฉลี่ยทุก seed
ใช้ raw daily เท่านั้น ไม่เพิ่ม minute/adjusted/context ที่ยังตรวจ availability ไม่ได้
Features เป็น8/10/12 input channels ของลำดับ20/60วัน ไม่ใช่การเพิ่มจำนวน samples
ทุก preprocessing/feature choice/early stopping อยู่ด้าน training/inner เท่านั้น
ไม่เปิด sealed Test ตั้งแต่ 2026-06-12 หรือเลือกโมเดลจาก outer score

ข้อมูลที่ตรวจจริง: raw daily ผ่าน 2,632 แถว, quarantine0, จำนวน common windows
1,197 ตัวอย่างต่อหุ้น (2021-07-02..2026-06-11) และ unique input-session rows
1,256 ต่อหุ้น ทั้ง12ช่องมี missing fraction0 ในช่วงนี้ หน้าต่างไม่ได้เพิ่มจำนวน labels

## เหตุผลของ features และการ extraction

ใช้สูตรร่วมที่ผ่านการทดสอบของ V3 เพื่อให้เปรียบเทียบผลการเรียนรู้ลำดับของ CNN
ได้ ไม่อ้างว่า features ทั้งหมดถูกคิดใหม่ รอบนี้ไม่ใช้ tick parity เป็นประวัติคำตอบ
ให้ `t` เป็นวันเป้าหมาย ทุกค่าต่อไปนี้เป็นค่าจาก session ก่อนหน้า:

| Channel | ความหมายและเหตุผล |
|---|---|
| `position_mod2_sin` | พิกัด sine ของราคาวันก่อนในคาบ2บาท ตรงกับคาบของคำตอบคู่/คี่ |
| `position_mod2_cos` | พิกัดคู่กับ sine เพื่อแยกตำแหน่งราคาครบคาบ ไม่ปัดเศษราคา |
| `atr_baht_20` | ขนาดการเคลื่อนไหวปกติ20วันในหน่วยบาท เทียบกับช่วงคำตอบ1บาท |
| `previous_move_atr20` | การเปลี่ยนราคาล่าสุดหาร ATR ลดผลของขนาดราคาที่ต่างกัน |
| `momentum5_atr20` | การเปลี่ยนราคาสะสม5วันหาร ATR แยกแนวโน้มจากระดับความผันผวน |
| `previous_close_location` | ตำแหน่งราคาปิดภายใน high-low ของวันก่อน ไม่เรียกว่าแรงซื้อขายที่วัดโดยตรง |
| `relative_log_volume20` | ปริมาณซื้อขายเทียบอดีต20วันบนสเกล log ไม่ใช้ปริมาณของวันเป้าหมาย |
| `odd_balance20` | สมดุลประวัติ integer Odd20วันแบบ centered คำนวณจากนิยามใหม่ |
| `previous_body_atr20` | close-open ของวันก่อนหาร ATR แยกการเคลื่อนไหวภายในวัน |
| `volatility_ratio5_20` | ความผันผวนของ price changes5วันเทียบ20วัน แทนสภาวะระยะสั้น |
| `parity_switch20` | ความถี่สลับ integer parity20วัน ไม่ใช่การแอบใช้คำตอบวันเป้าหมาย |
| `peer_momentum5_atr20` | บริบท momentum/ATR ของหุ้นหลักอีกตัวจากวันก่อน ไม่อ้างว่าแทน SET index |

ชุด8ใช้8ช่องแรก ชุด10เพิ่มอีก2 และชุด12ใช้ครบ หลัง train-only filter จำนวนที่
เข้า convolution จริงอาจลดลงถ้าคงที่/ซ้ำสูง รายชื่อจริงถูกเก็บทุก fold
สูตรหน่วย ATR และ volume-relative เป็นการปรับหน่วยเชิงเหตุผลก่อน learned scaler
จากนั้นจึงเปรียบเทียบ none/Standard/Robust ที่ fit เฉพาะ unique training observations

CNN สกัดรูปแบบด้วย convolution จากลำดับ20/60วัน แล้วรวม local pattern,
global average และสถานะล่าสุด ไม่มีการสกัดจากภาพที่มีราคาปิดวันเป้าหมาย
จึงแยกชัดเจนระหว่าง input channels ที่อธิบายได้กับ representation ที่โมเดลเรียนรู้

## ผลและสถานะ

Registered experiment จบครบสองหุ้นและส่งออก bundle สำเร็จ ผลบน outer Development
400 วันต่อหุ้น วันเดียวกันทุก workflow ตั้งแต่ 2024-10-11 ถึง 2026-06-11:

| Workflow / metric | ADVANC | KBANK |
|---|---:|---:|
| CNN ensemble Accuracy | 52.75% | 47.00% |
| CNN Balanced accuracy | 50.16% | 46.00% |
| Tabular ที่เลือกด้วย inner validation | 49.75% | 50.75% |
| Majority จาก training แต่ละ fold | 53.00% | 45.00% |
| ทายตาม integer parity วันก่อน | 51.25% | 47.75% |

CNN ทายถูก 211/400 วันสำหรับ ADVANC และ 188/400 วันสำหรับ KBANK
ADVANC ต่ำกว่า majority1วัน ส่วน KBANK ต่ำกว่า tabular15วันและ previous parity3วัน
แม้ KBANK จะสูงกว่า training-majority แต่ยังไม่ใช่หลักฐานว่าโมเดลมีข้อได้เปรียบ

ทั้งสองหุ้นมี actual Odd47% ใน outer sample; CNN ทาย Odd6.75% สำหรับ ADVANC
และ33.50% สำหรับ KBANK จึงต้องอ่าน accuracy คู่กับ class balance และ confusion matrix:

| หุ้น | จริงคู่→ทายคู่ | จริงคู่→ทายคี่ | จริงคี่→ทายคู่ | จริงคี่→ทายคี่ |
|---|---:|---:|---:|---:|
| ADVANC | 198 | 14 | 175 | 13 |
| KBANK | 133 | 79 | 133 | 55 |

Balanced accuracy ที่ใกล้50% หรือต่ำกว่านั้น ไม่สนับสนุนคำกล่าวว่า CNN รุ่นนี้
แยกคู่/คี่ได้ดีอย่างสม่ำเสมอ ความถูกต้องของ feature pipeline ไม่ได้สร้าง predictive
signal ขึ้นมาเอง และยังไม่อ้างว่ารู้ feature set ที่ดีที่สุดนอกขอบเขตที่ทดลอง

### ความเสถียรข้ามช่วงเวลา

| Outer fold | ช่วงเป้าหมาย | ADVANC CNN | KBANK CNN |
|---:|---|---:|---:|
| 0 | 2024-10-11..2025-03-10 | 52% | 47% |
| 1 | 2025-03-11..2025-08-13 | 55% | 46% |
| 2 | 2025-08-14..2026-01-09 | 54% | 48% |
| 3 | 2026-01-12..2026-06-11 | 50% | 47% |

ADVANC ใช้ profile12 ใน3 outer folds และ profile10 ใน1 fold; KBANK ใช้ profile8/10
อย่างละ2 folds ไม่มีการหยิบ outer fold หรือ condition ที่คะแนนสูงที่สุดมาประกาศ
เป็นความแม่นของโมเดลสุดท้าย รายละเอียด normalization/lookback/epochs ทุก fold
และ candidate scores อยู่ใน manifest และ checkpoint diagnostics

### หลาย seeds

| Workflow | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| Seed340 | 50.25% | 45.25% |
| Seed341 | 51.75% | 48.00% |
| Seed342 | 52.75% | 50.00% |
| เฉลี่ย probabilities ของทั้งสาม seeds ตามแผน | 52.75% | 47.00% |

ตาราง seed เป็น diagnostic ไม่ใช้เลือก seed342 ย้อนหลังจาก outer scores
การเฉลี่ย seeds ช่วยลดการพึ่งพาการเริ่มน้ำหนักครั้งเดียว แต่ไม่ได้รับประกันว่า accuracy
ต้องสูงกว่าทุกสมาชิก ซึ่งเห็นได้ชัดใน KBANK

### ผลต่างและความไม่แน่นอน

Paired moving-block bootstrap1,000ครั้ง block10sessions; หน่วยเป็นจุดเปอร์เซ็นต์:

| หุ้น | CNN ลบ baseline | ผลต่าง | Nominal95% interval |
|---|---|---:|---|
| ADVANC | Tabular | +3.00 | -1.00 ถึง +6.75 |
| ADVANC | Majority | -0.25 | -3.50 ถึง +2.75 |
| KBANK | Tabular | -3.75 | -10.75 ถึง +3.75 |
| KBANK | Majority | +2.00 | -3.50 ถึง +7.00 |

ทุก interval ข้างต้นคร่อม0 และยังไม่ได้แก้ปัญหา Development reuse หรือ multiple
research decisions ไม่ใช่หลักฐาน independent Test หรือเหตุผลให้เลื่อนรุ่นนี้ไปใช้จริง

## โมเดลสุดท้ายที่ส่งออก

เลือกด้วย full-Development inner validation แล้ว refit ไม่เลือกจาก outer winner:

| หุ้น | Input channels จริง | Lookback | Scaler เพิ่มเติม | Width | Params/network | Epochs seeds340/341/342 |
|---|---:|---:|---|---:|---:|---|
| ADVANC | 8 | 60 | StandardScaler | 16 | 1,225 | 1 / 10 / 5 |
| KBANK | 8 | 60 | None | 8 | 425 | 5 / 11 / 50 |

ทั้งคู่ใช้8ช่องแรกใน feature table พร้อม CNNสามสมาชิก แต่ไม่ใช่น้ำหนักชุดเดียวกัน
ADVANC ใช้ dropout0.35/AdamW decay0.05; KBANK ใช้ dropout0.25/decay0.02
Kernel3, dilation1/2, learning rate0.001 และ threshold0.5 ตาม config เดิม
บางสมาชิก refit1epoch เพราะ early-tail loss ต่ำสุดที่ epochนั้น; `min_epochs`
ควบคุมว่า search stage หยุดได้เมื่อไร ไม่ได้บังคับให้ best epoch อย่างน้อย12
มีการประเมิน learning curve ก่อน refit ไม่ใช่หยุดการค้นหาทั้งหมดหลัง1epoch

None ของ KBANK หมายถึงไม่เพิ่ม learned scaler หลังปรับหน่วย ATR/log-volume แล้ว
ไม่ได้แปลว่าใช้ raw volume/ราคาหุ้นทั้งหมดโดยไม่เตรียมข้อมูล และไม่ได้แปลว่าพิสูจน์แล้ว
ว่า normalization ไม่ช่วยในอนาคต เป็นเพียงตัวเลือกที่ inner เลือกในการทดลองนี้

คะแนน52.75%/47.00% เป็นคะแนนของ nested CNN-selection workflow ที่อาจเลือก
CNNคนละ condition ในแต่ละ outer fold ไม่ใช่คะแนนฝึกของ final refit ในตารางนี้
สถานะ bundle: `EXPLORATORY_CNN_NOT_TEST_VALIDATED`
และ decision: `NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION`

## ข้อจำกัด

Development นี้ถูกใช้วิจัยหลายครั้งแล้ว จึงไม่ใช่ independent Test แม้ใช้ nested folds
เวลา daily พร้อมในอดีตสมมุติ18:00 ไม่ใช่ publication proof จริง
ผลต่างย้อนหลังเล็กน้อยต้องพิจารณาทั้ง baseline, class imbalance, seed และช่วงเวลา
ไม่ถือว่าโมเดลพร้อมใช้งานจริงจนมีการประเมินอิสระที่ทีมอนุมัติ

ข้อเสนอขั้นถัดไปคือทบทวนข้อมูลที่อาจเพิ่มสัญญาณและมีเวลาพร้อมใช้ก่อน08:30ที่พิสูจน์ได้
พร้อมกำหนดการประเมินรอบใหม่ก่อนค้นหาเพิ่ม ไม่เพิ่มชั้น/ลอง seeds ต่อจน outer score
ดูดีขึ้น และไม่เปิด sealed Test เพื่อใช้เลือก features ต้องขออนุมัติก่อนเริ่มรอบถัดไป

## ไฟล์และการตรวจสอบ

สร้าง `__init__.py`, `config.json`, `data.py`, `features.py`, `model.py`,
`train.py`, `evaluate.py`, `predict.py`, `README.md`, `RESULTS_TH.md`
ภายใต้ `src/task1/preopen_cnn/`; tests4ไฟล์ภายใต้ `tests/task1/preopen_cnn/`
และเพิ่ม `torch==2.11.0` ใน `src/task1/requirements_task1.txt`
ติดตั้งเฉพาะ clean environment `.venv/cnn` ไม่แก้ environment เดิม
ผลทดลองและ model อยู่ใน ignored `result/task1/task1-preopen-cnn-v1/`
ไม่ commit/push/merge หรือแก้ remote

ตรวจแล้วก่อนเริ่ม registered run:

- ติดตั้งจาก requirements ใน clean Python3.11.9 environment สำเร็จ, `pip check` ผ่าน
- PyTorch2.11.0+cu128, CUDAพร้อมบน RTX4050; Conv1d forward/backward และ AdamW
  บนข้อมูลสังเคราะห์ผ่าน ไม่ใช้คะแนนจริงมาปรับ config จาก benchmark นี้
- CNN tests20ข้อผ่าน: causal windows, future mutation, train-only normalization,
  seed repeatability, early stopping, nested dates, cutoff, availability และ bundle integrity
- Regression tests ของ V3 เดิม46ข้อผ่านใน environment เดิม รวม targeted tests66ข้อ
- รัน V3 tests46ข้อซ้ำใน environment CNN ใหม่ก็ผ่าน และตรวจ repeated seed บน GPU
  ด้วยข้อมูลสังเคราะห์แล้ว state dictionaries ตรงกันทุกค่า (ไม่รับประกันข้ามเครื่อง/เวอร์ชัน)
- CI import check ใน environment ใหม่และการตรวจ syntax ผ่าน
- Environment เดิมยังเป็น sklearn1.9.0/pandas3.0.5 และไม่มี torch เหมือนก่อนเริ่มงาน
  environment ใหม่ใช้ sklearn1.9.1/pandas3.0.6 และบันทึก package versions ตอนส่งออก
- Runจบ exit0; source/config hashes16ไฟล์และ bundle checksum ผ่าน โหลด bundle กลับได้
- ตรวจ eligible labels2394แถวกับสูตร floor จริงครบ ทั้งหมดอยู่ก่อน sealed boundary
- ตรวจ predictions7workflowsต่อหุ้น workflowละ400วัน fold/date/label ตรงกันทั้งหมด
  และคำนวณ metrics ซ้ำตรง summary
- ตรวจ 210 candidate-score recordsต่อหุ้น (4outer selection + final selection)
  ไม่มี failed/nonconverged candidate และไม่มี warnings ใน outer-selection diagnostics
- ตรวจ final normalizer ว่า fit จาก unique positions ของ training windows จริง,
  ทุก weight finite,3statesต่อหุ้น, epochsอยู่ในช่วงที่กำหนด และ early tailอยู่ก่อน outer
- Smoke replayวันที่2026-06-12 เวลา08:00 ผ่าน ด้วย inputถึง2026-06-11เท่านั้น
  ผลถูกระบุ `HISTORICAL_REPLAY_NOT_LIVE`; ไม่เปิด actual close ของวันเป้าหมายมาวัดผล
- ตรวจ median/scaler statistics ของ final bundle กับ training inputs จริงแล้วตรงกัน
  และ direct model probabilities ตรงกับ CLI replay ภายใน tolerance1e-7
- รัน CNN tests20ข้อซ้ำหลังส่งออก, `pip check` และ full-source syntax ผ่านอีกครั้ง
- `git diff --check`, whitespace ของไฟล์ใหม่ และ local documentation links ผ่าน
- ไม่ได้รัน tests ทั้ง repository หรือ Task2/3 และไม่ได้รัน GitHub Actions/OSอื่นจริง
  รันเฉพาะ CI imports/syntax และ targeted tests บน Windows/Python3.11 ตามที่ระบุ
