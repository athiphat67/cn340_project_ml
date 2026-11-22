# ทดลอง 8–12 features — 2026-10-17

รอบนี้ทดลองชุดที่กำหนดไว้ล่วงหน้า 8, 10 และ 12 ตัว เปรียบเทียบไม่ปรับสเกล,
StandardScaler และ RobustScaler โดยใช้ข้อมูลและวันประเมินเดียวกับรุ่นก่อน
ชื่อ balanced หมายถึงครอบคลุมตัวแปรหลายกลุ่ม ไม่ได้เปลี่ยน target หรือ class weights

## Feature และสูตร

`t` คือวันเป้าหมาย `C/O/H/L/V` เป็น raw official daily data และทุกค่าด้านล่าง
ใช้เฉพาะ session ก่อน `t` ที่จบแล้ว ราคาปิดวันเป้าหมายใช้เป็น label เท่านั้น

| ลำดับ | Feature | สูตร/ความหมาย | เริ่มใช้ในชุด |
|---:|---|---|---:|
| 1 | `position_mod2_sin` | `sin(pi*(C[t-1]%2))`, จัดการ machine-epsilon zeros | 8 |
| 2 | `position_mod2_cos` | `cos(pi*(C[t-1]%2))`, พิกัดคู่กับ sine | 8 |
| 3 | `atr_baht_20` | ค่าเฉลี่ย true range 20 sessions ณ t-1 หน่วยบาท | 8 |
| 4 | `previous_move_atr20` | `(C[t-1]-C[t-2])/ATR20[t-1]` | 8 |
| 5 | `momentum5_atr20` | `(C[t-1]-C[t-6])/ATR20[t-1]` | 8 |
| 6 | `previous_close_location` | `(C-L)/(H-L)` ของ t-1 | 8 |
| 7 | `relative_log_volume20` | `log1p(V)-log1p(mean(V,20))` ณ t-1 | 8 |
| 8 | `odd_balance20` | `2*mean(floor(C)%2,20)-1` ณ t-1 | 8 |
| 9 | `previous_body_atr20` | `(C[t-1]-O[t-1])/ATR20[t-1]` | 10 |
| 10 | `volatility_ratio5_20` | std ของ price changes 5 sessions หาร std 20 sessions ณ t-1 | 10 |
| 11 | `parity_switch20` | อัตราสลับ integer parity ของ 20 sessions ก่อนหน้า | 12 |
| 12 | `peer_momentum5_atr20` | momentum5/ATR20 ของหุ้นหลักอีกตัว ณ session ก่อนหน้า | 12 |

True range คือ `max(H-L, abs(H-Cprev), abs(L-Cprev))` ทุก rolling calculation
shift ก่อนวันเป้าหมาย reindex ตาม session grid ก่อนทำ lag เพื่อไม่ข้ามวันที่ข้อมูลเสีย
ตัวหารศูนย์เป็น missing และใช้ training median ภายใน fold; ไม่แก้ราคาดิบ
Peer เป็น ADVANC/KBANK อีกตัวเท่านั้น ไม่อ้างว่าเป็น SET หรือ sector index

มี candidate pool 12 ตัวจริง ไม่ได้สร้าง 54 ตัวแล้วซ่อนคอลัมน์ หาก training-only
constant/correlation filter ตัดบางตัว จำนวนที่ estimator รับจริงอาจต่ำกว่าชื่อ profile
รายชื่อ retained features ถูกบันทึกแยกทุก fold และ final refit ใน manifest

## การทดลองและข้อมูล

- `floor(raw official close) % 2`, Even=0, Odd=1, ทำนายก่อน 08:30 Asia/Bangkok
- เฉพาะ SETSMART official daily 2021-01-04 ถึง 2026-06-11 ตาม checksum เดิม
- Warm-up 60 sessions แล้วเหลือ 1,256 ตัวอย่างต่อหุ้น (2021-03-31..2026-06-11)
- 12 features ไม่มี missing ใน eligible dataset รอบนี้ แต่ pipeline ยังรองรับ missing
- 3 profiles × 3 scalers × 4 model families = 36 ML candidates พร้อม baseline สองตัว
- Logistic Regression, Random Forest, Histogram Gradient Boosting และ sklearn MLP
  ใช้พารามิเตอร์เดียวกับรอบก่อน ไม่เปลี่ยน grid หลังเห็น outer scores
- Inner 2×60, outer 4×100, gap 1 session, seed 340, threshold 0.5
- เลือกด้วย accuracy และใช้ balanced accuracy เป็น tie-break ภายใน training เท่านั้น
- แต่ละ feature-count/scaler condition เลือก model ผ่าน inner folds ของตัวเอง
- ทุกรอบ fit imputer/filter/scaler เฉพาะ training และประเมินบนวันเดียวกัน 400 วัน
- Sealed labels ตั้งแต่ 2026-06-12 ไม่ถูก materialize เข้า pandas หรือ score Test
  แต่ checksum อ่าน bytes ของ source ทั้งไฟล์โดยไม่ประเมิน labels เช่นเดียวกับรุ่นเดิม

ตารางเปรียบเทียบแต่ละเงื่อนไขเป็น workflow ที่เลือก model family ภายใน inner folds
จึงอาจสะท้อนทั้งผลของ scaler และการเลือกโมเดลที่เปลี่ยนไป หากต้องการเทียบ scaler
โดยตรึง model family ให้ดู fixed candidates ใน `candidate_summary.csv` เพิ่มเติม

## ผลประเมิน

Accuracy บน outer Development 400 วันต่อหุ้น วันเดียวกันทุกเงื่อนไข:

| Features | Scaling | ADVANC | KBANK |
|---:|---|---:|---:|
| 8 | ไม่ปรับสเกล | 49.75% | 45.75% |
| 8 | StandardScaler | 48.50% | 42.75% |
| 8 | RobustScaler | 48.00% | 47.25% |
| 10 | ไม่ปรับสเกล | 49.75% | 43.00% |
| 10 | StandardScaler | 51.50% | 46.75% |
| 10 | RobustScaler | 52.50% | 44.75% |
| 12 | ไม่ปรับสเกล | 50.00% | 49.50% |
| 12 | StandardScaler | 50.75% | 47.50% |
| 12 | RobustScaler | 50.00% | 44.75% |

ทุก conditional workflow เก็บจำนวน features จริงเท่ากับ 8/10/12 ตาม profile
ในทุก outer fold ไม่มี candidate ที่ล้มเหลวหรือไม่ converge ทั้ง inner/outer/final

Normalization ไม่ช่วยทุกกรณี: ADVANC ชุด 10 ตัว + RobustScaler เพิ่ม 2.75 จุดเปอร์เซ็นต์
จากไม่ scaling (paired moving-block 95% interval +0.25 ถึง +5.50 จุด) ขณะที่
ADVANC ชุด 8 ตัว + RobustScaler ลด 1.75 จุด (-3.51 ถึง -0.49 จุด)
และ KBANK ชุด 12 ตัว + RobustScaler ลด 4.75 จุด (-8.25 ถึง 0.00 จุด)
นี่เป็น exploratory intervals ไม่ได้แก้ multiple comparisons และไม่ลบปัญหา
การใช้ Development ซ้ำ ห้ามตีความแถวที่ดีขึ้นเป็นหลักฐานชนะใน independent Test

ตารางต่อไปนี้แยก overall workflow ซึ่งให้ inner folds เลือกทั้ง profile/scaler/model
พร้อม baseline ออกจากตาราง conditional ด้านบน ไม่หยิบแถว outer สูงสุดมาประกาศผู้ชนะ:

| Workflow / baseline | ADVANC | KBANK |
|---|---:|---:|
| รุ่นใหญ่รอบแรก | 49.75% | 48.50% |
| รุ่น compact 2–3 ตัว v2 | 52.75% | 47.25% |
| รุ่น balanced 8–12 ตัวรอบนี้ | 49.25% | 42.50% |
| Training-majority baseline | 53.00% | 45.00% |
| ทายเหมือน integer parity วันก่อน | 51.25% | 47.75% |

รุ่นใหม่เทียบ compact workflow ลดลง 3.50 จุดสำหรับ ADVANC (95% interval
-7.26 ถึง +0.75 จุด) และ 4.75 จุดสำหรับ KBANK (-11.00 ถึง +0.25 จุด)
Balanced accuracy ของ workflow ใหม่คือ 46.73% และ 42.47% ตามลำดับ
Majority baseline เลือกคลาสจาก training ของแต่ละ fold ไม่เลือกคลาสจาก outer labels

Final refit ที่เลือกด้วย inner folds บน Development เต็มชุด:

- ADVANC: `balanced10/forest/none`, retained 10 ตัว ไม่ใช่แถว 10 ตัว + RobustScaler
  ที่ได้ outer score สูงสุดในตาราง; ห้ามนำ 52.50% ไปอ้างเป็น score ของ final refit นี้
- KBANK: `position/majority`, retained ML features 0 ตัว เพราะ baseline ชนะการเลือก
  รอบสุดท้าย ไม่ใช่โมเดล ML 8–12 ตัว และไม่ใช่ผลจากการลด profile ลงเหลือศูนย์

ข้อสรุป: ได้ทดลอง 8–12 ตัวพร้อมสูตรที่อธิบายได้จริง แต่ยังไม่มีเหตุผลให้เลื่อนรุ่นนี้
แทนรุ่นก่อน แถวที่สูงสุดในแต่ละหุ้นเป็นเพียงผลสังเกต ไม่ใช่การเลือกเพื่อ deployment
ขั้นถัดไปที่เสนอให้อนุมัติคือวิเคราะห์ความเสถียรของแต่ละ feature/model ข้ามช่วงเวลา
และออกแบบการทดลองที่ตรึงทางเลือกให้น้อยลงก่อนประเมินอิสระ ยังไม่เริ่มขั้นนั้นในรอบนี้

## Reproduce และส่งต่อ

```powershell
.\.venv\Scripts\python.exe -m src.task1.preopen_v3.train --config src/task1/preopen_v3/config_balanced.json --without-minutes --output result/task1/task1-preopen-v3-balanced812-normalization-v1
```

ต้องเปลี่ยนชื่อ output หากมีอยู่แล้ว ไม่เขียนทับผลเดิม Bundle ใช้กับ API/CLI เดิม
โดยส่ง daily history ที่ตรวจ source/availability แล้ว ไม่ต้องส่ง minute input
Live ต้องมี available_at จริงและยืนยัน previous exchange session จากปฏิทิน

ไฟล์สำคัญใน output คือ `normalization_summary.csv`,
`normalization_paired_comparisons.csv`, `candidate_summary.csv`,
`reference_comparisons.json` (เทียบ workflow 2–3 ตัว), `manifest.json`,
`feature_dictionary.csv`, `feature_schema.json`, `REPORT.md` และ model bundle

Smoke replay ของ bundle รอบนี้:

```powershell
.\.venv\Scripts\python.exe -m src.task1.preopen_v3.predict --bundle result/task1/task1-preopen-v3-balanced812-normalization-v1 --daily data/processed/task1-provisional/master_prices_v1_1.parquet --date 2026-06-12 --previous-session 2026-06-11 --replay-at 2026-06-12T08:00:00+07:00 --output result/task1/task1-preopen-v3-balanced812-normalization-v1/replay_smoke.json
```

ผ่านทั้งสองหุ้น ใช้ input ถึง 2026-06-11 เท่านั้น ไม่อ่าน actual close ของวันเป้าหมาย
ผลถูกระบุ `HISTORICAL_REPLAY_NOT_LIVE`; ไม่ใช่คะแนน Test หรือคำทำนาย live
ไฟล์ replay เดิมห้ามเขียนทับ หากทวนซ้ำต้องเปลี่ยนชื่อ output

## ข้อจำกัด

Development นี้ถูกใช้ทดลองหลายรอบ แม้ทำ nested folds ก็ยังไม่ใช่ independent Test
เวลาที่ข้อมูลย้อนหลังพร้อมใช้สมมุติเป็น 18:00 ของ session นั้น ไม่ใช่หลักฐาน
publication time จริง; raw corporate actions ยังต้องตรวจเพิ่มเติม
ผลของ normalization ต้องดูคู่กับ baseline และความเสถียรของแต่ละช่วง ไม่เลือก
แถวที่สูงที่สุดจากตารางหลายเงื่อนไขแล้วอ้างเป็นความแม่นของโมเดลสุดท้าย

## การตรวจสอบ

- Python 3.11.9: preopen_v3 tests ผ่าน 46 ข้อ รวม balanced tests ใหม่ 8 ข้อ
- Regression tests: preopen_v1 ผ่าน 12, preopen_v2 ผ่าน 2 และ legacy target ผ่าน 5
  รวม targeted tests 65 ข้อ; ไม่ได้รัน tests ทุกงานของ Task 2/3
- Import check ตาม CI และ `python -m compileall -q src` ผ่าน
- Replay bundle รุ่นใหญ่และรุ่น compact v2 ให้ probability เหมือนผลที่บันทึกเดิมทุกค่า
- Bundle ใหม่ผ่าน checksum/config/code hash, schema 12 ตัว, conditional comparisons
  18 แถวครบแถวละ 400 วัน และตรวจว่า fold/date/label ตรงกันทุกเงื่อนไข
- Bundle ใหม่ load/replay ผ่าน; `git diff --check` และ local documentation links ผ่าน
- ไม่ติดตั้ง dependencies ใหม่หรือสร้าง clean environment เพราะ requirements ไม่เปลี่ยน

ไฟล์ที่เปลี่ยนในรอบนี้: `features.py`, `train.py`, `README.md`,
`FEATURE_DICTIONARY_TH.md`; เพิ่ม `config_balanced.json`, เอกสารนี้ และ
`tests/task1/preopen_v3/test_balanced.py`. ไม่เปลี่ยน dependencies, raw data,
target/cutoff/split ของทีม หรืองานที่แก้ค้างอยู่ และไม่ commit/push/แก้ remote
