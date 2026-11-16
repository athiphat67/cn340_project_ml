# Task 3 v5.3 — ทายราคาปิดวันซื้อขายถัดไปด้วย 13 โมเดล: ไม่มีตัวไหนผ่านเกณฑ์ finalist

| รายการ | ค่า |
|---|---|
| หุ้น | KBANK, ADVANC |
| สิ่งที่ทาย | ราคาปิดทางการ (raw) ของ **วันซื้อขายถัดไป** `C_n(t)` จากข้อมูลถึง 15:59 ของวัน t |
| ที่มา | workflow, ข้อมูล, feature, โมเดล และเกณฑ์ของ v5.2 ทั้งหมด — เปลี่ยนแค่ horizon แล้วเลือกใหม่ทุกขั้น |
| สถานะ | M0–M4 เสร็จ · **M4: ไม่มี finalist** (`DONE + NOT_READY + REJECT`) · M5–M7 ไม่ได้เริ่ม · final test ไม่ได้เปิด |
| ช่วงทำงาน | 2026-09-16 – 2026-09-27 |
| แหล่งตัวเลข | [`versions5_3/04_M0_REPORT.md`](../../versions5_3/04_M0_REPORT.md) – [`08_M4_REPORT.md`](../../versions5_3/08_M4_REPORT.md) · [`02_MILESTONES.md`](../../versions5_3/02_MILESTONES.md) |

---

## 0. TL;DR

- **คำถาม**: ใช้กระบวนการเดียวกับ v5.2 ทายราคาปิด **วันถัดไป** ได้ดีกว่า "ราคาปิดพรุ่งนี้ = ราคา 15:59 วันนี้" (B0) หรือไม่
- **ผล**: ไม่ — จาก 13 โมเดล **KBANK ไม่มีตัวไหนชนะ B0** · ADVANC มีแค่ Ridge (+0.44%) และ ExtraTrees (+0.40%) ที่ชนะเล็กน้อย แต่ชนะแค่ 2 จาก 4 fold (เกณฑ์ต้อง ≥ 3)
- **ไม่มีข้อมูลหรือ feature ที่เพิ่มเข้าไปแล้วผ่านเกณฑ์** — ระบบคงแค่ 7 feature พื้นฐาน (F0) ของหุ้นตัวเอง
- **so what**: horizon ข้ามคืนมีสัญญาณน้อยกว่า same-day มาก โมเดล sequence/neural แย่ที่สุด (flat MLP, GRU, TCN แพ้ B0 24–60%) · เป็นจุดเริ่มของ v6

## 1. ปัญหาและเป้าหมาย

- **โจทย์**: `X_t → C_n(t)` ณ 15:59 ของวัน t · `n(t)` = session ถัดไปตามปฏิทิน SET (ไม่ใช่ t + 1 วันปฏิทิน)
- **ทำไม**: v5.2 ทาย same-day ได้ผลบวกเล็กน้อย — v5.3 ถามว่ากระบวนการเดียวกันใช้กับ horizon ที่ยาวขึ้นได้ไหม
- **เกณฑ์ finalist (M4)** ต่อหุ้นเทียบ B0: pooled RMSE ต่ำกว่า · ชนะ ≥ 3/4 fold · ไม่มี fold แย่กว่า 5% · MAE แย่ไม่เกิน 1%
- **ประตูของการเพิ่มข้อมูล/feature (M2, M3)**: Gate A ดีขึ้น ≥ 2% เหนือ parent **ทั้งสอง anchor** (Ridge, ExtraTrees) พร้อมเงื่อนไข fold/MAE ·
  ไม่ผ่าน Gate A แต่ anchor ใดชนะ B0 → PARK (เก็บไว้ทบทวน) · ไม่ชนะ B0 เลย → REJECT

## 2. ข้อมูล

- ข้อมูลเดียวกับ v5.2 (DQ01–DQ10 ผ่านซ้ำ) · development 1,118 คู่ origin/target (2021-01-04 → origin 2025-08-22)
- origin 2025-08-25 ถูกตัด เพราะ session ถัดไปอยู่นอกช่วง development
- **final test ไม่บริสุทธิ์แล้ว**: ช่วง 2025-08-26 – 2026-09-04 ถูก v5.2 เปิดไปแล้ว → บันทึกเป็น `PREVIOUSLY_EXPOSED` แม้จะเปลี่ยน horizon
- หุ้นเพื่อน 16 ตัว: ผ่าน 11 ตัว (BBL, BDMS, CPALL, CPN, IVL, KKP, MINT, PTT, PTTEP, SCC, TISCO) · KTB/SCB/TRUE/TTB/TU = `DATA_UNAVAILABLE`
  · ADVANC ไม่มีหุ้นเพื่อนกลุ่ม ICT ที่ใช้ได้ (ใช้ JAS/THCOM ในระดับรายวันแทน)

## 3. การเตรียมข้อมูลและ feature

- F0 7 ตัวของ v5.2 (scale-free) · ทดลองเพิ่ม F1 momentum, F2 volatility, F3 activity ทีละตระกูล
- scaler ของ Ridge fit บน train ของ fold เท่านั้น · ไม่มี imputation

## 4. วิธีแบ่งข้อมูลและการกัน leakage

| fold | train หลัง purge | purge | validation |
|---:|---:|---:|---:|
| 1 | 377 | 1 | 186 |
| 2 | 563 | 1 | 185 |
| 3 | 748 | 1 | 185 |
| 4 | 933 | 1 | 184 |

- **purge 1 วัน**: origin สุดท้ายก่อน validation มี label = ราคาปิดของวันแรกใน validation ซึ่งยังไม่รู้ ณ เวลาเทรน
- map ปฏิทินก่อนกรอง origin · join label วันถัดไปแยกจาก feature
- ตรวจ: full-vs-truncated, future-bar perturbation, same-day close perturbation และ next-session label perturbation **ผ่านทั้งสองหุ้น**
- sealed paths ไม่ถูกโหลดในทุก run · run ที่มีข้อบกพร่องถูกเก็บเป็น `INVALIDATED` ไม่ลบ

## 5. Baseline (M1, 740 แถว OOF ต่อหุ้น)

| หุ้น | baseline | RMSE (บาท) | MAE | skill vs B0 |
|---|---|---:|---:|---:|
| KBANK | **B0 no change** | **1.7515** | **1.2669** | 0% |
| KBANK | B1 train mean | 1.7543 | 1.2721 | −0.16% |
| KBANK | B2 OLS F0 | 1.7748 | 1.3063 | −1.33% |
| ADVANC | B0 no change | 3.1674 | **2.1784** | 0% |
| ADVANC | B1 train mean | 3.1637 | 2.1979 | +0.12% |
| ADVANC | B2 OLS F0 | **3.1538** | 2.1881 | +0.43% |

→ B1/B2 ของ ADVANC ชนะ B0 บน RMSE เล็กน้อยแต่ MAE แย่กว่า — M1 ไม่มีประตูผ่าน ตัวเลขนี้ใช้วัดความยากเท่านั้น

## 6. โมเดลและการออกแบบการทดลอง

| ขั้น | ทำอะไร | ผล |
|---|---|---|
| M0 target | T0–T3 บน F0 + anchor | ไม่มีตัวไหนชนะ T1 ≥ 2% → **T1 gap** (owner รับตามกฎ ไม่ใช้ T3 แบบ v5.2) |
| M2 ข้อมูล | ตลาด/sector รายวัน · liquidity · ตลาด/sector/หุ้นเพื่อนระหว่างวัน | KBANK REJECT ทั้งหมด · ADVANC PARK 4 รายการ → **D0 หุ้นตัวเองเท่านั้น** |
| M3 feature | F1, F2, F3 ทีละตระกูล + FX_ALL (รายงานอย่างเดียว) | KBANK REJECT · ADVANC PARK (F1 ดีขึ้นแค่ 0.44–0.64%) → **F0 7 ตัว** |
| M4 โมเดล | 13 procedure ตั้งค่าเดียวกับ v5.2 (Ridge, DT, ET, RF, XGB, LGBM, CatBoost, ANN1, ANN2, hurdle, flat MLP, GRU, TCN) | **ไม่มี finalist** |

## 7. Metric

pooled row-level price RMSE (บาท) ต่อหุ้น เป็นหลัก · MAE เป็นประตู · ห้ามเทียบตัวเลขกับ v5.2 เพราะคนละเป้าหมาย

## 8. ผลลัพธ์

![v5.3 main figure](figures/v5_3_main.png)

*ภาพ 1 — RMSE ของ 13 โมเดลเทียบ B0 บน 740 วัน OOF ต่อหุ้น (เขียว = ดีกว่า B0) · แถบที่ยาวเกินสเกลแสดงตัวเลขกำกับ
→ KBANK แพ้ทุกตัว · ADVANC ชนะแค่ Ridge/ExtraTrees และชนะไม่สม่ำเสมอข้าม fold*

| โมเดล | KBANK RMSE | ชนะ fold | ADVANC RMSE | ชนะ fold |
|---|---:|---:|---:|---:|
| B0 | 1.7515 | — | 3.1674 | — |
| A01 Ridge | 1.7746 | 0 | **3.1536** | 2 |
| A03 ExtraTrees | 1.7810 | 0 | 3.1547 | 2 |
| A07 CatBoost | 1.7866 | 1 | 3.1818 | 1 |
| A08 ANN1 | 1.8414 | 0 | 3.2459 | 1 |
| A10 Hurdle | 1.8635 | 0 | 3.2465 | 1 |
| B02 GRU | 2.1705 | 0 | 4.3606 | 0 |
| B03 TCN | 2.8041 | 0 | 4.5070 | 0 |

(ตารางเต็ม 13 ตัวใน [08_M4_REPORT.md](../../versions5_3/08_M4_REPORT.md))

→ **สิ่งนี้หมายความว่า** ข้อได้เปรียบเล็ก ๆ ของ v5.2 ไม่ข้ามคืน — การขยับข้ามคืนใหญ่กว่า same-day มาก (B0 RMSE 1.75 บาท เทียบ 0.49 บาทของ same-day KBANK) และ feature ราคาวันนี้อธิบายได้น้อย

## 9. Ablation

M2 และ M3 คือ ablation (เพิ่มทีละแหล่งข้อมูล/ตระกูล feature บน parent เดียวกัน):

| หุ้น | ที่เพิ่ม | Ridge | ExtraTrees | ผล |
|---|---|---:|---:|---|
| KBANK | parent F0 | 1.7746 | 1.7807 | — |
| KBANK | ตลาดระหว่างวัน (E02) | 1.7544 | 1.7746 | REJECT |
| KBANK | F3 activity | 1.7773 | 1.7759 | REJECT |
| ADVANC | parent F0 | 3.1536 | 3.1539 | — |
| ADVANC | F1 momentum | 3.1398 | 3.1338 | PARK |
| ADVANC | liquidity (D3) | 3.1530 | 3.1540 | PARK |

ไม่มีอะไรดีขึ้นถึง 2% ในทั้งสอง anchor

## 10. Error analysis

ไม่ได้ทำแยก (ไม่มี finalist) · ข้อสังเกตจาก v6 ซึ่งใช้แถวเดียวกัน: เป้าหมายข้ามคืนเป็น 0 tick เพียง 12.4% (KBANK) / 14.5% (ADVANC) และ \|k\| ≤ 2 tick แค่ 56% / 64% — **ไม่ใช่** ปัญหา ±1 tick แบบ same-day

## 11. Explainability

ไม่เกี่ยว — ไม่มีโมเดลที่ถูกเลือก

## 12. ข้อจำกัด

1. final window ถูกเปิดแล้วโดย v5.2 — ถ้าจะทดสอบต้องเรียกว่า reuse
2. ตะกร้าตลาดเป็นหุ้น 11 ตัวน้ำหนักเท่า ไม่ใช่ดัชนี SET · ADVANC ไม่มีหุ้นเพื่อนกลุ่มเดียวกัน (DATA_UNAVAILABLE ≠ พิสูจน์ว่าไม่มีประโยชน์)
3. ไม่ได้ทำ M5 (shrinkage) ซึ่งเป็นสิ่งที่ทำให้ v5.2 ผ่าน — ต้องอนุมัติข้อยกเว้นแยกก่อน fit แรก
4. ไม่มี CI ใน M4 (เกณฑ์ใช้ fold wins)

## 13. ข้อสรุปและงานต่อ

**คำตอบ**: กระบวนการของ v5.2 ไม่ได้ทำนายราคาปิดวันถัดไปได้ดีกว่า B0 — ผลนี้รับเป็น terminal decision ไม่ใช่ technical failure และไม่ผ่อนเกณฑ์

งานต่อ: อาจารย์กำหนดวิธีใหม่ให้ v6 — **แปลงข้อมูลระหว่างวันเป็น spectrogram แล้วใช้ CNN** บนแถวและ fold ชุดเดียวกันนี้ → [report_v6.md](report_v6.md)

## 14. Reproducibility

```bash
.venv/bin/python -m src.task3.versions5_3.pipeline.m2 --config src/task3/versions5_3/configs/phase2_v53.yaml --run-id <new-run-id>
.venv/bin/python -m src.task3.versions5_3.pipeline.m3 --config src/task3/versions5_3/configs/phase3_v53.yaml --run-id <new-run-id>
.venv/bin/python -m src.task3.versions5_3.pipeline.m4 --config src/task3/versions5_3/configs/phase4_v53.yaml --run-id <new-run-id>
```

| ขั้น | run หลัก / replay | ผลการทำซ้ำ |
|---|---|---|
| M0 | `v53-m0-20260917-f` / `-e` | 29,600 prediction ตรงกัน |
| M1 | `v53-m1-20260917-d` / `-c` | ต่างสูงสุด 0.0 |
| M2 | `v53-m2-20260926-d` / `-c` | byte-identical |
| M3 | `v53-m3-20260926-a` / `-b` | byte-identical |
| M4 | `v53-m4-20260927-c` / `-d` | byte-identical · 144 fit ต่อรอบ |

pair digest `03118e8c…` · registry ที่ freeze อยู่ใน `versions5_3/registries/`

---

## Checklist ตามคู่มือ

| ข้อ | สถานะ |
|---|---|
| ย่อหน้าแรกบอกผล + baseline | ✅ |
| purge label ที่ข้ามขอบ fold | ✅ 1 วัน |
| trivial + simple baseline | ✅ |
| ablation | ✅ M2/M3 |
| CI / statistical test | ❌ ใช้ fold wins แทน |
| error analysis | ❌ ไม่มี finalist |
| reproducibility | ✅ |
