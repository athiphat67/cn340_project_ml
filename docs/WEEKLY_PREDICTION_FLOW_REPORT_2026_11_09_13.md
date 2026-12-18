# รายงานการทำงานของ Prediction Pipeline และผลประเมินโมเดล

ช่วงประเมิน: 9–13 พฤศจิกายน 2026 · หุ้น ADVANC และ KBANK · เวลา Asia/Bangkok

จัดทำ: 14 พฤศจิกายน 2026 · ข้อมูลผลลัพธ์จาก Production review API หลัง sync Local → Supabase

## 1. วัตถุประสงค์และขอบเขต

รายงานนี้อธิบายว่าข้อมูลตลาดถูกนำมาสร้าง input ของโมเดลอย่างไร โมเดลแต่ละกลุ่มคืนผลอะไร และผลที่เลือกไว้ถูกนำไปวัดกับตลาดจริงอย่างไร เพื่อให้ผู้พัฒนาโมเดลทั้งสามกลุ่มใช้วิเคราะห์การเชื่อมต่อและนำไปทำสไลด์ได้

แบ่งเนื้อหาเป็น Task 2 Morning, Task 2 Afternoon และ Task 3 Regression ซึ่ง Task 3 มีโมเดลเช้าและบ่ายของตนเอง ภายในห้าวันมี 2 หุ้น × 2 รอบ × 2 tasks = **40 selected slots** หรือผล Task 2 จำนวน 20 และ Task 3 จำนวน 20 รายการ

ใช้ prediction ที่บันทึกและเลือกไว้จริงหนึ่งรายการต่อวัน/รอบ/task/หุ้น การรันซ้ำหรือการเลือก candidate หลาย revision ไม่เพิ่มจำนวน sample ของ metric ผลนี้จึงอธิบายประสิทธิภาพของชุดผลที่ส่งมอบในสัปดาห์ดังกล่าว

### 1.1 โมเดลกำลังทำนายอะไร

| กลุ่ม | ผลลัพธ์ | Actual ที่ใช้ประเมิน |
|---|---|---|
| Task 2 Morning | Up / Not Up และ score ของ Up | Up เมื่อราคาปิดแท่ง M1 ที่จบ 12:30 สูงกว่าราคาเปิดแท่ง M1 ที่เริ่ม 10:00; เท่ากันหรือต่ำกว่าเป็น Not Up |
| Task 2 Afternoon | Up / Not Up และ score ของ Up | Up เมื่อ official daily close รวม closing auction สูงกว่าราคาเปิดบ่ายอ้างอิง; เท่ากันหรือต่ำกว่าเป็น Not Up |
| Task 3 Morning | ราคาปิดภาคเช้า หน่วยบาท | ราคาปิดที่ขอบเขต 12:30 จากหลักฐาน terminal session |
| Task 3 Afternoon | ราคาปิดวันเดียวกัน หน่วยบาท | Official SET daily close รวม closing auction |

ราคาเปิดบ่ายอ้างอิงใช้แท่ง M1 แรกที่สังเกตได้ตามกติกาตั้งแต่ 13:55 เป็นต้นไป โดยเก็บหลักฐานเวลาและแหล่งราคาไว้ ชื่อ input เช่น `close_to_close` ของ ADVANC ResNet อธิบาย representation ของข้อมูล; target เช้ายังเป็น open-to-morning-close ตาม manifest และตารางข้างต้น

นิยามใช้งานอ้างจาก [prediction_rounds.json](../configs/prediction_rounds.json) และ manifest ของโมเดล เอกสารรุ่นเก่าบางแห่งมีนิยามคนละช่วงการพัฒนา จึงต้องตรวจ version ก่อนเทียบผล

### 1.2 เวลาของข้อมูลกับเวลาที่รัน

| รอบ | ขอบเขตเหตุการณ์ที่ใช้เป็น input | เวลา receipt มาตรฐาน | ช่วงสร้างผลมาตรฐาน |
|---|---|---|---|
| Morning | ถึง 09:20; ข้อมูลหุ้นหลักมาจาก session ก่อนหน้าที่จบแล้ว | ถึง 09:20 | เริ่ม 09:22 และเสร็จก่อน 09:30 |
| Afternoon | ภาคเช้าถึง 12:30 | ถึง 12:50 | เริ่ม 12:52 และเสร็จก่อน 13:00 |

เวลาที่ bar เกิดขึ้น เวลาที่ดึงข้อมูลได้ เวลาที่โมเดลสร้างผล และเวลาที่เลือก candidate เป็นคนละค่า การประเมินในรายงานนี้รวมผลย้อนหลังและผลที่เลือกภายหลังตามข้อตกลงของโครงการ โดยรักษาเวลาที่บันทึกไว้จริง

การเก็บ Actual และ baseline anchor ย้อนหลังทำได้เมื่อราคาของจุดตลาดนั้นมีหลักฐานแล้ว ส่วนข้อมูลที่เข้าโมเดลต้องอธิบายตามขอบเขต input ของ prediction นั้น การมี metric ครบไม่ใช่หลักฐานว่าทุกรายการถูกสร้างและส่งตรงเวลา

## 2. ภาพรวมการไหลของข้อมูล

```mermaid
flowchart TD
    A[Fetch ข้อมูลหุ้นและตลาดภายนอก] --> B[จัดรูปเวลา ราคา volume และเก็บ Local]
    B --> C[เลือก snapshot ตามหุ้น วัน รอบ และ cutoff]
    C --> D[Feature creator ของแต่ละโมเดล]
    D --> E[Model adapter โหลดโมเดลและคำนวณผล]
    E --> F[บันทึก prediction และเลือก candidate]
    F --> G[จับคู่ Actual และ baseline ของ session]
    G --> H[คำนวณ metrics รายวันและสะสม]
    H --> I[Sync ไป Supabase และแสดง Dashboard]
```

1. **Fetch:** รับข้อมูลหุ้นจาก Pi MT5 และข้อมูลตลาดภายนอกจาก Yahoo ตามที่แต่ละโมเดลต้องใช้ เก็บ M1/D1 รวมทั้งเวลา receipt และข้อมูลแหล่งที่มา
2. **จัดรูปและเก็บ:** แปลงเวลาให้สอดคล้องกับ session ไทย ตรวจ OHLC ราคา/ปริมาณ และเก็บข้อมูลที่อ่านกลับได้ใน Local database เพื่อใช้ซ้ำโดยไม่ต้อง fetch ทุกครั้งที่ predict
3. **เลือก snapshot:** เลือกเฉพาะหุ้น แหล่งข้อมูล และช่วงเวลาของรอบนั้น จากนั้นส่งชุดข้อมูลเดียวกันให้ feature creator และ model adapter
4. **Predict:** ใช้ preprocessing และโมเดลที่ส่งมอบไว้ แต่ละ slot บันทึกผลของตนเอง พร้อมรุ่นโมเดล ตัวโมเดลที่ถูกใช้จริง คำเตือน และ snapshot เท่าที่มีหลักฐาน
5. **เลือกผล:** ผู้ใช้เลือก candidate ที่นำไปประเมิน ระบบเก็บประวัติการเลือก แต่ metric ใช้ผลที่เลือกปัจจุบันเพียงหนึ่งรายการต่อ slot
6. **Evaluate:** เก็บ Actual และราคาอ้างอิงภายหลัง จับคู่ตามวัน/รอบ/หุ้น แล้วคำนวณผลจาก prediction ที่บันทึกไว้

Local เป็นจุดทำงานหลัก ส่วน Production dashboard อ่านผลที่ sync ไป Supabase แล้ว การอัปเดตข้อมูลเป็นแบบสั่ง sync ไม่ใช่ feed realtime

### 2.1 ข้อมูลสำคัญและความหมาย

| ข้อมูล | หน้าที่ | ประเด็นที่มีผลต่อโมเดล |
|---|---|---|
| Pi MT5 M1 | ประวัติและการเคลื่อนไหวใน session ของหุ้นเป้าหมาย/หุ้นประกอบ | ขอบเขตเวลา แท่งขาด และความครบของช่วงย้อนหลัง |
| Pi MT5 D1 และ daily ที่สรุปจาก M1 | ตรวจความสอดคล้องและเตรียมประวัติรายวัน | วันที่ซื้อขายต้องต่อเนื่องตาม calendar และต้องมีประวัติเพียงพอ |
| Yahoo daily | ตลาดสหรัฐฯ เอเชีย ค่าเงิน และ ETF ตามโมเดล | วันของตลาดต้นทาง เวลาเผยแพร่/receipt และความต่างจากแหล่งตอนฝึก |
| XD ledger | เงินปันผลและวัน XD ของ Task 3 | ใช้ปรับ anchor และ feature; ข้อมูลที่ยังยืนยันไม่ได้ต้องคงคำอธิบายไว้ |
| SET daily history | Actual ราคาปิดทางการสำหรับรอบบ่าย | แยกจากข้อมูลที่ใช้ predict และเก็บย้อนหลังเพื่อประเมินได้ |

Pi MT5 ใช้ `real_volume` เป็น volume หน่วยหุ้น และเก็บ `tick_volume` แยกไว้ การมีคอลัมน์ volume ใน schema ไม่ได้แปลว่าทุกโมเดลนำมันไปใช้เป็น feature โดยตรง โดย Task 3 มีการใช้ volume ในสูตรชัดเจน ส่วนเส้นทางหลักของ Task 2 ที่อธิบายด้านล่างเน้นราคาและรูปแบบการเคลื่อนไหว

แท่งที่ไม่มีข้อมูลกับแท่งที่มี volume เป็นศูนย์ต้องแยกความหมายกัน การเติมข้อมูลหรือ mask เป็นไปตาม feature builder ของแต่ละ package: Task 2 adapters ส่ง observed bars เข้า builder ส่วน Task 3 รักษาการจัด session grid ที่ package รองรับและทำเครื่องหมายแถวที่เติมไว้

ไฟล์หลักของ flow กลาง: [local_data.py](../src/live_fetcher/operations/local_data.py) ใช้อ่านข้อมูลที่เก็บไว้และเรียก preview; [local_fallback.py](../src/live_fetcher/operations/local_fallback.py) มี `fetch_mt5()`, `normalize_batches()`, `derive_mt5_daily()` และ `mt5_records_from_storage()` สำหรับรับ/จัดรูป/สร้าง daily และอ่านประวัติ

## 3. Task 2 Morning

### 3.1 การทำงานที่ควรเข้าใจ

โมเดลทำนายทิศทางของ session เช้าที่ยังไม่เกิดขึ้น โดยอ่านประวัติ session ก่อนหน้าที่จบแล้ว ภาคเช้าจึงไม่ต้องรอราคาหุ้นของช่วง 10:00–12:30 ของวันเป้าหมายมาเป็น feature

เส้นทางเดิมแปลงการเคลื่อนไหวของราคาเป็นสัญญาณ แล้วใช้ STFT เปลี่ยนสัญญาณตามเวลาให้เป็นแผนภาพความถี่ ร่วมกับ context ของราคาหุ้นและปฏิทิน จากนั้นคืน score ของ Up และตัดสินเป็น Up หรือ Not Up ตาม threshold ใน manifest

วันที่ 12–13 พ.ย. ADVANC ใช้เส้นทาง ResNet50 ที่บันทึกชื่อโมเดลจริงไว้ ส่วน KBANK ยังคงเส้นทางเดิม หาก ADVANC ResNet คำนวณไม่ได้ adapter รองรับการใช้โมเดลเดิมและบันทึกเหตุผลไว้ การมีทางสำรองในโค้ดไม่ได้หมายความว่าเกิด fallback ในทุก prediction

### 3.2 เชิงลึก: สัญญาณ Features และ Adapter

- `signed_map()` เลือก session บ่ายของวันซื้อขายก่อนหน้าเพื่อสร้าง input เช้า สัญญาณหลักเป็น close returns; KBANK เพิ่ม candle body `log(close/open)` และ range `log(high/low)` โดย scale ด้วย 10,000 ก่อน STFT
- `cutoff_context()` สร้าง context ที่สอดคล้องกับวัน/รอบเป้าหมายและลำดับคอลัมน์ที่ checkpoint ต้องใช้ การแปลงและ normalization ใช้ค่าที่บันทึกจากการฝึก
- เส้นทาง ADVANC ResNet ใช้ representation `close_to_close` และ input shape ตาม manifest `[3,17,9]`; ผลเป็นค่าเฉลี่ย sigmoid scores ของสอง seeds และใช้ threshold 0.50
- Adapter กลางปรับเวลา cutoff ให้เป็นรอบของโครงการและเรียก code ที่ส่งมอบไว้ การแปลง features ต้องตรงกับ weights เดิม เพราะลำดับคอลัมน์หรือรูป tensor ที่เปลี่ยนไปทำให้ input มีความหมายต่างจากตอนฝึก
- score ของ Up เป็นคะแนนของโมเดล รายงานนี้ไม่ถือว่าได้รับการยืนยัน calibration แล้ว

### 3.3 ไฟล์และ functions หลัก

| ไฟล์ | ส่วนหลักและหน้าที่ |
|---|---|
| [batch_e_adapters.py](../src/live_fetcher/prediction/batch_e_adapters.py) | `Task2MorningAdapter.prepare/predict()` เชื่อม snapshot กับ package เดิม; `Task2MorningResNetAdapter.predict()` เรียก ResNet และทางสำรอง |
| [predict_live.py](../src/live_fetcher/model_bundles/batch_e/task2_cnn_morning/peer_src/task2/session_cnn/predict_live.py) | `signed_map()`, `cutoff_context()`, `predict()` สร้าง representation/context และคืนผล |
| [predict_advanc_resnet50_shadow.py](../src/live_fetcher/model_bundles/batch_e/task2_cnn_morning/peer_src/task2/session_cnn/predict_advanc_resnet50_shadow.py) | `predict()` ประเมิน ADVANC ResNet จากข้อมูลและ checkpoint ที่ pin ไว้ |

## 4. Task 2 Afternoon

### 4.1 การทำงานที่ควรเข้าใจ

โมเดลอ่านข้อมูลหุ้นภาคเช้าถึง 12:30 และข้อมูลตลาดต่างประเทศที่เข้าถึงได้ตามกติกา เพื่อทำนายทิศทางจากราคาเปิดภาคบ่ายไปยังราคาปิดทางการวันเดียวกัน

ADVANC ใช้ package V37 และข้อมูล SP500/NASDAQ ส่วน KBANK ใช้ V40 เพิ่ม VIX และ context จาก BBL, KKP, KTB และ TISCO ข้อมูลหุ้นประกอบเป็น optional ตาม package; เมื่อขาด builder มีรูปแบบ zero/missing context ของตนเอง

Threshold ที่ใช้คือ ADVANC 0.50 และ KBANK 0.45 รายงานต้องรักษาค่านี้เมื่อเทียบ prediction ที่เก็บไว้ โดย ADVANC 0.50 เป็นค่าที่กำหนดตอนส่งมอบรุ่น 1.0.1 จึงควรตรวจว่า test/validation ที่เพื่อนนำมาเทียบใช้ threshold เดียวกันหรือไม่

### 4.2 เชิงลึก: สัญญาณ Features และ Adapter

1. `partial_signals()` รวม observed M1 เป็น partial M5 แล้วสร้างสองสัญญาณ: log-return ระหว่าง close และ log high/low range พร้อม mask สำหรับช่วงที่มี observations รองรับ
2. Package ใช้ STFT และ train-fitted scaling เพื่อเตรียม spectral features; รักษา window/mask เดิมเพื่อให้ตรงกับ weights
3. `market_features()` สร้างผลตอบแทน 1/5/20 observations และ volatility ของตลาดสหรัฐฯ; KBANK เพิ่มระดับ/return/range ของ VIX การเลือกข้อมูลคำนึงถึงวันตลาดต้นทางและ receipt
4. `peer_features()` สรุป return, range, volatility และ coverage ของหุ้นประกอบ KBANK ฟังก์ชันนี้ไม่ใช้ volume โดยตรง
5. ADVANC V37 นำ spectral features ผ่าน standardizer และ Gaussian/RBF units ร่วมกับ public features ส่วน KBANK V40 มี frozen CNN encoders, reducers/PCA และ financial/peer context ก่อน head คำนวณ score
6. `Task2AfternoonAdapter.predict()` เรียก feature functions และ model ที่โหลดจาก package แล้วใช้ threshold ของหุ้นนั้นคืน label

แหล่งข้อมูลภายนอกใน runtime เป็น Yahoo โดย mapping `^GSPC → SP500`, `^IXIC → NASDAQCOM` และ `^VIX → VIX` ขณะที่การฝึกอ้างอิง FRED/Cboe ยังไม่มีหลักฐานยืนยันว่าค่าจากสองแหล่งตรงกันทุกจุด ประเด็นนี้ต้องพิจารณาเมื่อเปรียบเทียบผลตอนฝึกกับผลสัปดาห์นี้

### 4.3 ไฟล์และ functions หลัก

| ไฟล์ | ส่วนหลักและหน้าที่ |
|---|---|
| [batch_e_adapters.py](../src/live_fetcher/prediction/batch_e_adapters.py) | `Task2AfternoonAdapter.prepare/predict()` จัดข้อมูลหุ้น/ตลาดภายนอกและเรียก package |
| [features.py](../src/live_fetcher/model_bundles/batch_e/task2_afternoon_v37_v40/features.py) | `partial_signals()`, `peer_features()`, `market_features()` สร้างสัญญาณและ context |
| [predict.py](../src/live_fetcher/model_bundles/batch_e/task2_afternoon_v37_v40/predict.py) | `load_model()` โหลด weights/preprocessing; `predict()` เป็น interface ของ package |
| [README ของ package](../src/live_fetcher/model_bundles/batch_e/task2_afternoon_v37_v40/README.md) | อธิบาย tensor, รุ่น V37/V40 และ threshold ที่ส่งมอบ |

## 5. Task 3 Regression: เช้าและบ่าย

### 5.1 การทำงานที่ควรเข้าใจ

Task 3 ทำนายราคาผ่านการคาดการณ์ log-return จากราคา anchor รอบเช้าใช้ราคาปิดวันก่อนหักเงิน XD ของวันเป้าหมาย ส่วนรอบบ่ายใช้ราคาปิดภาคเช้าเป็น anchor หลังทำนาย return จึงแปลงกลับเป็นราคาและปัดตาม SET tick

ข้อมูลประกอบมีประวัติหุ้น M1/daily อย่างน้อย 21 วันซื้อขาย รวมทั้ง `^GSPC`, THD, `THB=X`, `^N225`, `^HSI` และ XD ledger รอบบ่ายของ KBANK มี peer context ตามเส้นทางโมเดลที่ใช้

เส้นทาง Local ปัจจุบันส่ง daily features จาก `mt5_1m_derived` ซึ่งสรุปจาก M1 และตรวจเทียบกับ D1; ส่วน SET daily close ใช้เป็น Actual รอบบ่าย แหล่ง daily ที่สร้าง features กับแหล่ง Actual จึงมีหน้าที่ต่างกัน และควรนำความต่างจากแหล่งตอนฝึกไปประกอบการ compare ด้วย

ในผลวันที่ 10–11 พ.ย. รอบเช้ามี metadata ระบุ `ols_atc`; วันที่ 12–13 ใช้ `huber_lite` จาก v9.2 ส่วนรอบบ่ายวันที่ 11–13 ระบุ `hgb` ผลบางรายการช่วงต้นสัปดาห์ไม่มี actual-model metadata จึงเก็บเป็น “ไม่บันทึก” และไม่เติมชื่อจากการคาดเดา

### 5.2 เชิงลึก: Features การแปลงราคา และ Fallback

ให้ `C_prev` เป็นราคาปิดวันซื้อขายก่อน, `D` เป็นเงิน XD และ `P` เป็นราคาปิดภาคเช้า:

```text
anchor เช้า = C_prev − D
anchor บ่าย = P
ราคาก่อนปัด tick = anchor × exp(predicted log-return)
```

Feature groups ที่สร้างใน `v9_features.build()` มีดังนี้ ทั้งนี้โมเดลแต่ละตัวใช้เฉพาะคอลัมน์ที่ระบุไว้ใน artifact ของตน:

| กลุ่ม features | ตัวอย่างและความหมาย |
|---|---|
| ตลาดต่างประเทศ | ผลตอบแทน SP500, THD, ค่าเงินบาท และการเปิด Nikkei/HSI เทียบ reference |
| ราคาวันก่อน | overnight/intraday return, range และแรงขยับช่วง closing auction (`atc_push`) |
| Volume | `vol_prev` เปรียบเทียบ daily volume กับประวัติ rolling; `vol_am` เปรียบเทียบ volume เช้ากับประวัติ; `vwap_gap` ใช้ close ถ่วงด้วย volume ของ M1 |
| ปฏิทินและ XD | Monday, จำนวนวันห่างจาก session ก่อน, long break และอัตราเงิน XD ต่อราคาปิดก่อนหน้า |
| ภาคเช้าของวันเป้าหมาย | morning return, jump, return ช่วงท้าย 30/60 นาที, range และ tick direction สำหรับรอบบ่าย |
| หุ้นประกอบ | peer returns เมื่อโมเดลนั้นประกาศใช้ |

Primary เช้าปัจจุบันคือ `huber_lite` ซึ่งตัด S50 `fut_post` และ `peer_prev` ออกจากรุ่น Huber เดิม หาก primary ขาด feature ที่จำเป็น package สามารถใช้ `ols_atc` และ shrink log-return ด้วย 0.7 ส่วน primary บ่ายคือ pooled `hgb`; fallback คือ `ols_small` แยกหุ้นพร้อม shrinkage 0.5

การไม่มีราคาเปิดเอเชียบางตัวอาจถูกแปลงเป็นค่า default ตาม builder และบันทึกไว้ใน input path จึงต้องดู **actual model + input path** ควบคู่กับชื่อ release การใช้ fallback ไม่ใช่เพียงเปลี่ยนชื่อโมเดล แต่เปลี่ยนชุด features และวิธีคำนวณ return ที่นำไปแปลงราคา

Volume มีผลกับ Task 3 โดยตรง ต้องมีหน่วยและแหล่งสอดคล้องกันตลอดประวัติที่ใช้ การมีจำนวน rows ครบอย่างเดียวไม่รับรองความหมายของ volume; adapter มีการตรวจการปะปนของแหล่ง M1 และตรวจประวัติที่ต้องใช้

### 5.3 ไฟล์และ functions หลัก

| ไฟล์ | ส่วนหลักและหน้าที่ |
|---|---|
| [batch_e_adapters.py](../src/live_fetcher/prediction/batch_e_adapters.py) | `Task3V9Adapter.prepare/predict()` เตรียมข้อมูล เรียก features/model และบันทึกตัวโมเดลกับ input path |
| [live.py](../src/live_fetcher/model_bundles/batch_e/task3_v9/live.py) | `raw_for()` จัดข้อมูลดิบให้ตรง schema ของ feature builder |
| [v9_features.py](../src/live_fetcher/model_bundles/batch_e/task3_v9/v9_features.py) | `truncate()` จำกัดข้อมูลตามเวลา; `build()` สร้าง features เช้าและบ่าย |
| [predict.py](../src/live_fetcher/model_bundles/batch_e/task3_v9/predict.py) | `predict()` เลือก primary/fallback แปลง return เป็นราคา; `to_tick()` ปัดราคา |

## 6. รุ่นโมเดลที่ปรากฏในผลสัปดาห์นี้

คะแนนรวมสัปดาห์นี้วัดชุดผลที่เลือกจากหลาย release จึงควรอ่านคู่กับตารางรุ่นด้านล่าง การเปลี่ยนโมเดลช่วงท้ายสัปดาห์มี sample น้อย ไม่เพียงพอสรุปว่ารุ่นใหม่ดีกว่ารุ่นเดิมจากห้าวันนี้

รหัสย่อ: T2-STFT = `task2-signed-stft-shadow-v1`; T2-ResNet = `task2-advanc-resnet50-central-v1`; T2-PM = `task2-final-afternoon-advanc-v37-kbank-v40-v1.0.1`; T3-v9 = `task3-v9-prereg-2026-11-09`; T3-v9.2 = `task3-v9.2-morning-huber-lite-2026-11-11`

| วัน (2026) | Task | รอบ | ADVANC release / actual model | KBANK release / actual model |
| --- | --- | --- | --- | --- |
| 11-09 | task2 | เช้า | — / ไม่บันทึก | — / ไม่บันทึก |
| 11-09 | task2 | บ่าย | T2-PM / ไม่บันทึก | T2-PM / ไม่บันทึก |
| 11-09 | task3 | เช้า | — / ไม่บันทึก | — / ไม่บันทึก |
| 11-09 | task3 | บ่าย | T3-v9 / ไม่บันทึก | T3-v9 / ไม่บันทึก |
| 11-10 | task2 | เช้า | T2-STFT / ไม่บันทึก | T2-STFT / ไม่บันทึก |
| 11-10 | task2 | บ่าย | T2-PM / ไม่บันทึก | T2-PM / ไม่บันทึก |
| 11-10 | task3 | เช้า | T3-v9 / ols_atc | T3-v9 / ols_atc |
| 11-10 | task3 | บ่าย | T3-v9 / ไม่บันทึก | T3-v9 / ไม่บันทึก |
| 11-11 | task2 | เช้า | T2-STFT / ไม่บันทึก | T2-STFT / ไม่บันทึก |
| 11-11 | task2 | บ่าย | T2-PM / ไม่บันทึก | T2-PM / ไม่บันทึก |
| 11-11 | task3 | เช้า | T3-v9 / ols_atc | T3-v9 / ols_atc |
| 11-11 | task3 | บ่าย | T3-v9 / hgb | T3-v9 / hgb |
| 11-12 | task2 | เช้า | T2-ResNet / ResNet50 | T2-STFT / ไม่บันทึก |
| 11-12 | task2 | บ่าย | T2-PM / ไม่บันทึก | T2-PM / ไม่บันทึก |
| 11-12 | task3 | เช้า | T3-v9.2 / huber_lite | T3-v9.2 / huber_lite |
| 11-12 | task3 | บ่าย | T3-v9 / hgb | T3-v9 / hgb |
| 11-13 | task2 | เช้า | T2-ResNet / ResNet50 | T2-STFT / ไม่บันทึก |
| 11-13 | task2 | บ่าย | T2-PM / ไม่บันทึก | T2-PM / ไม่บันทึก |
| 11-13 | task3 | เช้า | T3-v9.2 / huber_lite | T3-v9.2 / huber_lite |
| 11-13 | task3 | บ่าย | T3-v9 / hgb | T3-v9 / hgb |

ผลแยกตาม release และ actual-model metadata ที่บันทึก (N เล็กมากในหลายแถว):

| Task | รอบ | หุ้น | Release | Actual model | N | Accuracy หรือ MAE (บาท) |
| --- | --- | --- | --- | --- | --- | --- |
| task2 | บ่าย | ADVANC | T2-PM | ไม่บันทึก | 5 | 60.0% |
| task2 | บ่าย | KBANK | T2-PM | ไม่บันทึก | 5 | 20.0% |
| task2 | เช้า | ADVANC | T2-ResNet | ResNet50 | 2 | 0.0% |
| task2 | เช้า | ADVANC | T2-STFT | ไม่บันทึก | 2 | 100.0% |
| task2 | เช้า | ADVANC | — | ไม่บันทึก | 1 | 100.0% |
| task2 | เช้า | KBANK | T2-STFT | ไม่บันทึก | 4 | 100.0% |
| task2 | เช้า | KBANK | — | ไม่บันทึก | 1 | 0.0% |
| task3 | บ่าย | ADVANC | T3-v9 | hgb | 3 | 0.333 |
| task3 | บ่าย | ADVANC | T3-v9 | ไม่บันทึก | 2 | 1.000 |
| task3 | บ่าย | KBANK | T3-v9 | hgb | 3 | 1.000 |
| task3 | บ่าย | KBANK | T3-v9 | ไม่บันทึก | 2 | 0.000 |
| task3 | เช้า | ADVANC | T3-v9 | ols_atc | 2 | 4.000 |
| task3 | เช้า | ADVANC | T3-v9.2 | huber_lite | 2 | 0.500 |
| task3 | เช้า | ADVANC | — | ไม่บันทึก | 1 | 0.323 |
| task3 | เช้า | KBANK | T3-v9 | ols_atc | 2 | 1.000 |
| task3 | เช้า | KBANK | T3-v9.2 | huber_lite | 2 | 6.000 |
| task3 | เช้า | KBANK | — | ไม่บันทึก | 1 | 1.637 |

วันที่ 9 พ.ย. มี replay/recovered results ที่รวมใน metric ตามข้อตกลง 4 slots รอบเช้าขาด release/snapshot evidence; ตารางนี้รักษาสถานะดังกล่าวไว้ ผลเก่าที่บันทึกเป็นราคาทศนิยมใช้ตัวเลขเดิมในการประเมิน ไม่ปัดราคาใหม่เพื่อทำให้เท่ากับ postprocessing ของรุ่นหลัง

## 7. การวัดผลและตัวเลขทั้งหมด

### 7.1 วิธีจับคู่ผล

Task 2 สร้าง actual label จากราคาเปิดอ้างอิงและราคาปิดของ session ตามข้อ 1.1 ส่วน Task 3 ใช้ราคา Actual หน่วยบาท จากนั้นจับคู่กับ candidate ที่เลือกไว้ใน slot เดียวกัน

Actual ปัจจุบันของทั้ง 40 slots เป็น final; รอบเช้าใช้หลักฐาน Pi MT5 และรอบบ่ายใช้ SET daily ตามที่เก็บไว้ การดึง Actual ภายหลังไม่เปลี่ยนค่า prediction เดิม

| Metric | ความหมาย |
|---|---|
| Accuracy | จำนวนทาย label ถูก ÷ N |
| Balanced accuracy | ค่าเฉลี่ย recall ของ Up และ Not Up ช่วยอ่านผลเมื่อจำนวนสองคลาสไม่เท่ากัน |
| Precision / Recall / F1 ของ Up | วัดการทายคลาส Up โดยต้องดู confusion matrix ร่วมด้วย |
| MAE | ค่าเฉลี่ย absolute error หน่วยบาท; ค่ายิ่งต่ำยิ่งดี |
| MSE / RMSE | ค่าเฉลี่ย error ยกกำลังสอง และรากของค่านั้น; RMSE หน่วยบาทและให้น้ำหนัก error ใหญ่ |
| MSE improvement | `100 × (1 − model MSE / baseline MSE)`; บวกแปลว่า model ลด MSE ได้; เมื่อ baseline MSE เป็นศูนย์ไม่รายงานเปอร์เซ็นต์ |

Baseline Task 2 คือ **Always Not Up** ส่วน Task 3 คือ **No-change · SET tick**: เช้าใช้ `to_tick(C_prev − D)` และบ่ายใช้ `to_tick(P)` Anchor เป็นราคาอ้างอิงของการทำนาย ไม่ใช่อีกโมเดลหนึ่ง

Baseline ที่เก็บย้อนหลังใช้ราคา ณ จุด session ที่นิยามไว้ และเก็บเวลาที่ดึงจริงแยกกัน ไม่ใช้ target actual สร้าง anchor ปัจจุบัน Task 3 จับคู่ครบ 20/20: captured 8 และ reconstructed retrospective 12; ต่อหุ้นคือ captured 4 + reconstructed 6 = paired 10/10

ทุกการเปรียบเทียบใช้ samples เดียวกันทั้ง model และ baseline คะแนนรวมจึงไม่เอา MAE ของโมเดลครบทุกวันไปเทียบกับ MAE baseline ที่มีเพียงบางวัน

ไฟล์หลัก: [workbench.py](../src/live_fetcher/operations/workbench.py) มี `select_candidate()` เก็บผลที่เลือก; [round_outcome_preview.py](../src/live_fetcher/operations/round_outcome_preview.py) มี `preview_outcomes()` เตรียม Actual; [workbench_evaluation.py](../src/live_fetcher/operations/workbench_evaluation.py) มี `summarize_payload()`, `_dashboard_totals()` และ `metrics_xlsx()` สำหรับสรุปและส่งออกผล; [backfill_task3_baselines.py](../src/live_fetcher/operations/backfill_task3_baselines.py) เก็บหลักฐาน anchor ย้อนหลัง

### 7.2 Coverage และผลรวม

| รายการ | จำนวน |
| --- | --- |
| Selected slots | 40 |
| Actual final | 40 |
| รอ Actual | 0 |
| Prediction evidence ครบ | 36 |
| Replay ที่ evidence ไม่ครบและรวมคำนวณ | 4 |
| Task 2 samples | 20 |
| Task 3 samples | 20 |
| Task 3 paired baseline | 20 |

**Classification: Task 2** (ส่วนต่าง baseline หน่วย percentage points)

| กลุ่ม | N | Accuracy | Balanced acc. | Precision Up | Recall Up | F1 Up | Score RMSE | Baseline acc. | Δ acc. (pp) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ทั้งหมด | 20 | 55.0% | 58.3% | 46.2% | 75.0% | 57.1% | 0.530 | 60.0% | -5.0 |
| เช้า | 10 | 70.0% | 70.0% | 62.5% | 100.0% | 76.9% | 0.529 | 50.0% | 20.0 |
| บ่าย | 10 | 40.0% | 38.1% | 20.0% | 33.3% | 25.0% | 0.531 | 70.0% | -30.0 |
| ADVANC | 10 | 60.0% | 52.4% | 33.3% | 33.3% | 33.3% | 0.532 | 70.0% | -10.0 |
| KBANK | 10 | 50.0% | 50.0% | 50.0% | 100.0% | 66.7% | 0.528 | 50.0% | 0.0 |
| ADVANC เช้า | 5 | 60.0% | 75.0% | 33.3% | 100.0% | 50.0% | 0.542 | 80.0% | -20.0 |
| ADVANC บ่าย | 5 | 60.0% | 50.0% | — | 0.0% | 0.0% | 0.521 | 60.0% | 0.0 |
| KBANK เช้า | 5 | 80.0% | 50.0% | 80.0% | 100.0% | 88.9% | 0.515 | 20.0% | 60.0 |
| KBANK บ่าย | 5 | 20.0% | 50.0% | 20.0% | 100.0% | 33.3% | 0.542 | 80.0% | -60.0 |

Score RMSE คือ RMSE ของ score Up เทียบตัวบ่งชี้ actual Up (0/1); ไม่ใช่ price RMSE หรือหลักฐานว่า score ผ่าน calibration แล้ว เครื่องหมาย — หมายถึง metric นั้นคำนวณไม่ได้จากข้อมูลที่มี ไม่ใช่ศูนย์

Confusion counts: actual เป็นแถว, prediction เป็นคอลัมน์ โดยกำหนด Not Up เป็นคลาสลบและ Up เป็นคลาสบวก

| กลุ่ม | TN: Not Up→Not Up | FP: Not Up→Up | FN: Up→Not Up | TP: Up→Up |
| --- | --- | --- | --- | --- |
| ทั้งหมด | 5 | 7 | 2 | 6 |
| เช้า | 2 | 3 | 0 | 5 |
| บ่าย | 3 | 4 | 2 | 1 |
| ADVANC | 5 | 2 | 2 | 1 |
| KBANK | 0 | 5 | 0 | 5 |
| ADVANC เช้า | 2 | 2 | 0 | 1 |
| ADVANC บ่าย | 3 | 0 | 2 | 0 |
| KBANK เช้า | 0 | 1 | 0 | 4 |
| KBANK บ่าย | 0 | 4 | 0 | 1 |

**Regression: Task 3** (MAE/RMSE หน่วยบาท, MSE หน่วยบาท²)

| กลุ่ม | N | MAE | MSE | RMSE | Base MAE | Base RMSE | MSE improve | Paired N | Captured | ย้อนหลัง |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ทั้งหมด | 20 | 1.548 | 7.289 | 2.700 | 1.650 | 2.729 | 2.2% | 20 | 8 | 12 |
| เช้า | 10 | 2.496 | 13.779 | 3.712 | 2.700 | 3.755 | 2.3% | 10 | 4 | 6 |
| บ่าย | 10 | 0.600 | 0.800 | 0.894 | 0.600 | 0.894 | 0.0% | 10 | 4 | 6 |
| ADVANC | 10 | 1.232 | 4.410 | 2.100 | 1.200 | 2.098 | -0.2% | 10 | 4 | 6 |
| KBANK | 10 | 1.864 | 10.168 | 3.189 | 2.100 | 3.240 | 3.2% | 10 | 4 | 6 |
| ADVANC เช้า | 5 | 1.865 | 8.221 | 2.867 | 2.000 | 2.898 | 2.1% | 5 | 2 | 3 |
| ADVANC บ่าย | 5 | 0.600 | 0.600 | 0.775 | 0.400 | 0.632 | -50.0% | 5 | 2 | 3 |
| KBANK เช้า | 5 | 3.127 | 19.336 | 4.397 | 3.400 | 4.450 | 2.3% | 5 | 2 | 3 |
| KBANK บ่าย | 5 | 0.600 | 1.000 | 1.000 | 0.800 | 1.095 | 16.7% | 5 | 2 | 3 |

**ผลรายวันแยกรอบ** (สองหุ้นต่อ task/รอบ จึง N=2)

| วัน (2026) | รอบ | N T2 | T2 acc. | Base acc. | N T3 | T3 MAE | T3 RMSE | Base MAE | Base RMSE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 11-09 | เช้า | 2 | 50.0% | 100.0% | 2 | 0.980 | 1.180 | 1.000 | 1.000 |
| 11-09 | บ่าย | 2 | 50.0% | 0.0% | 2 | 0.500 | 0.707 | 0.500 | 0.707 |
| 11-10 | เช้า | 2 | 100.0% | 50.0% | 2 | 1.000 | 1.414 | 2.000 | 2.000 |
| 11-10 | บ่าย | 2 | 0.0% | 50.0% | 2 | 0.500 | 0.707 | 0.500 | 0.707 |
| 11-11 | เช้า | 2 | 100.0% | 0.0% | 2 | 4.000 | 4.472 | 4.000 | 4.472 |
| 11-11 | บ่าย | 2 | 50.0% | 100.0% | 2 | 1.000 | 1.414 | 1.000 | 1.414 |
| 11-12 | เช้า | 2 | 50.0% | 50.0% | 2 | 1.500 | 2.121 | 2.000 | 2.236 |
| 11-12 | บ่าย | 2 | 50.0% | 100.0% | 2 | 0.000 | 0.000 | 0.000 | 0.000 |
| 11-13 | เช้า | 2 | 50.0% | 50.0% | 2 | 5.000 | 6.403 | 4.500 | 6.364 |
| 11-13 | บ่าย | 2 | 50.0% | 100.0% | 2 | 1.000 | 1.000 | 1.000 | 1.000 |

### 7.3 อ่านผลอย่างไร

- Task 2 เช้ามี Accuracy 70% ใน 10 samples ส่วนบ่าย 40% ใน 10 samples ต้องดู baseline และจำนวน Up/Not Up ประกอบ โดยเฉพาะเซลล์ต่อหุ้น/รอบที่มีเพียง 5 samples
- Task 3 บ่ายมี MAE 0.600 บาท ส่วนเช้า 2.496 บาท การเทียบความยากระหว่างเช้ากับบ่ายต้องคำนึงว่าบ่ายเห็นข้อมูลภาคเช้าแล้ว และ anchor อยู่ใกล้ target กว่า
- Error ใหญ่ทำให้ RMSE สูงกว่า MAE ชัดเจน ตัวอย่าง KBANK เช้า 13 พ.ย. predict 246 เทียบ Actual 255 จึงผิด −9 บาทและมีส่วนเพิ่ม RMSE รอบเช้า ยังสรุปไม่ได้จากคะแนนเพียงอย่างเดียวว่าเกิดจาก input หรือโมเดล
- ADVANC รวมสองรอบมี MAE สูงกว่า baseline เล็กน้อย ส่วน KBANK ต่ำกว่า baseline ตัวเลขกลุ่มย่อยและรุ่นโมเดลมีไว้ช่วยตั้งคำถาม ไม่ใช้ผลห้าวันนี้เลือก threshold หรือสรุปว่ารุ่นใหม่ดีกว่ารุ่นเดิม
- Daily accuracy ของหนึ่ง task เมื่อรวมสองรอบมี N=4 จึงเปลี่ยนครั้งละ 25 percentage points; ต่อหุ้น/รอบทั้งสัปดาห์ N=5 จึงเปลี่ยนครั้งละ 20 percentage points

## 8. ต้องการเปรียบเทียบกับ Test/Validation ตอนฝึกโมเดล

ขั้นต่อไปที่ต้องการคือ **compare ผลสัปดาห์ 9–13 พ.ย. กับผล test/validation ที่วัดในขั้นฝึกโมเดลของรุ่นที่นำมา deploy** เพื่อดูว่าคุณภาพเมื่อรับข้อมูลจริงเปลี่ยนไปอย่างไร ตารางนี้ยังไม่ใส่คะแนนฝึก เพราะชุดผล Production ไม่ได้แนบ training evaluation ที่ยืนยันว่าเทียบกันได้ครบ และรายงานนี้ไม่อ่านผล Task 3 ที่อยู่ภายใต้ embargo

| กลุ่ม | ผลใช้งานที่จะเทียบ | ข้อมูล Test/Validation ที่ต้องจับคู่ |
|---|---|---|
| Task 2 Morning | Accuracy, balanced accuracy, F1 และ confusion matrix แยกหุ้นและรุ่น | Target open-to-close ของ session เดียวกัน, checkpoint, threshold, ช่วงข้อมูลและ N; แยก ResNet ออกจากรุ่นเดิม |
| Task 2 Afternoon | ผล V37/V40 และ threshold 0.50/0.45 | คะแนนของ final artifact/threshold ที่ส่ง deploy, ช่วง test/validation, class balance และแหล่ง external features |
| Task 3 Regression | MAE/RMSE เทียบ No-change แยกหุ้น รอบ และ actual model | Target/anchor/tick rule, หน่วยราคา, baseline, N และผลของ primary/fallback จาก test/validation ของรุ่นที่ได้รับอนุญาตให้นำมาใช้ |

การเปรียบเทียบควรแสดงตัวเลขสองฝั่งและส่วนต่าง พร้อมระบุความต่างของข้อมูล ไม่เอา development score ที่เคยใช้เลือกสูตรมาแทน independent test score และไม่ปรับโมเดลย้อนกลับจากผลสัปดาห์นี้แล้วรายงานเป็นการทำนายเดิม

## 9. สิ่งที่อาจพัฒนาต่อร่วมกับผู้พัฒนาโมเดล

### 9.1 ทำเหตุผลในการออกแบบโมเดลให้ตรวจสอบได้

อาจเสริมคำอธิบายจากเจ้าของโมเดลว่าเลือก feature groups, architecture, threshold และ fallback เพราะอะไร เชื่อมเหตุผลกับผล validation หรือสมมติฐานที่ตั้งไว้ก่อนวัดผล เพื่อให้ทีมเข้าใจว่าควรตรวจส่วนไหนเมื่อคะแนนใช้งานต่างจากตอนฝึก

ตัวอย่างคำถาม: การเปลี่ยน ADVANC threshold เป็น 0.50 ต้องการเพิ่มโอกาสทาย Up อย่างไร; ResNet ใช้ representation ใดเพื่อจับรูปแบบราคา; Task 3 primary กับ fallback ยอมแลกความซับซ้อน/ความต้องการข้อมูลอย่างไร

### 9.2 ทำข้อตกลง Input ของโมเดลให้ชัดเจนขึ้น

อาจพัฒนาตาราง input ต่อโมเดลที่ระบุ source, หน่วย volume, lookback, required/optional fields, วิธีรับมือช่องว่าง และเงื่อนไขใช้ fallback พร้อมตัวอย่าง input/output ที่เพื่อนรันเทียบกันได้ ประเด็นที่ควรให้ความสำคัญคือ Yahoo กับ training source ของ Task 2 บ่าย และความสอดคล้องของ volume/daily history ที่ใช้กับ Task 3

สองหัวข้อนี้เป็นสิ่งที่อาจพัฒนาต่อ การยืนยันสาเหตุที่คะแนนดีขึ้นหรือลดลงต้องใช้การทดลองที่กำหนดไว้ล่วงหน้าและข้อมูลเพิ่มเติม

## 10. ภาคผนวก: ผล Prediction เทียบ Actual ครบทุก Slot

Prediction ราคาทศนิยมแสดงสูงสุด 6 ตำแหน่งเพื่ออ่านง่าย; metric คำนวณจาก precision ของค่าที่ API ส่งกลับ เครื่องหมาย error เป็น `prediction − actual` และมีหน่วยบาทสำหรับ Task 3 ค่า baseline ของ Task 2 เป็น Not Up ทุกแถว

### TASK2 เช้า


| วัน (2026) | หุ้น | Predict | Score Up | Actual | ผล | Prediction evidence |
| --- | --- | --- | --- | --- | --- | --- |
| 11-09 | ADVANC | Not Up | 0.462007 | Not Up | ถูก | Replay/หลักฐานไม่ครบ |
| 11-09 | KBANK | Up | 0.487678 | Not Up | ผิด | Replay/หลักฐานไม่ครบ |
| 11-10 | ADVANC | Not Up | 0.427171 | Not Up | ถูก | ครบ |
| 11-10 | KBANK | Up | 0.506130 | Up | ถูก | ครบ |
| 11-11 | ADVANC | Up | 0.512852 | Up | ถูก | ครบ |
| 11-11 | KBANK | Up | 0.479775 | Up | ถูก | ครบ |
| 11-12 | ADVANC | Up | 0.626044 | Not Up | ผิด | ครบ |
| 11-12 | KBANK | Up | 0.473805 | Up | ถูก | ครบ |
| 11-13 | ADVANC | Up | 0.667096 | Not Up | ผิด | ครบ |
| 11-13 | KBANK | Up | 0.455657 | Up | ถูก | ครบ |

### TASK2 บ่าย


| วัน (2026) | หุ้น | Predict | Score Up | Actual | ผล | Prediction evidence |
| --- | --- | --- | --- | --- | --- | --- |
| 11-09 | ADVANC | Not Up | 0.305982 | Up | ผิด | Replay |
| 11-09 | KBANK | Up | 0.524101 | Up | ถูก | Replay |
| 11-10 | ADVANC | Not Up | 0.248373 | Up | ผิด | ครบ |
| 11-10 | KBANK | Up | 0.529965 | Not Up | ผิด | ครบ |
| 11-11 | ADVANC | Not Up | 0.291118 | Not Up | ถูก | ครบ |
| 11-11 | KBANK | Up | 0.578836 | Not Up | ผิด | ครบ |
| 11-12 | ADVANC | Not Up | 0.308325 | Not Up | ถูก | ครบ |
| 11-12 | KBANK | Up | 0.520828 | Not Up | ผิด | ครบ |
| 11-13 | ADVANC | Not Up | 0.361126 | Not Up | ถูก | Replay |
| 11-13 | KBANK | Up | 0.594855 | Not Up | ผิด | Replay |

### TASK3 เช้า


| วัน (2026) | หุ้น | Predict | Actual | Baseline | Signed error | Anchor | Prediction evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 11-09 | ADVANC | 338.676748 | 339.000 | 338.000 | -0.323252 | ย้อนหลัง | Replay/หลักฐานไม่ครบ |
| 11-09 | KBANK | 241.637393 | 240.000 | 241.000 | 1.637393 | ย้อนหลัง | Replay/หลักฐานไม่ครบ |
| 11-10 | ADVANC | 339.000000 | 337.000 | 339.000 | 2.000000 | ย้อนหลัง | ครบ |
| 11-10 | KBANK | 243.000000 | 243.000 | 241.000 | 0.000000 | ย้อนหลัง | ครบ |
| 11-11 | ADVANC | 338.000000 | 344.000 | 338.000 | -6.000000 | ย้อนหลัง | ครบ |
| 11-11 | KBANK | 243.000000 | 245.000 | 243.000 | -2.000000 | ย้อนหลัง | ครบ |
| 11-12 | ADVANC | 343.000000 | 343.000 | 344.000 | 0.000000 | เก็บตอน predict | ครบ |
| 11-12 | KBANK | 243.000000 | 246.000 | 243.000 | -3.000000 | เก็บตอน predict | ครบ |
| 11-13 | ADVANC | 342.000000 | 343.000 | 343.000 | -1.000000 | เก็บตอน predict | ครบ |
| 11-13 | KBANK | 246.000000 | 255.000 | 246.000 | -9.000000 | เก็บตอน predict | ครบ |

### TASK3 บ่าย


| วัน (2026) | หุ้น | Predict | Actual | Baseline | Signed error | Anchor | Prediction evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 11-09 | ADVANC | 338.000000 | 339.000 | 339.000 | -1.000000 | ย้อนหลัง | Replay |
| 11-09 | KBANK | 241.000000 | 241.000 | 240.000 | 0.000000 | ย้อนหลัง | Replay |
| 11-10 | ADVANC | 337.000000 | 338.000 | 337.000 | -1.000000 | ย้อนหลัง | ครบ |
| 11-10 | KBANK | 243.000000 | 243.000 | 243.000 | 0.000000 | ย้อนหลัง | ครบ |
| 11-11 | ADVANC | 344.000000 | 344.000 | 344.000 | 0.000000 | ย้อนหลัง | ครบ |
| 11-11 | KBANK | 245.000000 | 243.000 | 245.000 | 2.000000 | ย้อนหลัง | ครบ |
| 11-12 | ADVANC | 343.000000 | 343.000 | 343.000 | 0.000000 | เก็บตอน predict | ครบ |
| 11-12 | KBANK | 246.000000 | 246.000 | 246.000 | 0.000000 | เก็บตอน predict | ครบ |
| 11-13 | ADVANC | 343.000000 | 342.000 | 343.000 | 1.000000 | เก็บตอน predict | Replay |
| 11-13 | KBANK | 255.000000 | 254.000 | 255.000 | 1.000000 | เก็บตอน predict | Replay |

## 11. แนวทางนำไปทำสไลด์

| สไลด์ | ประเด็นที่หยิบจากรายงาน |
|---|---|
| 1 | โจทย์ 3 กลุ่มโมเดล, 2 หุ้น, 5 วัน, 40 slots |
| 2 | Flow รวมตั้งแต่ Fetch ถึง metric และแหล่งข้อมูลหลัก |
| 3 | Task 2 Morning: input → STFT/context → model → Up/Not Up |
| 4 | Task 2 Afternoon: morning signals + external/peers → V37/V40 |
| 5 | Task 3: features → log-return → anchor → ราคา และ primary/fallback |
| 6 | รุ่นโมเดลที่ใช้จริงในสัปดาห์และจำนวน sample |
| 7 | Actual/baseline นิยามอย่างไร และ paired samples ครบเท่าใด |
| 8 | ผล classification และ regression เทียบ baseline |
| 9 | Error ตัวอย่างและข้อจำกัดของ N=5 ต่อหุ้น/รอบ |
| 10 | เปรียบเทียบกับ test/validation ตอนฝึก และสิ่งที่อาจพัฒนาต่อ |

## 12. แหล่งหลักฐานและขอบเขตของรายงาน

- ผลตัวเลข: `GET /api/review?from=2026-11-09&through=2026-11-13` จาก [Production dashboard](https://cn340-project-ml.vercel.app/#/analysis); source record ล่าสุดใน response คือ `2026-11-14T09:09:19.811247+00:00` (16:09 ICT)
- Definitions: [prediction_rounds.json](../configs/prediction_rounds.json), [Local-first final spec](LOCAL_FIRST_PREDICTION_FINAL_SPEC.md), manifest และ feature/predict code ที่ลิงก์ในแต่ละ task
- Coverage/deploy: [Review Dashboard handoff](REVIEW_DASHBOARD_DEPLOY_HANDOFF.md) โดยอ่านสถานะล่าสุดวันที่ 14 พ.ย.
- Export XLSX ของ Dashboard มี `Daily` และ `Cumulative` สำหรับตรวจ prediction, actual, baseline, metric, รุ่นโมเดล และหลักฐานต่อ slot; ตารางในรายงานนี้ใช้ selected slots ชุดเดียวกัน

รายงานนี้เป็นการสรุปโค้ดที่เชื่อมระบบและผลที่บันทึกไว้ ไม่ได้รัน inference ใหม่หรือแก้ prediction เพื่อสร้างผลประเมิน ข้อมูลบางรายการไม่มี model metadata ครบจึงระบุช่องว่างตามจริง ผลรวมหลายรุ่นและจำนวน sample น้อยจำกัดข้อสรุปเรื่องความแม่นยำในอนาคต
