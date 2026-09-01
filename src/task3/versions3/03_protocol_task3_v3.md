---
version: task3-v3
author: Codex (drafted with Big)
owner: Big
data_source_owner: MetaTrader
last_updated: 2026-09-01
status: DRAFT — Sections 1–5 awaiting owner + Claude Opus Max review; Sections 6–12 pending
authoring_target: 2026-09-01
freeze_target: "AS_SOON_AS_GATES_PASS (aspirational 2026-09-01)"
progress_presentation: 2026-09-14
blind_deployment_start: 2026-09-26
data_contract_version: "master-data-10m-v3 (project-approved 2026-08-31) + master-prices-v1-1 (daily label contract)"
---

# Task 3 v3 — Protocol

เอกสารนี้เป็น pre-registration protocol ของ `task3-v3` ตรึงวิธีสร้าง sample, feature, split,
baseline, model, metric, leakage gate และกติกาตัดสินใจ **ก่อน** เปิดผล validation/holdout ·
implementation และโครงสร้างโค้ดอยู่ใน `core_structure.md` ซึ่งไม่ใช่ source of truth ของกฎการทดลอง

## สถานะการเขียนเอกสาร

| สถานะ | ความหมาย |
|---|---|
| `รอเขียน` | ยังไม่มี normative draft · ห้าม implement |
| `กำลังเขียน` | แก้ไขอยู่ในรอบปัจจุบัน ยังไม่พร้อม review หรืออ้างอิง |
| `ยังไม่เสร็จ` | มี draft ให้อ่านแล้ว แต่ยังมี decision, evidence หรือ owner approval ค้าง |
| `เสร็จแล้ว` | ปิด decision และได้ owner approval แล้ว ไม่มี `TBD` ในขอบเขตหัวข้อนั้น |

`เสร็จแล้ว` รายหัวข้อไม่เท่ากับ freeze ทั้งฉบับ — freeze เกิดได้เมื่อทุกหัวข้อเสร็จและผ่าน gate
ข้อ 1.5 เท่านั้น · สถานะที่สร้างได้เฉพาะตอน freeze (เช่น `PENDING_FREEZE`) ไม่ขวางการปิดหัวข้อ
หากนิยามสิ่งที่ต้องสร้างและผู้อนุมัติถูกตรึงครบแล้ว แต่ยังขวาง document state `FROZEN`

### Document map

ความคืบหน้าปัจจุบัน: **เสร็จแล้ว 0/12 หัวข้อ · draft รอ review 5/12 หัวข้อ**

| บล็อก | ข้อ | หัวข้อ | สิ่งที่ต้องตรึงก่อนเปลี่ยนเป็น `เสร็จแล้ว` | สถานะ |
|---|---:|---|---|---|
| A — เจตนา | 1 | Document Control, Contract Pinning & Change Governance | authority, reference/version/hash, freeze gate, change class, visibility declaration, sign-off | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| A — เจตนา | 2 | Objective, Economic Hypotheses & Null | decision problem, mechanism, expected sign/regime, falsification rule, random-walk null | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| A — เจตนา | 3 | Data Universe, Sample Eligibility & Split Registry | immutable inputs, sample grain, eligibility/exclusion, Gold/Silver labels, exact date boundaries, sealed windows | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| B — วิธีทำ | 4 | Point-in-Time Sample Construction & Preprocessing | cutoff-first aggregation, missing/outlier/fallback policy, arithmetic-gap target, train-only learned transforms | `ยังไม่เสร็จ` — decision ปิดครบ รอ Claude Opus Max review |
| B — วิธีทำ | 5 | Feature Registry & Feature Budget | feature ID, formula, inputs, lookback, mechanism, availability edge, missing behavior, family/config budget | `ยังไม่เสร็จ` — blocking: peer input I6/I7 (ข้อ 5.14) · รอ owner + Claude Opus Max review |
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

เอกสารนี้เป็น source of truth ของ **research execution และ evaluation protocol** ของ `task3-v3`:
ใช้ข้อมูลใดสร้าง sample อย่างไร แบ่งเวลาอย่างไร สร้าง feature และ baseline อย่างไร ทดลองอะไรได้
ตัดสินผู้ชนะด้วยกฎใด และหลักฐานขั้นต่ำใดทำให้ผลใช้ได้

การเปลี่ยน target, cutoff, information set, ราคาที่ส่ง หรือ metric ที่อาจารย์กำหนด ต้องแก้ที่
เอกสารเจ้าของกฎก่อน แล้วจึงปรับ protocol ให้ตรงกัน

**In scope:** data/sample eligibility, point-in-time construction, feature/preprocessing contract,
walk-forward validation, baseline/model registry, search budget, metrics/inference, leakage gates,
reproducibility, freeze และ change control

**Out of scope:** ชื่อ module/class/function, directory layout, CLI implementation, deployment
infrastructure และรายละเอียด library — กำหนดใน `core_structure.md` หลัง protocol ฉบับนี้เสร็จ
**ห้ามเอกสาร implementation เปลี่ยนกฎเชิงวิทยาศาสตร์ที่ตรึงไว้ที่นี่**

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
| Authoring target | `2026-09-01` — เป้าหมายส่วนตัว เลื่อนได้หาก gate ยังไม่ครบ |
| Progress presentation | `2026-09-14` |
| Blind deployment | `2026-09-26` ถึง `2026-10-25` |
| Timezone | `Asia/Bangkok` |
| Implementation state | `NOT_STARTED_BY_DESIGN` — รอ protocol และ `core_structure.md` |
| V3 version boundary | dataset/feature/model/experiment ใหม่ทั้งหมด ไม่ reuse artifact ของ v1/v2 |
| Candidate-validation visibility | `NOT_OPENED` — owner attested `2026-09-01` |
| Row-level target/feature visibility | `NOT_OPENED_FOR_V3` — owner attested `2026-09-01` |
| Blind holdout visibility | `NOT_STARTED` |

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

เมื่อพบความขัดแย้ง ให้หยุดงานส่วนที่กระทบ บันทึก conflict และแก้ที่ source of truth ของกฎนั้นก่อน
**ห้ามให้ protocol หรือ code override เอกสารเจ้าของกฎแบบเงียบ ๆ**

Baseline เป็นกรณีที่ต้องจัดระเบียบก่อน freeze: Prediction Specification คงไว้เพียง baseline
requirement และ selection boundary ส่วนสูตร, fit scope, fold behavior และ executable contract
มี authoritative definition ในข้อ 7 ของเอกสารนี้ จากนั้นจึงแก้ Prediction Specification ให้ลิงก์
กลับมาผ่านการขออนุมัติแยกต่างหาก

#### 1.4 Contract pinning register

คำว่า "ใช้ version เดียวกัน" ยังไม่พอ — ทุก input ที่เปลี่ยนผลได้ต้อง pin ด้วย identifier และ
checksum/commit ที่ตรวจซ้ำได้ก่อน freeze:

| Contract / artifact | Current declared identity | Pin required at freeze | Current pin state |
|---|---|---|---|
| Repository governance | `AGENTS.md`, `CONTRIBUTING.md`, project/task README | Git commit containing reviewed versions | `PENDING_FREEZE` |
| Prediction contract | `02_prediction_spec_task3_v3.md`, `task3-v3` | Git commit + content SHA-256 | `PENDING_FREEZE` — file ยัง untracked |
| 10m feature data contract | `master-data-10m-v3`, project-approved `2026-08-31` | README hash + exact ADVANC/KBANK Parquet hashes + release manifest identifier | `PENDING_FREEZE` — Parquet hashes บันทึกแล้วในข้อ 3.1 |
| Daily label contract | `master-prices-v1-1` | approval/manifest/checksum files + exact label Parquet hash | `PENDING_FREEZE` — label Parquet hash บันทึกแล้วในข้อ 3.1 |
| Corporate-action ledger | reconciliation snapshot `20260829T164000000000Z` | ledger JSON hash (ข้อ 3.1 I4) | `PENDING_FREEZE` |
| Official holiday calendar | `set_holidays_2022_2026.csv` (`2022-01-03` → `2026-08-28`) | CSV hash (ข้อ 3.1 I5) | `PENDING_FREEZE` |
| Split/fold registry | date boundaries ตรึงในข้อ 3.8 · fold ตรึงในข้อ 6 | machine-readable date/fold config hash (schema ข้อ 3.10) | `DEFINED_NOT_BUILT` |
| Feature registry | จะกำหนดในข้อ 5 | registry/config hash | `NOT_CREATED` |
| Model/search registry | จะกำหนดในข้อ 11 | candidate list + config hashes | `NOT_CREATED` |
| Experiment-log template | จะกำหนดในข้อ 12 | template hash + required fields/rules | `NOT_CREATED` |
| Protocol ฉบับนี้ | `03_protocol_task3_v3.md`, `task3-v3` | freeze Git commit/tag + content SHA-256 ใน external freeze record | `PENDING_FREEZE` — file ยัง untracked |
| Implementation | รอ `core_structure.md` | code commit + environment lock hash เมื่อเริ่ม implementation | `NOT_APPLICABLE_YET` |

ห้ามเขียน commit hash ของ protocol ไว้ภายใน protocol เอง เพราะ content จะเปลี่ยนทันทีและเกิด
self-reference · ให้ external freeze record เก็บอย่างน้อย `protocol_path`, `protocol_version`,
`git_commit`, `content_sha256`, `frozen_at`, `owner_approval` และ validation/holdout visibility
ณ เวลา freeze · ตำแหน่งและ schema ของ record ตรึงในข้อ 12 และ `core_structure.md`

**Data snapshot policy:** ระหว่าง draft รับ data refresh ได้เฉพาะเมื่อสร้าง snapshot/release
identifier ใหม่ บันทึกเหตุผล และ rerun gate ที่ได้รับผล **ห้ามใช้ "ไฟล์ล่าสุด" แบบไม่ pin** ·
เมื่อ freeze ต้องล็อก exact approved snapshot และ checksum สำหรับ research/backtest ส่วน live
deployment รับข้อมูลใหม่แบบ append-only ภายใต้ schema และ as-of contract ที่ freeze ไว้ · การแก้
ค่าประวัติหลัง freeze ต้องเป็น dataset version ใหม่ที่ผ่าน impact review ห้าม overwrite snapshot เดิม

#### 1.5 Document lifecycle and freeze gate

| Document state | ความหมาย |
|---|---|
| `DRAFT` | ยังมีหัวข้อที่รอเขียน/รอ review ห้ามใช้เป็น frozen experiment authority |
| `READY_FOR_FREEZE` | ทุกหัวข้อเสร็จและ checklist ผ่าน รอสร้าง immutable freeze record |
| `FROZEN` | owner อนุมัติและ pin commit/checksum แล้ว เริ่ม implementation/experiment ได้ |
| `SUPERSEDED` | มี revision ใหม่ แต่ฉบับนี้และหลักฐานเดิมต้องยังตรวจสอบได้ |

Protocol เปลี่ยนเป็น `READY_FOR_FREEZE` ได้เมื่อครบทุกข้อ:

- [ ] หัวข้อ 1–12 เป็น `เสร็จแล้ว` และ owner อนุมัติรายหัวข้อ
- [ ] ไม่มี `TBD`, `PENDING_OWNER_ATTESTATION`, open question หรือกฎที่มีหลายทางเลือก
- [ ] Prediction Specification และ data/label contracts ผ่าน review และ pin แล้ว
- [ ] exact dataset artifacts, sample grain, eligibility, date boundaries และ fold table ถูกตรึง
      (ข้อ 3 draft แล้ว รอ owner approval · fold table ยังรอข้อ 6)
- [ ] target/loss, feature registry, preprocessing, baselines และ model candidates มีนิยามเดียว
- [ ] metric, aggregation, CI/test, success/failure/tie rule และ mandatory slices ถูกตรึง
- [ ] deterministic leakage gates, negative controls, fallback และ invalidation rule ถูกตรึง
- [ ] configuration-counting unit, validation budget, stop rule และ ledger schema ถูกตรึง
- [x] candidate-validation และ row-level target/feature visibility ได้รับ owner attestation
- [ ] confirmation/holdout handling และ prior-evidence influence ถูกตรึงครบ
- [ ] reproducibility command contract, seeds, environment, required artifact schema และ
      experiment-log template/กติกาการบันทึก (ข้อ 12) ถูกตรึง
- [ ] local links/Markdown ผ่านการตรวจ และ `git diff --check` ผ่าน
- [ ] Claude Opus Max review เสร็จและข้อสังเกตได้รับการปิดหรือบันทึก disposition
- [ ] owner ลงนามอนุมัติ freeze ผ่านข้อความในแชตโดยไม่มีเงื่อนไขค้าง

เมื่อ checklist ผ่าน ให้สร้าง freeze commit/tag และ external freeze record แล้วจึงเปลี่ยน state
เป็น `FROZEN` · **ห้าม freeze เพียงเพราะต้องการให้ทันวันที่ตั้งไว้หรือทัน presentation**

#### 1.6 Change classification

| Class | ตัวอย่าง | การจัดการ |
|---|---|---|
| Editorial | typo, formatting, link ที่ไม่เปลี่ยนความหมาย | แก้ใน version เดิมได้ แต่ต้อง log และให้ owner ยืนยันว่าไม่มี behavioral impact |
| Clarification | เพิ่มคำอธิบายกฎเดิมโดยไม่เปลี่ยน accepted rows/predictions/decisions | ต้องมี impact statement; หากพิสูจน์ว่า behavior ไม่เปลี่ยนจึงคง version เดิม |
| Scientific / semantic | target, loss, cutoff, data eligibility, split/fold, feature, preprocessing, baseline, model, metric, inference, budget, fallback หรือ leakage gate | ต้องสร้าง revision ใหม่และ freeze ก่อนใช้ ห้ามแก้ย้อนหลังใน frozen version |
| Integrity incident | leakage, data corruption, wrong label/basis, split contamination หรือ implementation ไม่ตรง protocol | หยุดรายงานผล, invalidate run ที่ได้รับผล, เก็บหลักฐาน, แก้ source of truth และสร้าง revision/data release ใหม่ |

editorial change หลัง freeze ต้องได้ Big อนุมัติผ่านแชตและบันทึกใน change log · scientific/semantic
change หลัง freeze แต่ก่อน blind deployment ใช้ revision `task3-v3.1` เป็นค่าเริ่มต้น · หลัง blind
deployment เริ่มแล้ว การเปลี่ยนกฎเพื่อเรียนรู้จากผลต้องไป protocol รุ่นใหม่ (`task3-v4`)
**ห้ามแก้ v3 ย้อนหลัง**

#### 1.7 Governance timeline

| ระยะ | กติกา |
|---|---|
| ก่อน freeze | แก้ draft ได้เมื่อบันทึกเหตุผลและผลกระทบใน change log · ห้ามลบประวัติ decision |
| หลัง freeze ก่อนเปิด validation | editorial ตามข้อ 1.6 · scientific ต้องมี revision + freeze record ใหม่ |
| หลังเปิด development validation | ทุก scientific change ต้องเปิดเผยว่าเกิดหลังเห็นผลเดิม · window ที่เห็นแล้วกลายเป็น development evidence ใช้เป็น independent confirmation ไม่ได้ · การเปลี่ยนชื่อ version **ไม่คืน validation budget และไม่ทำให้ข้อมูลที่เห็นแล้วกลับเป็นข้อมูลใหม่** · budget สูงสุด 20 configurations ต่อ symbol ห้ามขยายหลังใช้ครบ |
| หลังเปิด sealed confirmation | ห้ามปรับ champion, feature, hyperparameter, threshold หรือ selection rule จากผลนั้น · หากเปลี่ยน ต้องยกเลิกสถานะ confirmatory และหา untouched confirmation window ใหม่ที่ได้รับอนุมัติ |
| ระหว่าง blind deployment | blind = ทุก prediction ถูก timestamp และล็อกก่อน label และห้ามปรับ protocol/feature/model/parameter จากผลระหว่าง window — ไม่ได้แปลว่าไม่มีใครเห็น label จนจบเดือน · monitor ได้เฉพาะ pipeline/data-quality/coverage ที่ pre-register |
| หลัง blind holdout | v3 จบตาม artifact และกฎที่ freeze ไว้ · การเรียนรู้จาก holdout ใช้ได้เฉพาะ protocol รุ่นถัดไป และ holdout เดิมห้ามถูกเรียกว่า blind อีกครั้ง |

ทุก amendment ต้องทำตามลำดับ:

1. หยุด run ที่ได้รับผลกระทบ
2. บันทึกว่าเห็น train/validation/confirmation/holdout ส่วนใดแล้ว
3. ระบุ section, change class, เหตุผล และ behavioral impact
4. ขอ owner approval ตาม repository workflow
5. แก้ source of truth ที่เป็นเจ้าของกฎก่อน แล้วอัปเดตเอกสารอ้างอิง
6. สร้าง revision/freeze record ใหม่เมื่อเป็น semantic change
7. rerun เฉพาะหลักฐานที่ยังมีสถานะถูกต้อง · ห้ามลบ run/ledger เดิม

#### 1.8 Prior evidence and visibility declaration

Prediction Specification มี descriptive evidence และ baseline analysis ที่ agent สร้างก่อน protocol
นี้ (basis reconciliation, leakage observations, random-walk RMSE, tick simulation) Big เห็นข้อความ
สรุปแล้วแม้ยังไม่เปิด row-level target/feature หรือ candidate validation ของ v3 หลักฐานเหล่านี้จึง
ต้องถูกเปิดเผยเป็น **prior evidence ที่ยังไม่ยืนยัน** ไม่ใช่แสร้งว่าเป็น pre-registration ที่ไม่เคย
เห็นข้อมูล และห้ามใช้เป็น acceptance evidence จนกว่าจะ reproduce ด้วย pipeline/snapshot ที่ pin แล้ว

| Evidence/window | Status ณ draft นี้ | กฎก่อน freeze |
|---|---|---|
| Descriptive/baseline evidence ใน Prediction Specification | `SEEN_UNVERIFIED_PRIOR_EVIDENCE` | ใช้ตั้งคำถาม/ออกแบบ audit ได้ แต่ห้ามใช้เป็น acceptance evidence ก่อน reproduce |
| V1/V2 data, feature, model และผลทดลอง | `KNOWN_PRIOR_VERSIONS_NOT_REUSED` | เปิดเผยเป็นบริบทเท่านั้น ห้าม copy artifact/result หรือยึด candidate ของ v3 กับผู้ชนะเดิม |
| Row-level target, feature EDA และ feature-target analysis ของ v3 | `NOT_OPENED` — owner attested `2026-09-01` | รักษาการเข้าถึงตาม split/visibility rules ในข้อ 3, 5, 6 และ 11 |
| Existing `master-prices-v1-1-splits` สำหรับงาน v3 | `NOT_OPENED_FOR_V3` — owner attested `2026-09-01` | ห้ามสืบทอด split เดิมอัตโนมัติ · v3 ต้องกำหนดและ pin split ใหม่ |
| Candidate-model development validation | `NOT_OPENED` — owner attested `2026-09-01` | ทุก run ต้องเข้า validation/experiment ledger ตามข้อ 11–12 |
| Sealed confirmation validation `S2_SEALED` `2025-08-26` → `2026-08-25` | `SEALED_NEVER_OPENED` — owner attested `2026-09-01` | เปิดครั้งเดียวหลัง champion freeze ตามข้อ 3.9, 9 และ 11 |
| Blind deployment `2026-09-26` ถึง `2026-10-25` | `NOT_STARTED` | timestamp/lock prediction ก่อน label ทุกวัน · ห้าม adaptive change ระหว่าง window |

Owner attestation (`2026-09-01`): v3 เริ่ม dataset, feature, model และ experiment ใหม่ทั้งหมด ·
ยังไม่มี code/model/file อื่นนอกจาก Markdown ใน `versions3` · ไม่เคย train candidate, เปิด candidate
validation, ทดลอง feature, เปิด row-level target หรือใช้ split files สำหรับ v3 · หากพบ run/evidence
เดิมภายหลัง ต้องแก้ attestation และบันทึกทั้งหมด ห้ามลบหรือเรียก window ที่เคยเห็นแล้วว่า sealed

#### 1.9 Approval and sign-off

| Role | Name / authority | Decision | Date | Evidence |
|---|---|---|---|---|
| Protocol owner | Big | `PENDING_REVIEW` | — | — |
| Drafting + quant-methodology advice | Codex | `ACTIVE_ADVISORY` | 2026-09-01 | protocol draft/review notes |
| Required AI methodology review | Claude Opus Max | `PENDING_REVIEW` | — | review record + disposition |
| Data-contract acceptance | inherited from pinned project approvals | `PENDING_PIN_VERIFICATION` | — | approval/manifest/checksum references |
| Freeze record verification | Big | `PENDING` | — | external freeze record |

Big เป็น final approver เพียงคนเดียว ไม่มี independent human methodology reviewer · Claude Opus Max
review และ Codex advice เป็น advisory inputs · final approval ต้องเป็นข้อความยืนยันของ Big ในแชต
แล้วบันทึกข้อความตัดสิน วันที่ และ reference ลงตารางนี้และ change log

#### 1.10 Change log

| Date | Version | Section | Change class | Summary | Validation/holdout visibility declared | Approval | Commit |
|---|---|---|---|---|---|---|---|
| 2026-09-01 | `task3-v3` | Outline + ข้อ 1 | Scientific draft | สร้างโครง 12 หัวข้อและ draft document control/pinning/freeze/change governance | `PENDING_OWNER_ATTESTATION` | `PENDING_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 1 | Governance decision | บันทึก owner/approval/review, v3 boundary, prior-evidence skepticism, visibility attestation, snapshot/version policy และ experiment-log requirement | candidate/row-level v3 evidence `NOT_OPENED`; blind `NOT_STARTED` | `PENDING_OWNER_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 2 | Scientific draft | ตรึง objective, random-walk null, primary/feature/model/robustness hypotheses, practical threshold, falsification และ exploratory boundary | candidate/row-level v3 evidence `NOT_OPENED`; blind `NOT_STARTED` | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 3 | Scientific draft | ตรึง immutable inputs I1–I5 + hashes, Parquet-only rule, calendar authority, corporate-action tier/fail-closed, grain, universe boundaries, exclusion E1–E3, Gold/Silver usage, split registry `S0`–`S4` และ registry artifact schema | นับเฉพาะ date-level metadata; `S2_SEALED` `SEALED_NEVER_OPENED` (owner attested); blind `NOT_STARTED` | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 3.5 | Clarification (ต้องแก้ Prediction Spec ข้อ 4.2) | จำนวนวันยุค Silver หลัง intersect กับ 10m coverage = ADVANC 907 / KBANK 910 ไม่ใช่ 1,063 | ไม่เปลี่ยน visibility | `PENDING_OWNER_APPROVAL` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 4 | Scientific draft | ตรึง builder authority, mandatory construction order (drop ไม่ใช่ mask), availability A1–A4, forecast-origin lag cap 6 แท่ง, completeness circuit breaker 80% ของ modal bars ต่อ regime, fallback ladder, arithmetic-gap target, Decimal precision, no-fill/no-winsorize, transform whitelist + per-fold fit scope, training≠evaluation population และ determinism | ใช้เฉพาะ bar-count/session metadata; sealed `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 4.11 | Governance decision | owner อนุมัติให้ใช้ `intermission` bar เป็น feature input โดยไม่นับเข้าสูตร `session_close` | ไม่เปลี่ยน visibility | `OWNER_APPROVED` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 4.6 | Clarification (ต้องแก้ Prediction Spec ข้อ 4.1) | ตัดทางเลือก (ข) log-return + $L^2$ weight ออก เหลือ arithmetic gap ทางเดียว | ไม่เปลี่ยน visibility | `PENDING_OWNER_APPROVAL` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 1.4, 1.8 | Governance update | เพิ่ม corporate-action ledger และ holiday calendar เข้า pinning register · เปลี่ยน sealed-window status จาก `PENDING_DEFINITION` เป็น `SEALED_NEVER_OPENED` | `S2_SEALED` attested ยังไม่เคยเปิด | `PENDING_OWNER_REVIEW` | `PENDING_FREEZE` |

### 2. Objective, Economic Hypotheses & Null

งานวิจัยที่รองรับหัวข้อนี้อยู่ใน
[Economic-Mechanism Research Note](section2_economic_mechanism_research.md) ซึ่งเป็นเหตุผลให้
**ตั้ง** สมมติฐาน ไม่ใช่หลักฐานว่ากลไกนั้นเกิดขึ้นแล้วใน `KBANK` หรือ `ADVANC`

#### 2.1 Decision problem, unit of analysis and objective

สำหรับ symbol $s\in\{\text{KBANK},\text{ADVANC}\}$ และวันซื้อขาย $t$:

$$
L_{s,t}=\text{latest eligible price at cutoff},
\qquad
P_{s,t}=\text{official same-day SET close},
\qquad
y_{s,t}=P_{s,t}-L_{s,t}
$$

โดย $y_{s,t}$ = arithmetic closing gap ที่ใช้ตั้ง null และวัด squared price loss · วันปกติ
$L_{s,t}$ คือ close ของแท่ง label `15:40` ซึ่งปิดเวลา `15:50` · exact cutoff, short-session
fallback, eligibility และ target construction เป็นไปตาม Prediction Specification และข้อ 3–4 ·
โมเดลใช้ได้เฉพาะข้อมูลใน information set $\mathcal F_{s,t}$ ที่พร้อม ณ cutoff แล้วส่งราคา

$$
\widehat P_{s,t}=\operatorname{round}_2\!\left(L_{s,t}+\widehat y_{s,t}\right)
$$

**วัตถุประสงค์หลัก:** ทดสอบว่าโมเดล Machine Learning ที่ไม่ใช้ข้อมูลหลัง cutoff ลด `RMSE_raw`
ของการทำนาย official same-day close จาก random-walk baseline $\widehat P^{RW}_{s,t}=L_{s,t}$
ได้อย่างสม่ำเสมอและมีนัยสำคัญในทางปฏิบัติหรือไม่

หน่วยสังเกต = 1 แถวต่อ `symbol × trade_date` · ต้อง fit, select, evaluate และตัดสิน
**แยก `KBANK` กับ `ADVANC`** ห้าม pool error เพื่อทำให้ symbol ที่ไม่ผ่านดูเหมือนผ่าน ·
หนึ่ง symbol อาจใช้ ML ขณะที่อีก symbol ใช้ random walk ได้

#### 2.2 Hypothesis taxonomy and integrity boundary

คำว่า hypothesis ใช้เฉพาะคำกล่าวเชิงประจักษ์ที่หักล้างได้ ไม่ใช้เรียกข้อกำหนดของระบบ:

| ชั้น | หน้าที่ | สถานะหลักฐาน |
|---|---|---|
| `H-P` — Primary predictive | ตอบคำถามหลักว่า ML ชนะ random walk หรือไม่ | confirmatory แยกต่อ symbol |
| `H-E` / `H-F` — Economic/feature | ทดสอบทิศทางเชิงกลไกและ incremental information ของ feature family | registered secondary |
| `H-M` — Model/representation | ทดสอบว่าความซับซ้อนหรือ representation ใหม่เพิ่มประโยชน์หรือไม่ | registered secondary |
| `H-R` — Robustness | ตรวจว่าผลไม่กระจุกใน fold หรือ regime เดียว | gate/robustness claim ตามที่ระบุ |
| `H-X` — Exploratory | สร้างสมมติฐานสำหรับ protocol รุ่นถัดไป | ห้ามใช้ยืนยัน v3 |

schema ถูกต้อง, timestamp ไม่รั่ว, rolling calculation เป็น causal, learned transform fit บน
training เท่านั้น และ label ไม่เข้า feature เป็น **integrity gates ไม่ใช่ hypotheses** · gate ใด
ไม่ผ่าน ให้ run เป็น `INVALID` และหยุดใช้ผล ไม่ใช่สรุปว่า null ถูกหรือผิด (test บังคับอยู่ในข้อ 10)

สมมติฐานที่ลงทะเบียนต้องระบุ claim, กลไก, comparator, metric, evaluation population, minimum
effect, stability rule และ decision rule ครบ · **feature importance สูงหรือ in-sample fit ดี
ไม่ถือเป็นหลักฐานสนับสนุน**

#### 2.3 Random-walk forecast and operational null

Random walk ที่นี่คือ **forecast rule** ไม่ใช่ข้ออ้างว่าราคาไม่เคลื่อนไหว:

$$
\widehat y^{RW}_{s,t}=0,
\qquad
\widehat P^{RW}_{s,t}=L_{s,t}
$$

official close อาจเปลี่ยนจาก $L_{s,t}$ เพราะยังมี continuous trading และ closing auction หลัง
ราคาฐาน แต่การที่ราคามีโอกาสเปลี่ยนไม่แปลว่าทิศทางนั้นคาดการณ์ได้จาก $\mathcal F_{s,t}$ ·
operational conditional-mean null สำหรับ squared price loss คือ

$$
H^{RW}_{0,s}:E\!\left[y_{s,t}\mid\mathcal F_{s,t}\right]=0
$$

การตัดสินจริงใช้ loss ของ forecast ไม่ใช่การทดสอบ mean เพียงอย่างเดียว:

$$
R^2_{OS,s}
=
1-
\frac{\sum_{t\in D_s}(P_{s,t}-\widehat P_{s,t})^2}
     {\sum_{t\in D_s}(P_{s,t}-L_{s,t})^2}
$$

$R^2_{OS,s}>0$ หมายถึง candidate มี out-of-sample SSE และ `RMSE_raw` ต่ำกว่า random walk บนวัน
เดียวกัน · $R^2_{OS,s}=0.02$ เทียบเท่าลด RMSE ประมาณ $1-\sqrt{0.98}\approx1.01\%$ ·
**ห้ามใช้ ordinary price-level $R^2$, in-sample $R^2$ หรือ `RMSE_snap` แทนเกณฑ์นี้**

#### 2.4 Primary predictive hypothesis and decision states

ลงทะเบียน primary hypothesis หนึ่งแบบ แต่สร้างสอง decision instances:

> **H-P1(s):** บน Gold/SETSMART chronological out-of-sample evaluation population ที่ตรึงในข้อ 3,
> 6 และ 9 champion ซึ่งถูกเลือกภายใน model registry และ budget ที่ตรึงไว้ ลด `RMSE_raw` จาก
> $\widehat P^{RW}_{s,t}=L_{s,t}$ ได้อย่าง practically significant และ temporally stable สำหรับ
> symbol $s$ โดยไม่ใช้ข้อมูลหลัง cutoff

statistical null คือ $H_{0,s}:R^2_{OS,s}\le0$ · practical-success boundary เพิ่มเงื่อนไข
$R^2_{OS,s}\ge0.02$ ดังนั้นช่วง $0<R^2_{OS,s}<0.02$ ไม่ใช่ความสำเร็จแม้ point estimate จะชนะ baseline

| สถานะ | เงื่อนไขที่ต้องใช้พร้อมกันบน designated OOF/confirmation evidence | การกระทำ |
|---|---|---|
| `SUPPORTED` | pooled $R^2_{OS,s}\ge0.02$; ขอบล่างของ paired 95% CI > 0; $R^2_{OS,s}>0$ อย่างน้อย 2 ใน 3 walk-forward folds; และเมื่อตัด fold ที่มี gain สูงสุดออก pooled $R^2_{OS,s}>0$ | ใช้ champion ML สำหรับ symbol นั้น |
| `INCONCLUSIVE` | point estimate เป็นบวกแต่ต่ำกว่า 0.02, CI คร่อมศูนย์ หรือ temporal-stability rule ไม่ผ่าน | ใช้ random walk · ห้ามเรียกว่า ML สำเร็จ |
| `NOT_SUPPORTED` | pooled $R^2_{OS,s}\le0$ หรือหลักฐานชี้ว่าไม่ดีกว่า baseline | ใช้ random walk |
| `INVALID` | leakage/integrity gate ไม่ผ่าน หรือ comparison population ไม่ตรงกัน | ทิ้งผลและแก้ pipeline ตาม change control · ห้ามตัดสิน H-P1 |

ทุก metric และ CI ต้องคำนวณจาก prediction/error ที่จับคู่บนวันเดียวกัน · `KBANK` และ `ADVANC`
ไม่ต้องผ่านพร้อมกัน และห้ามใช้ผลของ symbol หนึ่งช่วยตัดสินอีก symbol · Silver/Yahoo ใช้เพิ่ม
training ได้ตามข้อ 3 แต่ไม่ใช่ confirmatory evaluation population

**Conflict ที่ต้องปิดก่อน freeze:** เกณฑ์ practical effect และ stability ข้างต้นเข้มกว่าข้อ 8.3
ของ Prediction Specification ปัจจุบันซึ่งใช้เพียงขอบล่าง CI > 0 · ต้องแก้เอกสารเจ้าของ selection
boundary ผ่าน approval workflow แยกต่างหาก · จนกว่าจะปิด conflict นี้ **ห้าม implement หรืออ้างว่า
protocol พร้อม freeze**

#### 2.5 Economic mechanism and competing directional hypotheses

กลไกที่ตั้งไว้: ณ cutoff อาจยังมี **latent information/demand state** ซึ่งการดูดซับข้อมูล, order
splitting หรือ directional demand ยังไม่สิ้นสุดและอาจต่อเนื่องเข้าสู่ closing auction · หาก state
persistent จะเกิด continuation; หากการเคลื่อนไหวก่อน cutoff เป็น temporary price pressure และ
ผู้ให้สภาพคล่องรับ inventory จะเกิด reversal · ทั้งสองแบบอาจสลับกันตาม regime

OHLC-derived return, range, close location และ path shape เป็นเพียง noisy, lossy
**price-path proxies** ไม่ใช่ order flow, order imbalance, liquidity, private information หรือ
auction imbalance โดยตรง · การชนะด้าน prediction จึงไม่ identify causal channel โดยอัตโนมัติ

ให้ $r^{late}_{s,t}$ = late pre-cutoff return ตามนิยามใน feature registry และ
$z_{s,t}=\operatorname{sign}(r^{late}_{s,t})\,y_{s,t}$ · threshold ที่แบ่ง persistent/normal
ออกจาก extreme-pressure state ต้อง estimate จาก training portion เท่านั้นและ freeze ภายใน fold:

| ID | Registered directional claim | Comparator / metric | Support rule |
|---|---|---|---|
| `H-E1` — Continuation | ใน persistent/non-extreme state, late return และ closing gap มีทิศเดียวกัน | $E[z\mid\text{persistent state}]>0$ เทียบศูนย์ แยก symbol | 95% CI อยู่เหนือศูนย์ และ signed effect เป็นบวกอย่างน้อย 2/3 folds |
| `H-E2` — Reversal | ใน extreme price-pressure state, closing gap มีแนวโน้มสวน late return | $E[z\mid\text{extreme state}]<0$ เทียบศูนย์ แยก symbol | 95% CI อยู่ต่ำกว่าศูนย์ และ signed effect เป็นลบอย่างน้อย 2/3 folds |
| `H-E2a` — Sell-side asymmetry | magnitude ของ reversal หลัง extreme negative move อาจมากกว่าหลัง extreme positive move | train-defined sell/buy interaction และ CI ของ effect difference | secondary diagnostic · รายงาน estimate/CI ทุก symbol ไม่ว่าทิศใด · ไม่เป็น gate ของ H-P1 |

`H-E1` เป็น expected primary channel · `H-E2` เป็น competing channel ที่ลงทะเบียนล่วงหน้า ไม่ใช่
คำอธิบายย้อนหลัง · volatility/range เป็น effect modifiers สำหรับแบ่ง regime ไม่มี pre-registered
directional sign ของตนเอง · โมเดลอาจผ่าน H-P1 แม้ `H-E1/H-E2` ไม่ผ่าน แต่กรณีนั้นอ้างได้เพียง
conditional predictability **ห้ามอ้างว่ายืนยัน microstructure mechanism**

#### 2.6 Registered feature-family hypotheses

Feature ablation ใช้ **Ridge เป็น fixed reference estimator** เพื่อแยกประโยชน์ของ information set
ออกจากความต่างของ model family (OLS core ยังเป็น required baseline ในข้อ 7) · สำหรับ control $C$
และ treatment $T$ ที่ใช้วันเดียวกัน:

$$
R^2_{inc,s}(T\mid C)=1-\frac{SSE_s(\text{Ridge}+T)}{SSE_s(\text{Ridge}+C)}
$$

**Common incremental-support rule (ใช้ร่วมกับข้อ 2.7):** `SUPPORTED` ต่อ symbol เมื่อ pooled
$R^2_{inc,s}\ge0.01$, ขอบล่าง paired 95% CI > 0, fold-level score เป็นบวกอย่างน้อย 2/3 folds และ
leave-best-fold-out score > 0 · point estimate เป็นบวกแต่ขาดเงื่อนไขใด = `INCONCLUSIVE` ·
$R^2_{inc,s}\le0$ = `NOT_SUPPORTED` · การผ่านของ bundle ไม่อนุญาตให้อ้างว่า feature ย่อยทุกตัวมีประโยชน์

| ID | Scope and mechanism | Fixed control | Treatment information added |
|---|---|---|---|
| `H-F1` — Causal multi-horizon own-price state | `KBANK` และ `ADVANC`; ตรวจว่า trend/location/volatility state หลาย horizon ให้ข้อมูลเพิ่มจาก snapshot core | Ridge + OLS-core price features จากข้อ 8.1 ของ Prediction Specification + mandatory calendar/session controls | causal multi-horizon returns, rolling slope/trend strength, rolling price location/z-score, volatility ratios และ trailing range/extreme-state features; price/OHLC only |
| `H-F2` — Bank peer and relative state | confirmatory เฉพาะ `KBANK`; common bank demand และ idiosyncratic residual อาจช่วยอธิบาย closing gap | Ridge + `H-F1` | fixed equal-weight `BBL`+`KTB` multi-horizon returns, `KBANK` minus peer returns, peer dispersion, trailing beta และ causal KBANK residual |
| `H-F3` — Causal multi-scale price structure | `KBANK` และ `ADVANC`; transient/low-frequency components อาจไม่ถูกสรุปครบด้วย rolling operators | Ridge + `H-F1`; own-price population เดียวกัน | trailing causal wavelet approximation/detail/energy summaries จาก own-price returns โดยใช้ wavelet family, window และ level ชุดเดียวที่ pre-register ในข้อ 5 |

ทุก control/treatment ต้องใช้ preprocessing, folds, dates และ fallback population เดียวกัน และ
คำนวณ feature แบบ cutoff-first · `H-F3` ต้องผ่าน full-series-versus-truncated-series invariance
test ในข้อ 10 ก่อนใช้ · centered/symmetric transform ที่อ่านอนาคตถูกห้าม

Peer basket ของ `H-F2` ถูกตรึงเป็น `BBL`+`KTB` เพื่อไม่เลือก peer จาก validation ส่วน `SCB`
(history เริ่มช้ากว่า) และ `ADVANC`–`TRUE` เป็น exploratory เท่านั้น · หาก peer ตัวใดไม่ผ่าน
availability/quality gate ในวันหนึ่ง ให้ใช้ missing/fallback rule ที่ตรึงในข้อ 3–5
**ห้ามเปลี่ยน basket หรือ population หลังเห็นผล**

#### 2.7 Registered model and representation hypotheses

Algorithm landscape ต้องค้น tabular/time-series regression ให้กว้างก่อนเปิด validation โดยจัด
family, inductive bias, sample complexity, point-in-time compatibility, dependency cost และเหตุผล
คัดเข้า/คัดออก · model registry ในข้อ 11 ต้องมีตัวแทนอย่างน้อยหนึ่ง algorithm จาก **ทุก family
ที่ตัดสินว่าเหมาะสม** · ขนาดข้อมูลเชิงสถิติให้นับตาม daily prediction rows ต่อ symbol
ไม่ใช่ถือว่าแท่ง 10 นาที ~40k แท่งเป็น independent samples

ทุก classical ML family ต้องรันตามลำดับที่ตรึงไว้ก่อน neural stage แต่ registry ต้องสำรองอย่างน้อย
หนึ่ง neural-network configuration ไว้ตั้งแต่ก่อนรัน · จำนวน configuration ที่แตะ validation ทั้งหมด
(feature set × preprocessing/representation × algorithm × hyperparameter รวม neural network)
ต้อง **ไม่เกิน 20 ต่อ symbol** ห้ามเพิ่ม budget หลังเห็นผล

Model hypotheses ใช้ per-symbol feature matrix, folds, population และ preprocessing เดียวกัน
ซึ่งต้อง pin ในข้อ 5 และ 11 ก่อนเปิด validation · สำหรับ comparator $B$ และ candidate $A$:

$$
R^2_{inc,s}(A\mid B)=1-\frac{SSE_s(A)}{SSE_s(B)}
$$

ใช้ common incremental-support rule ของข้อ 2.6 เว้นกรณี non-inferiority ที่ระบุชัด · candidate ที่
ถูกเลือกจาก development validation ต้องใช้ untouched confirmation evidence จึงอ้าง support ได้

| ID | Falsifiable claim | Comparator | Decision rule |
|---|---|---|---|
| `H-M1` — Nonlinear tabular capacity | nonlinear interactions/regime mixtures เพิ่ม skill จาก linear shrinkage | best pre-registered classical nonlinear candidate เทียบ fixed Ridge บน feature matrix เดียวกัน | common incremental-support rule |
| `H-M2` — PCA compression | causal train-fitted PCA ลดมิติได้โดยสูญเสีย predictive skill ไม่เกิน margin | Ridge บน PCA scores เทียบ Ridge บน standardized full feature matrix | `SUPPORTED` เมื่อใช้ components ไม่เกิน 50% ของ input dimensions และขอบล่าง paired 95% CI ของ $R^2_{inc}(PCA\mid full)$ อยู่เหนือ $-0.005$ · เป็น compression/non-inferiority claim ไม่ใช่ new-information claim |
| `H-M3` — Neural incremental value | neural network/learned representation เพิ่ม skill หลัง classical ladder | best registered neural candidate เทียบ best frozen classical candidate บน information set เดียวกัน | common incremental-support rule · neural ต้องไม่ใช้ budget หรือข้อมูลพิเศษนอก registry |

PCA เพิ่ม information ไม่ได้ จึงอยู่ใน model/representation hypothesis ไม่ใช่ feature mechanism ·
การผ่าน `H-M1` หรือ `H-M3` ไม่แทนการผ่าน H-P1 — โมเดลอาจดีกว่า comparator ภายในแต่ยังแพ้
random walk และในกรณีนั้นต้องส่ง random walk

#### 2.8 Robustness hypotheses and required stability interpretation

| ID | Robustness claim | Rule |
|---|---|---|
| `H-R1` — Temporal stability | primary gain ไม่ได้เกิดจาก fold เดียว | เป็นส่วนหนึ่งของ H-P1: $R^2_{OS}>0$ อย่างน้อย 2/3 folds และ leave-best-fold-out $R^2_{OS}>0$ |
| `H-R2` — Trading-schedule stability | gain ไม่ได้เกิดเฉพาะก่อนหรือหลัง structural schedule change `2024-03-25` | รายงาน $R^2_{OS}$ และ N แยก `session_schedule_v=A/B` · ทั้งสอง regime ต้องมี point estimate > 0 จึงเรียก schedule-stable มิฉะนั้นระบุ unstable/inconclusive · ห้าม pool เพื่อซ่อน sign reversal |
| `H-R3` — Normal-day robustness | primary gain ไม่ได้พึ่งวันผิดปกติจำนวนน้อย | ตัด `SHORT_SESSION`, XD/XR, halt/SP, ceiling/floor และ `DATA_INCOMPLETE` ออกจาก diagnostic population แล้ว $R^2_{OS}>0$ · rare-event slices ยังต้องรายงานแยกพร้อม N แต่ไม่บังคับให้แต่ละ slice ชนะ |

H-R2/H-R3 เป็น robustness labels ไม่ใช่เงื่อนไขเพิ่มจาก practical/CI gate ของ H-P1 และไม่เปลี่ยน
primary status โดยอัตโนมัติ แต่ sign reversal หรือ concentration ต้องถูกเปิดเผยและใช้จำกัดขอบเขต
คำกล่าวเรื่องความเสถียร · มีเพียง H-R1 ที่เป็น primary gate · ห้ามประกาศ cross-symbol robustness
จาก pooled result — รายงานสถานะแยกต่อ symbol เสมอ

#### 2.9 Falsification and interpretation rules

- **Predictive claim:** H-P1 `NOT_SUPPORTED` เมื่อ pooled $R^2_{OS}\le0$ · `INCONCLUSIVE` เมื่อ
  improvement เล็กกว่า practical threshold, CI คร่อมศูนย์ หรือไม่ stable · ไม่มี secondary result
  ใดยกระดับ primary status ได้
- **Economic mechanism:** หาก signed OOS effects ไม่ตรงทิศหรือไม่ stable ให้รายงานกลไกนั้นว่า
  `NOT_SUPPORTED/INCONCLUSIVE` แม้ black-box model จะชนะ baseline · ห้ามเลือก continuation หรือ
  reversal ย้อนหลังตามผลที่ดูดีกว่า
- **Feature claim:** ต้องชนะ fixed Ridge parent ablation บน paired population ตามเกณฑ์
  $R^2_{inc}$ · การที่ full model ใช้ feature นั้นแล้วชนะไม่พิสูจน์ incremental value
- **Model claim:** ต้องชนะ comparator บน information set เดียวกัน · ความต่างของ feature,
  evaluation dates หรือ fallback rate ทำให้ comparison ใช้ตัดสินไม่ได้
- **Concentration:** gain ที่หายเมื่อเอา best fold ออก หรือเกิดเฉพาะ symbol/regime เดียว ต้องจำกัด
  คำกล่าวตามจริง ห้ามเรียกว่า consistent โดยอาศัย pooled aggregate
- **Integrity:** future feature, post-cutoff data, target leakage, fit-scope contamination,
  population mismatch หรือ negative control ที่บ่งชี้ leakage ทำให้ run `INVALID` — ไม่ใช่หลักฐาน
  สนับสนุนหรือหักล้าง hypothesis

#### 2.10 Exploratory boundary

รายการต่อไปนี้ทดลองได้เฉพาะเมื่อลง registry ล่วงหน้าและยังอยู่ใน budget แต่ผลเป็น `EXPLORATORY`:

- `ADVANC`–`TRUE` relative/peer features และ `SCB` augmentation สำหรับ `KBANK`
- broker-specific `volume`/`tick_volume` หลังผ่าน scale, provenance และ regime gate
- path signatures ที่คุมมิติ, supervised/unsupervised autoencoder และ CPC
- GNN/graph embedding เมื่อมี universe/graph ที่เพียงพอ · OFI เมื่อมี direct bid/ask/order data
- JEPA/Fin-JEPA, TDA และ automated alpha/symbolic/LLM search ซึ่งมี sample-complexity หรือ
  multiple-testing/overfit risk สูงเกินขอบเขตปัจจุบัน

การไม่มี modality ที่จำเป็นเป็นเหตุผลคัดออก ไม่ใช่ผลทดลองเชิงลบ · การสำรวจที่เกิดหลังเห็น
validation ต้องติดป้าย post hoc และเลื่อนเป็น confirmatory ภายใน v3 ด้วยวันเดิมไม่ได้ ต้องใช้
protocol revision และ untouched confirmation data ใหม่

#### 2.11 Claim hierarchy, multiplicity and action boundary

H-P1(s) เป็น confirmatory claim หลักเพียง claim เดียวต่อ symbol · `H-E/H-F/H-M/H-R` อธิบาย
mechanism, incremental value หรือ robustness แต่ไม่ช่วย rescue primary failure · การรายงานสอง
symbol คือสองการตัดสินแยกกัน ห้ามสรุปว่า "ระบบชนะทั้งคู่" เว้นแต่ H-P1 เป็น `SUPPORTED` ทั้งคู่

Paired CI ของ secondary hypotheses ใช้จัดระดับหลักฐานตามกฎที่ pre-register ไว้ · ห้ามเลือกเฉพาะ
hypothesis ที่ผ่านจากหลายการทดลองแล้วอ้าง family-wide confirmation · วิธี resampling, multiplicity
disclosure, exact OOF aggregation และ final confirmation role ต้องตรึงในข้อ 8–9 ก่อนเปิดผล candidate

เฉพาะ H-P1(s) ที่เป็น `SUPPORTED` และผ่าน integrity gates เท่านั้นจึงเปลี่ยน operational action
จาก random walk เป็น ML ได้ · หาก `INCONCLUSIVE`, `NOT_SUPPORTED`, `INVALID`, budget หมด หรือไม่มี
eligible prediction ให้ใช้ random walk/fallback ตามข้อ 7 · **ห้ามสร้าง tie-break หลังเห็นผล**

#### 2.12 Section-2 closure and delegated specifications

หัวข้อนี้ตรึงคำถามวิจัย, economic story, competing signs, hypothesis hierarchy, minimum effects,
stability/falsification rules และขอบเขต exploratory แล้ว · รายละเอียดต่อไปนี้มอบให้หัวข้อที่เป็น
เจ้าของ โดยไม่ถือเป็นการเปิด decision ของข้อ 2 ใหม่:

| Delegated item | Authoritative section before freeze |
|---|---|
| exact data dates, Gold/Silver eligibility และ sealed windows | ข้อ 3 (ตรึงแล้ว) |
| arithmetic-gap construction, fallback และ preprocessing | ข้อ 4 (ตรึงแล้ว) |
| exact feature formula/lookback/regime threshold/wavelet configuration | ข้อ 5 |
| exact folds, purge/embargo และ refit schedule | ข้อ 6 |
| executable random-walk/OLS/other baseline contract | ข้อ 7 |
| OOF aggregation, required slices และ metric artifacts | ข้อ 8 |
| paired CI implementation, multiplicity disclosure และ confirmation rule | ข้อ 9 |
| invariance, leakage และ negative-control tests | ข้อ 10 |
| algorithm landscape, exact representatives/configurations และ 20-config ledger | ข้อ 11 |

ก่อนเปลี่ยนข้อ 2 เป็น `เสร็จแล้ว` ต้อง (1) ได้ owner approval ต่อ normative text นี้ (2) ปิด
Claude Opus Max review/disposition และ (3) อนุมัติการปรับ Prediction Specification ให้ target และ
selection boundary ตรงกับ arithmetic gap และ stricter success rule ของ protocol ตาม change
governance ในข้อ 1

### 3. Data Universe, Sample Eligibility & Split Registry



หัวข้อนี้เป็น authoritative source ของคำถาม *แถวไหนมีสิทธิ์อยู่ในการทดลอง และแถวนั้นอยู่ split ใด*
กติกาการสร้างค่าในแถว (cutoff-first aggregation, fallback, preprocessing) อยู่ในข้อ 4 ส่วนโครงสร้าง
fold ภายใน development window อยู่ในข้อ 6 · จำนวนวันทุกตัวในหัวข้อนี้นับจาก pinned artifacts เมื่อ
`2026-09-01` โดยใช้เฉพาะ date-level metadata (`timestamp`, `trade_date`, `symbol`, `source`)
**ยังไม่มีการเปิดค่า target หรือ feature รายแถว**

#### 3.1 Immutable input register

Universe ของ `task3-v3` ประกอบด้วย input 4 ชุดนี้เท่านั้น · การเพิ่มแหล่งข้อมูลใหม่เป็น
scientific change ตามข้อ 1.6 · **Parquet เป็น authoritative format** ส่วน CSV คู่กันในโฟลเดอร์
เดียวกันเป็น convenience copy ห้ามใช้เป็น input ของ pipeline และห้ามนับซ้ำ

| # | Input | Path | Role | SHA-256 (2026-09-01) |
|---:|---|---|---|---|
| I1 | 10m feature bars — ADVANC | `data/final_data/master-data-10m-v3/ADVANC_10M_20170412_20260828.parquet` | feature source เดียว | `20e2b81d…1d9543` |
| I2 | 10m feature bars — KBANK | `data/final_data/master-data-10m-v3/KBANK_10M_20170407_20260828.parquet` | feature source เดียว | `5c53e1f5…52b0b11` |
| I3 | Daily official label | `data/final_data/master-prices-v1-1/master_prices_v1_1.parquet` | target $P_{s,t}$ เดียว | `afe92b55…dee24872` |
| I4 | Corporate-action ledger | `data/processed/reconciliation/20260829T164000000000Z/corporate_action_ledger.json` | XD/dividend flag สำหรับ overnight feature | `6e4e495b…59d1687` |
| I5 | Official holiday calendar | `data/final_data/master-data-10m-v3/official_calendar/set_holidays_2022_2026.csv` | holiday reference `2022-01-03` → `2026-08-28` | `166cd753…c864bc02` |

**ห้ามใช้:** `secondary_stock/` ของ 10m contract, ไฟล์ CSV ทั้งหมด, `master-prices-v1-1-splits`
(ข้อ 1.8), artifact ใด ๆ ของ v1/v2 และ reconciliation snapshot อื่นนอกจาก I4 · การเปลี่ยน snapshot
ต้องทำตาม data snapshot policy ในข้อ 1.4 · hash เต็มบันทึกใน split registry artifact (ข้อ 3.9)

#### 3.2 Trading-day authority

Trading day ของ symbol $s$ นิยามจาก **การมีอยู่ของ 10m bar** ไม่ใช่จากปฏิทิน เพราะ I5 ครอบคลุม
เฉพาะ `2022-01-03` เป็นต้นไป และ 10m contract ระบุ official calendar reconciliation ปี 2017–2021
ว่า `PASS_WITH_HISTORICAL_LIMITATION`

| ช่วง | Trading-day source | Flag |
|---|---|---|
| `2022-01-03` → ปัจจุบัน | I5 official holiday calendar ตรวจกับ bar data (contract รายงาน 100% coverage, ไม่มี bar ในวันหยุด) | `CALENDAR_OFFICIAL` |
| ก่อน `2022-01-03` | derive จากการมี bar ของ I1/I2 | `CALENDAR_DERIVED` |

ทุกแถวต้องเก็บ `calendar_authority` ∈ {`CALENDAR_OFFICIAL`, `CALENDAR_DERIVED`} และข้อ 8 ต้องรายงาน
slice ตาม flag นี้ · `CALENDAR_DERIVED` ครอบคลุมทั้ง Silver era และส่วนต้นของ Gold development
window จึงเป็น limitation ที่ต้องเปิดเผย ไม่ใช่รายละเอียดปลีกย่อย · `session_close(t)` และ dynamic
cutoff ยังคง derive จาก bar data ตาม Prediction Specification ข้อ 3.1 ในทุกช่วง

#### 3.3 Corporate-action tier

I4 มี 88 events (`2016-09-06` → `2026-08-20`) แต่คุณภาพไม่เท่ากัน และ **ข้อจำกัดสำคัญคือ XD ที่
official ไม่มีจำนวนเงิน**:

| Event class | จำนวน | Source | ช่วง | มี `amount` |
|---|---:|---|---|---|
| XD benefit sign | 48 | `setsmart_historical_trading.benefit_sign` | `2021-02-19` → `2026-08-20` | ไม่มี (`null`) |
| Dividend amount | 40 | `yahoo_chart.events` | `2016-09-06` → `2026-08-19` | มี |

กติกาที่ตรึง:

1. `is_xd(s,t)` = `TRUE` เมื่อมี XD benefit sign ของ $s$ ที่ `event_date = t` · ใช้ได้เฉพาะช่วง
   ตั้งแต่ `2021-02-19` เท่านั้นที่ถือเป็น `XD_OFFICIAL`
2. ก่อน `2021-02-19` ใช้ Yahoo dividend event เป็น XD proxy และ flag `XD_UNVERIFIED`
3. `dividend_amount` ทุกค่ามาจาก Yahoo จึงเป็น `AMOUNT_UNVERIFIED` **ทั้งหมด** รวมถึงในยุค Gold ·
   ห้ามอ้างว่าเป็น official
4. **Fail-closed rule (บังคับ):** วันที่ `is_xd = TRUE` แต่ไม่มี `dividend_amount` จับคู่ได้ ให้ตั้ง
   `XD_UNKNOWN = TRUE` และ **ห้ามใช้ overnight feature ทุกตัวในแถวนั้น** ตาม Prediction
   Specification ข้อ 4 · แถวยังอยู่ใน population พร้อม flag
5. I4 รายงาน `adjusted_price_parity = PASS` ทั้งสอง symbol บน 1,369 แถว (raw = adjusted) แปลว่า
   **ไม่มี split, par change หรือ rights issue** ในหน้าต่างที่ตรวจ จึงไม่ต้องทำ multiplicative
   adjustment ใด ๆ · ผลนี้ครอบคลุมเฉพาะยุค SETSMART ก่อนหน้านั้นถือว่ายังไม่ตรวจ
6. `decision: do_not_rewrite_raw_or_adjusted_series` ของ ledger เป็นข้อผูกพัน — ห้ามแก้ราคาใน I1–I3
   ทุกกรณี corporate action จัดการที่ระดับ feature และ flag เท่านั้น

การจับคู่ XD กับ amount ต้องทำแบบ exact date + symbol เท่านั้น ห้าม fuzzy match ข้ามวัน · จำนวนวัน
ที่ลงเอยเป็น `XD_UNKNOWN` ต้องรายงานเป็น coverage statistic ในข้อ 8

#### 3.4 Sample grain

- **Unit of observation:** `(symbol, trade_date)` — หนึ่งแถวต่อหนึ่งหุ้นต่อหนึ่งวันทำการ
- **Unit of modelling:** หนึ่งโมเดลต่อ symbol · ห้าม pool ข้าม symbol และห้ามคำนวณ metric รวม
- **Unit of resampling:** `trade_date` (ข้อ 9) เพื่อรักษา cross-symbol correlation ในวันเดียวกัน
- **Primary key:** `(symbol, trade_date)` ต้อง unique · duplicate = integrity incident ตามข้อ 1.6

`split_id` ถูกกำหนด **ต่อ trade_date และเหมือนกันทั้งสอง symbol** แม้ universe start จะต่างกัน 3 วัน
ทำแบบนี้เพื่อให้ paired comparison ข้าม symbol และ shared-date resampling ในข้อ 9 ถูกต้อง

#### 3.5 Universe boundaries

Universe = **intersection ของช่วงที่มี 10m feature และช่วงที่มี daily label** ต่อ symbol:

| | ADVANC | KBANK |
|---|---|---|
| 10m coverage | `2017-04-12` → `2026-08-28` (2,277 วัน) | `2017-04-07` → `2026-08-28` (2,280 วัน) |
| Label coverage | `2016-08-25` → `2026-08-25` (2,429 วัน) | `2016-08-25` → `2026-08-25` (2,429 วัน) |
| **Universe start** | `2017-04-12` | `2017-04-07` |
| **Universe end** | `2026-08-25` | `2026-08-25` |

- **Label ที่ไม่มี feature** — ADVANC 156 วัน (`2016-08-25` → `2017-04-11`), KBANK 153 วัน
  (`2016-08-25` → `2017-04-05`) — ตัดออกทั้งหมด ไม่มี $L_{s,t}$ จึงสร้าง target ไม่ได้
- **Feature ที่ไม่มี label** — 4 วันต่อ symbol: `2017-05-05` และ `2026-08-26` → `2026-08-28` —
  ตัดออกตามกฎ E1 ในข้อ 3.6
- ตัวเลข **1,063 วันของยุค Silver** ที่อ้างใน Prediction Specification ข้อ 4.2 นับจาก `2016-08-25`
  จึงเกินจริง · หลัง intersect เหลือ **ADVANC 907 วัน / KBANK 910 วัน** — ข้อ 3 ฉบับนี้เป็นตัวเลข
  authoritative และต้องแก้ Prediction Specification เป็น clarification ตามข้อ 1.6

**Effective start (warm-up):** แถวจะมีสิทธิ์ก็ต่อเมื่อ feature lookback ที่ยาวที่สุดในข้อ 5 ครบแล้ว
นิยามเป็น rule ไม่ใช่ค่าคงที่: $\text{effective\_start}(s) = $ วันทำการลำดับที่ $W+1$ นับจาก
universe start ของ $s$ โดย $W = \max$ lookback (หน่วยวันทำการ) ของ feature registry · ข้อ 5 ต้อง
ตรึงค่า $W$ และ split registry artifact ต้องบันทึกค่าที่ใช้จริง · **ห้ามเติมค่าเพื่อให้ warm-up ครบ**

**Dead zone `2026-08-26` → `2026-09-25`:** ไม่มีทั้ง label ที่ pin แล้วและ prediction ที่ล็อกไว้
ห้ามใช้ประเมินผลใด ๆ · ข้อมูลช่วงนี้เข้าสู่ live pipeline ได้เฉพาะเป็น feature history ของ blind
deployment ภายใต้ append-only contract ในข้อ 1.4 เท่านั้น

#### 3.6 Eligibility and exclusion

**กติกาแม่:** สถานการณ์ผิดปกติทำให้ *cutoff และ flag* เปลี่ยน ไม่ใช่ทำให้ *แถวหายไป* — ตาม
Prediction Specification ข้อ 6 · มีเพียง 3 เงื่อนไขที่ตัดแถวออก:

| ID | เงื่อนไข exclusion | เหตุผล |
|---|---|---|
| E1 | ไม่มี official close ของ $(s,t)$ ใน I3 (วันหยุด, SP ทั้งวัน, วันที่เกิน label coverage) | ไม่มี target |
| E2 | ไม่มี 10m bar ใดของ $(s,t)$ ที่ `bar_end <= c_t` | ไม่มี forecast origin $L_{s,t}$ |
| E3 | warm-up ยังไม่ครบตามข้อ 3.5 | feature ไม่นิยาม |

**จำนวนแท่งน้อยไม่ใช่เงื่อนไข exclusion** — สอดคล้องกับ Prediction Specification ข้อ 3.1 ที่พบว่า
มี 15 วันที่แท่ง ≤ 28 แต่มีเพียง 2 วันที่ session จบเร็วจริง · วันข้อมูลไม่ครบได้ flag
`DATA_INCOMPLETE` และอยู่ใน main population ต่อไป

แถวที่ยังอยู่ใน population พร้อม flag บังคับ (ข้อ 8 ต้องรายงานเป็น slice แยกทุกตัว):

| Flag | ความหมาย | ผลต่อ cutoff |
|---|---|---|
| `SHORT_SESSION` | session จบเร็ว (half-day, halt, circuit breaker) | `session_close − 10 นาที` |
| `DATA_INCOMPLETE` | แท่งขาดกลาง session แต่ปิดปกติ | `15:59:00` |
| `XD_UNKNOWN` | XD แต่ไม่รู้ amount → ปิด overnight feature | ไม่เปลี่ยน |
| `XD_UNVERIFIED` | XD proxy จาก Yahoo (ก่อน `2021-02-19`) | ไม่เปลี่ยน |
| `CALENDAR_DERIVED` | trading day มาจาก bar ไม่ใช่ปฏิทิน official | ไม่เปลี่ยน |
| `session_schedule_v` | `A` = ก่อน `2024-03-25`, `B` = ตั้งแต่นั้น | ไม่เปลี่ยน |
| `label_source` | `setsmart_eod` / `yahoo_chart` — metadata เท่านั้น | ไม่เปลี่ยน |

`label_source` **ห้ามเป็น feature** ในทุกรูปแบบ รวม lag, rolling statistic และ interaction ตาม
Prediction Specification ข้อ 4 — มันเปลี่ยนค่าครั้งเดียวที่ `2021-01-04` จึงเทียบเท่า split indicator

**SP บางส่วน / halt ระหว่างวัน:** ถ้ายังมี official close ให้ถือเป็นแถวปกติ · โครงการ **ไม่มี SP/halt
ledger** จึงแยก halt ออกจาก data gap ไม่ได้ ต้องบันทึกเป็น known limitation และไม่อ้างว่า flag
`DATA_INCOMPLETE` แยกสองกรณีนี้ออกจากกันได้

จำนวนแถวที่ถูกตัดด้วย E1/E2/E3 ต้องรายงานเป็นตาราง reconciliation จาก raw ถึง final population ใน
run manifest (ข้อ 12) · **ห้ามให้จำนวนแถวเปลี่ยนโดยไม่มีบรรทัดอธิบาย**

#### 3.7 Label tier and usage rule

| Tier | Source | ช่วงใน universe | ใช้ train | ใช้ validation หลัก | ใช้ sealed / holdout |
|---|---|---|---|---|---|
| **Silver** | `yahoo_chart` | `2017-04-07/12` → `2020-12-30` | ได้ (Model A เท่านั้น) | **ไม่ได้** | **ไม่ได้** |
| **Gold** | `setsmart_eod` | `2021-01-04` → `2026-08-25` | ได้ | ได้ | ได้ |

Silver ใช้เป็น training history ได้อย่างเดียว ตลอดทุก fold และทุกขั้นตอน · secondary validation บน
ยุค Silver รายงานแยกได้เป็น diagnostic แต่ **ห้าม override** การตัดสินจาก Gold validation ซึ่งเป็น
primary เพราะตรงกับ label ที่ใช้ให้คะแนนจริง (Prediction Specification ข้อ 4.2)

Model A (full history) vs Model B (official only) ใช้ **development window และชุดวัน validation
เดียวกันเป๊ะ** ต่างกันเพียง Model A มียุค Silver ต่อท้ายด้านหน้าใน training set เท่านั้น · หาก
population ของสองโมเดลไม่ตรงกันแม้แถวเดียว ห้ามเปรียบเทียบ · ข้อสรุปที่อนุญาตเมื่อ Model B ชนะคือ
*ข้อมูลเก่าไม่ generalize มายัง regime ปัจจุบัน* **ห้ามสรุปว่า Yahoo คุณภาพแย่** เพราะ label สอง
source ไม่มีวันซ้อนทับกันเลย และ Model A/B ต่างกันพร้อมกันสามทาง (label source, session regime mix,
market regime)

#### 3.8 Split registry

Split เป็น **time-ordered, ไม่ทับซ้อน, ครอบคลุมทั้ง universe** และใช้วันเดียวกันทั้งสอง symbol

| Split ID | ช่วง (inclusive) | ADVANC | KBANK | บทบาท |
|---|---|---:|---:|---|
| `S0_SILVER_TRAIN` | universe start → `2020-12-30` | 907 | 910 | training history เสริม (Model A) · ห้ามให้คะแนน |
| `S1_GOLD_DEV` | `2021-01-04` → `2025-08-25` | 1,124 | 1,124 | walk-forward train + development validation ทั้งหมด · budget 20 configs/symbol |
| `S2_SEALED` | `2025-08-26` → `2026-08-25` | 242 | 242 | sealed confirmation · เปิดครั้งเดียวหลัง freeze champion |
| `S3_DEAD_ZONE` | `2026-08-26` → `2026-09-25` | — | — | ไม่มี label ที่ pin · ห้ามประเมินผล |
| `S4_BLIND` | `2026-09-26` → `2026-10-25` | TBD-by-calendar | TBD-by-calendar | blind deployment · prediction ถูก timestamp ก่อน label |

จำนวนวันของ `S0` ยังไม่หัก warm-up ตามข้อ 3.5 · `S4` นับได้จริงหลังจบ window เท่านั้น จึงไม่ใช่
`TBD` ที่ขวาง freeze ตามข้อ 1.5 เพราะกฎการกำหนดสมาชิกถูกตรึงครบแล้ว (ทุกวันทำการใน window ที่ผ่าน
E1–E3)

**องค์ประกอบ session regime** (`session_schedule_v` ข้อ 2.2):

| Split | regime A | regime B |
|---|---:|---:|
| `S1_GOLD_DEV` | 783 (70%) | 341 (30%) |
| `S2_SEALED` | 0 | 242 (100%) |

sealed window เป็น regime B ล้วน ตรงกับ regime ของ blind deployment ซึ่งเป็นสิ่งที่ต้องการ แต่แปลว่า
**sealed confirmation ไม่ให้หลักฐานเรื่อง regime A เลย** · ข้อบังคับที่ตามมา:

1. ทุก validation fold ในข้อ 6 ที่อยู่หลัง `2024-03-25` ต้องมีวัน regime B และข้อ 6 ต้องออกแบบ fold
   ให้มี fold ที่เป็น regime B ล้วนอย่างน้อยหนึ่ง fold
2. ข้อ 8 ต้องรายงาน metric แยกตาม `session_schedule_v` ทุกครั้ง
3. ห้ามใช้ผลรวมของ `S1` มาอ้าง generalization ไปยัง blind deployment โดยไม่แสดง regime B slice

`S2_SEALED` ยาว 12 เดือนโดยตั้งใจ เพื่อ (ก) ครอบคลุมช่วงที่ KBANK กลับขึ้นเหนือ 200 บาท ซึ่งเป็น
tick regime ปัจจุบัน (Prediction Specification ข้อ 5) และ (ข) ให้ ~242 วันต่อ symbol ซึ่งพอสำหรับ
paired bootstrap ในข้อ 9 · การย่นหรือขยาย window นี้หลัง freeze เป็น scientific change

**Purge/embargo:** ขอบเขตระหว่าง split และระหว่าง fold ต้องมี purge/embargo ตามข้อ 6 · ข้อ 3 ตรึง
เพียงว่า **ขอบเขตในตารางนี้เป็น inclusive และ embargo กินเข้าไปในฝั่ง train เท่านั้น ห้ามกินเข้าไป
ในฝั่ง validation/sealed** เพื่อไม่ให้จำนวนวันประเมินเปลี่ยนตามการตั้งค่า

#### 3.9 Seal, visibility and prior-version declaration

| Window | Visibility ณ `2026-09-01` | กติกา |
|---|---|---|
| `S0`, `S1` | `NOT_OPENED` — owner attested | เปิดได้เมื่อเริ่ม implementation หลัง freeze · ทุก run เข้า ledger ข้อ 11–12 |
| `S2_SEALED` | `SEALED_NEVER_OPENED` — owner attested `2026-09-01` | เปิดได้ครั้งเดียวหลัง champion ถูก freeze ตามข้อ 11 |
| `S4_BLIND` | `NOT_STARTED` | timestamp/lock prediction ก่อน label ทุกวัน |

**Owner attestation (`2026-09-01`, ยืนยันในแชต):** v3 เริ่มใหม่ทั้งหมด · ไม่เคยเปิดหรือใช้แถวใดใน
`S2_SEALED` (`2025-08-26` → `2026-08-25`) ในบริบทของ v3 · v1 และ v2 เป็น dataset, feature และ
model คนละชุด และ v3 ไม่ reuse artifact ใดจากทั้งสอง (ข้อ 1.2, 1.8) · หากภายหลังพบว่าเคยมี run,
plot, metric หรือ EDA ใดที่แตะช่วง `S2_SEALED` ต้องแก้ attestation นี้ทันที, ประกาศ window เป็น
`PARTIALLY_SEEN_IN_PRIOR_VERSION` และหา confirmation window ใหม่ที่ยังไม่ถูกเห็น — **ห้ามลบบันทึก
และห้ามเรียก window ที่เคยเห็นแล้วว่า sealed อีก** (ข้อ 1.7)

การเปิด `S2_SEALED` ต้องบันทึก timestamp, champion identity, ผู้อนุมัติ และ hash ของ prediction file
ที่สร้าง **ก่อน** เข้าถึง label ลงใน freeze/experiment record (ข้อ 12) · หลังเปิดแล้วห้ามปรับ
champion, feature, hyperparameter, threshold หรือ selection rule จากผลนั้น

#### 3.10 Split registry artifact

Split registry ต้องเป็น **machine-readable artifact** ไม่ใช่ค่าที่ hardcode ในโค้ด · schema ขั้นต่ำ:

| Field | ความหมาย |
|---|---|
| `registry_version`, `created_at`, `protocol_version` | identity |
| `inputs[]` | `path` + `sha256` ของ I1–I5 ตามข้อ 3.1 |
| `warmup_days` | ค่า $W$ ที่ใช้จริงจากข้อ 5 |
| `splits[]` | `split_id`, `start_date`, `end_date`, `role`, `label_tier`, `scoring_allowed` |
| `symbols[]` | `symbol`, `universe_start`, `effective_start`, `universe_end` |
| `excluded_dates[]` | วันที่ถูกตัดพร้อม exclusion ID (E1/E2/E3) |
| `counts` | จำนวนแถวต่อ split ต่อ symbol หลัง eligibility |

registry ต้องถูก pin ด้วย SHA-256 ใน contract pinning register ข้อ 1.4 (แถว `Split/fold registry`
เปลี่ยนจาก `NOT_CREATED` เป็น pinned เมื่อสร้าง) · pipeline ต้องอ่าน split จาก artifact นี้เท่านั้น
และต้อง assert ว่า hash ของ I1–I5 ตรงก่อนรันทุกครั้ง — ไม่ตรง = หยุดทันที ไม่ใช่เตือน

ข้อ 3 มอบรายละเอียดต่อไปนี้ให้หัวข้อเจ้าของ: fold ภายใน `S1` และ purge/embargo → ข้อ 6 · ค่า $W$
และนิยาม lookback → ข้อ 5 · cutoff-first aggregation และ fallback → ข้อ 4 · required slices จาก flag
ในข้อ 3.6 → ข้อ 8 · schema/ตำแหน่งไฟล์ registry → ข้อ 12 และ `core_structure.md`

ก่อนเปลี่ยนข้อ 3 เป็น `เสร็จแล้ว` ต้อง (1) owner อนุมัติ normative text นี้ (2) ปิด Claude Opus Max
review และ (3) อนุมัติ clarification ที่แก้จำนวนวันยุค Silver ใน Prediction Specification ข้อ 4.2
จาก 1,063 เป็น 907/910 ตาม change governance ข้อ 1.6

---

## บล็อก B — ตรึงวิธีทำ

### 4. Point-in-Time Sample Construction & Preprocessing

> **สถานะ: `ยังไม่เสร็จ`** — draft ตรึง builder authority, construction order, availability,
> forecast origin, fallback ladder, target, missing/outlier และ transform scope แล้ว ·
> decision ข้อ 4.11 ปิดโดย owner `2026-09-01` · รอ Claude Opus Max review

ข้อ 3 ตอบว่า *แถวไหนมีสิทธิ์* · ข้อ 4 ตอบว่า *ค่าในแถวนั้นถูกสร้างอย่างไรโดยไม่เห็นอนาคต* ·
สูตร feature รายตัวอยู่ในข้อ 5 · หัวข้อนี้เป็นเจ้าของกฎเรื่องลำดับการคำนวณ, availability,
fallback, target และ fit scope ของ learned transform

#### 4.1 Builder authority

มี **builder เดียว** ที่แปลง raw 10m bar เป็น sample table · model, ทุก baseline ในข้อ 7,
leakage gate ในข้อ 10 และ live run ระหว่าง blind deployment ต้องเรียก builder ตัวเดียวกันด้วย
argument เดียวกัน · **ห้ามมี code path ที่สองสำหรับสร้าง feature หรือ $L_{s,t}$ ไม่ว่ากรณีใด**

เหตุผลเป็นเรื่องบังคับ ไม่ใช่ความสะอาดของโค้ด: gate G3 ใน Prediction Specification ข้อ 7.1
เปรียบเทียบ FULL กับ TRUNCATED input แล้วต้องได้ผลเท่ากันทุก bit — ถ้ามีสอง path การผ่าน gate
บน path หนึ่งไม่รับประกันอะไรเลยกับอีก path หนึ่ง · builder ที่ถูกเรียกจาก notebook, script
วิเคราะห์ หรือ ad-hoc cell ก็ต้องเป็นตัวเดียวกันนี้

#### 4.2 Mandatory construction order

ลำดับต่อไปนี้เป็น **normative** · การสลับลำดับถือเป็น integrity incident ตามข้อ 1.6 แม้ผลลัพธ์
จะดูเหมือนเดิม:

| ขั้น | การกระทำ | ข้อบังคับ |
|---:|---|---|
| 1 | โหลด bar ของ $(s,t)$ จาก I1/I2 | ห้ามโหลดข้ามวันในขั้นนี้ |
| 2 | คำนวณ $\operatorname{session\_close}(t)$ จาก bar ที่ `session` ∈ {`morning`, `afternoon`} | ห้ามใช้ `closing_label` หรือ `intermission` |
| 3 | คำนวณ $c_t=\min(15{:}59{:}00,\ \operatorname{session\_close}(t)-10\text{ นาที})$ | ตาม Prediction Spec ข้อ 3.1 |
| 4 | **ลบ (drop) แถวที่ `bar_end > c_t` ออกจาก DataFrame** | destructive เท่านั้น |
| 5 | availability gate ตามข้อ 4.3 | |
| 6 | หา $\tau^*$ และ $L_{s,t}$ ตามข้อ 4.4 | |
| 7 | คำนวณ feature ตามข้อ 5 | เห็นได้เฉพาะสิ่งที่รอดขั้น 4–5 |
| 8 | join label $P_{s,t}$ จาก I3 | ขั้นสุดท้ายเท่านั้น |

**ขั้น 4 ต้องเป็นการลบจริง ไม่ใช่ mask, ไม่ใช่ `where`, ไม่ใช่คอลัมน์ boolean** — เพราะขั้น 5–8
ต้องไม่มีทางเข้าถึงแท่งหลัง cutoff ได้เลยแม้โดยอุบัติเหตุ · แท่ง `closing_label` (2,269 แถว/symbol)
คือ official close ตัวจริง (ตรงกับ label 100.0% ในยุค SETSMART) จึงเป็นเฉลยที่นั่งอยู่ห่างจาก
$L_{s,t}$ เพียงไม่กี่แถวในไฟล์เดียวกัน · การ mask แทนการ drop ทำให้ `groupby().last()`,
`shift()`, `rolling()` หรือการ merge ที่เขียนพลาดเพียงบรรทัดเดียวดึงเฉลยกลับมาได้

การกรองในขั้น 4 ต้องใช้คอลัมน์ `bar_end` เท่านั้น · `timestamp` เป็น bar-open (แท่ง `15:50` มี
`bar_end = 16:00`) การกรองด้วย `timestamp <= 16:00` จึงปล่อยเฉลยผ่าน · schema มี `bar_end` เป็น
คอลัมน์จริงอยู่แล้ว **ห้ามคำนวณ `bar_end` ขึ้นใหม่จาก `timestamp + 10m`**

#### 4.3 Bar availability

bar ใช้ได้ก็ต่อเมื่อผ่านครบทุกข้อ:

| # | เงื่อนไข | หมายเหตุ |
|---:|---|---|
| A1 | `bar_end <= c_t` | ข้อ 4.2 ขั้น 4 |
| A2 | `timestamp` อยู่บน grid `HH:00/10/20/30/40/50` | ตรวจแล้วว่าไฟล์เป็นไปตามนี้ทั้งหมด |
| A3 | OHLC invariant: `low <= min(open, close)` และ `max(open, close) <= high` | fail = integrity incident ไม่ใช่การ drop เงียบ ๆ |
| A4 | `session` ≠ `closing_label` | ป้องกันซ้ำชั้นที่สองหลัง A1 |

**`is_complete` ใช้เป็น gate ไม่ได้** — ตรวจแล้วมีค่า `true` ทั้ง 69,962 แถว (KBANK) จึงไม่เคย
คัดอะไรออกเลย · เก็บไว้เป็น provenance ได้ แต่ห้ามนับว่าเป็นชั้นป้องกัน · เช่นเดียวกับ
`is_set_trading_window` (`true` ทั้งหมด) และ `retrieved_at` ซึ่งเป็น build timestamp

**แท่ง `volume = 0` ถือว่าใช้ได้** — ราคาไม่ขยับไม่ใช่ข้อมูลเสีย และการตัดออกจะสร้าง survivorship
ที่เอนเข้าหาวันที่ตลาดคึกคัก · ต้องเก็บ `zero_volume_bars` ต่อแถวเป็น diagnostic

**Session taxonomy:** ไฟล์มี 4 ค่า ไม่ใช่ 3 ตามที่ Prediction Specification สมมติไว้

| `session` | จำนวน (KBANK) | `bar_end` ที่พบ | สถานะในข้อ 4 |
|---|---:|---|---|
| `morning` | 36,423 | ช่วงเช้า | ใช้ได้ · เข้าสูตร $\operatorname{session\_close}$ |
| `afternoon` | 30,686 | ช่วงบ่าย | ใช้ได้ · เข้าสูตร $\operatorname{session\_close}$ |
| `intermission` | 584 | **`14:00` เท่านั้น** | ใช้ได้เป็น feature input · ไม่เข้าสูตร $\operatorname{session\_close}$ (ข้อ 4.11) |
| `closing_label` | 2,269 | หลัง cutoff | **เฉลย — ห้ามแตะ** |

`intermission` ไม่ใช่ช่วงพักกลางวันตามชื่อ · ทุกแถวมี `bar_end = 14:00` ซึ่งคือแท่งที่คลุม
T2 random open (`13:55–14:00`) จึงเป็นข้อมูลการซื้อขายจริงที่อยู่ก่อน cutoff

#### 4.4 Forecast origin

$$
\tau^*_{s,t}=\arg\max_{\tau}\{\tau : \text{bar } x_{s,\tau} \text{ ผ่าน A1–A4}\},
\qquad L_{s,t}=\operatorname{close}(x_{s,\tau^*_{s,t}})
$$

วันปกติได้แท่ง `timestamp = 15:40` / `bar_end = 15:50` · **ห้าม hard-code เวลาใด ๆ**

**Lag cap:** ถ้าแท่งล่าสุดหาย ให้ถอยหลังทีละแท่ง **ได้ไม่เกิน 6 แท่ง (60 นาที)** วัดจากแท่ง
สุดท้ายที่ควรมีก่อน $c_t$ · เกินจากนั้นให้ตกไป fallback ชั้น 3 ในข้อ 4.5 · เพดานนี้จำเป็นเพราะ
ถ้าไม่มี วันที่ข้อมูลพังหนักจะได้ forecast origin จากช่วงเช้า ทำให้ horizon จริงกลายเป็นหลาย
ชั่วโมงแทนที่จะเป็น 45–50 นาที แล้ว RMSE ของวันนั้นจะดูแย่โดยไม่มีใครรู้สาเหตุ

ทุกแถวต้องบันทึก `L_lag_bars` (0 = แท่งปกติ) และ `L_bar_end` · ข้อ 8 ต้องรายงาน slice ของ
`L_lag_bars > 0` แยกเสมอ

#### 4.5 Completeness gate and fallback ladder

**เกณฑ์ต่อ feature (หลัก):** feature ตัวใดที่ input ไม่ครบให้เป็น `NaN` และปล่อยให้ model family
จัดการตามที่ประกาศในข้อ 5 · **ห้ามเดาค่า ห้าม forward-fill**

**Circuit breaker ต่อแถว:** ถ้าจำนวน bar ที่ผ่าน A1–A4 น้อยกว่าเกณฑ์ ให้ทั้งแถวตกไป fallback
ชั้น 2 โดยไม่ต้องพยายามคำนวณ feature

$$
\text{bars}_{s,t} < \lceil 0.8 \times \text{expected}(t) \rceil \;\Rightarrow\; \texttt{FALLBACK\_RW}
$$

$\text{expected}(t)$ นิยามตาม regime เพราะ **grid ไม่เคยเต็ม** — จำนวนแท่งจริงก่อน cutoff มี mode
ที่ 25 (regime A) และ 28 (regime B) ไม่ใช่ 32 ตามทฤษฎี การตั้งเกณฑ์เทียบ 32 จะทำให้ fail ทุกวัน:

| Regime | ช่วง | modal bars ก่อน cutoff | เกณฑ์ 80% | วันที่ fail (ต่อ symbol) |
|---|---|---:|---:|---|
| A | ก่อน `2024-03-25` | 25 | **20** | 1 — `2022-04-18` |
| B | ตั้งแต่ `2024-03-25` | 28 | **23** | 1 — `2025-03-28` |

สำหรับวัน `SHORT_SESSION` ($c_t$ ถูกเลื่อน) $\text{expected}(t)$ ต้องคำนวณจากจำนวนแท่งบน grid
ที่ควรมีถึง $c_t$ ของวันนั้น **ไม่ใช่ modal count ของ regime** มิฉะนั้นทุกวันที่ตลาดปิดเร็วจะ
trigger circuit breaker โดยอัตโนมัติ (`2025-03-28` ในตารางเป็นวัน short session จริง จึงถูก
จัดการโดยกิ่งนี้ ไม่ใช่โดย modal threshold)

modal count และเกณฑ์ต้องบันทึกใน split/run manifest ไม่ใช่ hardcode ในโค้ด

**Fallback ladder** (ตาม Prediction Specification ข้อ 6):

| ชั้น | เงื่อนไข | prediction | flag |
|---:|---|---|---|
| 1 | ผ่าน completeness gate | model | — |
| 2 | ไม่ผ่าน gate แต่มี $L_{s,t}$ | $\widehat P_{s,t}=L_{s,t}$ | `FALLBACK_RW` |
| 3 | ไม่มี $L_{s,t}$ ที่อยู่ในเพดาน lag แต่มี $P_{s,t-1}$ | $\widehat P_{s,t}=P_{s,t-1}$ | `FALLBACK_PREVCLOSE` |
| 4 | ไม่มี official close | ไม่สร้างแถว (E1 ข้อ 3.6) | — |

fallback rate ต่อ split ต้องรายงานทุกครั้งตามข้อ 8 · fallback ที่ทำงานบ่อยผิดปกติเป็นสัญญาณ
data problem ไม่ใช่ผลลัพธ์ที่ยอมรับได้เงียบ ๆ

#### 4.6 Target and numeric precision

**Target ที่ตรึงแล้ว — arithmetic gap เท่านั้น:**

$$
y_{s,t}=P_{s,t}-L_{s,t}\ (\text{บาท}),
\qquad
\widehat P^{raw}_{s,t}=L_{s,t}+\widehat y_{s,t},
\qquad
\widehat P_{s,t}=\operatorname{round}_2\!\left(\widehat P^{raw}_{s,t}\right)
$$

ทางเลือก (ข) ของ Prediction Specification ข้อ 4.1 (เรียนบน log return $g$ พร้อม sample weight
$L^2$) **ถูกยกเลิกถาวร** — freeze gate ข้อ 1.5 ห้ามมีกฎที่เหลือหลายทางเลือก · เหตุผลที่เลือก (ก):
loss ตรงกับ RMSE บนราคาพอดี ไม่มี implicit $1/L^2$ weighting ที่จะให้น้ำหนักยุคราคาต่ำเกินจริง
ราว 5.8 เท่า และไม่มี Jensen bias จาก $\exp(\cdot)$ · ต้องแก้ Prediction Specification ให้เหลือ
ทางเลือกเดียวเป็น clarification ตามข้อ 1.6

ทุก baseline ในข้อ 7 ต้องใช้ target และการแปลงกลับชุดเดียวกันนี้ · **ห้ามเปรียบเทียบข้าม
target parameterization**

**Precision:** คอลัมน์ราคาใน I1–I3 เป็น `decimal128(38, 15)` ไม่ใช่ float

- $L_{s,t}$, $P_{s,t}$ และ $y_{s,t}$ คำนวณด้วย `Decimal` ตลอด แปลงเป็น `float64` เฉพาะตอนป้อน
  โมเดลและตอนคำนวณ metric — เพื่อให้ target ตรงระดับสตางค์โดยไม่มี binary rounding สะสม
- feature อื่นแปลงเป็น `float64` ได้ตั้งแต่ต้น
- $\widehat P^{snap}$ (tick grid) ยังคงคำนวณเก็บเป็น diagnostic ตาม Prediction Spec ข้อ 5
  แต่ราคาที่ส่งคือ raw ปัด 2 ตำแหน่ง **ไม่ snap**
- **ห้าม clip prediction** ด้วยขอบใด ๆ (ceiling/floor/percentile) การซ่อน error ไม่ใช่การแก้โมเดล

#### 4.7 Missing data and outliers

**ห้าม forward-fill ทุกกรณี** ไม่ว่าจะภายในวันเดียวกันหรือข้ามวัน · แท่งที่ขาดกลาง session ให้
feature ที่ต้องใช้แท่งนั้นเป็น `NaN` ตามข้อ 4.5 · เหตุผล: ราคาที่ fill แล้วแยกจากราคาจริงไม่ออก
ใน audit ภายหลัง และทำให้ volatility feature ต่ำกว่าความจริงอย่างเป็นระบบพอดีในวันที่ข้อมูลแย่

**Outlier: ไม่แก้ค่าใด ๆ** — ไม่ winsorize, ไม่ clip, ไม่ trim ทั้งฝั่ง feature และ target ·
ราคาติด ceiling/floor และวัน gap ใหญ่คือเหตุการณ์จริงที่โมเดลต้องเจอใน blind deployment ·
สิ่งที่ทำได้คือ **flag + รายงาน slice** เท่านั้น · **target ห้ามแตะเด็ดขาดในทุกกรณี**

#### 4.8 Learned transforms and fit scope

**อนุญาตเฉพาะสองอย่าง:**

| Transform | เงื่อนไข |
|---|---|
| Standardization (mean/std) | fit จาก train เท่านั้น · บันทึกพารามิเตอร์ต่อ fold |
| Constant imputation | ค่าคงที่ที่ประกาศล่วงหน้าในข้อ 5 ต่อ feature · ห้าม fit จากข้อมูล |

**ห้าม:** PCA, quantile/power transform, target encoding, imputation ที่เป็นโมเดล, feature
selection ที่ดูค่า target, resampling ใด ๆ · ทั้งหมดนี้ตีความยากและเปิดช่องให้ข้อมูล validation
รั่วเข้ามาผ่าน statistic ที่ fit ข้ามขอบเขต

**Fit scope:** ทุก learned transform fit จาก **train partition ของ fold นั้น ๆ เท่านั้น** และ
refit ใหม่ทุก fold · **ห้าม fit ครั้งเดียวจาก `S1` ทั้งก้อนแล้วใช้ซ้ำ** · สำหรับ Model A ยุค
Silver (`S0`) นับเป็นส่วนหนึ่งของ train set จริง จึงเข้าไปใน fit ด้วย — สำหรับ Model B ไม่เข้า
นี่เป็นความต่างที่ตั้งใจและต้องบันทึกใน manifest ของแต่ละ fold

ข้อ 10 ต้องมี fit-scope audit ที่ตรวจว่าไม่มี transform ใดเห็นแถวนอก train partition ของ fold

#### 4.9 Training population vs evaluation population

สองอย่างนี้ **ไม่เท่ากันโดยตั้งใจ**:

| | Training | Evaluation |
|---|---|---|
| แถวชั้น 1 (model) | เข้า | เข้า |
| แถวชั้น 2 `FALLBACK_RW` | **ตัดออก** | เข้า |
| แถวชั้น 3 `FALLBACK_PREVCLOSE` | **ตัดออก** | เข้า |
| แถว `XD_UNKNOWN` | เข้า (overnight feature เป็น `NaN`) | เข้า |
| แถว `SHORT_SESSION` | เข้า | เข้า |

เหตุผล: แถว fallback มี feature ไม่สมบูรณ์ การเอาไปสอนโมเดลคือการสอนจากข้อมูลที่พัง แต่การตัด
ออกจาก evaluation คือการซ่อนความล้มเหลวเชิงปฏิบัติการ · กฎแม่ของ Prediction Specification ข้อ 6
ที่ว่า *ทุก observation ที่มี official close อยู่ใน main evaluation population เสมอ* ยังคงอยู่ครบ

จำนวนแถวที่ต่างกันระหว่างสอง population ต้องรายงานทุก fold · ถ้าสัดส่วน fallback ใน validation
สูงกว่าใน train อย่างมีนัย ต้องรายงานเป็น distribution shift ไม่ใช่ปล่อยผ่าน

#### 4.10 Determinism

- builder เขียน sample table ออกเป็น Parquet พร้อม SHA-256 ของตัวเอง
- รัน builder สองครั้งบน input เดียวกันต้องได้ **hash เดียวกันทุก bit** · ไม่เท่ากัน = หยุด ไม่ใช่เตือน
- hash ของ sample table, hash ของ I1–I5 และ hash ของ split registry เข้า run manifest ทุก run
- hash ที่เปลี่ยนโดยไม่มีรายการใน change log = integrity incident ตามข้อ 1.6
- ห้ามให้ builder อ่าน environment variable, เวลาปัจจุบัน, หรือ random source ใด ๆ

#### 4.11 Closed decisions

**`intermission` bar (`bar_end = 14:00`, 584 แถว/symbol)** — owner ตัดสิน `2026-09-01`:
**ใช้เป็น feature input ได้** เพราะเป็นแท่งการซื้อขายจริงที่คลุม T2 random open และอยู่ก่อน
cutoff เสมอ · แต่ **ไม่นับเข้าสูตร $\operatorname{session\_close}(t)$** เพื่อไม่ให้ dynamic
cutoff เพี้ยนในวันที่ afternoon bar หายไปหมด · ทางเลือกที่ถูกปฏิเสธคือการตัดทิ้งทั้งหมดเพื่อ
ความสม่ำเสมอของ session taxonomy ซึ่งเสียข้อมูลโดยไม่มีเหตุผลด้าน leakage รองรับ

ก่อนเปลี่ยนข้อ 4 เป็น `เสร็จแล้ว` ยังต้อง (1) ปิด Claude Opus Max review และ (2) อนุมัติ
clarification ที่ตัดทางเลือก (ข) ของ Prediction Specification ข้อ 4.1 ออก

### 5. Feature Registry & Feature Budget

> **สถานะ: `ยังไม่เสร็จ`** — draft ตรึง feature ทุกตัว (สูตร, lookback, กลไก, information edge),
> feature set, budget, imputation constant, กฎเหล็กเรื่อง leak (ข้อ 5.2), ตารางสรุป feature
> ทั้งหมด (ข้อ 5.5) และ ban list แล้ว · **มี blocking dependency ข้อ 5.14 — peer input ยังไม่อยู่
> ใน register ข้อ 3.1** · รอ owner decision + Claude Opus Max review

ข้อ 4 ตอบว่า *ค่าในแถวถูกสร้างอย่างไรโดยไม่เห็นอนาคต* · ข้อ 5 ตอบว่า *ค่าไหนบ้างที่ถูกสร้าง* ·
หัวข้อนี้เป็นเจ้าของ feature ID, สูตร, lookback, ค่า $W$ ของข้อ 3.5, imputation constant ของข้อ 4.8
และ ban list · **feature ที่ไม่อยู่ในหัวข้อนี้ห้ามเข้าโมเดลทุกกรณี** — การเพิ่มหลัง freeze เป็น
scientific change ตามข้อ 1.6

#### 5.1 Symbol dictionary

ทุกสูตรในหัวข้อนี้อ้างสัญลักษณ์ชุดเดียวนี้เท่านั้น · code column ใช้ NumPy convention
(`x[-1]` = ตัวสุดท้าย) และเป็น **normative pseudocode** ไม่ใช่ implementation

| สัญลักษณ์ | นิยาม | ที่มา |
|---|---|---|
| $B_t$ | เซตของ bar วัน $t$ ที่ผ่าน A1–A4 เรียงตาม `bar_end` · `intermission` รวมอยู่ด้วย | ข้อ 4.3, 4.11 |
| $n_t=\lvert B_t\rvert$ | จำนวน bar ใน $B_t$ · code `n` | ข้อ 4.5 |
| $o_\tau,h_\tau,l_\tau,c_\tau$ | OHLC ของ bar ลำดับ $\tau$ ใน $B_t$ · code `o,h,l,c` | I1/I2 |
| $\tau^*$ | bar สุดท้ายของ $B_t$ · code `c[-1]` | ข้อ 4.4 |
| $L_t=c_{\tau^*}$ | forecast origin | ข้อ 4.4 |
| $r_\tau=\ln(c_\tau/c_{\tau-1})$ | 10m log return ภายในวัน · code `r` (ยาว $n_t-1$) | — |
| $O_t$ | `open` ของ bar แรกใน $B_t$ ที่ `session ∈ {morning, afternoon}` | Pred Spec ข้อ 8.1 |
| $H_d,\Lambda_d$ | $\max_{\tau\in B_d}h_\tau$, $\min_{\tau\in B_d}l_\tau$ · code `H,Lo` | — |
| $P_d$ | official close วัน $d$ · code `P` | I3 |
| $\delta_d$ | dividend/share ที่ขึ้น XD วัน $d$ (0 ถ้าไม่ใช่วัน XD) | I4 |
| $\rho_d$ | adjusted daily log return (ข้อ 5.4) · code `rho` | — |
| $\ell_d=\sum_{u\le d}\rho_u$ | adjusted cumulative log price (origin ใดก็ได้) · code `ell` | — |
| $g_d=\ln(P_d/L_d)$ | closing gap ที่เกิดขึ้นจริงของวัน $d$ · code `g` | — |
| $D_t$ | daily frame ที่มี **เฉพาะแถว $d\le t-1$** (ข้อ 5.3) | — |

#### 5.2 กฎเหล็ก — ห้าม leak

> **ห้าม leak ทุกกรณี ไม่มีข้อยกเว้น ไม่มีดุลพินิจ** · feature ทุกตัวในหัวข้อนี้ต้องคำนวณได้จริง
> ณ เวลา $c_t$ ด้วยข้อมูลที่มาถึงแล้วเท่านั้น · ถ้าคำนวณ ณ $c_t$ ไม่ได้ **มันไม่ใช่ feature**

กฎ L1–L7 เป็น **normative** และมีศักดิ์เหนือทุกข้อย่อยในหัวข้อ 5 · การละเมิดข้อใดข้อหนึ่งทำให้ run
เป็น `INVALID` ตามข้อ 2.9 — **ไม่ใช่ warning, ไม่ใช่ข้อสังเกต, และไม่นับเป็นหลักฐานสนับสนุนหรือหักล้าง
hypothesis ใด** · ผลที่ได้จาก run ที่ leak ต้องถูกทิ้งทั้งหมด ไม่ใช่แก้แล้วเก็บตัวเลขเดิมไว้

| ID | กฎ | เหตุผล |
|---|---|---|
| **L1** | ไม่มีค่าใดในแถว $(s,t)$ ที่ขึ้นกับข้อมูลซึ่งมี timestamp $>c_t$ — รวมถึง bar ของ symbol เป้าหมาย, bar ของ peer, ราคาของวันหลัง $t$ และ metadata ที่สร้างหลัง $c_t$ | นิยามของ point-in-time · ข้อ 4.2 |
| **L2** | $P_{s,t}$ และ $g_t=\ln(P_{s,t}/L_{s,t})$ **ห้ามเข้า feature matrix ทุกรูปแบบ** — ทั้ง level, lag 0, rolling ที่หน้าต่างคลุมวัน $t$, interaction, ratio, encoding และ statistic ใด ๆ ที่คำนวณจากมัน | มันคือเฉลย |
| **L3** | ก่อนทำ `rolling`/`shift`/`expanding`/aggregate บนอนุกรม daily ต้อง **materialize $D_t$ ที่ไม่มีแถววัน $t$ อยู่จริง** · **ห้าม mask, ห้าม `where`, ห้ามพึ่ง `shift(1)` บนตารางที่ยังมีแถววัน $t$** | ข้อ 4.2 ขั้น 4 · drop เท่านั้น ไม่ใช่ mask |
| **L4** | rolling/expanding ทุกตัวต้อง **trailing และปิดที่ $\tau^*$ หรือ $t-1$** · ห้าม `center=True`, ห้าม two-sided/symmetric filter, ห้าม `bfill`, ห้าม `interpolate`, ห้าม full-series transform แล้วค่อยตัดท้าย | centered window อ่านอนาคตโดยนิยาม · ข้อ 2.6 |
| **L5** | learned statistic ทุกตัว — mean/std ของ standardization, $\hat\beta$ ของ `f2_*`, PCA ของ `H-M2` — fit จาก **train partition ของ fold นั้นเท่านั้น** และ refit ใหม่ทุก fold | ข้อ 4.8 |
| **L6** | peer ต้องกรองด้วย $c_t$ **ของ symbol เป้าหมาย** · ห้ามใช้ $\operatorname{session\_close}$ หรือ cutoff ของ peer เอง | peer อาจมี bar ที่ปิดหลัง $c_t$ ของแถวนี้ |
| **L7** | ห้ามใช้ statistic ที่คำนวณข้าม split — global mean/std, global min/max, quantile ของทั้ง dataset, target encoding, feature selection ที่ดู target | ข้อมูล validation ไหลย้อนเข้า train ผ่านค่าคงที่ |

**ข้อบังคับเชิงกลไก (ไม่ใช่แค่ข้อความ):** builder ต้อง emit `feature_edge_ts` **ต่อ feature ต่อแถว**
= timestamp สูงสุดของ input ที่ feature ตัวนั้นใช้จริง แล้ว **assert `feature_edge_ts` $\le c_t$ ทุก
feature ทุกแถว ก่อนเขียน sample table** · assertion ล้ม = **หยุด** ไม่ใช่เตือน ไม่ใช่ drop เงียบ ๆ ·
คอลัมน์ `Edge` ในตารางข้อ 5.6–5.10 คือค่าที่ assertion นี้ต้องยืนยันได้

**อุบัติเหตุที่ทำให้ RMSE $\approx0$ — เฉพาะที่เกิดในขั้น feature** (ต่อจากรายการของ Pred Spec ข้อ 3):

| รูปแบบ | เกิดอะไรขึ้น |
|---|---|
| `df.groupby('trade_date').last()` | ได้แท่ง `closing_label` (`16:30`) ซึ่งเท่ากับ official close 100.0% |
| `df.rolling(22).mean()` บน daily frame ที่ยังมีแถววัน $t$ | pandas นับแถวปัจจุบันเข้า window เป็น default → $P_{s,t}$ เข้าสูตรทันที |
| `df['P'].shift(1)` แล้ว rolling ต่อ โดยไม่ได้ drop แถววัน $t$ ก่อน | `shift` ที่หายไปหนึ่งบรรทัดในการแก้ครั้งถัดไปทำให้เฉลยกลับเข้ามาโดยไม่มีใครเห็น |
| `pywt.wavedec(x_full, ...)` แล้วค่อยตัดสัมประสิทธิ์ท้าย | coefficient ใกล้ขอบพึ่ง sample ที่อยู่หลัง $\tau^*$ |
| merge peer ด้วย `trade_date` อย่างเดียว | ได้ bar ของ peer ที่ปิดหลัง $c_t$ เข้ามาโดยไม่มีสัญญาณเตือน |
| `StandardScaler().fit(X_all)` ก่อนแบ่ง fold | สถิติของ validation ไหลเข้า train (L5, L7) |

ข้อ 10 ต้องมี deterministic gate ที่ตรวจ L1–L7 ทุกข้อ โดยอย่างน้อยต้องครอบคลุม: assertion
`feature_edge_ts` $\le c_t$, การตรวจว่า $g_t$/$P_{s,t}$ ไม่ปรากฏใน feature matrix ของทุก fold,
FULL-vs-TRUNCATED invariance ของทั้ง `F1`–`F3` และ fit-scope audit ของ `f2_beta_60d` และ scaler

#### 5.3 Two causal series and the destructive-drop rule

feature ทุกตัวสร้างจาก **สองอนุกรมนี้เท่านั้น** · lookback ของอนุกรมแรกนับเป็น *bar* ของอนุกรมที่สอง
นับเป็น *วันทำการ* ห้ามปนหน่วย

| อนุกรม | สมาชิก | หน่วย lookback | ขอบข้อมูล |
|---|---|---|---|
| **Intraday** $B_t$ | bar ของ **วัน $t$ เท่านั้น** ที่ `bar_end` $\le c_t$ | bar (10 นาที) | `bar_end`$(\tau^*_{s,t})$ |
| **Daily** $D_t$ | หนึ่งแถวต่อวันทำการ $d\le t-1$ | วันทำการ | $P_{s,t-1}$ |

**bar ของวันก่อนหน้าที่มี `bar_end` $>c_d$ ถูกตัดถาวร ไม่เข้าอนุกรมใด** — แม้จะพ้นเวลามานานแล้วและ
ไม่ใช่ `closing_label` ก็ตาม · เหตุผล: ทำให้ทุกวันบริจาค bar ตามกฎเดียวกัน และทำให้ FULL-vs-TRUNCATED
invariance gate G3 (Pred Spec ข้อ 7.1) ผ่านได้โดยไม่มี branch พิเศษ · ราคาคือ **ต้นทุนที่ยอมรับ**
ประมาณ 3–4 bar/วัน

**Destructive-drop rule ของ daily frame (บังคับ):** ก่อนทำ `rolling`, `shift`, `expanding` หรือ
aggregate ใด ๆ บนอนุกรม daily ต้อง **materialize $D_t$ เป็นตารางที่ไม่มีแถวของวัน $t$อยู่จริง** ·
**ห้าม mask, ห้าม `where`, ห้าม `shift(1)` บนตารางที่ยังมีแถววัน $t$** · เหตุผลเดียวกับข้อ 4.2 ขั้น 4:
$P_{s,t}$ คือเฉลย และ `shift` ที่เขียนพลาดหนึ่งบรรทัดทำให้ RMSE $\approx 0$ · ค่าของวัน $t$ ที่เข้าสูตร
daily ได้มีเพียง $L_{s,t}$ และ $\ell_{s,t}$ ซึ่งส่งเข้ามาเป็น scalar แยกต่างหาก

#### 5.4 Corporate-action adjustment at feature level

ข้อ 3.3 ข้อ 6 ห้ามแก้ราคาใน I1–I3 · การปรับ XD จึงทำที่ระดับ feature ด้วย **total-return
convention** มาตรฐาน (เติมเงินปันผลกลับในวันที่ขึ้น XD):

$$
\rho_d=\ln\!\left(\frac{P_d+\delta_d}{P_{d-1}}\right)\ (d\le t-1),
\qquad
\rho_t=\ln\!\left(\frac{L_t+\delta_t}{P_{t-1}}\right)
$$

- $\delta_d=0$ เมื่อไม่ใช่วัน XD · ค่า $\delta$ ทุกตัวเป็น `AMOUNT_UNVERIFIED` (ข้อ 3.3 ข้อ 3)
- **Fail-closed:** วันที่ `XD_UNKNOWN = TRUE` ให้ $\rho_d=$ `NaN` และ feature ทุกตัวที่ window คลุมวันนั้น
  เป็น `NaN` ตามข้อ 3.3 ข้อ 4 · แถวที่โดนกระทบตั้ง `f0c_ca_window_open = 1`
- **จำนวนวันที่โดน `XD_UNKNOWN` ยังไม่ถูกวัด** — ต้องวัดและบันทึกใน split registry ก่อน freeze ·
  เช่นเดียวกับจำนวนวันของ `S4` ในข้อ 3.8 กฎถูกตรึงครบแล้ว จึงไม่ใช่ `TBD` ที่ขวาง gate ข้อ 1.5
- **Peer (F2) ไม่มี CA ledger** — I4 ครอบคลุมเฉพาะ ADVANC/KBANK · peer return จึง **ไม่ถูกปรับ XD**
  เป็น known limitation ที่ต้องประกาศ · ข้อ 10 ต้องมี diagnostic ที่ flag overnight peer return
  ขนาด $\lvert\cdot\rvert>3\%$ เป็น proxy ของวัน peer-XD และข้อ 8 ต้องรายงานจำนวน

---

#### 5.5 สรุป feature ทั้งหมด — อ่านครั้งเดียวจบ

ตารางนี้เป็น **สรุปเพื่อทำความเข้าใจ** · นิยามที่ผูกมัดอยู่ในข้อ 5.6–5.10 เท่านั้น หากขัดกันให้ยึด
ตารางรายละเอียด · `⚠` = feature ที่สร้างจากค่าในอดีตของ target เอง ต้องผ่าน gate L2 ของข้อ 5.2

| # | ID | หมวด | ทำอะไร — อธิบายง่าย ๆ | ย้อนหลัง |
|---:|---|---|---|---|
| 1 | `f0_ret_prev_open` | F0 | ราคาเปิดวันนี้ต่างจากราคาปิดเมื่อวานกี่ % (เติมปันผลกลับแล้ว) | ข้ามคืน |
| 2 | `f0_ret_open_L` | F0 | ตั้งแต่เปิดตลาดถึงตอนนี้ ราคาขึ้นหรือลงกี่ % | ทั้งวัน |
| 3 | `f0_ret_30m` | F0 | 30 นาทีล่าสุด ราคาขึ้นหรือลงกี่ % | 3 แท่ง |
| 4 | `f0_range_intraday` | F0 | วันนี้ราคาแกว่งกว้างแค่ไหน (สูงสุด − ต่ำสุด) | ทั้งวัน |
| 5 | `f0_rv_intraday` | F0 | ความผันผวนเฉลี่ยต่อแท่งของวันนี้ | ทั้งวัน |
| 6 | `f0c_dow_sin` | F0C | วันนี้เป็นวันอะไรในสัปดาห์ (เข้ารหัสเป็นวงกลม ไม่มีขอบเทียมระหว่างศุกร์–จันทร์) | 0 |
| 7 | `f0c_dow_cos` | F0C | คู่กับ `dow_sin` ให้ระบุวันได้ครบโดยไม่กระโดด | 0 |
| 8 | `f0c_n_bars` | F0C | ณ cutoff มีแท่งข้อมูลกี่แท่ง — ครบหรือขาด | 0 |
| 9 | `f0c_L_lag_bars` | F0C | ราคาฐานที่ใช้เก่ากว่าปกติกี่แท่ง (0 = ปกติ) | ≤ 6 แท่ง |
| 10 | `f0c_is_xd` | F0C | วันนี้ขึ้นเครื่องหมาย XD หรือไม่ | 0 |
| 11 | `f0c_ca_window_open` | F0C | ใน 61 วันหลังมีวัน XD ที่ไม่รู้เงินปันผลไหม — ถ้ามี feature รายวันถูก impute | 61 วัน |
| 12 | `f1_ret_1b` | F1 | 10 นาทีล่าสุดขึ้นหรือลง — ช่วงสั้นแบบนี้มักเด้งกลับทางตรงข้าม | 1 แท่ง |
| 13 | `f1_ret_6b` | F1 | 1 ชั่วโมงล่าสุดขึ้นหรือลงกี่ % | 6 แท่ง |
| 14 | `f1_ret_12b` | F1 | 2 ชั่วโมงล่าสุดขึ้นหรือลงกี่ % | 12 แท่ง |
| 15 | `f1_slope_12b` | F1 | 2 ชั่วโมงล่าสุด ราคาไต่ขึ้นหรือลงเร็วแค่ไหนต่อแท่ง | 12 แท่ง |
| 16 | `f1_trend_r2_12b` | F1 | เทรนด์นั้นเป็นเส้นตรงสวย ๆ หรือแค่ noise (0–1) | 12 แท่ง |
| 17 | `f1_loc_day` | F1 | ตอนนี้ราคาอยู่ตรงไหนของช่วงวันนี้ (0 = ต่ำสุด, 1 = สูงสุด) | ทั้งวัน |
| 18 | `f1_z_12b` | F1 | ราคาตอนนี้ห่างจากค่าเฉลี่ย 2 ชั่วโมงกี่ SD | 12 แท่ง |
| 19 | `f1_rv_6b` | F1 | ความผันผวนของ 1 ชั่วโมงล่าสุด | 6 แท่ง |
| 20 | `f1_rv_ratio` | F1 | ความผันผวนกำลังเร่งหรือคลายลง (ชั่วโมงล่าสุด ÷ ทั้งวัน) | 6 แท่ง / ทั้งวัน |
| 21 | `f1_dret_5d` | F1 | 1 สัปดาห์ที่ผ่านมา หุ้นขึ้นหรือลงกี่ % | 5 วัน |
| 22 | `f1_dret_22d` | F1 | 1 เดือนที่ผ่านมา หุ้นขึ้นหรือลงกี่ % | 22 วัน |
| 23 | `f1_dret_60d` | F1 | 1 ไตรมาสที่ผ่านมา หุ้นขึ้นหรือลงกี่ % | 60 วัน |
| 24 | `f1_dvol_5d` | F1 | ความผันผวนรายวันของสัปดาห์ล่าสุด | 5 วัน |
| 25 | `f1_dvol_22d` | F1 | ความผันผวนรายวันของเดือนล่าสุด | 22 วัน |
| 26 | `f1_dvol_ratio` | F1 | ตลาดกำลังตึงขึ้นหรือคลายลง (สัปดาห์ ÷ เดือน) | 22 วัน |
| 27 | `f1_dloc_22d` | F1 | ราคาอยู่ตรงไหนของช่วง 1 เดือน (0 = ต่ำสุด, 1 = สูงสุด) | 22 วัน |
| 28 | `f1_parkinson_5d` | F1 | ความผันผวน 5 วันที่วัดจากช่วงสูง–ต่ำ แม่นกว่าใช้ราคาปิดอย่างเดียว | 5 วัน |
| 29 | `f1_dhl_1d` | F1 | เมื่อวานราคาแกว่งกว้างแค่ไหน | 1 วัน |
| 30 | `f1_gap_lag1` | F1 ⚠ | **เมื่อวาน** ราคาปิดจริงต่างจากราคาฐานกี่ % — คือคำตอบของเมื่อวาน | 1 วัน |
| 31 | `f1_gap_ma5` | F1 ⚠ | 5 วันหลัง gap เอนไปทางบวกหรือลบโดยเฉลี่ย | 5 วัน |
| 32 | `f1_gap_sd22` | F1 ⚠ | gap เหวี่ยงกว้างแค่ไหนใน 1 เดือน — บอกสเกลของสิ่งที่ต้องทำนาย | 22 วัน |
| 33 | `f2_peer_ret_intraday` | F2 | วันนี้ `BBL`+`KTB` ขึ้นลงเฉลี่ยกี่ % | ทั้งวัน |
| 34 | `f2_peer_dret_5d` | F2 | สัปดาห์นี้กลุ่มแบงก์ขึ้นลงกี่ % | 5 วัน |
| 35 | `f2_peer_dret_22d` | F2 | เดือนนี้กลุ่มแบงก์ขึ้นลงกี่ % | 22 วัน |
| 36 | `f2_rel_ret_intraday` | F2 | วันนี้ `KBANK` ชนะหรือแพ้กลุ่มแบงก์กี่ % | ทั้งวัน |
| 37 | `f2_peer_disp` | F2 | `BBL` กับ `KTB` ไปคนละทางแค่ไหน — กลุ่มเคลื่อนพร้อมกันหรือไม่ | ทั้งวัน |
| 38 | `f2_beta_60d` | F2 | `KBANK` ขยับตามกลุ่มแบงก์แรงแค่ไหน | 61 วัน |
| 39 | `f2_corr_60d` | F2 | `KBANK` เดินตามกลุ่มแน่นแค่ไหน — บอกว่าเชื่อ `beta` ได้แค่ไหน | 61 วัน |
| 40 | `f2_resid_intraday` | F2 | วันนี้ `KBANK` ขยับ **ด้วยตัวเอง** เท่าไร หลังหักส่วนที่ขยับตามกลุ่ม | ทั้งวัน + beta 61 วัน |
| 41 | `f3_wav_a2_last` | F3 | เทรนด์ที่กรอง noise ออกแล้ว ณ ปลายหน้าต่าง | 16 แท่ง |
| 42 | `f3_wav_a2_slope` | F3 | เทรนด์ที่กรองแล้วนั้นชี้ขึ้นหรือลง | 16 แท่ง |
| 43 | `f3_wav_re_d1` | F3 | การแกว่งกี่ % เป็นความถี่สูงสุด (noise ระยะ ~20 นาที) | 16 แท่ง |
| 44 | `f3_wav_re_d2` | F3 | การแกว่งกี่ % เป็นย่านกลาง (รอบ ~40–80 นาที) | 16 แท่ง |
| 45 | `f3_wav_d1_std` | F3 | path ของราคาหยาบแค่ไหนในย่านความถี่สูงสุด | 16 แท่ง |

**อ่านตารางนี้ยังไง:** `F0`+`F0C` (1–11) คือชุดควบคุมที่อยู่ในทุกโมเดล · `F1` (12–32) ตอบว่า
*ราคาตัวเองบอกอะไรได้บ้าง* · `F2` (33–40) ตอบว่า *กลุ่มแบงก์บอกอะไรเพิ่ม* · `F3` (41–45) ตอบว่า
*การแยกสเกลความถี่บอกอะไรที่ rolling operator จับไม่ได้* — ตรงกับ `H-F1`/`H-F2`/`H-F3` ในข้อ 2.6

---

#### 5.6 F0 — Core control features · cap 5

**บทบาท:** เป็น fixed control $C$ ของ ablation `H-F1` ในข้อ 2.6 และเป็น regressor ของ OLS baseline
ในข้อ 7 · **นิยามต้องตรงกับ Pred Spec ข้อ 8.1 ทุกบิต** ห้ามแก้

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f0_ret_prev_open` | `log((O + div_t) / P[-1])` | $\ln\!\big((O_t+\delta_t)/P_{t-1}\big)$ | ข้ามคืน 1 วัน | ข่าวนอกเวลาทำการถูก reprice ที่ราคาเปิด → วัดแรงกดดันที่ยังไม่คลี่คลาย | $O_t$, $P_{t-1}$ |
| `f0_ret_open_L` | `log(c[-1] / O)` | $\ln(L_t/O_t)$ | ทั้งวันถึง $\tau^*$ | ทิศทางที่ตลาดสะสมมาทั้งวัน — จุดตั้งต้นของ order imbalance ที่จะไหลเข้า ATC | `bar_end`$(\tau^*)$ |
| `f0_ret_30m` | `log(c[-1] / c[-4])` | $\ln(L_t/c_{\tau^*-3})$ | 3 bar | โมเมนตัมสดที่สุดก่อนช่วงบอด — ใกล้ horizon จริงที่สุด | `bar_end`$(\tau^*)$ |
| `f0_range_intraday` | `(h.max() - l.min()) / c[-1]` | $\big(\max_\tau h_\tau-\min_\tau l_\tau\big)/L_t$ | ทั้งวันถึง $\tau^*$ | ระดับความไม่แน่นอนของวัน → สเกลที่คาดหวังของ gap | `bar_end`$(\tau^*)$ |
| `f0_rv_intraday` | `sqrt((r**2).sum()) / sqrt(n)` | $\sqrt{\textstyle\sum_\tau r_\tau^2}\big/\sqrt{n_t}$ | ทั้งวันถึง $\tau^*$ | realized volatility ต่อ bar · หารด้วย $\sqrt{n_t}$ เพื่อเทียบข้าม session regime ได้ | `bar_end`$(\tau^*)$ |

**References:** Andersen, Bollerslev, Diebold & Labys (2003), *Econometrica* 71(2), realized volatility
· Parkinson (1980), *J. Business* 53(1), range-based variance

#### 5.7 F0C — Calendar, session and quality controls · cap 6

**บทบาท:** mandatory control ตามข้อ 2.6 · อยู่ในทุก feature set รวม control set

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f0c_dow_sin` | `sin(2*pi*dow/5)` | $\sin(2\pi\,\mathrm{dow}_t/5)$ | 0 | intraday/weekday seasonality ของ volatility และ closing flow | `trade_date` |
| `f0c_dow_cos` | `cos(2*pi*dow/5)` | $\cos(2\pi\,\mathrm{dow}_t/5)$ | 0 | คู่กับ `dow_sin` ให้ encoding ต่อเนื่องไม่มีขอบเทียม | `trade_date` |
| `f0c_n_bars` | `len(c)` | $n_t$ | 0 | จำนวนแท่งที่ *สังเกตได้จริง ณ cutoff* → proxy ความสมบูรณ์ของข้อมูลวันนั้น | `bar_end`$(\tau^*)$ |
| `f0c_L_lag_bars` | จากข้อ 4.4 | $\tau^{\text{expected}}-\tau^*$ | $\le 6$ bar | origin เก่าแค่ไหน → horizon จริงยาวกว่าปกติเท่าไร | `bar_end`$(\tau^*)$ |
| `f0c_is_xd` | `int(is_xd[t])` | $\mathbb{1}[\text{XD}_t]$ | 0 | วัน XD มี flow และ pricing basis ต่างจากวันปกติ | I4 (ก่อน cutoff) |
| `f0c_ca_window_open` | `int(any(xd_unknown[t-60:t]))` | $\mathbb{1}\big[\exists\,d\in[t-60,t]:\texttt{XD\_UNKNOWN}_d\big]$ | 61 วัน | บอกโมเดลว่า daily feature ในแถวนี้ถูก impute เพราะ CA ไม่ครบ | I4 (ก่อน cutoff) |

**Reference:** Andersen & Bollerslev (1997), *J. Empirical Finance* 4(2–3), intraday periodicity

#### 5.8 F1 — Own-price multi-horizon state (`H-F1`) · cap 21

**บทบาท:** treatment ของ `H-F1` · price/OHLC only ตามข้อ 2.6 · ทั้งสอง symbol

**F1a — Intraday momentum · cap 3**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_ret_1b` | `log(c[-1]/c[-2])` | $r_{\tau^*}$ | 1 bar | bid-ask bounce + short-horizon reversal → คาดหมายทิศตรงข้ามในช่วงบอด | `bar_end`$(\tau^*)$ |
| `f1_ret_6b` | `log(c[-1]/c[-7])` | $\ln(L_t/c_{\tau^*-6})$ | 6 bar (60 นาที) | โมเมนตัมช่วงบ่ายปลาย — แรงซื้อขายที่ยังไม่คลาย | `bar_end`$(\tau^*)$ |
| `f1_ret_12b` | `log(c[-1]/c[-13])` | $\ln(L_t/c_{\tau^*-12})$ | 12 bar (2 ชม.) | โมเมนตัมช่วงกลาง แยกจากสัญญาณ 30 นาทีของ `f0_ret_30m` | `bar_end`$(\tau^*)$ |

**F1b — Intraday trend strength · cap 2** — fit $\ln c_{\tau^*-11+i}=a+bi+\epsilon_i,\ i=0..11$

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_slope_12b` | `polyfit(arange(12), log(c[-12:]), 1)[0]` | $\hat b$ | 12 bar | อัตราการเคลื่อนของราคาต่อ bar → extrapolate ไปยัง close ได้ตรงกว่า return จุดเดียว | `bar_end`$(\tau^*)$ |
| `f1_trend_r2_12b` | `1 - ss_res/ss_tot` | $R^2=1-\dfrac{\sum(\ln c_i-\hat a-\hat b i)^2}{\sum(\ln c_i-\overline{\ln c})^2}$ | 12 bar | เทรนด์นั้น "สะอาด" หรือเป็น noise → gate ว่าควรเชื่อ `slope` แค่ไหน | `bar_end`$(\tau^*)$ |

**F1c — Intraday price location · cap 2**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_loc_day` | `(c[-1]-l.min())/(h.max()-l.min())` | $\dfrac{L_t-\Lambda_t}{H_t-\Lambda_t}$ | ทั้งวันถึง $\tau^*$ | ปิดใกล้ high/low ของวัน → asymmetry ของ order book ที่เหลือเข้า ATC | `bar_end`$(\tau^*)$ |
| `f1_z_12b` | `(c[-1]-c[-12:].mean())/c[-12:].std(ddof=1)` | $\dfrac{L_t-\mu_{12}}{\sigma_{12}}$ | 12 bar | ราคาปัจจุบันยืดจากค่ากลางระยะสั้นกี่ SD → mean-reversion pressure | `bar_end`$(\tau^*)$ |

**F1d — Intraday volatility state · cap 2**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_rv_6b` | `sqrt((r[-6:]**2).sum()/6)` | $\sqrt{\tfrac16\sum_{i=0}^{5}r_{\tau^*-i}^2}$ | 6 bar | ความผันผวนสดก่อนช่วงบอด → สเกลของ gap ที่จะเกิด | `bar_end`$(\tau^*)$ |
| `f1_rv_ratio` | `f1_rv_6b / f0_rv_intraday` | $\sigma_{6}/\sigma_{n_t}$ | 6 bar / ทั้งวัน | ความผันผวนกำลังเร่งหรือคลาย (volatility clustering) → ปรับความกว้างของ error ที่คาด | `bar_end`$(\tau^*)$ |

**F1e — Multi-day momentum · cap 3** — ladder $\{5,22,60\}$ = สัปดาห์/เดือน/ไตรมาส ตาม HAR convention

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_dret_5d` | `rho_t + rho[-4:].sum()` | $\sum_{u=t-4}^{t}\rho_u$ | 5 วัน | short-term reversal ระดับสัปดาห์ | $P_{t-5}$, $L_t$ |
| `f1_dret_22d` | `rho_t + rho[-21:].sum()` | $\sum_{u=t-21}^{t}\rho_u$ | 22 วัน | โมเมนตัมระดับเดือน — สถานะที่ flow ปลายวันมักตามหรือสวน | $P_{t-22}$, $L_t$ |
| `f1_dret_60d` | `rho_t + rho[-59:].sum()` | $\sum_{u=t-59}^{t}\rho_u$ | 60 วัน | เทรนด์ระดับไตรมาส → regime ที่ครอบสัญญาณสั้น | $P_{t-60}$, $L_t$ |

**F1f — Multi-day volatility and location · cap 4** — `dvol` ใช้ $d\le t-1$ เท่านั้น เพราะ $\rho_t$
เป็น partial-day return การผสมเข้าไปทำให้ประมาณค่าความผันผวนต่ำกว่าจริงอย่างเป็นระบบ

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_dvol_5d` | `rho[-5:].std(ddof=1)` | $\mathrm{sd}\{\rho_u\}_{u=t-5}^{t-1}$ | 5 วัน | ระดับความผันผวนล่าสุด | $P_{t-1}$ |
| `f1_dvol_22d` | `rho[-22:].std(ddof=1)` | $\mathrm{sd}\{\rho_u\}_{u=t-22}^{t-1}$ | 22 วัน | ระดับความผันผวนฐาน | $P_{t-1}$ |
| `f1_dvol_ratio` | `f1_dvol_5d / f1_dvol_22d` | $\mathrm{sd}_5/\mathrm{sd}_{22}$ | 22 วัน | HAR-style vol regime — สั้นเทียบยาว บอกว่าอยู่ในช่วงตลาดตึงหรือคลาย | $P_{t-1}$ |
| `f1_dloc_22d` | `(ell_t-ell22.min())/(ell22.max()-ell22.min())` | $\dfrac{\ell_t-\min_{u\in[t-21,t]}\ell_u}{\max_u\ell_u-\min_u\ell_u}$ | 22 วัน | ใกล้ high/low ของเดือน → anchoring effect (52-week-high analogue) | $P_{t-1}$, $L_t$ |

**F1g — Trailing range state · cap 2**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_parkinson_5d` | `sqrt((log(H[-5:]/Lo[-5:])**2).sum()/(4*log(2)*5))` | $\sqrt{\dfrac{1}{4\ln 2}\cdot\dfrac{1}{5}\sum_{u=t-5}^{t-1}\!\Big(\ln\tfrac{H_u}{\Lambda_u}\Big)^{2}}$ | 5 วัน | Parkinson range estimator — efficient กว่า close-to-close ~5 เท่า ที่ n เท่ากัน | `bar_end`$(\tau^*_{t-1})$ |
| `f1_dhl_1d` | `(H[-1]-Lo[-1])/P[-1]` | $(H_{t-1}-\Lambda_{t-1})/P_{t-1}$ | 1 วัน | ช่วงแกว่งของเมื่อวาน → baseline ของสเกลวันนี้ | $P_{t-1}$ |

**F1h — Lagged closing-gap state · cap 3 · ⚠ leakage risk สูงสุดในหัวข้อนี้**

$g_d=\ln(P_d/L_d)$ คือ **target ของวัน $d$ ในรูป relative** · ใช้ได้เฉพาะ $d\le t-1$ · ข้อ 10 ต้องมี
gate ที่ assert ว่าไม่มี $g_t$ เข้าสู่ feature matrix ในทุก fold — ไม่ใช่ soft check

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_gap_lag1` | `g[-1]` | $\ln(P_{t-1}/L_{t-1})$ | 1 วัน | autocorrelation ของ closing gap เอง — ถ้า flow ปลายวันมี persistence จะเห็นที่นี่ก่อนที่อื่น | $P_{t-1}$ |
| `f1_gap_ma5` | `g[-5:].mean()` | $\tfrac15\sum_{u=t-5}^{t-1}g_u$ | 5 วัน | drift ของ gap ระยะสั้น → ทดแทน drift baseline ข้อ 7 แบบ adaptive | $P_{t-1}$ |
| `f1_gap_sd22` | `g[-22:].std(ddof=1)` | $\mathrm{sd}\{g_u\}_{u=t-22}^{t-1}$ | 22 วัน | สเกลธรรมชาติของ target — ให้โมเดลรู้ว่า error ที่คาดควรกว้างแค่ไหนในแถวนี้ | $P_{t-1}$ |

**References:** Roll (1984), *J. Finance* 39(4), bid-ask bounce · Lehmann (1990), *QJE* 105(1),
short-horizon reversal · Jegadeesh & Titman (1993), *J. Finance* 48(1), momentum · Corsi (2009),
*J. Financial Econometrics* 7(2), HAR $\{1,5,22\}$ ladder · Cont (2001), *Quantitative Finance* 1(2),
volatility clustering · George & Hwang (2004), *J. Finance* 59(5), 52-week-high anchoring ·
Parkinson (1980), *J. Business* 53(1) · Microsoft Qlib Alpha158/Alpha360 operator convention ·
Gu, Kelly & Xiu (2020), *RFS* 33(5), ML asset pricing feature design

#### 5.9 F2 — Bank peer and relative state (`H-F2`) · cap 8 · **`KBANK` เท่านั้น**

Peer basket $\Pi=\{$`BBL`, `KTB`$\}$ **equal weight ตรึงตามข้อ 2.6** ห้ามเปลี่ยนหลังเห็นผล ·
`SCB`/`TRUE` เป็น exploratory (ข้อ 2.10) · ข้อบังคับการสร้าง:

1. $L^{(j)}_t$ = close ของ bar สุดท้ายของ peer $j$ ที่ **`bar_end` $\le c_t$ ของ `KBANK`** และ
   `session` $\ne$ `closing_label` · **ห้ามใช้ `session_close` ของ peer เอง** เพื่อไม่ให้ดึง bar ที่
   ปิดหลัง cutoff ของแถวนี้
2. peer ไม่มี label ใน I3 จึงใช้ $\rho^{(j)}_d=\ln\!\big(L^{(j)}_d/L^{(j)}_{d-1}\big)$ · own return
   ที่คู่กับ beta/corr ใช้ $\rho^{L}_d=\ln(L_d/L_{d-1})$ เพื่อให้สองฝั่ง construction เดียวกัน
3. peer ไม่ถูกปรับ XD (ข้อ 5.4) · peer ที่ไม่ผ่าน availability ในวันหนึ่ง → basket ใช้ peer ที่เหลือ
   และตั้ง `NaN` เมื่อไม่เหลือ peer ใดเลย
4. $\bar\rho^{\Pi}_d=\tfrac12\sum_{j\in\Pi}\rho^{(j)}_d$ · code `rho_pi`

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f2_peer_ret_intraday` | `mean([log(Lj[-1]/Oj) for j in PI])` | $\tfrac12\sum_j\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวันถึง $\tau^*$ | common bank demand ของวันนี้ — ส่วนที่ `KBANK` ขยับเพราะทั้งกลุ่มขยับ | `bar_end`$(\tau^*)$ |
| `f2_peer_dret_5d` | `mean([log(Lj[-1]/Lj[-6]) for j in PI])` | $\tfrac12\sum_j\ln\!\big(L^{(j)}_t/L^{(j)}_{t-5}\big)$ | 5 วัน | โมเมนตัมกลุ่มธนาคารระดับสัปดาห์ | $L^{(j)}_{t-5}$ |
| `f2_peer_dret_22d` | `mean([log(Lj[-1]/Lj[-23]) for j in PI])` | $\tfrac12\sum_j\ln\!\big(L^{(j)}_t/L^{(j)}_{t-22}\big)$ | 22 วัน | โมเมนตัมกลุ่มระดับเดือน — sector rotation | $L^{(j)}_{t-22}$ |
| `f2_rel_ret_intraday` | `f0_ret_open_L - f2_peer_ret_intraday` | $\ln(L_t/O_t)-\tfrac12\sum_j\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวันถึง $\tau^*$ | out/under-performance วันนี้ — สัญญาณ idiosyncratic ที่ยังไม่ถูก common factor อธิบาย | `bar_end`$(\tau^*)$ |
| `f2_peer_disp` | `std([log(Lj[-1]/Oj) for j in PI], ddof=1)` | $\mathrm{sd}_{j\in\Pi}\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวันถึง $\tau^*$ | กลุ่มเคลื่อนพร้อมกันหรือแยกกัน → ตลาดกำลังเทรด sector หรือ single-name | `bar_end`$(\tau^*)$ |
| `f2_beta_60d` | `cov(rho_L[-60:], rho_pi[-60:]) / var(rho_pi[-60:])` | $\hat\beta=\dfrac{\widehat{\mathrm{Cov}}(\rho^L,\bar\rho^{\Pi})}{\widehat{\mathrm{Var}}(\bar\rho^{\Pi})}$ บน $d\in[t-60,t-1]$ | 61 วัน | ความไวต่อ common bank factor · ใช้ถอด common component ออก | $L_{t-1}$ |
| `f2_corr_60d` | `corrcoef(rho_L[-60:], rho_pi[-60:])[0,1]` | $\hat\rho_{60}$ | 61 วัน | beta เชื่อได้แค่ไหน — beta สูงกับ corr ต่ำ = residual คือ noise | $L_{t-1}$ |
| `f2_resid_intraday` | `f0_ret_open_L - f2_beta_60d * f2_peer_ret_intraday` | $\ln(L_t/O_t)-\hat\beta\cdot\tfrac12\sum_j\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวัน + $\hat\beta$ 61 วัน | idiosyncratic move ของวันนี้หลังหัก common factor — ตรงกับ $\epsilon$ ของ market model | `bar_end`$(\tau^*)$ |

$\hat\beta$ ต้อง estimate จาก $d\le t-1$ **เท่านั้น** และ **ห้าม refit ด้วยข้อมูลวัน $t$** · การใช้
`rolling().apply()` ที่มีแถววัน $t$ อยู่ในหน้าต่างเป็น integrity incident ตามข้อ 1.6

**References:** Sharpe (1964), *J. Finance* 19(3), market model และ residual $\epsilon$ ·
Fama & French (1993), *JFE* 33(1), common vs idiosyncratic decomposition · Lo & MacKinlay (1990),
*RFS* 3(2), cross-autocorrelation ระหว่างหุ้นในกลุ่มเดียวกัน

#### 5.10 F3 — Causal wavelet decomposition (`H-F3`) · cap 5

**Configuration ที่ตรึงชุดเดียว ห้าม search:** input = intraday return $\{r_\tau\}$, window
$W_{wav}=16$ bar สุดท้าย, wavelet `db2` (Daubechies-2), level $J=2$, `mode='symmetric'`

$$
\{cA_2,\;cD_2,\;cD_1\}=\mathrm{DWT}_{J=2}\big(\{r_\tau\}_{\tau=\tau^*-15}^{\tau^*}\big),
\qquad
cA_{j+1}[k]=\sum_m \tilde h[m-2k]\,cA_j[m],\quad
cD_{j+1}[k]=\sum_m \tilde g[m-2k]\,cA_j[m]
$$

$$
E_j=\sum_k cD_{j,k}^2,\qquad
E_A=\sum_k cA_{J,k}^2,\qquad
RE_j=\frac{E_j}{E_A+\sum_l E_l}
$$

**เหตุผลที่เลือก 16/db2/2:** circuit breaker ข้อ 4.5 รับประกันอย่างน้อย 20 bar (regime A) จึงมี
return $\ge19$ ตัวเสมอ — window 16 พอดีโดยไม่ต้องมี branch พิเศษ · `dwt_max_level(16, db2) = 2`
จึงเป็น level สูงสุดที่ valid ทางคณิตศาสตร์ ไม่ใช่ค่าที่เลือกเอง · **trailing window ทำให้ causal
โดยโครงสร้าง** — boundary mode ใดก็ไม่อ่านอนาคตเพราะ window มีแต่อดีต แต่ตรึง `symmetric` ไว้เพื่อ
reproducibility

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f3_wav_a2_last` | `cA2[-1]` | $cA_{2}[K_A-1]$ | 16 bar | องค์ประกอบความถี่ต่ำ ณ ปลายหน้าต่าง — เทรนด์ที่ผ่านการกรอง noise ออกแล้ว | `bar_end`$(\tau^*)$ |
| `f3_wav_a2_slope` | `polyfit(arange(len(cA2)), cA2, 1)[0]` | slope ของ OLS บน $cA_2$ | 16 bar | ทิศทางของ low-frequency component — เทรนด์ที่ rolling slope จับไม่ได้เมื่อมี noise หนา | `bar_end`$(\tau^*)$ |
| `f3_wav_re_d1` | `sum(cD1**2)/E_total` | $RE_1$ | 16 bar | สัดส่วนพลังงานความถี่สูงสุด → microstructure noise เทียบ signal | `bar_end`$(\tau^*)$ |
| `f3_wav_re_d2` | `sum(cD2**2)/E_total` | $RE_2$ | 16 bar | พลังงานย่านกลาง → การแกว่งรอบ 40–80 นาที ซึ่ง rolling operator เฉลี่ยทิ้ง | `bar_end`$(\tau^*)$ |
| `f3_wav_d1_std` | `cD1.std(ddof=1)` | $\mathrm{sd}(cD_1)$ | 16 bar | ความหยาบของ path ในย่านสูงสุด — vol แบบแยกสเกล ไม่ปนกับเทรนด์ | `bar_end`$(\tau^*)$ |

$RE_A=1-RE_1-RE_2$ จึงเป็น linear combination ของสองตัวข้างบน **ห้ามใส่เพิ่ม** (collinear โดยนิยาม)

F3 ต้องผ่าน full-series-versus-truncated-series invariance test ข้อ 10 ก่อนใช้ ตามข้อ 2.6 ·
`pywt` ต้องถูก pin version ในข้อ 12 (ยังไม่ติดตั้งในสภาพแวดล้อมปัจจุบัน)

**References:** Mallat (1989), *IEEE TPAMI* 11(7), multiresolution decomposition ·
Percival & Walden (2000), *Wavelet Methods for Time Series Analysis*, CUP · Gençay, Selçuk & Whitcher
(2001), *An Introduction to Wavelets and Other Filtering Methods in Finance and Economics*

---

#### 5.11 Feature sets, budget and drop order

**Feature set ที่ลงทะเบียนแล้ว** — set เหล่านี้คือ information set ของ ablation ในข้อ 2.6
การรวม set ใหม่นับเป็น configuration ในเพดาน 20 ต่อ symbol (ข้อ 2.7)

| Set | องค์ประกอบ | ADVANC | KBANK | บทบาท |
|---|---|---:|---:|---|
| `FS0` | F0 + F0C | 11 | 11 | fixed control ของ `H-F1` |
| `FS1` | FS0 + F1 | 32 | 32 | treatment `H-F1` · control ของ `H-F2`/`H-F3` |
| `FS2` | FS1 + F2 | — | 40 | treatment `H-F2` (KBANK เท่านั้น) |
| `FS3` | FS1 + F3 / FS2 + F3 | 37 | 45 | treatment `H-F3` · full information set |

**เพดานแข็ง: $\lvert F_s\rvert\le 48$ ต่อ symbol** · headroom ปัจจุบัน 3 (KBANK) / 11 (ADVANC) ·
ที่มาของเพดาน: convention 10–15 observation ต่อ predictor สำหรับ regression ที่ต้องการ coefficient
ที่ไม่ overfit (Harrell 2015) เทียบกับ training fold ที่เล็กที่สุดของ Model B ใน `S1`

**Sample-size constraint (บังคับ):** ข้อ 6 ต้องออกแบบ fold ให้
$$N^{\min}_{train}\ \ge\ 12\,\lvert F_s\rvert$$
สำหรับทุก fold และทุก candidate · ถ้าไม่ผ่าน ให้ตัด feature ตาม **drop order ที่ประกาศล่วงหน้า**
ด้านล่างจนกว่าจะผ่าน · **ห้ามเลือกว่าจะตัดตัวไหนหลังเห็นผล validation**

| ลำดับตัด | Feature | ผลข้างเคียง |
|---:|---|---|
| 1 | `f1_dret_60d`, `f2_beta_60d`, `f2_corr_60d`, `f2_resid_intraday` | $W$ ลดจาก 61 → 23 ทำให้ได้ training row เพิ่มด้วย |
| 2 | `f1_parkinson_5d`, `f1_dhl_1d` | เสีย range-based vol · `f1_dvol_*` ยังคุมอยู่ |
| 3 | `f1_ret_12b`, `f1_z_12b` | เสีย horizon 2 ชม. |
| 4 | ทั้ง family `F3` | **`H-F3` ต้องรายงานเป็น `NOT_TESTED` ห้ามรายงานเป็น `NOT_SUPPORTED`** |

การตัดทั้ง family ทำให้ hypothesis นั้น `NOT_TESTED` เสมอ ไม่ใช่ผลลัพธ์เชิงลบ (ข้อ 2.10)

**Warm-up:** $W=61$ วันทำการ — มาจาก `f2_beta_60d`/`f2_corr_60d` ที่ต้องมี $\rho^{L}_d$ ครบ 60 ค่า
$d\in[t-60,t-1]$ จึงต้องมี $L_{t-61}$ · $\text{effective\_start}(s)$ = วันทำการลำดับที่ 62 นับจาก
universe start ตามข้อ 3.5 · **ค่านี้ต้องถูกเขียนลง `warmup_days` ของ split registry (ข้อ 3.10)**

**F2 warm-up เพิ่มเติม:** `KTB` เริ่ม `2017-10-18` ช้ากว่า universe start ของ `KBANK`
(`2017-04-07`) · สำหรับ Model A ที่ใช้ยุค Silver การเปรียบเทียบ `H-F2` ต้องใช้ population ร่วมตาม
ข้อ 2.6 จึงกำหนดว่า **ablation `FS1` vs `FS2` ใช้ training history เริ่มที่
$\max(\text{effective\_start},\ \texttt{2017-10-18}+61\text{ วันทำการ})$** และบันทึกใน fold manifest ·
ใน `S1_GOLD_DEV` (เริ่ม `2021-01-04`) ข้อจำกัดนี้ไม่ผูกพัน — ตรวจแล้ว `BBL` และ `KTB` มีวันทำการครบ
ตรงกับ `KBANK` ทั้ง 1,366 วันของยุค Gold ไม่ขาดแม้วันเดียว

#### 5.12 Missing-value policy and imputation constants

ข้อ 4.8 อนุญาตเฉพาะ constant imputation ที่ประกาศล่วงหน้า · **ใช้ค่าเดียวกันทุก model family**
รวม tree-based ที่รับ `NaN` ได้เอง เพื่อไม่ให้ `H-M1`/`H-M3` มี information set ต่างกันโดยไม่ตั้งใจ

| Feature class | ค่า | เหตุผล |
|---|---:|---|
| log return, slope, residual, z-score, gap | `0.0` | ค่ากลางที่แปลว่า "ไม่มีการเคลื่อนไหว" |
| ratio (`f1_rv_ratio`, `f1_dvol_ratio`) | `1.0` | ratio ที่แปลว่า "สั้นเท่ายาว" |
| location ใน $[0,1]$ (`f1_loc_day`, `f1_dloc_22d`) | `0.5` | กึ่งกลางช่วง |
| $R^2$, relative energy | `0.0` | ไม่มีโครงสร้างที่อธิบายได้ |
| beta | `1.0` | สมมติเคลื่อนตามกลุ่มเต็ม — conservative กว่า 0 |
| correlation | `0.0` | ไม่มีความสัมพันธ์ |
| volatility level (`rv`, `dvol`, `parkinson`, `wav_d1_std`) | `0.0` | ค่าที่นิยามได้ ไม่ใช่ค่าที่แต่งขึ้น |
| count/flag (`n_bars`, `L_lag_bars`, `is_xd`, `ca_window_open`) | ไม่มี `NaN` โดยโครงสร้าง | — |

**ห้าม forward-fill, ห้าม interpolate, ห้าม fit imputer** ทุกกรณี (ข้อ 4.7, 4.8) · แถวที่ feature
สำคัญขาดมากพอจะถูกจับโดย circuit breaker ข้อ 4.5 และตกไป `FALLBACK_RW` ก่อนถึงขั้นนี้อยู่แล้ว ·
สัดส่วนแถวที่ถูก impute ต่อ feature ต่อ split ต้องรายงานตามข้อ 8 · **feature ที่ imputation rate
เกิน 20% ใน split ใดต้องถูกรายงานเป็น data-quality finding** ไม่ใช่ปล่อยผ่าน

#### 5.13 Banned features

| ห้าม | เหตุผล | อ้างอิง |
|---|---|---|
| $P_{s,t}$ และทุกอย่างที่ derive จากมัน · bar `session = closing_label` · bar ที่ `bar_end > c_t` | เฉลย | ข้อ 4.2, Pred Spec ข้อ 3 |
| $\operatorname{session\_close}(t)$, $c_t$, `SHORT_SESSION`, ระยะเวลาช่วงบอด และทุกอย่างที่ derive | **post-cutoff information** — $\operatorname{session\_close}$ คำนวณจาก bar ที่อาจปิดหลัง $c_t$ · Pred Spec ข้อ 3.1 อนุญาตให้ derive ค่านี้ได้เพราะใช้ **ตัดข้อมูลออก** เท่านั้น การเอามาเป็น feature ทำลายเหตุผลนั้นทั้งหมด | ข้อ 5.13 (closed decision) |
| `label_source`, `session_schedule_v`, `calendar_authority` | เปลี่ยนค่าครั้งเดียวที่จุดหนึ่ง → เทียบเท่า split indicator ใน time-ordered split | ข้อ 3.6 |
| `retrieved_at`, `raw_file`, `raw_sha256`, `raw_record_id`, `is_complete`, `is_set_trading_window`, `timezone_verified`, `session_verified` | build/provenance metadata ไม่ใช่ข้อมูลตลาด · `is_complete` เป็น `true` ทุกแถว | ข้อ 4.3, Pred Spec ข้อ 3 |
| `volume`, `tick_volume`, `spread` | broker-reported มี scale/provenance/regime caveat · exploratory เท่านั้น | ข้อ 2.10, Pred Spec ข้อ 3 |
| `SCB`, `TRUE`, SET/SET50/BANK/ICT index | ไม่อยู่ใน register ข้อ 3.1 · index ไม่มี intraday source ที่ผ่าน point-in-time contract | ข้อ 2.10, Pred Spec ข้อ 8.1 |
| feature ของ `ADVANC` ในโมเดล `KBANK` และกลับกัน | ไม่ได้ลงทะเบียนใน hypothesis ใด · unit of modelling คือหนึ่งโมเดลต่อ symbol | ข้อ 2.6, 3.4 |
| centered/symmetric filter, full-series transform, two-sided smoother, `bfill`, PCA/quantile/power transform ในขั้น feature | อ่านอนาคต หรือเป็น learned transform ที่ข้อ 4.8 ห้าม | ข้อ 2.6, 4.8 |

PCA ไม่ถูกห้ามในฐานะ **representation hypothesis** `H-M2` (ข้อ 2.7) แต่ห้ามอยู่ในขั้น feature
construction ของหัวข้อนี้ — มันเป็น learned transform บน feature matrix ที่สร้างเสร็จแล้ว

#### 5.14 Blocking dependency and closed decisions

**⚠ BLOCKING — peer input ไม่อยู่ใน immutable input register:** ข้อ 2.6 ตรึง basket ของ `H-F2`
เป็น `BBL`+`KTB` แต่ข้อ 3.1 มีเพียง I1–I5 และระบุชัดว่า **ห้ามใช้ `secondary_stock/`** · family `F2`
จึงสร้างไม่ได้ภายใต้ข้อ 3 ฉบับปัจจุบัน · การแก้ที่ต้องทำก่อน freeze:

| # | Input | Path | SHA-256 (2026-09-01) |
|---:|---|---|---|
| I6 | 10m bars — `BBL` | `data/final_data/master-data-10m-v3/secondary_stock/BBL_10M_20170130_20260828.parquet` | `24a214be…8044fdc8` |
| I7 | 10m bars — `KTB` | `data/final_data/master-data-10m-v3/secondary_stock/KTB_10M_20171018_20260828.parquet` | `12143d35…848b54df` |

ต้องเพิ่ม I6/I7 เข้าข้อ 3.1 พร้อม hash และแก้ข้อห้าม `secondary_stock/` ให้เหลือเฉพาะ `SCB` และ
`TRUE` ซึ่งยัง exploratory ตามข้อ 2.10 · classification ตามข้อ 1.6 ให้ owner ตัดสินระหว่าง
**scientific change** (เพิ่มแหล่งข้อมูล) กับ **clarification** (ข้อ 2.6 อนุญาต basket นี้ไว้แล้ว
ข้อ 3.1 เขียนกว้างเกินโดยไม่ตั้งใจ) · **จนกว่าจะปิด: `F2`, `FS2` เป็น `BLOCKED` และ `H-F2` ต้อง
รายงานเป็น `NOT_TESTED` ห้ามรายงานเป็น `NOT_SUPPORTED`**

**Closed decisions ของหัวข้อนี้:**

1. **bar หลัง $c_d$ ของวันก่อนหน้าไม่เข้าอนุกรมใด** (ข้อ 5.3) — เสียข้อมูล ~3–4 bar/วัน แลกกับ
   กฎเดียวที่ทุกวันใช้เหมือนกันและ gate G3 ที่ไม่ต้องมี branch พิเศษ
2. **$\operatorname{session\_close}$ และ derivative เป็น feature ไม่ได้** (ข้อ 5.13) — ทางเลือกที่ถูก
   ปฏิเสธคือใส่ `blind_minutes` เป็น feature ซึ่งจะฉีด post-cutoff information เข้าโมเดลโดยตรง
3. **daily series ปรับ XD ด้วย total-return convention** (ข้อ 5.4) — ทางเลือกที่ถูกปฏิเสธคือใช้ราคา
   unadjusted แล้วยอมรับ jump เทียม $-\delta/P$ ซึ่งจะเข้าไปในทุก window ที่คลุมวัน XD
4. **wavelet ตรึงชุดเดียว `16/db2/J=2/symmetric`** (ข้อ 5.10) — ไม่มี search เพราะข้อ 2.6 บังคับให้
   pre-register configuration เดียว
5. **imputation constant ใช้ค่าเดียวกันทุก model family** (ข้อ 5.12) — tree family รับ `NaN` ได้ แต่
   ถ้าปล่อยให้ต่างกัน `H-M1`/`H-M3` จะเปรียบเทียบข้าม information set ซึ่งข้อ 2.9 ห้าม

ก่อนเปลี่ยนข้อ 5 เป็น `เสร็จแล้ว` ต้อง (1) ปิด blocking dependency I6/I7 ตามข้อ 1.6 (2) owner อนุมัติ
normative text นี้ (3) ปิด Claude Opus Max review และ (4) วัดจำนวนวัน `XD_UNKNOWN` แล้วบันทึกลง
split registry ตามข้อ 5.4

ข้อ 5 มอบรายละเอียดต่อไปนี้ให้หัวข้อเจ้าของ: fold ที่ต้องผ่าน $N^{\min}_{train}\ge12\lvert F_s\rvert$
→ ข้อ 6 · การ fit standardization ต่อ fold → ข้อ 4.8 + ข้อ 6 · imputation-rate reporting และ
F2/CA slices → ข้อ 8 · gate ที่ assert ว่า $g_t$ และ $P_{s,t}$ ไม่เข้า feature matrix, wavelet
invariance test และ peer-XD outlier diagnostic → ข้อ 10 · การนับ `FS0`–`FS3` ในเพดาน 20 configs →
ข้อ 11 · การ pin version ของ `pywt` → ข้อ 12

**References (มาตรฐานอ้างอิงของหัวข้อ 5):**

- Andersen, Bollerslev, Diebold & Labys (2003), *Modeling and Forecasting Realized Volatility*,
  Econometrica 71(2):579–625 · [doi:10.1111/1468-0262.00418](https://doi.org/10.1111/1468-0262.00418)
- Andersen & Bollerslev (1997), *Intraday Periodicity and Volatility Persistence*, J. Empirical
  Finance 4(2–3):115–158 · [doi:10.1016/S0927-5398(97)00004-2](https://doi.org/10.1016/S0927-5398(97)00004-2)
- Cont (2001), *Empirical Properties of Asset Returns: Stylized Facts*, Quantitative Finance
  1(2):223–236 · [doi:10.1080/713665670](https://doi.org/10.1080/713665670)
- Corsi (2009), *A Simple Approximate Long-Memory Model of Realized Volatility*, J. Financial
  Econometrics 7(2):174–196 · [doi:10.1093/jjfinec/nbp001](https://doi.org/10.1093/jjfinec/nbp001)
- Fama & French (1993), *Common Risk Factors in the Returns on Stocks and Bonds*, JFE 33(1):3–56 ·
  [doi:10.1016/0304-405X(93)90023-5](https://doi.org/10.1016/0304-405X(93)90023-5)
- Gençay, Selçuk & Whitcher (2001), *An Introduction to Wavelets and Other Filtering Methods in
  Finance and Economics*, Academic Press
- George & Hwang (2004), *The 52-Week High and Momentum Investing*, J. Finance 59(5):2145–2176 ·
  [doi:10.1111/j.1540-6261.2004.00695.x](https://doi.org/10.1111/j.1540-6261.2004.00695.x)
- Gu, Kelly & Xiu (2020), *Empirical Asset Pricing via Machine Learning*, RFS 33(5):2223–2273 ·
  [doi:10.1093/rfs/hhaa009](https://doi.org/10.1093/rfs/hhaa009)
- Harrell (2015), *Regression Modeling Strategies*, 2nd ed., Springer ·
  [doi:10.1007/978-3-319-19425-7](https://doi.org/10.1007/978-3-319-19425-7)
- Jegadeesh & Titman (1993), *Returns to Buying Winners and Selling Losers*, J. Finance 48(1):65–91 ·
  [doi:10.1111/j.1540-6261.1993.tb04702.x](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x)
- Lehmann (1990), *Fads, Martingales, and Market Efficiency*, QJE 105(1):1–28 ·
  [doi:10.2307/2937816](https://doi.org/10.2307/2937816)
- Lo & MacKinlay (1990), *When Are Contrarian Profits Due to Stock Market Overreaction?*,
  RFS 3(2):175–205 · [doi:10.1093/rfs/3.2.175](https://doi.org/10.1093/rfs/3.2.175)
- Mallat (1989), *A Theory for Multiresolution Signal Decomposition*, IEEE TPAMI 11(7):674–693 ·
  [doi:10.1109/34.192463](https://doi.org/10.1109/34.192463)
- Microsoft Qlib — Alpha158 / Alpha360 benchmark feature sets ·
  [github.com/microsoft/qlib](https://github.com/microsoft/qlib)
- Parkinson (1980), *The Extreme Value Method for Estimating the Variance of the Rate of Return*,
  J. Business 53(1):61–65 · [doi:10.1086/296071](https://doi.org/10.1086/296071)
- Percival & Walden (2000), *Wavelet Methods for Time Series Analysis*, Cambridge University Press ·
  [doi:10.1017/CBO9780511841040](https://doi.org/10.1017/CBO9780511841040)
- Roll (1984), *A Simple Implicit Measure of the Effective Bid-Ask Spread*, J. Finance
  39(4):1127–1139 · [doi:10.1111/j.1540-6261.1984.tb03897.x](https://doi.org/10.1111/j.1540-6261.1984.tb03897.x)
- Sharpe (1964), *Capital Asset Prices*, J. Finance 19(3):425–442 ·
  [doi:10.1111/j.1540-6261.1964.tb02865.x](https://doi.org/10.1111/j.1540-6261.1964.tb02865.x)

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
