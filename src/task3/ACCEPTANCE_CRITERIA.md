# Task 3 — Frozen Model Acceptance Criteria

เอกสารนี้เป็น protocol รุ่นที่อนุมัติวันที่ `2026-08-26` **ก่อนเริ่ม implement Phase 5 และก่อน
เริ่ม Phase 7** โดยแทน protocol รุ่นแรกที่ใช้ row-wise bootstrap และ row-count
`TimeSeriesSplit` การแก้ครั้งนี้เกิดจาก research review ก่อนทดลอง feature จึงยังไม่ได้อาศัยผล
ของ candidate model ใหม่ เป้าหมายคือทำนาย raw closing price หน่วย THB แยกโมเดลต่อ symbol
ด้วย **delta parameterization** แล้ว reconstruct กลับเป็นระดับราคาก่อนวัดผล

## Frozen baseline values

ค่าด้านล่างมาจาก canonical Phase 4 run `20260826T135434776969Z` และต้องนำไปใช้ต่อโดย
ไม่คำนวณ MASE scale ใหม่ใน Phase 7, 8 หรือ 10

| Symbol | Naive MAE train | Naive MAE valid | Frozen MASE scale |
|---|---:|---:|---:|
| ADVANC | 1.77278072 | 2.40705128 | 1.7727807172 |
| KBANK | 1.85655497 | 1.29930796 | 1.8565549677 |

Naive prediction คือ `close_(t-1)` ส่วน MASE scale คือ mean absolute delta จาก train
ของ symbol เดียวกันเท่านั้น ค่า MASE ต่ำกว่า 1 ไม่ได้แปลว่าชนะ naive บน split ปัจจุบัน;
การชนะ naive วัดด้วย skill score `1 - MAE_model / MAE_naive` บน split เดียวกัน

## Frozen train rolling-origin protocol

ใช้ shared date-based expanding window 5 folds จาก union ของ train dates ทั้งสอง symbol
แต่ละ symbol ใช้แถวที่มีอยู่จริงในช่วงและบันทึก row count ต่อ fold

| Fold | Train | Fold-validation |
|---|---|---|
| 1 | `2016-08-25`–`2017-10-18` | `2017-10-19`–`2018-12-17` |
| 2 | `2016-08-25`–`2018-12-17` | `2018-12-18`–`2020-02-14` |
| 3 | `2016-08-25`–`2020-02-14` | `2020-02-17`–`2021-04-21` |
| 4 | `2016-08-25`–`2021-04-21` | `2021-04-22`–`2022-06-24` |
| 5 | `2016-08-25`–`2022-06-24` | `2022-06-27`–`2023-08-25` |

ใช้ `gap=0` สำหรับ one-step delta และ causal lagged features ปัจจุบัน ทุก learned preprocessing
ต้อง fit ใหม่บน fold-train เท่านั้น Stochastic models ใช้ seeds `42, 43, 44`; deterministic
model รันหนึ่งครั้งและให้ seed standard deviation เป็นศูนย์โดยนิยาม

## Validation access และ trial budget

1. Screen feature bundles F0–F4 ด้วย Ridge configuration เดียวบน train folds เท่านั้น
2. เปรียบเทียบ Ridge, Random Forest, Gradient Boosting และ MLP ด้วย bundle ที่ freeze ต่อ symbol
3. Phase 8 search ได้ไม่เกิน 12 hyperparameter configurations ต่อ symbol จากไม่เกิน
   2 families โดยรวม default configurations ที่มาจาก Phase 7 แล้ว และใช้ ordered search
   spaces ที่ freeze ใน `MODEL_DEVELOPMENT_GUIDE.md` §8.2
4. Freeze finalists ไม่เกิน 2 configurations ต่อ symbol พร้อม checksums ก่อน external valid
5. ประเมิน finalists บน valid ใน batch เดียวและบันทึก `validation_access_ledger.json`
6. ห้ามกลับไป search ใหม่หลังเห็น valid หากทำต้องประกาศ protocol deviation และ valid
   ไม่ถือเป็น unbiased confirmation อีก
7. Ledger ต้องบันทึก canonical Phase 4 validation access ไว้ด้วย และต้อง freeze
   `slice_spec.json` จาก train ก่อน Phase 10: volatility percentiles 33.3/66.7 ต่อ symbol
   และ `prev_gap_days` bins `1`, `2–3`, `>=4`

## เกณฑ์รับโมเดล

โมเดลต้องผ่านครบทั้งสาม gate ต่อ symbol จึงถือว่าชนะ baseline:

1. **Statistical gate:** เรียง difference series
   `d_t = |e_naive,t| - |e_model,t|` ตาม `trade_date` แล้วทำ circular moving-block bootstrap
   2,000 รอบ, block length 5 trading rows, seed 42, percentile CI 95% ขอบล่างของ CI ของ
   `mean(d_t)` ต้องมากกว่า `0`
2. **Practical gate:** validation skill score ต้องไม่น้อยกว่า `0.02` หรือ MAE ดีกว่า naive
   อย่างน้อย 2%
3. **Stability gate:** บน train folds ด้านบน median skill ข้าม fold × seed ต้องไม่น้อยกว่า
   `0.02`, fold-level median skill ข้าม seeds ต้องเป็นบวกอย่างน้อย 4 จาก 5 folds และ
   standard deviation ของ **per-seed median-fold skill** ต้องไม่เกิน `0.02`

ลำดับตัดสินคือ statistical → practical → stability และไม่มี gate ใดทดแทนกันได้ ถ้ามีหลาย
candidate ผ่านและ validation skill ต่างกันน้อยกว่า `0.002` ให้เลือกตัวที่ง่ายกว่า ถ้าไม่มี
candidate ใดผ่านครบ ให้เลือก naive เป็น production fallback และรายงานว่าโมเดล ML ยังไม่ชนะ
baseline ห้ามเลือกจาก test หรือปรับเกณฑ์ย้อนหลัง

Moving-block bootstrap รักษา serial dependence ระยะสั้นได้ดีกว่า row-wise bootstrap แต่
block length 5 ยังเป็นสมมติฐาน ไม่ใช่หลักฐานเด็ดขาด จึงต้องรายงาน CI ควบคู่ practical และ
stability gates

## Parameterization decision

เลือก `delta` สำหรับทั้ง ADVANC และ KBANK จาก validation ใน Phase 4 โดยใช้ feature
`close_prev`, split, seed และโมเดลอ้างอิงชุดเดียวกัน แล้ววัดบนราคาที่ reconstruct แล้ว

| Symbol | Median MAE level | Median MAE delta | Delta relative gain | Decision |
|---|---:|---:|---:|---|
| ADVANC | 16.20984297 | 2.87783659 | 82.25% | delta |
| KBANK | 1.38901093 | 1.31313449 | 5.46% | delta |

ผล Phase 4 ยังไม่มี reference model ใดผ่านเกณฑ์ชนะ naive การเลือก delta เป็นเพียงการเลือก
รูปแบบ target สำหรับ Phase ถัดไป ไม่ใช่การอนุมัติโมเดล production และ Phase 7 ไม่รัน level
ซ้ำเพื่อเลือก candidate

## Interpretation limits และ freeze policy

- MAPE บน price level อาจดูต่ำเพียงเพราะตัวหารเป็นราคาที่มีขนาดใหญ่ และ R² อาจดูสูงจาก
  trend/autocorrelation จึงห้ามใช้สองค่านี้แทน MAE skill และ acceptance gates
- price prediction correlation กับ `close_(t-1)` ใกล้ 1 เป็นสิ่งที่คาดได้ ต้องดู predicted-delta
  diagnostics และ skill เพิ่มก่อนสรุปว่าโมเดลมีข้อมูลเหนือ naive
- test ยังคงปิดผนึกจนถึง Phase 10 และไม่ได้ใช้สร้างตัวเลขในการแก้ protocol ครั้งนี้
- หลังเริ่ม Phase 7 ห้ามแก้กฎ, threshold, bootstrap, folds, seeds, bundles หรือ trial budget
  หากจำเป็นต้องเปลี่ยน ต้องขออนุมัติทีม บันทึกเหตุผล/จำนวน valid peeks และตรวจด้วย `git log`
