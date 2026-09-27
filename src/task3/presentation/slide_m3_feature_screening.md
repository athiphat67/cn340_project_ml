# Slide 3b — Feature Family Screening (M3)

Position: right after **Feature Extraction**, before **Models Tested**.
Figure: `artifacts/task3/v5_2/presentation-figures/G12_m3_family_gain.png`
Sources: `artifacts/task3/v5_2/m3-feature-run-a-20260910/comparisons.json`,
`zero_move_diagnostics.json`, `versions5/11_M3_FEATURE_SCREEN_REPORT.md`.

---

## Title

**Feature Screening — Only Momentum Adds Signal**

## Subtitle

Data fixed at D0 (target stock only). Each feature family was added to F0 separately and
tested on identical rows, folds and models. One family passed; the frozen pool is F0 + F1.

---

## 01 Screening design

```
            ┌─► + F1  momentum / price position   (4 features)
F0 parent ──┼─► + F2  volatility structure         (3 features)
(7 core)    └─► + F3  activity / microstructure    (3 features)
```

- Each family tested **separately** against F0, not stacked.
- Same 741 out-of-fold rows, same 4 expanding folds, same two reference models (Ridge, Extra Trees).
- F4 market / F5 sector–peer: out of scope, already rejected in M2.
- F6 macro / F7 text: no source with trustworthy timestamps.

| Family | Features |
|---|---|
| F1 | opening30_return · last30m_return · close_position_20d · cutoff_position_in_session_range |
| F2 | rv_ratio_20d · late_vol_share · session_move_z |
| F3 | price_signed_tick_volume_imbalance · zero_tick_share · origin_staleness_minutes |

## 02 Acceptance rule (declared before any result)

**Gate A — adds information over F0** (both models must pass)
1. Pooled RMSE improves by **≥ 2%** over F0
2. Wins **≥ 3 of 4** folds, no fold worse by **> 5%**
3. MAE worse by **≤ 1%**

**Gate B — beats the no-change baseline** with at least one model

PROMOTE = A and B · PARK = one of them · REJECT = neither

## 03 Result (figure G12)

RMSE improvement over F0 parent, Ridge / Extra Trees:

| Stock | Family | vs F0 | vs B0 | Fold wins | Decision |
|---|---|---:|---:|---:|---|
| KBANK | **+ F1** | **+2.32% / +3.29%** | **+0.48% / +1.03%** | 4 / 4 | **PROMOTE** |
| KBANK | + F2 | −1.87% / −0.33% | −3.79% / −2.68% | 0 / 0 | REJECT |
| KBANK | + F3 | −0.47% / +0.43% | −2.37% / −1.90% | 1 / 4 | REJECT |
| ADVANC | **+ F1** | **+2.45% / +3.60%** | **+2.06% / +1.66%** | 4 / 3 | **PROMOTE** |
| ADVANC | + F2 | −0.83% / −0.05% | −1.24% / −2.06% | 1 / 2 | REJECT |
| ADVANC | + F3 | −0.23% / +0.03% | −0.63% / −1.97% | 1 / 3 | REJECT |

Figure caption: *Right is better. Red dashed line = the 2% bar both models must clear.*

## 04 Where the F1 gain comes from

Squared error saved vs B0 (Ridge, 741 rows):

| Stock | Days with no move | Days that moved | Net |
|---|---:|---:|---:|
| KBANK | −4.97 | +6.68 | **+1.71** |
| ADVANC | −30.77 | +62.76 | **+31.99** |

F1 pays a small cost on days the close equals the 15:59 price, and earns more on days the
price moves. ADVANC Ridge calls the direction right on 61.1% of moving days.

## 05 Key takeaways

1. **One family passed.** F1 cleared the 2% bar with both models on both stocks, and is the
   first v5 result where learned models beat B0 on both.
2. **Volatility and activity did not help.** F2 and F3 made Ridge worse on both stocks; the
   best non-F1 gain was +0.43%, far below 2%.
3. **Adding everything did not help either.** All 10 new features together (FX_ALL) left
   KBANK Ridge 3.62% worse than B0. Report-only.
4. **Promoted as a group.** The 4 F1 features entered M4 together. Individual contributions
   were left to the pre-declared M6 ablation, so validation results were not reused.

## Bottom banner

✔ **Frozen pool: F0 (7) + F1 (4) = 11 features** · F2, F3 rejected · Signal lives in late-session momentum and price position

---

## Speaker notes (ไทย)

- M2 ล็อก data ไว้ที่ D0 แล้ว M3 จึงถามต่อว่า feature กลุ่มไหนเพิ่มข้อมูลให้ F0 ได้บ้าง
- ทดสอบทีละ family แยกกัน ไม่ได้บวกซ้อน เพื่อให้รู้ว่าผลมาจากกลุ่มไหน
- เกณฑ์ประกาศไว้ก่อนเห็นผล: ต้องดีกว่า F0 อย่างน้อย 2% ทั้ง Ridge และ Extra Trees, stable ข้าม fold และชนะ B0
- F1 ผ่านชัดทั้งสองหุ้น ส่วน F2/F3 ทำให้แย่ลงหรือแทบไม่เปลี่ยน
- ที่มาของ gain: F1 เสียนิดหน่อยในวันที่ราคาไม่ขยับ แต่ได้คืนมากกว่าในวันที่ราคาขยับ ซึ่งเป็นแพทเทิร์นเดียวกับที่เห็นตลอดทั้งงาน
- ถ้าโดนถามว่าทำไมไม่คัดทีละตัว: "เรา promote F1 เป็นกลุ่ม เพราะการคัดภายในกลุ่มด้วยผล validation ชุดเดิมคือการใช้ผลซ้ำ ผลรายตัวถูกกำหนดให้ดูใน M6 ablation"
- อย่าพูดว่า M6 ตรวจทุกตัว — M6 ถอดเฉพาะ F1; F0 ไม่ได้ถูกคัดรายตัว (อธิบายใน slide post-hoc ท้ายสุด)
