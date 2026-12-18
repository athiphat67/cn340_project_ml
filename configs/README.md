# Configs

โฟลเดอร์นี้เก็บค่าตั้งต้นที่ใช้ร่วมกันใน pipeline เช่น หุ้น ช่วงเวลา ขนาดแท่งราคา feature และช่วงประเมินผล

## ไฟล์

- `default.yaml` — ค่าตั้งต้นของ pipeline
- `master_prices_v1_2.yaml` — immutable daily raw-close refresh ถึง `2026-09-04` สำหรับ Task 3 v5
- `symbols.yaml` — รายชื่อหุ้นและข้อมูลเฉพาะของแต่ละหุ้น
- `set_trading_calendar.json` — reviewed SET closure dates used to find the next trading session
- `prediction_rounds.json` — `cn340-two-round-v1` morning/afternoon timings, four targets and reviewed calendar pin; see the [two-round contract](../docs/LIVE_PREDICTION_CONTRACT.md#two-round-contract-v1--batch-a)
- `local_first_policy.json` — `cn340-local-first-v1` operational deadlines (09:00 / 13:00 ICT) for local run timing classification; it does not change model contracts or block prediction
- `prediction_sources.json` — per-release source admission and accepted Local Preview providers. The Local Preview acceptance applies only to the existing source-level `degraded` label; it does not verify freshness or completeness and does not change LIVE eligibility.
- `live_market_data.json` — Yahoo polling, per-symbol failover/recovery thresholds, cooldowns and SET collection/drain windows for the hybrid collector

The two-round policy pins `set-reviewed-2026-11-08` (March 3 closed, July 30 open).
Top-level `set-legacy-2026-v1` dates remain unchanged for legacy callers. The timing examples
below describe earlier experiment/legacy configurations, not the new round policy.

Hybrid defaults poll every 60 seconds, accept up to 20 minutes of Yahoo bar age,
and require two failed reads to start browser fallback and two successful reads
to stop it. The 20-minute tolerance is a trial setting, not a provider latency
guarantee. Morning collection starts at 09:55 and drains delayed bars until
12:50; afternoon collection starts at 13:55 and drains until 17:00. Browser
fallback is disabled during lunch and after 16:30. The reviewed holiday calendar
remains authoritative; uncovered years fail closed. All Yahoo bars retain
degraded quality and are not automatically eligible model features.

## แนวทางการใช้

- เก็บค่าที่เปลี่ยนตามการทดลองไว้ใน config ไม่ hard-code ใน source code
- ระบุ configuration ที่ใช้ในผลการทดลองทุกครั้ง
- หากเปลี่ยน target, cutoff time หรือ data interval ต้องแจ้งทีม เพราะกระทบทุก task
- ห้ามใส่ API key หรือ secret ในไฟล์ YAML ให้เก็บไว้ใน `.env`

## ค่าที่ควรกำหนดร่วมกัน

```yaml
data:
  intervals:
    - "1d"
    - "30m"
  timezone: "Asia/Bangkok"
prediction:
  scheduled_time: "15:55:00"
  latest_feature_cutoff: "15:50:00"
  deadline_exclusive: "16:00:00"
```

เวลา `16:00:00` เป็น deadline แบบ exclusive จึงต้องสร้าง prediction สำเร็จก่อนเวลานี้ รายละเอียด target และ feature ต้องสอดคล้องกับ data schema ที่ทีมประกาศใช้ร่วมกัน

`master_prices_v1_2.yaml` ใช้ cutoff `15:59:00` ตาม Task 3 v5 โดยตั้งใจแยกจาก shared
`default.yaml` ที่ยังคง `15:45:00` เพื่อไม่เปลี่ยน contract ของ task/version เดิม ไฟล์ v1.2
กำหนด SETSMART `adjustedPriceFlag=N` เป็น raw-unadjusted authoritative source ถึง
`2026-09-04`; adjusted reference ไม่ใช่ label ของ Task 3 v5

V1 ใช้ daily `1d` เป็น release หลัก ส่วน Task 3 V2 ใช้ `30m` จาก
`master-prices-30m-v1-1` ซึ่งเป็น prototype ที่แยก version และมี checksum pin ของตัวเอง
ภายใต้ `src/task3/versions2/` ห้ามนำ 30m ไปปะปนกับ protocol ของ V1

Evaluation split ของ Final Master Dataset V1 ถูกกำหนดเป็น chronological shared boundaries ใน
`default.yaml`: train ถึง `2023-08-25`, valid ตั้งแต่ `2023-08-26` ถึง `2025-02-25`, และ test
ตั้งแต่ `2025-02-26` ถึง `2026-08-25`; `2026-09-26` เป็นต้นไปกันไว้เป็น blind test

Phase 3 กำหนด historical window เป็น `2016-08-25` ถึง `2026-08-25`, ใช้ Yahoo Chart เป็น
primary source และเก็บ provider symbol (`KBANK.BK`, `ADVANC.BK`) ใน `symbols.yaml` ค่าเหล่านี้
ถูกอ่านโดย `src.data_ingestion.daily.fetch_yahoo_daily`; หากเปลี่ยน source, symbol, interval หรือช่วง
ข้อมูล ต้องผ่าน change approval ก่อนแก้ config

## Contract v1.1 — SETSMART เป็น authoritative source

อนุมัติเมื่อ `2026-08-29` โดย big หลักฐานและเหตุผลอยู่ใน
[`../data/docs/SETSMART_SOURCE_EVALUATION.md`](../data/docs/SETSMART_SOURCE_EVALUATION.md)
แผนการ build อยู่ใน [`../data/docs/MASTER_DATASET_V1_1_PLAN.md`](../data/docs/MASTER_DATASET_V1_1_PLAN.md)

- `data.setsmart_source` — SETSMART EOD API อ่านโดย `src.data_ingestion.daily.fetch_setsmart_eod`
- `data.source_precedence` — กติกาเลือก record เมื่อมีสอง source; `setsmart_eod` ชนะตั้งแต่
  `2021-01-01` ส่วน `yahoo_chart` ใช้เฉพาะช่วงก่อนหน้าและมีสถานะเป็น backfill
- `data.historical_source` (Yahoo) **ไม่ถูกลบ** เพราะยังต้องใช้ backfill ช่วง 2016–2020

จุดที่ต้องระวัง:

- **`setsmart_source.coverage` มีช่วงของตัวเองแยกจาก `historical_coverage`** เพราะ package
  ของ SETSMART ย้อนหลังได้แค่ 5 ปี ไม่ถึง `2016-08-25` ที่ contract กำหนด
- **`package_history_start` เลื่อนไปข้างหน้าทุกเดือนมกราคม** เมื่อขึ้นปี 2027 ต้องแก้เป็น
  `2022-01-01` และช่วงปี 2021 จะดึงใหม่ไม่ได้อีก ต้องพึ่ง raw archive ที่เก็บไว้แล้วเท่านั้น
- **ห้ามใส่ api-key ใน YAML** `fetch_setsmart_eod` จะ raise ถ้าเจอ key ใน config; key อยู่ใน
  `.env` ผ่าน `SETSMART_API_KEY` เท่านั้น
- `symbols.yaml` ระบุ `source_symbols.setsmart_eod` ไว้ตรง ๆ แม้จะเท่ากับ canonical symbol
  เพื่อไม่ให้ต้องเดาจาก default ในโค้ด
