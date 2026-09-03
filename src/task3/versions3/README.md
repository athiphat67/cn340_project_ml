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
- feature family `F2` และ `F3` ยังอยู่ในสถานะ blocked ตาม dependency ที่ยังไม่ได้รับอนุมัติ
- M6 fold registry สร้างและ pin แล้ว: 3 folds, 24 fit blocks และ OOF 510 วันต่อ symbol
- M7–M8 ใช้งานได้ระดับ callable: baseline C00–C04, 24-block runner, row losses, metric panel,
  mandatory slices และ append-only validation ledger
- governed OOF run จริงครบ 10 configs × 510 แถว; C04 (OLS F0 แบบ B) มี RMSE ต่ำสุดทั้งสอง symbol
- governed candidate `C05 / ADVANC / A` รันจริงแล้ว 510 OOF rows: `R²_OS=2.43%`, bootstrap
  95% CI `[-0.58%, 5.95%]` จึงเป็น `INCONCLUSIVE`; `C06–C08` ยังไม่รัน และ `C09–C19`
  ยัง fail closed เพราะต้องใช้ F2/F3 ที่ blocked จึงยังไม่มี `DEV_CHAMPION`
- M9 bootstrap/eligibility/selection และ DM–HLN API implement แล้ว; DM–HLN กับ NC3 ใช้หลัง freeze
  provisional champion เท่านั้น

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
