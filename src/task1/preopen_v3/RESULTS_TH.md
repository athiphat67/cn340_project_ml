# ผลการพัฒนา Pre-open V3 — 2026-10-16

เอกสารนี้เป็นผลรอบแรกที่มี candidate pool 54 ตัว สำหรับการลดเหลือ 2–3 features
และเปรียบเทียบ normalization ให้ดู [ผลชุดเล็ก](COMPACT_RESULTS_TH.md)

ได้ pipeline ที่คลีนข้อมูล สร้าง feature คัดเลือก feature ฝึกโมเดล และทำนายต่อได้
พร้อมชุดทดสอบป้องกันข้อมูลอนาคต แต่ **ยังไม่พบหลักฐานว่าชุด feature นี้เพิ่มความแม่นยำ
เหนือ baseline อย่างสม่ำเสมอ** สถานะจึงเป็นงานวิจัย Development และยังไม่เลื่อนเป็น
โมเดลที่ยืนยันพร้อมใช้งานจริง

## โจทย์ที่ใช้จริง

- เป้าหมายคือ official same-day raw closing price ของ ADVANC และ KBANK
- `target = floor(close หน่วยบาท) % 2`; 150.25 เป็น Even, 151.50 เป็น Odd, 506 เป็น Even
- ต้องสร้างผลเสร็จก่อน 08:30 ของวันเป้าหมาย ตาม Asia/Bangkok
- ใช้ข้อมูลที่พร้อมแล้วก่อนเวลาทำนาย ราคาปิดจริงของวันเป้าหมายใช้สร้าง label
  สำหรับการฝึก/ประเมินภายหลังเท่านั้น
- นิยามนี้เปลี่ยนจาก tick parity เดิม คะแนน V2 55.75%/56.75% จึงเทียบตรง ๆ ไม่ได้

## ข้อมูลและการตรวจคุณภาพ

เลือกเฉพาะ `setsmart_eod`, `1d`, raw official OHLCV จาก master V1.1
ระหว่าง 2021-01-04 ถึง 2026-06-11 รวม 1,316 sessions ต่อหุ้น ไม่รวม Yahoo backfill
ก่อนปี 2021 และไม่ใช้ auxiliary daily reference ที่ระบุ adjusted price

ข้อมูล 2,632 แถวผ่าน duplicate, finite/positive price, tick alignment, OHLC ordering,
completion และ volume checks ไม่มีแถวต้อง quarantine และไม่มี zero-volume row
ในชุดนี้ หลัง warm-up 60 sessions เหลือ 1,256 ตัวอย่างต่อหุ้น ตั้งแต่ 2021-03-31
ถึง 2026-06-11 สัดส่วน Even คือ ADVANC 53.11%, KBANK 50.64%

ขั้นตอน cleaning รองรับข้อมูลผิดปกติในอนาคตด้วย: quarantine พร้อม reason ledger,
คง session grid ไว้, ไม่แก้ raw และไม่ปัดราคาหรือเติมราคาเพื่อบังคับผ่าน quality gate
Feature missing ใช้ training median ภายในแต่ละ fold ไม่ได้เติมราคาดิบ

## Feature ที่ได้

มี **54 candidate features**: position 7, history 7, dynamics 21, liquidity 6,
context 6 และ intraday 7; หากไม่ใช้ minute input เหลือ 47 ตัว
อ่านสูตรและเหตุผลรายตัวที่ [FEATURE_DICTIONARY_TH.md](FEATURE_DICTIONARY_TH.md)

ตัวที่เชื่อมกับ target โดยตรง ได้แก่คู่/คี่ของจำนวนเต็มบาทวันก่อน เศษบาท ระยะถึงขอบบาท
และระยะขอบบาทเทียบกับ ATR ส่วน returns, volatility, volume และ context เป็นสมมติฐาน
ว่าภาวะการเคลื่อนไหวช่วยแยกผล parity ได้ ต้องพิสูจน์จากข้อมูล ไม่อ้าง causal effect

ก่อน fit จะตัด feature คงที่/ซ้ำซ้อน แล้วเลือกไม่เกิน 24 ตัวด้วยข้อมูลฝึกเท่านั้น
Feature ที่ถูกเก็บใน final refit ไม่ได้หมายความว่าผ่านการพิสูจน์ predictive value แล้ว

## วิธีประเมิน

ทดลอง 22 ตัวเลือกที่ตรึงล่วงหน้าต่อหุ้น: 5 feature profiles × 4 model families
(Logistic Regression, Random Forest, Histogram Gradient Boosting, sklearn MLP)
พร้อม training-majority และ previous-integer-parity baselines

ใช้ 4 outer expanding folds × 100 sessions; แต่ละ fold เลือกตัวเลือกผ่าน
2 inner expanding folds × 60 sessions และเว้น gap 1 session ทุกระดับ
Scaler/imputer/feature selector fit เฉพาะข้อมูลฝึก ทุกตัวเลือกใช้วัน outer เดียวกัน
threshold ตรึง 0.5; ใช้ accuracy เลือก, balanced accuracy เป็น tie-break

## ผลจาก 400 outer-validation sessions ต่อหุ้น

| หุ้น | Nested selected workflow | Training-majority | Previous parity | Balanced accuracy ของ workflow |
|---|---:|---:|---:|---:|
| ADVANC | **49.75%** | 53.00% | 51.25% | 48.65% |
| KBANK | **48.50%** | 45.00% | 47.75% | 47.68% |

`selected workflow` คือการเลือกโมเดลจาก inner folds ใหม่ในแต่ละ outer fold
จึงเป็นคะแนนของวิธีเลือกโมเดล ไม่ใช่คะแนนของโมเดล refit สุดท้ายตัวเดียว

ผลต่าง accuracy เทียบ training-majority จาก paired moving-block bootstrap
(block 10 sessions, 1,000 repeats, seed 340):

- ADVANC: -3.25 percentage points, ช่วง 95% ประมาณ -8.25 ถึง +1.50 points
- KBANK: +3.50 percentage points, ช่วง 95% ประมาณ -2.50 ถึง +9.76 points

ทั้งสองช่วงคร่อมศูนย์ จึงยังไม่มีหลักฐานชัดว่ากระบวนการเลือกชนะ baseline
KBANK majority ต่ำกว่า 50% ได้เพราะคลาสที่มากใน training อาจไม่ใช่คลาสที่มาก
ในช่วงถัดไป แสดงความไม่เสถียรข้ามช่วงเวลา

ตาราง `candidate_summary.csv` รายงานทุก profile/model ไว้เพื่อตรวจ ablation
ห้ามหยิบค่าที่ดีที่สุดจากตารางนี้มาอ้างเป็น independent final-model accuracy
หรือปรับ search space ย้อนหลังแล้วใช้ outer cohort เดิมเป็นหลักฐานใหม่

## Bundle ที่ส่งต่อสำหรับงานวิจัย

Final refit เลือกจาก inner validation ของ Development ทั้งชุด:

- ADVANC: `dynamics/forest`, เก็บ 24 features หลัง preprocessing
- KBANK: `history/mlp`, เก็บ 12 features หลัง preprocessing

เก็บ preprocessing พร้อม estimator ใน bundle เดียว ฝึกถึง 2026-06-11
มีทั้ง Python API และ CLI ที่ใช้ feature extraction เดียวกับ training
ผลทำนายคืนชื่อหุ้น วันที่ คู่/คี่ probability เวลาที่ใช้ข้อมูล และ model version
Probability ยังไม่ผ่านการรับรอง calibration จึงไม่ใช่ความมั่นใจที่รับประกันได้

Output canonical อยู่ที่ `result/task1/task1-preopen-v3-integer-baht-v1-final/`
รวม `feature_dictionary.csv`, `feature_quality.json`, cleaning report,
candidate/fold/inner results, out-of-fold predictions, permutation importance,
price-band diagnostics, schema และ model bundle พร้อม checksum

การรันก่อนหน้าที่ไม่มี suffix `-final` เป็นหลักฐานตรวจ implementation
ปรับเฉพาะข้อผิดพลาดการเก็บ session grid/การรองรับ missing minutes และ audit metadata
ไม่ได้เพิ่มตัวเลือกหรือ tune จาก outer scores ผลเชิงตัวเลขตรงกัน

## การตรวจสอบ

- V3: 28 unit/regression tests ครอบคลุม Decimal target, quarantine, session gaps,
  Arrow date filtering, future/current-day mutation invariance, fold-local preprocessing,
  fitted-model imputation ของ empty minute source, stale history และ live/replay timing
- Regression ของ preopen_v1: 12 tests; preopen_v2: 2 tests; legacy tick target: 5 tests
- ตรวจ Python 3.11 และ imports ตาม CI; syntax ของ `src/`; `git diff --check`
- Train/refit จริงครบสองหุ้น และ replay prediction จาก history ก่อน sealed boundary
  โดยไม่อ่านหรือให้คะแนน actual ของวันเป้าหมาย
- ไม่ได้ติดตั้ง dependency ใหม่ ไม่เปลี่ยน requirements; ไม่ได้สร้าง clean environment
  ใหม่หรือรันทุก test ของ Task 2/3 เพราะไม่ได้แก้ implementation/dependency ส่วนกลาง

## ข้อจำกัดและสิ่งที่ยังต้องทำต่อ

1. Development ชุดนี้เคยถูกใช้วิจัยหลายรอบแล้ว แม้ทำ nested validation ก็ยังไม่ใช่
   independent evidence; ไม่ได้ materialize sealed labels เข้า pandas หรือ score Test
   แต่มีการอ่าน bytes ทั้งไฟล์เพื่อ SHA-256
2. Daily historical availability สมมุติที่ 18:00 ข้อมูล `retrieved_at` ที่ backfill
   พิสูจน์ publication time ในอดีตไม่ได้ Live ต้องมี `available_at` จริง
3. Minute source ยัง provisional, ขาด summary ราว 8.28% ของ eligible training rows
   และจบที่ 15:45 วันก่อน; ไม่ใช่ feature จาก closing auction วันก่อนที่ครบทั้งวัน
4. Context มีเพียงหุ้นหลักอีกตัว ยังไม่มี broad market, sector หรือ overnight data
   ที่ผ่านการตรวจ availability และ adjustment history
5. Raw corporate-action price jumps อาจกระทบ returns; ไม่มีการอ้างว่าแก้ corporate
   actions ครบแล้ว และไม่ใช้ adjustment series ที่ยังไม่ตรวจเพื่อกลบปัญหา
6. ราคาบน grid 2 บาทตั้งแต่ 400 ขึ้นไปเป็นเลขคู่ทั้งหมด ต้องแยกผลตามช่วงราคา
   และ baseline; ใน outer ADVANC มีเพียง 2 วันที่ actual close อยู่ช่วงนี้
7. ผู้เรียก API ต้องตรวจ previous exchange session จากปฏิทิน SET และส่ง session grid
   หาก clean history มาล่วงหน้า ยังไม่มี live provider/scheduler/calendar integration

ขั้นถัดไปที่ควรขออนุมัติคือ **ตรวจและรับรองแหล่งข้อมูลก่อนเพิ่ม feature รอบใหม่**:
previous-session full-day minute data, SET/sector context และข้อมูล overnight ที่มี
publication timestamps จริง แล้วตรึง experiment ใหม่ล่วงหน้า พร้อมข้อมูลประเมินใหม่
ที่ยังไม่ถูกนำมาปรับวิธี ขั้นนี้ยังไม่ได้เริ่มและไม่มีการเปิด sealed Test
