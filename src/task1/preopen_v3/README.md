# Pre-open V3: integer-baht closing-price parity

## ชุด 8–12 features — ทดลอง 2026-10-17

รอบใหม่ตามคำขอผู้ใช้กำหนด profiles 8, 10 และ 12 predictors แบบซ้อนกัน
ใช้ stable price phase, ATR, การเคลื่อนไหวในหน่วย ATR, close location,
relative volume, ประวัติคู่/คี่ และเพิ่ม two-stock context ในชุด 12 ตัว
อ่าน [ผลและสูตรของชุด 8–12 ตัว](BALANCED_RESULTS_TH.md)

```powershell
.\.venv\Scripts\python.exe -m src.task1.preopen_v3.train --config src/task1/preopen_v3/config_balanced.json --without-minutes --output result/task1/task1-preopen-v3-balanced812-normalization-v1
```

ใช้ 3 profiles × 3 scalers × 4 model families พร้อม baseline เดิม โดยคงข้อมูล,
split, seed และ hyperparameters เพื่อเปรียบเทียบกับรอบ 2–3 ตัวได้บนวันเดียวกัน
คำว่า balanced ใน config หมายถึงเลือกตัวแปรให้ครอบคลุมหลายกลุ่ม ไม่ได้เปลี่ยน
selection metric เป็น balanced accuracy หรือเพิ่ม class weighting
หลัง training-only constant/correlation filter จำนวนที่เก็บจริงอาจน้อยกว่าขนาด
profile; `manifest.json` ระบุรายชื่อที่คงไว้ในแต่ละ fold และ final refit
Prediction ใช้ API/CLI เดิมกับ bundle ของ output นี้ได้โดยไม่ส่ง minute data

## ชุดเล็ก 2–3 features และผล normalization

มี experiment แยกที่ใช้ predictor เพียง 2 หรือ 3 ตัว ตามคำขอผู้ใช้:
`sin(pi*C[t-1])`, `cos(pi*C[t-1])` และเพิ่ม `ATR_20[t-1]` เฉพาะชุดสามตัว
ตัวแปรสำหรับ baseline, date และ cutoff เป็น metadata ไม่เข้าสู่ ML เป็น feature เพิ่ม
อ่าน [ผลทดลองชุดเล็ก](COMPACT_RESULTS_TH.md) สำหรับ accuracy ก่อน/หลัง scaling
ส่วนรายละเอียด candidate pool 54 ตัวด้านล่างเก็บเป็นประวัติของรอบแรก

```powershell
.\.venv\Scripts\python.exe -m src.task1.preopen_v3.train --config src/task1/preopen_v3/config_compact.json --without-minutes --output result/task1/task1-preopen-v3-compact23-normalization-v2
```

`config_compact.json` ตรึง 2 profiles × 3 normalization methods × 4 model families
พร้อม baseline สองตัว เปรียบเทียบ passthrough, StandardScaler และ RobustScaler
ทุก scaler fit เฉพาะ training fold แต่ละคู่ feature-count/scaler เลือก model ด้วย
inner validation ของตัวเอง ก่อนให้คะแนน outer 400 วันเดียวกัน
ตาราง `normalization_summary.csv` จึงไม่ใช่การหยิบ model ที่ได้คะแนน outer สูงสุดมาแสดง
ส่วน `candidate_summary.csv` แสดง fixed-model comparisons สำหรับตรวจผล scaler โดยตรง
และ `normalization_paired_comparisons.csv` เก็บผลต่าง/ช่วงความเชื่อมั่นเทียบไม่ scaling

Prediction ใช้ API/CLI ด้านล่างได้โดยเปลี่ยน bundle path เป็น output ของชุดเล็ก
และไม่ส่ง minute data. `build_features` จะคำนวณ candidate predictors เพียงสามตัว
แทนการสร้าง 54 ตัวแล้วค่อยซ่อนคอลัมน์ตอน fit รุ่นเดิมและ artifact เดิมยังอยู่ครบ

รุ่นนี้ทำตามโจทย์ที่ผู้ใช้ยืนยันเมื่อ 2026-10-16: ทำนาย ADVANC และ KBANK
แยกกันก่อน **08:30 Asia/Bangkok ของวันเป้าหมาย** ว่าราคาปิดทางการวันนั้น
เมื่อตัดทศนิยมออกเป็นคู่หรือคี่ ใช้ Decimal ก่อนตัดทศนิยม ไม่มีการปัดขึ้น:

```text
label = floor(raw official closing price in baht) % 2
0 = Even, 1 = Odd
150.25 -> Even; 150.99 -> Even; 151.50 -> Odd; 506 -> Even
```

ตัวอย่างเป็นนิยาม label ทั่วไป ส่วนข้อมูลราคาจริงต้องผ่าน tick-grid validation
ด้วย ไม่ปัดราคาที่ผิด grid เพื่อบังคับให้ผ่าน นิยามนี้แตกต่างจาก SET tick parity
ใน preopen_v1/v2 และไม่ใช่กติกาพนันที่ได้รับการยืนยันจากเจ้ามือ

## Data and availability contract

- อ่านเฉพาะ `setsmart_eod`, `1d`, ADVANC/KBANK จาก master V1.1 ที่ตรึง SHA-256
  ใน `config.json`: Development 2021-01-04 ถึง 2026-06-11
- Arrow กรองวันที่/source/symbol ก่อนแปลงเป็น pandas; ไม่เรียก legacy label audit
  ที่เคยอ่าน master ทั้งหมด อย่างไรก็ดี checksum เป็นการอ่าน bytes ทั้งไฟล์
  ไม่ใช่การประเมินหรือเปิดเผย label ของ sealed rows
- ข้อมูล `retrieved_at` เป็นเวลาที่ backfill ภายหลัง ไม่ใช่เวลาที่รู้ข้อมูลในอดีต
  งานวิจัยจึงสมมุติ daily พร้อมเวลา 18:00 ของ session นั้นอย่างเปิดเผย
- ใช้ raw official OHLCV ของ session ก่อนหน้าได้ทั้งวัน ไม่มีข้อมูลราคา/volume
  ของวันเป้าหมายใน feature; weekday ของวันเป้าหมายรู้ล่วงหน้าได้
- ราคาหุ้นอีกตัวเป็น context จาก raw official data เดียวกัน ไม่เรียกว่า SET
  หรือ sector index และไม่ใช้ auxiliary reference ที่ระบุ adjusted price
- กลุ่ม minute เสริมใช้ cache เดิมของวันก่อนหน้า **09:55 ถึง 15:45 เท่านั้น**
  ไม่ใช่ข้อมูล closing auction ไม่ใช้ MT5 volume/tick volume/spread เป็น SET volume
  timezone และ completion ของต้นทางยังเป็น inherited assumptions
- มีข้อมูล MT5 ทั้งวันและ SET/sector export เพิ่มเติมในเครื่อง แต่รุ่นแรกยังไม่รวม
  เพราะต้องตรวจ publication, session และ completeness เพิ่มเติมก่อนกำหนดการทดลองใหม่
- Live input ต้องมี `available_at` จริงแบบ timezone-aware; เมื่อไม่มี timestamp นี้
  ระบบปฏิเสธการทำนาย live แทนการถือว่า historical availability เป็นข้อพิสูจน์

08:30 เป็น deadline ของ assignment นี้ ไม่ใช่เวลาเปิด SET:
[ตาราง SET](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)
ระบุช่วง pre-open ของหุ้นปกติเริ่ม 09:30

## Feature extraction and cleaning

ใช้ `data.py` ตรวจ source/schema, วันที่ซ้ำ, ความสมบูรณ์, finite/positive prices,
OHLC ordering, volume ไม่ติดลบ และ tick grid. Duplicate หยุดเพื่อให้แก้ conflict;
แถวผิดคุณภาพเข้า quarantine พร้อมเหตุผล ไม่แก้ raw หรือเติมราคาด้วย interpolation.
Volume ศูนย์เก็บไว้พร้อม flag เพราะอาจเป็นเหตุการณ์จริง ไม่ตัดออกอัตโนมัติ

ก่อนคำนวณ lag จะ reindex ตาม session grid เดิมรวมวันที่ quarantine ทำให้แถวที่หาย
ไม่กลายเป็นการดึงราคาที่เก่ากว่าไปเรียกว่าวันก่อนหน้า หลัง warm-up 60 sessions
จึงเข้าประเมิน ค่าว่างของ indicator จะเติมด้วย training median ภายในแต่ละ fold

| กลุ่ม | Feature/เหตุผลหลัก |
|---|---|
| Position | ราคาปิดวันก่อน, integer parity, เศษบาท, ระยะถึงขอบบาทด้านบน, sin/cos รอบ 2 บาท, flag ราคา >=400 |
| History | อัตรา Odd และอัตราสลับคู่คี่ย้อนหลัง 5/20/60 sessions |
| Dynamics | returns 1/2/5/10/20 sessions, body/range/close location, gap ของวันก่อน, volatility, MA distance, ATR และระยะขอบบาทต่อ ATR |
| Liquidity | relative daily volume, log volume, zero-volume flag และ daily illiquidity proxy |
| Context | returns/volatility ของหุ้นหลักอีกตัว, weekday และช่วงห่างวันหยุด |
| Intraday | ผลตอบแทน/range/realized volatility จากแท่งที่สังเกตได้, ผลตอบแทนท้าย 30 นาที, coverage, staleness และจำนวนแท่ง |

ชื่อ สูตร เหตุผล และ availability ราย feature สร้างเป็น `feature_dictionary.csv`
จาก logic เดียวกับโค้ด; `feature_quality.json` บันทึก missingness/จำนวนค่าที่ต่างกัน
Baseline และ feature history ทั้งหมดคำนวณด้วย integer-baht parity ใหม่

**ข้อควรตีความ:** การใช้ grid 2 บาทตั้งแต่ราคา 400 ขึ้นไปทำให้ราคาบน grid
เป็นจำนวนคู่ทั้งหมด หาก accuracy สูงในช่วงนี้ต้องเทียบ baseline และแยกตาม price band
ก่อนอ้างว่า ML เรียนรู้ได้ดี [กฎ tick size ของ SET](https://www.set.or.th/en/market/information/trading-procedure/price-bands-and-tick-sizes)

## Evaluation and model selection

Feature profiles เพิ่มทีละกลุ่ม: position -> history -> dynamics+liquidity ->
context -> intraday. มี Logistic Regression, Random Forest, Histogram Gradient
Boosting และ ANN แบบ sklearn MLP ซึ่งอยู่ใน dependency เดิม ไม่เพิ่ม ANN framework

แต่ละ fit ใช้ pipeline เดียว: training median -> ตัด constant/คู่ที่ correlation
สูงกว่า 0.98 -> ANOVA เลือกไม่เกิน 24 features เมื่อจำเป็น -> StandardScaler -> model.
ทุกขั้น fit เฉพาะ training fold; MLP/Logistic ที่ไม่ converge ไม่มีสิทธิ์ถูกเลือก
การคัดกรอง ANOVA เป็นวิธีคัดเลือก ไม่ใช่การอ้าง statistical significance ของ feature

- 4 outer expanding folds × 100 sessions, gap 1 session
- ภายใน outer training แต่ละรอบใช้ 2 inner folds × 60 sessions, gap 1 session
- เลือก accuracy สูงสุด, balanced accuracy เป็น tie-break แล้วใช้ลำดับที่ตรึงใน config
- รวม training-majority และ previous-integer-parity เป็นตัวเลือกด้วย จึงเลือก baseline
  ได้เมื่อ ML ยังไม่ชนะ; threshold ตรึง 0.5 ไม่ปรับจาก outer result
- รายงาน accuracy, balanced accuracy, F1 ของ Odd, Brier score, ROC AUC,
  confusion matrix, class distribution และ train/validation gap
- `selected_workflow` คือคะแนนของกระบวนการเลือกจาก inner folds ที่เปลี่ยนได้ในแต่ละ outer fold;
  ชุด refit สุดท้ายเลือกจาก inner folds ของ Development ทั้งชุด จึงไม่ใช่โมเดลเดียว
  ที่เคยสร้าง prediction ทั้ง 400 วัน
- รายงาน candidate ทุกชุดบน outer folds เพื่อวิเคราะห์ ablation แต่ไม่ใช้ผลนั้น
  เปลี่ยน search space หรือเลือก final winner ย้อนหลัง
- ช่วงความเชื่อมั่นใช้ paired moving-block bootstrap ต่างจาก baseline เป็นข้อมูลประกอบ
  ไม่ใช่หลักฐานที่แก้ปัญหาการใช้ Development ซ้ำในงานวิจัยก่อนหน้า
- Permutation importance ของโมเดลที่ถูกเลือกในแต่ละ outer fold ใช้อธิบายเท่านั้น
  ไม่ย้อนกลับมาคัดเลือก feature และ correlated features อาจบดบัง importance กัน
- ไม่อ่าน label เข้า pandas หรือประเมิน sealed Test ตั้งแต่ 2026-06-12

แนวทางอ้างอิง: [sklearn leakage prevention](https://scikit-learn.org/stable/common_pitfalls.html),
[lagged time-series features](https://scikit-learn.org/stable/auto_examples/applications/plot_time_series_lagged_features.html)

## Reproduce on Python 3.11

ใช้ environment จาก requirements เดิม ไม่มี dependency เพิ่ม:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/task1/preopen_v3 -p "test_*.py" -v
.\.venv\Scripts\python.exe -m src.task1.preopen_v3.train --output result/task1/task1-preopen-v3-integer-baht-v1-final
```

หรือใช้ `--without-minutes` และระบุ output ใหม่เพื่อทดลอง daily-only.
Output ต้องไม่เคยมีอยู่; config และ search space ถูกบันทึกก่อนเริ่ม scoring
ผลลัพธ์/Parquet/model อยู่ใต้ `result/task1/` ตาม `.gitignore` และไม่ถูก commit อัตโนมัติ

ไฟล์สำคัญคือ `manifest.json`, `task1_preopen_bundle.joblib`, `feature_schema.json`,
`feature_dictionary.csv`, `cleaning_report.json`, `feature_quality.json`,
`candidate_summary.csv`, `<SYMBOL>_predictions.csv`, `<SYMBOL>_fold_metrics.csv`,
`<SYMBOL>_inner_scores.csv`, `<SYMBOL>_importance.csv`, และ `REPORT.md`.
Manifest ระบุ environment, config/code/data hashes, seed, วันที่ และตัวเลือกแต่ละ fold

## Integrate predictions

ส่ง daily history ตาม schema ใน `feature_schema.json`, ประวัติพอสำหรับ rolling
อย่างน้อย 60 sessions (แนะนำเก็บมากกว่า 61), และ session ก่อนหน้าที่ตรวจจากปฏิทิน SET
หากเลือก intraday profile ต้องส่ง minute history ด้วย ใช้ feature builder เดียวกับ train

```python
from src.task1.preopen_v3.predict import load_bundle, predict_preopen

bundle = load_bundle("result/task1/task1-preopen-v3-integer-baht-v1-final")
result = predict_preopen(
    bundle,
    official_daily_history_with_available_at,
    target_date="YYYY-MM-DD",
    expected_previous_session="YYYY-MM-DD",
    minutes=completed_minute_history_with_available_at,  # None if not required
)
```

Live ใช้นาฬิกาจริง ตรวจวันเป้าหมายและตรวจ deadline ทั้งก่อน/หลังคำนวณ
โมเดลต้องฝึกถึงวันก่อนวันเป้าหมายและประวัติต้องสิ้นสุดตรง session ที่คาดไว้
API ยังไม่เชื่อม exchange calendar/data provider อัตโนมัติ ผู้เรียกต้องยืนยัน session

Replay smoke test ใช้เฉพาะ history จนถึง 2026-06-11 และไม่โหลด/ให้คะแนน actual
ของวันที่ 2026-06-12:

```powershell
.\.venv\Scripts\python.exe -m src.task1.preopen_v3.predict --bundle result/task1/task1-preopen-v3-integer-baht-v1-final --daily data/processed/task1-provisional/master_prices_v1_1.parquet --date 2026-06-12 --previous-session 2026-06-11 --replay-at 2026-06-12T08:00:00+07:00 --output result/task1/task1-preopen-v3-integer-baht-v1-final/replay_smoke.json
```

เพิ่ม `--minutes data/processed/task1-pooled-flip-v3/bars_1m.parquet` หากโมเดลต้องใช้
intraday. Replay ติดสถานะ `HISTORICAL_REPLAY_NOT_LIVE` เสมอ จึงไม่ใช่ blind prediction

หากมีไฟล์ minute history แต่ summary ของ session ใดหาย จะใช้ training median
ตามนโยบายเดียวกับ validation และคืน `minute_summary_available=false` ในผลทำนาย
เมื่อส่ง history ที่ clean ไว้แล้วผ่าน Python API ต้องส่ง `session_dates` จาก cleaning
audit ด้วย เพื่อรักษาวันที่ quarantine ของหุ้นทั้งสองตัวและไม่เลื่อน lag ข้ามวันนั้น

## Deliverable status

อ่าน [RESULTS_TH.md](RESULTS_TH.md) สำหรับผลจริงและข้อจำกัด รุ่นนี้เป็นงานวิจัย
Development ที่ทำซ้ำได้ ยังไม่มี independent Test หรือผล blind deployment ยืนยัน
ควรส่งอาจารย์พร้อมรายงานข้อจำกัด ไม่ใช้คะแนนย้อนหลังรับประกันความแม่นในอนาคต
