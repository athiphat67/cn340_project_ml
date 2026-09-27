# Task 3 v4 — Feature formula registry (F0–F3)

สถานะ: **DRAFT — เสนออนุมัติ D06** · วันที่ 2026-09-06 · เจ้าของการตัดสินใจ: Big
อ้างอิง [PROTOCOL.md](PROTOCOL.md) §7 (feature contract), §5 (preprocessing), §10.2 (formula verification)
แหล่งที่ตรวจแล้ว: [research/feature_sources_price.md](research/feature_sources_price.md) ·
[research/feature_sources_wavelet_peer.md](research/feature_sources_wavelet_peer.md)

## 0. เอกสารนี้ผูกมัดอะไร

| ผูกมัด | ไม่ผูกมัด / ไม่ได้อ้าง |
|---|---|
| Feature ID, สมการ, หน่วยเวลา, endpoint, latest allowed input | ว่า feature ใดมี predictive value ต่อ closing gap |
| Missing/undefined policy, reason code, imputation constant | ว่าแหล่งอ้างอิงรับรองผลลัพธ์ — รับรองเฉพาะสูตร (§10.2) |
| Fit scope, warm-up, feature-set membership, drop order | สิทธิ์อ่านข้อมูล, thresholds ที่รอ Q06/S11 และตาราง experiment |
| Test ID ที่ implementation ต้องผ่านก่อนใช้ feature | ว่า implementation ปัจจุบันผ่าน tests แล้ว (ยังไม่มีโค้ด) |

**Feature ที่ไม่อยู่ในเอกสารนี้ห้ามเข้าโมเดลทุกกรณี** การเพิ่มหลัง freeze เป็น scientific change ตาม §6
ทุกสูตรอ้าง source ID ในข้อ 14 · source ที่รับรอง "กลไก" ไม่ใช่ source ที่รับรอง "สูตร" และไม่แทน causal proof

### ค่าที่ยังเปิดอยู่ (ต้องปิดก่อน M2 ไม่ใช่ก่อนอนุมัติเอกสารนี้)

| รายการ | ขึ้นกับ | ผลถ้ายังไม่ปิด |
|---|---|---|
| `min_coverage` ต่อหน้าต่าง | Q06 coverage/gap report | ใช้ค่าเดียวกันทุก feature เมื่ออนุมัติ; ห้ามตั้งเองจากผล validation |
| Staleness threshold ของ origin | S11 / Q07 | `f0c_origin_age` ยังคำนวณได้ แต่กติกาคัดวันยังไม่มี |
| Session schedule ที่ยืนยันแล้ว | Q03 | trading-minute clock (FR-01) ยังรันไม่ได้ — ห้ามอนุมานจากแท่งสุดท้าย |
| ~~`pywt` version + cross-check W5~~ | **ปิดแล้ว 2026-09-06** | cross-check ผ่านกับ `pywt 1.8.0` ใน `.venv/lib/python3.11` · ดูข้อ 11.7 |
| Label vintage/`label_lag` ต่อ arm | S06/S07 | `f1_gap_*` ยังระบุวันที่ใช้ได้ไม่ครบ |
| **Corporate-action ledger** (XD date + `δ_d`) | PROTOCOL §3.5 Q10 | Source pin แล้ว (Yahoo `events.dividends` + SETSMART `prior`) · เหลือยืนยัน ex-date/timezone และเทียบสองแหล่งใน M1 · ครอบคลุมเฉพาะ **cash dividend** ไม่รวม split/rights/stock dividend · ห้ามใส่ `0` แทน — ไม่มี ledger = `XD_UNKNOWN` |

## 1. ตารางการตัดสินใจของเอกสารนี้

| ID | การตัดสินใจ | เหตุผลสั้น |
|---|---|---|
| **FR-01** | หน่วย lookback intraday ทุกตัวคือ **trading minute (tm)** บน schedule ที่ยืนยันแล้ว ไม่ใช่จำนวนแถว | แถวหายทำให้ horizon เปลี่ยนเงียบ ๆ; §7 ห้ามพอร์ต "3 แท่ง" มาเป็น "30 นาที" |
| **FR-02** | Anchor ของทุกหน้าต่าง intraday คือ `bar_end` ของ origin ($\theta$) ไม่ใช่ cutoff | ทำให้ "return 30 นาที" เป็น 30 นาทีจริง; ความเก่าของ origin ไปอยู่ที่ `f0c_origin_age` |
| **FR-03** | Endpoint ที่ไม่มีแท่ง = **MISSING** ห้าม forward-fill และ **ห้าม index ติดลบ wrap** | negative index ใน Python/NumPy วนไปท้ายอาร์เรย์เงียบ ๆ (T-13) |
| **FR-04** | สถิติที่ใช้ผลตอบแทนหลายค่า (RMS, wavelet) ใช้ grid **10 tm** ต่อ session segment | 1min sampling มี bid-ask bounce ตาม ABDL1; 10 tm รักษา measurement interval ของ v3 |
| **FR-05** | ห้ามสร้าง return คร่อม session break ทุกกรณี | ผลต่างข้าม 2 ชั่วโมงพักไม่ใช่ผลตอบแทน 10 นาที |
| **FR-06** | เปลี่ยนชื่อ `f0_rv_intraday` → **`f0_rms_intraday`** | $\sqrt{\mathrm{mean}(r^2)}\ne\sqrt{\sum r^2}$; ABDL1 vs NIST-RMS เป็นคนละปริมาณ |
| **FR-07** | เปลี่ยนชื่อ `f2_resid_intraday` → **`f2_hedged_intraday`** | ไม่ได้ลบ $\hat\alpha$ และ horizon ไม่ตรงกับที่ fit beta → ไม่ใช่ OLS residual |
| **FR-08** | `f2_beta_60d`/`f2_corr_60d` เป็น **rolling causal feature** ไม่ใช่ fitted state | คำนวณใหม่ทุกแถวจาก $d\le t-1$ เท่านั้น; ไม่ freeze ต่อ fit block |
| **FR-09** | F3 input = **16 ผลตอบแทน 10 tm** เรียงตาม session segment | 160 tm ยาวกว่าช่วงบ่าย จึงเป็น session-compressed sequence ไม่ใช่สเปกตรัม 160 นาที wall-clock |
| **FR-10** | ชุดอ้างอิงมี F2 เฉพาะ **KBANK** | ADVANC ไม่มี telecom peer ที่มี history; bank basket เป็น broad-market proxy → backlog ข้อ 13 |
| **FR-11** | Sample SD ทุกตัวใช้ **`ddof=1`** | SciPy `zscore` default เป็น `ddof=0` (SP-Z) → ต้องระบุ ไม่รับ default |
| **FR-12** | **undefined ≠ missing**: ต้องบันทึก reason code ก่อน imputation | หารด้วยศูนย์กับข้อมูลขาดคนละสาเหตุ; ห้ามใส่ epsilon ที่ไม่ได้ลงทะเบียน |

## 2. Symbol dictionary

ทุกสูตรใช้สัญลักษณ์ชุดนี้เท่านั้น · code column เป็น normative pseudocode ไม่ใช่ implementation

| สัญลักษณ์ | นิยาม | อ้างอิง |
|---|---|---|
| $c_t$ | cutoff = `15:59:00` Asia/Bangkok ของวัน $t$ | §2.3 |
| $\mathcal S_t$ | ลำดับ **trading minute** ของวัน $t$ จาก schedule ที่ยืนยันแล้ว (Q03) นับเฉพาะนาทีในช่วงซื้อขายต่อเนื่อง ไม่รวมพัก/auction | FR-01 |
| $\mathcal M_t$ | $\{u\in\mathcal S_t: u\le c_t\}$ เรียงจากเก่าไปใหม่ · ดัชนีสุดท้าย $=\lvert\mathcal M_t\rvert-1$ | FR-01 |
| $B_t$ | แท่ง 1min ของ **วัน $t$ เท่านั้น** ที่ `bar_end` $\in\mathcal M_t$ และผ่าน Q04–Q07 | §3.2, §3.5 |
| $c(u)$ | close ของแท่งใน $B_t$ ที่ `bar_end` $=u$ · ไม่มีแท่ง → `MISSING_ENDPOINT` | FR-03 |
| $\theta$ | `bar_end` ของแท่งล่าสุดใน $B_t$ · $L_t=c(\theta)$ = forecast origin | §2.4 |
| $m_\theta$ | ดัชนีของ $\theta$ ใน $\mathcal M_t$ · $m_\theta\le\lvert\mathcal M_t\rvert-1$ เสมอ | FR-02 |
| $\mathrm{at}(k)$ | $\mathcal M_t[\,m_\theta-k\,]$ · $m_\theta-k<0$ → `WINDOW_UNDERFLOW` ห้าม wrap | FR-02, FR-03 |
| $O_t$ | `open` ของแท่งแรกใน $B_t$ ที่อยู่ในช่วงซื้อขายต่อเนื่อง | §2.4 |
| $H_t,\Lambda_t$ | $\max_{\tau\in B_t}h_\tau$, $\min_{\tau\in B_t}l_\tau$ | — |
| $G^{(10)}_t$ | ลำดับผลตอบแทน 10 tm ตาม FR-04/FR-05 (นิยามข้อ 3.3) | FR-04 |
| $P_d$ | official close วัน $d$ ตาม label source ของ arm นั้น (S07) | §3.3 |
| $\delta_d$ | เงินปันผลต่อหุ้นที่ขึ้น XD วัน $d$ (0 ถ้าไม่ใช่วัน XD) · `AMOUNT_UNVERIFIED` | §3.2 |
| $\rho_d$ | adjusted daily log return (ข้อ 3.5) | Z1 |
| $\ell_d=\sum_{u\le d}\rho_u$ | adjusted cumulative log price | — |
| $g_d=\ln(P_d/L_d)$ | closing gap ที่เกิดจริงของวัน $d$ · **ใช้ได้เฉพาะ $d\le t-1$ ที่ label พร้อมตาม `label_lag`** | S06 |
| $D_t$ | daily frame ที่ **ไม่มีแถววัน $t$ อยู่จริง** (destructive drop) | ข้อ 3.6 |
| $\Pi$ | peer basket ของ KBANK = $\{$`BBL`,`KTB`$\}$ น้ำหนัก $(\tfrac12,\tfrac12)$ ตรึง | FR-10, §7.2 |

## 3. กติกากลาง — ใช้กับทุก family

### 3.1 Trading-minute clock (FR-01)

$\mathcal S_t$ มาจาก **schedule ที่ยืนยันแล้วเท่านั้น** ไม่ใช่จากแท่งที่มีอยู่ในไฟล์
วันที่ schedule ยืนยันไม่ได้เป็น `BLOCKED_SESSION` ตาม S14 และไม่สร้าง feature ของวันนั้น

ผลของการนับตาม schedule แทนตามแถว: แท่งที่หายไป **ไม่เลื่อน** endpoint
`ret_30m` ยังหมายถึงจุดเวลาห่าง 30 tm เสมอ ถ้าจุดนั้นไม่มีแท่ง ค่าจะเป็น missing ไม่ใช่เลื่อนไปหาแท่งอื่น

ตัวอย่างเดินนาฬิกา (schedule สังเคราะห์เพื่อทดสอบ boundary: เช้า `10:01`–`12:30`, บ่าย `14:31`–`16:30`,
$\lvert\mathcal M_t\rvert=239$, $\theta=$ `15:59`):

| $k$ (tm) | $\mathrm{at}(k)$ | หมายเหตุ |
|---:|---|---|
| 1 | `15:58` | — |
| 10 | `15:49` | — |
| 30 | `15:29` | อยู่ในช่วงบ่ายทั้งหมด |
| 60 | `14:59` | อยู่ในช่วงบ่ายทั้งหมด |
| 88 | `14:31` | นาทีแรกของช่วงบ่าย |
| 89 | `12:30` | **ข้ามพักกลางวัน** — ระยะ wall-clock 3 ชม. 29 นาที |
| 120 | `11:59` | `f1_ret_120m` คร่อมพัก **ทุกวันปกติ** จึงห้ามเรียกว่า "return 2 ชั่วโมง" |
| 239 | `WINDOW_UNDERFLOW` | ต้อง fail ไม่ใช่ wrap ไปท้ายอาร์เรย์ |

ถ้า origin เก่า (เช่น $\theta=$ `15:52`, `origin_age` $=7$ tm) endpoint ทุกตัวเลื่อนตาม anchor:
$\mathrm{at}(30)=$ `15:22`, $\mathrm{at}(120)=$ `11:52` — horizon ยังเป็น 30/120 tm เท่าเดิมตาม FR-02

### 3.2 Missing เทียบ undefined (FR-12)

| Reason code | เกิดเมื่อ | ตัวอย่าง |
|---|---|---|
| `MISSING_ENDPOINT` | ต้องการ $c(u)$ แต่ไม่มีแท่งที่ผ่าน gate ณ $u$ | `f0_ret_30m` เมื่อ `15:29` ไม่มีแท่ง |
| `WINDOW_UNDERFLOW` | หน้าต่างยาวกว่าข้อมูลที่มีในวันนั้น/ประวัติ | `f1_ret_120m` ในวัน short session |
| `LOW_COVERAGE` | สัดส่วนแท่งที่สังเกตได้ในหน้าต่าง < `min_coverage` | RMS ทั้งวันที่มีแท่งครึ่งเดียว |
| `UNDEFINED_ZERO_DENOM` | ตัวส่วนเป็น 0 ตามนิยาม | $H_t=\Lambda_t$ ใน `f1_loc_day` |
| `UNDEFINED_ZERO_VARIANCE` | ตัวแปรคงที่ทำให้สถิติไม่นิยาม | ราคาคงที่ใน `f1_trend_r2_120m`, `f2_corr_60d` |
| `ZERO_COEFFICIENT_ENERGY` | $T=0$ ใน F3 | input เป็นศูนย์ทั้งหมด |
| `LABEL_UNAVAILABLE` | label ที่ต้องใช้ยังไม่พร้อมตาม `label_lag` | `f1_gap_lag1` |
| `PEER_UNAVAILABLE` | peer ไม่ผ่าน availability ณ $c_t$ ของ **แถวนี้** | `f2_*` |
| `CA_UNKNOWN` | หน้าต่างคลุมวันที่ `XD_UNKNOWN` | daily features |

ทุก reason code ต้องบันทึกต่อ feature ต่อแถว **ก่อน** imputation ของข้อ 9
ห้ามยุบทุกกรณีเป็น `NaN` เดียวแล้วรายงานเป็น missing rate เดียว

### 3.3 Return grid 10 tm (FR-04, FR-05)

สร้าง endpoint แยก **ต่อ session segment** ของวัน $t$:

- ช่วงบ่าย: anchor ที่ $\theta$ แล้วถอยทีละ 10 tm จนกว่าจะออกนอก segment
- ช่วงเช้า: anchor ที่ trading minute สุดท้ายของช่วงเช้า แล้วถอยทีละ 10 tm

$G^{(10)}_t$ = ผลตอบแทน $\ln\!\big(c(u_i)/c(u_{i-1})\big)$ ของ endpoint ที่ **ติดกันภายใน segment เดียวกัน**
เรียงตามเวลา (เช้าก่อนบ่าย) · ผลตอบแทนคร่อมพักกลางวันไม่มีอยู่ในลำดับนี้เลย

บน schedule สังเคราะห์ข้างต้น: บ่ายให้ endpoint `14:39,14:49,…,15:59` (8 returns)
เช้าให้ `10:10,10:20,…,12:30` (14 returns) รวม $\lvert G^{(10)}_t\rvert=22$

**ข้อจำกัดที่ต้องประกาศ:** ลำดับนี้เป็น session-compressed ไม่ใช่ sampling ที่สม่ำเสมอบน wall clock
สถิติที่คำนวณจากมันจึงไม่ใช่ realized volatility ของทั้งวัน และไม่ผูกกับย่านความถี่ wall-clock ใด [ABDL1, W4]

### 3.4 Coverage

ทุกหน้าต่างต้องบันทึกคู่ $(n_{\text{obs}}, n_{\text{sched}})$: จำนวนค่าที่ใช้จริง และจำนวนที่ schedule ควรมี
$\mathrm{cov}=n_{\text{obs}}/n_{\text{sched}}$ · `cov` $<$ `min_coverage` → `LOW_COVERAGE`

**`min_coverage` ยังไม่กำหนดค่า** ต้องเสนอจากผล Q06 แล้วอนุมัติตาม S11 ก่อนใช้
ห้ามเลือกจากผล validation · การบันทึก $n$ ไม่ได้แก้ bias ของข้อมูลที่หาย: ความผันผวนจะต่ำกว่าจริง
อย่างเป็นระบบเมื่อแท่งที่ผันผวนหายไป [ABDL1]

### 3.5 Corporate action ระดับ feature

ข้อ §3.2 ห้ามแก้ราคาใน source · การปรับ XD ทำที่ระดับ feature ด้วย cash-dividend total-return convention [Z1]

$$
\rho_d=\ln\!\left(\frac{P_d+\delta_d}{P_{d-1}}\right)\ (d\le t-1),
\qquad
\rho_t=\ln\!\left(\frac{L_t+\delta_t}{P_{t-1}}\right)
$$

- เป็น specialization สำหรับ **เงินปันผลเงินสด ฐานจำนวนหุ้นไม่เปลี่ยน** ไม่ครอบคลุม split/rights/stock dividend/merger [Z1]
- ห้ามบวกปันผลซ้ำถ้าอนุกรมราคาถูกปรับเป็น total return มาแล้ว
- **Fail-closed:** วันที่ `XD_UNKNOWN` → $\rho_d=$ missing และทุก feature ที่หน้าต่างคลุมวันนั้นเป็น `CA_UNKNOWN`
- Peer **ไม่มี CA ledger** จึงไม่ปรับ XD — เป็น known limitation ที่ต้องรายงาน และต้องมี diagnostic
  flag overnight peer return $\lvert\cdot\rvert>3\%$ เป็น proxy ของวัน peer-XD
- ไม่มีบันทึก corporate action ไม่ใช่หลักฐานว่าไม่มีปันผล [Z1]

### 3.6 Daily series และ destructive drop

- Lookback ของอนุกรม daily นับเป็น **วันทำการ** ห้ามปนหน่วยกับ tm
- ก่อน `rolling`/`shift`/`expanding` ต้อง **materialize $D_t$ ที่ไม่มีแถววัน $t$ อยู่จริง**
  ห้าม mask ห้าม `where` ห้ามพึ่ง `shift(1)` บนตารางที่ยังมีแถววัน $t$
- ค่าของวัน $t$ ที่เข้าสูตร daily ได้มีเพียง $L_t$, $\ell_t$, $\delta_t$ ซึ่งส่งเข้ามาเป็น scalar แยก
- วันทำการที่ label ยังไม่พร้อมตาม `label_lag` **ห้ามข้ามแล้วขยายหน้าต่างย้อนไปไกลขึ้นเงียบ ๆ**
  → หน้าต่างนั้นเป็น `LABEL_UNAVAILABLE` [research/feature_sources_price.md §5]

### 3.7 Peer alignment

1. $L^{(j)}_t$ = close ของแท่งล่าสุดของ peer $j$ ที่ `bar_end` $\le \theta$ — **ขอบขวาของ own origin**
   ไม่ใช่ $c_t$ และไม่ใช่ `session_close`/cutoff ของ peer เอง · เหตุผล: เมื่อ origin ของเราเก่า
   การเทียบ own ที่จบ `15:52` กับ peer ที่จบ `15:59` ทำให้ `f2_rel_*`/`f2_hedged_*` วัดคนละหน้าต่าง ·
   $\theta\le c_t$ เสมอ กติกานี้จึงเข้มกว่าเงื่อนไข cutoff ไม่ผ่อนลง · บันทึก `peer_age_j` ต่อ peer ต่อแถว
2. Peer ไม่มี label ใน source จึงใช้ $\rho^{(j)}_d=\ln\!\big(L^{(j)}_d/L^{(j)}_{d-1}\big)$ และฝั่ง own
   ที่คู่กันต้องใช้ $\rho^{L}_d=\ln(L_d/L_{d-1})$ ให้ construction เหมือนกันทั้งสองฝั่ง
3. **น้ำหนักตรึง $(\tfrac12,\tfrac12)$** peer ขาดหนึ่งตัว **ห้าม** เปลี่ยนอีกตัวเป็นน้ำหนัก 1
   → ทั้ง basket เป็น `PEER_UNAVAILABLE` ในวันนั้น [research/feature_sources_wavelet_peer.md]
4. คู่วันของ $(x_d,y_d)$ ต้องเป็นชุดเดียวกันเป๊ะ ห้ามเปลี่ยน index set เงียบ ๆ เมื่อฝั่งใดขาด

### 3.8 กฎห้าม (ban list)

`forward-fill` · `interpolate` · `bfill` · `center=True` · two-sided filter · transform ทั้งอนุกรมแล้วค่อยตัดท้าย ·
ใช้ row index แทน timestamp เป็นตัวแปร $x$ ของ OLS · `ddof=0` สำหรับ sample SD · epsilon ที่ไม่ได้ลงทะเบียน ·
`groupby(...).last()` บนตารางที่ยังมีแท่ง `closing_label` · fit scaler/imputer ก่อนแบ่ง fold ·
merge peer ด้วย `trade_date` อย่างเดียว · negative index ที่ wrap

## 4. F0 — Core control features · cap 5

**บทบาท:** fixed control ของ ablation ทุกชุด และเป็น regressor ของ baseline `B2_OLS` (§8)
นิยามต้องตรงกับ §2.4 ทุกบิต

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f0_ret_prev_open` | $\ln\!\big((O_t+\delta_t)/P_{t-1}\big)$ | ข้ามคืน 1 วันทำการ | $O_t$, $P_{t-1}$ | $P_{t-1}$ ขาด → `LABEL_UNAVAILABLE`; `XD_UNKNOWN` → `CA_UNKNOWN` | Z1 §1.2.2.2/§1.2.3 |
| `f0_ret_open_L` | $\ln(L_t/O_t)$ | เปิดตลาด → $\theta$ | $\theta$ | $O_t$ ขาด → `MISSING_ENDPOINT` | Z1 (log return identity) |
| `f0_ret_30m` | $\ln\!\big(L_t/c(\mathrm{at}(30))\big)$ | 30 tm | $\theta$ | ไม่มีแท่งที่ `at(30)` → `MISSING_ENDPOINT` | Z1 |
| `f0_range_intraday` | $(H_t-\Lambda_t)/L_t$ | ต้นวัน → $\theta$ | $\theta$ | $L_t\le 0$ ถูกกันด้วย Q05 | TI-STOCH (range), project normalization |
| `f0_rms_intraday` | $\sqrt{\frac1n\sum_{r\in G^{(10)}_t} r^2}$ | ต้นวัน → $\theta$, grid 10 tm | $\theta$ | $n=0$ → `WINDOW_UNDERFLOW`; cov ต่ำ → `LOW_COVERAGE` | NIST-RMS; ABDL1 (ข้อจำกัด) |

**หน่วยและสิ่งที่ห้ามอ้าง:**

- `f0_ret_prev_open` เป็นการปรับ **เงินปันผลเงินสด** เท่านั้น (ข้อ 3.5) ไม่ใช่ total-return adjustment เต็มรูป
- `f0_range_intraday` **ไม่ใช่** Parkinson variance — เป็น range ที่ normalize ด้วยราคา origin ตามนิยามโครงการ [PK1]
- `f0_rms_intraday` หน่วยคือ "log return ต่อ 10 tm" · $\mathrm{RMS}=\mathrm{RVol}/\sqrt n$ และ
  $\mathrm{RVol}=\sqrt{\sum r^2}$ เป็นคนละปริมาณ (FR-06) · **ห้ามเรียกว่า realized volatility ของทั้งวัน**
  เพราะสังเกตเฉพาะช่วงก่อน cutoff และ sampling เป็น session-compressed [ABDL1, NIST-RMS]

## 5. F0C — Calendar, session และ quality controls · cap 6

**บทบาท:** mandatory control อยู่ในทุก feature set รวมชุดควบคุม

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f0c_dow_sin` | $\sin(2\pi\,\mathrm{dow}_t/5)$ | 0 | `trade_date` | ไม่มี (`dow` $\in\{0..4\}$) | trigonometric encoding (ไม่อ้าง source ทางการเงิน) |
| `f0c_dow_cos` | $\cos(2\pi\,\mathrm{dow}_t/5)$ | 0 | `trade_date` | ไม่มี | เช่นเดียวกัน |
| `f0c_cover_day` | $n_{\text{obs}}(B_t)/n_{\text{sched}}(\mathcal M_t)$ | ต้นวัน → $\theta$ | $\theta$ | ไม่มีโดยโครงสร้าง; ต้องมี schedule (Q03) | ข้อ 3.4 |
| `f0c_origin_age` | $\lvert\mathcal M_t\rvert-1-m_\theta$ (tm) | 0 | $\theta$ | ไม่มี; ไม่มี origin → แถวเป็น `NO_VALID_ORIGIN` ตาม §2.4 | §3.1 (S11) |
| `f0c_is_xd` | $\mathbb 1[\text{XD}_t]$ | 0 | CA ledger ก่อน $c_t$ | ไม่มี | §3.2 |
| `f0c_ca_window_open` | $\mathbb 1\big[\exists\,d\in[t-60,t]:\texttt{XD\_UNKNOWN}_d\big]$ | 61 วันทำการ | CA ledger ก่อน $c_t$ | ไม่มี | §3.2 |

- `f0c_dow_*` เข้ารหัส 5 ระดับเป็นสองคอลัมน์บนวงกลมหน่วย ค่าคู่ $(\sin,\cos)$ ไม่ซ้ำกันทั้ง 5 วัน
  จึงไม่สูญข้อมูล · **กลไก seasonality ยังเป็น `MECHANISM_UNVERIFIED` ในโครงการนี้** ไม่ได้อ้างว่ามีจริง
- `f0c_cover_day` แทน `f0c_n_bars` ของ v3: ที่ 1min จำนวนแท่งดิบปนกับความยาววันของ schedule
  จึงใช้สัดส่วนแทน และรายงาน $n_{\text{obs}}$ เป็น diagnostic column ไม่ใช่ feature
- `f0c_origin_age` หน่วยเป็น **trading minute** วัดจาก `bar_end` ไม่ใช่อายุธุรกรรมล่าสุดในแท่ง (§3.1)
- `f0c_ca_window_open` อาจเป็นค่าคงที่ 0 ทั้ง split → build report ต้องรายงานเป็น zero-variance feature
  และห้ามตีความค่าคงที่ว่าเป็นสัญญาณ

## 6. F1 — Own-price multi-horizon state · cap 21

**บทบาท:** treatment ของ `H-F1` · ใช้เฉพาะราคา/OHLC ของหุ้นเป้าหมาย · ใช้ได้ทั้ง KBANK และ ADVANC

### 6.1 F1a — Intraday momentum · cap 3

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_ret_10m` | $\ln\!\big(L_t/c(\mathrm{at}(10))\big)$ | 10 tm | $\theta$ | `MISSING_ENDPOINT` | Z1 |
| `f1_ret_60m` | $\ln\!\big(L_t/c(\mathrm{at}(60))\big)$ | 60 tm | $\theta$ | `MISSING_ENDPOINT` | Z1 |
| `f1_ret_120m` | $\ln\!\big(L_t/c(\mathrm{at}(120))\big)$ | 120 tm | $\theta$ | `MISSING_ENDPOINT` / `WINDOW_UNDERFLOW` | Z1 |

**ต้องประกาศ:** `f1_ret_120m` คร่อมพักกลางวันทุกวันปกติ (ข้อ 3.1) เป็น **120 trading minutes**
ไม่ใช่ 2 ชั่วโมง wall-clock · v3 `f1_ret_1b/6b/12b` (หน่วยแท่ง 10 นาที) ถูกแทนด้วยสามตัวนี้ตาม FR-01

### 6.2 F1b — Intraday trend strength · cap 2

Fit $\ln c(u_i)=a+b\,x_i+\epsilon_i$ โดย $x_i$ = **จำนวน trading minute ที่ผ่านไปนับจากต้นหน้าต่าง**
และ $u_i$ = `bar_end` ของแท่งที่ผ่าน gate ทุกแท่งใน $[\mathrm{at}(120),\theta]$ · ห้ามใช้ลำดับแถวเป็น $x_i$ [NIST-LS]

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_slope_120m` | $\hat b=\dfrac{\sum_i(x_i-\bar x)(y_i-\bar y)}{\sum_i(x_i-\bar x)^2}$, $y_i=\ln c(u_i)$ | 120 tm | $\theta$ | $\sum(x_i-\bar x)^2=0$ → `UNDEFINED_ZERO_VARIANCE` | NIST-LS |
| `f1_trend_r2_120m` | $R^2=1-\dfrac{\sum_i(y_i-\hat a-\hat b x_i)^2}{\sum_i(y_i-\bar y)^2}$ | 120 tm | $\theta$ | ราคาคงที่ ($\sum(y_i-\bar y)^2=0$) → `UNDEFINED_ZERO_VARIANCE` | SKL-R2 |

- หน่วยของ slope คือ **log price ต่อ 1 trading minute** (v3 เป็นต่อแท่ง 10 นาที — ต่างกัน 10 เท่า)
- ห้ามรับค่าแทน $R^2$ จาก default ของไลบรารีเมื่อไม่นิยาม ต้องเดินเส้นทาง `UNDEFINED_ZERO_VARIANCE` ที่ประกาศไว้
- สองจุดที่ไม่คงที่ให้ $R^2=1$ เสมอโดยไม่มีข้อมูลเรื่องความเสถียรของเทรนด์ → ต้องผ่าน coverage ข้อ 3.4 ก่อน

### 6.3 F1c — Intraday price location · cap 2

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_loc_day` | $\dfrac{L_t-\Lambda_t}{H_t-\Lambda_t}$ | ต้นวัน → $\theta$ | $\theta$ | $H_t=\Lambda_t$ → `UNDEFINED_ZERO_DENOM` | TI-STOCH |
| `f1_z_120m` | $\dfrac{L_t-\bar c}{s_c}$, $s_c$ = sample SD (`ddof=1`) ของ $c(u_i)$ ในหน้าต่าง | 120 tm | $\theta$ | $s_c=0$ → `UNDEFINED_ZERO_VARIANCE` | NIST-SD, SP-Z |

`f1_loc_day` = raw fast-%K หารด้วย 100 บนหน้าต่างของโครงการ **ไม่ใช่ slow stochastic** ที่ผ่าน smoothing [TI-STOCH]
`f1_z_120m` ใช้ `ddof=1` ตาม FR-11 · SciPy `zscore` default `ddof=0` ให้ค่าต่างกันชัดเจน (T-06)

### 6.4 F1d — Intraday volatility state · cap 2

$G^{(60)}_t$ = สมาชิกของ $G^{(10)}_t$ ที่ **ทั้งสอง endpoint** อยู่ใน $[\mathrm{at}(60),\theta]$ · $n_{\text{sched}}=6$

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_rms_60m` | $\sqrt{\frac16\sum_{r\in G^{(60)}_t}r^2}$ | 60 tm, grid 10 tm | $\theta$ | `LOW_COVERAGE` / `WINDOW_UNDERFLOW` | NIST-RMS |
| `f1_rms_ratio` | `f1_rms_60m` $/$ `f0_rms_intraday` | 60 tm / ทั้งวัน | $\theta$ | ตัวส่วน $=0$ → `UNDEFINED_ZERO_DENOM` | อนุพันธ์ของสองตัวข้างบน |

### 6.5 F1e — Multi-day momentum · cap 3

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_dret_5d` | $\sum_{u=t-4}^{t}\rho_u$ | 5 วันทำการ | $P_{t-5}$, $L_t$ | `LABEL_UNAVAILABLE` / `CA_UNKNOWN` | Z1 (§1.2.3.2 additivity) |
| `f1_dret_22d` | $\sum_{u=t-21}^{t}\rho_u$ | 22 วันทำการ | $P_{t-22}$, $L_t$ | เช่นเดียวกัน | Z1 |
| `f1_dret_60d` | $\sum_{u=t-59}^{t}\rho_u$ | 60 วันทำการ | $P_{t-60}$, $L_t$ | เช่นเดียวกัน | Z1 |

การบวก log return ต่อเนื่องถูกต้องเมื่อแต่ละงวดเป็น log **total** return ตามข้อ 3.5
ไม่ใช่การเอาปันผลทั้งหมดไปบวกที่ราคาปลายงวด [Z1 §1.2.3.3]

### 6.6 F1f — Multi-day volatility และ location · cap 4

`dvol` ใช้ $d\le t-1$ เท่านั้น เพราะ $\rho_t$ เป็น partial-day return การผสมเข้าไปทำให้ประมาณค่าต่ำกว่าจริงอย่างเป็นระบบ

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_dvol_5d` | $\mathrm{sd}_{\text{ddof=1}}\{\rho_u\}_{u=t-5}^{t-1}$ | 5 วัน | $P_{t-1}$ | $<2$ ค่า → `WINDOW_UNDERFLOW` | NIST-SD |
| `f1_dvol_22d` | $\mathrm{sd}_{\text{ddof=1}}\{\rho_u\}_{u=t-22}^{t-1}$ | 22 วัน | $P_{t-1}$ | เช่นเดียวกัน | NIST-SD |
| `f1_dvol_ratio` | `f1_dvol_5d` $/$ `f1_dvol_22d` | 22 วัน | $P_{t-1}$ | ตัวส่วน $=0$ → `UNDEFINED_ZERO_DENOM` | — |
| `f1_dloc_22d` | $\dfrac{\ell_t-\min_{u\in[t-21,t]}\ell_u}{\max_u\ell_u-\min_u\ell_u}$ | 22 วัน | $P_{t-1}$, $L_t$ | ตัวส่วน $=0$ → `UNDEFINED_ZERO_DENOM` | TI-STOCH (รูปแบบ location) |

### 6.7 F1g — Trailing range state · cap 2

$H_d,\Lambda_d$ ของวันในอดีตคำนวณจาก $B_d$ ซึ่ง **ตัดที่ cutoff ของวันนั้นเช่นเดียวกับวันนี้**
เพราะ origin reader มีสิทธิ์เฉพาะ partition `AT_OR_BEFORE_15_59` ([IMPLEMENTATION.md](IMPLEMENTATION.md))

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_parkinson_5d` | $\sqrt{\dfrac{1}{4\ln 2\cdot 5}\sum_{u=t-5}^{t-1}\ln^2\!\big(H_u/\Lambda_u\big)}$ | 5 วัน | $B_{t-1}$ (ก่อน cutoff) | ขาดวัน → `WINDOW_UNDERFLOW` | PK1 §III–§V |
| `f1_dhl_1d` | $(H_{t-1}-\Lambda_{t-1})/P_{t-1}$ | 1 วัน | $P_{t-1}$ | `LABEL_UNAVAILABLE` | PK1 (range), project normalization |

**ต้องประกาศ:** นี่คือ **partial-window range statistic** ไม่ใช่ Parkinson estimator ของทั้งวัน
รากที่สองเป็นการแปลงสเกล ไม่ใช่ตัวความแปรปรวนเอง และ **ห้ามอ้าง unbiasedness หรือ annualize**
โดยไม่นิยาม exposure จริง เพราะสมมติฐาน diffusion ไม่ครอบคลุม jump, overnight gap, การสังเกตแบบไม่ต่อเนื่อง
และการหยุดพัก session [PK1, research/feature_sources_price.md §3]

### 6.8 F1h — Lagged closing-gap state · cap 3 · ⚠ ความเสี่ยง leak สูงสุด

$g_d=\ln(P_d/L_d)$ คือ target ของวัน $d$ ในรูป relative · ใช้ได้เฉพาะ $d\le t-1$ **และ** label ของวันนั้น
ต้องพร้อมตาม `label_lag` (S06) และมาจาก label source ของ arm นั้น (S07)

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f1_gap_lag1` | $\ln(P_{t-1}/L_{t-1})$ | 1 วัน | $P_{t-1}$ | `LABEL_UNAVAILABLE` | Z1 (log ratio) |
| `f1_gap_ma5` | $\frac15\sum_{u=t-5}^{t-1}g_u$ | 5 วัน | $P_{t-1}$ | ขาดวันใด → `LABEL_UNAVAILABLE` (ห้ามขยายหน้าต่าง) | — |
| `f1_gap_sd22` | $\mathrm{sd}_{\text{ddof=1}}\{g_u\}_{u=t-22}^{t-1}$ | 22 วัน | $P_{t-1}$ | เช่นเดียวกัน | NIST-SD |

**บังคับ:** ต้องมี gate ที่ assert ว่า $g_t$ และ $P_t$ ไม่ปรากฏใน feature matrix ของทุก fold — ไม่ใช่ soft check
และการเปลี่ยน target ของวัน $t$ ต้องไม่เปลี่ยนค่า feature ของวัน $t$ (T-15)

## 7. F2 — Bank peer และ relative state · cap 7 · **KBANK เท่านั้น**

$\Pi=\{$`BBL`,`KTB`$\}$ น้ำหนักเท่ากันตรึง ห้ามเปลี่ยนหลังเห็นผล · การสร้างต้องผ่านข้อ 3.7 ทุกข้อ
$\bar\rho^{\Pi}_d=\frac12\sum_{j\in\Pi}\rho^{(j)}_d$ · index set $I=[t-60,t-1]$ ที่ผ่าน availability ทั้งสองฝั่ง

| ID | สมการ | หน้าต่าง | Edge | Undefined / missing | Source |
|---|---|---|---|---|---|
| `f2_peer_ret_intraday` | $\frac12\sum_j\ln\!\big(L^{(j)}_t/O^{(j)}_t\big)$ | เปิดตลาด → $\theta$ | $\theta$ | peer ใดขาด → `PEER_UNAVAILABLE` ทั้ง basket | Z1 |
| `f2_peer_dret_5d` | $\frac12\sum_j\ln\!\big(L^{(j)}_t/L^{(j)}_{t-5}\big)$ | 5 วัน | $L^{(j)}_{t-5}$ | เช่นเดียวกัน | Z1 |
| `f2_peer_dret_22d` | $\frac12\sum_j\ln\!\big(L^{(j)}_t/L^{(j)}_{t-22}\big)$ | 22 วัน | $L^{(j)}_{t-22}$ | เช่นเดียวกัน | Z1 |
| `f2_rel_ret_intraday` | $\ln(L_t/O_t)-$ `f2_peer_ret_intraday` | เปิดตลาด → $\theta$ | $\theta$ | ตัวใดตัวหนึ่งขาด | อนุพันธ์ |
| `f2_beta_60d` | $\hat\beta=\dfrac{\sum_{d\in I}(x_d-\bar x)(y_d-\bar y)}{\sum_{d\in I}(x_d-\bar x)^2}$, $x=\bar\rho^{\Pi}$, $y=\rho^{L}$ | 61 วัน | $L_{t-1}$ | $\sum(x_d-\bar x)^2=0$ → `UNDEFINED_ZERO_VARIANCE` | NIST-LS / P1 |
| `f2_corr_60d` | $\hat\rho=\dfrac{\sum_{d\in I}(x_d-\bar x)(y_d-\bar y)}{\sqrt{\sum_{d\in I}(x_d-\bar x)^2\sum_{d\in I}(y_d-\bar y)^2}}$ | 61 วัน | $L_{t-1}$ | ฝั่งใดฝั่งหนึ่งแปรปรวนศูนย์ → `UNDEFINED_ZERO_VARIANCE` | SP-PEARSON / P2 |
| `f2_hedged_intraday` | $\ln(L_t/O_t)-\hat\beta\cdot$ `f2_peer_ret_intraday` | ทั้งวัน + $\hat\beta$ 61 วัน | $\theta$ | ตัวประกอบใดขาด | อนุพันธ์ |

**ต้องประกาศ (FR-07, FR-08):**

- `f2_hedged_intraday` คือ **beta-hedged relative move** ไม่ใช่ OLS residual: ไม่ได้ลบ $\hat\alpha$
  และ $\hat\beta$ ประมาณจาก return แบบ origin-to-origin รายวัน แต่นำไปใช้กับ open-to-origin ของวันนี้
  → เป็น **transfer assumption** ไม่ใช่เอกลักษณ์ทางคณิตศาสตร์ของ market model
- $\Pi$ ไม่ใช่ market portfolio ดังนั้น $\hat\beta$ นี้ **ไม่ใช่ CAPM beta**
- `f2_beta_60d`/`f2_corr_60d` เป็น **rolling causal feature**: คำนวณใหม่ทุกแถวจาก $d\le t-1$ ที่อนุญาต
  **ไม่ใช่ fitted state ระดับ block** จึงห้าม fit ครั้งเดียวทั้ง training แล้วเรียกว่า rolling-60d
  และห้ามใช้ `rolling().apply()` บนตารางที่ยังมีแถววัน $t$ (integrity incident)
- **`f2_peer_disp` ถอดออกจากชุดอ้างอิงตาม S25**: เมื่อ $\lvert\Pi\rvert=2$ มีค่าเท่ากับ
  $\lvert a-b\rvert/\sqrt2$ เสมอ (พิสูจน์ในข้อ 11.6) จึงเป็นการแปลงเชิงเดียวของผลต่างสองค่า
  collinear กับ `f2_rel_ret_intraday` และไม่ใช่การวัดการกระจายของกลุ่ม → ย้ายไป backlog ข้อ 13
  ใส่กลับได้เมื่อ peer เป็นสามตัวขึ้นไป (รอบ 3, N3-K) ซึ่งตอนนั้นจึงเป็น dispersion จริง
- Peer ไม่ถูกปรับ XD (ข้อ 3.5) — known limitation ที่ต้องรายงาน

## 8. F3 — Causal wavelet decomposition · cap 5

**Configuration ตรึงชุดเดียว ห้าม search:** input $x[0{:}16]$ = **16 ผลตอบแทน 10 tm ล่าสุด**
จาก $G^{(10)}_t$ เรียงเก่า→ใหม่ · `db2` · `level=2` · `mode='symmetric'`

$$
a_2,\,d_2,\,d_1=\texttt{pywt.wavedec}(x,\ \texttt{'db2'},\ \texttt{mode='symmetric'},\ \texttt{level=2})
$$

Convention ที่เทียบเท่า (0-based, $h=$`dec_lo`, $g=$`dec_hi`, $a_0=x$):

$$
a_{j+1}[k]=\sum_{\ell=0}^{3}h[\ell]\,E(a_j)[2k+1-\ell],\qquad
d_{j+1}[k]=\sum_{\ell=0}^{3}g[\ell]\,E(a_j)[2k+1-\ell]
$$

$$
h=\tfrac{1}{4\sqrt2}\big(1-\sqrt3,\;3-\sqrt3,\;3+\sqrt3,\;1+\sqrt3\big),\qquad
g[\ell]=(-1)^{\ell+1}h[3-\ell]
$$

$E$ คือ half-sample reflection ที่ขอบ ($E(x)[-1]=x[0]$, $E(x)[N]=x[N-1]$) [W4]
สำหรับ 16 ตัวอย่างและ filter ยาว 4: $\lvert d_1\rvert=9$, $\lvert a_2\rvert=\lvert d_2\rvert=6$ [W2]
`dwt_max_level(16,4)=2` แปลว่ามีอย่างน้อยหนึ่งสัมประสิทธิ์ที่ไม่โดนขอบ **ไม่ได้แปลว่าทุกตัวไม่โดนขอบ** [W2]

$T=\sum a_2^2+\sum d_2^2+\sum d_1^2$

| ID | สมการ | Edge | Undefined / missing | ความหมายที่อ้างได้ |
|---|---|---|---|---|
| `f3_wav_a2_last` | $a_2[5]$ | $\theta$ | input ไม่ครบ 16 → `WINDOW_UNDERFLOW` | สัมประสิทธิ์ approximation ตัวท้าย ที่ **ได้รับอิทธิพลจากการสะท้อนที่ขอบขวา** ไม่ใช่ราคาที่ reconstruct แล้ว |
| `f3_wav_a2_slope` | $\dfrac{\sum_k(k-\bar k)(a_2[k]-\bar a_2)}{\sum_k(k-\bar k)^2}$, $k=0..5$ | $\theta$ | เช่นเดียวกัน | เทรนด์ต่อ **ดัชนีสัมประสิทธิ์** ไม่ใช่ log price ต่อนาที |
| `f3_wav_re_d1` | $\sum d_1^2/T$ | $\theta$ | $T=0$ → `ZERO_COEFFICIENT_ENERGY` | สัดส่วนกำลังสองของ detail ละเอียดสุด |
| `f3_wav_re_d2` | $\sum d_2^2/T$ | $\theta$ | เช่นเดียวกัน | สัดส่วนกำลังสองของ detail ระดับสอง |
| `f3_wav_d1_std` | $\mathrm{sd}_{\text{ddof=1}}(d_1)$ | $\theta$ | เช่นเดียวกัน | ความหยาบของ path ในย่านละเอียดสุด |

$RE_A=1-RE_1-RE_2$ เป็น linear combination ของสองตัวข้างบน **ห้ามใส่เพิ่ม** (collinear โดยนิยาม)

**ต้องประกาศ (FR-09):**

- Window นี้ต้องใช้ 160 trading minutes ซึ่งยาวกว่าช่วงบ่ายก่อน cutoff → เป็น **session-compressed sequence**
  ห้ามเรียกว่าสเปกตรัม 160 นาที wall-clock และ **ห้ามระบุย่าน 40–80 นาที** ข้ามพักกลางวัน
- `mode='symmetric'` เป็น finite extension ที่ซ้ำซ้อน จึง **ห้ามอ้าง** $T=\sum x^2$ หรือเรียกอัตราส่วนว่า
  spectral-energy fraction ที่แน่นอน (ตรวจแล้วในข้อ 11: $T=471.55$ เทียบ $\sum x^2=282$) [W4]
- Trailing window ทำให้ causal โดยโครงสร้าง แต่ **ห้าม** transform ทั้งวันแล้วค่อยตัดสัมประสิทธิ์ท้าย
- ถ้า input ไม่ครบ 16 ค่า ให้ทั้ง family เป็น missing (fail-closed) **ห้าม** ย่นหน้าต่าง เติมราคา หรือ
  ตีความดัชนีใหม่ · ห้ามใส่ epsilon แทน $T=0$
- ยังไม่มี `pywt` ในสภาพแวดล้อม: ต้อง pin version และ cross-check กับ fixture W5 ก่อน freeze (ข้อ 11)
- ความสัมพันธ์ระหว่าง scale กับความถี่เป็นค่าประมาณแม้ sampling สม่ำเสมอ · สัดส่วนพลังงานไม่ได้ระบุว่าเป็น
  microstructure noise และไม่ใช่หลักฐานว่ามีสัญญาณที่ใช้ได้ [W1, W4]

## 9. Imputation constants

ลำดับบังคับ: คำนวณ → บันทึก **reason code** → ค่อย impute · ห้าม forward-fill ห้าม interpolate
ห้าม fit imputer · ใช้ค่าเดียวกันทุก model family รวม tree-based เพื่อไม่ให้ information set ต่างกันโดยไม่ตั้งใจ (§5)

| Feature class | สมาชิก | ค่า | เหตุผล |
|---|---|---:|---|
| log return / slope / hedged / z / gap | `f0_ret_*`, `f1_ret_*`, `f1_slope_120m`, `f1_dret_*`, `f1_gap_lag1`, `f1_gap_ma5`, `f2_peer_ret_intraday`, `f2_peer_dret_5d`, `f2_peer_dret_22d`, `f2_rel_ret_intraday`, `f2_hedged_intraday`, `f1_z_120m`, `f3_wav_a2_last`, `f3_wav_a2_slope` | `0.0` | ค่ากลางที่แปลว่า "ไม่มีการเคลื่อนไหว" |
| ratio | `f1_rms_ratio`, `f1_dvol_ratio` | `1.0` | "สั้นเท่ายาว" |
| location $[0,1]$ | `f1_loc_day`, `f1_dloc_22d` | `0.5` | กึ่งกลางช่วง |
| $R^2$ / relative energy | `f1_trend_r2_120m`, `f3_wav_re_d1`, `f3_wav_re_d2` | `0.0` | ไม่มีโครงสร้างที่อธิบายได้ |
| beta | `f2_beta_60d` | `1.0` | สมมติเคลื่อนตามกลุ่มเต็ม conservative กว่า 0 |
| correlation | `f2_corr_60d` | `0.0` | ไม่มีความสัมพันธ์ |
| volatility level | `f0_rms_intraday`, `f1_rms_60m`, `f1_dvol_*`, `f1_gap_sd22`, `f1_parkinson_5d`, `f1_dhl_1d`, `f3_wav_d1_std` | `0.0` | ค่าที่นิยามได้ ไม่ใช่ค่าที่แต่งขึ้น |
| count / flag / coverage | `f0c_*` | ไม่มี missing โดยโครงสร้าง | — |

- `f0_range_intraday` อยู่ในกลุ่ม volatility level (`0.0`)
- Imputation **ไม่ลบ** reason code: ต้องรายงานสัดส่วนที่ถูก impute ต่อ feature ต่อ split
  และ feature ที่เกิน 20% ใน split ใดต้องรายงานเป็น data-quality finding ไม่ปล่อยผ่าน
- ค่าคงที่เหล่านี้เป็นสมมติฐาน ไม่ใช่ค่าที่ประมาณจากข้อมูล — ต้องนับเป็นส่วนหนึ่งของ specification
  การเปลี่ยนเป็น training-median imputation เป็น specification ใหม่ตาม §5/§6

## 10. Warm-up, feature sets และ drop order

**Warm-up $W=61$ วันทำการ** มาจาก `f2_beta_60d`/`f2_corr_60d` ที่ต้องมี $\rho^{L}_d$ ครบ 60 ค่าใน
$[t-60,t-1]$ จึงต้องมี $L_{t-61}$ · ใช้ค่าเดียวกันทั้งสองหุ้นเพื่อให้ประชากรเทียบกันได้
`f1_gap_*` มีเงื่อนไขเพิ่มเรื่อง label availability (`label_lag`) ซึ่งไม่ใช่จำนวนวัน

| Set | องค์ประกอบ | ADVANC | KBANK | บทบาท |
|---|---|---:|---:|---|
| `FS0` | F0 + F0C | 11 | 11 | fixed control |
| `FS1` | FS0 + F1 | 32 | 32 | treatment `H-F1` · control ของ `H-F2`/`H-F3` |
| `FS2` | FS1 + F2 | — | 39 | treatment `H-F2` (KBANK เท่านั้น ตาม FR-10) |
| `FS3` | FS1 + F3 | 37 | 37 | treatment `H-F3` โดยไม่มี peer |
| `FS4` | FS2 + F3 | — | 44 | treatment `H-F3` เมื่อมี peer (KBANK เท่านั้น) |

`FS3` เดิมกำกวมเพราะเขียนรวม `FS1+F3` กับ `FS2+F3` ไว้แถวเดียว ทำให้ชุด 37 features ของ KBANK
ไม่มีตัวเลข `|F_s|` ทั้งที่ [PROTOCOL.md](PROTOCOL.md) §8.3 อนุมัติไว้เป็นชุด D ตาม S23
แยกเป็นสองแถวแล้ว: `FS0..FS4` ↔ `A..E` ของ §8.3 ตามลำดับ · เป็นการเติมแถวที่ขาด
ไม่ใช่การเพิ่มชุดทดลองใหม่

**Sample-size constraint:** $N^{\min}_{train}\ge 12\lvert F_s\rvert$ ทุก fit block และทุก candidate
ถ้าไม่ผ่านให้ตัดตาม drop order ที่ประกาศล่วงหน้านี้ **ห้ามเลือกว่าจะตัดตัวไหนหลังเห็นผล validation**

| ลำดับตัด | Feature | ผลข้างเคียง |
|---:|---|---|
| 1 | `f1_dret_60d`, `f2_beta_60d`, `f2_corr_60d`, `f2_hedged_intraday` | $W$ ลด 61 → 23 ได้ training row เพิ่ม |
| 2 | `f1_parkinson_5d`, `f1_dhl_1d` | เสีย range-based vol · `f1_dvol_*` ยังคุมอยู่ |
| 3 | `f1_ret_120m`, `f1_z_120m` | เสีย horizon 120 tm |
| 4 | ทั้ง family `F3` | `H-F3` ต้องรายงานเป็น `NOT_TESTED` **ห้าม** รายงานเป็น `NOT_SUPPORTED` |

## 11. Worked examples — ตัวเลขตรวจแล้ว

คำนวณด้วย NumPy 2.4.4 float64 เมื่อ 2026-09-06 · ใช้เป็น expected value ของ tests ข้อ 12
สคริปต์ที่สร้างและ assert ทุกค่าในข้อนี้: [research/worked_examples.py](research/worked_examples.py)
(ไม่อ่านข้อมูลโครงการ ไม่ import pipeline — รัน `python3 research/worked_examples.py`)
**ห้าม** สร้าง expected value ด้วย implementation ตัวเดียวกับที่กำลังทดสอบ

### 11.1 Returns และ range

| กรณี | Input | ผลลัพธ์ |
|---|---|---|
| `f0_ret_prev_open` | $O=100$, $\delta=0.50$, $P_{t-1}=99$ | `0.015037877364540502` |
| `f0_ret_open_L` / `f0_ret_30m` | $L=101$, endpoint $=100$ | `0.009950330853168092` |
| `f0_range_intraday` | $H=102$, $\Lambda=98$, $L=101$ | `0.039603960396039604` |
| ผลตอบแทนรวมเป็นศูนย์ | ราคา $100\to99$ พร้อมปันผล 1 | $\ln((99+1)/100)=0$ |

### 11.2 Volatility — สี่ปริมาณที่ห้ามสลับกัน

Input $r=(a,-a)$, $a=0.01$:

| ปริมาณ | สูตร | ค่า |
|---|---|---|
| $RV$ | $\sum r^2$ | `0.0002` |
| $RVol$ | $\sqrt{\sum r^2}$ | `0.01414213562373095` |
| **RMS** (`f0_rms_intraday`) | $\sqrt{\frac1n\sum r^2}$ | `0.01` |
| sample SD (`ddof=1`) | $s_r$ | `0.01414213562373095` |

RMS $=RVol/\sqrt n$ · sample SD บังเอิญเท่ากับ $RVol$ ในตัวอย่างนี้เพราะ $\bar r=0$ และ $n-1=1$
ไม่ใช่เอกลักษณ์ทั่วไป [ABDL1, NIST-RMS]

### 11.3 OLS บนเวลา — timestamp เทียบ row index

หน้าต่างที่นาทีที่ 3 หายไป: $x=(0,1,2,4,5)$ tm, $y=\ln P=2+0.01x$

| ตัวแปร $x$ | slope | R² |
|---|---|---|
| **trading minute (ถูกต้อง)** | `0.01` (ปัดจาก `0.009999999999999992`) | `1.0` |
| row index (ผิด, ห้ามใช้) | `0.012999999999999989` | — |

ความต่าง 30% นี้คือเหตุผลของ ban list ข้อ 3.8 [NIST-LS, SKL-R2]

### 11.4 Location และ z-score

| กรณี | ค่า |
|---|---|
| `f1_loc_day` เมื่อ $L=\Lambda$ / $L=H$ | `0.0` / `1.0` |
| `f1_loc_day` เมื่อ $H=\Lambda$ | `UNDEFINED_ZERO_DENOM` → impute `0.5` |
| `f1_z_120m`, $c=(100,101,102,101,100.5)$, $L=102$, `ddof=1` | `1.4832396974191249` |
| เดิมแต่ใช้ `ddof=0` (ผิด) | `1.6583123951776912` |

### 11.5 Parkinson

$\ln(H_u/\Lambda_u)=0.02$ ห้าวัน → variance `0.00014426950408889634`, รากที่สอง `0.012011224087864498`

### 11.6 Peer beta / correlation / hedged

$x=(-1,0,1)$, $y=(-1,1,3)$:

| ปริมาณ | ค่า |
|---|---|
| $\hat\beta$ | `2.0` |
| $\hat\alpha$ | `1.0` |
| $\hat\rho$ | `1.0` |
| OLS residual ที่ $x=1$ | `0.0` |
| **beta-hedged move** $y-\hat\beta x$ ที่ $x=1$ | `1.0` |

สองบรรทัดสุดท้ายต่างกัน `1.0` ทั้งที่ fit สมบูรณ์ — นี่คือเหตุผลของ FR-07
Dispersion ของสอง peer: $\ln$ return $(0.004,-0.002)$ → `0.004242640687119285` $=\lvert a-b\rvert/\sqrt2$
ตัวเลขนี้คือ **หลักฐานที่ใช้ถอด** `f2_peer_disp` ตาม S25 (ข้อ 7, 13) ไม่ใช่ test ที่ implementation ต้องผ่าน

### 11.7 F3 — db2 filter identities และ fixture

Filter identities (ผ่านทั้งหมด, tolerance `1e-15`): $\sum h=\sqrt2$ · $\sum g=0$ · $\sum h^2=\sum g^2=1$ · $\sum hg=0$

**Vanishing-moment check (oracle อิสระจาก pywt):** input เชิงเส้น $x_i=0.5+0.001i$, $i=0..15$
ให้ $d_1$ เป็นศูนย์ในระดับ float64 ($\lvert\cdot\rvert<10^{-16}$) ทุกตัวยกเว้นสองตัวที่ขอบ ($\pm$`0.000612372436`) —
db2 มี 2 vanishing moments จึงลบพหุนามดีกรี 1 ทิ้ง และ **ค่าที่ขอบคือ artifact ของ symmetric extension**
ไม่ใช่สัญญาณ [W1, W4]

Fixture `x = [3,7,1,1,-2,5,4,6]` ซ้ำสองรอบ (16 ค่า) → $\lvert d_1\rvert=9$, $\lvert d_2\rvert=\lvert a_2\rvert=6$ [W2]

| ค่า | ผล |
|---|---|
| $a_2$ | `[8.6160254038, 8.5400635095, 3.4476769641, 9.0523230359, 3.636379332, 10.9820508076]` |
| `f3_wav_a2_last` | `10.982050807568873` |
| `f3_wav_a2_slope` | `0.07782058738203322` |
| `f3_wav_re_d1` | `0.12705013554028544` |
| `f3_wav_re_d2` | `0.07806966999204687` |
| `f3_wav_d1_std` | `1.8797329197725505` |
| $T$ เทียบ $\sum x^2$ | `471.55320323027524` vs `282.0` — **ไม่เท่ากัน** ตามที่ระบุใน FR-09 |
| ratio เมื่อคูณ input ด้วย 3 | `re_d1` ไม่เปลี่ยน (`0.12705013554028544`) |

> **สถานะ `VERIFIED_ORACLE` (2026-09-06):** cross-check กับ `pywt` ผ่านแล้ว
> ตัวเลขทุกค่ามาจาก direct convolution ตาม convention ข้างต้น (oracle อิสระ) แล้วเทียบกับ
> `pywt.wavedec(x,'db2',mode='symmetric',level=2)` — ตรงกันทั้งหกค่าภายใน `1e-12`
> (มากสุด `T`: `3.4e-13` สัมบูรณ์ = `7e-16` เชิงสัมพัทธ์) และ `dec_lo`/`dec_hi` ตรงกับสูตรปิดข้างบน
> ภายใน `1e-15` · ความยาว `|d1|=9`, `|d2|=|a2|=6` ตรงตาม [W2]
>
> **Version ที่ต้อง pin คือ `1.8.0`** ซึ่งเป็นค่าที่ `pywt.__version__` คืนจริงใน
> `.venv/lib/python3.11` · directory `pywavelets-1.9.0.dist-info` ในสภาพแวดล้อมเดียวกัน
> **ไม่ตรงกับ runtime** — ห้าม pin จากชื่อ dist-info ต้อง pin จาก `pywt.__version__`
> การยืนยันนี้ใช้ได้กับ version นี้เท่านั้น เปลี่ยน version ต้องรัน cross-check ใหม่

## 12. Test registry — สิ่งที่ implementation ต้องผ่านก่อนใช้ feature

Tolerance ที่ตรึงก่อนเห็นคะแนน (S25): synthetic float64 ใช้ `rtol=1e-12, atol=1e-15` ·
`atol` เดิม `1e-12` หลวมเกินไปสำหรับปริมาณที่ **ควรเป็นศูนย์** (เช่น $d_1$ ของ input เชิงเส้น ~`1e-17`)
จะปล่อย filter ที่พังผ่านได้ · ส่วนค่าขนาดใหญ่ `rtol` คุมอยู่แล้ว · vanishing-moment คง `1e-16` ·
mask, timestamp, count, reason code และ ID เทียบแบบ **exact** · ห้ามผ่อน tolerance ภายหลังเพื่อให้ผ่าน (§10.2)

| ID | Group (§10.2) | สิ่งที่ต้องพิสูจน์ | Expected |
|---|---|---|---|
| **T-01** | Formula | log return telescoping เมื่อไม่มี distribution; endpoint เท่ากัน → 0; ราคา $100\to99$ + ปันผล 1 → 0 | ข้อ 11.1 |
| **T-02** | Formula | $RV$, $RVol$, RMS, sample SD ไม่ถูกใช้แทนกัน | ข้อ 11.2 ทั้งสี่ค่า |
| **T-03** | Formula | OLS slope/R² บน timestamp เมื่อมีนาทีหาย และค่าที่ได้จาก row index **ต้องต่างกัน** | ข้อ 11.3 |
| **T-04** | Formula | Parkinson variance และรากที่สอง | ข้อ 11.5 |
| **T-05** | Formula | location ที่ low/high; $H=\Lambda$ ต้องเดินเส้นทาง `UNDEFINED_ZERO_DENOM` ก่อน impute `0.5` | ข้อ 11.4 |
| **T-06** | Formula | z-score `ddof=1`; การใช้ default `ddof=0` ต้องถูกจับได้ | ข้อ 11.4 |
| **T-07** | Formula | db2 filter identities, vanishing moments, ความยาว/ลำดับ, fixture, scale invariance ของ ratio, $T\ne\sum x^2$ | ข้อ 11.7 |
| **T-09** | Time | ตาราง $\mathrm{at}(k)$ ทั้งแถว รวม $k=89,120$ ที่คร่อมพัก | ข้อ 3.1 |
| **T-10** | Time | endpoint ที่ไม่มีแท่ง → `MISSING_ENDPOINT` **ไม่ใช่** แท่งใกล้เคียง | reason code |
| **T-11** | Time | ทุกสมาชิกของ $G^{(10)}_t$ มี endpoint สอง จุดอยู่ใน segment เดียวกัน | ไม่มี return คร่อมพัก |
| **T-12** | Time | origin เก่า (`15:52`) → `f0c_origin_age` $=7$ tm และ endpoint ทุกตัวเลื่อนตาม anchor | ข้อ 3.1 |
| **T-13** | Time | $k$ ที่ทำให้ดัชนีติดลบ → `WINDOW_UNDERFLOW` **ห้าม** wrap ไปท้ายอาร์เรย์ | $k=239$ ต้อง fail |
| **T-14** | Leakage | FULL vs TRUNCATED: เพิ่ม/แก้/ลบแท่งหลัง cutoff แล้ว feature ทุกตัวไม่เปลี่ยน | invariance |
| **T-15** | Leakage / Target | เปลี่ยน $P_t$ หรือ $g_t$ ของวัน $t$ แล้ว feature/prediction ของวันนั้นไม่เปลี่ยน | invariance |
| **T-16** | Leakage | assert `feature_edge_ts` $\le c_t$ **ต่อ feature ต่อแถว**; ล้ม = หยุด ไม่ใช่เตือนหรือ drop เงียบ | hard stop |
| **T-17** | Peer | peer bar ที่ `bar_end` $>\theta$ ไม่ถูกใช้; peer ขาด → `PEER_UNAVAILABLE` ทั้ง basket; น้ำหนักไม่เปลี่ยนเป็น 1 | ข้อ 3.7 |
| **T-18** | Fit scope | scaler/imputer fit จาก training partition ของ block นั้นเท่านั้น และ refit ใน inner fold; `f2_beta_60d` ต้องเป็น per-row rolling **ไม่ใช่** ค่าเดียวทั้ง training | FR-08 |
| **T-19** | Fit scope | enumerate วันที่/label vintage/raw input ที่คาดหวังอย่างอิสระ แล้วเทียบ **สมาชิกของ index** ไม่ใช่แค่ค่า float | ความตรงเชิงตัวเลขซ่อนการใช้แถวอนาคตได้ |
| **T-20** | Time | `LOW_COVERAGE` ทำงานจริง และทุกหน้าต่างบันทึก $(n_{\text{obs}},n_{\text{sched}})$ | ข้อ 3.4 |

Negative control: ใส่ forbidden input (แท่งหลัง cutoff, $P_t$, label ของวันอนาคต) เข้า fixture แล้ว
ต้องเห็น test ล้ม — test ที่ไม่เคยล้มไม่ใช่หลักฐาน (§10.2)

## 13. Backlog — ยังไม่อยู่ในชุดอ้างอิง

ไม่เขียนสูตรครบทุกแนวคิดก่อน data audit ตาม §7.3 · รายการนี้ต้องลงทะเบียนตาม §6 ก่อนใช้จริง

| แนวคิด | เหตุผลที่ยังไม่รวม |
|---|---|
| `f2_peer_disp` (sd ของ peer intraday return) | สองสมาชิกทำให้เท่ากับ $\lvert a-b\rvert/\sqrt2$ เสมอ (ข้อ 11.6) ถอดตาม S25 · ใส่กลับเมื่อ peer $\ge 3$ ในรอบ 3 |
| `f1_ret_1m` (reversal 1 นาที) | จุดที่ข้อมูล 1min น่าจะเพิ่มข้อมูลเหนือ v3 มากที่สุด แต่เป็น feature ใหม่ ไม่ใช่การพอร์ต |
| RMS ที่ sampling 1 tm หรือ 5 tm | เปลี่ยน sampling = เปลี่ยนปริมาณที่วัด และเสี่ยง bid-ask bounce [ABDL1] |
| $RVol=\sqrt{\sum r^2}$ เป็น feature แยก | คนละหน่วยกับ RMS ต้องเป็น specification ใหม่ |
| `f2_resid_intraday` แบบลบ $\hat\alpha$ จริง | เป็นสูตรคนละตัวกับ FR-07 ต้องลงทะเบียนแยก |
| F2 ของ ADVANC ด้วย bank basket | ต้องประกาศว่าเป็น broad-market proxy ไม่ใช่ sector peer → ทำให้ `H-F2` เป็นคนละการทดสอบต่อหุ้น |
| Peer expansion `SCB`/`TTB`/`TRUE` | ไม่มี history ครอบคลุม S0; รันได้เฉพาะ S1 ตาม §7.2 และ TRUE ต้องยืนยัน identity รอบควบรวม 2023 |
| Wavelet ทางเลือก (level, family, input เป็นราคา) | ต้องเป็น specification ใหม่ ห้าม search บนชุดอ้างอิง |
| Volume/activity family | ต้องผ่าน source semantics ก่อน; OHLCV proxy ไม่ใช่ order-flow imbalance ที่วัดจริง |

## 14. Sources

ทุกแหล่งตรวจเมื่อ 2026-09-06 · รายละเอียดการตรวจและข้อจำกัดอยู่ใน `research/` สองไฟล์
**คอลัมน์ "รับรอง" สำคัญ**: source ที่รับรองกลไกไม่ได้รับรองสูตร และไม่มี source ใดรับรองว่าใช้ทำนายได้

| ID | แหล่ง | รับรอง |
|---|---|---|
| **Z1** | [Zivot, *Introduction to Computational Finance and Financial Econometrics with R*, ch.1](https://bookdown.org/compfinezbook/introFinRbook/Return-Calculations.html) §1.2.2.2 (1.10), §1.2.3.1 (1.18), §1.2.3.2 (1.20), §1.2.3.3 | สูตรตรงตัว: simple/log return, การบวก log return, การรวมเงินปันผล · การใช้กับหน้าต่างข้ามคืนเป็น specialization ของโครงการ |
| **ABDL1** | [Andersen, Bollerslev, Diebold & Labys, *Great Realisations*, Risk (2000), pp.105–107](https://public.econ.duke.edu/~boller/Published_Papers/risk_00.pdf) | สูตรตรงตัว: $RV=\sum r^2$ · และคำเตือนเรื่อง microstructure bias ที่ความถี่สูง |
| **NIST-RMS** | [NIST Dataplot, Root Mean Square](https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/rms.htm) | สูตรตรงตัว: $\mathrm{RMS}=\sqrt{\frac1n\sum r^2}$ (ไม่ใช่ centered SD) |
| **PK1** | [Parkinson (1980), *The Extreme Value Method…*](https://www.cmegroup.com/trading/fx/files/michael_parkinson.pdf) §III pp.62–63, §V p.64 | สูตรตรงตัว: $E[\ell^2]=4\ln(2)D\Delta t$, $\ell=\ln(H/L)$ · ไม่รับรองการใช้กับหน้าต่างบางส่วน |
| **NIST-LS** | [NIST Engineering Statistics Handbook §4.4.3.1](https://itl.nist.gov/div898/handbook/pmd/section4/pmd431.htm) | สูตรตรงตัว: slope/intercept ของ least squares straight line |
| **SKL-R2** | [scikit-learn, R² score](https://scikit-learn.org/stable/modules/model_evaluation.html#r2-score-the-coefficient-of-determination) | สูตรตรงตัว: นิยาม $R^2$ · ไม่รับรอง default ของไลบรารีเมื่อไม่นิยาม |
| **NIST-SD** | [NIST Handbook §7.2.3](https://itl.nist.gov/div898/handbook/prc/section2/prc23.htm) | สูตรตรงตัว: sample standard deviation |
| **SP-Z** | [SciPy `zscore`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.zscore.html) | API: standard score และ `ddof` (default `0` — ต้องตั้ง `1` เอง) |
| **TI-STOCH** | [Tulip Indicators, Stochastic Oscillator](https://tulipindicators.org/stoch) | สูตรตรงตัว: raw fast-%K $=100(C-L_n)/(H_n-L_n)$ ก่อน smoothing |
| **SP-PEARSON** | [SciPy `pearsonr`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.pearsonr.html) | สูตรตรงตัว: Pearson correlation · input คงที่ → ไม่นิยาม |
| **W1** | [Mallat (1989), *A Theory for Multiresolution Signal Decomposition*, IEEE TPAMI 11(7)](https://www.di.ens.fr/~mallat/papiers/MallatTheory89.pdf) | กลไก: multiresolution/filter-bank · ไม่รับรองค่าทำนายราคาหุ้น |
| **W2** | [PyWavelets DWT reference](https://pywavelets.readthedocs.io/en/latest/ref/dwt-discrete-wavelet-transform.html) | API: ลำดับผลลัพธ์, ความยาวสัมประสิทธิ์, `dwt_max_level` |
| **W3** | [PyWavelets wavelet objects](https://pywavelets.readthedocs.io/en/latest/ref/wavelets.html) | API: ลำดับ filter และ metadata ของ orthogonality |
| **W4** | [PyWavelets signal extension modes](https://pywavelets.readthedocs.io/en/latest/ref/signal-extension-modes.html) | API: symmetric = half-sample reflection, สร้าง edge artifact, transform ซ้ำซ้อน |
| **W5** | [PyWavelets DWT/IDWT example](https://pywavelets.readthedocs.io/en/latest/regression/dwt-idwt.html) | Fixture ตัวเลขอิสระสำหรับ db2 — **ยังต้องใช้ cross-check ข้อ 11.7** |
| **P1/P2** | เหมือน NIST-LS / SP-PEARSON | ใช้ใน `f2_beta_60d`/`f2_corr_60d` |

**สิ่งที่ไม่มี source รับรองและต้องประกาศเป็นทางเลือกของโครงการ:** cutoff 15:59, trading-minute clock,
grid 10 tm, ความยาวหน้าต่างทุกค่า, `min_coverage`, imputation constants, การเลือก peer basket,
การใช้ db2/level 2/16 ตัวอย่าง และ representation แบบ session-compressed

---

# ภาค F4 — ตระกูลที่ M3 ลงทะเบียนเพิ่ม

สถานะ: **DRAFT — เสนออนุมัติพร้อมทะเบียน M3** · วันที่ 2026-09-07
อ้างอิง [HYPOTHESES.md](HYPOTHESES.md) §7, §9 · [EDA_SCOPE.md](EDA_SCOPE.md)
หลักฐานที่กำหนดค่าคงที่ในภาคนี้: run `20260907T074427Z-485e9e`

## F4.0 กติกาที่ภาคนี้สืบทอดทั้งหมด

ทุกสูตรใน F4 อยู่ใต้ FR-01 ถึง FR-12 และข้อ 3 ของเอกสารนี้โดยไม่มีข้อยกเว้น
ที่ต้องย้ำเพราะเป็นจุดที่พลาดได้เงียบ ๆ:

| กติกา | ผลกับ F4 |
|---|---|
| FR-01/FR-02 | lookback ทุกตัวนับเป็น **นาทีซื้อขาย** จาก schedule ที่ยืนยันแล้ว จุดยึดคือ $\theta$ |
| FR-03 | ปลายหน้าต่างไม่มีแท่ง = `MISSING_ENDPOINT` ห้ามเติมไปข้างหน้า ห้ามดัชนีติดลบวนท้ายอาร์เรย์ |
| FR-05 | **ห้ามคร่อมช่วงพัก** — หน้าต่างที่ปลายตกคนละ segment กับ $\theta$ ตัดที่ขอบ segment |
| FR-11 | ส่วนเบี่ยงเบนมาตรฐานตัวอย่างใช้ `ddof=1` เสมอ |
| FR-12 | `UNDEFINED_*` กับ `MISSING_*` แยกกัน บันทึกรหัสก่อน แล้วค่อยเติมค่า |

### F4.0.1 แหล่งของสูงสุด/ต่ำสุด/ราคาเปิดรายวัน — จุดรั่วที่ต้องปิด

$H_t$, $\Lambda_t$, $O_t$ ของ **วัน $t$** มาจากแท่งใน $B_t$ เท่านั้น คือแท่งที่ `bar_end` $\le c_t$
**ห้ามอ่านจากแถว OHLC รายวันของวัน $t$ เด็ดขาด** เพราะแถวนั้นสรุปทั้งวันรวมช่วงหลังเวลาตัด
ตัวประมาณ Garman–Klass และ Parkinson จะรับข้อมูลอนาคตเข้ามาโดยไม่มีอะไรฟ้อง

สำหรับวันในอดีต $d\le t-1$ ใช้ $H_d,\Lambda_d$ จาก daily frame ได้ตามปกติ เพราะวันนั้นปิดไปแล้ว
และ `label_lag` คุมความพร้อมอยู่แล้ว

### F4.0.2 การรับแท่งใกล้เคียง $k=1$ (ทะเบียน H-Q1)

จุดกริดที่ไม่มีแท่ง ให้รับแท่งที่ห่างไม่เกิน **1 นาทีซื้อขาย** โดยเลือกฝั่งที่เก่ากว่าก่อน
ถ้ามีทั้งสองฝั่ง และต้องอยู่ใน session segment เดียวกับจุดกริดนั้น
**ต้องบันทึกนาทีที่ใช้จริง** ลง sidecar ทุกครั้งที่เกิดการรับแทน

**เหตุผลของ $k=1$** จากการวัดบนช่วงฝึกสอน 612 วัน/หุ้น:

| หน้าต่าง | หุ้น | ความครบเฉลี่ย $k=0$ | $k=1$ | $k=2$ | $k=3$ |
|---|---|---:|---:|---:|---:|
| กริดทั้งวัน | ADVANC | 0.8968 | **0.9888** | 0.9967 | 0.9984 |
| กริดทั้งวัน | KBANK | 0.9656 | **0.9978** | 0.9990 | 0.9992 |
| กริด 60 นาที | ADVANC | 0.9146 | **0.9939** | 0.9988 | 0.9995 |
| กริด 60 นาที | KBANK | 0.9692 | **0.9986** | 0.9998 | 1.0000 |

อัตราการติดธงภายใต้เกณฑ์เดิม `0.7647`: ADVANC กริดทั้งวัน **14.71% → 0.65%** ที่ $k=1$
$k=2$ และ $k=3$ เพิ่มอีกไม่ถึงครึ่งจุด แลกกับการที่ช่วงวัดจริงเลื่อนได้ถึง 3 นาที
จึงเลือกค่าที่เล็กที่สุดที่แก้ปัญหาได้ ตามหลักว่าเปลี่ยน sampling ให้น้อยที่สุด

**สูตรที่เปลี่ยนเป็นชุด $k=1$** ขึ้นทะเบียนเป็น ID ใหม่ ของเดิมยังอยู่และแข่งกันตรง ๆ:

| ID ใหม่ | ของเดิม |
|---|---|
| `f4q_rms_intraday` | `f0_rms_intraday` |
| `f4q_rms_60m` | `f1_rms_60m` |
| `f4q_rms_ratio` | `f1_rms_ratio` |
| `f4q_wav_*` (ห้าตัว) | `f3_wav_*` — เปลี่ยนเฉพาะลำดับ input 16 ค่า |

**หน้าต่าง `bars_120m` ไม่ได้ประโยชน์จากการรับแทน** เพราะทุกนาทีเป็นจุดกริดอยู่แล้ว
ADVANC ยังติดธง 11.44% บนหน้าต่างนั้น นั่นคือข้อมูลบางจริง ไม่ใช่ปัญหาของสูตร และปล่อยไว้อย่างนั้น

## F4.1 ตระกูล F4a — โมเมนตัมและการกลับตัวระหว่างวัน

| ID | สูตร | หน้าต่าง | input ล่าสุด | ไม่นิยาม / ขาด |
|---|---|---|---|---|
| `f4a_ret_first30m` | $\ln\!\big(c(\mathrm{first}+30)/O_t\big)$ · $\mathrm{first}$ = นาทีของแท่งแรกใน $B_t$ | 30 tm แรกของวัน | นาทีที่ 30 | `MISSING_ENDPOINT` ถ้าไม่มีแท่งที่ปลาย · `WINDOW_UNDERFLOW` ถ้า $\theta$ ยังไม่ถึงนาทีนั้น |
| `f4a_ret_1m` | $\ln\!\big(L_t/c(\mathrm{at}(1))\big)$ | 1 tm | $\theta$ | `MISSING_ENDPOINT` |
| `f4a_ret_5m` | $\ln\!\big(L_t/c(\mathrm{at}(5))\big)$ | 5 tm | $\theta$ | `MISSING_ENDPOINT` |
| `f4a_ret_close30m_prev` | $\ln\!\big(P_{t-1}/c_{t-1}(\mathrm{at}_{t-1}(30))\big)$ | 30 tm ของวัน $t-1$ | $P_{t-1}$ | `LABEL_UNAVAILABLE` ตาม `label_lag` · `MISSING_ENDPOINT` |

`f4a_ret_first30m` วัดคนละอย่างกับ `f0_ret_open_L` ซึ่งวิ่งจากเปิดตลาดถึง $\theta$ — ตัวหนึ่งเป็น
ช่วงต้นวันคงที่ อีกตัวยาวตามเวลาที่ผ่านไป ไม่ใช่ feature ซ้ำ
`f4a_ret_close30m_prev` ใช้ราคาปิดทางการของวันก่อนเป็นปลายบน จึงพร้อมใช้เฉพาะเมื่อ label วันนั้นพร้อม

## F4.2 ตระกูล F4b — ราคาอ้างอิงและการดึงกลับ

ราคาเฉลี่ยถ่วงปริมาณของช่วง $W$ นิยามเป็น
$\mathrm{VWAP}(W)=\dfrac{\sum_{u\in W} c(u)\,v(u)}{\sum_{u\in W} v(u)}$
โดย $v(u)$ คือ `volume` ของแท่งนั้น **ตัวหารคือผลรวมปริมาณของแท่งที่มีจริงในช่วงเท่านั้น**
ไม่ใช่ปริมาณทั้งวัน และไม่เติมแท่งที่หาย · ตัวหารเป็นศูนย์ → `UNDEFINED_ZERO_VOLUME`

| ID | สูตร | หน้าต่าง | input ล่าสุด | ไม่นิยาม / ขาด |
|---|---|---|---|---|
| `f4b_vwap_dev_day` | $\big(L_t-\mathrm{VWAP}(B_t)\big)/\mathrm{VWAP}(B_t)$ | ต้นวัน → $\theta$ | $\theta$ | `UNDEFINED_ZERO_VOLUME` |
| `f4b_vwap_dev_60m` | $\big(L_t-\mathrm{VWAP}(W_{60})\big)/\mathrm{VWAP}(W_{60})$ · $W_{60}$ = แท่งใน 60 tm ก่อน $\theta$ ที่อยู่ segment เดียวกัน | 60 tm | $\theta$ | เช่นเดียวกัน · `LOW_COVERAGE` ตามเกณฑ์ `bars_120m` |
| `f4b_loc_5d` | $\dfrac{L_t-\min_{u\in[t-5,t-1]}\Lambda_u}{\max_{u\in[t-5,t-1]}H_u-\min_u\Lambda_u}$ | 5 วันทำการ | $P_{t-1}$ | ตัวส่วน $=0$ → `UNDEFINED_ZERO_DENOM` เติม `0.5` · `LABEL_UNAVAILABLE` |

`f4b_loc_5d` ใช้ $H,\Lambda$ ของวันในอดีตเท่านั้น จึงไม่ชนกฎ F4.0.1 · `f1_loc_day` ใช้ในวันเดียว
เป็นคนละหน้าต่าง

## F4.3 ตระกูล F4c — ความผันผวนแยกทิศและการกระโดด

ทุกตัวคำนวณจาก $G^{(10)}_t$ ชุดเดียวกับที่ `f0_rms_intraday` ใช้ (FR-04) ภายใต้การรับแทน $k=1$
ให้ $n=\lvert G^{(10)}_t\rvert$ และ $RV=\sum_{r\in G} r^2$

| ID | สูตร | ไม่นิยาม / ขาด |
|---|---|---|
| `f4c_semivar_up` | $\sqrt{\frac1n\sum_{r>0} r^2}$ | $n=0$ → `LOW_COVERAGE` |
| `f4c_semivar_dn` | $\sqrt{\frac1n\sum_{r<0} r^2}$ | เช่นเดียวกัน |
| `f4c_semivar_skew` | $\big(\sum_{r>0}r^2-\sum_{r<0}r^2\big)/RV$ | $RV=0$ → `UNDEFINED_ZERO_DENOM` เติม `0.0` |
| `f4c_bipower` | $\sqrt{BV/n}$ โดย $BV=\mu_1^{-2}\dfrac{n}{n-1}\sum_{i=2}^{n}\lvert r_i\rvert\lvert r_{i-1}\rvert$, $\mu_1=\sqrt{2/\pi}$ | $n<2$ → `WINDOW_UNDERFLOW` |
| `f4c_jump_share` | $\max(RV-BV,0)/RV$ | $RV=0$ → `UNDEFINED_ZERO_DENOM` เติม `0.0` |
| `f4c_gk_vol` | $\sqrt{\tfrac12\ln^2(H_t/\Lambda_t)-(2\ln 2-1)\ln^2(L_t/O_t)}$ | ค่าใต้รากติดลบ → `UNDEFINED_NEGATIVE_VARIANCE` เติม `0.0` · $H,\Lambda,O$ **จากแท่งถึง $\theta$ เท่านั้น** (F4.0.1) |

$r_i$ เรียงตามเวลา และคู่ $(r_i,r_{i-1})$ ที่คร่อมช่วงพักถูกข้ามตาม FR-05

## F4.4 ตระกูล F4d — สภาพคล่องและตัวแทนแรงซื้อขาย

**ประตู E3/E4 ตัดสินแล้ว:** `volume` และ `tick_volume` ผ่าน — ไม่คงที่ เป็นจำนวนเต็ม
มีค่าต่างกัน 8,615 และ 1,237 ค่า อัตราศูนย์ 2.2% และ 0.13% บน KBANK
**`spread` ไม่ผ่าน** — มีเพียง 3–4 ค่าที่ต่างกันตลอด 142,438 แท่ง (0/50/100/200)
และคงที่ทั้งวันใน 71 วัน เป็นค่าที่ผู้ให้บริการข้อมูลใส่มาเป็นระดับ ไม่ใช่การวัด
**ห้ามมี feature ใดในภาคนี้อ่าน `spread`**

Turnover ของวัน $d$ นิยาม $T_d=\sum_{u\in B_d} c(u)\,v(u)$ หน่วยบาท

| ID | สูตร | หน้าต่าง | ไม่นิยาม / ขาด |
|---|---|---|---|
| `f4d_amihud_5d` | $\frac15\sum_{u=t-5}^{t-1}\dfrac{\lvert\rho_u\rvert}{T_u/10^{6}}$ | 5 วัน | $T_u=0$ วันใด → `UNDEFINED_ZERO_TURNOVER` · `LABEL_UNAVAILABLE` |
| `f4d_vol_share_30m` | $\dfrac{\sum_{u\in W_{30}} v(u)}{\sum_{u\in B_t} v(u)}$ | 30 tm | ตัวส่วน $=0$ → `UNDEFINED_ZERO_VOLUME` |
| `f4d_ofi_ohlc` | $\dfrac{\sum_{u\in B_t} v(u)\,\frac{2c(u)-h(u)-l(u)}{h(u)-l(u)}}{\sum_{u\in B_t} v(u)}$ | ต้นวัน → $\theta$ | แท่งที่ $h=l$ ถูกข้ามและนับไว้ · ตัวส่วน $=0$ → `UNDEFINED_ZERO_VOLUME` |
| `f4d_turnover_z` | $\big(T^{\text{partial}}_t-\bar T\big)/s_T$ · $\bar T,s_T$ จาก $T_u$ ของ $u\in[t-22,t-1]$ (`ddof=1`) | 22 วัน | $s_T=0$ → `UNDEFINED_ZERO_DENOM` เติม `0.0` |

`f4d_ofi_ohlc` **เป็นตัวแทน ไม่ใช่ order-flow imbalance ที่วัดจริง** เพราะไม่มีสมุดคำสั่ง
รายงาน M5 ต้องเรียกมันด้วยชื่อนี้ · $T^{\text{partial}}_t$ นับเฉพาะแท่งถึง $\theta$ จึงเทียบกับ
turnover เต็มวันของวันก่อนอย่างไม่สมมาตร ซึ่งเป็นข้อจำกัดที่ต้องรายงาน ไม่ใช่แก้ด้วยการปรับสเกล

## F4.5 ตระกูล F4e — ปฏิทินแรงกดดันช่วงปิด

ทุกตัวคำนวณจาก `trade_date` และปฏิทินวันทำการของ label series เท่านั้น ไม่แตะราคา

| ID | สูตร | ไม่นิยาม / ขาด |
|---|---|---|
| `f4e_is_month_end` | $\mathbb 1[\,t$ เป็นวันทำการสุดท้ายของเดือนปฏิทิน$\,]$ | ไม่มี |
| `f4e_is_quarter_end` | $\mathbb 1[\,t$ เป็นวันทำการสุดท้ายของไตรมาส$\,]$ | ไม่มี |
| `f4e_days_to_month_end` | จำนวนวันทำการจาก $t$ ถึงวันทำการสุดท้ายของเดือน (0 = วันนั้น) | ไม่มี |

**ไม่ลงทะเบียนวันทบทวนดัชนี** ปฏิทินการทบทวน SET50/SET100 ไม่ใช่ข้อมูลที่อยู่ใน snapshot
ที่อนุมัติ และการนำเข้าต้องมีขอบเขตข้อมูลใหม่ที่เจ้าของอนุมัติแยก ตกไปเป็น backlog

## F4.6 ค่าทดสอบ

ทุกค่าต่อไปนี้ต้องตรงทุกหลักก่อน feature นั้นเข้าโมเดล (มาตรฐานเดียวกับข้อ 11)

| กรณี | input | ค่าที่คาดหวัง |
|---|---|---|
| `f4a_ret_first30m` | $O=100$, ปลาย $=101$ | `0.009950330853168092` |
| `f4a_ret_1m` | $L=101$, $c(\mathrm{at}(1))=100.8$ | `0.0019821612039912025` |
| `f4a_ret_5m` | $L=101$, $c(\mathrm{at}(5))=100.4$ | `0.005958309583630625` |
| `f4b_vwap_dev_day` | แท่ง $(100,300),(101,500),(102,200)$, $L=102$ | VWAP `100.9` · ค่า `0.010901883052527197` |
| `f4b_loc_5d` | $L=102$, $\min\Lambda=98$, $\max H=105$ | `0.5714285714285714` |
| `f4c_semivar_up` | $G=(0.002,-0.001,0.003,-0.004,0.001,-0.002)$ | `0.0015275252316519466` |
| `f4c_semivar_dn` | ชุดเดียวกัน | `0.0018708286933869706` |
| `f4c_semivar_skew` | ชุดเดียวกัน | `-0.19999999999999998` |
| `f4c_bipower` | ชุดเดียวกัน | `0.002688059356349209` |
| `f4c_jump_share` | ชุดเดียวกัน (ไม่มีการกระโดด) | `0.0` |
| `f4c_jump_share` | $G=(0.001,-0.0005,0.02,-0.001,0.0008,-0.0006)$ | `0.8514472691415991` |
| `f4c_bipower` | ชุดที่มีการกระโดด | `0.0031597438904297863` |
| `f4c_gk_vol` | $H=102$, $\Lambda=98$, $L=101$, $O=100$ | `0.02760374517876823` |
| `f4d_amihud_5d` | $\rho=(0.01,-0.02,0.005,-0.008,0.012)$, $T=(1,2,1.5,1.2,0.8)\times10^6$ | `0.009` |
| `f4d_vol_share_30m` | $250/1000$ | `0.25` |
| `f4d_ofi_ohlc` | แท่ง $(o,h,l,c,v)=(100,102,98,101,300),(101,103,100,100.5,500)$ | `-0.22916666666666663` |
| `f4e_days_to_month_end` | $t$ เป็นวันทำการสุดท้าย | `0` |

**กรณีขอบที่ต้องมี test แยกทุกสูตร:** ปลายหน้าต่างไม่มีแท่งแล้วไม่มีแท่งใน $\pm1$ tm →
ต้องได้ `MISSING_ENDPOINT` ไม่ใช่ค่าจากแท่งที่ไกลกว่านั้น · หน้าต่างที่ปลายตกคนละ segment →
ต้องตัดที่ขอบ segment ไม่ใช่ข้ามช่วงพัก · ตัวหารเป็นศูนย์ → ต้องได้รหัส `UNDEFINED_*`
ที่ระบุไว้ ไม่ใช่ `inf` หรือ `nan` เงียบ ๆ

## F4.7 ชุด feature ที่ M4 ใช้

| ชุด | สมาชิก | จำนวน | ใช้ทดสอบ |
|---|---|---:|---|
| `FS5` | `FS1` + F4a | 36 | V04 |
| `FS6` | `FS1` + F4b | 35 | V05 |
| `FS7` | `FS1` + F4c | 38 | V06 |
| `FS8` | `FS1` + F4d | 36 | V07 |
| `FS9` | `FS1` + F4e | 35 | V08 |
| `FS10` | `FS1` + สหภาพของตระกูลที่ inner CV เลือก | ผันแปร | V09 |
| `FSQ` | `FS1` โดยแทน `f0_rms_intraday`/`f1_rms_60m`/`f1_rms_ratio` ด้วยชุด `f4q_*` | 32 | H-Q1 |

`FS2`/`FS3`/`FS4` คงเดิมตามข้อ 10 · ADVANC ไม่มี F2 จึงไม่มี `FS2`/`FS4` และใช้ตะกร้าธนาคาร
เป็นตัวแทนตลาดกว้างตามที่ทะเบียน M3 ระบุ
