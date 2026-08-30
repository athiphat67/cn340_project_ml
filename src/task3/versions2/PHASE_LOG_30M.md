# Phase Log — Task 3 · Experiment Version 2 (30-minute dataset)

- **Experiment version:** `task3-30m-v2`
- **Protocol / source of truth:** [`MODEL_DEVELOPMENT_GUIDE_30M.md`](MODEL_DEVELOPMENT_GUIDE_30M.md)
- **สถานะเอกสาร:** บันทึกผล — ตรงข้ามกับ guide ที่เป็น pre-registration
  เอกสารนี้ **ไม่แก้กติกา** ถ้าตัวเลขในนี้ขัดกับ guide ให้ถือว่า guide ถูก
- **ขอบเขตของบันทึกรอบนี้:** D-preprocess → D9, C1–C6 และ T1–T8 (`2026-08-30`)
- `data/processed/**` ถูก `.gitignore` → ไฟล์ artifact เป็น local เท่านั้น
  RUN_ID และ sha256 ในเอกสารนี้คือหลักฐานที่ commit ได้ (§21.1)

> External validation ถูกอ่านหนึ่ง batch ใน C3 และ final test ถูกอ่านหนึ่งครั้งใน T5 ตาม
> protocol แล้ว สถานะปัจจุบันคือ `USED_ONCE_DO_NOT_RETUNE`; ห้ามอ้างว่า test ยัง untouched

---

## 1. Phase ที่ปิดไปก่อนหน้า

| Phase | สถานะ | RUN_ID | หลักฐาน |
|---|---|---|---|
| F0–F8 Foundation | `FROZEN` | `20260830T105406567438Z` | `foundation_freeze/foundation_freeze.json` |
| D0–D2 | `PASS` | `20260830T1446…` | hypothesis registry → feature registry → `features_train.parquet` (319 symbol-days) |
| D3 causal + null | `PASS` / `REPORTED` | `20260830T144639245771Z` | `leakage_audit.json`, `mechanism_audit.json` |
| D4 parity | `PASS` | `20260830T144641500953Z` | `cross_bundle_parity.json` |
| C1–C6 | `PASS` | `20260830T1557…` → `20260830T160949205987Z` | validation batch, B1 decision, audit 29/29 |
| T1–T8 | `PASS_WITH_REPORTING_CORRECTION` | `20260830T162641969026Z` | one-shot test + correction with 0 additional target reads |

**ผลของ D3 ที่กำหนดขนาด bundle ในรอบนี้** — H05 ปฏิเสธ null N5 ไม่ได้
`n_flat_bars_pre_cutoff` และ `range_ticks` จึงถูก demote ออกจากทุก predictive bundle

| Bundle | pre-registered | effective |
|---|---:|---:|
| `BUNDLE_F0` / `F1` / `F2` / `F3` | 3 / 9 / 14 / 17 | ไม่เปลี่ยน |
| `BUNDLE_F4` | 21 | **19** |
| `BUNDLE_FOCUS` | 7 | **5** |

`BUNDLE_FOCUS` ที่เหลือ 5 ตัวคือ F0 สามตัว + `last_bar_move_ticks` +
`last_bar_move_ticks_capped` → เหลือ phenomenon เดียวคือ **P1 reversal (H04)**

---

## 2. D-preprocess — pipeline และ fit-scope proof

| | |
|---|---|
| Module | [`v2_06_preprocess.py`](v2_06_preprocess.py) |
| RUN_ID | `20260830T145722670516Z` |
| Artifacts | `preprocessing_spec.json`, `fit_scope_proof.json` |
| สถานะ | **PASS** — 96 scopes ตรวจแล้ว, 0 violation |

- Pipeline คือ `Pipeline([FitScopeProbe, ColumnTransformer, model])` — ไม่มี transform นอก Pipeline
- Ridge / MLP → `RobustScaler` · GradientBoosting / RandomForest → `passthrough` (§13.1)
- **ไม่มี imputer** ตาม §13.2 ข้อ 3 · matrix ทุกก้อนถูก assert ว่า finite ก่อน fit และก่อน transform
  ถ้าไม่ finite จะ `raise NonFiniteFeatureError` ไม่ซ่อมและไม่เติม 0
- Serialization round-trip (§13.2 ข้อ 6 / check 25): `max|Δ| = 0.0` < `1e-12`

**วิธีปิด check 18** — probe เป็น identity step ที่วางไว้ **หน้า** ColumnTransformer สิ่งที่ probe
บันทึกจึงเป็นสิ่งที่ ColumnTransformer เห็นจริง ไม่ใช่คำประกาศในไฟล์ spec · การตรวจใช้
**เซตของ trade_date** ไม่ใช่แค่ min/max เพราะ min/max ซ่อนวัน fold-validation ที่อยู่ตรงกลางได้
เงื่อนไข FAIL มีสามแบบ: fit เห็นวันนอก fold-train, มี fit เกิดขึ้นตอน predict,
หรือไม่มี fit ถูกบันทึกเลย (แปลว่า probe ไม่ทำงาน) · ทั้งสามแบบมี unit test เป็น negative control

---

## 3. D5 — Bundle screen

| | |
|---|---|
| Module | [`v2_07_train.py`](v2_07_train.py) |
| RUN_ID | `20260830T151142950874Z` |
| สถานะ | **PASS** |
| `experiments.jsonl` sha256 | `0998ca2691599af0939347b784067fe530b5875e5bc247a723cca30b730f381b` |
| `oof_predictions.parquet` sha256 | `cbea19345d5357ca72b40c70adf5107d07c04e625f134969f6877ae32a9df4d2` (4,896 แถว) |

### 3.1 Configuration ที่ freeze ไว้ก่อนรัน

| Family | config_id | Params | Seeds |
|---|---|---|---|
| Ridge | `ridge-a1` | `alpha=1.0`, `fit_intercept=False` | 42 (deterministic → seed std = 0 โดยนิยาม) |
| GradientBoosting | `gb-d2-lr005` | `n_estimators=200`, `learning_rate=0.05`, `max_depth=2`, `subsample=0.8` | 42, 43, 44 |

- `fit_intercept=False` ตามเหตุผลเดียวกับ B4: บน gap target intercept ที่ไม่ถูก penalize
  จะไม่หดเข้าหา B1 และ B1 คือสิ่งที่ต้องชนะ
- GB ใช้ depth-2 เพราะ fold-train มีเพียง 58–140 แถวต่อหุ้น ซึ่ง default depth-3 ของ sklearn
  overfit ก่อนจะ generalize

### 3.2 เงื่อนไข §12.7 ของ phenomenon block — ผ่านครบทั้ง 4 ข้อ

| # | เงื่อนไข | ผล |
|---|---|---|
| 1 | screen `BUNDLE_F0`–`F3` ครบและบันทึกแล้ว | ✅ 8 trials/หุ้น |
| 2 | mechanism card H04/H05 ครบและ hash **ก่อน** สร้าง feature | ✅ D1 `created_at` < D2 `created_at` |
| 3 | งบเหลือหลังหักตาม §14.3 | ✅ `8 + 4 + 12 = 24 ≤ 24` |
| 4 | feature ที่เหลือใน block ผ่าน null tests | ✅ `last_bar_move_ticks*` verdict `PREDICTIVE` |

### 3.3 ผล — median skill vs B1 บน 4 anchored train folds

`skill_vs_b1 = 1 − MAE_model / MAE_B1` บน sample key ชุดเดียวกัน · **ค่าบวกคือชนะ B1**

| Symbol | Bundle | n_feat | Ridge | GB | folds บวก (best) | Gate 3 |
|---|---|---:|---:|---:|---:|---|
| ADVANC | `BUNDLE_F0` | 3 | **−0.0914** | −0.2499 | 0/4 | FAIL |
| ADVANC | `BUNDLE_F1` | 9 | **−0.0988** | −0.1320 | 0/4 | FAIL |
| ADVANC | `BUNDLE_F2` | 14 | **−0.1264** | −0.1771 | 1/4 | FAIL |
| ADVANC | `BUNDLE_F3` | 17 | **−0.2205** | −0.2739 | 0/4 | FAIL |
| ADVANC | `BUNDLE_F4` | 19 | **−0.2257** | −0.2990 | 0/4 | FAIL |
| ADVANC | `BUNDLE_FOCUS` | 5 | **−0.0886** | −0.1968 | 1/4 | FAIL |
| KBANK | `BUNDLE_F0` | 3 | **−0.0577** | −0.1527 | 0/4 | FAIL |
| KBANK | `BUNDLE_F1` | 9 | **−0.0246** | −0.1827 | 0/4 | FAIL |
| KBANK | `BUNDLE_F2` | 14 | **−0.0600** | −0.2029 | 0/4 | FAIL |
| KBANK | `BUNDLE_F3` | 17 | −0.1656 | **−0.1545** | 0/4 | FAIL |
| KBANK | `BUNDLE_F4` | 19 | −0.1789 | **−0.1466** | 1/4 | FAIL |
| KBANK | `BUNDLE_FOCUS` | 5 | **−0.0464** | −0.1539 | 1/4 | FAIL |

**ไม่มี trial ใดผ่าน Gate 3** — ทั้ง 24 trial (48 seed-run) มี median skill ติดลบ
ค่าที่ดีที่สุดของทั้งการทดลองคือ KBANK `BUNDLE_F1` Ridge ที่ `−0.0246`
Gate 3 ต้องการ `≥ +0.02` และ fold-level skill เป็นบวก ≥ 3/4 folds

**ข้อสังเกตที่ตรงกับที่ guide เตือนไว้**

1. Bundle ใหญ่ขึ้น = แย่ลงอย่างเป็นระบบ ทั้งสองหุ้น (`F3`, `F4` แย่กว่า `F0` ชัดเจน)
   บน `n = 319` ต้นทุน variance ของ feature ที่เพิ่มปรากฏตั้งแต่ใน train-CV แล้ว
   ไม่ต้องรอถึง valid ตามที่ §15.3 คาด
2. GB แพ้ Ridge เกือบทุกช่อง — ที่ 58–140 แถวต่อ fold-train แม้ depth-2 ก็ยังมากเกินไป
3. `BUNDLE_FOCUS` (5 features) เป็นตัวที่ดีที่สุดในบรรดา bundle ที่มี phenomenon
   และดีกว่า `BUNDLE_F4` (19 features) ทั้งสองหุ้น → simplicity ไม่ใช่แค่ tie-break แต่ชนะจริง

---

## 4. D6 — Bundle decision

| | |
|---|---|
| RUN_ID | `20260830T151149692835Z` |
| Artifact | `bundle_decision.json` |
| Selected | **ADVANC → `BUNDLE_F0`** · **KBANK → `BUNDLE_FOCUS`** |

### 4.1 Chain ตาม §15.3

| Symbol | Step | Δ median skill | delta ≥ 0.005 | folds ที่แย่ลง | keep |
|---|---|---:|---|---:|---|
| ADVANC | F0 → F1 | −0.0074 | ✗ | 2 | ✗ |
| ADVANC | F3 → F4 (§12.12) | −0.0052 | ✗ | 3 | ✗ |
| KBANK | F0 → F1 | **+0.0331** | ✓ | **3** | ✗ |
| KBANK | F3 → F4 (§12.12) | +0.0079 | ✓ | **3** | ✗ |

**เคส KBANK F0 → F1 คือจุดที่ stability rule ทำงานจริง** — delta ผ่านเกณฑ์สบาย ๆ (+0.0331)
แต่ 3 ใน 4 folds แย่ลง กติกา "ไม่แย่ลงมากกว่า 1 fold" จึงปฏิเสธ · ถ้าตัดสินด้วย median
อย่างเดียวจะเก็บ `BUNDLE_F1` ไว้โดยที่ gain มาจาก fold เดียว · เคสเดียวกันเกิดกับ F3 → F4

### 4.2 การตีความที่ต้องบันทึก — family aggregation

§15.3 เขียน `median_skill(F_k)` โดยไม่ระบุว่าเมื่อ screen สอง family แล้วต้องรวมอย่างไร
**กติกาที่ใช้และบันทึกไว้ใน artifact:** skill ของ bundle = ค่าที่ดีกว่าของสอง screen family
เหตุผลคือ bundle screen ถามว่า *feature set นี้มีสัญญาณให้ learner ที่สมเหตุสมผลจับได้หรือไม่*
ส่วนการเลือก family เป็นงานของ D8 · ตัวเลขราย family ถูกเก็บไว้ใน `skill_table.by_family`
ทั้งหมด เพื่อให้ตรวจได้ว่าสอง family เห็นตรงกันหรือไม่
🚩 นี่คือ **การตีความ ไม่ใช่ข้อความที่ guide เขียนไว้ตรง ๆ** — ถูกทำเครื่องหมาย
`family_aggregation_is_an_interpretation: true` ใน `bundle_decision.json`

### 4.3 Simplicity tie-break

- ADVANC: candidates = {`BUNDLE_F0` −0.0914, `BUNDLE_FOCUS` −0.0886} · best = `FOCUS`
  แต่ `F0` ห่างเพียง 0.0028 (< 0.005) → เลือก **`BUNDLE_F0`** (3 features) ตาม §15.3
- KBANK: candidates = {`BUNDLE_F0` −0.0577, `BUNDLE_FOCUS` −0.0464} · ห่าง 0.0113 (> 0.005)
  → เลือก **`BUNDLE_FOCUS`** (5 features)

---

## 5. D7 — Experiment log และงบ

| | |
|---|---|
| RUN_ID | `20260830T151149724995Z` |
| Artifacts | `trial_budget_ledger.json`, `experiment_log_audit.json` |
| สถานะ | **PASS** |

| รายการ | ผล |
|---|---|
| Experiment records | 48 · ครบ schema §14.4 ทุกข้อ · ไม่มี `experiment_id` ซ้ำ |
| Trials ใช้ไป | **12 / 24 ต่อหุ้น** (bundle screen 8 + phenomenon block 4) |
| งบเหลือ | 12 ต่อหุ้น (pooled 1 + price-level 1 + family screen 4 + tuning 6) |
| Failed runs | 0 |
| Sample-key parity (check 26) | ✅ `keys(model) == keys(B1)` ทุก fold ทุกหุ้น |
| Fit scope (check 18) | ✅ ไม่มี violation ใน 48 run |
| Reconstruction (check 22) | ✅ assert ทุก fold ตอนรัน |
| Determinism | ✅ รัน D5 สองครั้ง → `oof_predictions.parquet` sha256 เท่ากัน |

### Stop rules (§24.1–24.2)

| Rule | สถานะ |
|---|---|
| S1 · ใช้ pre-registered bundle ครบ 4 | **TRIGGERED** — F0–F3 รันครบแล้ว |
| S4 · gain ต่ำกว่า practical threshold `0.02` | **TRIGGERED** — best = −0.0246 |
| S5 · trial cap | ยังไม่ถึง (12/24) |
| S10 · skill > 0.30 (สงสัย leakage) | ไม่ trigger — สูงสุด −0.0246 ห่างจากเพดานมาก |

S4 trigger แล้ว แต่ **ไม่ได้แปลว่าโครงการจบ** — §16.4 กำหนดว่าการตัดสิน acceptance
เกิดที่ C4 บน validation ครั้งเดียว และถ้าไม่มี candidate ผ่านครบทุก gate ผลที่รายงานคือ **B1**

---

## 6. สิ่งที่พบและต้องรายงาน — ทำไม signal ที่มีอยู่จริงถึงไม่กลายเป็น skill

วิเคราะห์จาก OOF prediction ของ `BUNDLE_FOCUS` + Ridge (train folds เท่านั้น)

| Symbol | n | `corr_gap` (OOF) | sd(pred gap) | sd(target gap) | win rate vs B1 | วันที่ `gap == 0` |
|---|---:|---:|---:|---:|---:|---:|
| ADVANC | 103 | **+0.187** | 0.356 | 1.432 | 0.359 | **35.0 %** |
| KBANK | 101 | **+0.168** | 0.177 | 0.626 | 0.396 | **31.7 %** |

**โมเดลมี correlation เป็นบวกจริงนอก fold** — reversal ของ H04 ไม่ได้หายไป
แต่แยกตามวันแล้วได้ภาพนี้:

| Symbol | Slice | n | MAE model | MAE B1 | skill |
|---|---|---:|---:|---:|---:|
| ADVANC | `target_gap ≠ 0` | 67 | 1.5031 | 1.5522 | **+0.0316** |
| ADVANC | `target_gap == 0` | 36 | 0.2937 | **0.0000** | — |
| KBANK | `target_gap ≠ 0` | 69 | 0.6430 | 0.6884 | **+0.0660** |
| KBANK | `target_gap == 0` | 32 | 0.1487 | **0.0000** | — |

**ในวันที่ราคาปิดขยับจาก anchor จริง โมเดลชนะ B1 ทั้งสองหุ้น และชนะเกินเกณฑ์ 2 %**
แต่ประมาณหนึ่งในสามของวัน `official_close` เท่ากับ `last_eligible_close` **พอดี**
ในวันเหล่านั้น B1 มี error เป็นศูนย์โดยโครงสร้าง และ prediction ที่ไม่ใช่ศูนย์แพ้เสมอ
ต้นทุนตรงนี้กลืนกำไรจากอีกสองในสามจนหมดและเหลือติดลบ

นี่คือคำอธิบายเชิงโครงสร้างว่าทำไมเพดาน skill ~2.4 % ใน §12.3 ถึงไม่ถูกแตะ: ภายใต้ MAE
เมื่อ target มี **point mass ที่ศูนย์ราว 32–35 %** ตัวทำนายที่ optimal ในเชิง L1 จะถูกดึงเข้าหา 0
ซึ่งก็คือ B1 พอดี · ปัญหาจึงไม่ใช่ "ไม่มีสัญญาณ" แต่เป็น "metric ถูกครอบโดยมวลที่ศูนย์
ซึ่งตัวทำนายต่อเนื่องชนะไม่ได้"

### 🚩 ข้อจำกัดของข้อสังเกตนี้ — ห้ามข้าม

- slice `target_gap == 0` / `≠ 0` **ไม่ได้อยู่ใน §20.1** (§20.1 มี `by_gap_sign` คือ `> 0` vs `≤ 0`
  ซึ่งรวมวันศูนย์เข้ากับวันลบ) → ตอนนี้เป็น **exploratory เท่านั้น** ห้ามอ้างเป็นหลักฐาน
- ถ้าจะรายงาน slice นี้ใน final report ต้องเพิ่มเข้า `slice_spec.json` **ก่อน** เปิด validation
  ตาม §18.2 ข้อ 10 (threshold ไม่ต้องประมาณจาก train เพราะเป็นค่า `== 0` ตรง ๆ)
  และการแก้ §20.1 เป็น protocol change ที่ต้องขออนุมัติตาม §24.3 ข้อ 4
- 🚫 **ห้ามเอาข้อสังเกตนี้ไปสร้าง candidate ใหม่** (เช่น classifier ทำนายวัน gap = 0 แล้วต่อ
  regressor) ภายใน V2 — นั่นคือการออกแบบโมเดลหลังเห็นผล train-CV และต้องขึ้น
  **protocol version ใหม่** พร้อม hypothesis ที่ pre-register ก่อน

---

## 7. D8 — Family screen, diagnostics ที่ pre-register ไว้ และ tuning

| | |
|---|---|
| Module | [`v2_08_select.py`](v2_08_select.py) |
| RUN_ID | `20260830T153215870452Z` |
| สถานะ | **PASS** |
| `search_space.json` | เขียนลง disk **ก่อน** family แรกถูกให้คะแนน · sha256 `30d2a4fa2823b269…` (ผูกกับ RUN_ID จึงต่างกันทุกครั้งที่รัน) |
| `experiments.jsonl` sha256 | `263820edd2f55bb3…` (ผูกกับ RUN_ID) |
| `oof_predictions.parquet` sha256 | `c3a51683b548e17b…` (4,896 แถว) · รันสองครั้งได้ค่าเท่ากัน |

ใช้ **12 trials/หุ้น** = family screen 4 + pooled 1 + price-level 1 + tuning 6
รวมกับ D5 อีก 12 → **24/24 ต่อหุ้น เต็มเพดาน §14.3 พอดี · S5 trigger**

**Determinism cross-check** — family screen รัน Ridge และ GB ซ้ำบน bundle ที่ D6 เลือก
ได้ median skill **เท่ากันเป๊ะทั้ง 4 ช่อง** กับที่ D5 บันทึกไว้

### 8.1 Family screen (§14.1 · 4 families, 1 config/family)

| Symbol | Bundle | Ridge | RandomForest | GradientBoosting | MLP |
|---|---|---:|---:|---:|---:|
| ADVANC | `BUNDLE_F0` | **−0.0914** | −0.1413 | −0.2499 | −0.2290 |
| KBANK | `BUNDLE_FOCUS` | **−0.0464** | −0.1036 | −0.1539 | −0.1543 |

**ANN requirement ปิดแล้วตามจริง** — MLP `(64, 32)`, `alpha=1.0`, `early_stopping=False`,
`max_iter=2000` ถูกทดลองครบทั้งสองหุ้น **ไม่มี ConvergenceWarning เลย** (converge ภายในงบ iteration)
และ **แพ้ Ridge ทั้งสองหุ้น** ตามที่ §14.2 เตือนไว้ว่าห้ามตีความว่า ANN ต้องถูกเลือกเพราะเป็น requirement

### 8.2 Diagnostics ที่ pre-register ไว้ — ทั้งสองยืนยันการตัดสินใจใน guide

| Trial | ADVANC | KBANK | สรุป |
|---|---:|---:|---|
| Separate (Ridge, §8.3 primary) | −0.0914 | −0.0464 | — |
| **Pooled** (Ridge + symbol one-hot) | −0.1363 | −0.0693 | **separate ชนะทั้งสองหุ้น** → §8.3 ถูก |
| **Price-level** (Ridge บน F0 ทำนาย `official_close` ตรง ๆ) | −0.2354 | −0.1357 | แพ้ gap parameterization ชัดเจน → §6.5 ถูก · 🚫 ห้ามเลือกเป็น production ไม่ว่าผลจะเป็นอย่างไร |

### 8.3 Tuning — ≤ 2 families × ≤ 3 configs (6/หุ้น)

Families ที่เข้า tuning จาก family screen: **Ridge + RandomForest** ทั้งสองหุ้น

**Ridge alpha ladder — monotone ทั้งสองหุ้น**

| Symbol | `alpha=0.1` | `alpha=1` | `alpha=10` | `alpha=100` |
|---|---:|---:|---:|---:|
| ADVANC | −0.0919 | −0.0914 | −0.0872 | **−0.0608** |
| KBANK | −0.0481 | −0.0464 | −0.0415 | **−0.0218** |

**นี่คือผลที่ต้องอ่านให้ตรง** — `fit_intercept=False` ทำให้ `alpha → ∞` แปลว่า
`predicted_gap → 0` ซึ่งก็คือ **B1 พอดี** · การที่ skill ดีขึ้นแบบ monotone ตาม alpha
แปลว่า train-CV กำลังบอกว่า *ยิ่งโมเดลทำนายน้อยลงยิ่งดี* และ optimum อยู่ที่ขอบ
คือการไม่ทำนายอะไรเลย · สอดคล้องกับ §6 โดยตรง: เมื่อ target มีมวลที่ศูนย์ 32–35 %
ตัวทำนายที่ optimal ในเชิง L1 ถูกดึงเข้าหา 0

RandomForest แพ้ Ridge ทุก config ทั้งสองหุ้น (ดีที่สุด −0.1614 / −0.0855)

**ค่าที่ดีที่สุดของทั้งการทดลอง V2 = KBANK `tune-ridge-a100` ที่ −0.0218** ยังติดลบ
และยังไม่ผ่าน Gate 3 (`≥ +0.02` และ ≥ 3/4 folds เป็นบวก)

---

## 8. D9 — Primary freeze

| | |
|---|---|
| RUN_ID | `20260830T153339766126Z` |
| สถานะ | **FROZEN** |
| Artifacts | `freeze_manifest.json`, `model_checksums.json`, `primary_<SYMBOL>.joblib` |

| Symbol | Primary | Bundle | Params | train-CV skill | Gate 3 | model sha256 | fit rows |
|---|---|---|---|---:|---|---|---:|
| ADVANC | Ridge `tune-ridge-a100` | `BUNDLE_F0` (3) | `alpha=100`, `fit_intercept=False` | −0.0608 | FAIL | `99b26f85951ed4bd…` | 161 |
| KBANK | Ridge `tune-ridge-a100` | `BUNDLE_FOCUS` (5) | `alpha=100`, `fit_intercept=False` | −0.0218 | FAIL | `71b36826e23731b3…` | 158 |

- Challenger (diagnostic เท่านั้น ห้ามใช้ตัดสิน acceptance): `tune-ridge-a10` ทั้งสองหุ้น
- fit scope ของ primary = `2025-06-05` → `2026-02-10` (train sample เท่านั้น) · 0 violation
- serialization round-trip `max|Δ| = 0.0` ทั้งสองหุ้น · sha256 ของ `.joblib` **คงที่ข้ามการรัน**
  (probe ไม่ pickle journal token ของ process ไปด้วย ตาม §21.4)
- ตรวจแล้วว่า **ไม่มี feature ที่ปฏิเสธ null ไม่ได้หลงเหลือใน predictive bundle ของ primary**
- `freeze_manifest.json` มีครบทั้ง 10 รายการของ §18.2 รวม slice thresholds ที่คำนวณจาก
  **train เท่านั้น** (`by_volatility` terciles, `by_large_gap` p90, `by_quiet_day` median)

### พฤติกรรมของ primary ที่ freeze แล้ว (OOF, train folds)

| Symbol | n | `max|predicted_gap|` | sd | MAE | MAE B1 | win rate |
|---|---:|---:|---:|---:|---:|---:|
| ADVANC | 103 | 0.4474 | 0.1859 | 1.0692 | 1.0097 | 0.330 |
| KBANK | 101 | 0.2659 | 0.0861 | 0.4806 | 0.4703 | 0.376 |

primary ยังไม่เข้าเกณฑ์ check 23 (B1-equivalence) เพราะ `max|predicted_gap|` ยังไม่เป็นศูนย์
แต่ **หดตัวจนแทบไม่ต่างจาก B1** และยังแพ้ B1 อยู่ · ต้องรายงานตรงนี้ตามจริง

---

## 9. สถานะรวมของ stop rules

| Rule | สถานะ |
|---|---|
| S1 · ใช้ pre-registered bundle ครบ 4 | **TRIGGERED** |
| S4 · gain ต่ำกว่า `0.02` | **TRIGGERED** (best = −0.0218) |
| S5 · trial cap ครบ 24/หุ้น | **TRIGGERED** |
| S10 · skill > 0.30 | ไม่ trigger |

**งบหมดแล้ว · loop จบ** 🚫 ห้ามขยาย search space, ห้ามเพิ่ม trial, ห้ามวนกลับ D1
(§24.3 ข้อ 1 และ 3) · สิ่งที่เหลือคือ C-phases

---

## 10. คำสั่ง reproduce

```bash
python -m src.task3.versions2.v2_06_preprocess --repo-root .
python -m src.task3.versions2.v2_07_train --repo-root . --phase all
python -m src.task3.versions2.v2_08_select --repo-root . --phase all
python -m pytest tests/test_task3_v2_d5.py tests/test_task3_v2_d8.py -q
```

`v2_07 --phase all` และ `v2_08 --phase all` ต้องรันตามลำดับนี้ เพราะแต่ละ phase อ่าน
artifact ล่าสุดของ phase ก่อนหน้า · `oof_predictions.parquet` ของทั้ง D5 และ D8 มี
sha256 คงที่ข้ามการรัน (ตรวจแล้ว) ส่วน `experiments.jsonl` ต่างกันได้เพราะฝัง RUN_ID
และ `runtime_seconds` ไว้ในตัว record

---

## 11. C1–C6 — External validation, decision, refit และ audit

| Phase | RUN_ID | Status | ผลสำคัญ |
|---|---|---|---|
| C1 freeze check | `20260830T155701454314Z` | **PASS** | freeze 10 รายการและ checksum ยังตรง |
| C2 validation features | `20260830T155703313620Z` | **PASS** | 124 rows · ไม่มี target ใน artifact |
| C3 validation batch | `20260830T155715962335Z` | **PASS** | อ่าน validation target หนึ่ง batch หลัง freeze |
| C4 acceptance | `20260830T155735700550Z` | **PASS** | ทั้งสองหุ้นไม่ผ่าน Gate 1–3 → เลือก B1 |
| C5 final artifact | `20260830T155859963829Z` | **PASS** | B1 ทั้งคู่ · ไม่มี ML refit ตาม §18.5 |
| C6 audit | `20260830T160949205987Z` | **PASS** | hard checks 29/29 ผ่าน; diagnostics 20/21/23 บันทึกครบ |

Validation primary แพ้ B1 ทั้งสองหุ้น: ADVANC skill `−0.3185`, KBANK `−0.0569` และ
bootstrap CI ของ improvement อยู่ต่ำกว่าศูนย์ จึงใช้ fallback ที่ freeze ไว้ก่อนเห็น test
โดยไม่มีการ search หรือเปลี่ยน threshold เพิ่ม

---

## 12. T1–T8 — One-shot final test

| | |
|---|---|
| Test RUN_ID | `20260830T162641969026Z` |
| Reporting-correction RUN_ID | `20260830T162815100883Z` |
| Released artifact | B1 สำหรับ ADVANC และ KBANK |
| Prediction rows | 126 (63 วันต่อหุ้น) |
| Prediction sha256 | `1fc63b05991e64c1003a84a565adc0d93ac593f8e125ec5a67865abc542f36f6` |
| Test target reads | **1** |
| Retune หลัง test | **ไม่มี** |
| Final status | **PASS_WITH_REPORTING_CORRECTION** |

ลำดับ §19.2 ผ่านจาก timestamp ที่บันทึกจริง:

```text
S = 2026-08-30T16:26:41.983330Z
H = 2026-08-30T16:26:42.531871Z
A = 2026-08-30T16:26:42.539013Z
S < H < A = PASS
```

`predictions_test.parquet` ถูก hash ก่อน A และไม่มี `actual`, `official_close`, `target_gap`
หรือ error column หลัง A checksum ของ prediction ยังเท่าเดิม

### 12.1 Final test metrics — unrounded price level

| Symbol | n | MAE (THB) | MAE (tick) | RMSE | MASE | skill vs B1 | bootstrap improvement 95% CI |
|---|---:|---:|---:|---:|---:|---:|---:|
| ADVANC | 63 | 0.9365 | 0.9365 | 1.2662 | 0.9470 | 0.0000 | `[0.0000, 0.0000]` |
| KBANK | 63 | 0.5317 | 0.5317 | 0.8189 | 1.2213 | 0.0000 | `[0.0000, 0.0000]` |

skill และ CI เทียบ B1 เป็นศูนย์โดยนิยามเพราะ released artifact คือ B1 เอง CI ที่ยุบเป็นศูนย์
จึงไม่ใช่หลักฐานว่าการทดลองมีกำลังสูง รายงาน slice ทั้ง 11 นิยามพร้อม n อยู่ใน
`final_metrics.json`; slice ทั้งหมดเป็น descriptive และ n < 10 ถูกทำเครื่องหมายห้ามตีความ

### 12.2 Reporting correction — เก็บประวัติเดิม ไม่อ่าน test ซ้ำ

T run เดิมคำนวณ model metrics, slice, checksum และ `S < H < A` ถูกทั้งหมด แต่ให้สถานะ
`FAIL` เพราะ implementation ของ check `prediction_actual_key_parity` เปรียบ 126 accepted
prediction keys กับ daily-master labels **ทุกวัน** ใน window ซึ่งเป็น superset โดยตั้งใจจาก
post-outcome exclusion §5.2

แก้ predicate เป็น “ทุก accepted prediction key join actual ได้ exactly one row” และเขียน
correction ใน namespace ใหม่โดยไม่เขียนทับ artifact เดิม:

- original `final_metrics.json` ยังอยู่และมี sha256
  `09302282eb5bb3e40de12494b64414a3e5cab1f7641249bb87ecf3c2bd370a61`
- prediction bytes/model/metric ไม่เปลี่ยน
- additional test-target reads = `0`; total test-target reads ยังคง `1`
- authoritative reporting artifact คือ
  `t_reporting_correction/20260830T162815100883Z/final_metrics.json`
- `reporting_correction.json` บันทึก root cause, source hash และ checksum ของรายงานใหม่

---

## 13. สถานะสุดท้าย

**Task 3 V2 เสร็จแล้ว** ตาม §25.2: foundation, development, validation, B1 selection,
C6 hard audit, one-shot test, frozen slices, limitations และ final reports ครบ Test window
ถูกใช้แล้วหนึ่งครั้งและห้ามนำกลับไป tune หรือเรียกว่า untouched holdout ใน evaluation ใหม่
