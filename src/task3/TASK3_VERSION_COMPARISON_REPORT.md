# Task 3 — Version Comparison Report (V1 vs V2)

รายงานนี้สรุปสาระสำคัญของการพัฒนาโมเดลทำนายราคาปิดของ `KBANK` และ `ADVANC` โดยแบ่งเป็น 3 ด้าน: product design, data & preparation และ model development

## 1. Product Design

### Version 1 — Daily (`1d`)

- เป้าหมายคือทำนาย **official raw closing price ของวันเดียวกัน** ที่เวลา `15:45` ตามเวลา `Asia/Bangkok` และต้องส่งผลก่อน `16:00`
- เนื่องจาก daily bar ของวันที่กำลังทำนายยังไม่พร้อมใช้ ณ cutoff ฟีเจอร์ทั้งหมดจึงต้องมาจากข้อมูลของวันก่อนหน้า
- ออกแบบให้สร้างโมเดลแยกต่อหุ้น รวม 2 โมเดล ไม่ pool `KBANK` กับ `ADVANC`
- ใช้ `NaivePersistence` หรือ `close_prev` เป็น baseline หลัก เพราะราคาปิดเมื่อวานเป็นตัวทำนายที่แข็งแรงสำหรับ time series นี้
- ใช้ chronological train/validation/test split และปิดผนึก test จนกว่าจะผ่าน leakage audit

### Version 2 — Intraday (`30m`)

- ตั้งคำถามใหม่ว่าแท่งราคา 30 นาทีที่พร้อมใช้จริงก่อน cutoff จะช่วยลด error เหนือราคาล่าสุดก่อน cutoff ได้หรือไม่
- ใช้ข้อมูลของวันเดียวกันที่ `bar_end <= 15:45` โดยแท่งสุดท้ายที่ใช้ได้คือ label `15:00` ซึ่งปิดที่ `15:30`
- Target ยังคงเป็น official daily close จาก daily master ไม่ใช่ close ของแท่ง 30 นาที
- ยุบข้อมูลระดับแท่งให้เหลือ 1 ตัวอย่างต่อ `symbol × trade_date` และใช้ `B1 = last_eligible_close` เป็น baseline หลัก
- แยก protocol จาก V1 อย่างเด็ดขาด ทั้ง dataset, split, baseline, MASE scale, feature และ acceptance criteria

### Design takeaway

V1 ตอบโจทย์ด้วยข้อมูลย้อนหลังเท่านั้น ส่วน V2 เพิ่มข้อมูล intraday ของวันเดียวกันเพื่อทดสอบว่าข้อมูลก่อนปิดตลาดมี signal เพิ่มจากราคาล่าสุดหรือไม่ โดยทั้งสอง version ยึดหลักว่า baseline ชนะได้และถือเป็นผลการทดลองที่สมบูรณ์

## 2. Data & Preparation

### Version 1 — Daily data

- ใช้ Yahoo เป็นแหล่งข้อมูลหลักของ daily price และสร้าง Final Master V1 สำหรับ `KBANK` และ `ADVANC`
- Final Master V1 มี 4,721 แถว: `KBANK` 2,349 แถว และ `ADVANC` 2,372 แถว
- ตัดแถว OHLC ที่ไม่ผ่านกฎ 4 แถว และตัด zero-volume 145 แถวตาม exclusion ledger โดย **ไม่ทำ imputation หรือ forward-fill**
- Split แบบ chronological:

  | Split | ช่วงเวลา | จำนวนแถว |
  |---|---|---:|
  | Train | 2016-08-25 – 2023-08-25 | 3,404 |
  | Valid | 2023-08-26 – 2025-02-25 | 601 |
  | Test | 2025-02-26 – 2026-08-25 | 716 |

- สร้าง `close_prev`, `target_level` และ `target_delta` ก่อน apply split เพื่อให้แถวแรกของ valid/test ใช้ค่าจาก trading row ก่อนหน้าได้อย่างถูกต้อง
- Feature engineering ใช้ข้อมูลย้อนหลังแบบ causal เท่านั้น มี feature registry 22 ตัว และตัด warm-up 21 แถวต่อหุ้น
- Preprocessing fit เฉพาะ fold-train: `RobustScaler` สำหรับ Ridge/MLP, passthrough สำหรับ tree models และ one-hot สำหรับ calendar features

### Version 2 — 30-minute data

- ใช้ `master-prices-30m-v1-1` เป็นข้อมูล intraday และใช้ `master-prices-v1-1` เป็นแหล่ง target รายวัน
- Dataset มี 8,005 intraday rows, 609 symbol-days และ 313 prediction dates
- หลังใช้ point-in-time rule เหลือ 6,178 eligible bars จาก 8,005 แถว หรือประมาณ 9–11 แท่งต่อ symbol-day
- Split แบบ chronological:

  | Split | ช่วงเวลา | Dates | Symbol-days | Eligible rows |
  |---|---|---:|---:|---:|
  | Train | 2025-04-28 – 2026-02-10 | 188 | 359 | 3,656 |
  | Valid | 2026-02-11 – 2026-05-19 | 62 | 124 | 1,247 |
  | Test | 2026-05-20 – 2026-08-25 | 63 | 126 | 1,275 |

- ตัดแท่ง label `15:30`, `16:00` และ `16:30` ออกจาก feature เพราะปิดหลัง cutoff หรือเป็นแท่งที่ก่อร่าง target
- `volume` และ `turnover_value` ไม่ถูกใช้ เพราะยังไม่ผ่าน source-scope approval; dataset 30m มีสถานะ `REFERENCE_CONSISTENT_PROTOTYPE` และยังไม่มี independent source verification
- D3 null tests ทำให้ `n_flat_bars_pre_cutoff` และ `range_ticks` ถูกถอดออกจาก predictive bundle; bundle ที่ใช้งานจริงจึงเล็กลงเป็น F4 19 features และ FOCUS 5 features
- Pipeline ตรวจ fit scope 96 scopes และไม่พบ violation; ไม่มี imputer และทุก matrix ต้อง finite ก่อน fit/transform

### Data quality and leakage controls

ทั้งสอง version ใช้ข้อมูลตามเวลาจริง, fit preprocessing จาก train เท่านั้น, ป้องกัน future-row access, ตรวจ reconstruction ของ target และบันทึก checksum/manifest ของ artifact เพื่อให้ทำซ้ำได้

## 3. Model Development

### Version 1 — Daily model development

- เปรียบเทียบการทำนายแบบ level กับ delta และเลือก **delta parameterization** ทั้งสองหุ้น เพราะ validation MAE ดีกว่า level: `ADVANC` ดีขึ้น 82.25% และ `KBANK` ดีขึ้น 5.46%
- Feature bundle ที่ดีที่สุดจาก train rolling-origin คือ `F0` ซึ่งมี `close_lag_1` เพียงตัวเดียว; การเพิ่ม feature ใน F1–F4 ไม่ให้ incremental value
- ทดลอง Ridge, Random Forest, Gradient Boosting และ MLP โดยใช้ 5 expanding time-based folds และ seeds `42/43/44` สำหรับโมเดล stochastic
- Finalists คือ Ridge และ MLP แต่ไม่มีตัวใดผ่านครบ statistical, practical และ stability gates
- ผล validation สุดท้ายจึงเลือก `NaivePersistence`:

  | Symbol | Selected | Valid MAE | Valid skill |
  |---|---|---:|---:|
  | ADVANC | NaivePersistence | 2.4071 | 0.0000 |
  | KBANK | NaivePersistence | 1.2993 | 0.0000 |

- Phase 9 ผ่าน causal และ behavioral checks ส่วนใหญ่ แต่ **ไม่ผ่าน shuffled-target gate ของ ADVANC** จึงห้ามเปิด test และยังไม่มี final test evaluation ของ V1

### Version 2 — 30-minute model development

- ใช้ gap target เพื่อให้ baseline `B1` เท่ากับการทำนาย gap เป็นศูนย์โดยตรง
- ทดลอง Ridge, Random Forest, Gradient Boosting และ MLP ภายใต้งบการทดลองที่กำหนดไว้ล่วงหน้า รวม 24 trials ต่อหุ้น
- `BUNDLE_F0` ถูกเลือกสำหรับ `ADVANC` และ `BUNDLE_FOCUS` สำหรับ `KBANK`; การเพิ่ม feature ขนาดใหญ่ทำให้ผลแย่ลงอย่างเป็นระบบ
- Ridge เป็น family ที่ดีที่สุด แต่ train-CV skill ยังติดลบทุกกรณี; ค่า alpha ที่สูงขึ้นทำให้ prediction gap เข้าใกล้ศูนย์ หรือใกล้เคียง B1 มากขึ้น
- ไม่มี candidate ผ่าน acceptance gates จึงเลือก `B1` เป็น released artifact สำหรับทั้งสองหุ้น
- Validation skill ของ primary เทียบ B1 เป็น `-0.3185` สำหรับ `ADVANC` และ `-0.0569` สำหรับ `KBANK`
- One-shot final test ถูกใช้แล้ว 1 ครั้งโดยไม่มีการ retune หลังเห็น test:

  | Symbol | Released model | n | MAE (THB) | RMSE | MASE |
  |---|---|---:|---:|---:|---:|
  | ADVANC | B1 | 63 | 0.9365 | 1.2662 | 0.9470 |
  | KBANK | B1 | 63 | 0.5317 | 0.8189 | 1.2213 |

### Final conclusion

ทั้ง V1 และ V2 ยังไม่พบหลักฐานว่า ML ชนะ persistence baseline ภายใต้ protocol ที่กำหนดไว้ล่วงหน้า ผลลัพธ์ที่เชื่อถือได้ของทั้งสอง version จึงเป็นการเลือก baseline ตามจริง ไม่ใช่การฝืนเลือกโมเดล ML ที่มีคะแนนดีที่สุดเพียงบาง run

แหล่งอ้างอิงหลัก: [V1 Phase Log](versions1/PHASE_LOG.md), [V1 Model Selection](versions1/MODEL_SELECTION.md), [V2 Phase Log](versions2/PHASE_LOG_30M.md), [V2 Development Guide](versions2/MODEL_DEVELOPMENT_GUIDE_30M.md)
