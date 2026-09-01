---
title: Research note for Protocol Task 3 v3 sections 9–12
date: 2026-09-01
scope: statistical inference, integrity controls, model ladder, reproducibility and operational locking
visibility: no validation, sealed or blind labels/results opened
status: research input — not normative protocol
---

# Research note — Protocol Task 3 v3 ข้อ 9–12

เอกสารนี้สรุปเฉพาะหลักฐานที่จำเป็นต่อการเขียนข้อ 9–12 โดยยึด primary paper, มาตรฐาน และ
official documentation เป็นหลัก ค่าที่เป็นการตัดสินใจเฉพาะโครงการจะแยกจากสิ่งที่วรรณกรรมกำหนด
ชัดเจน เพื่อไม่อ้างว่าเลขอย่าง `20 configs`, `10,000 draws` หรือ block length `22` เป็นค่ามาตรฐานสากล

## 9. Pre-registered selection and inference

### ข้อค้นพบ

การเปรียบเทียบต้องเริ่มจาก **paired daily loss differential** บนวันเดียวกัน ไม่ใช่ CI ของ RMSE
สองชุดที่คำนวณแยกกัน ให้ candidate $i$ เทียบ `B0` เป็น

$$
d_t=\ell^{B0}_t-\ell^i_t=(e^{B0}_t)^2-(e^i_t)^2,
\qquad \bar d=N^{-1}\sum_{t=1}^{N}d_t.
$$

$d_t>0$ จึงหมายถึง candidate ดีกว่า `B0` วันนั้น แนวคิดนี้ตรงกับ Diebold–Mariano (DM) ซึ่งออกแบบ
มาสำหรับ forecast errors ที่ non-Gaussian, serially correlated และ contemporaneously correlated
ได้ และกำหนด null จาก expected loss differential ไม่ใช่จาก ordinary price-level $R^2$
([Diebold & Mariano, 1995](https://doi.org/10.1080/07350015.1995.10524599)).

**CI หลักควรเป็น paired dependent bootstrap:** resample tuple ของวันทั้งก้อน
`(candidate loss, B0 loss, fold/slice flags)` ด้วย index ชุดเดียวกัน และ recompute

$$
R^{2*(b)}_{OS}=1-
\frac{\sum_{j=1}^{N}(e^{i*}_{j,b})^2}
     {\sum_{j=1}^{N}(e^{B0*}_{j,b})^2},
\qquad
CI_{95\%}=[Q_{0.025},Q_{0.975}].
$$

ห้าม iid-resample รายวัน เพราะจะทำลาย serial dependence; stationary bootstrap ถูกสร้างมาสำหรับ
weakly dependent stationary observations โดยใช้ blocks ที่มีความยาวสุ่ม
([Politis & Romano, 1994](https://doi.org/10.1080/01621459.1994.10476870)). สำหรับ OOF ที่มี
structural break/fold boundaries แนะนำให้ resample **ภายในแต่ละ fold**, รักษา $N$ ของแต่ละ fold
แล้ว concatenate ก่อนคำนวณ statistic เพื่อไม่ให้ block ข้าม regime/fold ที่โครงการตรึงไว้

**ค่าที่ควร pre-register สำหรับโครงการนี้:** `B = 10,000`, fixed seed, stationary-bootstrap
expected block length $\ell=22$ วันทำการ และ percentile CI สองด้าน 95% โดยใช้กฎเดียวกันทุก model
และทุก symbol เลข 22 เป็น project choice ที่สอดคล้องกับ monthly dependence/refit block ไม่ใช่ค่าจาก
paper; ห้ามเปลี่ยนหลังเห็นผล ผล sensitivity ที่ $\ell\in\{5,10,22\}$ รายงานได้แต่ห้าม override
primary $\ell=22$. ทางเลือกที่เป็นมาตรฐานกว่าแต่ implement ซับซ้อนกว่าคือ pin corrected automatic
block selector ของ Politis–White/Patton–Politis–White ล่วงหน้า
([Politis & White, 2004](https://doi.org/10.1081/ETC-120028836);
[Patton, Politis & White, 2009](https://doi.org/10.1080/07474930802459016)).

**DM–HLN เป็น secondary diagnostic เท่านั้น:** ใช้ squared-error differential เดียวกัน,
one-step horizon $h=1$, one-sided alternative $E[d_t]>0$ และรายงาน statistic/p-value แม้ไม่ผ่าน
ก็ตาม หาก $\widehat V(\bar d)$ คือ long-run variance estimator:

$$
DM=\frac{\bar d}{\sqrt{\widehat V(\bar d)/N}},\qquad
DM_{HLN}=DM\sqrt{\frac{N+1-2h+h(h-1)/N}{N}}.
$$

HLN เสนอ finite-sample modification เพราะ DM ดั้งเดิมอาจมี size distortion ในตัวอย่างขนาดเล็ก
([Harvey, Leybourne & Newbold, 1997](https://doi.org/10.1016/S0169-2070(96)00719-4)). ต้อง pin
HAC/long-run-variance implementation และ lag rule ไม่ให้เลือกจาก p-value; automatic lag selection
มีฐานจาก [Newey & West (1994)](https://doi.org/10.2307/2297912). ห้ามใช้ DM หลังค้น 20 configs
แล้วรายงาน p-value ของผู้ชนะเสมือนว่า model ถูกกำหนดล่วงหน้า—DM ใช้กับ **frozen champion vs B0**
เท่านั้น

### Selection, multiplicity และ confirmation ที่แนะนำ

1. `ELIGIBLE_CHAMPION` บน development OOF ต้องผ่านกฎข้อ 2.4 พร้อมกัน:
   $R^2_{OS}\ge0.02$, lower paired CI $>0$, ชนะอย่างน้อย 2/3 folds และ leave-best-fold-out $>0$.
2. เลือกด้วย `RMSE_raw` เท่านั้น; metric/slice/DM อื่นอธิบายผลแต่ห้าม rescue ผู้แพ้.
3. Primary H-P1 มีหนึ่ง decision ต่อ symbol; ถ้าจะอ้าง family ว่า “อย่างน้อยหนึ่งหุ้นชนะ” ให้ควบคุม
   family-wise error ของสอง tests ด้วย Holm step-down. ถ้าจะอ้าง “ทั้งสองหุ้นชนะ” ต้องให้ทั้งสอง
   ผ่านเองอยู่แล้ว. Secondary hypothesis หลายตัวใช้ Holm ภายใน family เดียวกันและรายงานทั้งชุด
   ([Holm, 1979](https://doi.org/10.2307/4615733)).
4. Validation reuse ทำให้ selection criterion ถูก overfit ได้แม้ estimator ของ performance จะดู
   unbiased; จึงต้อง pre-register candidate list, นับทุก configuration ที่แตะ validation และห้าม
   เติมหลังเห็นผล ([Cawley & Talbot, 2010](https://www.jmlr.org/papers/v11/cawley10a.html)).
   ในสาย quant ปัญหาเดียวกันคือ data snooping จากการใช้ time series ชุดเดิมซ้ำ
   ([White, 2000](https://doi.org/10.1111/1468-0262.00152)).
5. หลังเลือกต้อง freeze code/data/config/feature/model hashes → fit `R2` → สร้าง prediction ครบ
   และ hash ก่อนเปิด `S2` label → เปิดครั้งเดียว → รายงานตามกฎเดิม. S2 ใช้ยืนยัน/จำกัดคำกล่าว
   **ห้าม re-select**; การเปลี่ยนหลังเปิดทำให้ผลเป็น exploratory และต้องหา untouched window ใหม่.

## 10. Leakage, integrity and negative controls

### Hard gates — fail แล้ว run เป็น `INVALID`

หลักทั่วไปคือ split ก่อน preprocessing และ fit learned transform จาก train เท่านั้น; การ fit scaler,
PCA, imputer หรือ selector บน validation/test ทำให้ performance optimistic
([scikit-learn, Common pitfalls](https://scikit-learn.org/stable/common_pitfalls.html#data-leakage)).
Kapoor–Narayanan แสดง taxonomy ว่า leakage เกิดได้ตั้งแต่ collection, preprocessing, modelling จนถึง
evaluation และแนะนำ reporting/provenance ที่ตรวจแต่ละชั้นได้
([Kapoor & Narayanan, 2023](https://doi.org/10.1016/j.patter.2023.100804)). สำหรับ protocol นี้ควรมี:

- **Schema/lineage gate:** target, official close, closing-label bars และ aliases ห้ามอยู่ใน model
  matrix; ทุก feature ต้องชี้ source columns และ `feature_edge_ts <= cutoff_ts`.
- **Future-data invariance:** FULL vs TRUNCATED รวมทั้ง perturb/replace ทุก post-cutoff value แล้ว
  feature และ prediction ต้องเหมือนกันทุก bit; ใช้รายการวัน deterministic และครอบคลุมทุก session
  type/feature family ไม่ใช่สุ่มใหม่ทุก run.
- **Fit-scope invariance:** เปลี่ยน validation labels/features หลัง split แล้ว fitted scaler, PCA,
  imputer, threshold และ model artifact ต้องไม่เปลี่ยน; `artifact_edge_ts <= asof_ts` ทุก block.
- **Temporal/split gate:** assertions `V1`–`V8` ของข้อ 6 ต้องผ่าน; train dates, label windows,
  embargo, OOF union และ population pairing ผิดแม้หนึ่งแถวให้หยุด.
- **Population/fallback gate:** candidate และ baselines ต้องมี keys, dates, fallback override และ
  scoring population ตรงกันหนึ่งต่อหนึ่ง; duplicate/missing key เป็น blocking failure.
- **Determinism/provenance gate:** builder input เดิมต้องให้ sample hash เดิม; registry/input/artifact
  hash ไม่ตรง manifest ให้หยุด ไม่ใช่ warning.
- **Seal gate:** code path ฝั่ง development อ่านได้เฉพาะ split metadata ของ `S2/S4` ห้ามอ่าน label;
  ทุก access และ reveal ต้องมี timestamp/RUN_ID/ผู้อนุมัติ.

ข้อ G3 เดิมที่ดู correlation สูงกว่า `0.60` ควรคงเป็น **audit trigger** ไม่ใช่หลักฐานยืนยัน leakage
เพราะ feature ที่ถูกต้องอาจสัมพันธ์กับ target ได้จริง และ threshold นี้เป็น heuristic ของโครงการ
ไม่ใช่มาตรฐานสถิติ

### Negative controls — audit ก่อน ไม่ใช้เลือกโมเดล

- **Shifted-label placebo:** หลัง freeze champion ให้ train control runs โดย circular-shift train
  labels ด้วย offsets ที่ตรึงไว้และใหญ่กว่า lookback/embargo; feature rows, fold และ validation
  population คงเดิม. Placebo ควรสูญเสีย skill; ถ้าชนะ `B0` หรือใกล้ real champion อย่างผิดปกติให้
  block reporting และ audit แต่ไม่ตัดสินจาก placebo p-value ตัวเดียว. หลัก surrogate data คือสร้าง
  series ที่สอดคล้องกับ null แล้วเทียบ statistic เดิม
  ([Theiler et al., 1992](https://doi.org/10.1016/0167-2789(92)90102-S)).
- **Permutation/label control:** permutation test ใช้ตรวจว่าโมเดลดึงโครงสร้างจริงจาก feature–label
  alignment หรือไม่ แต่สำหรับ time series ห้าม random permutation รายวันแบบทำลาย dependence;
  ใช้ block/circular shift ที่ pre-register แทน. หลักของ label permutation ดูได้จาก
  [Ojala & Garriga (2010)](https://www.jmlr.org/papers/v11/ojala10a.html).
- **Synthetic leak positive control:** test fixture ที่จงใจใส่ post-cutoff close/target alias ต้องทำ
  ให้ schema/cutoff/invariance gate ล้ม เพื่อพิสูจน์ว่า test suite จับ leak ได้จริง; fixture ห้ามปนกับ
  experiment artifact.

Negative-control runs ไม่ใช่ candidate และห้ามนำผลไปปรับ feature/hyperparameter; seed, offsets,
config hash และผล PASS/AUDIT/FAIL ต้องอยู่ใน manifest.

## 11. Model ladder and search-budget discipline

### เหตุผลของ ladder

ข้อมูลให้คะแนนจริงอยู่ระดับ daily rows ต่อ symbol จึงควรเริ่มจากโมเดล regularized ที่ variance ต่ำ
แล้วเพิ่ม capacity เป็นลำดับ: Ridge รับมือ predictors ที่สัมพันธ์กัน
([Hoerl & Kennard, 1970](https://doi.org/10.1080/00401706.1970.10488634)); Elastic Net เพิ่ม
grouping/sparsity ([Zou & Hastie, 2005](https://doi.org/10.1111/j.1467-9868.2005.00503.x));
tree ensembles ครอบคลุม nonlinear interactions
([Breiman, 2001](https://doi.org/10.1023/A:1010933404324);
[Friedman, 2001](https://doi.org/10.1214/aos/1013203451)); RBF-SVR เป็น kernel comparator
([Drucker et al., 1997](https://papers.nips.cc/paper/1996/file/d38901788c533e8286cb6400b40b386d-Paper.pdf));
และ MLP เป็น neural stage ที่จำเป็นต่อ H-M3
([Rumelhart, Hinton & Williams, 1986](https://doi.org/10.1038/323533a0)).

### Compact ladder ที่เสนอ (เพดาน 20 ต่อ symbol)

ทุกแถว registry ต้อง pin `config_id`, model variant A/B policy, feature set, preprocessing,
estimator, exact hyperparameters, seed rule และ software version **ก่อน config แรกแตะ validation**.
ข้อเสนอแบ่ง slot ไม่เกิน 20 ดังนี้:

| Slots | Family | จุดประสงค์ |
|---:|---|---|
| 1–4 | fixed Ridge ablations `FS0→FS1→FS2→FS3` | H-F1/F2/F3; `FS2` ใช้เฉพาะ KBANK และเฉพาะเมื่อ peer inputs ถูก pin |
| 5–7 | standardized Ridge/Elastic Net | linear shrinkage candidates; alpha/l1 ratios ต้องระบุตัวเลขล่วงหน้า |
| 8–9 | train-fitted PCA + Ridge ที่ 25%/50% dimensions | H-M2 non-inferiority; scaler/PCA fit ใน train block เท่านั้น |
| 10–13 | Extra Trees + histogram/gradient boosting | classical nonlinear H-M1; สอง fixed configs ต่อ family |
| 14–16 | standardized RBF-SVR | fixed low/medium/high regularization; gamma/epsilon pin ล่วงหน้า |
| 17–19 | standardized `MLPRegressor` | 1–2 hidden layers, three fixed width/alpha configs; H-M3 |
| 20 | reserve **pre-declared** stress/simple candidate | ต้องมี identity ตั้งแต่ freeze; ไม่ใช่ช่องว่างให้เติมหลังเห็นผล |

นี่เป็น allocation template ไม่ใช่ registry สำเร็จรูป: section 11 ต้องเขียนค่าทุก hyperparameter และ
mapping ของ `FS2` ที่ไม่มีใน ADVANC ให้ครบ ห้ามเขียน “ลอง grid” หรือใช้ adaptive Bayesian/random
search. หาก `F2` ยัง `BLOCKED`, slot ของมันต้องมี fallback identity ที่ประกาศก่อนเปิด validation
หรือคงเป็น `NOT_RUN`; ห้ามแทนด้วย candidate ที่คิดหลังเห็นผล

ควรนิยามหน่วยนับอย่างไม่กำกวมว่า registry row หนึ่งแถวคือหนึ่ง
`(feature_set, representation, estimator, hyperparameters)` และ Model A/B เป็น paired training-history
arms ของแถวเดียวกัน; fit blocks/retries ด้วย config hash เดิมไม่นับเพิ่ม แต่ **การเปลี่ยนค่าใด ๆ สร้าง
config ใหม่**. หาก owner ต้องการนับ A/B แยก ต้องเปลี่ยน allocation ก่อน validation—not after.

รัน classical slots ก่อน neural แต่ต้องลง neural configs ไว้ตั้งแต่ต้น. `MLPRegressor` ต้องกำหนด
`random_state`; ถ้าใช้ `early_stopping=True` มันจะกัน train fraction ภายในเอง จึงขัด chronological
inner split ได้ง่าย—แนะนำ `early_stopping=False` และ pin `max_iter/tol`, หรือ implement chronological
inner stop นอก estimator. Official API ระบุว่า `random_state` คุม initialization, split และ batch
sampling ([scikit-learn, MLPRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.neural_network.MLPRegressor.html)).

ทุก validation touch append เข้า immutable ledger แม้ crash/NaN/failure; retry ใช้ config เดิมได้เมื่อ
พิสูจน์ว่า infrastructure failure และต้อง link parent RUN_ID. ครบ 20 แล้วยังไม่มี candidate ผ่านข้อ 9
ให้ freeze `B0`, ไม่ขยาย budget. วินัยนี้ลด model-selection bias แต่ไม่ทำให้ CI ของผู้ชนะกลายเป็น
post-selection-valid; untouched S2 จึงยังจำเป็น
([Cawley & Talbot, 2010](https://www.jmlr.org/papers/v11/cawley10a.html)).

## 12. Reproducibility, manifests and operational locking

งาน ML ที่ reproducible ต้องเปิดเผย code, data identity, experiment details และผล ไม่ใช่แค่ seed;
reproducibility checklist/program ของ NeurIPS เน้น code submission และรายละเอียดที่ทำให้ตรวจซ้ำได้
([Pineau et al., 2021](https://www.jmlr.org/papers/v22/20-303.html)). SLSA provenance ให้โครงคิดที่
เหมาะกับ experiment manifest: ระบุว่า artifact ถูกสร้าง **ที่ไหน เมื่อไร อย่างไร จาก inputs ใด**
([SLSA Provenance v1.2](https://slsa.dev/spec/v1.2/provenance)).

### Minimum reproducibility contract

- **Environment:** Python `3.11`, OS/architecture, CPU, thread counts, locale/timezone,
  exact dependency lock และ lock hash; record `pip freeze` เป็น diagnostic ไม่ใช้แทน lock.
- **Code/config:** Git commit, dirty-tree flag, command/arguments, registry hashes, RUN_ID,
  started/finished timestamps และ approval identity.
- **Inputs:** URI/path, schema version, row count/date range และ SHA-256 ของ I1–I7/split/fold/feature
  registries; SHA-256 เป็น Secure Hash Standard ของ NIST
  ([FIPS 180-4](https://csrc.nist.gov/pubs/fips/180-4/upd1/final)).
- **Randomness:** pin one base seed; derive per `(symbol, config_id, block_id, replicate)` ด้วย SHA-256
  แล้ว map เป็น integer range ของ library; record derived seed ทุก fit/bootstrap. ตั้ง estimator
  `random_state` ทุกตัวและใช้ single-thread execution เมื่อ bitwise identity เป็น gate. Official
  scikit-learn เตือนว่า integer/`RandomState`/`None` มีพฤติกรรมต่างกัน จึงต้อง pin ชนิดด้วย
  ([scikit-learn, Controlling randomness](https://scikit-learn.org/stable/common_pitfalls.html#controlling-randomness)).
- **Artifacts:** model/scaler/PCA, prediction, score, metrics/inference, ledger และ log ทุกไฟล์มี
  SHA-256, byte size, schema/dtype, row count และ parent artifact hashes; manifest เขียนแบบ canonical
  ordering และ hash ตัวเองผ่าน sidecar เพื่อหลีกเลี่ยง self-reference.
- **Verification:** one-command rebuild ต้องตรวจ hashes ก่อน fit, รัน gates, สร้าง outputs ใน run
  directory ใหม่ และไม่ overwrite artifact เดิม; deterministic rerun บน environment เดียวต้องให้
  prediction/score hashes เดิม มิฉะนั้นเป็น incident ที่ต้องอธิบาย.

### Prediction locking

`S2` ต้องสร้าง prediction file ครบ → canonical-sort/serialize → SHA-256 → บันทึก timestamp,
champion/config/code/input hashes และผู้อนุมัติ → จึงเปิด label. Blind deployment ทำแบบเดียวกันรายวัน:
prediction row ต้องมี `symbol`, `trade_date`, `forecast_origin_ts`, `produced_at`, raw/snap prediction,
fallback, model/config/input hashes และ previous-chain hash แล้ว append/lock **ก่อน official close พร้อมใช้**.

SHA-256 ทำให้แก้ไฟล์แล้วตรวจพบได้ แต่ hash/timestamp ในเครื่องเดียว **ไม่ใช่ trusted timestamp หรือ
non-repudiation**; หากต้องการหลักฐานภายนอกควรใช้ append-only/WORM storage หรือ signed timestamp.
สำหรับ scope ปัจจุบัน Git commit + immutable ledger + hash chain เป็นขั้นต่ำที่ตรวจย้อนหลังได้ โดย
ต้องห้าม rewrite/overwrite และบันทึก recovery/failure row แทนการลบ

### DoD ที่ควรให้ข้อ 12 อ้าง

ครบเมื่อ (1) ข้อ 1–12 ผ่าน owner/reviewer sign-off และ pins ครบ (2) candidate registry/ledger ถูก
freeze ก่อน validation (3) leakage/integrity suite ผ่าน (4) OOF artifacts/reports reproduce ได้
(5) champion หรือ `B0` ถูก freeze ตามข้อ 9/11 (6) S2 sequence ผ่านโดยไม่แตะ label ก่อน hash
(7) deployment command/fallback/monitoring/recovery ถูก dry-run ด้วย synthetic labels และ
(8) blind prediction ถูก lock ก่อน label ทุกวัน. Failure ของข้อใดข้อหนึ่งต้องเป็น explicit
`BLOCKED/INVALID/NOT_RUN` ห้ามสรุปเป็น `DONE`.

## Assumptions / decisions ที่ Protocol ต้องปิด

1. ค่า bootstrap `B=10,000`, primary $\ell=22$ และ sensitivity lengths เป็นข้อเสนอเฉพาะโครงการ;
   owner ต้อง freeze ค่าเดียวก่อนดู OOF inference.
2. DM–HLN เป็น diagnostic ไม่ใช่ selection gate; ต้อง pin HAC implementation/lag rule ใน code spec.
3. ต้องระบุว่า Model A/B เป็น paired arms ของหนึ่ง config หรือกิน budget แยกกัน; note นี้เสนอแบบแรก.
4. Ladder table เป็น allocation; exact hyperparameters และ ADVANC mapping ของ slot `FS2` ต้องลง registry.
5. ไม่ได้อ่าน validation values, `S2` labels หรือ `S4` outcomes และไม่ได้ใช้ผลใดเลือกวิธีข้างต้น.
