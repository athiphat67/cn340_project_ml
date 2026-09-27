# Task 3 v5 — Final Research Report

## สถานะของรายงาน

- โครงการ: Thai Stock Machine Learning Project — Task 3 Price Regression
- หุ้น: KBANK และ ADVANC
- รุ่นวิจัย: Task 3 v5, revision ที่ใช้งานจริงคือ v5.2-scale-free
- ช่วงเวลารายงาน: 2026-09-10 ถึง 2026-09-11
- แหล่งข้อมูลของรายงาน: เอกสาร Markdown 00–20 ใน src/task3/versions5
- สถานะสุดท้าย: final test เปิดและอ่านครั้งเดียวตาม authorization แล้ว; v5 อยู่ในสถานะรายงานผล
- Final test: ผ่าน technical gates ทั้งหมด แต่ผลด้าน performance ต้องอ่านตามตัวเลขจริง ไม่ใช่ตีความว่าเป็นการรับประกันผลในอนาคต

> หมายเหตุเรื่องลำดับเวลา: เอกสารระหว่างทางบางฉบับ เช่น 00_INDEX, 02_MILESTONES และ 19_MF_FINAL_FREEZE_REPORT ถูกเขียนก่อนการอนุมัติเปิด final test จึงยังระบุว่า MF รอ freeze หรือ M7 ถูกล็อกอยู่ รายงานฉบับนี้ใช้ 20_M7_FINAL_REPORT.md ซึ่งเป็นหลักฐานเหตุการณ์ล่าสุด เป็น source of truth ของสถานะสุดท้าย และเก็บสถานะก่อนหน้าไว้เป็น chronology เพื่อไม่ให้เกิดความสับสน

## 1. Executive summary

Task 3 v5 ตั้งคำถามว่า:

> จากข้อมูลที่พร้อมใช้งานจริงไม่เกินเวลา 15:59 น. สามารถทำนายราคาปิดทางการของ KBANK และ ADVANC ในวันซื้อขายเดียวกันได้แม่นกว่า no-change baseline อย่างสม่ำเสมอหรือไม่

สัญญาการทำนายคือใช้ข้อมูลที่มี availability ไม่เกิน 15:59:00 ตามเวลา Asia/Bangkok สร้าง prediction ให้เสร็จก่อน 16:00:00 และส่งผลเป็นราคาปิดทางการแบบ raw-unadjusted หน่วยบาทต่อหุ้น โดยไม่ใช้ราคาปิดทางการของวันปัจจุบันหรือข้อมูลหลัง cutoff ใน feature และไม่ใช้ final-test labels เพื่อเลือกหรือปรับระบบ

ระบบที่ผ่านการ freeze และนำไปทดสอบครั้งสุดท้ายคือ:

| รายการ | KBANK | ADVANC |
|---|---|---|
| Target | T3_LOG_RETURN | T3_LOG_RETURN |
| Information set | D0_TARGET_STOCK_ONLY | D0_TARGET_STOCK_ONLY |
| Features | F0 จำนวน 7 + F1 จำนวน 4 รวม 11 ตัว ตามลำดับที่ freeze | เหมือนกัน |
| Model | Ridge, intercept, solver svd | เหมือนกัน |
| Alpha | 10 | 100 |
| Price-space shrinkage | lambda = 0.10 | lambda = 0.10 |
| Refit ใน final period | ไม่มี; ใช้ full-development state แบบ static | ไม่มี |
| Output | official raw close หน่วย THB | official raw close หน่วย THB |

ผล final test แบบ one-time untouched holdout:

| Symbol | Rows | Candidate RMSE | B0 RMSE | RMSE improvement | OOS R² |
|---|---:|---:|---:|---:|---:|
| KBANK | 250 | 0.683479 | 0.689202 | +0.830% | 0.016541 |
| ADVANC | 250 | 1.241437 | 1.249000 | +0.606% | 0.012074 |

ผลสรุปคือ candidate ชนะ B0 ใน primary price RMSE สำหรับทั้งสองหุ้นใน final window ขนาด gain เล็ก แต่เป็นบวกทั้งคู่ และผ่าน technical verification ทั้ง 17 gates โดยไม่มี missing prediction, non-finite prediction, fallback, exclusion ที่ไม่ประกาศ หรือ deviation ใด ๆ อย่างไรก็ตาม candidate มี MAE สูงกว่า B0 เล็กน้อยใน final test และยังคงมี trade-off เดิม: ได้ประโยชน์ในวันที่ราคาขยับ แต่ B0 เป็น exact prediction ในวันที่ official close เท่ากับ cutoff price

## 2. จุดเริ่มต้นและ research narrative

### 2.1 เหตุผลที่ต้องเริ่ม v5 ใหม่

v5 ถูกออกแบบให้เป็น research restart สำหรับ KBANK และ ADVANC โดยทุก experiment, prediction, metric, decision และ freeze ต้องสร้างหลักฐานใหม่ภายใต้ protocol ของ v5 ผลหรืออันดับจาก v1–v4 ไม่ถูกนำมาเลือก target, data, feature, model, threshold หรือ acceptance rule ของ v5

การ reuse code เดิมทำได้เฉพาะส่วนที่ผ่านการ audit ใหม่ว่า:

1. เป็น point-in-time
2. ไม่เกิด data leakage
3. ทำตาม interface และ contract ของ v5
4. มี verification ใหม่ภายใต้ v5

ดังนั้นการใช้ implementation เดิมไม่ถือเป็นการ reuse evidence เดิม

### 2.2 คำถามวิจัยแบบแยกขั้น

workflow ไม่ทำ full grid ของ data × feature × model ตั้งแต่แรก แต่เดินตาม champion–challenger:

1. Target representation ใดเหมาะกับ metric ของโครงการ
2. Data/information source ใดเพิ่ม signal เหนือ target-stock-only
3. Feature family ใดเพิ่ม incremental value เมื่อ data source ถูก freeze
4. Model family ใดใช้ information set เดียวกันได้ดีที่สุด
5. Gain ยังคงอยู่หลัง tuning, ablation และ robustness หรือไม่
6. ระบบที่ freeze แล้วผ่าน untouched final test หรือไม่

ลำดับการทำงานคือ:

PROTOCOL → DATA READINESS → SPLIT/MANIFEST FREEZE → BASELINE → TARGET SELECTION → DATA/INFORMATION SCREENING → FEATURE SCREENING → MODEL COMPARISON → TUNING → ROBUSTNESS → FINAL FREEZE → ONE FINAL TEST

ทุก experiment ต้องมี research question, hypothesis, parent/champion, frozen inputs, config, seed, budget, pass/park/reject criteria และ artifacts ที่ประกาศก่อนรัน หากผลไม่ผ่านจะเก็บไว้เป็น REJECT, PARK, failed หรือ inconclusive ไม่ลบเพื่อทำให้ประวัติดูดีขึ้น

### 2.3 บทบาทของ owner และ AI

Owner เป็นผู้ตัดสิน research question, target, allowed data, cutoff, split/test policy, metric, budget, promotion, freeze และ final interpretation

AI มีหน้าที่ช่วยสร้าง pipeline, feature, model adapter, config, runner, metrics, evidence และ draft report แต่ห้าม:

- เปลี่ยน target, metric, split หรือ acceptance criteria เงียบ ๆ
- ใช้ final test เพื่อ tune
- เพิ่มข้อมูลหลัง cutoff
- promote model อัตโนมัติ
- ลบ failed experiment หรือ rewrite history

## 3. Frozen protocol และ prediction contract

### 3.1 เวลาและความหมายของข้อมูล

| Contract | ค่าที่ freeze |
|---|---|
| Timezone | Asia/Bangkok |
| Information cutoff | 15:59:00 inclusive |
| Prediction deadline | ก่อน 16:00:00 exclusive |
| Output | float64 prediction ของ same-day official raw close หน่วย THB |
| Historical bar rule | ใช้ bar เมื่อ bar_end <= 15:59:00 |
| MT5 timestamp | เป็น bar opening time; v5 คำนวณ bar_end = timestamp + 1 นาที |
| Boundary สำคัญ | bar เปิด 15:58 และจบ 15:59 ใช้ได้; bar เปิด 15:59 และจบ 16:00 ห้ามใช้ |

Official close ของ SET มาจาก closing auction หลัง continuous session จบที่ประมาณ 16:30 และเวลาปิดจริงอยู่ราว 16:35–16:40 ดังนั้น horizon จาก 15:59 ถึง outcome ไม่ใช่ 36 นาทีคงที่ แต่ประมาณ 36–41 นาที และแตกต่างกันรายวัน

Outcome gap จึงประกอบด้วยสองกลไก:

1. การเคลื่อนไหวช่วง continuous: P_16:30 − L_t
2. การเคลื่อนไหวช่วง auction: C_t − P_16:30

โดย C_t คือ official close และ L_t คือราคาปิดของ 1-minute bar สุดท้ายที่พร้อมใช้ ณ cutoff ค่า P_16:30 ไม่พร้อมใช้ ณ cutoff จึงเป็น descriptive diagnostic เท่านั้น ห้ามนำเข้า feature, target กลาง หรือ model selection

### 3.2 Data source และ price basis

Development feature source คือไฟล์ 1-minute Parquet ของ KBANK และ ADVANC ใต้:

data/final_data/master_dataset_1min_&_5min/1m/

Canonical daily target/history คือ:

data/final_data/master-prices-v1-2/master_prices_v1_2.parquet

release manifest ระบุ price basis เป็น raw_unadjusted และข้อมูลครอบคลุมถึง 2026-09-04

SETSMART adjusted-price data เป็น supplementary information สำหรับ Phase 2 เท่านั้น ห้ามใช้เป็น v5 label หรือ daily official-close history เพราะ adjusted values อาจรวม corporate action ที่เกิดภายหลัง

Development scoring window คือ 2021-01-04 ถึง 2025-08-25 ส่วน final-test metadata window คือ 2025-08-26 ถึง 2026-09-04 inclusive

ไฟล์ต้นฉบับมี development และ final rows อยู่ใน row group เดียวกัน จึงมี trusted builder แยกเป็น physical development และ sealed partitions ข้อมูล sealed ถูกล็อก ห้าม normal development loader อ่าน path ที่มี component ชื่อ sealed และ final-test contents ต้องไม่ถูกเปิดจนกว่าจะมี MF freeze และ explicit authorization

### 3.3 Data readiness gates DQ01–DQ10

ก่อน baseline หรือ target screen ต้องผ่าน hard gates ทั้ง 10 ข้อ และ downstream runner ต้อง re-derive population แล้วเทียบ eligible_dates_sha256 กับ scoring manifest

| Gate | ตรวจสอบ |
|---|---|
| DQ01 Source contract | path, SHA-256, symbol, interval, timezone, market, currency, price basis, timestamp และ coverage |
| DQ02 Schema/invariants | columns, null, duplicates, finiteness, OHLC relationship, positive price, non-negative volume |
| DQ03 Calendar/session | ปฏิทินสองหุ้นตรงกันและทุก official session มี intraday fact |
| DQ04 Intraday completeness | bars ก่อน cutoff, internal gap, minute fill ratio และ simultaneous outage |
| DQ05 Cutoff origin quality | อายุของ last eligible bar ณ cutoff |
| DQ06 Label quality | coverage, uniqueness, positivity, tick grid, close อยู่ใน daily range และ ATC audit |
| DQ07 Point-in-time | full/truncated equality, future perturbation, label perturbation และ rolling exclusivity |
| DQ08 Cross-source alignment | symbol, date, timezone, currency, unit และ raw-price basis |
| DQ09 Feature-history readiness | warm-up และ ScorableStart |
| DQ10 Split/population integrity | chronology, fold overlap, development containment, final-test isolation และ identical rows |

### 3.4 กฎการตัดวัน

เฉพาะสิ่งที่คำนวณได้จากข้อมูล ณ 15:59 เท่านั้นที่ใช้ตัด session ออกจาก scoring population:

- max_origin_staleness_minutes = 15
- max_first_bar_lateness_minutes = 30
- max_internal_gap_minutes = 30
- min_bars_pre_cutoff = 30

volume reconciliation ระหว่าง intraday volume กับ official daily volume เป็น retrospective diagnostic เท่านั้น ห้ามใช้ตัดวัน เพราะการเลือกวันด้วย official daily volume เป็น look-ahead

### 3.5 ผล DATA READINESS

Run: dq-20260910T0215

- DQ01–DQ10: PASS ครบทั้งหมด
- official development sessions: 1,124
- eligible sessions หลัง PIT quality: 1,119
- common scoring rows: 741 ต่อ symbol ต่อ cell
- intraday bars: 586,746
- OHLC violation: 0
- duplicate keys/whole-row duplicates: 0
- NaN/non-finite: 0
- non-positive prices: 0
- negative volumes: 0
- bar_end semantics: ผ่านทุกแถว
- ScorableStart: 2021-01-04
- sealed_paths_loaded: []

หลักฐาน cross-source ที่แข็งแรงที่สุดคือ closing-label bar จาก intraday feed ตรงกับ official close ทศนิยมสุดท้าย 2,220 จาก 2,220 วันที่มี ATC bar ทำให้ยืนยัน symbol mapping, date, timezone, currency, unit, decimal และ raw-unadjusted price basis ได้พร้อมกัน

### 3.6 ห้า session ที่ถูกตัดออก

| Date | PIT class | Retrospective class | เหตุผล |
|---|---|---|---|
| 2021-03-31 | STALE_ORIGIN, 26 นาที | DATA_FAILURE | feed หยุด 15:33; volume ที่จับได้ KBANK 34%, ADVANC 75% |
| 2021-04-01 | NO_ORIGIN | DATA_FAILURE | มีเพียง 4 bars ทั้งวันและไม่มี bar ก่อน cutoff |
| 2021-04-02 | LATE_START + INTERNAL_OUTAGE | DATA_FAILURE | feed กลับมา 10:37; session open หาย |
| 2022-04-18 | LATE_START + INTERNAL_OUTAGE | DATA_FAILURE | feed เริ่ม 11:25; volume ที่จับได้ 44–62% |
| 2025-03-28 | STALE_ORIGIN + INTERNAL_OUTAGE, 112 นาที | SHORT_SESSION_OR_HALT | ตลาดหยุดจริง 14:07 จากแผ่นดินไหว; feed ได้ 99.96–99.98% ของ official volume |

2025-03-28 ไม่ใช่ feed outage แต่ต้องตัดเพราะ official close ถูกกำหนดตั้งแต่ 14:07 ทำให้ gap เป็นศูนย์โดยโครงสร้าง และ horizon ไม่ใช่ 15:59 ถึง close ตามโจทย์ ส่วนสี่วันแรกเป็น feed outage

### 3.7 หลักฐาน leakage

การตรวจบนข้อมูลจริง 1,119 แถวต่อหุ้นผ่านทั้งหมด:

| Test | ผล |
|---|---|
| Full vs truncated | feature จาก full table และ table ที่ตัดหลัง 15:59 เท่ากันทุก column ทุกแถว |
| Future-bar perturbation | คูณราคา/volume หลัง cutoff ด้วย 1000 แล้ว F0 ไม่เปลี่ยน |
| Same-day label perturbation | เพิ่ม 100 บาทให้ official close แล้ว feature ไม่เปลี่ยน; label เปลี่ยนตามที่ควร |
| Rolling exclusivity | volatility_20d ใช้ t-20 ถึง t-1 ตรงกับ direct calculation ที่ atol 1e-12 |
| Cutoff boundary | max eligible bar_end = 15:59 พอดี |
| Train-only preprocessing | scaler/pipeline ใหม่ทุก fold และ fit เฉพาะ training rows |
| Final isolation | sealed_paths_loaded = [] และ development จบก่อน final-test start |

## 4. Split, folds และ evaluation protocol

### 4.1 Eligibility ของ scoring row

Symbol-day จะ scorable เมื่อ:

1. อยู่ใน development scoring window
2. มี official raw close
3. มี complete 1-minute bar อย่างน้อยหนึ่งแท่งที่ bar_end <= 15:59
4. มี official raw closes ก่อนหน้าอย่างน้อย 20 แถว
5. PIT session class เป็น OK
6. feature ที่ต้องใช้มีครบโดยไม่ impute

การให้คะแนนใช้ intersection ของวัน scorable ของ KBANK และ ADVANC เพื่อให้ทุก candidate และ baseline ใช้วันเดียวกัน

### 4.2 Expanding chronological folds

| Fold | Train | Validation | Train / Valid rows |
|---|---|---|---:|
| 1 | 2021-01-04 → 2022-08-04 | 2022-08-05 → 2023-05-11 | 378 / 186 |
| 2 | 2021-01-04 → 2023-05-11 | 2023-05-12 → 2024-02-08 | 564 / 185 |
| 3 | 2021-01-04 → 2024-02-08 | 2024-02-09 → 2024-11-13 | 749 / 185 |
| 4 | 2021-01-04 → 2024-11-13 | 2024-11-14 → 2025-08-25 | 934 / 185 |

รายละเอียด:

- เป็น expanding-window development folds
- validation blocks ต่อเนื่องและใช้ทุก eligible date ที่เหลือ
- ไม่มี random split
- purge = 0 เพราะ feature จบที่ cutoff และ label เป็น same-day close จึงไม่ overlap ข้ามวัน
- หากเปลี่ยน label horizon หรือใช้ forward window ใหม่ ต้องทบทวน purge
- final-test dates ห้ามอยู่ใน train หรือ validation
- metric หลักเป็น pooled row-level RMSE ไม่ใช่ค่าเฉลี่ยของ fold RMSE

### 4.3 Metrics

Primary metric:

price RMSE = square root of pooled mean squared error ของ predicted official close ในหน่วยบาท

Secondary metrics:

- price MAE
- median absolute error
- mean signed error
- P95 absolute error
- directional accuracy ของ sign(C_t − L_t)
- zero-move accuracy
- OOS R² = 1 − SSE_candidate / SSE_B0
- RMSE skill = 1 − RMSE_candidate / RMSE_B0
- mean absolute error in cutoff-price SET ticks
- coverage และ failures

Prediction ต้องเป็น float64 ที่ finite โดย score ก่อน rounding หรือ clipping ราคา ไม่ใช้ candidate-specific row deletion และไม่มี silent fallback

## 5. Target definitions และ target selection

### 5.1 Candidate targets T0–T3

ให้ C_t เป็น official close และ L_t เป็น cutoff anchor:

| ID | Training target | Deterministic price inverse | คุณสมบัติ |
|---|---|---|---|
| T0_RAW_CLOSE | C_t | y_hat_price = y_hat | หน่วยตรงกับ metric แต่ level-sensitive |
| T1_GAP | C_t − L_t | y_hat_price = L_t + y_hat | additive, zero = no change, optimize price RMSE โดยตรง |
| T2_SIMPLE_RETURN | C_t / L_t − 1 | y_hat_price = L_t(1 + y_hat) | scale-free แต่ return loss ให้น้ำหนักวันต่างจาก price loss |
| T3_LOG_RETURN | log(C_t / L_t) | y_hat_price = L_t exp(y_hat) | scale-free, symmetric และบวกข้ามช่วงได้ แต่ inverse มี nonlinearity/Jensen bias |

ทั้งสี่ target เป็น invertible representation ของ outcome เดียวกัน ไม่ได้สร้าง predictive information ใหม่ สิ่งที่เปลี่ยนคือ loss surface ที่ model เห็น

### 5.2 กฎ target-selection

เทียบ challenger กับ T1_GAP โดยใช้ dates, folds, F0 และ anchor models เดียวกัน challenger จะ promote ได้ต่อ symbol เมื่อ:

1. pooled price RMSE ดีขึ้นอย่างน้อย 2% ในทั้งสอง anchors
2. ชนะอย่างน้อย 3 ใน 4 folds ของทั้งสอง anchors
3. ไม่มี fold ใดแย่ลงเกิน 5%
4. pooled MAE แย่ลงไม่เกิน 1%
5. dates เหมือนกันและ owner อนุมัติ

ถ้าไม่มี challenger ผ่าน ให้ freeze T1 โดย tie-break ภายใน 0.1 percentage point เลือก inverse ที่ง่ายกว่าในลำดับ T1, T2, T3, T0

### 5.3 ผล Phase 0 เริ่มต้นบน v5.1

Run: phase0-target-screen-20260910T0215

ผล pooled price RMSE บน 741 rows/cell:

| Target | KBANK B0 | KBANK B1 | KBANK OLS | KBANK Ridge | KBANK ET | ADVANC B0 | ADVANC B1 | ADVANC OLS | ADVANC Ridge | ADVANC ET |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| T1_GAP | 0.4932 | 0.4951 | 0.5022 | 0.5020 | 0.5110 | 1.0296 | 1.0296 | 1.0495 | 1.0486 | 1.0494 |
| T0_RAW_CLOSE | 0.4932 | 14.1624 | 0.5022 | 0.5269 | 0.6518 | 1.0296 | 45.1572 | 1.0495 | 1.0965 | 10.1550 |
| T2_SIMPLE_RETURN | 0.4932 | 0.4952 | 0.5032 | 0.5030 | 0.5104 | 1.0296 | 1.0285 | 1.0615 | 1.0598 | 1.0579 |
| T3_LOG_RETURN | 0.4932 | 0.4952 | 0.5032 | 0.5030 | 0.5105 | 1.0296 | 1.0285 | 1.0610 | 1.0593 | 1.0574 |

ไม่มี challenger ผ่าน 2% gate; T1 เป็นคำแนะนำตาม protocol

### 5.4 Revision 5.2: เปลี่ยน feature เป็น scale-free และใช้ T3

Owner ประกาศ revision 5.2 เมื่อ 2026-09-10 ด้วยการเปลี่ยนสองแกนพร้อมกัน:

- เอา cutoff_price และ previous_official_close ออกจาก feature matrix
- เปลี่ยน realized_volatility เป็น realized_volatility_per_bar
- ใช้ T3_LOG_RETURN เป็น working target

F0 เดิมมี 8 features และมี raw-price level 2 ตัว ส่วน F0_V52_SCALE_FREE มี 7 features และไม่มี level feature เลย

เหตุผลจาก development evidence:

- ADVANC fold 3 มี validation 35.7% อยู่นอกช่วง cutoff_price ที่ train เคยเห็น จึงเกิด extrapolation risk สำหรับ trees
- ADVANC ราคาเฉลี่ยขยับจากราว 183 เป็น 285; SD ของ gap โต 1.73 เท่า แต่ SD ของ log return โต 1.19 เท่า
- KBANK ไม่ได้ trend แบบเดียวกัน จึงหลักฐานเรื่อง scale-free สนับสนุน ADVANC ชัดกว่าและเป็นกลางสำหรับ KBANK

หลัง rerun population ไม่เปลี่ยนเลย digest เดิมทุกบิต และยังมี 741 rows/cell

| Symbol | Target/model | 5.1 RMSE | 5.2 RMSE | Improvement |
|---|---|---:|---:|---:|
| ADVANC | T1 + Ridge | 1.0486 | 1.0332 | +1.47% |
| ADVANC | T3 + Ridge | 1.0593 | 1.0338 | +2.41% |
| ADVANC | T3 + OLS | 1.0610 | 1.0338 | +2.56% |
| KBANK | T1 + ExtraTrees | 0.5110 | 0.5033 | +1.52% |
| KBANK | T1 + Ridge | 0.5020 | 0.5012 | +0.14% |

การถอด level ช่วย ADVANC ตามที่คาด และการ normalize volatility ช่วย KBANK โดยเฉพาะ ExtraTrees

อย่างไรก็ตาม target-selection rule เดิมยังแนะนำ T1:

| Symbol | Anchor | T3 ดีกว่า T1 | Fold wins | Worst fold |
|---|---|---:|---:|---:|
| KBANK | Ridge | −0.26% | 2/4 | +0.68% |
| KBANK | ExtraTrees | −0.30% | 1/4 | +0.96% |
| ADVANC | Ridge | −0.05% | 2/4 | +0.23% |
| ADVANC | ExtraTrees | −0.46% | 1/4 | +0.87% |

ดังนั้น T3 ไม่ได้ถูกเลือกเพราะผ่าน target-selection gate แต่ถูก owner ประกาศเป็น structural working target สำหรับ revision 5.2 ข้อจำกัดนี้ถูกบันทึกใน disagreement_notice และต้องไม่เขียนรายงานให้ดูเหมือน T3 ชนะตามกฎ

### 5.5 Target policy ที่คงไว้ตลอด downstream

Owner ประกาศให้เก็บ T0–T3 เป็น standing evidence:

- ทุก target screen ต้อง run ทั้งสี่ candidate
- ห้ามลบ target ที่แพ้
- เลือก working target เพื่อให้ downstream เดินได้ แต่ไม่ลบ evidence ตัวอื่น
- MF ต้องทำ target-sensitivity check ครบทั้งสี่
- target switch ต้องประกาศใน config ก่อนรัน

เหตุผลคือ target ที่เหมาะอาจเปลี่ยนตาม price regime ในอนาคต และ target representation ไม่ควรถูกตัดสินจาก development score เพียงรอบเดียว

### 5.6 Tick-size analysis

SET tick schedule ที่ใช้วิเคราะห์คือ:

- ราคา < 2: 0.01
- < 5: 0.02
- < 10: 0.05
- < 25: 0.10
- < 100: 0.25
- < 200: 0.50
- < 400: 1.00
- ตั้งแต่ 400: 2.00

บน 1,119 eligible sessions:

| Symbol | Close range | Tick |
|---|---|---|
| KBANK | 102.00–170.50 | 0.50 ตลอด 100% |
| ADVANC | 164.00–305.00 | 0.50 จำนวน 29.7%, 1.00 จำนวน 70.3%; เปลี่ยนครั้งแรก 2021-11-22 |

SD ของ gap เมื่อวัดเป็นบาทคือ 0.535 สำหรับ KBANK และ 0.991 สำหรับ ADVANC แต่เมื่อวัดเป็น tick คือ 1.069 และ 1.131 ตามลำดับ แปลว่าความต่างในหน่วยบาท 1.85 เท่าเกือบทั้งหมดมาจาก tick size ไม่ใช่ความยากของการพยากรณ์ที่ต่างกัน

T4_TICK_GAP = (C_t − L_t) / tick(L_t) ถูกเก็บเป็น candidate idea แต่ยังไม่รับเข้า v5 candidate set:

- สำหรับ KBANK เป็น T1 หารด้วย 0.50 ซึ่งเป็น affine rescale จึงคาดว่าจะให้ price prediction เดิมภายใต้ Ridge/ExtraTrees
- สำหรับ ADVANC มี tick-band change จริง จึงเป็นสมมติฐานที่มีเนื้อหา แต่ยังไม่มีหลักฐานว่าจะเพิ่ม accuracy
- หากจะใช้ต้องลงทะเบียนและอนุมัติเป็น hypothesis ใหม่

## 6. Baseline pipeline

### 6.1 Baseline definitions

| Baseline | Procedure | บทบาท |
|---|---|---|
| B0_NO_CHANGE | ทำนาย L_t โดยไม่ fit | primary comparator |
| B1_TRAIN_MEAN | arithmetic mean ของ training target เท่านั้น แล้ว inverse ตาม target | fitted constant diagnostic |
| B2_OLS_F0 | OLS + intercept + pseudoinverse, no scaling/no regularization | classical linear diagnostic |
| A0_RIDGE | StandardScaler train-only + Ridge alpha 1 | target-selection anchor |
| A1_EXTRATREES | 300 trees, min_samples_leaf 5, max_features 1.0, bootstrap false, seeds 340–343 | target-selection anchor |

Phase 1 ต้องวัด pipeline ครบจาก load → target → feature → split → fit → predict → inverse → evaluate → record และตรวจ deterministic replay, serialization, missing/fallback และ timing

### 6.2 ข้อสังเกต baseline

B0 มี RMSE เท่ากับ SD ของ gap โดยประมาณ เพราะ B0 ทำนาย gap = 0 เสมอ:

| Statistic | KBANK | ADVANC |
|---|---:|---:|
| Gap mean | +0.0139 | +0.0702 |
| Gap SD | 0.5346 | 0.9907 |
| Gap median | 0.00 | 0.00 |
| Exact zero-gap | 40.5% | 36.7% |
| Within 1 tick | 88.5% | 89.1% |
| Within 2 ticks | 97.4% | 97.8% |
| Official close range | 102.0–170.5 | 164.0–305.0 |

จึงเป็นโจทย์ที่มี noise floor ระดับประมาณ ±1 tick ไม่ใช่ directional prediction ปกติ โมเดลต้องลด error ในวันที่ขยับให้มากพอชดเชย error ที่เพิ่มขึ้นในวันที่ B0 ถูกพอดี

ใน v5.1 ไม่มี learned model ชนะ B0 และ OOS R² ของ anchor เป็นลบทั้งหมด แต่ milestone M1 ยังผ่านได้ เพราะวัตถุประสงค์คือยืนยัน baseline pipeline และวัดความยาก ไม่ได้บังคับให้ learned model ต้องชนะ naive baseline

ใน v5.2 มี observation สำคัญหนึ่งตัว: ADVANC B1_TRAIN_MEAN ชนะ B0 +0.11% เมื่อ target เป็น T3 แต่ผลนี้หายไปเมื่อใช้ T1 ซึ่งตอกย้ำว่าผลของ target representation มีผลต่อ loss/scale แต่ไม่ได้สร้างข้อมูลใหม่

## 7. M2 — Data / Information acquisition และ screening

### 7.1 Information ladder

M2 ตั้งใจทดสอบ:

D0 target stock only → D1 market → D2 sector → D3 peers/liquidity/volatility context → D4 macro/cross-asset → D5 text/events

หลักการคือเพิ่ม data family ทีละแกน, ใช้ source ที่มี availability timestamp, quality, coverage และ economic rationale และใช้สอง anchor models โดยไม่ heavy-tune

### 7.2 ผลสำรวจ source

#### iTick

iTick ไม่สามารถให้ intraday history ย้อนถึงช่วง development ได้ แม้ raw run ใช้ lookback_days = 2000; page 11 ตอบ rows = 0 และข้อมูลเก่าสุดอยู่ราว 2025-03-25 จึงปิดเส้นทางนี้ ไม่ควรดึงซ้ำด้วย parameter อื่น

#### MT5 1-minute peer data

| Symbol | เริ่มข้อมูล | Coverage บน 1,119 วัน | Verdict |
|---|---|---:|---|
| BBL | 2017-01-30 | 100% | ใช้ได้ |
| KTB | 2017-10-18 | 100% development | ไม่ใช้ เพราะ final coverage ไม่ครบ |
| TTB | 2021-05-12 | 92.6% | reject |
| SCB | 2022-04-27 | 72.0% | reject; structural change |
| TRUE | 2023-03-03 | 53.4% | reject; post-merger series |

Yahoo มี SET daily index และ daily history ของหุ้นหลายตัว แต่ไม่มี intraday SET/SET50 ที่ต้องการตรง ๆ ส่วน SETSMART มี key และสามารถเพิ่ม symbols ได้ แต่ source เป็น adjusted price จึงใช้เป็น supplemental information ไม่ใช่ label

### 7.3 Intraday peer readiness

จาก 16 delivered peer releases ผ่านทุก gate 11 ตัว:

| Verdict | Symbols |
|---|---|
| ELIGIBLE | BBL, BDMS, CPALL, CPN, IVL, KKP, MINT, PTT, PTTEP, SCC, TISCO |
| REJECT_FINAL_COVERAGE | KTB |
| REJECT_DEVELOPMENT_COVERAGE | SCB, TRUE, TTB, TU |

ทุก accepted peer มี finite complete feature row บน 1,119 วันโดยไม่ imputation, forward fill, member-by-day fallback หรือ population reduction

KBANK มี eligible sector members BBL, KKP, TISCO ส่วน ADVANC ไม่มี eligible ICT member ดังนั้น ADVANC sector/individual-peer branches เป็น DATA_UNAVAILABLE ไม่ใช่ผลวิทยาศาสตร์ว่า sector information ใช้ไม่ได้

### 7.4 M2 data-screening results บน revision 5.2

Target = T3_LOG_RETURN และ features = F0_V52_SCALE_FREE, 741 rows/cell

| Symbol | Experiment | Ridge RMSE | ExtraTrees RMSE | Decision |
|---|---|---:|---:|---|
| KBANK | E01 D0 | 0.502515 | 0.504754 | reference |
| KBANK | E02 + market | 0.504630 | 0.503622 | REJECT |
| KBANK | E03 + sector composite | 0.502085 | 0.499909 | REJECT |
| KBANK | E04 + individual peers | 0.505365 | 0.500853 | REJECT |
| ADVANC | E01 D0 | 1.033758 | 1.050271 | reference |
| ADVANC | E02 + market | 1.041414 | 1.050426 | REJECT |
| ADVANC | E03/E04 | — | — | DATA_UNAVAILABLE |

B0 RMSE คือ 0.493206 สำหรับ KBANK และ 1.029589 สำหรับ ADVANC ทุก fitted cell ยังแพ้ B0

Incremental change เทียบ adjacent parent:

| Rung | Ridge | Fold wins | ExtraTrees | Fold wins |
|---|---:|---:|---:|---:|
| KBANK E02 vs E01 | −0.42% | 2/4 | +0.22% | 1/4 |
| KBANK E03 vs E02 | +0.50% | 2/4 | +0.74% | 3/4 |
| KBANK E04 vs E03 | −0.65% | 1/4 | −0.19% | 2/4 |
| ADVANC E02 vs E01 | −0.74% | 1/4 | −0.01% | 2/4 |

KBANK E03 เป็นผลที่ใกล้ที่สุด แต่ยังไม่ถึง 2% gate และยังแพ้ B0 การ decomposed loss แสดงว่า E03 แพ้ B0 น้อยลงใน moving days แต่ชดเชยด้วยการเสีย error ใน zero-gap days ไม่ใช่หลักฐานว่า market/sector signal ถูกพิสูจน์แล้ว

ผล supporting block bootstrap ของ E03 มี interval ที่รวมศูนย์ และ DM diagnostic ไม่ reject equal predictive loss

M2 จึง freeze information set เป็น D0_TARGET_STOCK_ONLY สำหรับทั้งสองหุ้น

### 7.5 การตีความที่ต้องระวัง

- M2 ปฏิเสธ delivered representations และ membership ที่ทดสอบ ไม่ได้พิสูจน์ว่า market/sector information ช่วยไม่ได้ในทุก representation
- basket 11 หุ้นเป็น equal-weight co-movement proxy ไม่ใช่ SET และไม่ใช่ cap-weighted market index
- ADVANC ไม่มี eligible ICT sector peer จึงสรุป scientific rejection ของ ADVANC sector ไม่ได้
- post-hoc zero-gap/moving-day decomposition ใช้ได้เพื่ออธิบาย แต่ห้ามใช้ promote, refit หรือเลือก target

## 8. M3 — Feature family screening

### 8.1 ขอบเขต

M2 freeze แล้วที่ D0 ดังนั้น M3 ทดสอบเฉพาะ feature family จากข้อมูลของหุ้นเป้าหมายเอง:

- F0 core price/return
- F1 momentum/reversal
- F2 volatility structure
- F3 activity/microstructure

F4 market และ F5 sector/peer อยู่นอกขอบเขต M3 เพราะ M2 reject/data unavailable ไปแล้ว ส่วน F6 macro และ F7 text ไม่มี source ที่ timestamp เชื่อถือได้ใน repository

### 8.2 Feature constraints

ทุก feature ต้อง:

1. scale-free หรือ normalize แล้ว
2. มีครบ 741 scored rows โดยไม่ impute
3. มีสูตร, lookback, minimum history, missing policy และ availability proof
4. ไม่ใช้ข้อมูลหลัง cutoff
5. ไม่ขยับ scoring population

Daily history มี warm-up เพียงพอ แต่ intraday snapshot เริ่มตรง development ต้นช่วง ทำให้ฟีเจอร์ที่ต้องเทียบ intraday ย้อนหลังหลายวันจะกิน warm-up; M3 จึงเลือก F3 ที่ไม่ต้องใช้ intraday warm-up

### 8.3 F1_MOMENTUM_REVERSAL

F1 มี 4 features:

| Feature | Formula/definition | Mechanism |
|---|---|---|
| opening30_return | ราคาปิดแท่งสุดท้ายที่ผ่านไป 30 นาทีแรก / open ของแท่งแรก − 1 | ข่าว/แรงในช่วงเปิดค่อย ๆ ถูกสะท้อน |
| last30m_return | L_t / ราคาปิดแท่งสุดท้ายที่ bar_end <= 15:29 − 1 | momentum/reversal สดก่อน cutoff |
| close_position_20d | (C_(t-1) − min_20)/(max_20 − min_20) | ตำแหน่งราคาก่อนหน้าภายในกรอบ 20 วัน |
| cutoff_position_in_session_range | (L_t − min(low_i))/(max(high_i) − min(low_i)) ถึง cutoff | ตำแหน่งล่าสุดใน intraday range |

opening30_return ใช้ elapsed time 30 นาที ไม่ใช่นับจำนวน bars และไม่ hardcode 10:00 เพราะ SET random opening อยู่ราว 09:55–10:00

แยกจากสูตรของ Gao et al. โดยตรง: สูตรของงานนั้นใช้ previous close เป็นตัวหาร ส่วนของ v5 ใช้ opening price เป็นตัวหาร เพราะ overnight information ถูก F0 ครอบแล้ว

### 8.4 F2_VOLATILITY_STRUCTURE

| Feature | Formula/definition | Mechanism |
|---|---|---|
| rv_ratio_20d | session realized variation / volatility_20d | วันนี้ผันผวนกว่าปกติเท่าไร |
| late_vol_share | squared log returns ช่วง 15:30–15:59 / ทั้ง session | volatility เร่งเข้าหา close หรือไม่ |
| session_move_z | open_to_cutoff_return / session realized variation | session move ใหญ่กี่ sigma |

F2 แยก morning/afternoon และไม่นับคู่ return ที่ข้ามพักเที่ยงตามข้อจำกัดของ realized volatility

### 8.5 F3_ACTIVITY_MICROSTRUCTURE

| Feature | Formula/definition | Limitation |
|---|---|---|
| price_signed_tick_volume_imbalance | sum(tick_volume_i × sign(price change_i)) / sum(tick_volume_i) | เป็น proxy ของ directional activity ไม่ใช่ signed traded volume |
| zero_tick_share | สัดส่วน price differences ที่ไม่เปลี่ยนภายใน session | ไม่ใช่ no-trade เพราะ feed เป็น 1m bars |
| origin_staleness_minutes | 15:59 − bar_end(L_t) | freshness และ effective horizon |

tick_volume คือจำนวน price updates ไม่ใช่จำนวนหุ้นที่ซื้อขาย และ feed ไม่มี bid/ask หรือ queue sizes จึงเรียก OFI จริงไม่ได้ ส่วน real volume ใช้ไม่ได้ตาม data contract

### 8.6 Feature readiness และข้อจำกัด

- opening30_return และ last30m_return มีครบทุกวัน
- realized_volatility_per_bar ไม่เป็นศูนย์ทุกแถว
- volatility_20d มีครบ
- sum tick_volume ก่อน cutoff ไม่เป็นศูนย์
- denominator ของ position features ไม่เป็นศูนย์
- official daily history มี 10 แถว high = low ก่อนปี 2021 ใน warm-up แต่ไม่อยู่ใน scored rows
- zero tick มีราว 64.0% ของ KBANK และ 65.0% ของ ADVANC ทำให้การ carry sign เป็นสมมติฐานแรง จึงเลือก zero → 0 และเก็บ carry-forward เป็น unrun alternative
- real volume เป็นศูนย์ 13 symbol-days และต่ำผิดปกติอีก 28 symbol-days
- realized volatility เดิมผูกกับจำนวน observed differences จึงอาจผสม liquidity กับ volatility; F2 บันทึก sensitivity แต่ไม่เปลี่ยนสูตรหลังเห็นผล

### 8.7 M3 results

| Symbol | Anchor | F0 parent | F0 + F1 | vs parent | vs B0 | Fold wins | Decision |
|---|---|---:|---:|---:|---:|---:|---|
| KBANK | Ridge | 0.502515 | 0.490863 | +2.32% | +0.48% | 4/4 | PROMOTE |
| KBANK | ExtraTrees | 0.504754 | 0.488126 | +3.29% | +1.03% | 4/4 | PROMOTE |
| ADVANC | Ridge | 1.033758 | 1.008408 | +2.45% | +2.06% | 4/4 | PROMOTE |
| ADVANC | ExtraTrees | 1.050271 | 1.012498 | +3.60% | +1.66% | 3/4 | PROMOTE |

F2 และ F3:

| Symbol | Family | Ridge vs parent / B0 | ExtraTrees vs parent / B0 | Decision |
|---|---|---:|---:|---|
| KBANK | F2 volatility | −1.87% / −3.79% | −0.33% / −2.68% | REJECT |
| KBANK | F3 activity | −0.47% / −2.37% | +0.43% / −1.90% | REJECT |
| ADVANC | F2 volatility | −0.83% / −1.24% | −0.05% / −2.06% | REJECT |
| ADVANC | F3 activity | −0.23% / −0.63% | +0.03% / −1.97% | REJECT |

FX_ALL ที่รวม 10 features เป็น REPORT_ONLY ไม่สามารถ promote ได้ เพราะเปลี่ยนหลายแกนพร้อมกัน แม้ ExtraTrees จะชนะ B0 ทั้งสองหุ้น แต่ KBANK Ridge แพ้ B0 3.62% และ union ไม่ผ่าน incremental gate

M3 จึง freeze feature pool เป็น:

F0_V52_SCALE_FREE + F1_MOMENTUM_REVERSAL

F1 เป็นผล v5 แรกที่ learned models ชนะ B0 สำหรับทั้งสอง symbols และทั้งสอง anchors แต่ยังเป็น development family-level evidence ไม่ใช่การยืนยันว่า feature ใดตัวเดียวเป็นสาเหตุ และยังไม่ใช่ final-test evidence

### 8.8 Decomposition ของ F1

F1 เสีย error ใน zero-gap rows แต่ได้ gain ใน moving rows:

| Symbol | Anchor | Zero-move loss saved | Moving loss saved | Net |
|---|---|---:|---:|---:|
| KBANK | Ridge | −4.97 | +6.68 | +1.71 |
| KBANK | ExtraTrees | −5.93 | +9.62 | +3.69 |
| ADVANC | Ridge | −30.77 | +62.76 | +31.99 |
| ADVANC | ExtraTrees | −32.95 | +58.81 | +25.86 |

ค่าบวกหมายถึง saved squared error เทียบ B0 ส่วนค่าลบคือ error ที่เพิ่มขึ้นในวันที่ B0 exact

## 9. M4 — Model comparison

### 9.1 คำถามและ input ที่ freeze

M4 เปรียบเทียบ model procedures บน target T3, D0, feature pool F0+F1, 1,119 eligible sessions, 741 outer scoring rows และ folds เดิม โดยไม่เพิ่ม feature, data, target, rounding, clipping, imputation หรือ cross-symbol pooling

Track A ใช้ daily vector 11 columns:

| ID | Model | Fixed configuration |
|---|---|---|
| A01_RIDGE | Ridge | alpha 1, intercept, standardized X, solver svd |
| A02_DT | Decision Tree | squared_error, depth 3, min_samples_leaf 20, all features |
| A03_ET | ExtraTrees | 300 trees, no depth limit, leaf 5, max_features 1.0, bootstrap false |
| A04_RF | Random Forest | 300 trees, no depth limit, leaf 5, max_features 1.0, bootstrap true |
| A05_XGB | XGBoost | 300 rounds, depth 2, eta .03, min_child_weight 5, lambda 1, hist |
| A06_LGBM | LightGBM | 300 rounds, 7 leaves, depth 3, learning rate .03, min child 30, lambda 1 |
| A07_CAT | CatBoost | 300 iterations, depth 3, learning rate .03, l2 3, has_time true |
| A08_ANN1 | Shallow MLP | 11 → 32/ReLU → 1/Linear, 417 parameters |
| A09_ANN2 | Two-layer MLP | 11 → 32/ReLU → 16/ReLU → 1/Linear, 929 parameters |
| A10_HURDLE | Two-stage NN | classifier moving/no-move + conditional signed-return regressor |

Track B ใช้ last 20 eligible sessions × 11 features:

| ID | Model | Fixed configuration |
|---|---|---|
| B01_FLAT_MLP | Flattened history MLP | 20×11 → 32/ReLU → 1, 7,105 parameters |
| B02_GRU | GRU | unidirectional hidden size 8, zero initial state |
| B03_TCN | TCN | 8 channels, dilations 1/2/4, causal residual blocks, receptive field 29 |

ANN-3 และ Small PatchTST เป็น optional และถูก freeze เป็น false ก่อนเห็นผล

Track B เป็น representation/training-procedure change ไม่ใช่การทดลอง architecture บนข้อมูลเดียวกับ Track A แบบตรง ๆ เพราะ training endpoints เหลือ 359/545/730/915 ขณะที่ validation rows ยัง 741 ครบทุก fold

### 9.2 Hurdle procedure

กำหนด z_t = 1 เมื่อ C_t != L_t และ r_t = log(C_t/L_t)

1. classifier fit ทุก training row ด้วย binary cross-entropy with logits
2. regressor fit เฉพาะ moving training rows ด้วย standardized signed T3 target
3. inference ใช้ p_hat = sigmoid(classifier logit)
4. unscale regressor ได้ m_hat
5. r_hat = p_hat × m_hat
6. price_hat = L_t × exp(r_hat)

Hurdle preflight ผ่านทุก cell มีสอง classes และมี moving training rows 245–580 มากกว่าเกณฑ์ขั้นต่ำ 32 จึงเป็นผลจาก procedure จริง ไม่ใช่ support failure

### 9.3 Training and reproducibility

Neural settings:

- PyTorch
- CPU, one thread
- AdamW, learning rate 0.001, weight decay 0.001
- 300 epochs, batch size 64, chronological batches, shuffle false
- no dropout
- gradient norm clip 1.0
- float32 training, float64 inverse/scoring
- seeds 340, 341, 342, 343 ต่อ fold
- fixed final epoch; no validation-selected checkpoint/early stopping
- non-finite result invalidates cell; no retry/fallback

ก่อน import OpenMP-linked libraries ตั้ง OMP_NUM_THREADS=1 เพราะ torch, xgboost, lightgbm และ catboost มี OpenMP runtime แยกกัน

### 9.4 M4 finalist rule

Candidate ต้อง:

1. pooled price RMSE strict lower than B0
2. fold RMSE lowerอย่างน้อย 3/4 folds
3. ไม่มี fold degradation >5%
4. pooled MAE degradation <=1%

GRU/TCN ยังต้องชนะ matched B01_FLAT_MLP เพื่อได้ sequence slot; ties ใช้ simplicity order ที่ประกาศไว้ และเลือกได้ไม่เกินสอง finalists ต่อ symbol

### 9.5 M4 results: KBANK

B0 RMSE = 0.493206, B0 MAE = 0.340760

| Procedure | RMSE | vs B0 | MAE | Fold wins | Worst fold | MAE degradation | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| A03_ET | 0.488189 | +1.02% | 0.36690 | 3/4 | +2.4% | +7.67% | G4 fail |
| A01_RIDGE | 0.490863 | +0.48% | 0.36590 | 2/4 | +2.5% | +7.38% | G2/G4 fail |
| A07_CAT | 0.491148 | +0.42% | 0.36350 | 2/4 | +3.8% | +6.67% | G2/G4 fail |
| A04_RF | 0.492013 | +0.24% | 0.37140 | 2/4 | +4.1% | +8.99% | G2/G4 fail |
| A05_XGB | 0.496755 | −0.72% | 0.36815 | 2/4 | +4.9% | +8.04% | G1/G2/G4 fail |
| A02_DT | 0.501732 | −1.73% | 0.36847 | 1/4 | +5.5% | +8.13% | all gates fail |
| A06_LGBM | 0.509728 | −3.35% | 0.38497 | 2/4 | +11.1% | +12.98% | all gates fail |
| A08_ANN1 | 0.525926 | −6.63% | 0.39783 | 1/4 | +20.5% | +16.75% | all gates fail |
| A10_HURDLE | 0.532305 | −7.93% | 0.40557 | 1/4 | +16.5% | +19.02% | all gates fail |
| B01_FLAT_MLP | 0.583236 | −18.25% | 0.44759 | 0/4 | +22.6% | +31.35% | all gates fail |
| B02_GRU | 0.609303 | −23.54% | 0.46400 | 0/4 | +28.4% | +36.17% | all gates + G5 fail |
| A09_ANN2 | 0.613184 | −24.33% | 0.46807 | 0/4 | +27.5% | +37.36% | all gates fail |
| B03_TCN | 0.761142 | −54.33% | 0.60178 | 0/4 | +65.7% | +76.60% | all gates + G5 fail |

### 9.6 M4 results: ADVANC

B0 RMSE = 1.029589, B0 MAE = 0.717949

| Procedure | RMSE | vs B0 | MAE | Fold wins | Worst fold | MAE degradation | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| A01_RIDGE | 1.008408 | +2.06% | 0.76047 | 4/4 | −0.0% | +5.92% | G4 fail |
| A03_ET | 1.012439 | +1.67% | 0.76329 | 3/4 | +1.2% | +6.31% | G4 fail |
| A07_CAT | 1.015338 | +1.38% | 0.75385 | 3/4 | +1.1% | +5.00% | G4 fail |
| A05_XGB | 1.016721 | +1.25% | 0.76176 | 3/4 | +3.8% | +6.10% | G4 fail |
| A06_LGBM | 1.029960 | −0.04% | 0.77702 | 3/4 | +0.4% | +8.23% | G1/G4 fail |
| A04_RF | 1.032716 | −0.30% | 0.76992 | 3/4 | +2.6% | +7.24% | G1/G4 fail |
| A02_DT | 1.052789 | −2.25% | 0.77417 | 1/4 | +3.8% | +7.83% | G1/G2/G4 fail |
| A10_HURDLE | 1.093741 | −6.23% | 0.81442 | 0/4 | +7.0% | +13.44% | all gates fail |
| A08_ANN1 | 1.108278 | −7.64% | 0.83592 | 0/4 | +10.5% | +16.43% | all gates fail |
| B01_FLAT_MLP | 1.236618 | −20.11% | 0.94041 | 0/4 | +30.7% | +30.99% | all gates fail |
| B02_GRU | 1.308084 | −27.05% | 0.99410 | 0/4 | +32.8% | +38.46% | all gates + G5 fail |
| A09_ANN2 | 1.328740 | −29.06% | 1.00281 | 0/4 | +47.6% | +39.68% | all gates fail |
| B03_TCN | 1.682285 | −63.39% | 1.24610 | 0/4 | +80.4% | +73.56% | all gates + G5 fail |

ADVANC fold RMSE ของ procedures ที่ผ่าน G1–G3:

| Procedure | F1 | F2 | F3 | F4 |
|---|---:|---:|---:|---:|
| B0 | 0.7222 | 0.8574 | 1.0942 | 1.3376 |
| A01_RIDGE | 0.7219 | 0.8305 | 1.0689 | 1.3103 |
| A03_ET | 0.7310 | 0.8320 | 1.0701 | 1.3157 |
| A07_CAT | 0.7300 | 0.8271 | 1.0940 | 1.3086 |

### 9.7 M4 decision

ไม่มี candidate ใดผ่าน MAE gate 1%; candidate ที่ดีที่สุดยังมี MAE degradation อย่างน้อย 5.00% เมื่อเทียบ B0 ดังนั้น M4 ปิดเป็น DONE + NOT_READY + REJECT และ B0 ยังคงเป็น reference champion

เหตุผลของ MAE gate:

- B0 exact ใน zero-gap days ราว 43.2% ของ KBANK และ 39.3% ของ ADVANC ใน M4 population
- candidate ชนะ moving days แต่เสีย absolute error ใน zero days
- RMSE ให้ weight กับ large moving-day errors มากกว่า จึงดีขึ้นพร้อม MAE แย่ลงได้
- ไม่ควรสรุปว่า continuous regression ล้มเหลวโดยโครงสร้าง หรือ zero mass ทำให้ชนะไม่ได้ตลอดไป

M4 hypothesis answers:

| Hypothesis | Answer |
|---|---|
| มี procedure ผ่าน B0 ทั้งสี่ gates หรือไม่ | ไม่ผ่านทั้งสองหุ้น; 4 ADVANC procedures ผ่าน G1–G3 แต่ไม่มีใครผ่าน G4 |
| ANN2 ชนะ ANN1 หรือไม่ | ไม่; แย่กว่ามากทั้งสองหุ้น |
| Hurdle ชนะ ANN1 และ B0 หรือไม่ | mixed ระหว่าง ANN1 แต่แพ้ B0 ทั้งคู่ |
| GRU/TCN ชนะ flattened MLP หรือไม่ | ไม่; ทั้งคู่แย่กว่า B01_FLAT_MLP |

M4 primary/replicate ใช้ 144 fits ต่อ pass, wall time 209 และ 199 วินาที และ replicate prediction arrays bit-identical รวม 26,676 rows

## 10. M5 — Constrained tuning และ shrinkage

### 10.1 เหตุผลที่ M5 เป็น exception

ตาม protocol M5 ต้องรับ finalist จาก M4 แต่ M4 ไม่มี finalist ดังนั้น owner อนุมัติ bounded M5-R exception ก่อน fit:

- ให้ A01_RIDGE และ A03_ET เป็น provisional research entrants เท่านั้น
- ห้ามเรียกย้อนหลังว่าเป็น M4 finalists
- เพิ่ม inner chronological folds 3 blocks ในแต่ละ outer fold
- เพิ่ม price-space shrinkage กับ B0
- คง outer gates เดิมทั้งหมด

M5 จึงเป็น adaptive development evidence ที่ M4 results มีส่วนกำหนด scope ไม่ใช่ fresh confirmatory model selection

### 10.2 Prediction procedure และ search space

base model fit T3 standardized target แล้ว inverse เป็น p_base จากนั้น:

p_final = L_t + lambda × (p_base − L_t)

lambda ที่ค้นหา: 0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00

- lambda = 0 คือ B0-only selection outcome
- lambda = 1 คือ unshrunk base model
- intermediate lambda ลดขนาด correction เข้าหา cutoff price
- เป็น price-space mixture ไม่ใช่ L_t × exp(lambda × r_hat)

Search:

| Family | Search values |
|---|---|
| Ridge | alpha = 0.001, 0.01, 0.1, 1, 10, 100, 1000 |
| ExtraTrees | leaf = 5, 20, 60 × depth = 3, unlimited × max_features = 0.5, 1.0 รวม 12 combinations |

ไม่มี feature/target/scoring row/rounding/clipping/sample weight/model family/adaptive extension เพิ่ม

### 10.3 Nested chronological selection

ในแต่ละ outer training prefix:

- inner initial training = 189 sessions
- inner validation 3 contiguous blocks
- selection ใช้ inner OOF predictions เท่านั้น
- selected base refit บน full outer training prefix
- evaluate ครั้งเดียวบน outer validation
- outer labels ไม่มีสิทธิ์เปลี่ยน alpha, lambda, checkpoint หรือ prediction ของ fold นั้น

Inner block sizes:

| Outer fold | Inner training | Validation blocks |
|---|---:|---|
| 1 | 189 | 63 / 63 / 63 |
| 2 | 189 | 125 / 125 / 125 |
| 3 | 189 | 187 / 187 / 186 |
| 4 | 189 | 249 / 248 / 248 |

Nonzero setting ต้องชนะ inner B0, ชนะอย่างน้อย 2/3 blocks, ไม่แย่ลง fold ใดเกิน 5% และ MAE degradation ไม่เกิน 1%; ไม่ผ่านให้เลือก B0 เป็นผลการคัดเลือกที่ประกาศไว้ ไม่ใช่ technical fallback

### 10.4 M5 outer results

| Symbol | Procedure | RMSE | vs B0 | Fold wins | Worst fold | MAE | MAE harm | Eligible |
|---|---|---:|---:|---:|---:|---:|---:|---|
| KBANK | M5_RIDGE | 0.491590 | +0.328% | 4/4 | −0.117% | 0.343111 | +0.691% | Yes |
| KBANK | M5_ET | 0.492089 | +0.227% | 2/4 | +0.124% | 0.342702 | +0.571% | No: fold wins |
| ADVANC | M5_RIDGE | 1.024028 | +0.540% | 4/4 | −0.374% | 0.721767 | +0.532% | Yes |
| ADVANC | M5_ET | 1.021418 | +0.794% | 3/4 | +0.169% | 0.733831 | +2.212% | No: MAE |

M5_RIDGE เป็น procedure เดียวที่ผ่าน outer gates ทั้งสองหุ้น

Fold RMSE ของ M5_RIDGE:

| Symbol | B0 F1 | M5 F1 | B0 F2 | M5 F2 | B0 F3 | M5 F3 | B0 F4 | M5 F4 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| KBANK | 0.505348 | 0.504755 | 0.402694 | 0.400588 | 0.495929 | 0.493079 | 0.556291 | 0.555155 |
| ADVANC | 0.722153 | 0.714900 | 0.857400 | 0.854198 | 1.094211 | 1.090090 | 1.337606 | 1.329816 |

### 10.5 Settings ที่เลือกโดยไม่ใช้ outer labels

| Symbol | Outer fold | Ridge alpha | lambda |
|---|---:|---:|---:|
| KBANK | 1–4 | 10 | 0.10 |
| ADVANC | 1 | 100 | 0.25 |
| ADVANC | 2 | 10 | 0.05 |
| ADVANC | 3 | 100 | 0.05 |
| ADVANC | 4 | 100 | 0.10 |

KBANK stable ทุก fold ส่วน ADVANC ชอบ strong shrinkage แต่ alpha/lambda แปรผัน จึงต้องทดสอบ sensitivity ต่อไป

Full-development calibration หลัง outer eligibility ถูกตัดสินแล้ว:

| Symbol | Family | Alpha | Lambda | Outcome |
|---|---|---:|---:|---|
| KBANK | Ridge | 10 | 0.10 | NONZERO_MODEL |
| ADVANC | Ridge | 100 | 0.10 | NONZERO_MODEL |

### 10.6 Shrinkage trade-off

| Symbol | Procedure | RMSE | MAE | OOS R² |
|---|---|---:|---:|---:|
| KBANK | B0 | 0.493206 | 0.340756 | 0.0000 |
| KBANK | unshrunk M4 Ridge | 0.490863 | 0.365902 | 0.0095 |
| KBANK | nested M5 Ridge | 0.491590 | 0.343111 | 0.0065 |
| ADVANC | B0 | 1.029589 | 0.717949 | 0.0000 |
| ADVANC | unshrunk M4 Ridge | 1.008408 | 0.760473 | 0.0407 |
| ADVANC | nested M5 Ridge | 1.024028 | 0.721767 | 0.0108 |

M5 ยอมเสีย RMSE gain บางส่วนเพื่อให้ MAE harm ลดจาก 7.38% เป็น 0.69% สำหรับ KBANK และจาก 5.92% เป็น 0.53% สำหรับ ADVANC

### 10.7 M5 uncertainty และ integrity

paired circular block bootstrap แบบ conditional ต่อ selected predictions:

- block lengths 5, 10, 20
- 2,000 replicates
- seed 5340

RMSE-improvement intervals:

- KBANK: +0.149% ถึง +0.537%
- ADVANC: +0.282% ถึง +0.795%

intervals นี้ไม่ปรับ full adaptive M0–M5 history และไม่ใช่ post-selection significance test

ทั้งสอง M5 runs ผ่านทุก verification gate, ใช้ 515 physical fits ต่อ pass ต่ำกว่าสูงสุด 546 และ primary/reproduction artifacts bit-identical

Owner รับ M5_RIDGE เป็น proposed champion ของทั้งสองหุ้นเมื่อ 2026-09-11

## 11. M6 — Ablation, target sensitivity และ robustness

### 11.1 Decision boundary

M6 ตรวจว่า M5 gain:

- อธิบายได้หรือไม่
- หายไปเมื่อถอด F1 หรือเปลี่ยน target หรือไม่
- fragile ต่อ alpha/lambda หรือไม่
- มี regime harm ที่ประกาศไว้หรือไม่
- ผ่าน serialization, PIT, coverage, provenance และ operational replay หรือไม่

M6 ไม่ได้เปิด search ใหม่ ไม่เพิ่ม champion ไม่ผ่อน gate และไม่ optimize reported slice

### 11.2 Variations

Complete nested M5 procedure ถูก rerun สำหรับ:

- target sensitivity: T0, T1, T2 โดยใช้ pinned T3 เป็น reference
- feature ablation: F0 only; remove opening30; remove last30; remove close_position_20d; remove cutoff_position
- local neighborhood: alpha ลงหนึ่ง step, alpha ขึ้นหนึ่ง step, lambda ลงหนึ่ง step, lambda ขึ้นหนึ่ง step

ทุก variation ใช้ same 741 outer rows, same chronological selector, same B0 gates และ no candidate-specific deletion

### 11.3 M6 freeze gates

1. Full M5 ต้องชนะ F0-only ใน pooled RMSE และอย่างน้อย 3/4 folds
2. Individual removal/alternate target/neighbor ที่ชนะ B0 ทั้งสี่ gates และดีขึ้นอย่างน้อย 1% เหนือ pinned M5 จะ block freeze
3. Supported PIT regime ที่ candidate RMSE แย่กว่า B0 เกิน 5% จะ block freeze
4. ทุก technical, numerical, serialization, chronology, budget, provenance และ replay gate ต้องผ่าน

Volatility thresholds Q25/Q75 เรียนรู้จาก outer training prefix เท่านั้น cutoff-price regimes คือ <200 และ >=200

### 11.4 M6 results: primary gates

| Symbol | Pinned M5 vs B0 | Full vs F0-only | Fold wins vs F0-only | Feature unresolved | Target unresolved | HP unresolved | Regime harm | Outcome |
|---|---|---:|---:|---|---|---|---|---|
| KBANK | PASS | +0.365% | 4/4 | None | None | None | None | FREEZE_ELIGIBLE |
| ADVANC | PASS | +0.538% | 4/4 | None | None | None | None | FREEZE_ELIGIBLE |

### 11.5 Target sensitivity

| Symbol | Target | RMSE vs B0 | Fold wins | MAE harm | vs pinned M5 | Outcome |
|---|---|---:|---:|---:|---:|---|
| KBANK | T0 | +0.000% | 0/4 | +0.000% | −0.329% | B0 selected all folds |
| KBANK | T1 | +0.000% | 0/4 | +0.000% | −0.329% | B0 selected all folds |
| KBANK | T2 | +0.327% | 4/4 | +0.694% | −0.001% | stable |
| ADVANC | T0 | +0.000% | 0/4 | +0.000% | −0.543% | B0 selected all folds |
| ADVANC | T1 | +0.000% | 0/4 | +0.000% | −0.543% | B0 selected all folds |
| ADVANC | T2 | +0.542% | 4/4 | +0.535% | +0.002% | stable |

ไม่มี alternate target ผ่าน B0 gates และดีขึ้นอย่างน้อย 1% เหนือ T3 จึงไม่เกิด TARGET_CHOICE_UNRESOLVED

### 11.6 Feature ablations

ค่าบวกในคอลัมน์ vs pinned M5 หมายถึง ablation RMSE ต่ำกว่า pinned M5:

| Symbol | Ablation | RMSE vs pinned M5 | Original B0 gate | Unresolved |
|---|---|---:|---|---|
| KBANK | Remove all F1 | −0.367% | FAIL | No |
| KBANK | Remove opening30 | −0.024% | PASS | No |
| KBANK | Remove last30 | −0.051% | PASS | No |
| KBANK | Remove close position | +0.001% | PASS | No |
| KBANK | Remove cutoff position | −0.311% | FAIL | No |
| ADVANC | Remove all F1 | −0.541% | FAIL | No |
| ADVANC | Remove opening30 | −0.031% | PASS | No |
| ADVANC | Remove last30 | −0.094% | PASS | No |
| ADVANC | Remove close position | −0.213% | PASS | No |
| ADVANC | Remove cutoff position | −0.208% | PASS | No |

KBANK remove close_position_20d ดีขึ้นเพียง 0.001% ต่ำกว่า unresolved threshold 1% มาก จึงไม่ rewrite accepted feature pool

### 11.7 Local hyperparameter neighborhood

- lower alpha: ดีขึ้น 0.018% KBANK และ 0.087% ADVANC
- higher lambda: ดีขึ้น 0.385% KBANK และ 0.538% ADVANC แต่ MAE harm เป็น 1.728% และ 1.085% จึง fail MAE gate
- policy อื่นแย่กว่า pinned M5
- ไม่มี policy ใดดีขึ้นอย่างน้อย 1% และผ่าน B0 gates ครบ

### 11.8 Regime/error diagnostics

ทุก supported PIT regime candidate RMSE ต่ำกว่า B0:

| Symbol | Supported regimes | RMSE improvement range vs B0 |
|---|---|---:|
| KBANK | volatility low/middle; cutoff price <200 | +0.268% ถึง +0.424% |
| ADVANC | volatility low/middle/high; cutoff <200 และ >=200 | +0.432% ถึง +0.823% |

KBANK high-volatility cell มีเพียง 23 rows จึงเป็น INSUFFICIENT_SUPPORT ไม่ pass/fail แม้ตัวเลขดีขึ้น 0.325%

P95 absolute error ของ pinned M5 คือ 0.9999 THB สำหรับ KBANK และ 2.0092 THB สำหรับ ADVANC

### 11.9 M6 technical/operational results

- technical gates: 25/25 PASS
- ทุก 28 symbol/variation cells มี 741 finite rows เหมือนกัน
- serialization reproduce ภายใน 1e-12
- 30 cold/warm local two-symbol replays ผ่าน 5-second limit
- maximum observed replay time: 0.00155 วินาที primary และ 0.00120 วินาที reproduction
- physical fits: 1,402 ต่อ pass ต่ำกว่าสูงสุด 1,424
- 22 nested symbol/fold cells เลือก B0-only outcome จึงไม่ต้อง outer Ridge refit
- primary และ reproduction hashes ตรงกัน

M6 จึงให้ทั้งสองหุ้นเป็น FREEZE_ELIGIBLE และ owner รับผลเพื่อเข้าสู่ MF โดยย้ำว่า evidence ยังเป็น adaptive development evidence

## 12. MF — Final freeze

### 12.1 Candidate ที่จะ freeze

| Contract | KBANK | ADVANC |
|---|---|---|
| Target | T3_LOG_RETURN | T3_LOG_RETURN |
| Information | D0 target-stock-only | D0 target-stock-only |
| Feature order | F0 7 ตัว แล้ว F1 4 ตัว | เหมือนกัน |
| Model | Ridge, intercept, solver svd | เหมือนกัน |
| Alpha | 10 | 100 |
| Lambda | 0.10 | 0.10 |
| State | full-development M5 calibration | full-development M5 calibration |

Ordered features:

1. overnight_gap — สูตรจริงคือ L_t/C_(t-1) − 1; ชื่อสื่อว่า gap แต่รวม movement ถึง cutoff
2. previous_day_return
3. return_5d
4. volatility_20d
5. open_to_cutoff_return
6. intraday_range
7. realized_volatility_per_bar
8. opening30_return
9. last30m_return
10. close_position_20d
11. cutoff_position_in_session_range

Prediction:

p_final = L_t + 0.10 × (L_t × exp(r_hat) − L_t)

ไม่มี clipping, rounding, imputation หรือ technical B0 fallback

### 12.2 Static model และ sequential information policy

ใช้ full-development fitted model เดิมตลอด final period:

- ไม่ refit coefficients
- ไม่ update scaler
- ไม่เปลี่ยน alpha/lambda
- ไม่ใช้ final labels
- feature ของวันต่อมาอาจใช้ earlier final-period observations เฉพาะเมื่อข้อมูลนั้นพร้อมใช้งานก่อน cutoff ของวันนั้น
- current-day official close และ future rows ห้ามเข้า feature/prediction

Prediction และ evaluation แยกเป็นสอง stages:

1. สร้าง predictions จาก feature-only frame
2. persist และ hash prediction artifact
3. ปิด prediction artifact ก่อน join official-close labels
4. evaluate ด้วย template ที่ freeze แล้ว

### 12.3 MF readiness

Implementation commit: b5d709e1665be7155438b512789d350d2fe59c56

Candidate manifest ระยะแรก:

- status: AWAITING_OWNER_FREEZE
- SHA-256: afa682b5412862ea396c357d8bcc76d9bccfca9b0e29a3e3a28e177c745c459d

หลัง owner freeze และ authorize แล้ว final M7 ใช้ frozen manifest SHA-256:

08211b07ae6b9635147eac2467739d6312372e612a0c31c938c5f3141e126324

Model bundle:

artifacts/task3/v5_2/m5-tuning-run-a-20260911/calibrated_models.joblib

SHA-256:

1e06d2912fd769c7f82c981d38e3063866f23f82688e40c448e6c553e8ecc728

MF development dry runs:

| Run | Status | Gates | Rows/symbol |
|---|---|---:|---:|
| mf-freeze-dry-run-a-20260911 | PASS | 17/17 | 36 |
| mf-freeze-dry-run-b-20260911 | PASS | 17/17 | 36 |

ทั้งสอง dry runs โหลดเฉพาะ development/official_daily.parquet และ development/intraday_KBANK.parquet กับ development/intraday_ADVANC.parquet

Repository checks ตอน MF:

- focused MF tests: 10 passed
- full suite: 885 passed, 1 skipped, 217 subtests passed
- Python compilation: passed
- git diff --check: passed
- experiment registry: 16 columns และ experiment IDs unique

## 13. M7 — One untouched final test

### 13.1 Authorization และ technical validity

M7 run:

- Run ID: final-test-v52-untouched
- Authorization SHA-256: ca6d1a38240c88abbb73ac8c133f4e320f143db13374991b7837fe888eba93c9
- Access started: 2026-09-11T08:54:58.494557+00:00
- Prediction artifact sealed: 2026-09-11T08:55:03.731329+00:00
- Evaluation completed: 2026-09-11T08:55:03.764306+00:00
- deviations/failures: none

All 17 verification gates PASS:

| Gate group | Evidence |
|---|---|
| Manifest/file hashes | FROZEN_FILES_MATCH และ FINAL_MANIFEST_FROZEN |
| Single-use authorization | AUTHORIZATION_VALID_FOR_FINAL และ SINGLE_USE_AUTHORIZATION |
| Source/date boundary | COMMON_POPULATION, 250 eligible rows/symbol, 2025-08-26 ถึง 2026-09-04 |
| PIT/cutoff | CUTOFF_IS_1559 |
| Static model/order | STATIC_NO_REFIT_POLICY และ EXACT_FEATURE_ORDER |
| Prediction-first evaluation | prediction artifact เขียนและ seal ก่อน label join |
| Candidate/B0 equality | ทั้งคู่ใช้ 250 วันเดียวกันต่อ symbol |
| Numerical/fallback | FINITE_PREDICTIONS, no fallback/rounding/clipping/imputation, no technical failures |
| Environment/worktree | Python 3.11.15, NumPy 2.4.6, pandas 3.0.5, sklearn 1.9.0, PyArrow 23.0.1, clean worktree |

### 13.2 Primary results

| Symbol | Rows | Candidate RMSE | B0 RMSE | Improvement | OOS R² |
|---|---:|---:|---:|---:|---:|
| KBANK | 250 | 0.683479 | 0.689202 | +0.830% | 0.016541 |
| ADVANC | 250 | 1.241437 | 1.249000 | +0.606% | 0.012074 |

### 13.3 Secondary metrics

| Symbol/procedure | MAE | Median AE | P95 AE | Mean signed error | Direction accuracy | Zero accuracy | Mean AE ticks |
|---|---:|---:|---:|---:|---:|---:|---:|
| KBANK candidate | 0.506235 | 0.492523 | 1.013662 | −0.027137 | 44.8% | 0.0% | 0.824282 |
| KBANK B0 | 0.506000 | 0.500000 | 1.000000 | −0.030000 | 34.8% | 100.0% | 0.824000 |
| ADVANC candidate | 0.892892 | 0.978864 | 2.040450 | −0.043909 | 36.8% | 0.0% | 0.884896 |
| ADVANC B0 | 0.888000 | 1.000000 | 2.000000 | −0.056000 | 37.6% | 100.0% | 0.880000 |

Zero accuracy ของ B0 เป็น 100% เพราะ B0 ทำนาย no-change และตรงกับ zero-move label ส่วน continuous candidate แทบไม่ทำนายค่าเท่ากับ cutoff แบบ exact จึงได้ zero accuracy 0% โดยโครงสร้างของ metric นี้

### 13.4 Calendar-year slices

ทุก slice เป็น REPORT_ONLY และ candidate/B0 ใช้ dates เดียวกัน

| Symbol | Year | Rows | Candidate RMSE | B0 RMSE | Candidate direction | B0 direction |
|---|---:|---:|---:|---:|---:|---:|
| KBANK | 2025 | 87 | 0.489611 | 0.494219 | 44.8% | 39.1% |
| KBANK | 2026 | 163 | 0.767156 | 0.773408 | 44.8% | 32.5% |
| ADVANC | 2025 | 87 | 1.012195 | 1.017095 | 31.0% | 47.1% |
| ADVANC | 2026 | 163 | 1.347928 | 1.356647 | 39.9% | 32.5% |

### 13.5 Cutoff-price bands

| Symbol | Band | Rows | Candidate RMSE | B0 RMSE |
|---|---|---:|---:|---:|
| KBANK | GE_200 | 70 | 0.893844 | 0.902378 |
| KBANK | LT_200 | 180 | 0.581468 | 0.585709 |
| ADVANC | GE_200 | 250 | 1.241437 | 1.249000 |
| ADVANC | LT_200 | 0 | — | — |

ADVANC ไม่มี final-test date ที่ cutoff price ต่ำกว่า 200

### 13.6 Frozen development-volatility regimes

thresholds มาจาก full-development volatility_20d:

- KBANK Q25 = 0.0099387329019376
- KBANK Q75 = 0.016593564971262607
- ADVANC Q25 = 0.008917263053718451
- ADVANC Q75 = 0.014459998659416131

| Symbol | Regime | Rows | Candidate RMSE | B0 RMSE |
|---|---|---:|---:|---:|
| KBANK | HIGH | 29 | 0.663471 | 0.669534 |
| KBANK | MIDDLE | 138 | 0.714063 | 0.719803 |
| KBANK | LOW | 83 | 0.636783 | 0.642379 |
| ADVANC | HIGH | 50 | 1.537059 | 1.549193 |
| ADVANC | MIDDLE | 183 | 1.174056 | 1.180442 |
| ADVANC | LOW | 17 | 0.936671 | 0.939336 |

### 13.7 Zero/moving slices

| Symbol | Regime | Rows | Candidate RMSE | B0 RMSE | Candidate direction |
|---|---|---:|---:|---:|---:|
| KBANK | MOVING | 163 | 0.846367 | 0.853538 | 68.7% |
| KBANK | ZERO | 87 | 0.016222 | 0.000000 | 0.0% |
| ADVANC | MOVING | 156 | 1.571328 | 1.581139 | 59.0% |
| ADVANC | ZERO | 94 | 0.035098 | 0.000000 | 0.0% |

ใน moving days candidate ชนะ B0 ทั้งสองหุ้น และได้ direction accuracy สูงกว่า B0 อย่างชัดเจน แต่ zero days B0 exact ขณะที่ candidate มี small nonzero error

### 13.8 Move-direction slices

| Symbol | Direction | Rows | Candidate RMSE | B0 RMSE | Candidate direction |
|---|---|---:|---:|---:|---:|
| KBANK | NEGATIVE | 80 | 0.804852 | 0.808161 | 62.5% |
| KBANK | POSITIVE | 83 | 0.884539 | 0.895100 | 74.7% |
| KBANK | ZERO | 87 | 0.016222 | 0.000000 | 0.0% |
| ADVANC | NEGATIVE | 78 | 1.452923 | 1.450022 | 43.6% |
| ADVANC | POSITIVE | 78 | 1.681416 | 1.702186 | 74.4% |
| ADVANC | ZERO | 94 | 0.035098 | 0.000000 | 0.0% |

ADVANC/NEGATIVE เป็น slice เดียวที่ candidate RMSE แย่กว่า B0 เล็กน้อย: 1.452923 เทียบ 1.450022 หรือประมาณ 0.2%

### 13.9 Coverage, exclusions และ failures

- eligible dates: 250 ต่อ symbol และ identical set
- date span: 2025-08-26 ถึง 2026-09-04
- eligible-date digest: 712d67b3db8760ddd6bfa2ef16b6d591b65c4f661d69c6721785cbec7015b145
- dropped_incomplete_features: none
- pit classes: KBANK 250/250 OK และ ADVANC 250/250 OK
- missing predictions: none
- non-finite values: none
- fallback attempts: none
- technical_failures.json: empty
- failed_gates: empty
- candidate/B0 scored exactly on same dates throughout

## 14. Final interpretation

### 14.1 คำตอบต่อ research question

ภายใต้ final-test window ที่ถูกล็อกและอ่านเพียงครั้งเดียว ระบบที่ freeze แล้วทำได้ดีกว่า no-change baseline ใน primary price RMSE สำหรับทั้ง KBANK และ ADVANC:

- KBANK: improvement 0.830%, OOS R² 0.016541
- ADVANC: improvement 0.606%, OOS R² 0.012074

ดังนั้นคำตอบเชิงผลการทดลองคือ “ใช่ใน final window นี้” แต่คำว่า “สม่ำเสมอ” ต้องตีความอย่างระมัดระวัง เพราะมี final holdout เพียงหนึ่งช่วงเวลาและจำนวน 250 rows ต่อหุ้น ไม่ใช่หลักฐานว่าชนะทุก regime หรือทุกอนาคต

### 14.2 สิ่งที่ผลยืนยัน

1. ระบบ PIT สามารถรันจริงโดยไม่ใช้ข้อมูลหลัง cutoff
2. static M5 Ridge ที่มี F1 และ shrinkage เล็กน้อยมี positive RMSE edge ใน final window
3. gain เด่นใน moving days และ direction accuracy ของ moving days ดีขึ้น
4. candidate/B0 ใช้ scoring population เดียวกัน ไม่มี hidden selection
5. pipeline ผ่าน static model, prediction-first label join, hash, authorization และ reproducibility controls

### 14.3 Trade-off ที่ยังอยู่

1. B0 exact ใน zero-move days ทำให้ candidate มี MAE และ mean absolute tick error สูงกว่าเล็กน้อย
2. candidate zero accuracy เป็น 0% จากการที่ output เป็น continuous
3. final result มี negative-direction slice ของ ADVANC ที่แพ้ B0 เล็กน้อย
4. final candidate RMSE gain เล็ก จึงไม่ควร claim ว่ามี large predictive edge
5. final test performance ไม่มี pass threshold และไม่ได้ใช้เพื่อปรับระบบ

### 14.4 ขอบเขตการอ้างอิง

ผล M7 เป็นหลักฐานหนึ่งครั้งของ frozen procedure ไม่ใช่ผลลัพธ์ที่อนุญาตให้:

- tune lambda/alpha ใหม่
- เปลี่ยน target
- เพิ่ม feature
- rerun final holdout เดิม
- เรียก final window นี้ว่า untouched อีกหลังจากอ่านแล้ว

หากจะพัฒนาต่อ final window นี้ต้องถือเป็น development information และต้องสร้าง future holdout ใหม่สำหรับการประเมินแบบ untouched

## 15. สรุป decision ต่อ milestone

| Milestone | Final decision | สาระสำคัญ |
|---|---|---|
| M0 | DONE / target structural choice T3 ใน v5.2 | protocol, target policy และ test isolation ถูก freeze |
| MD | DONE / FREEZE | DQ01–DQ10 ผ่าน, 1,119 sessions |
| M1 | DONE / baseline reference | B0 เป็น noise-floor comparator; learned models ยังไม่ชนะใน baseline stage |
| M2 | DONE / REJECT tested additions | D0 accepted; market/sector/peer branches ไม่เพิ่ม signal ที่ผ่านเกณฑ์ |
| M3 | DONE / FREEZE | F1 promoted; F2/F3 rejected; F0+F1 frozen |
| M4 | DONE / REJECT | 13 procedures ไม่มี finalist เพราะ MAE gate |
| M5 | DONE / PROMOTE | bounded exception; nested/shrunk Ridge accepted both symbols |
| M6 | DONE / PROMOTE_TO_MF | target sensitivity, ablation, robustness และ operational gates ผ่าน |
| MF | implemented and frozen before M7 | static candidate, manifest, environment, command และ template ถูก pin |
| M7 | DONE / REPORT_ONLY | one-time final test technical PASS และ performance รายงานตามจริง |

## 16. Research limitations และสิ่งที่ยังไม่ควรสรุป

1. การเลือก M5 families และ shrinkage informed by development outcomes แม้ M5/M6 จะ nested ถูกต้อง จึงไม่ใช่ independent confirmation
2. final test มี 250 rows ต่อหุ้นในช่วงเดียว ไม่ใช่หลาย independent replications
3. M2 intraday market factor เป็น 11-name equal-weight proxy ไม่ใช่ SET index และ ADVANC sector peer data ใช้ไม่ได้
4. T3 ถูกเลือกเป็น structural owner decision แม้ target-selection rule เดิมยังแนะนำ T1
5. revision 5.2 เปลี่ยน target และ feature พร้อมกัน จึงแยกผลของสองการเปลี่ยนในรอบนั้นไม่ได้
6. F1 เป็น family-level evidence; M6 leave-one-out เป็น predictive reliance diagnostic ไม่ใช่ causal feature importance
7. tick size และ zero-gap mass ทำให้ RMSE, MAE, direction และ zero accuracy ตอบคนละมิติ
8. network/provider arrival time ไม่รวมอยู่ใน local replay gate 5 วินาที จึงไม่ใช่ end-to-end live latency guarantee
9. same-seed reproduction แสดง deterministic implementation ใน pinned environment ไม่ใช่ statistical seed stability
10. ผล final test ไม่อนุญาตให้กลับไปแก้ระบบแล้วเรียก holdout เดิมว่า final อีกครั้ง

## 17. Reproducibility, artifacts และ evidence map

### 17.1 Key runs

| Stage | Primary/relevant run | Reproduction/status |
|---|---|---|
| Data readiness | dq-20260910T0215 | DQ01–DQ10 PASS |
| Phase 0 | phase0-target-screen-20260910T0215 | target screen complete |
| v5.2 rerun | v52-20260910 | T3 + scale-free |
| Target sensitivity reference | v52-t1-20260910 | T1 rerun of M1/daily M2 |
| M2 intraday readiness | m2-intraday-readiness-20260910 | 11/16 peers eligible |
| M2 screen | m2-intraday-run-c-20260910 | m2-intraday-run-d-20260910 identical |
| M3 | m3-feature-run-a-20260910 | m3-feature-run-b-20260910 identical |
| M4 | m4-model-run-a-20260910 | m4-model-run-b-20260910 identical |
| M5 | m5-tuning-run-a-20260911 | m5-tuning-run-b-20260911 identical |
| M6 | m6-robustness-run-a-20260911 | m6-robustness-run-b-20260911 identical |
| MF | mf-freeze-dry-run-a-20260911 | mf-freeze-dry-run-b-20260911 identical |
| M7 | final-test-v52-untouched | one-time final run; no deviations |

### 17.2 Artifact conventions

Evidence อยู่ใต้ artifacts/task3/v5_2/<run-id>/ และ directory แต่ละ run ไม่ถูก overwrite โดย run ภายหลัง

รายการหลักที่เก็บ:

- predictions.parquet
- metrics.json
- comparisons.json
- coverage.json
- verification.json
- training_evidence.json
- trial/selection ledgers
- calibrated model states
- uncertainty diagnostics
- technical failures
- run manifest และ SHA-256 ของ artifacts

### 17.3 Source-of-truth documents

รายงานนี้สรุปเอกสาร 00–20 ดังนี้:

| File | หน้าที่ใน research |
|---|---|
| 00_INDEX.md | index, source-of-truth map และสถานะรวม |
| 01_WORKFLOW.md | controlled workflow และ responsibilities |
| 02_MILESTONES.md | acceptance criteria ของ M0–M7 |
| 03_PROTOCOL.md | target, cutoff, data, folds, metrics และ gates |
| 04_DATA_READINESS_REPORT.md | DQ01–DQ10, cleaning และ Phase 0 rerun |
| 05_M2_DATA_ACQUISITION.md | source landscape, peer acquisition และ PIT traps |
| 06_V52_REVISION.md | scale-free feature revision และ T3 working target |
| 07_M2_INTRADAY_DATA_READINESS.md | peer-source gate และ membership |
| 08_M2_INTRADAY_SCREEN_REPORT.md | market/sector/peer screening results |
| 09_TARGET_POLICY.md | standing evidence policy ของ T0–T3 และ tick analysis |
| 10_M3_FEATURE_PLAN.md | feature definitions, formulas, limitations และ approved set |
| 11_M3_FEATURE_SCREEN_REPORT.md | F1 promotion และ F2/F3 rejection |
| 12_M4_MODEL_PLAN.md | model candidates, ANN/sequence design และ finalist rule |
| 13_M4_MODEL_COMPARISON_REPORT.md | fixed model results และ no-finalist decision |
| 14_M5_TUNING_PLAN.md | exception, nested tuning และ shrinkage procedure |
| 15_M5_TUNING_REPORT.md | M5 results และ accepted Ridge champion |
| 16_M6_ROBUSTNESS_PLAN.md | ablation, target sensitivity, regimes และ operational gates |
| 17_M6_ROBUSTNESS_REPORT.md | M6 pass และ FREEZE_ELIGIBLE outcome |
| 18_MF_FINAL_FREEZE_PLAN.md | static final system, authorization และ one-test design |
| 19_MF_FINAL_FREEZE_REPORT.md | implementation, dry runs และ readiness evidence |
| 20_M7_FINAL_REPORT.md | final-test authorization, results และ final interpretation |

## 18. Final conclusion

Task 3 v5 ส่งมอบระบบทำนายราคาปิดทางการสำหรับ KBANK และ ADVANC ที่มีขั้นตอนตั้งแต่ protocol, data readiness, target research, information screening, feature screening, model comparison, nested tuning, robustness, final freeze ไปจนถึง one-time final test ครบถ้วน

ผลสุดท้ายที่ควรรายงานคือ:

- Final candidate: static Ridge บน T3_LOG_RETURN + D0 + F0/F1 11 features
- KBANK: RMSE 0.683479 เทียบ B0 0.689202, improvement 0.830%
- ADVANC: RMSE 1.241437 เทียบ B0 1.249000, improvement 0.606%
- OOS R²: 0.016541 และ 0.012074
- technical verification: 17/17 PASS
- coverage: 250/250 ต่อ symbol, identical candidate/B0 population
- failures/deviations/fallbacks: ไม่มี
- final-test status: ใช้ไปแล้วครั้งเดียวและห้าม rerun/tune บน holdout เดิม

ข้อสรุปเชิงวิจัยคือระบบแสดง positive RMSE edge ใน final window ทั้งสองหุ้น แต่ edge มีขนาดเล็กและแลกกับ absolute-error trade-off บางส่วน ผลนี้สนับสนุนการใช้ pipeline ที่ควบคุม leakage และการ shrink prediction เข้าหา no-change baseline แต่ยังไม่ใช่หลักฐานของความได้เปรียบถาวรในตลาดจริง
