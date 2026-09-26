# Task 3 v5.3 — Next-Trading-Day Close Protocol

- Revision: `5.3-next-trading-day`; drafted `2026-09-16`.
- Status: `ACTIVE_M0_FROZEN`; owner accepted `T1_GAP` for both symbols `2026-09-17`
- Scope: รัน workflow M0–M7 ใหม่ด้วยชุดตัวเลือกและกติกาของ v5.2 แล้วเลือกจาก development evidence ของ v5.3
- Companion: [Milestones and Acceptance Criteria](02_MILESTONES.md)
- การรับรองนี้ไม่เปิด final test; M0 evidence และ owner decision อยู่ใน [04_M0_REPORT.md](04_M0_REPORT.md)

## 1. Research question and scope

> จากข้อมูลที่พร้อมใช้ไม่เกิน 15:59 ของวันซื้อขาย t สามารถทำนายราคาปิดทางการ
> ของ KBANK และ ADVANC ในวันซื้อขายถัดไปได้แม่นกว่า no-change baseline อย่างสม่ำเสมอหรือไม่?

คง dataset releases, source universe, สูตร feature, baseline, model candidates, search spaces,
metrics และ decision thresholds เดิม เปลี่ยน forecast horizon จากวันเดียวกันเป็นวันซื้อขายถัดไป
และสร้าง label, folds ที่ purge แล้ว, fitted states และ evidence ใหม่ทั้งหมด

ตามขอบเขตที่ผู้ใช้เลือก ให้ทำ screening/selection ใหม่ทั้ง workflow ไม่บังคับให้ D0, F0+F1,
Ridge, alpha หรือ lambda ที่ชนะใน v5.2 เป็นคำตอบของ v5.3 ดังนั้น accepted subset และผู้ชนะ
อาจต่างจากเดิมได้ แต่ห้ามเพิ่มตัวเลือกหรือขยาย budget เพราะเห็นคะแนนแล้ว

### 1.1 Source-of-truth precedence

| เรื่อง | Reference method ของ v5.2 |
|---|---|
| โครงสร้าง milestone | [02_MILESTONES.md](../versions5/02_MILESTONES.md) |
| กติกาหลักและ amendments | [03_PROTOCOL.md](../versions5/03_PROTOCOL.md) |
| Target policy | [09_TARGET_POLICY.md](../versions5/09_TARGET_POLICY.md) |
| Base data, thresholds, seeds | [phase0_v52.yaml](../versions5/configs/phase0_v52.yaml) |
| Daily information ladder | [EXP_M2_DATA_SCREEN.md](../versions5/experiment_specs/EXP_M2_DATA_SCREEN.md) และ [v52_runner.py](../versions5/pipeline/v52_runner.py) |
| Intraday information ladder | [phase2_v52.yaml](../versions5/configs/phase2_v52.yaml) และ [M2 spec](../versions5/experiment_specs/EXP_M2_INTRADAY_SCREEN_V52.md) |
| Feature screening | [phase3_v52.yaml](../versions5/configs/phase3_v52.yaml) และ [M3 spec](../versions5/experiment_specs/EXP_M3_FEATURE_SCREEN_V52.md) |
| Model comparison | [phase4_v52.yaml](../versions5/configs/phase4_v52.yaml) และ [M4 spec](../versions5/experiment_specs/EXP_M4_MODEL_COMPARISON_V52.md) |
| Nested tuning | [phase5_v52.yaml](../versions5/configs/phase5_v52.yaml) |
| Robustness | [phase6_v52.yaml](../versions5/configs/phase6_v52.yaml) |
| Static final inference | [18_MF_FINAL_FREEZE_PLAN.md](../versions5/18_MF_FINAL_FREEZE_PLAN.md) |

เอกสาร v5.3 นี้มีลำดับสูงสุดสำหรับ horizon, label alignment, purging และการใช้ evidence ใหม่
Reference ข้างต้นใช้สืบทอดวิธีและค่าตั้งต้นเท่านั้น ไม่สืบทอดผล, approval date, fitted model,
champion, row count, population digest หรือสถานะ untouched จาก v5.2
ข้อความเก่าที่กำหนด same-day, purge 0, 1,119/741 แถว หรือค่าผู้ชนะเฉพาะ v5.2 ใช้กับ v5.3 ไม่ได้
ค่าระดับราคา 8 features ของ v5.1 ไม่แทนที่ 7 scale-free F0 ของ v5.2

## 2. Prediction contract

| Field | Definition |
|---|---|
| Symbols | `KBANK`, `ADVANC`; train, select และ score แยกหุ้น |
| Timezone | `Asia/Bangkok` |
| `origin_trade_date = t` | วันสร้าง prediction |
| `target_trade_date = n(t)` | session ถัดไปในปฏิทิน SET ที่ pin ไว้ |
| Information cutoff | `15:59:00` ของ t, inclusive ตาม availability |
| Prediction deadline | ก่อน `16:00:00` ของ t |
| `L_t` | last eligible complete 1m close ณ cutoff ของ t |
| `C_n(t)` | official raw unadjusted daily close ของ target date, THB |
| Output | float64 predicted close ของ n(t), พร้อม origin date และ target date |

`n(t)` ไม่ใช่ t + 1 calendar day และไม่ใช่แถวถัดไปหลัง drop missing/กรอง eligible origins
สร้าง mapping จากปฏิทิน session เต็มก่อนกรอง population และ join daily label ด้วย
`(symbol, target_trade_date)` แบบ one-to-one หากวันเป้าหมายไม่มี label ห้ามข้ามไปวันอื่น
วันศุกร์จึงชี้วันซื้อขายถัดไปจริง โดยคำนึงถึงวันหยุดและ session ที่ขาดข้อมูล

คง timestamp semantics เดิม: `bar_end = timestamp + 1 minute`; bar เริ่ม 15:58 ใช้ได้
ณ 15:59 แต่ bar เริ่ม 15:59 ใช้ไม่ได้ Historical replay ใช้ `bar_end_assumption` เดิม;
live ใช้ actual arrival time พร้อม completeness และ cutoff gates

แม้ target ไปวันถัดไป ก็ยังห้ามใช้ official close ของ t เป็น feature หรือ baseline ณ 15:59
daily history ใช้เฉพาะวันก่อน t; ทุก rolling feature ยังคำนวณจากข้อมูลที่รู้ทัน cutoff ของ t

## 3. Data, periods and isolation

ใช้ immutable releases และ checksums จาก base config เดิม:

- Target-stock 1m: `data/final_data/master_dataset_1min_&_5min/1m/`
- Official raw daily: `data/final_data/master-prices-v1-2/master_prices_v1_2.parquet`
- Physically separated target snapshot: `data/final_data/task3-v5-pit-snapshot/`
- M2 sources: daily/peer snapshots และ source universe เดิมตาม M2 configs/specs
- Adjusted supplementary prices ห้ามเป็น label หรือ official-close history
- ไม่มี acquisition, source extension, new feature หรือ dependency ใหม่ใน scope นี้

| Partition | Origin window | Label containment |
|---|---|---|
| Development | `2021-01-04` ถึง `2025-08-25` | `n(t) <= 2025-08-25` |
| Final evaluation | `2025-08-26` ถึง `2026-09-04` | `n(t) <= 2026-09-04` และอยู่ใน final period |

ยึด window ตาม **origin date** เหมือนรุ่นเดิม และเพิ่มเงื่อนไข containment ของ label
origin `2025-08-25` ที่ label ไป `2025-08-26` ไม่ใช้ development; ไม่ย้ายแถวนี้เข้า test
origin สุดท้ายของ final window ไม่มี label ถัดไปใน release จึงเป็น `HORIZON_OUT_OF_WINDOW`
จำนวนแถวจะเปลี่ยนตาม mapping จริง ห้าม fetch label เพิ่มหรือเปิด sealed เพื่อเติมท้าย development

Development loaders รับ bounds บังคับและปฏิเสธ sealed paths; metadata/checksum ที่บันทึกไว้
อ่านอ้างอิงได้โดยไม่ decode sealed contents ไม่สร้าง snapshot ใหม่ถ้าของเดิมรองรับอยู่แล้ว
สร้าง calendar mapping จาก calendar/date metadata ที่ได้รับอนุญาต ไม่อ่านราคาของอนาคตเพื่อหาวันซื้อขาย
หาก calendar/date attestation ไม่พอ ให้บันทึก blocker ก่อน label build

## 4. Data readiness and population

รัน DQ01–DQ10 ใหม่กับ v5.3 ตามขอบเขตเดิม โดยแก้ DQ06/07/08/10 ให้ตรวจ target date และ horizon
คง point-in-time thresholds: origin staleness 15 นาที, first-bar lateness 30 นาที,
internal gap 30 นาที, minimum pre-cutoff bars 30 และอย่างน้อย 20 prior official closes
คง session/lunch semantics เดิม; full-day volume reconciliation และ halt classification เป็น report-only

แยกสองชั้นอย่างชัดเจน:

1. **Forecast population:** origin ที่ข้อมูล ณ cutoff พร้อมตามกฎเดิม, F0 finite,
   และใช้ intersection ของสองหุ้น; ทราบได้โดยไม่อ่าน future outcome
2. **Evaluation mapping:** จับคู่ forecast origin กับ n(t), ใช้ horizon boundary จาก §3;
   missing/invalid label ภายในช่วงเป็น data-quality failure ที่ต้องรายงาน ไม่ใช้เลือกแถวที่โมเดลทำได้ดี

แถว `HORIZON_OUT_OF_WINDOW` เป็นการตัดตามขอบเขตเวลา ไม่ใช่ตามค่าราคา เก็บ reason ledger
หาก label ภายในช่วงหาย ให้หยุดการรับรองคะแนนชุดนั้นจนแก้ source contract ได้ ห้ามเลื่อน target,
เติมราคา, เลือก drop เงียบ ๆ หรือใช้จำนวนแถวต่างกันระหว่าง candidate กับ baseline
target session ที่ intraday feed เสียยังเป็น label ได้หาก official daily close ถูกต้อง
ไม่ใช้ eligibility ของ target session มาเลือก forecast origins ย้อนหลัง

Freeze v5.3 scoring manifest ก่อน screen ใด ๆ: origin keys, target keys, exclusions,
feature readiness, calendar/source hashes และ pair digest ส่วน F1/F2/F3 หรือ peer inputs
ที่ไม่พร้อมบน common population ให้เป็น ineligible/technical failure ตามเหตุผลเดิม
ห้ามลด common population เฉพาะ challenger

## 5. Chronological folds and label availability

ใช้ validation calendar blocks จาก [development_folds.json](../versions5/registries/development_folds.json)
เป็น boundary reference เดิม: initial nominal training prefix 378 sessions, 4 expanding outer folds
รักษาวันเริ่ม/สิ้นสุด validation เดิม ไม่แบ่งใหม่ตามจำนวนแถวที่เหลือจนช่วงประเมินเลื่อน
สร้าง manifest v5.3 โดย intersect แต่ละ block กับ population ใหม่และบันทึกทุกแถวที่ถูกตัด

สำหรับ fold ที่เริ่ม validation origin `v`:

```text
training origin t < v
AND target_trade_date n(t) < v
AND label_available_at(t) <= fold_fit_asof
fold_fit_asof <= cutoff(v)
```

เมื่อมีเพียง date-level close history ให้ถือว่า official close พร้อมใช้ที่ session ถัดไป
และบันทึก historical availability assumption นี้ หากมี timestamp จริงที่ช้ากว่าให้ใช้จริง
ห้ามเดา official-close intraday timestamp เพื่อให้แถวผ่าน gate
ฝึก/refit ให้เสร็จด้วยข้อมูลที่อนุญาตก่อน prediction deadline

ดังนั้น origin session ก่อน v ทันทีซึ่ง target เป็น v ต้องถูก purge เพราะ close ของ v
ยังไม่ทราบ ณ 15:59 การ purge ใช้ timestamp/date predicate ไม่ใช่ `drop last row` แบบตายตัว
ถ้า origin ก่อน v ถูกตัดจาก quality อยู่แล้ว ก็ไม่จำเป็นต้องลบแถวอื่นชดเชย
initial 378 เป็น nominal prefix ก่อน purge ไม่เลื่อน validation เพื่อเติม train ให้ครบ 378

คงโมเดลหนึ่งชุดต่อ outer fold ระหว่าง validation block; earlier validation observations
เข้า feature history ภายหลังได้ตาม availability แต่ห้าม update fitted state ภายใน block
เมื่อเริ่ม fold ถัดไปจึงขยาย train โดยใช้ label ที่รู้ทัน fit cutoff เท่านั้น
validation origin ท้าย block ยัง score ได้แม้ label ไปวันถัดไป หาก label อยู่ใน development;
label นั้นเข้า train ของ fold ถัดไปได้ต่อเมื่อผ่าน availability gate

M5 inner folds ใช้ initial nominal 189 sessions และ 3 contiguous blocks, remainder ให้ block แรก ๆ
derive ภายใน outer training origins ที่อนุญาตแล้ว จากนั้น purge inner training ด้วย predicate เดียวกัน
inner labels ทุกแถวต้องอยู่ใน permitted outer training evidence ห้ามใช้ outer-validation labels
freeze counts, keys, bounds และ purge ledger ใหม่ ห้าม hard-code 741 OOF rows หรือ purge 0

## 6. Targets and M0 policy

| ID | Training target for origin t | Inverse to price |
|---|---|---|
| `T0_RAW_CLOSE` | `C_n(t)` | `p = y_hat` |
| `T1_GAP` | `C_n(t) - L_t` | `p = L_t + y_hat` |
| `T2_SIMPLE_RETURN` | `C_n(t) / L_t - 1` | `p = L_t * (1 + y_hat)` |
| `T3_LOG_RETURN` | `log(C_n(t) / L_t)` | `p = L_t * exp(y_hat)` |

M0 ทดลองครบ T0–T3 ด้วย F0 และ anchors เดิมบน v5.3 folds เดียวกัน เก็บผลทั้งหมด
คง T3 เป็น working-target proposal ตาม v5.2 แต่ไม่สืบทอดคำกล่าวว่า T3 ชนะการคัดเลือก
รันกฎ recommendation เดิมเทียบ T1: >=2% pooled RMSE improvement ในทั้งสอง anchors,
ชนะ >=3/4 folds ในแต่ละ anchor, ไม่มี fold แย่ลง >5%, MAE แย่ลงไม่เกิน 1%
ถ้าไม่มี challenger ผ่าน recommendation เป็น T1; หลายตัวผ่านเลือก geometric mean improvement
และ tie ภายใน 0.1 percentage point ใช้ลำดับ inverse ที่เรียบง่าย `T1, T2, T3, T0`

M0 acceptance ต้องบันทึก working target ต่อหุ้นก่อน M1 หากคง T3 ต่างจาก recommendation
ให้บันทึกเป็น structural choice เช่น policy เดิม ไม่รายงานว่าเป็นผลของกฎ
ทุก downstream runner อ่าน target manifest v5.3 ไม่ hard-code target จากรุ่นเก่า
M6 ตรวจ sensitivity ครบสี่ representations โดย **ทั้งหมด** ทำนาย C_n(t)
การเปลี่ยน representation หลัง freeze ต้อง reopen downstream evidence ที่เกี่ยวข้อง

## 7. Features and preprocessing

F0 ใช้ [features_v52.py](../versions5/pipeline/features_v52.py) เดิมตามลำดับนี้:

1. `overnight_gap = L_t / C_(t-1) - 1` (ชื่อเดิม; ไม่เปลี่ยนให้ใช้ราคา open)
2. `previous_day_return = C_(t-1) / C_(t-2) - 1`
3. `return_5d = C_(t-1) / C_(t-6) - 1`
4. `volatility_20d`: sample SD ของ 19 log returns จาก 20 prior closes
5. `open_to_cutoff_return = L_t / O_t - 1`
6. `intraday_range = (max(high) - min(low)) / L_t` ก่อน cutoff
7. `realized_volatility_per_bar = sqrt(sum(diff(log(close))^2)/(N-1))` จาก N eligible closes

`L_t` อยู่เป็น metadata สำหรับ inverse/B0 ไม่เพิ่มกลับเป็น model feature
สูตร F0 realized volatility ใช้ consecutive eligible closes ตาม implementation เดิม
อย่าเปลี่ยนเป็นสูตร within-session ของ F2 โดยเงียบ ๆ

M3 challenger families จาก [features_m3.py](../versions5/pipeline/features_m3.py):

| Family | Features |
|---|---|
| F1 momentum/reversal | `opening30_return`, `last30m_return`, `close_position_20d`, `cutoff_position_in_session_range` |
| F2 volatility | `rv_ratio_20d`, `late_vol_share`, `session_move_z` |
| F3 activity | `price_signed_tick_volume_imbalance`, `zero_tick_share`, `origin_staleness_minutes` |
| FX_ALL | รวมสิบตัวเพื่อ report เท่านั้น; promote ไม่ได้ |

คงสูตร, lookbacks, clock windows, denominator guards และ missing policy ทุกตัว:
opening30 วัดจาก first eligible bar timestamp, last30 anchor มี bar_end <=15:29,
daily close-position ใช้ prior closes และ range ศูนย์ให้ 0.5 ตามเดิม
ห้ามเปลี่ยน window เป็น t+1 หรือ shift feature ไปข้างหน้าเพราะเปลี่ยน label
X scaler, y scaler และ learned preprocessing fit เฉพาะ permitted training rows ของ fold นั้น
target standardization ของ M4/M5 ใช้ population SD (`ddof=0`), undo ก่อน inverse;
zero required scale เป็น technical failure ไม่มี imputation, clipping หรือ winsorization ใหม่

## 8. Baselines and anchors

| ID | Procedure |
|---|---|
| B0_NO_CHANGE | `predicted_close = L_t`; ไม่ fit และไม่แทนด้วย C_t |
| B1_TRAIN_MEAN | arithmetic mean ของ target representation บน permitted train แล้ว inverse ด้วย L_t ของ origin ที่ทำนาย |
| B2_OLS_F0 | OLS + intercept + pseudoinverse, F0 เจ็ดตัวเท่านั้น, ไม่มี scaling/regularization/feature selection |
| A0_RIDGE | training-only StandardScaler → Ridge alpha=1.0 ตาม anchor เดิม |
| A1_EXTRATREES | 300 trees, min_samples_leaf=5, max_features=1.0, bootstrap=false, n_jobs=1 |

fold seeds `[340, 341, 342, 343]`; anchors คง preprocessing เดิม ไม่รับ y scaling ของ M4 candidate
ไปใช้ย้อนหลัง B1/B2/anchors fit ใหม่ทุก fold ด้วย target วันถัดไป
M4 references ใช้ v5.3 M3 parent และ tolerance `1e-12`; ไม่ต้องตรง predictions ของ v5.2

## 9. Metrics and decisions

Primary: pooled row-level OOF **price RMSE หน่วยบาทต่อหุ้น**, ไม่เฉลี่ย fold RMSE
ทุก model และ baseline ใช้ origin/target pairs เดียวกัน Secondary: MAE, median/P95 absolute error,
mean signed error, direction ของ `C_n(t)-L_t`, zero-move accuracy, coverage/failures,
OOS R², RMSE skill และ error in cutoff-price ticks ตาม reporting stage เดิม

```text
OOS_R2 = 1 - SSE_candidate / SSE_B0
RMSE_skill = 1 - RMSE_candidate / RMSE_B0
```

ถ้า denominator เป็นศูนย์ให้ undefined พร้อมเหตุผล ไม่สร้าง infinity หรือเปลี่ยน comparator
score float64 prices ไม่มี rounding/clipping; missing/non-finite prediction เป็น technical failure
ห้ามลบแถวเฉพาะ candidate หรือ silently fallback B0
bootstrap/DM คงค่าใน stage config เดิมและ block ภายใน fold เป็น supporting diagnostics
ไม่ใช้แก้ primary decision และไม่อ้าง statistical significance จาก gate 2% เพียงอย่างเดียว

คะแนน v5.2/v5.3 เป็นคนละ horizon; รายงานคู่กันได้พร้อมนิยาม แต่ RMSE ที่สูง/ต่ำกว่ากัน
ไม่ใช่หลักฐานว่า algorithm ดีขึ้น/แย่ลงบนโจทย์เดียวกัน

## 10. M2 and M3 screening

M2 รัน daily ladder เดิม (`D0`, `D1D_MKT_DAILY`, `D2D_SECTOR_DAILY`, `D3_LIQ`)
และ intraday ladder `E01_D0 → E02_MARKET → E03_MARKET_SECTOR → E04_MARKET_SECTOR_PEERS`
ใช้ transforms/source membership rules/budgets เดิมบน sources ที่ส่งมอบไว้แล้ว
re-audit availability บน v5.3 population ก่อน fit; ไม่มี basket optimization หรือ source acquisition
`DATA_UNAVAILABLE`/`NOT_TESTABLE` แยกจาก scientific `REJECT`

Gate A เทียบ parent: >=2% pooled RMSE improvement ในสอง anchors, >=3/4 fold wins ทั้งสอง,
ไม่มี fold เสีย >5%, MAE เสีย <=1% Gate B: pooled RMSE ชนะ B0 อย่างน้อยหนึ่ง anchor
ทั้งคู่ผ่าน = PROMOTE; ผ่านข้อเดียว = PARK; ไม่ผ่านทั้งคู่ = REJECT; integrity fail = FAIL
ใช้ parent comparison ของแต่ละ ladder ตาม spec เดิม ไม่ promote cumulative union ย้อนหลัง

M3 ใช้ information set ที่ M2 ของ v5.3 freeze แล้ว ทดสอบ F1/F2/F3 เป็น siblings
เทียบ frozen F0 parent เดียวกัน FX_ALL report-only กฎ A/B เดียวกับ M2
หลาย family ผ่านให้ rank geometric mean RMSE gain ของ anchors, tie 0.1 percentage point
เลือกจำนวน feature น้อยกว่า ไม่สร้าง union จากผู้ชนะย้อนหลัง
ทุก stage สืบทอดเฉพาะ accepted v5.3 inputs; hard-code `required_id=D0` หรือ F0+F1
จาก config เก่าต้องถูกเปลี่ยนเป็น registry reference ที่ resolve ก่อนรัน

## 11. M4 model comparison

คง candidate roster และ resolved settings ทุกค่าจาก M4 config เดิม:

- Track A: `A01_RIDGE`, `A02_DT`, `A03_ET`, `A04_RF`, `A05_XGB`, `A06_LGBM`,
  `A07_CAT`, `A08_ANN1`, `A09_ANN2`, `A10_HURDLE`
- Track B: `B01_FLAT_MLP`, `B02_GRU`, `B03_TCN`
- Optional `AX_ANN3=false`, `BX_PATCHTST=false`; ANN ใช้ PyTorch เดิม ไม่เลือก framework ใหม่
- Track B: 20 eligible-origin sessions ending at t, no padding; first 19 เป็น context-only
- ยึด input dimension จาก accepted registry ใหม่; ถ้าไม่ใช่ 11 ให้ derive parameter counts ใหม่
  โดยคง widths/depths/architecture settings เดิม และ freeze shapes ก่อน fit
- feature scaling ของ sequence ใช้ distinct training context rows ครั้งเดียว, ไม่ใช้ validation context
- neural: AdamW, learning rate/weight decay 0.001, epochs 300, batch 64, shuffle=false,
  gradient clip 1.0, fixed final epoch และ deterministic CPU single-thread ตาม config เดิม
- hurdle auxiliary label เปลี่ยนเป็น `z_t = 1[C_n(t) != L_t]`; train-only, ไม่มี inference routing
  ด้วย actual label; คงทั้งสอง classes และ minimum 32 moving training rows

ทุก candidate ที่ eligible ต้องชนะ B0 ใน pooled RMSE, ชนะ >=3/4 folds,
ไม่มี fold แย่ >5%, MAE แย่ <=1%; GRU/TCN ต้องชนะ matched flattened MLP ด้วย
tie ภายใน `0.001 * r_min` ใช้ simplicity order/family mapping เดิม;
finalist คนที่สองต่าง family และ RMSE <=1.01*r_min, รวมไม่เกินสองต่อหุ้น
budget เดิม 144 physical fits/pass, สอง passes ไม่เกิน 288; support failure บันทึกตามจริง
ห้ามแทนโมเดลที่ train ไม่ได้ด้วยโมเดลอื่น และไม่เติม fits เพื่อชดเชย cell ที่ใช้ไม่ได้

## 12. M5 tuning and branches not covered by old configs

เลือก finalist และ settings ใหม่จาก v5.3 เท่านั้น ไม่ยืม final alpha/lambda ของ v5.2
M5 ใช้ nested chronological selection ตาม §5; inner OOF เลือก setting, outer refit/evaluate หนึ่งครั้ง
outer labels ห้ามเปลี่ยน setting ของ fold นั้น Full-development calibration ใช้วิธีเลือกเดียวกัน
บน labels ที่อยู่ใน development และพร้อมใช้ก่อน final fit cutoff

Search spaces ที่มี specification อยู่แล้ว:

| Family | Search space |
|---|---|
| Ridge | alpha `[0.001, 0.01, 0.1, 1, 10, 100, 1000]`, intercept=true, solver=svd |
| ExtraTrees | leaf `[5,20,60]` × depth `[3,null]` × max_features `[0.5,1.0]`; 300 trees, no bootstrap |
| Price shrinkage | lambda `[0,0.05,0.10,0.25,0.50,0.75,1.00]` |

ใช้ `p_final = L_t + lambda * (p_base - L_t)` หลัง inverse ไม่คูณ lambda ใน log space
inner nonzero setting ต้องชนะ B0 pooled RMSE และ >=2/3 blocks, worst degradation <=5%,
MAE degradation <=1%; ไม่มี feasible setting ให้เลือก B0 อย่างเปิดเผยตามกฎเดิม
lambda=0 เป็น selection outcome ไม่ใช่ fallback เมื่อ fit พัง
outer gates คง M4; tie 0.1%, Ridge ก่อน ExtraTrees และ inner tie ordering ตาม config เดิม
bounded two-family budget <=546 fits/pass, <=1,092 รวม reproduction

ข้อจำกัดจริงของการ reuse workflow:

1. M4 ไม่มี finalist: ปิด M4 ด้วย `NO_ELIGIBLE_FINALIST`; M5 ปกติไม่เปิด
   bounded Ridge/ExtraTrees continuation ของ v5.2 เป็น exception ที่อนุมัติเฉพาะรุ่นนั้น
   หากต้องการทำซ้ำ ให้ owner ลงทะเบียน v5.3 M5-R พร้อมสอง families/grid/budget เดิมก่อน fit
   ห้ามคัดลอก approval เก่าหรือเปลี่ยนชื่อให้เป็น M4 finalists
2. Finalist เป็น family อื่น: config M5 เดิมไม่มี tuning grid ให้ ใช้สถานะ
   `AWAITING_TUNING_SPEC` และจัดทำ finite space/budget/stopping rule สำหรับ family ที่ชนะ
   ให้รับรองก่อน M5; ห้ามบังคับ Ridge ชนะหรือคิด grid เงียบ ๆ
3. ไม่ผ่าน outer gates หรือ calibration เลือก B0: รายงาน terminal outcome เดิม
   `NO_ELIGIBLE_CHAMPION` / `NO_NONZERO_CALIBRATED_MODEL`; ไม่ขยาย search และไม่ข้ามไป MF

## 13. M6 robustness

ประเมิน complete selected procedure รวม inner selection ใหม่ในทุก target/feature variation
ห้ามใช้ final calibrated settings ย้อนสร้าง historical outer predictions
ทดสอบ alternate targets อีกสามตัว, remove accepted family, leave-one-feature-out ของ family นั้น,
และ adjacent registered hyperparameter/lambda policies; diagnostics เปลี่ยน champion โดยตรงไม่ได้
ไม่เพิ่ม interaction เว้นแต่มี PARK rationale และ predeclared budget ตาม workflow เดิม

คง gates: champion ผ่าน B0 gates ทั้งสี่; accepted added family ต้องเพิ่ม gain เหนือ F0-only
ใน pooled RMSE และ >=3/4 folds; variation ที่ผ่าน B0 gates และชนะ champion >=1%
เป็น unresolved improvement ที่ block freeze ไม่ใช่เหตุให้เลือก variation หลังเห็นผล
ถ้า M3 ไม่ promote family ให้ ablation ส่วนนี้เป็น NOT_APPLICABLE พร้อมเหตุผล ไม่บังคับใส่ F1

volatility Q25/Q75 fit เฉพาะ outer train; cutoff-price boundary 200 บาท;
PIT regime >=50 validation rows ที่ RMSE แย่กว่า B0 >5% block freeze
calendar year และ label-defined zero/direction slices report-only
30 evenly spaced local two-symbol replays ต้องใช้เวลา feature-to-prediction <=5 วินาทีทุกรอบ
ไม่รวม provider network; serialization tolerance `1e-12`

config M6 เดิมรองรับ Ridge/F0+F1 โดยเฉพาะ: ถ้าผลใหม่เลือกระบบนี้ใช้ 8 nested variants,
4 adjacent policies และ cap 1,424 fits/pass, 2,848 รวม reproduction เดิม
ถ้า family/input pool ต่างออกไป ให้ derive ablation keys, valid adjacent policies และ fit budget
จาก registry แล้ว freeze M6 spec ก่อน fit ห้ามประกาศว่า config เดิมรันได้กับทุก winner
การกำหนด spec ของ branch ที่ไม่เคยมีต้องรับรองตาม approval workflow ของ repo

## 14. MF and final evaluation

MF freeze v5.3 target, information set, ordered features, model/hyperparameters, lambda,
preprocessing, fitted state, source/code/config/environment digests, read plan และ report template
ใช้ static full-development fit ใหม่ตลอด final period ไม่ update coefficient/scaler ด้วย final labels
feature history เดินตามเวลาและใช้ earlier observations ได้เมื่อรู้ทัน origin cutoff

M7 ต้องมี final manifest ที่ FROZEN และ explicit single-use authorization ของ v5.3
prediction stage เขียนทุก predicted close พร้อม origin/target date แล้ว hash artifact ก่อน evaluation
evaluation stage เท่านั้นจึง join C_n(t); actual target label ห้ามอยู่ใน inference input
persist prediction failures และ coverage; final ไม่มี performance pass gate และไม่ย้อน tuning

**Test exposure:** การเปลี่ยน horizon ไม่ทำให้ช่วงข้อมูลที่เคยเห็นกลับเป็น untouched
ก่อน freeze ให้ตรวจประวัติการเปิดจาก access records/metadata โดยไม่อ่านคะแนนเพื่อออกแบบ
บันทึก `UNTOUCHED_VERIFIED`, `PREVIOUSLY_EXPOSED` หรือ `UNKNOWN`
เรียกผลว่า untouched final test ได้เฉพาะกรณีแรก หากช่วงเดิมเคยใช้หรือพิสูจน์ไม่ได้
ให้รายงาน reuse/unknown limitation ตามจริง การขอ future holdout ใหม่เป็น scope เพิ่ม ไม่ใช่ส่วนนี้
ห้ามสืบทอด `LOCKED_NOT_READ` เก่าเป็นหลักฐานความสะอาดของทั้งประวัติการวิจัย

## 15. Required verification and artifacts

ก่อนรับรอง run ต้องมีหลักฐานอย่างน้อย:

- Calendar fixtures: weekend/holiday, missing target session, missing origin และท้ายแต่ละ partition
- ทุก label/inverse round-trip ตรง, n(t) > t และ horizon เป็นหนึ่ง SET session จริง
- Same-day close ของ t และ future t+1 data perturbation ไม่เปลี่ยน feature/prediction ของ origin t
- FULL-vs-TRUNCATED และ future-bar perturbation เท่ากัน; ไม่ใช้ t+1 intraday เป็น input
- Outer/inner purge ตรวจ label availability; perturb labels ที่ยังไม่รู้ ณ fit ต้องไม่เปลี่ยน fitted model
- Perturb held-out labels เปลี่ยนได้เฉพาะคะแนน ไม่เปลี่ยน prediction/config ที่เลือกไว้
- Train-only scalers, sequence context, hurdle labels, feature order และ preprocessing ตรง registry
- Common pair digest, per-fold coverage, finite predictions, metric reference fixtures และ parent replay
- No sealed access ก่อน authorization; target join หลัง hash; new version ไม่เขียนทับเก่า
- Deterministic primary/reproduction ตาม stage budget; manifest timestamps/run IDs ต่างได้
- Python 3.11 imports/syntax, targeted tests, CI-relevant checks และ `git diff --check` เมื่อ build จริง

Implementation namespace ที่วางแผน: `src/task3/versions5_3/`; artifact root `artifacts/task3/v5_3/<run-id>/`
registries/configs/specs และคำสั่ง runner ของ v5.3 ยังไม่ได้สร้างในงานเอกสารนี้
ไม่ใช้คำสั่ง runner v5.2 แล้วกล่าวว่าเป็น v5.3 ต้องสร้าง entry point และตรวจ CLI ก่อนบันทึก exact command
ทุก run บันทึก revision, task, symbol, origin/target keys, target transform, dates, purges, seed,
parameters, features, metrics, failures, approvals และ digests เก็บ rejected/failed runs ทั้งหมด
