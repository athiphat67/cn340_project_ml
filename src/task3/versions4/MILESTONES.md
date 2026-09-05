# Task 3 v4 — Milestones

สถานะ: **DRAFT — รออนุมัติรายละเอียด protocol**

เจ้าของการตัดสินใจ: Big · วันที่ร่าง: 2026-09-05

## เริ่มอ่านตรงนี้

- ขั้นปัจจุบัน: **M0 — ร่างกติกาและขอบเขตข้อมูล** ยังไม่ผ่าน gate
- งานถัดไปที่เสนอ: ร่าง `PROTOCOL.md` โดยให้เจ้าของตัดสินรายการ M0 ด้านล่าง
- การอนุมัติครั้งนี้ครอบคลุมการสร้าง `MILESTONES.md` เท่านั้น ไม่ใช่การอนุมัติทุก milestone
- ใช้เอกสารนี้ติดตามงานและหลักฐาน ส่วนกติกาทดลองจะอยู่ใน `PROTOCOL.md`

## ขอบเขต v4

พัฒนา Task 3 สำหรับ KBANK และ ADVANC ตั้งแต่ตรวจคุณภาพข้อมูลจนถึงประเมินบน
validation และเขียน `final_report_v4.md` คำว่า validation ในเอกสารนี้หมายถึง
ข้อมูลพัฒนา/เลือกแบบตาม protocol ไม่ใช่ final test

**Final test ต้องปิดตลอด v4:** ห้ามอ่านแถว feature หรือ label ของช่วงนั้น รวมถึง
นำมาทำ quality audit, EDA, fit preprocessing, prediction, scoring หรือเลือกสมมติฐาน
การมีไฟล์ dataset ในเครื่องไม่ใช่การอนุมัติให้อ่านทุกช่วงเวลา หากยังไม่อนุมัติขอบเขต
อ่าน ให้ตรวจได้เฉพาะเอกสาร รายชื่อไฟล์ และ schema metadata ที่ไม่เปิดค่าข้อมูล

ผลส่งมอบท้ายเวอร์ชันคือ candidate/config ที่ freeze พร้อมรายงานผล validation
ไม่รวม `confirm-predict`, `confirm-score`, การเปิด `S2_SEALED`, deployment หรือ live test
การพัฒนา Task 1/2 เป็นงานนอกขอบเขตนี้

## เอกสารที่ใช้และเวลาเปิดอ่าน

| เอกสาร | เปิดเมื่อ | หน้าที่ |
|---|---|---|
| `MILESTONES.md` | เริ่มและจบชุดงาน | ขั้นปัจจุบัน ขอบเขต เกณฑ์จบ และจุดตัดสินใจ |
| `PROTOCOL.md` — ยังไม่สร้าง | ก่อน audit, EDA หรือทดลอง | Prediction spec, data zones, กติกาทดลอง/ประเมิน และ change control |
| `IMPLEMENTATION.md` — ยังไม่สร้าง | ก่อนเขียนหรือแก้โค้ด | โครงสร้าง pipeline, interface, leakage checks และคำสั่งตรวจสอบ |
| `final_report_v4.md` — สร้างใน M5 | สรุปผลหลัง freeze | รายงานผลและข้อจำกัด ไม่ใช่แหล่งกำหนดกฎใหม่ |

กติกา repository และ embargo ใช้จาก [AGENTS.md](../../../AGENTS.md)
เมื่อทำงานในแต่ละพื้นที่ อ่านเอกสารตาม context routing ที่ระบุไว้ที่นั่น

[Roadmap เดิม](task3_v4_roadmap.md) เป็น backlog ของแนวคิด ไม่ใช่รายการงานที่อนุมัติ
มีทั้งงานเปิด test/deployment และเหตุผลที่อ้างผล v3 ปะปนอยู่ ให้ย้ายเฉพาะแนวคิดด้านวิธีการ
ที่เจ้าของเลือกเข้า protocol/ทะเบียนสมมติฐาน โดยรักษา embargo ตาม AGENTS.md
และไม่ใช้ผล v3 ที่แทรกอยู่ใน roadmap เป็นเหตุผลปรับแบบ v4

## วิธีทำงานหนึ่งรอบ

1. เลือกงานย่อยจาก milestone ปัจจุบัน ระบุไฟล์ ขอบเขต สมมติฐาน และ verification ให้เจ้าของอนุมัติ
2. อ่านเฉพาะหัวข้อ protocol และ implementation ที่เกี่ยวข้อง หากกฎยังไม่มีหรือขัดกัน ให้ขอคำตัดสินก่อนงานที่พึ่งกฎนั้น
3. AI ทำ implementation และ verification ให้ครบชุดที่อนุมัติ บันทึก config/run ID และหลักฐานที่ทำซ้ำได้
4. ส่งผลให้เจ้าของตัดสินเมื่อถึง gate หรือพบข้อยกเว้น ไม่ขออนุมัติซ้ำสำหรับขั้นตอนภายในขอบเขตเดิม
5. อัปเดตสถานะและลิงก์หลักฐานเมื่อได้รับอนุมัติขอบเขตการอัปเดตนั้น ปิด milestone เมื่อครบเกณฑ์และเจ้าของยอมรับ

สถานะใช้ `NOT_STARTED`, `IN_PROGRESS`, `AWAITING_DECISION`, `DONE`
หากมีขอบเขตใหม่หรือเปลี่ยนกติกา ให้หยุดเฉพาะงานที่เกี่ยวข้องเพื่อขออนุมัติ
การผ่าน gate ไม่ใช่การอนุมัติให้เริ่มแก้ไฟล์ของ milestone ถัดไปโดยอัตโนมัติ

## ภาพรวมและสถานะ

| ขั้น | ผลส่งมอบ | สถานะ | หลักฐาน / การอนุมัติ |
|---|---|---|---|
| M0 — Protocol และขอบเขตข้อมูล | กติกาที่เจ้าของอนุมัติ | AWAITING_DECISION | ยังไม่มี protocol ที่อนุมัติ |
| M1 — Data quality | Quality report และ disposition ของข้อผิดปกติ | NOT_STARTED | — |
| M2 — Pipeline และ baseline | Pipeline ที่รันครบและผ่าน leakage checks | NOT_STARTED | — |
| M3 — EDA และทะเบียนสมมติฐาน | ชุดทดลองและงบที่อนุมัติก่อนรัน | NOT_STARTED | — |
| M4 — Controlled experiments | ผล validation และข้อสรุปแต่ละสมมติฐาน | NOT_STARTED | — |
| M5 — Freeze และ final report | Candidate/config ที่ freeze และ `final_report_v4.md` | NOT_STARTED | — |

## M0 — Protocol และขอบเขตข้อมูล

**เป้าหมาย:** กำหนดสิ่งที่อ่านได้ ทดลองได้ และใช้ตัดสินใจได้ก่อนเข้าถึงแถวข้อมูล

งานย่อย:

1. ร่าง `PROTOCOL.md` โดยแยกข้อที่เจ้าของอนุมัติแล้วออกจากข้อที่ยัง `PENDING`
2. กำหนด data zones พร้อมวันเริ่ม/สิ้นสุด ขอบเขตการอ่าน และการใช้งานของแต่ละช่วง
   ตรวจสถานะว่าเคยถูกใช้ตัดสินใจแล้วหรือไม่ ไม่เรียกช่วงที่เคยใช้ว่า unseen
3. กำหนดขอบเขต M1 และ M2 ล่วงหน้า เพื่อให้การ audit และ baseline ไม่กลายเป็นการทดลองนอกทะเบียน
4. อนุมัติโครงหลัก protocol ก่อน M1 ส่วนรายการทดลอง M3–M4 ค่อยลงทะเบียนภายใต้กติกานี้

รายการตัดสินใจที่ต้องปิดใน protocol:

| หัวข้อ | สิ่งที่ต้องระบุ | สถานะ |
|---|---|---|
| Target | ราคาที่ทำนาย แหล่ง label วันเป้าหมาย หน่วย และการแปลงกลับถ้าใช้ residual/normalized target | PENDING |
| Prediction time | เลือก cutoff ให้ตรงข้อกำหนด; แก้ความขัดกันระหว่าง 15:45 กับ 15:59 พร้อมนิยาม bar availability | PENDING |
| Data zones | Train/development validation/final test พร้อม boundary แบบ inclusive/exclusive และสิทธิ์อ่าน | PENDING |
| Quality/EDA | Checks และขอบเขตข้อมูลที่แต่ละ check ใช้ได้; EDA ใดใช้กำหนดแบบได้; การจัดการข้อยกเว้น | PENDING |
| Validation | Chronological folds, inner tuning, label availability และวิธีเทียบวันชุดเดียวกันระหว่าง timeframe | PENDING |
| Metrics | Metric หลัก/รอง baseline เกณฑ์เลือก candidate และกรณีไม่มี candidate ผ่าน | PENDING |
| Experiment control | งบ specs/fits/seeds, stopping rule, hypothesis registration และวิธีแก้แผนหลังเห็นผล development | PENDING |
| M2 baseline | Resolution, feature ขั้นต้น, baseline และโมเดลง่ายหนึ่งตัวที่อนุมัติ พร้อมงบและ checks | PENDING |

**เกณฑ์จบ:** เจ้าของอนุมัติ protocol revision ที่ระบุได้แน่นอน รายการข้างต้นไม่มีช่องว่าง
ที่ขวาง M1/M2 และทุก stage มีขอบเขตอ่านที่กัน final test ออกได้

**หลักฐาน:** ลิงก์ protocol revision และบันทึกการอนุมัติ ไม่ใช้คำว่า “น่าจะตาม v3” แทนกติกา

## M1 — Data quality

**เป้าหมาย:** ตัดสินว่าข้อมูลส่วนที่อนุญาตพร้อมใช้ตาม protocol หรือมีข้อจำกัดอะไร

Input: [Master dataset 1min/5min](../../../data/final_data/master_dataset_1min_&_5min/README.md)
ตรวจรายละเอียดจาก README ต้นทางเมื่อทำงาน ไม่ถือว่า clean status เป็นการรับรอง model readiness

งานย่อย:

1. ทำรายการ source/schema/provenance แล้วตรวจวิธีอ่านแบบ bounded ก่อนเริ่ม audit
   สำหรับการเขียนโค้ด ให้ร่างและอนุมัติหัวข้อที่เกี่ยวข้องใน `IMPLEMENTATION.md` ก่อน
2. ตรวจเฉพาะช่วงที่อนุญาต: timestamp/timezone, bar start/end, session/calendar,
   duplicate, missing, OHLC, volume/tick volume และ coverage ต่อ symbol/timeframe
3. ตรวจ M5 aggregation เทียบ M1 ซึ่งเป็นต้นทางเดียวกัน พร้อมแยก partial buckets
   และ closing-label semantics; ใช้การตรวจนี้ยืนยัน transformation ไม่ใช่ cross-source price accuracy
4. สรุปผลกระทบต่อ cutoff, usable days, feature families และการใช้ peer symbols
   แยก missing trade ออกจาก missing feed เท่าที่หลักฐานรองรับ ไม่เติมข้อมูลโดยอัตโนมัติ
5. เสนอ disposition เช่น ใช้ได้, ตัดออก, หรือหยุดรอหลักฐาน พร้อมเหตุผลให้เจ้าของอนุมัติ

**เกณฑ์จบ:** Checks ที่ลงทะเบียนรันครบ ปัญหาทุกข้อมี disposition และไม่มี blocker
ที่ขวาง scope ของ M2; เจ้าของอนุมัติ dataset scope/ข้อยกเว้นก่อน M2 และไม่แก้ input ต้นฉบับ

**หลักฐาน:** Quality report, รายการช่วง/ไฟล์ที่อนุญาต, lineage ของข้อมูลที่ใช้ และ decision record
ผล audit ต้องไม่เปิดเผยสถิติของ final test แม้เป็นเพียง aggregate

## M2 — Pipeline และ baseline

**เป้าหมาย:** ได้เส้นทางใช้งานขั้นต่ำที่ตรวจสอบได้ ก่อนเพิ่มจำนวนการทดลอง

งานย่อย:

1. อนุมัติ `IMPLEMENTATION.md` ส่วน loader, feature/target construction, preprocessing,
   training, evaluation และ prediction ให้มี interface และ checks ที่ตรวจได้
2. สร้างเส้นทาง bounded load → quality gate → as-of features/target → chronological
   validation → baseline/โมเดลง่าย → metrics และ prediction artifacts ตาม M0
3. เก็บค่าทดลองใน config พร้อม data/code version, periods, seed, parameters และ run ID
   ให้ logic เรียกจาก script/module ได้ และใช้ pipeline เดิมต่อใน M4
4. ตรวจ preprocessing fit เฉพาะ training ของแต่ละ fold รวมถึง inner tuning,
   feature cutoff, target isolation, baseline alignment และ reproducibility
5. ทดสอบ full-vs-truncated และ future perturbation ด้วยข้อมูลสังเคราะห์หรือช่วงที่อนุญาต
   โดยไม่อ่าน final test มาเป็น fixture; การเปลี่ยนข้อมูลหลัง cutoff ต้องไม่เปลี่ยน feature/prediction ณ cutoff

**เกณฑ์จบ:** ทั้งสองหุ้นรันครบตาม spec ที่อนุมัติ มี baseline และผล validation ของโมเดลง่าย
ผ่าน leakage checks และการตรวจที่ repository กำหนด ผลที่ทำซ้ำตรงตาม tolerance ใน protocol

**หลักฐาน:** Config/run record, ผล checks, prediction/metric artifacts และคำสั่ง rerun
เจ้าของรับผล M2 ก่อนเปิดชุดทดลองเพิ่มเติม; คะแนนไม่ดีไม่ใช่เหตุให้ข้าม leakage gate

## M3 — EDA และทะเบียนสมมติฐาน

**ขอบเขต:** ทำ EDA เฉพาะข้อมูลและคำถามที่ M0 อนุญาต แยกสิ่งที่สำรวจพบออกจาก
สมมติฐานที่ลงทะเบียนก่อนทดลอง การดูผล validation ต้องบันทึกว่าใช้ตัดสินใจอะไร

**เกณฑ์จบ:** เจ้าของอนุมัติชุดทดลองก่อนรัน โดยแต่ละ hypothesis มี ID, เหตุผล,
สิ่งที่จะเปลี่ยน, comparator, data/folds, metrics, เกณฑ์ตัดสิน และงบทดลอง
ลงรายละเอียดขั้นนี้หลัง M1/M2 ไม่คัดลอก config ladder ทั้งหมดมาเป็นข้อบังคับ

**หลักฐาน:** EDA report และ hypothesis registry revision ที่อนุมัติ

## M4 — Controlled experiments

**ขอบเขต:** ทดลอง data resolution → feature families → models ตามทะเบียน
เมื่อเปรียบเทียบ resolution ให้คงวันและ cutoff เดียวกัน; หากทดลองเปลี่ยน cutoff
ให้เป็นคนละสมมติฐานที่อนุมัติ เพื่อแยกผลจากการได้ข้อมูลใหม่กว่า

**เกณฑ์จบ:** ทุก trial มี config/run record และ verdict; failures และผลลบถูกเก็บด้วย
ผ่าน checks ที่เกี่ยวข้อง เลือก candidate แยกหุ้นด้วยกฎ validation ที่อนุมัติ และจบตามงบ/stopping rule
สมมติฐานใหม่หลังเห็นผลต้องผ่าน change control ก่อนรัน

**หลักฐาน:** Experiment ledger ที่สร้างจาก run, ตารางเทียบกับ baseline และคำตัดสินของเจ้าของ

## M5 — Freeze และ final report v4

**ขอบเขต:** Freeze candidate specification/config, feature set, preprocessing และ evaluation
revision พร้อมคำตัดสินรายหุ้น แล้วเขียน `final_report_v4.md` จากหลักฐาน M1–M4

**เกณฑ์จบ:** รายงานมี data quality, วิธีทดลอง, baseline, ผล validation,
รายการ trial/ข้อยกเว้น, leakage checks, ข้อจำกัด และวิธีทำซ้ำ ระบุชัดว่า validation
ถูกใช้เลือกแบบและยังไม่มี final-test evidence; หากไม่มี candidate ผ่าน ให้รายงานตามกฎ M0
ตรวจ access evidence ว่า pipeline ใช้เฉพาะช่วงที่อนุญาต โดยไม่เปิด final test เพื่อตรวจยืนยัน

**หลักฐาน:** Freeze record, config/run references และ final report ที่เจ้าของรับรอง
จบ v4 ตรงนี้ งานประเมิน final test ในอนาคตต้องเป็นขอบเขตใหม่ที่เจ้าของอนุมัติแยกต่างหาก
