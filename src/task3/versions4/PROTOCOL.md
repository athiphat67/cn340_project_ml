# Task 3 v4 — Development Protocol

สถานะ: **M0–M3 CLOSED — S25 (M0) · S28 (M1) · S31 (M2) · S30 (M3); M4 เริ่มได้**

Revision: `v4-protocol-draft-24` · วันที่: 2026-09-07 · ผู้ตัดสินใจ: Big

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
`POLICY_APPROVED` = อนุมัติแนวทางแล้ว แต่ยังมีสูตร/ทะเบียน/หลักฐานที่ต้องปิดก่อนรัน
รายการด้านล่างเป็นสถานะการตัดสินใจ ส่วนรายละเอียดให้เขียนครั้งเดียวในหัวข้อที่อ้างถึง

| ID | ประเด็น | สถานะ | ข้อสรุป / สิ่งที่ต้องตัดสิน | หัวข้อ |
|---|---|---|---|---|
| S01 | จุดจบของ v4 | APPROVED | ประเมินบน validation แล้วเขียน `final_report_v4.md` | §1, §10 |
| S02 | Final test | APPROVED | ปิดตลอด v4 รวมถึงการ audit/EDA/prediction บนช่วงนั้น | §4 |
| S03 | โครงเอกสาร | APPROVED | Protocol 10 หัวข้อ พร้อมตารางสถานะ; แยกวิธีเขียนโค้ดไป implementation guide | §1 |
| S04 | Cutoff วันปกติ | APPROVED | เจ้าของเลือก 15:59:00 Asia/Bangkok; historical availability ใช้ S10 | §2.3 |
| S05 | รูปแบบ deploy ที่ validation ต้องจำลอง | APPROVED | ใช้โมเดลคงที่ต่อหุ้นตลอด 26 ก.ย.–25 ต.ค. 2026 ไม่ refit ระหว่าง window; ยังไม่อนุมัติให้ deploy ใน v4 | §4.2 |
| S06 | Fit-as-of และ gap | APPROVED | fit ชิดสุด: label ถึงวันทำการสุดท้ายก่อน window/block ลบ label lag `label_lag`; ไม่มี embargo แยก; `label_lag` และ block length ยังต้องปิดใน M1 | §4.2 |
| S07 | ขอบเขต training history | APPROVED | ทดลองสาม arm: `A1_S1`, `A2_S0S1` และ `A3_S1_SILVER` บน folds/peer set ชุดเดียวกัน; A3 แยกผลของ label source | §4.1 |
| S08 | Peer set | APPROVED | ตรึง 4 symbols (ADVANC, BBL, KBANK, KTB) เท่ากันทุก arm; S0 เริ่ม `2017-10-18` เพื่อให้ครบทั้งสี่ | §4.1, §7 |
| S09 | Intraday resolution รอบนี้ | APPROVED | ใช้ 1min เป็นหลักสำหรับ data quality, baseline และการทดลอง history; เลื่อนการทดลอง 5min ไว้ภายหลัง | §3 |
| S10 | Historical availability | APPROVED | หากไม่มี arrival evidence ใช้ bar-end และ quality gates จำลอง availability สำหรับ development พร้อมเปิดเผยข้อจำกัด | §2.3 |
| S11 | Origin staleness | APPROVED | ใช้ training-only audit เสนอ threshold ก่อนประเมิน validation; ไม่ล็อก 2 นาทีโดยไม่มีหลักฐาน | §3.1 |
| S12 | Missing bars | APPROVED | ไม่เติม OHLC อัตโนมัติ; จำแนก gap และเก็บ UNKNOWN_GAP เมื่อยืนยันสาเหตุไม่ได้ | §3.2 |
| S13 | Invalid records | APPROVED | Quarantine ข้อมูลขัดกัน/ผิด invariant; เสนอ deduplicate แบบมี lineage เฉพาะ exact duplicates โดยรักษาต้นฉบับ | §3.2 |
| S14 | Timezone/session uncertainty | APPROVED | Block เฉพาะ source/วันที่ได้รับผลกระทบจนมีหลักฐาน; ไม่เดา schedule จากแท่งสุดท้าย | §3.2 |
| S15 | Label source และ missing labels | APPROVED | ใช้ source ตาม arm, validation Gold เท่านั้น; ไม่แทน source อัตโนมัติ และ A1/A3 ใช้ training dates เดียวกัน | §3.3 |
| S16 | M1 acceptance | APPROVED | รับรองตาม scope ที่พร้อมสำหรับ M2 พร้อม checks/dispositions/coverage; S1 ผ่านได้แม้ S0 ยัง blocked | §3.4 |
| S17 | Training audit bounds และ check registry | APPROVED | ช่วง S1 calibration/S0 audit และ Q01–Q09 ตาม §3.1/§3.5; อนุมัติการบันทึก protocol ไม่ใช่การรัน M1 | §3 |
| S18 | แผนเตรียม M1 และจุดหยุดรอบแรก | APPROVED | ยืนยันคำแนะนำทั้ง 12 ข้อ: S1 ก่อน, input manifest, bounded reader, report-only และ implementation plan ตาม §3.6; ยังไม่อนุมัติโค้ด/คำสั่งรัน | §3.6 |
| S19 | Input inventory และ M1 implementation draft | APPROVED | ยืนยันแนวทางทั้ง 10 ข้อ: metadata/lineage inventory, manifest draft, โครง audit/config, output schema, run IDs, synthetic tests และ failure handling; ยังไม่อนุมัติโค้ด/รัน | §3.7 |
| S20 | วิธีเตรียม bounded S1 snapshot | APPROVED | ผู้ดูแลข้อมูลรันสคริปต์ที่ review แล้ว; สร้าง snapshot ใหม่จาก exact manifest โดยรักษาค่า/lineage แบ่ง read units ตาม source × symbol × date × cutoff partition และไม่ overwrite; ยังไม่อนุมัติเขียน/รันสคริปต์ | §3.8 |
| S21 | แนวทางวิจัย D01–D09 | APPROVED | วิธีอ้างอิง v3 บน 1min → family ablation → features/peers ใหม่ → model improvement → ANN/final comparison; รายละเอียดตาม §2–§10 | §2–§10 |
| S22 | งบการทดลอง | APPROVED | เจ้าของให้งบเต็มที่ ไม่มีเพดาน specs รวมที่ตรึงล่วงหน้าเพื่อประหยัด compute; วางทะเบียน/จำนวน fits/seeds และ stopping rule ต่อชุดตาม §8.2 | §8.2 |
| S23 | ตารางทดลองห้ารอบและ reference matrix | APPROVED | รอบแรก A–E ตามหุ้น × Ridge/ExtraTrees × สาม arms รวม 48 configs; ExtraTrees ensemble ห้า seeds; ลำดับรอบ 2–5 ตาม §8.1/§8.3 | §8 |
| S24 | Leakage contract ทุกหัวข้อและ split permissions | APPROVED | ยืนยันแนวทางทั้งหมดและกำหนดขอบเขตข้อมูลแยกตาม zone/stage/fit block; ใช้ gates D01–D09 ตาม §4.7/§10.1 ก่อนใช้ผล | §4.7, §10.1 |
| S25 | ห้าข้อเสนอปิด M0 | APPROVED | Q10 ทาง (ก), warm-up ไม่ข้ามโซน, rounding half-even, no-origin-no-score, `N_min` จาก block คับสุด พร้อมการแก้เชิงเทคนิค B1/B5/B6/C1/C4 | §1.2 |
| D01 | Prediction contract | APPROVED | Closing gap/raw close บน 1min; rounding half-even และ no-origin-no-score ปิดตาม S25; `label_lag` วัดใน M1 | §2 |
| S26 | Session schedule, calendar/close corroboration และค่าที่รับจาก M1 รอบแรก | APPROVED | ตาราง session ของ SET, อนุญาต Q03 ใช้ SETSMART เป็น calendar evidence และเทียบ close ของแท่งสุดท้าย, ตัด `2021-04-01`, รับ staleness 120 s และ `min_coverage` 208 แท่ง; `label_lag` ยัง PENDING | §3.9 |
| S27 | Disposition ของ `CLOSE_MISMATCH` และ `label_lag` | APPROVED | 13 symbol-days เป็น `NO_PREDICTION` (ไม่มี origin/target แต่แท่งยังอยู่ในประวัติ); `label_lag = 1` วันทำการ เป็นสมมติฐานตาม S10 ไม่ใช่ค่าที่วัดได้ | §3.10 |
| S28 | รับรอง M1 | APPROVED | รับรอง **`S1_READY / S0_BLOCKED`** ตาม S16; A2/history-comparison gate ยัง blocked และไม่ขยายสิทธิ์ไป S2 | §3.11 |
| S29 | ค่าที่ D04/D06/D07/D08 เปิดไว้ สำหรับรอบอ้างอิง M2 | APPROVED | agent เลือกค่าใต้คำสั่งเจ้าของ 2026-09-07 แล้ว pin ก่อนรัน; เจ้าของเซ็นรับพร้อม S31 | `m2_frozen_values.json` |
| S30 | ขอบเขต EDA และทะเบียนสมมติฐาน M3 | APPROVED | `EDA_SCOPE.md` + `HYPOTHESES.md` รุ่น 2 + FEATURES.md ภาค F4; ครอบ P1 (สี่ค่าที่ M2 เปิดไว้) และ P2 (สมมติฐานวันหยุด ต.ค. 2026) | §6, HYPOTHESES.md |
| S31 | รับรอง M2 และกติกาความครบถ้วนที่ใช้ต่อ | APPROVED | รับผลรอบอ้างอิง M2 ตามที่รัน; ยืนยันสี่ค่าของ P1; ให้ `calibrated_training_p05` มีผลตั้งแต่ P3 เป็นต้นไป โดยไม่แก้เลข M2 ที่รันไปแล้ว | §3.12 |
| D02 | Data acceptance | POLICY_APPROVED | คงหลัก quality ของ v3; ตรวจ thresholds/semantics ใหม่สำหรับ 1min ตาม S10–S20; S26 ปิด session schedule และค่า threshold รอบแรกแล้ว | §3, §3.9 |
| D03 | ขอบเขตอ่านและ folds | POLICY_APPROVED | zones/folds, expanding training, freeze ภายใน block, สาม arms และกฎ warm-up ปิดตาม S25; fit registry/calendar/lag รอ M1 | §4 |
| D04 | Preprocessing | POLICY_APPROVED | Ridge scale แบบ train-only, ExtraTrees ไม่ scale; รอบอ้างอิงใช้ constant imputation ซึ่ง FEATURES.md §9 ปิดค่าแล้ว; เหลือลำดับ transform และ serialization | §5 |
| D05 | EDA และ change control | POLICY_APPROVED | Mechanism → hypothesis → comparator → registered criteria/budget → evidence; ทะเบียนจริงก่อนรัน | §6 |
| D06 | Feature specifications | APPROVED | Reference ablation matrix ตาม S23; FEATURES.md ปิดสูตร/lookbacks/missingness/F3/F4 แล้ว; Q10 pin CA source แล้ว; กติกาความครบถ้วนต่อหน้าต่างปิดตาม S31 | §7 |
| D07 | Baseline/model/search | APPROVED | ตารางห้ารอบ/48 reference configs และ ExtraTrees ห้า seeds ตาม S23; exact params/seeds/parameters ปิดใน `m2_frozen_values.json` และเซ็นรับตาม S31 | §8 |
| D08 | เกณฑ์ตัดสินผล | APPROVED | RMSE primary, MAE/tails/skill; fallback population และ bootstrap block length ปิดตาม S25; eligibility/tie-break/tolerance/CI rule ปิดตาม S31 ก่อนเห็นผล M4 | §9 |
| D09 | Integrity และ freeze | POLICY_APPROVED | สูตรมีแหล่งอ้างอิงและ independent fixtures พร้อม leakage/fit-scope/peer tests; tolerances และ suite mapping ก่อนรัน | §10 |

หลักฐาน S01–S02: คำสั่งเจ้าของให้จบที่ validation/report และการอนุมัติขอบเขต milestones
หลักฐาน S03: การอนุมัติให้ร่างสารบัญ 10 หัวข้อพร้อมตารางสถานะในบทสนทนานี้
หลักฐาน S04: เจ้าของเสนอ cutoff 15:59 โดยใช้แท่ง 1min 15:58–15:59
หลักฐาน S05: เจ้าของยืนยันใช้ตัวเดียวตลอดช่วง deploy 26 กันยายน–25 ตุลาคม 2026
หลักฐาน S06: เจ้าของเลือก fit ชิดสุด ไม่เผื่อ ops และให้ staleness มาจากการ freeze อย่างเดียว
หลักฐาน S07: เจ้าของสั่งให้ลองทั้ง S1 และ S0+S1 และอนุมัติ arm ที่สามเพื่อวัดผลของ label source
หลักฐาน S08: เจ้าของเลือกตรึง peer set ให้เท่ากันทุก arm แทนการปล่อยให้ต่างตามช่วงเวลา
หลักฐาน S09: เจ้าของยืนยันว่าโฟกัสแท่งราคา 1min และอนุมัติแผนใช้ 1min เป็นหลักก่อน
หลักฐาน S10–S16: เจ้าของอนุมัติคำแนะนำ Data quality ทั้ง 7 ข้อเมื่อ 2026-09-06
รวมการตรวจ training ก่อนเสนอ staleness threshold; การอนุมัตินโยบายไม่ใช่หลักฐานว่ารัน audit ผ่านแล้ว
หลักฐาน S17: เจ้าของตอบ “ok” เมื่อ 2026-09-06 อนุมัติช่วง training audit และ checks Q01–Q09
ให้บันทึกใน protocol/milestones; ไม่ใช่การอนุมัติรัน M1 หรือรับรองผล audit
หลักฐาน S18: เจ้าของตอบ “ตามที่แนะนำ” เมื่อ 2026-09-06 ยืนยันคำแนะนำทั้ง 12 ข้อ
และให้ใช้คำว่า `1min` แทน M1/m1 เมื่อหมายถึง bar resolution; M1 ยังคงหมายถึง milestone
หลักฐาน S19: เจ้าของตอบ “ok” เมื่อ 2026-09-06 ยืนยันคำแนะนำทั้ง 10 ข้อ
ให้เตรียม input inventory/manifest draft และ IMPLEMENTATION.md ก่อนอนุมัติโค้ดหรือรัน
หลักฐาน S20: เจ้าของตอบ “ok” เมื่อ 2026-09-06 ยืนยันข้อกำหนด snapshot preparation ทั้ง 10 ข้อ
ตามข้อเสนอหลังพบ Q01 blocker; เป็นการอนุมัติให้เขียนข้อกำหนด ไม่ใช่อนุมัติเขียนหรือรันสคริปต์
กติกาบังคับเดิมของ repository ยังใช้ตาม [AGENTS.md](../../../AGENTS.md)
แม้รายละเอียดของ v4 ในตารางจะยัง `PENDING`

หลักฐาน S21: เจ้าของอธิบายให้ใช้เอกสาร v3 ทั้งห้าเป็นตัวอย่างวิธีการ และตอบ “ok” อนุมัติ
คำแนะนำ D01–D09 รอบล่าสุด แนวทางนี้แทนข้อเสนอ MAE-primary, median imputation และงบ 12 specs
ที่ยังไม่เคยอนุมัติ ไม่ใช่การอนุมัติให้รันงานหรือยกผล/สถานะอนุมัติของ v3 มาใช้
คำบอกเล่าผล v3 ของเจ้าของเป็น prior visibility ที่ต้องเปิดเผย ไม่ใช้ตัด family จากผลเก่าล่วงหน้า
S21 เปลี่ยนลำดับงานปัจจุบันกลับมาเขียน protocol; S20 คงเป็นแผน implementation ภายหลัง

หลักฐาน S22: เจ้าของระบุ “งบการทดลองผมให้เต็มที่ เอาที่อยากทดลองเลย” เมื่อ 2026-09-06
ให้ออกแบบการทดลองได้ครบตามเหตุผลทางวิจัยโดยไม่บีบจำนวน specs เพื่อประหยัด compute
การยืนยันนี้เกี่ยวกับงบ ไม่ได้ยืนยันตัวเลข MAE guardrail หรือรายละเอียด ablation ที่ยังเป็นข้อเสนอ

หลักฐาน S23: เจ้าของระบุ “ok บันทึกเลย” หลัง review ตารางทดลองห้ารอบ ยืนยัน reference matrix,
สาม history arms, ExtraTrees ห้า seeds/ensemble และลำดับ shortlist-based rounds ตาม §8
จำนวน 48 configurations เป็นขนาดรอบอ้างอิง ไม่ใช่เพดานทั้ง v4; ยังไม่ใช่การอนุมัติให้รัน
หรือการอนุมัติ MAE ≤ B0 เป็น hard gate

หลักฐาน S25: เจ้าของระบุ “ok commit เลย” เมื่อ 2026-09-06 หลัง review คำแนะนำรายข้อ
อนุมัติข้อเสนอทั้งห้าใน §1.2 โดย warm-up ใช้กฎที่แก้แล้วตาม §4.2 ไม่ใช่ข้อเสนอเดิมที่ถอนไป
พร้อมการแก้เชิงเทคนิค: ถอด `f2_peer_disp`, tolerance `atol`, zero-variance behavior,
`label_lag` แบบ max และ bootstrap block length · บันทึกใน `v4-protocol-draft-20`
เป็นการอนุมัติ **นโยบายและค่า** ไม่ใช่การอนุมัติให้รัน M1 ซึ่งยังต้องขอขอบเขตแยก

หลักฐาน S24: เจ้าของระบุ “โอเคหมดแล้ว อยากให้ระวังเรื่อง leak ทุกหัวข้อเลย แยก data split
อย่างชัดเจน” ยืนยันแนวทางและให้บันทึก split/leakage contract ครอบคลุมทุก D01–D09
ค่าหรือหลักฐานที่ยังไม่มี เช่น label lag/thresholds/สูตรเฉพาะ ยังต้อง pin ก่อนงานที่พึ่งค่าเหล่านั้น
การรับแนวทางไม่ใช่ผลทดสอบว่า pipeline ปลอด leakage และไม่ให้ default แก่ช่องที่ยังไม่กำหนด

<a id="p1"></a>

## 1. Scope และอำนาจตัดสินใจ

ขอบเขตและลำดับ M0–M5 ใช้จาก [MILESTONES.md](MILESTONES.md)
งานรอบนี้พัฒนา Task 3 ของ KBANK/ADVANC; ไม่มี sealed confirmation, deployment หรือ live test

- เจ้าของกำหนดกติกา อนุมัติข้อยกเว้น และตัดสิน gate; AI implement/verify ภายในขอบเขตที่อนุมัติ
- `PROTOCOL.md` กำหนดพฤติกรรมและเกณฑ์ ส่วน [IMPLEMENTATION.md](IMPLEMENTATION.md) (ร่างสำหรับ review) จะกำหนด
  interface, ลำดับโค้ด และคำสั่งตรวจสอบ โดยอ้าง rule ID กลับมาที่นี่
- สถานะ milestone ไม่ใช่หลักฐานอนุมัติ protocol ทั้งฉบับ ให้บันทึก revision และ decision IDs ที่อนุมัติ
- เอกสาร v3 เป็นแหล่งอ้างอิงด้านวิธีการ ไม่ใช่คำสั่งให้รันงานหรือยกค่ามาเป็นข้อกำหนด v4
  ใช้ embargo ตาม AGENTS.md; ไม่ใช้ผลเก่าที่แทรกอยู่ใน roadmap ปรับแบบ v4

### 1.1 รูปแบบบันทึก approval และ revision

ทุกการอนุมัติต้องมีสี่อย่างครบ มิฉะนั้นไม่นับเป็นการอนุมัติ:

| ช่อง | ความหมาย |
|---|---|
| Decision ID | `S**` สำหรับการตัดสินของเจ้าของ · `D**` สำหรับหัวข้อ contract · `Q**` สำหรับ check |
| Revision | `v4-protocol-draft-NN` ที่ผลนั้นถูกเขียนลง — อนุมัติผูกกับ revision ไม่ใช่กับหัวข้อลอย ๆ |
| หลักฐาน | คำตอบของเจ้าของแบบยกมาตรง ๆ พร้อมวันที่ ไม่สรุปความ |
| ขอบเขต | อนุมัติ **นโยบาย**, **ค่า**, หรือ **การรัน** — สามอย่างนี้แยกกันเสมอ |

- บันทึกลงตารางตัดสินใจ + บรรทัด `หลักฐาน S**` ใต้ตาราง ที่เดียว ไม่กระจายซ้ำในหัวข้อ
- Revision เพิ่มขึ้นทุกครั้งที่แก้เนื้อหาที่มีผลผูกพัน; แก้ typo/จัดรูปแบบไม่ต้องเพิ่ม
- สถานะใช้สามระดับตามหัวตาราง: `PENDING` → `POLICY_APPROVED` → `APPROVED`
  ห้ามข้ามขั้น และ `POLICY_APPROVED` ไม่ให้สิทธิ์รันงานที่พึ่งค่าที่ยังไม่ปิด
- **ข้อเสนอที่ยังไม่ sign-off เขียนว่า "ข้อเสนอ (รอ sign-off)"** ไม่ใส่ในช่องสถานะ
  และไม่ถือเป็น default แม้จะอยู่ในเอกสารมานาน

**การแก้กติกาหลังเห็นผลแล้ว (D05):** ทุกครั้งต้องระบุ (1) เห็นผล/ข้อมูลใดไปก่อนแล้ว
(prior visibility) (2) เปลี่ยนอะไรและเพราะอะไร (3) run/artifact ใดที่ได้รับผลกระทบ
และต้อง invalidate หรือ re-run การแก้เกณฑ์ย้อนหลังเพื่อ rescue trial เดิมเป็นข้อห้าม
ไม่ใช่เรื่องของการบันทึกให้ครบ

### 1.2 สถานะ M0 — ปิดแล้ว (S25, 2026-09-06)

เกณฑ์จบ M0 ตาม [MILESTONES.md](MILESTONES.md) คือเจ้าของอนุมัติ **protocol revision /
read scope / check registry / training calibration bounds** และ pending ทุกข้อมี
วิธีหา evidence + gate ชัด ไม่กลายเป็น default

| เกณฑ์ | สถานะ |
|---|---|
| Training calibration bounds | ✅ S17 (§3.1) |
| Audit stage กัน final test | ✅ audit bounds อยู่ใน S0/S1; §4.7 + L-D02/L-D09 คุม |
| Check registry | ✅ Q01–Q09 (S17) + Q10 ทาง (ก) พร้อมขั้นที่ 4 (S25, §3.5) |
| Read scope | ✅ §4.1/§4.7 + กฎ warm-up ไม่ข้ามโซน (S25, §4.2) |
| Pending มี gate ชัด | ✅ ทุกข้อที่เหลือมีเจ้าภาพเป็น M1 หรือ M2 (ตารางล่าง) |
| Protocol revision | ✅ `v4-protocol-draft-20` |

**ห้าข้อที่ปิดด้วย S25:**

| # | เรื่อง | ข้อสรุป | หัวข้อ |
|---|---|---|---|
| 1 | Q10 CA ledger | ทาง (ก): Yahoo `events.dividends` เป็น ledger หลัก + SETSMART `prior` เป็น cross-check + ขั้นที่ 4 ตรวจ CA ที่ไม่ใช่เงินสดจาก adjusted/unadjusted ratio | §3.5 |
| 2 | Warm-up | **ไม่ข้ามโซน** — แถวที่ warm-up ไม่พอให้ตัดออก ไม่ impute (ข้อเสนอเดิมถอนแล้ว) | §4.2 |
| 3 | Rounding mode | round-half-even ที่ 2 ตำแหน่ง | §2.4 |
| 4 | Common fallback | "no origin, no score" ตัดจาก union ของทุก spec พร้อมกัน | §9 |
| 5 | `N_min` เทียบ `W` | ตัดสิน feature membership จาก block ที่คับที่สุด แล้ว freeze ทั้ง config | §8.3 |

**การแก้เชิงเทคนิคที่ปิดพร้อมกัน:** ถอด `f2_peer_disp` ออกจากชุดอ้างอิง (FEATURES.md §13) ·
tolerance `atol` เป็น `1e-15` (FEATURES.md §12) · zero-variance = คงคอลัมน์ (§5) ·
`label_lag` ของ A1/A3 ใช้ `max` ของสอง source (§3.3) · bootstrap block = fit-block length (§9)

**ที่เหลือทั้งหมดมีเจ้าภาพชัดแล้ว — ไม่ใช่ gate ของ M0** (สถานะ ณ S31, 2026-09-07):

| ค้างที่ | รายการ | สถานะ |
|---|---|---|
| M1 | `label_lag` (ทั้งสอง source), staleness threshold, `min_coverage`, session schedule/timezone, calendar 2026 + block length, first usable training date ต่อ arm | ✅ ปิดตาม S26/S27/S28 · ค่าอยู่ใน `m1_accepted_values.json` |
| M2 | exact parameters/seed values, inner split sizes, all-missing behavior, transform order | ✅ ปิดตาม S29 · เซ็นรับตาม S31 |
| ก่อนเห็นผล M4 | eligibility/tie-break/tolerance, CI rule ของ bootstrap | ✅ ปิดตาม S31 · `D08_evaluation` ใน `m2_frozen_values.json` |
| งาน M1 (ไม่ใช่ gate) | unblock Q01 ผ่าน snapshot ตาม S20 | ✅ snapshot `s1_dev_001` READY |

<a id="p2"></a>

## 2. Prediction contract

**สถานะ D01: POLICY_APPROVED ตาม S21 — รายละเอียดก่อนรันที่เหลือระบุใน §2.6**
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
- **S10:** หากไม่มี arrival evidence ให้สมมติว่าแท่งที่ `bar_end <= cutoff` และผ่าน quality gates
  พร้อมใช้สำหรับ historical development รวมแท่ง 15:58–15:59 ไม่ใช้ `retrieved_at` ยืนยัน arrival
  และต้องรายงานข้อจำกัดนี้; สมมติฐานไม่ override arrival evidence ที่ระบุว่ามาช้า
  ผล validation ไม่ใช่การรับรองว่ารับข้อมูลหรือส่ง prediction ทันเวลาจริง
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
- Staleness threshold ยังต้องได้หลักฐานและอนุมัติตาม S11 (§3.1)
  ระหว่าง audit เก็บอายุแท่งก่อนตัดสิน eligibility; ไม่มี default 2 นาที
- ไม่มี origin ที่ยอมรับได้ให้บันทึก `NO_VALID_ORIGIN`; ไม่เปลี่ยนเป็น previous-close baseline เงียบ ๆ
  การนับ/score/fallback ของแถวเหล่านี้ต้องปิดใน D08 ก่อนรายงานคะแนน
- เก็บ `prediction_raw` และ `prediction_2dp` ตาม S21; primary scoring ใช้สองตำแหน่งตาม §9
  ไม่ snap ลง tick grid โดยอัตโนมัติ
  **S25 — rounding mode = round-half-even ที่ 2 ตำแหน่ง (APPROVED)**
  ตรงกับ IEEE-754 และเป็นพฤติกรรมของ `numpy.round`/`round()` ของ Python จึงไม่ต้องเขียน
  โค้ดพิเศษที่อาจ diverge จาก replay · ใช้กฎเดียวกันกับ candidate และ baseline ทุกตัว
  ห้าม implement half-up เองหรือพึ่ง default ของไลบรารีอื่นโดยไม่ประกาศ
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

### 2.6 ข้อสรุป S21 และรายละเอียดก่อนรัน

ยืนยัน daily raw close + closing gap, Gold/Silver ตาม arm และ cutoff 15:59 บน 1min
เก็บทั้ง prediction เต็ม precision และสองตำแหน่งทศนิยม; ไม่ snap tick เป็นผลหลัก
Tick-lattice ใน §2.5 เป็น backlog ไม่อยู่ในรอบอ้างอิง และไม่มีงบให้รันโดยอัตโนมัติ
Rounding mode และ common fallback ปิดแล้วตาม S25 (§2.4, §9); เหลือ label revision/availability
ที่ต้องวัดใน M1 ตาม §3 การอนุมัติแนวทางไม่รับรอง arrival จริงหรือเปลี่ยน cutoff ส่วนกลางของ task อื่น

<a id="p3"></a>

## 3. Data contract และ quality

**D02 / S21:** คงหลัก point-in-time, label provenance, corporate actions, missingness และ
common fallback จากวิธี v3 โดยปรับรายละเอียดให้เข้ากับ 1min; ไม่ยกจำนวนแท่ง/เพดาน missing
หรือผลตรวจของ 10min มาใช้เป็น evidence ของ v4 ค่า thresholds ต้องเดินตาม S11/S16
การปิดนโยบาย D02 ไม่เท่ากับการรับรอง dataset และไม่เริ่มงาน snapshot โดยอัตโนมัติ

**S09 — Input resolution (APPROVED):** ใช้ข้อมูลใน `1m/` ของ
[Master dataset 1min/5min](../../../data/final_data/master_dataset_1min_&_5min/README.md)
เป็น intraday source หลักของ v4 รอบนี้ ทั้ง data-quality milestone M1, pipeline/baseline M2
และการเทียบ training-history arms ของ S07 โดยใช้ symbols ตาม S08
คำว่า **1min** หมายถึง bar resolution ส่วน **M1** หมายถึง milestone ตรวจข้อมูล
ใช้ `1min` ในคำอธิบาย resolution ทั้งหมด ไม่ใช้ M1/m1; ชื่อ path/schema ของต้นทาง เช่น `1m/`
คงตามไฟล์จริงเพื่อรักษา reference และไม่เปลี่ยน input contract

ข้อมูลยังไม่ได้ audit สำหรับ v4; การมีไฟล์หรือผ่าน clean เบื้องต้นไม่ถือว่าผ่าน quality gate
เก็บ `5m/` เป็นข้อมูลสำหรับการทดลองภายหลัง ไม่ใช้เป็น fallback resolution อัตโนมัติ
การ audit M5 aggregation และการเทียบ 1min/5min ไม่ใช่เงื่อนไขปิด M1/M2 รอบนี้
หากจะเพิ่ม 5min ต้องลงทะเบียน scope/spec แยกก่อนรัน ข้อความและตัวอย่าง 5min ในเอกสาร
เป็นข้อพิจารณาสำหรับงานนั้น ไม่ใช่การอนุมัติให้ทดลองในรอบปัจจุบัน

### 3.1 Training audit และ staleness threshold — S11

อนุมัติลำดับ **ล็อกวิธี audit → ตรวจ training → เสนอ/อนุมัติ threshold → ใช้กฎคงที่กับ validation**
ก่อนอ่านแถวข้อมูลต้อง pin sources/symbols, `audit_train_start`/`audit_train_end`, checks และ outputs
ช่วง audit ที่ใช้กำหนด threshold ต้องอยู่ก่อน validation แรก ไม่ใช้ทุกแถวใน S1 เพียงเพราะ
บางแถวจะกลายเป็น training ใน fit block ภายหลัง

**S17 — Training audit bounds (APPROVED):** ใช้ `trade_date` แบบรวมวันต้น–ปลาย
โดยอิง validation แรกเริ่ม `2023-07-17` ตามร่าง §4.2; ไม่ใช่การอนุมัติ fold/block schedule ทั้งชุด

| Scope | `audit_train_start` | `audit_train_end` | วัตถุประสงค์ |
|---|---|---|---|
| S1 calibration | `2021-01-04` | `2023-07-14` | ตรวจคุณภาพและเสนอ staleness threshold หลัก |
| S0 audit | `2017-10-18` | `2020-12-30` | ตรวจ history เพิ่มของ A2 และรายงานแยกจาก S1 |

Intraday ใช้ 1min ของ ADVANC, BBL, KBANK, KTB ตาม S08–S09;
ตรวจ daily labels เฉพาะ KBANK/ADVANC ตาม source ของแต่ละ arm ใน S07/S15
ไม่ใช้ S0 ปรับ threshold หลักของ S1; ไม่อ่าน validation หรือช่วงนอกสองช่วงนี้ใน calibration รอบนี้
S0 audit ต้อง**รายงานสัดส่วนแถว S0 ที่ threshold ซึ่ง calibrate จาก S1 จะคัดออก** ก่อนรัน A2
เพราะ threshold นั้นถูกใช้กับ training pool ของ A2 ด้วย ถ้า S0 เสียแถวมากจะเป็น confound
เพิ่มจากสามข้อใน §4.1 ให้ทราบตัวเลขก่อนเทียบ ไม่ใช่มาอธิบายผลย้อนหลัง
ขอบเขตนี้เป็นขอบเขต audit ไม่ใช่ training end สำหรับ fit จริง ซึ่งยังต้องใช้ `label_lag` ตาม S06
หากเปลี่ยนวันเริ่ม validation ต้องทบทวนและอนุมัติขอบเขต calibration ก่อนงานที่พึ่งขอบเขตนั้น
ก่อนรันต้อง pin input paths/revisions/schema และ outputs ใน manifest ตาม registry §3.5

ตรวจ distribution ของ `origin_age = cutoff - origin_bar_end` แยกหุ้น/ช่วงเวลา พร้อม coverage
และ gap reasons โดยไม่ใช้ target correlations, residuals หรือ model scores เลือก threshold
บันทึกอายุแท่งและ flags ระหว่าง audit ไม่ตัดด้วยเพดาน 2 นาทีที่ยังไม่ได้อนุมัติ
`origin_age` วัดจาก bar-end ไม่ใช่อายุของธุรกรรมล่าสุดภายในแท่ง

หลัง training audit ให้เจ้าของอนุมัติ threshold, เหตุผล และ applicability ก่อนใช้คัดวัน validation
เมื่อกฎ freeze แล้วจึงตรวจ/apply บน development validation ที่อนุญาต ห้ามใช้ distribution
หรือคะแนนของ validation ปรับ threshold ย้อนกลับ; หากพบ blocker ให้หยุดและบันทึก change control
การอ่าน audit phase นี้ยังต้องได้รับอนุมัติ scope งานตาม M0 ไม่เกิดสิทธิ์อ่านจากนโยบายเพียงอย่างเดียว

### 3.2 Missing, invalid records และ session — S12–S14

| กรณี | นโยบายที่อนุมัติ |
|---|---|
| Missing 1min bars | ไม่ fabricate timestamp/OHLC, forward-fill หรือ interpolate; เก็บช่องว่างและจำแนก scheduled break, ไม่มีการซื้อขาย, feed gap เท่าที่มีหลักฐาน |
| Gap ที่หาสาเหตุไม่ได้ | เก็บ `UNKNOWN_GAP`; ไม่สรุปว่า feed เสียหรือไม่มีการซื้อขายจาก missing bar เพียงอย่างเดียว |
| Duplicate ที่ข้อมูลตรงกันทุก field | เสนอ deduplicate ในข้อมูลเวอร์ชันใหม่ได้ โดยเก็บ raw-to-output lineage และให้เจ้าของอนุมัติ disposition ก่อนแก้ |
| Duplicate ขัดกัน / OHLC ผิด / volume ติดลบ | Quarantine พร้อม keys, rule ID และ lineage; หาสาเหตุและเสนอ disposition ไม่เดาค่าทดแทน |
| Timezone ของ source ยืนยันไม่ได้ | Block source ที่เกี่ยวข้องจนมีหลักฐาน ไม่ normalize ด้วย timezone ที่เดาเอง |
| Session ผิดปกติที่ยืนยันไม่ได้ | Block เฉพาะวัน/ส่วนที่ได้รับผลกระทบ; ใช้ `BLOCKED_SESSION` และไม่อนุมาน schedule จากแท่งสุดท้าย |

รักษา input ต้นฉบับทุกกรณี การตรวจพบ error ไม่ใช่การอนุมัติให้เปลี่ยนไฟล์ source
Learned imputation ของ feature เป็นงาน M2 ตาม §5 ไม่ใช่การเติม OHLC ใน M1
ค่าที่ไม่ผิด invariant แต่ผิดปกติ เช่น outlier หรือ zero volume ต้องสอบสวนตาม registry;
ไม่ถือเป็น error โดยอัตโนมัติจากตารางนี้

### 3.3 Label source, missingness และ comparison population — S15

Training ใช้ source ตาม arm S07 และ validation ใช้ Gold เท่านั้น
เมื่อ label ขาดให้บันทึก unavailable โดยไม่แทน Gold/Silver ข้ามกันอัตโนมัติ
หาก source ขัดกันให้บันทึก evidence และใช้ source ที่ spec กำหนด ไม่เฉลี่ยหรือเลือกค่าที่ทำให้คะแนนดีขึ้น

**S25 — `label_lag` ของ A1/A3 ใช้ `max(lag_gold, lag_silver)`:** วัด lag ของแต่ละ source
แยกกันใน M1 แล้วใช้ค่ามากกว่าเป็น fit-as-of ของทั้งสอง arm เพื่อให้เห็นข้อมูลที่เวลาเดียวกันจริง
ถ้าใช้ lag ของตัวเอง arm ที่ label มาเร็วกว่าจะได้เปรียบ และความต่างที่วัดได้จะปนความสดของ label
ไม่ใช่ผลของ label source · รายงานค่า lag ทั้งสองแยกเสมอ

การเทียบ A1/A3 ต้อง pin training dates ชุดเดียวกันต่อ fit block โดยอิง availability/quality
ของทั้งสอง source ก่อนเห็นคะแนน พร้อมรายงานวันที่หลุดและสาเหตุ มิฉะนั้นจะเปลี่ยนทั้งแหล่ง label
และจำนวนตัวอย่าง; validation dates/Gold labels ของทุก arm ต้องเป็นชุดเดียวกันตาม §4/§9
หาก A3 ไม่พร้อม ต้องรายงานสถานะนั้น ไม่เปลี่ยน arm หรือประชากรที่ใช้เทียบเงียบ ๆ
กฎนี้ทำให้การเทียบ A1/A3 ควบคุมวันได้ แต่ไม่รับประกันว่าผล label-source effect จะเท่ากันใน S0

### 3.4 Gate, evidence และสิ่งที่ยังต้องปิด — S16

**ก่อน M1:** ใช้ bounds/registry ที่อนุมัติตาม S17 ใน §3.1/§3.5 และ pin input manifest
พร้อมวิธีอ่านแบบ bounded ก่อนรัน ส่วน threshold ที่อาศัยข้อมูลเดินตาม S11
การอนุมัติ S17 ยังไม่ถือว่า D02/D03 หรือ M0 ผ่าน และไม่อนุมัติให้รัน M1

**เกณฑ์รับรอง M1:** Checks ของ scope ที่อนุมัติรันครบ ปัญหาทุกข้อมี disposition,
มี usable/unusable date registry, coverage, lineage และไม่มี blocker ที่ขวาง M2 scope ที่รับรอง
ไม่บังคับว่าต้องสมบูรณ์ทุกวัน และไม่ซ่อนวันที่ใช้ไม่ได้จากรายงาน

หาก S1 พร้อมแต่ S0 ยัง blocked ให้รับรอง `S1_READY / S0_BLOCKED` สำหรับ M2 ที่ใช้ S1 ได้
เมื่อเจ้าของอนุมัติ scope นั้น โดยคง A2/history-comparison gate เป็น blocked;
ไม่ประกาศว่าข้อมูลครบทุก arm หรือขยายสิทธิ์ไปยัง S2

**ยังต้องปิดด้วยหลักฐาน:** timezone/session verification, source revisions/lineage,
input manifest ตาม bounds S17, staleness threshold, completeness/minimum coverage, `label_lag`
และ **corporate-action ledger ตาม Q10** — source pin แล้ว เหลือยืนยัน ex-date/timezone และ cross-check
Historical arrival assumption ของ S10 ไม่กำหนด daily-label lag; หากไม่มีหลักฐาน lag ให้รายงาน
ว่าไม่ทราบและขอคำตัดสิน แทนการอนุมานจากเวลาที่ดาวน์โหลดไฟล์ย้อนหลัง

### 3.5 Training audit check registry — S17

รายการนี้ล็อกวิธีตรวจระดับ protocol ก่อน M1; ทุก check ใช้เฉพาะ bounds ใน §3.1
ต้อง pin source paths/revisions, schema และ evidence output paths ก่อนรันจริง
Q01 ต้องผ่านก่อนอ่านแถวจริง โดยตรวจ metadata/reader และทดสอบด้วยข้อมูลสังเคราะห์;
หาก reader ต้อง decode แถวที่อยู่นอกขอบเขตก่อนกรอง ให้หยุด ไม่ทดลองอ่านไฟล์จริงเพื่อพิสูจน์

| ID | Input scope | Expected behavior / สิ่งที่ตรวจ | Severity และการจัดการเมื่อไม่ผ่าน | Evidence output |
|---|---|---|---|---|
| Q01 | ทุก input และ reader | บังคับ source/symbol/date allowlist ก่อน materialize/decode แถว; ไม่มีข้อมูลนอก bounds | BLOCKER: หยุด audit | Read manifest, metadata/reader review และผล boundary checks |
| Q02 | Intraday สี่หุ้น; labels สองหุ้น | Schema/types/required fields ตรง contract; lineage ระบุ source/revision และ raw record ได้ | BLOCKER เฉพาะส่วนที่ตรวจสอบไม่ได้ | Schema/provenance report และรายการ fields/keys ที่ผิด |
| Q03 | Intraday และ calendar/session evidence | ยืนยัน timezone, timestamp/bar-end semantics และ session schedule; ไม่เดาจากแท่งสุดท้าย | BLOCKER ของ source/วันที่เกี่ยวข้อง; `BLOCKED_SESSION` ตาม S14 | หลักฐานเวลา/session และ affected-date registry |
| Q04 | Keys และ timestamps ของแต่ละ source/symbol | ตรวจ unique keys, chronological order, exact/conflicting duplicates | บันทึกลำดับผิด; quarantine duplicates ขัดกัน; exact duplicates รอ disposition ตาม S13 | Key/order ledger และ raw-to-record lineage |
| Q05 | OHLC และ volume ของ intraday; ราคาของ labels | ราคามีค่าจำกัดและมากกว่า 0; low ≤ open/close ≤ high; volume/tick volume ไม่ติดลบ | QUARANTINE รายการผิด; zero volume/outlier เป็นข้อสอบสวน ไม่ใช่ error อัตโนมัติ | Invariant ledger พร้อม keys, rule และค่าที่ผิดใน scope |
| Q06 | Intraday ต่อ symbol/date กับ schedule ที่ยืนยันแล้ว | Coverage และ missing bars; แยก scheduled break/ไม่มีการซื้อขาย/feed gap เฉพาะเมื่อมีหลักฐาน | REPORT gaps; `UNKNOWN_GAP` เมื่อยืนยันไม่ได้; ไม่เติมแท่งหรือกำหนด minimum coverage เอง | Coverage/gap report แยก S0/S1 และเหตุผล |
| Q07 | Intraday ภายใน information set ของแต่ละวัน | Origin complete และ bar-end ≤ 15:59 Asia/Bangkok; บันทึก `origin_age` ตาม S11 | บันทึก unavailable/flags; ห้ามใช้แท่งหลัง cutoff หรือ threshold ที่ยังไม่อนุมัติ | Origin availability/age registry และ distribution แยกหุ้น/ช่วง |
| Q08 | Gold/Silver labels ของ KBANK/ADVANC ตาม arm | Source/raw-close contract, missing/conflicting labels และ availability evidence | ไม่แทน source; label ขาดเป็น unavailable; lag ไม่ทราบคง pending | Label provenance/missingness ledger และ lag evidence/unknowns |
| Q09 | Training dates/label availability ของ A1/A3 และ peer coverage | ระบุวันร่วม A1/A3 และวันที่หลุดพร้อมเหตุผล; ตรวจ peers ชุดเดียวกัน | REPORT readiness; arm ที่ไม่พร้อมคง blocked ไม่เปลี่ยนประชากรเงียบ ๆ | Common-date registry, exclusions และ peer coverage |
| Q10 | Corporate-action ledger ของ KBANK/ADVANC ใน S0/S1 | Materialize `δ_d` และ XD date จาก source ที่ pin (ดูย่อหน้าใต้ตาราง); ยืนยัน timezone ของ ex-date และเทียบสองแหล่งในช่วงทับ; วันที่ไม่มีหลักฐานเป็น `XD_UNKNOWN` ไม่ใช่ "ไม่มีปันผล" | BLOCKER ของ F0/F0C เฉพาะ symbol/ช่วงที่ยืนยัน ex-date ไม่ได้ | CA ledger + provenance, ผลเทียบสองแหล่ง และรายการ `XD_UNKNOWN` ต่อ symbol/วัน |

ทุกผลต้องระบุ check ID, scope/source revision, สถานะ, จำนวนที่ตรวจ/ได้รับผลกระทบ และ evidence reference
`BLOCKER` ห้ามรับรอง scope ที่ได้รับผลกระทบ; `QUARANTINE` คือแยกรายการในผล derived พร้อม lineage
ไม่แก้ input; `REPORT` ไม่ใช่การอนุมัติยกเว้นหรือคัดวันทิ้ง ผลที่ยังตรวจไม่ได้ต้องระบุเหตุผล ไม่รายงาน PASS

**Q10 — CA source ที่ pin · ทาง (ก) APPROVED ตาม S25** (พบจาก metadata inspection 2026-09-06; ยังไม่อ่านแถว):
[FEATURES.md](FEATURES.md) §3.5 บังคับ fail-closed สำหรับ corporate action และ features สามตัว
ใน `FS0` ต้องใช้ ledger นี้ — `f0_ret_prev_open` (ต้องมี `δ_t`), `f0c_is_xd`, `f0c_ca_window_open`
ตรวจ schema ของ raw sources แล้วพบว่ามีข้อมูลพอสำหรับ **cash dividend** ครบทั้ง S0 และ S1
จึงเดินทาง (ก) ไม่ต้องถอด features ออกจาก `FS0`:

| บทบาท | Source | ฟิลด์ | ครอบคลุม |
|---|---|---|---|
| CA ledger หลัก | `data/raw/yahoo_chart/1d/<sym>/<run>/response.json` | `chart.result[0].events.dividends[*].{amount, date}` | S0 + S1 ทั้งสอง symbol |
| Cross-check (S1) | `data/raw/setsmart_eod/1d/<sym>/<run>/eod_N_*.json` | `prior`, `dividendYield`, `adjustedPriceFlag` | ตั้งแต่ `2021-01-01` |

Yahoo response เป็นไฟล์เดียวกับที่ manifest pin เป็น Silver label แล้ว จึงมี `sha256` binding อยู่แล้ว
SETSMART มีทั้งชุด `eod_N` (unadjusted) และ `eod_Y` (adjusted) จากรอบดึงเดียวกัน ใช้เทียบกันได้อีกทาง

**สมมติฐานที่ M1 ต้องพิสูจน์ ไม่ใช่ข้อเท็จจริงที่รับแล้ว:**

1. `δ_t = close_{t-1} − prior_t` ของ SETSMART — เป็นการอนุมานจากชื่อฟิลด์ ต้องยืนยันด้วย
   ข้อมูลจริงใน S1 ก่อนใช้ ถ้าไม่ตรงให้ใช้ Yahoo อย่างเดียวและบันทึกว่า cross-check ใช้ไม่ได้
2. `date` ของ Yahoo เป็น epoch UTC และยังไม่ยืนยันว่าเป็น **ex-date** ตามปฏิทินไทย
   ต้องแปลง timezone แล้วเทียบกับ Q03 ก่อนทำ `f0c_is_xd`; แปลงผิดหนึ่งวันทำให้ XD flag เลื่อน
3. ช่วงทับ (`2021+`) ที่สองแหล่งไม่ตรงกันเป็น `XD_UNKNOWN` ไม่เลือกแหล่งที่ทำให้ผลดีขึ้น
4. **ตรวจ corporate action ที่ไม่ใช่เงินสด (S25):** ทั้งสอง source มีทั้งชุด raw และ adjusted
   จากรอบดึงเดียวกัน — S1 ใช้ `eod_Y / eod_N` ของ SETSMART, S0 ใช้ `adjclose / close` ของ Yahoo
   ปันผลเงินสดทำให้อัตราส่วนขยับเล็กน้อย แต่ split/stock dividend ทำให้กระโดดเป็นเศษส่วนชัด
   วันที่อัตราส่วนขยับเกินกว่า `δ` อธิบายได้ → `CA_UNKNOWN` ไม่ปล่อยผ่าน
   ตรวจได้จากข้อมูลที่ pin แล้วทั้งหมด ไม่ต้องหา source ใหม่

**ขอบเขตที่ยังปิดไม่ได้และต้องรายงานเป็นข้อจำกัด:** ทั้งสอง source ให้เฉพาะ **cash dividend**
ตรงกับ scope ของ FEATURES.md §3.5 พอดี แต่ **ไม่ครอบคลุม split/rights/stock dividend/merger**
และ **peer สี่ตัวยังไม่มี CA ledger** (ดึง Yahoo ไว้เฉพาะ KBANK/ADVANC) จึงคง
diagnostic flag overnight peer return `|·| > 3%` ตาม FEATURES.md §3.7 ไว้ตามเดิม
ห้ามเขียน `f0c_is_xd = 0` ทั้งคอลัมน์ในทุกกรณี เพราะขัดกฎ "ไม่มีบันทึก corporate action
ไม่ใช่หลักฐานว่าไม่มีปันผล" — ไม่มี ledger เมื่อใด แถวนั้นเป็น `XD_UNKNOWN`

ห้ามคำนวณ model scores, residuals หรือ target correlations ใน audit รอบนี้
ก่อนใช้ผลกับ validation ต้องอนุมัติ thresholds/dispositions ตาม S11/S16 และขอบเขตงานใหม่ก่อน

### 3.6 แผนเตรียม M1 และจุดหยุดรอบแรก — S18

เจ้าของอนุมัติคำแนะนำทั้ง 12 ข้อด้านล่างสำหรับบันทึกข้อตัดสินใจและเตรียมแผน M1
การเขียนโค้ดและคำสั่งรันต้องเสนอขอบเขตที่ตรวจสอบได้ให้อนุมัติก่อนดำเนินการ

| ข้อ | ข้อตัดสินใจที่อนุมัติ |
|---|---|
| 1 | เริ่ม S1 calibration ตาม S17 ก่อน; ตรวจ S0 แยกรอบภายหลัง ไม่ให้ S0 ขวางความพร้อมของ S1 |
| 2 | ใช้ Parquet ใน `data/final_data/master_dataset_1min_&_5min/1m/` ของสี่หุ้นตาม S08; ตรวจ metadata และ pin ไฟล์/revision ก่อนอ่านแถว |
| 3 | Labels ของ KBANK/ADVANC ใช้ Gold สำหรับ A1 และ Silver สำหรับ A3 ตาม lineage ใน §2.2/§4.1; ไม่ดาวน์โหลดใหม่หรือแทน source อัตโนมัติ |
| 4 | Input manifest ต้องระบุ path, checksum, schema, source revision, symbols และ inclusive date bounds; ค่าจริงต้องตรวจและ pin ก่อนรัน ไม่ถือว่ามี manifest แล้วจากการอนุมัตินี้ |
| 5 | หาก reader ต้อง decode ข้อมูลนอกช่วงก่อนกรอง ให้หยุด Q01 และเสนอวิธีเตรียม input พร้อมขอบเขตอนุมัติแยก; ห้ามโหลดทั้งหมดแล้วกรองใน pandas |
| 6 | Audit รอบแรกตรวจและสร้างรายงาน/ledger เท่านั้น; บันทึกรายการเสนอ quarantine/deduplicate เพื่อพิจารณา disposition ไม่แก้ต้นฉบับหรือ materialize ข้อมูลที่แก้แล้ว |
| 7 | หาก timezone/session ยืนยันไม่ได้ ให้ตรวจโครงสร้างและ invariants ที่ไม่พึ่งเวลาต่อได้เมื่อ Q01 ผ่าน แต่ block การรับรอง origin/cutoff ของ scope ที่เกี่ยวข้อง |
| 8 | เสนอ staleness threshold หลังเห็น distribution/coverage ของ S1 training แล้วให้เจ้าของอนุมัติ; ไม่กำหนดค่าล่วงหน้าหรือใช้ S0/validation ปรับ |
| 9 | Historical label lag ที่ไม่มีหลักฐานเป็น `UNKNOWN`; เสนอ assumption ให้ตัดสินก่อน M2 ไม่ใช้ retrieval timestamp เป็นหลักฐาน availability |
| 10 | เก็บ generated manifest/check results/ledgers ใต้ `artifacts/task3/v4/m1/<run_id>/`; `m1` ใน path หมายถึง milestone; `.gitignore` ครอบคลุม `artifacts/` แล้ว เก็บเฉพาะสรุปขนาดเล็กในเอกสาร |
| 11 | เตรียมร่าง `IMPLEMENTATION.md` เฉพาะ M1 โดยระบุ reader, checks Q01–Q09, output paths และ boundary tests ด้วยข้อมูลสังเคราะห์ ให้อนุมัติก่อนเขียนโค้ด |
| 12 | รอบแรกจบที่รายงาน S1 audit พร้อมข้อเสนอ threshold/dispositions และ blockers ให้เจ้าของตัดสินก่อนอ่าน validation หรือเริ่ม M2 |

ก่อนรันต้องตรวจว่า Gold/Silver เข้าถึงแบบ bounded ได้จริงทั้งคู่; หาก A3 ไม่พร้อม
ให้รายงานข้อจำกัดตาม Q08/Q09 ไม่เปลี่ยน source หรือวันร่วมโดยอัตโนมัติ
แผน implementation ต้องแยกการตรวจ metadata/Q01 ออกจากการอ่านข้อมูลจริงอย่างชัดเจน
และระบุว่า checks ใดหยุดหรือทำต่อได้เมื่อ source/time semantics ยังไม่ยืนยันตามข้อ 7

### 3.7 Input inventory และ implementation draft — S19

อนุมัติแนวทาง: (1) ตรวจ paths/schema metadata/lineage เพื่อเลือก exact inputs;
(2) Q01 BLOCKED เมื่อ metadata ไม่พอพิสูจน์ bounded decode;
(3) แยก audit modules ใต้ `pipeline/audit/`; (4) config ใต้ `configs/audit_s1.yaml`;
(5) JSON summaries/Parquet ledgers/Markdown report; (6) run ID ใหม่ไม่ overwrite พร้อม code/config/input hashes;
(7) synthetic boundary/check tests ก่อนข้อมูลจริง; (8) Q01 fail หยุดทั้งหมด ส่วนข้ออื่นแยก dependency;
(9) ใช้ dependencies เดิมและ Python 3.11; (10) จบรอบที่เอกสารและ manifest draft ก่อนอนุมัติโค้ด/รัน

รายละเอียดที่เสนออยู่ใน [IMPLEMENTATION.md](IMPLEMENTATION.md) และ
[input manifest draft](registries/audit_s1_input_manifest.draft.json)
Metadata inspection พบ Parquet inputs ทั้งห้าไฟล์มีหนึ่ง row group จึงยังไม่พิสูจน์ bounded decode;
Silver JSON ยังไม่ parse และต้องยืนยัน path/hash binding ก่อนใช้ สถานะ input จึงเป็น Q01 BLOCKED
ไม่ใช่ผล audit หรือเหตุผลผ่อน read boundary; การเตรียม bounded inputs ต้องเสนอ scope แยก

### 3.8 Bounded S1 snapshot preparation — S20

อนุมัติข้อกำหนดระดับ protocol ต่อไปนี้:

1. สร้าง snapshot ใหม่เฉพาะ S1 calibration `2021-01-04`–`2023-07-14` แบบ inclusive;
   ไม่แก้หรือเขียนทับ input ต้นฉบับ
2. ผู้ดูแลข้อมูลเป็นผู้รันและรับรอง snapshot จากสคริปต์ที่ review แล้ว; agent ออกแบบและทดสอบ
   สคริปต์ด้วยข้อมูลสังเคราะห์ได้ แต่ไม่มีสิทธิ์ decode ต้นฉบับเต็มเพื่อสร้าง snapshot
3. Input ทุกตัวต้องมาจาก exact manifest พร้อม checksum; ห้ามค้นหา revision หรือดาวน์โหลดแทนเอง
4. Snapshot ครอบคลุม intraday 1min ของ ADVANC, BBL, KBANK, KTB และ Gold/Silver labels
   ของ KBANK/ADVANC เฉพาะช่วง S1; ไม่รวม S0, validation หรือช่วงอื่น
5. Intraday เก็บทั้งวันสำหรับ quality audit แต่แบ่ง read units ตาม
   `source × symbol × trade_date × cutoff_partition` โดย `cutoff_partition` เป็น
   `AT_OR_BEFORE_15_59` หรือ `AFTER_15_59`; origin reader เปิดได้เฉพาะ partition แรก
6. การแบ่งตาม timestamp/bar-end ที่มีอยู่เป็นการจัดเก็บ ไม่รับรอง time semantics;
   Q03 ต้องยืนยัน timezone, bar-end และ session ก่อนรับรอง availability
7. Silver ต้องมีหลักฐาน exact `path → sha256` ก่อนแปลง; ห้ามจับคู่ path/hash จากลำดับ list
8. การสร้าง snapshot รักษาค่าทุก field ไม่ normalize ราคา/timezone ไม่เติมแท่ง ไม่ deduplicate;
   บันทึก source/output hashes, filter spec, script/config hash และผลเทียบทุก field ของแถวที่เลือก
9. เขียน output ลง snapshot ID/directory ใหม่แบบ exclusive ผ่านสถานะ `WRITING` → `READY`;
   failure ใช้ `FAILED`, ห้าม audit reader ใช้ snapshot ที่ไม่ `READY` และห้าม overwrite/resume เงียบ ๆ
10. Generated data อยู่ใต้ `data/processed/task3_v4/s1_audit_snapshot/<snapshot_id>/`
    ซึ่งถูก ignore; เก็บ registry ขนาดเล็กที่ไม่มีราคา/สถิติของช่วงกันออกไว้ใต้
    `src/task3/versions4/registries/`

เกณฑ์ `READY` คือ checksum/path binding ครบทุก input, schema และ bounds ตรง specification,
ไม่มี output row นอก S1, selected rows ตรง source ทุก field, read units มี bounds ที่ตรวจจาก metadata
ได้ก่อน decode และ verification report ไม่มีสถิติหรือรายละเอียดแถวของช่วงกันออก
ถ้า input บางส่วนยังไม่พร้อม ให้ block เฉพาะ source นั้นและทดสอบ synthetic path ต่อได้
แต่ห้ามประกาศ snapshot/Q01 พร้อมทั้งชุด สถานะ `READY` เป็นเพียงเงื่อนไขก่อน audit ไม่ใช่ M1 PASS

รายละเอียดสคริปต์และ checklist สำหรับผู้รันอยู่ใน [IMPLEMENTATION.md](IMPLEMENTATION.md)
การเขียนสคริปต์ การ decode input จริง และการรัน snapshot ต้องได้รับอนุมัติแยกตามขอบเขตไฟล์/คำสั่ง

### 3.9 Session schedule และค่าที่รับจาก M1 รอบแรก — S26

audit รอบแรก (2026-09-06) ทำให้ Q03 FAIL ทั้ง 2,452 symbol-days ด้วยเหตุ `SOURCE_TIMEZONE_ABSENT`:
raw CSV ของ intraday ไม่มี timezone metadata ตาม README ของ master dataset ดังนั้น
`timezone_verified` ยืนยันได้แค่ว่า normalize แล้ว ไม่ใช่ว่าตรวจกับต้นทางแล้ว
เจ้าของอนุมัติสี่ข้อต่อไปนี้เมื่อ 2026-09-07 เพื่อปิดช่องนั้น:

**1. Session schedule ของ SET (main board)** — เป็นค่าที่เจ้าของตัดสิน ไม่ใช่ค่าที่วัดจากข้อมูล:

| ช่วง | เวลา (Asia/Bangkok, อ้างตาม `bar_end`) |
|---|---|
| Pre-open call 1 | 09:55–09:59 · call — แท่งรับได้ แต่ไม่นับเป็น expected |
| Morning session | 10:00–12:30 · core |
| Midday break | 12:31–13:59 · **ไม่ใช่ gap** |
| Pre-open call 2 | 14:00–14:29 · call |
| Afternoon session | 14:30–16:30 · core |
| Random close tail | 16:31–16:41 · call |

Expected core = 272 นาที/วัน · แท่งที่ `bar_end` อยู่นอกทุกช่วง = `OUT_OF_SESSION`
ตารางนี้เป็น **approved input** ของ Q06 ไม่ใช่สิ่งที่อนุมานจากแท่งสุดท้าย จึงไม่ขัด S14

ร่างแรกของตารางนี้ผิดสองจุดและ audit จับได้ทั้งคู่ — บันทึกไว้เพราะเป็นตัวอย่างว่า
gate ทำงาน ไม่ใช่ว่าเราปรับตารางให้ผ่าน:

1. ขอบเขตเป็นค่า `bar_end` จึงเลื่อนจากเวลานาฬิกาไปหนึ่งนาทีที่ขอบปิด — แท่งที่ครอบนาที
   16:40→16:41 มี `bar_end` = 16:41 · ร่างแรกใช้ 16:40
2. ร่างแรกลืม **pre-open call รอบบ่าย** ทำให้แท่ง 14:26–14:29 กลายเป็น `OUT_OF_SESSION`
   ทั้ง 1,679 วัน กระจายเท่ากันทั้งสี่ symbols (419–426 วันต่อตัว) ซึ่งเป็นรูปแบบของ
   ตารางที่ขาดช่วง ไม่ใช่ข้อมูลเสียรายตัว

**2. Calendar evidence จาก SETSMART** — Q03 เทียบชุดวันทำการของ intraday กับชุดวันใน SETSMART EOD
ได้ (§6 ระบุ purpose ของ Q03 ว่า `STRUCTURE` + calendar evidence อยู่แล้ว)
ผลเทียบตัดความเป็นไปได้ว่าวันถูกจัดผิดวัน แต่**ไม่ตัด** offset ภายในวัน

**3. Close corroboration** — อนุญาตให้ Q03 เทียบ close ของ **แท่งสุดท้ายของวัน** กับ close รายวัน
ของ SETSMART โดยใช้ `eod_N` ใน purpose `CA` (ไม่ใช่ Gold label) เพื่อให้ข้อยกเว้นของ §4.3 ข้อ 5
แคบที่สุด · ใช้ได้เฉพาะเพื่อยืนยันเวลา ห้ามนำไปสร้าง target, feature หรือ score
**ห้ามใช้แท่ง 15:59** เพราะช่องว่าง 15:59 → close คือสิ่งที่ v4 ต้องทำนาย (D01)

มี daily series เฉพาะ KBANK/ADVANC ส่วน BBL/KTB ไม่มี · ทั้งสี่มาจาก feed เดียวกัน (`source=mt5`)
และผ่าน normalization ชุดเดียวกัน จึงตัดสิน **ระดับ source**: source ที่นาฬิกาผ่านการยืนยันบน
symbol ที่ทดสอบได้ ถือว่ายืนยันแล้วสำหรับทุก symbol ที่ source นั้นส่งในช่วงเดียวกัน
ข้อนี้เป็นการอนุมานที่ต้องเปิดเผยในรายงาน ไม่ใช่การวัดตรงของ BBL/KTB

**4. ค่าที่รับจาก M1 รอบแรก** — บันทึกใน
[`registries/m1_accepted_values.json`](registries/m1_accepted_values.json):
staleness threshold `120` วินาที (p99 ของ `origin_age` บน training),
`min_coverage` `208` แท่ง/วัน (p05 บน training), และตัด `2021-04-01` ทั้งสี่ symbols
(วันนั้นมี label ครบแต่ intraday มี 4 แท่ง = ฟีดล่ม ไม่ใช่วันหยุด)
**`label_lag` ยัง PENDING** ไม่มี arrival evidence ในทั้งสอง source ต้องตัดสินแยกตาม S10

ค่าเหล่านี้เป็น **ผลลัพธ์ของ M1** จึงห้ามปรากฏใน `configs/audit_s1.yaml`; loader ต้อง reject
M2 อ่านค่าจาก registry ไม่ใช่จาก audit config

หลักฐาน S26: เจ้าของระบุ "ทำให้หมดเลย" เมื่อ 2026-09-07 หลัง review ข้อเสนอห้าข้อจากรายงาน audit
การอนุมัติตารางเวลาเป็นการตัดสินของเจ้าของ ไม่ใช่หลักฐานที่ pin จากแหล่งภายนอกใน repo
หากภายหลังพบว่าตารางไม่ตรง ต้องรัน Q03/Q06 ใหม่และถือว่าค่าที่รับไว้เป็นโมฆะ

### 3.10 Disposition ของ `CLOSE_MISMATCH` และ `label_lag` — S27

รอบที่รันหลัง S26 ผ่าน 9 ใน 10 checks เหลือ Q03 ติด 13 symbol-days ใน 8 วันที่
(KBANK 8, ADVANC 5; ห้าในแปดวันโดนทั้งสอง symbol) ที่ close ของแท่งสุดท้ายไม่ตรง
independent close เกิน tolerance เจ้าของตัดสินสองข้อเมื่อ 2026-09-07:

**1. 13 symbol-days เป็น `NO_PREDICTION`** — ไม่มี origin และไม่มี target ในวันเหล่านั้น
แต่แท่งยังอยู่ในประวัติให้ feature ของวันอื่นย้อนดูได้
เหตุผล: ข้อบกพร่องอยู่ที่ฟีด intraday ช่วงใกล้ปิด ส่วน label มาจาก SETSMART จึงไม่กระทบ
แต่เมื่อฟีดพลาดราคาปิดของวันนั้น จะเชื่อ origin ที่ 15:59 ของวันเดียวกันเต็มที่ไม่ได้
เป็นคนละชั้นกับ `2021-04-01` ซึ่งเป็น `UNUSABLE` เต็มวัน · คิดเป็น 13 จาก 1,226 วัน ≈ 1%
วันที่ถูก disposition แล้วไม่นับเป็น blocker ที่ยังเปิดอยู่ แต่ก็ไม่ใช่วันที่ `CONFIRMED`

**2. `label_lag = 1` วันทำการ** — ราคาปิดของวัน `t` นิ่งหลัง 16:30 ของวัน `t`
ขณะที่ cutoff อยู่ 15:59 ของวันเดียวกัน กฎ fit-as-of ตาม S06 จึงต้องเผื่ออย่างน้อยหนึ่งวัน
**เป็นสมมติฐานตาม S10 ไม่ใช่ค่าที่วัดจากข้อมูล** เพราะไม่มี source ใดบันทึกเวลาที่ข้อมูลมาถึง
รายงาน M5 ต้องระบุข้อจำกัดนี้ตรง ๆ และถ้ามี arrival evidence ภายหลังต้องทบทวนค่าใหม่

หลักฐาน S27: เจ้าของระบุ "ตามที่แนะนำทั้ง 2 ข้อ บันทึกเป็น S27 เลย" เมื่อ 2026-09-07
ค่าทั้งสองบันทึกใน [`registries/m1_accepted_values.json`](registries/m1_accepted_values.json)

### 3.11 การรับรอง M1 — S28

เจ้าของรับรอง M1 เมื่อ 2026-09-07 ในขอบเขต **`S1_READY / S0_BLOCKED`** ตาม §3.4

หลักฐานที่ใช้รับรอง — run `20260906T175319Z-dc3fb7` บน snapshot `s1_calib_004`
(กติกาที่ใช้รัน: `v4-protocol-draft-22`; S28 เป็นบันทึกการรับรอง ไม่เปลี่ยนกฎที่ audit พึ่ง
config/manifest จึงยัง pin draft-22 ตามที่ผลิตหลักฐานนั้นจริง):

| เกณฑ์ S16 | สถานะ |
|---|---|
| Checks ของ scope ที่อนุมัติรันครบ | Q01–Q10 PASS ครบ |
| ปัญหาทุกข้อมี disposition | `2021-04-01` = `UNUSABLE`; 13 symbol-days = `NO_PREDICTION`; 16 วัน `OUTAGE_SUSPECTED` และ 117 วันต่ำกว่า `min_coverage` รายงานไว้ให้ M2 กรอง |
| usable/unusable registry, coverage, lineage | `m1_accepted_values.json` + `coverage`/`origins`/`issues` ledgers + Q02 PASS |
| ไม่มี blocker ขวาง M2 scope ที่รับรอง | ไม่มี finding ที่ยังเปิด |
| timezone/session verification | ปิดตาม S26 (schedule + calendar + close corroboration 1,213/1,226) |
| staleness / minimum coverage / `label_lag` | `120` s · `208` แท่ง · `1` วันทำการ (สมมติฐานตาม S10) |
| Corporate-action ledger ตาม Q10 | 10 events `CONFIRMED`; `prior` cross-check ไม่พร้อมใช้ จึงใช้ Yahoo อย่างเดียวตาม §6 ขั้น 2 |

**สิ่งที่การรับรองนี้ไม่ครอบ:**

- **S0 ยัง blocked** — arm `A2_S0S1` และการเทียบ history ยังทำไม่ได้จนกว่าจะมี snapshot ของ S0
  พร้อม manifest ที่อนุมัติแยก · ห้ามประกาศว่าข้อมูลพร้อมครบทุก arm
- ไม่ขยายสิทธิ์ใด ๆ ไปยัง S2 · final test ยังปิดตลอด v4 ตาม S02
- ตัวจับ non-cash ของ Q10 ยังไม่มี positive control เพราะ S1 ไม่มี split/par change เลย
- `label_lag` เป็นสมมติฐาน ไม่ใช่การวัด — รายงาน M5 ต้องระบุตรง ๆ

หลักฐาน S28: เจ้าของระบุ "รับรอง M1 เลย" เมื่อ 2026-09-07

### 3.12 การรับรอง M2 และกติกาความครบถ้วนที่ใช้ต่อ — S31

เจ้าของรับผลรอบอ้างอิง M2 เมื่อ 2026-09-07 ตามที่รันจริง หลักฐานคือ run `20260907T054524Z-3f6e04`
และการรันซ้ำ `20260907T055540Z-3f6e04` ที่ให้ metric ทั้ง 1,960 ค่าตรงกันทุกบิต

| เกณฑ์จบ M2 | สถานะ |
|---|---|
| ทั้งสองหุ้นรันครบตาม spec ที่อนุมัติ | 540 fits · FS0/FS1 × ห้า spec × 27 blocks × สองหุ้น |
| ผ่าน leakage checks | L-D01 / L-D01-target / L-D08 PASS ทุก fit |
| ทำซ้ำได้ตาม tolerance | ต่างสุด `0.0` เทียบ tolerance `1e-9` |
| ค่าที่ D04/D06/D07/D08 เปิดไว้ถูก pin ก่อนรัน | `m2_frozen_values.json` (S29) |

**S31 ปิดสามเรื่องพร้อมกัน:**

1. **สี่ค่าที่ค้าง (P1) เซ็นรับแล้ว** — `mae_non_inferiority_tolerance = 0.02` บาท · ลำดับ tie-break
   ห้าขั้น · `fit_block_length = 18` วันทำการ · seeds `[0,1,2,3,4]` และ parameters อ้างอิงของ v3
   ทั้งหมดอยู่ใน `m2_frozen_values.json` และ **ต้องนิ่งตั้งแต่วินาทีนี้จนจบ M4**
   การแก้ค่าใดค่าหนึ่งหลังเห็นคะแนน M4 เป็น revision ใหม่ ไม่ใช่การแก้ไข
2. **`eligibility` / `tie_break` / `mae_non_inferiority_tolerance` / `ci_rule` ของ D08 ปิดครบ**
   ก่อนเห็นผล M4 ตามที่ §9 บังคับ
3. **กติกาความครบถ้วนต่อหน้าต่างสลับเป็น `calibrated_training_p05` ตั้งแต่ P3 เป็นต้นไป**
   เลข M2 ที่รันไปแล้วไม่แก้ — `coverage_rule_history` ใน registry บันทึกว่ารอบใดใช้กติกาใด
   และ `run_report.json` ของทุก run บันทึก `coverage_rule` ที่บังคับใช้จริงในรอบนั้น

**สิ่งที่การรับรองนี้ไม่ครอบ:**

- **ตัวเลข M2 ไม่ใช่ comparator ของ M4** — คนละกติกาความครบถ้วน จึงคนละค่า feature
  M4 ต้องเทียบกับ baseline ที่รันใต้ `calibrated_training_p05` (P3) เท่านั้น
- ไม่ขยายขอบเขตไป arm `A2_S0S1` (S0 ยัง blocked) และไม่แตะ S2
- ผล M2 นับเป็น development evidence ที่เห็นแล้ว · `prior_visibility` ใน `m3_hypotheses.json`
  บันทึกว่า V13/V14 สืบมาจากผลนั้น รายงาน M5 ต้องระบุตรง ๆ ว่าไม่ใช่คำทำนายแบบปิดตา

**Baseline ใต้กติกาใหม่ (P3) — run `20260907T091454Z-e3a636`:**

| หุ้น | Set | N | B0_RW | B1_DRIFT | B2_OLS_F0 | RIDGE | ET_ENS5 |
|---|---|---:|---:|---:|---:|---:|---:|
| KBANK | FS0 | 510 | 0.4985 | 0.4984 | 0.4976 | 0.4985 | 0.5030 |
| KBANK | FS1 | 510 | 0.4985 | 0.4984 | 0.4976 | 0.4775 | **0.4748** |
| ADVANC | FS0 | 508 | 1.1333 | 1.1346 | 1.1221 | 1.1252 | 1.1297 |
| ADVANC | FS1 | 508 | 1.1333 | 1.1346 | 1.1221 | 1.1052 | **1.1020** |

ประชากรเท่าเดิม (510/508) และ B0/B1 ตรงทุกหลักกับรอบ M2 ตามที่ควรเป็น — สอง baseline นั้น
ไม่อ่าน feature เลย จึงเป็นตัวตรวจว่าการสลับกติกาไม่ได้ไปแตะประชากรหรือ target
สิ่งที่เปลี่ยนคือค่า feature เท่านั้น **นี่คือชุดตัวเลขที่ M4 ต้องใช้เทียบ ไม่ใช่ตัวเลขรอบ M2**

`configs/m2_reference.yaml` ยัง pin `v4-protocol-draft-22` ตามที่ผลิตหลักฐาน P3 จริง
ด้วยเหตุผลเดียวกับ §3.11 — แก้ config ย้อนหลังจะทำให้ digest ใน `run_report.json` ตรวจไม่ได้

หลักฐาน S31: คำสั่งเจ้าของเมื่อ 2026-09-07 ให้เคลียร์เอกสารที่ขัดกันและปิด M2 อย่างเป็นทางการ

<a id="p4"></a>

## 4. Data zones และ validation

**Final test ปิดตลอด v4:** ไม่อ่านแถว feature/label ไม่ทำ quality audit, EDA, prediction,
scoring หรือสร้าง test fixture จากช่วงนั้น รวมถึงไม่ใช้ aggregate statistics ของช่วงนั้นตัดสินใจ
ก่อนอนุมัติขอบเขตรันจริง อ่านได้เฉพาะเอกสาร รายชื่อไฟล์ และ schema metadata ที่ไม่เปิดค่าข้อมูล

**สถานะ D03: POLICY_APPROVED ตาม S21 — ยืนยัน zones/folds และวิธี validation; ยังไม่ใช่สิทธิ์รันหรืออ่านข้อมูลจริง**

### 4.1 Zone boundaries ที่อนุมัติตาม S21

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

`A3_S1_SILVER` เปรียบเทียบผลของ label source บน S1 โดยคุม training dates ตาม S15
ผลนี้ไม่รับประกันว่า source effect จะเท่ากันใน S0 จึงหักออกจาก `A2 - A1` แล้วอ้างว่า
แยกผลของ calendar/regime ได้แน่นอนไม่ได้ ให้รายงานแต่ละ comparison พร้อมข้อจำกัด

**S08 — Peer set (APPROVED):** ตรึง peer set เป็นสี่ symbol (`ADVANC`, `BBL`, `KBANK`,
`KTB`) เท่ากันทุก arm ตาม §7 การทดลองเพิ่มเป็นเจ็ดตัวเป็นสมมติฐานแยกที่รันบน S1 เท่านั้น
ไม่นำมาปนกับการเทียบ history

**Silver บน S1 สำหรับ A3:** master ใช้ Gold ตั้งแต่ seam จึงต้อง materialize Silver ของ S1
จาก raw response ที่ lineage อ้างไว้ ซึ่งอยู่ใต้ `data/raw/` และถูก gitignore
ต้อง pin `raw_sha256` จาก `master_prices_v1_1.lineage.json` ใน config ของ A3
และตรวจ hash ก่อนรัน ไม่ดึงใหม่จาก network ระหว่างการทดลอง

**Gate ของ A2:** M1 ต้องยืนยันก่อนว่าช่วง S0 มี intraday coverage, session schedule และ
calendar ที่ใช้ cutoff 15:59 ได้จริง ถ้าไม่ผ่านให้บันทึกเหตุผลและรับรองเฉพาะ S1 scope ที่พร้อมตาม S16
ไม่ชดเชยด้วยการขยับ boundary หรือเปิด S2

การเปลี่ยน resolution ไม่ทำให้ test เดิมกลายเป็นข้อมูล development การทำ manifest/log/report
ต้องไม่เปิดเผยสถิติจาก S2 หรือ POST_DEV_EXCLUDED แม้เป็น aggregate หรือใช้เป็น fixture

### 4.2 Validation design ที่อนุมัติ และ fit schedule ที่ยังต้อง pin

**สมมติฐานการใช้งานที่เจ้าของยืนยัน (S05):** ใช้โมเดลคงที่ต่อหุ้นตลอด
`2026-09-26`–`2026-10-25` ไม่ refit, partial-fit หรือปรับ learned preprocessing ระหว่าง window
Feature inputs เปลี่ยนตามข้อมูลที่พร้อมใช้แต่ละวันได้ภายใต้สูตรเดิม
นี่เป็นเงื่อนไขออกแบบ validation; การ fit/deploy จริงยังอยู่นอก v4 และ S2 ยังปิด

เสนอ **expanding walk-forward ที่ fit หนึ่งครั้งต่อ prediction block แล้ว freeze ภายใน block**
ใช้ folds เป็นหน่วยรายงาน และ fit blocks เป็นหน่วยจำลองการใช้โมเดลคงที่หลายสัปดาห์
แทนข้อเสนอเดิมที่ fit ครั้งเดียวแล้วทำนายทั้งปี

| Fold ตาม S21 | Validation dates | บทบาทตาม session schedule ที่ต้องตรวจ |
|---|---|---|
| F1 | `2023-07-17`–`2024-03-22` | ช่วง regime A |
| F2 | `2024-03-25`–`2024-12-04` | ช่วงเปลี่ยน A → B |
| F3 | `2024-12-06`–`2025-08-25` | ช่วง regime B |

วันจริง/coverage ต้องตรวจใน M1 ก่อน pin registry; ไม่ถือว่าข้อมูลใหม่มี 510 วันหรือ 24 fit blocks
เท่ากับ v3 โดยอัตโนมัติ ข้อเสนอใช้วิธีแบ่ง block ของ v3 เป็นจุดเริ่มต้น:

- ความยาว block เท่าจำนวนวันทำนายจริงใน deployment window ตาม calendar ที่ยืนยันแล้ว
  และ block ท้าย fold รับเศษ; ตัวเลขยังต้อง pin ก่อนรัน ไม่ใช้ 22 วันจาก v3 อัตโนมัติ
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
- Training end/as-of ต่อ block, minimum coverage และ inner split sizes
**S25 — Warm-up ไม่ข้ามโซน (APPROVED):** ข้อเสนอเดิมที่ให้เปิดสิทธิ์อ่านแท่งข้ามโซน **ถอนแล้ว**
เพราะมองข้ามว่า daily features กินไปถึง label ไม่ใช่แค่แท่งราคา: `ρ_d = ln((P_d+δ_d)/P_{d-1})`
ทำให้ `f1_dret_*`, `f1_dvol_*`, `f1_dloc_22d` และ `f1_gap_*` ต้องมี `P_d` ย้อนหลัง
A1 ใช้ Gold ซึ่งเริ่ม `2021-01-01` จึงไม่มี label ให้ warm-up ไม่ว่าจะเปิดสิทธิ์อ่านแท่งหรือไม่
และการเอา Silver มาเติมจะทำลายนิยามของ arm ทันที

**กฎเดียวที่ใช้:** แถว feature จะถูกสร้างก็ต่อเมื่อ **input ทุกตัวหาได้จาก source ที่ arm นั้น
มีสิทธิ์** — ไม่มีการอ่านข้ามโซนในทุกกรณี แถวที่ warm-up ไม่พอให้ **ตัดออก** ไม่ impute

- A1/A3: training ที่ใช้ได้จริงเริ่ม ~61 วันทำการหลัง `2021-01-04` (≈ `2021-04-05`; pin ตาม calendar จริงใน M1)
- A2: เริ่ม ~61 วันทำการหลัง `2017-10-18`
- ไม่ต้องเพิ่ม read permission ใหม่ ไม่เพิ่มพื้นที่ leak และไม่มีแถวที่ถูก impute เป็น 0 ปลอม
- "A1 มีวันน้อยกว่า 61 วัน" เป็น **คุณสมบัติของ arm ที่รายงานตรง ๆ** ไม่ใช่ confound ที่ซ่อนอยู่
- ต้องรายงาน first usable training date ต่อ arm ต่อหุ้น เสมอ

ต้นทุนคือ 61 จาก ~615 วันของ S1 calibration (~10%) ซึ่งถูกกว่าการมี feature ปลอม 61 แถว

**ยังต้องปิดก่อน M2:**

- ค่า `label_lag` — วัด lag จริงของทั้ง Gold และ Silver ใน M1 แล้วใช้ `max` ตาม S25 (§3.3)
  เป็นรายการเดียวกับ label availability rule ใน §2.2 จึงต้องปิดพร้อม D01
- Calendar วันหยุดไทยของ deployment window และ block lengths — ข้อเสนอ 22 วันทำการยืมจาก v3
  ยาวเกิน 26 ก.ย.–25 ต.ค. 2026 ซึ่งเหลือ ~18 วันทำการหลังหักวันหยุด ต้อง pin ตาม calendar จริง
- Training end/as-of ต่อ block, minimum coverage และ inner split sizes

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
- Date exclusions จาก M1 ต้องมี reason ledger และอนุมัติก่อนใช้ผล M2;
  thresholds ที่อาศัยข้อมูลต้องมาจาก training-only audit ตาม §3.1 ก่อนใช้กับ validation
  หาก coverage ไม่พอ ให้หยุดเสนอปรับ development schedule; ห้ามดึง final test มาชดเชย

### 4.5 Prior visibility และข้อจำกัดของผล

S1 เป็นช่วง development ที่เคยใช้เลือกแบบใน v3 จึงไม่อ้างว่าเป็นข้อมูลใหม่ที่ไม่เคยเห็น
การเปลี่ยน resolution ไม่ลบประวัตินี้ ผล validation ของ v4 ใช้พัฒนา/จัดอันดับ candidate
และต้องเปิดเผยทั้งการใช้ S1 ในอดีตกับการใช้ผล M2/M4 ตัดสินใจในเวอร์ชันนี้
ไม่มีขั้นยืนยันบน untouched test ใน v4 และไม่เปรียบเทียบกับผล v3 ที่ถูก embargo เพื่อเลือกแบบ

### 4.6 รายละเอียด D03 ที่ต้องปิดก่อนรัน

Boundaries และ fold dates ยืนยันตาม S21; ขอบเขต training history ยืนยันครบสาม arm ตาม S07
รวม `A3_S1_SILVER` แล้ว ยังต้อง pin calendar, วันที่ว่างระหว่าง folds และ fit-block registry
การไม่ refit ภายใน deployment window ยืนยันแล้วตาม S05 และวันที่ training label สุดท้าย
สำหรับแผน deploy ยืนยันแล้วตาม S06 (fit ชิดสุด ลบ `label_lag`); เหลือเพียงการวัด `label_lag` และ pin
block length ตาม calendar จริงใน M1
จากนั้น pin inner splits/availability/coverage และ read checks ก่อนอนุญาตงานที่พึ่งรายละเอียดเหล่านี้
การอนุมัติ zone boundary อย่างเดียวไม่อนุมัติ EDA ทุกชนิดหรือปิด gate M0 ทั้งหมด

### 4.7 Split และสิทธิ์ใช้ข้อมูล — S24

ช่วงวันที่ในตารางนี้เป็น inclusive ตาม timezone Asia/Bangkok และใช้เฉพาะวัน/หุ้น/source
ใน registry ที่อนุมัติ วันที่ซึ่งไม่อยู่ใน allowlist ให้ปฏิเสธ ไม่เติมช่องว่างระหว่าง zones/folds เอง
ตารางเป็น contract ของสิทธิ์เมื่ออนุมัติ stage/run แล้ว ไม่ใช่คำสั่งให้เปิดข้อมูลทุกช่วงทันที

| Zone / บทบาท | ช่วงวันที่ | ใช้ได้ | ห้ามใช้ |
|---|---|---|---|
| S0 optional training | 2017-10-18–2020-12-30 | Training เพิ่มเฉพาะ A2 และ quality audit แยกรอบ | Validation scoring และการตั้ง threshold หลักของ S1 |
| S1 training prefix / calibration | 2021-01-04–2023-07-14 | Training audit/calibration ตาม S17; signal EDA เมื่ออนุมัติ scope; training ตาม fit-as-of | ถือว่าทุก label พร้อม fit โดยไม่ตรวจ lag |
| S1 validation F1 | 2023-07-17–2024-03-22 | OOF prediction/scoring ของ blocks ที่ลงทะเบียน | Fit/tune ด้วย label ของ block ที่กำลังทำนาย |
| S1 validation F2 | 2024-03-25–2024-12-04 | เช่นเดียวกับ F1 | เช่นเดียวกับ F1 |
| S1 validation F3 | 2024-12-06–2025-08-25 | เช่นเดียวกับ F1 | เช่นเดียวกับ F1 |
| S2 final test | 2025-08-26–2026-08-25 | ไม่มี data-row access ใน v4 | Audit/EDA/features/fit/predict/score และสถิติรวมทุกชนิด |
| POST_DEV_EXCLUDED | ตั้งแต่ 2026-08-26 | ไม่มี data-row access ใน v4 รอบนี้ | ใช้เป็น training/validation/test หรือ input ของ peers/events |

**Training เป็นชุดที่เปลี่ยนตาม fit block ไม่ใช่ S1 ทั้งก้อน:**
ให้ V_b เป็นวันทำนายของ block b และ f_b เป็น fit-as-of ก่อนวันแรกของ V_b
T_b รับเฉพาะวันที่ก่อน V_b, อยู่ใน pool ของ arm, ผ่าน quality/label-source policy
และ label พร้อมใช้ไม่เกิน f_b ตาม availability evidence/lag ที่อนุมัติ
ต้องยืนยัน `T_b ∩ V_b = ∅` และ training date ทุกวันก่อน validation date แรกของ block

วันใน validation block เก่าเข้า T ของ block ถัดไปได้เมื่อผ่าน fit-as-of แล้วตาม expanding design
แต่ห้าม refit หรือแก้ OOF prediction ของ block เก่าย้อนหลัง การเรียกช่วงนั้นว่า validation
จึงไม่ใช่ข้อห้ามถาวรต่อ training ภายหลัง; ข้อห้ามคือการใช้ label ก่อนเวลาที่จำลองว่าเห็นได้
S0/S1 source ตาม A1/A2/A3 และ common dates ของ A1/A3 ยังคุมแยกตาม S07/S15

**Stage permissions ภายในขอบเขตวันที่ที่อนุญาต:**

| Stage | สิทธิ์ input | ขอบที่ต้องยืนยัน |
|---|---|---|
| Quality calibration / signal EDA | Calibration prefix ตาม approved purpose; S0 แยกตาม scope | Quality thresholds ไม่มาจาก validation distribution; quality audit ไม่ทำ signal analysis |
| Outer fit | T_b เท่านั้น | Model/scaler/imputer/selector/tuned state ใช้เฉพาะ training ของ block |
| Inner tuning | Inner train/valid แบ่งตามเวลาอยู่ภายใน T_b ทั้งคู่ | Fit transforms ใน inner train เท่านั้น; inner valid ใช้เลือก params แล้ว refit บน T_b |
| Predict วัน t | Artifact ที่ freeze สำหรับ b + features ที่พร้อม ณ cutoff ของ t | ไม่เห็น P_t/gap_t หรือข้อมูลหลัง cutoff รวม peers และ metadata |
| Score | Predictions ที่บันทึกแล้ว + Gold labels ของ V_b ตาม scoring permission | ห้ามส่ง label ของ V_b กลับเข้า fit/predict ของ block เดิม |
| Select / research รอบใหม่ | ผล development ที่ลงทะเบียนและผ่าน integrity | บันทึก validation reuse/prior visibility; ไม่อ้างว่าเป็น untouched evaluation |

**Historical features กับ learned state ต้องแยกกัน:** feature inputs เปลี่ยนตามวันได้ภายใต้สูตรเดิม
และ input availability ณ cutoff ของวันนั้น เช่น lagged close/gap ที่ label พร้อมแล้ว
ส่วน fitted model/scaler/tuned parameters ต้อง freeze ตลอด block การใช้สูตร rolling ที่เป็น
feature กับการ fit beta/selector/model ต้องระบุให้ชัดใน registry; ถ้าเป็น learned transform
ให้ใช้ fit scope ของ training ตาม D04/D09 ไม่อ้างคำว่า rolling เพื่อเลี่ยง fit gate
ทุก historical training feature ต้องสร้างตาม cutoff ของวัน historical row นั้น ไม่ใช้ข้อมูล
ที่มารู้ภายหลังเพียงเพราะตอน fit ปัจจุบันสามารถอ่าน label เก่าได้

**Read gate สองชั้น:** (1) zone/source/symbol/stage allowlist ก่อน decode/materialize;
(2) feature/label availability ตาม historical cutoff หรือ fit-as-of ของ stage นั้น
Date filter อย่างเดียวไม่พอ และการมีไฟล์ทั้งหมดในเครื่องไม่ให้สิทธิ์อ่านมันทั้งก้อน
ต้องตรวจ bounds ก่อนอ่าน แล้วรัน quality checks บนส่วนที่ stage มีสิทธิ์เท่านั้น
Manifest/cache/artifact ต้องผูก source/config/code revision, scope, arm, fold/block และ fit-as-of
เพื่อไม่หยิบ state ของ full-data/อีก block/อีก arm กลับมาใช้โดยไม่ตรวจ identity

<a id="p5"></a>

## 5. Preprocessing และ normalization

**D04 / S21 — แนวทางที่อนุมัติ:**

- Ridge ใช้ StandardScaler ที่ fit จาก training ของแต่ละ block เท่านั้น; ExtraTrees ไม่ scale
  ใช้สูตร features และวันประเมินเดียวกันเพื่อให้เทียบกันได้
- รอบอ้างอิงใช้ constant imputation ตามความหมาย feature; ค่าต่อ feature **ปิดแล้ว**
  ใน [FEATURES.md](FEATURES.md) §9 (2026-09-06) ซึ่งเป็นเจ้าของค่าเหล่านั้น
  ลำดับบังคับคือ คำนวณ → บันทึก reason code → impute; ไม่เปลี่ยนเป็น training-median
  imputation ในรอบเดียวกัน และไม่ fit imputer
- ไม่ impute target/origin ไม่เติม OHLC และไม่ clip/winsorize target หรือราคาจริงเพียงเพราะสุดโต่ง
  ค่าผิด invariant ใช้ disposition ของ §3
- การเปลี่ยน imputer/scaler/target transform เป็น specification ใหม่ตาม §6/§8
  target หลักยังเป็น closing gap หน่วยบาท และแปลงกลับด้วยการบวก origin ตาม §2
- เก็บ feature order, constants, scaler parameters, fit-row keys/bounds และ artifact identity ต่อ fit
  หากมี inner tuning ทุก transform ต้อง fit ใน inner training ก่อน แล้ว refit จาก outer training

เหตุผลของ scaling อ้าง [StandardScaler](https://scikit-learn.org/stable/modules/generated/sklearn.preprocessing.StandardScaler.html)
และ preprocessing ต้องตรงกับ estimator/version ที่ pin ใน experiment registry

แยกการจัด schema/timezone/หน่วยให้เป็นมาตรฐานใน M1 (§3) ออกจาก learned preprocessing
ใน pipeline M2; scaler/imputer/selector ต้อง fit เฉพาะ training partition ตามกฎ repository
กฎนี้ครอบคลุม training ของ inner fold ด้วย ไม่ใช่ fit ครั้งเดียวก่อนแบ่ง folds

**S25 — zero-variance behavior (APPROVED):** feature ที่ variance เป็นศูนย์ใน split ใด
**คงคอลัมน์ไว้ ห้าม auto-drop** เช่น `f0c_ca_window_open` ที่อาจเป็น 0 ทั้ง split
เหตุผล: การถอดอัตโนมัติทำให้ `|F_s|` ไม่เท่ากันระหว่าง arm (A2 อาจมี `XD_UNKNOWN` ใน S0 แต่ A1 ไม่มี)
ซึ่งทำให้ feature set เทียบกันไม่ได้ — แพงกว่าคอลัมน์คงที่หนึ่งคอลัมน์มาก
`StandardScaler` ที่ variance เป็นศูนย์ให้ `scale_ = 1` แล้วคืน 0 (ไม่หารด้วยศูนย์) และ tree
ไม่เลือก split บนคอลัมน์คงที่ · ต้องรายงานเป็น zero-variance ใน build report ทุกครั้ง

**ยังต้อง pin ก่อนรัน:** ลำดับ transform, all-missing behavior และ parameter serialization
ที่ทดสอบได้ตามแนวทางข้างต้น — constants ต่อ feature ไม่อยู่ในรายการนี้แล้ว (FEATURES.md §9)

**ผลส่งมอบก่อน M2:** Preprocessing specification ของ baseline/candidate ขั้นต้น
การเปรียบเทียบ scaler หลายแบบภายหลังต้องลงทะเบียนใน §6/§8

<a id="p6"></a>

## 6. EDA และ hypothesis workflow

**D05 / S21 — Quant research workflow ที่อนุมัติ:**

1. ระบุกลไกที่คาดว่าจะเกิดและสิ่งที่จะหักล้างสมมติฐาน ก่อนเลือก model/feature
2. ใช้ training EDA ตรวจ computability, missingness, distribution และตั้งคำถาม
   signal EDA รอบแรกใช้ S1 training prefix ก่อน validation แรกตาม S17;
   quality audit ไม่คำนวณ target correlations/model scores และ EDA ต้องมี scope อนุมัติแยก
3. ลงทะเบียน hypothesis → comparator → criteria → budget → approval ก่อนรัน
4. ใช้ validation วัดประโยชน์เพิ่มบนวันเดียวกัน พร้อมบันทึกผลที่เห็นแล้วและการใช้ validation ซ้ำ
5. บันทึก positive/negative/failed/invalid trials ทั้งหมด; การเปลี่ยนแผนหลังเห็นผลเป็น revision ใหม่
   ห้ามแก้เกณฑ์ย้อนหลังเพื่อ rescue trial เดิม และไม่อ้าง development evidence เป็น untouched test

การเปลี่ยน target/cutoff/folds/metric/selection rule ต้องอนุมัติก่อนงานที่พึ่งการเปลี่ยนนั้น
บันทึก revision, decision IDs, หลักฐานคำอนุมัติ, prior visibility และ affected runs ทุกครั้ง

**รายละเอียดที่ต้องลงทะเบียนก่อนงานแต่ละชุด:**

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

**D06 / S21 — Family ablation ก่อนขยาย features:**

| Family อ้างอิง v3 | บทบาทใน v4 |
|---|---|
| F0 + F0C | ชุดควบคุมราคา เวลา และคุณภาพข้อมูล |
| F1 | Own-price state หลาย horizon และ historical closing-gap state |
| F2 | BBL/KTB peer/relative state สำหรับ KBANK |
| F3 | Causal wavelet challenger แยกจากชุดที่ไม่มี wavelet |

เก็บ families เป็นชุดอ้างอิงเพื่อทดลอง ไม่เลือกดี/ไม่ดีจากผล v3 ที่ embargo
ทำทั้งเพิ่มทีละ family และถอดทีละ family จากชุดรวมโดยตรึง model parameters, folds, population
เพื่อดู incremental value และ interactions ไม่ใช้ feature importance ครั้งเดียวตัดทั้ง family
ตัดสินจาก RMSE improvement บนวันเดียวกัน, ความสม่ำเสมอข้าม folds, MAE/tails และ missingness
เมื่อประโยชน์ไม่ชัดให้เลือกชุดเล็กกว่า; numerical tie/acceptance rule ต้อง pin ตาม §9 ก่อนเห็นผล

การย้ายสูตรจาก 10min เป็น 1min ต้องคงความหมายที่ระบุ: return 30 นาทีไม่ใช่สามแท่ง 1min
Volatility ต่อแท่งและ wavelet window ต้องระบุ horizon/normalization ใหม่พร้อม rationale
การคงจำนวนแท่งแทนเวลาเป็นการเปลี่ยน representation ที่ต้องบันทึก ไม่ใช่ port สูตรเดิมโดยอัตโนมัติ

### 7.1 ลำดับ families ใหม่ที่อนุมัติให้เตรียมสมมติฐาน

| ลำดับ | Family | สิ่งที่ต้องตอบก่อนใช้ |
|---|---|---|
| 1 | Recent price path: multi-horizon return, slope, acceleration/reversal, range position | Continuation/reversal ก่อน cutoff บอก closing gap เพิ่มหรือไม่ |
| 2 | Session-relative state: morning/afternoon, recent/prior volatility | การเปลี่ยนแรงซื้อขายระหว่าง session เพิ่มข้อมูลเหนือ F1 หรือไม่ |
| 3 | Peer-relative state: basket return, own-minus-peer, dispersion, lagged peer returns | ข้อมูลร่วม/lead–lag เพิ่มข้อมูลเหนือ own-price หรือไม่ |
| 4 | Same-time historical state | พฤติกรรมช่วงเวลาเดียวกันในวันก่อนเพิ่มข้อมูลหรือไม่ |
| 5 | Volume/activity | Source semantics ผ่านก่อน; OHLCV proxy ไม่ใช่ measured order-flow imbalance |

แต่ละ family เป็น candidate hypothesis ไม่ใช่การอนุมัติทุกสูตร/lookback หรือการอ้างว่ามี signal แล้ว
ข้อ 1–2 อาจทับกับ F1 จึงต้องตรวจสูตรเดิมก่อนและไม่สร้าง feature ซ้ำแล้วนับเป็นแนวคิดใหม่

แหล่งตั้งสมมติฐาน: [Heston–Korajczyk–Sadka, intraday patterns](https://arxiv.org/abs/1005.3535),
[High-frequency lead/lag relationships](https://arxiv.org/abs/1111.7103),
และ [Qlib operator implementation](https://github.com/microsoft/qlib/blob/main/qlib/contrib/data/loader.py)
เป็น reference ด้านกลไก/สูตร ไม่รับประกันผลต่อ closing gap ของหุ้นไทย และไม่ยก Alpha158 ทั้งชุดมาใช้

### 7.2 Peer expansion

- KBANK: เริ่ม BBL/KTB ตามชุดเดิม แล้วทดสอบ SCB/TTB เป็น bank-basket expansion
- ADVANC: TRUE เป็น telecom-peer candidate; bank basket หากใช้ให้ระบุว่าเป็น broad-market proxy
- แยก peer expansion จาก history comparison ของ S07–S08; comparator ที่ไม่มี peer ใหม่ต้องใช้
  training/evaluation dates เดียวกับ candidate ไม่ให้ history ที่สั้นลงปนกับผลจาก peer
- TRUE ต้องยืนยัน identity/coverage รอบควบรวม 2023 ไม่ต่อบริษัทเดิม/ใหม่โดยสมมติว่าเหมือนกัน
  อ้าง [SET announcement](https://www.set.or.th/en/market/news-and-alert/newsdetails?id=2023027510&symbol=SET)
- ตรวจ peer availability ณ cutoff เดียวกัน, lag alignment, basket weights และ missing-peer policy
  ก่อนรัน; peers ใหม่ยังต้องมี data scope/registry อนุมัติ ไม่ขยายสิทธิ์อ่านจากการระบุชื่อหุ้นนี้

### 7.3 Registry และข้อจำกัดด้าน coverage

**ปิดแล้วใน [FEATURES.md](FEATURES.md) (2026-09-06)** ซึ่งเป็นเจ้าของ feature ID/สูตรเมื่ออนุมัติ D06:
สูตร 1min ของชุดอ้างอิง M2, feature membership ภายใน family, lookbacks, missing/undefined policy,
imputation constants, warm-up `W = 61` วันทำการ และ F3 representation (FR-09 = 16 ผลตอบแทน 10 tm)
matrix ระดับ family รอบแรกยืนยันแล้วตาม S23 (§8.3)

**ยังเปิดอยู่ใน FEATURES.md §0 — เป็น exit gate ของ M1 ไม่ใช่ของการอนุมัติสูตร:**
`min_coverage` ต่อหน้าต่าง (Q06), staleness threshold ของ origin (S11/Q07), session schedule
ที่ยืนยันแล้ว (Q03) และ label vintage/`label_lag` ต่อ arm (S06/S07)
`pywt` cross-check W5 **ปิดแล้ว** 2026-09-06 — pin `1.8.0` ตาม FEATURES.md §11.7
รายละเอียด hypotheses/subfamilies และ registry รอบหลังต้องลงทะเบียนก่อนใช้จริง
ให้เก็บแนวคิดที่ยังไม่เลือกไว้ใน backlog ไม่ต้องเขียนสูตรครบทุกแนวคิดก่อน data audit

**Peer inventory และ candidates:** ทำนายเฉพาะ KBANK/ADVANC ตาม §2.2 หุ้นอื่นเป็น input candidates
ที่ต้องผ่าน §7.2/S08; inventory ไม่ใช่สิทธิ์ใช้ทุกตัว Intraday coverage ต่างกันต่อ symbol

| Symbol | Intraday เริ่ม | ครอบคลุม S0 (`2017-10-18`–`2020-12-30`) |
|---|---|---|
| BBL | `2017-01-30` | ครบ |
| KBANK | `2017-04-07` | ครบ |
| ADVANC | `2017-04-12` | ครบ |
| KTB | `2017-10-18` | ครบ — เป็นตัวกำหนดวันเริ่ม S0 ตาม S08 |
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

**D07 / S21 — Baselines สามตัวตามวิธี v3:** ให้ T เป็น training pool ของหุ้น/arm/fit block
และ L เป็น origin เดียวกับ candidate; ทุกตัวใช้ cutoff, population, fallback และ rounding เดียวกัน

| Baseline | Gap prediction | รายละเอียด |
|---|---|---|
| B0_RW | 0 | ราคาทำนายเท่ากับ L ก่อน common rounding/fallback; comparator หลัก ไม่มี fit |
| B1_DRIFT | mean(y ใน T) | Mean arithmetic closing gap จาก training เท่านั้น refit ทุก block |
| B2_OLS_F0 | X beta | Unregularized OLS มี intercept บน F0 ห้าตัว; ใช้ pseudoinverse, ไม่ scale/regularize/select features |

F0 ของ B2 คือ `f0_ret_prev_open`, `f0_ret_open_L`, `f0_ret_30m`, `f0_range_intraday` และ
`f0_rms_intraday` ตาม [FEATURES.md](FEATURES.md) §4 ซึ่งปิดสูตร/หน่วย/edge ครบแล้ว
ห้ามเรียก `f0_rms_intraday` ว่า realized volatility ตาม FR-06 — RMS กับ RVol เป็นคนละปริมาณ
Previous close เป็น weak reference/fallback เมื่อ contract อนุมัติ ไม่ใช่ baseline หลักตัวที่สาม

### 8.1 Experiment ladder ห้ารอบ — S23

| รอบ | ตรึง | ทดลอง |
|---|---|---|
| 1 — Reference บน 1min | Target, baselines, preprocessing และ parameters ที่ลงทะเบียน | A–E ตามหุ้น × Ridge/ExtraTrees × สาม arms; family comparisons ตาม §8.3 |
| 2 — เจาะ family | Model/arm/วันเปรียบเทียบและ parameters ที่ลงทะเบียน | F1 subfamilies, interactions ที่มีเหตุผล และ F3 native 1min; ไม่ search ทุก feature subset |
| 3 — Features/peers ใหม่ | Ridge/ExtraTrees และ comparator ที่ตรึงก่อนชุดทดลอง | N1–N6 ตาม §8.3 บนวันเดียวกัน |
| 4 — Model improvement | Feature shortlist และ outer evaluation contract | Ridge/ExtraTrees inner tuning, equal-weight blend, HGB และ small MLP |
| 5 — Final comparison/freeze | Baselines/finalists และกฎตัดสินที่ลงทะเบียน | Accuracy, incremental value, stability, reliability และ uncertainty แล้ว freeze รายหุ้น |

รอบ 1 ใช้ parameters จากวิธีที่ลงทะเบียนของ v3 เป็นจุดอ้างอิงก่อนเปลี่ยน ไม่เลือกจากคะแนน v3
exact parameter dictionaries/seeds ต้องลงทะเบียนใหม่ใน v4; ไม่ถือว่าคัดลอก config ladder ทั้งหมด
ไม่มีเงื่อนไขว่าทุก model/metric ต้องดีขึ้นก่อนเดินต่อ; การขยาย model ต้องตอบสมมติฐานที่ชัดเจน
จำนวน daily targets ไม่เพิ่มตามจำนวนแท่ง 1min และความซับซ้อนมากขึ้นไม่รับประกันความแม่นยำ

รอบแรกเรียกว่า “วิธีอ้างอิงของ v3 บนข้อมูลใหม่” ไม่อ้างว่าแยก causal effect ของ dataset ได้
เพราะ origin/validation design บางส่วนต่างด้วย การเทียบผลเก่ารอ v4 lock ตาม embargo

### 8.2 Budget และทะเบียนก่อนรัน

**S22 — งบเต็มที่ (APPROVED):** ไม่กำหนดเพดาน specs รวมเพื่อประหยัด compute และไม่ใช้
เพดาน 12 specs เดิม สามารถจัดสรรการทดลองครบ history arms, family ablations, peer/features ใหม่,
seed stability และ chronological inner tuning ตาม ladder โดยให้แต่ละชุดตอบสมมติฐานที่ชัดเจน

ก่อนแต่ละชุดให้ลงทะเบียน hypothesis/comparator, history × feature × model × parameters,
search space, จำนวน fits/seeds, validation accesses และ stopping rule ไว้ก่อนเห็นผลชุดนั้น
บันทึกต้นทุนจริง รวม baseline/failed/invalid/rerun fits แยกจาก unique specs
ทำครบรายการหรือถึง stopping rule ของชุดแล้วจึงสรุป; ชุดถัดไปมีทะเบียนใหม่พร้อม prior visibility
ไม่ต้องขอเพิ่มเพดานงบรวมซ้ำ แต่รายละเอียด protocol/data/model ที่ยังไม่อนุมัติใช้ gate เดิม

ให้ใช้ compute เพิ่มตรวจความเสถียรและความทนทานของข้อสรุป ไม่เลือกเฉพาะ seed ที่คะแนนดี
การ tune ใช้ inner training/validation ตาม §4 และรายงาน outer validation เป็น development
evidence ที่ถูกใช้เลือกแบบ การเลือก shortlist/history หลังเห็นผลต้องบันทึกเป็น adaptive development
งบ compute ไม่เพิ่มจำนวนข้อมูลอิสระหรือทำให้ validation กลายเป็น untouched test
Final test และ embargo ยังใช้ตามเดิม; การอนุมัติงบไม่ใช่การสั่งเริ่มรันในรอบเขียน protocol นี้

**ยังต้องลงทะเบียนก่อนรัน (D07):**

- M2 baselines ทั้งสามและ Ridge/ExtraTrees พร้อม feature sets และ parameters; resolution ตาม S09
- Candidate families ของ M4 รวม ANN ตาม requirement; framework ต้องได้รับอนุมัติตามกฎ repository
- Inner search space, seeds/ensembles, stopping/early-stopping data และ compute budget
- หน่วยนับ specs/fits/validation accesses, การนับ reruns/invalid runs และ stopping rule

**ผลส่งมอบ:** M2 spec ก่อนรัน baseline; candidate registry ของแต่ละชุดก่อนรัน M4
ไม่ยก config ladder, seed count หรืองบจาก v3/roadmap มาเป็นค่าที่อนุมัติแล้ว

### 8.3 ตารางการทดลองที่อนุมัติ — S23

**รอบ 1:** ใช้ A1_S1, A2_S0S1 และ A3_S1_SILVER ตาม S07/S15 ทั้ง Ridge และ ExtraTrees
ชื่อ A–E ในตารางคือ feature-set labels ไม่ใช่ history-arm IDs

**Mapping กับ `FS*` ของ [FEATURES.md](FEATURES.md) §10** — ใช้ ID ชุดเดียวใน implementation:

| §8.3 | องค์ประกอบ | FEATURES.md | \|F_s\| ADVANC | \|F_s\| KBANK |
|---|---|---|---:|---:|
| A | F0 + F0C | `FS0` | 11 | 11 |
| B | FS0 + F1 | `FS1` | 32 | 32 |
| C | FS1 + F2 | `FS2` | — | 39 |
| D | FS1 + F3 | `FS3` | 37 | 37 |
| E | FS2 + F3 | `FS4` | — | 44 |

เดิม FEATURES.md §10 รวม `FS1+F3` กับ `FS2+F3` ไว้ในแถว `FS3` แถวเดียว ทำให้ชุด D ของ KBANK
(37 features) ไม่มีตัวเลข `|F_s|` ซึ่งไม่ใช่เรื่องชื่อ เพราะ `N_min ≥ 12|F_s|` ใช้ค่านี้เป็นตัวคูณ
แก้แล้วโดยแยกเป็น `FS3`/`FS4` ใน FEATURES.md §10

| Feature set | องค์ประกอบ | KBANK | ADVANC | Comparisons |
|---|---|---|---|---|
| A | F0 + F0C | ใช้ | ใช้ | ชุดควบคุม |
| B | A + F1 | ใช้ | ใช้ | B−A: own-price history |
| C | B + F2 | ใช้ | ไม่ใช้ | C−B: bank peers |
| D | B + F3 | ใช้ | ใช้ | D−B: wavelet |
| E | B + F2 + F3 | ใช้ | ไม่ใช้ | E−C: wavelet เมื่อมี peer; E−D: peer เมื่อมี wavelet |

B0_RW/B1_DRIFT/B2_OLS_F0 เป็น comparators ตาม §8; B1/B2 fit ตาม training pool ของแต่ละ arm
ทุก paired comparison ต้องคุมวันประเมินและ training/warm-up population ตาม §4/§7
ยกเว้นส่วน history ที่ตั้งใจเปลี่ยนใน A2; หาก inputs ไม่พร้อมให้บันทึก NOT_TESTED/BLOCKED
ไม่เปลี่ยนประชากรเงียบ ๆ เพื่อให้ครบจำนวน configurations

| หุ้น | Feature sets × models × arms | Candidate configurations |
|---|---|---:|
| KBANK | 5 × 2 × 3 | 30 |
| ADVANC | 3 × 2 × 3 | 18 |
| รวม | | 48 |

Ridge เป็น deterministic reference หนึ่ง fit ต่อ config/block; ExtraTrees ใช้ห้า seeds ที่ตรึงไว้
ใช้ seed list เดียวกันทุก feature set และ candidate ที่จัดอันดับคือ ensemble เฉลี่ย predictions
ของทั้งห้า seeds ก่อน common rounding/fallback รายงานราย seed เป็น stability diagnostic
ห้ามเลือก best seed; exact seed values และ estimator parameters ยังต้อง pin ก่อนรัน

ต่อรอบ fit block ของทั้งสองหุ้นเมื่อรัน matrix ครบ: Ridge 24 fits + ExtraTrees 120 fits = 144 fits
ไม่รวม baselines, inner tuning หรือ reruns; ถ้าจำนวน blocks ต่างกันให้คำนวณจาก registry จริง
ตัวเลขนี้นับ F3 reference representation เดียว ส่วน F3 native 1min เป็น challenger แยกในรอบ 2

**ต้องตัดสินก่อนรัน — `N_min ≥ 12|F_s|` ชนกับ `W = 61` ที่ fit block แรก:**
KBANK-E ต้องการ `12 × 44 = 528` training rows ขณะที่ S1 prefix `2021-01-04`–`2023-07-14`
มีราว 615 วันทำการ หัก warm-up 61 วันเหลือ ~554 (ตัวเลขต้องคำนวณจาก calendar จริงใน M1)
margin ~26 วันหลังถอด `f2_peer_disp` ตาม S25 ซึ่ง exclusions จาก Q06 ยังกินหมดได้ เมื่อ trip แล้ว drop order ของ
[FEATURES.md](FEATURES.md) §10 จะตัด `f2_beta_60d`/`f2_corr_60d`/`f2_hedged_intraday`/`f1_dret_60d`
ทำให้ **block แรกรัน feature set คนละชุดกับ block หลัง** และ `C − B` ปนเปื้อนทันที
ขัดกับกฎด้านบนที่ต้องคุม training/warm-up population
เลือกกฎล่วงหน้าหนึ่งข้อ ห้ามตัดสินตอนเห็นตัวเลข: (ก) apply drop order เท่ากันทุก block
ของ config นั้น หรือ (ข) บันทึก block ที่ไม่ผ่านเป็น `NOT_TESTED` แล้วรายงาน coverage ที่หายไป

**S25 — (ก) ตัดสินจาก block ที่คับที่สุด แล้ว freeze ทั้ง config (APPROVED):**
คำนวณ `N_train` ของทุก block ก่อนรัน เอา block ที่เล็กที่สุดมาตัดสิน feature membership
ครั้งเดียว แล้วใช้ชุดนั้นทุก block ของ config นั้น · เหตุผล: feature set ต้องคงที่ตลอด config
มิฉะนั้น `C − B` เทียบคนละของ · ทางเลือก (ข) รักษาชุดเต็มไว้ได้ แต่ทำให้แต่ละ config
มีจำนวนวันประเมินไม่เท่ากัน ซึ่งขัด paired comparison มากกว่าที่แก้
ต้องรายงานทุกครั้งว่า config ใดถูกลดชุด และ block ใดเป็นตัวบังคับ

**รอบ 2:** ใช้ผลรอบแรกเตรียม shortlist และลงทะเบียนก่อนรัน:

| ชุด | สิ่งที่ทดลอง | สิ่งที่คุม |
|---|---|---|
| F1 subfamilies | Momentum/trend/volatility/daily history/historical gap | Model, arm, วันเปรียบเทียบ และ parameters |
| Family interactions | คู่ที่มีเหตุผลทางกลไกและหลักฐานจากรอบแรก | Parameters และ population |
| F3 native 1min | Sampling/window/frequency representation ใหม่ | Comparator และวันประเมิน |

**รอบ 3:** เพิ่มทีละกลุ่มกับ Ridge/ExtraTrees บน shortlist; comparator ไม่มี family ใหม่นั้น

| ID | Hypothesis family | หุ้น | Comparator |
|---|---|---|---|
| N1 | Return 1/3/5 นาที และ short-term reversal | ทั้งสอง | Shortlist ไม่มี N1 |
| N2 | Morning–afternoon และ recent/prior volatility | ทั้งสอง | Shortlist ไม่มี N2 |
| N3-K | SCB/TTB bank-basket expansion | KBANK | BBL/KTB เดิม |
| N3-A | TRUE telecom peer เมื่อ identity/coverage ผ่าน | ADVANC | ชุดไม่มี telecom peer |
| N4 | Peer lead–lag และ relative movement เพิ่มเติม | ตาม peer ที่ผ่าน | ชุด peer เดิม |
| N5 | Same-time historical state ที่ไม่ซ้ำ F1 | ทั้งสอง | Shortlist ไม่มี N5 |
| N6 | Volume/activity หลังผ่าน source checks | ทั้งสอง | ชุด price-only |

Peer ที่ history สั้นกว่าให้ refit comparator บน training/evaluation dates เดียวกัน
ไม่เอาคะแนนของช่วงยาวมาเทียบตรง ๆ และไม่บังคับครบสาม arms หาก input ไม่ครอบคลุม S0
scope ของ comparison นั้นต้องประกาศก่อนรัน ไม่สรุปผลแทน history-comparison ที่ไม่ได้ทดสอบ

**รอบ 4:** หลังตรึง feature shortlist ให้ลงทะเบียน Ridge alpha search, ExtraTrees leaf/feature-sampling
search, Ridge+ExtraTrees equal-weight blend, HistGradientBoosting และ small MLP
Tuning ใช้ chronological inner validation; outer scores ใช้ประเมินวิธีเลือกภายในแล้ว
ไม่ใช้ outer validation เลือก hyperparameters ทีละค่า แผน ANN/framework ยังใช้ gate ของ §8

**รอบ 5:** เทียบ baselines/finalists รายหุ้นตาม §9–§10: RMSE/MAE/bias/tails,
incremental value เทียบ B0/comparator, folds/seeds/leave-one-fold-out, coverage/fallback/integrity
และ paired block bootstrap ก่อน freeze ไม่เปิด final test
การกำหนดรอบ 2–4 จากผลก่อนหน้าต้องบันทึก adaptive development และ prior visibility ตาม §6
ตารางนี้ไม่รับรองว่าทุก candidate จะผ่านเกณฑ์ และไม่อนุมัติ hard MAE guardrail ที่ยังไม่ได้ตัดสิน

<a id="p9"></a>

## 9. Evaluation และ selection

**D08 / S21 — Metric panel ที่อนุมัติ:**

- Primary: RMSE ของราคาสองตำแหน่งตามวิธีอ้างอิง v3 หลัง common fallback พร้อม raw-precision
  score ประกอบ; rounding mode และ fallback population ต้อง pin ก่อนรัน
- Secondary: MAE, median absolute error, bias, P90/P95 absolute error
- Relative: squared-error skill = 1 − SSE_candidate/SSE_B0 และ absolute-error skill =
  1 − SAE_candidate/SAE_B0 บนวันเดียวกัน; denominator เป็นศูนย์ให้รายงาน undefined ไม่หารด้วยศูนย์
- รวม OOF errors รายวันต่อหุ้นแล้วคำนวณ metrics ไม่เฉลี่ย fold RMSE ตรง ๆ;
  รายงานแยก fold, leave-one-fold-out, coverage และ fallback rates
- Uncertainty: paired block bootstrap ของ loss difference ที่รักษาการจับคู่วันและ temporal dependence;
  **S25 — block length = ความยาว fit block** (ตาม calendar จริงใน M1, ~18–22 วันทำการ)
  เพราะโมเดล freeze ทั้ง block ทำให้ error สัมพันธ์กันภายใน block อยู่แล้ว จึงตรงกับ dependence
  ที่ design สร้างขึ้นเอง และไม่ต้อง tune · replicates `10000` · seed ตรึงและลงทะเบียนก่อนรัน
  CI rule ยังต้อง pre-register · ผลเป็น development evidence ที่ผ่าน model selection
  ไม่ใช่ untouched-test confirmation

จัดอันดับด้วย RMSE รายหุ้นเป็นหลักและแสดง MAE/tail tradeoffs; MAE non-inferiority tolerance,
eligibility thresholds, common population, tie-break และกรณีไม่มี candidate ผ่านยังต้อง pin ก่อนเห็นผล
ไม่สืบทอด MAE-primary/tie rule จากข้อเสนอเก่าที่ไม่ได้อนุมัติ และไม่ยกเกณฑ์ตัวเลข v3 อัตโนมัติ

Squared-loss models ประมาณ conditional mean จึงไม่รับประกัน MAE ที่ดีที่สุด
Absolute-error/median objective เป็น challenger แยกตาม §6/§8 หากต้องการแก้ MAE;
ไม่เปลี่ยน objective หรือ metric หลักหลังเห็นผล trial เดิม อ้าง
[ExtraTrees loss definitions](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.ExtraTreesRegressor.html)

**ยังต้องปิด (D08):** ค่า/rules ที่ระบุข้างต้น รวม slice definitions, missing prediction policy
และ numerical precision; ไม่ซ่อนวันที่ล้มเหลวโดยลด population เฉพาะ candidate

**"Common fallback" ถูกอ้างใน §2.4, §8 และ §9 แต่ยังไม่มีนิยามที่ใด** — เคสจริงคือแถว
`NO_VALID_ORIGIN` ซึ่ง B0 ก็ทำนายไม่ได้เพราะ `P̂^{B0} = L` ต้องมี origin

**S25 — common fallback = "no origin, no score" ไม่มี fallback ราคา (APPROVED):**

1. แถว `NO_VALID_ORIGIN` **ไม่มีใครทำนาย** ทั้ง candidate และ baseline ทุกตัว
   ไม่แทนด้วย previous close หรือค่าอื่น เพราะจะเปลี่ยน B0 ให้เป็นคนละ baseline เฉพาะวันนั้น
2. แถวนั้น **ออกจาก scoring population ของทุก spec พร้อมกัน** ทำให้ candidate/baseline
   ยังจับคู่วันกันครบ ซึ่งเป็นเงื่อนไขของ paired comparison ใน §9
3. รายงานเป็น `coverage_rate` ต่อหุ้นต่อ fold + วันที่ถูกตัดพร้อมเหตุผล
   **candidate ที่ coverage ต่ำกว่าตัวอื่นไม่ถือว่าชนะ** แม้ RMSE จะดีกว่า

ข้อ 2 คือส่วนที่ทำให้ตัวเลขเทียบกันได้: ประชากรถูกตัดจาก **union ของทุก spec** ครั้งเดียว
ไม่ใช่ต่างคนต่างตัด มิฉะนั้นตัวส่วนของ skill จะไม่ตรงกัน · แถวที่ทำนายไม่ได้เพราะเหตุอื่น
(feature ขาดจนเกิน policy, model error) นับแยกจาก `NO_VALID_ORIGIN` ไม่รวมเป็นถังเดียว

**Slice ที่ต้องลงทะเบียนตอนนี้ พร้อมประกาศ prior visibility ตาม §4.5/§6:** แยกวันที่
`y = 0` (ราคาปิดเท่ากับ origin) ออกจากวันที่ราคาขยับ แล้วรายงาน RMSE/MAE/skill ทั้งสอง slice
เหตุผลที่ต้องลงทะเบียนก่อนเห็นผล v4: งานรุ่นก่อนพบว่าโมเดลชนะ B1 บนวันที่ราคาขยับ
แต่วัน gap = 0 กลบผลนั้นในตัวเลขรวม การมาเพิ่ม slice นี้หลังเห็นผลจะเป็น HARKing
การลงทะเบียนนี้เป็น prior visibility ที่ต้องเปิดเผย ไม่ใช่การยกผลเก่ามาเป็นข้อสรุปของ v4

**ผลส่งมอบก่อนเห็นผลที่ใช้ตัดสิน:** กฎเลือก candidate รายหุ้นที่ตรวจด้วยโค้ดได้
การเทียบ resolution กับการเทียบ cutoff เป็นคนละคำถาม ต้องระบุ comparator ให้ชัด
ผลจาก validation ที่ใช้เลือกแบบต้องรายงานข้อจำกัดจากการคัดเลือก และไม่อ้างเป็นผล final test

<a id="p10"></a>

## 10. Integrity, freeze และรายงาน

### 10.1 Leakage gates ครอบคลุม D01–D09 — S24

| Gate | Contract ที่ต้องผ่าน | Evidence / test ที่ต้องมี |
|---|---|---|
| L-D01 Prediction | Target แยกจาก inputs; origin/peers/events ใช้ก่อน cutoff; label availability แยกจาก retrieval time | เปลี่ยน label วัน t แล้ว features/prediction วัน t ไม่เปลี่ยน; boundary cases ก่อน/เท่ากับ/หลัง cutoff |
| L-D02 Quality | Threshold มาจาก training calibration; checks ไม่ decode หรือใช้สถิตินอกสิทธิ์ stage | Forbidden-row read spy และ audit scope log; validation perturbation ไม่เปลี่ยน calibrated threshold |
| L-D03 Split | T_b/V_b ไม่ทับและเรียงเวลา; inner splits อยู่ภายใน T_b; source/arm rules ตรง | Assertions และ explicit row-key registry ต่อ stage/block รวม gaps/warm-up/exclusion reasons |
| L-D04 Preprocessing | ทุก learned transform fit เฉพาะ training; constants ที่ตรึงไม่เลือกจาก validation | Perturb non-training data แล้ว fitted transform/state เดิมไม่เปลี่ยน; fit-row provenance |
| L-D05 Research | แยก EDA purpose/visibility; ทุก validation access และ post-result change มี record | Hypothesis/approval/validation ledger พร้อม prior visibility; final-test access ปฏิเสธ |
| L-D06 Features | สูตร causal, trailing และ latest-input ที่ตรวจได้; ไม่ใช้ target provenance/split IDs เป็น predictor | Independent formula fixtures, FULL/TRUNCATED, future/peer perturbation และ per-feature lineage |
| L-D07 Models | Search/early stopping ใน inner scopes ที่ลงทะเบียน; seeds ไม่เลือกจากคะแนน; ไม่มี state รั่วข้าม block | Search/fit manifests, seed ensemble membership และ replay tests |
| L-D08 Evaluation | Prediction ก่อน scoring; candidate/baseline จับคู่วัน/label/rounding/fallback; ไม่ลบวันที่แพ้ | Unique OOF keys, population equality, missing/failure ledger และ score fixtures |
| L-D09 Freeze | Artifact identity/lineage ตรงและ valid tests ครบก่อนใช้ผล; final test คงปิด | Config/data/code hashes, suite results, access-denial tests และ invalid-descendant tracking |

`label_source`, label revision/provenance, split/fold IDs และ experiment IDs ใช้กำกับ evidence
ไม่เข้า predictive features โดยปริยาย; quality/time controls ที่อนุมัติยังต้องผ่าน availability gate
Learned coefficients ของ historical feature rows ต้องไม่เห็น labels ในอนาคตของ row นั้น
การ freeze outer model ไม่แก้ leakage ที่เกิดระหว่างสร้าง training features

Hard gate fail ให้ run เป็น INVALID ก่อนใช้ผลจัดอันดับ เก็บ evidence และ invalidate descendants
ที่ได้รับผลกระทบ; ห้ามซ่อมด้วยการตัดแถวเงียบ ๆ เปลี่ยน seed หรือผ่อน tolerance หลังเห็นผล
Negative controls ที่ต้องมีข้อมูลนอกสิทธิ์ใช้ synthetic fixtures เท่านั้น ไม่เปิด S2 จริงเพื่อทดสอบ
ข้อกำหนดนี้เป็น acceptance contract; ต้องมีโค้ด/tests และผลผ่านจริงจึงอ้างว่า gate ผ่านได้

### 10.2 Formula verification และ freeze evidence

**D09 / S21 — Evidence chain ของทุก feature:**
แหล่งต้นฉบับ → สูตรที่เลือก → การปรับให้เข้ากับ 1min/cutoff → independent worked example → tests
Reference ต้องบอกว่าสนับสนุนกลไก สูตรตรงตัว หรือสูตรดัดแปลง; paper citation ไม่แทน causal proof

| Test group | สิ่งที่ต้องพิสูจน์ |
|---|---|
| Formula | Synthetic examples คำนวณด้วยมือ/independent reference; expected result ไม่เรียก implementation เดียวกัน |
| Time | นาที/แท่ง/วัน, lunch break, missing bars และ cutoff equality ตรงกับสูตร |
| Peer | Timestamp ไม่เกิน cutoff, lag alignment/weights ถูกต้อง และ composition ไม่เปลี่ยนเงียบ ๆ เมื่อ peer ขาด |
| Leakage | FULL/TRUNCATED และ future perturbation ด้วย synthetic/allowed inputs; forbidden units ไม่ถูกอ่าน |
| Fit scope | Scaler/imputer, learned beta/correlation และ tuning ใช้ training ที่อนุญาตเท่านั้น; validation labels ไม่เปลี่ยน fitted state |
| Target/baseline | Gap/inverse transform, rounding, common fallback และ evaluation dates ตรงกัน |

ทุก feature row ต้อง trace ถึง latest allowed input; historical gap features ใช้เฉพาะ label ที่พร้อม
ตาม fit/as-of contract การเปลี่ยน target ของวัน prediction ต้องไม่เปลี่ยน features/prediction ของวันนั้น
รัน targeted tests เมื่อแก้ logic และ integrity suite ก่อนชุดทดลองที่ใช้ตัดสิน/ก่อน freeze
Failure ที่กระทบ validity ให้ invalid run พร้อม evidence และตรวจ descendant artifacts;
rerun มี ID ใหม่อ้าง run เดิม ห้ามเปลี่ยน tolerance ภายหลังเพื่อให้ผ่าน

Freeze ต่อหุ้นครอบคลุม features/preprocessing, parameters/seeds, data/fold/config/code revisions,
metrics/selection record และ integrity results รายงานทุก trial/fallback/ข้อยกเว้นและข้อจำกัด validation
Replay ใช้ environment ที่ pin; numerical tolerances และ deterministic checks ต้องกำหนดก่อนรัน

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
| รอบถัดไป | M0 ปิดแล้ว (S25) · IMPLEMENTATION.md ของ M1 พร้อม review → อนุมัติเขียนสคริปต์ snapshot |
| ก่อนปิด M0 / เริ่ม M1 | Read boundaries, audit method/check registry, training calibration bounds และลำดับ S11 อนุมัติ; ค่าที่รอหลักฐานเป็น exit gates ของ M1 |
| ก่อนรัน M2 | Preprocessing, folds, feature/baseline spec, metrics และ integrity checks ที่อนุมัติแล้ว |
| ก่อน EDA / M4 | EDA permissions และ hypothesis/candidate registry ตามกติกา M0 |
| ก่อน M5 | Selection/freeze/report evidence ครบ; ไม่เพิ่ม final-test stage |

## Method references — เปิดเฉพาะส่วนที่กำลังออกแบบ

- §2: [v3 prediction specification](../versions3/docs/02_prediction_spec_task3_v3.md)
- §3/§5/§8–§10: [v3 development protocol](../versions3/docs/03_protocol_task3_v3.md)
- §4: [v3 walk-forward specification](../versions3/docs/03b_walkforward_task3_v3.md)
- §7: [v3 feature registry](../versions3/docs/03a_feature_registry_task3_v3.md)

อ้างอิงเพื่อพิจารณาวิธีการเท่านั้น ไม่รับช่วงการอนุมัติ ข้อสั่งรัน หรือค่าพารามิเตอร์ของ v3
