# Phase 10 Refresh Monitoring

Phase 10 ตรวจ refresh/change control โดยไม่เขียนทับ raw history หรือ release เดิม Generated
reports อยู่ใน private ignored storage และห้ามเผยแพร่ vendor data ต่อสาธารณะ

## Current baseline

ตั้งแต่ V1.1 authoritative source คือ SETSMART `monitor_refresh` ยังตรวจ Yahoo run ได้ตามเดิม
แต่ baseline ที่ต้องเฝ้าคือ release ของ V1.1 และ SETSMART run ล่าสุด

- Monitored release (V1.1): `data/processed/releases/20260829T167000000000Z`
- SETSMART run ล่าสุด: `20260829T150131010845Z` (ถึง `2026-08-28`)
- Monitor ID (Yahoo baseline เดิม): `20260825T141500000000Z`
- Input run: `20260825T121909129585Z`
- Prior Yahoo snapshot: `20260825T105249Z`
- Monitored release: `20260825T134500000000Z`
- Expected latest trade date: `2026-08-25`
- Schedule: หลัง `18:00 Asia/Bangkok` ในวันที่คาดว่าเป็น SET trading day
- SLA: ต้องมี latest expected trade date ภายในวันเดียวกัน
- Status: `PASS_WITH_WARNINGS`

ผล baseline มี overlap 4,870 แถวและไม่พบ duplicate, revised/backfilled, missing row หรือ schema
drift Freshness และ release reproducibility ผ่าน จึงตั้ง
`new_dataset_version_required=false`

## Run monitor

```bash
python -m src.data_ingestion.daily.monitor_refresh \
  --run-manifest <new-phase3-run>/manifest.json \
  --prior-snapshot-dir <prior-yahoo-snapshot-dir> \
  --release-dir data/processed/reports/release-20260825T134500000000Z \
  --validation-report <matching-phase4-validation-report.json> \
  --reconciliation-report <matching-phase6-reconciliation-report.json> \
  --monitor-id <new-immutable-monitor-id> \
  --expected-latest-trade-date <YYYY-MM-DD> \
  --as-of <ISO-8601-with-timezone>
```

แต่ละ run สร้าง `refresh_manifest.json`, `refresh_report.json`,
`data_freshness_report.json`, `revision_backfill_log.jsonl`,
`schema_drift_report.json`, `incident_log.jsonl` และ
`change_approval_record.json`

## Daily refresh ก่อนถึง blind test

Blind test window คือ `2026-09-26` ถึง `2026-10-25` ซึ่งยังมาไม่ถึง ต้อง refresh dataset อีกรอบ
ก่อนใช้งาน โดยดึงจาก SETSMART เป็นหลัก

1. ดึง SETSMART EOD run ใหม่หลัง `18:00 Asia/Bangkok` ของวันทำการ
2. รัน `validate_setsmart_eod` แล้วตรวจสามอย่างก่อนไปต่อ
   - `calendar_aligned_across_symbols` เป็น `true`
   - `flag_parity_report.json` เป็น `PASS` ทุก symbol — ถ้าแตกแปลว่ามี capital change ใหม่
     ให้หยุดและทบทวน adjustment policy ห้าม release ต่อ
   - ไม่มี `PRIOR_DISCONTINUITY` ที่อธิบายไม่ได้ด้วย XD ใน corporate-action ledger
3. รัน normalize, merge, reconcile, build, acceptance, release ตาม `REPRODUCIBILITY.md`
4. finalize ด้วย `--expected-rows` ค่าใหม่ และ `--dataset-version` ใหม่ ห้ามเขียนทับ V1.1

**window 5 ปีของ SETSMART เลื่อนทุกเดือนมกราคม** ข้อมูลปี 2021 จะหลุดจาก package เมื่อขึ้นปี 2027
raw payload ปัจจุบัน archive ไว้แล้วใน `data/raw/setsmart_eod/` แต่ต้อง backup นอกเครื่องด้วย
เพราะเมื่อหลุด window แล้วดึงซ้ำไม่ได้อีก

## Change-control policy

- ห้าม overwrite raw snapshot, monitoring run หรือ dataset release เดิม
- หากพบ appended, revised, backfilled หรือ missing historical row ต้องสร้าง dataset version ใหม่
- หาก schema/metadata เปลี่ยน ให้ block run และขอ cross-team approval ก่อนเปลี่ยน contract
- หาก checksum, freshness, validation, reconciliation หรือ reproducibility fail ให้เปิด incident
  และห้าม promote release
- `PASS_WITH_WARNINGS` จาก upstream ไม่ใช่ final approval; warning เดิมต้องถูกปิดแยกต่างหาก
- หาก `adjustedPriceFlag` N กับ Y เริ่มไม่ตรงกัน ให้ถือเป็น incident ระดับ block ทันที
- ข้อมูล SETSMART เป็น `personal_use_only` ห้าม commit, push หรือส่งต่อ payload หรือ dataset
