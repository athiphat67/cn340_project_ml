---
version: task3-v3
part_of: 03_protocol_task3_v3.md
section: "6"
author: Codex (drafted with Big)
owner: Big
last_updated: 2026-09-01
status: DRAFT — awaiting owner + Claude Opus Max review
---

# Task 3 v3 — Protocol Section 6 · Walk-Forward Validation, Purge/Embargo & Refit Schedule

> แยกออกจาก [`03_protocol_task3_v3.md`](03_protocol_task3_v3.md) เมื่อ 2026-09-01 เพื่อลดขนาดไฟล์หลัก ·
> **เนื้อหาไม่เปลี่ยน** เลขหัวข้อยังเป็น 6.x เหมือนเดิม อ้างอิงเดิมใช้ได้ทั้งหมด ·
> normative authority ของข้อ 6 อยู่ที่ไฟล์นี้ · governance/freeze rule ยังอยู่ข้อ 1 ในไฟล์หลัก

### 6. Walk-Forward Validation, Purge/Embargo & Refit Schedule

> **สถานะ: `M6 IMPLEMENTED`** — scheme, fold table, purge, embargo, fit-block
> refit schedule, as-of assertion, sealed/deployment refit, registry artifact และ ban list มี implementation แล้ว ·
> owner อนุมัติ clarification ข้อ 6.14 แล้วว่า fit block เป็นหน่วย fit และ fold เป็นหน่วยประเมิน;
> ถ้อยคำข้อ 2.5, 4.8 และ 5.2/5.11 sync แล้ว · registry สร้างเมื่อ `2026-09-02` และ
> `T10-G3/G4` ระดับ M6 ผ่าน · normative section ยังคงรอ Claude Opus Max review ก่อน freeze

ข้อ 3 ตอบว่า *แถวไหนอยู่ split ใด* · ข้อ 4–5 ตอบว่า *ค่าในแถวถูกสร้างอย่างไรและมีค่าอะไรบ้าง* ·
ข้อ 6 ตอบว่า **แถวไหนถูกใช้ fit, แถวไหนถูกใช้ให้คะแนน, สองอย่างนี้ถูกคั่นด้วยอะไร และโมเดลถูก fit
ใหม่เมื่อไร** · หัวข้อนี้เป็นเจ้าของ fold table, purge, embargo, refit cadence, as-of rule และ
fold registry artifact · metric และการรวมผลอยู่ในข้อ 8 · CI/test อยู่ในข้อ 9 · gate ที่บังคับกฎ
เหล่านี้อยู่ในข้อ 10 · การนับ budget อยู่ในข้อ 11

วันทำการทุกตัวในหัวข้อนี้นับจาก pinned artifacts I1–I3 เมื่อ `2026-09-01` โดยใช้เฉพาะ date-level
metadata (`trade_date`, `symbol`, `session`) ตามเงื่อนไขเดียวกับข้อ 3 · **ยังไม่มีการเปิดค่า target
หรือ feature รายแถว**

#### 6.1 Inherited constraints

fold table ไม่ใช่พารามิเตอร์อิสระ · หัวข้อก่อนหน้าตรึงเงื่อนไขไว้แล้ว 12 ข้อ และข้อ 6 มีหน้าที่
หาการออกแบบที่ผ่านครบทุกข้อพร้อมกัน ไม่ใช่เลือกตามความสะดวก:

| ID | ข้อบังคับที่รับมา | ที่มา | ข้อ 6 ทำตามที่ |
|---|---|---|---|
| C1 | จำนวน fold = **3** เพราะ gate ใช้ "บวกอย่างน้อย 2/3 folds" และ leave-best-fold-out | ข้อ 2.4, 2.6, 2.8 (`H-R1`) | 6.3 |
| C2 | fold ทั้งหมดอยู่ใน `S1_GOLD_DEV` เท่านั้น · time-ordered · ไม่ทับซ้อน | ข้อ 3.7, 3.8 | 6.3 |
| C3 | ต้องมี fold ที่เป็น `session_schedule_v = B` ล้วนอย่างน้อยหนึ่ง fold | ข้อ 3.8 | fold 2 และ 3 |
| C4 | embargo กินเข้าไปฝั่ง train เท่านั้น · ห้ามลดจำนวนวัน validation/sealed | ข้อ 3.8 | 6.6 |
| C5 | $N^{\min}_{train}\ge 12\lvert F_s\rvert$ ทุกหน่วยการ fit และทุก candidate | ข้อ 5.11 | 6.4 |
| C6 | learned transform fit จาก train ของหน่วยนั้นเท่านั้น และ refit ใหม่ทุกหน่วย | ข้อ 4.8, 5.2 L5 | 6.7 |
| C7 | training population ตัดแถว `FALLBACK_*` · evaluation population ไม่ตัด | ข้อ 4.9 | 6.4, 6.13 |
| C8 | Model A/B ใช้ development window และชุดวัน validation เดียวกันเป๊ะ | ข้อ 3.7 | 6.3, 6.7 |
| C9 | control/treatment ของ ablation ใช้ fold, วัน และ population ชุดเดียวกัน | ข้อ 2.6 | 6.3 |
| C10 | `S2_SEALED` เปิดครั้งเดียว · prediction file ต้องสร้างและ hash **ก่อน** แตะ label | ข้อ 3.9 | 6.10 |
| C11 | ขอบเขต fold กำหนดต่อ `trade_date` และเหมือนกันทั้งสอง symbol | ข้อ 3.4 | 6.3 |
| C12 | ห้าม fit ครั้งเดียวจาก `S1` ทั้งก้อน · ห้ามใช้ statistic ข้าม split | ข้อ 4.8, 5.2 L7 | 6.7 |

C1 แปลว่า **จำนวน fold ไม่ใช่ตัวเลือกของข้อ 6** — การเปลี่ยน $K$ ต้องแก้ decision rule ในข้อ 2.4
ก่อน และเป็น scientific change ตามข้อ 1.6

#### 6.2 Scheme and rejected designs

**Scheme ที่ตรึง: expanding-window blocked walk-forward, forward-only** — training partition ของทุก
หน่วยการ fit อยู่ **ก่อน** prediction window ของหน่วยนั้นเสมอ ไม่มีข้อยกเว้น · เหตุผลแม่คือ scheme
นี้คือสิ่งเดียวกับที่ระบบจะทำจริงใน blind deployment: fit จากอดีต แล้วทำนายวันข้างหน้า

| ทางเลือกที่ถูกปฏิเสธ | เหตุผล |
|---|---|
| shuffled / random K-fold / stratified CV | train เห็นวันที่อยู่หลัง validation โดยตรง — ละเมิด L1 ข้อ 5.2 และทำให้ผลเป็น `INVALID` ตามข้อ 2.9 |
| purged combinatorial CV (CPCV) | ต้อง train บนวันที่อยู่ *หลัง* validation ⇒ ต้อง purge สองด้านอย่างน้อย $W+1=62$ วันต่อขอบ, ทำลาย operational analogue และเพิ่มจำนวน path ที่แตะ validation จนชน budget 20 configs ข้อ 2.7 |
| rolling (fixed-length) training window | fold แรกมี training 589 แถวก่อนตัด fallback อยู่แล้ว · การบังคับให้ fold หลังเล็กเท่ากันคือการทิ้งข้อมูลที่มี และทำให้คำถาม Model A vs Model B (ประวัติยาวช่วยหรือไม่ · ข้อ 3.7) ตอบไม่ได้ |
| fold ยาวเท่ากันโดยไม่อิง structural break `2024-03-25` | เหลือวัน regime A ใน validation เพียง ~22 วัน ⇒ `H-R2` ข้อ 2.8 ทดสอบไม่ได้ และ `S2_SEALED` เป็น regime B ล้วน จึงไม่มีที่อื่นให้หลักฐาน regime A ได้อีก |
| fold ละ 1 ปี (242 วัน/fold) | เหลือ $N_{train}$ ของ fold 1 ราว 376 แถว < $12\times45=540$ ⇒ ต้องเรียก drop order ข้อ 5.11 ทั้งที่ยังไม่จำเป็น |
| fit ครั้งเดียวต่อ fold แล้ว freeze ตลอด validation block | staleness สูงสุด 193 วันทำการ ขณะที่ deployment มี staleness $\le45$ ⇒ development estimate ต่ำกว่าระบบจริงอย่างเป็นระบบ · แทนที่ด้วย fit block ข้อ 6.7 |
| refit ทุกวัน | staleness ต่ำสุดจริง แต่ต้องบันทึก 510 fit manifest ต่อ config ต่อ symbol และยัง**ไม่ตรง**กับ cadence ที่ deployment ทำได้จริง (ข้อ 6.11 — เดือนละครั้ง) จึงจ่ายค่าตรวจสอบโดยไม่ได้ความสมจริงกลับมา |

#### 6.3 Fold construction rule and pinned fold table

**กฎการสร้าง (normative — fold table ด้านล่างเป็นผลลัพธ์ของกฎนี้ ไม่ใช่วันที่ที่เลือกด้วยมือ):**

1. $V_2\cup V_3$ = **ทุกวันของ regime B ใน `S1`** (**340** วัน · `2024-03-25` → `2025-08-25`) แบ่งครึ่ง
   ตามลำดับเวลา ให้เศษไปฝั่งหลัง ⇒ $\lvert V_2\rvert=170$, $\lvert V_3\rvert=170$
2. $V_1$ = **$\lvert V_3\rvert=170$ วันสุดท้ายของ regime A ใน `S1`** ⇒ $V_1$ เป็น regime A ล้วน และ
   ขอบขวาของ $V_1$ ชนขอบซ้ายของ $V_2$ พอดีที่ structural break
3. $\mathrm{Train}_k$ (partition ของ **fit block แรก** ของ fold นั้น) = ทุกวันใน `S1` ที่อยู่ก่อน
   $V_k$ **ลบ embargo $E=22$ วันทำการสุดท้าย** (ข้อ 6.6) · fit block ถัด ๆ ไปภายใน fold ขยาย
   training ไปข้างหน้าตามกฎข้อ 6.7 · Model A เติม `S0_SILVER_TRAIN` ทั้งก้อนไว้ด้านหน้าเพิ่ม
   (ข้อ 3.7) โดยไม่มี embargo ที่ขอบ `S0`/`S1` เพราะ `S0` อยู่ก่อนทุก validation block อยู่แล้ว
4. ขอบเขตทุกตัวเป็น **inclusive** และนับเป็นวันทำการที่ผ่าน E1–E3 ของข้อ 3.6 ไม่ใช่วันปฏิทิน

กฎข้อ 1–2 ทำให้ fold แต่ละ fold มีความหมายเชิงทดสอบที่ต่างกันชัดเจนและ **ประกาศล่วงหน้า** ว่าอันไหน
ยากที่สุด — เพื่อไม่ให้มีการตีความใหม่หลังเห็นผล

**Fold table ที่ตรึง** (วันที่จริงจาก I1–I3 · เหมือนกันทั้ง `ADVANC` และ `KBANK` เพราะชุดวันทำการของ
`S1` ตรงกันครบ 1,121 eligible วัน — ตรวจแล้ว):

| Fold | Train ของ fit block แรก · Model B | $N$ | Embargo gap | $N$ | Validation | $N$ | Regime | บทบาทเชิงทดสอบ |
|---|---|---:|---|---:|---|---:|---|---|
| `F1` | `2021-01-04` → `2023-06-14` | 589 | `2023-06-15` → `2023-07-14` | 22 | `2023-07-17` → `2024-03-22` | 170 | A 100% | within-regime A |
| `F2` | `2021-01-04` → `2024-02-20` | 759 | `2024-02-21` → `2024-03-22` | 22 | `2024-03-25` → `2024-12-04` | 170 | B 100% | **regime transfer A→B** |
| `F3` | `2021-01-04` → `2024-11-04` | 929 | `2024-11-05` → `2024-12-04` | 22 | `2024-12-06` → `2025-08-25` | 170 | B 100% | within-regime B |

ค่าที่เคยทำเครื่องหมาย `M6` มาจาก generator ไม่ใช่จากการแก้ตาราง · หลัง E4 ตัด `2021-03-31`
(regime A, อยู่ใน training) และ `2025-03-28` (regime B, เคยอยู่ใน $V_3$) จำนวนวันเปลี่ยน
⇒ ขอบซ้ายของ $V_1$ กับ embargo window ที่ติดกัน และ $N_{train}$ ทุก fold เลื่อนตาม ·
วันที่และจำนวนในตารางสร้างจาก split registry ฉบับ `2026-09-02` แล้ว (ห้ามแก้ด้วยมือ — ข้อ 6.3
บอกว่า fold tableเป็นผลลัพธ์ของกฎ ไม่ใช่วันที่ที่เลือกเอง)

- คอลัมน์ `Embargo gap` คือช่องว่างของ **fit block แรก** ของ fold นั้น · block ถัดไปเลื่อนช่องว่าง
  22 วันนี้ตามไปข้างหน้าด้วย (ข้อ 6.7) · embargo จึงไม่ใช่เซตวันที่ถูกแบนถาวร — วันใน embargo ของ
  `F2` และ `F3` เคยถูกให้คะแนนมาแล้วใน $V_1$/$V_2$ และกลับเข้าเป็น training ของ block ถัด ๆ ไปตามปกติ
- Model A ใช้ **fold, embargo และชุดวัน validation ชุดเดียวกันนี้เป๊ะ** ต่างเพียงเติมแถว model-ready
  ของ `S0` เข้า training: +847 แถว (`ADVANC`) / +850 แถว (`KBANK`) ในทุก fold · จำนวน 907/910
  ในข้อ 3.8 เป็น label-covered ก่อน E3 warm-up ไม่ใช่ fit population · หาก validation day ของสองโมเดล
  ไม่ตรงกันแม้วันเดียว ห้ามเปรียบเทียบ (ข้อ 3.7)
- `2024-12-05` ไม่ปรากฏใน `F3` เพราะเป็นวันหยุด ไม่ใช่วันที่ถูกตัด — ตรวจกับ I5 แล้ว
- **`F2` เป็น fold ที่ยากที่สุดโดยการออกแบบ**: training ของมันไม่มีวัน regime B แม้แต่วันเดียว จึง
  เป็นการทดสอบว่าโมเดลข้าม structural change `2024-03-25` ได้หรือไม่ · การประกาศไว้ล่วงหน้าแปลว่า
  **`F2` ที่แพ้ห้ามถูกอธิบายย้อนหลังว่า "ไม่ยุติธรรม"** และห้ามถูกตัดออกจากการนับ 2/3
- ถ้าผลออกมาเป็น `F1`+`F3` ผ่านแต่ `F2` แพ้ กฎ 2/3 ของข้อ 2.4 ยังให้ผ่านได้ แต่รายงานต้องระบุชัดว่า
  **ยังไม่มีหลักฐานว่าระบบรอด regime transition ที่ไม่เคยเห็นใน training**

**ความไม่สมมาตรที่ตั้งใจ:** `F1` เป็น regime A ล้วน ส่วน `F2`+`F3` เป็น regime B ล้วน ดังนั้นโมเดลที่
ทำงานเฉพาะ regime B ผ่านกฎ 2/3 ได้ แต่โมเดลที่ทำงานเฉพาะ regime A ผ่านไม่ได้ · ความไม่สมมาตรนี้ถูกต้อง
เพราะ deployment ทั้งหมด (`S2`, `S4`) เป็น regime B และเพราะ `H-R2` ข้อ 2.8 ต้องการ point estimate
เป็นบวกในทั้งสอง regime อยู่แล้วจึงจะเรียกว่า schedule-stable

#### 6.4 Coverage, population and sample-size verification

**OOF prediction set** = $V_1\cup V_2\cup V_3$ = **510 วันต่อ symbol** · ทุกวันใน set นี้ต้องมี
prediction เดียวจาก fit block เดียว **ห้ามซ้ำ ห้ามขาด** — assertion V6 ในข้อ 6.8

| รายการ | ค่า | หมายเหตุ |
|---|---:|---|
| `S1_GOLD_DEV` label-covered | 1,124 | ข้อ 3.8 |
| `S1_GOLD_DEV` eligible | 1,121 | หลัง E2/E4 |
| OOF (ให้คะแนน) | 510 | 45.5% ของ eligible `S1` |
| Regime A ใน OOF | 170 | `F1` ทั้ง fold |
| Regime B ใน OOF | 340 | `F2`+`F3` = regime B ทั้งหมดของ `S1` |
| training-only prefix (ไม่เคยถูกให้คะแนน) | 611 | `2021-01-04` → `2023-07-14` · รวม embargo ของ `F1` |

612 วันที่ไม่เคยถูกให้คะแนนเป็น **ผลโดยตรงของ forward-only** ไม่ใช่ข้อบกพร่อง · ข้อ 8 ต้องรายงาน
OOF coverage ต้องรายงานทั้ง $510/1{,}121$ ของ eligible population และ lineage $510/1{,}124$
ของ label-covered `S1` **ห้ามรายงาน metric ราวกับครอบคลุม `S1` ทั้งก้อน**

**Sample-size gate ข้อ 5.11** ($N^{\min}_{train}\ge12\lvert F_s\rvert$) ตรวจที่หน่วยการ fit ที่เล็ก
ที่สุด คือ fit block แรกของ `F1`:

| Symbol / set | $\lvert F_s\rvert$ | ต้องการ | Model B ที่มี | Model A ที่มี | ผล |
|---|---:|---:|---:|---:|---|
| `KBANK` `FS3` | 45 | 540 | 589 | 1,439 | ผ่าน · headroom 49 |
| `KBANK` เพดานแข็ง | 48 | 576 | 589 | 1,439 | ผ่าน · headroom 13 |
| `ADVANC` `FS3` | 37 | 444 | 589 | 1,436 | ผ่าน · headroom 145 |

**ผลลัพธ์: fold table นี้ผ่าน gate ข้อ 5.11 โดยไม่ต้องเรียก drop order** · headroom ที่เพดานแข็ง 48
feature เหลือเพียง 14 แถว ดังนั้น **การเพิ่ม feature ใด ๆ ต้อง rerun การตรวจนี้ก่อน** และถ้าไม่ผ่าน
ให้ตัดตาม drop order ที่ประกาศไว้ในข้อ 5.11 เท่านั้น ห้ามขยาย fold แทน

**Training vs evaluation population (ข้อ 4.9)** — แถว `FALLBACK_RW` / `FALLBACK_PREVCLOSE` ตัดออกจาก
training แต่คงอยู่ใน evaluation ทุกกรณี · จากที่ข้อ 4.5 ตรวจไว้ วันที่ตกด้วย modal threshold ใน `S1`
มี 1 วันคือ `2022-04-18` ซึ่งอยู่ใน training ของทั้งสาม fold ⇒ $N_{train}$ ที่ fit จริงของ fit block
แรก = **588** ยังผ่านเพดาน 576 ด้วย headroom 12 · จำนวนแถวที่ต่างกันระหว่างสอง populationต้องรายงานต่อ fit block
ตามข้อ 4.9

> **ปรับหลัง leak remediation `2026-09-02`.** `2025-03-28` เคยถูกเรียกว่าวัน short session ที่
> "ต้องคงอยู่ใน evaluation" · ตอนนี้ทั้งวันนั้นและ `2021-03-31` เป็น
> `SHORT_SESSION_UNSCHEDULED` ที่ถูกตัดด้วย **E4** (protocol ข้อ 3.6) ไม่ใช่ observation ที่
> ยังให้คะแนน ⇒ `S1` eligible 1,123 → **1,121**, regime B 341 → **340**, OOF **512 → 510**
> ต่อ symbol · M6 สร้างวันที่และจำนวนใหม่จาก split registry แล้ว · `2021-03-31` อยู่ในช่วง training จึงกระทบ $N_{train}$
> และ headroom ของ `KBANK` ที่เพดานแข็ง 48 feature ด้วย — M6 ตรวจแล้วเหลือ 13 แถวก่อนตัด
> fallback และ 12 แถวใน fit population จริง

#### 6.5 Purge — derivation, not a tuning knob

Purge คือการตัดแถว train ที่ **label window** ทับกับ prediction window ออก · ค่าที่ถูกต้องคำนวณได้
จากนิยาม target ไม่ใช่เลือกเอา:

$$
\text{label window}(s,t)=\big(c_t,\ \text{official close}(t)\big]\subset \text{วัน } t
\qquad\Rightarrow\qquad
\text{span}=0\ \text{วันทำการ}
$$

target $y_{s,t}=P_{s,t}-L_{s,t}$ ของข้อ 4.6 realize จบภายในวัน $t$ วันเดียว ไม่มี horizon ข้ามวัน ·
ใน scheme forward-only ของข้อ 6.2 ทุกแถว train มี $t\le t^{end}_b<v_b$ จึงไม่มีแถว train ใดที่ label
window ทับ prediction window ได้เลย ⇒

$$
\boxed{\ \text{purge\_days}=0\ }\qquad\textbf{โดยการพิสูจน์ ไม่ใช่โดยการเลือก}
$$

**แต่กลไกต้องมีอยู่จริงในโค้ด** ไม่ใช่ละไว้เพราะค่าเป็นศูนย์ · builder ต้องคำนวณ `purge_days` จาก
label horizon ที่ประกาศไว้และ assert ทุก fit block (assertion V4 ข้อ 6.8) เพราะ:

- ถ้า target เปลี่ยนเป็น horizon $h>0$ วัน ค่าต้องกลายเป็น $h$ ทันที
- ถ้ามีการจัดเรียง fold ใดที่ training partition อยู่ **หลัง** validation ค่าต้องกลายเป็น $W+1=62$
  (max lookback ของข้อ 5.11)

ทั้งสองกรณีเป็น scientific change ตามข้อ 1.6 · การมีกลไกที่คำนวณค่าไว้ทำให้การเปลี่ยนกฎถูกจับได้
โดย gate แทนที่จะผ่านไปเงียบ ๆ

#### 6.6 Embargo — $E=22$ trading days

Embargo คือวันทำการที่ถูก **ตัดออกจากท้าย training partition** ตาม C4 ข้อ 6.1 — **ห้ามกินเข้าไปใน
validation หรือ sealed** จำนวนวันที่ให้คะแนนจึงไม่ขึ้นกับการตั้งค่านี้เลย

ค่าที่ตรึง: $E=22$ วันทำการ · มาจาก **การอนุมานสองทางที่เป็นอิสระต่อกันและได้เลขเดียวกัน**

**(ก) ขอบเขตของ target-derived feature.** family `F1h` ข้อ 5.8 (`f1_gap_lag1`, `f1_gap_ma5`,
`f1_gap_sd22`) สร้างจาก $g_d=\ln(P_d/L_d)$ ซึ่ง **คือ target ของวัน $d$ ในรูป relative** · lookback
สูงสุดของ family นี้ = 22 วัน ⇒ ตั้ง $E=22$ ได้ invariant ต่อไปนี้:

> **Invariant `INV-E`:** สำหรับทุก fit block $b$ และทุกแถว prediction $v\in b$ · ไม่มี feature ใดของ
> $v$ ที่เป็นฟังก์ชันของ $g_d$ ของแถว **train** ใด ๆ ของ block นั้น

พิสูจน์: `F1h` ใช้ $g_d$ เฉพาะ $d\in[v-22,\,v-1]$ · training ของ block จบที่ $t^{end}_b=v_b-23$ และ
$v\ge v_b$ ⇒ $v-22\ge v_b-22>t^{end}_b$ ⇒ ทุก $d$ ที่ `F1h` แตะ อยู่ในช่วง embargo หรืออยู่ใน
prediction window เอง ไม่มีวันใดเป็นแถว train ∎ · ข้อ 10 ต้อง assert invariant นี้ ไม่ใช่เชื่อคำพิสูจน์

**(ข) การเทียบเคียงกับช่องว่างจริงของ deployment.** blind deployment เริ่ม `2026-09-26` แต่ label
ตัวสุดท้ายที่ pin ได้คือ `2026-08-25` เพราะ dead zone `S3_DEAD_ZONE` (ข้อ 3.5, 3.8) · ช่องว่างนี้คือ
**~23 วันทำการโดยโครงสร้าง ไม่ใช่ตัวเลือก** · การตั้ง $E=22$ ทำให้ทุก fit block ใน development วัดผล
ภายใต้ช่องว่าง train→predict ขนาดเดียวกับที่ระบบจะเจอจริง แทนที่จะวัดสถานการณ์ที่ดีกว่าความจริง
("train ถึงเมื่อวาน") แล้วค่อยผิดหวังตอน deploy

**สิ่งที่ embargo นี้ไม่ได้กำจัด และไม่ตั้งใจกำจัด:** feature ที่ใช้ราคาปิดในอดีต $P_d$ ผ่าน
$\rho_d,\ \ell_d,\ H_d,\ \Lambda_d$ (เช่น `f1_dret_60d` 60 วัน, `f2_beta_60d` 61 วัน) ยังคาบเกี่ยว
ช่วง train ได้ · **นี่ไม่ใช่ leakage** — $P_d$ สำหรับ $d\le v-1$ เป็นข้อมูลสาธารณะ ณ $c_v$ และเป็น
สมาชิกของ $\mathcal F_{s,v}$ ตามข้อ 2.1 · การขยาย $E$ เป็น 61 เพื่อกำจัดจะตัด training 183 วันและ
ทำลาย operational analogue โดยไม่ปิดช่องรั่วใด เพราะไม่มีช่องรั่วให้ปิด · ความต่างที่สำคัญคือ
$g_d$ **คือ**คำตอบ ส่วน $\rho_d$ เป็นเพียงราคาที่ประกาศแล้ว

**การผูกกับ feature registry:** $E$ = max lookback (วันทำการ) ของ feature ที่เป็นฟังก์ชันของ $g_d$ ·
ถ้าข้อ 5 เพิ่ม/ลด feature ใน `F1h` **ต้องคำนวณ $E$ ใหม่และ rerun ทุก fold** — ห้ามคง 22 ไว้เพราะเคย
เขียนไว้ · ข้อ 10 ต้องมี gate ที่ derive $E$ จาก registry แล้วเทียบกับค่าที่ fold registry ใช้จริง

#### 6.7 Fit block — the unit of fitting

**หน่วยของการประเมิน คือ fold (3 หน่วย · ใช้ในกฎ 2/3 และ leave-best-fold-out)** ·
**หน่วยของการ fit คือ fit block** · สองอย่างนี้คนละ granularity และถูกตรึงแยกกัน

**กฎ:**

1. แบ่ง validation block ของแต่ละ fold เป็น block ต่อเนื่องยาว $B=22$ วันทำการ · block สุดท้ายของ
   fold รับเศษที่เหลือ (1–22 วัน) · **ห้ามให้ block สุดท้ายยาวเกิน 22**
2. fit block $b$ ที่เริ่มทำนายวัน $v_b$ ⇒ training partition = แถวที่ eligible ทั้งหมดที่
   $t\le t^{end}_b$ โดย $t^{end}_b$ = วันทำการลำดับที่ $E+1=23$ ก่อน $v_b$
3. **ทุก learned artifact refit ใหม่ทั้งหมดในทุก fit block** — พารามิเตอร์โมเดล, mean/std ของ
   standardization, PCA loadings ของ `H-M2`, threshold แบ่ง persistent/extreme ของ `H-E1`/`H-E2`
   (ข้อ 2.5) · **ห้ามส่งต่อ state ใดข้าม block** รวมถึง warm-start, incremental fit และ random state
   ที่สืบทอดมา (ข้อ 4.10)
4. $B=22$ ทำให้ **staleness (จำนวนวันทำการนับจาก $t^{end}_b$ ถึงวันที่ทำนาย) อยู่ในช่วง $[23,44]$
   เสมอ** ซึ่งตรงกับช่วง $[23,\,45]$ ของ blind deployment ข้อ 6.11
5. fit block **ไม่ใช่หน่วยนับของ budget 20 configs** ข้อ 2.7 · การรัน 24 fit block ของ specification
   เดียวนับเป็น **1** — หน่วยนับคือ specification ที่แตะ validation (ข้อ 11 เป็นเจ้าของกฎการนับ)

**Refit schedule ที่ตรึง — development (`R1`)** · `N_train` เป็นของ Model B ก่อนตัด fallback ·
Model A บวกแถว model-ready ของ `S0` ทุก block (+847 `ADVANC` / +850 `KBANK`):

| Block | Predict | $N$ | Train สิ้นสุด | $N_{train}$ | Block | Predict | $N$ | Train สิ้นสุด | $N_{train}$ |
|---|---|---:|---|---:|---|---|---:|---|---:|
| `FB1.1` | `2023-07-17` → `2023-08-18` | 22 | `2023-06-14` | 589 | `FB2.5` | `2024-08-08` → `2024-09-09` | 22 | `2024-07-04` | 847 |
| `FB1.2` | `2023-08-21` → `2023-09-19` | 22 | `2023-07-14` | 611 | `FB2.6` | `2024-09-10` → `2024-10-09` | 22 | `2024-08-07` | 869 |
| `FB1.3` | `2023-09-20` → `2023-10-20` | 22 | `2023-08-18` | 633 | `FB2.7` | `2024-10-10` → `2024-11-12` | 22 | `2024-09-09` | 891 |
| `FB1.4` | `2023-10-24` → `2023-11-22` | 22 | `2023-09-19` | 655 | `FB2.8` | `2024-11-13` → `2024-12-04` | 16 | `2024-10-09` | 913 |
| `FB1.5` | `2023-11-23` → `2023-12-26` | 22 | `2023-10-20` | 677 | `FB3.1` | `2024-12-06` → `2025-01-09` | 22 | `2024-11-04` | 929 |
| `FB1.6` | `2023-12-27` → `2024-01-29` | 22 | `2023-11-22` | 699 | `FB3.2` | `2025-01-10` → `2025-02-10` | 22 | `2024-12-04` | 951 |
| `FB1.7` | `2024-01-30` → `2024-02-29` | 22 | `2023-12-26` | 721 | `FB3.3` | `2025-02-11` → `2025-03-13` | 22 | `2025-01-09` | 973 |
| `FB1.8` | `2024-03-01` → `2024-03-22` | 16 | `2024-01-29` | 743 | `FB3.4` | `2025-03-14` → `2025-04-18` | 22 | `2025-02-10` | 995 |
| `FB2.1` | `2024-03-25` → `2024-04-29` | 22 | `2024-02-20` | 759 | `FB3.5` | `2025-04-21` → `2025-05-23` | 22 | `2025-03-13` | 1,017 |
| `FB2.2` | `2024-04-30` → `2024-06-04` | 22 | `2024-03-22` | 781 | `FB3.6` | `2025-05-26` → `2025-06-26` | 22 | `2025-04-18` | 1,039 |
| `FB2.3` | `2024-06-05` → `2024-07-04` | 22 | `2024-04-29` | 803 | `FB3.7` | `2025-06-27` → `2025-07-30` | 22 | `2025-05-23` | 1,061 |
| `FB2.4` | `2024-07-05` → `2024-08-07` | 22 | `2024-06-04` | 825 | `FB3.8` | `2025-07-31` → `2025-08-25` | 16 | `2025-06-26` | 1,083 |

รวม **24 fit block ต่อ (configuration × symbol × model variant)** · $\sum N=510$ ✓ ตรงกับ OOF set
ข้อ 6.4 · `FB2.1` และ `FB2.2` ทำนาย regime B โดยที่ training **ไม่มีวัน regime B แม้แต่วันเดียว**
(train จบที่ `2024-02-20` และ `2024-03-22` ซึ่งยังเป็น regime A ทั้งคู่) · `FB2.3` เป็น block แรกที่
training เห็น regime B (22 วันจาก $V_2$ ที่ให้คะแนนไปแล้ว · $803-781=22$) — นี่คือกลไกที่ทำให้ `F2`
เป็น regime-transfer test จริงตามข้อ 6.3 ไม่ใช่เพียงคำอธิบาย

**Inner split สำหรับ early stopping / จำนวน iteration** — บังคับเมื่อ candidate ต้องเลือกจำนวน
epoch, tree หรือ iteration:

- inner validation = **22 วันทำการสุดท้ายของ training partition ของ fit block นั้น** (ต่อเนื่อง
  ตามเวลา) · **ห้ามใช้ prediction window ของ block ในการตัดสินใด ๆ ทั้งสิ้น**
- เลือก iteration count จาก inner validation แล้ว **refit ใหม่บน training partition เต็ม** ด้วยค่าที่
  เลือก · ห้ามส่งโมเดลที่ fit บน train ที่หัก inner split ออกไปทำนาย
- inner split ไม่ต้องมี embargo เพิ่ม เพราะทั้งหมดอยู่ในฝั่ง train อยู่แล้ว
- การเลือก iteration ด้วย inner split **ไม่นับเป็น configuration ใหม่** ในเพดาน 20 (ข้อ 11 ยืนยัน)

#### 6.8 As-of rule and machine assertions

**As-of instant ของ fit block $b$:**

$$
A_b=\text{สิ้นสุดวันทำการ } t^{end}_b\ (\texttt{23:59:59 Asia/Bangkok}),
\qquad
t^{end}_b=\text{วันทำการลำดับที่ }23\text{ ก่อน }v_b
$$

ทุก artifact ที่ block $b$ ผลิตต้องคำนวณได้จากข้อมูลที่มี timestamp $\le A_b$ เท่านั้น · assertion
ต่อไปนี้เป็น **บังคับ ต้องรันทุก block ทุกครั้ง และ fail = หยุด ไม่ใช่เตือน** (ข้อ 10 เป็นเจ้าของ
การ implement gate):

| ID | Assertion |
|---|---|
| `V1` | ทุกแถว train ของ block $b$ มี `trade_date` $\le t^{end}_b$ |
| `V2` | ทุก learned artifact ของ block $b$ (model params, scaler, PCA, regime threshold) มี `artifact_edge_ts` $\le A_b$ |
| `V3` | จำนวนวันทำการระหว่าง $t^{end}_b$ กับ $v_b$ = $E+1=23$ พอดี — ไม่มากไม่น้อย |
| `V4` | `purge_days` ที่ derive จาก label horizon = 0 และไม่มีแถว train ใดมี label window ทับ prediction window |
| `V5` | ไม่มี `trade_date` ใดอยู่ทั้งใน train และ prediction window ของ block เดียวกัน |
| `V6` | union ของ prediction window ทั้ง 24 block = OOF set 510 วันพอดี · ไม่ซ้ำ ไม่ขาด |
| `V7` | $\max(V_k)<\min(V_{k+1})$ และ $V_k$ ทั้งหมดอยู่ใน `S1_GOLD_DEV` |
| `V8` | ชุดวัน validation ของ Model A เท่ากับของ Model B ทุกวัน และเท่ากันทั้งสอง symbol |

`V1`–`V8` เป็นคนละชั้นกับ assertion `feature_edge_ts` $\le c_t$ ของข้อ 5.2 · ชั้นนั้นคุมว่า **แถวหนึ่ง
ไม่เห็นอนาคตของตัวเอง** ส่วนชั้นนี้คุมว่า **โมเดลไม่เห็นอนาคตของ fold** · ต้องผ่านทั้งสองชั้น การผ่าน
ชั้นเดียวไม่รับประกันอะไรกับอีกชั้น

#### 6.9 Mixed feature-history zone

Feature รายวันย้อนหลังได้ถึง $W=61$ วันทำการ (ข้อ 5.11) แต่ `S1` เริ่ม `2021-01-04` ⇒ แถว `S1` ช่วงต้น
ต้องดึงราคาย้อนกลับเข้าไปในยุค Silver `S0` ซึ่ง label มาจาก `yahoo_chart`

**กฎที่ตรึง:** label tier ข้อ 3.7 คุม **แถวที่ถูก fit และถูกให้คะแนน** ไม่ได้คุม **ประวัติราคาที่ใช้
คำนวณ feature** · แถว `S1` จึงใช้ประวัติจากยุค Silver ได้ตามปกติ **ทั้ง Model A และ Model B เหมือนกัน
ทุกประการ** เพื่อให้การเปรียบเทียบ A/B ต่างกันที่ training population อย่างเดียวตามข้อ 3.7

- แถว eligible ที่หน้าต่าง 61 วันแตะก่อน `2021-01-04` = **60 แถวแรกของ `S1`** คือ
  `2021-01-04` → `2021-03-30` · `2021-03-31` ถูก E4 และ `2021-04-01` ถูก E2;
  แถวแรกที่ประวัติเป็น Gold ล้วนคือ `2021-04-02`
- แถวเหล่านี้ต้องมี flag `feature_history_tier = MIXED` และข้อ 8 ต้องรายงานเป็น slice
- **แถว `MIXED` ทั้งหมดอยู่ใน training partition เท่านั้น** — validation block แรกเริ่ม `2023-07-17`
  ห่างจากโซนนี้กว่าสองปี ⇒ **ไม่มี OOF prediction ใดถูกกระทบ** และไม่มี metric ใดที่รายงานได้รับผล
- `f1_gap_*` ของแถว `MIXED` ใช้ $g_d$ ที่คำนวณจาก Yahoo close · เป็น known limitation ที่ต้องประกาศ
  ไม่ใช่ปล่อยผ่าน

**F2 warm-up ของ Model A (ข้อ 5.11):** `KTB` เริ่ม `2017-10-18` ⇒ ablation `FS1` vs `FS2` ของ Model A
ต้องเริ่ม training history ที่ $\max(\text{effective\_start},\ \texttt{2017-10-18}+61)$ และทั้งสองแขน
ต้องใช้ history ที่ตัดแล้วเหมือนกัน · **fold table ข้อ 6.3 ไม่เปลี่ยน** — ที่เลื่อนคือจุดเริ่ม training
history ไม่ใช่ขอบ fold · วันที่แน่นอน pin ลง fold registry เมื่อ I6/I7 เข้าข้อ 3.1 (ยัง `BLOCKED`
ตามข้อ 5.14) · ใน `S1` ข้อจำกัดนี้ไม่ผูกพันเลยตามที่ข้อ 5.11 ตรวจไว้

#### 6.10 Champion refit and sealed confirmation (`R2`)

| รายการ | ค่าที่ตรึง |
|---|---|
| Training partition | `2021-01-04` → `2025-07-21` (1,099 แถว) · Model A เติม eligible `S0` 847/850 แถว |
| Embargo | `2025-07-22` → `2025-08-25` (22 วันทำการ) |
| Evaluation | `S2_SEALED` `2025-08-26` → `2026-08-25` · **242 วัน ครบทุกวัน** |
| จำนวนครั้งที่ fit | **1 ครั้ง** · frozen ตลอด 242 วัน |
| Staleness | 23 → 264 วันทำการ |

**เหตุผลที่ไม่ใช้ fit block ใน `S2`:** การ refit รายเดือนภายใน `S2` ต้องอ่าน label ของ `S2` ช่วงต้น
เพื่อ fit ให้ช่วงหลัง ⇒ prediction file ทั้งไฟล์สร้างก่อนแตะ label ไม่ได้ ซึ่งขัดข้อ 3.9 โดยตรง ·
ทางเลือกที่ถูกปฏิเสธคือ "refit อัตโนมัติแบบ causal โดยไม่มีมนุษย์เห็น label" — ปฏิเสธเพราะทำให้
คุณสมบัติที่ตรวจง่ายที่สุดของ seal (สร้าง prediction ครบ → hash → ค่อยเปิด label) หายไป แลกกับ
ความสมจริงที่ development OOF ให้อยู่แล้ว

**ผลที่ตามมาและกติกาการตีความที่ลงทะเบียนล่วงหน้า:**

1. `S2` มี staleness ถึง 264 วันทำการ ขณะที่ development OOF อยู่ที่ $[23,44]$ และ blind อยู่ที่
   $[23,45]$ ⇒ **`S2` เข้มกว่าทั้งสองอย่างในแกน staleness โดยการออกแบบ**
2. ดังนั้น $R^2_{OS}$ ของ `S2` ที่ **ต่ำกว่า** ค่า OOF เป็นสิ่งที่คาดไว้ล่วงหน้า และ **ห้ามตีความ
   โดยอัตโนมัติว่าเป็น overfitting** ของ development
3. ข้อ 8 ต้องรายงาน $R^2_{OS}$ ของ `S2` แยกตาม staleness bucket **23–44 / 45–88 / 89–176 / 177+**
   พร้อม $N$ ทุก bucket · bucket **23–44** (22 วันแรกของ `S2`) เป็น slice เดียวที่เทียบกับ development
   contract และกับ deployment ได้ตรง ๆ
4. ถ้า $R^2_{OS}$ รวมของ `S2` $\le0$ แต่ bucket 23–44 $>0$ และ staleness curve ลดลงตามลำดับ ข้อสรุป
   ที่อนุญาตคือ *champion เสื่อมเมื่อไม่ refit* **ไม่ใช่** *champion ไม่มี skill* — และผลเชิงปฏิบัติการ
   คือ refit cadence ต้องถี่กว่าจุดที่ curve ตัดศูนย์ · **การตัดสิน H-P1 ยังเป็นของข้อ 9** ข้อ 6
   กำหนดเพียงว่าต้องมีตัวเลขเหล่านี้อยู่บนโต๊ะก่อนตัดสิน

**ลำดับที่บังคับ (ห้ามสลับ):** freeze champion (ข้อ 11) → fit `R2` → สร้าง prediction file ครบ 242 วัน
→ บันทึก SHA-256, timestamp, champion identity, ผู้อนุมัติ (ข้อ 3.9) → **จึงเปิด label ของ `S2`** →
คำนวณ metric → บันทึกลง freeze record · หลังจุดนี้ห้ามแก้ champion, feature, hyperparameter,
threshold หรือ selection rule จากผลที่เห็น (ข้อ 1.7, 3.9)

#### 6.11 Deployment refit and blind window (`R3`)

| รายการ | ค่าที่ตรึง |
|---|---|
| เวลาที่ fit | หลังบันทึกผล `S2` เสร็จ และก่อน `2026-09-26` |
| Training partition | ทุกแถว eligible ถึง `2026-08-25` (label ตัวสุดท้ายที่ pin ได้) · รวม `S0`+`S1`+`S2` ตาม model variant ที่ชนะ |
| Embargo เพิ่ม | **ไม่มี** |
| จำนวนครั้งที่ fit | **1 ครั้ง** · frozen ตลอด window `2026-09-26` → `2026-10-25` |
| Staleness | ~23 → ~45 วันทำการ |

**เหตุผลที่ไม่ใส่ embargo เพิ่ม:** dead zone `S3` (`2026-08-26` → `2026-09-25` · ~23 วันทำการ) ทำ
หน้าที่เดียวกับ embargo อยู่แล้วโดยโครงสร้าง · การใส่ 22 วันซ้ำจะดัน staleness ไปที่ ~45–67 และทำให้
deployment ไม่ตรงกับ contract ที่ development วัดไว้ · หน้าที่ของ embargo คือคั่น train ออกจากหน้าต่าง
ที่ให้คะแนน ซึ่งที่นี่ถูกคั่นด้วยปฏิทินอยู่แล้ว

**เหตุผลที่ `R3` ใช้ `S2` ใน training ได้:** ณ เวลา `R3` การประเมิน `S2` จบและถูกบันทึกไปแล้ว · การใช้
`S2` เป็น training ไม่ย้อนกลับไปเปลี่ยนผล confirmation ที่บันทึกไว้ · **แต่ห้ามเกิดก่อนลำดับในข้อ 6.10
เด็ดขาด** และ `R3` เปลี่ยนได้เฉพาะ **พารามิเตอร์ที่ fit** เท่านั้น — feature set, algorithm,
hyperparameter, threshold และ selection rule ยังเป็นของที่ freeze ไว้

**Dead-zone data:** วันใน `S3` ไม่มี label ที่ pin จึง **เป็น training row ไม่ได้** แต่ **เป็น feature
history ได้** สำหรับแถวแรก ๆ ของ blind window ภายใต้ append-only contract ข้อ 1.4/3.5 · แถว blind ที่
หน้าต่างรายวันแตะ `S3` ต้อง flag ตามข้อ 6.9 (`feature_history_tier`) เช่นเดียวกัน

**ระหว่าง window:** ทุกวัน $t$ สร้าง feature ด้วยข้อมูล $\le c_t$ ด้วย builder ตัวเดียวกัน (ข้อ 4.1)
ใช้โมเดลที่ frozen แล้ว timestamp + ล็อก prediction **ก่อน** label ออก (ข้อ 1.7) · **ห้าม refit,
ห้าม re-tune, ห้ามเปลี่ยน fallback rule ระหว่าง window** · จำนวนวันทำการจริงของ `S4` นับได้เมื่อจบ
window ตามข้อ 3.8 — ไม่ใช่ `TBD` ที่ขวาง freeze เพราะกฎถูกตรึงครบแล้ว

#### 6.12 Fold registry artifact and per-block manifest

fold table และ refit schedule ต้องเป็น **machine-readable artifact ที่ pipeline อ่าน ไม่ใช่ค่าที่
hardcode** · เก็บเป็น block `folds[]`, `fit_blocks[]`, `policy` เพิ่มเข้าไปใน split registry ข้อ 3.10
(ไฟล์เดียวกัน hash เดียวกัน) เพื่อไม่ให้ split กับ fold แยกกันเดินคนละทาง:

| Field | ความหมาย |
|---|---|
| `policy.scheme` | `expanding_walk_forward_forward_only` |
| `policy.k_folds`, `policy.embargo_days`, `policy.purge_days`, `policy.fit_block_days` | `3`, `22`, `0`, `22` |
| `policy.embargo_derivation` | max lookback ของ target-derived family `F1h` + deployment gap (ข้อ 6.6) |
| `policy.sample_size` | multiplier 12, hard feature cap 48 และขั้นต่ำ 576 แถวต่อ fit |
| `folds[]` | `fold_id`, `val_start`, `val_end`, `n_val`, `regime_a`, `regime_b`, `embargo_start`, `embargo_end`, `role` |
| `fit_blocks[]` | `block_id`, `fold_id`, `predict_start`, `predict_end`, `n_predict`, `train_end`, `asof_ts`, `n_train_model_a`, `n_train_model_b`, `staleness_min`, `staleness_max` |
| `confirmation` | training partition, embargo, `n_fits = 1` และลำดับบังคับของข้อ 6.10 |
| `deployment` | training cutoff `2026-08-25`, `n_fits = 1`, `additional_embargo = 0` |

**Per-block run manifest (บังคับทุก fit block ทุก run)** — เพิ่มจากที่ข้อ 4.10 กำหนด: `block_id`,
`config_id`, `model_variant` (`A`/`B`), `symbol`, `feature_set`, `n_train_fit` (หลังตัด `FALLBACK_*`
ตามข้อ 4.9), `n_predict`, `fallback_rate_train`, `fallback_rate_predict`, `asof_ts`, `seed`,
hash ของ scaler/threshold/model artifact และผลของ assertion `V1`–`V8`

registry pin ด้วย SHA-256 ในข้อ 1.4 แล้ว (แถว `Split/fold registry` เปลี่ยนจาก `DEFINED_NOT_BUILT`
เป็น `PINNED` เมื่อ M6 สร้าง) · pipeline ต้อง assert hash ของ I1–I5 และของ registry ตรงก่อนรันทุกครั้ง
ไม่ตรง = หยุดทันที

#### 6.13 Prohibited practices

| ID | ห้าม | เหตุผล |
|---|---|---|
| `X1` | shuffled / random / stratified / group K-fold ทุกรูปแบบ · train test split แบบสุ่ม | ละเมิด time order · L1 ข้อ 5.2 ⇒ run เป็น `INVALID` |
| `X2` | fit block ใดที่ training partition มีวันอยู่หลังวันใดใน prediction window ของตัวเอง | นิยามของ forward-only ข้อ 6.2 |
| `X3` | fit ครั้งเดียวจาก `S1` ทั้งก้อนแล้วใช้ซ้ำทุก fold · warm-start หรือส่ง state ข้าม block | ข้อ 4.8, 6.7 ข้อ 3 |
| `X4` | ใช้ prediction window ของ block ในการเลือก epoch/iteration/early stopping | ข้อ 6.7 — ต้องใช้ inner split ของ train เท่านั้น |
| `X5` | refit ที่ trigger จากผล metric ที่เห็น ("metric ตกแล้วค่อย refit") | cadence ต้อง pre-registered · การ refit ตามผลคือการ tune บน validation |
| `X6` | เปลี่ยนจำนวน fold, ขอบ fold, $E$, $B$ หรือ inner split หลังเห็นผล validation ใด ๆ | ข้อ 1.7 · การเปลี่ยนชื่อ version ไม่คืน budget และไม่ทำให้วันที่เห็นแล้วกลับเป็นวันใหม่ |
| `X7` | ตัดวัน validation ที่ผลไม่ดีออก (outlier day, วัน XD, วัน short session) | ข้อ 4.9 · rare-event slice รายงานแยกได้ แต่ห้ามหายจาก population |
| `X8` | ใช้ `S2_SEALED` หรือ `S4_BLIND` ใน development fit, tuning หรือ selection ไม่ว่าทางตรงหรือทางอ้อม | ข้อ 3.9 |
| `X9` | ใช้ขอบ fold ต่างกันระหว่าง `ADVANC` กับ `KBANK` หรือระหว่าง Model A กับ Model B | ข้อ 3.4, 3.7 · จะทำให้ paired comparison ข้อ 9 ใช้ไม่ได้ |
| `X10` | ให้ embargo กินเข้าไปในฝั่ง validation/sealed เพื่อ "ให้เท่ากัน" | ข้อ 3.8 · จำนวนวันที่ให้คะแนนต้องไม่ขึ้นกับการตั้งค่า |
| `X11` | nested CV, repeated CV หรือ bootstrap ที่ resample วันข้ามขอบ fold ในขั้นการ fit | ทำให้ train เห็นวันของ fold อื่น · การ resample เพื่อคำนวณ CI เป็นเรื่องของข้อ 9 บน prediction ที่ได้มาแล้ว |

#### 6.14 Closed decisions, required clarifications and delegation

**Closed decisions ของหัวข้อนี้:**

1. **$K=3$ folds แบบ expanding forward-only** (ข้อ 6.2, 6.3) — ไม่ใช่ตัวเลือกของข้อ 6 แต่รับมาจากกฎ
   2/3 ข้อ 2.4 · ทางเลือกที่ถูกปฏิเสธคือ CPCV ซึ่งต้อง train หลัง validation
2. **fold อิง structural break `2024-03-25`** (ข้อ 6.3) — ทางเลือกที่ถูกปฏิเสธคือ fold ยาวเท่ากันแบบ
   ไม่อิง break ซึ่งเหลือวัน regime A ใน validation เพียง ~22 วัน ทำให้ `H-R2` ทดสอบไม่ได้ทั้งโครงการ
   เพราะ `S2` เป็น regime B ล้วน
3. **`purge_days = 0` โดยการพิสูจน์** (ข้อ 6.5) — แต่กลไกคำนวณและ assert ต้องมีอยู่ ทางเลือกที่ถูก
   ปฏิเสธคือไม่เขียนกลไกเลยเพราะค่าเป็นศูนย์ ซึ่งจะทำให้การเปลี่ยน target horizon ในอนาคตผ่านไปเงียบ ๆ
4. **$E=22$ วันทำการ** (ข้อ 6.6) — อนุมานสองทางอิสระได้เลขเดียวกัน · ทางเลือกที่ถูกปฏิเสธคือ $E=5$
   (เคลียร์เฉพาะ `f1_gap_lag1`/`f1_gap_ma5` ไม่ครบ family) และ $E=61$ (ตัด training 183 วันเพื่อกำจัด
   การคาบเกี่ยวของราคาสาธารณะซึ่งไม่ใช่ leakage)
5. **`S2_SEALED` ใช้ fit เดียว frozen 242 วัน** (ข้อ 6.10) — ทางเลือกที่ถูกปฏิเสธคือ refit รายเดือนใน
   `S2` ซึ่งขัดข้อ 3.9 เรื่อง prediction file ที่ต้องสร้างก่อนแตะ label
6. **`R3` ไม่มี embargo เพิ่ม** (ข้อ 6.11) — dead zone `S3` ทำหน้าที่นั้นอยู่แล้วโดยปฏิทิน

**Approved clarification — หน่วยของการ fit:** owner อนุมัติแล้วว่า ข้อ 6.7 ตรึงให้
**หน่วยของการ fit คือ fit block (22 วันทำการ) ส่วน fold เป็นหน่วยของการประเมิน** · ถ้อยคำเดิมสามแห่ง
เขียนไว้ว่า fit ต่อ *fold* และได้แก้ให้ตรงกันแล้ว:

| เอกสาร/ข้อ | ถ้อยคำเดิม | ถ้อยคำที่อนุมัติและใช้แล้ว |
|---|---|---|
| ข้อ 2.5 | threshold "freeze ภายใน fold" | freeze ภายใน **fit block** |
| ข้อ 4.8 | "fit จาก train partition ของ fold นั้น ๆ และ refit ใหม่ทุก fold" | ของ **fit block** นั้น ๆ และ refit ใหม่ทุก **fit block** |
| ข้อ 5.11 | $N^{\min}_{train}\ge12\lvert F_s\rvert$ "สำหรับทุก fold" | สำหรับทุก **fit block** |

**Impact statement:** การเปลี่ยนนี้ทำให้กฎ **เข้มขึ้น ไม่ใช่หลวมลง** — fit scope แคบลง (แต่ละ block
เห็นข้อมูลถึง $t^{end}_b$ เท่านั้น) และ refit บ่อยขึ้น (24 ครั้งแทน 3 ครั้ง) · ตัวเลขที่ผูกพันไม่เปลี่ยน:
$N^{\min}_{train}$ เป็น 589 ก่อนตัด fallback และ 588 ใน fit population ที่ `FB1.1` ·
จัดชั้นตามข้อ 1.6 = **clarification** เพราะไม่เปลี่ยน accepted rows, ไม่เปลี่ยนวันที่ให้คะแนน และไม่
เปลี่ยน decision rule · owner อนุมัติผ่านข้อความในแชต `2026-09-01`

**ก่อนเปลี่ยนข้อ 6 เป็น `เสร็จแล้ว` ต้อง:** (1) owner อนุมัติ normative text ทั้ง section
(2) ปิด Claude Opus Max review และ (3) สร้าง fold registry
artifact แล้ว pin hash ในข้อ 1.4

**ข้อ 6 มอบรายละเอียดต่อไปนี้ให้หัวข้อเจ้าของ:** baseline ต้องรันบน fold, fit block และ population
ชุดเดียวกันทุกประการ → ข้อ 7 · OOF aggregation ข้าม 24 block, staleness slice, regime slice,
coverage $510/1{,}124$ และ fallback rate ต่อ block → ข้อ 8 · paired CI ที่ resample ตาม `trade_date`
และการปฏิบัติต่อ fold ที่ยาวไม่เท่ากัน → ข้อ 9 · การ implement assertion `V1`–`V8` และ gate ที่ derive
$E$ จาก feature registry → ข้อ 10 · การนับ 24 fit block เป็น 1 configuration และการนับ Model A/B ใน
เพดาน 20 → ข้อ 11 · schema/ตำแหน่งไฟล์ registry, per-block manifest และ seed policy → ข้อ 12 และ
`core_structure.md`
