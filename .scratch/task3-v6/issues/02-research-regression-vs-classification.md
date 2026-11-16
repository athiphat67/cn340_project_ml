# 02: D1a — ทายราคาวันถัดไปแบบ regression หรือ classification ช่องราคา

**Type:** research
**Status:** resolved
**Owner:** big
**Date:** 2026-10-17
**Blocked by:** None

## ที่มา

ราคาหุ้นไทยขยับเป็นช่อง (tick) จึงมองเป้าหมายเป็นคลาส −K…+K ticks ได้
แต่บน development ราคาปิดวันถัดไปกระจายกว้าง: ไม่ขยับ 12–15%, ±2 ช่อง 56–64%, ช่วง ±25 ช่อง
(ตารางเต็มใน [01_RESEARCH_PLAN.md §4](../../../src/task3/versions6/01_RESEARCH_PLAN.md#4-output-d1-d1a))
ticket นี้หาหลักฐานก่อนล็อก D1a

## คำถามที่ต้องตอบ

| Q | คำถาม |
|---|---|
| Q8 | ถ้าวัดด้วย RMSE ราคา classification + ค่าคาดหวัง `E[k]` ดีกว่า regression ตรง ๆ ไหม และในเงื่อนไขไหน (ข้อมูลน้อย, หางยาว, noise สูง) |
| Q9 | จะบอกโมเดลว่าคลาสมีลำดับได้อย่างไร (ordinal loss, ordered probit, soft label แบบ Gaussian รอบคลาสจริง) |
| Q10 | ควรตั้งคลาสเป็นจำนวน tick หรือเป็นช่วงบาท/ช่วง % เมื่อขนาด tick เปลี่ยน (ADVANC 0.50 → 1.00) และหางยาว ควรรวมเป็นคลาส ≤−K / ≥+K ที่ K เท่าไร |
| Q11 | งานด้านการเงินที่มองราคาเป็นช่อง วัดผลอย่างไร และชนะ baseline แบบไหน |

## Reading list

- [x] **P10** (อ่านแล้ว 2026-10-17 · NBER w3888) Hausman, Lo & MacKinlay — *An ordered probit analysis of transaction stock prices*, Journal of Financial Economics (1992) — แบบจำลองคลาสสิกที่มองการเปลี่ยนราคาเป็นช่องที่มีลำดับ (Q9, Q11)
- [x] **P11** (อ่านแล้ว 2026-10-17 · arXiv 1806.04613) Imani & White — *Improving Regression Performance with Distributional Losses*, ICML (2018) — ทำ regression ผ่าน classification บน histogram + soft label (HL-Gauss) แล้วใช้ค่าคาดหวัง (Q8, Q9)
- [x] **P12** (อ่านแล้ว §1–5 · 2026-10-17 · arXiv 2403.03950) Farebrother et al. — *Stop Regressing: Training Value Functions via Classification for Scalable Deep RL*, ICML (2024) — หลักฐานล่าสุดว่าทำไม classification + ค่าคาดหวังบางครั้งชนะ MSE loss (Q8) อ่านแค่ §1–3
- [ ] ~~**P13**~~ (ข้าม — HL-Gauss จัดการลำดับของคลาสผ่าน soft label แล้ว และเราไม่ได้ใช้ classification เป็นหลัก) Cao, Mirjalili & Raschka — *Rank consistent ordinal regression for neural networks* (CORAL), Pattern Recognition Letters (2020) — วิธีทำ ordinal output ใน neural network (Q9)

**จาก Google Scholar (ordinal / distributional) — คัดแล้ว ยังไม่อ่าน**

- [ ] **P27** Orozco, Abbati & Roberts — *MOrdReD: Memory-based ordinal regression deep neural networks for time series forecasting* (arXiv 1803.09704, 2018) — แบ่งค่าเป็นช่วงแล้วทำ ordinal classification สำหรับ forecasting ตรง ๆ (Q8, Q9)
- [ ] **P28** Dai, An & Long — *Price change prediction of ultra high frequency financial data based on temporal convolutional network*, Procedia CS (2022, อ่านฟรี) — ทาย**การกระจายของการเปลี่ยนราคาแบบเป็นช่อง** ด้วย conv เทียบ GARCH/LSTM (Q10, Q11)
- [ ] **P29** Barunik & Hanus — *Learning probability distributions in macroeconomics and finance* (arXiv 2204.06848, 2022) — network หลาย output ทายการกระจายของ return หุ้นทั้งหมด (H6)
- ถ้าเหลือเวลา: Cheng, Wang & Pollastri (2008) NNRank (ordinal regression NN พื้นฐาน, cited 360) · da Costa et al. (2008) unimodal model (บังคับให้การกระจายของคลาสมียอดเดียว ใกล้กับ HL-Gauss) · Michańków (2025) 1D CNN ทายพารามิเตอร์การกระจายของ return (ทางเลือกของ R4)
- ข้าม: ORGAN-FVT (GAN), Fin-GAN, งาน VaR/quantile, electricity, portfolio
- หมายเหตุ: คำค้น `"regression as classification" "histogram loss"` ใช้ใน Scholar Labs ไม่ได้ ต้องค้นใน Google Scholar ปกติ — แต่ P11/P12 ตอบเรื่องนี้แล้ว ไม่ต้องค้นต่อ

## บันทึก

| Paper | Q8 classification vs regression | Q9 จัดการลำดับ | Q10 นิยามคลาส | Q11 การวัดผล | ใช้กับเราได้ไหม |
|---|---|---|---|---|---|
| P10 | ไม่ได้วัด MSE ของการทาย เทียบ**การกระจาย**: OLS + ปัดเศษให้การกระจายรูปเดียว (ระฆัง) ส่วน ordered probit จับรูปแปลก ๆ ได้ เช่น −1 tick เกิดน้อยกว่า −2 · บอกเองว่าข้อมูลที่หยาบ (ไม่ใช่ราย trade) ใช้แบบต่อเนื่องประมาณได้ | latent ต่อเนื่อง `Z* = Xβ + ε` + เส้นแบ่ง (threshold) ที่ประมาณจากข้อมูล + ความแปรปรวนขึ้นกับตัวแปร | หน่วย tick · 9 คลาส: ≤−4, −3…+3, ≥+4 · เตือนว่าคลาสมากไป คลาสสุดขอบจะไม่มีข้อมูลพอประมาณ | likelihood, ความน่าจะเป็นแบบมีเงื่อนไข, price impact · **ไม่มี** out-of-sample เทียบ naive | แนวคิดใช้ได้ แต่บริบทต่างมาก: ราย trade ระหว่างวัน (ทิ้งการเปลี่ยนข้ามคืน), tick ใหญ่ 1/8 ดอลลาร์, ข้อมูลหลักหมื่น–แสน trade ต่อหุ้น |
| P11 | **HL-Gaussian** (classification บน histogram + soft label แบบ Gaussian + ทายด้วยค่าคาดหวัง) ชนะ MSE ชัดใน 2/3 ชุดข้อมูล (CT: RMSE 0.200 vs 0.295), ชุดที่ 3 ใกล้เคียง · **HL-OneBin (one-hot = classification ธรรมดา) แย่กว่า MSE มาก** (CT: 0.633) | soft label แบบ Gaussian กระจายน้ำหนักไปคลาสข้างเคียง · σ ≈ ความกว้าง bin | 100 bins บนช่วงที่กำหนด · ผลไม่ค่อยไวต่อจำนวน bin, σ ใหญ่เกินไปจะแย่ลง | RMSE/MAE บน test, 5 รอบ | **ใช้ได้เป็นสูตร** แต่ข้อมูลเป็นชุดใหญ่ (14k–464k) noise ต่ำ ไม่ใช่การเงิน · เหตุผลที่ชนะ: gradient นิ่งกว่า ไม่ใช่ลด overfit |
| P12 | HL-Gauss ชนะ MSE ใน RL หลายงาน (+29% ถึง +115%) · **Two-Hot (ใกล้ hard label) แย่กว่า MSE** · ชนะเพราะ (1) ทนต่อ target ที่ noisy กว่า (2) ทนการเปลี่ยนของ target ระหว่างเทรน — ถ้าไม่มีข้อ 2 (SARSA) ความได้เปรียบหายเกือบหมด | HL-Gauss: σ/ความกว้าง bin = 0.75 (กระจาย ~6 bins) · σ ที่ดีที่สุดไม่ขึ้นกับจำนวน bin → ได้ประโยชน์จากลำดับจริง | 21–201 bins · ค่า σ สำคัญกว่าจำนวน bin | คะแนนงาน RL ไม่ใช่ RMSE | ชี้ว่า**ถ้าจะทำ classification ต้องใช้ soft label + ค่าคาดหวัง** · ข้อได้เปรียบเรื่องทน noise อาจใช้กับหุ้น แต่ข้อเรื่อง target เปลี่ยนระหว่างเทรนไม่เกิดกับเรา · ทั้งหมดเป็นข้อมูล/โมเดลใหญ่ |
| P13 | | | | | |

### ข้อมูลประกอบ: ขอบเขต bin (development, วัด 2026-10-17)

99% ของวันอยู่ใน: KBANK −10.8…+11 ticks (log return −4.1%…+3.8%) · ADVANC −8…+10 ticks (−3.1%…+3.7%)
→ ถ้าทำ classification ใช้ช่วง ±12 ticks หรือ ±5% ก็ครอบคลุม ~99.5% โดยไม่ต้องรวมหางหยาบ ๆ ที่ ±4 แบบ P10

### คำตอบ Q8–Q11

- **Q8:** หลักฐานบอกว่า **classification แบบ one-hot ธรรมดา (เลือก tick เดียวเป็นคำตอบที่ถูก) แย่กว่า regression** (P11 HL-OneBin, P12 Two-Hot)
  แบบที่มีหลักฐานว่าชนะคือ **soft label แบบ Gaussian + ทายด้วยค่าคาดหวัง (HL-Gauss)** แต่ทุกหลักฐานมาจากข้อมูลใหญ่ที่ไม่ใช่การเงิน
  ข้อได้เปรียบเรื่องทน target noisy (P12) น่าจะใช้กับหุ้นได้ ส่วนเรื่อง target เปลี่ยนระหว่างเทรนไม่เกิดกับเรา ยังไม่มีหลักฐานกับข้อมูลน้อย ~1,100 แถว
- **Q9:** สองทาง: ordered probit / latent + threshold (P10) หรือ soft label แบบ Gaussian รอบค่าจริง (P11, P12; σ/bin ≈ 0.75) · CORAL (P13) ยังไม่ได้อ่าน
- **Q10:** ใช้ช่วง ±12 ticks หรือ ±5% log return ครอบคลุม ~99.5% · ถ้ากำหนด bin บน log return จะเลี่ยงปัญหา tick ของ ADVANC เปลี่ยนจาก 0.50 → 1.00 ได้ทั้งหมด
  P10 ชี้ว่าข้อมูลที่หยาบกว่าราย trade (อย่างรายวันของเรา) ประมาณด้วยแบบต่อเนื่องได้ ความเป็นช่องสำคัญน้อยลง
- **Q11:** ไม่มีงานไหนใน P10–P12 วัด RMSE ราคาเทียบ "ราคาไม่เปลี่ยน" — เราต้องกำหนดเองใน protocol
- **ข้อเสนอ D1a:** regression (R2, log return, MSE) เป็นหลัก + **H6: CNN ตัวเดียวกัน เปลี่ยนส่วนท้ายเป็น HL-Gauss** (bin บน log return ±5%, σ/bin = 0.75, ทายด้วยค่าคาดหวัง) · ไม่ทำ one-hot tick classes
  ผลพลอยได้ของ H6: ได้การกระจายทั้งหมด → P(ขึ้น/ลง/เท่าเดิม) และช่วงราคา (แทน R4) โดยไม่ต้องสร้างโมเดลแยก

## Definition of done

- [x] ตอบ Q8–Q11 ข้อละ 1–3 บรรทัด พร้อมอ้าง paper
- [x] เสนอ D1a: output หลัก + ว่าจะมี H6 (สลับส่วนท้ายของ CNN เป็น classification) หรือไม่
- [x] ถ้าเลือก classification: ระบุ K, นิยามคลาส, loss และวิธีแปลงกลับเป็นราคา (ใน H6 ข้างล่าง)

## Answer

**D1a `LOCKED` 2026-10-17** (owner อนุมัติ) — สเปกเต็มอยู่ใน [01_RESEARCH_PLAN.md §4](../../../src/task3/versions6/01_RESEARCH_PLAN.md#4-output-d1-d1a)

- **หลัก:** regression ทาย log return `y = log(C_n(t) / L_t)` · loss MSE · ราคา `p = L_t · exp(ŷ)`
- **H6:** CNN ตัวเดียวกัน เปลี่ยนแค่ส่วนท้ายเป็น HL-Gauss (100 bin บน log return −5%…+5%, σ = 0.75 × ความกว้าง bin, ทายด้วยค่าคาดหวัง)
- **ไม่ทำ:** ทายราคาตรง (R0), classification แบบ one-hot ตาม tick (R3), โมเดล quantile แยก (R4 — ได้ช่วงราคาจาก H6 แทน)
- เหตุผล: P11/P12 one-hot แพ้ MSE แต่ HL-Gauss ชนะ · P6/P18 ใช้ regression กับ spectrogram CNN · P10 ข้อมูลหยาบระดับวันประมาณด้วยแบบต่อเนื่องได้ · bin บน log return เลี่ยงปัญหา tick ADVANC เปลี่ยนจาก 0.50 → 1.00

## Comments
