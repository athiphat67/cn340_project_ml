# Task 3 v4 — Development Protocol

สถานะ: **DRAFT — §2 และ §4 มีข้อเสนอให้ review; ยังใช้สั่ง audit หรือทดลองไม่ได้**

Revision: `v4-protocol-draft-07` · วันที่: 2026-09-05 · ผู้ตัดสินใจ: Big

เอกสารนี้รวม prediction specification และกติกาพัฒนา v4 ตาม
[MILESTONES.md](MILESTONES.md) การอนุมัติให้ร่างโครงไม่ใช่การอนุมัติค่าทดลอง
ช่อง `PENDING` ไม่มี default และห้ามเติมจาก v3 หรือ roadmap โดยอัตโนมัติ

## สารบัญ

1. [Scope และอำนาจตัดสินใจ](#p1)
2. [Prediction contract](#p2)
3. [Data contract และ quality](#p3)
4. [Data zones และ validation](#p4)
5. [Preprocessing และ normalization](#p5)
6. [EDA และ hypothesis workflow](#p6)
7. [Feature contract](#p7)
8. [Baseline, models และงบทดลอง](#p8)
9. [Evaluation และ selection](#p9)
10. [Integrity, freeze และรายงาน](#p10)

## ตารางการตัดสินใจ

`APPROVED` = เจ้าของยืนยันขอบเขตแล้ว · `PENDING` = ต้องตัดสินและระบุรายละเอียดก่อนใช้
รายการด้านล่างเป็นสถานะการตัดสินใจ ส่วนรายละเอียดให้เขียนครั้งเดียวในหัวข้อที่อ้างถึง

| ID | ประเด็น | สถานะ | ข้อสรุป / สิ่งที่ต้องตัดสิน | หัวข้อ |
|---|---|---|---|---|
| S01 | จุดจบของ v4 | APPROVED | ประเมินบน validation แล้วเขียน `final_report_v4.md` | §1, §10 |
| S02 | Final test | APPROVED | ปิดตลอด v4 รวมถึงการ audit/EDA/prediction บนช่วงนั้น | §4 |
| S03 | โครงเอกสาร | APPROVED | Protocol 10 หัวข้อ พร้อมตารางสถานะ; แยกวิธีเขียนโค้ดไป implementation guide | §1 |
| S04 | Cutoff วันปกติ | APPROVED | เจ้าของเลือก 15:59:00 Asia/Bangkok; availability ของแท่งยังต้องปิด | §2.3 |
| S05 | รูปแบบ deploy ที่ validation ต้องจำลอง | APPROVED | ใช้โมเดลคงที่ต่อหุ้นตลอด 26 ก.ย.–25 ต.ค. 2026 ไม่ refit ระหว่าง window; ยังไม่อนุมัติให้ deploy ใน v4 | §4.2 |
| S06 | Fit-as-of และ gap | APPROVED | fit ชิดสุด: label ถึงวันทำการสุดท้ายก่อน window/block ลบ label lag `label_lag`; ไม่มี embargo แยก; `label_lag` และ block length ยังต้องปิดใน M1 | §4.2 |
| S07 | ขอบเขต training history | APPROVED | ทดลองสาม arm: `A1_S1`, `A2_S0S1` และ `A3_S1_SILVER` บน folds/peer set ชุดเดียวกัน; A3 แยกผลของ label source | §4.1 |
| S08 | Peer set | APPROVED | ตรึง 4 symbols (ADVANC, BBL, KBANK, KTB) เท่ากันทุก arm; S0 เริ่ม `2017-10-18` เพื่อให้ครบทั้งสี่ | §4.1, §7 |
| D01 | Prediction contract | PENDING | Cutoff เลือกแล้วตาม S04; รายละเอียด availability/session/output และ challenger ยังต้องปิด | §2 |
| D02 | Data acceptance | PENDING | Source contract, checks, thresholds, missing/partial-bar policy และข้อยกเว้น | §3 |
| D03 | ขอบเขตอ่านและ folds | PENDING | มีร่าง zones เดิมและ expanding validation ให้ review; วันเริ่มอ่านและ fit schedule ยังต้องปิด | §4 |
| D04 | Preprocessing | PENDING | วิธีแปลงข้อมูล scaler/imputer และ target transformation ที่ใช้จริง | §5 |
| D05 | EDA และ change control | PENDING | คำถาม/ข้อมูลที่สำรวจได้ การลงทะเบียน และการเปลี่ยนแผนหลังเห็นผล | §6 |
| D06 | Feature specifications | PENDING | Feature ขั้นต้นสำหรับ M2; family/สูตร/budget สำหรับการทดลองภายหลัง | §7 |
| D07 | Baseline/model/search | PENDING | M2 spec, candidate families, tuning/seeds, การนับงบ และ stopping rule | §8 |
| D08 | เกณฑ์ตัดสินผล | PENDING | Metrics, aggregation, population, slices, ranking และกรณีไม่มี candidate ผ่าน | §9 |
| D09 | Integrity และ freeze | PENDING | Test suite, cadence, tolerances, incident handling และ freeze/report evidence | §10 |

หลักฐาน S01–S02: คำสั่งเจ้าของให้จบที่ validation/report และการอนุมัติขอบเขต milestones
หลักฐาน S03: การอนุมัติให้ร่างสารบัญ 10 หัวข้อพร้อมตารางสถานะในบทสนทนานี้
หลักฐาน S04: เจ้าของเสนอ cutoff 15:59 โดยใช้แท่ง 1min 15:58–15:59
หลักฐาน S05: เจ้าของยืนยันใช้ตัวเดียวตลอดช่วง deploy 26 กันยายน–25 ตุลาคม 2026
หลักฐาน S06: เจ้าของเลือก fit ชิดสุด ไม่เผื่อ ops และให้ staleness มาจากการ freeze อย่างเดียว
หลักฐาน S07: เจ้าของสั่งให้ลองทั้ง S1 และ S0+S1 และอนุมัติ arm ที่สามเพื่อวัดผลของ label source
หลักฐาน S08: เจ้าของเลือกตรึง peer set ให้เท่ากันทุก arm แทนการปล่อยให้ต่างตามช่วงเวลา
กติกาบังคับเดิมของ repository ยังใช้ตาม [AGENTS.md](../../../AGENTS.md)
แม้รายละเอียดของ v4 ในตารางจะยัง `PENDING`

<a id="p1"></a>

## 1. Scope และอำนาจตัดสินใจ

ขอบเขตและลำดับ M0–M5 ใช้จาก [MILESTONES.md](MILESTONES.md)
งานรอบนี้พัฒนา Task 3 ของ KBANK/ADVANC; ไม่มี sealed confirmation, deployment หรือ live test

- เจ้าของกำหนดกติกา อนุมัติข้อยกเว้น และตัดสิน gate; AI implement/verify ภายในขอบเขตที่อนุมัติ
- `PROTOCOL.md` กำหนดพฤติกรรมและเกณฑ์ ส่วน `IMPLEMENTATION.md` (ยังไม่สร้าง) จะกำหนด
  interface, ลำดับโค้ด และคำสั่งตรวจสอบ โดยอ้าง rule ID กลับมาที่นี่
- สถานะ milestone ไม่ใช่หลักฐานอนุมัติ protocol ทั้งฉบับ ให้บันทึก revision และ decision IDs ที่อนุมัติ
- เอกสาร v3 เป็นแหล่งอ้างอิงด้านวิธีการ ไม่ใช่คำสั่งให้รันงานหรือยกค่ามาเป็นข้อกำหนด v4
  ใช้ embargo ตาม AGENTS.md; ไม่ใช้ผลเก่าที่แทรกอยู่ใน roadmap ปรับแบบ v4

**ต้องเติม:** รูปแบบบันทึก approval/revision และวิธีแก้กติกาโดยเปิดเผยว่าดูผลใดไปแล้ว (D05)

<a id="p2"></a>

## 2. Prediction contract

**สถานะ D01: PENDING — ข้อที่ระบุ APPROVED ในตารางตัดสินใจยืนยันแล้ว; รายละเอียดที่เหลือยังเป็นร่าง**
การเขียนรายละเอียดครั้งนี้ไม่เปลี่ยน target/cutoff ของโครงการหรือของ v3

### 2.1 Prediction unit และ target ที่เสนอ

หนึ่ง sample คือ `(symbol, trade_date, cutoff, specification_id)` สำหรับ KBANK หรือ ADVANC
แต่ละ specification สร้างหนึ่ง prediction ต่อหุ้นต่อวันซื้อขายที่เข้าเกณฑ์
เป้าหมายคือราคาปิด raw/unadjusted ของวันเดียวกัน หน่วยบาท ไม่ใช่ราคาของแท่งถัดไป
การมีแท่ง 1min มากขึ้นไม่ได้เพิ่มจำนวน daily targets

ให้ $P_{s,t}$ เป็น daily close ที่อนุมัติเป็น label และ $L_{s,t}$ เป็น close ของแท่ง intraday
ล่าสุดที่ผ่าน availability/quality policy ณ cutoff $c_t$ ของ specification นั้น

$$
y_{s,t}=P_{s,t}-L_{s,t},\qquad
\widehat P_{s,t}^{raw}=L_{s,t}+\widehat y_{s,t}.
$$

เสนอให้ regression หลักเรียน closing gap $y$ และใช้ $\widehat y=0$ เป็น baseline
จึงได้ $\widehat P^{B0}=L$ เสมอ Candidate และ baseline ต้องใช้ origin และวันประเมินเดียวกัน
เมื่อเปรียบเทียบ timeframe ให้เก็บ origin timestamp/value แยก เพื่ออธิบายผลจากความสดของราคา

### 2.2 Label contract ที่เสนอ

เสนอรับแนวทางแหล่ง label ของ v3 เป็นจุดเริ่มต้น โดยต้อง pin snapshot/path/schema ใหม่ก่อนใช้:

| รายการ | ข้อเสนอ |
|---|---|
| Gold label | Official daily raw close จาก SETSMART สำหรับ development validation และ training ที่เกี่ยวข้อง |
| Silver label | Yahoo raw close ก่อนปี 2021 เป็น optional training history ตาม §4; ไม่ใช้เป็น validation evidence |
| Join key | `symbol × trade_date` ตาม calendar/timezone ที่อนุมัติ; ไม่ยอมรับ duplicate labels |
| Price basis | Intraday origin และ daily label ใช้ raw basis ที่เทียบกันได้; adjustment ของ historical features แยกใน §5/§7 |
| Missing/disputed label | บันทึกและยังไม่ score แถวนั้นตาม population policy ที่ต้องอนุมัติใน §9 |

Closing-label bar ของ MT5 ไม่ใช่ official daily label โดยอัตโนมัติ และไม่ใช้แทน label ที่ขาด
Target construction ใช้ label ภายหลังได้ แต่ feature construction/prediction ไม่มีสิทธิ์เห็น label วันนั้น
การ fit ต้องตรวจเวลาที่ training label พร้อมใช้จริงด้วย ไม่ใช่ตรวจเฉพาะวันที่ของ feature

**Source ที่ pin แล้วจาก inventory (ยืนยันซ้ำใน M1 ก่อนใช้):**

| รายการ | ค่าที่ pin | หลักฐาน |
|---|---|---|
| Daily label master | `data/final_data/master-prices-v1-1/master_prices_v1_1.parquet` | `manifest.canonical_price_basis = raw_unadjusted` ตรงกับข้อกำหนด raw basis |
| Gold rows | `source = setsmart_eod` — ครอบคลุม `2021-01-01` เป็นต้นไป | `lineage.raw_files` → `eod_N_2021-01-01_2026-08-29.json` |
| Silver rows | `source = yahoo_chart` — ก่อน seam `2021-01-01` | `coverage.rows_by_source`; `calendar_source.before_seam = provider_inferred` |

**ขอบเขต label = KBANK และ ADVANC เท่านั้น** ตาม MILESTONES หุ้นอื่นเข้ามาเป็น peer feature
ไม่ใช่สิ่งที่ต้องทำนาย `master-prices-v1-1` จึงครอบคลุม label ที่ v4 ต้องใช้ครบแล้ว
แม้จะมีเพียงสอง symbol การเพิ่มหุ้นที่ต้องทำนายเป็นการเปลี่ยน scope ที่ต้องอนุมัติแยก

**`data_setsmart_reference/` เป็น peer daily source ไม่ใช่ label source:** เป็น SETSMART
export คนละชุดจากต้นทางเดียวกัน — README ระบุ `price_basis = adjusted` และเริ่ม `2021-09-06`
ใช้เป็น label ไม่ได้เพราะจะทำให้ target เป็น adjusted ขณะที่ origin จาก MT5 เป็น raw
ใช้เป็น input ของ peer feature ได้ภายใต้เงื่อนไข:

- ระบุ `price_basis` กำกับทุก column ที่ดึงไปใช้
- ห้ามผสม basis ในสูตรเดียว เช่น ห้ามลบราคา adjusted ด้วยราคา raw
- Feature ที่คำนวณภายใน series เดียว (return, volatility, cross-sectional rank) ใช้ได้
- M1 ต้องยืนยันว่า adjusted เท่ากับ raw ในช่วงที่ใช้ หรือบันทึกวันที่ไม่เท่าไว้เป็นข้อจำกัด
  SCB (2022) และ TRUE (2023) มี corporate action ในช่วงข้อมูล จึงตรวจสองตัวนี้ก่อน

**Silver disagreement ที่วัดแล้วบน overlap (2021+ ที่มีทั้งสอง source):** KBANK ต่างกัน
91/1,362 แถว, ADVANC 72/1,364 แถว และความต่างรวมถึง field `close`
(ตัวอย่าง KBANK `2023-06-20`: setsmart `129.50` เทียบ yahoo `130.00` = 0.50 บาท
ซึ่งเท่ากับหนึ่ง tick ในช่วงราคา 100–200 บาท) Silver label จึงไม่ใช่ label เดียวกันที่เก่ากว่า
แต่เป็น label ที่มี error ระดับหนึ่ง tick ในตัวแปรที่โมเดลต้องทำนายเป็น tick

**ยังต้อง pin:** timezone/calendar, label availability rule (`label_lag` ตาม S06),
การจัดการ revision ของ label และการยืนยัน basis/overlap ข้างต้นด้วย M1 โดยไม่เปิด final test

### 2.3 Cutoff และ information set ที่เสนอ

เจ้าของเลือก **15:59:00 Asia/Bangkok สำหรับวันซื้อขายปกติ** ตาม S04
ข้อกำหนดส่วนกลางยังมีข้อความ 15:45; การแก้เอกสารร่วมอยู่นอกขอบเขตการแก้ไฟล์ครั้งนี้
การเลือก cutoff ไม่รับรอง latency/arrival จริง และไม่อนุมัติให้เปลี่ยนเวลาเพื่อให้ผลทดลองดีขึ้น

- Bar ใช้ได้เมื่อ `bar_end <= cutoff`, ผ่าน session/quality rules และพร้อมใช้ตาม availability policy
  การอยู่ในไฟล์หรือ `timestamp <= cutoff` อย่างเดียวไม่เพียงพอ
- หากมี arrival timestamp ที่น่าเชื่อถือ ต้องตรวจ arrival ไม่เกิน cutoff ด้วย
  `retrieved_at` ของ historical backfill ไม่ใช่หลักฐาน arrival ในอดีต
- หากไม่มี arrival evidence ต้องระบุสมมติฐาน historical availability ที่เจ้าของยอมรับก่อนใช้
  และรายงานข้อจำกัดนี้; ผล validation ไม่ใช่การรับรองว่าส่งผลทันเวลาจริง
- Peer inputs ใช้ cutoff ของ prediction แถวนั้น Metadata/calendar/events ต้องทราบก่อน cutoff
- Closing-label/auction records ที่ทำหน้าที่เป็นคำตอบต้องถูกแยกด้วย semantics ไม่ใช่เวลาอย่างเดียว
- วัน short/irregular session ที่ยังไม่มี schedule policy อนุมัติ ให้เป็น `BLOCKED_SESSION`
  ไม่อนุมาน cutoff จากแท่งสุดท้ายของวัน

ตัวอย่างสังเคราะห์สำหรับตรวจ boundary เท่านั้น สมมติยืนยันแล้วว่า timestamp เป็น bar-open:

| Resolution | Bar-open → bar-end | เวลาเทียบ cutoff 15:59 | คำตัดสินเฉพาะเวลา |
|---|---|---|---|
| 1min | 15:58 → 15:59 | เท่ากับ cutoff | เป็น candidate; ยังต้องผ่าน arrival/quality |
| 1min | 15:59 → 16:00 | หลัง cutoff | ใช้ไม่ได้ |
| 5min | 15:50 → 15:55 | ก่อน cutoff | เป็น candidate; ยังต้องผ่าน arrival/quality |
| 5min | 15:55 → 16:00 | หลัง cutoff | ใช้ไม่ได้ |

ตัวอย่างนี้ไม่รับรอง semantics ของไฟล์จริง โดยเฉพาะ partial buckets ต้องผ่าน M1 ก่อน

### 2.4 Origin, output และ edge cases ที่เสนอ

- เลือก $L$ จากแท่งล่าสุดใน resolution ของ spec ที่ผ่าน rules แล้ว ไม่ forward-fill จากอนาคต
  เก็บ `origin_bar_end`, `origin_source`, `origin_price` และ `origin_age` ต่อแถว
- Staleness threshold และ partial-bucket acceptance ยัง `PENDING` ใน D02
  จึงยังสรุปไม่ได้ว่าแท่งใดใน dataset พร้อมใช้
- ไม่มี origin ที่ยอมรับได้ให้บันทึก `NO_VALID_ORIGIN`; ไม่เปลี่ยนเป็น previous-close baseline เงียบ ๆ
  การนับ/score/fallback ของแถวเหล่านี้ต้องปิดใน D08 ก่อนรายงานคะแนน
- เก็บ prediction แบบไม่ปัดเป็น `prediction_raw` และเสนอ `prediction_2dp` สำหรับรายงานราคา
  ไม่ snap ลง tick grid โดยอัตโนมัติ; scoring precision และ rounding mode ยังต้องอนุมัติใน D08
- คง failed/missing prediction records เพื่อรายงาน coverage; ไม่ลบวันที่โมเดลแพ้เพื่อทำให้คะแนนดีขึ้น

### 2.5 Tick-lattice: challenger ที่เสนอ ไม่เปลี่ยนสิ่งที่ต้องทำนาย

เสนอเก็บ regression ของ closing gap เป็นแนวทางหลัก แล้วพิจารณา distributional challenger
หลัง M1 ยืนยัน price basis/tick semantics บนข้อมูลที่อนุญาต สิ่งที่ประเมินยังเป็น $P$ หน่วยบาท
ไม่กำหนดให้ข้อเสนอนี้เป็น P0 หรือรับประกันว่าจะชนะ regression

กรณีมี price support ที่ถูกต้อง $\{p_j\}$ โมเดลให้ probability $\pi_j(X)$ และสร้างราคาเป็น
$\widehat P=\sum_j p_j\pi_j(X)$; ถ้าอยู่ใน fixed tick band ที่ตรวจแล้ว จึงเขียนเป็น
$p_j=L+k_jh$ ได้ การใช้ conditional mean สอดคล้องกับ squared loss แต่ไม่ได้รับประกัน
ว่า estimated distribution จะแม่นกว่า regression ของ mean โดยตรง

ก่อนเพิ่มเข้า D07 ต้องกำหนด:

1. Tick schedule ตามราคา/วัน, การข้าม band และข้อจำกัดจาก broker origin เทียบ official label
   หากใช้ lattice ข้าม band ต้องนิยาม price mapping ที่ถูกต้อง ไม่ตรึง $h$ ตามชื่อหุ้น
2. Support/tails โดยใช้ training scope เท่านั้น; ถ้ารวม tail เป็นคลาส ห้ามใช้ ±3 เป็นราคาแทน
   ทุกค่าที่ไกลกว่านั้นแล้วอ้างว่าได้ conditional mean เต็มรูปแบบ ต้องระบุ tail model/representative
   ที่ fit จาก train และข้อจำกัด หรือเลื่อนการทดลองไว้ก่อน
3. Model family: multinomial logistic/HistGB multiclass เป็น nominal classifiers;
   proportional-odds model เป็น ordinal candidate คนละ specification
4. เกณฑ์เทียบ Task 3 กับ regression บนวัน/cutoff/metric เดียวกัน รวมถึง coverage/calibration
   ถ้าจะอ้าง prediction intervals; ไม่ผ่อนเกณฑ์ Task 3 เพื่อแลก deliverable ของ task อื่น

Task 1/2 ยังนอก scope: หากทำภายหลัง Task 2 ต้องใช้ $P(P_t>P_{t-1})$
ไม่ใช่ $P(P_t>L_t)$ และ Task 1 ต้องใช้ official tick-parity definition ไม่ใช่เลขคู่ของราคาบาท
Tail bins ที่รวมหลายราคามิได้เก็บข้อมูล parity ครบ

### 2.6 จุดที่ให้เจ้าของปรับ scope ก่อนอนุมัติ D01

ยืนยัน/แก้ (1) daily raw close + closing-gap representation, (2) แหล่ง label,
(3) availability/session policy ภายใต้ cutoff 15:59 ที่เลือกแล้ว และ (4) เก็บ tick-lattice เป็น challenger หรือพักไว้
การยืนยัน D01 ไม่ปิด D02/D07/D08 ซึ่งมี threshold, candidate budget และ scoring details ของตนเอง

<a id="p3"></a>

## 3. Data contract และ quality

Input ที่เสนอใช้: [Master dataset 1min/5min](../../../data/final_data/master_dataset_1min_&_5min/README.md)
ซึ่ง README ระบุว่า M5 aggregate จาก M1 และมี partial buckets; ยังไม่ได้ audit สำหรับ v4

**ต้องตัดสิน (D02):**

- รายการ source/symbol/schema/provenance ที่รับ รวมถึง peer inputs และแหล่ง daily label
- Checks สำหรับ timestamp/timezone, session/calendar, key/order, OHLC, volume/tick volume,
  coverage และ aggregation consistency ภายใต้ขอบเขตอ่านของ §4
- ความหมายของ partial/completeness, stale data, missing trade/feed และ closing-label records
- เกณฑ์รับ/ตัด/หยุดรอหลักฐาน การ normalize schema/หน่วย และการอนุมัติข้อยกเว้น
- Population และ lineage หลังตัดข้อมูล พร้อมแยกการรับรอง transformation ออกจากการยืนยัน source accuracy

**ผลส่งมอบก่อน M1:** Check registry ที่ระบุ input zone, expected behavior, severity และ evidence
เกณฑ์ที่ใช้ตัดข้อมูลต้องตกลงก่อนเห็นผล audit; ข้อยกเว้นที่พบภายหลังต้องบันทึกการตัดสินใจ

<a id="p4"></a>

## 4. Data zones และ validation

**Final test ปิดตลอด v4:** ไม่อ่านแถว feature/label ไม่ทำ quality audit, EDA, prediction,
scoring หรือสร้าง test fixture จากช่วงนั้น รวมถึงไม่ใช้ aggregate statistics ของช่วงนั้นตัดสินใจ
ก่อน D03 อนุมัติ อ่านได้เฉพาะเอกสาร รายชื่อไฟล์ และ schema metadata ที่ไม่เปิดค่าข้อมูล

**สถานะ D03: PENDING — ตารางด้านล่างเป็นข้อเสนอ ไม่ใช่สิทธิ์อ่านข้อมูลที่มีผลแล้ว**

### 4.1 Zone boundaries ที่เสนอ

เสนอรักษาวันแบ่งหลักของ v3 เพื่อคงช่วง final test ที่สงวนไว้ แทนการแบ่งใหม่ตามจำนวนแท่ง
ใช้ `trade_date` ใน Asia/Bangkok และขอบเขตวันที่ในตารางเป็น **inclusive** ทั้งสองด้าน
ข้อมูล 1min/5min ของวันเดียวกันต้องอยู่ zone เดียวกัน รวมถึง inputs ของ peer symbols

| Zone | วันที่เสนอ | สิทธิ์หลังอนุมัติขอบเขตงาน | สิ่งที่ยังต้องปิด |
|---|---|---|---|
| `S0_SILVER_TRAIN` | `2017-10-18` → `2020-12-30` | Training history ของ arm `A2_S0S1` และ quality checks; ไม่ score เป็น validation | ยืนยัน intraday coverage/calendar ของช่วงนี้ใน M1 |
| `S1_GOLD_DEV` | `2021-01-04` → `2025-08-25` | Training + chronological development validation; audit ตาม D02, EDA ตาม D05 | Fold/fit registry และ EDA permissions |
| `S2_SEALED` | `2025-08-26` → `2026-08-25` | ไม่มีสิทธิ์อ่านหรือประมวลผลใน v4 | ยืนยัน mapping กับ final test ที่เจ้าของสงวนไว้; ห้ามย้ายช่วงเพื่อเปิดอ่าน |
| `POST_DEV_EXCLUDED` | ตั้งแต่ `2026-08-26` | ไม่นำเข้า v4 รอบนี้ | ไม่มีงานที่ต้องเปิดช่วงนี้ |

ทุกวันที่ไม่อยู่ใน allowlist ที่อนุมัติให้ปฏิเสธ รวมช่วงระหว่าง zones และ source/symbol ที่ยังไม่ pin
วันเริ่มต้นจากชื่อไฟล์หรือ README เป็นเพียง inventory ไม่ใช่หลักฐานคุณภาพ

**S07 — ขอบเขต training history (APPROVED):** ไม่เลือก S1-only ล่วงหน้า ให้ทดลองสาม arm
บน folds, cutoff, วันประเมิน, peer set และ label ที่ใช้ score ชุดเดียวกัน
ต่างกันเฉพาะ training pool และ training label:

| Arm | Training pool | Label ใน training pool | ตอบคำถามอะไร |
|---|---|---|---|
| `A1_S1` | S1 เท่านั้น | Gold ทั้งหมด | เส้นฐาน |
| `A2_S0S1` | S0 + S1 | Silver ใน S0, Gold ใน S1 | history ที่ยาวขึ้นช่วยไหม |
| `A3_S1_SILVER` | S1 เท่านั้น | Silver ทั้งหมด | label ที่คลาดหนึ่ง tick ทำให้แย่ลงเท่าไร |

Validation ของทุก arm ใช้ Gold เท่านั้นตาม §2.2 — Silver และ S0 เข้าได้เฉพาะ training pool
ไม่เข้า scoring ดังนั้นสามค่าที่ได้จึงเทียบกันบนไม้บรรทัดเดียวกัน

วันเริ่ม S0 ถูกบีบด้วย **intraday coverage ไม่ใช่ label**: Yahoo มีถึง `2016-08-25` แต่ target
`y = P - L` ต้องมีแท่ง intraday เป็น origin และ S08 ต้องการให้ peer ครบสี่ตัวตลอดช่วง
ตัวที่มาช้าที่สุดในสี่คือ KTB (`2017-10-18`) จึง pin S0 ตามวันนั้น เสียประวัติราวครึ่งปี
แลกกับการที่ feature set เท่ากันจริงทั้งสาม arm

**A2 ถูก confound สามทางโดยธรรมชาติ** ให้รายงานพร้อมกันเสมอ ไม่สรุปว่า "history ยาวขึ้นดี/ไม่ดี":

1. Label source — Silver ต่างจาก Gold ระดับหนึ่ง tick ตามหลักฐานใน §2.2
2. Calendar quality — ก่อน seam `2021-01-01` เป็น `provider_inferred` ยืนยันกับแหล่งทางการไม่ได้
3. Regime distance — ช่วง 2017–2020 รวมภาวะตลาดที่ต่างจากช่วง validation

`A3_S1_SILVER` วัดข้อ 1 ได้โดยตรงเพราะต่างจาก A1 เฉพาะ label source เมื่อรู้ขนาดของข้อ 1
แล้ว ส่วนที่เหลือของ `A2 - A1` จึงตีความเป็นผลรวมของข้อ 2–3 ได้ ไม่ต้องเดา

**S08 — Peer set (APPROVED):** ตรึง peer set เป็นสี่ symbol (`ADVANC`, `BBL`, `KBANK`,
`KTB`) เท่ากันทุก arm ตาม §7 การทดลองเพิ่มเป็นเจ็ดตัวเป็นสมมติฐานแยกที่รันบน S1 เท่านั้น
ไม่นำมาปนกับการเทียบ history

**Silver บน S1 สำหรับ A3:** master ใช้ Gold ตั้งแต่ seam จึงต้อง materialize Silver ของ S1
จาก raw response ที่ lineage อ้างไว้ ซึ่งอยู่ใต้ `data/raw/` และถูก gitignore
ต้อง pin `raw_sha256` จาก `master_prices_v1_1.lineage.json` ใน config ของ A3
และตรวจ hash ก่อนรัน ไม่ดึงใหม่จาก network ระหว่างการทดลอง

**Gate ของ A2:** M1 ต้องยืนยันก่อนว่าช่วง S0 มี intraday coverage, session schedule และ
calendar ที่ใช้ cutoff 15:59 ได้จริง ถ้าไม่ผ่านให้บันทึกเหตุผลแล้วรัน A1 อย่างเดียว
ไม่ชดเชยด้วยการขยับ boundary หรือเปิด S2

การเปลี่ยน resolution ไม่ทำให้ test เดิมกลายเป็นข้อมูล development การทำ manifest/log/report
ต้องไม่เปิดเผยสถิติจาก S2 หรือ POST_DEV_EXCLUDED แม้เป็น aggregate หรือใช้เป็น fixture

### 4.2 Draft validation schedule

**สมมติฐานการใช้งานที่เจ้าของยืนยัน (S05):** ใช้โมเดลคงที่ต่อหุ้นตลอด
`2026-09-26`–`2026-10-25` ไม่ refit, partial-fit หรือปรับ learned preprocessing ระหว่าง window
Feature inputs เปลี่ยนตามข้อมูลที่พร้อมใช้แต่ละวันได้ภายใต้สูตรเดิม
นี่เป็นเงื่อนไขออกแบบ validation; การ fit/deploy จริงยังอยู่นอก v4 และ S2 ยังปิด

เสนอ **expanding walk-forward ที่ fit หนึ่งครั้งต่อ prediction block แล้ว freeze ภายใน block**
ใช้ folds เป็นหน่วยรายงาน และ fit blocks เป็นหน่วยจำลองการใช้โมเดลคงที่หลายสัปดาห์
แทนข้อเสนอเดิมที่ fit ครั้งเดียวแล้วทำนายทั้งปี

| Fold ที่เสนอ | Validation dates | บทบาทตาม session schedule ที่ต้องตรวจ |
|---|---|---|
| F1 | `2023-07-17`–`2024-03-22` | ช่วง regime A |
| F2 | `2024-03-25`–`2024-12-04` | ช่วงเปลี่ยน A → B |
| F3 | `2024-12-06`–`2025-08-25` | ช่วง regime B |

วันจริง/coverage ต้องตรวจใน M1 ก่อน pin registry; ไม่ถือว่าข้อมูลใหม่มี 510 วันหรือ 24 fit blocks
เท่ากับ v3 โดยอัตโนมัติ ข้อเสนอใช้วิธีแบ่ง block ของ v3 เป็นจุดเริ่มต้น:

- Block ยาวได้ถึง **22 วันทำการ** และ block ท้าย fold รับเศษ เป็นค่าร่างรอตรวจเทียบ
  จำนวนวัน prediction จริงใน deployment window ตาม calendar ที่อนุมัติ
- Fit model และ learned preprocessing ใหม่จาก training pool ที่อนุญาตก่อนแต่ละ block
  แล้วใช้ artifact ชุดเดิมตลอด block โดยไม่มีการเรียนรู้จาก labels ภายใน block
- Training pool ขยายได้ใน block ถัดไป โดยรับเฉพาะ labels ที่พร้อมใช้ตาม fit-as-of;
  OOF predictions ที่สร้างไปแล้วคงเดิม ไม่แก้ย้อนหลัง
- จับคู่ **สองเรื่องแยกกัน:** ระยะเวลาที่ freeze โมเดล และช่องว่างระหว่าง training label
  สุดท้ายกับ prediction แรก การ freeze หนึ่งเดือนไม่ได้กำหนดช่องว่างนี้เอง

**S06 — Fit-as-of และ gap (APPROVED):** fit ให้ชิดที่สุด ไม่เผื่อ operational lead time
Deployment fit ใช้ label ถึง **วันทำการสุดท้ายก่อนวันแรกของ deployment window** ลบ label
availability lag `label_lag` (ของ SETSMART; วัดค่าใน M1) เดียวกันนี้ใช้กับทุก fit block ใน dev
validation: training pool ของ block ที่เริ่มวัน `s` = labels ถึงวันทำการสุดท้ายก่อน `s` ลบ `label_lag`
ไม่มีพารามิเตอร์ embargo แยกต่างหาก เพราะ target เป็น horizon วันเดียวและ label ไม่ทับกันระหว่างแถว
purge ที่ต้องมีคือ `label_lag` เท่านั้น (เกิน `label_lag` ถือว่า gap/purge = 0)

ค่า embargo **22 วัน** ของ v3 **ไม่ใช้ต่อใน v4** เพราะเป็นการนับ freeze duration ซ้ำเป็น gap
(รวมแล้วจะกลาย staleness ~44 วันซึ่งไม่ตรงกับ deploy ที่ต้องจำลอง) 22 วันของ v3 คงเหลือไว้เป็น
ค่าอ้างอิงประวัติเท่านั้น ไม่ใช่ candidate สำหรับพารามิเตอร์ใดใน v4

**ยังต้องปิดก่อน M2:**

- ค่า `label_lag` — วัด lag จริงของ SETSMART ใน M1; เป็นรายการเดียวกับ label availability
  rule ใน §2.2 จึงต้องปิดพร้อม D01 ไม่ใช่ตัดสินแยก
- Calendar วันหยุดไทยของ deployment window และ block lengths — ข้อเสนอ 22 วันทำการยืมจาก v3
  ยาวเกิน 26 ก.ย.–25 ต.ค. 2026 ซึ่งเหลือ ~18 วันทำการหลังหักวันหยุด ต้อง pin ตาม calendar จริง
- Training end/as-of ต่อ block, minimum coverage, warm-up และ inner split sizes

ไม่มีการเปิด S2 เพื่อหาค่าที่เหมาะสม

### 4.3 Inner tuning และ preprocessing scope

ถ้า spec มี tuning ให้แบ่ง inner chronological folds จาก training pool ของ fit block เท่านั้น
เลือก hyperparameters ด้วย inner validation แล้ว refit บน training pool ของ block ที่อนุญาต
ทุก scaler/imputer/selector และ tail representative ที่เรียนรู้ต้อง fit ใหม่ตามขอบเขตนั้น
Outer validation ไม่มีสิทธิ์เลือก epochs, early stopping หรือค่าของ inner search ใน run เดียวกัน

M2 อาจใช้ parameters ที่ลงทะเบียนคงที่ก่อนเพื่อไม่ต้องมี search;
หากเลือกเส้นทางนี้ต้องระบุใน D07 ไม่ทำ inner tuning แบบซ่อนอยู่ใน estimator

### 4.4 Read boundary, EDA และการเทียบ timeframe

- Loader ต้องรับ source/symbol/date bounds แบบบังคับ และกรองก่อน materialize ข้อมูลออกมาใช้
  ไม่โหลดไฟล์ทั้งหมดแล้วค่อยกรองใน pandas; วิธี implementation ต้องตรวจว่าไม่เผยแถวที่ห้ามอ่าน
- การผ่าน date-zone gate ยังไม่แทน as-of gate: feature ของวัน $t$ ใช้เฉพาะข้อมูลถึง cutoff
  ส่วน label วัน $t$ ให้เฉพาะ target/evaluation stage ที่มีสิทธิ์เท่านั้น
- Quality audit ของ S1 ต้องจำกัด checks ตาม D02 ไม่แอบคำนวณ residual/target correlations
  ข้อเสนอ EDA เพื่อสร้าง feature/support ให้เริ่มจาก training ของ fit block แรกใน F1; ขอบเขตสุดท้ายอยู่ใน D05
- เปรียบเทียบ resolution บนวัน/cutoff/label ชุดเดียวกัน พร้อมรายงาน coverage ของแต่ละ spec
  การเลือก common evaluation population ต้องลงทะเบียนก่อนเห็นคะแนน ไม่เลือกเฉพาะวันที่โมเดลหนึ่งทำได้ดี
- Date exclusions จาก M1 ต้องมี reason ledger และอนุมัติก่อนใช้ผล M2
  หาก coverage ไม่พอ ให้หยุดเสนอปรับ development schedule; ห้ามดึง final test มาชดเชย

### 4.5 Prior visibility และข้อจำกัดของผล

S1 เป็นช่วง development ที่เคยใช้เลือกแบบใน v3 จึงไม่อ้างว่าเป็นข้อมูลใหม่ที่ไม่เคยเห็น
การเปลี่ยน resolution ไม่ลบประวัตินี้ ผล validation ของ v4 ใช้พัฒนา/จัดอันดับ candidate
และต้องเปิดเผยทั้งการใช้ S1 ในอดีตกับการใช้ผล M2/M4 ตัดสินใจในเวอร์ชันนี้
ไม่มีขั้นยืนยันบน untouched test ใน v4 และไม่เปรียบเทียบกับผล v3 ที่ถูก embargo เพื่อเลือกแบบ

### 4.6 จุดที่ให้เจ้าของปรับ scope ก่อนอนุมัติ D03

ยืนยัน/แก้ (1) boundaries ใน §4.1 และ (2) fold/block schedule
ขอบเขต training history ปิดแล้วตาม S07 (ทดลองทั้ง `A1_S1` และ `A2_S0S1`)
เหลือให้ตัดสินว่าจะเพิ่ม arm ที่สาม `A3_S1_SILVER` เพื่อแยก label-source effect หรือไม่
การไม่ refit ภายใน deployment window ยืนยันแล้วตาม S05 และวันที่ training label สุดท้าย
สำหรับแผน deploy ยืนยันแล้วตาม S06 (fit ชิดสุด ลบ `label_lag`); เหลือเพียงการวัด `label_lag` และ pin
block length ตาม calendar จริงใน M1
จากนั้น pin inner splits/availability/coverage และ read checks ก่อนอนุญาตงานที่พึ่งรายละเอียดเหล่านี้
การอนุมัติ zone boundary อย่างเดียวไม่อนุมัติ EDA ทุกชนิดหรือปิด gate M0 ทั้งหมด

<a id="p5"></a>

## 5. Preprocessing และ normalization

แยกการจัด schema/timezone/หน่วยให้เป็นมาตรฐานใน M1 (§3) ออกจาก learned preprocessing
ใน pipeline M2; scaler/imputer/selector ต้อง fit เฉพาะ training partition ตามกฎ repository
กฎนี้ครอบคลุม training ของ inner fold ด้วย ไม่ใช่ fit ครั้งเดียวก่อนแบ่ง folds

**ต้องตัดสิน (D04):** Transform ที่ใช้จริง, ลำดับ, fit scope, missing/outlier behavior,
ค่าคงที่ที่เลือกไว้ล่วงหน้า, target inverse transform และ metadata ที่ต้องบันทึกต่อ fit

**ผลส่งมอบก่อน M2:** Preprocessing specification ของ baseline/candidate ขั้นต้น
การเปรียบเทียบ scaler หลายแบบภายหลังต้องลงทะเบียนใน §6/§8

<a id="p6"></a>

## 6. EDA และ hypothesis workflow

**ต้องตัดสิน (D05):**

- Allowed questions, columns, zones และ outputs แยก data-quality audit จาก signal/model EDA
- วิธีนำข้อค้นพบมาสร้าง hypothesis โดยระบุว่าเห็นข้อมูลหรือผลใดไปก่อนแล้ว
- ลำดับ register → approve → run → record → decide และวิธีแก้สมมติฐาน/เกณฑ์หลังเห็นผล development
- การบันทึก validation access, failed/invalid/negative trials และการแยก exploration จากการทดสอบที่ลงทะเบียน

**ทะเบียนขั้นต่ำที่เสนอ:** ID, rationale, prior visibility, change, comparator, data/folds,
metrics, acceptance rule, trial budget, approval revision, run references และ verdict

**ผลส่งมอบ:** ขอบเขต EDA และกฎการเปลี่ยนแผนก่อนสำรวจ; ชุด hypothesis ที่อนุมัติก่อน M4
ผล M2 ถือเป็นผล development ที่เห็นแล้วเมื่อใช้ตั้งสมมติฐาน M3

<a id="p7"></a>

## 7. Feature contract

**ต้องตัดสิน (D06):** Feature ขั้นต้นของ M2 และรายละเอียดเฉพาะ features ที่อนุมัติใช้จริง
ให้เก็บแนวคิดที่ยังไม่เลือกไว้ใน backlog ไม่ต้องเขียนสูตรครบทุกแนวคิดก่อน data audit

**Peer symbols ที่ใช้เป็น feature ได้:** ทำนายเฉพาะ KBANK/ADVANC ตาม §2.2 ส่วนอีกห้าตัว
เข้ามาเป็น input เท่านั้น Intraday coverage ต่างกันมากต่อ symbol จึงห้ามสมมติว่าทุกตัวมีข้อมูลตลอด zone

| Symbol | Intraday เริ่ม | ครอบคลุม S0 (`2017-04`–`2020-12`) |
|---|---|---|
| BBL | `2017-01-30` | ครบ |
| KBANK | `2017-04-07` | ครบ |
| ADVANC | `2017-04-12` | ครบ |
| KTB | `2017-10-18` | ขาดครึ่งปีแรก |
| TTB | `2021-05-12` | ไม่มี |
| SCB | `2022-04-27` | ไม่มี |
| TRUE | `2023-03-03` | ไม่มี |

Peer daily fields จาก `data_setsmart_reference/` เริ่ม `2021-09-06` จึงไม่ครอบคลุม S0 เลย
ถ้า feature family ใดต้องใช้ daily peer fields family นั้นใช้ใน arm `A2_S0S1` ไม่ได้

**S08 — Peer set (APPROVED):** ตรึงเป็น `ADVANC`, `BBL`, `KBANK`, `KTB` เท่ากันทุก arm
เพื่อไม่ให้ arm ต่างกันสองเรื่องพร้อมกัน ผลคือ S0 เริ่ม `2017-10-18` ตาม KTB (§4.1)
`TTB`, `SCB`, `TRUE` ไม่อยู่ใน feature set ของการเทียบ history; การเพิ่มสามตัวนี้เป็น
สมมติฐานแยกที่รันบน S1 เท่านั้น และต้องลงทะเบียนก่อนรันตาม §6

**Registry fields ที่เสนอ:** Feature ID/family, rationale, formula, source columns,
lookback, หน่วยเวลา (bars/minutes/trading days), latest allowed input, peer alignment,
warm-up/missing policy, learned fit scope และ feature-set membership/budget

**ผลส่งมอบก่อนใช้ feature:** สูตรและ boundary examples พร้อม rule IDs ที่ implementation ตรวจได้
เมื่อเปลี่ยน resolution ต้องระบุว่า lookback คงระยะเวลาหรือจำนวนแท่ง เพื่อไม่เปลี่ยนสองเรื่องโดยไม่บันทึก

<a id="p8"></a>

## 8. Baseline, models และงบทดลอง

**ต้องตัดสิน (D07):**

- M2 baseline และโมเดลง่ายหนึ่งตัว พร้อม resolution, feature set และ parameters
- Candidate families ของ M4 รวม ANN ตาม requirement; framework ต้องได้รับอนุมัติตามกฎ repository
- Inner search space, seeds/ensembles, stopping/early-stopping data และ compute budget
- หน่วยนับ specs/fits/validation accesses, การนับ reruns/invalid runs และ stopping rule

**ผลส่งมอบ:** M2 spec ก่อนรัน baseline; candidate registry ของแต่ละชุดก่อนรัน M4
ไม่ยก config ladder, seed count หรืองบจาก v3/roadmap มาเป็นค่าที่อนุมัติแล้ว

<a id="p9"></a>

## 9. Evaluation และ selection

**ต้องตัดสิน (D08):** Metric หลัก/รอง, baseline-relative skill, precision ที่ใช้ scoring,
OOF aggregation, common-day comparisons, eligibility/fallback rows และ slices ที่จำเป็น
รวมถึงเกณฑ์ผ่าน, ranking/tie-break, กรณีไม่มี candidate ผ่าน และวิธีรายงานความไม่แน่นอน

**ผลส่งมอบก่อนเห็นผลที่ใช้ตัดสิน:** กฎเลือก candidate รายหุ้นที่ตรวจด้วยโค้ดได้
การเทียบ resolution กับการเทียบ cutoff เป็นคนละคำถาม ต้องระบุ comparator ให้ชัด
ผลจาก validation ที่ใช้เลือกแบบต้องรายงานข้อจำกัดจากการคัดเลือก และไม่อ้างเป็นผล final test

<a id="p10"></a>

## 10. Integrity, freeze และรายงาน

**ต้องตัดสิน (D09):**

- Blocking checks: bounded read, as-of features/labels, fold fit scope, target isolation,
  baseline/score alignment และ deterministic replay
- Negative controls ที่เหมาะกับ pipeline เช่น forbidden-input fixtures และ future perturbation;
  กำหนด inputs, cadence และ pass criteria โดยใช้ synthetic/allowed data ตาม §4
- Incident/invalid-run disposition, rerun lineage, numerical tolerances และ artifact identity
- Freeze contents และ report checklist ที่ trace กลับถึง config, data/code revision และผล checks ได้

**ผลส่งมอบ:** Checks ของ M1/M2 ต้องพร้อมก่อนใช้ผลนั้น; freeze/report contract พร้อมก่อน M5
รายงานสุดท้ายรวมผล validation, baseline, trials/ข้อยกเว้น, data limitations และวิธีทำซ้ำ
หลักฐานว่า final test ยังปิดให้มาจาก access controls/logs ไม่ใช่การเปิด test เพื่อตรวจยืนยัน

## ลำดับเติมรายละเอียดและอนุมัติ

| ช่วงเขียน | เนื้อหาที่ต้องปิดก่อนเริ่มงานที่เกี่ยวข้อง |
|---|---|
| รอบถัดไป | D01 prediction contract และ D03 read boundaries ก่อน แล้ว D02 quality rules |
| ก่อนปิด M0 / เริ่ม M1 | ข้อตัดสินใจตาม gate M0 ใน MILESTONES รวมขอบเขต M1/M2; ไม่มี pending ที่ขวางงาน |
| ก่อนรัน M2 | Preprocessing, folds, feature/baseline spec, metrics และ integrity checks ที่อนุมัติแล้ว |
| ก่อน EDA / M4 | EDA permissions และ hypothesis/candidate registry ตามกติกา M0 |
| ก่อน M5 | Selection/freeze/report evidence ครบ; ไม่เพิ่ม final-test stage |

## Method references — เปิดเฉพาะส่วนที่กำลังออกแบบ

- §2: [v3 prediction specification](../versions3/docs/02_prediction_spec_task3_v3.md)
- §3/§5/§8–§10: [v3 development protocol](../versions3/docs/03_protocol_task3_v3.md)
- §4: [v3 walk-forward specification](../versions3/docs/03b_walkforward_task3_v3.md)
- §7: [v3 feature registry](../versions3/docs/03a_feature_registry_task3_v3.md)

อ้างอิงเพื่อพิจารณาวิธีการเท่านั้น ไม่รับช่วงการอนุมัติ ข้อสั่งรัน หรือค่าพารามิเตอร์ของ v3
