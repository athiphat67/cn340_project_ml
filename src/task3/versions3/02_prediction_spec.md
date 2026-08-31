---
version: task3-v3
author: Codex (drafted with Big)
owner: Big
data_source_owner: MetaTrader
last_updated: 2026-09-01
status: READY TO FREEZE — คำถามทั้ง 8 ข้อใน §9 ปิดครบ; freeze target 2026-09-12
data_contract_version: "master-data-10m-v3 (project-approved 2026-08-31) + master-prices-v1-1 (daily label contract)"
---

# Task 3 v3 — Prediction Specification

สถานะ: ร่างเพื่อ freeze ก่อน 12 กันยายน 2026

**Revision 2026-08-31 (หลัง quantitative review):** §2.1 แก้ blind window เป็น 45–50 นาที ·
§2.2 เพิ่ม structural break ของตารางเวลาซื้อขาย `2024-03-25` · §3 เพิ่มคำเตือนว่าแท่ง `16:30`
คือ target · §5.1 **กลับมติเรื่อง tick snapping** · §7 เขียนเนื้อหา (leakage gates + บทบาทของ
blind window) · §8 เปลี่ยน primary metric เป็น `RMSE_raw`

**Revision 2026-09-01 (ปิด blocker 2 ข้อ):** ยืนยันว่าใช้ intraday ของวันเดียวกันได้
(§9 — §3/§4/§8 ไม่ต้องเขียนใหม่) · §3 เปลี่ยน cutoff เป็น dynamic
`min(15:59:00, session_close − 10m)` พร้อม §3.1 · §6 ปิดความขัดแย้งเรื่อง half-day และ
ใช้กฎเดียวว่าทุก observation อยู่ใน main population · §7.1 G1 เพิ่มการห้ามแท่ง
`session = closing_label` โดยไม่ขึ้นกับเวลา

**Revision 2026-09-01 (ปิด backlog ครบ):** §4 แก้การวิเคราะห์ XD/XR และปิด loophole ของ
`label_source` · **§4.1 ใหม่** — loss function ต้องตรงกับ metric · §4.2 เขียนสมมติฐานของ
Model A/B ใหม่พร้อมตัวแปรกวนสามทาง · §8.1 ใส่นิยาม feature ที่ reproduce ได้ · §8.2 แก้
directional accuracy เป็น 3 คลาส, แก้เหตุผล bootstrap, ล็อก price basis ของ $R^2_{OS}$ ·
**§8.3** เพิ่ม null hypothesis, เกณฑ์ตัดสินเป็นตัวเลข และ validation-reuse budget

**Revision 2026-09-01 (ปิดคำถามสุดท้าย):** §9 ได้คำตอบครบทั้ง 8 ข้อ สามข้อสุดท้าย
(adjusted/unadjusted, XD/XR ในการประเมิน, source ของ official label) ตรงกับสมมติฐานที่ใช้
ไปก่อนทุกข้อ ไม่มีส่วนใดต้องแก้ตาม

สถานะ review: **ปิดครบทุกข้อ** · สถานะคำถามอาจารย์: **ปิดครบทุกข้อ** (สรุปไว้ท้ายเอกสาร §10)

เอกสารนี้เป็น prediction contract ของ `task3-v3` และต้องถูกตรวจซ้ำหาก data contract หรือ
ความหมายของ label เปลี่ยน โดยใช้ [master-data-10m-v3](../../../data/final_data/master-data-10m-v3/README.md)
เป็นแหล่ง feature และใช้ daily `master-prices-v1-1` เป็นแหล่ง target label ในวันที่มีข้อมูล
ซ้อนทับกัน โดยรักษา `source` ของ label เพื่อแยก SETSMART official label ตั้งแต่ปี 2021
ออกจาก Yahoo historical proxy ก่อนปี 2021

## 1. Scope

Task 3 คือการทำนาย **official SET closing price ของวันทำการเดียวกันก่อนเวลา 16:00 น.**
สำหรับ `KBANK` และ `ADVANC` โดยสร้าง **คนละโมเดลต่อ symbol** โมเดลเรียน closing-gap return
จากราคาล่าสุดที่ใช้ได้ก่อน cutoff แล้วแปลงผลกลับเป็นราคาที่ส่งจริง

ความถี่การทำนายคือ 1 ค่าต่อหุ้นต่อวันทำการ ผลลัพธ์ การเลือกโมเดล และ metric ต้องแยกตาม
`KBANK`/`ADVANC` โดยไม่ pool ข้าม symbol และใช้เวลาไทย (`Asia/Bangkok`)

**In scope:** price/OHLC-derived features และ intraday 10-minute features ที่ปิดสมบูรณ์ก่อน
cutoff, calendar/session information ที่ทราบได้ก่อน cutoff, การทำนาย official close และ
การประเมินแยกตาม `KBANK`/`ADVANC`

**Out of scope:** การทำนาย volume, intraday price path, order book, execution price ของคำสั่ง
รายบุคคล และ transaction cost/slippage; `volume`/`tick_volume` ไม่อยู่ใน core feature set
ของ v3 และจะใช้ได้เฉพาะ pre-registered ablation หลังผ่าน scale/regime validation

## 2. Trading day timeline

เวลาต่อไปนี้เป็นเวลาประเทศไทยและใช้เป็นภาพอ้างอิงของวันทำการปกติ:

```text

09:30 ── Pre-open I / auction ── T1 (สุ่ม 09:55–10:00) ── รอบเช้า AOM ── 12:30
                                                                          │
                                                                  พักกลางวัน
                                                                          │
12:30 ─────────────────────────────────────────────────────────────── 13:30
13:30 ── Pre-open II / auction ─ T2 (สุ่ม 13:55–14:00) ─ รอบบ่าย AOM ── 16:30
15:59 ** CUTOFF: freeze information set; ห้ามใช้ข้อมูลใหม่หลังเวลานี้ ** ── 16:30
                                                                          │
                                                        Pre-close + ATC auction
16:30 ── pre-close (รับคำสั่ง ยังไม่จับคู่) ── T3 (สุ่ม 16:35–16:40)
                                                   ▲ official SET close
16:40 ── สิ้นสุดช่วงปิดสุ่ม / 17:00 สิ้นสุด off-hour reporting

```

### 2.1 ช่วงบอด (blind window) ที่แท้จริงคือ 45–50 นาที ไม่ใช่ 36–41 นาที

นาฬิกาสองเรือนต้องแยกจากกัน:

- **cutoff ของการตัดสินใจ** คือ `15:59:00` ในวันปกติ (นิยามทั่วไปแบบ dynamic อยู่ใน §3)
- **ขอบของข้อมูลจริง** คือ `15:50:00` — เพราะแท่ง 10m ที่ปิดถัดไปคือแท่ง label `15:50`
  ซึ่งมี `bar_end = 16:00:00` > cutoff จึงใช้ไม่ได้ (ดู §3)

ดังนั้นระยะจาก $L_{s,t}$ ถึง official close คือ `15:50` → `16:35–16:40` = **45–50 นาที**
ไม่ใช่ 36–41 นาที ตัวเลข 45–50 นาทีนี้คือ variance ที่โมเดลต้องพยากรณ์จริง และเป็นเหตุผล
เชิงโครงสร้างที่ RMSE ลงต่ำกว่าระดับที่วัดได้ใน §5 ไม่ได้

ขนาดของสิ่งที่ intraday ให้ (วัดบนข้อมูลจริง ยุค SETSMART 2021+, RMSE ของ baseline ที่ดีที่สุด
ในแต่ละ horizon) — นี่คือเหตุผลว่าทำไมคำตอบ "ใช้ intraday ได้" ใน §9 ถึงเป็น dependency
ระดับโครงสร้างของ v3:

| horizon | จุดตั้งต้น | KBANK | ADVANC |
|---|---|---:|---:|
| 45–50 นาที (v3 ตามที่อนุมัติ) | $L_{s,t}$ = close แท่ง `15:40` | **0.604 ฿** | **1.122 ฿** |
| ~24 ชั่วโมง (ถ้าห้ามใช้ intraday) | $P_{s,t-1}$ | 2.095 ฿ | 3.358 ฿ |
| | | ยากขึ้น 3.5× | ยากขึ้น 3.0× |

ผลข้างเคียงที่ต้องบันทึกไว้: v3 **จ่ายข้อมูล 10 นาทีสุดท้ายไปแลกกับ buffer การส่ง 1 นาที**
หากภายหลังยืนยันได้ว่ามี MT5 5m/1m ที่ผ่าน point-in-time contract เดียวกัน ควรพิจารณา
กู้ช่วง `15:50–15:55` กลับมาเป็น pre-registered ablation เพราะจะลด blind window ลงราว 10%

ช่วง auction หลัง cutoff คือความไม่แน่นอนที่โมเดลต้องรับมือ ไม่ใช่ข้อมูลที่อนุญาตให้นำมา
ใช้สร้าง feature

### 2.2 ตารางเวลาซื้อขายเปลี่ยนกลางกลุ่มตัวอย่าง (structural break 2024-03-25)

timeline ข้างบนถูกต้อง **เฉพาะ regime ปัจจุบัน** ข้อมูลใน `master-data-10m-v3` แสดง
structural break ที่ `2024-03-25`:

| | ก่อน 2024-03-25 | ตั้งแต่ 2024-03-25 |
|---|---|---|
| จำนวนวัน (KBANK) | 1,694 (74%) | 586 (26%) |
| แท่ง 10m ต่อวัน (เฉลี่ย) | 29.9 | 33.0 |
| แท่งบ่ายแรก | `14:20` (ตลาดเปิดบ่าย 14:30) | `13:50` (ตลาดเปิดบ่าย 14:00) |

ข้อบังคับที่ตามมา:

1. ทุก sample ต้องมี flag `session_schedule_v` (`A` = ก่อน 2024-03-25, `B` = ตั้งแต่นั้น)
   ใน experiment metadata และรายงานเป็น stability slice บังคับ
2. feature ใดที่นับ "ทั้งวัน" (`range_intraday`, `realizedVolatility_intraday`,
   `r_open→L`) ถูกคำนวณบนหน้าต่างยาวไม่เท่ากันคนละฝั่งของเส้นแบ่ง จึงต้อง normalize
   ด้วยจำนวนแท่งที่ใช้จริง หรือกำหนดหน้าต่างเป็นจำนวนนาทีคงที่นับถอยหลังจาก $L_{s,t}$
   ห้ามใช้ "ตั้งแต่เปิดตลาด" แบบดิบ
3. validation และ blind window อยู่ใน regime B ทั้งหมด ส่วน training set ของทั้ง Model A
   และ Model B **ครอบคลุมทั้งสอง regime** แต่ในสัดส่วนต่างกัน (A ≈ 74/26, B ≈ 57/43)
   ดังนั้น session regime เป็น *ตัวแปรกวน* ของการเปรียบเทียบ A/B ไม่ใช่ตัวแยกขาด —
   ต้องรายงาน slice ตาม `session_schedule_v` ประกอบเสมอ (ดู §4.2)

## 3. Information set $F_t$

cutoff ของวันทำการ $t$ นิยามแบบ dynamic (มติ 2026-09-01 ดู §3.1):

$$
c_t=\min\Bigl(15{:}59{:}00,\;\operatorname{session\_close}(t)-10\text{ นาที}\Bigr)
$$

ในวันปกติ $\operatorname{session\_close}=16{:}30$ ทำให้ $\min(15{:}59,\,16{:}20)=15{:}59{:}00$
ตามเดิม กิ่ง $-10$ นาที จะ binding ก็ต่อเมื่อ session จบก่อน `16:09` เท่านั้น

ให้ `available(x, c_t)` หมายถึงข้อมูลที่ระบบส่งมาถึงและมีความหมายสมบูรณ์ ณ cutoff:

$$
F_t = \{x_{s,\tau}: s \in S,\; \operatorname{bar\_end}(x_{s,\tau}) \le c_t,\;
\operatorname{available}(x_{s,\tau},c_t)\}\;\cup\;A_t
$$

โดย $S$ คือแหล่งข้อมูลที่อนุมัติ และ $A_t$ คือ calendar, session และ event metadata ที่
เผยแพร่แล้วก่อน cutoff

**ห้ามใช้ bar ที่ยังไม่ปิด ณ cutoff; สำหรับ 10m ต้องมี `bar_end <= c_t` เท่านั้น**
ห้ามตัดสิน availability จาก `timestamp` เพียงอย่างเดียว เพราะ `timestamp` เป็นเวลาเปิดแท่ง
ไม่ใช่เวลาที่ข้อมูลทั้งแท่งพร้อมใช้

| แหล่งข้อมูล | มีถึง timestamp ไหน ณ cutoff | ใช้ได้ไหม | หมายเหตุ |
|---|---|---|---|
| `master-data-10m-v3` OHLC | bar ที่ `bar_end <= c_t` (วันปกติ = `15:59:00`) | ได้ | ใช้เฉพาะ bar ที่ปิดสมบูรณ์; dataset เป็น MT5-derived ไม่ใช่ official SET feed |
| `master-data-10m-v3` volume/tick volume | เช่นเดียวกับ OHLC | ไม่ใช้ใน core | เป็น broker-reported value และมี known scale/regime caveat; ใช้ได้เฉพาะ pre-registered ablation |
| ราคาปิดย้อนหลังของวันก่อนหน้า | ถึงวัน `t-1` | ได้ | ใช้สร้าง lag/return และ weak baseline $P_{s,t-1}$ |
| daily `master-prices-v1-1` | target ของวัน `t` ยังไม่พร้อม ณ cutoff | ใช้เป็น label ภายหลังเท่านั้น | ห้ามนำ daily close ของวัน `t` มาเป็น feature |
| SET calendar/session | ข้อมูลที่ประกาศก่อน cutoff | ได้ | ต้องแยกวันหยุด, half-day และ session ผิดปกติ |
| XD/XR/corporate-action calendar | เฉพาะ event ที่ประกาศและทราบก่อน cutoff | ได้เป็น flag | หากยังไม่ verified ให้ระบุ `UNKNOWN` ไม่เดา |
| `retrieved_at`, manifest และ build timestamp | เวลา build dataset | ไม่ได้ | เป็น provenance ไม่ใช่หลักฐานว่าข้อมูลพร้อมใช้จริงในอดีต |

กรณี bar ที่คลุมเครือ: ใน v3 `timestamp` เป็น **bar-open timestamp** และ `bar_end` คำนวณเป็น
`timestamp + 10 นาที` ดังนั้น bar `15:50` มี `bar_end = 16:00` และ **ห้ามใช้** แม้ row จะถูก
เก็บอยู่ในไฟล์แล้ว ส่วน bar `15:40` ที่มี `bar_end = 15:50` ใช้ได้ หากผ่าน completeness gate
ห้ามตีความว่า timestamp ต้นแท่งทำให้ทั้ง bar พร้อมใช้ (grid ของไฟล์คือ `HH:00/10/20/30/40/50`
เท่านั้น ไม่มี label นอก grid นี้)

> **⚠️ แท่ง `16:30` คือเฉลย ไม่ใช่ feature**
>
> ผลการตรวจเมื่อ 2026-08-31: close ของแท่ง label `16:30` (แท่งที่คลุม ATC random close
> `16:35–16:40`) ใน `master-data-10m-v3` **เท่ากับ official daily close ของ
> `master-prices-v1-1` แบบเป๊ะ 100.0%** ทั้ง KBANK และ ADVANC ตลอดยุค SETSMART
> (n = 1,363 ต่อ symbol) และ 99.9% ในยุค Yahoo
>
> แปลว่า target ของวัน $t$ **reproduce ได้จากไฟล์ feature เอง** และนั่งอยู่ห่างจากแถวของ
> $L_{s,t}$ เพียง 5 แถว กฎ `bar_end <= c_t` จึงไม่ใช่ "แนวปฏิบัติที่ดี" แต่เป็นกำแพง
> กันเฉลยหลุดเพียงชั้นเดียวที่มีอยู่ อุบัติเหตุที่จะเกิดจริงและให้ RMSE ≈ 0:
>
> - `df.groupby('trade_date').last()`
> - `df[df.timestamp <= '16:00']` (กรองด้วย bar-open แทน `bar_end`)
> - `rolling` / `shift` ใด ๆ ที่ทำก่อนกรองด้วย `bar_end`
>
> ต้องผ่าน leakage gates ใน §7.1 ก่อนรายงานผลใด ๆ

ให้ราคาฐานล่าสุดของ symbol $s$ ในวัน $t$ เป็น

$$
\tau^*_{s,t}=\arg\max_{\tau}
\left\{\tau:\operatorname{bar\_end}(x_{s,\tau})\le c_t,\;
\operatorname{available}(x_{s,\tau},c_t)\right\},
\qquad L_{s,t}=close(x_{s,\tau^*_{s,t}})
$$

ในวันปกติ `timestamp(τ*) = 15:40` และ `bar_end(τ*) = 15:50`; จึงต้องเรียกว่า
**close ของแท่ง label 15:40 ซึ่งปิดเวลา 15:50** ไม่ใช่ราคา ณ 15:40 หากแท่งนี้หายให้เลือก
แท่งล่าสุดที่ผ่านเงื่อนไขแบบ dynamic ห้าม hard-code label เวลาเดียวสำหรับทุกวัน

สำหรับ historical backtest ค่า `is_complete` และ `retrieved_at` ยืนยันความสมบูรณ์ ณ เวลา build
แต่ไม่ใช่หลักฐานเวลาที่ bar มาถึงจริงในอดีต ดังนั้น v3 ใช้ `bar_end` เป็น event-time availability
proxy และต้องบันทึก caveat นี้ ส่วน live run ต้องตรวจ arrival time จริงว่าไม่เกิน cutoff เพิ่มเติม

### 3.1 Short session: cutoff แบบ dynamic (มติ 2026-09-01)

**ปัญหาที่กฎนี้แก้:** ถ้า session จบเร็ว (เช่น 12:30) official close จะถูกประกาศราว 12:35–12:40
ซึ่ง **อยู่ก่อน** cutoff คงที่ `15:59` แปลว่ากฎ `bar_end <= c_t` ไม่ได้ห้ามอะไรเลยในวันนั้น
และการ "ทำนาย" กลายเป็นการอ่านเฉลย cutoff จึงต้องขยับตาม session ไม่ใช่ตรึงไว้

**การนิยาม `session_close(t)`:** dataset มีคอลัมน์ `session` ที่แยก `closing_label` (แท่ง ATC)
ออกจาก `morning`/`afternoon` แล้ว จึงนิยามได้โดยตรง

$$
\operatorname{session\_close}(t)=\max\bigl\{\operatorname{bar\_end}(x_{s,\tau}) :
\operatorname{session}(x_{s,\tau})\in\{\text{morning},\text{afternoon}\}\bigr\}
$$

**⚠️ ข้อจำกัดที่ต้องบันทึก:** `official_calendar/` ของ v3 มีเฉพาะ **วันหยุดเต็มวัน**
(`set_holidays_2022_2026.csv`) — ไม่มีตารางเวลาเปิด/ปิด session รายวัน ดังนั้น
`session_close(t)` ต้อง derive จาก bar data ไม่ใช่จาก calendar หากภายหลังมี SET session
calendar ที่ผ่าน point-in-time contract ให้เปลี่ยนไปใช้แหล่งนั้นแทน

**เหตุผลว่าทำไมการ derive จากข้อมูลจริงไม่ใช่ look-ahead:** การรู้ว่าวันนั้นตลาดปิดเร็ว
ถูกใช้เพื่อ **ตัดข้อมูลออก** เท่านั้น ไม่ใช่เพื่อเพิ่มข้อมูล — look-ahead เป็นอันตรายเมื่อมันทำให้
โมเดลเห็นมากกว่าที่ควรเห็น ส่วนกฎนี้ทำให้เห็นน้อยลง จึงเป็นทิศทางที่ conservative เสมอ
(สำหรับ live run ที่ยังไม่รู้ล่วงหน้าว่าจะ halt ต้องมี operational guard แยกต่างหาก
ห้ามให้ pipeline ดึง "official close ล่าสุด" มาโดยอัตโนมัติ)

**การจำแนกและ flag:**

| ประเภท | ตัวอย่างในข้อมูล | cutoff | flag |
|---|---|---|---|
| วันปกติ | ส่วนใหญ่ | `15:59:00` | — |
| session จบเร็ว (halt / circuit breaker / half-day) | `2021-03-31` (จบ 15:40), `2025-03-28` (จบ 14:10) | `session_close − 10 นาที` | `SHORT_SESSION` |
| แท่งขาดกลาง session แต่ปิดปกติ | `2021-05-14`, `2022-04-18` | `15:59:00` (ปกติ) | `DATA_INCOMPLETE` |

แถวที่สามสำคัญ: **จำนวนแท่งน้อยไม่ได้แปลว่า session สั้น** ในข้อมูลมี 15 วันที่แท่ง ≤ 28
แต่มีเพียง 2 วันที่ session จบเร็วจริง กฎนี้ต้อง key จาก `session_close` ไม่ใช่จากจำนวนแท่ง

**ผลข้างเคียงที่ต้องรายงาน:** ในวัน `SHORT_SESSION` ช่วงบอดจะเหลือราว 15–20 นาที เทียบกับ
45–50 นาทีของวันปกติ (§2.1) ทำให้ RMSE ของวันเหล่านั้น **ดูดีเกินจริงอย่างเป็นระบบ**
observation ยังอยู่ใน main evaluation population ตาม §6 แต่ **ต้องรายงาน `SHORT_SESSION`
เป็น slice แยกเสมอ** พร้อมจำนวนวัน เพื่อให้ผู้อ่านหักล้างผลนี้ได้ (prevalence ในข้อมูล
= 2/2,280 = 0.09% จึงไม่บิดเบือน aggregate อย่างมีนัยสำคัญ)

## 4. Target definition

ให้ $P_{s,t}$ คือ daily closing price แบบ raw/unadjusted ของ symbol $s$ ในวันทำการ $t$
จาก `master-prices-v1-1` โดย label มีสองระดับ:

- **Gold label:** `source = setsmart_eod` ตั้งแต่ `2021-01-01` ใช้เป็น official SET
  label สำหรับ training, validation และ test ตามช่วงเวลาที่ protocol อนุญาต
- **Silver label:** `source = yahoo_chart` ก่อนปี 2021 เป็น historical proxy ใช้เพิ่ม
  training history ได้ แต่ห้ามใช้เป็น official validation/test evidence

ทุก sample ต้องเก็บ `label_source` ใน experiment metadata แต่ **ห้ามใช้เป็น predictive
feature โดยไม่มีเงื่อนไข** — ทั้งของวัน $t$ และของวันก่อนหน้า เหตุผล: `label_source` เป็น
provenance ของคำตอบ และเนื่องจากมันเปลี่ยนค่าครั้งเดียวที่ `2021-01-04` มันจึงเทียบเท่ากับ
dummy "ก่อน/หลังปี 2021" ซึ่งใน time-ordered split คือ **indicator ว่าแถวนี้อยู่ train หรือ
validation** ข้อห้ามนี้ครอบคลุม lag, rolling statistic และ interaction ทุกรูปแบบของ
`label_source`

โมเดลทำนาย closing-gap log return จากราคาล่าสุดที่ใช้ได้ $L_{s,t}$:

$$
g_{s,t}=\ln\left(\frac{P_{s,t}}{L_{s,t}}\right)
$$

โมเดลเรียน $g_{s,t}$ และแปลงกลับเป็นราคาก่อนส่ง:

$$
\widehat{P}_{s,t}^{raw} = L_{s,t}\exp(\widehat{g}_{s,t}),
\qquad
\widehat{P}_{s,t} = \operatorname{round}_{2}\!\left(\widehat{P}_{s,t}^{raw}\right)
$$

ราคาที่ส่งคือค่า raw ปัดเป็นทศนิยม 2 ตำแหน่ง **ไม่ snap ลง tick grid** (เหตุผลเชิงปริมาณ
อยู่ใน §5) ค่า $\widehat P^{snap}_{s,t}$ ยังต้องคำนวณและเก็บไว้ในฐานะ diagnostic

เหตุผลที่ใช้ closing-gap return แทน price level หรือ return จากราคาปิดวันก่อน คือ ณ cutoff
โมเดลเห็นการเคลื่อนไหวส่วนใหญ่ของวัน $t$ แล้ว $L_{s,t}$ จึงเป็น forecast origin ที่ตรงกับ
horizon จริง การเรียน gap จาก $L_{s,t}$ แยกเฉพาะความเคลื่อนไหวที่ยังไม่เกิดขึ้นก่อน official
close และป้องกันไม่ให้โมเดลดูดีเพียงเพราะตามระดับราคาปัจจุบันได้

การใช้ raw/unadjusted ทั้งสองฝั่งทำให้ target, baseline และราคาที่ส่งมี price basis เดียวกัน
$P_{s,t-1}$ ยังคงใช้เป็น historical feature และ weak baseline ได้ แต่ไม่ใช่ฐานหลักในการ
แปลง prediction กลับเป็นราคา

**XD/XR ไม่ปนเปื้อน target — มันปนเปื้อน feature (แก้ไข 2026-09-01):** ในวัน XD ทั้ง
$L_{s,t}$ (15:50 ของวันนั้น) และ $P_{s,t}$ (close ของวันนั้น) ต่างก็เป็นราคา ex-dividend
เหมือนกัน ดังนั้น $g_{s,t}=\ln(P_{s,t}/L_{s,t})$ **สะอาดสนิท** ไม่มี jump จากสิทธิ์
สิ่งที่ปนเปื้อนจริงคือ feature ที่ข้ามคืน โดยเฉพาะ $r_{prevclose\rightarrow open}$ ซึ่งมี
jump เทียมขนาด $-\text{div}/P$ ทุกวัน XD เพราะ $P_{s,t-1}$ เป็น cum-dividend ส่วนราคาเปิด
ของวัน $t$ เป็น ex-dividend

ข้อบังคับที่ตามมา:

1. feature ที่ข้ามคืนทุกตัวต้องปรับด้วยเงินปันผล/สิทธิ์ที่ทราบก่อน cutoff หรือใส่
   `dividend_amount` เป็น feature คู่กันเพื่อให้โมเดลแยก jump เทียมออกจากการเคลื่อนไหวจริง
   หากยัง verify ปฏิทิน corporate action ไม่ได้ ให้ตั้ง `XD_UNKNOWN` และ **ห้ามใช้
   overnight feature ในวันนั้น** (fail closed)
2. การรายงาน XD/XR slice ยังต้องทำ แต่เป็น diagnostic ของ feature ไม่ใช่หลักฐานว่า target
   ผิดเพี้ยน
3. ผลข้างเคียง: คำถาม adjusted vs unadjusted ใน §9 **สำคัญน้อยกว่าที่เคยประเมินไว้สำหรับ
   target** (ซึ่งสะอาดทั้งสองแบบ) แต่สำคัญมากสำหรับ feature history

### 4.1 Loss function ต้องตรงกับ metric

โมเดลถูกวัดด้วย RMSE บนราคา (บาท) แต่เรียนบน log return เนื่องจาก
$\partial P_{s,t}/\partial g_{s,t}\approx L_{s,t}$ การ minimize MSE บน $g$ จึงเท่ากับการ
minimize MSE บนราคาที่ **ถ่วงน้ำหนักด้วย $1/L_{s,t}^{2}$** โดยไม่ได้ตั้งใจ

ในข้อมูลจริงราคาวิ่งจากราว 150 ถึง 361 บาท ทำให้ช่วงราคาต่ำถูกให้น้ำหนักมากกว่าช่วงราคาสูง
ประมาณ $(361/150)^2\approx 5.8$ เท่า — โมเดลจะถูกปรับให้เก่งในยุคที่ไม่ใช่ยุคที่ใช้สอบ

**ข้อบังคับ:** เลือกอย่างใดอย่างหนึ่ง และบันทึกไว้ใน run manifest

- **(ก) แนะนำ** — เรียนบน closing gap เชิงเลขคณิตโดยตรง $y_{s,t}=P_{s,t}-L_{s,t}$ (หน่วยบาท)
  แล้ว $\widehat P^{raw}_{s,t}=L_{s,t}+\widehat y_{s,t}$ วิธีนี้ loss ตรงกับ metric พอดี
  ไม่มี Jensen bias และไม่ต้องถ่วงน้ำหนัก
- **(ข)** — เรียนบน $g$ ต่อไป แต่ใส่ sample weight $w_{s,t}=L_{s,t}^{2}$

หาก baseline ตัวใดใช้ทางเลือกต่างจากโมเดล ต้องระบุให้ชัดและอย่าเปรียบเทียบข้ามทางเลือก

(สำหรับผู้ที่จะใช้ (ข): Jensen bias จาก $\exp(\cdot)$ มีขนาด
$\tfrac12\sigma_g^2 L\approx 0.005$ บาท ซึ่งเล็กกว่า tick ราว 200 เท่า — **ไม่ต้องแก้**
อย่าเสียเวลากับมัน)

### 4.2 Training-history candidates

ต้องสร้าง candidate แยกต่อ symbol โดยใช้ feature pipeline และ model budget เดียวกัน:

- **Model A — Full-history primary candidate:** ใช้ MT5 10m feature เต็มช่วงที่ซ้อนทับกับ
  `master-prices-v1-1`; ใช้ Silver label ก่อนปี 2021 และ Gold label ตั้งแต่ปี 2021
- **Model B — Official-only mandatory control:** ใช้เฉพาะช่วงที่มี Gold SETSMART label

**สมมติฐานที่ทดสอบจริง (แก้ไข 2026-09-01):** การเปรียบเทียบนี้ **ไม่ใช่การทดสอบคุณภาพ
label** — G4 ใน §7.1 แสดงว่า Yahoo, SETSMART และ MT5 อยู่บน price basis เดียวกัน
(ข้อควรระวัง: ทั้งสอง label source **ไม่มีวันซ้อนทับกันเลย** — Yahoo ครอบคลุม
`2016-08-25 → 2020-12-30`, SETSMART ครอบคลุม `2021-01-04 → 2026-08-25` — ข้อสรุปเรื่อง
basis จึงเป็นการอนุมานผ่าน MT5 เป็นตัวเชื่อม ไม่ใช่การเทียบตรง)

Model A ต่างจาก Model B พร้อมกัน **สามทาง** และการทดลองนี้แยกทั้งสามออกจากกันไม่ได้:

| | Model A (full history) | Model B (official only) |
|---|---|---|
| label source | Yahoo + SETSMART | SETSMART |
| สัดส่วน session regime A/B (§2.2) | ~74% / 26% | ~57% / 43% |
| market regime ที่ครอบคลุม | รวมโควิด 2020 | ไม่รวม |

ดังนั้นเมื่อรายงานผล **ห้ามสรุปว่า "Yahoo คุณภาพแย่"** เพราะข้อมูลไม่สนับสนุน หาก Model B
ชนะ คำอธิบายที่ตรงกับหลักฐานคือ *ข้อมูลเก่าไม่ generalize มายัง regime ปัจจุบัน* และควร
รายงาน stability slice ตาม `session_schedule_v` ประกอบเพื่อชี้ว่าเป็น session regime
หรือ market regime

**กติกาตัดสิน:** ให้ **SETSMART-only validation** เป็นผู้ตัดสิน ห้ามใช้ test เลือก training
history หาก Full-history ไม่ชนะ Official-only อย่างสม่ำเสมอ ให้เลือก Official-only

**การกู้ power กลับมา:** ยุค Silver มี 1,063 วันต่อ symbol ซึ่งถูกกันออกจาก validation
ทั้งหมด ให้เพิ่ม **secondary validation บนยุค Silver** รายงานแยกต่างหากเพื่อเพิ่ม power
ของการเปรียบเทียบ โดยผลนี้ **ห้ามใช้ override** การตัดสินจาก SETSMART-only validation
ซึ่งยังเป็น primary เพราะตรงกับ label ที่ใช้ให้คะแนนจริง

## 5. Rounding & tick rules

ไฟล์ส่งผลต้องแสดงราคาเป็นทศนิยม 2 ตำแหน่ง เช่น `253.41` tick grid ของ SET ยังจำเป็นต่อ
การอ่านผล (metric ในหน่วย tick) แม้จะไม่ถูกใช้บังคับกับราคาที่ส่ง SET กำหนด tick ตามระดับราคา:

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

ณข้อมูลล่าสุดใน v3 (28 ส.ค. 2026) KBANK ปิดที่ `253.00` และ ADVANC ปิดที่ `361.00` ทั้งคู่
อยู่ในช่วง `200 ถึง < 400` จึงมี tick `1.00` บาท หากราคาข้ามช่วงต้องคำนวณ tick ใหม่แบบ
dynamic ห้าม hard-code tick แยกหุ้น

ข้อควรระวังที่ต้องบันทึก: **KBANK เพิ่งข้ามเส้น 200 กลับขึ้นมา** ทำให้ tick โดดจาก `0.50`
เป็น `1.00` — ตลอดประวัติ KBANK อยู่เหนือ 200 เพียง 304 จาก 2,429 วัน (12.5%) ดังนั้น
metric ที่ normalize ด้วย tick ตลอดประวัติกำลังผสมสอง grid และ **ต้องรายงานแยกตาม tick band**
ห้ามเฉลี่ยรวม

### 5.1 มติ (ปรับปรุง 2026-08-31): ส่งค่า raw 2 ทศนิยม — ไม่ snap ลง tick grid

มติเดิม ("snap ก่อนส่ง และใช้ `RMSE_snap` เป็น primary") ถูกกลับหลังการตรวจเชิงปริมาณ
เหตุผลคือ **tick ใหญ่กว่า signal ที่โมเดลจะหาได้จริง**

การวัดบนข้อมูลจริง ($L$ = close ของแท่ง label `15:40`, $P$ = official close):

| | KBANK | ADVANC |
|---|---:|---:|
| RMSE ของ random-walk baseline (ยุค Gold, n = 1,363) | 0.604 ฿ | 1.122 ฿ |
| RMSE ของ random-walk baseline เฉพาะช่วง tick = 1.00 | 1.098 ฿ (**1.10 tick**) | 1.219 ฿ (**1.22 tick**) |
| สัดส่วนวันที่ $P_{s,t} = L_{s,t}$ พอดี | 37.5% | 35.6% |

RMSE ของ baseline อยู่ที่ราว **1 tick** ดังนั้น edge ของโมเดลที่ระดับ $R^2_{OS}$ = 2–5%
มีขนาดราว **0.1–0.2 tick** ซึ่งน้อยกว่าครึ่ง tick เสมอ และถูก `round()` ปัดทิ้งทั้งหมด

การจำลองบนข้อมูลจริงในช่วง tick = 1.00 (predictor เชิงเส้นที่ตั้ง true $R^2$ ไว้ แล้ววัด
% การลด RMSE เทียบ random walk):

| true $R^2$ | KBANK raw | KBANK snapped | ADVANC raw | ADVANC snapped | วันที่ snapped = RW เป๊ะ |
|---:|---:|---:|---:|---:|---:|
| 2% | +0.98% | **+0.00%** | +1.22% | **+0.18%** | 100% |
| 5% | +2.46% | **−0.40%** | +2.17% | **+0.40%** | 94–97% |
| 10% | +5.61% | +3.30% | +5.12% | +2.16% | 82% |

การ snap กิน gain ไป 60–100% ที่ระดับฝีมือที่เป็นไปได้จริง และจะไม่มีพิษภัยก็ต่อเมื่อ
$R^2 > \sim 20\%$ ซึ่งงานนี้ไปไม่ถึง

ผลพวงที่ร้ายกว่านั้นอยู่ที่ model selection (§8.3): ถ้าใช้ `RMSE_snap` เลือกโมเดล
**candidate แทบทุกตัวจะได้คะแนนเท่ากัน** (82–100% ของวันให้ตัวเลขเดียวกันเป๊ะ) การเลือก
จะถูกตัดสินด้วย noise บนวันไม่กี่วันที่ต่างกัน ซึ่งคือ overfit บน validation ที่มองไม่เห็น

และโจทย์ไม่ได้บังคับ tick grid: ไฟล์ส่งเป็นทศนิยม 2 ตำแหน่ง คะแนนคือ RMSE และไม่มีการส่ง
คำสั่งซื้อขายจริง เหตุผล "market realism" จึงไม่มีน้ำหนักพอจะแลกกับการเสีย signal ทั้งหมด

### 5.2 สิ่งที่ยังบังคับเรื่อง tick

- artifact ภายในต้องเก็บทั้ง `predicted_close` (= raw 2 ทศนิยม, **ค่าที่ส่งจริง**) และ
  `predicted_close_snap` ทุกแถว เพื่อ audit
- ต้องรายงาน `RMSE_snap` เป็น diagnostic เสมอ ควบคู่ `RMSE_raw`
- **tick band ต้องเลือกจาก $L_{s,t}$** ซึ่งทราบก่อน cutoff — ห้ามเลือก band จาก actual close
  เพราะนั่นคือ leakage; ต้องล็อกวิธีเลือก band ไว้วิธีเดียวและเขียนใน implementation note
- จะกลับไป snap ก่อนส่งได้ก็ต่อเมื่อพิสูจน์บน **validation** ว่า `RMSE_snap < RMSE_raw`
  แยกต่อ symbol และต้อง pre-register เงื่อนไขนี้ก่อนดูผล

## 6. Edge cases

| สถานการณ์ | วิธีจัดการ | ผลต่อการรายงาน |
|---|---|---|
| วันหยุดตลาด | ไม่สร้าง prediction และไม่สร้าง synthetic row | ไม่นับเป็น missing prediction |
| ตลาดปิดครึ่งวัน / halt ทำให้ session จบเร็ว | เลื่อน cutoff เป็น `session_close − 10 นาที` ตาม §3.1 แล้วใช้ normal protocol ทุกอย่างตามเดิม; flag `SHORT_SESSION` | **อยู่ใน main population** และรายงาน `SHORT_SESSION` เป็น slice แยก (ช่วงบอดสั้นกว่าปกติ 3 เท่า) |
| วัน XD/XR | รวมใน metric หลัก; ตรวจปฏิทิน corporate action ก่อน blind window 26 ก.ย.–25 ต.ค. 2026 และใส่ event flag | รายงาน aggregate และ XD/XR slice แยก |
| หุ้น halt / SP | ถ้าไม่มี official close ให้ไม่ส่งค่าปลอม; ถ้ามี close ให้ส่งตาม protocol พร้อม flag | รายงานจำนวนวันและ metric ของ halt/SP แยก |
| ติด ceiling/floor | ยังคงใช้ official close ถ้ามี; ห้าม clip prediction เพื่อซ่อน error | รายงานเป็น stress slice แยก |
| ไม่มีการซื้อขายทั้งวัน | ไม่ forward-fill OHLC; หากโจทย์ยังบังคับส่งและมี $P_{s,t-1}$ ให้ใช้ fallback | นับใน score ตามกติกาอาจารย์และรายงาน fallback แยก |
| ข้อมูลมาไม่ครบ ณ cutoff | fail closed สำหรับ feature ที่ไม่สมบูรณ์และใช้ fallback hierarchy พร้อม flag `DATA_INCOMPLETE` | นับใน score และรายงาน operational/fallback rate แยก |
| ราคาปิดออกช้ากว่าปกติ | prediction ต้องถูกสร้างก่อน 16:00 ตามข้อมูลที่มี; join official label ภายหลังเมื่อพร้อม | บันทึก `label_pending` และไม่ถือเป็น model failure |

fallback hierarchy สำหรับทุกวันที่โจทย์บังคับส่ง prediction คือ:

1. ใช้ primary model เมื่อ feature-completeness gate ผ่าน
2. หาก model input ไม่ผ่านแต่มี $L_{s,t}$ ให้ใช้ random-walk fallback
   $\widehat P_{s,t}=L_{s,t}$
3. หากไม่มี intraday bar ที่ใช้ได้แต่มี $P_{s,t-1}$ ให้ใช้ previous-close fallback
4. ไม่สร้าง prediction เฉพาะกรณีที่กติกาอาจารย์ไม่ต้องการ row หรือไม่มี official close
   สำหรับประเมินจริง

**กฎเดียวที่ใช้ทั้ง §6:** ทุก observation ที่มี official close อยู่ใน main evaluation population
เสมอ สิ่งที่เปลี่ยนตามสถานการณ์คือ **cutoff และ flag ไม่ใช่การมีอยู่ของแถว** ห้ามตัด
observation ออกเพราะเป็น operational failure, session ผิดปกติ หรือเพราะ fallback ทำงาน
วันเดียวที่ไม่มีแถวคือวันที่ไม่มี official close ให้ประเมิน (วันหยุด, SP ทั้งวัน) ต้องรายงาน
prediction coverage, fallback rate และ slice ของทุก flag เพิ่มเสมอ

## 7. Evaluation protocol

### 7.1 Leakage gates (บังคับ — ต้องผ่านก่อนรายงานตัวเลขใด ๆ)

Gate ทั้งสามต้องรันเป็น automated test ใน CI ของ pipeline และผลต้องถูกบันทึกใน run manifest
พร้อม RUN_ID **ห้ามรายงาน metric ใด ๆ จาก run ที่ gate ไม่ผ่าน**

**G1 — Cutoff assertion (กันการกรองผิดคอลัมน์)**

ทุกแถวที่เข้า feature builder ต้องผ่านทั้งสองเงื่อนไข assert ที่ขอบเขตของ builder
ไม่ใช่ใน notebook และต้องล้มเป็น error ไม่ใช่ warning

```text
# (1) cutoff แบบ dynamic ตาม §3.1 — วันปกติได้ 15:59:00, วัน SHORT_SESSION ได้ session_close-10m
assert (df["bar_end"] <= cutoff_of(df["trade_date"])).all()

# (2) แท่ง ATC คือเฉลย ห้ามผ่านไม่ว่าเวลาใด
assert (df["session"] != "closing_label").all()
```

เงื่อนไข (2) **ไม่ซ้ำซ้อนกับ (1)** และเป็นจุดที่พลาดง่ายที่สุด: ในวันที่ตลาด halt ตอน 14:10
แท่ง `closing_label` จะมี `bar_end` ราว `14:20` ซึ่ง **น้อยกว่า `15:59:00`** ถ้าใช้ cutoff
คงที่ เงื่อนไข (1) เพียงอย่างเดียวจะปล่อยเฉลยผ่าน การใช้ cutoff แบบ dynamic ของ §3.1 ปิดช่องนี้
ได้ในทางทฤษฎีอยู่แล้ว แต่ (2) เป็น defence-in-depth ที่ราคาถูกและไม่พึ่งความถูกต้องของ
`session_close(t)` เหตุผลเชิงปริมาณอยู่ในกล่องเตือนของ §3 (แท่ง `16:30` = เฉลย 100%)

**G2 — Invariance test (gate ที่จับ leak ได้จริงข้อเดียว)**

ป้อนข้อมูลของวันเดียวกันสองชุดเข้า feature builder:

- ชุด **FULL** — ทุกแถวของวันนั้นรวมแท่งหลัง cutoff (`15:50`, `16:00` … `16:30`)
- ชุด **TRUNCATED** — ลบแถวที่ `bar_end > c_t` ทิ้งก่อนป้อน

feature vector ที่ออกมาต้อง **เท่ากันทุก bit** (`pd.testing.assert_frame_equal`, ไม่มี
tolerance) หากต่างกันแม้แถวเดียว แปลว่ามี code path ที่แตะข้อมูลหลัง cutoff — เป็น
blocking failure ต้องรันบนอย่างน้อย 200 วันสุ่มต่อ symbol และรันซ้ำทุกครั้งที่แก้ feature

**G3 — Label-identity detector (กัน feature ที่กลายเป็นเฉลย)**

สำหรับทุก feature $f$ และทุก symbol ตรวจว่า

$$
\Pr\!\left[\,\left|f_{s,t}-P_{s,t}\right| < 10^{-9}\,\right] \le 5\%
\quad\text{และ}\quad
\left|\operatorname{corr}\!\left(f_{s,t},\,g_{s,t}\right)\right| \le 0.60
$$

เกณฑ์ที่สองคือ soft gate: ถ้าเกิน ให้หยุดและ audit ก่อน ไม่ใช่ล้มอัตโนมัติ เพราะ
$g_{s,t}$ ของ 45–50 นาทีข้างหน้าไม่ควรมี feature ใดอธิบายได้ขนาดนั้น — correlation สูง
คือสัญญาณของ leak ก่อนจะเป็นสัญญาณของฝีมือ

**G4 — Basis reconciliation (verified แล้ว ต้องรันซ้ำทุก data refresh)**

ตรวจแล้วเมื่อ 2026-08-31 และ **ผ่าน**: close ของแท่ง `16:30` ตรงกับ official daily close
100.0% (SETSMART, n = 1,363/symbol) และ 99.9% (Yahoo) แปลว่า MT5 feature กับ SETSMART label
อยู่บน price basis เดียวกันแบบ raw/unadjusted และ Silver label ก็อยู่บน basis เดียวกันผ่าน
MT5 เป็นตัวเชื่อม gate นี้ต้องรันซ้ำทุกครั้งที่ dataset ถูก rebuild — ถ้าวันใดหลุดต่ำกว่า
99% ให้ถือว่า target definition ใน §4 ใช้ไม่ได้จนกว่าจะสอบสวนเสร็จ

### 7.2 บทบาทของ blind window: สาธิต ไม่ใช่พิสูจน์

Blind window `26 ก.ย. – 25 ต.ค. 2026` มีวันทำการประมาณ 21 วัน (หัก 13 และ 23 ต.ค. เหลือ ~19)
การจำลอง one-sided Diebold–Mariano test ที่ $\alpha = 0.05$ บน $N = 21$ ให้ statistical power:

| true $R^2$ ของโมเดลเทียบ random walk | power ที่จะตรวจพบได้ |
|---:|---:|
| 2% | 10% |
| 5% | 14% |
| 10% | 18% |

อ่านตรง ๆ: **ต่อให้โมเดลเก่งจริง มีโอกาส 82–90% ที่หน้าต่างนี้จะพิสูจน์ไม่ได้** และในทาง
กลับกัน หากโมเดลชนะใน 21 วันนั้น ก็ไม่ใช่หลักฐานว่ามีฝีมือเช่นกัน

ดังนั้น v3 กำหนดบทบาทให้ชัด:

1. **Blind window = demonstration of the frozen pipeline** — พิสูจน์ว่า pipeline ที่ freeze
   แล้วรันได้ตรงเวลา ทุกวัน ไม่มี leak ไม่มี manual intervention และให้ coverage ครบ
   ตัวเลขที่รายงานจากหน้าต่างนี้ต้องมาพร้อมคำว่า *underpowered* เสมอ
2. **Validation (หลักร้อยวัน) = ที่เดียวที่ตัดสินว่า ML มีประโยชน์หรือไม่** การเปรียบเทียบ
   Model A/B และการตัดสินว่าจะส่งโมเดลหรือส่ง random walk เกิดขึ้นที่นี่เท่านั้น
3. ห้ามใช้ผลของ blind window ย้อนกลับไปเลือกโมเดล feature หรือ hyperparameter ไม่ว่า
   ผลจะออกมาอย่างไร

ต้อง **pre-register ก่อน 12 ก.ย. 2026** ว่าจะรายงานตัวเลขชุดใดบ้างจากหน้าต่างนี้ พร้อม
เกณฑ์ตัดสินที่เขียนเป็นตัวเลข และเก็บไฟล์ pre-registration ไว้ใน repo พร้อม commit hash

## 8. Evaluation ตามที่อาจารย์กำหนด

อาจารย์กำหนด **RMSE เป็น primary metric** โดย `KBANK` และ `ADVANC` ใช้คนละโมเดล
และคำนวณ metric แยกกัน ไม่ pool prediction หรือ error ข้าม symbol ให้ $D_s$ เป็นวันประเมิน
ของ symbol $s$ และให้ $e_{s,t}=\widehat P_{s,t}-P_{s,t}$

$$
RMSE_s
=
\sqrt{\frac{1}{|D_s|}\sum_{t\in D_s}
\left(\widehat P_{s,t}-P_{s,t}\right)^2},
\qquad
\widehat P_{s,t}=\operatorname{round}_2\!\left(\widehat P^{raw}_{s,t}\right)
$$

`RMSE_raw` (คำนวณจากราคาที่ส่งจริง = raw 2 ทศนิยม) เป็นค่าหลักทั้งสำหรับรายงานผลและสำหรับ
เลือกโมเดล ต้องรายงาน `RMSE_snap` เพิ่มเป็น diagnostic ของผลกระทบจาก tick grid **แต่ห้าม
ใช้ `RMSE_snap` เป็นเกณฑ์เลือกโมเดล** เพราะมันบีบ candidate ส่วนใหญ่ให้ได้คะแนนเท่ากัน
(§5.1)

### 8.1 Required baselines

ทุก baseline ต้องใช้ information cutoff, fallback population, rounding convention (raw 2 ทศนิยม)
และ evaluation dates เดียวกับโมเดล และ fit แยกต่อ symbol

1. **Random walk / last eligible price — strong primary baseline**

   $$
   \widehat P^{RW}_{s,t}=L_{s,t}
   $$

2. **Historical intraday drift**

   $$
   g_{s,t}=\ln(P_{s,t}/L_{s,t}),\qquad
   \bar g_s^{train}=\frac{1}{N_s}\sum_{t\in train}g_{s,t}
   $$

   $$
   \widehat P^{drift}_{s,t}=L_{s,t}\exp(\bar g_s^{train})
   $$

   ค่า drift ต้อง estimate จาก training data เท่านั้นและ freeze ภายใน evaluation fold ห้าม
   คำนวณใหม่ด้วย validation/test label

3. **OLS closing-gap baseline**

   $$
   \widehat g_{s,t}
   =
   \beta_{0,s}
   +\beta_{1,s}r_{prevclose\rightarrow open}
   +\beta_{2,s}r_{open\rightarrow L}
   +\beta_{3,s}r_{last30m}
   +\beta_{4,s}range_{intraday}
   +\beta_{5,s}realizedVolatility_{intraday}
   $$

   OLS core ใช้ price/OHLC-derived features เท่านั้น `r_SET` ยังใช้ไม่ได้จนกว่าจะมี
   SET intraday source ที่ผ่าน point-in-time contract และ `VolumeRatio` ใช้ได้เฉพาะ
   pre-registered ablation หลัง volume scale/regime gate ผ่าน

   **นิยามที่ผูกมัด (ต้อง reproduce ได้ 100% ไม่งั้นไม่ใช่ baseline):** ให้ $B_t$ คือเซตของ
   bar ที่ผ่าน §3 (`bar_end <= c_t`, `session != closing_label`) เรียงตามเวลา และ
   $O_{s,t}=open$ ของ bar แรกใน $B_t$ ที่มี `session ∈ {morning, afternoon}` (ไม่ใช่แท่ง
   auction ก่อนเปิด และไม่ใช่ราคาเปิดจาก daily file)

   | ตัวแปร | นิยาม |
   |---|---|
   | $r_{prevclose\rightarrow open}$ | $\ln\bigl(O_{s,t}/P_{s,t-1}\bigr)$ — **ต้องปรับ XD/XR ตาม §4** |
   | $r_{open\rightarrow L}$ | $\ln\bigl(L_{s,t}/O_{s,t}\bigr)$ |
   | $r_{last30m}$ | $\ln\bigl(L_{s,t}/C^{(-3)}_{s,t}\bigr)$ โดย $C^{(-3)}$ = close ของ bar ที่อยู่ก่อน $\tau^*$ ไป 3 แท่ง (30 นาทีของเวลาซื้อขาย ข้ามพักกลางวัน ไม่ใช่ 30 นาทีนาฬิกา) |
   | $range_{intraday}$ | $\bigl(\max_{B_t} high-\min_{B_t} low\bigr)/L_{s,t}$ |
   | $realizedVolatility_{intraday}$ | $\sqrt{\sum_{\tau\in B_t}\bigl(\ln(c_\tau/c_{\tau-1})\bigr)^2}$ — ผลรวมของ squared 10m log return ภายในวัน **ไม่ annualize** และ **หารด้วย $\sqrt{|B_t|}$** เพื่อให้เทียบข้าม session regime §2.2 ได้ |

   ทุกตัวใช้ bar 10m เท่านั้น หาก $|B_t| < 12$ ให้ถือว่า feature ไม่สมบูรณ์และเข้า fallback
   hierarchy ตาม §6 พร้อม flag `DATA_INCOMPLETE`

$P_{s,t-1}$ ต้องรายงานเป็น weak reference baseline เพิ่มได้ แต่การตัดสินว่า ML มีประโยชน์
ต้องเทียบกับ strong random-walk baseline $L_{s,t}$

### 8.2 Required metric panel

นอกจาก primary `RMSE_raw` ต้องรายงานต่อ model และต่อ symbol:

- **Magnitude:** `RMSE_snap` (diagnostic), MAE, median absolute error, MAPE บน price level,
  mean error/bias, P90/P95 absolute error และ maximum absolute error
- **Market-grid:** RMSE/MAE ในหน่วย tick, exact-tick accuracy, within-one-tick accuracy
  และ within-two-tick accuracy
- **Relative skill:** out-of-sample RMSE skill เทียบ random walk

  $$
  R^2_{OS,s}
  =
  1-
  \frac{\sum_{t\in D_s}(P_{s,t}-\widehat P_{s,t})^2}
       {\sum_{t\in D_s}(P_{s,t}-L_{s,t})^2}
  $$

  ค่า $R^2_{OS,s}>0$ หมายถึงโมเดลชนะ last-eligible-price baseline; ห้ามใช้ ordinary
  price-level $R^2$ เป็นหลักเพราะระดับราคาที่ persistent อาจทำให้ค่าดูสูงเกินจริง
  **$\widehat P_{s,t}$ ในสูตรนี้คือราคาที่ส่งจริง (raw ปัด 2 ทศนิยม)** ให้ตรงกับ primary
  metric เสมอ หากรายงานเวอร์ชัน snapped ต้องติดป้าย $R^2_{OS}$-snap แยกชัดเจน
- **Diagnostics:** Pearson/Spearman correlation ของ predicted กับ actual closing gap,
  prediction coverage และ fallback rate
- **Directional accuracy (นิยามแบบ 3 คลาส บังคับ):** ในข้อมูลจริง **32–39% ของวันมี
  $P_{s,t}=L_{s,t}$ พอดี** (ราคาปิดเท่ากับราคา 15:50) การวัดทิศทางแบบ 2 คลาสจึงนิยามไม่ได้
  บนหนึ่งในสามของกลุ่มตัวอย่าง ให้ใช้

  $$
  \operatorname{dir}(x)=
  \begin{cases}
  +1 & x > +\theta_s\\
  0 & |x| \le \theta_s\\
  -1 & x < -\theta_s
  \end{cases}
  \qquad \theta_s=\tfrac12\,\operatorname{tick}(L_{s,t})
  $$

  แล้วรายงานสามค่า: (1) 3-class accuracy บนทุกวัน (2) **2-class accuracy เฉพาะวันที่
  actual $\ne 0$** ซึ่งเป็นตัวที่บอกฝีมือจริง (3) สัดส่วนวันที่ actual = flat พร้อม
  confusion matrix $3\times3$ เต็ม ห้ามรายงานเฉพาะค่าแรกเพราะมันวัดแค่ว่าโมเดลทายศูนย์เก่งแค่ไหน
- **Stability slices (บังคับทุก flag):** แยกปี, `session_schedule_v` (A/B ตาม §2.2),
  `SHORT_SESSION` (§3.1), XD/XR, halt/SP, ceiling/floor, `DATA_INCOMPLETE` และ tick band
  (§5) — ทุก slice ต้องรายงานจำนวนวันคู่กับ metric เสมอ

MAPE ใช้กับ price level เท่านั้น ไม่ใช้กับ return ที่ actual อาจใกล้ศูนย์ MAE มีหน่วยเป็นบาท
ส่วน tick-normalized error ต้องคำนวณด้วย tick size ของ observation นั้นแบบ dynamic

ให้รายงาน **paired bootstrap 95% confidence interval** ของผลต่าง RMSE และ $R^2_{OS,s}$
เทียบ random walk โดย resample หน่วยเป็น `trade_date`

หมายเหตุเชิงวิธี (แก้ไข 2026-09-01): evaluation population มี **1 แถวต่อวันต่อ symbol**
อยู่แล้ว จึงไม่มี intraday row ให้ต้องกัน และ "block" ตาม `trade_date` ก็ยุบเป็น i.i.d.
bootstrap ธรรมดา — เหตุผลเดิมที่ว่า "ไม่ใช่สุ่ม intraday bar" เป็น non-sequitur

dependence ที่ต้องรักษาจริงมีสองอย่าง:

1. **paired** — resample วันเดียวกันให้ทุกโมเดลที่กำลังเปรียบเทียบ เพื่อให้ผลต่างของ error
   ถูกคำนวณบนวันชุดเดียวกัน
2. **ข้าม symbol** — error ของ KBANK และ ADVANC ในวันเดียวกันสัมพันธ์กันผ่าน market factor
   ดังนั้นเมื่อใดที่รายงานตัวเลขระดับพอร์ตหรือเปรียบเทียบสองหุ้นพร้อมกัน ต้อง resample
   `trade_date` **พร้อมกันทั้งสอง symbol** (metric หลักยังแยกต่อ symbol ตาม §8)

หากภายหลังพบ autocorrelation ของ squared error ข้ามวันอย่างมีนัยสำคัญ ให้เปลี่ยนเป็น
moving-block bootstrap พร้อมระบุความยาว block และเหตุผลไว้ใน run manifest

### 8.3 Selection boundary

ให้ SETSMART-only validation เป็นผู้ตัดสิน Model A Full-history เทียบกับ Model B Official-only
และใช้ `RMSE_raw` แยกต่อ symbol เป็นเกณฑ์หลัก ห้ามใช้ test เลือก training history,
feature, model หรือ hyperparameter

**Null hypothesis: random walk ชนะ** — จากผลของ V1 และ V2 baseline ชนะมาแล้วทั้งสองรอบ
v3 จึงตั้งต้นว่า $\widehat P^{RW}_{s,t}=L_{s,t}$ คือคำตอบที่จะส่ง และ **ภาระพิสูจน์อยู่ที่
โมเดล** ไม่ใช่ที่ baseline

**เกณฑ์ตัดสินที่ pre-register ไว้ (แยกต่อ symbol ห้ามแก้หลังเห็นตัวเลข):**

| เงื่อนไขบน SETSMART-only validation | ผลลัพธ์ |
|---|---|
| ขอบล่างของ 95% CI ของ $R^2_{OS,s}$ > 0 | ส่งโมเดล |
| CI คร่อม 0 (ผลต่างอยู่ใน noise) | **ส่ง random walk** — ไม่ใช่ tie-break ด้วยค่ากลาง |
| ขอบบนของ CI < 0 | ส่ง random walk |

หากผลของสอง symbol ขัดกัน ให้ตัดสินแยกหุ้น — KBANK อาจส่งโมเดลขณะที่ ADVANC ส่ง random walk
ได้ เพราะ §1 กำหนดให้แยกโมเดลต่อ symbol อยู่แล้ว

**Validation-reuse budget (บังคับ):**

- จำนวน configuration ที่ประเมินบน validation ได้ **ไม่เกิน 20 ต่อ symbol** (นับรวมทุก
  feature set × model class × hyperparameter setting) ต้องประกาศรายการก่อนรันครั้งแรก
- ทุกครั้งที่แตะ validation ต้องบันทึกลง `validation_ledger.csv` (RUN_ID, config hash,
  timestamp, metric ที่ได้) — ledger นี้ commit เข้า repo และห้ามแก้ย้อนหลัง
- เมื่อใช้ครบ budget แล้วยังไม่ได้ผู้ชนะ **ให้ส่ง random walk** ห้ามขอ budget เพิ่ม
- ห้าม refit หรือปรับ feature หลังเห็นผล validation ครั้งสุดท้าย (บทเรียนจาก V2)

**Sealed test:** blind window รันครั้งเดียวด้วย artifact ที่ freeze แล้ว และผลของมัน
ห้ามย้อนกลับมาเปลี่ยนอะไรทั้งสิ้น (§7.2)

รายละเอียด split และ refit schedule สงวนไว้สำหรับ protocol ของ v3

## 9. Decisions and open questions to instructor

| คำถาม | ทำไมสำคัญ | สมมติฐานที่ใช้ไปก่อน | คำตอบ | วันที่ได้คำตอบ |
|---|---|---|---|---|
| ทำนาย official close ของวัน T หรือ T+1? | เปลี่ยน horizon, label join และเวลาที่ส่ง | วัน T; ต้องส่งก่อน 16:00 ของวันเดียวกัน | **วัน T เดียวกัน** | 2026-08-31 (owner ยืนยัน) |
| ใช้ intraday ของวันนั้นได้ไหม? | มีผลต่อ leakage และ feature set; ถ้าตอบว่าไม่ได้ horizon จะกระโดดจาก 45–50 นาที เป็น ~24 ชม. (§2.1) | ได้เฉพาะ bar ที่ `bar_end <= c_t` | **ใช้ได้ทุกอย่างที่เกิดก่อนเวลาส่ง; cutoff ปกติ = `15:59:00`** — §3 คงเดิม ไม่ต้องใช้ contingency | 2026-09-01 (owner ยืนยัน; ยังควรขอ instructor confirm เป็นลายลักษณ์อักษร) |
| ราคาที่ตัดสินเป็น adjusted หรือ unadjusted? | เปลี่ยนความหมายของ target และ baseline; หลัง §4 (H5) มีผลต่อ **feature** เป็นหลัก ไม่ใช่ต่อ target | raw/unadjusted ทั้ง $P_{s,t}$, $L_{s,t}$ และ $P_{s,t-1}$ | **raw/unadjusted ตามสมมติฐาน** | 2026-09-01 (อาจารย์ยืนยัน) |
| วัน XD/XR นับรวมในการประเมินไหม? | ราคากระโดดจากสิทธิ์อาจทำให้ metric เปลี่ยนมาก | รวมใน main score และรายงาน slice แยก | **รวมใน main score + slice แยก ตามสมมติฐาน** — ทำให้ข้อบังคับเรื่อง overnight feature ใน §4 (H5) เป็น load-bearing | 2026-09-01 (อาจารย์ยืนยัน) |
| อาจารย์ใช้ metric ใดเป็นคะแนนหลัก? | RMSE, MAE และ MAPE ให้ลำดับ model ต่างกัน | `RMSE_raw` บนราคาที่ส่ง (2 ทศนิยม ไม่ snap) เป็นหลัก; `RMSE_snap` และ metric อื่นเป็น diagnostic — ดู §5.1 | **RMSE** | 2026-08-31 (owner แจ้งเกณฑ์อาจารย์) |
| metric รวมสองหุ้นหรือไม่? | มีผลต่อ model selection และ weighting | แยก model และ metric ต่อ symbol | **แยก KBANK/ADVANC คนละโมเดลและ metric** | 2026-08-31 (owner ยืนยัน) |
| official close label ต้องมาจาก source ใดโดยตรง? | v3 เป็น MT5-derived และไม่ใช่ official SET feed | SETSMART เป็น Gold label; Yahoo ก่อนปี 2021 เป็น Silver training proxy | **SETSMART = Gold, Yahoo = Silver ตามสมมติฐาน** — สอดคล้องกับ G4 (§7.1) และ §4.2 | 2026-09-01 (อาจารย์ยืนยัน) |
| วัน half-day ให้ใช้ cutoff ปกติหรือ protocol แยก? | cutoff 15:59 อาจอยู่หลังตลาดปิดจริง = อ่านเฉลย | — | **เลื่อน cutoff เป็น `session_close − 10 นาที` และเก็บ observation ไว้ใน main population พร้อม flag `SHORT_SESSION`** — implement ใน §3.1, §6, §7.1 G1 | 2026-09-01 (owner ตัดสิน) |

## 10. Review backlog

รายการทั้งหมดจาก quantitative review 2026-08-31 **ปิดครบแล้ว** เมื่อ 2026-09-01

| # | ประเด็น | ปิดที่ |
|---|---|---|
| B1 | tick snapping ฆ่า signal | §5.1, §5.2, §4, §8, §8.2, §8.3 |
| B2 | แท่ง `16:30` = เฉลย อยู่ในไฟล์ feature | §3 (กล่องเตือน), §7.1 G1–G4 |
| B3 | §7 เป็นหัวข้อว่าง | §7.1, §7.2 |
| B4 | blind window ไม่มี statistical power | §7.2 |
| H1 | blind window 36–41 → 45–50 นาที | §2.1 |
| H2 | structural break `2024-03-25` | §2.2 |
| H3 | ราคา/tick band ผิดและ KBANK ข้าม 200 | §5 |
| H4 | สมมติฐาน Gold/Silver ไม่ตรงข้อมูล | §4.2 |
| H5 | XD/XR ปนเปื้อน feature ไม่ใช่ target | §4 |
| H6 | half-day ขัดกันเอง + leak | §3.1, §6, §9 |
| H7 | loss ไม่ตรง metric | §4.1 |
| H8 | directional accuracy บนวัน zero-gap | §8.2 |
| M1 | block bootstrap ไม่มี block | §8.2 |
| M2 | tick band ambiguity | §5.2 |
| M3 | แท่ง `15:55` ที่ไม่มีจริง | §3 |
| M4 | fallback ไม่เคยถูกทดสอบ | §6 |
| M5 | นิยาม feature ของ baseline | §8.1 |
| M6 | `label_source` loophole | §4 |
| M7 | $R^2_{OS}$ price basis | §8.2 |
| M8 | validation-reuse budget | §8.3 |
| M9 | null hypothesis = random walk ชนะ | §8.3 |
| M10 | `data_contract_version` | front matter |
| M11 | blocker ที่ยังไม่มีคำตอบ | §9 (ปิดแล้ว 2026-09-01) |

**คำถามใน §9 ปิดครบทั้ง 8 ข้อแล้ว (2026-09-01)** — สามข้อสุดท้ายได้คำตอบตรงกับสมมติฐานที่ใช้
ไปก่อนทุกประการ จึงไม่มีส่วนใดของเอกสารต้องแก้ตาม

เอกสารพร้อม freeze ตามกำหนด 2026-09-12 งานที่เหลือเป็นการ implement ตามสเปกนี้ ไม่ใช่การ
แก้สเปก โดยลำดับความสำคัญคือ leakage gates §7.1 (G1–G4) ต้องรันผ่านก่อนรายงานตัวเลขใด ๆ

### References

- [SET Trading Hours](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)
- [SET Opening and Closing Price Calculation](https://www.set.or.th/en/market/information/trading-procedure/opening-closing-price-calculation)
- [SET Price Bands & Tick Sizes](https://www.set.or.th/en/market/information/trading-procedure/price-bands-and-tick-sizes)
- [Task 3 README](../README.md)
- [master-data-10m-v3 README](../../../data/final_data/master-data-10m-v3/README.md)
