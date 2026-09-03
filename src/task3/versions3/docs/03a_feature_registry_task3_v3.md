---
version: task3-v3
part_of: 03_protocol_task3_v3.md
section: "5"
author: Codex (drafted with Big)
owner: Big
last_updated: 2026-09-01
status: DRAFT — awaiting owner + Claude Opus Max review
---

# Task 3 v3 — Protocol Section 5 · Feature Registry & Feature Budget

> แยกออกจาก [`03_protocol_task3_v3.md`](03_protocol_task3_v3.md) เมื่อ 2026-09-01 เพื่อลดขนาดไฟล์หลัก ·
> **เนื้อหาไม่เปลี่ยน** เลขหัวข้อยังเป็น 5.x เหมือนเดิม อ้างอิงเดิมใช้ได้ทั้งหมด ·
> normative authority ของข้อ 5 อยู่ที่ไฟล์นี้ · governance/freeze rule ยังอยู่ข้อ 1 ในไฟล์หลัก

### 5. Feature Registry & Feature Budget

> **สถานะ: `ยังไม่เสร็จ`** — draft ตรึง feature ทุกตัว (สูตร, lookback, กลไก, information edge),
> feature set, budget, imputation constant, กฎเหล็กเรื่อง leak (ข้อ 5.2), ตารางสรุป feature
> ทั้งหมด (ข้อ 5.5) และ ban list แล้ว · **มี blocking dependency ข้อ 5.14 — peer input ยังไม่อยู่
> ใน register ข้อ 3.1** · รอ owner decision + Claude Opus Max review

ข้อ 4 ตอบว่า *ค่าในแถวถูกสร้างอย่างไรโดยไม่เห็นอนาคต* · ข้อ 5 ตอบว่า *ค่าไหนบ้างที่ถูกสร้าง* ·
หัวข้อนี้เป็นเจ้าของ feature ID, สูตร, lookback, ค่า $W$ ของข้อ 3.5, imputation constant ของข้อ 4.8
และ ban list · **feature ที่ไม่อยู่ในหัวข้อนี้ห้ามเข้าโมเดลทุกกรณี** — การเพิ่มหลัง freeze เป็น
scientific change ตามข้อ 1.6

#### 5.1 Symbol dictionary

ทุกสูตรในหัวข้อนี้อ้างสัญลักษณ์ชุดเดียวนี้เท่านั้น · code column ใช้ NumPy convention
(`x[-1]` = ตัวสุดท้าย) และเป็น **normative pseudocode** ไม่ใช่ implementation

| สัญลักษณ์ | นิยาม | ที่มา |
|---|---|---|
| $B_t$ | เซตของ bar วัน $t$ ที่ผ่าน A1–A4 เรียงตาม `bar_end` · `intermission` รวมอยู่ด้วย | ข้อ 4.3, 4.11 |
| $n_t=\lvert B_t\rvert$ | จำนวน bar ใน $B_t$ · code `n` | ข้อ 4.5 |
| $o_\tau,h_\tau,l_\tau,c_\tau$ | OHLC ของ bar ลำดับ $\tau$ ใน $B_t$ · code `o,h,l,c` | I1/I2 |
| $\tau^*$ | bar สุดท้ายของ $B_t$ · code `c[-1]` | ข้อ 4.4 |
| $L_t=c_{\tau^*}$ | forecast origin | ข้อ 4.4 |
| $r_\tau=\ln(c_\tau/c_{\tau-1})$ | 10m log return ภายในวัน · code `r` (ยาว $n_t-1$) | — |
| $O_t$ | `open` ของ bar แรกใน $B_t$ ที่ `session ∈ {morning, afternoon}` | Pred Spec ข้อ 8.1 |
| $H_d,\Lambda_d$ | $\max_{\tau\in B_d}h_\tau$, $\min_{\tau\in B_d}l_\tau$ · code `H,Lo` | — |
| $P_d$ | official close วัน $d$ · code `P` | I3 |
| $\delta_d$ | dividend/share ที่ขึ้น XD วัน $d$ (0 ถ้าไม่ใช่วัน XD) | I4 |
| $\rho_d$ | adjusted daily log return (ข้อ 5.4) · code `rho` | — |
| $\ell_d=\sum_{u\le d}\rho_u$ | adjusted cumulative log price (origin ใดก็ได้) · code `ell` | — |
| $g_d=\ln(P_d/L_d)$ | closing gap ที่เกิดขึ้นจริงของวัน $d$ · code `g` | — |
| $D_t$ | daily frame ที่มี **เฉพาะแถว $d\le t-1$** (ข้อ 5.3) | — |

#### 5.2 กฎเหล็ก — ห้าม leak

> **ห้าม leak ทุกกรณี ไม่มีข้อยกเว้น ไม่มีดุลพินิจ** · feature ทุกตัวในหัวข้อนี้ต้องคำนวณได้จริง
> ณ เวลา $c_t$ ด้วยข้อมูลที่มาถึงแล้วเท่านั้น · ถ้าคำนวณ ณ $c_t$ ไม่ได้ **มันไม่ใช่ feature**

กฎ L1–L7 เป็น **normative** และมีศักดิ์เหนือทุกข้อย่อยในหัวข้อ 5 · การละเมิดข้อใดข้อหนึ่งทำให้ run
เป็น `INVALID` ตามข้อ 2.9 — **ไม่ใช่ warning, ไม่ใช่ข้อสังเกต, และไม่นับเป็นหลักฐานสนับสนุนหรือหักล้าง
hypothesis ใด** · ผลที่ได้จาก run ที่ leak ต้องถูกทิ้งทั้งหมด ไม่ใช่แก้แล้วเก็บตัวเลขเดิมไว้

| ID | กฎ | เหตุผล |
|---|---|---|
| **L1** | ไม่มีค่าใดในแถว $(s,t)$ ที่ขึ้นกับข้อมูลซึ่งมี timestamp $>c_t$ — รวมถึง bar ของ symbol เป้าหมาย, bar ของ peer, ราคาของวันหลัง $t$ และ metadata ที่สร้างหลัง $c_t$ | นิยามของ point-in-time · ข้อ 4.2 |
| **L2** | $P_{s,t}$ และ $g_t=\ln(P_{s,t}/L_{s,t})$ **ห้ามเข้า feature matrix ทุกรูปแบบ** — ทั้ง level, lag 0, rolling ที่หน้าต่างคลุมวัน $t$, interaction, ratio, encoding และ statistic ใด ๆ ที่คำนวณจากมัน | มันคือเฉลย |
| **L3** | ก่อนทำ `rolling`/`shift`/`expanding`/aggregate บนอนุกรม daily ต้อง **materialize $D_t$ ที่ไม่มีแถววัน $t$ อยู่จริง** · **ห้าม mask, ห้าม `where`, ห้ามพึ่ง `shift(1)` บนตารางที่ยังมีแถววัน $t$** | ข้อ 4.2 ขั้น 4 · drop เท่านั้น ไม่ใช่ mask |
| **L4** | rolling/expanding ทุกตัวต้อง **trailing และปิดที่ $\tau^*$ หรือ $t-1$** · ห้าม `center=True`, ห้าม two-sided/symmetric filter, ห้าม `bfill`, ห้าม `interpolate`, ห้าม full-series transform แล้วค่อยตัดท้าย | centered window อ่านอนาคตโดยนิยาม · ข้อ 2.6 |
| **L5** | learned statistic ทุกตัว — mean/std ของ standardization, $\hat\beta$ ของ `f2_*`, PCA ของ `H-M2` — fit จาก **training partition ของ fit block นั้นเท่านั้น** และ refit ใหม่ทุก fit block | ข้อ 4.8, 6.7 |
| **L6** | peer ต้องกรองด้วย $c_t$ **ของ symbol เป้าหมาย** · ห้ามใช้ $\operatorname{session\_close}$ หรือ cutoff ของ peer เอง | peer อาจมี bar ที่ปิดหลัง $c_t$ ของแถวนี้ |
| **L7** | ห้ามใช้ statistic ที่คำนวณข้าม split — global mean/std, global min/max, quantile ของทั้ง dataset, target encoding, feature selection ที่ดู target | ข้อมูล validation ไหลย้อนเข้า train ผ่านค่าคงที่ |

**ข้อบังคับเชิงกลไก (ไม่ใช่แค่ข้อความ):** builder ต้อง emit `feature_edge_ts` **ต่อ feature ต่อแถว**
= timestamp สูงสุดของ input ที่ feature ตัวนั้นใช้จริง แล้ว **assert `feature_edge_ts` $\le c_t$ ทุก
feature ทุกแถว ก่อนเขียน sample table** · assertion ล้ม = **หยุด** ไม่ใช่เตือน ไม่ใช่ drop เงียบ ๆ ·
คอลัมน์ `Edge` ในตารางข้อ 5.6–5.10 คือค่าที่ assertion นี้ต้องยืนยันได้

**อุบัติเหตุที่ทำให้ RMSE $\approx0$ — เฉพาะที่เกิดในขั้น feature** (ต่อจากรายการของ Pred Spec ข้อ 3):

| รูปแบบ | เกิดอะไรขึ้น |
|---|---|
| `df.groupby('trade_date').last()` | ได้แท่ง `closing_label` (`16:30`) ซึ่งเท่ากับ official close 100.0% |
| `df.rolling(22).mean()` บน daily frame ที่ยังมีแถววัน $t$ | pandas นับแถวปัจจุบันเข้า window เป็น default → $P_{s,t}$ เข้าสูตรทันที |
| `df['P'].shift(1)` แล้ว rolling ต่อ โดยไม่ได้ drop แถววัน $t$ ก่อน | `shift` ที่หายไปหนึ่งบรรทัดในการแก้ครั้งถัดไปทำให้เฉลยกลับเข้ามาโดยไม่มีใครเห็น |
| `pywt.wavedec(x_full, ...)` แล้วค่อยตัดสัมประสิทธิ์ท้าย | coefficient ใกล้ขอบพึ่ง sample ที่อยู่หลัง $\tau^*$ |
| merge peer ด้วย `trade_date` อย่างเดียว | ได้ bar ของ peer ที่ปิดหลัง $c_t$ เข้ามาโดยไม่มีสัญญาณเตือน |
| `StandardScaler().fit(X_all)` ก่อนแบ่ง fold | สถิติของ validation ไหลเข้า train (L5, L7) |

ข้อ 10 ต้องมี deterministic gate ที่ตรวจ L1–L7 ทุกข้อ โดยอย่างน้อยต้องครอบคลุม: assertion
`feature_edge_ts` $\le c_t$, การตรวจว่า $g_t$/$P_{s,t}$ ไม่ปรากฏใน feature matrix ของทุก fold,
FULL-vs-TRUNCATED invariance ของทั้ง `F1`–`F3` และ fit-scope audit ของ `f2_beta_60d` และ scaler

#### 5.3 Two causal series and the destructive-drop rule

feature ทุกตัวสร้างจาก **สองอนุกรมนี้เท่านั้น** · lookback ของอนุกรมแรกนับเป็น *bar* ของอนุกรมที่สอง
นับเป็น *วันทำการ* ห้ามปนหน่วย

| อนุกรม | สมาชิก | หน่วย lookback | ขอบข้อมูล |
|---|---|---|---|
| **Intraday** $B_t$ | bar ของ **วัน $t$ เท่านั้น** ที่ `bar_end` $\le c_t$ | bar (10 นาที) | `bar_end`$(\tau^*_{s,t})$ |
| **Daily** $D_t$ | หนึ่งแถวต่อวันทำการ $d\le t-1$ | วันทำการ | $P_{s,t-1}$ |

**bar ของวันก่อนหน้าที่มี `bar_end` $>c_d$ ถูกตัดถาวร ไม่เข้าอนุกรมใด** — แม้จะพ้นเวลามานานแล้วและ
ไม่ใช่ `closing_label` ก็ตาม · เหตุผล: ทำให้ทุกวันบริจาค bar ตามกฎเดียวกัน และทำให้ FULL-vs-TRUNCATED
invariance gate G3 (Pred Spec ข้อ 7.1) ผ่านได้โดยไม่มี branch พิเศษ · ราคาคือ **ต้นทุนที่ยอมรับ**
ประมาณ 3–4 bar/วัน

**Destructive-drop rule ของ daily frame (บังคับ):** ก่อนทำ `rolling`, `shift`, `expanding` หรือ
aggregate ใด ๆ บนอนุกรม daily ต้อง **materialize $D_t$ เป็นตารางที่ไม่มีแถวของวัน $t$อยู่จริง** ·
**ห้าม mask, ห้าม `where`, ห้าม `shift(1)` บนตารางที่ยังมีแถววัน $t$** · เหตุผลเดียวกับข้อ 4.2 ขั้น 4:
$P_{s,t}$ คือเฉลย และ `shift` ที่เขียนพลาดหนึ่งบรรทัดทำให้ RMSE $\approx 0$ · ค่าของวัน $t$ ที่เข้าสูตร
daily ได้มีเพียง $L_{s,t}$ และ $\ell_{s,t}$ ซึ่งส่งเข้ามาเป็น scalar แยกต่างหาก

#### 5.4 Corporate-action adjustment at feature level

ข้อ 3.3 ข้อ 6 ห้ามแก้ราคาใน I1–I3 · การปรับ XD จึงทำที่ระดับ feature ด้วย **total-return
convention** มาตรฐาน (เติมเงินปันผลกลับในวันที่ขึ้น XD):

$$
\rho_d=\ln\!\left(\frac{P_d+\delta_d}{P_{d-1}}\right)\ (d\le t-1),
\qquad
\rho_t=\ln\!\left(\frac{L_t+\delta_t}{P_{t-1}}\right)
$$

- $\delta_d=0$ เมื่อไม่ใช่วัน XD · ค่า $\delta$ ทุกตัวเป็น `AMOUNT_UNVERIFIED` (ข้อ 3.3 ข้อ 3)
- **Fail-closed:** วันที่ `XD_UNKNOWN = TRUE` ให้ $\rho_d=$ `NaN` และ feature ทุกตัวที่ window คลุมวันนั้น
  เป็น `NaN` ตามข้อ 3.3 ข้อ 4 · แถวที่โดนกระทบตั้ง `f0c_ca_window_open = 1`
- **จำนวนวันที่โดน `XD_UNKNOWN` ยังไม่ถูกวัด** — ต้องวัดและบันทึกใน split registry ก่อน freeze ·
  เช่นเดียวกับจำนวนวันของ `S4` ในข้อ 3.8 กฎถูกตรึงครบแล้ว จึงไม่ใช่ `TBD` ที่ขวาง gate ข้อ 1.5
- **Peer (F2) ไม่มี CA ledger** — I4 ครอบคลุมเฉพาะ ADVANC/KBANK · peer return จึง **ไม่ถูกปรับ XD**
  เป็น known limitation ที่ต้องประกาศ · ข้อ 10 ต้องมี diagnostic ที่ flag overnight peer return
  ขนาด $\lvert\cdot\rvert>3\%$ เป็น proxy ของวัน peer-XD และข้อ 8 ต้องรายงานจำนวน

---

#### 5.5 สรุป feature ทั้งหมด — อ่านครั้งเดียวจบ

ข้อนี้เป็น **สรุปเพื่อทำความเข้าใจ** · นิยามที่ผูกมัดอยู่ในข้อ 5.6–5.10 เท่านั้น หากขัดกันให้ยึด
ตารางรายละเอียด · `⚠` = feature ที่สร้างจากค่าในอดีตของ target เอง ต้องผ่าน gate L2 ของข้อ 5.2

**ตารางสรุปทั้ง 45 ตัวย้ายไปเป็นไฟล์ machine-readable แล้ว →** [`feature_registry.yaml`](feature_registry.yaml)

ไฟล์นั้นเก็บ `id` · `family` · `lookback` · `self_target_derived` (`⚠`) · คำอธิบายภาษาคนต่อ 1 ตัว
และ `cap` ต่อ family — ใช้เป็น index ให้ pipeline ตรวจ cap/ban list/family membership ได้โดยตรง
แทนการอ่านเอกสาร · **ไม่ใช่ normative** หากขัดกับข้อ 5.6–5.10 ให้ยึด 5.6–5.10 แล้วแก้ YAML ตาม

**อ่าน registry ยังไง:** `F0`+`F0C` (1–11) คือชุดควบคุมที่อยู่ในทุกโมเดล · `F1` (12–32) ตอบว่า
*ราคาตัวเองบอกอะไรได้บ้าง* · `F2` (33–40) ตอบว่า *กลุ่มแบงก์บอกอะไรเพิ่ม* · `F3` (41–45) ตอบว่า
*การแยกสเกลความถี่บอกอะไรที่ rolling operator จับไม่ได้* — ตรงกับ `H-F1`/`H-F2`/`H-F3` ในข้อ 2.6

---

#### 5.6 F0 — Core control features · cap 5

**บทบาท:** เป็น fixed control $C$ ของ ablation `H-F1` ในข้อ 2.6 และเป็น regressor ของ OLS baseline
ในข้อ 7 · **นิยามต้องตรงกับ Pred Spec ข้อ 8.1 ทุกบิต** ห้ามแก้

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f0_ret_prev_open` | `log((O + div_t) / P[-1])` | $\ln\!\big((O_t+\delta_t)/P_{t-1}\big)$ | ข้ามคืน 1 วัน | ข่าวนอกเวลาทำการถูก reprice ที่ราคาเปิด → วัดแรงกดดันที่ยังไม่คลี่คลาย | $O_t$, $P_{t-1}$ |
| `f0_ret_open_L` | `log(c[-1] / O)` | $\ln(L_t/O_t)$ | ทั้งวันถึง $\tau^*$ | ทิศทางที่ตลาดสะสมมาทั้งวัน — จุดตั้งต้นของ order imbalance ที่จะไหลเข้า ATC | `bar_end`$(\tau^*)$ |
| `f0_ret_30m` | `log(c[-1] / c[-4])` | $\ln(L_t/c_{\tau^*-3})$ | 3 bar | โมเมนตัมสดที่สุดก่อนช่วงบอด — ใกล้ horizon จริงที่สุด | `bar_end`$(\tau^*)$ |
| `f0_range_intraday` | `(h.max() - l.min()) / c[-1]` | $\big(\max_\tau h_\tau-\min_\tau l_\tau\big)/L_t$ | ทั้งวันถึง $\tau^*$ | ระดับความไม่แน่นอนของวัน → สเกลที่คาดหวังของ gap | `bar_end`$(\tau^*)$ |
| `f0_rv_intraday` | `sqrt((r**2).sum()) / sqrt(n)` | $\sqrt{\textstyle\sum_\tau r_\tau^2}\big/\sqrt{n_t}$ | ทั้งวันถึง $\tau^*$ | realized volatility ต่อ bar · หารด้วย $\sqrt{n_t}$ เพื่อเทียบข้าม session regime ได้ | `bar_end`$(\tau^*)$ |

**References:** Andersen, Bollerslev, Diebold & Labys (2003), *Econometrica* 71(2), realized volatility
· Parkinson (1980), *J. Business* 53(1), range-based variance

#### 5.7 F0C — Calendar, session and quality controls · cap 6

**บทบาท:** mandatory control ตามข้อ 2.6 · อยู่ในทุก feature set รวม control set

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f0c_dow_sin` | `sin(2*pi*dow/5)` | $\sin(2\pi\,\mathrm{dow}_t/5)$ | 0 | intraday/weekday seasonality ของ volatility และ closing flow | `trade_date` |
| `f0c_dow_cos` | `cos(2*pi*dow/5)` | $\cos(2\pi\,\mathrm{dow}_t/5)$ | 0 | คู่กับ `dow_sin` ให้ encoding ต่อเนื่องไม่มีขอบเทียม | `trade_date` |
| `f0c_n_bars` | `len(c)` | $n_t$ | 0 | จำนวนแท่งที่ *สังเกตได้จริง ณ cutoff* → proxy ความสมบูรณ์ของข้อมูลวันนั้น | `bar_end`$(\tau^*)$ |
| `f0c_L_lag_bars` | จากข้อ 4.4 | $\tau^{\text{expected}}-\tau^*$ | $\le 6$ bar | origin เก่าแค่ไหน → horizon จริงยาวกว่าปกติเท่าไร | `bar_end`$(\tau^*)$ |
| `f0c_is_xd` | `int(is_xd[t])` | $\mathbb{1}[\text{XD}_t]$ | 0 | วัน XD มี flow และ pricing basis ต่างจากวันปกติ | I4 (ก่อน cutoff) |
| `f0c_ca_window_open` | `int(any(xd_unknown[t-60:t]))` | $\mathbb{1}\big[\exists\,d\in[t-60,t]:\texttt{XD\_UNKNOWN}_d\big]$ | 61 วัน | บอกโมเดลว่า daily feature ในแถวนี้ถูก impute เพราะ CA ไม่ครบ | I4 (ก่อน cutoff) |

> **`f0c_ca_window_open` เป็นค่าคงที่ `0` ตั้งแต่ `2026-09-02`** — หลังกฎยุบป้าย benefit sign
> (ข้อ 3.3 กฎที่ 7) ไม่มีวัน `XD_UNKNOWN` เหลือใน `S0∪S1` เลย · feature ยังอยู่ในชุดเพราะ cap
> ของ `F0C` เป็น normative (ข้อ 5.5) แต่ build report ต้องรายงานเป็น **zero-variance feature**
> และข้อ 8 ห้ามตีความค่าคงที่ว่าเป็นสัญญาณ · ถ้าอนาคตมี XD ที่จับคู่ amount ไม่ได้จริง feature
> ตัวนี้จะกลับมาทำงานเองโดยไม่ต้องแก้อะไร

**Reference:** Andersen & Bollerslev (1997), *J. Empirical Finance* 4(2–3), intraday periodicity

#### 5.8 F1 — Own-price multi-horizon state (`H-F1`) · cap 21

**บทบาท:** treatment ของ `H-F1` · price/OHLC only ตามข้อ 2.6 · ทั้งสอง symbol

**F1a — Intraday momentum · cap 3**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_ret_1b` | `log(c[-1]/c[-2])` | $r_{\tau^*}$ | 1 bar | bid-ask bounce + short-horizon reversal → คาดหมายทิศตรงข้ามในช่วงบอด | `bar_end`$(\tau^*)$ |
| `f1_ret_6b` | `log(c[-1]/c[-7])` | $\ln(L_t/c_{\tau^*-6})$ | 6 bar (60 นาที) | โมเมนตัมช่วงบ่ายปลาย — แรงซื้อขายที่ยังไม่คลาย | `bar_end`$(\tau^*)$ |
| `f1_ret_12b` | `log(c[-1]/c[-13])` | $\ln(L_t/c_{\tau^*-12})$ | 12 bar (2 ชม.) | โมเมนตัมช่วงกลาง แยกจากสัญญาณ 30 นาทีของ `f0_ret_30m` | `bar_end`$(\tau^*)$ |

**F1b — Intraday trend strength · cap 2** — fit $\ln c_{\tau^*-11+i}=a+bi+\epsilon_i,\ i=0..11$

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_slope_12b` | `polyfit(arange(12), log(c[-12:]), 1)[0]` | $\hat b$ | 12 bar | อัตราการเคลื่อนของราคาต่อ bar → extrapolate ไปยัง close ได้ตรงกว่า return จุดเดียว | `bar_end`$(\tau^*)$ |
| `f1_trend_r2_12b` | `1 - ss_res/ss_tot` | $R^2=1-\dfrac{\sum(\ln c_i-\hat a-\hat b i)^2}{\sum(\ln c_i-\overline{\ln c})^2}$ | 12 bar | เทรนด์นั้น "สะอาด" หรือเป็น noise → gate ว่าควรเชื่อ `slope` แค่ไหน | `bar_end`$(\tau^*)$ |

**F1c — Intraday price location · cap 2**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_loc_day` | `(c[-1]-l.min())/(h.max()-l.min())` | $\dfrac{L_t-\Lambda_t}{H_t-\Lambda_t}$ | ทั้งวันถึง $\tau^*$ | ปิดใกล้ high/low ของวัน → asymmetry ของ order book ที่เหลือเข้า ATC | `bar_end`$(\tau^*)$ |
| `f1_z_12b` | `(c[-1]-c[-12:].mean())/c[-12:].std(ddof=1)` | $\dfrac{L_t-\mu_{12}}{\sigma_{12}}$ | 12 bar | ราคาปัจจุบันยืดจากค่ากลางระยะสั้นกี่ SD → mean-reversion pressure | `bar_end`$(\tau^*)$ |

**F1d — Intraday volatility state · cap 2**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_rv_6b` | `sqrt((r[-6:]**2).sum()/6)` | $\sqrt{\tfrac16\sum_{i=0}^{5}r_{\tau^*-i}^2}$ | 6 bar | ความผันผวนสดก่อนช่วงบอด → สเกลของ gap ที่จะเกิด | `bar_end`$(\tau^*)$ |
| `f1_rv_ratio` | `f1_rv_6b / f0_rv_intraday` | $\sigma_{6}/\sigma_{n_t}$ | 6 bar / ทั้งวัน | ความผันผวนกำลังเร่งหรือคลาย (volatility clustering) → ปรับความกว้างของ error ที่คาด | `bar_end`$(\tau^*)$ |

**F1e — Multi-day momentum · cap 3** — ladder $\{5,22,60\}$ = สัปดาห์/เดือน/ไตรมาส ตาม HAR convention

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_dret_5d` | `rho_t + rho[-4:].sum()` | $\sum_{u=t-4}^{t}\rho_u$ | 5 วัน | short-term reversal ระดับสัปดาห์ | $P_{t-5}$, $L_t$ |
| `f1_dret_22d` | `rho_t + rho[-21:].sum()` | $\sum_{u=t-21}^{t}\rho_u$ | 22 วัน | โมเมนตัมระดับเดือน — สถานะที่ flow ปลายวันมักตามหรือสวน | $P_{t-22}$, $L_t$ |
| `f1_dret_60d` | `rho_t + rho[-59:].sum()` | $\sum_{u=t-59}^{t}\rho_u$ | 60 วัน | เทรนด์ระดับไตรมาส → regime ที่ครอบสัญญาณสั้น | $P_{t-60}$, $L_t$ |

**F1f — Multi-day volatility and location · cap 4** — `dvol` ใช้ $d\le t-1$ เท่านั้น เพราะ $\rho_t$
เป็น partial-day return การผสมเข้าไปทำให้ประมาณค่าความผันผวนต่ำกว่าจริงอย่างเป็นระบบ

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_dvol_5d` | `rho[-5:].std(ddof=1)` | $\mathrm{sd}\{\rho_u\}_{u=t-5}^{t-1}$ | 5 วัน | ระดับความผันผวนล่าสุด | $P_{t-1}$ |
| `f1_dvol_22d` | `rho[-22:].std(ddof=1)` | $\mathrm{sd}\{\rho_u\}_{u=t-22}^{t-1}$ | 22 วัน | ระดับความผันผวนฐาน | $P_{t-1}$ |
| `f1_dvol_ratio` | `f1_dvol_5d / f1_dvol_22d` | $\mathrm{sd}_5/\mathrm{sd}_{22}$ | 22 วัน | HAR-style vol regime — สั้นเทียบยาว บอกว่าอยู่ในช่วงตลาดตึงหรือคลาย | $P_{t-1}$ |
| `f1_dloc_22d` | `(ell_t-ell22.min())/(ell22.max()-ell22.min())` | $\dfrac{\ell_t-\min_{u\in[t-21,t]}\ell_u}{\max_u\ell_u-\min_u\ell_u}$ | 22 วัน | ใกล้ high/low ของเดือน → anchoring effect (52-week-high analogue) | $P_{t-1}$, $L_t$ |

**F1g — Trailing range state · cap 2**

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_parkinson_5d` | `sqrt((log(H[-5:]/Lo[-5:])**2).sum()/(4*log(2)*5))` | $\sqrt{\dfrac{1}{4\ln 2}\cdot\dfrac{1}{5}\sum_{u=t-5}^{t-1}\!\Big(\ln\tfrac{H_u}{\Lambda_u}\Big)^{2}}$ | 5 วัน | Parkinson range estimator — efficient กว่า close-to-close ~5 เท่า ที่ n เท่ากัน | `bar_end`$(\tau^*_{t-1})$ |
| `f1_dhl_1d` | `(H[-1]-Lo[-1])/P[-1]` | $(H_{t-1}-\Lambda_{t-1})/P_{t-1}$ | 1 วัน | ช่วงแกว่งของเมื่อวาน → baseline ของสเกลวันนี้ | $P_{t-1}$ |

**F1h — Lagged closing-gap state · cap 3 · ⚠ leakage risk สูงสุดในหัวข้อนี้**

$g_d=\ln(P_d/L_d)$ คือ **target ของวัน $d$ ในรูป relative** · ใช้ได้เฉพาะ $d\le t-1$ · ข้อ 10 ต้องมี
gate ที่ assert ว่าไม่มี $g_t$ เข้าสู่ feature matrix ในทุก fold — ไม่ใช่ soft check

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f1_gap_lag1` | `g[-1]` | $\ln(P_{t-1}/L_{t-1})$ | 1 วัน | autocorrelation ของ closing gap เอง — ถ้า flow ปลายวันมี persistence จะเห็นที่นี่ก่อนที่อื่น | $P_{t-1}$ |
| `f1_gap_ma5` | `g[-5:].mean()` | $\tfrac15\sum_{u=t-5}^{t-1}g_u$ | 5 วัน | drift ของ gap ระยะสั้น → ทดแทน drift baseline ข้อ 7 แบบ adaptive | $P_{t-1}$ |
| `f1_gap_sd22` | `g[-22:].std(ddof=1)` | $\mathrm{sd}\{g_u\}_{u=t-22}^{t-1}$ | 22 วัน | สเกลธรรมชาติของ target — ให้โมเดลรู้ว่า error ที่คาดควรกว้างแค่ไหนในแถวนี้ | $P_{t-1}$ |

**References:** Roll (1984), *J. Finance* 39(4), bid-ask bounce · Lehmann (1990), *QJE* 105(1),
short-horizon reversal · Jegadeesh & Titman (1993), *J. Finance* 48(1), momentum · Corsi (2009),
*J. Financial Econometrics* 7(2), HAR $\{1,5,22\}$ ladder · Cont (2001), *Quantitative Finance* 1(2),
volatility clustering · George & Hwang (2004), *J. Finance* 59(5), 52-week-high anchoring ·
Parkinson (1980), *J. Business* 53(1) · Microsoft Qlib Alpha158/Alpha360 operator convention ·
Gu, Kelly & Xiu (2020), *RFS* 33(5), ML asset pricing feature design

#### 5.9 F2 — Bank peer and relative state (`H-F2`) · cap 8 · **`KBANK` เท่านั้น**

Peer basket $\Pi=\{$`BBL`, `KTB`$\}$ **equal weight ตรึงตามข้อ 2.6** ห้ามเปลี่ยนหลังเห็นผล ·
`SCB`/`TRUE` เป็น exploratory (ข้อ 2.10) · ข้อบังคับการสร้าง:

1. $L^{(j)}_t$ = close ของ bar สุดท้ายของ peer $j$ ที่ **`bar_end` $\le c_t$ ของ `KBANK`** และ
   `session` $\ne$ `closing_label` · **ห้ามใช้ `session_close` ของ peer เอง** เพื่อไม่ให้ดึง bar ที่
   ปิดหลัง cutoff ของแถวนี้
2. peer ไม่มี label ใน I3 จึงใช้ $\rho^{(j)}_d=\ln\!\big(L^{(j)}_d/L^{(j)}_{d-1}\big)$ · own return
   ที่คู่กับ beta/corr ใช้ $\rho^{L}_d=\ln(L_d/L_{d-1})$ เพื่อให้สองฝั่ง construction เดียวกัน
3. peer ไม่ถูกปรับ XD (ข้อ 5.4) · peer ที่ไม่ผ่าน availability ในวันหนึ่ง → basket ใช้ peer ที่เหลือ
   และตั้ง `NaN` เมื่อไม่เหลือ peer ใดเลย
4. $\bar\rho^{\Pi}_d=\tfrac12\sum_{j\in\Pi}\rho^{(j)}_d$ · code `rho_pi`

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f2_peer_ret_intraday` | `mean([log(Lj[-1]/Oj) for j in PI])` | $\tfrac12\sum_j\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวันถึง $\tau^*$ | common bank demand ของวันนี้ — ส่วนที่ `KBANK` ขยับเพราะทั้งกลุ่มขยับ | `bar_end`$(\tau^*)$ |
| `f2_peer_dret_5d` | `mean([log(Lj[-1]/Lj[-6]) for j in PI])` | $\tfrac12\sum_j\ln\!\big(L^{(j)}_t/L^{(j)}_{t-5}\big)$ | 5 วัน | โมเมนตัมกลุ่มธนาคารระดับสัปดาห์ | $L^{(j)}_{t-5}$ |
| `f2_peer_dret_22d` | `mean([log(Lj[-1]/Lj[-23]) for j in PI])` | $\tfrac12\sum_j\ln\!\big(L^{(j)}_t/L^{(j)}_{t-22}\big)$ | 22 วัน | โมเมนตัมกลุ่มระดับเดือน — sector rotation | $L^{(j)}_{t-22}$ |
| `f2_rel_ret_intraday` | `f0_ret_open_L - f2_peer_ret_intraday` | $\ln(L_t/O_t)-\tfrac12\sum_j\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวันถึง $\tau^*$ | out/under-performance วันนี้ — สัญญาณ idiosyncratic ที่ยังไม่ถูก common factor อธิบาย | `bar_end`$(\tau^*)$ |
| `f2_peer_disp` | `std([log(Lj[-1]/Oj) for j in PI], ddof=1)` | $\mathrm{sd}_{j\in\Pi}\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวันถึง $\tau^*$ | กลุ่มเคลื่อนพร้อมกันหรือแยกกัน → ตลาดกำลังเทรด sector หรือ single-name | `bar_end`$(\tau^*)$ |
| `f2_beta_60d` | `cov(rho_L[-60:], rho_pi[-60:]) / var(rho_pi[-60:])` | $\hat\beta=\dfrac{\widehat{\mathrm{Cov}}(\rho^L,\bar\rho^{\Pi})}{\widehat{\mathrm{Var}}(\bar\rho^{\Pi})}$ บน $d\in[t-60,t-1]$ | 61 วัน | ความไวต่อ common bank factor · ใช้ถอด common component ออก | $L_{t-1}$ |
| `f2_corr_60d` | `corrcoef(rho_L[-60:], rho_pi[-60:])[0,1]` | $\hat\rho_{60}$ | 61 วัน | beta เชื่อได้แค่ไหน — beta สูงกับ corr ต่ำ = residual คือ noise | $L_{t-1}$ |
| `f2_resid_intraday` | `f0_ret_open_L - f2_beta_60d * f2_peer_ret_intraday` | $\ln(L_t/O_t)-\hat\beta\cdot\tfrac12\sum_j\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | ทั้งวัน + $\hat\beta$ 61 วัน | idiosyncratic move ของวันนี้หลังหัก common factor — ตรงกับ $\epsilon$ ของ market model | `bar_end`$(\tau^*)$ |

$\hat\beta$ ต้อง estimate จาก $d\le t-1$ **เท่านั้น** และ **ห้าม refit ด้วยข้อมูลวัน $t$** · การใช้
`rolling().apply()` ที่มีแถววัน $t$ อยู่ในหน้าต่างเป็น integrity incident ตามข้อ 1.6

**References:** Sharpe (1964), *J. Finance* 19(3), market model และ residual $\epsilon$ ·
Fama & French (1993), *JFE* 33(1), common vs idiosyncratic decomposition · Lo & MacKinlay (1990),
*RFS* 3(2), cross-autocorrelation ระหว่างหุ้นในกลุ่มเดียวกัน

#### 5.10 F3 — Causal wavelet decomposition (`H-F3`) · cap 5

**Configuration ที่ตรึงชุดเดียว ห้าม search:** input = intraday return $\{r_\tau\}$, window
$W_{wav}=16$ bar สุดท้าย, wavelet `db2` (Daubechies-2), level $J=2$, `mode='symmetric'`

$$
\{cA_2,\;cD_2,\;cD_1\}=\mathrm{DWT}_{J=2}\big(\{r_\tau\}_{\tau=\tau^*-15}^{\tau^*}\big),
\qquad
cA_{j+1}[k]=\sum_m \tilde h[m-2k]\,cA_j[m],\quad
cD_{j+1}[k]=\sum_m \tilde g[m-2k]\,cA_j[m]
$$

$$
E_j=\sum_k cD_{j,k}^2,\qquad
E_A=\sum_k cA_{J,k}^2,\qquad
RE_j=\frac{E_j}{E_A+\sum_l E_l}
$$

**เหตุผลที่เลือก 16/db2/2:** circuit breaker ข้อ 4.5 รับประกันอย่างน้อย 20 bar (regime A) จึงมี
return $\ge19$ ตัวเสมอ — window 16 พอดีโดยไม่ต้องมี branch พิเศษ · `dwt_max_level(16, db2) = 2`
จึงเป็น level สูงสุดที่ valid ทางคณิตศาสตร์ ไม่ใช่ค่าที่เลือกเอง · **trailing window ทำให้ causal
โดยโครงสร้าง** — boundary mode ใดก็ไม่อ่านอนาคตเพราะ window มีแต่อดีต แต่ตรึง `symmetric` ไว้เพื่อ
reproducibility

| ID | สูตร (code) | สูตร (สมการ) | Lookback | กลไก | Edge |
|---|---|---|---|---|---|
| `f3_wav_a2_last` | `cA2[-1]` | $cA_{2}[K_A-1]$ | 16 bar | องค์ประกอบความถี่ต่ำ ณ ปลายหน้าต่าง — เทรนด์ที่ผ่านการกรอง noise ออกแล้ว | `bar_end`$(\tau^*)$ |
| `f3_wav_a2_slope` | `polyfit(arange(len(cA2)), cA2, 1)[0]` | slope ของ OLS บน $cA_2$ | 16 bar | ทิศทางของ low-frequency component — เทรนด์ที่ rolling slope จับไม่ได้เมื่อมี noise หนา | `bar_end`$(\tau^*)$ |
| `f3_wav_re_d1` | `sum(cD1**2)/E_total` | $RE_1$ | 16 bar | สัดส่วนพลังงานความถี่สูงสุด → microstructure noise เทียบ signal | `bar_end`$(\tau^*)$ |
| `f3_wav_re_d2` | `sum(cD2**2)/E_total` | $RE_2$ | 16 bar | พลังงานย่านกลาง → การแกว่งรอบ 40–80 นาที ซึ่ง rolling operator เฉลี่ยทิ้ง | `bar_end`$(\tau^*)$ |
| `f3_wav_d1_std` | `cD1.std(ddof=1)` | $\mathrm{sd}(cD_1)$ | 16 bar | ความหยาบของ path ในย่านสูงสุด — vol แบบแยกสเกล ไม่ปนกับเทรนด์ | `bar_end`$(\tau^*)$ |

$RE_A=1-RE_1-RE_2$ จึงเป็น linear combination ของสองตัวข้างบน **ห้ามใส่เพิ่ม** (collinear โดยนิยาม)

F3 ต้องผ่าน full-series-versus-truncated-series invariance test ข้อ 10 ก่อนใช้ ตามข้อ 2.6 ·
`pywt` ต้องถูก pin version ในข้อ 12 (ยังไม่ติดตั้งในสภาพแวดล้อมปัจจุบัน)

**References:** Mallat (1989), *IEEE TPAMI* 11(7), multiresolution decomposition ·
Percival & Walden (2000), *Wavelet Methods for Time Series Analysis*, CUP · Gençay, Selçuk & Whitcher
(2001), *An Introduction to Wavelets and Other Filtering Methods in Finance and Economics*

---

#### 5.11 Feature sets, budget and drop order

**Feature set ที่ลงทะเบียนแล้ว** — set เหล่านี้คือ information set ของ ablation ในข้อ 2.6
การรวม set ใหม่นับเป็น configuration ในเพดาน 20 ต่อ symbol (ข้อ 2.7)

| Set | องค์ประกอบ | ADVANC | KBANK | บทบาท |
|---|---|---:|---:|---|
| `FS0` | F0 + F0C | 11 | 11 | fixed control ของ `H-F1` |
| `FS1` | FS0 + F1 | 32 | 32 | treatment `H-F1` · control ของ `H-F2`/`H-F3` |
| `FS2` | FS1 + F2 | — | 40 | treatment `H-F2` (KBANK เท่านั้น) |
| `FS3` | FS1 + F3 / FS2 + F3 | 37 | 45 | treatment `H-F3` · full information set |

**เพดานแข็ง: $\lvert F_s\rvert\le 48$ ต่อ symbol** · headroom ปัจจุบัน 3 (KBANK) / 11 (ADVANC) ·
ที่มาของเพดาน: convention 10–15 observation ต่อ predictor สำหรับ regression ที่ต้องการ coefficient
ที่ไม่ overfit (Harrell 2015) เทียบกับ training partition ของ fit block ที่เล็กที่สุดของ Model B ใน `S1`;
M6 generator ให้ 589 แถวก่อนตัด fallback และ 588 แถวใน fit population จริง จึงยังผ่าน $12\times48=576$

**Sample-size constraint (บังคับ):** ข้อ 6 ต้องออกแบบ fold ให้
$$N^{\min}_{train}\ \ge\ 12\,\lvert F_s\rvert$$
สำหรับทุก fit block และทุก candidate · ถ้าไม่ผ่าน ให้ตัด feature ตาม **drop order ที่ประกาศล่วงหน้า**
ด้านล่างจนกว่าจะผ่าน · **ห้ามเลือกว่าจะตัดตัวไหนหลังเห็นผล validation**

| ลำดับตัด | Feature | ผลข้างเคียง |
|---:|---|---|
| 1 | `f1_dret_60d`, `f2_beta_60d`, `f2_corr_60d`, `f2_resid_intraday` | $W$ ลดจาก 61 → 23 ทำให้ได้ training row เพิ่มด้วย |
| 2 | `f1_parkinson_5d`, `f1_dhl_1d` | เสีย range-based vol · `f1_dvol_*` ยังคุมอยู่ |
| 3 | `f1_ret_12b`, `f1_z_12b` | เสีย horizon 2 ชม. |
| 4 | ทั้ง family `F3` | **`H-F3` ต้องรายงานเป็น `NOT_TESTED` ห้ามรายงานเป็น `NOT_SUPPORTED`** |

การตัดทั้ง family ทำให้ hypothesis นั้น `NOT_TESTED` เสมอ ไม่ใช่ผลลัพธ์เชิงลบ (ข้อ 2.10)

**Warm-up:** $W=61$ วันทำการ — มาจาก `f2_beta_60d`/`f2_corr_60d` ที่ต้องมี $\rho^{L}_d$ ครบ 60 ค่า
$d\in[t-60,t-1]$ จึงต้องมี $L_{t-61}$ · $\text{effective\_start}(s)$ = วันทำการลำดับที่ 62 นับจาก
universe start ตามข้อ 3.5 · **ค่านี้ต้องถูกเขียนลง `warmup_days` ของ split registry (ข้อ 3.10)**

**F2 warm-up เพิ่มเติม:** `KTB` เริ่ม `2017-10-18` ช้ากว่า universe start ของ `KBANK`
(`2017-04-07`) · สำหรับ Model A ที่ใช้ยุค Silver การเปรียบเทียบ `H-F2` ต้องใช้ population ร่วมตาม
ข้อ 2.6 จึงกำหนดว่า **ablation `FS1` vs `FS2` ใช้ training history เริ่มที่
$\max(\text{effective\_start},\ \texttt{2017-10-18}+61\text{ วันทำการ})$** และบันทึกใน fold manifest ·
ใน `S1_GOLD_DEV` (เริ่ม `2021-01-04`) ข้อจำกัดนี้ไม่ผูกพัน — ตรวจแล้ว `BBL` และ `KTB` มีวันทำการครบ
ตรงกับ `KBANK` ทั้ง 1,366 วันของยุค Gold ไม่ขาดแม้วันเดียว

#### 5.12 Missing-value policy and imputation constants

ข้อ 4.8 อนุญาตเฉพาะ constant imputation ที่ประกาศล่วงหน้า · **ใช้ค่าเดียวกันทุก model family**
รวม tree-based ที่รับ `NaN` ได้เอง เพื่อไม่ให้ `H-M1`/`H-M3` มี information set ต่างกันโดยไม่ตั้งใจ

| Feature class | ค่า | เหตุผล |
|---|---:|---|
| log return, slope, residual, z-score, gap | `0.0` | ค่ากลางที่แปลว่า "ไม่มีการเคลื่อนไหว" |
| ratio (`f1_rv_ratio`, `f1_dvol_ratio`) | `1.0` | ratio ที่แปลว่า "สั้นเท่ายาว" |
| location ใน $[0,1]$ (`f1_loc_day`, `f1_dloc_22d`) | `0.5` | กึ่งกลางช่วง |
| $R^2$, relative energy | `0.0` | ไม่มีโครงสร้างที่อธิบายได้ |
| beta | `1.0` | สมมติเคลื่อนตามกลุ่มเต็ม — conservative กว่า 0 |
| correlation | `0.0` | ไม่มีความสัมพันธ์ |
| volatility level (`rv`, `dvol`, `parkinson`, `wav_d1_std`) | `0.0` | ค่าที่นิยามได้ ไม่ใช่ค่าที่แต่งขึ้น |
| count/flag (`n_bars`, `L_lag_bars`, `is_xd`, `ca_window_open`) | ไม่มี `NaN` โดยโครงสร้าง | — |

**ห้าม forward-fill, ห้าม interpolate, ห้าม fit imputer** ทุกกรณี (ข้อ 4.7, 4.8) · แถวที่ feature
สำคัญขาดมากพอจะถูกจับโดย circuit breaker ข้อ 4.5 และตกไป `FALLBACK_RW` ก่อนถึงขั้นนี้อยู่แล้ว ·
สัดส่วนแถวที่ถูก impute ต่อ feature ต่อ split ต้องรายงานตามข้อ 8 · **feature ที่ imputation rate
เกิน 20% ใน split ใดต้องถูกรายงานเป็น data-quality finding** ไม่ใช่ปล่อยผ่าน

#### 5.13 Banned features

| ห้าม | เหตุผล | อ้างอิง |
|---|---|---|
| $P_{s,t}$ และทุกอย่างที่ derive จากมัน · bar `session = closing_label` · bar ที่ `bar_end > c_t` | เฉลย | ข้อ 4.2, Pred Spec ข้อ 3 |
| $\operatorname{observed\_session\_close}(t)$, `SHORT_SESSION_UNSCHEDULED`, ระยะเวลาช่วงบอดที่วัดจาก bar และทุกอย่างที่ derive | **post-cutoff information** — คำนวณจาก bar ที่ปิดหลัง $c_t$ · ข้อ 4.2 ขั้น 3b อนุญาตให้ derive ค่านี้ได้เพราะใช้ **ตัดทั้งวันทิ้ง** เท่านั้น การเอามาเป็น feature ทำลายเหตุผลนั้นทั้งหมด | ข้อ 5.13 (closed decision) |
| $c_t$, $\operatorname{scheduled\_close}(t)$, `SHORT_SESSION` | **ไม่ใช่** post-cutoff แล้ว (อ่านจาก session-schedule registry ตั้งแต่ `2026-09-02`) แต่ยังห้ามเป็น feature: ภายใต้ registry ปัจจุบันมันคงที่ทุกวัน จึงเป็น constant ที่ไม่ให้ข้อมูล และถ้าอนาคตมี `special_sessions` มันจะกลายเป็น indicator ของ regime ทันที | ข้อ 5.13, ข้อ 3.6 |
| `label_source`, `session_schedule_v`, `calendar_authority` | เปลี่ยนค่าครั้งเดียวที่จุดหนึ่ง → เทียบเท่า split indicator ใน time-ordered split | ข้อ 3.6 |
| `retrieved_at`, `raw_file`, `raw_sha256`, `raw_record_id`, `is_complete`, `is_set_trading_window`, `timezone_verified`, `session_verified` | build/provenance metadata ไม่ใช่ข้อมูลตลาด · `is_complete` เป็น `true` ทุกแถว | ข้อ 4.3, Pred Spec ข้อ 3 |
| `volume`, `tick_volume`, `spread` | broker-reported มี scale/provenance/regime caveat · exploratory เท่านั้น | ข้อ 2.10, Pred Spec ข้อ 3 |
| `SCB`, `TRUE`, SET/SET50/BANK/ICT index | ไม่อยู่ใน register ข้อ 3.1 · index ไม่มี intraday source ที่ผ่าน point-in-time contract | ข้อ 2.10, Pred Spec ข้อ 8.1 |
| feature ของ `ADVANC` ในโมเดล `KBANK` และกลับกัน | ไม่ได้ลงทะเบียนใน hypothesis ใด · unit of modelling คือหนึ่งโมเดลต่อ symbol | ข้อ 2.6, 3.4 |
| centered/symmetric filter, full-series transform, two-sided smoother, `bfill`, PCA/quantile/power transform ในขั้น feature | อ่านอนาคต หรือเป็น learned transform ที่ข้อ 4.8 ห้าม | ข้อ 2.6, 4.8 |

PCA ไม่ถูกห้ามในฐานะ **representation hypothesis** `H-M2` (ข้อ 2.7) แต่ห้ามอยู่ในขั้น feature
construction ของหัวข้อนี้ — มันเป็น learned transform บน feature matrix ที่สร้างเสร็จแล้ว

#### 5.14 Blocking dependency and closed decisions

**⚠ BLOCKING — peer input ไม่อยู่ใน immutable input register:** ข้อ 2.6 ตรึง basket ของ `H-F2`
เป็น `BBL`+`KTB` แต่ข้อ 3.1 มีเพียง I1–I5 และระบุชัดว่า **ห้ามใช้ `secondary_stock/`** · family `F2`
จึงสร้างไม่ได้ภายใต้ข้อ 3 ฉบับปัจจุบัน · การแก้ที่ต้องทำก่อน freeze:

| # | Input | Path | SHA-256 (2026-09-01) |
|---:|---|---|---|
| I6 | 10m bars — `BBL` | `data/final_data/master-data-10m-v3/secondary_stock/BBL_10M_20170130_20260828.parquet` | `24a214be…8044fdc8` |
| I7 | 10m bars — `KTB` | `data/final_data/master-data-10m-v3/secondary_stock/KTB_10M_20171018_20260828.parquet` | `12143d35…848b54df` |

ต้องเพิ่ม I6/I7 เข้าข้อ 3.1 พร้อม hash และแก้ข้อห้าม `secondary_stock/` ให้เหลือเฉพาะ `SCB` และ
`TRUE` ซึ่งยัง exploratory ตามข้อ 2.10 · classification ตามข้อ 1.6 ให้ owner ตัดสินระหว่าง
**scientific change** (เพิ่มแหล่งข้อมูล) กับ **clarification** (ข้อ 2.6 อนุญาต basket นี้ไว้แล้ว
ข้อ 3.1 เขียนกว้างเกินโดยไม่ตั้งใจ) · **จนกว่าจะปิด: `F2`, `FS2` เป็น `BLOCKED` และ `H-F2` ต้อง
รายงานเป็น `NOT_TESTED` ห้ามรายงานเป็น `NOT_SUPPORTED`**

> **`RESOLVED` (`2026-09-03`)** — owner จัดเป็น **clarification** ของข้อ 2.6 ตามที่ย่อหน้าข้างบน
> เสนอไว้ · I6/I7 เข้า immutable input register แล้ว แต่ path ที่ pin ชี้ไป **point-in-time
> snapshot** ไม่ใช่ `secondary_stock/` ต้นฉบับ ตาม row-group zoning เดียวกับ I1–I3 (ข้อ 3.9)
> ดังนั้นข้อห้าม `secondary_stock/` ยังยืนตามเดิมโดยไม่ต้องแก้:
>
> | # | Input | Path ที่ pin จริง | SHA-256 |
> |---:|---|---|---|
> | I6 | 10m bars — `BBL` | `data/final_data/task3-v3-pit-snapshot/BBL_10M_20170130_20260828.parquet` | `cead18fc…37d59777` |
> | I7 | 10m bars — `KTB` | `data/final_data/task3-v3-pit-snapshot/KTB_10M_20171018_20260828.parquet` | `2b9d2a87…e0d31cd81` |
>
> ขอบเขตที่อนุมัติคือ **ราคา/return ของ BBL และ KTB เท่านั้น ไม่ใช้ volume** — loader อ่านผ่าน
> `BAR_COLUMNS` ชุดเดียวกับ I1/I2 จึงบังคับข้อนี้ด้วยโครงสร้าง ไม่ใช่ด้วยวินัย · peer bar ทุกวัน
> ถูกตัดด้วย $c_t$ ของ **symbol เป้าหมาย** และวันที่ peer ไม่มีข้อมูลถูกเก็บเป็นแถว `NaN`
> ชัดเจน เพื่อให้ตำแหน่ง lookback เดินตามปฏิทินของ symbol เป้าหมาย · `F2`, `FS2` และ
> `H-F2` จึงเป็น `TESTED` แล้ว
>
> **PyWavelets ก็ปิดพร้อมกัน** — `PyWavelets==1.9.0` เป็น Task 3-only dependency ใน
> `src/task3/requirements_task3.txt` + hash pin ใน `requirements-lock-task3-v3.txt` ทำให้
> `F3`, `FS3` และ `H-F3` ออกจากสถานะ `BLOCKED` เช่นกัน

**Closed decisions ของหัวข้อนี้:**

1. **bar หลัง $c_d$ ของวันก่อนหน้าไม่เข้าอนุกรมใด** (ข้อ 5.3) — เสียข้อมูล ~3–4 bar/วัน แลกกับ
   กฎเดียวที่ทุกวันใช้เหมือนกันและ gate G3 ที่ไม่ต้องมี branch พิเศษ
2. **$\operatorname{session\_close}$ และ derivative เป็น feature ไม่ได้** (ข้อ 5.13) — ทางเลือกที่ถูก
   ปฏิเสธคือใส่ `blind_minutes` เป็น feature ซึ่งจะฉีด post-cutoff information เข้าโมเดลโดยตรง
3. **daily series ปรับ XD ด้วย total-return convention** (ข้อ 5.4) — ทางเลือกที่ถูกปฏิเสธคือใช้ราคา
   unadjusted แล้วยอมรับ jump เทียม $-\delta/P$ ซึ่งจะเข้าไปในทุก window ที่คลุมวัน XD
4. **wavelet ตรึงชุดเดียว `16/db2/J=2/symmetric`** (ข้อ 5.10) — ไม่มี search เพราะข้อ 2.6 บังคับให้
   pre-register configuration เดียว
5. **imputation constant ใช้ค่าเดียวกันทุก model family** (ข้อ 5.12) — tree family รับ `NaN` ได้ แต่
   ถ้าปล่อยให้ต่างกัน `H-M1`/`H-M3` จะเปรียบเทียบข้าม information set ซึ่งข้อ 2.9 ห้าม

ก่อนเปลี่ยนข้อ 5 เป็น `เสร็จแล้ว` ต้อง (1) ปิด blocking dependency I6/I7 ตามข้อ 1.6 (2) owner อนุมัติ
normative text นี้ (3) ปิด Claude Opus Max review และ (4) วัดจำนวนวัน `XD_UNKNOWN` แล้วบันทึกลง
split registry ตามข้อ 5.4

ข้อ 5 มอบรายละเอียดต่อไปนี้ให้หัวข้อเจ้าของ: fold ที่ต้องผ่าน $N^{\min}_{train}\ge12\lvert F_s\rvert$
→ ข้อ 6 · การ fit standardization ต่อ fit block → ข้อ 4.8 + ข้อ 6 · imputation-rate reporting และ
F2/CA slices → ข้อ 8 · gate ที่ assert ว่า $g_t$ และ $P_{s,t}$ ไม่เข้า feature matrix, wavelet
invariance test และ peer-XD outlier diagnostic → ข้อ 10 · การนับ `FS0`–`FS3` ในเพดาน 20 configs →
ข้อ 11 · การ pin version ของ `pywt` → ข้อ 12

**References (มาตรฐานอ้างอิงของหัวข้อ 5):**

- Andersen, Bollerslev, Diebold & Labys (2003), *Modeling and Forecasting Realized Volatility*,
  Econometrica 71(2):579–625 · [doi:10.1111/1468-0262.00418](https://doi.org/10.1111/1468-0262.00418)
- Andersen & Bollerslev (1997), *Intraday Periodicity and Volatility Persistence*, J. Empirical
  Finance 4(2–3):115–158 · [doi:10.1016/S0927-5398(97)00004-2](https://doi.org/10.1016/S0927-5398(97)00004-2)
- Cont (2001), *Empirical Properties of Asset Returns: Stylized Facts*, Quantitative Finance
  1(2):223–236 · [doi:10.1080/713665670](https://doi.org/10.1080/713665670)
- Corsi (2009), *A Simple Approximate Long-Memory Model of Realized Volatility*, J. Financial
  Econometrics 7(2):174–196 · [doi:10.1093/jjfinec/nbp001](https://doi.org/10.1093/jjfinec/nbp001)
- Fama & French (1993), *Common Risk Factors in the Returns on Stocks and Bonds*, JFE 33(1):3–56 ·
  [doi:10.1016/0304-405X(93)90023-5](https://doi.org/10.1016/0304-405X(93)90023-5)
- Gençay, Selçuk & Whitcher (2001), *An Introduction to Wavelets and Other Filtering Methods in
  Finance and Economics*, Academic Press
- George & Hwang (2004), *The 52-Week High and Momentum Investing*, J. Finance 59(5):2145–2176 ·
  [doi:10.1111/j.1540-6261.2004.00695.x](https://doi.org/10.1111/j.1540-6261.2004.00695.x)
- Gu, Kelly & Xiu (2020), *Empirical Asset Pricing via Machine Learning*, RFS 33(5):2223–2273 ·
  [doi:10.1093/rfs/hhaa009](https://doi.org/10.1093/rfs/hhaa009)
- Harrell (2015), *Regression Modeling Strategies*, 2nd ed., Springer ·
  [doi:10.1007/978-3-319-19425-7](https://doi.org/10.1007/978-3-319-19425-7)
- Jegadeesh & Titman (1993), *Returns to Buying Winners and Selling Losers*, J. Finance 48(1):65–91 ·
  [doi:10.1111/j.1540-6261.1993.tb04702.x](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x)
- Lehmann (1990), *Fads, Martingales, and Market Efficiency*, QJE 105(1):1–28 ·
  [doi:10.2307/2937816](https://doi.org/10.2307/2937816)
- Lo & MacKinlay (1990), *When Are Contrarian Profits Due to Stock Market Overreaction?*,
  RFS 3(2):175–205 · [doi:10.1093/rfs/3.2.175](https://doi.org/10.1093/rfs/3.2.175)
- Mallat (1989), *A Theory for Multiresolution Signal Decomposition*, IEEE TPAMI 11(7):674–693 ·
  [doi:10.1109/34.192463](https://doi.org/10.1109/34.192463)
- Microsoft Qlib — Alpha158 / Alpha360 benchmark feature sets ·
  [github.com/microsoft/qlib](https://github.com/microsoft/qlib)
- Parkinson (1980), *The Extreme Value Method for Estimating the Variance of the Rate of Return*,
  J. Business 53(1):61–65 · [doi:10.1086/296071](https://doi.org/10.1086/296071)
- Percival & Walden (2000), *Wavelet Methods for Time Series Analysis*, Cambridge University Press ·
  [doi:10.1017/CBO9780511841040](https://doi.org/10.1017/CBO9780511841040)
- Roll (1984), *A Simple Implicit Measure of the Effective Bid-Ask Spread*, J. Finance
  39(4):1127–1139 · [doi:10.1111/j.1540-6261.1984.tb03897.x](https://doi.org/10.1111/j.1540-6261.1984.tb03897.x)
- Sharpe (1964), *Capital Asset Prices*, J. Finance 19(3):425–442 ·
  [doi:10.1111/j.1540-6261.1964.tb02865.x](https://doi.org/10.1111/j.1540-6261.1964.tb02865.x)
