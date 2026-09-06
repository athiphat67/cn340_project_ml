---
version: task3-v3
author: Codex (drafted with Big)
owner: Big
data_source_owner: MetaTrader
last_updated: 2026-09-01
status: DRAFT — Sections 1–12 drafted; awaiting owner + Claude Opus Max review and implementation gates
companion_files:
  - 00_INDEX.md            # entry point — อ่านก่อนเสมอ
  - 03a_feature_registry_task3_v3.md   # หัวข้อ 5
  - 03b_walkforward_task3_v3.md        # หัวข้อ 6
  - tmp/section9_12_methodology_research.md  # primary-source research input; non-normative
section_size_cap: "25 KB ต่อ section — เกินแล้วให้แตกไฟล์ (บังคับกับหัวข้อ 7–12)"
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

ความคืบหน้าปัจจุบัน: **เสร็จแล้ว 0/12 หัวข้อ · draft รอ review/implementation 12/12 หัวข้อ**

| บล็อก | ข้อ | หัวข้อ | สิ่งที่ต้องตรึงก่อนเปลี่ยนเป็น `เสร็จแล้ว` | สถานะ |
|---|---:|---|---|---|
| A — เจตนา | 1 | Document Control, Contract Pinning & Change Governance | authority, reference/version/hash, freeze gate, change class, visibility declaration, sign-off | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| A — เจตนา | 2 | Objective, Economic Hypotheses & Null | decision problem, mechanism, expected sign/regime, falsification rule, random-walk null | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| A — เจตนา | 3 | Data Universe, Sample Eligibility & Split Registry | immutable inputs, sample grain, eligibility/exclusion, Gold/Silver labels, exact date boundaries, sealed windows | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| B — วิธีทำ | 4 | Point-in-Time Sample Construction & Preprocessing | cutoff-first aggregation, missing/outlier/fallback policy, arithmetic-gap target, train-only learned transforms | `ยังไม่เสร็จ` — decision ปิดครบ รอ Claude Opus Max review |
| B — วิธีทำ | 5 | [Feature Registry & Feature Budget](03a_feature_registry_task3_v3.md) | feature ID, formula, inputs, lookback, mechanism, availability edge, missing behavior, family/config budget | `ยังไม่เสร็จ` — blocking: peer input I6/I7 (ข้อ 5.14) · รอ owner + Claude Opus Max review |
| B — วิธีทำ | 6 | [Walk-Forward Validation, Purge/Embargo & Refit Schedule](03b_walkforward_task3_v3.md) | fold table, expanding/rolling rule, validation roles, as-of assertion, purge/embargo, refit cadence | `ยังไม่เสร็จ` — fit-block clarification อนุมัติแล้ว · รอ owner review ของ normative section, implementation และ Claude review |
| B — วิธีทำ | 7 | Required Baselines & Fair-Comparison Rules | executable B0–Bn definitions, fit scope, shared population/cutoff/rounding, fixture tests, comparison contract | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| C — ตัดสิน | 8 | Metrics, OOF Aggregation & Slice Reporting | one primary metric, OOF aggregation, fold panel, CI inputs, mandatory flags/slices, coverage/fallback reporting | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| C — ตัดสิน | 9 | Pre-Registered Selection Rule & Statistical Inference | practical/statistical threshold, confirmation rule, paired bootstrap, secondary DM test, tie/failure action | `ยังไม่เสร็จ` — รอ owner + Claude Opus Max review |
| C — ตัดสิน | 10 | Leakage, Integrity & Negative-Control Test Suite | deterministic blocking gates, target/feature separation, future-bar invariance, fit-scope audit, soft negative controls | `ยังไม่เสร็จ` — รอ implementation + owner + Claude review |
| D — ขอบเขต | 11 | Model Ladder, Search Budget, Validation Ledger & Freeze | candidate order/list, gate rule, 20-config counting unit, stop rule, ledger, champion freeze, holdout access | `ยังไม่เสร็จ` — รอ dependency blockers + implementation/review |
| D — ขอบเขต | 12 | Reproducibility, Operational Handoff, DoD & Changelog | seed/environment, one-command run contract, hashes/manifests/artifacts, experiment-log template/rules, live handoff, DoD, final changelog | `ยังไม่เสร็จ` — รอ implementation artifacts + final sign-off |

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
| Repository workflow, approval, ML correctness และ Git safety | [`AGENTS.md`](../../../../AGENTS.md) และ [`CONTRIBUTING.md`](../../../../CONTRIBUTING.md) |
| Project goal และข้อกำหนดรายวิชา | [Project README](../../../README.md) |
| Task 3 version boundary | [Task 3 README](../README.md) |
| ทำนายอะไร, cutoff, information set, target, rounding และ metric ที่อนุมัติ | [Task 3 v3 Prediction Specification](02_prediction_spec_task3_v3.md) |
| 10m feature-input schema, provenance, readiness และ limitation | [`master-data-10m-v3` contract](../../../../data/final_data/master-data-10m-v3/README.md) |
| Daily official-label release, basis และ lineage | [`master-prices-v1-1` final report](../../../../data/final_data/master-prices-v1-1/FINAL_REPORT_V1_1.md) |
| Sample/split/feature/baseline/model/evaluation procedure | เอกสาร protocol ฉบับนี้ |
| Code layout, interfaces, command และ artifact paths | `core_structure.md` ที่จะเขียนภายหลัง |

เมื่อพบความขัดแย้ง ให้หยุดงานส่วนที่กระทบ บันทึก conflict และแก้ที่ source of truth ของกฎนั้นก่อน
**ห้ามให้ protocol หรือ code override เอกสารเจ้าของกฎแบบเงียบ ๆ**

Baseline เป็นกรณีที่ต้องจัดระเบียบก่อน freeze: Prediction Specification คงไว้เพียง baseline
requirement และ selection boundary ส่วนสูตร, fit scope, fold behavior และ executable contract
มี authoritative definition ในข้อ 7 ของเอกสารนี้ และ Prediction Specification ลิงก์กลับมาที่
นิยามดังกล่าวแล้ว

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
| Split/fold registry | `src/task3/versions3/registries/split_registry.json` · SHA-256 `5fbf672d70e4aca2f21347690b147e1ef98b78772142ce7444c92dc583d5c9a5` | machine-readable date/fold config hash (schema ข้อ 3.10 + ข้อ 6.12) | `PINNED` — M6 built |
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
      (ข้อ 3 และ fold table ข้อ 6.3 draft แล้ว รอ owner approval)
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
| Candidate-model development validation | `OPENED_BASELINES_C00_C04_AND_C05_ADVANC_A` — owner approved `2026-09-02` | baseline OOF 10 PASS runs และ candidate C05/ADVANC/A `INCONCLUSIVE` อยู่ใน validation ledger; candidate อื่นยังไม่รัน |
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
| 2026-09-01 | `task3-v3` | ข้อ 4 | Scientific draft | ตรึง builder authority, mandatory construction order (drop ไม่ใช่ mask), availability A1–A4, forecast-origin lag cap 6 แท่ง, completeness circuit breaker 80% ของ modal bars ต่อ regime, fallback ladder, arithmetic-gap target, Decimal precision, no-fill/no-winsorize, transform whitelist + per-fit-block fit scope, training≠evaluation population และ determinism | ใช้เฉพาะ bar-count/session metadata; sealed `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 4.11 | Governance decision | owner อนุมัติให้ใช้ `intermission` bar เป็น feature input โดยไม่นับเข้าสูตร `session_close` | ไม่เปลี่ยน visibility | `OWNER_APPROVED` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 4.6 | Clarification | ตัดทางเลือก (ข) log-return + $L^2$ weight ออก เหลือ arithmetic gap ทางเดียว และ sync Prediction Specification ข้อ 4–4.1 แล้ว | ไม่เปลี่ยน visibility | `OWNER_APPROVED` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 1.4, 1.8 | Governance update | เพิ่ม corporate-action ledger และ holiday calendar เข้า pinning register · เปลี่ยน sealed-window status จาก `PENDING_DEFINITION` เป็น `SEALED_NEVER_OPENED` | `S2_SEALED` attested ยังไม่เคยเปิด | `PENDING_OWNER_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 5 | Scientific draft | ตรึง feature registry ครบทุกตัว (สูตร/lookback/กลไก/edge), กฎเหล็ก L1–L7, feature set `FS0`–`FS3`, เพดาน 48 และ drop order, $W=61$, imputation constant และ ban list · เปิด blocking dependency I6/I7 | ไม่เปลี่ยน visibility | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 6 | Scientific draft | ตรึง expanding forward-only walk-forward 3 folds อิง structural break `2024-03-25`, fold table พร้อมวันที่จริง (512 OOF วัน/symbol — แก้เป็น 510 เมื่อ `2026-09-02`), `purge_days = 0` โดยการพิสูจน์, embargo $E=22$, fit block $B=22$ (24 block/config/symbol), as-of assertion `V1`–`V8`, champion refit + sealed one-fit contract, deployment refit `R3`, fold registry artifact และ ban list `X1`–`X11` | นับเฉพาะ date-level metadata; `S2_SEALED` `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 6.7 + sync ข้อ 2.5, 4.8, 5.2/5.11 | Approved clarification | หน่วยของการ fit คือ **fit block** (22 วันทำการ) ไม่ใช่ fold — fit scope แคบลงและ refit บ่อยขึ้น 24 ครั้งแทน 3 ครั้ง · $N^{\min}_{train}$ ตรวจจาก generator ที่ `FB1.1` | ไม่เปลี่ยน visibility | `OWNER_APPROVED`; `CLAUDE_REVIEW_PENDING` | `PENDING_FREEZE` |
| 2026-09-02 | `task3-v3` | ข้อ 3.5, 3.7, 6.3–6.12 | M6 implementation + owner-approved population correction | สร้าง fold registry 3 folds/24 fit blocks/510 OOF; Model A เพิ่มเฉพาะ S0 model-ready หลัง E3 = ADVANC 847 / KBANK 850 ไม่ใช่ label-covered 907/910; first block Model B = 589 ก่อนตัด fallback และ 588 ตอน fit | ใช้ date-level metadata ถึง S1 เท่านั้น; `S2_SEALED` ไม่ถูกเปิด; metric ไม่ถูกอ่าน | `OWNER_APPROVED`; `CLAUDE_REVIEW_PENDING` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 7 | Scientific draft | ตรึง baseline 3 ตัวบน arithmetic gap (`B0` random walk, `B1` historical intraday drift, `B2` OLS-F0), fit-block scope, paired comparison contract และ fixture gates | ไม่เปิด candidate/row-level/validation/holdout เพิ่ม | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 8 | Scientific draft | ตรึง `RMSE_raw` เป็น primary, $R^2_{OS}$ เทียบ `B0`, secondary/diagnostic panel, row-level OOF aggregation 24 fit blocks, mandatory slices, coverage/fallback/imputation reporting และ score artifact ที่ส่งต่อให้ข้อ 9 | ไม่เปิด candidate/row-level/validation/holdout เพิ่ม | `PENDING_OWNER_AND_CLAUDE_REVIEW` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 2.3, 7–8 + Prediction Specification | Consistency sync | ใช้ arithmetic target ทางเดียว, operational `B0` loss ใน $R^2_{OS}$, selection boundary เดียวกัน และแก้ research-note links ให้ตรงตำแหน่งไฟล์ | ไม่เปลี่ยน visibility | `OWNER_APPROVED`; `CLAUDE_REVIEW_PENDING` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | ข้อ 4.8, 9–12 | Scientific draft + approved clarification | อนุญาต train-only PCA เฉพาะ `H-M2`; ตรึง inference/confirmation, leakage controls, exact model ladder+20-config budget และ reproducibility/operational handoff | ไม่เปิด candidate/row-level/validation/holdout เพิ่ม | `OWNER_APPROVED_DRAFT_SCOPE`; `CLAUDE_REVIEW_PENDING` | `PENDING_FREEZE` |
| 2026-09-01 | `task3-v3` | EDA-1 + EDA-2 (`docs/04` G0–G3) | Clarification + data-quality finding | Reproduce/ปิดค่าที่ยังไม่ถูกวัดของข้อ 3–6 บน `S0∪S1` (EDA ไม่แตะ `S2_SEALED`) — reconciliation, session taxonomy, calendar_derived (241 วัน), cutoff/short-session/lag-bar mechanics, closing_label vs official close, XD_UNKNOWN count และ `f0c_ca_window_open` prevalence ตรงตามข้อ 5 ส่วนใหญ่ผลตรงกับ protocol เดิม ยกเว้น (1) circuit breaker regime A แก้จาก 1 เป็น 2 วัน fail (ข้อ 4.5) (2) `f0c_ca_window_open` prevalence จริง = 27.2%/27.8% (ADVANC/KBANK) เกินเพดาน imputation 20% ข้อ 5.12 (3) `F1h` ACF อ่อน บันทึกเป็น weak-evidence hypothesis ตามข้อ 2.10 · รายละเอียดเต็มใน `src/task3/versions3/eda/EDA_REPORT.md` | เปลี่ยน visibility ของ row-level target/feature EDA v3 จาก `NOT_OPENED` เป็น `OPENED_ZONE_A_ONLY_FOR_DATA_AUDIT` (`S0` + `S1` prefix ถึง `2023-07-13`); `S2_SEALED` ยังคง `SEALED_NEVER_OPENED` | `PENDING_OWNER_REVIEW` (dividend-amount patch สำหรับ `f0c_ca_window_open` ยังไม่ apply เข้า I4 pinned — ดู open items ในรายงาน) | `PENDING_FREEZE` |

| 2026-09-02 | `task3-v3` | ข้อ 4.4, 4.5 (implementation) | Implementation record | เพิ่ม **completeness policy registry** (`registries/completeness_policy.json` + one-shot builder + pin ใน frozen config) เพราะข้อ 4.5 สั่งให้ modal count/threshold ถูก *บันทึก* ไม่ใช่ hardcode และ config ห้ามเก็บ threshold · modal ที่วัดได้จาก I1/I2 ก่อน seal ตรงตารางข้อ 4.5 (regime A 25, regime B 28) · config hash เปลี่ยนตามการเพิ่ม pin | ใช้เฉพาะ bar count ก่อน seal boundary; ไม่เปลี่ยน visibility | `PENDING_OWNER_REVIEW` | `PENDING_FREEZE` |
| 2026-09-02 | `task3-v3` | ข้อ 12.1, 12.3 (implementation) | Implementation record | (1) Parquet type ของ artifact ประกาศใน `schemas.ARROW_BY_FAMILY` แทนการให้ pyarrow infer — decimal ที่ infer จะเปลี่ยน precision ตามค่าที่มีจริง ทำให้ artifact คนละ run มี type ไม่ตรงกัน (2) สร้าง `requirements-lock-task3-v3.txt` + `.sha256` sidecar: pin SHA-256 ของ 25 distribution จาก environment ที่ผลิต artifact (CPython 3.11.15 / macOS arm64) ตรวจผ่าน `pip install --require-hashes` (3) สร้าง `src/task3/versions3/records/` พร้อม README, `validation_ledger.jsonl` และ `blind_prediction_ledger.jsonl` เปล่า · `freeze_record.yaml` ยังไม่สร้างโดยตั้งใจ เพราะการมีอยู่ของมันคือประตูของ `confirm-predict` | ไม่เปลี่ยน visibility · ไม่มีการอ่านข้อมูลเพิ่ม | `PENDING_OWNER_REVIEW` | `PENDING_FREEZE` |
| 2026-09-02 | `task3-v3` | ข้อ 3.3 (กฎที่ 7 ใหม่) + sync 03a ข้อ 5.4, 5.7, 5.12 | Clarification + data-quality correction | ยุบป้าย benefit sign ที่ติดกันสองวันทำการเป็นเหตุการณ์เดียว (ex-date = วันแรก) · `XD_UNKNOWN` ใน `S1` 10 วัน → **0 วัน** ต่อ symbol · imputation `f1_dret_60d` 49.7% → 1.7%, `f1_gap_sd22` 20.1% → 2.0% และไม่มีตัวใดเกินเพดาน 20% อีก · ไม่แตะ bytes ของ I4 ไม่ต้องสร้าง split registry ใหม่ (E1–E4 ไม่ใช้ CA) · ผลข้างเคียง: `f0c_ca_window_open` เป็นค่าคงที่ `0` และ build report รายงาน zero-variance feature | หลักฐานโครงสร้าง + ราคาปิด อ่านเฉพาะ `S0∪S1` ผ่าน bounded reader · **incident:** ระหว่างสืบสวนมีการอ่าน I4 ตรงจากไฟล์โดยไม่ผ่าน bounded reader ทำให้เห็น XD date/dividend amount ในหน้าต่างที่ seal (metadata ไม่ใช่ราคา/label) — ไม่มี artifact ใดพกข้อมูลนั้นและข้อสรุปยืนได้ด้วยข้อมูลก่อน seal ล้วน · บันทึกใน `records/incident_ledger.jsonl` · `S2_SEALED` คง `SEALED_NEVER_OPENED` | `OWNER_APPROVED` (`2026-09-02`); `CLAUDE_REVIEW_PENDING` | `PENDING_FREEZE` |
| 2026-09-02 | `task3-v3` | ข้อ 3.1, 3.6, 3.9, 4.2, 4.3, 4.5 + Prediction Spec ข้อ 3.1, 7.1 | **Leak remediation** (cross-team data/split change, owner-confirmed) | (1) $c_t$ อ่านจาก session-schedule registry + `trade_date` เท่านั้น เลิก derive จาก $\max(\operatorname{bar\_end})$ (2) เพิ่ม exclusion **E4** — ปิดเร็วโดยไม่มี schedule → ตัดวัน + fallback ชั้น 3 (3) I1–I3 ย้ายไป point-in-time snapshot ที่ row group ไม่คร่อม seal boundary ต้นฉบับไม่ถูกแก้ (4) ขอบเขตวันเป็น argument บังคับและถูก push เข้า Parquet scan; เปิด sealed window ต้องใช้ token ที่มีเหตุผล+ผู้อนุมัติ (5) I4 ตัดตาม `event_date` และ withhold บล็อกสรุปคร่อม window (6) EDA เลิกรับพารามิเตอร์ `seal` (7) session-taxonomy gate ย้ายไปหลัง destructive cutoff (8) เพิ่ม `tests/test_task3_v3_seal.py` (FULL/TRUNCATED + future-metadata perturbation) และเพิ่ม pytest เข้า CI | `S2_SEALED` คง `SEALED_NEVER_OPENED` — ยังไม่มี train/model selection จึงไม่มี artifact ที่ปนเปื้อน (บันทึกเหตุการณ์ในข้อ 3.9 และใน `seal.s2_visibility_basis` ของ split registry) · S1 eligible 1,123 → **1,121** ต่อ symbol; `n_label_covered` และ reconciliation ข้อ 3.5/3.8 ไม่เปลี่ยน | `OWNER_CONFIRMED_SCOPE`; `CLAUDE_REVIEW_PENDING` | `PENDING_FREEZE` |
| 2026-09-02 | `task3-v3` | ข้อ 7–8, 10.2–10.3, 11.3, 12.3 | M7–M8 implementation + protocol consistency correction | เพิ่ม append-only validation ledger, baseline `C00–C04`, 24-block OOF runner, fitted-model leakage gates, row losses, metric panel และ mandatory slices · แก้ implementation ของ signed error ให้ตรง protocol `P-P_hat` · governed runs 10 PASS (510 rows/run), เก็บ 1 INVALID infrastructure attempt แบบ append-only; C04 มี RMSE ต่ำสุดทั้งสอง symbol แต่ยังไม่เลือก champion ก่อน M9 | เปิดเฉพาะ `S0/S1` สำหรับ governed baseline development; `S2_SEALED` คง `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `OWNER_APPROVED` (`2026-09-02`); `CLAUDE_REVIEW_PENDING` | ledger commits `3f84667`…`3f66b75`; source/tests `88653b4`; docs คือ commit ที่มีแถวนี้ |
| 2026-09-02 | `task3-v3` | ข้อ 9–11, 12.2–12.3 | M9 implementation + first governed candidate run | เพิ่ม candidate registry/factory `C05–C19`, 24-block candidate fit, fold-local paired stationary bootstrap 10,000/block 22, eligibility/selection, DM–HLN/Holm API และ M9 G3/G4/G5 · รัน `C05 / ADVANC / A` จริง 510 OOF rows: `RMSE=1.2279`, `R²_OS=2.43%`, 95% CI `[-0.58%, 5.95%]`; G3/G4/G5 ผ่านแต่ CI คร่อมศูนย์จึง `INCONCLUSIVE` และไม่ใช่ champion | เปิดเฉพาะ `S0/S1` สำหรับ governed C05 development; `S2_SEALED` คง `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `OWNER_APPROVED` (`2026-09-02`); `CLAUDE_REVIEW_PENDING` | source/tests `58823a8`; run `20260902T164733Z-develop-8e6b70e7`; ledger ACCESS 23 → OUTCOME 24; docs/ledger คือ commit ที่มีแถวนี้ |
| 2026-09-03 | `task3-v3` | ข้อ 1.6, 10.3, 11.3 | Integrity incident — validation-ledger commit cadence | ADVANC C06–C08 และ KBANK C05–C08 รันครบ 7 tuples และ ledger append ถูกต้องก่อนเปิด metric แต่ records 25–38 ไม่ได้ commit ก่อน config ถัดไปตามข้อ 11.3 และถูก commit รวมใน `cb959d7` หลังรันทั้งคิว; เก็บ algorithmic outcomes/artifacts เดิมแบบ immutable, append incident หนึ่ง record ต่อ RUN_ID และ `QUARANTINED` ทั้ง 7 runs จาก champion selection; ไม่ลบ/แก้ validation ledger และไม่อนุมัติ rerun | เปิด S1 OOF metric ของ 7 tuples แล้ว; `S2_SEALED` คง `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `OWNER_APPROVED_INTERIM_QUARANTINE` (`2026-09-03`); final disposition และ `CLAUDE_REVIEW` ยัง pending | incident `GOV-11.3_LEDGER_COMMIT_CADENCE`; affected batch commit `cb959d7`; incident/docs คือ commit ที่มีแถวนี้ |
| 2026-09-03 | `task3-v3` | ข้อ 1.6, 10.3, 11.3 | Incident final disposition — validation-ledger commit cadence | owner ปิด incident `GOV-11.3_LEDGER_COMMIT_CADENCE` เป็น **procedural deviation** ที่ไม่กระทบ row, prediction, metric, gate, hash หรือ sealed data · ACCESS ทั้ง 7 records ถูก append+fsync ก่อนงาน OOF จริงและ OUTCOME ผูกด้วย `identity_sha256` ครบ สิ่งที่พลาดคือ Git commit boundary อย่างเดียว · ยก `QUARANTINED` ออกและคืนสิทธิ์ทั้ง 7 outcomes เข้า champion selection โดยไม่แก้ผลเดิมและไม่อนุมัติ rerun · incident ยังเปิดเผยถาวร และ governed run ต่อจากนี้ต้อง commit ledger ทุก config | ไม่เปิดข้อมูลเพิ่ม; `S2_SEALED` คง `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `OWNER_APPROVED_FINAL_DISPOSITION` (`2026-09-03`) | disposition record ใน `records/incident_ledger.jsonl` commit `4efe37f`; docs คือ commit ที่มีแถวนี้ |
| 2026-09-03 | `task3-v3` | ข้อ 5.14, 11.2, 12.1 + 03a ข้อ 5.9, 5.10 | Dependency approval + F2/F3 implementation (unblock `C09–C19`) | (1) pin `I6`/`I7` = BBL/KTB 10m bars เข้า point-in-time snapshot ด้วย row-group zoning เดียวกับ `I1–I3` และอ่านผ่าน `BAR_COLUMNS` จึงยัง withhold volume (2) `PyWavelets==1.9.0` เป็น Task 3-only dependency ใน `src/task3/requirements_task3.txt` ใหม่ + hash pin ใน v3 lock ไม่แตะ shared `requirements.txt` (3) implement `F2` โดยตัด peer bar ทุกวันด้วย $c_t$ ของ **symbol เป้าหมาย** และเก็บวันที่ peer ไม่มีข้อมูลเป็นแถว `NaN` ชัดเจน จึงไม่มี session close ของ peer เข้ามา (4) implement `F3` เป็น causal wavelet `16/db2/J=2/symmetric` ชุดเดียวไม่มี search (5) `NC4` เลิก defer แล้วตรวจจริงทั้ง wavelet FULL-vs-TRUNCATED และ peer-XD proxy diagnostic · build+audit `FS2` (KBANK) และ `FS3` (ADVANC+KBANK) verdict `PASS` ทั้งคู่ blocking failures = 0 | เปิดเฉพาะ `S0/S1` ผ่าน bounded reader; peer snapshot ไม่เปิด `S2_SEALED` ซึ่งคง `SEALED_NEVER_OPENED` | `OWNER_APPROVED` (`2026-09-03`); `CLAUDE_REVIEW_PENDING` | source/tests `35f2253`; builds `20260903T050154Z` / `20260903T050456Z`; audits `20260903T050227Z` / `20260903T050541Z`; docs คือ commit ที่มีแถวนี้ |
| 2026-09-03 | `task3-v3` | ข้อ 11.1 | `H*` pin (mechanical, pre-registered rule) | ใช้กฎข้อ 11.1 ตรง ๆ บน pooled OOF `RMSE_raw` ของ `C11` เทียบ `C12` → `ADVANC` `H*=B` (1.1930654 < 1.1984884) และ `KBANK` `H*=A` (0.4996620 < 0.5065750) · ส่วนต่าง 0.0054 และ 0.0069 บาท มากกว่า tie band $10^{-6}$ จึงไม่เข้า tie-break · ตรึงถาวรก่อนรัน `C13–C19` ห้ามคำนวณใหม่ | ใช้ OOF metric ของ `C11`/`C12` ที่เปิดแล้วเท่านั้น; `S2_SEALED` คง `SEALED_NEVER_OPENED` | `PRE_REGISTERED_RULE_APPLIED`; `OWNER_REVIEW_PENDING` | ledger `access_seq` 44/46 (ADVANC) และ 48/50 (KBANK); docs คือ commit ที่มีแถวนี้ |
| 2026-09-03 | `task3-v3` | ข้อ 11.1–11.3 | Governed candidate ladder complete (`C09–C19`) | รัน 20 governed develop runs ต่อจาก `C08`: `C09`/`C10` (KBANK, FS2), `C11`/`C12` (ทั้งสอง symbol, FS3), ตรึง `H*` แล้ว `C13`–`C19` ที่ `H*` โดยรัน ADVANC ก่อน KBANK ทุก config · ทุก run ได้ **510 OOF rows** และ `T10-G3/G4/G5` `PASS` · **commit validation ledger ที่ per-config boundary ทุกตัว** ตามข้อ 11.3 ที่ incident เดิมพลาดไป · registry ที่ applicable เต็มพอดี KBANK `C00–C19` 20/20 และ ADVANC 18/18 จึงถึง stop rule ข้อ 11.2 · candidate 28 outcomes = `DEV_ELIGIBLE` 14, `INCONCLUSIVE` 11, `NOT_SUPPORTED` 3 · point estimate ดีที่สุด ADVANC `C08/B` RMSE 1.1839 (`R²_OS` 9.28%) และ KBANK `C15/A` RMSE 0.4827 (`R²_OS` 12.94%) · `C19` ANN แพ้ `B0` ทั้งสอง symbol โดย 18/24 และ 13/24 fit blocks ชน `max_iter` — บันทึกตามที่รัน ไม่ tune เพราะข้อ 11.2 ห้ามเลือก iteration จาก OOF | เปิดเฉพาะ `S0/S1` OOF metric; `S2_SEALED` คง `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `OWNER_APPROVED_SCOPE` (`2026-09-03`); **selection/freeze ยังไม่เริ่ม** รอ owner review ผลชุดนี้ | runs `20260903T051526Z`…`20260903T052512Z`; ledger `access_seq` 39–78; ledger commits `8a9b26a`…หนึ่ง commit ต่อ config; docs คือ commit ที่มีแถวนี้ |
| 2026-09-03 | `task3-v3` | ข้อ 9.1, 11.4 | Champion selection + freeze (**ประตู 6→7 ผ่าน**) | implement selection เป็น one-shot governed builder `pipeline/govern/freeze.py` + `records/build_freeze_record.py` ไม่เพิ่ม stage เพราะข้อ 12.2 ตรึง stage list · selection อ่าน score artifact ที่ปิดผนึกแล้วอย่างเดียว ไม่ refit ไม่ rescore · fail closed 4 ทาง: ladder ไม่ครบ, OOF ไม่ครบ 510 แถว, quarantine ไม่มี disposition (สำคัญเพราะ champion ของ ADVANC อยู่ในชุดที่เคย quarantine), artifact digest ไม่ตรง · ผล: **ADVANC `C08/B`** Ridge `FS1` RMSE 1.1839287 `R²_OS` 9.28% และ **KBANK `C15/A`** Extra Trees `FS3` RMSE 0.4827046 `R²_OS` 12.94% · eligible ฝั่งละ 7 · margin 0.0032024 และ 0.0032638 บาท ไม่เข้า tie-break · เขียน `freeze_record.yaml` write-once | ใช้ OOF metric ที่เปิดแล้วเท่านั้น; `S2_SEALED` คง `SEALED_NEVER_OPENED` ณ เวลา freeze; blind `NOT_STARTED` | `OWNER_APPROVED` (`2026-09-03`) · หลังจุดนี้ข้อ 1.7/3.9 ห้ามเปลี่ยน champion/feature/hyperparameter/threshold/selection rule จากสิ่งที่เห็นภายหลัง | source/tests `9823aa9`; freeze record `5839cba` sha256 `0778ea87…c25bd8b8`; ledger head 78 records; docs คือ commit ที่มีแถวนี้ |
| 2026-09-03 | `task3-v3` | ข้อ 10.2–10.3 | `NC3` shifted-target control + incident ลำดับ | implement placebo runner (`runner.run_nc3_placebo`, `records/build_nc3_control.py`) และ `run_role` ใน validation ledger ตามที่ข้อ 10.2 บังคับ · รัน 20 circular shift ต่อ symbol (22k วัน, k=1…20) refit ครบ 24 blocks ให้คะแนนบน OOF 510 แถวชุดเดิม · **placebo 40/40 เป็น `NOT_SUPPORTED` ไม่มีตัวไหน `DEV_ELIGIBLE` และไม่มีตัวไหน pooled `R²_OS` เป็นบวก** — ADVANC champion +9.282% เทียบ placebo ดีที่สุด −0.910%, KBANK +12.944% เทียบ −0.258% · `NC3_SHIFTED_TARGET` = `PASS` ทั้งสอง symbol ทำให้ `NC1`–`NC4` ครบ · **incident `GOV-10.3_NC_BEFORE_FREEZE`**: freeze record ถูกเขียนตอน NC3 ยัง `NOT_APPLICABLE` ซึ่งข้อ 10.3 ไม่อนุญาต · แก้โดยรัน NC3 ทันทีแทนการเขียนทับ record ที่ immutable เพราะ NC3 เปลี่ยนอันดับข้อ 9.1 ไม่ได้ ทำได้แค่ทำให้ champion `INVALID` และมันผ่าน | เปิดเฉพาะ placebo OOF metric ของ champion ทั้งสอง; `S2_SEALED` คง `SEALED_NEVER_OPENED`; blind `NOT_STARTED` | `OWNER_APPROVED` (`2026-09-03`) สำหรับการรัน · incident ยัง `PENDING_OWNER_FINAL_DISPOSITION` | source/tests `09d4aca`; results/incident `65656f2`; ledger 158 records โดย 80 เป็น `run_role=negative_control`; docs คือ commit ที่มีแถวนี้ |

### 2. Objective, Economic Hypotheses & Null

งานวิจัยที่รองรับหัวข้อนี้อยู่ใน
[Economic-Mechanism Research Note](../research/section2_economic_mechanism_research.md) ซึ่งเป็นเหตุผลให้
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

สมการนี้ใช้บนแถวปกติและ `FALLBACK_RW` · เมื่อ common fallback เป็น
`FALLBACK_PREVCLOSE` ให้ operational `B0` ส่ง $\widehat P^{B0}_{s,t}=P_{s,t-1}$ ตามข้อ 4.5
และ 7.2 เพื่อให้ทุก model ใช้ข้อมูลและ fallback เดียวกัน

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
     {\sum_{t\in D_s}(P_{s,t}-\widehat P^{B0}_{s,t})^2}
$$

$R^2_{OS,s}>0$ หมายถึง candidate มี out-of-sample SSE และ `RMSE_raw` ต่ำกว่า operational `B0`
บนวันเดียวกัน · ตัวส่วนเท่ากับ $(P-L)^2$ บนแถวปกติ/`FALLBACK_RW` และใช้ actual previous-close
loss บน `FALLBACK_PREVCLOSE`; ถ้าตัวส่วนเป็นศูนย์ให้รายงาน `NA` ตามข้อ 8 ·
$R^2_{OS,s}=0.02$ เทียบเท่าลด RMSE ประมาณ $1-\sqrt{0.98}\approx1.01\%$ ·
**ห้ามใช้ ordinary price-level $R^2$, in-sample $R^2$ หรือ `RMSE_snap` แทนเกณฑ์นี้**

#### 2.4 Primary predictive hypothesis and decision states

ลงทะเบียน primary hypothesis หนึ่งแบบ แต่สร้างสอง decision instances:

> **H-P1(s):** บน Gold/SETSMART chronological out-of-sample evaluation population ที่ตรึงในข้อ 3,
> 6 และ 9 champion ซึ่งถูกเลือกภายใน model registry และ budget ที่ตรึงไว้ ลด `RMSE_raw` จาก
> operational `B0_RW` ตามข้อ 7 ได้อย่าง practically significant และ temporally stable สำหรับ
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

Prediction Specification ข้อ 8.3 ถูก sync ให้ลิงก์กลับมาที่ decision states นี้แล้ว · รายละเอียด
confidence interval, resampling และ statistical inference ยังต้องตรึงในข้อ 9 ก่อน freeze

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
ออกจาก extreme-pressure state ต้อง estimate จาก training portion เท่านั้นและ freeze ภายใน fit block:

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

| # | Input | Path | Role | SHA-256 (2026-09-02) |
|---:|---|---|---|---|
| I1 | 10m feature bars — ADVANC | `data/final_data/task3-v3-pit-snapshot/ADVANC_10M_20170412_20260828.parquet` | feature source เดียว | `2faf7956…0a7f27d9` |
| I2 | 10m feature bars — KBANK | `data/final_data/task3-v3-pit-snapshot/KBANK_10M_20170407_20260828.parquet` | feature source เดียว | `06ad9a0a…d82e7dbe15` |
| I3 | Daily official label | `data/final_data/task3-v3-pit-snapshot/master_prices_v1_1.parquet` | target $P_{s,t}$ เดียว | `1a9ef508…c6e6be735e` |
| I4 | Corporate-action ledger | `data/processed/reconciliation/20260829T164000000000Z/corporate_action_ledger.json` | XD/dividend flag สำหรับ overnight feature · ตัดตาม `event_date` ที่ boundary | `6e4e495b…59d1687` |
| I5 | Official holiday calendar | `data/final_data/master-data-10m-v3/official_calendar/set_holidays_2022_2026.csv` | holiday reference `2022-01-03` → `2026-08-28` | `166cd753…c864bc02` |

**I1–I3 เปลี่ยนเป็น point-in-time snapshot `2026-09-02`** (leak remediation ข้อ 3.9)
· แถวและ schema เหมือนไฟล์ต้นทางทุกประการ ต่างกันแค่การจัด row group ให้ไม่มีกลุ่มใด
คร่อม seal boundary · ต้นทางเดิม (`master-data-10m-v3/…`, `master-prices-v1-1/…`)
**ไม่ถูกแก้ไข** และยังเป็น lineage ที่อ้างอิงได้ · digest ต้นทางก่อน/หลัง build,
ตาราง row group และ boundary บันทึกใน
`src/task3/versions3/registries/pit_snapshot_manifest.json` · สร้างซ้ำด้วย
`python -m src.task3.versions3.pipeline.io.snapshot` แล้วตรวจด้วย
`snapshot.verify_snapshot()` ซึ่ง assert สามข้อ: ต้นทางไม่เปลี่ยน, snapshot มีแถวและ
schema เท่าเดิม, และไม่มี row group คร่อม boundary

**ห้ามใช้:** ไฟล์ต้นทางของ I1–I3 โดยตรง (ต้องผ่าน snapshot), `secondary_stock/` ของ 10m
contract, ไฟล์ CSV ทั้งหมด, `master-prices-v1-1-splits` (ข้อ 1.8), artifact ใด ๆ ของ v1/v2
และ reconciliation snapshot อื่นนอกจาก I4 · การเปลี่ยน snapshot ต้องทำตาม data snapshot
policy ในข้อ 1.4 · hash เต็มบันทึกใน split registry artifact (ข้อ 3.9)

**Registry artifact ที่ pin คู่กัน:**

| Registry | Path | Role |
|---|---|---|
| split (+ fold) | `src/task3/versions3/registries/split_registry.json` | ข้อ 3.10 และ 6.12 · split/fold pin hash เดียวกัน |
| feature | `src/task3/versions3/docs/feature_registry.yaml` | 03a ข้อ 5.5 |
| session schedule | `src/task3/versions3/registries/session_schedule_registry.json` | **แหล่งเดียวของ $c_t$** (ข้อ 4.2) · ปัจจุบัน `special_sessions: []`, `special_sessions_status: NO_POINT_IN_TIME_SOURCE` |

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
5. **ห้ามทำ multiplicative price adjustment ใด ๆ — เป็น decision ไม่ใช่ finding** (แก้
   `2026-09-02`) · corporate action จัดการที่ระดับ feature และ flag เท่านั้นตามข้อ 6 ด้านล่าง
   ดังนั้นกฎนี้ยืนได้ด้วยตัวเองโดยไม่ต้องมีหลักฐานว่า raw = adjusted

   > เดิมข้อนี้อ้าง `adjusted_price_parity = PASS` จาก I4 บน 1,369 แถว/symbol เป็นเหตุผล ·
   > 1,369 = `S1` (1,124) + หน้าต่างที่ seal (242) บวกเศษ verdict นั้นจึงเป็นข้อความเกี่ยวกับ
   > แถวใน `S2_SEALED` และ `loaders.load_ca_ledger` withhold มันในการอ่านแบบ pre-seal
   > (ข้อ 3.9) · reconciliation snapshot เก็บไว้แต่ **ค่าสรุป** ไม่ได้เก็บ series raw/adjusted
   > รายแถว การ re-derive แบบ bounded จึงต้องดึง adjusted series ใหม่
   >
   > **ตัดสินแล้ว: ไม่ re-derive ก่อน freeze** เพราะไม่มีกฎใดใน protocol พึ่งผลนั้น —
   > no-adjustment ถูกบังคับโดยข้อ 6 อยู่แล้ว · `adjusted_price_parity` ถูกลดสถานะเป็น
   > **diagnostic ที่ยังตรวจไม่ได้** ห้ามอ้างเป็น acceptance evidence · ถ้าภายหลังต้องการ
   > หลักฐานจริง ให้คำนวณบน `S0∪S1` เท่านั้น หรือรอเปิด sealed window ตามข้อ 3.9
6. `decision: do_not_rewrite_raw_or_adjusted_series` ของ ledger เป็นข้อผูกพัน — ห้ามแก้ราคาใน I1–I3
   ทุกกรณี corporate action จัดการที่ระดับ feature และ flag เท่านั้น

การจับคู่ XD กับ amount ต้องทำแบบ exact date + symbol เท่านั้น ห้าม fuzzy match ข้ามวัน · จำนวนวัน
ที่ลงเอยเป็น `XD_UNKNOWN` ต้องรายงานเป็น coverage statistic ในข้อ 8

**7. การยุบป้าย benefit sign ที่ติดกัน (เพิ่ม `2026-09-02`)** — SETSMART ติดป้าย XD **สองวันทำการ
ติดกันต่อการจ่ายปันผลหนึ่งครั้ง** ส่วน `yahoo_chart.events` บันทึกเหตุการณ์เดียวที่วันแรก ·
ก่อนกฎนี้ การจับคู่วันต่อวันจึงผลิต "วัน XD ที่ไม่มี amount" ขึ้นมาหนึ่งวันต่อการจ่ายปันผลทุกครั้ง
แล้ว fail-closed ข้อ 4 กับ 03a ข้อ 5.4 ก็ปิด daily feature ทุกตัวที่ window คลุมวันนั้น · ผลคือ
imputation ของ `f1_dret_60d` สูงถึง **49.7%** ใน `S1` — มาจาก **ป้ายที่ถูกติดซ้ำ ไม่ใช่ข้อมูลที่หายไป**

กฎที่ตรึง: ป้าย benefit sign ที่เป็น **วันทำการติดกันพอดีสองวัน** และ **วันแรกจับคู่ `dividend_amount`
แบบ exact date ได้** ถือเป็น **เหตุการณ์เดียว** โดย ex-date คือ **วันแรก** และวันที่สอง
`is_xd = FALSE` · cluster ที่ยาวไม่เท่ากับสองวัน หรือวันแรกไม่มี amount ให้คงพฤติกรรมเดิมทุกวัน
(`XD_UNKNOWN` ตามข้อ 4) — **fail closed กับรูปแบบที่ยังไม่เคยพิสูจน์** · กฎนี้ไม่ใช่ fuzzy match:
amount ยังผูกกับวันของตัวเองแบบ exact เหมือนเดิม สิ่งที่ยุบคือป้ายซ้ำ ไม่ใช่การย้ายตัวเลขข้ามวัน

หลักฐาน (อ่านผ่าน reader ที่มีขอบเขต ก่อน seal boundary ทั้งหมด): ทั้งสอง symbol มีป้าย 20 วัน =
**10 cluster · ยาว 2 วันทุก cluster · amount อยู่วันแรก 10/10** ไม่มีข้อยกเว้น · ราคาปิดทางการ
ยืนยันว่าวันแรกคือ ex-date จริง — ค่าเฉลี่ย $(\Delta P + \delta)$ ที่วันแรก `+0.92` (ADVANC) /
`+2.31` (KBANK) เทียบกับวันที่สอง `+3.77` / `+3.50` · หลังใช้กฎนี้ `XD_UNKNOWN` ใน `S1` = **0 วัน**
ทั้งสอง symbol และไม่มี feature ใดเกินเพดาน imputation 20% ข้อ 5.12 อีก · **ผลข้างเคียงที่ต้องรายงาน:**
`f0c_ca_window_open` กลายเป็นค่าคงที่ `0` ทั้ง sample (ดู 03a ข้อ 5.7)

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
| E4 | session จบก่อน `scheduled_close(t)` โดยไม่มีรายการใน session-schedule registry | เมื่อ $c_t$ ไม่ขยับตาม bar แท่งสุดท้ายที่รอด A1 คือแท่งสุดท้ายของ session = ราคาปิด |

> **E4 เพิ่ม `2026-09-02` (leak remediation).** เดิม $c_t$ ถูกเลื่อนตาม
> $\max(\operatorname{bar\_end})$ ของวันนั้น — ค่าที่คำนวณไม่ได้ ณ เวลา $c_t$
> Prediction Spec ข้อ 3.1 เปลี่ยนเป็น schedule-driven แล้ว การเลื่อน cutoff จึงหายไป
> และวันที่ปิดเร็วโดยไม่ได้ประกาศต้อง **ตัดทั้งวัน** แทน · observed close ยังคำนวณอยู่
> แต่ใช้ได้อย่างเดียวคือตัดวันออก ห้ามเข้า $c_t$, feature หรือ flag ใดที่ถึงโมเดล
> (03a ข้อ 5.13)
>
> **ผลต่อจำนวนวัน:** `2021-03-31` (จบ 15:40) และ `2025-03-28` (จบ 14:10) ทั้งสอง symbol
> อยู่ใน `S1_GOLD_DEV` ทั้งคู่ · S1 eligible **1,123 → 1,121 ต่อ symbol**
> `n_label_covered` ไม่เปลี่ยน (E4 ไม่ใช่ E1) การ reconcile กับข้อ 3.5/3.8 จึงยังตรง
> · `S0`, `S2` ไม่กระทบ · E4 ประเมินไม่ได้ใน `S2_SEALED` เพราะต้องอ่านค่าราย row
> จะประเมินตอนเปิด sealed window ตามข้อ 3.9
>
> `2021-03-31` เป็นเหตุผลว่าทำไม fail closed ต้อง explicit: lag = 1 แท่ง ซึ่งอยู่ใน
> เพดาน 6 แท่งของข้อ 4.4 ถ้าปล่อยให้ ladder จัดการเอง วันนั้นจะผ่านทุก gate
> ขณะที่ forecast origin ถืออยู่คือราคาปิด

**จำนวนแท่งน้อยไม่ใช่เงื่อนไข exclusion** — สอดคล้องกับ Prediction Specification ข้อ 3.1 ที่พบว่า
มี 15 วันที่แท่ง ≤ 28 แต่มีเพียง 2 วันที่ session จบเร็วจริง · วันข้อมูลไม่ครบได้ flag
`DATA_INCOMPLETE` และอยู่ใน main population ต่อไป

แถวที่ยังอยู่ใน population พร้อม flag บังคับ (ข้อ 8 ต้องรายงานเป็น slice แยกทุกตัว):

| Flag | ความหมาย | ผลต่อ cutoff |
|---|---|---|
| `SHORT_SESSION` | ปิดเร็วและ **ประกาศล่วงหน้า** ใน session-schedule registry | `scheduled_close − 10 นาที` |
| `SHORT_SESSION_UNSCHEDULED` | ปิดเร็วโดย **ไม่มี** รายการใน registry | ไม่ขยับ (`15:59:00`) · แถวถูกตัดด้วย E4 |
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

จำนวน 907/910 ของ `S0` ในข้อ 3.8 คือ label-covered population ก่อน warm-up · fit population ของ
Model A ต้องใช้เฉพาะแถวที่ผ่าน E3 และอยู่ใน model-ready sample จึงเพิ่ม **847 แถวสำหรับ ADVANC**
และ **850 แถวสำหรับ KBANK** ตาม split registry; ห้ามสร้าง 60 แถวแรกกลับเข้ามาเพื่อให้ตรงตัวเลขก่อน E3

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

> **Remediation `2026-09-02` — การบังคับ seal เปลี่ยนจากธรรมเนียมเป็นโครงสร้าง**
>
> ปัญหาที่พบ: reader ทุกตัวโหลดไฟล์ทั้งก้อนด้วย `to_pandas()` **ก่อน** แล้วค่อยกรอง
> วันที่ · ขอบเขตเป็น argument ที่มีค่า default เป็น "ทั้งหมด" · I1–I3 เก็บเป็น
> Parquet **row group เดียว** ซึ่งอ่านบางส่วนไม่ได้ ดังนั้นการอ่าน column ใดก็ตาม
> decode ค่าใน `S2_SEALED` เข้าหน่วยความจำเสมอ · และ EDA อ่าน corporate-action ledger
> ทั้งก้อนซึ่งมี event ถึง `2026-08-20`
>
> สิ่งที่เปลี่ยน:
>
> 1. **ขอบเขตเป็น argument บังคับ** — `pipeline/seal.py` เป็นที่เดียวที่นิยาม boundary
>    `resolve_bound()` ปฏิเสธการอ่านที่ไม่ระบุขอบเขต และปฏิเสธขอบเขตที่เลย
>    `2025-08-25` เว้นแต่มี `SealedAccess` token ที่ต้องมีเหตุผลและผู้อนุมัติเป็น
>    ข้อความจริง
> 2. **ขอบเขตถูก push เข้า scan** — loader ส่ง `filters=[("trade_date","<=",bound)]`
>    ให้ Parquet แทนการกรองหลัง materialise
> 3. **Snapshot ที่แยก row group** — `data/final_data/task3-v3-pit-snapshot/`
>    คือสำเนา I1–I3 ที่ **แถวและ schema เหมือนเดิมทุกประการ** แต่เขียนใหม่ให้
>    ไม่มี row group ใดคร่อม boundary · pre-seal read จึง prune row group ของ
>    `S2_SEALED` ทิ้งโดยไม่เปิดอ่าน · ไฟล์ต้นฉบับ **ไม่ถูกแก้ไข** และ digest
>    ก่อน/หลัง build บันทึกไว้ใน `registries/pit_snapshot_manifest.json`
> 4. **I4 ถูกตัดตามวันที่ event** — `load_ca_ledger` ทิ้ง event หลัง boundary และ
>    withhold บล็อกสรุปที่คำนวณคร่อม window (`adjusted_price_parity` เทียบ 1,369 แถว
>    ต่อ symbol = S1 + ปีที่ seal) · การมีอยู่ของ XD ในหน้าต่างที่ seal ก็เป็นข้อมูล
>    ราย row ของหน้าต่างนั้น
> 5. **EDA ไม่มีทางลัด** — `eda/common.py` ตัดพารามิเตอร์ `seal` ออกทั้งหมด
>    ไม่มีวิธีเขียนคำสั่งที่แปลว่า "เอา sealed row มาด้วย"
>
> **สถานะของ `S2_SEALED` หลัง remediation: `SEALED_NEVER_OPENED` ตามเดิม**
>
> reader ชุดเก่า materialise ค่าใน sealed window จริง แต่ยังไม่มี training และยังไม่มี
> model selection ในสาย v3 จึงไม่มี model, metric, plot, threshold หรือ selection
> decision ใดที่ถูกสร้างจากค่าเหล่านั้น — ไม่มี artifact ที่ปนเปื้อน · owner ยืนยัน
> `2026-09-02` ให้คง attestation เดิมและบันทึกเหตุการณ์นี้ไว้แทนการเผา window
> · บันทึกเดียวกันอยู่ในคีย์ `seal.s2_visibility_basis` ของ split registry
> · **เงื่อนไขที่ทำให้ต้องทบทวนใหม่ทันที:** พบ artifact ใด ๆ ที่ derive จาก sealed row
> (รวม EDA number ที่เผยแพร่ไปแล้ว) หรือมีการ train/select เกิดขึ้นก่อนวันที่นี้

| Window | Visibility status | กติกา |
|---|---|---|
| `S0`, `S1` | `OPENED_GOVERNED_BASELINE_DEVELOPMENT` — `2026-09-02` | C00–C04 fit/OOF score ตาม ledger; ห้ามแก้ registry จากผลที่เห็น |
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
| 2 | อ่าน $\operatorname{scheduled\_close}(t)$ จาก session-schedule registry ด้วย `trade_date` | **ห้ามอ่าน bar ในขั้นนี้** |
| 3 | คำนวณ $c_t=\min(15{:}59{:}00,\ \operatorname{scheduled\_close}(t)-10\text{ นาที})$ | ตาม Prediction Spec ข้อ 3.1 |
| 3b | คำนวณ $\operatorname{observed\_session\_close}(t)$ จาก bar ที่ `session` ∈ {`morning`, `afternoon`} · ถ้าน้อยกว่า $\operatorname{scheduled\_close}(t)$ และไม่มีรายการใน registry → **ตัดวันด้วย E4** | ห้ามใช้ `closing_label` หรือ `intermission` · ค่านี้ตัดวันได้อย่างเดียว **ห้ามย้าย $c_t$** |
| 4 | **ลบ (drop) แถวที่ `bar_end > c_t` ออกจาก DataFrame** | destructive เท่านั้น |
| 5 | availability gate ตามข้อ 4.3 | |
| 6 | หา $\tau^*$ และ $L_{s,t}$ ตามข้อ 4.4 | |
| 7 | คำนวณ feature ตามข้อ 5 | เห็นได้เฉพาะสิ่งที่รอดขั้น 4–5 |
| 8 | join label $P_{s,t}$ จาก I3 | ขั้นสุดท้ายเท่านั้น |

> **ขั้น 2/3 เปลี่ยน `2026-09-02` (leak remediation).** เดิมขั้น 2 คำนวณ
> $\operatorname{session\_close}(t)=\max(\operatorname{bar\_end})$ แล้วขั้น 3 ใช้ค่านั้น
> ตั้ง $c_t$ ผลคือ **cutoff ของวันขึ้นกับ bar ที่จบหลัง cutoff** ตอนนี้ขั้น 2–3 อ่าน
> `trade_date` กับ artifact ที่ pin ไว้เท่านั้น · ขั้น 3b เก็บ observed close ไว้เป็น
> ตัวตัดวัน (E4) ไม่ใช่ตัวตั้ง cutoff · `tests/test_task3_v3_seal.py` ยึดคุณสมบัตินี้ไว้:
> ลบหรือทำลาย bar หลัง cutoff แล้วทุกค่าที่โมเดลเห็นต้องไม่ขยับ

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

**ทุก gate ต้องรันหลังขั้น 4 เท่านั้น** · การตรวจ session taxonomy บน day frame เต็ม
ทำให้ความสำเร็จของ run — และข้อความ error — ขึ้นกับ row หลัง cutoff ซึ่งเป็นข้อมูลที่
run นั้นไม่มีสิทธิ์เห็น (แก้ `2026-09-02`) · A4 สำคัญขึ้นกว่าเดิมเพราะ $c_t$ ไม่ขยับ
ตามการปิดเร็วอีกแล้ว: วันที่ halt 14:10 แท่ง `closing_label` มี `bar_end` ราว `14:20`
ซึ่งผ่าน A1 ที่ `15:59` — A4 กับ E4 คือสองชั้นที่กันไว้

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
| A | ก่อน `2024-03-25` | 25 | **20** | 2 — `2021-04-01`, `2022-04-18` |
| B | ตั้งแต่ `2024-03-25` | 28 | **23** | 1 — `2025-03-28` |

> **แก้ไขจาก EDA-1** (`src/task3/versions3/eda/EDA_REPORT.md`, finding #2): เดิมตารางนี้มีแค่
> `2022-04-18` — reproduce แล้วพบว่า regime A มี **2 วัน fail ไม่ใช่ 1** และ `2021-04-01`
> รุนแรงกว่ามาก: มีเพียง **1 raw bar ทั้งวันและ 0 bar ผ่าน gate A1–A4 เลย** (เทียบกับ `2022-04-18`
> ที่ยังมี 16/20 bar ผ่าน) กระทบทั้ง `ADVANC` และ `KBANK` พร้อมกัน จึงเป็น broker/feed outage
> ไม่ใช่เหตุการณ์เฉพาะหุ้น — fallback ladder ข้อ 4.5 ชั้น 2 ต้องรองรับกรณี `n_bars_before_cutoff = 0`
> ได้จริง ไม่ใช่แค่ต่ำกว่าเกณฑ์

สำหรับวัน `SHORT_SESSION` ที่ **ประกาศล่วงหน้า** ($c_t$ ถูกเลื่อนโดย session-schedule
registry) $\text{expected}(t)$ ต้องคำนวณจากจำนวนแท่งบน grid ที่ควรมีถึง $c_t$ ของวันนั้น
**ไม่ใช่ modal count ของ regime** มิฉะนั้นทุกวันที่ตลาดปิดเร็วตามประกาศจะ trigger circuit
breaker โดยอัตโนมัติ

> **แก้ `2026-09-02`:** `2025-03-28` **ไม่ได้** เข้ากิ่งนี้อีกต่อไป ไม่มีประกาศล่วงหน้า
> สำหรับวันนั้น $c_t$ จึงอยู่ที่ `15:59` และ $\text{expected}(t)$ = modal ของ regime B
> (28) · แถวนั้นเป็น `SHORT_SESSION_UNSCHEDULED` → E4 → fallback ชั้น 3 · ตารางเกณฑ์
> ข้างบนยังถูกต้องในฐานะ *diagnostic ว่าวันไหนต่ำกว่าเกณฑ์* แต่ `2025-03-28` ถูกตัดออก
> จาก population ก่อนถึง circuit breaker แล้ว

**Fail closed สำหรับ `SHORT_SESSION_UNSCHEDULED`:** วันแบบนี้ห้ามใช้ทั้งชั้น 1 (model)
และชั้น 2 (random walk บน $L_{s,t}$) เพราะ $L_{s,t}$ ของวันนั้น **คือ**แท่งสุดท้ายของ
session · ต้องลงชั้น 3 (`FALLBACK_PREVCLOSE`) เสมอ ไม่ว่า lag จะอยู่ในเพดานหรือไม่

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

**อนุญาตสามอย่างตามขอบเขตต่อไปนี้:**

| Transform | เงื่อนไข |
|---|---|
| Standardization (mean/std) | fit จาก training partition ของ fit block เท่านั้น · บันทึกพารามิเตอร์ต่อ fit block |
| Constant imputation | ค่าคงที่ที่ประกาศล่วงหน้าในข้อ 5 ต่อ feature · ห้าม fit จากข้อมูล |
| PCA representation | อนุญาตเฉพาะ configuration `H-M2` ในข้อ 11 หลังสร้าง feature matrix เสร็จ · fit จำนวน components และ loadings จาก training partition ของ **แต่ละ fit block** เท่านั้น · ห้ามเลือกจาก validation |

**ห้าม:** PCA นอก `H-M2`, PCA ในขั้น feature construction, quantile/power transform,
target encoding, imputation ที่เป็นโมเดล, feature selection ที่ดูค่า target และ resampling ในขั้น
fit · ทั้งหมดนี้ตีความยากและเปิดช่องให้ข้อมูล validation รั่วเข้ามาผ่าน statistic ที่ fit ข้ามขอบเขต

**Fit scope:** ทุก learned transform fit จาก **training partition ของ fit block นั้น ๆ เท่านั้น** และ
refit ใหม่ทุก fit block · **ห้าม fit ครั้งเดียวจาก `S1` ทั้งก้อนแล้วใช้ซ้ำ** · สำหรับ Model A ยุค
Silver (`S0`) นับเป็นส่วนหนึ่งของ train set จริง จึงเข้าไปใน fit ด้วย — สำหรับ Model B ไม่เข้า
นี่เป็นความต่างที่ตั้งใจและต้องบันทึกใน manifest ของแต่ละ fit block

ข้อ 10 ต้องมี fit-scope audit ที่ตรวจว่าไม่มี transform ใดเห็นแถวนอก training partition ของ fit block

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

ก่อนเปลี่ยนข้อ 4 เป็น `เสร็จแล้ว` ยังต้องปิด Claude Opus Max review

### 5. Feature Registry & Feature Budget

> **ย้ายไปไฟล์แยกแล้ว → [`03a_feature_registry_task3_v3.md`](03a_feature_registry_task3_v3.md)**
> **สถานะ: `ยังไม่เสร็จ`** · เนื้อหาข้อ 5.1–5.14 ทั้งหมดอยู่ในไฟล์นั้น เลขหัวข้อไม่เปลี่ยน
> ครอบคลุม: symbol dictionary, กฎห้าม leak, causal series, CA adjustment, ตารางสรุป feature,
> F0/F0C/F1/F2/F3 registry, feature budget & drop order, missing-value policy, banned features

### 6. Walk-Forward Validation, Purge/Embargo & Refit Schedule

> **ย้ายไปไฟล์แยกแล้ว → [`03b_walkforward_task3_v3.md`](03b_walkforward_task3_v3.md)**
> **สถานะ: `ยังไม่เสร็จ`** · เนื้อหาข้อ 6.1–6.x ทั้งหมดอยู่ในไฟล์นั้น เลขหัวข้อไม่เปลี่ยน
> ครอบคลุม: scheme, fold table, purge/embargo, validation roles, as-of assertion,
> refit schedule, sealed/deployment refit, registry artifact, ban list

### 7. Required Baselines & Fair-Comparison Rules

> **สถานะ: `ยังไม่เสร็จ`** — normative draft พร้อม review · รอ owner + Claude Opus Max review

หลักฐานและเหตุผลเบื้องหลังข้อ 9–12 อยู่ใน
[Methodology Research Note](../research/section9_12_methodology_research.md) ซึ่งเป็น research input
ไม่ใช่กฎคู่ขนาน; เมื่อถ้อยคำต่างกันให้ protocol ฉบับนี้เป็น authority

หัวข้อนี้เป็น authoritative definition ของ baseline ทั้งสามตัว · ทุกตัวทำนาย target เดียวกับข้อ 4.6:

$$
y_{s,t}=P_{s,t}-L_{s,t},\qquad
\widehat P_{s,t}=\operatorname{round}_2\!\left(L_{s,t}+\widehat y_{s,t}\right)
$$

ให้ $T^{(m)}_{s,b}$ เป็น training population ของ symbol $s$, fit block $b$ และ history variant
$m\in\{A,B\}$ หลังตัดแถว `FALLBACK_*` ตามข้อ 4.9 · ทุก learned baseline ต้อง fit ใหม่จาก
$T^{(m)}_{s,b}$ เท่านั้น ไม่มี state ข้าม block

#### 7.1 Baseline registry

**`B0_RW` — random walk / last eligible price (primary comparator)**

$$
\widehat y^{B0}_{s,t}=0,\qquad \widehat P^{B0}_{s,t}=\operatorname{round}_2(L_{s,t})
$$

`B0` ไม่มีการ fit และเป็น operational fallback/ตัวตัดสินหลักของ H-P1 ตามข้อ 2.3–2.4 · นี่คือ
naive forecast มาตรฐานที่ให้ค่าพยากรณ์เท่ากับ observation ล่าสุด

**`B1_DRIFT` — historical mean intraday gap**

$$
\widehat\mu^{(m)}_{s,b}
=\frac{1}{\lvert T^{(m)}_{s,b}\rvert}
\sum_{u\in T^{(m)}_{s,b}}y_{s,u},\qquad
\widehat y^{B1}_{s,t}=\widehat\mu^{(m)}_{s,b}
$$

นี่คือ drift benchmark ที่ประมาณ expected change ด้วยค่าเฉลี่ยในอดีต โดยปรับให้ตรงกับ fixed
intraday horizon และ arithmetic-gap target ของงานนี้ · ไม่มี lookback หรือ hyperparameter เพิ่ม

**`B2_OLS_F0` — unregularized OLS closing-gap baseline**

ให้ $x_{s,t}=(1,\texttt{f0\_ret\_prev\_open},\texttt{f0\_ret\_open\_L},
\texttt{f0\_ret\_30m},\texttt{f0\_range\_intraday},\texttt{f0\_rv\_intraday})^\top$
ตามนิยามข้อ 5.6 ทุกบิต หลังใช้ constant imputation ข้อ 5.12 แล้ว

$$
\widehat\beta^{(m)}_{s,b}
=\arg\min_{\beta}\sum_{u\in T^{(m)}_{s,b}}
\left(y_{s,u}-x_{s,u}^{\top}\beta\right)^2
=X_{s,b}^{+}y_{s,b},\qquad
\widehat y^{B2}_{s,t}=x_{s,t}^{\top}\widehat\beta^{(m)}_{s,b}
$$

$X^+$ คือ Moore–Penrose pseudoinverse จึงกำหนด minimum-norm least-squares solution ได้แม้ matrix
ไม่ full rank · `B2` ต้องมี intercept, ไม่ standardize, ไม่ regularize, ไม่เลือก feature และไม่ปรับ
coefficient หรือ prediction ด้วยผล validation

#### 7.2 Fair-comparison contract

1. ทุก baseline และ candidate ใช้ sample table, data snapshot, cutoff $c_t$, forecast origin $L_{s,t}$,
   target, fit blocks และ validation dates ชุดเดียวกัน แยก fit/score ต่อ symbol และ history variant
2. evaluation population รวมทุก eligible row ตามข้อ 4.9 · ห้าม drop วันเพื่อสร้าง common subset;
   `FALLBACK_RW`/`FALLBACK_PREVCLOSE` ต้อง override prediction ของ **ทุก** model ด้วยกฎเดียวกันก่อน score
3. preprocessing ที่แชร์กันต้องใช้ค่าเดียวกัน และ statistic ที่เรียนรู้ต้องเห็นเพียง
   $T^{(m)}_{s,b}$ · prediction ใช้ raw 2 decimals, ไม่ snap, ไม่ clip และไม่ winsorize
4. prediction key `(symbol, trade_date)` ต้องตรงกันทุกตัวแบบหนึ่งต่อหนึ่ง · สำหรับ model $i,j$
   ให้ paired squared-loss differential บนวันเดียวกันเท่านั้น:

   $$
   d^{i,j}_{s,t}
   =\left(P_{s,t}-\widehat P^i_{s,t}\right)^2
   -\left(P_{s,t}-\widehat P^j_{s,t}\right)^2
   $$

5. key, target, $L$, cutoff, block, fallback flag หรือ rounding convention ไม่ตรงกันแม้หนึ่งแถว
   ทำให้ comparison นั้น `INVALID` · ห้ามแก้ด้วยการตัด intersection หลังเห็นความคลาดเคลื่อน

#### 7.3 Required fixture gates

ก่อนรายงาน metric implementation ต้องผ่าน fixture ต่อไปนี้: `B0` ให้ gap ศูนย์ทุกแถว; `B1`
คืนค่าคงที่เมื่อ training gap คงที่; `B2` กู้ prediction ของ synthetic exact linear system ได้;
การแก้ validation label หรือ bar หลัง cutoff ไม่เปลี่ยน prediction; และทุก model ให้ key/fallback
prediction ตรงกันทุกแถว · fixture ใดไม่ผ่านให้ run เป็น `INVALID`

#### 7.4 Standard references and closure

นิยาม naive/drift ยึด [Hyndman & Athanasopoulos, *Forecasting: Principles and Practice*,
Simple forecasting methods](https://otexts.com/fpp2/simple-methods.html) · OLS ยึด
[NIST/SEMATECH, Least Squares](https://itl.nist.gov/div898/handbook/pmd/section4/pmd431.htm) ·
การเปรียบเทียบ forecast ผ่าน paired loss differential ยึด
[Diebold & Mariano (1995), *Comparing Predictive Accuracy*](https://doi.org/10.1080/07350015.1995.10524599)

ก่อนเปลี่ยนข้อ 7 เป็น `เสร็จแล้ว` ต้อง (1) owner อนุมัติ normative text นี้ และ (2) ปิด Claude
Opus Max review

---

## บล็อก C — ตรึงเกณฑ์ตัดสิน

### 8. Metrics, OOF Aggregation & Slice Reporting

> **สถานะ: `ยังไม่เสร็จ`** — normative draft พร้อม review · รอ owner + Claude Opus Max review

หัวข้อนี้เป็นเจ้าของนิยาม metric และการรวม prediction ที่สร้างตามข้อ 6 เท่านั้น · กฎเลือก champion,
practical threshold, confidence interval, bootstrap และ Diebold–Mariano test เป็นของข้อ 9

ให้ $D_{s,q}$ เป็น evaluation rows ของ symbol $s$ ใน window/slice $q$ หลังใช้ fallback ข้อ 4.5 แล้ว
และให้ราคาที่นำมาคิดคะแนนเป็น **ราคาที่ส่งจริง** หลังปัดสองตำแหน่งตามข้อ 4.6; สมการแปลงกลับ
ด้านล่างใช้กับแถว model ก่อน common fallback override ข้อ 4.5:

$$
e^{i}_{s,t}=P_{s,t}-\widehat P^{i}_{s,t},\qquad
\widehat P^{i}_{s,t}=\operatorname{round}_2
\!\left(L_{s,t}+\widehat y^{i}_{s,t}\right)
$$

$e>0$ จึงหมายถึงทำนายต่ำกว่าราคาปิดจริง · แถว fallback ชั้น 2/3 ต้องถูก override เหมือนกันทุก
model ก่อนนิยาม $e$ ตาม fair-comparison contract ข้อ 7.2

#### 8.1 Primary metric and out-of-sample skill

**Primary metric เพียงตัวเดียวคือ `RMSE_raw` แยกต่อ symbol:**

$$
\operatorname{RMSE}^{i}_{raw,s}(D_{s,q})
=\sqrt{\frac{1}{\lvert D_{s,q}\rvert}
\sum_{t\in D_{s,q}}\left(e^{i}_{s,t}\right)^2}
$$

ต้องรายงานหน่วยบาทและ $N=\lvert D_{s,q}\rvert$ ทุกครั้ง · `KBANK` กับ `ADVANC` fit, score และ
ตัดสินแยกกัน **ห้าม pool แถว, loss หรือ metric ข้าม symbol** และห้ามสร้างค่าเฉลี่ยสองหุ้นเพื่อใช้
เลือกโมเดล

relative skill เทียบ strong comparator `B0_RW` นิยามเป็น

$$
R^2_{OS,s}(D_{s,q})
=1-
\frac{\sum_{t\in D_{s,q}}(e^{i}_{s,t})^2}
     {\sum_{t\in D_{s,q}}(e^{B0}_{s,t})^2}
$$

$R^2_{OS}>0$ หมายถึง model มี cumulative squared error ต่ำกว่า `B0` บนวันเดียวกัน · ในแถวที่มี
$L_{s,t}$ และไม่มี fallback ชั้น 3 ตัวส่วนนี้เท่ากับ $\sum(P_{s,t}-L_{s,t})^2$; การเขียนผ่าน
$e^{B0}$ ทำให้สูตรยังถูกต้องเมื่อ common fallback ใช้ previous close · ถ้าตัวส่วนเป็นศูนย์ให้รายงาน
`NA_DENOM_ZERO` พร้อม $N$ ห้ามเติมศูนย์หรือ epsilon

ห้ามใช้ ordinary price-level $R^2$ เพราะ persistence ของระดับราคาทำให้คะแนนดูสูงโดยไม่ได้วัด edge
เหนือ forecast origin · ห้ามใช้ in-sample metric, `RMSE_snap` หรือ MAPE เป็น primary, selection
criterion หรือเหตุผล override `RMSE_raw`

#### 8.2 OOF aggregation contract

สำหรับ development ให้ต่อ prediction windows ของ **24 fit blocks** ตามข้อ 6.7 ด้วย key
`(symbol, trade_date, model_variant, config_id)` แล้วเรียงตาม `trade_date` · union ต้องเท่ากับ
$V_1\cup V_2\cup V_3$ พอดี: **510 แถวไม่ซ้ำต่อ symbol** (`F1=170`, `F2=170`, `F3=170`) และทุกแถว
ต้องผ่าน key/population assertions ข้อ 7.2 ก่อนคิด metric

OOF metric ทุกตัวคำนวณจาก row-level error หลัง concatenate แล้ว; โดยเฉพาะ

$$
\operatorname{RMSE}_{OOF}
=\sqrt{\frac{\sum_{b=1}^{24}\sum_{t\in D_{s,b}}e_{s,t}^2}
              {\sum_{b=1}^{24}\lvert D_{s,b}\rvert}}
$$

**ห้าม macro-average RMSE ของ fit block หรือ fold** เพราะ RMSE ไม่ additive และ block/fold มีขนาด
ไม่เท่ากัน · fold-level RMSE เป็น stability slice เท่านั้น ไม่ใช่ส่วนประกอบที่นำมาเฉลี่ยกลับเป็น
OOF RMSE · ต้องรายงาน `oof_scored_rows = 510`, `S1_eligible_rows = 1,121` และ
`oof_window_coverage = 510/1,121 = 45.5%` ของ eligible S1 และต้องรายงาน lineage
`510/1,124 = 45.4%` ของ label-covered S1 แยกจาก prediction coverage

`S2_SEALED` คิดจาก prediction file 242 แถวที่ hash ก่อนเปิด label ตามข้อ 6.10; ห้ามนำมาต่อกับ OOF
หรือใช้ย้อนกลับไปแก้ metric/selection ของ development

#### 8.3 Required metric panel

ต่อ `(model, symbol, model_variant, evaluation_window)` ต้องมีอย่างน้อย:

1. **Magnitude:** `RMSE_raw`,
   $\operatorname{MAE}=N^{-1}\sum|e|$, median absolute error,
   $\operatorname{Bias}=N^{-1}\sum e$ (ค่าบวก = underprediction), P90/P95 และ maximum ของ $|e|$ ·
   median/P90/P95 ใช้ sample quantile แบบ Hyndman–Fan Type 7 (`method = linear`) ชุดเดียวกันทุก run
2. **Relative skill:** $R^2_{OS}$ เทียบ `B0_RW` จาก population คู่เดียวกัน
3. **Percentage diagnostic:**
   $\operatorname{MAPE}=100N^{-1}\sum|e/P|$ บน **price level เท่านั้น**; ห้ามใช้กับ arithmetic gap
   ซึ่งอาจเป็นศูนย์หรือใกล้ศูนย์ และห้ามใช้ MAPE เปรียบเทียบข้าม symbol เพื่อเลือก champion
4. **Tick diagnostics:** `RMSE_snap`; ให้
   $q_{s,t}=e_{s,t}/\operatorname{tick}(L_{s,t})$ แล้วรายงาน RMSE/MAE ของ $q$, exact-tick,
   within-one-tick และ within-two-tick accuracy · tick ต้องเลือกจาก $L$ แบบ dynamic ตาม
   Prediction Specification ข้อ 5 และ SET; metric ที่ normalize ด้วย tick ต้องแยกตาม tick band
   **ห้ามเฉลี่ยรวมข้าม band**
5. **Gap association:** Pearson และ Spearman correlation ระหว่าง
   $\widehat y^{submit}_{s,t}=\widehat P_{s,t}-L_{s,t}$ กับ $y_{s,t}=P_{s,t}-L_{s,t}$ · ถ้าฝั่งใด
   constant ให้รายงาน `NA_CONSTANT` พร้อม $N$ ห้ามแทนด้วยศูนย์
6. **Direction:** กำหนด $\theta_{s,t}=\tfrac12\operatorname{tick}(L_{s,t})$ และ

   $$
   \operatorname{dir}_{s,t}(z)=
   \begin{cases}
   +1,&z>\theta_{s,t}\\
   0,&|z|\le\theta_{s,t}\\
   -1,&z<-\theta_{s,t}
   \end{cases}
   $$

   รายงาน 3-class accuracy บนทุกวัน, confusion matrix $3\times3$, สัดส่วน actual-flat และ
   2-class accuracy เฉพาะแถวที่ $\operatorname{dir}(y)\ne0$; ค่าเหล่านี้เป็น diagnostic ไม่ใช่
   primary metric
7. **Operational quality:** prediction coverage = จำนวน prediction ที่ score ได้ / จำนวน eligible
   rows ที่ต้องทำนาย, fallback rate รวมและแยก `FALLBACK_RW`/`FALLBACK_PREVCLOSE`, coverage ของ
   `XD_UNKNOWN`, imputation rate ต่อ feature ต่อ split และจำนวน peer-XD proxy rows ของ F2 ตามข้อ 5 ·
   feature ที่ imputation rate เกิน 20% ต้องถูกติดป้าย data-quality finding ตามข้อ 5.12

นิยาม exact/within-tick ทั้งหมดใช้ $\widehat P^{snap}$ เทียบ official close บน tick grid เดียวกัน;
`RMSE_snap` ใช้ error จาก $\widehat P^{snap}$ ไม่ใช่ $\widehat P$ · ต้องเก็บชื่อคอลัมน์แยกเพื่อไม่ให้
diagnostic หลุดเข้า primary score

#### 8.4 Mandatory slices

ทุก slice รายงานอย่างน้อย $N$, `RMSE_raw`, MAE, Bias และ $R^2_{OS}$; slice ที่ $N=0$ หรือ
ตัวส่วน $R^2_{OS}=0$ ให้รายงาน `NA` พร้อมเหตุผล ห้ามซ่อนแถว · ต้องสร้างจาก flag ที่ pin ก่อนเห็น
ผลและต้องมี complement คู่กันเมื่อเป็น binary flag:

- fold `F1`/`F2`/`F3`, ปีปฏิทิน และ `session_schedule_v` A/B
- `calendar_authority` (`CALENDAR_OFFICIAL`/`CALENDAR_DERIVED`), `label_source` และ
  `feature_history_tier`; flag ที่คงที่หรือไม่มีแถวใน evaluation window นั้นยังต้องรายงาน $N$
- `SHORT_SESSION`, `DATA_INCOMPLETE`, corporate-action status (`XD_OFFICIAL`,
  `XD_UNVERIFIED`, `XD_UNKNOWN`, XR ถ้ามี), ceiling/floor และ intraday halt/SP **เฉพาะเมื่อมี ledger
  ที่ยืนยันได้**; หากไม่มีให้คง known limitation ข้อ 3.6 และห้ามอ้างว่า `DATA_INCOMPLETE` คือ halt
- normal-day robustness ตาม H-R3: ตัด flag ผิดปกติข้างต้นออกเฉพาะ diagnostic slice แต่ทุกแถวยังอยู่
  ใน main population
- `L_lag_bars = 0` เทียบ `L_lag_bars > 0`, fallback layer, และ tick band ที่นิยามจาก $L$
- `f0c_ca_window_open = 0/1` สำหรับ configuration ที่มี F0C และ imputation/missingness slice ต่อ
  feature family ที่ใช้จริง
- `S2_SEALED` แยก fit-staleness buckets **23–44 / 45–88 / 89–176 / 177+ วันทำการ** พร้อม $N$;
  bucket 23–44 เท่านั้นที่เทียบ cadence กับ development OOF/deployment ได้ตรงตามข้อ 6.10

slice เป็น diagnostic ของ concentration, regime transfer และ operational robustness · ห้ามเลือก
model ใหม่จาก slice หลังเห็นผล และห้ามอ้าง generalization ไป deployment โดยไม่แสดง regime B slice

#### 8.5 Row-level score artifact and delegation

ก่อน aggregate ต้องเขียน score artifact หนึ่งแถวต่อ `(symbol, trade_date, model_variant, config_id)`
อย่างน้อยมี actual, $L$, raw/snap prediction, `B0` prediction, fold/fit-block/split, staleness,
fallback/imputation/abnormal flags และ loss ต่อไปนี้:

$$
\ell^{i,2}_{s,t}=(e^i_{s,t})^2,\qquad
\ell^{i,1}_{s,t}=|e^i_{s,t}|,\qquad
d^{i,Bk}_{s,t}=\ell^{i,2}_{s,t}-\ell^{Bk,2}_{s,t},\quad k\in\{0,1,2\}
$$

prediction key และ baseline loss ต้องจับคู่หนึ่งต่อหนึ่งตามข้อ 7.2 · ข้อ 8 ส่งมอบ row losses และ
point estimates เท่านั้น; confidence interval, paired/bootstrap resampling, multiplicity,
Diebold–Mariano test และกฎตัดสินทั้งหมดต้องทำตามข้อ 9 โดยห้ามแก้ row population ย้อนหลัง

#### 8.6 Standard references and closure

การกำหนด squared loss/RMSE ล่วงหน้าให้ตรงกับ point forecast ของ conditional mean ยึด
[Gneiting (2011), *Making and Evaluating Point Forecasts*](https://doi.org/10.1198/jasa.2011.r10138) ·
นิยามและข้อจำกัดของ forecast-error measures โดยเฉพาะ percentage error ยึด
[Hyndman & Koehler (2006), *Another Look at Measures of Forecast Accuracy*](https://doi.org/10.1016/j.ijforecast.2006.03.001) ·
sample quantile ใช้ taxonomy ของ
[Hyndman & Fan (1996), *Sample Quantiles in Statistical Packages*](https://doi.org/10.1080/00031305.1996.10473566) ·
$R^2_{OS}$ ที่วัด cumulative squared error เทียบ benchmark ยึด
[Campbell & Thompson (2008), *Predicting Excess Stock Returns Out of Sample*](https://doi.org/10.1093/rfs/hhm055) ·
วินัยที่ fit/tune/test แยกกันในงาน ML เชิงการเงินยึด
[Gu, Kelly & Xiu (2020), *Empirical Asset Pricing via Machine Learning*](https://doi.org/10.1093/rfs/hhaa009) ·
tick band ยึด [The Stock Exchange of Thailand, *Trading Units, Tick Sizes and Price Limits*](https://www.set.or.th/en/trading-units-tick-sizes-price-limits)

ก่อนเปลี่ยนข้อ 8 เป็น `เสร็จแล้ว` ต้อง (1) owner อนุมัติ normative text นี้ (2) ปิด Claude Opus Max
review และ (3) implementation สร้าง score artifact แล้วผ่าน assertion 510 unique OOF rows ต่อ symbol

### 9. Pre-Registered Selection Rule & Statistical Inference

> **สถานะ: `ยังไม่เสร็จ`** — normative draft พร้อม review · รอ owner + Claude Opus Max review

ข้อ 9 รับ row-level score artifact จากข้อ 8 โดยไม่ refit model และไม่เปลี่ยน population · ทุกการ
ตัดสินทำแยก `KBANK`/`ADVANC`; ค่า loss differential หลักนิยามให้ค่าบวกแปลว่า candidate ดีกว่า:

$$
d^{i,B0}_{s,t}=\ell^{B0,2}_{s,t}-\ell^{i,2}_{s,t},\qquad
R^2_{OS,s}(i)=\frac{\sum_t d^{i,B0}_{s,t}}{\sum_t\ell^{B0,2}_{s,t}}
$$

#### 9.1 Development eligibility and deterministic ranking

บน OOF 510 วันต่อ symbol candidate จะเป็น `DEV_ELIGIBLE` เมื่อ **ครบพร้อมกัน** ตามข้อ 2.4:

1. pooled $R^2_{OS,s}\ge0.02$;
2. ขอบล่าง paired 95% bootstrap CI ของ $R^2_{OS,s}$ มากกว่าศูนย์;
3. fold-level $R^2_{OS,s}>0$ อย่างน้อย 2 ใน 3 folds; และ
4. เมื่อตัด fold ที่มี fold-level $R^2_{OS}$ สูงที่สุดออก pooled $R^2_{OS,s}>0$

candidate ที่ไม่ผ่าน hard gate ข้อ 10 หรือ registry/budget ข้อ 11 เป็น `INVALID` และไม่มีสิทธิ์ถูก
จัดอันดับ · ในกลุ่มที่ eligible ให้เลือก `DEV_CHAMPION` ด้วย `RMSE_raw` ต่ำสุด; ถ้า RMSE ต่างกันไม่เกิน
$10^{-6}$ บาท ให้เลือกตัวที่มาก่อนใน model ladder แล้วเลือก `config_id` ต่ำกว่า · `B1`/`B2` เป็น
comparators ไม่ใช่ตัว rescue H-P1 · ถ้าไม่มี candidate ผ่าน ให้ freeze `B0_RW` และ **ห้ามใช้ `S2`
เลือกโมเดลใหม่**

#### 9.2 Paired dependent bootstrap

ใช้ **stationary bootstrap แบบ paired** จำนวน $R=10{,}000$ replications, expected block length
$\ell=22$ วันทำการ (`restart_probability=1/22`, circular wrap ภายใน sequence) และ seed ตามข้อ 12 ·
ใน development ให้ resample ภายในแต่ละ fold แยกกันแล้วต่อ
กลับด้วยขนาด fold เดิม; ใน `S2` ให้ resample ลำดับ 242 วันทั้งก้อน · index ชุดเดียวกันต้องใช้กับ
candidate และ baselines ทุกตัวเพื่อรักษา pairing

$R=10{,}000$ และ $\ell=22$ เป็น **ค่าที่ตรึงเฉพาะโครงการ** เพื่อให้ตรง monthly fit block ไม่ใช่
ค่ามาตรฐานสากล และห้ามเปลี่ยนหลังเห็น OOF

แต่ละ replication คำนวณ $R^2_{OS}$ และ
$\Delta RMSE=RMSE_{B0}-RMSE_i$ ใหม่จาก row losses ไม่ใช่ resample metric ที่ aggregate แล้ว · รายงาน
two-sided percentile CI ที่ quantile 2.5%/97.5%; gate ข้อ 9.1 ใช้ขอบล่างของ $R^2_{OS}$ · ถ้าตัวส่วน
จริงเป็นศูนย์ให้ `INCONCLUSIVE`; replication ที่ตัวส่วนเป็นศูนย์ให้ draw ต่อจาก RNG stream เดิมจนได้
10,000 valid draws แต่ไม่เกิน 20,000 attempts มิฉะนั้น `INVALID` · ห้ามเติม epsilon

#### 9.3 Secondary Diebold–Mariano diagnostic and multiplicity

หลัง freeze `DEV_CHAMPION` แล้วจึงรายงาน one-sided Diebold–Mariano test ของ
$H_0:E[d^{i,B0}_{s,t}]\le0$ เป็น **diagnostic เท่านั้น** ·
ใช้ forecast horizon $h=1$ และ Newey–West/Bartlett HAC variance ด้วย
$h_N=\lfloor4(N/100)^{2/9}\rfloor$ และ Harvey–Leybourne–Newbold small-sample correction · p-value
หรือ DM result **ห้าม override** effect-size, CI, fold-stability หรือ confirmation gate

H-P1 สอง symbol เป็นสอง operational decisions แยกกัน: รายงาน raw และ Holm-adjusted DM p-values ทั้งคู่;
จะอ้างว่า “ระบบชนะทั้งสองหุ้น” ได้เมื่อทั้งคู่เป็น `SUPPORTED` เท่านั้น โดย DM/Holm ยังคงเป็น
diagnostic และห้ามเปลี่ยน operational state ·
secondary families `H-F`/`H-M` ใช้เฉพาะคู่ที่ pre-register ไว้, รายงาน effect/CI และถ้ารายงาน
p-value ต้องใช้ Holm adjustment ภายใน family · inference เหล่านี้เป็น descriptive หลัง model
selection ไม่ใช่ post-selection proof; ผลที่ไม่ผ่านห้ามถูกซ่อนหรือย้ายเป็น exploratory ภายหลัง

#### 9.4 Untouched confirmation and final action

เมื่อมี `DEV_CHAMPION` ให้ freeze identity ตามข้อ 11 แล้วทำ `S2` ตามลำดับข้อ 6.10 เพียงครั้งเดียว:

- `SUPPORTED`: development ผ่านข้อ 9.1, hard gates ผ่านทั้งหมด, `S2` pooled $R^2_{OS}>0$ และ
  ขอบล่าง paired 95% CI $>0$ ⇒ deploy ML specification เดิมด้วย refit `R3`
- `INCONCLUSIVE`: `S2` point estimate เป็นบวกแต่ CI คร่อมศูนย์, denominator เป็นศูนย์ หรือหลักฐาน
  stability ไม่พอ ⇒ deploy `B0_RW`
- `NOT_SUPPORTED`: development ไม่ผ่าน หรือ `S2` pooled $R^2_{OS}\le0$ ⇒ deploy `B0_RW`
- `INVALID`: integrity/lineage/label-seal gate ไม่ผ่าน ⇒ ทิ้งผลที่ได้รับผลกระทบและ deploy fallback

staleness buckets ข้อ 6.10/8.4 ใช้อธิบาย degradation เท่านั้น · bucket 23–44 ที่เป็นบวกหรือ curve
ที่ลดลง **ห้าม rescue** `S2` aggregate ที่ไม่ผ่าน · blind window `S4` เป็น operational demonstration
ไม่ใช่รอบเลือกหรือยืนยันโมเดลเพิ่ม

มาตรฐาน: dependent resampling ยึด [Politis & Romano (1994), *The Stationary Bootstrap*](https://doi.org/10.1080/01621459.1994.10476870) ·
forecast comparison ยึด [Diebold & Mariano (1995)](https://doi.org/10.1080/07350015.1995.10524599),
[Harvey, Leybourne & Newbold (1997)](https://doi.org/10.1016/S0169-2070(96)00719-4) และ
[Newey & West (1994)](https://doi.org/10.2307/2297912) · multiplicity ยึด
[Holm (1979)](https://doi.org/10.2307/4615733)

ก่อนเปลี่ยนข้อ 9 เป็น `เสร็จแล้ว` ต้อง owner อนุมัติ normative text และปิด Claude Opus Max review

### 10. Leakage, Integrity & Negative-Control Test Suite

> **สถานะ: `ยังไม่เสร็จ`** — normative draft พร้อม review · รอ implementation + owner + Claude review

กฎหลัก: **hard gate fail หนึ่งข้อ = run `INVALID` ก่อนคำนวณ metric** · warning, row deletion,
manual override หรือ rerun ด้วย seed ใหม่ไม่ใช่วิธีแก้ · ต้องเก็บ failure evidence และ invalidate
descendant run ที่ใช้ sample, feature, transform หรือ model artifact เดียวกัน

#### 10.1 Blocking gates

1. **`T10-G0_CONTRACT` — identity/schema:** hash ของ I1–I7 ที่อนุมัติ, split/fold registry,
   feature/model registry และ code commit ต้องตรง manifest; key `(symbol, trade_date)` ไม่ซ้ำ,
   dtype/timezone/calendar และ row count ตรง contract
2. **`T10-G1_CUTOFF` — point in time:** ทุก feature row มี `feature_edge_ts<=c_t`, ทุก bar มี
   `bar_end<=c_t`, ไม่มี `closing_label`, $P_{s,t}$ หรือ banned column ข้อ 5.13 ใน feature matrix
3. **`T10-G2_INVARIANCE` — future-data metamorphic test:** build จาก FULL เทียบ TRUNCATED และ build
   หลัง perturb bar/metadata หลัง cutoff; key, feature values และ prediction ต้องเท่ากันทุกบิตทุกวัน
   eligible ทั้งสอง symbol · F3 ต้องผ่าน test นี้ก่อนปลด `BLOCKED`
4. **`T10-G3_FIT_SCOPE` — train only:** perturb label และ non-input rows นอก training partition แล้ว
   scaler, PCA loadings, thresholds และ coefficients ต้องไม่เปลี่ยน; perturb prediction-window label
   แล้ว prediction เดิมต้องไม่เปลี่ยน · audit fit-row keys ต้องเป็น subset ของ training partition
   ของ fit block และห้ามมี state ข้าม block
5. **`T10-G4_TIME_SPLIT` — chronology/population:** assertions `V1`–`V8` ข้อ 6.8 ผ่านครบ; OOF union
   เท่ากับ 510 unique rows/symbol และ Model A/B/baseline/candidate ใช้วันเดียวกันทุกแถว
6. **`T10-G5_TARGET_AND_FALLBACK` — scoring parity:** target arithmetic gap, rounding, fallback flag และ
   operational prediction ต้องตรงข้อ 4/7; เปลี่ยน model แล้ว common fallback rows ต้องให้ prediction
   เดียวกันทุกบิต
7. **`T10-G6_REPRODUCIBILITY` — deterministic replay:** input/config/seed/environment เดิมรันซ้ำแล้ว
   sample, prediction และ score artifact hashes ต้องตรง; prediction ต้อง finite และมี raw precision
   สองตำแหน่งก่อน lock

correlation audit `PS-G3` เดิมของ Prediction Specification ข้อ 7.1 ให้คงเป็น soft stop: feature ใดตรงกับราคา
ปิดเกิน 5% หรือ $|corr(f,g)|>0.60$ ต้องหยุดสอบสวน lineage แต่จะยกเลิกได้เมื่อมี documented economic
reason และ owner disposition เท่านั้น

#### 10.2 Required negative controls

- **`NC1_FORBIDDEN_CANARY`:** synthetic fixture ที่ฉีด official close, closing-label bar และ
  post-cutoff bar ต้องถูก `T10-G1` ปฏิเสธทุกกรณี
- **`NC2_FUTURE_PERTURBATION`:** เปลี่ยนค่าทุก field หลัง cutoff และ label ใน prediction window
  ด้วย seed/fixture ที่ตรึง;
  prediction ที่สร้างก่อนเวลานั้นต้องไม่เปลี่ยนแม้หนึ่งบิต
- **`NC3_SHIFTED_TARGET`:** หลัง freeze candidate registry และเลือก provisional `DEV_CHAMPION` ให้
  refit specification นั้นด้วย
  training target ที่ circular-shift ภายในแต่ละ fit block เป็นระยะ $22k$, $k=1,\ldots,20$ แล้ว score
  บน OOF เดิม · placebo ใดผ่าน H-P1 gate เต็มชุดให้สถานะ `NEGATIVE_CONTROL_ALERT`; หยุด selection
  จนสอบสวน และถ้าอธิบาย/แก้ไม่ได้ให้ champion `INVALID`
- **`NC4_DOMAIN_CONTROLS`:** wavelet FULL/TRUNCATED equality ต้องผ่าน; `F2` ต้องรายงาน peer-XD
  outlier diagnostic และคง `BLOCKED` หาก I6/I7/CA limitation ยังไม่ปิดตามข้อ 5.14

negative-control runs ต้องใช้ config/seed ที่ตรึง, เข้า ledger ด้วย `run_role=negative_control`,
ไม่มีสิทธิ์เป็น candidate และไม่นับใน 20 candidate configurations เพราะห้ามเปลี่ยน selection ได้ ·
แต่ทุกครั้งที่แตะ OOF ต้องบันทึก access และผลทั้งหมด ห้ามเลือกเผยเฉพาะ control ที่ผ่าน

#### 10.3 Cadence and incident handling

`T10-G0/G1/G4/G5` รันทุก block และ live prediction; `T10-G2/G3/G6` รันทุก code/feature/model
change และก่อน freeze; `NC1`–`NC4` ต้องผ่านก่อน champion freeze · incident record ต้องมี gate ID,
RUN_ID, first bad key, expected/actual, affected hashes, root cause, disposition และ rerun lineage ·
metric ก่อนแก้ incident ห้ามนำกลับมาใช้

มาตรฐานเรื่อง leakage/reproducibility risk ยึด [Kapoor & Narayanan (2023), *Leakage and the
Reproducibility Crisis in Machine-Learning-Based Science*](https://doi.org/10.1016/j.patter.2023.100804)
และ train-only preprocessing ยึด [scikit-learn, *Common pitfalls and recommended practices*](https://scikit-learn.org/stable/common_pitfalls.html)

ก่อนเปลี่ยนข้อ 10 เป็น `เสร็จแล้ว` ต้องมี automated tests จริง, fixture evidence, owner approval
และ Claude Opus Max review; การมีข้อความ protocol อย่างเดียวยังไม่ถือว่าผ่าน gate

---

## บล็อก D — ตรึงขอบเขต

### 11. Model Ladder, Search Budget, Validation Ledger & Freeze

> **สถานะ: `ยังไม่เสร็จ`** — normative registry พร้อม review · รอ dependency blockers + implementation

ทุก model ทำนาย arithmetic gap, ใช้ constant imputation เดียวกัน และ fit ใหม่ทุก fit block ·
`C05–C14`/`C19` ใช้ training-only `StandardScaler`; `B2` ไม่ standardize ตามข้อ 7 และ tree models
ไม่ scale · ห้าม target scaling, feature selection, warm-start ข้าม block หรือ hyperparameter ใดนอก registry นี้

#### 11.1 Fixed candidate registry and order

รันตาม `config_id` เท่านั้น; parameter ที่ไม่ระบุใช้ scikit-learn default ของ environment ที่ pin
ในข้อ 12 และต้อง serialize resolved parameter dictionary ลง manifest:

| ID | Specification | Exact registered parameters |
|---|---|---|
| `C00` | `B0_RW` | ข้อ 7; ไม่มี history variant |
| `C01–C02` | `B1_DRIFT`, A/B | ข้อ 7 |
| `C03–C04` | `B2_OLS_F0`, A/B | Moore–Penrose OLS ข้อ 7 |
| `C05–C06` | Ridge `FS0`, A/B | `alpha=10`, `fit_intercept=true`, `solver=svd` |
| `C07–C08` | Ridge `FS1`, A/B | เหมือน `C05` |
| `C09–C10` | Ridge `FS2`, A/B — KBANK เท่านั้น | เหมือน `C05`; ADVANC = `NOT_APPLICABLE` |
| `C11–C12` | Ridge `FS3`, A/B | เหมือน `C05` |
| `C13` | PCA + Ridge `FS3`, `H*` | `n_components=floor(p/2)`, `svd_solver=full`, Ridge เหมือน `C05` |
| `C14` | `SVR` (RBF) `FS3`, `H*` | `C=1`, `epsilon=0.05`, `gamma=scale`, `kernel=rbf` |
| `C15` | `ExtraTreesRegressor` `FS3`, `H*` | `n_estimators=500`, `max_features=1.0`, `min_samples_leaf=5`, `bootstrap=false`, `n_jobs=1` |
| `C16` | `ExtraTreesRegressor` `FS3`, `H*` | เหมือน `C15` แต่ `max_features=sqrt`, `min_samples_leaf=10` |
| `C17` | `HistGradientBoostingRegressor` `FS3`, `H*` | `max_iter=200`, `learning_rate=0.03`, `max_leaf_nodes=7`, `min_samples_leaf=20`, `l2_regularization=1`, `early_stopping=false` |
| `C18` | `HistGradientBoostingRegressor` `FS3`, `H*` | `max_iter=200`, `learning_rate=0.05`, `max_leaf_nodes=15`, `min_samples_leaf=20`, `l2_regularization=5`, `early_stopping=false` |
| `C19` | `MLPRegressor` `FS3`, `H*` | `hidden_layer_sizes=(32,16)`, `activation=relu`, `solver=adam`, `alpha=0.01`, `learning_rate_init=0.001`, `batch_size=64`, `max_iter=500`, `tol=1e-6`, `n_iter_no_change=50`, `shuffle=false`, `early_stopping=false` |

`H*` คือ history variant ที่ `C11` เทียบ `C12` แล้วมี pooled OOF `RMSE_raw` ต่ำกว่า; numeric tie
$\le10^{-6}$ บาทเลือก B (official-only) · ต้องกำหนด `H*` แยก symbol ก่อนรัน `C13–C19` และห้ามเปลี่ยน
ภายหลัง · stochastic estimator ทุกตัวใช้ `random_state=derived_seed` ข้อ 12 · `C13` เป็นข้อยกเว้น
PCA เพียงตัวเดียวตามข้อ 4.8/H-M2; `C19` คือ ANN ที่ตอบ requirement รายวิชาโดยไม่เพิ่ม framework ใหม่

**`H*` ที่ตรึงแล้ว (`2026-09-03`)** — คำนวณจากกฎข้างบนตรง ๆ บน pooled OOF `RMSE_raw` ของ `C11`
เทียบ `C12` ที่อยู่ใน validation ledger แล้ว ไม่มีการเลือกด้วยดุลพินิจ:

| Symbol | `C11` (A) `RMSE_raw` | `C12` (B) `RMSE_raw` | ส่วนต่าง | `H*` | ledger `access_seq` |
|---|---|---|---|---|---|
| `ADVANC` | 1.1984884 | **1.1930654** | 0.0054230 บาท | **`B`** | 44 เทียบ 46 |
| `KBANK` | **0.4996620** | 0.5065750 | 0.0069130 บาท | **`A`** | 48 เทียบ 50 |

ทั้งสองส่วนต่างมากกว่า tie band $10^{-6}$ บาทหลายพันเท่า จึงไม่เข้าเงื่อนไข tie-break · สอง symbol
ได้คนละ variant และนั่นคือผลของกฎ ไม่ใช่ทางเลือก · ค่าเหล่านี้ **ตรึงถาวร** สำหรับ `C13–C19`
ห้ามคำนวณใหม่หลังเห็น OOF ของ `C13–C19`

Elastic Net/Lasso ไม่เพิ่มเพราะ feature ถูก pre-register และ Ridge เป็น linear-shrinkage comparator
ที่เสถียรกว่าสำหรับ predictors สัมพันธ์กัน; Random Forest ซ้ำบทบาท Extra Trees/HGB; XGBoost,
LightGBM และ CatBoost ต้องเพิ่ม dependency; LSTM/CNN มี daily sample ต่อ symbol น้อยเกิน scope ·
ทั้งหมดเป็น `EXCLUDED_PRE_VALIDATION` ไม่ใช่ผลแพ้จาก experiment

#### 11.2 Budget counting and stop rule

สำหรับ budget หนึ่ง configuration คือ candidate/baseline tuple `(symbol, model_variant, feature_set,
preprocessing/representation, algorithm, resolved_hyperparameters)` ที่แตะ OOF อย่างน้อยหนึ่งแถว ·
pre-registered negative controls ข้อ 10 ไม่มีสิทธิ์ถูกเลือกและนับแยกเป็น `run_role=negative_control` ·
24 fit blocks ของ tuple เดิม,
การ refit `R2/R3` และ deterministic rerun ที่ hash เดิม **ไม่ใช่ config ใหม่**; เปลี่ยนค่าใดใน tuple
นับใหม่ทันที

- KBANK ใช้สูงสุด `C00–C19` = **20 configs**; ADVANC ไม่รัน `C09–C10` จึงใช้สูงสุด **18** ·
  เพดานเป็น cap ไม่ใช่ quota ห้ามเติมสองช่องที่เหลือ
- baseline นับใน budget; Model A/B นับแยก config อย่างอนุรักษ์นิยม · run ที่ fail ก่อนแตะ OOF ไม่นับ
  แต่ถ้าแตะ OOF แล้วนับแม้ภายหลัง `INVALID`
- iteration/epoch ห้ามเลือกจาก OOF; registry นี้ใช้ค่าคงที่จึงไม่เปิด inner search เพิ่ม
- รัน classical ladder ให้ครบก่อน `C19`; failure อนุญาต rerun ได้ครั้งเดียวเฉพาะเมื่อ tuple/hash เดิม
  และเหตุผลเป็น infrastructure · ห้ามแทน config ที่ล้มด้วย config ใหม่
- หยุดเมื่อ registry ที่ applicable รันครบ, budget เต็ม หรือ integrity blocker แก้ไม่ได้ · จากนั้นใช้
  selection ข้อ 9; ไม่มี eligible candidate = `B0_RW`

`C09–C10` และ KBANK `C11–C19` ห้ามรันจน I6/I7 ถูก pin; `C11–C19` ของทั้งสอง symbol ห้ามรันจน
PyWavelets dependency ได้รับอนุมัติ/pin ตามข้อ 5.14/12 · blocker ไม่อนุญาตให้สลับ feature set
หรือ model หลังเห็น OOF

**สถานะ blocker (`2026-09-03`): `RESOLVED`** — I6/I7 pin อยู่ใน frozen config และ
`PyWavelets==1.9.0` pin ด้วย hash ใน `requirements-lock-task3-v3.txt` ตาม decision-log แถว
`2026-09-03` · `models.BLOCKED_DEPENDENCIES` ว่างแล้วและ `C09–C19` รันได้ · feature set/model
ของทุก config ยังเป็นค่าที่ pre-register ไว้ ไม่มีการสลับหลังเห็น OOF

#### 11.3 Append-only validation ledger

ก่อนอ่าน OOF metric ต้อง append record ลง
`src/task3/versions3/records/validation_ledger.jsonl` พร้อม `access_seq`, UTC/Asia-Bangkok time,
actor, reason, symbol, config ID/hash, model variant, feature/split/data/code/environment hashes,
seed set, run ID, status และก่อน/หลัง metric visibility · หลัง run เพิ่ม artifact hashes, row counts,
gate results และ metrics โดย append correction record เท่านั้น **ห้ามแก้หรือลบบรรทัดเดิม** ·
ledger ต้อง commit ก่อนรัน config ถัดไป

#### 11.4 Champion freeze

หลังข้อ 9 เลือก `DEV_CHAMPION` ให้สร้าง immutable champion record ที่ pin specification ทั้ง tuple,
resolved parameters, training-history rule, fallback, registries, code commit, environment lock,
seeds, OOF score artifact/hash, ledger head และ owner approval · จากนั้นจึง fit `R2`, สร้าง+hash
prediction 242 วันก่อนเปิด `S2` label ตามข้อ 6.10 · ผล `S2` ห้ามย้อนกลับมาเปลี่ยน champion;
มันเปลี่ยนได้เฉพาะ final action ML/B0 ตามข้อ 9.4

model families ยึดตัวแทนมาตรฐานจาก [Geurts, Ernst & Wehenkel (2006), Extremely Randomized
Trees](https://doi.org/10.1007/s10994-006-6226-1), [Friedman (2001), Gradient
Boosting](https://doi.org/10.1214/aos/1013203451), [Drucker et al. (1997), Support Vector
Regression](https://papers.nips.cc/paper/1996/file/d38901788c533e8286cb6400b40b386d-Paper.pdf) และ
[scikit-learn MLPRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.neural_network.MLPRegressor.html) ·
validation-budget discipline ยึด [Cawley & Talbot (2010)](https://www.jmlr.org/papers/v11/cawley10a.html)
และ quant data-snooping warning ของ [White (2000)](https://doi.org/10.1111/1468-0262.00152)

ก่อนเปลี่ยนข้อ 11 เป็น `เสร็จแล้ว` ต้องปิด I6/I7/PyWavelets blockers, serialize+hash registry,
owner อนุมัติ และปิด Claude Opus Max review

### 12. Reproducibility, Operational Handoff, DoD & Changelog

> **สถานะ: `ยังไม่เสร็จ`** — normative handoff draft · รอ implementation artifacts + final sign-off

#### 12.1 Environment and deterministic identity

- Python `3.11`; ก่อน freeze สร้าง `requirements-lock-task3-v3.txt` จาก clean environment และ pin
  SHA-256 · PyWavelets ต้องเพิ่มผ่าน dependency approval และ pin version ก่อนใช้ F3
- `base_seed=3403`; seed ต่อ run derive เป็น unsigned 32-bit integer จาก SHA-256 ของ canonical string
  `task3-v3|symbol|config_id|model_variant|block_id|stage` · บันทึกทั้ง base/derived seed
- fixed `LC_ALL=C`, `PYTHONUTF8=1`, timezone `Asia/Bangkok`, `float64`, `n_jobs=1`; บันทึก OS, CPU, Python,
  package versions และ resolved estimator params · input/config/code/environment hash ต่าง = คนละ run
- hash ใช้ SHA-256 บน bytes จริง; structured config canonicalize ด้วย sorted keys/UTF-8/LF ก่อน hash

#### 12.2 One-command stage contract

implementation ต้องมี entry point เดียวรูปแบบ
`python -m src.task3.versions3.pipeline <stage> --config <frozen.yaml> --run-id <RUN_ID>` โดย stage:

- `build` — สร้าง point-in-time sample/features และ hashes
- `audit` — รันข้อ 10 โดยยังไม่เปิด metric
- `develop` — รัน registry/OOF ตามข้อ 6/11 และเขียน score+ledger
- `confirm-predict` — fit `R2`, สร้าง+lock `S2` prediction ก่อน label
- `confirm-score` — ตรวจ locked hash แล้วจึง join label/ตัดสินข้อ 9
- `deploy-predict --trade-date YYYY-MM-DD` — รัน `R3`/fallback และ lock prediction ก่อน 16:00

stage ต้อง fail closed เมื่อ hash/gate ไม่ตรงและห้าม overwrite artifact เดิม · exact module layout
อธิบายใน `core_structure.md` ได้ แต่ semantics, input/output และลำดับข้างบนห้ามเปลี่ยน

#### 12.3 Required artifacts and experiment record

large artifacts อยู่ใต้ `artifacts/task3/v3/<RUN_ID>/` (gitignored, immutable) และอย่างน้อยมี
sample/features, predictions, row scores, fitted transforms/model, gate report, `run_manifest.json`
และ sidecar `run_manifest.sha256` เพื่อไม่ให้ manifest hash อ้างตัวเอง ·
manifest ต้อง pin task/symbol/stage/config, timestamps/cutoff, data/registry/code/env hashes, fold/block,
fit/predict keys+counts, seeds, resolved params, fallback/imputation rates, artifact SHA-256 และ parent
RUN_ID ทุกตัว

small governance records ที่ต้อง commit อยู่ใต้ `src/task3/versions3/records/`: append-only validation
ledger, negative-control/incident disposition, `freeze_record.yaml` และ blind-prediction ledger ·
prediction/label ต้องแยกไฟล์; label join หลัง verify prediction hash เท่านั้น · experiment record ที่
ขาด required field หรือมี artifact hash หาไม่เจอ = `INVALID`, ไม่ใช่ “บันทึกทีหลัง”

#### 12.4 Operational handoff and monitoring

ก่อนวัน blind ต้องทำ dry run อย่างน้อย 5 วันทำการโดยไม่เปลี่ยน frozen logic · runbook ประจำวัน:
ตรวจ market calendar/data freshness/hashes → build ถึง cutoff → gate+fallback → สร้าง raw prediction
สองตำแหน่ง → เขียน timestamp/SHA-256/model ID ก่อน 16:00 → lock file → join official label ภายหลัง ·
อนุญาต monitor เฉพาะ latency, coverage, data freshness, schema/gate/fallback rate; **ห้าม monitor metric
เพื่อ trigger refit หรือเปลี่ยนโมเดลระหว่าง blind window**

failure ให้ใช้ fallback ข้อ 4.5 พร้อม reason code; ห้ามแก้ prediction หลัง lock · late/missing prediction,
hash mismatch หรือ manual intervention ต้องเข้า incident ledger และยังอยู่ในการรายงาน coverage

#### 12.5 Definition of Done

v3 พร้อมใช้งานเมื่อ: (1) หัวข้อ 1–12/companion docs ไม่มี conflict/TBD และผ่าน owner+Claude review,
(2) data/split/feature/model/environment registries มี hashes, (3) tests ข้อ 10 และ clean replay ผ่าน,
(4) 20-config cap/ledger ตรวจนับได้, (5) champion+B0 action ถูก freeze ก่อน `S2`, (6) prediction
`S2` ถูก hash ก่อน label และผลถูกบันทึกโดยไม่แก้ champion, (7) `R3`/5-day dry run/live fallback
ผ่าน และ (8) local links, Markdown, CI, `git diff --check` และ final freeze record ผ่าน · ขาดข้อใด
เอกสารคง `DRAFT` และใช้ `B0_RW` เป็น safe action

#### 12.6 Final changelog and deviation disclosure

change-history authority ยังคงอยู่ข้อ 1.10 แห่งเดียว · ทุก implementation/freeze/deployment change
ต้อง append แถวที่ระบุ protocol version, section, class, เหตุผล, evidence visibility, behavioral impact,
approval และ affected artifact hashes · final report ต้องแจกแจง planned-versus-executed configs,
`NOT_RUN`/`INVALID`/incident/deviation ทั้งหมด; ห้ามสร้าง changelog อีกชุดหรือเขียนทับประวัติเดิม

แนวทาง reproducibility ยึด [Pineau et al. (2021), *Improving Reproducibility in Machine Learning
Research*](https://jmlr.org/papers/v22/20-303.html), artifact evidence ยึด
[ACM Artifact Review and Badging](https://www.acm.org/publications/policies/artifact-review-and-badging-current)
และ provenance fields ยึด [SLSA Provenance v1.2](https://slsa.dev/spec/v1.2/provenance) · SHA-256
ยึด [NIST FIPS 180-4](https://doi.org/10.6028/NIST.FIPS.180-4)

ก่อนเปลี่ยนข้อ 12 เป็น `เสร็จแล้ว` ต้องสร้าง/verify command, lockfile, schemas, runbook, dry-run
evidence และ freeze record จริง พร้อม owner sign-off และ Claude Opus Max review
