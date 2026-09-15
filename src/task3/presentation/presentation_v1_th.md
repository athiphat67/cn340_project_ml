# Presentation v1.1 — Task 3: Closing Price Prediction for ADVANC and KBANK

เอกสารนี้เป็นเนื้อหาหลักสำหรับการนำเสนอ 5 สไลด์ ใช้เวลาพูดประมาณ 4–5 นาที โดยเน้นโจทย์ของโมเดล พัฒนาการของงาน การเลือกฟีเจอร์และโมเดล และผลบน final test

## 1. Task 3 — Prediction Contract และ Objective

### ใจความหลัก

Task 3 เป็นงาน Regression สำหรับทำนายราคาปิดอย่างเป็นทางการของ `ADVANC` และ `KBANK` ภายในวันซื้อขายเดียวกัน โดยใช้เฉพาะข้อมูลที่พร้อมใช้ภายในเวลา 15:59 น. และต้องสร้างคำทำนายก่อนเวลา 16:00 น.

### Prediction contract

| รายการ | ข้อกำหนด |
|---|---|
| หุ้น | ADVANC และ KBANK โดยสร้างโมเดลแยกต่อหุ้น |
| Input cutoff | 15:59 น. ตามเวลาไทย |
| Forecast origin | ราคาปิดของแท่ง 1 นาทีล่าสุดที่จบไม่เกิน cutoff เรียกว่า \(L_t\) |
| Target | ราคาปิดอย่างเป็นทางการของ SET ในวันเดียวกัน เรียกว่า \(C_t\) |
| Output | ราคาต่อหุ้น หน่วยบาท แบบ raw-unadjusted |
| Prediction deadline | ก่อน 16:00 น. |
| Primary metric | RMSE ของราคาปิด หน่วยบาท |

### Primary baseline

`B0_NO_CHANGE` ทำนายว่าราคาปิดจะเท่ากับราคาล่าสุดก่อน cutoff:

\[
\widehat C_t^{B0}=L_t
\]

B0 เป็น baseline ที่แข็งแรงสำหรับโจทย์ระยะสั้น เพราะหลายวัน official close เท่ากับหรือใกล้กับราคาก่อน cutoff โมเดล ML จึงต้องลด RMSE ให้ได้มากกว่าการทายว่า “ราคาไม่เปลี่ยน”

บน development population ของ v5 ราคาปิดเท่ากับ \(L_t\) พอดี 40.5% ของวันสำหรับ KBANK และ 36.7% สำหรับ ADVANC ส่วน 88.5% และ 89.1% ของวันตามลำดับปิดภายในหนึ่ง tick จาก \(L_t\) ตัวเลขนี้อธิบายว่าทำไม baseline ที่ไม่ fit โมเดลจึงแข่งขันได้ดี

ระบบสร้างโมเดลแยกต่อหุ้น เพราะ KBANK ใช้ขั้นราคา 0.50 บาทตลอดช่วงข้อมูล ขณะที่ ADVANC เคลื่อนจากช่วงขั้นราคา 0.50 บาทไปสู่ 1.00 บาทเป็นส่วนใหญ่ ความต่างด้านระดับราคาและ tick size ทำให้ error หน่วยบาทของสองหุ้นไม่ควรถูกรวมเป็นคะแนนเดียว

### Research question

> จากข้อมูลที่พร้อมใช้จริงภายในเวลา 15:59 น. โมเดลสามารถทำนาย official close ของ ADVANC และ KBANK ให้มี RMSE ต่ำกว่า B0 no-change baseline บนข้อมูลอนาคตที่ไม่เคยใช้พัฒนาโมเดลได้หรือไม่

### เหตุผลที่โจทย์นี้ยาก

- Official close เกิดจาก closing auction หลัง cutoff ซึ่งโมเดลยังมองไม่เห็น
- วันจำนวนมากมี closing gap เป็นศูนย์ ทำให้ B0 ทำนายถูกพอดีโดยไม่ต้องเรียนรู้
- Signal ระยะสั้นมีขนาดเล็กและเปลี่ยนตามเวลา จึงต้องประเมินแบบ chronological

### ประโยคสรุปสำหรับพูด

“Task 3 ทำนายราคาปิดของ ADVANC และ KBANK โดยใช้ข้อมูลถึง 15:59 และส่งคำทำนายก่อน 16:00 เราวัดผลด้วย RMSE และตั้งคำถามหลักว่าโมเดล ML จะชนะกฎง่าย ๆ ที่ทายว่าราคาไม่เปลี่ยนได้หรือไม่”

---

## 2. Development v3 → v4 → v5: Signal → Trust → Generalization

### สามคำถามที่ขับเคลื่อนแต่ละเวอร์ชัน

| Version | คำถาม | สิ่งที่เปลี่ยน | บทเรียน |
|---|---|---|---|
| v3 | **Can we find signal?** | ใช้แท่ง 10 นาที ฟีเจอร์จำนวนมาก และ classical ML ร่วมกับ MLP | พบ development signal ที่ควรตรวจต่อ แต่ยังไม่ใช่หลักฐานว่า generalize |
| v4 | **Can we trust it?** | เปลี่ยนเป็นแท่ง 1 นาที ขยาย feature/model search และเพิ่ม later chronological holdout | ข้อได้เปรียบไม่คงอยู่ในบล็อกเวลาถัดมา จึงยังเชื่อผลเดิมไม่ได้ |
| v5 | **Does it generalize?** | เริ่ม evidence ใหม่ ใช้ sealed data ลดเหลือ 11 scale-free features เปรียบเทียบ 13 procedures และทำ nested tuning | Freeze ระบบก่อนเปิด untouched final test เพื่อวัดผลนอกช่วงพัฒนา |

### ความต่างเชิงเทคนิค

| แกน | v3 | v4 | v5 |
|---|---|---|---|
| Intraday data | แท่ง 10 นาที ราคาฐานปิดเวลา 15:50 | แท่ง 1 นาที ใช้ได้ถึง bar ที่ปิด 15:59 | แท่ง 1 นาที พร้อม physical separation ระหว่าง development และ final |
| Target | Arithmetic closing gap \(C_t-L_t\) | Arithmetic closing gap | ทดลอง T0 raw close, T1 gap, T2 simple return และ T3 log return ก่อนใช้ T3 ใน v5.2 |
| Features | สูงสุด 37 ตัวสำหรับ ADVANC และ 45 ตัวสำหรับ KBANK | ชุดที่ procedure เลือกมีประมาณ 32–52 ตัว | F0 7 ตัว + F1 4 ตัว รวม 11 scale-free features |
| Models | Fixed classical ladder และ MLP | เพิ่ม hurdle, ordinal, Elastic Net, PLS, Huber MLP และ ensemble | 13 procedures จาก Linear, Tree/Boosting, ANN และ Sequence |
| Validation | Forward-only walk-forward สามช่วง รวม 510 OOF rows ต่อหุ้น | Inner selection ในแต่ละ block แล้วตรวจ procedure บน later F3 holdout | 4 expanding outer folds, nested tuning, robustness, freeze และ final test |

### v3: Can we find signal?

- ใช้ข้อมูล intraday แบบ 10 นาที ทำให้ราคาฐานล่าสุดมาจากแท่งที่ปิดเวลา 15:50
- ใช้ broad feature registry ครอบคลุม own-price history, peer information และ wavelet features
- เปรียบเทียบ classical models เช่น Ridge, SVR, Extra Trees และ Gradient Boosting พร้อม MLP
- ผลบน development ชี้ว่ามี predictive signal แต่ยังไม่ตอบว่าสัญญาณจะอยู่รอดในช่วงเวลาที่ใหม่กว่า

### v4: Can we trust it?

- เปลี่ยนเป็นข้อมูล 1 นาทีและใช้ราคาที่ใกล้ cutoff มากขึ้น ทำให้ forecast horizon สั้นลง
- ขยายการค้นหาทั้ง feature families, hurdle/ordinal models, Huber MLP และ ensemble
- เลือก feature และ model ภายใน training block แล้วนำ procedure เดิมไปตรวจบน later chronological holdout
- เมื่อข้อได้เปรียบไม่คงอยู่ในช่วงถัดมา v4 แสดงว่าผล development ที่ดีอาจเกิดจากช่วงเวลาและกระบวนการเลือก

### v5: Does it generalize?

- เริ่มหลักฐานใหม่โดยไม่ใช้อันดับโมเดลจาก v3–v4 ในการเลือก final system
- แยก development data ออกจาก sealed final data และล็อก prediction contract ก่อนทดลอง
- Screen target, information source และ feature family ทีละขั้น
- ลด feature universe จากหลายสิบตัวเหลือ 11 scale-free features
- เปรียบเทียบ 13 model procedures ภายใต้ input และ folds เดียวกัน
- ใช้ nested chronological tuning, robustness checks และ final freeze ก่อนเปิด final test หนึ่งครั้ง

### เหตุผลของการเปลี่ยนเวอร์ชัน

```text
v3 พบ signal บน development
v4 ตรวจว่าสัญญาณน่าเชื่อถือข้ามเวลาหรือไม่
v5 วัด generalization หลัง freeze ระบบทั้งหมด
```

### ประโยคสรุปสำหรับพูด

“v3 ถามว่าเราหา signal ได้หรือไม่ v4 ถามว่า signal นั้นเชื่อถือได้เมื่อเวลาเปลี่ยนหรือไม่ เมื่อผลไม่คงอยู่ v5 จึงเริ่มหลักฐานใหม่ ลด feature set ล็อกทุกการตัดสินใจ และเปิด final test เพียงครั้งเดียวเพื่อวัด generalization”

---

## 3. From Baseline to Features: กระบวนการทำงานที่ขับเคลื่อนด้วยหลักฐาน

### จุดเริ่มต้นหลังรับส่งข้อมูล

> Task 3 เริ่มจาก validated canonical dataset ที่ shared data pipeline ตรวจและส่งมอบแล้ว จากนั้นจึงสร้างหลักฐานฝั่ง ML ทีละ milestone

การทำความสะอาด raw data, การตรวจ schema, duplicates และ canonicalization อยู่ในขั้นตอนของ Data team ส่วน ML workflow เริ่มจากตั้งหลักว่าจะวัดผลอย่างไร แล้วจึงตรวจว่าข้อมูลเพิ่มเติมช่วยหรือไม่ ก่อนทดสอบว่าควรสร้างตัวแทนของข้อมูลเป็นฟีเจอร์แบบใด

### Decision flow: M1 → M2 → M3

| Milestone | คำถาม | สิ่งที่ทดสอบ | Output ที่ส่งต่อ |
|---|---|---|---|
| **M1 — ตั้งหลักวัดผล** | ไอเดียใน milestone ถัดไปจะถูกตัดสินด้วยอะไร? | End-to-end baseline pipeline, B0 no-change, metrics และ 4 chronological folds | Reference ที่ reproduce ได้สำหรับการเปรียบเทียบทั้งหมด |
| **M2 — ตรวจว่าข้อมูลเพิ่มช่วยไหม** | การเพิ่มแหล่งข้อมูลทำให้ทำนายดีขึ้นหรือไม่? | ข้อมูลหุ้นเป้าหมาย แล้วเพิ่ม market, sector composite และ individual peers | `D0_TARGET_STOCK_ONLY` สำหรับทั้งสองหุ้น |
| **M3 — ตรวจว่าฟีเจอร์ที่สร้างช่วยไหม** | การแปลงข้อมูลที่เลือกแล้วช่วยดึง signal เพิ่มได้หรือไม่? | F1 momentum/reversal, F2 volatility structure และ F3 activity/microstructure เทียบกับ F0 parent | `F0 + F1` รวม 11 features |

ลำดับนี้แยกการตัดสินสามเรื่องออกจากกันให้ชัดเจน คือ **วัดอย่างไร**, **ใช้ข้อมูลอะไร** และ **แปลงข้อมูลนั้นอย่างไร** โดย milestone ถัดไปเปลี่ยนทีละหนึ่งชั้น และล็อก output ที่รับจาก milestone ก่อนหน้าไว้

### M1 — ตั้งหลักวัดผล

M1 เริ่มจากรันระบบทำนายแบบ end-to-end ที่ง่ายที่สุด `B0_NO_CHANGE` แทนกฎว่า official close จะเท่ากับราคาล่าสุดที่มีก่อน 15:59 ส่วน train-mean และ linear F0 baselines ใช้ตรวจว่าการเรียนรู้ค่าปรับช่วยเพิ่มคุณค่าหรือไม่

Milestone นี้ล็อก comparison population, RMSE ในหน่วยราคา และ 4 expanding chronological folds การผ่าน M1 หมายถึง pipeline สร้าง prediction ได้ครบ ค่าทั้งหมด finite และรันซ้ำได้ผลเดิม ไม่ได้หมายความว่า learned model ต้องชนะ B0 แล้ว Output ของ M1 จึงกลายเป็น reference ที่ challenger ใน M2 และ M3 ต้องพิสูจน์ว่าดีกว่า

### M2 — ตรวจว่าข้อมูลเพิ่มช่วยไหม

เมื่อกติกาวัดผลคงที่แล้ว M2 จึงเปลี่ยนเฉพาะ **แหล่งข้อมูล** โดยคง target, F0 representation, วัน, folds และกติกาตัดสินชุดเดิมไว้ Information ladder เริ่มจากข้อมูลของหุ้นเป้าหมายเพียงอย่างเดียว แล้วทดลองเพิ่ม market, sector composite และ individual peers โดยมี Ridge และ Extra Trees เป็น anchor models สองโครงสร้างที่ต่างกัน

- ข้อมูลที่เพิ่มเข้ามาต้องลด RMSE เทียบ parent อย่างน้อย 2% ด้วยทั้งสอง anchors, มีผลที่มั่นคงข้าม folds และชนะ B0 ด้วยอย่างน้อยหนึ่ง anchor
- KBANK sector composite เป็น challenger ที่ใกล้เกณฑ์ที่สุด แต่ยังไม่ถึง promotion gate และยังแพ้ B0
- ADVANC ไม่มีชุด ICT intraday peers ที่ผ่าน coverage contract ผลนี้จึงถูกบันทึกเป็น `DATA_UNAVAILABLE` ไม่ใช่หลักฐานว่า sector information ไม่สามารถช่วยได้
- Output ที่ยอมรับจาก M2 จึงยังเป็น `D0_TARGET_STOCK_ONLY` สำหรับทั้งสองหุ้น

M2 ตอบคำถามในขอบเขตแคบว่า **ชุดข้อมูลและวิธีสร้างตัวแทนที่ทดลอง** ยังไม่เพิ่ม incremental value อย่างน่าเชื่อถือ ไม่ได้สรุปว่าข้อมูลตลาดหรือ peer data ไม่มีประโยชน์ในทุกรูปแบบ

### M3 — ตรวจว่าฟีเจอร์ที่สร้างช่วยไหม

หลังจาก freeze แหล่งข้อมูลแล้ว M3 คงวัน, folds, anchors และ F0 parent ชุดเดิมไว้ จากนั้นจึงเพิ่มทีละหนึ่ง feature family การออกแบบนี้ทำให้ตรวจได้ว่า engineered transformations ช่วยดึง signal หรือไม่ โดยไม่ปนกับผลจากการเพิ่มแหล่งข้อมูล

| Family | จำนวน | สิ่งที่เป็นตัวแทน | Decision |
|---|---:|---|---|
| `F0_V52_SCALE_FREE` | 7 | Core returns, price position, range และ volatility จากหุ้นเป้าหมาย | Retain เป็น parent |
| `F1_MOMENTUM_REVERSAL` | 4 | การเคลื่อนไหวช่วงเปิดตลาด, ช่วง 30 นาทีล่าสุด และตำแหน่งราคาในช่วงล่าสุด | **Promote** |
| `F2_VOLATILITY_STRUCTURE` | 3 | Relative volatility และโครงสร้างความผันผวนช่วงท้ายตลาด | Reject |
| `F3_ACTIVITY_MICROSTRUCTURE` | 3 | Tick activity, zero-tick share และความเก่าของข้อมูล | Reject |

F1 ผ่าน gate ที่ประกาศไว้ล่วงหน้าด้วยทั้งสอง anchor models สำหรับทั้งสองหุ้น:

| หุ้น | Anchor | F0 RMSE | F0 + F1 RMSE | ดีขึ้นเทียบ parent | Fold wins |
|---|---|---:|---:|---:|---:|
| KBANK | Ridge | 0.502515 | 0.490863 | 2.32% | 4/4 |
| KBANK | Extra Trees | 0.504754 | 0.488126 | 3.29% | 4/4 |
| ADVANC | Ridge | 1.033758 | 1.008408 | 2.45% | 4/4 |
| ADVANC | Extra Trees | 1.050271 | 1.012498 | 3.60% | 3/4 |

F2 และ F3 ไม่ถึง incremental gate 2% และไม่ผ่าน B0 gate ของทั้งสองหุ้น ข้อสรุปจึงอยู่ในระดับ family ว่าตัวแปร F1 ทั้ง 4 ตัวเมื่อใช้ร่วมกันเพิ่มคุณค่าภายใต้ procedure นี้ M3 ไม่ได้นำหลักฐานชุดเดิมมาเลือกซ้ำว่าตัวแปรรายตัวใดเป็นตัวสร้าง gain

### Final handoff ไปยังการเลือกโมเดล

| F0 ที่ retain 7 ตัว | F1 ที่ promote 4 ตัว |
|---|---|
| `overnight_gap` | `opening30_return` |
| `previous_day_return` | `last30m_return` |
| `return_5d` | `close_position_20d` |
| `volatility_20d` | `cutoff_position_in_session_range` |
| `open_to_cutoff_return` |  |
| `intraday_range` |  |
| `realized_volatility_per_bar` |  |

ฟีเจอร์ทั้ง 11 ตัวเป็น scale-free หรือ normalize แล้ว โดย M1–M3 ใช้ leakage controls ชุดเดียวกันตลอด: สร้างฟีเจอร์จากแท่งที่จบไม่เกิน 15:59, สร้าง feature frame ก่อน join official close ของวันปัจจุบัน, ใช้ scoring rows ชุดเดียวกันโดยไม่ impute และ fit scaler ด้วย training rows เท่านั้น

```text
M1: freeze วิธีวัดผล
 → M2: freeze ว่าจะใช้ข้อมูลอะไร
 → M3: freeze ว่าจะแปลงข้อมูลอย่างไร
 → M4: เปรียบเทียบโมเดลบน input ที่ freeze แล้ว
```

### ประโยคสรุปสำหรับพูด

“หลังจาก Data team ส่งมอบ canonical data ที่ผ่านการตรวจแล้ว เราไม่ได้กระโดดไปสร้างฟีเจอร์จำนวนมากทันที M1 เริ่มจากตั้ง baseline และกติกาวัดผลกลางที่ reproduce ได้ M2 จึงตรวจว่า market, sector หรือ peer data ช่วยให้ทำนายดีขึ้นหรือไม่ เมื่อไม่มีชุดใดผ่าน จึงคงข้อมูลหุ้นเป้าหมายเท่านั้น M3 จึงคงแหล่งข้อมูลนั้นไว้และทดสอบฟีเจอร์ทีละ family สุดท้าย momentum และ reversal features ผ่านทั้งสองหุ้น จึงได้ input 11 ฟีเจอร์ที่ freeze แล้วสำหรับการเปรียบเทียบโมเดล”

---

## 4. Model Selection & Time-Aware Validation

### Model families

v5 เปรียบเทียบ 13 procedures ภายใต้ target, 11 features และ scoring dates เดียวกัน:

| Family | Models |
|---|---|
| **Linear** | Ridge |
| **Tree / Boosting** | Decision Tree, Random Forest, Extra Trees, XGBoost, LightGBM, CatBoost |
| **ANN** | ANN1, ANN2, Hurdle Neural Network |
| **Sequence** | Flattened MLP, GRU, TCN |

### ANN experiment ตามข้อกำหนดของรายวิชา

ANN1 ใช้ architecture:

```text
11 features → Dense 32 ReLU → Linear output 1
```

ANN1 มี 417 trainable parameters และ ANN2 มี 929 parameters การฝึกใช้ PyTorch บน CPU, AdamW, learning rate 0.001, batch size 64 และ 300 epochs โดยเรียง batch ตามเวลา ไม่ shuffle และไม่เลือก checkpoint จาก validation เพื่อหลีกเลี่ยงการเพิ่ม selection อีกชั้น

| หุ้น | B0 RMSE | ANN1 RMSE | ผลเทียบ B0 |
|---|---:|---:|---:|
| KBANK | 0.493206 | 0.525926 | **แย่กว่า 6.63%** |
| ADVANC | 1.029589 | 1.108278 | **แย่กว่า 7.64%** |

ANN1, ANN2 และ sequence models ไม่ชนะ B0 เพราะ training set มีเพียงหลักร้อยแถวต่อ fold ขณะที่ closing signal มีขนาดเล็ก โมเดลที่ซับซ้อนจึงมีโอกาสเรียน noise และเสียความสามารถในช่วงเวลาถัดไป

### จาก broad comparison ไปสู่ bounded tuning

M4 กำหนดให้ candidate ต้องชนะ B0 ใน pooled RMSE, ชนะอย่างน้อย 3/4 folds, ไม่มี fold ใดแย่ลงเกิน 5% และทำให้ MAE แย่ลงไม่เกิน 1% ไม่มี procedure ใดผ่านครบ โดย candidate ที่ RMSE ดีขึ้นยังเสีย MAE ใน zero-move days

M5 จึงใช้ owner-approved bounded exception และอนุญาตให้ทดลองต่อเฉพาะ Ridge กับ Extra Trees:

| Procedure | Search space |
|---|---|
| Ridge | `alpha` = 0.001, 0.01, 0.1, 1, 10, 100, 1000 |
| Extra Trees | `min_samples_leaf` = 5, 20, 60 ร่วมกับ depth และ `max_features` ที่กำหนด |
| Shrinkage | `lambda` = 0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00 |

Inner chronological folds เลือก hyperparameters โดยไม่ใช้ outer labels ผลคือ M5 Ridge ชนะ B0 ครบ 4/4 outer folds ของทั้งสองหุ้น ขณะที่ Extra Trees ไม่ผ่าน fold-win gate สำหรับ KBANK และ MAE gate สำหรับ ADVANC

### เหตุผลที่เลือก Ridge

- L2 regularization เหมาะกับฟีเจอร์เชิงตัวเลขที่มีความสัมพันธ์กัน
- จำนวนพารามิเตอร์น้อยและใช้ข้อมูลได้มีประสิทธิภาพกว่า ANN
- Ridge พร้อม shrinkage ชนะ B0 ครบ 4 outer folds ของทั้งสองหุ้นใน M5
- Training และ inference เร็วพอสำหรับ deadline ก่อน 16:00
- Price-space shrinkage ใช้เพียง 10% ของ movement ที่โมเดลทำนาย เพื่อลด MAE harm ใน zero-move days

Final procedure ใช้ Ridge `alpha = 10` สำหรับ KBANK และ `alpha = 100` สำหรับ ADVANC โดยทั้งสองหุ้นใช้ shrinkage `lambda = 0.10`

### Time-aware validation

```text
4 expanding chronological folds
→ nested tuning ภายใน training prefix
→ fit full-development model
→ freeze scaler, coefficients, alpha และ lambda
→ เปิด final test หนึ่งครั้ง
```

| Fold | Training rows | Validation rows |
|---|---:|---:|
| 1 | 378 | 186 |
| 2 | 564 | 185 |
| 3 | 749 | 185 |
| 4 | 934 | 185 |

Scaler, model และ hyperparameter selection ใช้เฉพาะ training side ของแต่ละ fold ส่วน outer validation labels และ final-test labels ไม่มีสิทธิ์เปลี่ยน prediction procedure

### ประโยคสรุปสำหรับพูด

“เราเปรียบเทียบ 13 procedures รวม ANN ตามข้อกำหนด ANN1 ใช้โครงสร้าง 11–32–1 แต่แพ้ B0 ทั้งสองหุ้น Ridge เหมาะกับ sample ขนาดเล็กและให้ผลเสถียรกว่า เราจึง tune ด้วย inner chronological folds แล้ว freeze ระบบก่อนเปิด final test”

---

## 5. Final Test Results & Interpretation

### Final RMSE

ระบบ freeze target, features, scaler, Ridge coefficients, alpha และ shrinkage ก่อนเปิด untouched final test ช่วง 26 สิงหาคม 2025 ถึง 4 กันยายน 2026 ซึ่งมี 250 วันต่อหุ้นและไม่มีการ refit ระหว่างช่วงนี้

| หุ้น | B0 RMSE | Final Ridge RMSE | ลดลง (บาท) | RMSE change | OOS R² |
|---|---:|---:|---:|---:|---:|
| **KBANK** | 0.6892 | **0.6835** | 0.0057 | **−0.83%** | +0.0165 |
| **ADVANC** | 1.2490 | **1.2414** | 0.0076 | **−0.61%** | +0.0121 |

### ผลหลัก

- Final Ridge มี RMSE ต่ำกว่า B0 สำหรับทั้งสองหุ้น
- OOS R² เป็นบวก แปลว่าโมเดลลด total squared error เทียบกับ no-change baseline
- ผลต่างมีขนาดเล็ก จึงเป็น positive edge ไม่ใช่ความได้เปรียบขนาดใหญ่

### MAE trade-off

| หุ้น | B0 MAE | Final Ridge MAE | การตีความ |
|---|---:|---:|---|
| KBANK | 0.5060 | 0.5062 | แย่กว่าเล็กน้อย |
| ADVANC | 0.8880 | 0.8929 | แย่กว่าเล็กน้อย |

โมเดลลดข้อผิดพลาดขนาดใหญ่บางส่วนใน moving days จึงทำให้ RMSE ดีขึ้น แต่ Ridge ยังปรับราคาเล็กน้อยใน zero-move days ที่ B0 ทำนายถูกพอดี จึงทำให้ MAE สูงขึ้นเล็กน้อย

### Gain มาจากวันที่ราคาขยับ

| หุ้น | Final Ridge RMSE | B0 RMSE | Direction accuracy |
|---|---:|---:|---:|
| KBANK moving days | 0.8464 | 0.8535 | 68.7% |
| ADVANC moving days | 1.5713 | 1.5811 | 59.0% |

เมื่อพิจารณาเฉพาะวันที่ \(C_t \ne L_t\) Ridge ลด RMSE ได้ทั้งสองหุ้น จึงชดเชย error เล็กที่เพิ่มขึ้นใน zero-move days ได้เมื่อวัดด้วย squared loss อย่างไรก็ตาม MAE ให้น้ำหนักทุกวันเท่ากัน จึงยังสะท้อนข้อเสียในวันนิ่งชัดกว่า RMSE

### Limitations

- หลักฐานมาจาก final window เดียวและมี 250 วันต่อหุ้น
- Edge มีขนาดเพียงประมาณ 0.6–0.8% และอาจเปลี่ยนตาม market regime
- Feed ไม่มี bid/ask, order book หรือ queue imbalance จาก closing auction
- Final window ถูกเปิดแล้ว การพัฒนารอบถัดไปต้องใช้ future holdout ใหม่

### Final conclusion

> โมเดลแสดง out-of-sample edge ขนาดเล็กแต่เป็นบวก ไม่ใช่ความได้เปรียบขนาดใหญ่หรือเสถียรในทุกสภาวะ

### ประโยคสรุปสำหรับพูด

“บน final test Ridge ลด RMSE ได้ 0.83% สำหรับ KBANK และ 0.61% สำหรับ ADVANC พร้อม OOS R² ที่เป็นบวก แม้ MAE จะแย่กว่า B0 เล็กน้อย ผลจึงสนับสนุนว่ามี out-of-sample edge ขนาดเล็ก แต่ยังไม่ใช่หลักฐานว่าโมเดลจะชนะได้ทุก market regime”
