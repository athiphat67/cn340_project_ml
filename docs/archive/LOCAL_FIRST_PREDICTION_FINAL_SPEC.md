# Local-First Prediction — Final Spec, Gap Analysis และ Implementation Plan

> Current P0–P5 acceptance: [11 November audit](LOCAL_FIRST_ACCEPTANCE_2026_11_11.md). Candidate deadlines classify actual times; late Predict/Save/selection remain allowed. S50 acceptance AC07 is obsolete for the active Task 3 bundle.


วันที่: 10 พฤศจิกายน 2026 · ทุกเวลาที่แสดงแก่ผู้ใช้เป็น Asia/Bangkok (ICT)

Policy amendment วันที่ 13 พฤศจิกายน 2026 (ทีมอนุมัติ): อนุญาตการประเมิน baseline ย้อนหลัง
เมื่อสร้างและตรวจหลักฐาน point-in-time แยกจาก prediction เดิมตามข้อ 7.4

Policy amendment วันที่ 14 พฤศจิกายน 2026 (ผู้ใช้อนุมัติ): evaluator ย้อนหลังใช้ราคาที่ตรงกับ
จุดเวลาใน SET session ได้ แม้ดึงราคานั้นเข้าระบบหลังวันทำนาย โดยเก็บเวลา receipt จริงและติดป้าย
`retrospective`; กติกานี้ใช้กับการวัดผลเท่านั้น ไม่เปลี่ยน cutoff หรือข้อมูลที่โมเดลใช้ทำนาย

สถานะ: **Local Fetch → Predict → Save → Candidate ทำงานในเครื่อง / S50 ไม่จำเป็นสำหรับ active bundle / XD scoped acceptance ปิดสำหรับช่วงโปรเจกต์ 9–13 พ.ย. ตามหลักฐานที่รับจริง**

เอกสารนี้เป็นข้อกำหนดรวมสำหรับงาน Local-First รอบถัดไป ครอบคลุม Task 2/3, ADVANC/KBANK และรอบ Morning/Afternoon ใช้ข้อตกลงใน session นี้เป็นฐาน ไม่เปิดคำถาม policy เดิมซ้ำ สิ่งที่เป็นข้อเสนอทางเทคนิคระบุไว้ชัด และต้องตรวจ implementation กับหลักฐานจริงก่อนประกาศว่างานเสร็จ

ข้อกำหนดนี้อธิบายพฤติกรรมปลายทางที่อนุมัติ ไม่ได้หมายความว่า config, Python, SQL หรือ Supabase ปัจจุบันทำงานตามนี้แล้ว เอกสาร handoff เก่าเป็นหลักฐานตามเวลาที่บันทึก ไม่ใช่ผลตรวจ runtime ปัจจุบัน ส่วน model weights, feature formulas, preprocessing, target definitions และผล prediction เดิมยังต้องรักษาไว้

## 1. เป้าหมาย ขอบเขต และเกณฑ์จบ

ผู้ใช้หนึ่งคนเปิด backend บนเครื่องเฉพาะเวลาต้องการ predict ไม่สมมติว่ามี collector หรือ scheduler เปิดตลอดวัน เส้นทางหลักคือ:

**Local Prediction → บันทึกผลจริง → Candidate Selection → Supabase Sync → Actual → Metrics**

การทดสอบย้อนหลังและการทดลองนอกเวลาต้องใช้เส้นทางเดียวกันได้ พร้อมบันทึกวันเป้าหมายและเวลารันจริงอย่างถูกต้อง ปัญหาของ source, model หรือ sync หนึ่งส่วนไม่ทำให้ผลที่ใช้ได้ของส่วนอื่นหาย

งานรอบแรกเสร็จเมื่อเปิดระบบแล้ว fetch/rerun, เห็นครบสี่ช่อง, อ่านผลที่บันทึกกลับได้หลัง restart, เลือก/เปลี่ยน candidate, sync ซ้ำโดยไม่สร้างข้อมูลซ้ำ, ตามเก็บ actual และดูผลประเมินที่จับคู่ถูกต้องได้ หลักฐานต้องมาจากเส้นทางใช้งานจริงประกอบ regression ไม่ใช้จำนวน tests แทนการตรวจรับ

### ต้องทำใน release นี้

- Local script และ dashboard ใช้ project logic ชุดเดียวกัน ทุก round แสดงสี่ช่องเสมอ
- เก็บผลและเหตุผลที่รันไม่ได้อัตโนมัติ แยกการบันทึกออกจากการเลือก candidate
- เก็บ local ก่อน แล้ว sync Supabase ภายหลังได้ ทั้งผลปกติ ผลทดลอง และ replay โดยคงประเภทและเวลาเดิม
- ใช้ source ที่ทีมยอมรับตามหน้าที่ของมันโดยไม่ลดสถานะจากชื่อ provider อย่างเดียว
- เชื่อม S50 ที่มีหลักฐานเดิม, จัดการ XD, ตรวจ Nikkei/HSI ตามการรับข้อมูลจริง
- มี actual เบื้องต้นและ final ที่ระบุแหล่งชัด รวมทั้ง metric ตาม candidate และ input path
- หน้าหลักเรียบง่าย รายละเอียดเทคนิคเปิดดูได้ และแยก Legacy UI ออกจากทางหลัก

### รอได้

- Cloud deployment, continuous collection และ realtime unattended operation
- กราฟแท่งเทียนเต็มรูปแบบทุกหน้า; เมื่อทำให้ใช้ fetcher/storage เดียวกัน พร้อมเวลาแท่งล่าสุดและเวลา refresh แยกกัน
- Training/tuning โมเดลใหม่, ensemble ใหม่, framework ใหม่ และการขยาย symbol/task
- ลบ legacy code จำนวนมากหรือปรับ architecture ทั้ง repo

## 2. Decisions ที่ล็อกแล้ว

| ID | ข้อตกลง |
|---|---|
| D01 | ทุก Predict ของ round เดียวคืน Task 2 ADVANC/KBANK และ Task 3 ADVANC/KBANK ครบสี่ช่อง แต่ละช่องมีผลจริงหรือเหตุผลสั้น ๆ ไม่มีการสร้างตัวเลขให้ครบจำนวน |
| D02 | ผู้ใช้ทดลองก่อนข้อมูลครบได้ หากโมเดล/วิธีที่อนุมัติรองรับ; หากคำนวณไม่ได้ให้เก็บ attempt และแสดงเหตุผล ไม่หยุดช่องอื่น |
| D03 | รันสำเร็จแล้วบันทึก local อัตโนมัติ ไม่รอกดเลือก candidate; local และ Supabase เก็บ record ที่อ้าง identity เดียวกัน |
| D04 | ผู้ใช้เลือก candidate เอง หนึ่งผลต่อวัน × รอบ × หุ้น × task ไม่มีการเลือกผลแรกหรือผลล่าสุดให้อัตโนมัติ |
| D05 | เลือกครั้งแรกและเปลี่ยน candidate มี popup ยืนยัน แสดงผลเดิม/ใหม่ รายการประจำรอบใช้ ID เดิม แต่เก็บ selection event ใหม่ทุกครั้ง; Candidate time อ้าง output time ของ attempt และแยกจากเวลาบันทึกจริง |
| D06 | เปลี่ยน candidate คือเลือก attempt อื่น ไม่แก้ตัวเลข output ของโมเดลด้วยมือ |
| D07 | Candidate ใช้เวลาที่ prediction output เกิด (`candidate_at`); การบันทึก/เลือกลงฐานข้อมูลเก็บ `recorded_at` จริงแยกกัน Metrics จัด timing cohort ตาม `candidate_at` และยังแสดง `recorded_at` เพื่อให้เห็นว่าเลือกเข้าระบบเมื่อใด |
| D08 | ยอมรับ model fallback ที่ bundle รองรับ ระบุ actual model ที่รันและ input path ไม่ตีความว่าทั้ง run ล้มเหลว |
| D09 | ศูนย์จากวันหยุดตลาดที่ยืนยันแล้ว แยกจากศูนย์ที่ใช้ทดแทนข้อมูลยังไม่มา ผลทดลองที่ใช้ค่าทดแทนต้องไม่กลายเป็นผล input ครบโดยเงียบ ๆ |
| D10 | Market, provider, fetch, inference/output, local-save, candidate recording และ sync เป็นเวลาคนละเหตุการณ์; `candidate_at` คือ output time พร้อม source ส่วน `recorded_at` คือเวลาบันทึก Candidate จริง ห้ามใช้แทนกัน |
| D11 | Deadline ส่งผลเริ่มต้น: Morning ก่อน 09:30, Afternoon ก่อน 13:00 ICT ใช้จัดประเภทเวลาส่ง/เลือกเท่านั้น ไม่ใช่เวลาบังคับ Fetch/Predict และไม่ปิดการรันย้อนหลัง |
| D12 | ผู้ใช้ Fetch/Predict ได้ทุกเวลา ไม่ต้องรอ inference start 09:22/12:52 หรือ input ครบ; readiness แนะนำ input ที่ควรรอ และแต่ละ slot ใช้ fallback ที่ model contract รองรับได้โดยไม่บล็อก slot อื่น |
| D16 | เก็บ execution/as-of time จริงของแต่ละ run; snapshot ใช้เฉพาะข้อมูลที่สังเกตและรับเข้ามาไม่เกิน as-of และไม่เกินขอบเขตข้อมูลสูงสุดที่ model contract กำหนด การรันซ้ำ/ย้อนหลังเก็บเป็น record ใหม่ และห้ามใช้ข้อมูลที่ยังไม่รู้ ณ decision time |
| D17 | Readiness เป็นคำแนะนำ ไม่ใช่ global gate: กด Predict ได้ทุกเวลาและแม้ input ไม่ครบ โดยระบบลองครบ 4 slots; แต่ละ slot บันทึกผลจากเส้นทางที่ model contract รองรับ หรือบันทึกเหตุผลเมื่อคำนวณไม่ได้ ข้อมูลที่ขาดแสดงเป็น input ที่ควรรอได้เมื่อมีเหตุผลรองรับ แต่ไม่อ้างเวลา provider ถ้าไม่มีหลักฐาน และไม่เปลี่ยน feature cutoff/นำข้อมูลอนาคตเข้าโมเดล |
| D13 | ทุก Fetch ใหม่และ Run ใหม่มี identity ใหม่; retry ของคำขอเดิมใช้ identity เดิมและไม่เพิ่มผลซ้ำ ผล/snapshot เดิมไม่ถูกแก้ |
| D14 | ใช้ MT5 ประเมินเบื้องต้นได้ และตามเก็บ official SET close สำหรับ final afternoon เมื่อเปิด backend ครั้งถัดไป ไม่ให้การรอ SET หยุด prediction |
| D15 | แสดงผลรายครั้งและ metric ที่คำนวณได้แม้มีตัวอย่างน้อย พร้อม N และข้อจำกัด ไม่ใช้เกณฑ์ 30 วันซ่อนค่าที่นิยามได้ |

## 3. Model Contracts และข้อจำกัดที่ต้องรักษา

### 3.1 Target เดิม

อ้างอิง [contract ปัจจุบัน](../LIVE_PREDICTION_CONTRACT.md) และ [target config](../../configs/prediction_rounds.json) ความหมายและ target ID ต่อไปนี้ไม่เปลี่ยน:

| Task / รอบ | Target ID | Actual และ reference |
|---|---|---|
| Task 2 Morning | task2-morning-open-to-morning-close-v1 | Up เมื่อ close ของ M1 ที่จบ 12:30 มากกว่า open ของ M1 ที่เริ่ม 10:00; เท่ากันเป็น Not Up |
| Task 2 Afternoon | task2-afternoon-open-to-official-close-v1 | Up เมื่อ official SET close รวม auction มากกว่า open ของแท่ง M1 แรกที่สังเกตได้ตั้งแต่ 13:55 และก่อน 16:30 |
| Task 3 Morning | task3-morning-close-1230-thb-v1 | ราคาปิดภาคเช้าตามหลักฐาน terminal-session ณ 12:30 หน่วย raw THB |
| Task 3 Afternoon | task3-official-daily-close-thb-v1 | official SET close วันเป้าหมายรวม closing auction หน่วย raw THB |

ราคาเปิดเป็น actual/reference ที่ทราบหลังการทำนายได้ ไม่ใช่ feature ที่อนุญาตให้ใส่ก่อน cutoff ของ prediction ห้ามใช้ราคาปิด 16:30, MT5 D1 หรือ settlement แทน official SET close แล้วคงชื่อ target เดิม

### 3.2 Model และเส้นทางที่มีอยู่จริง

| Task / รอบ | Release ที่ registry pin | สิ่งที่ต้องรักษา |
|---|---|---|
| Task 2 Morning | task2-signed-stft-shadow-v1 | registry ปัจจุบันเรียก bundled session_cnn/predict_live; เก็บชื่อ legacy release เดิม พร้อมเพิ่มตัวตน weights/implementation จริง ไม่อนุมาน algorithm จากชื่อ release |
| Task 2 Afternoon | task2-final-afternoon-advanc-v37-kbank-v40-v1.0.1 | ใช้ feature builder, mask, threshold และ V37/V40 weights เดิม |
| Task 3 Morning (ตั้งแต่ 2026-11-11) | task3-v9.2-morning-huber-lite-2026-11-11 | Huber เดิมที่ fit ใหม่โดยตัด `fut_post` (S50) และ `peer_prev` ออก; คง XD, input อื่น, preprocessing, anchor, fallback และ SET tick rounding ตาม bundle |
| Task 3 Afternoon และ prediction เดิม | task3-v9-prereg-2026-11-09 | ใช้ bundle และ preprocessing เดิม รวม clip/scaling, anchor, shrinkage และ SET tick rounding; ห้ามแก้ prediction ที่บันทึกไปแล้ว |

Task 2 Morning ใช้ประวัติ M1 ก่อนวันเป้าหมาย ไม่ต้องรอ Nikkei/HSI ส่วน Task 2 Afternoon ใช้ input ภาคเช้าและ US external ตาม bundle ไม่ใช้ Nikkei/HSI โดยตรง เก็บ gap/fill/mask ที่แต่ละโมเดลรองรับ ไม่เพิ่ม terminal-minute gate หรือ history requirement ร่วมครอบทุกโมเดล

Task 3 ใช้ stock M1/D1 ที่สอดคล้องกันและประวัติอย่างน้อย 21 วันซื้อขายตาม handoff นี่ไม่ใช่ข้อกำหนดให้ S50 หรือ XD ต้องมี 21 วันเท่ากัน

| Task 3 path | เงื่อนไขและ input |
|---|---|
| Morning huber_lite | โมเดลหลักแยกหุ้น ไม่ใช้ `fut_post` (S50) หรือ `peer_prev`; ยังใช้ XD และ external index inputs ตาม manifest. ใช้ fallback `ols_atc` × 0.7 เมื่อ primary inputs ขาด |
| Morning ols_atc | โมเดลสำรองที่ fit แล้ว ใช้ spx, thd, thb, n225, hsi, atc_push; bundle คูณผลใน log-return space ด้วย 0.7 ก่อนแปลงกลับราคา; anchor เช้ายังต้องใช้เงิน XD ของวันเป้าหมาย |
| Afternoon hgb | โมเดล pooled ใช้ feature เอเชียและภาคเช้าตาม manifest |
| Afternoon ols_small | โมเดลสำรองแยกหุ้น ใช้ r_morning, r_last30 และ peer_am สำหรับ KBANK; bundle มี shrinkage 0.5; ไม่ใช้ Nikkei/HSI โดยตรง |

ต้องเก็บ release_id, bundle/weights hash, actual model name, adapter/feature policy version, input path และ output จริงต่อ attempt ไม่เก็บเพียงชื่อ bundle ที่มีหลายโมเดล ขาด S50 ให้ใช้ ols_atc ได้ตาม bundle และแยก metric การย้าย input บางตัวเป็น missing เพื่อเปลี่ยนโมเดลต้องเป็น routing ที่ versioned และทดสอบ parity ไม่ดัดแปลง weights หรือสูตรเงียบ ๆ

ไม่มีหลักฐานใน audit นี้ว่าเพิ่ม S50 แล้วคะแนนจะดีขึ้นอย่างมีนัยสำคัญ การเปรียบเทียบต้องทำบน validation หรือ prospective cohort ที่กำหนดไว้และใช้วันเดียวกัน ไม่ใช้ผล test เพื่อปรับ design

## 4. Data Provenance และนโยบายข้อมูล

### 4.1 Source role ไม่ใช่ data quality

| การใช้งาน | แหล่งที่ยอมรับ / ความหมาย |
|---|---|
| หุ้นไทยและ peers สำหรับ input | Pi MT5 ตาม symbol/interval/หน่วยที่ source policy ของ release อนุมัติ |
| Daily ที่ derive จาก M1 | MT5 M1 ที่ผ่านการตรวจตาม handoff; เก็บ lineage และ source identity ของการ derive |
| External input | Yahoo ผ่าน yfinance ตาม ticker/field/session ที่ใช้ ไม่รวม Yahoo หุ้นไทยทุก interval โดยอัตโนมัติ |
| S50 input | MT5 สัญญาที่ระบุชัด หลังตรวจ contract mapping, timezone และ endpoints ให้ตรง feature ที่ฝึก |
| XD | SET calendar / rights-benefits และประกาศบริษัทที่มีวัน XD จำนวนเงิน และเวลาประกาศ |
| Morning actual / reference | MT5 terminal-session ที่ตรง target; แยก provisional จาก final ตามหลักฐานที่ตรวจได้ |
| Afternoon actual | MT5 สำหรับผลเบื้องต้น; official SET historical-trading close สำหรับ final |

source ที่อนุมัติไม่ถูกติด DEGRADED เพราะเป็น demo, Yahoo หรือ derived อย่างเดียว แต่แหล่งที่ยอมรับยังมีข้อมูลขาด/เก่า/ผิดได้ในบาง fetch ต้องวัดคุณสมบัติของ batch และ model input นั้นจริง ไม่เปลี่ยนแหล่งใดให้เป็น official exchange evidence เกินขอบเขตที่ยืนยัน

สำหรับ snapshot ใหม่ที่ผ่านข้อกำหนดของเส้นทาง ให้แสดง “พร้อม” แม้ใช้ gap policy ที่โมเดลรองรับ ข้อความอื่นต้องระบุสาเหตุ เช่น “รอราคาเปิด HSI”, “ขาดประวัติ 3 วัน”, “ใช้ค่าทดแทน HSI” หรือ “ใช้โมเดล ols_atc” แยกจาก “บันทึกแล้ว / รอส่ง Supabase” ห้ามใช้คำเตือนหนึ่งคำควบทั้ง source, model routing, freshness และ delivery

เก็บ raw quality เดิมไว้ ไม่ rewrite ข้อมูลเก่าเพื่อเปลี่ยนป้าย ให้การประเมินคุณภาพตาม policy ใหม่เป็น record ที่อ้าง raw/snapshot และ policy version เดิมได้ ส่วน official LIVE eligibility ของ legacy ไม่ถูกเปิดด้วยการเปลี่ยนป้าย UI

### 4.2 ข้อมูลและเวลาในทุก fetch/snapshot

- fetch_id/request_id, source, provider symbol, canonical symbol, interval, market/session, price basis, currency และหน่วย volume
- event_start/event_end พร้อม timestamp convention และ timezone evidence
- provider timestamp/published_at เฉพาะที่ provider ให้หลักฐานจริง; ไม่สร้างจากเวลาเปิดตลาด
- fetch_started_at, received_at, ingested_at, source hash/revision และ validation outcome
- snapshot_id/hash และ row revisions ที่ใช้จริง; เลือก revision หลังกรอง receipt/ingestion cutoff
- observed/imputed rows พร้อมวิธี fill ที่อนุมัติ; ไม่แก้ raw และไม่ถือ imputed เป็น observed actual

Daily input ที่ต้องการ open วันนี้ ให้รับรอง field open ตามเวลาของมัน ไม่ถือว่า high/low/close ทั้งวัน final แล้วเพราะแถวนั้นมี open ห้ามส่ง field อื่นที่ยังไม่พร้อมเข้า feature โดยอาศัย timestamp ของ open

ทุก fetch ใหม่มีประวัติใหม่ แม้ค่าราคาเหมือนเดิม เก็บ content ที่เหมือนกันร่วมกันได้ แต่ fetch event และ receipt แยกกัน Retry คำขอเดิมไม่ต้องสร้าง fetch ใหม่ หาก provider แก้ราคาให้ append revision โดยผลเก่ายังอ้าง revision เดิม

### 4.3 S50: ทางเชื่อมที่ต้องทำ ไม่เริ่มค้นจากศูนย์

พบ [แพ็กเกจข้อมูลเดิม](../../outputs/s50_future_m1_delivery_20261019/manifest.json) และ [รายงานวิธีจัดข้อมูล](../../outputs/s50_future_m1_delivery_20261019/REPORT.md): S50Z26/S50H27/S50M27 รวม 72,121 แถว แยกสัญญา ไม่ใช่ continuous series สิ้นสุด 2026-09-04 มีแท่งเริ่ม 16:54 และ raw checksums ตรงทั้งสามไฟล์ นอกจากนี้มี [S50F27 M30 export](../../data/raw/mt5_batch_e/f20ffe8c70788b5bb87c2f50e9c06b50958ff952e692ff13ddc0563e16dc65f2/S50F27_M30_202610291000_202611061630.csv) 64 แถว (2026-10-29–2026-11-06) และมี live Pi probe ที่เก็บ S50F27 M1/M30 เพิ่มเติม จุดเริ่มต้นสำหรับ mapping จึงมีทั้ง Z26/H27/F27/M27 อยู่แล้ว ไม่ต้องค้น provider หรือชุดสัญญาใหม่

feature fut_post ใช้ log(fut_1655 / fut_1645) ของวันซื้อขายก่อนหน้า ไม่ใช่การรอราคาซื้อขายถึง 17:15 เวลา 17:15 เป็น known_at ที่ bundle กำหนด ปกติ TFEX ปิด 16:55 แต่สัญญาที่หมดอายุปิด 16:30 ต้องใช้วันซื้อขายและการ roll ที่ถูกต้อง

การตรวจภายใน Pi feed เพิ่มเติม: ใน live probe ช่วงที่ทับกัน close ของ M30 เท่ากับ close ของ M1 ที่สังเกตล่าสุดในทุกช่วงที่มีข้อมูล: S50IF_CON 184/184, S50Z26 184/184 และ S50F27 83/83. S50IF_CON กับ S50Z26 ยังมีแถว M1 5,000 แถวตรงกันตลอดชุด probe นี้ จึงชี้ว่า Pi continuous alias อ้าง Z26 ในช่วง probe ปัจจุบัน แต่ **ไม่ยืนยัน historical roll dates หรือ parity กับ TradingView S501!** ค่า M30 ที่ export มีขอบเขต :00/:30 จึงยังแทน 16:15/16:45 โดยตรงไม่ได้

ขั้นตอน:

1. ใช้ exports Z26/H27/F27/M27 และ Pi M1/M30 ที่มีแล้วเป็นข้อมูลต้นทาง ไม่เริ่มค้น source ใหม่; เก็บ raw contract, interval, timestamp convention, receipt และ hash แยกกัน
2. ใช้ความตรงกัน M1→M30 ข้างต้นเป็น validation ของ Pi timeframe/close aggregation; สร้าง `fut_1645` จาก close ณ 16:45 และ `fut_1655` จาก close ณ 16:55 ของ contract ที่ active ตาม roll ที่ตรวจได้
3. หา roll convention ของ training input จาก metadata/source artifacts. อย่าอนุมานว่า S50IF_CON เท่ากับ S501! ย้อนหลังจากการที่มันตรง Z26 ในช่วง probe ปัจจุบัน
4. เปรียบเทียบ endpoints และ `log(fut_1655/fut_1645)` รายวันข้ามวันเปลี่ยน contract กับค่า `futures_post_close.parquet`/S501! training reference; ต้องได้ reference series พร้อม timezone, bar convention และ back-adjustment ก่อนกล่าวว่า parity ผ่าน
5. เชื่อมผ่าน input snapshot/adapter แทน futures.csv ว่างหลังผ่าน parity gate; ก่อน gate ให้ fallback `ols_atc` เดินหน้าพร้อมระบุโมเดลที่ใช้

ไม่เพิ่มเงื่อนไขให้ทุกนาทีต้องมี trade โดยไม่มีหลักฐานว่า provider ควรสร้างแท่งในนาทีนั้น กรณีไม่มี endpoint ที่วิธีฝึกรองรับยังใช้ ols_atc ได้ แต่ S50 integration ห้ามปิดงานว่า verified

### 4.4 Nikkei/HSI และการแทนศูนย์

| สถานการณ์ | พฤติกรรมที่กำหนด |
|---|---|
| ตลาดหยุดที่ยืนยันจากปฏิทินตลาดนั้น | ใช้ holiday-zero ตาม bundle พร้อมหลักฐานปฏิทิน |
| ตลาดยังไม่เปิด | ยังไม่มี open วันนี้; ทดลอง flow ได้ แต่ไม่ถือว่าได้ราคาเปิดแล้ว |
| ตลาดเปิดแล้วและยังไม่พบข้อมูล | retry ตามช่วงที่กำหนด แสดงสิ่งที่รอ เก็บ provider/fetch evidence |
| fetch error | แยก error จากวันหยุด ใช้ cache ได้เมื่อยังตรง session/field ที่ต้องการ |
| ใช้ missing-open zero เพื่อทดลอง | บันทึก substituted field/reason และ experimental input path อย่างถาวร |
| ได้ open จริงภายหลัง | snapshot/run ใหม่ ไม่เปลี่ยนผลทดลองเก่าเป็นผล input ครบ |

โค้ดเดิมใช้ศูนย์เมื่อ open ไม่มี ทำให้แยกวันหยุดกับ feed ยังไม่มาไม่ได้ ศูนย์หมายถึงผลตอบแทนเป็นศูนย์เทียบราคาฐาน ไม่ใช่ missing value ที่โมเดลจะมองข้าม Morning ols_atc ยังต้องใช้ n225/hsi; หากส่ง None เข้า predictor โดยตรงจะรันไม่ได้

ผลทดลองด้วยค่าทดแทนยังเก็บ เลือกเป็น experimental candidate และคำนวณ metric แยกได้ ต้องมีข้อความกำกับตอนเลือก ห้ามแปลงเป็น normal candidate เพียงเพราะ fetch ถัดไปสำเร็จ

หลักฐาน export ของ 2026-11-10 ที่ตรวจ checksum แล้วพบ open Nikkei ตอน 07:41:30 และ HSI ตอน 09:06:33 เป็น “เวลาที่พบใน export” ไม่ใช่เวลาที่ provider เริ่มเผยแพร่ ไม่พบการตรวจต่อเนื่องใกล้ 08:45–09:00 จึงยังไม่รับรอง HSI ก่อน deadline

เวลาเปิดปกติแปลงเป็น ICT คือญี่ปุ่น 07:00 และฮ่องกง 08:30; Yahoo ระบุ quote delay Nikkei 30 นาที และ Hang Seng 15 นาที แต่ไม่ใช่ SLA ของ daily yfinance endpoint ให้ใช้เป็นเวลาประมาณเริ่มตรวจเท่านั้น US input และ FX ต้องจับคู่ session/timezone ของตน รวม DST และวันหยุด ไม่เทียบกับวันที่ไทยอย่างเดียว

การวัด availability ให้เก็บ last-not-seen และ first-seen ระหว่างช่วงที่ backend ตรวจจริง ถ้าเปิด backend ช้าให้ระบุว่าช่วงก่อนเปิดไม่ทราบ การตรวจ provider latency ใช้ช่วงสังเกตหรือ provider evidence ที่มี ไม่อ้าง fetch latency เป็น publication delay ต้องทดสอบเส้นทางดึงจริงก่อนรับรองว่าจะส่งทัน 09:00 ไม่รับประกัน uptime ของ third party

### 4.5 XD เฉพาะวันที่จำเป็น

**11 พ.ย. scoped acceptance: CLOSED** — ภาพ SET X Calendar และ Rights & Benefits ทั้งสองหุ้นเก็บใน [XD Ledger](../XD_LEDGER_VERIFICATION.md) พร้อม URL/hash และ receipt 11 พ.ย. 22:16:39 ICT. หลักฐานยืนยันย้อนหลังว่าช่วง 9–13 พ.ย. ไม่ปรากฏ XD และใช้รองรับ D=0/xd=0 สำหรับ forecast ที่ยังเหลือ 12–13 พ.ย. ได้ตั้งแต่ receipt นี้; ไม่ยกระดับ availability ของ snapshot เก่าก่อนตรวจ. วันซื้อขายก่อนหน้าถูกตรวจ coverage ด้วย และประกาศใหม่ภายหลังต้อง supersede หลักฐาน no-event.

สำหรับ feature ล่าสุดตามโค้ด v9 ตรวจ XD ของวันเป้าหมาย D และวันซื้อขาย SET ก่อนหน้า เพราะมีทั้ง anchor/xd ปัจจุบันและ on_prev; replay หลายวันใช้ union ของวันเหล่านี้ ไม่บังคับตรวจสิบปีเพื่อทำนายหนึ่งวัน

เก็บ symbol, xd_date, dividend_thb, announcement_at, source URL/ID, fetched_at, source hash และ amendments เงินปันผลรวมต้องนับเหตุการณ์จริงครั้งเดียว รวม special dividend เมื่อเป็นสิทธิเดียวกัน ไม่ใส่ซ้ำจากหลายเอกสาร

กรณีไม่พบ XD ต้องยืนยันว่า query/filter/date range ถูกต้องและข้อมูลโหลดครบ แล้วเก็บผลตรวจแบบมีขอบเขต หน้า HTTP 200 หรือ calendar ว่างเฉย ๆ ไม่ใช่หลักฐาน no-event และการตรวจครั้งหลังห้ามกลายเป็นหลักฐาน receipt ของครั้งก่อน

หลักฐานประกาศที่ค้นพบ:

| หุ้น | ประกาศ ICT | วัน XD | บาทต่อหุ้น |
|---|---|---|---:|
| ADVANC | 2026-08-06 12:57 | 2026-08-19 | 8.69 |
| KBANK | 2026-08-27 12:55 | 2026-09-09 | 2.00 |

ดูแหล่งทางการในหัวข้อ 12 ตัวอย่างนี้ยืนยันว่าหา event/announcement time ได้ ไม่ใช่การยืนยัน no-XD สำหรับทุกวันที่จะทำนาย หลักฐานเดิมใน [XD verification](../XD_LEDGER_VERIFICATION.md) ตรวจ 2026-11-10 เวลา 09:47 จึงย้อนอ้างเป็น receipt ก่อน 09:00 ไม่ได้

ผลตรวจหลักฐานเดิมและ Pi MT5/Yahoo read-only probe วันที่ 2026-11-10 สรุปไว้ใน [P1b Source Evidence Review](P1B_SOURCE_EVIDENCE_REVIEW_2026_11_10.md): Pi ส่ง S50 history ได้แล้ว แต่ยังไม่ผ่าน `S501!` roll/endpoint parity; Yahoo first-seen receipts ยืนยันการรับ field ในเครื่องเท่านั้น; XD no-event check มีขอบเขตเฉพาะช่วงวันที่ที่ระบุ เอกสารนี้ไม่เปลี่ยน model contract หรือทำให้ source ที่ยังไม่ผ่าน parity กลายเป็น verified

## 5. Identity, Persistence, Candidate และ Sync

### 5.1 Identity และ immutability

| Record | กติกา |
|---|---|
| Logical slot | วันเป้าหมาย × รอบ × หุ้น × task ภายใต้ target/operational policy ที่ pin แล้ว มี stable slot_id |
| Fetch | คำสั่ง fetch ใหม่มี fetch_id ใหม่; retry ของ request เดิมคืนรายการเดิม |
| Snapshot | immutable selected revisions, event/receipt bounds, input path และ hash |
| Run | การกด Predict หรือ CLI run ใหม่มี run_id ใหม่ แม้ input/output เหมือนเดิม; transport retry ของ run_id เดิมไม่ infer ซ้ำ |
| Attempt | หนึ่งช่องของ run มี attempt_id ของตัวเอง เก็บทั้ง success/failed/missing พร้อมเวลาและ model metadata |
| Candidate selection | append selection event ที่ชี้ attempt_id พร้อม `candidate_at`, time source, `recorded_at` และ predecessor; current pointer เปลี่ยนได้ แต่ output เดิมไม่เปลี่ยน |
| Delivery | envelope/hash/request key เดิมตลอด retry แต่ delivery attempt แต่ละครั้งมีประวัติของตน |
| Outcome / evaluation | append revision และ pin attempt + outcome revision + evaluator version; recompute ไม่แก้คะแนนเก่าทับ |

Snapshot เดิม reuse ได้เมื่อ retry คำขอเดิมเท่านั้น Predict ใหม่ห้ามคืนผลเดิมเพราะมี successful slot อยู่แล้วโดยไม่แจ้ง ผู้ใช้ต้องเห็นว่าเป็น “รันใหม่” หรือ “อ่านผลเดิม”

### 5.2 Local ก่อน

ใช้ PostgreSQL และ named volume เดิมเป็น local history หลัก ต่อเติม workbench_runs/workbench_attempts และ outbox ที่มีอยู่ ไม่สร้าง framework/ฐานข้อมูลชุดใหม่เพียงเพื่อทำ flow นี้

หนึ่ง run ต้องมีหลักฐานเริ่มงานและสี่ attempt ผลแต่ละช่องเก็บทันทีที่เสร็จ ไม่รอช่องช้าสุดและไม่ผูกกับ candidate selection ผลสำเร็จกับรายการ outbox ที่ต้องส่งต้อง commit แบบ atomic หรือมี reconciliation ที่พิสูจน์ได้ว่าผลไม่หาย

ก่อนตอบว่าบันทึกแล้วต้องตรวจ commit/readback หาก PostgreSQL ใช้ไม่ได้ยังคืนผลที่คำนวณได้และ export/retry ได้ แต่แสดง “บันทึกไม่สำเร็จ” ตามจริง ห้ามอ้าง local_saved_at ที่ไม่มี durable record ข้อมูลเก่าที่นำเข้าทีหลังเก็บเวลา/หลักฐานเดิมแบบระบุระดับความเชื่อถือ ไม่สร้างย้อนหลัง

SQLite outbox ของ legacy LIVE คงไว้สำหรับ replay/recovery เดิม แต่ unique pending ต่อ slot และการ reuse successful slot ไม่ใช่ข้อจำกัดของ run ใหม่ใน Local-First ใช้หลัก idempotency เดิมกับ attempt identity ที่เหมาะสม ไม่ให้ claim ของ legacy ปิดกั้นการทดลองรอบใหม่

### 5.3 Candidate

- ปุ่มเลือกใช้เฉพาะผลโมเดลที่มี output จริงและบันทึกอ้างอิงได้ การเลือกไม่ทำ inference หรือ fetch ใหม่
- popup ครั้งแรกระบุวัน/รอบ/หุ้น/task, output, actual model, ข้อมูลทดแทนถ้ามี และการเลือกหลัง deadline ถ้ามี
- popup เปลี่ยนแสดง attempt/output เดิม → ใหม่; confirm แล้ว append event และเปลี่ยน pointer แบบ transaction
- ป้องกันการเปลี่ยนทับจากสอง tab ด้วย expected revision; conflict ให้ reload ไม่เลือกผลอื่นเงียบ ๆ
- ณ deadline ให้จัด output ที่เลือกเป็น Candidate ด้วย `candidate_at` ที่มี source และน้อยกว่า deadline; `recorded_at` ยังคงบอกเวลาที่บันทึกจริง
- ถ้าไม่มีเวลา output ให้ระบุ source ว่าไม่ทราบและไม่อ้าง on-time; หาก import proxy เช่น file mtime ต้องแสดงว่าเป็น proxy ไม่ใช่ timestamp โมเดล
- เปลี่ยนครั้งแรกหรือแก้ภายหลังได้; เวลา Candidate ของ attempt คงเดิม ส่วน `recorded_at` เก็บเวลาที่ append event จริง

### 5.4 Supabase Sync

เก็บทุก run ที่มีผลและสถานะจริง รวม experimental/replay โดยรักษาประเภทเดิม ไม่ต้องแปลงเป็น VERIFIED LIVE เพื่อเก็บเข้า Supabase Sync แยกจากการ submit ให้อาจารย์; sync สำเร็จไม่พิสูจน์การส่งอาจารย์

Reuse workbench delivery/outbox, stable request keys, retry และ exact readback ที่มีอยู่ เพิ่ม additive mirror contract สำหรับ Local-First records โดยไม่บังคับแปลงเป็น legacy canonical LIVE ซึ่งปฏิเสธ replay/late delivery และมีเวลา hard-coded อยู่

แนวทาง implementation ที่เลือก: local/hosted schema ที่เก็บ run/attempt, selection events และ outcome/evaluation revisions ในรูปแบบเดียวกันผ่าน additive migration/RPC; hosted รับ immutable IDs/hash เดิมและ stamp server_received_at เอง ส่วน selection pointer สร้างจาก revision events ที่ตรวจแล้ว

ชื่อ operational policy ใหม่ในแผนนี้คือ cn340-local-first-v1 แยกจาก model release และ target ID เดิม ไม่ rewrite cn340-two-round-v1 ให้เหมือนเคยใช้ deadline ใหม่ และไม่แก้ SQL migration เก่าที่ apply ไปแล้ว

ทดลอง migration/RPC ใน disposable/local database ก่อน Remote migration, grants, first hosted write และ deployment เป็น operational actions ที่ยังไม่ได้รับอนุมัติในรอบเอกสารนี้ ต้องแสดง diff/payload ที่พร้อมตรวจเมื่อถึงขั้นนั้น โดยไม่ถาม policy ธุรกิจเดิมซ้ำ Local flow ต้องเดินต่อได้ระหว่างรอเปิดใช้ hosted contract

## 6. Deadline และเวลารันที่ถูกต้อง

### 6.1 ข้อขัดแย้งที่ audit พบ

| เรื่อง | Runtime / SQL ปัจจุบัน | ข้อตกลง Local-First ใหม่ |
|---|---|---|
| Morning deadline สำหรับส่งผล | ก่อน 09:30 | ก่อน 09:30 |
| Afternoon deadline | ก่อน 13:00 | ก่อน 13:00 |
| Inference start | Canonical LIVE runner ยังใช้ 09:22 / 12:52 และ receipt boundary; Local Preview/Replay รวมถึง LIVE one-click ที่อยู่นอกหน้าต่างจะรันทันทีด้วย input ตาม contract | ไม่บังคับเวลาเริ่มสำหรับ local execution; จัดประเภท ON_TIME, LATE หรือ RETROSPECTIVE ตามเวลารันจริง |
| Late inference | Canonical LIVE submission ไม่รับผลหลัง deadline; Local Preview/Replay เก็บ output จริงพร้อม timing และ eligibility แยกกัน | ห้ามทิ้ง prediction เพียงเพราะส่ง Canonical ไม่ทัน |
| Late sync | dispatcher ปฏิเสธหลัง deadline / ข้ามวัน | ส่ง history ได้ คงเวลารันและ server receipt จริง |

หลักฐานคือ [local-first policy](../../configs/local_first_policy.json), [prediction_rounds.json](../../configs/prediction_rounds.json), [policy loader](../../src/live_fetcher/prediction/prediction_schedule.py), [LIVE runner](../../src/live_fetcher/prediction/prediction_runner.py), [local data dispatcher](../../src/live_fetcher/operations/local_data.py), [one-click workbench](../../src/live_fetcher/operations/workbench.py) และ [migration 013](../../supabase/migrations/013_two_round_contract.sql). Workbench แยก execution จาก submission แล้ว: เมื่อ LIVE one-click อยู่นอกวัน/รอบ/หน้าต่าง canonical จะเรียก Local Preview/Replay และเก็บสถานะว่าไม่ eligible; เมื่ออยู่ในหน้าต่างเดิมจะคง LIVE path เดิม ส่วน Hosted readiness ใช้กำหนดการส่ง ไม่ใช่เงื่อนไขให้ Local prediction เริ่มทำงาน

Deadline เป็น exclusive: 09:30:00 หรือ 13:00:00 ถือว่าไม่ทันส่งผลตามเวลา แต่ไม่ห้าม Fetch, Predict, persist, candidate selection หรือ replay หลังเวลานี้ `configs/local_first_policy.json` ใช้ deadline เพื่อ classification เท่านั้น ส่วน event/receipt cutoff และ maximum feature boundary ที่ model ต้องรักษาเป็นข้อมูล eligibility rules; เวลา inference เป็นเวลาที่ผู้ใช้กดและเก็บจริง ไม่ใช่ scheduled start. การเปลี่ยน deadline เฉพาะวันเป็น policy revision พร้อมผู้เปลี่ยน/เวลา ไม่เปลี่ยนย้อนหลังโดยเงียบ ๆ

### 6.2 เวลาที่ต้องเก็บ

target_trade_date, target_round, requested_as_of, inference_started_at, inference_finished_at, local_saved_at, `candidate_at` (output time และ source), `recorded_at` (เวลาบันทึก Candidate จริง), sync_attempt_at, server_received_at และ deadline/policy ที่ pin ณ run เก็บ UTC ที่ aware timezone และแสดง ICT หาก import หลักฐานที่ไม่มี inference timestamp ให้ระบุ proxy source เช่น `source_file_mtime_proxy`; ห้ามแสดง proxy เป็นเวลาโมเดลที่ยืนยันแล้ว

รันปัจจุบันใช้ receipt และ event ที่มีจริงไม่เกิน requested as-of และไม่เกิน model information boundary; การกดก่อนข้อมูลมาถึงจะใช้ fallback หรือบันทึกเหตุผลขาด input โดยไม่รอเวลาระบบ การรันย้อนหลังใช้ event horizon ของวัน/round ที่เลือก พร้อมบอก receipt จริง; late-download replay เป็น reconstructed replay ไม่ใช่ historical point-in-time evidence

การรัน Task 3 บ่ายก่อนข้อมูลถึง 12:30 เป็น incomplete/experimental path ถ้า bundle รองรับ ไม่อ้างว่าเป็น feature ภาคเช้าครบ ข้อจำกัดเวลาหรือ decision-time ที่อยู่ในโมเดลจริงยังต้องรักษา ส่วนการตรวจ flow นอกขอบเขตแสดงเหตุผลต่อช่องได้ ไม่ใช้กฎของโมเดลหนึ่งบล็อกอีกโมเดล

### 6.3 ตัวอย่างเมื่อ deadline ส่งผล = 09:30 และ target เป็น Morning วันเดียวกัน

| เวลารันเสร็จ / local save | เวลาเลือก | Supabase รับ | ความหมาย |
|---|---|---|---|
| 08:54 / 08:54 | 08:56 | 09:08 | รันและเลือกก่อนกำหนด, sync ภายหลัง; at-deadline candidate ยังมีจริง |
| 08:54 / 08:54 | 09:10 ก่อนทราบ actual | 09:11 | รันก่อนกำหนด, ณ deadline ยัง unselected, flexible metric รวมได้และระบุเลือกภายหลัง |
| 08:54 / 08:54 | หลังเปิดดู actual | ภายหลัง | รันก่อนกำหนดแต่เลือกโดยมีโอกาสรู้ผล; retrospective selection cohort |
| 09:32 / 09:32 | 09:33 | 09:34 | รันหลัง deadline แต่เก็บ/เลือก/วัด error ได้ใน late cohort |
| วันถัดไป / วันถัดไป | วันถัดไป | วันถัดไป | replay ของวันเป้าหมายเดิม ไม่สร้าง timestamp วันก่อน |

แยก inference_on_time, selection_on_time และ sync_on_time ไม่รวมเป็น flag เดียว การคงเวลาในเครื่องพร้อม immutable result/hash ช่วย audit แต่ hash เพียงอย่างเดียวไม่ใช่ timestamp จากบุคคลภายนอก และไม่พิสูจน์ว่าส่งอาจารย์ทัน หากต้องใช้หลักฐานการส่งให้บันทึก submission evidence เพิ่มตามช่องทางจริง ไม่อ้างแทนด้วย created_at

## 7. Actual และ Metrics

### 7.1 การตามเก็บ actual

เปิด backend แล้วตรวจวันเป้าหมายที่มี prediction/candidate แต่ยังไม่มี actual ทั้งรอบเช้า/บ่าย ตามเก็บแบบ bounded และ retry ได้ ต้องมีวันที่ยังขาดให้ติดตามต่อ ไม่จำกัดเงียบ ๆ แค่สิบวันแล้วทำวันเก่าหาย หาก offline ให้ใช้ข้อมูลเดิมและแสดงสิ่งที่ยังรอ ไม่ทำ startup fetch แบบ synchronous จนปุ่ม Predict ใช้ไม่ได้

Morning ใช้ observed M1 open/close ตาม target และ source ที่อนุมัติ เมื่อแท่ง target ปิดตรง 12:30,
เป็นแท่ง complete/non-imputed และได้รับหลัง event end แล้ว actual ของ morning session ถือเป็น final
โดยไม่ต้องรอ D1 parity หลัง 16:40; D1 parity เก็บเป็นหลักฐานเสริมได้ แต่ไม่ block metric ของแท่ง
target โดยตรง เวลา event และ actual ยังคงเป็นเวลาของ session จริง

Afternoon ใช้ close จากแท่ง Pi MT5 M1 ที่เริ่ม 16:35 และจบ 16:36 ICT เป็น provisional ได้เมื่อแท่ง complete, ไม่ imputed และรับเข้าระบบหลังแท่งปิด โดยเก็บ source, receipt, hash และเวลาแท่งไว้ ไม่รอ D1 parity สำหรับ fallback นี้ หากยังไม่มีแท่ง 16:35 ให้คง pending ไม่แทนด้วยแท่งใกล้เคียง เมื่อ visible SET historical-trading มี official close ของวันและ symbol แล้ว ให้ใช้ SET เป็น final โดย append outcome/evaluation revision ใหม่ ไม่เขียนทับ provisional เดิม; ค่า final ต้องรวม closing auction ตาม source contract

ถ้า backend เปิดหลังตลาดปิด อาจเริ่มตรวจสิ้นวันหลัง 17:30 เป็นค่า retry ที่ปรับได้ ไม่ใช่การรับรองว่า SET publish แล้ว หากปิดเครื่องไปให้ตามเก็บครั้งหน้า ไม่ต้องมี scheduler cloud เพื่อทำ local acceptance

Official actual ใหม่ไม่แก้ MT5 actual เก่าทับ ให้ append outcome revision/source และสร้าง evaluation revision ใหม่ ส่ง final และ preliminary metrics แยกกัน Preserve first-observed afternoon opening evidence; แท่งโดด ๆ ไม่พอพิสูจน์ว่าเป็นแท่งแรกของแหล่งนั้น

### 7.2 Population และสูตร

หน่วยนับผลประเมิน candidate คือหนึ่งวัน × รอบ × หุ้น × task ต่อ cohort ไม่ใช่จำนวนครั้งที่ทดลอง run เก็บทุก run สำหรับ diagnosis แต่ไม่ปล่อยให้การกดซ้ำเพิ่ม N ของ performance การเปลี่ยน actual source/finality เป็น dimension แยกกลุ่ม ไม่เพิ่ม target ซ้ำภายในกลุ่มเดียว

มีมุมมองชัดเจน: (1) output ที่เลือกเป็น Candidate ก่อน deadline ตาม `candidate_at`, (2) current/flexible ซึ่งต้องมี `candidate_at` ก่อน deadline และ `recorded_at` ก่อน actual receipt แรก, (3) late/replay/retrospective ซึ่งรวมการบันทึกหลัง actual receipt แม้ output จะเกิดก่อน deadline. Classification ใช้เวลา Candidate พร้อมแหล่งเวลาและ receipt แรกของ actual; scoring ใช้ actual revision ล่าสุด. ไม่ลบข้อมูลเพื่อรักษาภาพคะแนนและไม่รวม cohort เหล่านี้โดยไม่บอก denominator. Metrics ต้องอ้าง selected attempt จาก selection event ไม่เลือก first/latest run โดยอัตโนมัติ; แสดง Candidate time, recorded time, time source, unselected/pending และเหตุผลแทนการนับเป็น score ศูนย์

แยกกลุ่มอย่างน้อยตาม task, symbol, round, model release + actual model, input path/substitution policy, timing/selection cohort และ actual source/finality ป้าย healthy/degraded เดิมเพียงอย่างเดียวไม่ใช่ grouping key ที่เพียงพอ

| Metric | ข้อกำหนด |
|---|---|
| Task 2 | correctness รายครั้ง, accuracy, confusion matrix, precision/recall/F1-Up, specificity และ balanced accuracy; แสดงสูตรที่นิยามได้แม้ N=1 และ null พร้อมเหตุผลเมื่อ class/denominator ไม่พอ. P(Up) RMSE แสดงเฉพาะเมื่อ selected attempt มี probability_up ที่ถูกต้องครบทุก sample; คำนวณเทียบตัวบ่งชี้ actual Up (1/0), ระบุว่าเป็น score RMSE ไม่ใช่ price RMSE หรือหลักฐาน calibration |
| Task 3 | signed/absolute error รายครั้ง, MAE และ RMSE หน่วยบาท; แสดงได้ตั้งแต่ N=1 และสรุปจำนวน unique target dates |
| ข้อมูลยังไม่มี actual | pending ไม่ใช่ผิดหรือ error = 0 |
| N น้อย | แสดงค่าที่นิยามได้ พร้อม N และข้อความว่าหลักฐานยังน้อย ไม่ซ่อนคะแนนเพราะไม่ครบ 30 วัน; N นับหนึ่งวัน/รอบ/หุ้น/task ต่อ cohort แม้มี reruns หรือ outcome revisions |
| สูตรนิยามไม่ได้ | null พร้อมเหตุผล เช่น class ที่ต้องใช้ไม่มี ไม่แปลงเป็นศูนย์โดยเงียบ ๆ |
| Coverage | นับมีผล/ไม่มีผล, เลือก/ไม่เลือก และมี/ไม่มี actual แยกจาก accuracy; ตาราง slot ที่มีหลักฐานการใช้งานจึงคำนวณ coverage ได้ |

เก็บ first/reference bar และ end/actual bar เพื่อดู prediction เทียบการเคลื่อนไหวจริงได้ Target Task 2 เดิมใช้ทิศทาง open-to-close ตาม round อยู่แล้ว ไม่ย้อนใช้ previous-day-close label เก่า Metric เสริมอื่นจาก README เพิ่มภายหลังได้เมื่อมี anchor/นิยามที่รองรับ ไม่เป็นเงื่อนไขหยุด MAE/RMSE/accuracy รอบแรก

### 7.3 Live baseline and Metrics Dashboard — approved implementation, 11 Nov

- Task 2 uses a fixed **Always Not Up** comparator. Historical test code selects
  development-majority from training labels; these are equivalent only when that
  class is Not Up. Live never chooses the comparator from the reviewed outcomes.
- Task 3 uses **No-change · SET tick**: morning `to_tick(C_prev - D)`, afternoon
  `to_tick(P)` where P is morning close. These are the existing predictor anchors,
  not the latest arbitrary available price. New outputs retain the actual anchor,
  anchor inputs, snapshot ID and event/receipt cutoffs in `model_metadata.baseline`.
  An unverified morning XD assumption does not publish a verified baseline.
- Historical predictions/actuals remain immutable. If an old output has no captured
  baseline anchor, model scores remain available where otherwise eligible. Its baseline
  comparison may use a separately appended `RECONSTRUCTED_RETROSPECTIVE` baseline evidence
  record only as permitted in Section 7.4; otherwise it stays unavailable. Missing
  release/snapshot evidence remains a separate incomplete-prediction status; no
  identifiers are invented.
- Team-approved replay rows with an actual but missing release/snapshot are included
  in the main descriptive Task 2/3 metrics and N. They remain counted as incomplete
  evidence, are labeled in the KPI, and are excluded from verified-evidence counts.
  Task 3 baseline pairing still requires its own valid anchor evidence.
- Paired comparison uses exactly the same unique targets and actual revisions for
  model and baseline. Task 2 reports accuracy difference in percentage points.
  Task 3 reports `MSE improvement % = 100 * (1 - model_MSE / baseline_MSE)`;
  baseline MSE zero or no paired samples yields null with a reason, never infinity
  or a fabricated improvement. MAE/RMSE remain in THB. MSE improvement is displayed
  by stock/round; aggregate THB metrics are project summaries, not the historical
  confirmation's normalized pooled skill or evidence of statistical significance.
- `GET /api/workbench/evaluations` retains its existing timing/model/source metrics
  and adds `dashboard`: current-selected overview, daily totals, four stock/session
  groups and slot evidence. Final actuals take priority over provisional variants,
  and each target is counted once. Status counts partition target slots into
  scored / awaiting_actual / incomplete_prediction / unselected. Read paths remain
  SELECT-only. Pending targets never contribute an incorrect prediction or zero error.
- `POST /api/workbench/evaluations/resolve` keeps explicit source catch-up and accepts
  boolean `refresh_bars`. This reuses local MT5 fetch/readback before resolution;
  it does not run inference. MT5 or SET failure retains usable cached evidence and
  unresolved actuals remain pending. Revisions are appended and predictions remain
  unchanged. No cloud collector or new analytics service is required.
- Metrics is one primary Daily/Cumulative view. KPI cards show direction accuracy
  and balanced accuracy, price MAE/RMSE and paired baseline availability. Stock/session
  comparison, daily drill-down, expandable statistics/evidence and unresolved items
  reuse the current dashboard. Timing/contract diagnostics and legacy remain folded.

### 7.4 Retrospective baseline reconstruction — policy amendments, 13–14 Nov

Retrospective measurement is allowed to improve historical coverage, but it must remain
visibly separate from the prediction and actual records made at the time. It does not turn
a reconstructed anchor into contemporaneously captured evidence or prove live delivery.

- Baselines use additive definitions identified by `baseline_id` and `baseline_version`.
  Task 3 `no_change_tick_v1` uses `to_tick(C_prev - D)` for morning and `to_tick(P)` for
  afternoon. A retrospective evaluation chooses the price at the named market-session
  point: prior SET daily close at 16:30 ICT for morning, and the observed Pi M1 close of
  the bar ending at 12:30 ICT for afternoon. Apply the registered SET tick rule. This
  market-event timestamp is the anchor; a later database receipt does not make it a
  future bar or a model input.
- A baseline row has one status: `CAPTURED` (saved with the prediction),
  `RECONSTRUCTED_RETROSPECTIVE` (recovered later from the matching session event), or
  `UNAVAILABLE` (the matching event price is absent or conflicting). Record slot identity,
  baseline definition/version, value, derivation version, source record ID/hash, event
  time or session rule, source receipt time, any original prediction cutoffs that exist,
  tick rule, creation time, and a reason. Store rows in the append-only baseline-evidence
  ledger; never amend a prediction or outcome.
- The evaluator may use a later-received historical bar when its event time exactly
  matches the defined session anchor. Preserve the real `received_at`; do not claim the
  source was available to the model at its original cutoff. Model inference still obeys
  its original feature event/receipt cutoffs and may not read future bars. A snapshot hash
  alone is not source evidence. The target actual and bars after the defined anchor point
  may not be used to derive the anchor.
- If the session event price, source identity, tick rule, or required morning XD value is
  absent or conflicting, store `UNAVAILABLE` with a specific reason such as
  `session_anchor_missing`, `source_conflict`, `corporate_action_value_missing`, or
  `tick_rule_missing`. Do not substitute the target actual or a later session price.
- Comparison uses the same selected model prediction, symbol, horizon, round, target
  date, and actual revision on both sides. Report model and baseline MAE/RMSE in THB,
  MSE improvement when its denominator is non-zero, paired N, eligible prediction N,
  coverage, and unavailable counts by reason. A zero baseline MSE or empty paired set
  produces a null improvement with its reason.
- Label reconstructed results `retrospective` and show captured/reconstructed counts.
  These measurements do not certify an on-time prediction or live delivery. They are
  descriptive unless the evaluated dates were held out from model, feature, and threshold
  selection. Once a team member uses these results to choose or tune a model, the dates
  become development evidence and cannot also be described as an untouched test set.
- The reconstruction procedure must not read target actuals while deriving anchors.
  Join actual revisions only after the baseline rows are frozen. Keep original
  predictions, candidate selections, and actual revisions unchanged.

## 8. Gap Analysis ของระบบปัจจุบัน

Audit จำกัดที่ active local/live runtime, adapters, source/storage, delivery, evaluator, dashboard routes และ tests ที่เกี่ยวข้อง สมมติโหลดผู้ใช้ local หนึ่งคน ไม่ใช่ audit research ทั้ง repo ไม่อ่านผล Task 3 v1/v2/v3 ที่ embargo และไม่ตรวจ secrets/remote rows

ระดับหลักฐาน: **C** = ตรวจ code/config ปัจจุบัน, **T** = รัน isolated regression แล้ว, **H** = handoff เก่า, **A** = ตรวจ input artifact/checksum จริง ข้อ H ไม่ใช่คำอ้างว่าปัจจุบันผ่าน browser/DB/live acceptance

### 8.1 สิ่งที่มีแล้ว ต้อง reuse

| ความสามารถ | สถานะและหลักฐาน |
|---|---|
| Four-slot registry และ adapters | C/T: pinned Task 2/3 ที่แยก prepare/predict และรับ snapshot; Task 3 bundle self-test ผ่าน 20 ตัวอย่างใน session นี้ |
| Pi M1/D1 ingestion และ local overlay | C/T/H: bridge, storage readback และ revision-aware snapshot มีแล้ว; handoff เคย fetch และ infer ครบ |
| Yahoo fetch/manifest/validation/local cache | C/T/A: มี per-source jobs/retry และ raw exports ที่ตรวจ hash ได้; ไม่ต้องสร้าง downloader ใหม่ |
| Local history และ restart/retry | C/T/H: workbench_runs/attempts, cancellation/recovery และ named volume เดิม; handoff เคย browser readback หลัง restart |
| Automatic save บางเส้นทาง | C/T: preview_snapshot ปัจจุบัน save successful outputs แล้ว ไม่ใช่ว่าทุก preview ไม่เคยเขียน DB; ยังต้องแก้ identity/ครบสี่ช่อง/atomicity |
| Durable delivery และ exact readback | C/T/H: PostgreSQL workbench outbox และ SQLite legacy LIVE outbox, retry keys, fenced RPC/readback มีแล้ว |
| Outcome validators และ evaluation | C/T/H: round_outcome_preview, round_evaluation และ workbench_evaluation มีแล้ว |
| SET visible-page scraper | C/T: set_daily_history และ importers มีแล้ว; ไม่มี live scrape PASS ใหม่จาก audit นี้ |
| S50 historical source | A: raw MT5 export มี late-session bars และ checksum ตรง; ถึง 4 ก.ย. ไม่ใช่ current-data acceptance |

### 8.2 Must fix — ช่องว่างที่กระทบการใช้งานจริง

| ID / Priority | หลักฐานและกรณีที่เกิดปัญหา | วิธีแก้ที่เล็กที่สุด / ถ้าไม่แก้ |
|---|---|---|
| G01 / P0 | Local-first deadline เคยเป็น 09:00 แม้ target submission contract เป็นก่อน 09:30; one-click, local_data.run_live_round และ LIVE runner ยังบังคับ receipt/inference windows | แก้ classification deadline เป็น 09:30 แล้ว; ปิด hard wait/block ใน interactive LIVE path โดยใช้ requested-as-of เป็น dynamic event/receipt cap ที่ไม่เกิน model boundary; จนกว่าจะทำ live dispatch ยังอาจรันผ่าน Manual Preview เท่านั้น |
| G02 / P1 | runner ลบ output เมื่อ LATE; dispatcher ต้องเป็นวันปัจจุบันและ delivery ก่อน deadline | เก็บ immutable local result ทุกเวลาและใช้ Local-First sync contract; ไม่เช่นนั้นผลที่รัน/เก็บช้าไม่ครบ history |
| G03 / P1 | local_data.preview ยก exception ถ้า Pi history ว่าง; preview_snapshot ยกเมื่อ subprocess ไม่คืน rows และ save เฉพาะ success | สร้าง run/attempt ครบสี่ช่องและ normalize error ต่อช่อง; ไม่เช่นนั้นข้อผิดพลาดระดับ provider ยังกลบทั้งหน้าได้ |
| G04 / P1 | save_selected_preview สร้าง run_id จาก preview_id + selected-slot hash และอาศัย cache TTL; `_run` กับ preview ใช้ persistence คนละรูป | ใช้ run/attempt identity เดียวตั้งแต่ inference, autosave ทุกช่อง, selection เป็น record อีกชนิด; ไม่เช่นนั้นผลรันเดียวอาจถูกเก็บเป็นหลาย run ตาม subset และ restart ทำให้ retry save จาก cache ไม่ได้ |
| G05 / P1 | source_policy.mt5_input_record และ prediction_sources.json ผูก source กับ degraded; runner เปลี่ยนเป็น authorized_incomplete_inputs และ evaluator ตัดออก | ประเมิน source admission/coverage/actual substitution แยกกัน; ไม่เช่นนั้น source ที่อนุมัติยังถูกกันจาก performance ทั้งที่ input ตรง contract |
| G06 / P1 | batch_e_adapters.py เขียน futures.csv ว่างทุกครั้ง; MT5 bridge อ่านเฉพาะแปด equity symbols | เพิ่ม S50 snapshot/adapter integration ด้วย data path เดิมและ contract mapping; ไม่เช่นนั้น huber เช้าไม่มีโอกาสใช้ fut_post แม้มีข้อมูล |
| G07 / P1 | v9_features.py แทน missing open ด้วย 0 โดยไม่แยกสาเหตุ; local diagnostics ถือ external freshness ยังไม่ยืนยันเสมอ | เก็บ calendar/field availability และ substitution path; ไม่เช่นนั้น feed ช้าถูกคำนวณเหมือนวันหยุด และข้อมูลที่ครบจริงยังติด partial |
| G08 / P1 | XD evidence reader รองรับ no-event ใน Markdown แบบ same-day; previous-session XD และ event amendments ยังไม่ใช่ ingestion flow ครบ | ต่อ event/evidence reader แบบ scoped D/previous-session ที่มี provenance; ไม่เช่นนั้น zero default หรือ warning กว้างยังไม่บอกความครบจริง |
| G09 / P1 | Task3Result มี predicted_close/input_warning แต่ actual model route ไม่เป็น structured field ครบทุกผล; warning อาจบอก ols เฉพาะบางกรณี | เพิ่ม execution metadata โดยคง output ตัวเลขเดิม; ไม่เช่นนั้น release เดียวซ่อนความต่าง huber/ols และ metric แยก path ไม่ได้ |
| G10 / P2 | ไม่มี persisted candidate-selection entity/API; round_evaluation เลือก first eligible LIVE ส่วน workbench_evaluation เลือก latest run | เพิ่ม selection events/current pointer แล้วให้ UI/evaluator join attempt ที่ผู้ใช้เลือก; ไม่เช่นนั้นเลือกบน UI แล้วยังไม่ได้เป็นฐาน metric จริง |
| G11 / P3 | workbench_delivery ตั้งใจ hold experimental และไม่ส่ง replay; canonical SQL ไม่มี Local-First semantics | เพิ่ม additive mirror/RPC โดยรักษา IDs/modes/late timestamps; ไม่เช่นนั้นบันทึก local ได้แต่ Supabase ยังไม่ครบประเภทที่อนุมัติ |
| G12 / P4 (updated 12 Nov) | workbench actual loader อ่านเฉพาะ local; SET importer เดิมห้าม same-day; afternoon fallback เดิมรอ D1 parity ที่ไม่มีในวันเดียวกัน | ใช้แท่ง M1 16:35–16:36 เป็น provisional โดยเก็บเวลา/hash; คง SET daily เป็น final ที่ append revision; หากแท่ง 16:35 ขาดให้ pending |
| G13 / P5 | workbench_evaluation ซ่อน metric ก่อน 30 วัน, group ด้วย release/readiness และเลือก latest แทน candidate | ใช้ candidate/cohort/path และแสดงค่าที่นิยามได้ตั้งแต่ N แรก; ไม่เช่นนั้นมี actual แล้วก็ยังดู error/accuracy ที่ต้องการไม่ได้ |

### 8.3 Should fix ใน core flow

- **G14:** workbench_evaluation.read เรียก ensure_schema ซึ่งมี DDL/backfill UPDATE; ย้าย schema evolution ไป startup/migration ที่ตรวจได้ ให้ read/health observational ไม่เขียนข้อมูลเพราะเปิดหน้า
- **G15:** startup script บังคับ Hosted Supabase credentials และเรียก python3.11 จาก PATH ทั้งที่ workbench subprocess pin .venv; เมื่อไม่ activate environment อาจเริ่ม server ด้วย system Python ทำให้ offline/local startup และ dependency resolution ต่างกัน ใช้ project interpreter และตรวจ credentials เฉพาะงานที่ต้องใช้
- **G16:** dashboard รวม legacy feed/status และ manual/one-click flows หลายเส้นทาง; เส้นทางหลักต้องเป็น local four-slot + save/candidate/sync สถานะ feed เก่าห้ามครอบความพร้อมทั้งหมด

ไม่เสนอ refactor ทั้ง repo หรือเพิ่ม dependency จาก audit นี้ ของที่แก้แล้วใน incident เช่น revision admission และ health-triggered recovery ต้องคง regression ไว้ ไม่รายงานซ้ำว่าเป็น bug ปัจจุบันโดยไม่มีหลักฐาน

## 9. Implementation Plan ที่ต้องทำตามลำดับ

P0–P5 เป็น core release ทั้งหมด ไม่ใช่ feature backlog ที่เลือกทำบางขั้นแล้วประกาศครบวงจรได้ การเชื่อม source ทำใน P1 ตั้งแต่ต้น โดยให้ approved fallback ทำงานต่อได้และรายงาน S50 verification แยกต่างหาก

| Phase | งานและไฟล์หลักที่คาดว่าจะเกี่ยวข้อง | ตรวจรับก่อนขยับ |
|---|---|---|
| P0 — Baseline / policy | บันทึก hashes และ state ของ worktree ที่มีอยู่; pin model/target; version operational timing/selection ใน configs และ prediction_schedule; วาง additive migration โดยไม่แก้ SQL เก่า; อัปเดต LIVE_PREDICTION_CONTRACT/config README ตาม behavior ที่ implement จริง | อธิบาย 09:30 เดิม vs 09:00 ใหม่ได้และอ่านประวัติเดิมเหมือนเดิม; ไม่มี model/target เปลี่ยน; เป็นฐานให้ P1–P5 |
| P1 — Local run + durable results + inputs | scripts/run_live_fetcher_local.sh, operations/local_data.py, local_fallback.py, workbench.py, server.py; prediction/source_policy.py, input_snapshot.py, batch_e_adapters.py; market_data/supabase_storage.py; scripts/mt5_snapshot_bridge.py; UI สี่ช่องขั้นต่ำ; ทำ S50, XD, Nikkei/HSI และ quality ตามหัวข้อ 4 | CLI/UI เรียก logic เดียวกัน, ใหม่ทุก run/fetch แต่ retry idempotent, เก็บทุกช่องพร้อม clocks/model/path, restart/readback, ไม่พึ่ง Hosted; source acceptance ตาม AC |
| P2 — Candidate | เพิ่ม selection persistence/API แบบ transaction ใน workbench/server ตาม convention เดิม; UI popup ใน public/index.html, public/dashboard/app.js/styles.css; เพิ่ม candidate policy/config โดยไม่แก้ output | เลือกเอง/เปลี่ยนเอง, same slot ID, revision history, unselected ณ deadline, late-first-selection และ two-tab conflict ผ่าน |
| P3 — Supabase sync | ต่อ workbench_delivery.py และ supabase_storage.py กับ additive Local-First migration/RPC; reuse outbox/retry/readback; schema/RPC names สรุปใน migration diff ที่ review ได้ | ทดลอง local/disposable ก่อน; replay/experimental/late sync ได้แบบคงประเภท; crash/retry ไม่ duplicate; remote activation แยกจาก code readiness |
| P4 — Actual | ต่อ set_daily_history.py/importers, round_outcome_preview.py, local_data/local_fallback และ workbench_evaluation._load_truth; ทำ startup/on-demand catch-up ที่ไม่บล็อก Predict | morning ใช้ target เดิม; afternoon ใช้ exact 16:35 M1 close เป็น provisional, first-observed open มี coverage; SET daily final append revision; วันที่ขาด retry ได้หลัง restart; raw/outcome เก่าไม่ถูกแก้ |
| P5 — Metrics + end-to-end acceptance | ต่อ workbench_evaluation.py และ dashboard/round_evaluation.py/API metrics ให้อ่าน policy ที่เลือกชัด; UI metrics แสดง N/path/source/cohort; ปรับ regression ของกติกาใหม่โดยคง legacy cases | Run → save → candidate → sync → actual → metrics ผ่าน CLI และ browser ทั้งสองรอบ รวม failure/restart; ตรวจ actual market-window timing เมื่อ source พร้อม |

ไฟล์ใหม่ให้มีเฉพาะ candidate helper/migration/tests ที่จำเป็นหลังไล่ caller แล้ว ไม่สร้าง service layer ทดแทนทุกโมดูล รายชื่อไฟล์นี้เป็นขอบเขต implementation ไม่ใช่การอนุมัติ commit/push/remote action

แบ่ง P1 เป็น patch ที่ตรวจรับได้: P1a ทำ local startup + สี่ attempt + clocks + durable save/readback ก่อน; P1b ทำ quality/model metadata และ source integrations ต่อบน run identity เดียวกัน ไม่ให้การรอ live source verification หยุด P2–P5 ของผล fallback ที่อนุมัติแล้ว ทุก patch ต้องระบุ callers/tests ที่กระทบและเก็บ baseline hashes ของ model/ผลเดิมก่อนแก้

### ทำทันที

1. เริ่ม P0/P1 ด้วย immutable run + persistence และ operational timing ที่ถูกต้อง เพราะเป็นฐานหลักฐานของทุกขั้น
2. ตรวจ S50 ผ่าน Pi MT5 เดิมเมื่อ terminal พร้อม โดยต่อข้อมูลล่าสุดและ mapping ให้จบ ไม่ค้น provider ใหม่ก่อนใช้หลักฐานเดิม
3. แก้ source-only DEGRADED และแยก Nikkei/HSI substitution ก่อนใช้ผลเป็น candidate/metric ปกติ
4. ต่อ P2 → P3 → P4 → P5 ให้จบหนึ่งเส้นทาง ไม่สร้าง workbench/one-click อีกชุดระหว่างทาง

### ห้ามใช้เป็นเหตุเลื่อน core flow

ไม่รอ cloud, realtime candles เต็มหน้า, official actual ที่ยังไม่ publish, S50 ที่ยัง verify ไม่ครบ หรือจำนวนตัวอย่าง 30 วัน จึงจะยอมเก็บ prediction/candidate ที่มีอยู่ได้ อย่างไรก็ตามห้ามประกาศ S50/full-input/on-time acceptance ผ่านโดยไม่มีหลักฐานจริง

## 10. Acceptance Criteria

| ID | การทดสอบที่ต้องผ่าน |
|---|---|
| AC01 | กด Predict รอบเดียวได้สี่ attempt/card แม้ source ว่าง, subprocess error หรือโมเดลหนึ่งล้มเหลว แต่ละช่องมี output จริงหรือเหตุผล ไม่มี invented prediction |
| AC02 | CLI/UI selection เดียวกันและ snapshot เดียวกันให้ model output เท่ากัน; model golden self-test และ feature parity ที่เกี่ยวข้องยังผ่าน |
| AC03 | Fetch/Run ใหม่มี ID ใหม่และรักษา records เดิม; retry request เดิมไม่ infer/fetch ซ้ำ; save subset ไม่ทำให้ผลรันเดียวกลายเป็นอีก run |
| AC04 | ผลแต่ละช่องถูก commit local พร้อมเวลาจริงและ model/path; restart แล้วอ่าน output/hash เดิมได้; save ล้มเหลวแสดงจริงและ export/retry ผลเดิมได้ |
| AC05 | เริ่ม local และรันจาก stored inputs ได้ขณะ Hosted/Internet ใช้ไม่ได้หรือไม่มี Hosted credentials; ใช้ Python 3.11 project environment |
| AC06 | อนุมัติ MT5/Yahoo ตาม purpose แล้ว input ที่ผ่าน contract แสดงพร้อม ไม่ถูกกันเพราะชื่อ source; missing/stale/invalid ของ batch ยังตรวจได้; raw quality/history ไม่ถูก rewrite |
| AC07 | S50 probe ได้ exact current contract และ M1 ล่าสุดพร้อม receipt; สร้าง 16:45/16:55 endpoints ตาม training convention, ตรวจ roll/expiry/timezone และส่งจริงเข้า snapshot/adapter; huber path ทำงานเมื่อ features ครบ |
| AC08 | ไม่มี S50 ยังรัน ols_atc ได้ตาม bundle, เก็บ actual model/shrinkage/path และ group metric แยก; ไม่อ้างว่าการใช้ fallback พิสูจน์ประสิทธิภาพเท่าหลัก |
| AC09 | Nikkei/HSI แยก holiday/not-open/not-yet-received/fetch-error; ศูนย์ทดลองถูก pin ถาวร; fetch ราคาเปิดจริงแล้วได้ run ใหม่ ไม่เปลี่ยน record เดิม |
| AC10 | ทดสอบ actual Yahoo daily/field availability ในช่วงใช้งานจริง พร้อม provider/fetch evidence; ถ้าไม่มีหลักฐานก่อน 09:00 ต้องบอกตามจริง ไม่อ้าง market open + delay เป็นการรับประกัน |
| AC11 | XD ดึง event และ no-event evidence สำหรับ D/previous SET session ได้ พร้อม amount, announcement time, URL/hash, receipt และ amendments; การโหลดหน้าไม่ครบไม่กลายเป็น no-event |
| AC12 | ใน Local-First policy รันก่อน 09:00 ได้โดยไม่รอ 09:22 และก่อน 13:00 ไม่รอ 12:52; exact deadline เป็น late; model event horizon/receipt discipline ยังผ่าน |
| AC13 | ผล late และ replay เก็บ output จริงได้ พร้อมวันเป้าหมาย/เวลารันจริง; perturb input หลัง cutoff ไม่เปลี่ยนผล as-of; replay ไม่ถูกสร้างเป็น on-time LIVE |
| AC14 | Metrics แยก Candidate output time จากเวลาบันทึกจริง; output ที่เลือกและมี `candidate_at` ก่อน deadline เข้า at-deadline cohort ได้แม้ `recorded_at` จะช้ากว่า โดยแสดงเวลาและ source ทั้งคู่ และการบันทึกหลัง actual ถูกระบุ retrospective ด้วย |
| AC15 | popup เลือก/เปลี่ยนแสดง slot, model/output, ค่าเดิม/ใหม่และ substitution/late notice; confirm ยืนยัน pointer ใหม่ พร้อม audit revision; cancel ไม่เปลี่ยน candidate |
| AC16 | สอง tab เปลี่ยน candidate พร้อมกันได้หนึ่ง revision ที่ตรวจได้ อีกคำขอได้รับ conflict ไม่เขียนทับกันเงียบ ๆ |
| AC17 | รัน/เลือกก่อน deadline แล้ว sync หลัง deadline/วันถัดไปได้ คง run/selection time เดิมและ server_received_at ใหม่; เลือกก่อน/หลังทราบ actual ไม่ถูกเหมารวม |
| AC18 | ปิด process ระหว่างส่งหรือ remote ตอบไม่ชัด แล้ว retry envelope เดิม ได้หนึ่ง run/attempt/selection event ต่อ ID และ exact remote readback ตรง local; ไม่ infer ใหม่ |
| AC19 | Local-First sync เก็บ experimental/replay พร้อม mode/path เดิม; legacy canonical LIVE/history และสิทธิ์เดิมไม่ถูกเปิดหรือ rewrite โดยบังเอิญ |
| AC20 | เปิด backend หลังหยุดไปหลายวันตามเก็บ missing actual ได้; งาน catch-up ไม่ทำให้ Predict รอ SET; ไม่มี actual ยังแสดง pending |
| AC21 | Morning ใช้ 10:00 open กับ 12:30 close ของ source ที่อนุมัติ; Afternoon first-observed open มี coverage evidence; เมื่อ SET daily ยังไม่มา ใช้เฉพาะ complete MT5 M1 ที่เริ่ม 16:35 และจบ 16:36 เป็น provisional; ถ้าไม่มีให้ pending |
| AC22 | เมื่อมี MT5 16:35 provisional แล้วได้ SET official close รวม auction ให้ append outcome/evaluation revision ใหม่; ผลเก่า, source, hash และเวลาแท่งเดิมยังอ่านได้; retries ไม่เพิ่ม actual ซ้ำ |
| AC23 | N=1 แสดง error/MAE/RMSE และ accuracy ที่นิยามได้พร้อม N; class/formula ที่นิยามไม่ได้เป็น null พร้อมเหตุผล; N=0 ไม่เป็นคะแนนศูนย์ |
| AC24 | รันซ้ำ 20 ครั้งแต่ target เดียวไม่เพิ่ม N ของ candidate metric เป็น 20; เปลี่ยน candidate/outcome revision ไม่สร้าง duplicate samples |
| AC25 | metrics ใช้ selected attempt จริง แยก actual model/input path, full/substituted, at-deadline/flexible/retrospective และ preliminary/final; ไม่ใช้ first/latest โดยอัตโนมัติ |
| AC26 | ปุ่ม Predict ใช้ได้ก่อน/หลัง deadlineและเมื่อ readiness ของทุก slot มี gap; การรันพยายามครบ 4 slots, บันทึก output หรือเหตุผลต่อ slot, และไม่ผ่อน model event/receipt cutoff |
| AC26 | UI หลักมีวัน/รอบ, input freshness ที่บอกเวลา, Fetch, Predict, สี่ผล, Candidate, save/sync และ actual/metrics; Legacy แยกเมนู; health/read API ไม่ทำ DDL/backfill |
| AC27 | Browser และ CLI end-to-end ทั้งสองรอบ พร้อม screenshots/readback ที่ตรวจได้; จำลอง offline, source partial, local-save failure, restart และ duplicate sync; mock PASS ไม่อ้างเป็น live provider/hosted PASS |
| AC28 | ก่อนปิด release ตรวจ syntax/import Python 3.11, relevant regression, CI-equivalent checks เมื่อ runtime เปลี่ยน, JS syntax, diff check และ status; ทุกไฟล์ที่เปลี่ยนมีเหตุผลและไม่มี unrelated changes |
| AC29 | Historical baseline backfill writes only append-only `RECONSTRUCTED_RETROSPECTIVE` / `UNAVAILABLE` evidence rows alongside captured anchors; reconstruction uses exact session event times and tick evidence while retaining later receipt time, does not read actuals, and feeds exact paired samples; the UI shows paired N and retrospective anchor coverage; prediction/actual bytes remain unchanged |

AC07/AC10 ต้องมี external evidence จึงจะประกาศ source readiness ผ่านได้ แต่ failure ของสองข้อนี้ไม่ลบความสามารถเก็บผล fallback/experimental ตาม AC01–AC06 เอกสารและ UI ต้องบอก acceptance ที่ยังไม่ผ่านอย่างเฉพาะเจาะจง

## 11. Audit Verification และขอบเขตการส่งมอบครั้งนี้

ดำเนินการแล้ว:

- ตรวจ code/config/SQL ของ active flow และอ่าน handoff ที่เกี่ยวข้อง รวม source artifacts ที่อนุญาต
- ตรวจ checksum raw S50 ทั้งสามไฟล์และ Yahoo exports ที่ใช้ระบุ first-observed open ใน session นี้
- รัน Task 3 bundle self-test: **20 examples match**; sensitivity experiment ด้วย synthetic input แสดงว่าเปลี่ยน HSI เปลี่ยน output ได้ ไม่ใช้เป็น accuracy/statistical-significance claim
- รัน targeted regression รอบ Final Spec: **221 passed in 3.17s** ใน Python 3.11 ของ .venv โดยปิด bytecode/cache provider
- ตรวจลิงก์ local ในเอกสาร 37 รายการครบ รูปแบบ heading/table/code fence และ trailing whitespace ผ่าน; git diff --check ผ่านสำหรับ tracked working-tree changes และตรวจ whitespace ของเอกสารใหม่แยกด้วย

คำสั่ง regression ที่รัน:

~~~sh
PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
.venv/bin/python -B -m pytest -p no:cacheprovider -q \
  tests/test_workbench.py tests/test_workbench_delivery.py \
  tests/test_workbench_evaluation.py tests/test_workbench_live.py \
  tests/test_two_round_runtime.py tests/test_batch_e_adapters.py \
  tests/test_missing_bars.py tests/test_round_outcome_preview.py \
  tests/test_round_metrics_api.py tests/test_local_round_metrics_e2e.py \
  tests/test_yahoo_external_daily.py tests/test_durable_prediction_outbox.py \
  tests/test_global_lease.py
~~~

การผ่านชุดนี้ยืนยัน regression ของ baseline เดิม บาง test ยัง assert กติกาเก่าอย่าง 09:30, experimental-held และ minimum 30 samples จึง **ไม่ใช่** acceptance ว่า Final Spec implement แล้ว ต้องเพิ่ม/ปรับ tests ตาม AC เมื่อแก้ runtime โดยเก็บ legacy behavior ไว้ใน policy เดิม

ยังไม่ได้ตรวจ/ดำเนินการ:

- Live S50 probe ปัจจุบัน: terminal ไม่ได้เปิดอยู่ ไม่ได้เปิด terminal หรือเปลี่ยน symbol subscriptions เพิ่ม
- การ fetch ต่อเนื่องก่อน 09:00, current SET scrape finality และความครบของ XD ในทุกวันเป้าหมาย
- Browser E2E ใหม่, actual local PostgreSQL restart/failure หรือ Hosted schema/permission/write/readback ใหม่; หลักฐานเหล่านี้ใน handoff เป็น H เท่านั้น
- Full CI suite, dependency clean-install และ whole-repo research audit; รอบนี้เพิ่มเอกสาร ไม่แก้ Python/JS/dependencies และรักษา embargo
- Implementation, migration application, commit, push, merge, deploy หรือ remote mutation ใด ๆ

ไฟล์ส่งมอบใหม่เพียงไฟล์นี้ ไม่เปลี่ยนเอกสาร baseline เก่าให้ดูเหมือน runtime อัปเดตแล้ว งานแก้ runtime เริ่มตาม P0/P1 หลังส่งมอบ Final Spec พร้อมขอบเขตนี้ ไม่ถามยืนยัน decisions เดิมอีก ข้อจำกัดภายนอกให้แก้ทางเทคนิคและเก็บหลักฐาน; remote actions ที่ต้องอนุมัติแยกให้เสนอเฉพาะ diff/payload ที่พร้อมใช้งานเมื่อถึงขั้นนั้น

### 11.1 Runtime checkpoint — 10 พฤศจิกายน 2026

บันทึกสถานะล่าสุดเพื่อให้ dashboard และงานต่อเนื่องอ้างอิงข้อเท็จจริงชุดเดียวกัน:

- `/api/workbench/health` รายงาน backend และ local database เป็น `AVAILABLE`; local run สร้างผลใหม่ครบ 4 slots, บันทึกและอ่านกลับจาก local database ได้, และ candidate selection เก็บเป็น event แยกจาก prediction. การเลือก candidate ยังคงเป็นการกระทำของผู้ใช้เท่านั้น
- ตรวจใน browser แล้ว: Dashboard แสดง `Local Workbench available` และ `Local database AVAILABLE` พร้อมกับแสดง `Feed data status: unavailable` แยกกันเมื่อ legacy `/api/health` ใช้ไม่ได้ จึงไม่สื่อว่า local prediction ใช้ไม่ได้ตามไปด้วย
- อัปเดต 11 พ.ย. 2026: Task 3 รอบเช้า pin release ใหม่ `task3-v9.2-morning-huber-lite-2026-11-11`, ซึ่งไม่ใช้ S50 หรือ peer bars จึงไม่ตก fallback เพราะขาดสอง input นี้; รอบบ่ายและ prediction เก่ายังคง release เดิม. XD ยังคงเป็น feature; SET X Calendar evidence ที่บันทึกไว้ครอบคลุม 10–17 พ.ย. และ runtime เก็บเวลาตรวจเดิม 10 พ.ย. 09:47 ICT ไว้ใน provenance สำหรับวันที่ในช่วงนั้น. หากมีประกาศใหม่ภายหลัง ต้องแทนค่า `D_d` ด้วยยอดปันผลและบันทึกเวลา announcement
- Yahoo Nikkei/HSI local exports พิสูจน์ว่า fetch และเก็บข้อมูลได้ แต่ไม่ได้พิสูจน์เวลาเผยแพร่ของ provider หรือความพร้อมก่อน deadline; เป็นข้อจำกัดด้านหลักฐาน availability ไม่ใช่ blocker ของการ predict ที่ใช้ approved fallback
- Local-First Supabase sync ปิดแล้วใน P3; authoritative actual ingestion และ metrics ครบวงจรยังเป็นงาน P4–P5. Dashboard ต้องไม่สื่อว่าส่วนที่ยังค้างเหล่านี้ปิดแล้ว

รายการในหัวข้อ 11 ที่ระบุว่า “รอบนี้เพิ่มเอกสาร” เป็นบันทึกของการส่งมอบ Final Spec ครั้งแรก ไม่ใช่สถานะ runtime ล่าสุด

### 11.2 P3 Local-First sync checkpoint — 10 พฤศจิกายน 2026

- เพิ่ม additive mirror envelope และตาราง run/attempt/candidate event โดยใช้ immutable IDs และป้องกัน payload ที่ขัดกัน; retry ใช้ sync ID/hash เดิม และ receipt เวลาแรกจาก server คงเดิม
- Local outbox เตรียม snapshot ตามวันและแสดงสถานะบน Workbench; default ไม่เรียก Hosted จนกว่าจะเปิด sync gate และมี Hosted credentials ที่ตรงกับ project policy
- Local API prepare/readback ผ่าน, RPC ใน local PostgreSQL ทดสอบ retry, successive snapshot ที่ dedupe run/attempt และ append selection, และ rejection ของ payload conflict; fixture ถูกล้างหลังทดสอบ
- ก่อน Hosted apply ยืนยัน target project ref, PostgreSQL 17.6, ไม่มี object ชื่อซ้ำทั้ง 4 ตาราง/RPC และไม่มี migration ledger (`supabase_migrations.schema_migrations`); จึง apply เฉพาะ migration 022 ด้วย transaction ผ่าน `psql` โดยไม่รัน migration เก่า
- Backup ก่อน apply เป็น logical custom-format dump ของ schema `public` เท่านั้น: 11,864,029 bytes, SHA-256 `e742ec1e823ea82e8aaf695a31c3e5a710ff8b22b6d7e7fa5afab95ae4c74d6e`; ตรวจ TOC และอ่าน/decompress archive ครบแล้ว เก็บ local mode 0600 ที่ `~/Library/Application Support/CN340_stock/hosted-backups/`
- Hosted schema/RPC ผ่าน: ตารางทั้ง 4 มี RLS, ไม่มี policy หรือ direct table grants ให้ `anon`, `authenticated`, `service_role`; function เป็น `SECURITY DEFINER`, `search_path=pg_catalog, public`, และ EXECUTE ให้ `service_role` กับ owner `postgres` เท่านั้น
- Controlled Hosted test ผ่านทั้ง RPC, Workbench และ HTTP API จริง (`POST /api/workbench/sync` → `prepare` → `sync_date` → RPC → local receipt readback; GET แสดง `DELIVERED`): ใช้ `HISTORICAL_REPLAY` วันที่ 2099 และ test-only result โดยเปิด gate เฉพาะ process ทดสอบ; POST retry คืน receipt เดิม, payload conflict ถูกปฏิเสธ HTTP 409, พบหนึ่ง row ต่อ entity ก่อน cleanup และยืนยันว่าไม่มี fixture เหลือทั้ง Local/Hosted หลัง cleanup
- ยืนยัน PostgREST RPC ใช้งานได้หลัง reload schema cache; direct REST table reads ถูกปฏิเสธ HTTP 403 แม้ใช้ service-role key ตามสิทธิ์ที่ตั้งใจไว้
- เพิ่ม Hosted credential aliases ใน `.env` จาก project URL/service-role key เดิม โดยคง mode 0600 และไม่เปิด `CN340_LOCAL_FIRST_SYNC_ENABLED`; routine Hosted delivery จึงยังปิดจนกว่าจะเปิด gate แยก
- Migration ledger ยังไม่มีและไม่ได้ถูกสร้าง/แก้โดยรอบนี้; จึงห้ามใช้ `supabase db push` แบบทั้งชุดโดยไม่จัดการ migration history แยกต่างหาก

## 12. Evidence และเอกสารอ้างอิง

### Repository

- [Live Fetcher README](../../src/live_fetcher/README.md), [Live Prediction Contract](../LIVE_PREDICTION_CONTRACT.md), [source config](../../configs/prediction_sources.json), [round config](../../configs/prediction_rounds.json)
- [Registry และ adapters](../../src/live_fetcher/prediction/batch_e_adapters.py), [model manifest](../../src/live_fetcher/model_bundles/batch_e/task3_v9/bundle/manifest.json), [predictor](../../src/live_fetcher/model_bundles/batch_e/task3_v9/predict.py), [feature builder](../../src/live_fetcher/model_bundles/batch_e/task3_v9/v9_features.py)
- [Local flow](../../src/live_fetcher/operations/local_data.py), [workbench](../../src/live_fetcher/operations/workbench.py), [delivery](../../src/live_fetcher/operations/workbench_delivery.py), [evaluation](../../src/live_fetcher/operations/workbench_evaluation.py), [round evaluation](../../src/live_fetcher/dashboard/round_evaluation.py)
- [SET reader](../../src/live_fetcher/market_data/set_daily_history.py), [daily outcomes](../../src/live_fetcher/market_data/set_daily_outcomes.py), [round outcome preview](../../src/live_fetcher/operations/round_outcome_preview.py), [MT5 bridge](../../scripts/mt5_snapshot_bridge.py)
- [Migration 013](../../supabase/migrations/013_two_round_contract.sql), [migration 020](../../supabase/migrations/020_prediction_global_execution_lease.sql), [CI](../../.github/workflows/ci.yml)
- [Incident 10 Nov](PREDICTION_INCIDENT_2026_11_10.md), [manual workbench](FLEXIBLE_MANUAL_WORKBENCH_HANDOFF.md), [WB4](WB4_DEVELOPMENT_HANDOFF.md), [WB5](WB5_DEVELOPMENT_HANDOFF.md), [M1/M2](M1_M2_FINAL_HANDOFF.md)
- [Nikkei earliest-found manifest](../../outputs/local_fallback/workbench_yahoo_daily/20261110T004129498722Z/manifest.json), [HSI earliest-found manifest](../../outputs/local_fallback/workbench_yahoo_daily/20261110T020632224384Z/manifest.json)

Source artifacts ใน outputs เป็น local generated evidence ตาม .gitignore ไม่ต้อง force-add เพื่อให้ spec อยู่ใน Git อธิบาย identity/ขอบเขตไว้ในเอกสาร และเก็บสำเนาหลักฐานผ่าน artifact workflow ที่อนุมัติหากต้องส่งต่อ

### Primary external sources ที่ใช้ในการ research

- [TFEX SET50 contract specification](https://www.tfex.co.th/en/products/equity/set50-index-futures/contract-specification) — ชั่วโมงซื้อขาย/expiry exception
- [Pi MT5 รองรับหุ้นไทยและ TFEX](https://www.pi.financial/pi-knowledge/how-to-open-mt5-account-online-with-pisecurities) — ความสามารถบริการ ไม่ใช่หลักฐานสิทธิ์ของ demo account ปัจจุบัน
- [SET EOD tick data](https://www.set.or.th/app/online-data/tick-data?lang=en), [SMART Marketplace](https://www.set.or.th/en/services/connectivity-and-data/data/smart-marketplace) — ทางเลือกข้อมูลที่ต้องตรวจ subscription และ schema
- [TradingView chart export](https://www.tradingview.com/support/solutions/43000537255-how-to-export-chart-data/) — CSV export ที่ต้องตรวจ series/bar convention
- [Yahoo exchanges/data-provider delays](https://help.yahoo.com/kb/SLN2310.html), [JPX trading hours](https://www.jpx.co.jp/english/equities/trading/domestic/01.html), [HKEX trading hours](https://www.hkex.com.hk/Global/Exchange/FAQ/Securities-Market/Trading?sc_lang=en)
- [MetaTrader delayed subscription](https://www.metatrader5.com/en/mobile-trading/android/help/quotes) — MT5 ไม่ใช่การรับรอง realtime ของทุก symbol/account
- [SET stock calendar](https://www.set.or.th/en/market/stock-calendar/x-calendar), [ADVANC XD announcement](https://www.set.or.th/en/market/news-and-alert/newsdetails?id=105666000&symbol=ADVANC), [KBANK XD announcement](https://www.set.or.th/en/market/news-and-alert/newsdetails?id=106563600&symbol=KBANK)
- [SET ADVANC daily history](https://www.set.or.th/en/market/product/stock/quote/ADVANC/historical-trading), [SET KBANK daily history](https://www.set.or.th/en/market/product/stock/quote/KBANK/historical-trading), [SET trading hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)

### Morning model integration update (11 November 2026)

New ADVANC Task 2 morning runs use `task2-advanc-resnet50-central-v1`, with the
previous approved morning model as an explicit fallback. KBANK retains its prior
model. Central timing and previous scheduled SET afternoon data govern execution;
peer CLI decision-window restrictions are not admission rules. Frozen feature
shape, normalization and scoring are preserved. Actual model and fallback reasons
are stored with each new output. See [adapter coverage](../BATCH_E_ADAPTER_COVERAGE.md#central-morning-adapter-update--11-november-2026).
Task 3 morning resolves to v9.2 `huber_lite` for the next morning; prior outputs
remain immutable. This changes the runtime model selection, not the settlement
or metrics definitions.
