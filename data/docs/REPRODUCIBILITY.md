# Master Dataset Reproducibility

เอกสารนี้บันทึกวิธี reproduce Final Master Dataset ปัจจุบัน (**V1.2**) จาก raw payload ที่เก็บไว้
แบบ immutable Generated data ทุกไฟล์เป็น private ignored artifact และห้ามเผยแพร่ต่อสาธารณะ
ข้อมูล SETSMART อยู่ภายใต้ licence `personal_use_only` ห้าม push หรือส่งต่อ

## Current final release

- Dataset version: `master-prices-v1-2`
- Contract version: `1.2`
- Source draft: `master-prices-v1-2-draft-20260910`
- Phase 9 release evidence: `task3-v5-release-20260910`
- Expected rows: **4,874** (KBANK 2,437 / ADVANC 2,437)
- Expected Parquet SHA-256: `2dd3e9a087145acd9ffcabaca225c2e7fb6a441d76f987afdde4e54b52fba4e5`
- Statistics table SHA-256: `d0c48c210932c851dff854faacf922f7134bd2b5b15d07eaf9395f2ab7a0c404`
- Python: 3.11
- Status: `PASS` — acceptance gate ทั้ง 14 ข้อผ่าน; approved เมื่อ `2026-09-10`

Superseded release `master-prices-v1-1` ยังเก็บไว้แบบ immutable เพื่อเทียบผล ดู
`v1_1_vs_v1_2_diff.json` ใน release directory ของ V1.2

## V1.2 inputs and rebuild

| Phase | Artifact |
|---|---|
| SETSMART raw run | `data/raw/setsmart_eod/1d/_runs/task3-v5-raw-20260909/manifest.json` |
| SETSMART validation | `data/raw/validation/task3-v5-validate-20260909/` |
| SETSMART normalized | `data/processed/setsmart_eod/1d/task3-v5-normalize-20260909/` |
| Yahoo normalized backfill | `data/processed/yahoo_chart/1d/20260825T125500000000Z/` |
| Merged release | `data/processed/merged/task3-v5-merge-20260910/` |
| Reconciliation | `data/processed/reconciliation/task3-v5-reconcile-20260910/` |
| Acceptance | `data/processed/acceptance/task3-v5-acceptance-20260910/` |
| Config | `configs/master_prices_v1_2.yaml`, `configs/symbols.yaml` |

รัน Phase 3–9 ตามคำสั่งด้านล่างโดยเปลี่ยน path จาก v1.1 เป็น artifact ในตารางข้างบน
และใช้ `configs/master_prices_v1_2.yaml` จากนั้น finalize ด้วย:

```bash
python -m src.data_ingestion.master.finalize_master_dataset_v1_1 \
  --draft-dir data/processed/master/master-prices-v1-2-draft-20260910 \
  --acceptance-dir data/processed/acceptance/task3-v5-acceptance-20260910 \
  --release-evidence-dir data/processed/releases/task3-v5-release-20260910 \
  --merge-dir data/processed/merged/task3-v5-merge-20260910 \
  --setsmart-validation-dir data/raw/validation/task3-v5-validate-20260909 \
  --baseline data/final_data/master-prices-v1-1/master_prices_v1_1.parquet \
  --config configs/master_prices_v1_2.yaml --config configs/symbols.yaml \
  --output-root <empty-output-root> --dataset-version master-prices-v1-2 \
  --expected-rows 4874 --approved-by big --approved-at <iso-8601> \
  --code-version <git-commit-or-working-tree-label> --supersedes master-prices-v1-1
```

ผล rebuild ต้องมี canonical price basis `raw_unadjusted`, coverage ถึง `2026-09-04`, N/Y
parity `PASS`, 4,874 แถว และ SHA-256 ตรงกับ manifest หากต่างต้องหยุดก่อนใช้เป็น label

## Prior V1.1 rebuild record

## Inputs

| Phase | Artifact |
|---|---|
| SETSMART raw run | `data/raw/setsmart_eod/1d/_runs/20260829T150131010845Z/manifest.json` |
| SETSMART validation | `data/raw/validation/20260829T161000000000Z/` |
| SETSMART normalized | `data/processed/setsmart_eod/1d/20260829T162000000000Z/` |
| Historical Trading parse | `data/processed/setsmart_historical_trading/20260829T160000000000Z/` |
| Yahoo raw run | `data/raw/yahoo_chart/1d/_runs/20260825T121909129585Z/manifest.json` |
| Yahoo normalized | `data/processed/yahoo_chart/1d/20260825T125500000000Z/` |
| Merged release | `data/processed/merged/20260829T163000000000Z/` |
| Reconciliation | `data/processed/reconciliation/20260829T164000000000Z/` |
| Acceptance | `data/processed/acceptance/20260829T166000000000Z/` |
| Config | `configs/default.yaml`, `configs/symbols.yaml` |

## Rebuild

ติดตั้ง shared dependencies:

```bash
python3.11 -m venv .venv && source .venv/bin/activate && python -m pip install -r requirements.tasks.txt
```

### 1. Parse Historical Trading (Data Phase 1)

```bash
python -m src.data_ingestion.daily.parse_setsmart_historical_trading --input <KBANK.xlsx> <ADVANC.xlsx>
```

### 2. Validate SETSMART raw (Data Phase 3-4)

```bash
python -m src.data_ingestion.daily.validate_setsmart_eod --run-manifest data/raw/setsmart_eod/1d/_runs/20260829T150131010845Z/manifest.json --validation-id <new-id>
```

Gate: `status` ต้องไม่เป็น `FAIL`, `calendar_aligned_across_symbols` ต้องเป็น `true` และ
`flag_parity_report.json` ต้อง `PASS` ทุก symbol ถ้า parity แตกแปลว่ามี capital change ใหม่
ให้หยุดและทบทวน adjustment policy ก่อน ห้าม release ต่อ

### 3. Normalize SETSMART (Data Phase 6)

```bash
python -m src.data_ingestion.daily.normalize_setsmart_eod --run-manifest data/raw/setsmart_eod/1d/_runs/20260829T150131010845Z/manifest.json --validation-dir data/raw/validation/20260829T161000000000Z --normalization-id <new-id>
```

### 4. Merge sources (Data Phase 8)

```bash
python -m src.data_ingestion.master.merge_sources --setsmart-dir data/processed/setsmart_eod/1d/20260829T162000000000Z --yahoo-dir data/processed/yahoo_chart/1d/20260825T125500000000Z --config configs/default.yaml --merge-id <new-id>
```

### 5. Reconcile (Data Phase 5 และ 7)

```bash
python -m src.data_ingestion.daily.reconcile_phase6 --normalized-dir data/processed/merged/20260829T163000000000Z --phase3-manifest data/raw/yahoo_chart/1d/_runs/20260825T121909129585Z/manifest.json --validation-dir data/raw/validation/20260829T161000000000Z --merge-dir data/processed/merged/20260829T163000000000Z --setsmart-validation-dir data/raw/validation/20260829T161000000000Z --historical-trading-dir data/processed/setsmart_historical_trading/20260829T160000000000Z --reconciliation-id <new-id>
```

### 6. Draft, acceptance, reproducibility (Data Phase 9-10)

```bash
python -m src.data_ingestion.master.build_master_dataset --normalized-dir data/processed/merged/20260829T163000000000Z --reconciliation-dir data/processed/reconciliation/20260829T164000000000Z --dataset-version <new-draft-version>
```

```bash
python -m src.data_ingestion.master.point_in_time_acceptance --master-dir data/processed/master/master-prices-v1-1-draft-20260829T165000000000Z --acceptance-id <new-id> --replay-cutoff 2026-08-25T15:45:00+07:00
```

```bash
python -m src.data_ingestion.master.release_master_dataset --normalized-dir data/processed/merged/20260829T163000000000Z --reconciliation-dir data/processed/reconciliation/20260829T164000000000Z --canonical-master-dir data/processed/master/master-prices-v1-1-draft-20260829T165000000000Z --acceptance-dir data/processed/acceptance/20260829T166000000000Z --config configs/default.yaml --config configs/symbols.yaml --release-id <new-id> --code-version <git-commit-or-working-tree-label>
```

### 7. Finalize V1.1

```bash
python -m src.data_ingestion.master.finalize_master_dataset_v1_1 --draft-dir data/processed/master/master-prices-v1-1-draft-20260829T165000000000Z --acceptance-dir data/processed/acceptance/20260829T166000000000Z --release-evidence-dir data/processed/releases/20260829T167000000000Z --merge-dir data/processed/merged/20260829T163000000000Z --setsmart-validation-dir data/raw/validation/20260829T161000000000Z --config configs/default.yaml --config configs/symbols.yaml --output-root <empty-output-root> --expected-rows 4858 --approved-by big --approved-at 2026-08-29T16:00:00+07:00 --code-version <git-commit-or-working-tree-label>
```

### 8. Verify

```bash
python -m unittest discover -s tests -v
```

ผล rebuild ต้องมี 4,858 แถว, ไม่มี `adjusted_close` ในตารางหลัก, schema ตรงกับ V1 เป๊ะ,
symbol counts เท่ากันทั้งคู่ และ Parquet SHA-256 ตรงกับ manifest หากต่างให้หยุด release และ
ตรวจ input checksum, config, Python, PyArrow และ code version ก่อน

### 9. 30m acceptance (master-prices-30m-v1-1)

รันตามลำดับนี้ ทั้งสามคำสั่งอ่านอย่างเดียวจาก release และเขียนหลักฐานลงไดเรกทอรีแยก
release จึงคง byte เดิมและ `checksums.json` ยังตรง

```bash
python -m src.data_ingestion.intraday_30m.verify_30m_calendar_and_grid --output data/final_data/master-prices-30m-v1-1-acceptance/calendar_and_grid_gate.json
```

```bash
python -m src.data_ingestion.intraday_30m.point_in_time_acceptance_30m --output-dir data/final_data/master-prices-30m-v1-1-acceptance
```

```bash
python -m src.data_ingestion.intraday_30m.finalize_30m_acceptance
```

cutoff มาจาก `configs/default.yaml` (`prediction.scheduled_time`) ไม่ได้ hardcode ถ้าต้องการ
ทดลอง cutoff อื่นให้ใช้ `--cutoff 16:00:00` ซึ่งจะบันทึกไว้ในรายงานว่า override แล้ว

ผลที่ต้องได้: gate ทั้งสองสถานะ `PASS_WITH_WARNINGS`, PIT check ผ่านครบ 10 ข้อ,
`feature_eligible_rows` เท่ากับ 6,178 จาก 8,005 แถว และ `graded_dataset_checksums`
ใน bundle ต้องตรงกับ `checksums.json` ของ release

## Acceptance gates ที่ finalizer บังคับ

| # | Gate | เกณฑ์ |
|---|---|---|
| 1 | `row_count` | เท่ากับ `--expected-rows` |
| 2 | `symbol_counts_equal` | KBANK เท่ากับ ADVANC |
| 3 | `primary_key_unique` | `symbol + interval + trade_date` ไม่ซ้ำ |
| 4 | `declared_non_null` | ไม่มี null ใน field ที่ schema ประกาศ not null |
| 5 | `ohlc_logic` | `low <= min(open,close)` และ `high >= max(open,close)` |
| 6 | `positive_prices` | ทุกราคา > 0 |
| 7 | `source_precedence` | ทุกแถว `>= seam` มี `source = setsmart_eod` |
| 8 | `seam_contiguous` | ไม่มี backfill หลัง seam และรอยต่อไม่สลับ source |
| 9 | `calendar_continuity` | ไม่มีวันทำการ SET ที่ขาดตั้งแต่ seam |
| 10 | `point_in_time` | ทุกแถวมี `retrieved_at` หลัง `trade_date` และไม่เกิน window |
| 11 | `no_blind_test_leakage` | ไม่มีแถว `trade_date >= 2026-09-26` |
| 12 | `task1_label` | `tick_index` เป็นจำนวนเต็มทุกแถว และมีทั้งสองคลาส |
| 13 | `deterministic_checksum` | Phase 9 rebuild ได้ SHA-256 ตรงกัน |
| 14 | `licence_recorded_and_untracked` | manifest ระบุ licence และ git ไม่ track dataset |

Gate 1 รับ `--expected-rows` เป็น argument โดยตั้งใจ เพราะเมื่อ refresh dataset เพื่อเก็บ
blind test window จำนวนแถวจะเพิ่มขึ้น การ hardcode 4,858 จะทำให้ gate fail ทั้งที่ข้อมูลถูก

## Known limitations

- ปฏิทินก่อน `2021-01-01` เป็น `provider_inferred` ยังไม่มีแหล่งทางการยืนยัน
- ตารางหลักไม่มี `adjusted_close` เพราะ `adjustedPriceFlag` N เท่ากับ Y ตลอด window
- `30m` ยังไม่รวมใน V1.1
- `retrieved_at` เป็น backfill audit timestamp ไม่ใช่ historical availability proof
- Metric ของ V1 กับ V1.1 เทียบตรง ๆ ไม่ได้ เพราะ valid split ใหญ่ขึ้น ต้องรายงานคู่กัน
- SETSMART licence เป็น personal use ห้าม commit หรือส่งต่อ vendor data

## สร้าง train / valid / test split

```bash
python -m src.data_ingestion.master.split_master_dataset --master-dir data/final_data/master-prices-v1-1 --master-prefix master_prices_v1_1 --config configs/default.yaml --output-root data/final_data --dataset-version master-prices-v1-1-splits --code-version <git-commit-or-working-tree-label>
```

ผลลัพธ์อยู่ใน `data/final_data/master-prices-v1-1-splits/` และต้องได้:

| Split | V1 KBANK | V1 ADVANC | **V1.1 KBANK** | **V1.1 ADVANC** |
|---|---|---|---|---|
| train | 1,702 | 1,702 | **1,703** | **1,703** |
| valid | 289 | 312 | **367** | **367** |
| test | 358 | 358 | **359** | **359** |

valid ใหญ่ขึ้น 27.0% (KBANK) และ 17.6% (ADVANC) จึงห้ามเทียบ metric ข้ามเวอร์ชันโดยตรง

ต้องสร้าง target ก่อน split และ fit learned preprocessing เฉพาะ train; test ใช้รายงานผลครั้งสุดท้าย
เท่านั้น
