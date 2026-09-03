---
version: task3-v3
author: Codex (drafted with Big)
owner: Big
data_source_owner: MetaTrader
last_updated: 2026-09-01
status: READY TO FREEZE — คำถามในข้อ 9 ปิดครบทั้ง 8 ข้อ; freeze target 2026-09-12
data_contract_version: "master-data-10m-v3 (project-approved 2026-08-31) + master-prices-v1-1 (daily label contract)"
---

# Task 3 v3 — Prediction Specification

เอกสารนี้เป็น prediction contract ของ `task3-v3` ต้องตรวจซ้ำหาก data contract หรือความหมาย
ของ label เปลี่ยน · feature มาจาก [master-data-10m-v3](../../../data/final_data/master-data-10m-v3/README.md)
· target label มาจาก daily `master-prices-v1-1` โดยรักษา `source` ไว้เพื่อแยก SETSMART
official label (2021+) ออกจาก Yahoo historical proxy (ก่อน 2021)

สถานะ: review ปิดครบ · คำถามอาจารย์ปิดครบ (ข้อ 9) · backlog ปิดครบ (ข้อ 10)
ประวัติการแก้ไขรายข้อดูได้จาก git log (revision 2026-08-31 quantitative review และ
revision 2026-09-01 ที่ปิด blocker + backlog + คำถามทั้งหมด)

## 1. Scope

ทำนาย **official SET closing price ของวันทำการเดียวกัน ส่งก่อน 16:00 น.** สำหรับ `KBANK`
และ `ADVANC` โดยสร้าง **คนละโมเดลต่อ symbol** โมเดลเรียน closing-gap จากราคาล่าสุดที่ใช้ได้
ก่อน cutoff แล้วแปลงกลับเป็นราคาที่ส่งจริง

ความถี่ = 1 ค่าต่อหุ้นต่อวันทำการ · ผลลัพธ์/การเลือกโมเดล/metric แยกตาม symbol ไม่ pool
ข้ามกัน · ใช้เวลาไทย (`Asia/Bangkok`)

**In scope:** price/OHLC-derived features, intraday 10m features ที่ปิดสมบูรณ์ก่อน cutoff,
calendar/session info ที่ทราบก่อน cutoff, การประเมินแยกตาม symbol

**Out of scope:** volume, intraday price path, order book, execution price, transaction
cost/slippage · `volume`/`tick_volume` ไม่อยู่ใน core feature set ใช้ได้เฉพาะ
pre-registered ablation หลังผ่าน scale/regime validation

## 2. Trading day timeline

```text
09:30 ── Pre-open I / auction ── T1 (สุ่ม 09:55–10:00) ── รอบเช้า AOM ── 12:30
12:30 ──────────────────── พักกลางวัน ──────────────────────────────── 13:30
13:30 ── Pre-open II / auction ─ T2 (สุ่ม 13:55–14:00) ─ รอบบ่าย AOM ── 16:30
15:59 ** CUTOFF: freeze information set; ห้ามใช้ข้อมูลใหม่หลังเวลานี้ **
16:30 ── pre-close (รับคำสั่ง ยังไม่จับคู่) ── T3 (สุ่ม 16:35–16:40) ▲ official SET close
16:40 ── สิ้นสุดช่วงปิดสุ่ม / 17:00 สิ้นสุด off-hour reporting
```

### 2.1 ช่วงบอด (blind window) = 45–50 นาที ไม่ใช่ 36–41 นาที

นาฬิกาสองเรือนต้องแยกจากกัน:

- **cutoff ของการตัดสินใจ** = `15:59:00` ในวันปกติ (นิยาม dynamic อยู่ในข้อ 3)
- **ขอบของข้อมูลจริง** = `15:50:00` เพราะแท่ง 10m ถัดไปคือแท่ง label `15:50` ซึ่งมี
  `bar_end = 16:00:00` > cutoff จึงใช้ไม่ได้

ระยะจาก $L_{s,t}$ ถึง official close จึงเป็น `15:50` → `16:35–16:40` = **45–50 นาที**
นี่คือ variance ที่โมเดลต้องพยากรณ์จริง และเป็นเหตุผลเชิงโครงสร้างที่ RMSE ลงต่ำกว่าระดับ
ในข้อ 5 ไม่ได้ ช่วง auction หลัง cutoff คือความไม่แน่นอนที่ต้องรับมือ ไม่ใช่ข้อมูลที่ใช้ได้

ขนาดของสิ่งที่ intraday ให้ (RMSE ของ baseline ที่ดีที่สุดในแต่ละ horizon, ยุค SETSMART 2021+):

| horizon | จุดตั้งต้น | KBANK | ADVANC |
|---|---|---:|---:|
| 45–50 นาที (v3 ตามที่อนุมัติ) | $L_{s,t}$ = close แท่ง `15:40` | **0.604 ฿** | **1.122 ฿** |
| ~24 ชั่วโมง (ถ้าห้ามใช้ intraday) | $P_{s,t-1}$ | 2.095 ฿ | 3.358 ฿ |
| | | ยากขึ้น 3.5× | ยากขึ้น 3.0× |

ผลข้างเคียงที่ต้องบันทึก: v3 จ่ายข้อมูล 10 นาทีสุดท้ายไปแลกกับ buffer การส่ง 1 นาที
หากภายหลังมี MT5 5m/1m ที่ผ่าน point-in-time contract เดียวกัน ควรพิจารณากู้ช่วง
`15:50–15:55` กลับเป็น pre-registered ablation (ลด blind window ราว 10%)

### 2.2 Structural break ของตารางเวลาซื้อขาย 2024-03-25

timeline ข้างบนถูกต้องเฉพาะ regime ปัจจุบัน ข้อมูลใน `master-data-10m-v3` แสดง break ที่
`2024-03-25`:

| | ก่อน 2024-03-25 | ตั้งแต่ 2024-03-25 |
|---|---|---|
| จำนวนวัน (KBANK) | 1,694 (74%) | 586 (26%) |
| แท่ง 10m ต่อวัน (เฉลี่ย) | 29.9 | 33.0 |
| แท่งบ่ายแรก | `14:20` (เปิดบ่าย 14:30) | `13:50` (เปิดบ่าย 14:00) |

ข้อบังคับ:

1. ทุก sample ต้องมี flag `session_schedule_v` (`A` = ก่อน 2024-03-25, `B` = ตั้งแต่นั้น)
   ใน experiment metadata และรายงานเป็น stability slice บังคับ
2. feature ที่นับ "ทั้งวัน" (`range_intraday`, `realizedVolatility_intraday`, `r_open→L`)
   ถูกคำนวณบนหน้าต่างยาวไม่เท่ากันคนละฝั่งของเส้นแบ่ง จึงต้อง normalize ด้วยจำนวนแท่งที่ใช้
   จริง หรือกำหนดหน้าต่างเป็นนาทีคงที่นับถอยหลังจาก $L_{s,t}$ **ห้ามใช้ "ตั้งแต่เปิดตลาด" แบบดิบ**
3. validation และ blind window อยู่ใน regime B ทั้งหมด แต่ training set ของทั้ง Model A
   และ B ครอบคลุมทั้งสอง regime ในสัดส่วนต่างกัน (A ≈ 74/26, B ≈ 57/43) — session regime
   จึงเป็น *ตัวแปรกวน* ของการเปรียบเทียบ A/B ต้องรายงาน slice ประกอบเสมอ (ข้อ 4.2)

## 3. Information set $F_t$

cutoff ของวันทำการ $t$ นิยามแบบ dynamic (ข้อ 3.1):

$$
c_t=\min\Bigl(15{:}59{:}00,\;\operatorname{session\_close}(t)-10\text{ นาที}\Bigr)
$$

วันปกติ $\operatorname{session\_close}=16{:}30$ → $c_t=15{:}59{:}00$; กิ่ง $-10$ นาที
binding ก็ต่อเมื่อ session จบก่อน `16:09`

ให้ `available(x, c_t)` = ข้อมูลที่ส่งมาถึงและมีความหมายสมบูรณ์ ณ cutoff:

$$
F_t = \{x_{s,\tau}: s \in S,\; \operatorname{bar\_end}(x_{s,\tau}) \le c_t,\;
\operatorname{available}(x_{s,\tau},c_t)\}\;\cup\;A_t
$$

โดย $S$ = แหล่งข้อมูลที่อนุมัติ และ $A_t$ = calendar/session/event metadata ที่เผยแพร่ก่อน cutoff

**ห้ามใช้ bar ที่ยังไม่ปิด ณ cutoff; 10m ต้องมี `bar_end <= c_t` เท่านั้น** ห้ามตัดสิน
availability จาก `timestamp` อย่างเดียว เพราะเป็นเวลาเปิดแท่ง ไม่ใช่เวลาที่ทั้งแท่งพร้อมใช้

| แหล่งข้อมูล | มีถึงเมื่อไร ณ cutoff | ใช้ได้ไหม | หมายเหตุ |
|---|---|---|---|
| `master-data-10m-v3` OHLC | bar ที่ `bar_end <= c_t` | ได้ | เฉพาะ bar ที่ปิดสมบูรณ์; MT5-derived ไม่ใช่ official SET feed |
| `master-data-10m-v3` volume/tick volume | เช่นเดียวกับ OHLC | ไม่ใช้ใน core | broker-reported + scale/regime caveat; เฉพาะ pre-registered ablation |
| ราคาปิดย้อนหลังวันก่อนหน้า | ถึงวัน `t-1` | ได้ | ใช้สร้าง lag/return และ weak baseline $P_{s,t-1}$ |
| daily `master-prices-v1-1` | target วัน `t` ยังไม่พร้อม | label ภายหลังเท่านั้น | ห้ามนำ daily close ของวัน `t` มาเป็น feature |
| SET calendar/session | ที่ประกาศก่อน cutoff | ได้ | ต้องแยกวันหยุด, half-day, session ผิดปกติ |
| XD/XR/corporate action | เฉพาะ event ที่ทราบก่อน cutoff | ได้เป็น flag | ถ้ายังไม่ verified ให้ `UNKNOWN` ห้ามเดา |
| `retrieved_at` / manifest / build timestamp | เวลา build dataset | **ไม่ได้** | เป็น provenance ไม่ใช่หลักฐานความพร้อมใช้ในอดีต |

`timestamp` เป็น **bar-open** และ `bar_end = timestamp + 10 นาที` ดังนั้น bar `15:50` มี
`bar_end = 16:00` → **ห้ามใช้** แม้ row จะอยู่ในไฟล์ ส่วน bar `15:40` (`bar_end = 15:50`)
ใช้ได้หากผ่าน completeness gate (grid ของไฟล์คือ `HH:00/10/20/30/40/50` เท่านั้น)

> **⚠️ แท่ง `16:30` คือเฉลย ไม่ใช่ feature**
>
> ตรวจเมื่อ 2026-08-31: close ของแท่ง label `16:30` (คลุม ATC random close `16:35–16:40`)
> **เท่ากับ official daily close ของ `master-prices-v1-1` เป๊ะ 100.0%** ทั้งสอง symbol
> ตลอดยุค SETSMART (n = 1,363/symbol) และ 99.9% ในยุค Yahoo
>
> แปลว่า target ของวัน $t$ reproduce ได้จากไฟล์ feature เอง และอยู่ห่างจากแถวของ $L_{s,t}$
> เพียง 5 แถว กฎ `bar_end <= c_t` จึงเป็นกำแพงกันเฉลยหลุดเพียงชั้นเดียวที่มี อุบัติเหตุ
> ที่จะให้ RMSE ≈ 0:
>
> - `df.groupby('trade_date').last()`
> - `df[df.timestamp <= '16:00']` (กรองด้วย bar-open แทน `bar_end`)
> - `rolling` / `shift` ใด ๆ ที่ทำก่อนกรองด้วย `bar_end`
>
> ต้องผ่าน leakage gates ข้อ 7.1 ก่อนรายงานผลใด ๆ

ราคาฐานล่าสุดของ symbol $s$ ในวัน $t$:

$$
\tau^*_{s,t}=\arg\max_{\tau}
\left\{\tau:\operatorname{bar\_end}(x_{s,\tau})\le c_t,\;
\operatorname{available}(x_{s,\tau},c_t)\right\},
\qquad L_{s,t}=close(x_{s,\tau^*_{s,t}})
$$

วันปกติ `timestamp(τ*) = 15:40`, `bar_end(τ*) = 15:50` จึงต้องเรียกว่า **close ของแท่ง
label 15:40 ซึ่งปิดเวลา 15:50** ไม่ใช่ราคา ณ 15:40 · ถ้าแท่งนี้หายให้เลือกแท่งล่าสุดที่ผ่าน
เงื่อนไขแบบ dynamic **ห้าม hard-code label เวลาเดียวสำหรับทุกวัน**

สำหรับ backtest: `is_complete`/`retrieved_at` ยืนยันความสมบูรณ์ ณ เวลา build แต่ไม่ใช่
หลักฐานเวลาที่ bar มาถึงจริง v3 จึงใช้ `bar_end` เป็น event-time availability proxy และ
ต้องบันทึก caveat นี้ · live run ต้องตรวจ arrival time จริงเพิ่ม

### 3.1 Short session: cutoff จาก schedule ไม่ใช่จาก bar

> **แก้ไข `2026-09-02` (leak remediation).** ฉบับก่อนหน้านิยาม
> $c_t=\min(15{:}59,\ \operatorname{session\_close}(t)-10\text{ นาที})$ โดย
> $\operatorname{session\_close}(t)=\max(\operatorname{bar\_end})$ ของวันนั้น
> ผลคือ **cutoff ของวันหนึ่งขึ้นกับ bar ที่จบหลัง cutoff นั้นเอง** — ค่าที่ไม่มีใคร
> คำนวณได้ ณ เวลา $c_t$ จริง หัวข้อนี้เปลี่ยนกฎเป็น schedule-driven ทั้งหมด
> ดูข้อ 3.6 (E4), 4.2 และ changelog ข้อ 1.8

**ปัญหาที่แก้:** ถ้า session จบเร็ว (เช่น 12:30) official close จะประกาศราว 12:35–12:40 ซึ่ง
**อยู่ก่อน** cutoff คงที่ `15:59` — กฎ `bar_end <= c_t` จะไม่ห้ามอะไรเลย และการ "ทำนาย"
กลายเป็นการอ่านเฉลย

**นิยาม $c_t$ (point-in-time):**

$$
c_t=\min\bigl(15{:}59{:}00,\ \operatorname{scheduled\_close}(t)-10\text{ นาที}\bigr)
$$

โดย $\operatorname{scheduled\_close}(t)$ อ่านจาก **session-schedule registry**
(`src/task3/versions3/registries/session_schedule_registry.json`) ซึ่งมีเฉพาะเวลาปิด
ที่ประกาศล่วงหน้า ทั้งสองพจน์เป็นฟังก์ชันของ `trade_date` กับ artifact ที่ pin ไว้
จึงคำนวณได้ **ก่อนวันนั้นจะเริ่มเทรด**

**⚠️ ข้อจำกัดที่ยังอยู่:** `official_calendar/` มีเฉพาะวันหยุดเต็มวัน
(`set_holidays_2022_2026.csv`) ยังไม่มีตารางเวลา session รายวันแบบ point-in-time
registry จึงมี `special_sessions: []` และ `special_sessions_status:
NO_POINT_IN_TIME_SOURCE` ผลคือ regime A/B ปิด `16:30` ทั้งคู่ และ $c_t=15{:}59$ ทุกวัน
หากภายหลังมี SET session calendar ที่ผ่าน point-in-time contract ให้เพิ่มเข้า
`special_sessions` — เป็น cross-team change เพราะมันย้าย $c_t$

**วันที่ปิดเร็วโดยไม่มี schedule → fail closed:** $\operatorname{observed\_session\_close}(t)$
ยังคำนวณจาก bar แต่ใช้ได้อย่างเดียวคือ **ตัดทั้งวันทิ้ง** ห้ามย้าย $c_t$ เพราะเมื่อ
cutoff ไม่ขยับ แท่งสุดท้ายที่รอด A1 ของวันที่ปิดเร็ว **คือแท่งสุดท้ายของ session** =
ราคาปิดในชื่ออื่น วันแบบนี้จึงถูกตัดด้วย E4 (ข้อ 3.6) และตกไป fallback ชั้น 3 (ข้อ 4.5)

| ประเภท | ตัวอย่าง | cutoff | flag |
|---|---|---|---|
| วันปกติ | ส่วนใหญ่ | `15:59:00` | — |
| ปิดเร็วและ **ประกาศล่วงหน้า** | ยังไม่มีในชุดข้อมูลนี้ | `scheduled_close − 10 นาที` | `SHORT_SESSION` |
| ปิดเร็ว **ไม่มี schedule** | `2021-03-31` (จบ 15:40), `2025-03-28` (จบ 14:10) | `15:59:00` (ไม่ขยับ) | `SHORT_SESSION_UNSCHEDULED` → **E4** |
| แท่งขาดกลาง session แต่ปิดปกติ | `2021-05-14`, `2022-04-18` | `15:59:00` | `DATA_INCOMPLETE` |

แถวที่สี่สำคัญ: **จำนวนแท่งน้อยไม่ได้แปลว่า session สั้น** — มี 15 วันที่แท่ง ≤ 28 แต่มีเพียง
2 วันที่ session จบเร็วจริง กฎนี้ต้อง key จาก observed close ไม่ใช่จำนวนแท่ง

**ทำไม fail closed ไม่ใช่การเลือกที่แรงเกินไป:** `2021-03-31` จบ 15:40 → lag = 1 แท่ง
ซึ่ง **อยู่ในเพดาน 6 แท่ง** ของข้อ 4.4 ถ้าไม่มีกิ่ง fail-closed วันนั้นจะผ่านทุก gate
ขณะที่ forecast origin ถืออยู่คือราคาปิด · การซ่อนข้อมูลมีทิศทางเดียว: ปิดบัง bar
หลัง cutoff ทำให้ observed close ต่ำลงได้เท่านั้น จึงเปลี่ยนแถว model เป็น E4 ได้
แต่เปลี่ยนกลับไม่ได้ (ทดสอบใน `tests/test_task3_v3_seal.py`)

**ผลข้างเคียงที่ต้องรายงาน:** วัน `SHORT_SESSION_UNSCHEDULED` ไม่อยู่ใน model population
อีกต่อไป (prevalence = 2/2,280 = 0.09% ต่อ symbol · S1 eligible 1,123 → **1,121**)
ต้องรายงานเป็น slice แยกพร้อมจำนวนวันเสมอ และต้องระบุว่าเป็น **exclusion** ไม่ใช่
observation ที่ยังให้คะแนน · หากอนาคตมี `SHORT_SESSION` ที่ประกาศล่วงหน้าจริง
วันนั้นจะกลับเข้า main population พร้อมช่วงบอด 15–20 นาที ซึ่งทำให้ RMSE ดูดีเกินจริง
อย่างเป็นระบบ — ต้องรายงานแยกเช่นเดิม

## 4. Target definition

ให้ $P_{s,t}$ = daily closing price แบบ raw/unadjusted จาก `master-prices-v1-1` โดย label
มีสองระดับ:

- **Gold label:** `source = setsmart_eod` ตั้งแต่ `2021-01-01` — official SET label สำหรับ
  training/validation/test ตามที่ protocol อนุญาต
- **Silver label:** `source = yahoo_chart` ก่อนปี 2021 — historical proxy ใช้เพิ่ม training
  history ได้ แต่ห้ามใช้เป็น official validation/test evidence

ทุก sample ต้องเก็บ `label_source` ใน experiment metadata แต่ **ห้ามใช้เป็น predictive
feature โดยไม่มีเงื่อนไข** ทั้งของวัน $t$ และวันก่อนหน้า — มันเป็น provenance ของคำตอบ และ
เปลี่ยนค่าครั้งเดียวที่ `2021-01-04` จึงเทียบเท่า dummy "ก่อน/หลัง 2021" ซึ่งใน time-ordered
split คือ indicator ว่าแถวอยู่ train หรือ validation · ข้อห้ามครอบคลุม lag, rolling
statistic และ interaction ทุกรูปแบบ

โมเดลทำนาย closing gap เชิงเลขคณิตจาก $L_{s,t}$ แล้วแปลงกลับเป็นราคา:

$$
y_{s,t}=P_{s,t}-L_{s,t},
\qquad
\widehat{P}_{s,t}^{raw}=L_{s,t}+\widehat y_{s,t},
\qquad
\widehat{P}_{s,t}=\operatorname{round}_{2}\!\left(\widehat{P}_{s,t}^{raw}\right)
$$

ราคาที่ส่งคือ raw ปัด 2 ทศนิยม **ไม่ snap ลง tick grid** (ข้อ 5.1) ค่า $\widehat P^{snap}_{s,t}$
ยังต้องคำนวณเก็บไว้เป็น diagnostic

เหตุผลที่ใช้ closing-gap แทน price level หรือ return จากราคาปิดวันก่อน: ณ cutoff โมเดลเห็น
การเคลื่อนไหวส่วนใหญ่ของวัน $t$ แล้ว $L_{s,t}$ จึงเป็น forecast origin ที่ตรงกับ horizon จริง
และป้องกันไม่ให้โมเดลดูดีเพียงเพราะตามระดับราคาปัจจุบันได้ · การใช้ raw/unadjusted ทั้งสองฝั่ง
ทำให้ target, baseline และราคาที่ส่งมี price basis เดียวกัน · $P_{s,t-1}$ ยังใช้เป็น
historical feature และ weak baseline ได้ แต่ไม่ใช่ฐานหลักในการแปลงกลับ

**XD/XR ไม่ปนเปื้อน target — มันปนเปื้อน feature:** ในวัน XD ทั้ง $L_{s,t}$ และ $P_{s,t}$
ต่างเป็นราคา ex-dividend เหมือนกัน $y_{s,t}$ จึงไม่รับ dividend jump ข้ามคืน สิ่งที่ปนเปื้อนคือ feature ข้ามคืน
โดยเฉพาะ $r_{prevclose\rightarrow open}$ ซึ่งมี jump เทียมขนาด $-\text{div}/P$ ทุกวัน XD
(เพราะ $P_{s,t-1}$ เป็น cum-dividend ส่วนราคาเปิดวัน $t$ เป็น ex-dividend)

1. feature ข้ามคืนทุกตัวต้องปรับด้วยเงินปันผล/สิทธิ์ที่ทราบก่อน cutoff หรือใส่
   `dividend_amount` เป็น feature คู่กัน · หาก verify ปฏิทิน corporate action ไม่ได้ ให้ตั้ง
   `XD_UNKNOWN` และ **ห้ามใช้ overnight feature ในวันนั้น** (fail closed)
2. การรายงาน XD/XR slice ยังต้องทำ แต่เป็น diagnostic ของ feature ไม่ใช่หลักฐานว่า target ผิด
3. คำถาม adjusted vs unadjusted (ข้อ 9) จึงสำคัญต่อ **feature history** เป็นหลัก ไม่ใช่ต่อ target

### 4.1 Loss function ต้องตรงกับ metric

`RMSE_raw` วัด squared error บนราคา (บาท) จึงบังคับให้ทุก model และ baseline เรียน target
$y_{s,t}=P_{s,t}-L_{s,t}$ ด้วย unweighted squared loss บน training population ของหน่วย fit:

$$
\mathcal L_{s,b}
=\frac{1}{\lvert T_{s,b}\rvert}
\sum_{t\in T_{s,b}}\left(y_{s,t}-\widehat y_{s,t}\right)^2
$$

ห้ามใช้ log-gap target, $L^2$ sample weighting หรือ target parameterization อื่นใน v3 ·
$g_{s,t}=\ln(P_{s,t}/L_{s,t})$ ใช้ได้เฉพาะ historical feature/diagnostic ที่ผ่าน cutoff และ
leakage contract ไม่ใช่ค่าที่ model พยากรณ์ · executable target/precision contract อยู่ที่
[Protocol ข้อ 4.6](03_protocol_task3_v3.md#46-target-and-numeric-precision)

### 4.2 Training-history candidates

สร้าง candidate แยกต่อ symbol ด้วย feature pipeline และ model budget เดียวกัน:

- **Model A — Full-history primary:** MT5 10m feature เต็มช่วงที่ซ้อนทับกับ
  `master-prices-v1-1`; Silver label ก่อน 2021 + Gold label ตั้งแต่ 2021
- **Model B — Official-only mandatory control:** เฉพาะช่วงที่มี Gold SETSMART label

**สมมติฐานที่ทดสอบจริง:** การเปรียบเทียบนี้ **ไม่ใช่การทดสอบคุณภาพ label** — G4 (ข้อ 7.1)
แสดงว่า Yahoo, SETSMART และ MT5 อยู่บน price basis เดียวกัน (ข้อควรระวัง: label สอง source
**ไม่มีวันซ้อนทับกันเลย** — Yahoo `2016-08-25 → 2020-12-30`, SETSMART
`2021-01-04 → 2026-08-25` — ข้อสรุปเรื่อง basis จึงเป็นการอนุมานผ่าน MT5 เป็นตัวเชื่อม)

Model A ต่างจาก Model B พร้อมกัน **สามทาง** และแยกออกจากกันไม่ได้:

| | Model A (full history) | Model B (official only) |
|---|---|---|
| label source | Yahoo + SETSMART | SETSMART |
| สัดส่วน session regime A/B (ข้อ 2.2) | ~74% / 26% | ~57% / 43% |
| market regime | รวมโควิด 2020 | ไม่รวม |

จึง **ห้ามสรุปว่า "Yahoo คุณภาพแย่"** หาก Model B ชนะ คำอธิบายที่ตรงกับหลักฐานคือ
*ข้อมูลเก่าไม่ generalize มายัง regime ปัจจุบัน* และต้องรายงาน slice ตาม
`session_schedule_v` ประกอบเพื่อชี้ว่าเป็น session regime หรือ market regime

**กติกาตัดสิน:** ให้ **SETSMART-only validation** เป็นผู้ตัดสิน ห้ามใช้ test เลือก training
history · หาก Full-history ไม่ชนะ Official-only อย่างสม่ำเสมอ ให้เลือก Official-only

**การกู้ power:** ยุค Silver หลัง intersect กับ 10m coverage มี 907 วันสำหรับ `ADVANC` และ 910 วัน
สำหรับ `KBANK` ซึ่งถูกกันออกจาก validation ทั้งหมด ให้เพิ่ม
**secondary validation บนยุค Silver** รายงานแยก แต่ **ห้ามใช้ override** การตัดสินจาก
SETSMART-only validation ซึ่งเป็น primary เพราะตรงกับ label ที่ใช้ให้คะแนนจริง

ตัวเลข 907/910 เป็น label-covered ก่อน warm-up; pipeline model-ready หลัง E3 มี 847/850 แถวตามลำดับ
และ Model A fit ได้เฉพาะ population หลัง E3 นี้เท่านั้น (owner-approved M6 correction `2026-09-02`)

## 5. Rounding & tick rules

ไฟล์ส่งผลแสดงราคาเป็นทศนิยม 2 ตำแหน่ง (เช่น `253.41`) · tick grid ยังจำเป็นต่อการอ่านผล
(metric หน่วย tick) แม้ไม่ถูกบังคับกับราคาที่ส่ง:

| ระดับราคา (บาท) | Tick size (บาท) |
|---:|---:|
| < 2 | 0.01 |
| 2 ถึง < 5 | 0.02 |
| 5 ถึง < 10 | 0.05 |
| 10 ถึง < 25 | 0.10 |
| 25 ถึง < 100 | 0.25 |
| 100 ถึง < 200 | 0.50 |
| 200 ถึง < 400 | 1.00 |
| ≥ 400 | 2.00 |

ณ ข้อมูลล่าสุด (28 ส.ค. 2026) KBANK `253.00` และ ADVANC `361.00` อยู่ในช่วง 200–400 → tick
`1.00` บาท หากราคาข้ามช่วงต้องคำนวณ tick ใหม่แบบ dynamic **ห้าม hard-code tick แยกหุ้น**

**KBANK เพิ่งข้ามเส้น 200 กลับขึ้นมา** ทำให้ tick โดดจาก `0.50` เป็น `1.00` — ตลอดประวัติ
KBANK อยู่เหนือ 200 เพียง 304/2,429 วัน (12.5%) metric ที่ normalize ด้วย tick ตลอดประวัติ
จึงผสมสอง grid และ **ต้องรายงานแยกตาม tick band ห้ามเฉลี่ยรวม**

### 5.1 มติ: ส่งค่า raw 2 ทศนิยม — ไม่ snap ลง tick grid

มติเดิม ("snap ก่อนส่ง และใช้ `RMSE_snap` เป็น primary") ถูกกลับหลังการตรวจเชิงปริมาณ
เหตุผล: **tick ใหญ่กว่า signal ที่โมเดลจะหาได้จริง**

การวัดบนข้อมูลจริง ($L$ = close แท่ง `15:40`, $P$ = official close):

| | KBANK | ADVANC |
|---|---:|---:|
| RMSE ของ random-walk baseline (ยุค Gold, n = 1,363) | 0.604 ฿ | 1.122 ฿ |
| RMSE ของ random-walk baseline เฉพาะช่วง tick = 1.00 | 1.098 ฿ (**1.10 tick**) | 1.219 ฿ (**1.22 tick**) |
| สัดส่วนวันที่ $P_{s,t} = L_{s,t}$ พอดี | 37.5% | 35.6% |

RMSE ของ baseline อยู่ราว **1 tick** ดังนั้น edge ที่ระดับ $R^2_{OS}$ = 2–5% มีขนาดราว
**0.1–0.2 tick** ซึ่งน้อยกว่าครึ่ง tick เสมอ และถูก `round()` ปัดทิ้งทั้งหมด

การจำลองบนข้อมูลจริงช่วง tick = 1.00 (predictor เชิงเส้นที่ตั้ง true $R^2$ ไว้ แล้ววัด
% การลด RMSE เทียบ random walk):

| true $R^2$ | KBANK raw | KBANK snapped | ADVANC raw | ADVANC snapped | วันที่ snapped = RW เป๊ะ |
|---:|---:|---:|---:|---:|---:|
| 2% | +0.98% | **+0.00%** | +1.22% | **+0.18%** | 100% |
| 5% | +2.46% | **−0.40%** | +2.17% | **+0.40%** | 94–97% |
| 10% | +5.61% | +3.30% | +5.12% | +2.16% | 82% |

การ snap กิน gain ไป 60–100% ที่ระดับฝีมือที่เป็นไปได้จริง และไม่มีพิษภัยก็ต่อเมื่อ
$R^2 > \sim 20\%$ ซึ่งงานนี้ไปไม่ถึง · ผลที่ร้ายกว่าอยู่ที่ model selection (ข้อ 8.3): ถ้าใช้
`RMSE_snap` เลือกโมเดล **candidate แทบทุกตัวจะได้คะแนนเท่ากัน** (82–100% ของวันให้ตัวเลข
เดียวกันเป๊ะ) การเลือกจะถูกตัดสินด้วย noise = overfit บน validation ที่มองไม่เห็น · และโจทย์
ไม่ได้บังคับ tick grid (ส่งทศนิยม 2 ตำแหน่ง, คะแนนคือ RMSE, ไม่มีการส่งคำสั่งซื้อขายจริง)
เหตุผล "market realism" จึงไม่มีน้ำหนักพอจะแลกกับการเสีย signal ทั้งหมด

### 5.2 สิ่งที่ยังบังคับเรื่อง tick

- artifact ภายในต้องเก็บทั้ง `predicted_close` (= raw 2 ทศนิยม, **ค่าที่ส่งจริง**) และ
  `predicted_close_snap` ทุกแถวเพื่อ audit
- ต้องรายงาน `RMSE_snap` เป็น diagnostic ควบคู่ `RMSE_raw` เสมอ
- **tick band ต้องเลือกจาก $L_{s,t}$** ซึ่งทราบก่อน cutoff — ห้ามเลือกจาก actual close
  (= leakage) และต้องล็อกวิธีเลือกไว้วิธีเดียวใน implementation note
- จะกลับไป snap ก่อนส่งได้ต่อเมื่อพิสูจน์บน **validation** ว่า `RMSE_snap < RMSE_raw` แยกต่อ
  symbol และต้อง pre-register เงื่อนไขก่อนดูผล

## 6. Edge cases

| สถานการณ์ | วิธีจัดการ | ผลต่อการรายงาน |
|---|---|---|
| วันหยุดตลาด | ไม่สร้าง prediction และไม่สร้าง synthetic row | ไม่นับเป็น missing prediction |
| ตลาดปิดครึ่งวัน / halt ที่ **ประกาศล่วงหน้า** | เลื่อน cutoff เป็น `scheduled_close − 10 นาที` จาก session-schedule registry (ข้อ 3.1); flag `SHORT_SESSION` | **อยู่ใน main population** + slice แยก (ช่วงบอดสั้นกว่าปกติ 3 เท่า) |
| ตลาดปิดครึ่งวัน / halt ที่ **ไม่มี schedule** | cutoff ไม่ขยับ (`15:59:00`); flag `SHORT_SESSION_UNSCHEDULED` | **ตัดออกด้วย E4** (ข้อ 3.6) + fallback ชั้น 3 · รายงานเป็น exclusion ไม่ใช่ observation |
| วัน XD/XR | รวมใน metric หลัก; ตรวจปฏิทิน corporate action ก่อน blind window 26 ก.ย.–25 ต.ค. 2026 และใส่ event flag | aggregate + XD/XR slice แยก |
| หุ้น halt / SP | ไม่มี official close → ไม่ส่งค่าปลอม; มี close → ส่งตาม protocol พร้อม flag | รายงานจำนวนวันและ metric แยก |
| ติด ceiling/floor | ใช้ official close ถ้ามี; ห้าม clip prediction เพื่อซ่อน error | stress slice แยก |
| ไม่มีการซื้อขายทั้งวัน | ไม่ forward-fill OHLC; หากบังคับส่งและมี $P_{s,t-1}$ ให้ใช้ fallback | นับใน score + รายงาน fallback แยก |
| ข้อมูลมาไม่ครบ ณ cutoff | fail closed สำหรับ feature ที่ไม่สมบูรณ์ + fallback hierarchy + flag `DATA_INCOMPLETE` | นับใน score + operational/fallback rate แยก |
| ราคาปิดออกช้ากว่าปกติ | สร้าง prediction ก่อน 16:00 ตามข้อมูลที่มี; join official label ภายหลัง | บันทึก `label_pending` ไม่ถือเป็น model failure |

fallback hierarchy สำหรับทุกวันที่บังคับส่ง prediction:

1. primary model เมื่อ feature-completeness gate ผ่าน
2. หาก model input ไม่ผ่านแต่มี $L_{s,t}$ → random-walk fallback $\widehat P_{s,t}=L_{s,t}$
3. หากไม่มี intraday bar ที่ใช้ได้แต่มี $P_{s,t-1}$ → previous-close fallback
4. ไม่สร้าง prediction เฉพาะกรณีที่กติกาอาจารย์ไม่ต้องการ row หรือไม่มี official close

**กฎเดียวที่ใช้ทั้งข้อ 6:** ทุก observation ที่มี official close อยู่ใน main evaluation
population เสมอ สิ่งที่เปลี่ยนตามสถานการณ์คือ **cutoff และ flag ไม่ใช่การมีอยู่ของแถว**
ห้ามตัด observation ออกเพราะเป็น operational failure, session ผิดปกติ หรือเพราะ fallback
ทำงาน · วันเดียวที่ไม่มีแถวคือวันที่ไม่มี official close (วันหยุด, SP ทั้งวัน) · ต้องรายงาน
prediction coverage, fallback rate และ slice ของทุก flag เสมอ

## 7. Evaluation protocol

### 7.1 Leakage gates (บังคับ — ต้องผ่านก่อนรายงานตัวเลขใด ๆ)

ทั้งสี่ gate ต้องรันเป็น automated test ใน CI และบันทึกผลใน run manifest พร้อม RUN_ID
**ห้ามรายงาน metric ใด ๆ จาก run ที่ gate ไม่ผ่าน**

**G1 — Cutoff assertion (กันการกรองผิดคอลัมน์)** — assert ที่ขอบเขตของ builder ไม่ใช่ใน
notebook และต้องล้มเป็น error ไม่ใช่ warning

```text
# (1) cutoff จาก schedule ตามข้อ 3.1 — cutoff_of() อ่าน trade_date + session-schedule
#     registry เท่านั้น ห้ามรับ DataFrame ของวันนั้นเป็น input
assert (df["bar_end"] <= cutoff_of(df["trade_date"])).all()

# (2) แท่ง ATC คือเฉลย ห้ามผ่านไม่ว่าเวลาใด
assert (df["session"] != "closing_label").all()
```

(2) **ไม่ซ้ำซ้อนกับ (1)** และตอนนี้ **สำคัญขึ้นกว่าเดิม** ไม่ใช่ลดลง: วันที่ตลาด halt
ตอน 14:10 แท่ง `closing_label` จะมี `bar_end` ราว `14:20` ซึ่งน้อยกว่า `15:59:00`
เมื่อ cutoff ไม่ขยับตาม bar อีกต่อไป (1) จะ **ไม่** ปิดช่องนี้เลย · ป้อมปราการคือสองชั้น:
gate A4 ตัดแท่ง `closing_label` ทุกกรณี และ E4 ตัดทั้งวันออกจาก population
(ข้อ 3.1, 3.6) · ทั้งสองชั้นไม่พึ่งความถูกต้องของค่าที่ derive จาก bar

**G2 — Invariance test (gate ที่จับ leak ได้จริงข้อเดียว)** — ป้อนข้อมูลวันเดียวกันสองชุด:

- **FULL** — ทุกแถวของวันนั้นรวมแท่งหลัง cutoff (`15:50`, `16:00` … `16:30`)
- **TRUNCATED** — ลบแถวที่ `bar_end > c_t` ทิ้งก่อนป้อน

feature vector ที่ออกมาต้อง **เท่ากันทุก bit** (`pd.testing.assert_frame_equal` ไม่มี
tolerance) ต่างกันแม้แถวเดียว = มี code path ที่แตะข้อมูลหลัง cutoff → blocking failure ·
ต้องรันอย่างน้อย 200 วันสุ่มต่อ symbol และรันซ้ำทุกครั้งที่แก้ feature

**G3 — Label-identity detector (กัน feature ที่กลายเป็นเฉลย)** — สำหรับทุก feature $f$
และทุก symbol:

$$
\Pr\!\left[\,\left|f_{s,t}-P_{s,t}\right| < 10^{-9}\,\right] \le 5\%
\quad\text{และ}\quad
\left|\operatorname{corr}\!\left(f_{s,t},\,g_{s,t}\right)\right| \le 0.60
$$

เกณฑ์ที่สองเป็น soft gate: ถ้าเกินให้หยุด audit ก่อน ไม่ล้มอัตโนมัติ — $g_{s,t}$ ของ 45–50
นาทีข้างหน้าไม่ควรมี feature ใดอธิบายได้ขนาดนั้น correlation สูงคือสัญญาณของ leak ก่อนจะเป็น
สัญญาณของฝีมือ

**G4 — Basis reconciliation (verified แล้ว ต้องรันซ้ำทุก data refresh)** — ตรวจเมื่อ
2026-08-31 **ผ่าน**: close ของแท่ง `16:30` ตรงกับ official daily close 100.0% (SETSMART,
n = 1,363/symbol) และ 99.9% (Yahoo) → MT5 feature กับ SETSMART label อยู่บน price basis
เดียวกันแบบ raw/unadjusted และ Silver label อยู่บน basis เดียวกันผ่าน MT5 · ถ้าวันใดหลุดต่ำ
กว่า 99% ให้ถือว่า target definition (ข้อ 4) ใช้ไม่ได้จนกว่าจะสอบสวนเสร็จ

### 7.2 บทบาทของ blind window: สาธิต ไม่ใช่พิสูจน์

Blind window `26 ก.ย. – 25 ต.ค. 2026` มีวันทำการ ~21 วัน (หัก 13 และ 23 ต.ค. เหลือ ~19)
การจำลอง one-sided Diebold–Mariano test ที่ $\alpha = 0.05$ บน $N = 21$:

| true $R^2$ เทียบ random walk | power ที่จะตรวจพบได้ |
|---:|---:|
| 2% | 10% |
| 5% | 14% |
| 10% | 18% |

อ่านตรง ๆ: **ต่อให้โมเดลเก่งจริง มีโอกาส 82–90% ที่หน้าต่างนี้จะพิสูจน์ไม่ได้** และในทางกลับ
กัน หากโมเดลชนะใน 21 วันนั้น ก็ไม่ใช่หลักฐานว่ามีฝีมือ

1. **Blind window = demonstration of the frozen pipeline** — พิสูจน์ว่า pipeline ที่ freeze
   แล้วรันได้ตรงเวลา ทุกวัน ไม่มี leak ไม่มี manual intervention และ coverage ครบ ·
   ตัวเลขจากหน้าต่างนี้ต้องมาพร้อมคำว่า *underpowered* เสมอ
2. **Validation (หลักร้อยวัน) = ที่เดียวที่ตัดสินว่า ML มีประโยชน์หรือไม่** การเปรียบเทียบ
   Model A/B และการตัดสินว่าจะส่งโมเดลหรือ random walk เกิดที่นี่เท่านั้น
3. ห้ามใช้ผลของ blind window ย้อนกลับไปเลือกโมเดล feature หรือ hyperparameter ไม่ว่าผลจะ
   ออกมาอย่างไร

ต้อง **pre-register ก่อน 12 ก.ย. 2026** ว่าจะรายงานตัวเลขชุดใดจากหน้าต่างนี้ พร้อมเกณฑ์
ตัดสินที่เขียนเป็นตัวเลข และเก็บไฟล์ pre-registration ไว้ใน repo พร้อม commit hash

## 8. Evaluation ตามที่อาจารย์กำหนด

**RMSE เป็น primary metric** · `KBANK`/`ADVANC` คนละโมเดลและคำนวณ metric แยก ไม่ pool
prediction หรือ error ข้าม symbol · ให้ $D_s$ = วันประเมินของ symbol $s$ และ
$e_{s,t}=P_{s,t}-\widehat P_{s,t}$ เพื่อให้เครื่องหมายของ bias ตรงกับ Protocol ข้อ 8

$$
RMSE_s=\sqrt{\frac{1}{|D_s|}\sum_{t\in D_s}\left(\widehat P_{s,t}-P_{s,t}\right)^2},
\qquad
\widehat P_{s,t}=\operatorname{round}_2\!\left(\widehat P^{raw}_{s,t}\right)
$$

`RMSE_raw` (จากราคาที่ส่งจริง) เป็นค่าหลักทั้งการรายงานและการเลือกโมเดล · `RMSE_snap`
รายงานเพิ่มเป็น diagnostic **แต่ห้ามใช้เลือกโมเดล** เพราะบีบ candidate ส่วนใหญ่ให้ได้คะแนน
เท่ากัน (ข้อ 5.1)

### 8.1 Required baselines

ต้องมี baseline สามตัว: `B0_RW` (strong primary comparator), `B1_DRIFT` (historical mean
arithmetic gap) และ `B2_OLS_F0` (unregularized OLS บน F0 ทั้งห้าตัว) · ทุกตัวใช้ target ข้อ 4,
cutoff, fit block, evaluation population, fallback และ rounding เดียวกับ candidate:

$$
\widehat y^{B0}_{s,t}=0,
\qquad
\widehat y^{B1}_{s,t}=\frac{1}{\lvert T_{s,b}\rvert}\sum_{u\in T_{s,b}}y_{s,u},
\qquad
\widehat y^{B2}_{s,t}=x_{s,t}^{\top}\widehat\beta_{s,b}^{OLS}
$$

สูตร F0, fit scope, rank-deficient behavior, common fallback และ fixture tests ที่มีผลบังคับอยู่ที่
[Protocol ข้อ 7](03_protocol_task3_v3.md#7-required-baselines--fair-comparison-rules) ·
$P_{s,t-1}$ รายงานเป็น weak reference ได้ แต่ H-P1 ต้องเทียบ operational prediction ของ `B0_RW`

### 8.2 Required metric panel

Primary metric คือ `RMSE_raw` บนราคาที่ส่งจริงหลัง common fallback แยกต่อ symbol:

$$
\operatorname{RMSE}_{raw,s}
=\sqrt{\frac{1}{\lvert D_s\rvert}\sum_{t\in D_s}(P_{s,t}-\widehat P_{s,t})^2}
$$

relative skill ต้องเทียบกับ **operational `B0` prediction บนวันเดียวกัน** เพื่อรองรับ
`FALLBACK_PREVCLOSE`:

$$
R^2_{OS,s}
=1-
\frac{\sum_{t\in D_s}(P_{s,t}-\widehat P_{s,t})^2}
     {\sum_{t\in D_s}(P_{s,t}-\widehat P^{B0}_{s,t})^2}
$$

บนแถวปกติตัวส่วนลดรูปเป็น $\sum(P_{s,t}-L_{s,t})^2$ · ต้องรายงาน MAE, median/P90/P95/max
absolute error, bias, price-level MAPE, tick/snap diagnostics, closing-gap Pearson/Spearman,
direction 3 คลาส, coverage, fallback, imputation และ mandatory slices ด้วย แต่ทั้งหมดเป็น
secondary/diagnostic ห้าม override `RMSE_raw` · ห้ามใช้ ordinary price-level $R^2$ หรือ in-sample
metric · executable formula, OOF aggregation และ slice contract อยู่ที่
[Protocol ข้อ 8](03_protocol_task3_v3.md#8-metrics-oof-aggregation--slice-reporting) ส่วน CI,
bootstrap และ Diebold–Mariano test เป็น authority ของ Protocol ข้อ 9

### 8.3 Selection boundary

SETSMART-only validation เป็นผู้ตัดสิน Model A เทียบ Model B โดยใช้ `RMSE_raw` แยกต่อ symbol
เป็นเกณฑ์หลัก · ห้ามใช้ test เลือก training history, feature, model หรือ hyperparameter

**Null hypothesis: random walk ชนะ** — จากผลของ V1 และ V2 ที่ baseline ชนะมาแล้วทั้งสองรอบ
v3 ตั้งต้นว่า operational `B0_RW` คือคำตอบที่จะส่ง และ **ภาระพิสูจน์อยู่ที่โมเดล** · H-P1
จะเป็น `SUPPORTED` ได้ต่อเมื่อ pooled $R^2_{OS,s}\ge0.02$, ขอบล่าง paired 95% CI $>0$,
fold-level $R^2_{OS,s}>0$ อย่างน้อย 2/3 folds และ leave-best-fold-out $R^2_{OS,s}>0$
พร้อมกัน · ขาดเงื่อนไขใดให้ใช้ random walk ตาม decision states ใน
[Protocol ข้อ 2.4](03_protocol_task3_v3.md#24-primary-predictive-hypothesis-and-decision-states) และ
inference contract ข้อ 9

หากผลของสอง symbol ขัดกัน ให้ตัดสินแยกหุ้น (KBANK ส่งโมเดล ขณะที่ ADVANC ส่ง random walk ได้)

**Validation-reuse budget (บังคับ):**

- จำนวน configuration ที่ประเมินบน validation **ไม่เกิน 20 ต่อ symbol** (นับรวมทุก feature
  set × model class × hyperparameter setting) ต้องประกาศรายการก่อนรันครั้งแรก
- ทุกครั้งที่แตะ validation ต้องบันทึกลง `validation_ledger.csv` (RUN_ID, config hash,
  timestamp, metric) · ledger commit เข้า repo และห้ามแก้ย้อนหลัง
- ใช้ครบ budget แล้วยังไม่ได้ผู้ชนะ → **ส่ง random walk** ห้ามขอ budget เพิ่ม
- ห้าม refit หรือปรับ feature หลังเห็นผล validation ครั้งสุดท้าย (บทเรียนจาก V2)

**Sealed test:** blind window รันครั้งเดียวด้วย artifact ที่ freeze แล้ว ผลห้ามย้อนกลับมา
เปลี่ยนอะไรทั้งสิ้น (ข้อ 7.2) · รายละเอียด split และ refit schedule สงวนไว้สำหรับ protocol ของ v3

## 9. Decisions and open questions to instructor

ปิดครบทั้ง 8 ข้อ (2026-09-01) — สามข้อสุดท้ายได้คำตอบตรงกับสมมติฐานที่ใช้ไปก่อนทุกประการ

| คำถาม | ทำไมสำคัญ | สมมติฐานที่ใช้ไปก่อน | คำตอบ | วันที่ |
|---|---|---|---|---|
| ทำนาย official close ของวัน T หรือ T+1? | เปลี่ยน horizon, label join, เวลาส่ง | วัน T; ส่งก่อน 16:00 ของวันเดียวกัน | **วัน T เดียวกัน** | 2026-08-31 (owner) |
| ใช้ intraday ของวันนั้นได้ไหม? | ถ้าไม่ได้ horizon จะกระโดดจาก 45–50 นาที เป็น ~24 ชม. (ข้อ 2.1) | ได้เฉพาะ bar ที่ `bar_end <= c_t` | **ใช้ได้ทุกอย่างที่เกิดก่อนเวลาส่ง; cutoff ปกติ = `15:59:00`** | 2026-09-01 (owner; ควรขอ instructor confirm เป็นลายลักษณ์อักษร) |
| adjusted หรือ unadjusted? | หลังข้อ 4 มีผลต่อ **feature** เป็นหลัก ไม่ใช่ target | raw/unadjusted ทั้ง $P_{s,t}$, $L_{s,t}$, $P_{s,t-1}$ | **raw/unadjusted ตามสมมติฐาน** | 2026-09-01 (อาจารย์) |
| วัน XD/XR นับรวมในการประเมินไหม? | ราคากระโดดจากสิทธิ์อาจทำให้ metric เปลี่ยนมาก | รวมใน main score + slice แยก | **รวมใน main score + slice แยก** — ทำให้ข้อบังคับ overnight feature (ข้อ 4) เป็น load-bearing | 2026-09-01 (อาจารย์) |
| metric หลักคืออะไร? | RMSE/MAE/MAPE ให้ลำดับ model ต่างกัน | `RMSE_raw` บนราคาที่ส่ง (ข้อ 5.1) | **RMSE** | 2026-08-31 (owner) |
| metric รวมสองหุ้นหรือไม่? | มีผลต่อ model selection และ weighting | แยก model และ metric ต่อ symbol | **แยก KBANK/ADVANC** | 2026-08-31 (owner) |
| official close label มาจาก source ใด? | v3 เป็น MT5-derived ไม่ใช่ official SET feed | SETSMART = Gold, Yahoo ก่อน 2021 = Silver | **ตามสมมติฐาน** — สอดคล้อง G4 (ข้อ 7.1) และ ข้อ 4.2 | 2026-09-01 (อาจารย์) |
| วัน half-day ใช้ cutoff ปกติหรือ protocol แยก? | cutoff 15:59 อาจอยู่หลังตลาดปิดจริง = อ่านเฉลย | — | **เลื่อน cutoff เป็น `scheduled_close − 10 นาที` เมื่อมีประกาศล่วงหน้า (flag `SHORT_SESSION`, อยู่ใน main population); ถ้าไม่มีประกาศ cutoff ไม่ขยับและตัดทั้งวันด้วย E4** (ข้อ 3.1, 3.6, 6, 7.1 G1) | 2026-09-01 (owner) · แก้เป็น schedule-driven `2026-09-02` (leak remediation) |

## 10. Review backlog

รายการทั้งหมดจาก quantitative review 2026-08-31 **ปิดครบแล้ว** เมื่อ 2026-09-01

| # | ประเด็น | ปิดที่ |
|---|---|---|
| B1 | tick snapping ฆ่า signal | ข้อ 5.1, 5.2, 4, 8, 8.2, 8.3 |
| B2 | แท่ง `16:30` = เฉลย อยู่ในไฟล์ feature | ข้อ 3 (กล่องเตือน), 7.1 G1–G4 |
| B3 | ข้อ 7 เป็นหัวข้อว่าง | ข้อ 7.1, 7.2 |
| B4 | blind window ไม่มี statistical power | ข้อ 7.2 |
| H1 | blind window 36–41 → 45–50 นาที | ข้อ 2.1 |
| H2 | structural break `2024-03-25` | ข้อ 2.2 |
| H3 | ราคา/tick band ผิดและ KBANK ข้าม 200 | ข้อ 5 |
| H4 | สมมติฐาน Gold/Silver ไม่ตรงข้อมูล | ข้อ 4.2 |
| H5 | XD/XR ปนเปื้อน feature ไม่ใช่ target | ข้อ 4 |
| H6 | half-day ขัดกันเอง + leak | ข้อ 3.1, 6, 9 |
| H7 | loss ไม่ตรง metric | ข้อ 4.1 |
| H8 | directional accuracy บนวัน zero-gap | ข้อ 8.2 |
| M1 | block bootstrap ไม่มี block | ข้อ 8.2 |
| M2 | tick band ambiguity | ข้อ 5.2 |
| M3 | แท่ง `15:55` ที่ไม่มีจริง | ข้อ 3 |
| M4 | fallback ไม่เคยถูกทดสอบ | ข้อ 6 |
| M5 | นิยาม feature ของ baseline | ข้อ 8.1 |
| M6 | `label_source` loophole | ข้อ 4 |
| M7 | $R^2_{OS}$ price basis | ข้อ 8.2 |
| M8 | validation-reuse budget | ข้อ 8.3 |
| M9 | null hypothesis = random walk ชนะ | ข้อ 8.3 |
| M10 | `data_contract_version` | front matter |
| M11 | blocker ที่ยังไม่มีคำตอบ | ข้อ 9 |

เอกสารพร้อม freeze ตามกำหนด 2026-09-12 · งานที่เหลือคือ implement ตามสเปกนี้ ไม่ใช่แก้สเปก ·
ลำดับความสำคัญ: leakage gates ข้อ 7.1 (G1–G4) ต้องรันผ่านก่อนรายงานตัวเลขใด ๆ

### References

- [SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)
- [SET Opening and Closing Price Calculation](https://www.set.or.th/en/market/information/trading-procedure/opening-closing-price-calculation)
- [SET Price Bands & Tick Sizes](https://www.set.or.th/en/market/information/trading-procedure/price-bands-and-tick-sizes)
- [Task 3 README](../README.md)
- [master-data-10m-v3 README](../../../data/final_data/master-data-10m-v3/README.md)
