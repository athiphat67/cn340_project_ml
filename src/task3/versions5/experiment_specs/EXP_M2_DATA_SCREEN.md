# EXP_M2_DATA_SCREEN — Data / Information Screening Ladder

- `experiment_id` prefix: `EXP_M2_*` (หกตัว ดู §6)
- Phase / milestone: `M2`
- Parent / champion ตั้งต้น: `registries/baseline_reference_manifest.json` (`EXP_M1_BASELINE`)
- Protocol revision: `5.1-phase0`
- Status: `ACCEPTED` — owner `big`, 2026-09-10
- Declared on: `2026-09-10` revision 2, **ก่อนเขียน runner และก่อนเห็นผลใด ๆ ของ M2**
- Revision 1 ถูกแทนที่หลัง data acquisition เปลี่ยนว่ามีอะไรให้ทดสอบได้จริง ดู `05_M2_DATA_ACQUISITION.md`

### บันทึกลำดับการอนุมัติตามจริง

เอกสารนี้ revision 2 ถูกเขียนจบ **ก่อน** `pipeline/phase2.py` มีอยู่ ทั้ง ladder สมาชิกตะกร้า
และเกณฑ์ตัดสินจึงถูกประกาศก่อนเห็นผล ตรวจสอบได้จาก git history ของสองไฟล์นี้

แต่ owner ให้ความเห็นชอบ **หลัง** เห็นผลของ `m2-daily-ladder-20260910` ไม่ใช่ก่อนรัน
บันทึกไว้ตรง ๆ ไม่ย้อนวันที่ เพราะเกณฑ์ที่ประกาศก่อนรันคือสิ่งที่กันการเลือกกฎตามผล
และเกณฑ์เหล่านั้นไม่ถูกแก้เลยหลังรัน สิ่งที่ owner รับรองคือ **คำตัดสินที่กฎเดิมให้ออกมา**

เอกสารนี้คือ pre-registration ของทั้ง ladder ทุกค่าที่เขียนที่นี่ต้องได้รับอนุมัติก่อน
`pipeline/phase2.py` จะรัน การแก้หลังอนุมัติต้องขึ้น revision ใหม่ ห้ามแก้หลังเห็นผล

## 1. Research question

> ข้อมูลจากนอกตัวหุ้นเป้าหมาย — การเคลื่อนไหวของตลาด หุ้นกลุ่มเดียวกัน และช่อง
> tick volume — เพิ่ม predictive information เหนือ `D0_TARGET_STOCK_ONLY` สำหรับ
> การทำนายราคาปิดวันเดียวกัน ณ cutoff 15:59 หรือไม่?

ตอบแยกต่อหุ้น และแยกตาม **granularity** เพราะ "ข้อมูลตลาด" มีสองความหมายที่ต่างกันจริง

- **รายวัน** ตลาดก่อนวันนี้เป็นอย่างไร — regime, overnight, บริบท
- **ระหว่างวัน** ตลาดเดินอย่างไรตั้งแต่เปิดจนถึง 15:59 ของวันนี้

target คือ gap ราว 36 นาทีที่ถูกขับด้วย order flow ช่วง ATC สมมติฐานที่แรงกว่าคือแบบ
ระหว่างวัน แต่ถ้ายัดรวมกันแล้วแพ้จะแยกไม่ออกว่าแพ้เพราะอันไหน จึงต้องเป็นคนละ rung

## 2. Economic rationale

`M1` พิสูจน์แล้วว่าประวัติของหุ้นตัวเองอย่างเดียวไม่ชนะ random walk — `B2_OLS_F0` แพ้
`B0_NO_CHANGE` ทั้งสองหุ้น ตรงกับที่ OFR Benchmark (2026) รายงานว่าการพยากรณ์ return
จาก series ตัวเองล้วนเป็นโจทย์ที่ยากมาก และเป็นเหตุผลว่าทำไมขั้นถัดไปต้องเป็น
information set ที่ดีขึ้น ไม่ใช่ model ที่ซับซ้อนขึ้น

Ghosh et al. (2026) รายงานว่า inter-stock correlation เพิ่มข้อมูลเหนือประวัติหุ้นเดี่ยวได้
ในบาง setting และ GKX (2020) จัด liquidity ไว้ในกลุ่ม predictor family ที่เด่นซ้ำ
สมมติฐานคือ ช่วง 15:59 ถึงราคาปิดถูกขับด้วย imbalance ที่กระทบทั้งกลุ่มพร้อมกัน
การเคลื่อนไหวของหุ้นอื่นก่อน cutoff จึงอาจบอกทิศของ imbalance ที่หุ้นเป้าหมายจะเจอ

## 3. Data-source contract — ผลการ audit ก่อนรัน

หลักฐานเครื่องอ่านได้: `registries/data_source_contracts.json`
รันซ้ำ: `python -m src.task3.versions5.pipeline.sources`

| Candidate | Channel | สถานะ | หลักฐาน |
|---|---|---|---|
| `DAILY_PEER_PANEL` | SETSMART 1d, 17 symbols | ✅ `ELIGIBLE` | ปฏิทินตรงกันทุกตัว, คลุม 1,119 วันครบ, ถึง 2026-09-04, warm-up 141 sessions |
| `PEER_BBL`, `PEER_KTB` | MT5 1m | ✅ `ELIGIBLE` | 1,119/1,119 ผ่านกติกา PIT ชุดเดียวกับหุ้นเป้าหมาย |
| `LIQUIDITY_*` | `tick_volume` ของฟีดเดิม | ✅ `ELIGIBLE_TICK_VOLUME_ONLY` | ไม่เป็นศูนย์เลยสักวัน |
| `MARKET_SET_INDEX_DAILY` | Yahoo `^SET.BK` | ⚠️ `YARDSTICK_ONLY_NOT_A_FEATURE` | close เป็น null 45 วัน รวมทุกวันหลัง 2026-07-17 |
| `MARKET_SET_INDEX` | iTick 30m | ❌ `NOT_TESTABLE` | เริ่ม 2025-04-28 คลุม 77/1,119 วัน ทั้งหมดอยู่ใน fold 4 |
| `PEER_SCB` / `PEER_TTB` / `PEER_TRUE` | MT5 1m | ❌ `REJECT_COVERAGE` | 72.0% / 92.6% / 53.4% |
| `SETSMART_DAILY_REFERENCE` | 1d adjusted | ❌ `REJECT_BASIS` | adjusted basis + เริ่ม 2021-09-06 |
| `MACRO`, `TEXT_EVENTS` | — | ❌ `NOT_TESTABLE_NO_SOURCE` | ไม่มี source |

### 3.1 ทำไมไม่มี index เป็น feature

index release เดียวใน repo เป็น prototype ที่เริ่ม 2025-04-28 และ iTick พิสูจน์แล้วว่า
API หมดประวัติจริง (page ถัดไปได้ `rows: 0` ทั้งที่ตั้ง lookback 2000 วัน) ส่วน Yahoo
`^SET.BK` ครอบคลุมช่วงพัฒนาได้ แต่ close เป็น null 45 วัน และหยุดให้ค่าหลัง 2026-07-17
ซึ่งกินเข้าไปในช่วง final test 40 sessions

**champion ที่สร้างบนอนุกรมที่ทำนายช่วง final test ไม่ได้ ถือว่าใช้ไม่ได้ตั้งแต่ต้น**
ดังนั้น `^SET.BK` ถูกจัดเป็น yardstick อย่างเดียว ไม่เข้าโมเดล และ market factor ถูก
สร้างจาก cross-section แทน ซึ่งเป็นวิธีมาตรฐานของ asset pricing ไม่ใช่การเลี่ยงบาลี

### 3.2 ทำไม TRUE หายไป

SETSMART ให้ TRUE ตั้งแต่ 2023-03-02 เท่านั้น ตรงกับที่ MT5 ให้ตั้งแต่ 2023-03-03 และตรงกับ
วันที่ SET ให้ TRUE ใหม่หลังควบรวม DTAC เข้าเทรด แหล่งทางการจึงยืนยันว่าเป็นหลักทรัพย์
คนละตัว การที่ Yahoo แสดงเส้นต่อเนื่องตั้งแต่ 2019 คือ Yahoo เย็บผิด ไม่ใช่หลักฐานว่ามีข้อมูล
run `task3-v5-peers-20260910` เก็บหลักฐานนี้ไว้

## 4. Frozen inputs — ห้ามเปลี่ยนตลอด M2

| แกน | ค่า | มาจาก |
|---|---|---|
| Target | `T1_GAP`, inverse `ŷ_price = L_t + ŷ` | `registries/target_manifest.json` |
| Population | 1,119 sessions, `eligible_dates_sha256 = b749fb45…` | `registries/scoring_manifest.json` |
| Folds | expanding 378 / 186 / 185 / 185 / 185, purge 0 | `registries/development_folds.json` |
| Base features | `F0_V5_MINIMAL` 8 ตัว อยู่ครบในทุก experiment | `03_PROTOCOL.md` §5 |
| Standard transforms | `X_STD_V5` และ `X_STD_DAILY` §5 | เอกสารนี้ |
| Anchors | `A0_RIDGE`, `A1_EXTRATREES` config และ seed ตามที่ freeze | `03_PROTOCOL.md` §6 |
| Metrics | pooled OOF price RMSE ต่อหุ้น + secondary §7 | `03_PROTOCOL.md` §7 |
| Gate thresholds | 2% / 3-of-4 / 5% / 1% | `03_PROTOCOL.md` §8 |
| Preprocessing | scaling fit ใน training fold เท่านั้น ไม่มี imputation/selection | `03_PROTOCOL.md` §5-6 |

**เปลี่ยนได้อย่างเดียว: information set**

## 5. Standard transforms — เหมือนกันทุก data source

เพื่อแยก "ข้อมูลใหม่" ออกจาก "feature engineering ใหม่" ทุก source ที่เพิ่มเข้ามาให้
จำนวนคอลัมน์เท่ากันเสมอ และทุกสูตรลอกรูปแบบจาก `F0_V5_MINIMAL` ตรง ๆ ไม่มีการ
ประดิษฐ์ transform ใหม่ให้ family ใด family หนึ่ง

### 5.1 `X_STD_V5` — สำหรับ source ระดับ 1 นาที

ใช้เฉพาะแท่งที่ `bar_end <= 15:59:00`, `is_complete`, `is_set_trading_window`

| คอลัมน์ | สูตร | ลอกจาก |
|---|---|---|
| `xstd_open_to_cutoff_return__S` | `L_S / O_S - 1` | F0 `open_to_cutoff_return` |
| `xstd_realized_volatility__S` | `sqrt( Σ (Δ log close_S)² )` | F0 `realized_volatility` |
| `xstd_relative_return__S` | `open_to_cutoff_return(target) - xstd_open_to_cutoff_return__S` | handoff §4 F4/F5 |

`xstd_realized_volatility` จงใจไม่ normalise เพื่อให้รูปแบบตรงกับ parent เป๊ะ
การ normalise เป็นคำถามของ `M3` ตาม `03_PROTOCOL.md` §9 limitation 1

### 5.2 `X_STD_DAILY` — สำหรับ source รายวัน

ใช้เฉพาะราคาปิดของวันก่อนหน้าเป็นต้นไป จึง point-in-time โดยโครงสร้าง

| คอลัมน์ | สูตร | ลอกจาก |
|---|---|---|
| `xstdd_previous_day_return__S` | `S_(t-1)/S_(t-2) - 1` | F0 `previous_day_return` |
| `xstdd_return_5d__S` | `S_(t-1)/S_(t-6) - 1` | F0 `return_5d` |
| `xstdd_volatility_20d__S` | SD ของ 19 log returns จาก 20 closes ก่อนหน้า | F0 `volatility_20d` |
| `xstdd_relative_previous_day_return__S` | `previous_day_return(target) - xstdd_previous_day_return__S` | handoff §4 F4/F5 |

### 5.3 Composite source

composite นิยามเป็นค่าเฉลี่ยถ่วงน้ำหนักเท่ากันของค่า transform รายตัว **ไม่ใช่**
transform ของ series ที่รวมกันก่อน ประกาศไว้เพราะสำหรับ volatility สองอย่างนี้ไม่เท่ากัน

น้ำหนักเท่ากันถูกเลือกล่วงหน้าเพราะไม่มีพารามิเตอร์ให้ fit และไม่ต้องใช้ market cap
ซึ่งเราไม่มีแบบ point-in-time การถ่วงด้วย market cap ปัจจุบันคือ look-ahead ส่วน PC1
ของ cross-section แรงกว่าแต่เป็น transform ที่ต้อง fit จึงเลื่อนไป `M3`

composite ได้คอลัมน์เพิ่มหนึ่งตัวที่ single source ไม่มี

| คอลัมน์ | สูตร | เหตุผล |
|---|---|---|
| `xstd_breadth__S` | สัดส่วนสมาชิกที่ return เป็นบวก | ค่าเฉลี่ยบอกว่าตลาดขึ้นแรงแค่ไหน breadth บอกว่าขึ้นพร้อมกันแค่ไหน — คนละสถิติ และ handoff §3 ระบุ market breadth ไว้ในชั้น `D1` |

### 5.4 Leave-one-out

ทุก composite ต้องตัดหุ้นเป้าหมายออกจากสมาชิก มิฉะนั้น `relative_return` จะกลายเป็น
ค่าที่ผูกกับตัวเอง เพราะ return ของหุ้นเป้าหมายอยู่ใน `F0` อยู่แล้ว

### 5.5 Liquidity channel

ไม่ใช่ price series จึงมีชุดของตัวเอง 2 คอลัมน์ ไม่มีประวัติข้ามวัน

| คอลัมน์ | สูตร |
|---|---|
| `liq_tick_volume_log` | `log1p( Σ tick_volume ของแท่งก่อน cutoff )` |
| `liq_tick_volume_late_share` | `Σ tick_volume ช่วงบ่าย ÷ Σ tick_volume ก่อน cutoff` |

relative volume ที่ normalise ด้วยประวัติ 20 วันเลื่อนไปเป็นคำถามของ `M3` family `F3`

## 6. Ladder ที่จะรัน — ประกาศครบก่อนรัน

| ID | เปลี่ยนอะไร | สมาชิก KBANK | สมาชิก ADVANC | +cols | พร้อม |
|---|---|---|---|---:|---|
| `EXP_M2_D0_PARENT` | reference ไม่เปลี่ยนอะไร | — | — | 0 | ✅ |
| `EXP_M2_D1D_MKT_DAILY` | market factor รายวัน | 16 ตัวที่เหลือ | 16 ตัวที่เหลือ | +5 | ✅ |
| `EXP_M2_D2D_SECTOR_DAILY` | peer กลุ่มเดียวกัน รายวัน | BBL KTB KKP TISCO BAY | JAS THCOM | +5 | ✅ |
| `EXP_M2_D1I_MKT_INTRADAY` | market factor ระหว่างวัน | ตะกร้า 1m ที่ `ELIGIBLE` | เหมือนกัน | +4 | ⏳ รอ 1m |
| `EXP_M2_D2I_SECTOR_INTRADAY` | peer กลุ่มเดียวกัน ระหว่างวัน | BBL KTB (+ที่มาเพิ่ม) | ยังไม่มี | +4 | ⏳ บางส่วน |
| `EXP_M2_D3_LIQ` | ช่อง tick volume | ตัวเอง | ตัวเอง | +2 | ✅ |

- Parent ของแต่ละ challenger คือ **champion ปัจจุบัน** ไม่ใช่ตัวก่อนหน้าใน ladder
  ถ้า `D1D` ถูก `REJECT` แล้ว parent ของ `D2D` ยังเป็น `D0_PARENT`
- ลำดับรัน `D1D → D2D → D3_LIQ → D1I → D2I` ประกาศไว้แล้ว **ห้ามสลับหลังเห็นผล**
  สามตัวแรกไม่ต้องรอข้อมูลใหม่ สองตัวหลังรอ 1m เพิ่ม
- Budget ที่ประกาศ: **6 experiment ID, 2 anchors, 4 folds, 2 symbols เท่านั้น**
  ไม่มี interaction grid ใน M2 — PARK list ส่งต่อไป `M6`
- ถ้า 1m ที่ส่งมาใหม่ผ่าน `ELIGIBLE` สมาชิกของ `D1I`/`D2I` เปลี่ยนได้ **ก่อนรันเท่านั้น**
  และต้องบันทึกรายชื่อจริงลง run manifest

### 6.1 ADVANC — สิ่งที่ตอบได้และตอบไม่ได้

`D2D` ของ ADVANC มีแค่ JAS และ THCOM ซึ่งเป็นหุ้นเล็กและ tick หยาบเมื่อเทียบกับราคา
(JAS 0.85-4.14 บาท) ผลของ rung นี้จึงตีความได้แค่ "ICT สองตัวนี้ช่วยหรือไม่"
ห้ามเขียนว่า "sector information ไม่ช่วย ADVANC"

`D2I` ของ ADVANC ยังไม่มีสมาชิกเลย ปิดด้วย `DATA_UNAVAILABLE` เป็น terminal record
ไม่ใช่หลักฐานว่า sector information ไม่มีค่า

### 6.2 KBANK — รายชื่อทับกันระหว่าง rung

สมาชิกของ `D1D` มีธนาคารรวมอยู่ด้วย และ `D2D` เป็นธนาคารล้วน ผลของ `D2D` จึงตอบว่า
"การแยกกลุ่มออกจากตะกร้ารวมเพิ่มอะไรไหม" ไม่ใช่ "ข้อมูลใหม่" ต้องตีความอย่างนั้นในรายงาน

## 7. Pass / park / reject criteria — ประกาศก่อนเห็นผล

ใช้ threshold ชุดเดิมที่ freeze ไว้ใน `03_PROTOCOL.md` §8 ทั้งหมด **ไม่ตั้งเลขใหม่**
เปลี่ยนแค่ว่า comparator คือ champion ปัจจุบันแทน `T1_GAP` เหตุผลคือการตั้ง threshold
ที่ผ่อนกว่าเดิมสำหรับ milestone ถัดไปคือการเลื่อนเกณฑ์ให้ผ่าน ซึ่ง handoff §9 ห้ามไว้

**Gate A — incremental information** ต่อหุ้น เทียบ parent บนแถวเดียวกัน

1. pooled price RMSE ดีขึ้น `>= 2%` ใน **ทั้งสอง** anchor
2. ชนะ parent `>= 3` จาก 4 fold ใน **แต่ละ** anchor
3. ไม่มี fold ไหนแย่กว่า parent เกิน `5%` ใน anchor ใด
4. pooled MAE ไม่แย่ลงเกิน `1%` ใน anchor ใด

**Gate B — naive gate** pooled price RMSE ชนะ `B0_NO_CHANGE` อย่างน้อยหนึ่ง anchor

**Gate C — integrity** hard gate §8 ของเอกสารนี้ผ่านครบ

| Gate A | Gate B | Decision | ความหมาย |
|---|---|---|---|
| ผ่าน | ผ่าน | `PROMOTE` | เป็น champion ใหม่ |
| ผ่าน | ไม่ผ่าน | `PARK` | ข้อมูลมี incremental signal จริง แต่ anchor ยังแปลงเป็นชัยชนะเหนือ random walk ไม่ได้ ส่งต่อ `M4` |
| ไม่ผ่าน | ผ่าน | `PARK` | ชนะ naive แต่ไม่ต่างจาก parent อย่างมีนัย ส่งต่อ `M6` |
| ไม่ผ่าน | ไม่ผ่าน | `REJECT` | ไม่มีหลักฐานว่า family นี้เพิ่มข้อมูล |

Gate C ไม่ผ่าน = `technical failure` ต้องแก้ defect **ไม่ใช่** `REJECT`

`DATA_UNAVAILABLE` / `NOT_TESTABLE` เป็น terminal record คนละชนิดกับ `REJECT`

**Supporting diagnostics ที่บันทึกแต่ไม่ใช้ตัดสิน** paired block bootstrap 90% CI ของผลต่าง
RMSE และ Diebold-Mariano ตาม `03_PROTOCOL.md` §7 ที่ระบุว่าสองอย่างนี้ override primary gate ไม่ได้

## 8. Hard gates ของ M2

| Gate | ตรวจอะไร |
|---|---|
| `M2_POPULATION_INVARIANT` | re-derived `eligible_dates_sha256` ตรง manifest, feature matrix ของทุก challenger ไม่มี NaN บน 1,119 วันพอดี, scored rows = 741 ทุก cell |
| `M2_PEER_PIT` | ทุกแท่ง peer ที่ใช้มี `bar_end <= 15:59:00` และการรบกวนแท่ง peer หลัง cutoff ต้องไม่เปลี่ยน feature matrix แม้แต่บิตเดียว |
| `M2_DAILY_PIT` | feature รายวันทุกตัวใช้เฉพาะ `t-1` ย้อนหลัง การรบกวนราคาปิดวัน `t` ของ source ต้องไม่เปลี่ยน feature matrix |
| `M2_NO_PEER_LABEL` | ไม่มีการอ่านราคาปิดของ peer เป็น label หรือใช้ `adjusted_close` ที่จุดใดเลย |
| `M2_SEALED_ISOLATION` | ทุก source มาจาก `development/` partition เท่านั้น loader ปฏิเสธ path ที่มีส่วน `sealed` |
| `M2_PARENT_REPRODUCES_PHASE0` | `EXP_M2_D0_PARENT` ให้ค่า anchor บน `T1_GAP` ตรงกับ run `phase0-target-screen-20260910T0300` ภายใน 1e-12 (KBANK 0.5020 / 0.5110, ADVANC 1.0486 / 1.0494) |
| `M2_DETERMINISM` | รันซ้ำจาก config เดิมได้ผล byte-identical |
| `M2_SOURCE_CONTRACT` | ทุก source ที่ใช้มี verdict `ELIGIBLE*` ใน `data_source_contracts.json` และ sha256 ตรง |
| `M2_FINAL_TEST_COMPUTABLE` | ทุก source ที่ challenger ใช้ ต้องมีข้อมูลครบถึง `2026-09-04` มิฉะนั้น champion จะทำนายช่วง final test ไม่ได้ |

`M2_FINAL_TEST_COMPUTABLE` คือ gate ที่ทำให้ `^SET.BK` เป็น feature ไม่ได้ และเป็นเหตุผล
ว่าทำไมต้องตรวจก่อนรัน ไม่ใช่ไปเจอตอน `M7`

## 9. Construct validity ของ market factor — บันทึกแต่ไม่ใช้ตัดสิน

`D1D` และ `D1I` เป็น factor ที่เราสร้างเอง ไม่ใช่ SET index จึงต้องรายงานว่ามันแทน index
ได้แค่ไหน มิฉะนั้นเวลาผลออกมา `REJECT` จะแยกไม่ออกระหว่าง "ตลาดไม่ช่วยจริง" กับ
"factor ที่สร้างไม่ได้เป็นตัวแทนตลาด" ซึ่งเป็นคนละข้อสรุปสิ้นเชิง

- วัด correlation ระหว่าง factor กับ `^SET.BK` บนวันที่ index มีค่า ในช่วง development เท่านั้น
- รายงานทั้งค่ารวมและแยกรายปี เพื่อดูว่าเสถียรไม่ใช่มาจาก regime เดียว
- ตัวเลขนี้ **ไม่ใช่ gate** และห้ามใช้เลือกสมาชิกตะกร้า สมาชิกถูกประกาศไว้ก่อนแล้วใน §6
- `studies/market_proxy_tracking.py` วัดด้วย daily close-to-close ไว้เป็นเครื่องมือกำหนด
  ขนาดตะกร้า ตัวเลขที่ลงรายงานต้องวัดบนฐานเดียวกับ feature จริง

**ห้ามเรียก factor นี้ว่า SET หรือ market index** ชื่อที่ใช้คือ `MKT_PROXY_EW` และทุกครั้ง
ที่สรุปผลต้องบอกจำนวนสมาชิกและ correlation ที่วัดได้

## 10. Deliverables

```text
registries/data_source_contracts.json            ✅ สร้างแล้ว
data/final_data/task3-v5-market-daily/           ✅ panel + manifest + index yardstick
data/final_data/task3-v5-daily-snapshot/         ✅ development / sealed แยกกันแล้ว
pipeline/sources.py                              ✅ audit + discovery
pipeline/market_data.py                          ✅ daily ingestion + seam gate
studies/market_proxy_tracking.py                 ✅ basket sizing evidence
data/final_data/task3-v5-peer-snapshot/          ⏳ 1m ของตะกร้า รอไฟล์เพิ่ม
configs/phase2.yaml                              ⏳ information set ทั้งหก
pipeline/phase2.py                               ⏳ runner
artifacts/task3/v5/phase2/<run-id>/
├── predictions.parquet    symbol × experiment × anchor × fold × date
├── metrics.json           aggregate + per-fold, primary + secondary
├── comparisons.json       ผลต่อ Gate A / B ต่อ challenger ต่อหุ้น
├── construct_validity.json  correlation ของ factor กับ ^SET.BK
├── coverage.json          expected vs produced, non-finite, fallbacks
├── verification.json      hard gates §8
└── run_manifest.json      digests, sources, สมาชิกตะกร้าจริง, status
registries/accepted_information_set.json         frozen information set ส่งต่อ M3
```

**ห้ามแก้** `features.py`, `models.py`, `folds.py`, `evaluation.py`, `dataquality.py`,
`dayfacts.py`, `snapshot.py`, `phase0.py`, `phase1.py` — `code_digests()` เก็บ digest
รายไฟล์เพื่อให้การเพิ่ม runner ของ phase ใหม่ไม่ทำลาย provenance ของ run เดิม

## 11. Failure handling

- Gate C ไม่ผ่าน → runner `raise` และบันทึก `status: FAIL` พร้อมชื่อ gate
- prediction หายหรือไม่ finite → technical failure ทันที ห้าม fallback ห้ามลบแถว
- source ละเมิด timestamp หรือคุณภาพระหว่างรัน → `REJECT` ที่ระดับ data contract
  และหยุด challenger นั้น ห้ามเติมข้อมูลย้อนหลัง
- run ที่ `PARK`, `REJECT` หรือ `FAIL` ต้องเก็บครบ ห้ามลบ ห้ามเขียนทับ (`02_MILESTONES.md` §2.2)
