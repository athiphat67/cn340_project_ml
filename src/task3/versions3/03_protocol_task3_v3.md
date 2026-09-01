---
version: task3-v3
author: Codex (drafted with Big)
owner: Big
data_source_owner: MetaTrader
last_updated: 2026-09-01
status: DRAFT — Sections 1–2 awaiting owner + Claude Opus Max review; Sections 3–12 pending
authoring_target: 2026-09-01
freeze_target: "AS_SOON_AS_GATES_PASS (aspirational 2026-09-01)"
progress_presentation: 2026-09-14
blind_deployment_start: 2026-09-26
data_contract_version: "master-data-10m-v3 (project-approved 2026-08-31) + master-prices-v1-1 (daily label contract)"
---

# Task 3 v3 — Protocol

เอกสารนี้เป็น pre-registration protocol สำหรับการสร้างและประเมินโมเดล `task3-v3`
โดยตรึงวิธีสร้าง sample, feature, split, baseline, model, metric, leakage gate และกติกา
ตัดสินใจก่อนเปิดผล validation/holdout ที่เอกสารนี้กำหนด รายละเอียด implementation และ
โครงสร้างโค้ดจะอยู่ใน `core_structure.md` ภายหลัง ไม่ใช่ source of truth ของกฎการทดลอง

## สถานะการเขียนเอกสาร

สถานะรายหัวข้อใช้คำต่อไปนี้เท่านั้น:

| สถานะ | ความหมาย |
|---|---|
| `รอเขียน` | ยังไม่มี normative draft และยังห้ามนำไป implement |
| `กำลังเขียน` | อยู่ระหว่างแก้ไขในรอบปัจจุบัน เนื้อหายังไม่พร้อม review หรือใช้อ้างอิง |
| `ยังไม่เสร็จ` | มี draft ให้อ่านแล้ว แต่ยังมี decision, evidence หรือ owner approval ที่ต้องปิด |
| `เสร็จแล้ว` | ปิด decision และได้รับ owner approval แล้ว ไม่มี `TBD` ในขอบเขตของหัวข้อนั้น |

สถานะ `เสร็จแล้ว` ของหัวข้อหนึ่งไม่ได้แปลว่า protocol ทั้งฉบับถูก freeze การ freeze เกิดได้
เมื่อทุกหัวข้อเสร็จและผ่าน gate ในข้อ 1.5 เท่านั้น
สถานะที่สร้างได้เฉพาะตอน freeze เช่น `PENDING_FREEZE` ไม่ขวางการปิดหัวข้อ หากนิยามสิ่งที่
ต้องสร้างและผู้อนุมัติถูกตรึงครบแล้ว แต่ยังคงขวาง document state `FROZEN`

### Document map

ความคืบหน้าปัจจุบัน: **เสร็จแล้ว 0/12 หัวข้อ · draft รอ review 2/12 หัวข้อ**

| บล็อก | ข้อ | หัวข้อ | สิ่งที่ต้องตรึงก่อนเปลี่ยนเป็น `เสร็จแล้ว` | สถานะ |
|---|---:|---|---|---|
| A — เจตนา | 1 | Document Control, Contract Pinning & Change Governance | authority, reference/version/hash, freeze gate, change class, visibility declaration, sign-off | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| A — เจตนา | 2 | Objective, Economic Hypotheses & Null | decision problem, mechanism, expected sign/regime, falsification rule, random-walk null | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| A — เจตนา | 3 | Data Universe, Sample Eligibility & Split Registry | immutable inputs, sample grain, eligibility/exclusion, Gold/Silver labels, exact date boundaries, sealed windows | `รอเขียน` |
| B — วิธีทำ | 4 | Point-in-Time Sample Construction & Preprocessing | cutoff-first aggregation, missing/outlier/fallback policy, arithmetic-gap target, train-only learned transforms | `รอเขียน` |
| B — วิธีทำ | 5 | Feature Registry & Feature Budget | feature ID, formula, inputs, lookback, mechanism, availability edge, missing behavior, family/config budget | `รอเขียน` |
| B — วิธีทำ | 6 | Walk-Forward Validation, Purge/Embargo & Refit Schedule | fold table, expanding/rolling rule, validation roles, as-of assertion, purge/embargo, refit cadence | `รอเขียน` |
| B — วิธีทำ | 7 | Required Baselines & Fair-Comparison Rules | executable B0–Bn definitions, fit scope, shared population/cutoff/rounding, fixture tests, comparison contract | `รอเขียน` |
| C — ตัดสิน | 8 | Metrics, OOF Aggregation & Slice Reporting | one primary metric, OOF aggregation, fold panel, CI inputs, mandatory flags/slices, coverage/fallback reporting | `รอเขียน` |
| C — ตัดสิน | 9 | Pre-Registered Selection Rule & Statistical Inference | practical/statistical threshold, confirmation rule, paired bootstrap, secondary DM test, tie/failure action | `รอเขียน` |
| C — ตัดสิน | 10 | Leakage, Integrity & Negative-Control Test Suite | deterministic blocking gates, target/feature separation, future-bar invariance, fit-scope audit, soft negative controls | `รอเขียน` |
| D — ขอบเขต | 11 | Model Ladder, Search Budget, Validation Ledger & Freeze | candidate order/list, gate rule, 20-config counting unit, stop rule, ledger, champion freeze, holdout access | `รอเขียน` |
| D — ขอบเขต | 12 | Reproducibility, Operational Handoff, DoD & Changelog | seed/environment, one-command run contract, hashes/manifests/artifacts, experiment-log template/rules, live handoff, DoD, final changelog | `รอเขียน` |

---

## บล็อก A — ตรึงเจตนา

### 1. Document Control, Contract Pinning & Change Governance

> **สถานะ: `ยังไม่เสร็จ` — draft v2 บันทึก owner attestation แล้ว รอ owner + Claude Opus Max review**

#### 1.1 Purpose and boundary

เอกสารนี้เป็น source of truth สำหรับ **research execution และ evaluation protocol** ของ
`task3-v3` โดยต้องตอบว่าใช้ข้อมูลใดสร้าง sample อย่างไร แบ่งเวลาอย่างไร สร้าง feature และ
baseline อย่างไร อนุญาตให้ทดลองอะไร ตัดสินผู้ชนะด้วยกฎใด และหลักฐานขั้นต่ำใดทำให้ผลใช้ได้

เอกสารนี้ไม่เปลี่ยนนิยาม prediction โดยปริยาย หากต้องเปลี่ยน target, cutoff, information set,
ราคาที่ส่ง หรือ metric ที่อาจารย์กำหนด ต้องแก้เอกสารเจ้าของกฎก่อน แล้วจึงปรับ protocol ให้ตรงกัน

**In scope:** data/sample eligibility, point-in-time construction, feature/preprocessing contract,
walk-forward validation, baseline/model registry, search budget, metrics/inference, leakage gates,
reproducibility, freeze และ change control

**Out of scope:** ชื่อ module/class/function, directory layout, CLI implementation, deployment
infrastructure และรายละเอียด library สิ่งเหล่านี้จะกำหนดใน `core_structure.md` หลัง protocol
ฉบับนี้เสร็จ โดยห้ามเอกสาร implementation เปลี่ยนกฎเชิงวิทยาศาสตร์ที่ตรึงไว้ที่นี่

#### 1.2 Document identity

| Field | Value |
|---|---|
| Document ID | `task3-v3-protocol` |
| Task | Task 3 — same-day official SET closing-price regression |
| Protocol version | `task3-v3` |
| Owner / final approver | Big |
| Drafting / quant-methodology advice | Big with Codex |
| Required pre-sign-off review | Claude Opus Max review; advisory ต่อ Big ผู้ตัดสินสุดท้าย |
| Approval evidence | ข้อความยืนยันของ Big ในแชต แล้วบันทึก date/decision ลง sign-off และ change log |
| Created / last updated | `2026-09-01` / `2026-09-01` |
| Document state | `DRAFT` |
| Authoring target | `2026-09-01` — เป้าหมายส่วนตัว; เลื่อนได้หาก gate ยังไม่ครบ |
| Progress presentation | `2026-09-14` |
| Blind deployment | เริ่ม `2026-09-26`; สิ้นสุดตามโจทย์ `2026-10-25` |
| Timezone | `Asia/Bangkok` |
| Implementation state | `NOT_STARTED_BY_DESIGN` — รอ protocol และ `core_structure.md` |
| V3 version boundary | dataset/feature/model/experiment ใหม่ทั้งหมด; ไม่ reuse artifact ของ v1/v2 |
| Candidate-validation visibility | `NOT_OPENED` — owner attested `2026-09-01` |
| Row-level target/feature visibility | `NOT_OPENED_FOR_V3` — owner attested `2026-09-01` |
| Blind holdout visibility | `NOT_STARTED` — live deployment window ยังไม่เริ่ม |

#### 1.3 Source-of-truth ownership

กฎแต่ละประเภทมีเจ้าของเพียงแห่งเดียว การอ้างซ้ำในเอกสารอื่นต้องเป็น summary พร้อม link
ไม่ใช่นิยามคู่ขนาน:

| คำถาม | Source of truth |
|---|---|
| Repository workflow, approval, ML correctness และ Git safety | [`AGENTS.md`](../../../AGENTS.md) และ [`CONTRIBUTING.md`](../../../CONTRIBUTING.md) |
| Project goal และข้อกำหนดรายวิชา | [Project README](../../../README.md) |
| Task 3 version boundary | [Task 3 README](../README.md) |
| ทำนายอะไร, cutoff, information set, target, rounding และ metric ที่อนุมัติ | [Task 3 v3 Prediction Specification](02_prediction_spec_task3_v3.md) |
| 10m feature-input schema, provenance, readiness และ limitation | [`master-data-10m-v3` contract](../../../data/final_data/master-data-10m-v3/README.md) |
| Daily official-label release, basis และ lineage | [`master-prices-v1-1` final report](../../../data/final_data/master-prices-v1-1/FINAL_REPORT_V1_1.md) |
| Sample/split/feature/baseline/model/evaluation procedure | เอกสาร protocol ฉบับนี้ |
| Code layout, interfaces, command และ artifact paths | `core_structure.md` ที่จะเขียนภายหลัง |

เมื่อพบความขัดแย้งต้องหยุดงานในส่วนที่ได้รับผลกระทบ บันทึก conflict และแก้ที่ source of truth
ของกฎนั้นก่อน **ห้ามให้ protocol หรือ code override เอกสารเจ้าของกฎแบบเงียบ ๆ**

Baseline เป็นกรณีที่ต้องจัดระเบียบก่อน freeze: Prediction Specification คงไว้เพียง baseline
requirement และ selection boundary ส่วนสูตร, fit scope, fold behavior และ executable contract
จะมี authoritative definition ในข้อ 7 ของเอกสารนี้ จากนั้นจึงแก้ Prediction Specification
ให้ลิงก์กลับมาในการเปลี่ยนแปลงที่ขออนุมัติแยกต่างหาก

#### 1.4 Contract pinning register

คำว่า "ใช้ version เดียวกัน" ยังไม่พอ ทุก input ที่เปลี่ยนผลได้ต้อง pin ด้วย identifier และ
checksum/commit ที่ตรวจซ้ำได้ก่อน freeze:

| Contract / artifact | Current declared identity | Pin required at freeze | Current pin state |
|---|---|---|---|
| Repository governance | `AGENTS.md`, `CONTRIBUTING.md`, project/task README | Git commit containing reviewed versions | `PENDING_FREEZE` |
| Prediction contract | `02_prediction_spec_task3_v3.md`, `task3-v3` | Git commit + content SHA-256 | `PENDING_FREEZE` — file ยัง untracked |
| 10m feature data contract | `master-data-10m-v3`, project-approved `2026-08-31` | README hash + exact ADVANC/KBANK Parquet hashes + release manifest identifier | `PENDING_FREEZE` |
| Daily label contract | `master-prices-v1-1` | approval/manifest/checksum files + exact label Parquet hash | `PENDING_FREEZE` |
| Split/fold registry | จะกำหนดในข้อ 3 และ 6 | machine-readable date/fold config hash | `NOT_CREATED` |
| Feature registry | จะกำหนดในข้อ 5 | registry/config hash | `NOT_CREATED` |
| Model/search registry | จะกำหนดในข้อ 11 | candidate list + config hashes | `NOT_CREATED` |
| Experiment-log template | จะกำหนดในข้อ 12; template + usage rules เท่านั้น | template hash + required fields/rules | `NOT_CREATED` |
| Protocol ฉบับนี้ | `03_protocol_task3_v3.md`, `task3-v3` | freeze Git commit/tag + content SHA-256 ใน external freeze record | `PENDING_FREEZE` — file ยัง untracked |
| Implementation | รอ `core_structure.md` | code commit + environment lock hash เมื่อเริ่ม implementation | `NOT_APPLICABLE_YET` |

ห้ามเขียน commit hash ของ protocol ไว้ภายใน protocol เอง เพราะ content จะเปลี่ยนทันทีและเกิด
self-reference ให้ external freeze record เก็บอย่างน้อย `protocol_path`, `protocol_version`,
`git_commit`, `content_sha256`, `frozen_at`, `owner_approval` และ validation/holdout visibility
ณ เวลา freeze ตำแหน่งและ schema ของ record จะตรึงในข้อ 12 และ `core_structure.md`

**Data snapshot policy:** ระหว่าง draft อนุญาตให้รับ data refresh ได้เฉพาะเมื่อสร้าง snapshot/
release identifier ใหม่ บันทึกเหตุผล และ rerun data/leakage gates ที่ได้รับผล ห้ามสลับไปใช้
"ไฟล์ล่าสุด" แบบไม่ pin เมื่อ freeze ต้องล็อก exact approved snapshot และ checksum สำหรับ
research/backtest ส่วน live deployment รับข้อมูลใหม่แบบ append-only ภายใต้ schema และ as-of
contract ที่ freeze ไว้ การแก้ค่าประวัติหลัง freeze ต้องเป็น dataset version ใหม่และผ่าน impact
review; ห้าม overwrite snapshot เดิม

#### 1.5 Document lifecycle and freeze gate

| Document state | ความหมาย |
|---|---|
| `DRAFT` | ยังมีหัวข้อที่รอเขียน/รอ review ห้ามใช้เป็น frozen experiment authority |
| `READY_FOR_FREEZE` | ทุกหัวข้อเสร็จและ checklist ผ่าน รอสร้าง immutable freeze record |
| `FROZEN` | owner อนุมัติและ pin commit/checksum แล้ว เริ่ม implementation/experiment ตามกฎนี้ได้ |
| `SUPERSEDED` | มี protocol revision ใหม่ แต่ฉบับนี้และหลักฐานเดิมต้องยังคงตรวจสอบได้ |

Protocol จะเปลี่ยนเป็น `READY_FOR_FREEZE` ได้เมื่อครบทุกข้อ:

- [ ] หัวข้อ 1–12 เป็น `เสร็จแล้ว` และ owner อนุมัติรายหัวข้อ
- [ ] ไม่มี `TBD`, `PENDING_OWNER_ATTESTATION`, open question หรือกฎที่มีหลายทางเลือก
- [ ] Prediction Specification และ data/label contracts ผ่านการ review และ pin แล้ว
- [ ] exact dataset artifacts, sample grain, eligibility, date boundaries และ fold table ถูกตรึง
- [ ] target/loss, feature registry, preprocessing, baselines และ model candidates มีนิยามเดียว
- [ ] metric, aggregation, CI/test, success/failure/tie rule และ mandatory slices ถูกตรึง
- [ ] deterministic leakage gates, negative controls, fallback และ invalidation rule ถูกตรึง
- [ ] configuration-counting unit, validation budget, stop rule และ ledger schema ถูกตรึง
- [x] candidate-validation และ row-level target/feature visibility ได้รับ owner attestation
- [ ] confirmation/holdout handling และ prior-evidence influence ถูกตรึงครบในข้อที่เกี่ยวข้อง
- [ ] reproducibility command contract, seeds, environment และ required artifact schema ถูกตรึง
- [ ] experiment-log template และกติกาการบันทึกถูกตรึงในข้อ 12
- [ ] local links/Markdown ผ่านการตรวจ และ `git diff --check` ผ่าน
- [ ] Claude Opus Max review เสร็จและข้อสังเกตได้รับการปิดหรือบันทึก disposition
- [ ] owner ลงนามอนุมัติ freeze ผ่านข้อความในแชตโดยไม่มีเงื่อนไขค้าง

เมื่อ checklist ผ่าน ให้สร้าง freeze commit/tag และ external freeze record แล้วจึงเปลี่ยน state
เป็น `FROZEN` ห้าม freeze เพียงเพราะต้องการให้เสร็จภายใน `2026-09-01` หรือก่อน presentation

#### 1.6 Change classification

| Class | ตัวอย่าง | การจัดการ |
|---|---|---|
| Editorial | typo, formatting, link ที่ไม่เปลี่ยนความหมาย | แก้ใน version เดิมได้ แต่ต้อง log และให้ owner ยืนยันว่าไม่มี behavioral impact |
| Clarification | เพิ่มข้อความอธิบายกฎเดิมโดยไม่เปลี่ยน accepted rows/predictions/decisions | ต้องมี impact statement; หากพิสูจน์ว่า behavior ไม่เปลี่ยนจึงคง version เดิม |
| Scientific / semantic | target, loss, cutoff, data eligibility, split/fold, feature, preprocessing, baseline, model, metric, inference, budget, fallback หรือ leakage gate | ต้องสร้าง protocol revision ใหม่และ freeze ก่อนใช้ ห้ามแก้ย้อนหลังใน frozen version |
| Integrity incident | พบ leakage, data corruption, wrong label/basis, split contamination หรือ implementation ไม่ตรง protocol | หยุดรายงานผล, invalidate run ที่ได้รับผล, เก็บหลักฐาน, แก้ source of truth และสร้าง revision/data release ใหม่ |

ทุก editorial change หลัง freeze ต้องได้รับ Big อนุมัติผ่านแชตและบันทึกใน change log เช่นเดียวกัน
ส่วน scientific/semantic change หลัง freeze แต่ก่อน blind deployment ใช้ revision `task3-v3.1`
เป็นค่าเริ่มต้น หลัง blind deployment เริ่มแล้ว การเปลี่ยนกฎเพื่อเรียนรู้จากผลต้องไป protocol
รุ่นใหม่ เช่น `task3-v4` ห้ามแก้ v3 ย้อนหลัง

#### 1.7 Governance before and after freeze

**ก่อน freeze:** แก้ draft ได้เมื่อบันทึกเหตุผลและผลกระทบใน change log ห้ามลบประวัติ decision
เพื่อทำให้เอกสารดูเหมือนไม่เคยเปลี่ยน

**หลัง freeze แต่ก่อนเปิด validation:** editorial change ทำได้ตามข้อ 1.6 ส่วน scientific
change ต้องสร้าง revision ใหม่พร้อม freeze record ใหม่

**หลังเปิด development validation:** ทุก scientific change ต้องเปิดเผยว่าเกิดหลังเห็นผลเดิม
ผลบน window ที่เห็นแล้วเปลี่ยนสถานะเป็น development evidence และห้ามใช้ window เดิมเป็น
independent confirmation การเปลี่ยนชื่อ version **ไม่ทำให้ validation budget หรือข้อมูลที่เห็น
แล้วกลับมาเป็นข้อมูลใหม่** ต้องใช้ untouched confirmation window หรือระบุผลเป็น exploratory
validation budget สูงสุด 20 configurations ต่อ symbol ห้ามขยายหลังใช้ครบ

**หลังเปิด sealed confirmation:** ห้ามปรับ champion, feature, hyperparameter, threshold หรือ
selection rule จากผลนั้น หากเปลี่ยนต้องยกเลิกสถานะ confirmatory และหา untouched confirmation
window ใหม่ที่ได้รับอนุมัติ

**ระหว่าง blind deployment:** official close จะเป็นสาธารณะหลัง prediction ถูกส่งในแต่ละวัน
ดังนั้นคำว่า blind หมายถึงทุก prediction ถูก timestamp และล็อกก่อน label พร้อมห้ามปรับ protocol,
feature, model หรือ parameter จากผลระหว่าง window ไม่ได้หมายความว่า label จะไม่มีใครมองเห็น
จนจบเดือน อนุญาตให้ monitor เฉพาะ pipeline/data-quality/coverage ตามกฎที่ pre-register เท่านั้น

**หลัง blind holdout:** v3 จบตาม artifact และกฎที่ freeze ไว้ ผลดีหรือแย่ห้ามย้อนกลับมาแก้ v3
การเรียนรู้จาก holdout ใช้ได้เฉพาะ protocol รุ่นถัดไป และ holdout เดิมห้ามถูกเรียกว่า blind
อีกครั้ง

ทุก amendment ต้องทำตามลำดับ:

1. หยุด run ที่ได้รับผลกระทบ
2. บันทึกว่าเห็น train/validation/confirmation/holdout ส่วนใดแล้ว
3. ระบุ section, change class, เหตุผล และ behavioral impact
4. ขอ owner approval ตาม repository workflow
5. แก้ source of truth ที่เป็นเจ้าของกฎก่อน แล้วอัปเดตเอกสารอ้างอิง
6. สร้าง revision/freeze record ใหม่เมื่อเป็น semantic change
7. rerun เฉพาะหลักฐานที่ยังมีสถานะถูกต้อง และห้ามลบ run/ledger เดิม

#### 1.8 Prior evidence and visibility declaration

Prediction Specification มี descriptive evidence และ baseline analyses ที่ agent สร้างก่อน
protocol นี้ เช่น basis reconciliation, leakage observations, random-walk RMSE และ tick simulation
Big ไม่ได้เปิด row-level target/feature หรือ candidate validation ของ v3 แต่ได้เห็นข้อความสรุปใน
เอกสารแล้ว หลักฐานเหล่านี้จึงต้องถูกเปิดเผยเป็น **prior evidence ที่ยังไม่ยืนยัน** ไม่ใช่แสร้งว่า
เป็น pre-registration ที่ไม่เคยเห็นข้อมูล และห้ามใช้เป็น acceptance evidence จนกว่าจะ reproduce
ด้วย pipeline/data snapshot ที่ pin แล้ว

| Evidence/window | Status ณ draft นี้ | กฎก่อน freeze |
|---|---|---|
| Descriptive/baseline evidence ที่ agent บันทึกใน Prediction Specification | `SEEN_UNVERIFIED_PRIOR_EVIDENCE` | ใช้ตั้งคำถาม/ออกแบบ audit ได้ แต่ห้ามเชื่อหรือใช้เป็น acceptance evidence ก่อน reproduce |
| V1/V2 data, feature, model และผลทดลอง | `KNOWN_PRIOR_VERSIONS_NOT_REUSED` | เปิดเผยเป็นบริบทเท่านั้น ห้าม copy artifact/result หรือยึด candidate ของ v3 กับผู้ชนะเดิม |
| Row-level target, feature EDA และ feature-target analysis สำหรับ v3 | `NOT_OPENED` — owner attested `2026-09-01` | รักษาการเข้าถึงตาม split/visibility rules ที่จะตรึงในข้อ 3, 5, 6 และ 11 |
| Existing `master-prices-v1-1-splits` สำหรับงาน v3 | `NOT_OPENED_FOR_V3` — owner attested `2026-09-01` | ห้ามสืบทอด split เดิมอัตโนมัติ; protocol v3 ต้องกำหนดและ pin split ใหม่ |
| Candidate-model development validation | `NOT_OPENED` — owner attested `2026-09-01` | ทุก run ในอนาคตต้องเข้า validation/experiment ledger ตามข้อ 11–12 |
| Sealed confirmation validation | `PENDING_DEFINITION` | ต้องกำหนด date window และ seal evidence ในข้อ 3, 6, 9 และ 11 |
| Blind deployment `2026-09-26` ถึง `2026-10-25` | `NOT_STARTED` | timestamp/lock prediction ก่อน label ทุกวัน; ห้าม adaptive change ระหว่าง window |

Owner attestation (`2026-09-01`): v3 เริ่ม dataset, feature, model และ experiment ใหม่ทั้งหมด;
ยังไม่มี code/model/file อื่นนอกจาก Markdown ใน `versions3`; ไม่เคย train candidate, เปิด
candidate validation, ทดลอง feature, เปิด row-level target หรือใช้ split files สำหรับ v3
หากพบ run/evidence เดิมภายหลัง ต้องแก้ attestation และบันทึกทั้งหมด ห้ามลบหรือเรียก window
ที่เคยเห็นแล้วว่า sealed

#### 1.9 Approval and sign-off

| Role | Name / authority | Decision | Date | Evidence |
|---|---|---|---|---|
| Protocol owner | Big | `PENDING_REVIEW` | — | — |
| Drafting + quant-methodology advice | Codex | `ACTIVE_ADVISORY` | 2026-09-01 | protocol draft/review notes |
| Required AI methodology review | Claude Opus Max | `PENDING_REVIEW` | — | review record + disposition |
| Data-contract acceptance | inherited from pinned project approvals | `PENDING_PIN_VERIFICATION` | — | approval/manifest/checksum references |
| Freeze record verification | Big | `PENDING` | — | external freeze record |

Big เป็น final approver เพียงคนเดียว ไม่มี independent human methodology reviewer Claude Opus Max
review และ Codex advice เป็น advisory inputs; final approval ต้องเป็นข้อความยืนยันของ Big ในแชต
แล้วบันทึกข้อความตัดสิน วันที่ และ reference ลงตารางนี้/change log

#### 1.10 Change log

| Date | Version | Section | Change class | Summary | Validation/holdout visibility declared | Approval | Commit |
|---|---|---|---|---|---|---|---|
| 2026-09-01 | `task3-v3` | Outline + §1 | Scientific draft | สร้างโครง 12 หัวข้อและ draft document control/pinning/freeze/change governance | `PENDING_OWNER_ATTESTATION` | `PENDING_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | §1 | Governance decision | บันทึก owner/approval/review, v3 boundary, prior-evidence skepticism, visibility attestation, snapshot/version policy และ experiment-log requirement | candidate/row-level v3 evidence `NOT_OPENED`; blind `NOT_STARTED` | `PENDING_OWNER_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | §2 | Scientific draft | ตรึง objective, random-walk null, primary/feature/model/robustness hypotheses, practical threshold, falsification และ exploratory boundary | candidate/row-level v3 evidence `NOT_OPENED`; blind `NOT_STARTED` | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |

### 2. Objective, Economic Hypotheses & Null

> **สถานะ: `ยังไม่เสร็จ` — normative draft ครบแล้ว รอ owner + Claude Opus Max review**

งานวิจัยและขอบเขตการอ้างเชิงกลไกที่รองรับหัวข้อนี้อยู่ใน
[Economic-Mechanism Research Note](section2_economic_mechanism_research.md) งานดังกล่าวเป็น
เหตุผลให้ตั้งสมมติฐาน ไม่ใช่หลักฐานว่า predictability หรือกลไกนั้นเกิดขึ้นแล้วใน `KBANK` หรือ
`ADVANC`

#### 2.1 Decision problem, unit of analysis and objective

สำหรับ symbol $s\in\{\text{KBANK},\text{ADVANC}\}$ และวันซื้อขาย $t$ ให้

\[
L_{s,t}=\text{latest eligible price available at the point-in-time cutoff},
\qquad
P_{s,t}=\text{official same-day SET close},
\]

และนิยาม arithmetic closing gap สำหรับการตั้ง null และการวัด squared price loss เป็น

\[
y_{s,t}=P_{s,t}-L_{s,t}.
\]

ในวันปกติ $L_{s,t}$ คือ close ของแท่ง label `15:40` ซึ่งจบเวลา `15:50`; exact cutoff,
short-session fallback, eligibility และ target-construction contract ต้องเป็นไปตาม Prediction
Specification และข้อ 3–4 ของ protocol นี้ โมเดลใช้ได้เฉพาะข้อมูลใน information set
\(\mathcal F_{s,t}\) ที่พร้อม ณ cutoff และส่งราคา

\[
\widehat P_{s,t}=\operatorname{round}_2\!\left(L_{s,t}+\widehat y_{s,t}\right).
\]

**วัตถุประสงค์หลัก:** ทดสอบว่าโมเดล Machine Learning ที่สร้างโดยไม่ใช้ข้อมูลหลัง cutoff
สามารถลด `RMSE_raw` ของการทำนาย official same-day close ลงจาก random-walk baseline
\(\widehat P^{RW}_{s,t}=L_{s,t}\) ได้อย่างสม่ำเสมอและมีนัยสำคัญในทางปฏิบัติหรือไม่

หน่วยสังเกตสำหรับ evaluation คือหนึ่งแถวต่อ `symbol × trade_date` และต้อง fit, select,
evaluate และตัดสิน **แยก `KBANK` กับ `ADVANC`** ห้าม pool error เพื่อทำให้ symbol ที่ไม่ผ่าน
ดูเหมือนผ่าน หนึ่ง symbol อาจใช้ ML ขณะที่อีก symbol ใช้ random walk ได้

#### 2.2 Hypothesis taxonomy and integrity boundary

คำว่า hypothesis ใช้เฉพาะคำกล่าวเชิงประจักษ์ที่หักล้างได้ ไม่ใช้เรียกข้อกำหนดของระบบ:

| ชั้น | หน้าที่ | สถานะหลักฐาน |
|---|---|---|
| `H-P` — Primary predictive | ตอบคำถามหลักว่า ML ชนะ random walk หรือไม่ | confirmatory แยกต่อ symbol |
| `H-E` / `H-F` — Economic/feature | ทดสอบทิศทางเชิงกลไกและ incremental information ของ feature family | registered secondary |
| `H-M` — Model/representation | ทดสอบว่าความซับซ้อนหรือ representation ใหม่เพิ่มประโยชน์หรือไม่ | registered secondary |
| `H-R` — Robustness | ตรวจว่าผลไม่กระจุกใน fold หรือ regime เดียว | เป็น gate/robustness claim ตามที่ระบุ |
| `H-X` — Exploratory | สร้างสมมติฐานสำหรับ protocol รุ่นถัดไป | ห้ามใช้ยืนยัน v3 |

schema ถูกต้อง, timestamp ไม่รั่ว, rolling calculation เป็น causal, learned transform fit บน
training เท่านั้น และ label ไม่เข้า feature เป็น **integrity gates** ไม่ใช่ hypotheses หาก gate
ใดไม่ผ่านให้สถานะ run เป็น `INVALID` และหยุดใช้ผล ไม่ใช่สรุปว่า null ถูกหรือผิด รายละเอียด test
ที่บังคับอยู่ในข้อ 10

สมมติฐานที่ลงทะเบียนต้องระบุ claim, กลไก, comparator, metric, evaluation population,
minimum effect, stability rule และ decision rule ครบ การพบว่า feature importance สูงหรือ
in-sample fit ดีไม่ถือเป็นหลักฐานสนับสนุน

#### 2.3 Random-walk forecast and operational null

Random walk ใน protocol นี้หมายถึง **forecast rule** ไม่ใช่ข้ออ้างว่าราคาไม่เคลื่อนไหว:

\[
\widehat y^{RW}_{s,t}=0,
\qquad
\widehat P^{RW}_{s,t}=L_{s,t}.
\]

official close อาจเปลี่ยนจาก $L_{s,t}$ เพราะยังมี continuous trading และ closing auction
หลังราคาฐาน แต่การที่ราคามีโอกาสเปลี่ยนไม่แปลว่าทิศทางนั้นคาดการณ์ได้จาก
\(\mathcal F_{s,t}\) operational conditional-mean null สำหรับ squared price loss คือ

\[
H^{RW}_{0,s}:E[y_{s,t}\mid\mathcal F_{s,t}]=0.
\]

การตัดสินจริงใช้ loss ของ forecast ไม่ใช้การทดสอบ mean เพียงอย่างเดียว ให้

\[
R^2_{OS,s}
=
1-
\frac{\sum_{t\in D_s}(P_{s,t}-\widehat P_{s,t})^2}
     {\sum_{t\in D_s}(P_{s,t}-L_{s,t})^2}.
\]

ดังนั้น $R^2_{OS,s}>0$ หมายถึง candidate มี out-of-sample SSE ต่ำกว่า random walk บนวัน
เดียวกัน และ `RMSE_raw` ต่ำกว่าด้วย $R^2_{OS,s}=0.02$ หมายถึงลด SSE 2% หรือเทียบเท่าลด
RMSE ประมาณ $1-\sqrt{0.98}\approx1.01\%$ Ordinary price-level \(R^2\), in-sample \(R^2\)
และ `RMSE_snap` ห้ามใช้แทนเกณฑ์นี้

#### 2.4 Primary predictive hypothesis and decision states

ลงทะเบียน primary hypothesis หนึ่งแบบ แต่สร้างสอง decision instances:

> **H-P1(s):** บน Gold/SETSMART chronological out-of-sample evaluation population ที่ตรึงใน
> ข้อ 3, 6 และ 9 champion ซึ่งถูกเลือกภายใน model registry และ budget ที่ตรึงไว้ ลด
> `RMSE_raw` จาก \(\widehat P^{RW}_{s,t}=L_{s,t}\) ได้อย่าง practically significant และ
> temporally stable สำหรับ symbol $s$ โดยไม่ใช้ข้อมูลหลัง cutoff

Statistical null คือ $H_{0,s}:R^2_{OS,s}\le0$ ส่วน practical-success boundary เพิ่มเงื่อนไข
$R^2_{OS,s}\ge0.02$ ช่วง $0<R^2_{OS,s}<0.02$ จึงไม่ใช่ความสำเร็จแม้ point estimate จะ
ชนะ baseline ก็ตาม

H-P1(s) มีสถานะดังนี้:

| สถานะ | เงื่อนไขที่ต้องใช้พร้อมกันบน designated OOF/confirmation evidence | การกระทำ |
|---|---|---|
| `SUPPORTED` | pooled $R^2_{OS,s}\ge0.02$; ขอบล่างของ paired 95% CI สำหรับ $R^2_{OS,s}$ อยู่เหนือ 0; $R^2_{OS,s}>0$ อย่างน้อย 2 ใน 3 walk-forward folds; และเมื่อตัด fold ที่มี gain สูงสุดออก pooled $R^2_{OS,s}>0$ | อนุญาตให้ใช้ champion ML สำหรับ symbol นั้น |
| `INCONCLUSIVE` | point estimate เป็นบวกแต่ต่ำกว่า 0.02, CI คร่อมศูนย์ หรือ temporal-stability rule ไม่ผ่าน | ใช้ random walk; ห้ามเรียกว่า ML สำเร็จ |
| `NOT_SUPPORTED` | pooled $R^2_{OS,s}\le0$ หรือหลักฐานชี้ว่าไม่ดีกว่า baseline | ใช้ random walk |
| `INVALID` | leakage/integrity gate ไม่ผ่าน หรือ comparison population ไม่ตรงกัน | ทิ้งผลและแก้ pipeline ตาม change-control; ห้ามตัดสิน H-P1 |

ทุก metric และ CI ต้องคำนวณจาก prediction/error ที่จับคู่บนวันเดียวกัน `KBANK` และ `ADVANC`
ไม่ต้องผ่านพร้อมกัน และห้ามใช้ผลของ symbol หนึ่งช่วยตัดสินอีก symbol Silver/Yahoo ใช้เพิ่ม
training ได้ตามข้อ 3 แต่ไม่ใช้เป็น confirmatory evaluation population

เกณฑ์ practical effect และ stability ข้างต้นเข้มกว่ากฎใน Prediction Specification §8.3
ปัจจุบันซึ่งใช้เพียงขอบล่าง CI > 0 ก่อน protocol freeze ต้องแก้เอกสารเจ้าของ selection boundary
ผ่าน approval workflow แยกต่างหากให้สอดคล้องกัน; จนกว่าจะปิด conflict นี้ห้าม implement หรือ
อ้างว่า protocol พร้อม freeze

#### 2.5 Economic mechanism and competing directional hypotheses

กลไกที่ตั้งไว้คือ ณ cutoff อาจยังมี **latent information/demand state** ซึ่งการดูดซับข้อมูล,
order splitting หรือ directional demand ยังไม่สิ้นสุดและอาจต่อเนื่องเข้าสู่ closing auction
หาก state persistent จะเกิด continuation; หากการเคลื่อนไหวก่อน cutoff เป็น temporary price
pressure และผู้ให้สภาพคล่องรับ inventory จะเกิด reversal ทั้งสองแบบอาจสลับกันตาม regime

OHLC-derived return, range, close location และ path shape เป็นเพียง noisy, lossy
**price-path proxies** ไม่ใช่ direct order flow, order imbalance, liquidity, private information
หรือ auction imbalance การชนะด้าน prediction จึงไม่ identify causal channel โดยอัตโนมัติ

ให้ $r^{late}_{s,t}$ เป็น late pre-cutoff return ที่นิยามใน feature registry และ
$z_{s,t}=\operatorname{sign}(r^{late}_{s,t})y_{s,t}$ โดย thresholds ที่แบ่ง persistent/normal
กับ extreme-pressure state ต้อง estimate จาก training portion เท่านั้นและ freeze ภายใน fold:

| ID | Registered directional claim | Comparator / metric | Support rule |
|---|---|---|---|
| `H-E1` — Continuation | ใน persistent/non-extreme state, late return และ closing gap มีทิศเดียวกัน | $E[z\mid\text{persistent state}]>0$ เทียบศูนย์ แยก symbol | 95% CI อยู่เหนือศูนย์และ signed effect เป็นบวกอย่างน้อย 2/3 folds |
| `H-E2` — Reversal | ใน extreme price-pressure state, closing gap มีแนวโน้มสวน late return | $E[z\mid\text{extreme state}]<0$ เทียบศูนย์ แยก symbol | 95% CI อยู่ต่ำกว่าศูนย์และ signed effect เป็นลบอย่างน้อย 2/3 folds |
| `H-E2a` — Sell-side asymmetry | magnitude ของ reversal หลัง extreme negative move อาจมากกว่าหลัง extreme positive move | train-defined sell/buy interaction และ CI ของ effect difference | secondary diagnostic; ต้องรายงาน estimate/CI ทุก symbol ไม่ว่าทิศใด และไม่เป็น gate ของ H-P1 |

`H-E1` เป็น expected primary channel; `H-E2` เป็น competing channel ที่ลงทะเบียนไว้ล่วงหน้า
ไม่ใช่คำอธิบายย้อนหลัง Volatility/range เป็น effect modifiers สำหรับแบ่ง regime ไม่มี
pre-registered direct directional sign ของตนเอง โมเดลอาจผ่าน H-P1 แม้ `H-E1/H-E2` ไม่ผ่าน
แต่กรณีนั้นอ้างได้เพียง conditional predictability ห้ามอ้างว่ายืนยัน microstructure mechanism

#### 2.6 Registered feature-family hypotheses

Feature ablation ใช้ **Ridge เป็น fixed reference estimator** เพื่อแยกประโยชน์ของ information
set ออกจากความต่างของ model family; OLS core ยังคงเป็น required baseline ในข้อ 7 สำหรับ
control $C$ และ treatment $T$ ที่ใช้วันเดียวกัน ให้

\[
R^2_{inc,s}(T\mid C)
=1-\frac{SSE_s(\text{Ridge}+T)}{SSE_s(\text{Ridge}+C)}.
\]

Feature-family hypothesis เป็น `SUPPORTED` ต่อ symbol เมื่อ pooled
$R^2_{inc,s}\ge0.01$, ขอบล่าง paired 95% CI > 0, fold-level score เป็นบวกอย่างน้อย 2/3
folds และเมื่อตัด fold ที่ gain สูงสุดออก score ที่เหลือยังเป็นบวก หาก point estimate เป็นบวก
แต่ขาดเงื่อนไขใดให้เป็น `INCONCLUSIVE`; หาก \(R^2_{inc,s}\le0\) ให้เป็น
`NOT_SUPPORTED` การผ่านของ bundle ไม่อนุญาตให้อ้างว่า feature ย่อยทุกตัวมีประโยชน์

| ID | Scope and mechanism | Fixed control | Treatment information added |
|---|---|---|---|
| `H-F1` — Causal multi-horizon own-price state | `KBANK` และ `ADVANC`; ตรวจว่า trend/location/volatility state หลาย horizon ให้ข้อมูลเพิ่มจาก snapshot core | Ridge + OLS-core price features จาก Prediction Specification §8.1 + mandatory calendar/session controls | causal multi-horizon returns, rolling slope/trend strength, rolling price location/z-score, volatility ratios และ trailing range/extreme-state features; price/OHLC only |
| `H-F2` — Bank peer and relative state | confirmatory เฉพาะ `KBANK`; common bank demand และ idiosyncratic residual อาจช่วยอธิบาย closing gap | Ridge + `H-F1` | fixed equal-weight `BBL`+`KTB` multi-horizon returns, `KBANK` minus peer returns, peer dispersion, trailing beta และ causal KBANK residual |
| `H-F3` — Causal multi-scale price structure | `KBANK` และ `ADVANC`; transient/low-frequency components อาจไม่ถูกสรุปครบด้วย rolling operators | Ridge + `H-F1`; own-price population เดียวกัน | trailing causal wavelet approximation/detail/energy summaries จาก own-price returns โดยใช้ wavelet family, window และ level เพียงชุดเดียวที่ pre-register ในข้อ 5 |

ทุก control/treatment ต้องใช้ preprocessing, folds, dates และ fallback population เดียวกัน
feature ทั้งหมดต้องคำนวณแบบ cutoff-first `H-F3` ต้องผ่าน full-series-versus-truncated-series
invariance test ในข้อ 10 ก่อนใช้; centered/symmetric transform ที่อ่านอนาคตถูกห้าม

Peer basket ของ `H-F2` ถูกตรึงเป็น `BBL`+`KTB` เพื่อไม่เลือก peer จาก validation `SCB` ซึ่ง
มี history เริ่มช้ากว่าและ `ADVANC`–`TRUE` ให้เป็น exploratory เท่านั้น หาก peer ตัวใดไม่ผ่าน
availability/quality gate บนวันหนึ่งให้ใช้ missing/fallback rule ที่ตรึงในข้อ 3–5 ห้ามเปลี่ยน
basket หรือ population หลังเห็นผล

#### 2.7 Registered model and representation hypotheses

Algorithm landscape ต้องค้น tabular/time-series regression ให้กว้างก่อนเปิด validation โดยจัด
family, inductive bias, sample-complexity, point-in-time compatibility, dependency cost และ
เหตุผลคัดเข้า/คัดออก รายการนี้ไม่เท่ากับการทดลองทุกชื่อในวรรณกรรม แต่ model registry ในข้อ 11
ต้องมีตัวแทนอย่างน้อยหนึ่ง algorithm จาก **ทุก family ที่ตัดสินว่าเหมาะสม** กับข้อมูลและข้อจำกัด
ของโครงการ ขนาดข้อมูลเชิงสถิติให้นับตาม daily prediction rows ต่อ symbol ไม่ใช่ถือว่าแท่ง 10
นาทีประมาณ 40k แท่งเป็น independent samples

ทุก classical ML family ใน registry ต้องรันตามลำดับที่ตรึงไว้ก่อน neural stage แต่ registry
ต้องสำรองอย่างน้อยหนึ่ง neural-network configuration ไว้ตั้งแต่ก่อนรัน และจำนวน configuration
ที่แตะ validation ทั้งหมด—feature set × preprocessing/representation × algorithm ×
hyperparameter รวม neural network—ต้องไม่เกิน **20 ต่อ symbol** ห้ามเพิ่ม budget หลังเห็นผล

Model hypotheses ใช้ per-symbol feature matrix, folds, population และ preprocessing เดียวกัน
ซึ่งต้อง pin ในข้อ 5/11 ก่อนเปิด validation สำหรับ comparator $B$ และ candidate $A$ ให้

\[
R^2_{inc,s}(A\mid B)=1-\frac{SSE_s(A)}{SSE_s(B)}.
\]

นอกจากกรณี non-inferiority ที่ระบุชัด `SUPPORTED` ต้องมี pooled
$R^2_{inc,s}\ge0.01$, paired 95% CI lower bound > 0, score เป็นบวกอย่างน้อย 2/3 folds และ
leave-best-fold-out score > 0 การเปรียบเทียบ candidate ที่ถูกเลือกจาก development validation
ต้องใช้ untouched confirmation evidence จึงอ้าง support ได้

| ID | Falsifiable claim | Comparator | Decision rule |
|---|---|---|---|
| `H-M1` — Nonlinear tabular capacity | nonlinear interactions/regime mixtures เพิ่ม skill จาก linear shrinkage | best pre-registered classical nonlinear candidate เทียบ fixed Ridge บน feature matrix เดียวกัน | ใช้ common model-support rule ข้างต้น |
| `H-M2` — PCA compression | causal train-fitted PCA ลดมิติได้โดยสูญเสีย predictive skill ไม่เกิน margin | Ridge บน PCA scores เทียบ Ridge บน standardized full feature matrix | `SUPPORTED` เมื่อใช้ components ไม่เกิน 50% ของ input dimensions และขอบล่าง paired 95% CI ของ $R^2_{inc}(PCA\mid full)$ อยู่เหนือ -0.005; เป็น compression/non-inferiority claim ไม่ใช่ new-information claim |
| `H-M3` — Neural incremental value | neural network/learned nonlinear representation เพิ่ม skill หลัง classical ladder | best registered neural candidate เทียบ best frozen classical candidate บน information set เดียวกัน | ใช้ common model-support rule; neural ต้องไม่ใช้ budget หรือข้อมูลพิเศษนอก registry |

PCA เพิ่ม information ไม่ได้ จึงอยู่ใน model/representation hypothesis ไม่ใช่ feature mechanism
การผ่าน `H-M1` หรือ `H-M3` ไม่แทนการผ่าน H-P1: โมเดลอาจดีกว่า comparator ภายในแต่ยังแพ้
random walk ได้ และในกรณีนั้นต้องส่ง random walk

#### 2.8 Robustness hypotheses and required stability interpretation

| ID | Robustness claim | Rule |
|---|---|---|
| `H-R1` — Temporal stability | primary gain ไม่ได้เกิดจาก fold เดียว | เป็นส่วนหนึ่งของ H-P1: $R^2_{OS}>0$ อย่างน้อย 2/3 folds และ leave-best-fold-out $R^2_{OS}>0$ |
| `H-R2` — Trading-schedule stability | gain ไม่ได้เกิดเฉพาะก่อนหรือหลัง structural schedule change `2024-03-25` | รายงาน $R^2_{OS}$ และ N แยก `session_schedule_v=A/B`; ทั้งสอง regime ต้องมี point estimate > 0 จึงเรียก schedule-stable มิฉะนั้นระบุ unstable/inconclusive ห้าม pool เพื่อซ่อน sign reversal |
| `H-R3` — Normal-day robustness | primary gain ไม่ได้พึ่งวันผิดปกติจำนวนน้อย | ตัด `SHORT_SESSION`, XD/XR, halt/SP, ceiling/floor และ `DATA_INCOMPLETE` ออกจาก diagnostic population แล้ว $R^2_{OS}>0$; rare-event slices ยังต้องรายงานแยกพร้อม N แต่ไม่บังคับให้แต่ละ slice ชนะ |

H-R2/H-R3 เป็น robustness labels ไม่ใช่เงื่อนไขเพิ่มจาก practical/CI gate ของ H-P1 และไม่
เปลี่ยน primary status โดยอัตโนมัติ แต่ผล sign reversal หรือ concentration ต้องถูกเปิดเผยและใช้
จำกัดขอบเขตคำกล่าวเรื่องความเสถียร มีเพียง H-R1 ที่เป็น primary gate ห้ามประกาศ cross-symbol
robustness จาก pooled result; รายงานสถานะแยกต่อ symbol เสมอ

#### 2.9 Falsification and interpretation rules

- **Predictive claim:** H-P1 ไม่ได้รับการสนับสนุนเมื่อ pooled $R^2_{OS}\le0$; เป็น
  `INCONCLUSIVE` เมื่อ improvement เล็กกว่า practical threshold, CI คร่อมศูนย์ หรือไม่ stable
  และไม่มี secondary result ใดช่วยยกระดับ primary status ได้
- **Economic mechanism:** หาก signed OOS effects ไม่ตรงทิศหรือไม่ stable ให้รายงานกลไกนั้นว่า
  `NOT_SUPPORTED/INCONCLUSIVE` แม้ black-box model จะชนะ baseline ห้ามเลือก continuation หรือ
  reversal ย้อนหลังตามผลที่ดูดีกว่า
- **Feature claim:** ต้องชนะ fixed Ridge parent ablation บน paired population ตามเกณฑ์
  $R^2_{inc}$ การที่ full model ใช้ feature นั้นแล้วชนะไม่พิสูจน์ incremental feature value
- **Model claim:** ต้องชนะ comparator บน information set เดียวกัน ความต่างของ feature,
  evaluation dates หรือ fallback rate ทำให้ comparison ใช้ตัดสินไม่ได้
- **Concentration:** gain ที่หายเมื่อเอา best fold ออก หรือเกิดเฉพาะ symbol/regime เดียวต้องถูก
  จำกัดคำกล่าวตามจริง ห้ามเรียกว่า consistent โดยอาศัย pooled aggregate
- **Integrity:** future feature, post-cutoff data, target leakage, fit-scope contamination,
  population mismatch หรือ negative control ที่บ่งชี้ leakage ทำให้ run `INVALID` ไม่ใช่หลักฐาน
  สนับสนุนหรือหักล้าง hypothesis

#### 2.10 Exploratory boundary

รายการต่อไปนี้ทดลองได้เฉพาะเมื่อถูกลง registry ล่วงหน้าและยังอยู่ใน budget แต่ผลเป็น
`EXPLORATORY` เว้นแต่ protocol ระบุเป็น registered hypothesis ข้างต้น:

- `ADVANC`–`TRUE` relative/peer features และ `SCB` augmentation สำหรับ `KBANK`;
- broker-specific `volume`/`tick_volume` หลังผ่าน scale, provenance และ regime gate;
- path signatures ที่คุมมิติ, supervised/unsupervised autoencoder และ CPC;
- GNN/graph embedding เมื่อมี universe/graph ที่เพียงพอ; OFI เมื่อมี direct bid/ask/order data;
- JEPA/Fin-JEPA, TDA และ automated alpha/symbolic/LLM search ซึ่งมี sample-complexity หรือ
  multiple-testing/overfit risk สูงสำหรับขอบเขตปัจจุบัน

การไม่มี modality ที่จำเป็นเป็นเหตุผลคัดออก ไม่ใช่ผลทดลองเชิงลบ การสำรวจที่เกิดหลังเห็น
validation ต้องติดป้าย post hoc และไม่อาจเลื่อนเป็น confirmatory ภายใน v3 โดยใช้วันเดิม ต้องใช้
protocol revision และ untouched confirmation data ใหม่

#### 2.11 Claim hierarchy, multiplicity and action boundary

H-P1(s) เป็น confirmatory claim หลักเพียง claim เดียวต่อ symbol `H-E/H-F/H-M/H-R` อธิบาย
mechanism, incremental value หรือ robustness แต่ไม่ช่วย rescue primary failure การรายงานสอง
symbol คือสองการตัดสินแยกกัน ห้ามสรุปว่า “ระบบชนะทั้งคู่” เว้นแต่ H-P1 เป็น `SUPPORTED` ทั้งคู่

Paired CI ของ secondary hypotheses ใช้จัดระดับหลักฐานตามกฎที่ pre-register ไว้ ไม่อนุญาตให้
เลือกเฉพาะ hypothesis ที่ผ่านจากหลายการทดลองแล้วอ้าง family-wide confirmation วิธี resampling,
multiplicity disclosure, exact OOF aggregation และ final confirmation role ต้องตรึงในข้อ 8–9
ก่อนเปิดผล candidate

เฉพาะ H-P1(s) ที่เป็น `SUPPORTED` และผ่าน integrity gates เท่านั้นจึงเปลี่ยน operational action
จาก random walk เป็น ML ได้ หาก `INCONCLUSIVE`, `NOT_SUPPORTED`, `INVALID`, budget หมด หรือ
ไม่มี eligible prediction ให้ใช้ random walk/fallback ตามข้อ 7 และห้ามสร้าง tie-break หลังเห็นผล

#### 2.12 Section-2 closure and delegated specifications

หัวข้อนี้ตรึงคำถามวิจัย, economic story, competing signs, hypothesis hierarchy, minimum effects,
stability/falsification rules และขอบเขต exploratory แล้ว รายละเอียดต่อไปนี้ถูกมอบให้หัวข้อที่เป็น
เจ้าของโดยไม่ถือเป็นการเปิด decision ของข้อ 2 ใหม่:

| Delegated item | Authoritative section before freeze |
|---|---|
| exact data dates, Gold/Silver eligibility และ sealed windows | ข้อ 3 |
| arithmetic-gap construction, fallback และ preprocessing | ข้อ 4 |
| exact feature formula/lookback/regime threshold/wavelet configuration | ข้อ 5 |
| exact folds, purge/embargo และ refit schedule | ข้อ 6 |
| executable random-walk/OLS/other baseline contract | ข้อ 7 |
| OOF aggregation, required slices และ metric artifacts | ข้อ 8 |
| paired CI implementation, multiplicity disclosure และ confirmation rule | ข้อ 9 |
| invariance, leakage และ negative-control tests | ข้อ 10 |
| algorithm landscape, exact representatives/configurations และ 20-config ledger | ข้อ 11 |

ก่อนเปลี่ยนข้อ 2 เป็น `เสร็จแล้ว` ต้อง (1) ได้ owner approval ต่อ normative text นี้ (2) ปิด
Claude Opus Max review/disposition และ (3) อนุมัติการปรับ Prediction Specification ให้ target/
selection boundary ตรงกับ arithmetic-gap และ stricter success rule ของ protocol ตาม change
governance ในข้อ 1

### 3. Data Universe, Sample Eligibility & Split Registry

> **สถานะ: `รอเขียน`** — รอตรึง immutable inputs, sample grain, eligibility และ date windows

---

## บล็อก B — ตรึงวิธีทำ

### 4. Point-in-Time Sample Construction & Preprocessing

> **สถานะ: `รอเขียน`** — รอตรึง cutoff-first daily builder, target/loss และ train-only transforms

### 5. Feature Registry & Feature Budget

> **สถานะ: `รอเขียน`** — รอตรึง causal feature definitions, availability และ feature/config budget

### 6. Walk-Forward Validation, Purge/Embargo & Refit Schedule

> **สถานะ: `รอเขียน`** — รอตรึง fold table, as-of rule, purge/embargo และ refit cadence

### 7. Required Baselines & Fair-Comparison Rules

> **สถานะ: `รอเขียน`** — รอย้าย baseline authority, ตรึง arithmetic-gap implementations และ fixture tests

---

## บล็อก C — ตรึงเกณฑ์ตัดสิน

### 8. Metrics, OOF Aggregation & Slice Reporting

> **สถานะ: `รอเขียน`** — รอตรึง primary/secondary panel, OOF aggregation และ mandatory slices

### 9. Pre-Registered Selection Rule & Statistical Inference

> **สถานะ: `รอเขียน`** — รอตรึง practical threshold, paired bootstrap gate และ secondary DM diagnostic

### 10. Leakage, Integrity & Negative-Control Test Suite

> **สถานะ: `รอเขียน`** — รอตรึง deterministic invalidation gates และ statistical negative controls

---

## บล็อก D — ตรึงขอบเขต

### 11. Model Ladder, Search Budget, Validation Ledger & Freeze

> **สถานะ: `รอเขียน`** — รอตรึง candidates, configuration counting, stop rule, ledger และ champion freeze

### 12. Reproducibility, Operational Handoff, DoD & Changelog

> **สถานะ: `รอเขียน`** — รอตรึง environment, commands, artifacts, experiment-log template/rules, operational handoff และ final DoD
