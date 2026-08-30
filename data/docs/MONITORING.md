# Phase 10 Refresh Monitoring

Phase 10 ตรวจ refresh/change control โดยไม่เขียนทับ raw history หรือ release เดิม Generated
reports อยู่ใน private ignored storage และห้ามเผยแพร่ vendor data ต่อสาธารณะ

## Current baseline

- Monitor ID: `20260825T141500000000Z`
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
python -m src.data_ingestion.monitor_refresh \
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

## Change-control policy

- ห้าม overwrite raw snapshot, monitoring run หรือ dataset release เดิม
- หากพบ appended, revised, backfilled หรือ missing historical row ต้องสร้าง dataset version ใหม่
- หาก schema/metadata เปลี่ยน ให้ block run และขอ cross-team approval ก่อนเปลี่ยน contract
- หาก checksum, freshness, validation, reconciliation หรือ reproducibility fail ให้เปิด incident
  และห้าม promote release
- `PASS_WITH_WARNINGS` จาก upstream ไม่ใช่ final approval; warning เดิมต้องถูกปิดแยกต่างหาก
