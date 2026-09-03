# Task 3 v3

โฟลเดอร์นี้เป็น implementation ของ `task3-v3` สำหรับทำนายราคา close อย่างเป็นทางการของ
`ADVANC` และ `KBANK` จากข้อมูลที่พร้อมใช้ก่อน cutoff ของวันเดียวกัน โดยแยกโมเดลของแต่ละ
symbol และป้องกันข้อมูลช่วง sealed ไม่ให้รั่วเข้าสู่การพัฒนาโมเดล

> เริ่มอ่านกฎของงานที่ [`docs/00_INDEX.md`](docs/00_INDEX.md) ก่อนเสมอ README ชุดนี้อธิบาย
> ตำแหน่งไฟล์และการไหลของโค้ด แต่ไม่ใช่แหล่งนิยาม target, split, feature หรือ evaluation ใหม่

## สถานะปัจจุบัน

- `build` ใช้งานได้: สร้าง sample และ feature audit frame จากข้อมูลก่อน seal boundary
- `audit` ใช้งานได้: ตรวจ leakage gate, negative control และ reproducibility โดยไม่เปิด metric
- `develop` implement แล้ว: รัน candidate ทีละ `(symbol, config, variant)`, เขียน ledger ก่อน OOF,
  สร้าง prediction/score/model/transform และทำ bootstrap + development decision
- `confirm-predict`, `confirm-score` และ `deploy-predict` ยังไม่ implement
- feature family `F2` และ `F3` **unblocked แล้ว** (`2026-09-03`): `I6`/`I7` = BBL/KTB pin เข้า
  point-in-time snapshot และ `PyWavelets==1.9.0` pin ด้วย hash ใน Task 3 lock
- M6 fold registry สร้างและ pin แล้ว: 3 folds, 24 fit blocks และ OOF 510 วันต่อ symbol
- M7–M8 ใช้งานได้ระดับ callable: baseline C00–C04, 24-block runner, row losses, metric panel,
  mandatory slices และ append-only validation ledger
- **registry ที่ applicable รันครบแล้ว**: KBANK `C00–C19` = 20 configs และ ADVANC
  `C00–C08` + `C11–C19` = 18 configs (`C09–C10` เป็น `NOT_APPLICABLE` สำหรับ ADVANC)
  ทั้งสอง cap เต็มพอดีตามข้อ 11.2 · ทุก run มี **510 OOF rows** และ G3/G4/G5 ผ่านครบ
- `H*` ตรึงแล้วก่อนรัน `C13–C19`: **ADVANC `H*=B`**, **KBANK `H*=A`** ตามกฎ pooled OOF
  `RMSE_raw` ข้อ 11.1 ดูหลักฐานและส่วนต่างที่ protocol ข้อ 11.1
- incident `GOV-11.3_LEDGER_COMMIT_CADENCE` ปิดแล้วเป็น procedural deviation; 7 runs ที่เคย
  `QUARANTINED` กลับเข้า champion selection ได้โดยผลเดิมไม่ถูกแก้ และ governed run ทุกตัว
  ตั้งแต่ `C09` เป็นต้นไป commit ledger ที่ per-config boundary จริง
- **`DEV_CHAMPION` freeze แล้ว (`2026-09-03`)** — ADVANC `C08/B` และ KBANK `C15/A`
  ตามกฎข้อ 9.1 ล้วน ไม่มี tie-break · record อยู่ที่ `records/freeze_record.yaml`
  ซึ่งเป็นประตูที่ปลดล็อก `confirm-predict` · **`S2_SEALED` ยังคง `SEALED_NEVER_OPENED`**
  และตั้งแต่นี้ห้ามเปลี่ยน champion/feature/hyperparameter/threshold/selection rule
  จากสิ่งที่เห็นภายหลัง (ข้อ 1.7, 3.9)
- **`NC3_SHIFTED_TARGET` `PASS` ทั้งสอง symbol (`2026-09-03`)** — placebo 40 ตัว
  (20 shift/symbol) `NOT_SUPPORTED` ทั้งหมด ไม่มีตัวไหนถึง `DEV_ELIGIBLE` และไม่มีตัวไหน
  ได้ pooled $R^2_{OS}$ เป็นบวกเลย · `NC1`–`NC4` จึงผ่านครบตามข้อ 10.3
- ประตู Phase 6 → 7 ผ่านครบทั้งสี่ข้อแล้ว · ขั้นถัดไปคือ M10 `confirm-predict` ตามลำดับข้อ 6.10
  ซึ่ง **ยังไม่ implement**
- M9 bootstrap/eligibility/selection และ DM–HLN API implement แล้ว; DM–HLN กับ NC3 ใช้หลัง freeze
  provisional champion เท่านั้น

### ผล governed development `C00–C19`

ทุกแถวมาจาก validation ledger โดยตรง · candidate ทั้งหมดใช้ validation dates ชุดเดียวกัน
(OOF 510 แถวต่อ run) · `C00–C08` มาจาก audited build lineage `20260902T100651Z-audit-f83b843d`,
`C09–C10` จาก `20260903T050227Z-audit-8015c346` (FS2) และ `C11–C19` จาก
`20260903T050541Z-audit-8015c346` (FS3) · คอลัมน์ Governance บอกว่าแถวนั้นเคยอยู่ใน 7-run
quarantine (`RESTORED`) หรือไม่เคยถูกกระทบ (`UNAFFECTED`) · baseline `C00–C04` ไม่มี bootstrap CI
ตามข้อ 7

| Symbol | Config | Model / feature / history | Algorithmic decision | Governance | R²_OS | RMSE | Bootstrap lower R²_OS | Run ID |
|---|---|---|---|---|---:|---:|---:|---|
| ADVANC | C00 | B0 random walk / — / — | `PASS` | `UNAFFECTED` | 0.00% | 1.2430 | — | `20260902T150428Z-develop-55543e1b` |
| ADVANC | C01/A | B1 drift / — / Silver+Gold | `PASS` | `UNAFFECTED` | -0.17% | 1.2441 | — | `20260902T150555Z-develop-55543e1b` |
| ADVANC | C02/B | B1 drift / — / Gold | `PASS` | `UNAFFECTED` | -0.47% | 1.2459 | — | `20260902T150614Z-develop-55543e1b` |
| ADVANC | C03/A | B2 OLS / F0 / Silver+Gold | `PASS` | `UNAFFECTED` | 3.78% | 1.2193 | — | `20260902T150631Z-develop-55543e1b` |
| ADVANC | C04/B | B2 OLS / F0 / Gold | `PASS` | `UNAFFECTED` | 4.42% | 1.2153 | — | `20260902T150651Z-develop-55543e1b` |
| ADVANC | C05/A | Ridge / FS0 / Silver+Gold | `INCONCLUSIVE` | `UNAFFECTED` | 2.43% | 1.2279 | -0.58% | `20260902T164733Z-develop-8e6b70e7` |
| ADVANC | C06/B | Ridge / FS0 / Gold | `INCONCLUSIVE` | `RESTORED` | 2.95% | 1.2245 | -1.10% | `20260903T033833Z-develop-8e6b70e7` |
| ADVANC | C07/A | Ridge / FS1 / Silver+Gold | `DEV_ELIGIBLE` | `RESTORED` | 7.68% | 1.1943 | 4.07% | `20260903T033843Z-develop-8e6b70e7` |
| ADVANC | C08/B | Ridge / FS1 / Gold | `DEV_ELIGIBLE` | `RESTORED` | 9.28% | 1.1839 | 4.62% | `20260903T033851Z-develop-8e6b70e7` |
| ADVANC | C11/A | Ridge / FS3 / Silver+Gold | `DEV_ELIGIBLE` | `UNAFFECTED` | 7.04% | 1.1985 | 3.19% | `20260903T051615Z-develop-8015c346` |
| ADVANC | C12/B | Ridge / FS3 / Gold | `DEV_ELIGIBLE` | `UNAFFECTED` | 7.88% | 1.1931 | 2.78% | `20260903T051628Z-develop-8015c346` |
| ADVANC | C13/B | PCA + Ridge / FS3 / `H*` | `DEV_ELIGIBLE` | `UNAFFECTED` | 8.23% | 1.1908 | 4.26% | `20260903T051914Z-develop-8015c346` |
| ADVANC | C14/B | SVR RBF / FS3 / `H*` | `INCONCLUSIVE` | `UNAFFECTED` | 2.30% | 1.2287 | -1.54% | `20260903T051941Z-develop-8015c346` |
| ADVANC | C15/B | Extra Trees `mf=1.0` / FS3 / `H*` | `DEV_ELIGIBLE` | `UNAFFECTED` | 8.79% | 1.1871 | 4.33% | `20260903T052010Z-develop-8015c346` |
| ADVANC | C16/B | Extra Trees `mf=sqrt` / FS3 / `H*` | `DEV_ELIGIBLE` | `UNAFFECTED` | 8.33% | 1.1902 | 5.38% | `20260903T052200Z-develop-8015c346` |
| ADVANC | C17/B | HGB `lr=0.03` / FS3 / `H*` | `INCONCLUSIVE` | `UNAFFECTED` | 3.79% | 1.2193 | -3.46% | `20260903T052245Z-develop-8015c346` |
| ADVANC | C18/B | HGB `lr=0.05` / FS3 / `H*` | `NOT_SUPPORTED` | `UNAFFECTED` | -0.98% | 1.2491 | -10.17% | `20260903T052319Z-develop-8015c346` |
| ADVANC | C19/B | MLP `(32,16)` / FS3 / `H*` | `NOT_SUPPORTED` | `UNAFFECTED` | -106.32% | 1.7854 | -163.95% | `20260903T052401Z-develop-8015c346` |
| KBANK | C00 | B0 random walk / — / — | `PASS` | `UNAFFECTED` | 0.00% | 0.5173 | — | `20260902T150709Z-develop-55543e1b` |
| KBANK | C01/A | B1 drift / — / Silver+Gold | `PASS` | `UNAFFECTED` | 0.00% | 0.5173 | — | `20260902T150727Z-develop-55543e1b` |
| KBANK | C02/B | B1 drift / — / Gold | `PASS` | `UNAFFECTED` | -0.29% | 0.5181 | — | `20260902T150746Z-develop-55543e1b` |
| KBANK | C03/A | B2 OLS / F0 / Silver+Gold | `PASS` | `UNAFFECTED` | 3.78% | 0.5075 | — | `20260902T150803Z-develop-55543e1b` |
| KBANK | C04/B | B2 OLS / F0 / Gold | `PASS` | `UNAFFECTED` | 3.85% | 0.5073 | — | `20260902T150819Z-develop-55543e1b` |
| KBANK | C05/A | Ridge / FS0 / Silver+Gold | `INCONCLUSIVE` | `RESTORED` | 1.91% | 0.5124 | -1.97% | `20260903T033900Z-develop-8e6b70e7` |
| KBANK | C06/B | Ridge / FS0 / Gold | `INCONCLUSIVE` | `RESTORED` | 1.31% | 0.5139 | -4.09% | `20260903T033909Z-develop-8e6b70e7` |
| KBANK | C07/A | Ridge / FS1 / Silver+Gold | `DEV_ELIGIBLE` | `RESTORED` | 6.30% | 0.5008 | 0.61% | `20260903T033918Z-develop-8e6b70e7` |
| KBANK | C08/B | Ridge / FS1 / Gold | `INCONCLUSIVE` | `RESTORED` | 4.72% | 0.5050 | -1.95% | `20260903T033926Z-develop-8e6b70e7` |
| KBANK | C09/A | Ridge / FS2 / Silver+Gold | `DEV_ELIGIBLE` | `UNAFFECTED` | 6.35% | 0.5007 | 0.35% | `20260903T051526Z-develop-8015c346` |
| KBANK | C10/B | Ridge / FS2 / Gold | `INCONCLUSIVE` | `UNAFFECTED` | 4.82% | 0.5047 | -1.26% | `20260903T051555Z-develop-8015c346` |
| KBANK | C11/A | Ridge / FS3 / Silver+Gold | `DEV_ELIGIBLE` | `UNAFFECTED` | 6.72% | 0.4997 | 0.69% | `20260903T051642Z-develop-8015c346` |
| KBANK | C12/B | Ridge / FS3 / Gold | `INCONCLUSIVE` | `UNAFFECTED` | 4.12% | 0.5066 | -1.97% | `20260903T051656Z-develop-8015c346` |
| KBANK | C13/A | PCA + Ridge / FS3 / `H*` | `DEV_ELIGIBLE` | `UNAFFECTED` | 8.52% | 0.4948 | 2.50% | `20260903T051927Z-develop-8015c346` |
| KBANK | C14/A | SVR RBF / FS3 / `H*` | `INCONCLUSIVE` | `UNAFFECTED` | 1.58% | 0.5132 | -6.15% | `20260903T051955Z-develop-8015c346` |
| KBANK | C15/A | Extra Trees `mf=1.0` / FS3 / `H*` | `DEV_ELIGIBLE` | `UNAFFECTED` | 12.94% | 0.4827 | 7.62% | `20260903T052046Z-develop-8015c346` |
| KBANK | C16/A | Extra Trees `mf=sqrt` / FS3 / `H*` | `DEV_ELIGIBLE` | `UNAFFECTED` | 11.76% | 0.4860 | 8.50% | `20260903T052220Z-develop-8015c346` |
| KBANK | C17/A | HGB `lr=0.03` / FS3 / `H*` | `DEV_ELIGIBLE` | `UNAFFECTED` | 8.80% | 0.4940 | 2.69% | `20260903T052301Z-develop-8015c346` |
| KBANK | C18/A | HGB `lr=0.05` / FS3 / `H*` | `INCONCLUSIVE` | `UNAFFECTED` | 3.32% | 0.5087 | -4.77% | `20260903T052340Z-develop-8015c346` |
| KBANK | C19/A | MLP `(32,16)` / FS3 / `H*` | `NOT_SUPPORTED` | `UNAFFECTED` | -284.30% | 1.0142 | -442.27% | `20260903T052512Z-develop-8015c346` |

**อ่านผลอย่างไร** — `DEV_ELIGIBLE` แปลว่า 95% paired-bootstrap CI ของ $R^2_{OS}$ อยู่เหนือศูนย์
ทั้งช่วง ไม่ใช่การเลือก champion · point estimate ที่ดีที่สุดของแต่ละ symbol คือ

| Symbol | Config | RMSE | R²_OS | CI95 ล่าง | หมายเหตุ |
|---|---|---:|---:|---:|---|
| ADVANC | `C08/B` Ridge FS1 | 1.1839 | 9.28% | 4.62% | FS3 ไม่ชนะ FS1 บน symbol นี้ |
| KBANK | `C15/A` Extra Trees FS3 | 0.4827 | 12.94% | 7.62% | ผล $R^2_{OS}$ สูงสุดใน ledger ทั้งหมด |

สามข้อที่ต้องอ่านคู่กับตาราง:

1. **FS2/FS3 ช่วย KBANK แต่ไม่ช่วย ADVANC** — KBANK ไต่จาก 0.5008 (`C07` FS1) ลงมา 0.4827
   (`C15` FS3) ส่วน ADVANC ดีที่สุดที่ FS1 (`C08` 1.1839) และ FS3 ทุกตัวแพ้มัน ซึ่งสอดคล้องกับ
   ที่ `F2` peer family เป็น KBANK-only โดยการออกแบบ
2. **ANN `C19` แพ้ B0 อย่างชัดเจนทั้งสอง symbol** — 18/24 (ADVANC) และ 13/24 (KBANK) fit blocks
   ชน `max_iter=500` โดยไม่ถึง `tol` ขณะที่ training loss ต่ำมาก คือ overfit fit block 22 วัน
   ไม่ใช่ bug · ข้อ 11.2 ห้ามเลือก iteration จาก OOF จึงบันทึกผลตามที่รันและไม่ tune ใหม่
3. **`C15` ของ KBANK ที่ $R^2_{OS}$ 12.94% ถูกตรวจ leakage ซ้ำแล้ว** ตามข้อ 10.3 — FS3 audit
   ภายใต้ code hash เดียวกันได้ `PASS` ทั้ง `T10-G0/G1/G2/G6` และ `NC1/NC2/NC4` โดยไม่มี
   blocking failure และ run นั้นผ่าน G3/G4/G5 ของตัวเอง จึงไม่มี gate ที่ถูก defer ไว้อธิบายค่านี้

### `DEV_CHAMPION` ที่ freeze แล้ว (`2026-09-03`)

เลือกด้วยกฎข้อ 9.1 ตรง ๆ — `RMSE_raw` ต่ำสุดในกลุ่ม `DEV_ELIGIBLE` แยกต่อ symbol · eligible
ฝั่งละ 7 ตัว · margin เหนือที่สองประมาณ 0.0032 บาททั้งคู่ ห่างจาก tie band $10^{-6}$ มาก
จึงไม่มีการ tie-break

| Symbol | Champion | Model | Features | RMSE_raw | R²_OS | ที่สอง | Development run |
|---|---|---|---:|---:|---:|---|---|
| ADVANC | `C08/B` | Ridge `alpha=10, svd` | `FS1` 32 | 1.1839287 | 9.28% | `C15/B` 1.1871311 | `20260903T033851Z-develop-8e6b70e7` |
| KBANK | `C15/A` | Extra Trees 500 ต้น `mf=1.0, leaf=5` | `FS3` 45 | 0.4827046 | 12.94% | `C16/A` 0.4859684 | `20260903T052046Z-develop-8015c346` |

สอง symbol ได้คนละ feature set และนั่นคือผลของกฎ ไม่ใช่ทางเลือก — `F2` เป็น KBANK-only
โดยการออกแบบ `FS3` จึงไม่เคยชนะ `FS1` บน ADVANC

**เรื่อง lineage ที่ต้องรู้:** champion ของ ADVANC ผลิตใต้ lineage ก่อน F2/F3 (code
`8e6b70e7`, split registry `5fbf672d`, inputs I1–I5) ส่วน frozen config ปัจจุบัน pin code
`8015c346`, split `699159df` และ I1–I7 · ส่วนต่างของ split registry คือ provenance ของ I6/I7
ที่เพิ่มเข้ามาเท่านั้น fold/ขอบเขตเหมือนเดิมทุกไบต์ · ตรวจซ้ำแล้วด้วยการ build `FS1` ของ ADVANC
ใหม่ใต้ code ปัจจุบัน ได้ `sample_ADVANC.parquet` sha256 `aa9e7558…f1f2f475`
**ตรงกับที่ freeze record pin ไว้ทุกไบต์** ดังนั้น F2/F3 ไม่กระทบ `FS1` และหลักฐานของ champion
reproduce ได้ใต้ code ปัจจุบัน

### `NC3_SHIFTED_TARGET` — placebo ที่ตอบเรื่อง leakage (`2026-09-03`)

ข้อ 10.2: เอา specification ของ champion มาทั้งดุ้น เปลี่ยนอย่างเดียวคือ **หมุน training target
แบบ circular ภายในทุก fit block** ไป 22k วัน (k=1…20) แล้ว refit 24 blocks และให้คะแนนบน OOF
510 แถวชุดเดิมด้วยเกณฑ์ 9.1 เดิม · feature, hyperparameter, fold, bootstrap เหมือนกันหมด

| Symbol | Champion $R^2_{OS}$ | placebo ดีที่สุด | placebo แย่ที่สุด | median | `DEV_ELIGIBLE` |
|---|---:|---:|---:|---:|---:|
| ADVANC `C08/B` | **+9.282%** | −0.910% | −12.374% | −4.984% | **0 / 20** |
| KBANK `C15/A` | **+12.944%** | −0.258% | −8.093% | −4.020% | **0 / 20** |

**ไม่มี placebo ตัวไหนได้ pooled $R^2_{OS}$ เป็นบวกเลยแม้แต่ตัวเดียว** จาก 40 ตัว และ CI ของ
ทุกตัวอยู่ใต้ศูนย์ · ระยะห่างระหว่าง champion กับ placebo ที่ดีที่สุดคือ ~10 และ ~13 จุด

นี่คือคำตอบของคำถามที่ค้างมาตั้งแต่รัน KBANK `C15` — $R^2_{OS}$ 12.94% จาก Extra Trees 500 ต้น
บน 45 features และ training ~600–1,080 แถว เป็นรูปร่างที่ *ควรสงสัย* ว่า pipeline รั่ว · ผลคือ
ไม่รั่ว พอตัดความสัมพันธ์ระหว่าง feature กับ target ปุ๊บ คะแนนตกลงไปติดลบทันที ซึ่งเป็น
พฤติกรรมที่โมเดลที่อ่านโครงสร้างจริงต้องเป็น

placebo ทุกตัวเข้า validation ledger เป็น `ACCESS`/`OUTCOME` ของตัวเองพร้อม
`run_role=negative_control` ซึ่งเป็นสิ่งเดียวที่กันไม่ให้มันเข้า champion selection —
มันใช้ `config_id` เดียวกับ champion โดยตั้งใจ เพราะ**มันคือ specification เดียวกัน**

> **Incident `GOV-10.3_NC_BEFORE_FREEZE`** — freeze record ถูกเขียนตอนที่ NC3 ยัง
> `NOT_APPLICABLE` ซึ่งข้อ 10.3 ไม่อนุญาต · แก้โดยรัน NC3 ทันทีหลังจากนั้นแทนการเขียนทับ
> record ที่ immutable เพราะ NC3 เปลี่ยนอันดับข้อ 9.1 ไม่ได้ ทำได้อย่างเดียวคือทำให้ champion
> เป็น `INVALID` — และมันผ่าน · บันทึกไว้ถาวรใน `incident_ledger.jsonl` สถานะ
> `PENDING_OWNER_FINAL_DISPOSITION`

## แผนที่โฟลเดอร์

| โฟลเดอร์ | หน้าที่ | อ่านต่อ |
|---|---|---|
| [`configs/`](configs/) | frozen config ที่ pin input, registry และ runtime policy | [`configs/README.md`](configs/README.md) |
| [`docs/`](docs/) | prediction spec, protocol, feature registry และ walk-forward spec | [`docs/README.md`](docs/README.md) |
| [`eda/`](eda/) | EDA และ evidence ของ Phase 3-4 | [`eda/README.md`](eda/README.md) |
| [`pipeline/`](pipeline/) | source code ของ pipeline และ CLI | [`pipeline/README.md`](pipeline/README.md) |
| [`records/`](records/) | governance ledger ขนาดเล็กที่ commit เข้า Git | [`records/README.md`](records/README.md) |
| [`registries/`](registries/) | registry artifact ที่ pin แล้วและ one-shot builder | [`registries/README.md`](registries/README.md) |
| [`research/`](research/) | หลักฐานวิจัยและคลังแนวคิด ไม่ใช่ normative protocol | [`research/README.md`](research/README.md) |

artifact ที่เกิดจากการรันจริงไม่อยู่ในโฟลเดอร์นี้ แต่เขียนไปที่
`artifacts/task3/v3/<RUN_ID>/` และถูก `.gitignore`

## Pipeline โดยย่อ

```text
python -m src.task3.versions3.pipeline
                |
                v
        runtime.enforce()
                |
                v
      cli.py parse + dispatch
                |
        +-------+-------+----------+
        |               |          |
        v               v          v
 stages/build.py   stages/audit.py  stages/develop.py
        |               |          |
        v               v          v
 sample + features   gate report   OOF + metric + inference
        |               |          ^
        +------ parent--+----------+
```

รายละเอียดระดับไฟล์ ลำดับ function และ artifact ของแต่ละ stage อยู่ที่
[`pipeline/README.md`](pipeline/README.md)

## รันจาก repository root

ใช้ Python 3.11 และ environment ตาม Quick Start ของ repository

```bash
python -m src.task3.versions3.pipeline build \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml
```

เมื่อ `build` สำเร็จ ให้นำ `RUN_ID` ที่ได้ไปเป็น parent ของ `audit`

```bash
python -m src.task3.versions3.pipeline audit \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml \
  --parent-run-id <BUILD_RUN_ID>
```

`develop` เป็น governed run ที่เขียน validation ledger และแตะ OOF จริง จึงต้องระบุผู้รันและเหตุผล:

```bash
python -m src.task3.versions3.pipeline develop \
  --config src/task3/versions3/configs/frozen_task3_v3.yaml \
  --parent-run-id <AUDIT_RUN_ID> \
  --symbol ADVANC --config-id C05 --model-variant A \
  --actor <NAME> --reason "pre-registered C05 development run"
```

ตัวอย่างข้างต้นถูกรันจริงแล้วเป็น `20260902T164733Z-develop-8e6b70e7`; ผล `INCONCLUSIVE`
ถูกบันทึกใน validation ledger โดยยังไม่เปิด `S2_SEALED`

ห้ามชี้ `--max-trade-date` ข้าม seal boundary ในงานพัฒนา และห้ามแก้ artifact ภายใต้
`RUN_ID` เดิม เพราะ pipeline ออกแบบให้ fail closed และ artifact เป็น immutable

## Source of truth

| คำถาม | เอกสารเจ้าของ |
|---|---|
| ทำนายอะไร, cutoff และ target | [`docs/02_prediction_spec_task3_v3.md`](docs/02_prediction_spec_task3_v3.md) |
| กฎการทดลองและ governance | [`docs/03_protocol_task3_v3.md`](docs/03_protocol_task3_v3.md) |
| feature และข้อจำกัดแต่ละ family | [`docs/03a_feature_registry_task3_v3.md`](docs/03a_feature_registry_task3_v3.md) |
| split, fold, purge และ walk-forward | [`docs/03b_walkforward_task3_v3.md`](docs/03b_walkforward_task3_v3.md) |
| โครงสร้าง implementation | [`docs/core_structure.md`](docs/core_structure.md) |

## กติกาการเขียนเอกสาร

เอกสารและไฟล์ประกอบใน `versions3` ห้ามใช้อักขระ Unicode `U+00A7` สำหรับอ้างอิงหัวข้อ
ให้ใช้คำว่า `หัวข้อ` ในภาษาไทย หรือ `Section` ในภาษาอังกฤษ แล้วตรวจด้วย

```bash
rg -n --hidden '\x{A7}' src/task3/versions3
```

คำสั่งต้องไม่แสดงผลลัพธ์
