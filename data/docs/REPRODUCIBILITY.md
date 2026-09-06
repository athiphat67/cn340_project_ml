# Master Dataset Reproducibility

เอกสารนี้บันทึกวิธี reproduce Final Master Dataset V1 จาก Phase 7 model-ready draft ที่ผ่าน
Phase 8 acceptance และ Phase 9 deterministic rebuild แล้ว Generated data ทุกไฟล์เป็น private
ignored artifact และห้ามเผยแพร่ต่อสาธารณะ

## Current final release

- Dataset version: `master-prices-v1`
- Source draft: `master-prices-v1-draft-20260825T131500000000Z`
- Phase 9 release evidence: `20260825T134500000000Z`
- Expected rows: 4,721
- Expected Parquet SHA-256: `f1e3f2e6d2e759ae275771bf044fc86f4d235a1b2e8e9d402288e20e3190d223`
- Python: 3.11
- Status: `PASS`; approved เมื่อ `2026-08-25`

## Inputs

- Normalized release: `data/processed/daily/20260825T125500000000Z/`
- Reconciliation evidence: `data/processed/reports/reconciliation-20260825T130000000000Z/`
- Point-in-time acceptance: `data/processed/reports/acceptance-20260825T133000000000Z/`
- Config: `configs/default.yaml`, `configs/symbols.yaml`

## Rebuild

ติดตั้ง shared dependencies:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

สร้าง immutable draft rebuild version ใหม่ก่อน:

```bash
python -m src.data_ingestion.build_master_dataset \
  --normalized-dir data/processed/daily/20260825T125500000000Z \
  --reconciliation-dir data/processed/reports/reconciliation-20260825T130000000000Z \
  --dataset-version <new-immutable-version>
```

จากนั้น finalize ลง output root ว่างเพื่อไม่เขียนทับ release เดิม:

```bash
python -m src.data_ingestion.finalize_master_dataset \
  --draft-dir data/processed/master/master-prices-v1-draft-20260825T131500000000Z \
  --acceptance-dir data/processed/reports/acceptance-20260825T133000000000Z \
  --release-evidence-dir data/processed/reports/release-20260825T134500000000Z \
  --config configs/default.yaml \
  --config configs/symbols.yaml \
  --output-root <empty-output-root> \
  --dataset-version master-prices-v1 \
  --approved-by big \
  --approved-at 2026-08-25 \
  --code-version <git-commit-or-working-tree-label>
```

รัน test suite:

```bash
python -m unittest discover -s tests -v
```

ผล rebuild ต้องมี 4,721 แถว, ไม่มี `adjusted_close`, schema/symbol counts ตรงกับ final V1
และ Parquet SHA-256 ตรงกับ manifest หากต่างให้หยุด release และตรวจ input checksum, config,
Python, PyArrow และ code version ก่อน

## Known limitations

- Corporate-action ledger ยัง verify กับ SET ไม่ครบ จึงไม่มี `adjusted_close` ใน V1
- Dataset มีช่องว่างจาก OHLC quarantine 4 แถวและ zero-volume exclusion 145 แถว
- `30m` ยังไม่รวมใน V1
- `retrieved_at` เป็น backfill audit timestamp ไม่ใช่ historical availability proof
- Release artifacts ต้องอยู่ใน private ignored storage และห้าม commit vendor data

## สร้าง train / valid / test split

```bash
python -m src.data_ingestion.split_master_dataset \
  --master-dir data/processed/master/master-prices-v1 \
  --config configs/default.yaml \
  --output-root data/processed/master \
  --dataset-version master-prices-v1-splits \
  --code-version <git-commit-or-working-tree-label>
```

ผลลัพธ์อยู่ใน `data/processed/master/master-prices-v1-splits/` และต้องได้:

- train: KBANK 1,702 / ADVANC 1,702
- valid: KBANK 289 / ADVANC 312
- test: KBANK 358 / ADVANC 358

ต้องสร้าง target ก่อน split และ fit learned preprocessing เฉพาะ train; test ใช้รายงานผลครั้งสุดท้าย
เท่านั้น
