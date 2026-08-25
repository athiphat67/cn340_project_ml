# Data Knowledge Base — KBANK และ ADVANC

เอกสารนี้เก็บเฉพาะความรู้ที่มีผลต่อ decision ของโปรเจกต์ ไม่คัดลอกบทเรียนทั้งหมด แต่ระบุ source, สิ่งที่ต้องเข้าใจ และกฎที่นำมาใช้

## ลำดับแหล่งอ้างอิง

1. **SET/SEC/issuer specifications** สำหรับนิยามตลาด, schema, session, corporate action และเวลาประกาศข้อมูล
2. **Official library documentation** สำหรับพฤติกรรมของ API และ parameter
3. **ตำราและหลักสูตร** สำหรับวิธีสำรวจ, preprocessing และ evaluation
4. Blog, video และ notebook ใช้หาแนวคิดได้ แต่ไม่ใช้ยืนยัน data definition

## เนื้อหาที่ต้องอ่านในช่วง discovery

### 1. SET data semantics

- [OAQ Data Specification V1.3](https://media.set.or.th/set/Documents/2023/Apr/07_1_OAQ_Specification.pdf): นิยาม EOD price, turnover, corporate-action code, instrument state และ market/index statistics
- [Security Profile and Corporate Action Specification](https://media.set.or.th/set/Documents/2022/Jul/02_1_Reference_Data_Specification.pdf): symbol/orderbook lifecycle, split/par change, dividend, rights และ effective date
- [SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours): morning/afternoon sessions, intermission และ random open/close
- [SET Tick Sizes and Price Limits](https://www.set.or.th/en/market/information/trading-procedure/price-bands-and-tick-sizes): valid price increments และ daily limits

สิ่งที่ใช้ในโปรเจกต์:

- เวลาอ้างอิงหลักคือ `Asia/Bangkok`
- daily bar ต้องผูกกับ `trade_date`; intraday bar ต้องผูกกับ session
- symbol และ orderbook identity ต้องแยกจาก source-specific ticker
- corporate action และ trading state เป็นส่วนหนึ่งของคุณภาพข้อมูล ไม่ใช่รายละเอียดเสริม

### 2. Data preparation และ EDA

- [Made With ML — Data Preparation](https://madewithml.com/courses/mlops/preparation/): ingestion และบทบาทของ train/validation/test; บทเรียนเตือนให้หลีกเลี่ยง random shuffle เมื่อเกิด time-series leakage
- [Made With ML — Exploratory Data Analysis](https://madewithml.com/courses/mlops/exploratory-data-analysis/): EDA มีหน้าที่ตอบว่าข้อมูลเพียงพอต่อโจทย์หรือไม่ และควรทำซ้ำเมื่อ distribution เปลี่ยน
- [Made With ML — Data Preprocessing](https://madewithml.com/courses/mlops/preprocessing/): joins, missing values, outliers, feature engineering, cleaning และ transformations

สิ่งที่ใช้ในโปรเจกต์:

- raw input ต้อง immutable
- EDA ต้องแยก data-quality anomaly ออกจาก market event
- transformation ที่เรียนรู้ค่า เช่น scaler/imputer ต้อง fit จาก train เท่านั้นเมื่อเข้าสู่ modeling stage
- notebook ใช้สำรวจได้ แต่ logic ที่ต้องทำซ้ำต้องย้ายเป็น module/script ในภายหลัง

### 3. Time-series validation

- [Forecasting: Principles and Practice — Time Series Cross-validation](https://otexts.com/fpp3/tscv.html): แต่ละ test origin ต้องใช้เฉพาะ observations ก่อนหน้า
- [scikit-learn `TimeSeriesSplit`](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html): splitter สำหรับข้อมูลเรียงเวลาและรองรับ `gap`

สิ่งที่ใช้ในโปรเจกต์:

- ห้าม random split ข้ามเวลา
- validation ใช้เลือก feature/model; test ใช้ final reporting
- target horizon และ rolling window ต้องถูกนำมาพิจารณาเมื่อตั้ง gap
- cutoff ของแต่ละ prediction ต้องระบุว่าฟิลด์ใดทราบแล้วจริง

### 4. Yahoo/yfinance behavior

- [yfinance download API](https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html): intervals, `auto_adjust`, `actions`, timezone behavior และข้อจำกัด intraday 60 วัน
- [yfinance disclaimer](https://ranaroussi.github.io/yfinance/index.html): project ไม่ได้เป็นส่วนหนึ่งของ Yahoo และต้องตรวจสิทธิ์การใช้ข้อมูลกับ Yahoo

สิ่งที่ใช้ในโปรเจกต์:

- ตั้ง `auto_adjust` โดยชัดแจ้งทุกครั้ง ห้ามพึ่ง default
- เก็บ source symbol และ provenance
- Yahoo ใช้ prototype/audit ได้ แต่ต้องตรวจข้ามแหล่งก่อนเป็น final dataset
- อย่าใช้ intraday 60 วันเป็นหลักฐานว่ามี history เพียงพอสำหรับ train

## Financial-data pitfalls ที่ทีมต้องรู้

### Look-ahead leakage

feature ใช้ได้ต่อเมื่อมีข้อมูลนั้นจริงก่อน cutoff ตัวอย่างที่ผิดคือใช้ daily high/low/close ของวันที่ยังไม่ปิด หรือ join งบการเงินด้วยวันสิ้นงวดแทนวันประกาศ

### Corporate-action mismatch

การใช้ adjusted close ร่วมกับ raw open/high/low อาจทำให้ OHLC ไม่สอดคล้อง ต้องเก็บ adjustment policy และตรวจ invariants เสมอ

### Missing is not zero

null bar, zero volume, market holiday, intermission, suspension และ provider outage เป็นคนละเหตุการณ์ ห้ามแทนทั้งหมดด้วย zero หรือ forward-fill แบบเดียวกัน

### Partial bars

intraday API อาจคืน bar ที่กำลังก่อตัวอยู่ ณ เวลาดึง ต้องมี `is_complete` และ exclude partial bar จาก training/prediction input ตาม cutoff

### Point-in-time fundamentals

งบการเงินอาจประกาศหลัง period end และอาจถูก restate ต้องเก็บ announced/retrieved/version timestamps มิฉะนั้น backtest จะเห็นข้อมูลอนาคต

### Target semantics

ก่อนสร้าง target ต้องตอบให้ได้ว่า:

- Task 1 ใช้หน่วยราคาใดตัดสินคู่/คี่ โดยต้องสอดคล้องกับ tick size ของ SET
- Task 2 เปรียบเทียบราคาใดกับราคาใด และ horizon เท่าไร
- Task 3 ทำนาย raw หรือ adjusted price ณ เวลาใด

นี่เป็น cross-team decision และยังไม่ควรถูกฝังใน data discovery code

## สิ่งที่ยังไม่จำเป็นต้องอ่าน

- distributed data processing
- feature store
- model serving/monitoring เชิงลึก
- LSTM/Transformer/RL สำหรับ trading
- alternative data และ sentiment pipeline

กลับมาอ่านเมื่อ data source, contract, target, cutoff และ baseline pipeline ผ่านการอนุมัติแล้ว

## Definition of ready สำหรับ master-dataset phase

ทีมต้องอนุมัติ:

1. source หลักและ source สำรอง
2. interval และ historical coverage
3. timezone, trading calendar และ cutoff
4. raw/adjusted/corporate-action policy
5. canonical schema และ validation gates
6. target definitions ของ Task 1–3
7. storage/license policy

ถ้ายังขาดข้อใด ให้ทำ discovery ต่อและยังไม่สร้าง master dataset
