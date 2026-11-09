# Data

โฟลเดอร์นี้เป็นศูนย์กลางจัดเก็บข้อมูลของโปรเจกต์ ตั้งแต่ข้อมูลดิบจนถึงผลการทำนาย โดยแบ่งข้อมูลตามสถานะเพื่อให้ตรวจสอบที่มาและทำซ้ำการทดลองได้

## เอกสารอ้างอิงส่วนกลาง

- [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) — แหล่งข้อมูลที่รองรับ KBANK และ ADVANC พร้อมข้อจำกัดด้านการเข้าถึงและการใช้งาน
- [`docs/DATA_DISCOVERY.md`](docs/DATA_DISCOVERY.md) — ผลตรวจข้อมูลจริงและ comparison ระหว่างแหล่งข้อมูล
- [`docs/SETSMART_SOURCE_EVALUATION.md`](docs/SETSMART_SOURCE_EVALUATION.md) — ผลประเมิน SETSMART และ Hybrid source plan ที่รอ approval
- [`docs/MASTER_DATASET_V1_1_PLAN.md`](docs/MASTER_DATASET_V1_1_PLAN.md) — แผนสร้าง master dataset v1.1 แยกตาม 10 Data Phase
- [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) — master-dataset contract และความหมายของฟิลด์ที่อนุมัติใน Phase 1
- [`docs/REPRODUCIBILITY.md`](docs/REPRODUCIBILITY.md) — วิธี rebuild และตรวจ checksum ของ Final Master Dataset ปัจจุบัน
- [`docs/MONITORING.md`](docs/MONITORING.md) — วิธีรัน Phase 10 refresh monitor และ change-control policy
- [`docs/KNOWLEDGE.md`](docs/KNOWLEDGE.md) — ความรู้ขั้นต่ำและหลักปฏิบัติที่ทีมใช้ร่วมกัน

เอกสารเหล่านี้เป็น source of truth สำหรับงาน data discovery ส่วน README ของแต่ละ data stage เป็น source of truth สำหรับวิธีจัดเก็บข้อมูลใน stage นั้น

## Data flow

```text
Data source ภายนอก
        ↓
data/raw/          ข้อมูลต้นฉบับ ห้ามแก้ทับ
        ↓ validate / clean / normalize
data/processed/    ข้อมูลพร้อมสร้าง feature และ train model
        ↓
src/task2-3/       สร้าง feature, label, train และ evaluate (Task 1 เป็น coursework เก่า ไม่อยู่ใน runtime ปัจจุบัน)
        ↓
data/predictions/  prediction และ actual ที่บันทึกภายหลัง
```

## Ingestion code layout

`src/data_ingestion/` groups implementation modules by pipeline responsibility:

| Package | Responsibility |
|---|---|
| `common/` | Shared artifact writing and canonical paths |
| `daily/` | Yahoo and SETSMART fetch, validation, normalization, reconciliation, and refresh monitoring |
| `master/` | Merge, master build/finalize, point-in-time acceptance, release, and chronological splits |
| `intraday_30m/` | 30-minute release and acceptance gates |

Run a stage with its full module path, for example `python -m src.data_ingestion.daily.fetch_yahoo_daily`.

## โครงสร้างข้อมูล

| Folder | หน้าที่ | แก้ไขข้อมูลเดิมได้หรือไม่ |
|---|---|---|
| `raw/` | เก็บข้อมูลจากแหล่งข้อมูลภายนอกตามต้นฉบับ | ไม่ได้ |
| `processed/` | เก็บข้อมูลที่ผ่าน validation และ preprocessing | สร้าง version ใหม่เมื่อเปลี่ยนขั้นตอน |
| `predictions/` | เก็บผล prediction ของแต่ละ model/run | ไม่ควรเขียนทับผลเดิม |
| `docs/` | contract, source policy, reproducibility และ evidence guide | แก้ผ่าน review พร้อม code ที่เกี่ยวข้อง |

```text
data/
├── docs/                 # กติกา, contract และคู่มือกลาง
├── raw/                  # immutable provider responses
│   ├── yahoo/<run-id>/
│   └── README.md
├── processed/            # clean datasets และ local evidence
│   ├── daily/            # normalized daily datasets
│   ├── master/           # approved master datasets/splits
│   └── reports/          # validation, reconciliation, release, monitoring
└── predictions/
```

## Live Supabase storage

Live observations are idempotent per `(source, symbol, observation_time)` and
derived candles per `(source, symbol, interval, timestamp)`. Rows from different
providers therefore remain separate. Apply local migration
`supabase/migrations/008_source_aware_storage.sql` before deploying code that
writes alternate sources. New prediction rows record `origin_trade_date`; older
rows keep it `NULL` because their original schedule date cannot be recovered
reliably. Prediction revisions are append-only and scoped by source and logical
slot.

The live dashboard's daily OHLC uses a separate `daily_market_history` table and
source id `set_web_daily`, populated from the visible table on each public SET
historical-trading page. It is limited to `ADVANC` and `KBANK`, retains values
as published, and is not mixed with `settrade_web` polling snapshots or
prediction inputs. The dashboard read range is capped at 31 calendar days. Keep
hosted access private before serving the stored history. See
[`src/live_fetcher/README.md`](../src/live_fetcher/README.md) for the dry-run
command and the separate approval required for database writes.

## Yahoo 1-minute emergency replay

One-shot intraday import (not a scheduler or production feed):

```bash
python3.11 -m pip install -r src/data_ingestion/requirements_yfinance_intraday.txt
python3.11 scripts/fetch_yfinance_intraday.py --trading-date YYYY-MM-DD
```

Raw per-symbol CSV exports and a quality manifest go under
`data/raw/yfinance/YYYY-MM-DD/`; the eight-slot Task 2/3 replay ledger goes under
`outputs/predictions/YYYY-MM-DD/`. Missing minutes are not filled, and Yahoo
rows are never joined to MT5 bars. Yahoo SET intraday data is delayed and has no
completeness guarantee, so this is not evidence of an on-time live forecast.
Only the frozen Task 3 next-day B0 may emit a number, and only from a valid 1m
bar ending exactly at 15:59 with a known next SET session; unsupported paths
remain explicit `BLOCKED` records with null predictions.

## Yahoo 1-minute historical collection

For a separate, read-only recent-history export for `ADVANC.BK` and `KBANK.BK`:

```bash
python3.11 -m pip install -r src/data_ingestion/requirements_yfinance_intraday.txt
python3.11 scripts/collect_yfinance_1m.py
```

The collector requests the latest 30 calendar days in non-overlapping chunks of
up to 7 days. Chunking respects the provider's recent-history limit; it does not
extend Yahoo's retention window. `--end-date YYYY-MM-DD` selects an earlier end
date only when it remains inside that 30-day window; the start is clipped to the
provider's current retention boundary. Raw per-chunk Yahoo exports
and their manifest are saved under a unique `data/raw/yfinance_1m/` run folder.
Normalized provider candles, missing-minute rows, completeness reports and
interactive charts go under `outputs/set_intraday/`. Those generated paths are
ignored by Git. Timestamps include both Asia/Bangkok and UTC; the SET holiday
calendar and regular morning/afternoon sessions define expected coverage.
Invalid or duplicate rows are counted, missing candles are reported and never
filled. Yahoo may delay, omit, revise, or refuse data, so coverage reports are
descriptive evidence rather than a completeness guarantee.

To validate the normalized two-symbol CSVs and append them to the source-isolated
Supabase provider-bar table, use the raw run manifest with the separate importer:

```bash
python3.11 scripts/import_yfinance_1m.py \
  --manifest data/raw/yfinance_1m/RUN_ID/manifest.json \
  --csv-dir outputs/set_intraday
```

The command is dry-run by default. It checks the Yahoo manifest, Bangkok/UTC
timestamp agreement, minute alignment, SET calendar/session, duplicates, and
OHLCV consistency; it reports row counts and CSV checksums without printing
prices. Review the report and confirm migration 010 is available before adding
`--apply`. Writes are chunked by symbol and trade date, use the existing
revision-aware append method, and can be safely repeated after interruption.
Yahoo rows retain `provider_1m_bar` provenance and unverified quality. The
dashboard derives 5m/10m/15m/30m only from complete provider minute buckets;
snapshot-derived prices are never inserted into provider OHLCV.

Timestamp folders มีเฉพาะ immutable raw run และ report evidence; canonical dataset ไม่ซ้อน
interval/run-id ซ้ำใน path. ไฟล์ data ที่สร้างขึ้นถูก ignore โดย Git.

## Master dataset contract

ข้อมูลราคาหุ้นต้องมีอย่างน้อยคอลัมน์ต่อไปนี้:

```text
timestamp, trade_date, symbol, source, source_symbol, market, currency,
interval, open, high, low, close, volume, is_complete, retrieved_at
```

กติกาของแต่ละคอลัมน์:

- `timestamp` ต้องระบุ timezone และเรียงจากอดีตไปอนาคต
- `symbol` ต้องเป็น `KBANK` หรือ `ADVANC` ตามข้อมูลที่ใช้
- `open`, `high`, `low`, `close`, `volume` ต้องเป็นตัวเลข
- ราคาต้องใช้หน่วยเดียวกันทั้ง pipeline
- interval ที่อนุมัติใน Phase 1 คือ `10m` และ `1d`; `10m` แทน `30m` ตาม contract amendment วันที่ `2026-09-01`
- ห้ามมี duplicate ของ primary key ตาม grain ที่กำหนดใน contract

ถ้าใช้ข้อมูลภายนอก เช่น SET Index หรือหุ้นอีกตัวเป็น feature ต้องระบุ source และวิธีจับคู่ timestamp ให้ชัดเจน

รายละเอียด contract, ฟิลด์ provenance และ validation rules อยู่ใน [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md)

Phase 1 contract เดิมได้รับอนุมัติเมื่อ `2026-08-25` และแก้ไขเมื่อ `2026-09-01` ให้ใช้ interval `10m`/`1d` โดย `10m` แทน `30m`; ยังคงใช้ raw price, prediction เวลา `15:45` และ deadline ก่อน `16:00` ตามเวลาไทย Phase 2 ปิดแบบ `PASS_WITH_WARNINGS` สำหรับ coursework release ที่เลือกใช้ Yahoo historical `1d` ย้อนหลัง 10 ปีของ `KBANK` และ `ADVANC`; SET ใช้ตรวจสอบราคาปิดในช่วงที่ซ้อนทับกัน ทีมยอมรับการเก็บ raw ใน private repository, ยอมรับการไม่มี fallback และกำหนด volume เป็น `Yahoo-reported daily volume` โดยยังไม่มี `10m` release ใน V1

Phase 3 ปิดสถานะ `PASS` สำหรับ `1d`: run `20260825T121909129585Z` เก็บ immutable Yahoo raw
พร้อม manifest, retrieval log และ SHA-256 checksum ได้ 2,435 แถวต่อหุ้น ครอบคลุมช่วงที่อนุมัติ

Phase 4 ปิดสถานะ `PASS_WITH_WARNINGS`: ตรวจทั้งหมด 4,870 แถวและ quarantine สี่ OHLC
failures แล้ว zero-volume 145 แถวถูกเก็บเป็น warning สำหรับ Phase 6 โดยไม่มีการแก้ raw
ขั้นถัดไปคือ Phase 5 normalize เฉพาะแถวที่ไม่อยู่ใน quarantine

Phase 5 normalization run `20260825T125500000000Z` สร้าง canonical Parquet สำหรับ KBANK
และ ADVANC รวม 4,866 แถว โดย exclude quarantine 4 แถว, ไม่ทำ imputation/forward-fill และ
เก็บ lineage กลับ raw ครบถ้วน สถานะ `PASS_WITH_WARNINGS` เนื่องจาก zero-volume 145 แถวยัง
ต้อง reconcile ใน Phase 6 ก่อนปล่อยเป็น master dataset

Phase 6 run `20260825T130000000000Z` ตรวจ calendar, corporate actions และ source
reconciliation แล้ว แต่ยังคงสถานะ `PASS_WITH_WARNINGS`: SET overlap 117 แถวต่อ symbol
มี close difference เป็นศูนย์, 4 OHLC rows อยู่ใน quarantine, ขณะที่ zero-volume 131 แถว
และ corporate-action events 40 รายการยังต้อง verify เพิ่มเติม จึงยังไม่ปล่อย final master dataset

Phase 7 สร้าง model-ready draft version `master-prices-v1-draft-20260825T131500000000Z`
สำเร็จ 4,721 แถว (KBANK 2,349; ADVANC 2,372) โดย exclude zero-volume 145 แถวพร้อม
reason ledger และรักษา coverage/lineage/checksum ครบ สถานะ `PASS_WITH_WARNINGS` และพร้อม
ทำ Phase 8 acceptance แต่ยังไม่ใช่ final release

Phase 8 run `20260825T133000000000Z` replay cutoff `15:45 Asia/Bangkok` ผ่านทั้ง KBANK
และ ADVANC โดย same-day daily rows ถูก exclude และ latest available date คือ `2026-08-24`
ทุก leakage gate ผ่าน สถานะยังเป็น `PASS_WITH_WARNINGS` เพราะ backfill `retrieved_at` เป็น
audit time และ `adjusted_close` ยังไม่ approved จนกว่า corporate actions จะ verified

Phase 9 release evidence `20260825T134500000000Z` rebuild master draft ได้ byte-identical:
4,721 แถว, schema และ symbol counts ตรงกัน และ canonical/rebuilt SHA-256 เท่ากับ
`39375fc4d6c0115f1068f16608cc7afdd01271cf4128a46d1f57b4262531192c` Load smoke test,
secret scan และ checksum/config capture ผ่าน แต่ release ยังไม่ approved เป็น final

Phase 10 baseline monitor `20260825T141500000000Z` ตรวจ current raw เทียบ Yahoo snapshot
ก่อนหน้าใน coverage เดียวกันครบ 4,870 overlap rows: checksum ตรง, duplicate/revision/backfill/
missing/schema drift เป็นศูนย์ และ freshness ผ่านถึง `2026-08-25` Release เดิมยัง reproduce
ได้และไม่ต้องสร้าง dataset version ใหม่ แต่สถานะรวมยังเป็น `PASS_WITH_WARNINGS` ตาม upstream
Phase 4/6 และ final-release approval ที่ยังไม่ปิด

Final V1 ปิดสถานะ `PASS` เมื่อ `2026-08-25` หลังผู้ใช้อนุมัติ exclusion-based release:
ส่งมอบ 4,721 แถวใน `data/processed/master/master-prices-v1/`, ตัด OHLC-invalid 4 แถวและ
zero-volume 145 แถวโดยเก็บ ledger ครบ และตัด `adjusted_close` ออกจาก final schema
ข้อมูลจึงมีช่องว่างที่ยอมรับและบันทึกไว้โดยไม่มี imputation/forward-fill ส่วน `10m` ได้รับอนุมัติเป็น intraday scope ถัดไป แต่ยังไม่รวมใน V1

Final `master-prices-v1-2` ปิดสถานะ `PASS` เมื่อ `2026-09-10` เป็น immutable refresh ที่
supersede v1.1 โดยไม่เขียนทับ release เดิม ตารางหลักมี 4,874 แถว (2,437 ต่อหุ้น), ใช้
SETSMART raw-unadjusted เป็น authoritative source ตั้งแต่ `2021-01-01`, ผ่าน N/Y parity และ
acceptance gates 14 ข้อ และครอบคลุม official close ถึง `2026-09-04` SHA-256 ของ Parquet คือ
`2dd3e9a087145acd9ffcabaca225c2e7fb6a441d76f987afdde4e54b52fba4e5`

Task 3 v5 ใช้ release นี้เป็น label/daily history และสร้าง physical PIT snapshot แยก
`development/` (ถึง `2025-08-25`) ออกจาก `sealed/` (`2025-08-26`–`2026-09-04`)
ภายใต้ `data/final_data/task3-v5-pit-snapshot/`; development loader ปฏิเสธ sealed path
และ experiment ห้ามเปิด final test จนกว่าจะผ่าน final freeze

## 30m acceptance (v1.1)

`master-prices-30m-v1-1` ปิด gate ที่เคย deferred ไปสองข้อ หลักฐานอยู่ใน
`data/final_data/master-prices-30m-v1-1-acceptance/` แยกจาก release เพื่อไม่ให้ไบต์ของ
release เปลี่ยน bundle จึง pin checksum ของชุดที่ตรวจไว้ ถ้า release ถูกแก้ acceptance
จะใช้ไม่ได้ทันทีแทนที่จะสืบทอดสถานะเดิมเงียบ ๆ

- **SET holiday gate** — ใช้ daily master v1.1 เป็นปฏิทิน SET ที่เชื่อถือได้ ทั้ง 609 symbol-day
  ผ่าน ไม่มีวันหยุด ไม่มีเสาร์อาทิตย์ และ `trade_date` ตรงกับวันที่ของ bar label ทุกแถว
- **Bar-label gate** — label อยู่บน grid `09:30–16:30` ทุกแถว, `bar_end` เท่ากับ label + 30 นาที,
  `session` และ `is_set_trading_window` ตรงกับกฎใน `normalize_itick_30m` ทุกแถว
- **Point-in-time gate** — replay cutoff 313 วัน ผ่านครบ 10 check

Cutoff อ่านจาก `configs/default.yaml` โดยตรง: `prediction.scheduled_time` = `15:45` คือ cutoff
ของ feature ส่วน `deadline_exclusive` = `16:00` เป็นเวลาที่ prediction ต้องส่งเสร็จ ไม่ใช่ cutoff
กฎ availability คือ

```text
is_complete and trade_date <= prediction_date
and (trade_date < prediction_date or bar_end <= cutoff)
```

bar ตัดสินทีละแท่งด้วย `bar_end` ไม่ใช่ทีละวันด้วย `trade_date` แบบ daily master ผลคือ
label `15:30`, `16:00`, `16:30` ใช้เป็น feature ไม่ได้เลย: สองตัวแรกปิดหลัง cutoff และตัวสุดท้าย
คือ pre-close auction ที่ก่อร่างค่าที่เรากำลังทำนาย เหลือ **6,178 แถวที่ใช้เป็น feature ได้**
จาก 8,005 แถว หรือวันละ 9–11 แท่ง

Target อ่านจาก daily master เสมอ ไม่ใช่จาก bar `16:30`

**สิ่งที่ยังไม่ปิด** — source gate ของ 30m ยัง deferred เพราะการตรงกับ daily master ไม่ใช่การ
ยืนยันอิสระ และ `volume`/`turnover_value` ยังไม่อนุมัติเป็น feature เพราะ scope ของ iTick volume
ยังไม่ยืนยันกับ SET (ไม่ตรง 45 วัน coverage ratio `0.67`–`1.93` ซึ่งไม่ใช่ตัวคูณคงที่)

## V1 evaluation split

Derived split files สร้างจาก Final Master V1 โดยไม่แก้ master parquet เดิม:

- `train`: `2016-08-25` ถึง `2023-08-25` — KBANK 1,702; ADVANC 1,702
- `valid`: `2023-08-26` ถึง `2025-02-25` — KBANK 289; ADVANC 312
- `test`: `2025-02-26` ถึง `2026-08-25` — KBANK 358; ADVANC 358

ไฟล์และ evidence อยู่ใน `data/processed/master/master-prices-v1-splits/` โดย split ใช้
`trade_date` แบบ chronological, ใช้ boundary เดียวกันทั้งสอง symbol และกัน blind test
ตั้งแต่ `2026-09-26` ไม่ให้ปะปนกับ test

## กติกาป้องกัน data leakage

- Feature ของ prediction รอบหนึ่งต้องใช้เฉพาะข้อมูลที่เกิดก่อนหรือเท่ากับ cutoff time
- Target ต้องเป็นข้อมูลอนาคตที่เราต้องการทำนาย และห้ามปะปนอยู่ใน feature
- การแบ่ง train/validation/test ต้องแบ่งตามเวลา ไม่สุ่มข้ามช่วงเวลา
- Indicator ที่มี rolling window ต้องคำนวณจากข้อมูลในอดีตเท่านั้น
- ห้ามใช้ `actual` ที่ทราบภายหลังมา train โมเดลของ prediction รอบเดิม

## Metadata ที่ต้องบันทึก

ทุกชุดข้อมูลหรือการทดลองควรระบุ:

- แหล่งที่มาและ URL/API ที่ใช้
- วันที่และเวลาที่ดาวน์โหลด
- ช่วงเวลาของข้อมูล
- interval เช่น `10m` หรือ `1d`
- timezone
- ขั้นตอน preprocessing และ version
- ผู้รับผิดชอบหรือ commit ที่สร้างข้อมูล

## Point-in-time snapshot ของ Task 3 v3

`data/final_data/task3-v3-pit-snapshot/` เป็นสำเนาของ input I1–I3 ที่ Task 3 v3 pin ไว้
(`ADVANC`/`KBANK` 10m bars และ daily label `master_prices_v1_1`) **แถวและ schema เหมือน
ต้นฉบับทุกประการ** ต่างกันแค่การจัด Parquet row group

เหตุผล: reader อ่าน row group บางส่วนไม่ได้ ถ้าไฟล์ทั้งไฟล์เป็น row group เดียว การอ่าน
คอลัมน์ใดก็ตาม — แม้จะกรองวันที่แล้ว — จะ decode ค่าของช่วง `S2_SEALED` เข้าหน่วยความจำ
ก่อนเสมอ snapshot นี้เขียนใหม่ให้ **ไม่มี row group ใดคร่อม `2025-08-25`** การอ่านแบบ
pre-seal จึง prune row group ของช่วงที่ seal ทิ้งได้จริง (protocol v3 ข้อ 3.9)

- **ต้นฉบับไม่ถูกแก้ไข** — `master-data-10m-v3/` และ `master-prices-v1-1/` ยังเป็น
  immutable input ตามเดิม builder เปิดอ่านอย่างเดียวและบันทึก digest ก่อน/หลัง build
- lineage, ตาราง row group, boundary และ digest อยู่ใน
  `src/task3/versions3/registries/pit_snapshot_manifest.json` (commit ไว้)
- สร้างซ้ำ: `python -m src.task3.versions3.pipeline.io.snapshot`
- ตรวจซ้ำ: `snapshot.verify_snapshot(manifest)` — assert ว่าต้นฉบับไม่เปลี่ยน, snapshot
  มีแถวและ schema เท่าเดิม และไม่มี row group คร่อม boundary
- ไฟล์เองอยู่ใต้ `data/final_data/**` จึงถูก gitignore ตามนโยบายเดิม ไม่ commit

## Naming convention

แนะนำให้ตั้งชื่อไฟล์ตามรูปแบบ:

```text
{symbol}_{interval}_{start-date}_{end-date}.parquet
```

ตัวอย่าง:

```text
KBANK_10m_2025-01-01_2025-03-31.parquet
ADVANC_1d_2024-01-01_2025-03-31.parquet
```

## ข้อควรระวังในการใช้ Git

- ห้าม commit API key, token หรือข้อมูลใน `.env`
- หลีกเลี่ยงการ commit raw data หรือไฟล์ขนาดใหญ่โดยไม่ตกลงกับทีม
- ถ้าข้อมูลมีข้อจำกัดด้านลิขสิทธิ์ ให้เก็บเฉพาะ script สำหรับดาวน์โหลดและเอกสารวิธีเตรียมข้อมูล
- เมื่อแก้ preprocessing ให้สร้างไฟล์หรือ version ใหม่ เพื่อให้ผลการทดลองเดิมยังตรวจสอบได้
