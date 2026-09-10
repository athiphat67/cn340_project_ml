# สรุปผล Task 1 pooled parity-flip V3

## ข้อสรุปก่อน

รอบนี้ **ยังไม่ถึงเป้าหมาย Accuracy 80%** และไม่มีโมเดลถูก promote ขึ้นใช้งานจริง
ผล `nested_joint` ซึ่งเป็นผลหลักที่เลือก scenario และโมเดลจาก inner folds เท่านั้น ได้
Accuracy **54.67% ทั้ง ADVANC และ KBANK** โดย sealed Test ตั้งแต่ 2026-06-12
ยังไม่ถูกเปิดหรือประเมิน

| หุ้น | Cutoff-parity baseline | nested_joint | ส่วนต่าง Accuracy | Balanced Accuracy | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| ADVANC | 52.33% | 54.67% | +2.33 จุด | 53.78% | 0.5702 |
| KBANK | 51.00% | 54.67% | +3.67 จุด | 54.73% | 0.5639 |

ช่วงความเชื่อมั่น 95% ของส่วนต่าง Balanced Accuracy คือ
`[-3.71%, +6.68%]` สำหรับ ADVANC และ `[-3.57%, +11.13%]` สำหรับ KBANK
จึงยังแยกไม่ได้ว่าส่วนเพิ่มมาจาก signal จริงหรือความผันผวนของตัวอย่าง
ค่า Holm-adjusted p-value เป็น 1.0 ทั้งคู่

## สิ่งที่ทดลองครบแล้ว

1. เปลี่ยนปัญหาจากทาย Even/Odd โดยตรงเป็นทายว่า parity ณ 15:45 จะ flip ก่อนราคาปิดหรือไม่
2. ใช้ข้อมูล 1 นาทีของ ADVANC, KBANK และหุ้นช่วย BBL, KTB, SCB, TRUE, TTB
3. เปรียบเทียบ self-only, pooled, core/full/cross-sectional features,
   long/short history และ direct/flip target รวม 7 scenario
4. เปรียบเทียบ Logistic Regression, Random Forest, Extra Trees,
   Histogram Gradient Boosting และ MLP รวม 8 specification
5. ใช้ nested expanding walk-forward: inner folds เลือกโมเดล ส่วน outer folds
   วัดผลบนอนาคตที่โมเดลไม่เคยเห็น
6. วัดผลบนวันเดียวกับชุด 10 นาทีเดิม หุ้นละ 300 วัน พร้อม block bootstrap,
   paired randomization และ Holm multiple-testing correction

ผล exploratory ที่สูงที่สุดเมื่อมองย้อนหลังคือ `pooled_flip_pooled` ของ ADVANC
56.67% และ `pooled_flip_short` ของ KBANK 56.33% แต่ห้ามเรียกสองตัวนี้ว่า champion
เพราะถูกระบุว่า “ดีที่สุด” หลังเห็น outer results และไม่ได้ชนะอย่างมีนัยสำคัญ

## เหตุผลที่ Accuracy ไม่ขึ้นถึง 80%

โจทย์เป็น parity ของ tick สุดท้ายหลัง random closing auction ไม่ใช่ทิศทางราคาทั่วไป
ข้อมูล OHLCV หนึ่งนาทีบอกเส้นทางราคาและ activity ก่อน cutoff แต่ไม่มีคำสั่งซื้อขายที่ยังค้างอยู่,
คิว bid/offer, order-flow imbalance, indicative equilibrium price/volume และ auction imbalance
ซึ่งเป็นตัวแปรที่เชื่อมโดยตรงกับราคาที่ auction จะจับคู่

หลักฐานจาก horizon audit สนับสนุนข้อจำกัดนี้: parity ของ last minute ณ 15:45
ได้ 52.33%/51.00%; ณ 16:34:59 ยังได้เพียง 44.33%/51.33%; แต่ ณ 16:40
ได้ 99.67%/100% เพราะในเวลานั้นแทบเห็นผลปิดแล้ว ตัวเลขหลังนี้เป็น contemporaneous
observation ไม่ใช่ prediction ล่วงหน้าและห้ามนำมาอ้างเป็น Accuracy ของโมเดล 15:45

ดังนั้นการเพิ่ม indicator จาก OHLCV เดิมหรือไล่ hyperparameter ต่อบน Development ชุดนี้
มีแนวโน้มเพิ่ม overfitting มากกว่าเพิ่มข้อมูลที่มีความหมาย การรับประกัน 80% จากข้อมูลชุดเดิม
จึงไม่สมเหตุสมผลทางสถิติ

## ข้อมูลใหม่ที่ควรได้ก่อนรอบต่อไป

ต้องมี historical SET Tick/order-book ที่ครอบคลุม ADVANC และ KBANK หลายปีและอย่างน้อยมี:

- event time และ sequence number
- bid/offer price และ quantity หลายระดับ
- add/change/delete order หรือ book update
- trade price, quantity และ aggressor side ถ้ามี
- market state และช่วง PRE-CLOSE
- indicative/equilibrium price และ volume ระหว่าง closing auction
- official unadjusted close และ corporate-action metadata

ได้สร้าง parser/reconstructor และทดสอบกับไฟล์ตัวอย่างทางการของ SET วันที่ 2023-04-03 แล้ว
ผ่านโดยไม่มี JSON parse error, invalid book update หรือ crossed snapshot แต่ตัวอย่างหนึ่งวัน
ใช้วัด Accuracy ไม่ได้ ดูรายละเอียดที่ `HISTORICAL_DATA_STATUS.md`

## เกณฑ์เปิด sealed Test

รอบถัดไปต้องลงทะเบียน feature/model ก่อนรัน และผ่าน Development gate ทั้งสองหุ้น:

- Accuracy อย่างน้อย 80%
- ROC-AUC อย่างน้อย 0.53
- Balanced Accuracy เพิ่มจาก baseline อย่างน้อย 3 จุด
- 95% CI ของส่วนต่างอยู่เหนือศูนย์
- ชนะอย่างน้อย 4 จาก 5 outer folds
- Holm-adjusted p-value ไม่เกิน 0.05

หากไม่ผ่าน จะไม่เปิด sealed Test และไม่ promote โมเดล

## หลักฐานตรวจสอบ

- `result/task1/task1-pooled-flip-v3/REPORT.md` — ผลหลัก
- `result/task1/task1-pooled-flip-v3/metrics.csv` — metrics ทุก scenario
- `result/task1/task1-pooled-flip-v3/paired_comparisons.csv` — paired tests
- `result/task1/task1-pooled-flip-v3/verification.json` — 134 checks ผ่านทั้งหมด
- `data/processed/task1-pooled-flip-v3/manifest.json` — lineage/checksum/data audit
- `data/processed/task1-pooled-flip-v3/feature_catalog.csv` — สมการและที่มาของ feature

