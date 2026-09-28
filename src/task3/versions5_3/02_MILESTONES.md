# Task 3 v5.3 — Milestones and Acceptance Criteria

- Revision: `5.3-next-trading-day`; drafted `2026-09-16`.
- Status: `M4_DONE_NOT_READY`; M4 no-finalist decision accepted เมื่อ `2026-09-27`
- Source of truth: [03_PROTOCOL.md](03_PROTOCOL.md)
- Scope: ทำ workflow M0–M7 ใหม่ด้วยชุดตัวเลือกและกติกา v5.2 โดยทำนายราคาปิดวันซื้อขายถัดไป
- M0 evidence และสถานะล่าสุดอยู่ใน [04_M0_REPORT.md](04_M0_REPORT.md)
- M1 evidence และสถานะล่าสุดอยู่ใน [05_M1_REPORT.md](05_M1_REPORT.md)
- M2 evidence และสถานะล่าสุดอยู่ใน [06_M2_REPORT.md](06_M2_REPORT.md)
- M3 evidence และสถานะล่าสุดอยู่ใน [07_M3_REPORT.md](07_M3_REPORT.md)
- M4 evidence และสถานะล่าสุดอยู่ใน [08_M4_REPORT.md](08_M4_REPORT.md)

## 1. Purpose and inherited scope

คง data releases, source universe, feature definitions, baseline formulas, model roster,
search spaces ที่มีอยู่ และ decision thresholds เดิม ทำ selection ใหม่ด้วย next-day development labels
ผู้ชนะ data/feature/model และค่าที่ tune ได้จึงไม่จำเป็นต้องเหมือน v5.2

M0 ต้อง freeze target representation ใหม่ตาม target policy, MD ต้อง freeze origin/target mapping,
และทุก fold ต้อง purge label ที่ยังไม่รู้ ณ เวลาฝึก รายละเอียดทั้งหมดอยู่ใน protocol
ไม่ยกผล, fitted states, จำนวนแถว, hashes หรือ owner acceptance ของรุ่นเก่ามาเป็นผล v5.3

## 2. Global completion rules

| Field | Values |
|---|---|
| `work_status` | NOT_STARTED, IN_PROGRESS, AWAITING_ACCEPTANCE, DONE, REOPENED |
| `readiness` | NOT_READY, READY, LOCKED |
| `decision` | PENDING, PROMOTE, PARK, REJECT, FREEZE, REPORT_ONLY |
| `blockers` | issue/reason, owner, evidence ที่ต้องใช้ปิด |

DONE หมายถึงงานครบและรับรองแล้ว ไม่ได้แปลว่า model ชนะ baseline
scientific REJECT, DATA_UNAVAILABLE, support failure และ technical FAIL ต้องแยกความหมาย
แต่ละ phase ส่งต่อเมื่อ input/evidence ครบและ owner รับรองตาม workflow เดิม
การอนุมัติเอกสารไม่เป็นการอนุมัติเปิด final test, commit, push หรือเปลี่ยน remote

ทุก run ต้องเชื่อม protocol/spec/config → inputs/folds → fit/predictions → metrics/decision
ด้วย versioned IDs และ digests พร้อม origin/target dates, cutoff, purge reasons, fit cutoff,
feature/parameter order, seeds, environment, failures และ approval timestamp
ใช้ run directories ใหม่เสมอ; เก็บ rejection/failure/inconclusive และ reproduction ครบ

หากพบ defect ให้หยุด downstream ที่ได้รับผลกระทบ ทำ impact analysis, mark evidence ที่ใช้ไม่ได้
เป็น INVALIDATED, สร้าง revision/run ใหม่และถอน readiness ตาม dependencies
การแก้ defect ไม่ทำให้ test ที่เปิดแล้วกลับเป็น untouched

## 3. Milestone map and initial status

```text
M0  Protocol + Target Freeze
 ↓
MD  Data Readiness + Origin/Target Mapping + Purged Fold Freeze
 ↓
M1  Baseline Pipeline
 ↓
M2  Data / Information Screening
 ↓
M3  Feature Family Screening
 ↓
M4  Model Comparison
 ↓
M5  Finalist Tuning
 ↓
M6  Ablation / Sensitivity / Robustness
 ↓
MF  Final Freeze
 ↓
M7  One Authorized Final Evaluation
```

| Milestone | Work status | Readiness | Decision |
|---|---|---|---|
| M0 | DONE | READY | FREEZE |
| MD | DONE | READY | FREEZE |
| M1 | DONE | READY | FREEZE |
| M2 | DONE | READY | FREEZE |
| M3 | DONE | READY | FREEZE |
| M4 | DONE | NOT_READY | REJECT |
| M5 | NOT_STARTED | NOT_READY | PENDING |
| M6 | NOT_STARTED | NOT_READY | PENDING |
| MF | NOT_STARTED | NOT_READY | PENDING |
| M7 | NOT_STARTED | LOCKED | PENDING |

M0 มีสองส่วน: เขียน/รับรอง contract ก่อน MD; หลัง MD freeze data/folds จึงรัน M0 target screen
และปิด target freeze ให้ M1 ไม่รัน target experiments ก่อน data readiness ผ่าน

## 4. M0 — Protocol and Target Freeze

### Objective and entry

ล็อกโจทย์ `X_t → C_n(t)` ณ 15:59 ของ t และกำหนดกติกาก่อนทดลอง
อ่าน protocol และ parent method references ครบ ระบุ owner, allowed partitions และ test lock

### Required work

- แปลง prediction contract เป็น config: symbols, timezone, origin date, target date, cutoff/deadline
- Pin sources/calendar และช่วง development/final เดิมตาม protocol §3
- Implement next-session mapping และ T0–T3 transforms/inverses แยกจาก feature builders
- Implement availability-aware fold purging, leakage fixtures และ metrics reference fixtures
- รับรอง contract เพื่อเปิด MD; เมื่อ MD ผ่านแล้วรันทั้งสี่ targets ด้วย F0/anchors เดิม
- บันทึก recommendation ตามกฎเดิมและ working-target decision ต่อหุ้น
- ถ้าคง T3 ต่างจาก recommendation ให้ระบุ structural choice ชัดเจนก่อน M1

### Deliverables and exit

Approved protocol/config, target experiment spec, all-target predictions/metrics,
verification report และ v5.3 target manifest ที่มีสูตร inverse/owner acceptance
ปิด M0 เมื่อ MD ผ่าน, gates ผ่าน, working target freeze และไม่มีค่าที่ M1 ต้องใช้ค้าง
ห้ามเลือก representation จาก final outcomes หรืออ้างว่าผลรุ่นเดิมเป็นผล next-day

## 5. MD — Data Readiness and Mapping Freeze

### Objective and entry

ตรึงข้อมูล, forecast origins, next-session labels และ outer folds ก่อน target/baseline fit
เข้าได้หลังส่วน contract ของ M0 ได้รับรอง ไม่ต้องรอ M0 target screen

### Required work

- Run DQ01–DQ10 บน permitted development sources ด้วย thresholds เดิม
- Map next session จาก calendar เต็มก่อนกรอง origins; แยก feature data ออกจาก future label join
- บันทึก PIT exclusions, HORIZON_OUT_OF_WINDOW และ missing/invalid labels แยกเหตุผล
- Validate intersection ของสองหุ้น และ common pair keys สำหรับทุก comparator
- Preserve outer validation date blocks เดิม; derive train/purge/score keys ของ v5.3 ใหม่
- ตรวจ cross-boundary labels และ fit availability โดยเฉพาะ origin ก่อน validation/test
- Freeze scoring/fold/calendar/source manifests และ count/digest ของ v5.3
- บันทึก test exposure metadata เป็น UNTOUCHED_VERIFIED / PREVIOUSLY_EXPOSED / UNKNOWN

### Deliverables and exit

Data-quality report, session facts, origin-target mapping, exclusions/purge ledger,
scoring manifest และ development-fold manifest ภายใต้ namespace ใหม่
ทุก gate PASS; no source expansion, no sealed decode; จำนวนแถว derive จริง ไม่ลอก 1,119/741
missing label ภายใน window ที่ยังแก้ไม่ได้ block scoring ไม่ drop เงียบ ๆ
MD ส่ง input ที่ freeze แล้วกลับให้ M0 target screen; M1 ต้องรอทั้ง M0 และ MD ปิด

## 6. M1 — Baseline Pipeline

### Objective and entry

สร้าง reference difficulty ของ next-day task เข้าเมื่อ M0/MD DONE + READY

### Required work

- Run B0=L_t, B1 training-target mean, B2 OLS F0 ตาม protocol §8
- Train B1/B2 ใหม่ทุก purged fold ไม่ใช้ saved fitted states หรือ scores เก่า
- Save pooled/per-fold price metrics, pair keys, coverage, timing และ failures
- Verify target inverse, train-only fitting, metric formulas, replay และ serialization
- Pin baseline/reference manifest เพื่อให้ M2 reproduce ได้

### Deliverables and exit

Baseline specs/configs, predictions, metrics, verification และ owner-accepted reference manifest
M1 ผ่านได้แม้ learned baseline ไม่ชนะ B0 แต่ห้ามอ้างว่ามี predictive signal
baseline ที่ใช้ C_t ณ origin cutoff หรือใช้ label ของ validation ใน fit ถือว่า invalid

## 7. M2 — Data / Information Screening

### Objective and entry

ทดสอบ universe ของ data/information เดิมกับ target ใหม่ เข้าเมื่อ M1 DONE + READY
freeze source contracts, ladder order, transforms, parent comparison และ budget ก่อน fit

### Required work

- Re-audit sources ที่มีอยู่บน v5.3 origins; ใช้ membership/minimum-members rules เดิม
- Run daily ladder และ intraday E01–E04 ตาม protocol §10 และ parent specs
- ใช้ frozen target/F0/folds/baselines และสอง anchors เดิม
- Gate A/B/C ตัดสิน PROMOTE/PARK/REJECT ต่อหุ้นบน population เดียวกัน
- บันทึก DATA_UNAVAILABLE/NOT_TESTABLE และ dependencies ที่รันไม่ได้
- Freeze information set จากผล v5.3; ไม่รับ D0 จาก old accepted registry อัตโนมัติ

### Deliverables and exit

Source/membership contracts, specs/configs, predictions/metrics/diagnostics,
all-branch decisions, PARK ledger และ accepted information-set manifest ใหม่
ทุก branch มี terminal record และ owner acceptance; parent ยังเดินต่อได้หาก challengers REJECT
ห้าม acquisition หรือ basket/feature search เพิ่มเพื่อให้ branch ผ่าน

## 8. M3 — Feature Family Screening

### Objective and entry

ทดสอบชุด F1/F2/F3 เดิมบน accepted information set ใหม่ เข้าเมื่อ M2 DONE + READY

### Required work

- คง F0 เจ็ดตัว, feature formulas/lookbacks/availability และ train-only preprocessing
- Run F1/F2/F3 เป็น siblings กับ common frozen parent; FX_ALL report-only
- ใช้ promotion/tie rules เดิมและไม่สร้าง union หลังเห็นผล
- Verify denominator guards, warm-up, same-day/future label perturbation และ exact pair digest
- Freeze ordered feature registry ต่อหุ้น รวม source-derived columns ที่ M2 รับรอง
- ส่ง PARK items ไป M6 ตาม policy เดิมโดยไม่แอบเพิ่มเป็น accepted input

### Deliverables and exit

Feature specs/configs, availability proof, all-family results/decisions และ accepted registry
ไม่มี input choice ค้างก่อน M4; registry อาจต่างจาก F0+F1 ของ v5.2 ได้
ไม่มี family ผ่านให้คง parent ไม่ลด threshold เพื่อให้มีผู้ชนะ

## 9. M4 — Model Comparison

### Objective and entry

เลือก model families ใหม่จาก next-day evidence เข้าเมื่อ M3 DONE + READY
freeze settings, shapes, seeds, budget และ finalist rules ก่อน fit

### Required work

- Evaluate Track A สิบ candidates และ Track B สาม candidates ตาม protocol §11
- คง architecture/training settings เดิม; optional ANN3/PatchTST ปิด
- ANN ต้องมี evidence จริงในรอบนี้ ไม่ใช้ผล ANN ของ v5.2 แทน
- Derive input dimension/parameter counts จาก registry ใหม่; context 20 eligible sessions
- Fit target/X scalers บน permitted training rows; purge supervised endpoints ให้ถูกเวลา
- Update hurdle auxiliary label ให้เป็น next-day move โดยไม่ใช้ routing จาก actual validation
- Reproduce v5.3 references; report support failures, runtime และ primary/per-fold metrics
- Select <=2 finalists ต่อหุ้นตาม gates และ simplicity/family rules เดิม

### Deliverables and exit

Model configs, training/support evidence, predictions/rankings, verification และ finalist registry
มี eligible finalists และ owner acceptance จึง READY สำหรับ M5
ไม่มีผู้ผ่านปิดแบบ DONE + NOT_READY + REJECT พร้อม NO_ELIGIBLE_FINALIST
การต่อ M5-R ต้องมี v5.3 exception record ตาม protocol §12; approval เก่าใช้แทนไม่ได้

## 10. M5 — Finalist Tuning

### Objective and entry

Tune finalists แบบจำกัดด้วย nested chronological selection เข้าเมื่อ M4 READY
หรือมี explicit v5.3 M5-R exception ที่ลงทะเบียนไว้ก่อน fit

### Required work

- Resolve branch spec: Ridge/ExtraTrees ใช้ grid/lambda/budget เดิมตาม protocol §12
- ถ้า finalist อื่นชนะ ให้รับรอง finite tuning spec ก่อนรัน เพราะ old config ไม่มี grid ให้
- Inner 189 nominal sessions + 3 blocks ภายในแต่ละ outer train; purge ทุก inner boundary
- Fit preprocessing แยก inner train, เลือกด้วย inner OOF price metrics แล้ว refit outer train
- Retain all trials, settings, seeds, fit counts, B0-only selections และ failures
- Apply outer gates เดิม; calibrate selected complete procedure บน permitted development เท่านั้น
- เลือก proposed champion ต่อหุ้นโดยไม่สืบทอด alpha/lambda เดิม

### Deliverables and exit

Approved tuning config/spec, trial ledger, inner/outer predictions, selections,
calibrated model states, reproducibility และ proposed-champion manifest
ผ่าน gates และ nonzero calibrated model พร้อม owner acceptance จึงเข้า M6
ไม่ผ่านให้ terminal outcome ตาม protocol; ห้ามขยาย grid หรือเอา final test มาช่วยเลือก

## 11. M6 — Ablation, Sensitivity and Robustness

### Objective and entry

ตรวจความจำเป็นของ inputs และความเสถียรของ proposed champion เข้าเมื่อ M5 READY
freeze variations/regimes/budget ตาม actual v5.3 winner ก่อน fit

### Required work

- Rerun complete nested procedure สำหรับ T0–T3 sensitivity และ accepted-feature ablations
- คง winning procedure เป็น reference; ไม่ย้าย calibration settings ย้อนเข้า outer folds
- ใช้ limited registered local parameter/lambda perturbations เป็น diagnostics
- Apply incremental, unresolved-improvement และ regime gates ตาม protocol §13
- Report fold/year/regime/bias/tail/coverage counts รวม failures
- Audit train-only preprocessing, label timing, deterministic replay, serialization และ latency
- ถ้า champion/input ต่างจาก Ridge/F0+F1 ให้ freeze branch-specific keys/budget ก่อนรัน

### Deliverables and exit

Ablation/target-sensitivity/local-policy results, robustness/integrity reports,
candidate manifest และ draft final read plan
ผ่าน technical/performance gates ที่ applicable และ owner acceptance จึง FREEZE_ELIGIBLE
ถ้า fail หยุดที่ terminal outcome; การกลับไปแก้ต้องเป็น revision/experiment ใหม่ที่เปิดเผย

## 12. MF — Final Freeze

### Objective and entry

ตรึง complete v5.3 system เข้าเมื่อ M6 DONE + READY โดยไม่มี development decision ค้าง

### Required work

- Freeze target/inverse, origin/target semantics, source/feature order, model/settings และ refit policy
- Pin v5.3 fitted model/scalers จาก permitted full development; ไม่ใช้ v5.2 bundle
- Freeze final population rules, metrics/slices, missing/fallback rules และ report template
- Pin code/config/environment/input digests และ exact CLI command ที่สร้างและตรวจแล้ว
- Dry-run บน development/fixtures; sealed access ต้องยังถูกปฏิเสธ
- บันทึก exposure status จาก audit metadata และกำหนดชื่อ/ข้อจำกัด final evidence ให้ถูกต้อง
- Owner accept final manifest; ขอ authorization เปิด test แยกจาก freeze acceptance

### Deliverables and exit

Immutable FROZEN final-system manifest, verified runner/read plan, dry-run/reproducibility evidence
และ owner acceptance ไม่มี search/threshold/parameter ค้าง
M7 พร้อมรันเฉพาะเมื่อมี single-use authorization ที่ตรง run ID และ manifest digest
untouched claim ทำได้เฉพาะ UNTOUCHED_VERIFIED ไม่ได้เกิดจากการเปลี่ยนเลข version

## 13. M7 — One Authorized Final Evaluation

### Objective and entry

ประเมิน frozen next-day system และรายงานตามจริง เข้าเมื่อ MF ผ่านและ authorization ครบ

### Required work

- Execute exact frozen procedure และบันทึก access/run record
- Walk origin dates ตามเวลา ใช้ feature history ที่รู้ทัน cutoff และ static fitted state
- Persist predictions พร้อม target dates และ hash ก่อน join official target labels
- Score pairs ใน final window ตาม boundary rules พร้อม exclusions/coverage/failures
- Report price RMSE ต่อหุ้นเทียบ B0 และ secondary metrics/slices ที่ freeze ไว้
- เปิดเผย prior exposure/reuse/unknown status ถ้ามี ไม่อ้าง untouched โดยไม่มีหลักฐาน
- ไม่เปลี่ยน model, parameters หรือ protocol ตามผล final

### Deliverables and exit

Immutable predictions, metrics, run manifest, exposure/deviation/failure record,
final v5.3 report และ owner acceptance จากนั้น DONE + REPORT_ONLY
ผลไม่ดีไม่เป็นเหตุให้ tune แล้วเปิดช่วงเดิมซ้ำในฐานะ independent final test

## 14. Implementation order and handoff checklist

1. สร้าง namespace/configs/registries/specs ของ v5.3 ตาม protocol; pin method reference revisions
2. Implement origin-target mapping, permitted readers และ fold purging พร้อม fixtures
3. Complete M0 contract → MD → M0 target screen/freeze → M1
4. Run M2/M3 ใหม่ แล้ว resolve actual input registry/shapes ก่อน M4
5. Resolve M5 branch/tuning spec และ M6 variation spec ตามผู้ชนะจริงก่อนแต่ละ stage
6. Freeze และ dry-run ระบบก่อน M7 authorization; เก็บ evidence ใหม่ทุกขั้น

ไฟล์ config/registry/output ที่กล่าวถึงสำหรับ v5.3 เป็น deliverables ที่ต้อง build ไม่ได้สร้างแล้ว
อย่าคัดลอก approval/status/hash/path ของผล v5.2 มาทั้งไฟล์โดยไม่แก้ lineage
งานนี้ยังไม่ได้แก้ source, dependency, data หรือรัน training/test evaluation

ก่อน report completion ของ implementation ให้รัน targeted tests, Python 3.11 import/syntax,
CI checks ที่เกี่ยวข้อง, `git diff --check` และตรวจ working tree; รายงานทุกไฟล์ที่เปลี่ยน
พร้อม limitations และสถานะ commit/push/remote ตาม repository instructions
