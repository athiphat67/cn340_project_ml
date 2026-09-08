# Task 3 v4 — Milestones

สถานะ: **M0–M3 ปิดครบ · M4 พร้อมเริ่มเมื่อ P3 เสร็จ**

เจ้าของการตัดสินใจ: Big · วันที่ร่าง: 2026-09-05 · อัปเดต gate M2/M3: 2026-09-07 (S31)

## เริ่มอ่านตรงนี้

- ขั้นปัจจุบัน: **M4 — เงื่อนไข P1–P6 ปิดครบ เริ่มรันการทดลองได้**
  M0 ปิดตาม S25 · M1 ปิดตาม S28 · M2 ปิดตาม S31 · M3 ปิดตาม S30 (ทั้งหมด 2026-09-07)
  ขอบเขตที่รับรองคือ **`S1_READY / S0_BLOCKED`** — arm `A2_S0S1` ยังทำไม่ได้จนกว่าจะมี snapshot ของ S0
- **ค่าทุกค่าที่ M4 ต้องใช้ล็อกครบแล้ว** — `m1_accepted_values.json` (staleness `120` s ·
  `min_coverage` `208` แท่ง · `label_lag` `1` วันทำการ · unusable/no-prediction dates) ·
  [`m2_frozen_values.json`](registries/m2_frozen_values.json) (D04/D06/D07/D08 รวม tie-break,
  tolerance, seeds, CI rule) · [`m3_hypotheses.json`](registries/m3_hypotheses.json)
  (16 ผู้สมัครต่อหุ้น, inner CV, ประชากรที่ให้คะแนน)
  **แก้ค่าใดค่าหนึ่งหลังเห็นคะแนน M4 = revision ใหม่ ไม่ใช่การแก้ไข**
- **กติกาความครบถ้วนสลับแล้ว** — `coverage_rule_in_force` เป็น `calibrated_training_p05`
  ตั้งแต่ P3 เป็นต้นไป · เลข M2 ที่รันไปแล้วไม่แก้ · `coverage_rule_history` ใน registry และ
  `coverage_rule` ใน `run_report.json` ของแต่ละ run บอกว่ารอบไหนใช้กติกาไหน
- สูตร feature ครบทั้ง F0–F4 (64 ตัว) ใน [FEATURES.md](FEATURES.md) · D06 APPROVED ตาม S31
- Q10 corporate-action ledger: ใช้ Yahoo `events.dividends` แหล่งเดียว (M1 พบว่า SETSMART `prior`
  เป็นราคาปิดวันก่อน ไม่ใช่ค่าปรับปันผล) ครอบเฉพาะปันผลเงินสด · รายงาน M5 ต้องระบุตรง ๆ
- S26 (`v4-protocol-draft-21`, 2026-09-07) อนุมัติ session schedule ของ SET, ให้ Q03 ใช้ SETSMART
  เป็น calendar evidence และเทียบ close ของแท่งสุดท้าย, ตัด `2021-04-01`, รับ staleness `120` s
  และ `min_coverage` `208` แท่ง — ค่าทั้งหมดอยู่ใน [`registries/m1_accepted_values.json`](registries/m1_accepted_values.json)
  `label_lag` ยัง PENDING
- S27 (`v4-protocol-draft-22`, 2026-09-07) ปิดสองข้อสุดท้ายของ M1: 13 symbol-days ที่ติด
  `CLOSE_MISMATCH` เป็น `NO_PREDICTION` (ไม่มี origin/target แต่แท่งยังอยู่ในประวัติ)
  และ `label_lag = 1` วันทำการ ในฐานะสมมติฐานตาม S10 ไม่ใช่ค่าที่วัดได้
- D01–D09 อนุมัติระดับแนวทางตาม S21 (`v4-protocol-draft-14`); รายละเอียดก่อนรันยังต้องปิด ไม่ถือว่า M0/M1 ผ่าน
- งบการทดลองเต็มที่ตาม S22 (`v4-protocol-draft-15`); ไม่มีเพดาน specs รวมเพื่อประหยัด compute แต่ต้องลงทะเบียน search/fits/seeds และ stopping rule ต่อชุดก่อนรัน
- ตารางห้ารอบตาม S23 (`v4-protocol-draft-16`): reference 30 KBANK + 18 ADVANC configs; ExtraTrees ensemble ห้า seeds; ไม่รวม baselines และยังไม่รันทดลอง
- S24 (`v4-protocol-draft-17`) ยืนยัน split/stage permissions ใน protocol §4.7 และ leakage gates ครบ D01–D09 ใน §10.1; เป็นกติกาก่อนรัน ไม่ใช่หลักฐานว่า tests ผ่านแล้ว
- Training audit bounds และ checks Q01–Q09 อนุมัติแล้วตาม S17 (`v4-protocol-draft-10`, 2026-09-06); รายละเอียดอยู่ใน protocol §3.1/§3.5
- แผนเตรียม M1 ทั้ง 12 ข้ออนุมัติตาม S18 (`v4-protocol-draft-11`); เริ่ม S1 ก่อนและใช้จุดหยุดตาม protocol §3.6
- วิธีเตรียม bounded S1 snapshot อนุมัติตาม S20 (`v4-protocol-draft-13`); ยังไม่อนุมัติเขียนหรือรันสคริปต์
- มีการอนุมัตินโยบายบางส่วนแล้วตามตารางตัดสินใจใน protocol; ยังไม่ใช่การอนุมัติให้รันทุก milestone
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
| [PROTOCOL.md](PROTOCOL.md) — ร่างที่อนุมัติบางนโยบายแล้ว | ก่อน audit, EDA หรือทดลอง | Prediction spec, data zones, กติกาทดลอง/ประเมิน และ change control |
| [IMPLEMENTATION.md](IMPLEMENTATION.md) — DRAFT ครบ M1 (2026-09-06) | ก่อนเขียนหรือแก้โค้ด | Snapshot spec, interface/signatures, Q01–Q10 map, output schemas, test registry T-01…T-27 |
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
| M0 — Protocol และขอบเขตข้อมูล | กติกาที่เจ้าของอนุมัติ | **DONE** | S25 (2026-09-06) ปิดห้าข้อเสนอ; เกณฑ์ครบตาม protocol §1.2 · `v4-protocol-draft-20` |
| M1 — Data quality | Quality report และ disposition ของข้อผิดปกติ | **DONE** | S28 (2026-09-07) รับรอง **`S1_READY / S0_BLOCKED`** · Q01–Q10 PASS บน `s1_calib_004` · run `20260906T175319Z-dc3fb7` · `v4-protocol-draft-23` |
| M2 — Pipeline และ baseline | Pipeline ที่รันครบและผ่าน leakage checks | **DONE** | S31 (2026-09-07) รับผลตามที่รัน · 540 fits · gates PASS · run `20260907T054524Z-3f6e04` + รันซ้ำตรงทุกบิต · ค่าที่ pin อยู่ใน `m2_frozen_values.json` (S29) |
| M3 — EDA และทะเบียนสมมติฐาน | ชุดทดลองและงบที่อนุมัติก่อนรัน | **DONE** | S30 (2026-09-07) · `EDA_SCOPE.md` + `HYPOTHESES.md` รุ่น 2 + FEATURES.md ภาค F4 · EDA run `20260907T074427Z-485e9e` · ค่าที่ล็อกอยู่ใน `m3_hypotheses.json` |
| M4 — Controlled experiments | ผล validation และข้อสรุปแต่ละสมมติฐาน | **DONE** | อ่าน F3 แล้วครั้งเดียว run `20260907T193624Z-73054a` · **แพ้ `B1_DRIFT` ทั้งสองหุ้น** · BH reject 0/20 · [จังหวะที่ 1](M4_STAGE1_REPORT.md) · [จังหวะที่ 2](M4_STAGE2_REPORT.md) |
| M5 — Freeze และ final report | Candidate/config ที่ freeze และ `final_report_v4.md` | **DONE** | S32 (2026-09-08) · [`final_report_v4.md`](../final_report_v4.md) · freeze record [`m5_freeze.json`](registries/m5_freeze.json) · **ไม่มี candidate ผ่าน — `B1_DRIFT` ยืน** · final test ไม่เคยถูกเปิด |

## M0 — Protocol และขอบเขตข้อมูล

**เป้าหมาย:** กำหนดสิ่งที่อ่านได้ ทดลองได้ และใช้ตัดสินใจได้ก่อนเข้าถึงแถวข้อมูล

งานย่อย:

1. ร่าง `PROTOCOL.md` โดยแยกข้อที่เจ้าของอนุมัติแล้วออกจากข้อที่ยัง `PENDING`
2. กำหนด data zones พร้อมวันเริ่ม/สิ้นสุด ขอบเขตการอ่าน และการใช้งานของแต่ละช่วง
   ตรวจสถานะว่าเคยถูกใช้ตัดสินใจแล้วหรือไม่ ไม่เรียกช่วงที่เคยใช้ว่า unseen
3. กำหนดขอบเขต M1 และ M2 ล่วงหน้า เพื่อให้การ audit และ baseline ไม่กลายเป็นการทดลองนอกทะเบียน
4. อนุมัติโครงหลัก protocol ก่อน M1 รวมลำดับ training audit → threshold approval → validation
   ตาม protocol §3.1; ค่า threshold ที่ต้องมีหลักฐานให้เป็น exit gate ของ M1 ไม่บังคับให้เดาก่อน audit

รายการตัดสินใจที่ต้องปิดก่อนงานที่พึ่งกติกานั้น ใช้สถานะล่าสุดจากตารางตัดสินใจใน protocol
รายละเอียด M2 ที่ไม่กระทบ audit ไม่ขวาง M1 แต่ต้องปิดก่อนเริ่ม M2:

| หัวข้อ | สิ่งที่ต้องระบุ | สถานะ |
|---|---|---|
| Target | Raw daily close ผ่าน closing gap บน 1min ตาม S21; availability/fallback details ยังต้องปิด | ดู D01 |
| Prediction time | Cutoff และ historical availability ตาม S04/S10; ยังต้องยืนยัน semantics และ label lag | ดู D01 |
| Data zones | Zones/folds ยืนยันตาม S21; fit registry และสิทธิ์รันแยก | ดู D03 |
| Quality/EDA | Audit registry/bounds อนุมัติตาม S17; ยังต้อง pin input manifest/อนุมัติรัน; threshold จาก training-only audit; EDA แยก D05 | ดู D02/D05 |
| Validation | Expanding training/frozen blocks; calendar/lag/inner registry ยังต้อง pin | ดู D03 |
| Metrics | RMSE primary; MAE/tails/skill/uncertainty ตาม S21; numerical selection rules ยังต้อง pin | ดู D08 |
| Experiment control | Ladder ห้ารอบ; งบ specs/fits/seeds/stopping rule จากทะเบียนจริงก่อนรัน | ดู D05/D07 |
| M2 baseline | B0_RW/B1_DRIFT/B2_OLS_F0 และ Ridge/ExtraTrees บน 1min พร้อม reference features/parameters | ดู D06/D07 |

**เกณฑ์จบ M0 สำหรับเข้า M1:** เจ้าของอนุมัติ protocol revision/read scope/check registry
และ training calibration bounds ที่ระบุได้แน่นอน ทุก audit stage กัน final test ออกได้
รายการที่รอข้อมูลมีวิธีหา evidence และ gate ชัดตาม protocol §3 ไม่ให้ pending เหล่านั้นกลายเป็น default
การผ่าน gate นี้ไม่อนุญาตให้รัน M2 ก่อนปิดกติกา validation/model ที่เกี่ยวข้อง

**หลักฐาน:** ลิงก์ protocol revision และบันทึกการอนุมัติ ไม่ใช้คำว่า “น่าจะตาม v3” แทนกติกา

## M1 — Data quality

**เป้าหมาย:** ตัดสินว่าข้อมูลส่วนที่อนุญาตพร้อมใช้ตาม protocol หรือมีข้อจำกัดอะไร

Input: ใช้ `1m/` ของ [Master dataset 1min/5min](../../../data/final_data/master_dataset_1min_&_5min/README.md)
ตาม S09 ใน protocol; การทดลอง 5min เลื่อนไว้ภายหลัง
ตรวจรายละเอียดจาก README ต้นทางเมื่อทำงาน ไม่ถือว่า clean status เป็นการรับรอง model readiness
ใช้คำว่า `1min` สำหรับ bar resolution; M1 ในเอกสารนี้หมายถึง milestone ตรวจข้อมูล
ลำดับรอบแรกและจุดหยุดใช้ S18 ใน protocol §3.6: S1 ก่อน, report/ledger เท่านั้น, รอคำตัดสินก่อน validation/M2

งานย่อย:

1. Pin source/schema/provenance และ output paths ตาม Q01–Q09 ใน protocol §3.5
   แล้วเตรียม bounded S1 snapshot ตาม S20 ก่อนเริ่ม audit ภายใน bounds S17 ใน §3.1
   สำหรับการเขียนโค้ด ให้ร่างและอนุมัติหัวข้อที่เกี่ยวข้องใน `IMPLEMENTATION.md` ก่อน
2. ตรวจเฉพาะช่วงที่อนุญาต: timestamp/timezone, bar start/end, session/calendar,
   duplicate, missing, OHLC, volume/tick volume และ coverage ต่อ symbol/timeframe
3. ทำ training-only audit และเสนอ staleness threshold ตาม protocol §3.1 ให้เจ้าของอนุมัติ
   ก่อนใช้กฎคงที่ตรวจ validation; ตรวจ 1min completeness และ closing-label semantics ด้วย
4. สรุปผลกระทบต่อ cutoff, usable days, feature families และการใช้ peer symbols
   แยก missing trade ออกจาก missing feed เท่าที่หลักฐานรองรับ ไม่เติมข้อมูลโดยอัตโนมัติ
5. เสนอ disposition เช่น ใช้ได้, ตัดออก, หรือหยุดรอหลักฐาน พร้อมเหตุผลให้เจ้าของอนุมัติ

**เกณฑ์จบ:** ใช้ acceptance S16 ใน protocol §3.4 พร้อม threshold/evidence ที่จำเป็นก่อน M2
เจ้าของรับรอง scope ที่พร้อม; หากรับรองเฉพาะ S1 ให้คง S0/history-comparison gate เป็น blocked
และไม่ประกาศว่าพร้อมครบทุก arm

**ปิดแล้วตาม S28 (2026-09-07):** รับรอง `S1_READY / S0_BLOCKED` — รายละเอียดเกณฑ์ต่อข้อและ
สิ่งที่การรับรองนี้ **ไม่** ครอบ อยู่ใน protocol §3.11

**หลักฐาน:** Quality report, usable/unusable date registry, coverage, รายการช่วง/ไฟล์ที่อนุญาต,
training calibration/threshold decision, lineage ของข้อมูลที่ใช้ และ decision record
ผล audit ต้องไม่เปิดเผยสถิติของ final test แม้เป็นเพียง aggregate

### ผลการรัน (รอบล่าสุด 2026-09-07 หลัง S27)

Run directory อยู่ใต้ `artifacts/task3/v4/m1/` ซึ่ง `.gitignore` กันไว้ตาม §7 จึงสรุปย่อไว้ที่นี่:

| รายการ | ผล |
|---|---|
| Snapshot | `s1_calib_004` = `READY` · 7,354 units · 630,374 rows · field-equality 22,060 rows PASS |
| Q01–Q10 | **PASS ครบทั้งสิบ** |
| Clock corroboration | `metatrader5` 1,213/1,226 วันตรง independent close ±0.01 THB (98.94%) → CORROBORATED |
| Coverage | bars/day p50 262 · missing ในช่วง session p50 14 นาที · OUTAGE_SUSPECTED 16 วัน · ต่ำกว่า `min_coverage` 117 วัน |
| Origin | ไม่มีวันที่ขาด origin |
| Q10 | 10 events **CONFIRMED ทั้งหมด** · non-cash suspects 0 |

ข้อค้นพบและสถานะ:

1. ~~Q03 blocker~~ — ปิดด้วย S26 (session schedule + calendar + close corroboration)
   และ S27 (13 symbol-days เป็น `NO_PREDICTION`)
2. ~~2021-04-01~~ — ตัดแล้วตาม S26 ทั้งสี่ symbols
3. **SETSMART `prior` = previous close** ไม่ใช่ค่าปรับปันผล → cash cross-check ของ Q10 ใช้ field นี้ไม่ได้
   ตกกลับไปใช้ Yahoo อย่างเดียวตาม §6 ขั้น 2 · ต้องเขียนข้อจำกัดนี้ลง final report
4. **`eod_Y` เท่ากับ `eod_N` ทุกวันใน S1** → ไม่มี split/par change ในช่วงนี้ ratio detector
   จึงยังไม่มี positive control ที่พิสูจน์ว่าใช้ได้จริง
5. **A1/A3 พร้อม** — Gold/Silver มีครบ 613 วันเท่ากันทั้งสอง symbol ไม่มีวันที่ต่างกัน

ตารางเวลาใน S26 ร่างแรกผิดสองจุดและ audit จับได้ทั้งคู่ (ขอบ `bar_end` ที่ 16:41 และ
pre-open call รอบบ่าย 14:00–14:29) — รายละเอียดใน protocol §3.9

## M2 — Pipeline และ baseline

ขอบเขต reference รอบแรกใช้ baselines สามตัวและ Ridge/ExtraTrees ตาม protocol §8/S21
ก่อนรันต้องมีสูตร 1min และ registry ที่อนุมัติ การทดสอบ feature families/peers และ models ใหม่
เดินตาม ladder ห้ารอบใน protocol ไม่ขยายการทดลองจากสถานะ M2 โดยอัตโนมัติ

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

### สิ่งที่ทำไปแล้ว (2026-09-07) — รับผลแล้วตาม S31

**ค่าที่ D04/D06/D07/D08 เปิดไว้ ถูก pin ก่อนรันครั้งแรก** ใน
[`registries/m2_frozen_values.json`](registries/m2_frozen_values.json) — agent เลือกภายใต้คำสั่ง
ของเจ้าของเมื่อ 2026-09-07 (S29) และเจ้าของเซ็นรับตาม S31 วันเดียวกัน
รายละเอียด implementation อยู่ใน [IMPLEMENTATION.md §11](IMPLEMENTATION.md)

| รายการ | ค่า/ผล |
|---|---|
| Snapshot | `s1_dev_001` `2021-01-04`..`2025-08-25` · READY · 13,480 units · 1,176,863 rows · field-equality 40,438 rows PASS |
| Arm | `A1_S1` เท่านั้น (A2 ติด S0, A3 เป็นงาน M4) · training label = Gold · scoring = Gold |
| Feature sets ที่ให้คะแนน | `FS0` (11) และ `FS1` (32) · สูตรทั้ง 44 ตัวถูกสร้างและตรวจครบ |
| Rows | หุ้นละ 1,124 วัน · scorable KBANK 1,055 / ADVANC 1,052 · first usable `2021-04-02` (warm-up 61 วัน) |
| Blocks | หุ้นละ 27 fit blocks (18 วันทำการ) · training pool 543 → 1,027 แถว |
| Fits | 540 · Gate L-D01/L-D01-target/L-D08 **PASS ทั้งหมด** |
| Reproducibility | รันซ้ำทั้งชุด (`20260907T055540Z-3f6e04`) ได้ metric ทั้ง 1,960 ค่า **ตรงกันทุกบิต** (ต่างสุด `0.0`, tolerance `1e-9`) |
| Coverage ต่อ fold | 0.988–1.000 · ตัดออก 4 วันรวมสองหุ้น ทั้งหมดเป็น `ORIGIN_STALE` และตัดพร้อมกันทุก spec |

ผล validation (RMSE ราคา 2 ตำแหน่ง, pooled ทั้งสาม folds, ประชากรเดียวกันทุก spec):

| หุ้น | Set | B0_RW | B1_DRIFT | B2_OLS_F0 | RIDGE | ET_ENS5 | ผู้ชนะตามกฎ D08 |
|---|---|---:|---:|---:|---:|---:|---|
| KBANK | FS0 | 0.4985 | 0.4984 | 0.4987 | 0.4987 | 0.5014 | **ไม่มีใครผ่าน** |
| KBANK | FS1 | 0.4985 | 0.4984 | 0.4987 | 0.4779 | **0.4744** | ET_ENS5 |
| ADVANC | FS0 | 1.1333 | 1.1346 | 1.1219 | 1.1251 | 1.1273 | B2_OLS_F0 |
| ADVANC | FS1 | 1.1333 | 1.1346 | 1.1219 | 1.1065 | **1.1016** | ET_ENS5 |

- Paired block bootstrap เทียบ B1 (block 18 วัน, 10,000 replicates, seed `20260907`):
  KBANK/FS1 ET `-0.0234` CI `[-0.0366, -0.0085]` · ADVANC/FS1 ET `-0.0738` CI `[-0.1517, -0.0050]`
  ทั้งสองไม่คร่อมศูนย์ ส่วน FS0 คร่อมศูนย์ทุกตัว
- **Slice ที่ลงทะเบียนไว้ก่อนเห็นผลทำงานตามที่คาด:** วัน `y = 0` baseline ได้ RMSE `0.0000`
  โดยนิยาม (B0 ทำนาย `L` พอดี) ส่วนโมเดลได้ `0.15`; วันที่ราคาขยับโมเดลชนะ
  (KBANK `0.6087` เทียบ B1 `0.6542`) ตัวเลข pooled จึงเป็นค่าเฉลี่ยของสองสถานการณ์ที่ต่างกันมาก
- ไม่มีผลที่ดีเกินคาดจนน่าสงสัย leak: skill สูงสุด 9.5% และชุดควบคุม `FS0` แพ้ baseline
  ตามที่ชุดควบคุมควรเป็น

**Data-quality findings (FEATURES.md §9 บังคับให้รายงานเมื่อ impute เกิน 20%):**

| Feature | ADVANC | KBANK | เหตุ |
|---|---:|---:|---|
| `f1_rms_ratio` | 47.7% | 26.8% | `LOW_COVERAGE` |
| `f0_rms_intraday` | 37.7% | — | `LOW_COVERAGE` |
| `f1_rms_60m` | 34.3% | 21.0% | `LOW_COVERAGE` |
| `f3_wav_*` (ห้าตัว) | 24.7% | — | `WINDOW_UNDERFLOW` |

สาเหตุคือแท่ง 1min หายเป็นกลุ่มในช่วงเงียบ (11:20–12:15 และ 14:30–14:44) ซึ่งเป็นข้อมูลจริง
ไม่ใช่บั๊กของนาฬิกา — grid 10 tm ต้องการนาทีเจาะจง จึงอ่อนไหวกว่าค่าเฉลี่ยทั้งวัน
`f0c_ca_window_open` เป็น zero-variance ทั้ง split ตามที่ FEATURES.md คาดไว้ · เก็บคอลัมน์ไว้ตาม S25

### สามข้อค้าง — ปิดแล้วตามคำสั่งเจ้าของ 2026-09-07

**ข้อ 1 · เกณฑ์ความครบถ้วนต่อหน้าต่าง — ปิดแบบสองจังหวะ**

วัดจาก **ช่วงฝึกสอนอย่างเดียว** (`2021-04-02`..`2023-07-13`, 1,100 symbol-days) ด้วย estimator
เดียวกับที่ M1 ใช้หาค่า 208 แท่ง คือ p05 ของการแจกแจงในช่วงฝึกสอน:

| หน้าต่าง | p05 ที่วัดได้ | เกณฑ์เดี่ยว 0.7647 ตัดไปกี่ % |
|---|---:|---:|
| กริดทั้งวัน (`f0_rms_intraday`) | 0.5652 | 21.45% |
| กริด 60 นาที (`f1_rms_60m`) | 0.5000 | 22.64% |
| แท่งในหน้าต่าง 120 นาที (`f1_slope/r2/z`) | 0.7521 | 5.91% |

เกณฑ์เดี่ยวเหมาะกับหน้าต่างที่นับแท่งทุกนาที (ตัด 5.91% ≈ ตามเจตนา) แต่เข้มเกินไปสี่เท่า
กับหน้าต่างกริดที่ต้องการนาทีเจาะจง 24 จุด เพราะนาทีที่หายกระจุกในช่วงตลาดเงียบ

- **เลข M2 ที่รันไปแล้วไม่แก้** — ยังใช้ `reference_2026_09_07` (0.7647) ตามที่รันจริง
  การย้อนไปเปลี่ยนเกณฑ์แล้วรันใหม่หลังเห็นคะแนน คือสิ่งที่ §6 ห้าม
- **ค่าใหม่ `calibrated_training_p05` ล็อกไว้ใช้กับ M3/M4** อยู่ใน `m2_frozen_values.json`
  ฟิลด์ `min_coverage_by_window` · config เลือกด้วย `coverage_rule_in_force`
  · บันทึก prior visibility ไว้ในฟิลด์เดียวกันแล้ว

**ข้อ 2 · กฎประชากร — ไม่ใช้ close-corroboration เลือกวัน แต่วัดแล้วรายงาน**

เกณฑ์นั้นต้องใช้ทั้งแท่งหลัง cutoff และตัว label เอง การเอามาเลือกวันให้คะแนนเท่ากับ
ให้คำตอบเลือกสนามสอบ · จึงแยกเป็น diagnostic ต่างหาก (`pipeline/m2/diagnostics.py`,
คำสั่ง `close-check`) ที่มี read plan ของตัวเอง เขียนไฟล์ของตัวเอง และไม่มี code path ไหนอ่านผลมันกลับ

**ผลที่วัดได้: 1,022 symbol-days ในช่วง validation ทั้งหมด ไม่มีวันไหนต่างจากราคาปิดทางการเกิน 0.01 บาท เลยแม้แต่วันเดียว**
13 วันที่ M1 เจออยู่ในช่วง calibration ทั้งหมด ข้อกังวลนี้จึงว่างเปล่าในทางปฏิบัติ

**ข้อ 3 · ปิด M2 ด้วย arm `A1_S1` และชุด `FS0`/`FS1` ตามที่รัน**

ladder รอบ 1 (A–E × สาม arm) เป็นงาน M4 ที่ต้องลงทะเบียนใน M3 ก่อน
การรันชุดที่เหลือตอนนี้จะทำให้การลงทะเบียนสมมติฐานอ่อนลง เพราะกลายเป็นการเขียนคำทำนายหลังรู้ผล
**ต้องบันทึกใน M3 ว่าเห็นผลของ `FS0`/`FS1` บน `A1_S1` ไปแล้ว** ตาม §4.5/§6

### ค่าที่เจ้าของเซ็นรับแล้ว — S30/S31 (2026-09-07)

`mae_non_inferiority_tolerance = 0.02` บาท · ลำดับ tie-break ห้าขั้น · `fit_block_length = 18`
วันทำการ ซึ่งอิงสมมติฐานวันหยุด SET 2026 (13 และ 23 ต.ค.) · seeds `[0,1,2,3,4]` และ parameters
อ้างอิงของ v3 (Ridge `alpha=10`, ExtraTrees 500/1.0/5/ไม่ bootstrap)

นี่คือ **P1** ในตารางเงื่อนไขก่อน M4 ของ [HYPOTHESES.md §2](HYPOTHESES.md) — ปิดแล้ว
สมมติฐานวันหยุด ต.ค. 2026 (**P2**) ยังต้องตรวจกับปฏิทิน SET ที่ประกาศจริงก่อน deploy
แต่ไม่ขวาง M4 เพราะ fold/inner CV ทั้งหมดอยู่ในอดีต

### สิ่งที่ M2 รอบนี้ไม่ครอบ

- ไม่มี inner tuning และไม่มี search — เป็นทางเลือกที่ §4.3 อนุญาตและประกาศไว้ใน D07
- ไม่แตะ S0 และไม่แตะ S2 · ขอบท้าย `2025-08-25` คือประตูที่กัน S2 ไว้
- ผล M2 นับเป็น development evidence ที่เห็นแล้ว เมื่อนำไปตั้งสมมติฐานใน M3 ต้องบันทึก
  prior visibility ตาม protocol §6 ข้อ 5

## M3 — EDA และทะเบียนสมมติฐาน

**ขอบเขต:** ทำ EDA เฉพาะข้อมูลและคำถามที่ M0 อนุญาต แยกสิ่งที่สำรวจพบออกจาก
สมมติฐานที่ลงทะเบียนก่อนทดลอง การดูผล validation ต้องบันทึกว่าใช้ตัดสินใจอะไร

**เกณฑ์จบ:** เจ้าของอนุมัติชุดทดลองก่อนรัน โดยแต่ละ hypothesis มี ID, เหตุผล,
สิ่งที่จะเปลี่ยน, comparator, data/folds, metrics, เกณฑ์ตัดสิน และงบทดลอง
ลงรายละเอียดขั้นนี้หลัง M1/M2 ไม่คัดลอก config ladder ทั้งหมดมาเป็นข้อบังคับ

**หลักฐาน:** EDA report และ hypothesis registry revision ที่อนุมัติ

### สิ่งที่ทำไปแล้ว (2026-09-07) — S30

| ผลส่งมอบ | ที่อยู่ |
|---|---|
| ขอบเขตการสำรวจ | [EDA_SCOPE.md](EDA_SCOPE.md) — อนุมัติก่อนเปิดดูข้อมูล |
| ทะเบียนสมมติฐาน | [HYPOTHESES.md](HYPOTHESES.md) รุ่น 2 · 16 ผู้สมัครต่อหุ้น · แทนที่ ladder `C20`–`C37` |
| ค่าที่ล็อกให้ M4 อ่าน | [`registries/m3_hypotheses.json`](registries/m3_hypotheses.json) |
| สูตร feature ใหม่ | [FEATURES.md](FEATURES.md) ภาค F4 — 20 สูตร + ชุด `f4q_*` พร้อมค่าทดสอบ |
| ตัวรันการสำรวจ | `pipeline/m3/` + `configs/m3_eda.yaml` |
| ผลการสำรวจ | `artifacts/task3/v4/m3/20260907T074427Z-485e9e/` รวม `eda_report.md` |

**รุ่น 2 แก้ความเอนเอียงที่รุ่น 1 มี:** รุ่น 1 เลือกชุด feature จากคะแนน outer fold แล้วรายงาน
fold เดิม ตัวเลขที่ได้จะเป็นค่าสูงสุดของตัวแปรสุ่ม 16 ตัว ไม่ใช่ผลงานของผู้ชนะ
รุ่น 2 ย้ายการเลือกทุกอย่างเข้า inner CV ของกองข้อมูลฝึกสอนแต่ละก้อน และเปลี่ยนสิ่งที่ส่งมอบ
จาก "spec ที่ชนะ" เป็น **กระบวนการ** พร้อมอ่าน F3 ครั้งเดียวหลัง freeze

**ประตูห้าบานที่ปิดด้วยหลักฐานจากช่วงฝึกสอน (612 วัน/หุ้น):**

| ประตู | ผล |
|---|---|
| การรับแท่งใกล้เคียง | **k = 1** · ADVANC กริดทั้งวัน 0.8968 → 0.9888 · อัตราติดธงใต้เกณฑ์เดิม 14.71% → 0.65% |
| `volume` / `tick_volume` | **ผ่าน** — 8,615 และ 1,237 ค่าที่ต่างกัน เป็นจำนวนเต็ม |
| `spread` | **ไม่ผ่าน** — 3–4 ค่าตลอด 142,438 แท่ง คงที่ทั้งวันใน 71 วัน · ห้าม feature ใดอ่าน |
| หุ้นเพื่อนที่เสนอเพิ่ม | **ไม่อยู่ใน snapshot** — ไฟล์ดิบของ SCB/TTB/TRUE มีอยู่ แต่ไม่ได้ถูกใส่ตอน build · เจ้าของตัดสินว่าไม่ build ใหม่ใน v4 |
| โครงขั้นราคา | **0.50 บาท** วัดได้และสอดคล้องทุกค่า · K = 4 (KBANK) / 6 (ADVANC) · เงื่อนไข P6 ตกไป |

**สิ่งที่ E7 ยืนยัน:** วันที่ช่องว่างเป็นศูนย์คิดเป็น 39.2% ของ KBANK และ 34.8% ของ ADVANC
โมเดลสองส่วนและตัวจำแนกแบบมีลำดับจึงเป็นสมมติฐานที่ตรงกับโครงสร้างของปัญหา

**ที่ค้างไปถึง M4 — ปิดแล้วทั้งหมดเมื่อ 2026-09-07:** E8/E9 รันแล้วบนช่วงฝึกสอน
(`20260907T093759Z`) · baseline ใต้กติกาใหม่รันแล้ว (`20260907T091454Z-e3a636`) ·
ปฏิทินวันหยุด ต.ค. 2026 ยังเป็นสมมติฐานที่ต้องตรวจก่อน deploy เท่านั้น รายละเอียดอยู่ใต้หัวข้อ M4

## M4 — Controlled experiments

### เงื่อนไขก่อนเริ่ม — ปิดครบ 2026-09-07

| # | สถานะ | หลักฐาน |
|---|---|---|
| P1 สี่ค่าที่ค้างจาก M2 | ✅ | S31 · `m2_frozen_values.json` |
| P2 ปฏิทินวันหยุด ต.ค. 2026 | ✅ รับเป็นสมมติฐาน | S30/S31 · ตรวจกับปฏิทิน SET จริงก่อน deploy |
| P3 baseline ใต้กติกาความครบถ้วนใหม่ | ✅ | run `20260907T091454Z-e3a636` |
| P4 สูตร F4 | ✅ เขียนและ implement แล้ว | FEATURES.md ภาค F4 · `pipeline/m2/features.py` · `test_f4.py` 14/14 |
| P5 E1–E9 | ✅ | E1–E7 `20260907T074427Z-485e9e` · E8/E9 `20260907T093759Z` |
| P6 ตารางขั้นราคา | ✅ ตกไป | E7 วัดได้ `0.50` บาท |

**P3 — baseline ใต้ `calibrated_training_p05`** (RMSE ราคา 2 ตำแหน่ง, pooled, ประชากรเดียวกันทุก spec):

| หุ้น | Set | N | B0_RW | B1_DRIFT | B2_OLS_F0 | RIDGE | ET_ENS5 | ผู้ชนะ |
|---|---|---:|---:|---:|---:|---:|---:|---|
| KBANK | FS0 | 510 | 0.4985 | 0.4984 | 0.4976 | 0.4985 | 0.5030 | B2_OLS_F0 |
| KBANK | FS1 | 510 | 0.4985 | 0.4984 | 0.4976 | 0.4775 | **0.4748** | ET_ENS5 |
| ADVANC | FS0 | 508 | 1.1333 | 1.1346 | 1.1221 | 1.1252 | 1.1297 | B2_OLS_F0 |
| ADVANC | FS1 | 508 | 1.1333 | 1.1346 | 1.1221 | 1.1052 | **1.1020** | ET_ENS5 |

- **ประชากรไม่เปลี่ยน** (510/508 เท่าเดิม) ตามที่ HYPOTHESES.md §3 ล็อกไว้ — ประชากรกำหนดจาก
  origin/label/warm-up ไม่ใช่จากความครบถ้วนของหน้าต่าง สิ่งที่กติกาใหม่เปลี่ยนคือ **ค่า feature**
  ถ้อยคำเดิมของ P3 ที่ว่า "คนละประชากร" จึงคลาดเคลื่อน แต่เหตุผลที่ต้องรันใหม่ยังคงเดิม
- **B0/B1 ตรงกันทุกหลักกับรอบ M2** ตามที่ควรเป็น — สอง baseline นี้ไม่อ่าน feature เลย
  จึงเป็นตัวตรวจว่าการเปลี่ยนกติกาไม่ได้ไปแตะประชากรหรือ target
- ข้อสรุปไม่เปลี่ยน: ET_ENS5 บน FS1 ชนะทั้งสองหุ้น · FS0 ยังแพ้ตามที่ชุดควบคุมควรเป็น
- รายการ data-quality ที่ต้องรายงาน (เติมค่าเกิน 20%) ลดจาก **10 เหลือ 5** —
  ที่เหลือคือ `f3_wav_*` ของ ADVANC ซึ่งติด `WINDOW_UNDERFLOW` ไม่ใช่ `LOW_COVERAGE`

**E8/E9 — feature screen ของ F4** ([รายงาน](../../../artifacts/task3/v4/m4/20260907T093759Z/feature_screen.md)):

- ผ่านทั้ง 28 ตัวใหม่ ทั้งสองหุ้น · คำนวณได้ต่ำสุด 89.15% · ไม่มีตัวไหน zero-variance
- คู่ที่ซ้ำสูงและต้องจับตา: `f4c_gk_vol` กับ `f0_range_intraday` (r ≈ 0.94 ทั้งสองหุ้น)
- การรับแท่งใกล้เคียง k=1 ยกตระกูล wavelet จาก 0.7941 เป็น 0.9926 บน ADVANC
  บนแถวชุดเดียวกัน — กติกาความครบถ้วนทำแทนไม่ได้เพราะรหัสที่ติดคนละตัว

**ขอบเขต:** ทดลอง data resolution → feature families → models ตามทะเบียน
เมื่อเปรียบเทียบ resolution ให้คงวันและ cutoff เดียวกัน; หากทดลองเปลี่ยน cutoff
ให้เป็นคนละสมมติฐานที่อนุมัติ เพื่อแยกผลจากการได้ข้อมูลใหม่กว่า

**เกณฑ์จบ:** ทุก trial มี config/run record และ verdict; failures และผลลบถูกเก็บด้วย
ผ่าน checks ที่เกี่ยวข้อง เลือก candidate แยกหุ้นด้วยกฎ validation ที่อนุมัติ และจบตามงบ/stopping rule
สมมติฐานใหม่หลังเห็นผลต้องผ่าน change control ก่อนรัน

**หลักฐาน:** Experiment ledger ที่สร้างจาก run, ตารางเทียบกับ baseline และคำตัดสินของเจ้าของ

### ผลจังหวะที่ 1 — F1 + F2 (2026-09-08)

run `20260907T152417Z-73054a` · 36 blocks · 3h47m · scope `S1_GOLD_DEV` · registry `PINNED`
**รายงานเต็มอยู่ที่ [`M4_STAGE1_REPORT.md`](M4_STAGE1_REPORT.md)** — ที่นี่เก็บเฉพาะข้อสรุป

| หุ้น | N | PROCEDURE RMSE | B1_DRIFT | ΔMSE | p | R1' |
|---|---:|---:|---:|---:|---:|---|
| KBANK | 340 | **0.4418** | 0.4587 | −0.01524 | 0.0058 | 18/18 |
| ADVANC | 339 | **0.9598** | 1.0282 | −0.13596 | 0.0003 | 18/18 |

- gate ผ่านครบสี่ตัว · ไม่มี block ไหนถอยไปใช้ `B1_DRIFT`
- BH q=0.10 reject 14/20 (KBANK) · 17/20 (ADVANC) · **V15 แพ้ B1 ทั้งสองหุ้น** เป็นผลลบที่รายงานไว้
- **ข้อจำกัดที่ต้องอ่านคู่กัน:** ชนะ RMSE แต่แพ้ MAE ทั้งสองหุ้น กำไรอยู่ที่หางล้วน ๆ
  วันที่ราคาไม่ขยับ (KBANK 34.1% · ADVANC 21.8%) B1 ทายถูกเป๊ะ ส่วนโมเดลจ่ายค่าปรับทุกวัน
  บนวันที่ราคาขยับ กระบวนการดีกว่า MAE 7–9% — รายละเอียดใน §5 ของรายงาน
- F3 (2024-12-06..2025-08-25) **ยังไม่ถูกเปิดอ่าน** — `read_end: 2024-12-04` ตัดทิ้งตั้งแต่ใน loader

**สามข้อที่ §7 เปิดค้างไว้ปิดครบก่อนแตะ F3** — `configs/m4_stage2.yaml`,
คำตัดสินเรื่อง `--resume` (ใช้ข้ามคอนฟิกไม่ได้ จึง fit ใหม่ทั้ง 54 บล็อก),
และกฎการรายงาน F3 ที่เขียนล่วงหน้าไว้ใน §9 ของรายงานจังหวะที่ 1

### ผลจังหวะที่ 2 — F3 (2026-09-08)

run `20260907T193624Z-73054a` · 54 blocks · 4h51m · อ่าน F3 ครั้งเดียวตามกติกา
**รายงานเต็มอยู่ที่ [`M4_STAGE2_REPORT.md`](M4_STAGE2_REPORT.md)**

> **v4 เอาชนะ `B1_DRIFT` บน F3 ไม่ได้ ทั้งสองหุ้น**

| หุ้น | N | PROCEDURE | B1_DRIFT | ΔMSE | p |
|---|---:|---:|---:|---:|---:|
| KBANK | 170 | 0.5719 | **0.5699** | +0.00220 | 0.5570 |
| ADVANC | 169 | 1.3332 | **1.3191** | +0.03750 | 0.7347 |

- **BH q=0.10 reject 0/20 ทั้งสองหุ้น** เทียบกับ 14/20 และ 17/20 ในจังหวะที่ 1
- รูปแบบคือ ชนะ F1 · ชนะ F2 · แพ้ F3 ทั้งสองหุ้น — ชัยชนะใน validation ไม่ generalise
- gates PASS ครบ · R1' 54/54 — กระบวนการมั่นใจทุกบล็อกบน inner CV แล้วผิดบน F3
- ตัวตรวจรอง "วันที่ราคาขยับ" ที่ประกาศไว้ล่วงหน้าก็ไม่ช่วย (KBANK เสมอ · ADVANC แพ้)
- **พบข้อบกพร่อง F4e** ที่ขอบปฏิทิน กระทบ 15 วัน (8.8% ของ F3) · วัดแล้วว่าตัดออกผลแย่ลง
  ไม่ใช่สาเหตุที่แพ้ · ควรแก้ให้คืน missing เมื่อเดือนยังไม่จบ (`features.py:839`)
- ค่า pooled สามก้อนยังดูดีกว่า (KBANK p 0.139 · ADVANC p 0.033) แต่ไม่ใช่พาดหัว
  เพราะรวมสองก้อนที่ใช้เลือกแบบเข้าไปด้วย

## M5 — Freeze และ final report v4

**ขอบเขต:** Freeze candidate specification/config, feature set, preprocessing และ evaluation
revision พร้อมคำตัดสินรายหุ้น แล้วเขียน `final_report_v4.md` จากหลักฐาน M1–M4

**เกณฑ์จบ:** รายงานมี data quality, วิธีทดลอง, baseline, ผล validation,
รายการ trial/ข้อยกเว้น, leakage checks, ข้อจำกัด และวิธีทำซ้ำ ระบุชัดว่า validation
ถูกใช้เลือกแบบและยังไม่มี final-test evidence; หากไม่มี candidate ผ่าน ให้รายงานตามกฎ M0
ตรวจ access evidence ว่า pipeline ใช้เฉพาะช่วงที่อนุญาต โดยไม่เปิด final test เพื่อตรวจยืนยัน

### สิ่งที่ทำไปแล้ว (2026-09-08) — S32

| ผลส่งมอบ | ที่อยู่ |
|---|---|
| รายงานฉบับสมบูรณ์ | [`final_report_v4.md`](../final_report_v4.md) |
| Freeze record | [`registries/m5_freeze.json`](registries/m5_freeze.json) |

**คำตัดสินรายหุ้น: ไม่มี candidate ผ่านทั้งสองหุ้น** `B1_DRIFT` ยังเป็นสเปกที่ยืนอยู่
เป็นคำตอบที่ทะเบียนอนุญาตไว้ล่วงหน้า (`m3_hypotheses.json`
`selection.acceptance_inside_a_block.basis`) ไม่ใช่ความล้มเหลวของงาน

- freeze โค้ด กระบวนการ ชุด feature การเตรียมข้อมูล กติกาการประเมิน และ run reference ทั้งสองรอบ
  ไว้เพื่อให้**ผลลบทำซ้ำได้** ไม่ใช่เพราะจะเอาไป deploy
- ข้อบกพร่อง F4e ถูกบันทึกไว้ใน freeze record ว่าเป็นข้อบกพร่องที่ยกยอดไป พร้อมวิธีแก้ที่ควรทำ
- **final test ไม่เคยถูกเปิด** — วันที่ทำนายสูงสุดในไฟล์ผลคือ 2025-08-25 = `dev_end` พอดี
  งานประเมินในอนาคตต้องเป็นขอบเขตใหม่ที่เจ้าของอนุมัติแยก

**หลักฐาน:** Freeze record, config/run references และ final report ที่เจ้าของรับรอง
จบ v4 ตรงนี้ งานประเมิน final test ในอนาคตต้องเป็นขอบเขตใหม่ที่เจ้าของอนุมัติแยกต่างหาก
