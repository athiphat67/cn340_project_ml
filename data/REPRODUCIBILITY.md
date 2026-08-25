# Master Dataset Reproducibility

เอกสารนี้บันทึกวิธี reproduce Phase 7 model-ready draft ที่ผ่าน Phase 8 acceptance และ
Phase 9 deterministic rebuild แล้ว โดย generated data ทุกไฟล์ยังเป็น private ignored artifact
และห้ามเผยแพร่ต่อสาธารณะ

## Current draft

- Dataset version: `master-prices-v1-draft-20260825T131500000000Z`
- Phase 9 release evidence: `20260825T134500000000Z`
- Expected rows: 4,721
- Expected Parquet SHA-256: `39375fc4d6c0115f1068f16608cc7afdd01271cf4128a46d1f57b4262531192c`
- Python: 3.11
- Status: `PASS_WITH_WARNINGS`; final release ยังไม่ approved

## Inputs

- Normalized release: `data/processed/yahoo_chart/1d/20260825T125500000000Z/`
- Reconciliation evidence: `data/processed/reconciliation/20260825T130000000000Z/`
- Point-in-time acceptance: `data/processed/acceptance/20260825T133000000000Z/`
- Config: `configs/default.yaml`, `configs/symbols.yaml`

## Rebuild

ติดตั้ง shared dependencies:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

สร้าง immutable rebuild version ใหม่:

```bash
python -m src.data_ingestion.build_master_dataset \
  --normalized-dir data/processed/yahoo_chart/1d/20260825T125500000000Z \
  --reconciliation-dir data/processed/reconciliation/20260825T130000000000Z \
  --dataset-version <new-immutable-version>
```

รัน test suite:

```bash
python -m unittest discover -s tests -v
```

ผล rebuild ต้องมี 4,721 แถว, schema/symbol counts ตรงกับ canonical draft และ Parquet
SHA-256 ตรงกับค่าด้านบน หากต่างให้หยุด release และตรวจ input checksum, config, Python,
PyArrow และ code version ก่อน

## Known limitations

- Corporate-action ledger ยัง verify กับ SET ไม่ครบ
- `adjusted_close` ยังไม่ approved สำหรับ feature หรือ target
- `retrieved_at` เป็น backfill audit timestamp ไม่ใช่ historical availability proof
- Release artifacts ต้องอยู่ใน private ignored storage และห้าม commit vendor data
