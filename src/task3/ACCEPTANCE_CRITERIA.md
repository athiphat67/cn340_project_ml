# Task 3 — Frozen Model Acceptance Criteria

เอกสารนี้ freeze เส้นชัยสำหรับการเลือกโมเดล Task 3 จากผล Phase 4 ก่อนเริ่มพัฒนา feature,
training และ tuning โมเดลจริง เป้าหมายคือทำนาย raw closing price หน่วย THB แยกโมเดลต่อ
symbol โดยใช้ **delta parameterization** แล้ว reconstruct กลับเป็นระดับราคาก่อนวัดผล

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

## เกณฑ์รับโมเดล

โมเดลต้องผ่านครบทั้งสาม gate ต่อ symbol จึงถือว่าชนะ baseline:

1. **Statistical gate:** paired bootstrap บน validation absolute-error difference
   `|e_naive| - |e_model|` จำนวน 2,000 รอบ ใช้ configured base seed (`42`) และ percentile
   CI 95% โดยขอบล่างของ CI ต้องมากกว่า `0`
2. **Practical gate:** validation skill score ต้องไม่น้อยกว่า `0.02` หรือ MAE ดีกว่า naive
   อย่างน้อย 2%
3. **Stability gate:** ใช้ `TimeSeriesSplit(n_splits=5)` และ seed `42, 43, 44`; median skill
   ข้าม fold × seed ต้องไม่น้อยกว่า `0.02`, skill ต้องเป็นบวกอย่างน้อย 4 จาก 5 fold และ
   standard deviation ของ skill ข้าม seed ต้องไม่เกิน `0.02`

ลำดับตัดสินคือ statistical → practical → stability และไม่มี gate ใดทดแทนกันได้ ถ้าไม่มี
candidate ใดผ่านครบ ให้เลือก naive เป็น production model และรายงานว่าโมเดล ML ยังไม่ชนะ
baseline ห้ามเลือกจาก test หรือปรับเกณฑ์ย้อนหลัง

## Parameterization decision

เลือก `delta` สำหรับทั้ง ADVANC และ KBANK จาก validation โดยใช้ feature `close_prev`, split,
seed และโมเดลอ้างอิงชุดเดียวกัน แล้ววัดบนราคาที่ reconstruct แล้ว

| Symbol | Median MAE level | Median MAE delta | Delta relative gain | Decision |
|---|---:|---:|---:|---|
| ADVANC | 16.20984297 | 2.87783659 | 82.25% | delta |
| KBANK | 1.38901093 | 1.31313449 | 5.46% | delta |

ผล Phase 4 ยังไม่มี reference model ใดผ่านเกณฑ์ชนะ naive การเลือก delta เป็นเพียงการเลือก
รูปแบบ target สำหรับ Phase ถัดไป ไม่ใช่การอนุมัติโมเดล production

## Interpretation limits และ freeze policy

- paired row bootstrap ไม่ได้รักษา autocorrelation ของ time series จึงเป็นเกณฑ์ขั้นต่ำและ
  ต้องผ่าน stability gate ควบคู่กัน
- MAPE บน price level อาจดูต่ำเพียงเพราะตัวหารเป็นราคาที่มีขนาดใหญ่ และ R² อาจดูสูงจาก
  trend/autocorrelation จึงห้ามใช้สองค่านี้แทน MAE skill และ acceptance gates
- test ยังคงปิดผนึกจนถึง Phase 10 และไม่ได้ใช้สร้างตัวเลขในเอกสารนี้
- กฎ, threshold, จำนวน bootstrap, fold และ seed ในเอกสารนี้จะไม่ถูกแก้หลัง Phase 7 เริ่ม
  หากมีเหตุผลจำเป็นต้องเปลี่ยน ต้องขออนุมัติทีม บันทึกเหตุผล และตรวจประวัติด้วย `git log`
