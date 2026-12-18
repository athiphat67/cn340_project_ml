# 01: Research reading day — spectrogram CNN สำหรับราคาปิดวันถัดไป

**Type:** research
**Status:** resolved
**Owner:** big
**Date:** 2026-10-17 (ทั้งวัน · อ่านอย่างเดียว ไม่เขียนโค้ด)
**Blocked by:** None

## เป้าหมาย

อ่าน paper ให้พอตอบ decision ที่ค้างใน [decision register](../../../src/task3/versions6/README.md#decision-register)
ไม่ต้องหาช่องว่างระดับโลก ถ้า paper ไหนไม่ช่วยตอบคำถามข้างล่าง ให้หยุดอ่านแล้วข้ามไป

## คำถามที่ต้องตอบ (อ่านทุก paper ด้วยคำถามชุดนี้)

| Q | คำถาม | ตอบ decision |
|---|---|---|
| Q1 | CNN ทายค่าอะไร (ราคา / % / คลาส / quantile) และแปลงกลับเป็นราคาอย่างไร | D1a |
| Q2 | สร้างภาพจากสัญญาณอะไร (return, volume, range) ภาพยาวกี่วัน | D2, D3 |
| Q3 | ใช้ STFT หรือ CWT, ขนาด window/scale, จัดการขอบภาพและช่องว่างในข้อมูลอย่างไร | D4 |
| Q4 | CNN ขนาดเท่าไร ใช้ augmentation หรือรวมหลายหุ้นไหม ข้อมูลกี่ภาพ | D5, D9 |
| Q5 | เทียบกับ baseline อะไร (มี "ราคาไม่เปลี่ยน" ไหม) ใช้ metric อะไร | D6, D7 |
| Q6 | แบ่ง train/test ตามเวลาไหม walk-forward ไหม | D8 |
| Q7 | **มี leakage ไหม** เช่น แปลง/denoise ทั้ง series ก่อนแบ่ง, normalize ด้วยข้อมูลทั้งชุด, สุ่มแบ่ง | ความน่าเชื่อถือ |

## วิธีอ่าน (~30–45 นาที/เรื่อง)

1. Abstract → รูป/ตาราง method → ตารางผล → ส่วน data/split
2. กรอกแถวในตาราง "บันทึก" ข้างล่าง ช่องไหนไม่มีให้ใส่ `—`
3. ผลดีผิดปกติ (เช่น ชนะ naive มาก ๆ หรือ accuracy > 60% เรื่องทิศทาง) → ดู Q7 ก่อนเชื่อ

## Reading list (เรียงตามลำดับที่แนะนำ)

**ต้องอ่าน (core)**

- [x] **P1** (สรุปแล้ว 2026-10-17 · PDF: `~/Downloads/Xiu-Re-Imagining-Price-Trends.pdf`) Jiang, Kelly & Xiu — *(Re-)Imag(in)ing Price Trends*, Journal of Finance (2023) — CNN บนภาพราคา วิธีวัดผลที่เข้มงวดที่สุดในกลุ่มนี้
- [x] **P6** (อ่านแล้ว 2026-10-17 · Jia, Gao & Deng, J. Phys.: Conf. Ser. 2224 012017, 2022) *Stock Market Prediction Based on Time-frequency Analysis and Convolutional Neural Network* — STFT/time-frequency + CNN ตรงโจทย์ที่สุด · [ResearchGate](https://www.researchgate.net/publication/360106977_Stock_Market_Prediction_Based_on_Time-frequency_Analysis_and_Convolutional_Neural_Network)
- [x] **P7** (อ่านแล้ว 2026-10-17 · Du, Fernandez-Reyes & Barucca, UCL) *Image Processing Tools for Financial Time Series Classification* — CWT scalogram ของ log return + CNN · [arXiv 2008.06042](https://arxiv.org/abs/2008.06042) · ตรวจ Q7 เพราะมี denoising
- [ ] ~~**P2**~~ (ข้าม — ภาพจาก indicator ไม่ใช่ spectrogram และ P1/P23 พบว่า indicator จากราคาเดียวกันไม่ช่วย CNN) Sezer & Ozbayoglu — time series → image + CNN for trading, Applied Soft Computing (2018)
- [x] **P8** (อ่านแล้ว 2026-10-17) Kim & Kim — feature fusion LSTM-CNN with different representations, PLOS ONE (2019) · [PMC6377125](https://pmc.ncbi.nlm.nih.gov/articles/PMC6377125/) — hybrid ภาพ + ตัวเลข (ตรง H5)

**อ่านเพิ่ม (ส่งมาเอง)**

- [x] **P14** Komori — *CNN for stock price prediction using transfer learning* (SSRN 3756702) — อ่านแล้ว · หลักฐานอ่อน
- [x] **P15** Jain et al. — *CNN Trading System: AI-Powered Market Analysis Platform* (IJARSCT 2025) — อ่านแล้ว · ไม่มีผล
- [x] **P16** Zhang Wei — *Neural Network-Based Algorithmic Trading Systems* (arXiv 2508.02356) — อ่านแล้ว · หลักฐานอ่อน

**จาก Google Scholar `"scalogram" CNN stock return prediction` (คัดแล้ว ยังไม่อ่าน)**

- [x] **P18** (อ่านแล้ว 2026-10-17 · ICDM 2018, doi 10.1109/ICDM.2018.00201) Zhao, Shen, Zhu & Yao — *Forecasting wavelet transformed time series with attentive neural networks*, IEEE (2018) · cited 77 — scalogram → CNN 2D ทาย**ค่าตัวเลข** มีข้อมูลหุ้น · ตรวจว่า baseline มี naive ไหม (D1a, D4)
- [ ] **P19** Wooh & Cho — *Integrating vision transformer and time–frequency analysis for stock volatility prediction*, Mathematics (2025, open access) — CWT scalogram, เทียบ CNN vs ViT · ทาย**ความผันผวน** ไม่ใช่ราคา · อ่านส่วนวิธีสร้างภาพ (D4, D9)
- [ ] **P20** Tian, Xu & Yang — *Stock Forecasting Based on Informational Complexity Representation*, Entropy (2026, open access) — CWT image + CNN ทายราคา · ตรวจ baseline/split
- [ ] **P21** Zou et al. — *FT-iTransformer*, Technologies (2026, open access) — STFT + **CNN 1D** · ไอเดียสำหรับทางเลือก CNN 1D (D9)
- ข้าม: Hiruta & Senoguchi 2025 (Haar DWT รายวัน ไม่ใช่ spectrogram), Sun et al. 2025 และ Singh & Raman 2026 (frequency attention/FFT ไม่ใช่ภาพ + CNN), He et al. 2021 WTNN (อ่านถ้าเหลือเวลา)

**จาก Google Scholar รอบ 2 (time-frequency / spectrogram / imaging time series) — คัดแล้ว ยังไม่อ่าน**

- [x] **P22** (อ่านแล้ว 2026-10-17 · arXiv 2403.11047) Zeng, Kaur, Siddagangappa, Balch et al. — *From pixels to predictions: Spectrogram and vision transformer for better time series forecasting*, ICAIF (2023, มีฉบับ arXiv) · cited 38 — **spectrogram + ข้อมูลตัวเลข** ทายค่าตัวเลข มีข้อมูลหุ้น · ตรง H5, D4, D9 (ViT vs CNN)
- [x] **P23** (อ่านแล้ว 2026-10-17 · doi 10.1155/2019/4324878) Sim, Kim & Ahn — *Is deep learning for image recognition applicable to stock market prediction?*, Complexity (2019, อ่านฟรี) · cited 162 — ชื่อเรื่องคือคำถามของเรา · ตรวจ baseline
- [x] **P24** (อ่านแล้ว §2, §3.2, §3.4 · 2026-10-17 · doi 10.3390/math13030347) Zhang & Hua — *Major issues in high-frequency financial data analysis: A survey of solutions*, Mathematics (2025, อ่านฟรี) · cited 57 — อ่านเฉพาะส่วน intraday seasonality / noise / wavelet (D2, D3)
- P8 Kim & Kim (2019) ในรายการ core อยู่แล้ว — ผลค้นยืนยันว่าถูกอ้างอิง 502 ครั้ง (H5)
- ถ้าเหลือเวลา: Chen, Jing & Li (2026) CSI 300 ทาย**วันถัดไป**ด้วย wavelet + Fourier + conv · Park, Chung & Hong (2026, AAAI-SS) Morlet spectrogram + ตัวแปรภายนอก · Sami et al. (2026, F1000) ข้อมูลนาที ตลาดพัฒนาแล้ว vs กำลังพัฒนา (ตรวจ denoise รั่ว) · Potopa (2026) ภาพ GASF ระหว่างวัน + walk-forward + ค่าธรรมเนียม · Chen, Wang & Wang (2024) DFT-Triangle + CNN ชั้นเดียว
- ข้าม: DB-STAN, CV-CRNN, MSTFNet, MAWT, AWDL-Net, DWT-CNN-TRANS, CWTLNet (ไม่ใช่ภาพ + CNN หรือเป็น crypto/HFT) · WALDATA (anomaly detection) · QGAF, TI-CNN, Tatane, Chen 2016, Sezer 2019 (indicator/GAF, หลักฐานอ่อน) · Kong 2025 survey (กว้างเกิน)

**จาก Google Scholar รอบ 3 (intraday periodicity / cone of influence) — คัดแล้ว ยังไม่อ่าน**

- [x] **P25** (อ่านแล้ว 2026-10-17 · doi 10.3390/brainsci13010021) Chen, Gupta & Gupta — *Exploiting the cone of influence for improving the performance of wavelet transform-based models for ERP/EEG classification*, Brain Sciences (2022, อ่านฟรี) — ตัดหรือใส่ศูนย์บริเวณนอก COI แล้ว CNN ดีขึ้น · ตอบตรงปัญหาขอบขวาของภาพ (D4)
- [x] **P26** (อ่านได้แค่ abstract — Springer ไม่ฟรี · แทนด้วยการวัดข้อมูลเราเอง ดูด้านล่าง) So & Xu — *Forecasting intraday volatility and value-at-risk with high-frequency data*, Asia-Pacific Financial Markets (2013) — ตลาดเอเชียที่มีพักเที่ยงเห็นความผันผวนรูป **W** ไม่ใช่ U · SET มีพักเที่ยง → น่าจะเป็น W เหมือนกัน (D2, D3)
- ถ้าเหลือเวลา: Andersen, Thyrsgaard & Todorov (2019, JASA) รูปแบบความผันผวนระหว่างวันเปลี่ยนตามระดับความผันผวน (วันผันผวนสูง ช่วงก่อนปิดตลาดมีสัดส่วนมากขึ้น) → deseasonalize ด้วยรูปแบบคงที่ตัดข้อมูลส่วนนี้ทิ้ง · Andersen, Su, Todorov et al. (2024, JASA) วิธีประมาณรูปแบบเฉลี่ยตามช่วงเวลาของวัน · Wu, Zhang & Dai (2026, Management Science) *Spectral volume models* วิเคราะห์ความถี่ของ volume ระหว่างวัน (H2)
- P17 Torrence & Compo ยืนยันแล้วว่าเป็นงานอ้างอิงหลักของ COI (ถูกอ้างอิง >21,000 ครั้ง)

**อ่านถ้ามีเวลา**

- [ ] **P4** Park et al. — *SpecAugment* (2019) — augmentation บน spectrogram ตอนข้อมูลน้อย (อ่านแค่ §2)
- [ ] **P3** Wang & Oates — imaging time series GAF/MTF (2015) — ทางเลือกการแปลงภาพอื่น
- [ ] **P9** Gil et al. — *An Evaluation of Deep Learning Models for Stock Market Trend Prediction* · [arXiv 2408.12408](https://arxiv.org/abs/2408.12408) — ใช้ฝึก Q7: wavelet denoising + ผลดีมาก
- [ ] **P5** Corsi — HAR-RV (2009) — เฉพาะถ้าจะเลือก D1a = R4 (ราคา + ช่วง)

## ตารางเวลาแนะนำ

| ช่วง | งาน |
|---|---|
| เช้า | P1, P6, P7 |
| บ่าย | P2, P8, แล้ว P4/P3/P9 ตามเวลา |
| ชั่วโมงสุดท้าย | เขียน "สรุปท้ายวัน" ข้างล่าง |

## บันทึก

| Paper | Q1 output | Q2 สัญญาณ/ความยาว | Q3 transform | Q4 CNN/ข้อมูล | Q5 baseline/metric | Q6 split | Q7 leakage? | ใช้กับเราได้ไหม |
|---|---|---|---|---|---|---|---|---|
| P1 | จำแนก **ขึ้น/ลง** (prob. ผลตอบแทน > 0) ใน 5/20/60 วัน · cross-entropy · **ไม่ใช่ราคา** | ภาพกราฟ OHLC ขาวดำ + เส้น MA + แท่ง volume · รายวัน 5/20/60 วัน | **ไม่ใช้ spectrogram** วาดเป็นกราฟ แต่ละภาพ scale ให้ max–min เต็มความสูง | 2–4 blocks (conv 5×3 → BN → LeakyReLU → maxpool 2×1), 64→512 filters, FC + dropout 0.5, Adam 1e-5, batch 128, early stop, เฉลี่ย 5 รอบเทรน · 155k–2.95M params · หุ้นสหรัฐทั้งตลาด (หลายพันตัว) | เทียบ momentum/reversal, กฎ technical 7,846 แบบ, HOG/HAAR · accuracy (~52.5–53.6%), correlation, Sharpe ของพอร์ต · **ไม่มี "ราคาไม่เปลี่ยน"** | train+val 1993–2000 (**สุ่ม** 70/30), test 2001–2019 ตามเวลา ไม่ retrain | test สะอาด (ตามเวลา, โมเดลแช่แข็ง, normalize ด้วยสถิติ train) · val สุ่มแบ่งทั้งที่ภาพซ้อนกัน → val ดูดีเกินจริง กระทบแค่ early stopping | **ได้บางส่วน** เป็นพื้นหลัง/แม่แบบ ไม่ใช่วิธีเดียวกัน — ดูข้อสรุป P1 ด้านล่าง |
| P6 | **regression** ทายการเปลี่ยนราคา `x(t+K) − x(t)` ของดัชนี K = 1 วัน (240 นาที) และ 2 วัน | **ราคาดิบ** 1 นาที ดัชนี Shanghai Composite 2000–2019 · window 2,400 นาที (~10 วันทำการ) | **STFT** Hann ยาว 1,024 hop 16 → log power → **filter bank สามเหลี่ยม** (แบบ mel: แถบแคบที่ความถี่ต่ำ) → คูณน้ำหนักตามความถี่ | CNN 2D เล็ก: conv 3×5 ×2 ชั้น (32 maps), maxpool 3×7, FC 16, output 1 · LeakyReLU | **MAE อย่างเดียว เทียบแค่ระหว่างรุ่นของตัวเอง** (10.59 → 9.87 จุด, −6.8%) · **ไม่มี "ราคาไม่เปลี่ยน"** · รันครั้งเดียว ไม่มี seed หรือช่วงความเชื่อมั่น | บอกแค่ "แบ่ง train/val/test" **ไม่บอกว่าตามเวลา** · window เลื่อนทีละนาที → ตัวอย่างข้างเคียงแทบซ้ำกัน ถ้าสุ่มแบ่งจะรั่วหนัก | ออกแบบ filter bank/น้ำหนักจากผล validation แล้ว**ไม่ระบุว่าตาราง 1 วัดบน val หรือ test** · ช่วงต่างของ MAE ใน Fig. 5 (10.3–10.7) อาจเล็กกว่า noise ระหว่างรอบที่ไม่ได้รายงาน | **สูตรตั้งต้นที่ตรงโจทย์ที่สุดจนถึงตอนนี้**: STFT + filter bank + CNN เล็ก + regression · ใช้การทดลอง "ตัดทีละแถบความถี่" เป็น ablation · **ไม่ใช้ตัวเลขเป็นหลักฐาน** |
| P7 | **2 คลาส** ขึ้น/ลง · label = ราคาปิด (นาที 390) > **ค่าเฉลี่ย**ราคานาที 1–360 หรือไม่ (ทายภายในวันเดียวกัน) | **log return** 1 นาทีของดัชนี S&P 500 หลัง denoise · input นาที 1–360 ของวัน · 5 channel: close, EMA, RSI, MA60, CORREL (เลือกด้วย MIC) | **DWT** (db4, 5 ระดับ, soft threshold rigrsure) เพื่อ denoise → **CWT Morlet** → scalogram + **cone of influence (COI)** ระบุบริเวณขอบภาพที่เชื่อไม่ได้ | CNN ตื้นและลึก (ไม่บอกขนาด) · train ~10 ปี | accuracy, F1 เทียบ**สุ่มเดา** (46.3%) เท่านั้น · CNN: denoise 57.7%, ไม่ denoise 50.8% | **ตามเวลา**: 10 ปี train, 1 ปีสุดท้าย test (259 วัน) | **(1) ไม่เทียบ "ทายขึ้นตลอด"**: test มีวันขึ้น 147/259 = **56.8%** ≈ CNN 57.7% (ต่างกัน ~2.5 วัน) · **(2) label เทียบกับค่าเฉลี่ย** ไม่ใช่ราคาล่าสุด → วันที่ราคาไต่ขึ้นทั้งวัน ราคาปิดมักอยู่เหนือค่าเฉลี่ยอยู่แล้ว ทายได้โดยไม่ต้องมี skill · (3) รูป scalogram มีแกนเวลาถึง ~390 นาที ไม่แน่ชัดว่าภาพ input ตัดที่ 360 จริง · (4) ไม่ระบุว่า MIC เลือก feature บนข้อมูลชุดไหน | **ใช้แนวคิด CWT + COI** กับปัญหาขอบภาพ (D4) และภาพหลาย channel (H2) · **ไม่ใช้ตัวเลขเป็นหลักฐาน** · เป็นตัวอย่างของ label ที่สร้าง skill ปลอม |
| P2 | | | | | | | | |
| P8 | **regression** ทาย log return 5 นาทีข้างหน้า · loss RMSE (รวม 3 สาขาแบบ joint training) | SPY ETF **1 นาที** ต.ค. 2016 – ต.ค. 2017 · window 30 นาที เลื่อนทีละ 1 นาที · ภาพกราฟ 112×112 (แท่งเทียน / เส้น / แท่ง volume / รวมกัน) + log return ของราคาและ volume (29×2) | **ไม่ใช้ spectrogram** (ภาพกราฟ) | CNN แบบ ResNet ย่อ (4 conv + 3 FC, dropout 0.5) + LSTM 2 ชั้น · รวมที่ FC (สัดส่วน LSTM 0.6 : CNN 0.4) | RMSE/RMAE/MAPE · **มี naive**: naive 0.1111 · **CNN ภาพอย่างเดียว 0.1258 (แพ้ naive)** · LSTM อย่างเดียว 0.1198 (แพ้ naive) · รวมกัน 0.0980 (ชนะ 11.8%) | **ตามเวลา**: train 68,800 / val 10,000 / test 19,474 จุด | เลือกชนิดภาพและสัดส่วนการรวม**จากตาราง out-of-sample** (Table 2–4) แล้วใช้กับ Table 5 → เลือกด้วย test · ชนะ naive 11.8% RMSE บน return 5 นาทีของ SPY ≈ R² 22% **ดีเกินจริง** และขัดกับ Fig 15 ที่เส้นทายดูตาม naive แบบเลื่อนเวลา · รันครั้งเดียว ไม่มี seed | **หลักฐานซ้ำครั้งที่ 2: ภาพอย่างเดียวแพ้ naive** · ไอเดีย H5: รวม CNN + โมเดลตัวเลข · ตัวเลข "ชนะ 11.8%" ใช้ไม่ได้ |
| P14 Komori (SSRN 3756702) | 3 คลาส ขึ้น/เท่าเดิม/ลง (เท่าเดิม = ±0.5%) ใน 1/3/5 วัน | ภาพแท่งเทียน + SMA25 ของดัชนี S&P 500 รายวัน · window 30 วัน เลื่อนทีละ 10 (ภาพซ้อนกัน 20 วัน) | **ไม่ใช้ spectrogram** | Inception v3 (ImageNet) แช่แข็ง + FC 1,024 · **38.5M params เทรนบน 791 ภาพ** → train acc 85–90% แต่ val ~35–45% (overfit ชัด) | accuracy เทียบ momentum, contrarian, ทายขึ้นตลอด/เท่าเดิมตลอด/ลงตลอด | 4 ปีสุดท้ายเป็น test (98 ภาพ) ตามเวลา | **รายงานผลด้วย epoch ที่ test acc ดีที่สุด** (เลือกโมเดลด้วย test) · test 98 ภาพ → ความคลาดเคลื่อน ~±5% · **ตารางของตัวเองแสดงว่า 1 วัน 44.9% แพ้ "ทายลงตลอด" 46.9% และ 5 วัน 42.9% แพ้ "ทายขึ้นตลอด" 43.9%** แต่สรุปว่าชนะ | **ไม่ใช้เป็นหลักฐาน** · ใช้เป็นตัวอย่างสิ่งที่ห้ามทำ (D9, Q7) |
| P15 Jain et al. (IJARSCT 2025, Paper22932) | ซื้อ/ถือ/ขาย | indicator 12 ตัว × 15 วัน → ภาพ 12×15 (แบบ Sezer) | **ไม่ใช้ spectrogram** | conv + pool + dense ไม่บอกขนาด | บอกว่าวัด return, Sharpe, drawdown เทียบ buy-and-hold **แต่ไม่มีตัวเลขเลย** | ไม่บอก | ประเมินไม่ได้ ไม่มีผล | **ไม่ใช้** เป็นคำอธิบายระบบ ไม่ใช่งานวิจัย |
| P16 Zhang Wei (arXiv 2508.02356, crypto) | ซื้อ/ถือ/ขาย | OHLCV + indicator หลายสเกล (นาที/ชั่วโมง/วัน) + orderbook + on-chain + sentiment | **ไม่ใช้ spectrogram** | CNN 1D หลายหัว (หัวละสเกลเวลา) + soft attention + dense · ~520k params | profit factor 1.15 เทียบ LSTM/ไม่มี attention · **ไม่มี baseline แบบไม่ทำอะไร ไม่มีสถิติ** | บอกว่า out-of-sample แต่ไม่บอกช่วง/ขนาด | ไม่มีรายละเอียดพอตรวจ · ผู้เขียนคนเดียวจากบริษัท ไม่มีโค้ด/ข้อมูล | **ใช้แค่เป็นไอเดีย**: CNN 1D แยกหัวต่อสเกลเวลา (D9, H3) — ไม่ใช่หลักฐานว่าได้ผล |
| P18 Zhao et al. (ICDM 2018) | **regression** ทายราคาเปิด n วันข้างหน้า (n = 1, 3, 5, 10) · squared loss + L2 + dropout | ราคาเปิด**รายวัน** ของหุ้นสหรัฐ 50 ตัว (2007–2016, 2,518 วัน/ตัว) ปรับเป็นช่วง [0, 1] · window 20 วัน | **CWT Morlet** · จำนวน scale = จำนวนวันใน window → ภาพเล็กมาก **20×20** · scale มากกว่าความยาว window ไม่มีความหมาย (Table IV) | CNN แบบ VGG 2D (ลอง 2/4/6/11 ชั้น — **ลึกขึ้นแย่ลง** เพราะ overfit) + LSTM จับแนวโน้ม + attention + MLP | **มี Naive (ค่าล่าสุด)** + ARIMA, SVR, ANN, LSTM, CNN · MSE · 1 วัน: Naive 5.62, **CNN scalogram อย่างเดียว 5.65 (แพ้ naive)**, โมเดลเต็ม 5.57 (−0.9% MSE ≈ −0.45% RMSE) · 10 วัน: Naive 51.40 → 49.24 (−4.2%) | **ตามเวลา**: train 2007–2014, val 2015, test 2016 | ไม่มี seed/std/ทดสอบนัยสำคัญ (ต่างกัน 0.9% อาจเป็น noise) · **ตัวเลข Table II ของแต่ละ horizon ตรงกับค่าดีที่สุดใน Table III/IV** (เช่น 10 วันใช้ VGG-2 ไม่ใช่ค่า default VGG-4) → ดูเหมือนเลือก config ต่อ horizon จากชุดที่รายงานผล ถ้าเป็น test = รั่ว · ไม่บอกว่าปรับ [0, 1] ด้วยข้อมูลช่วงไหน · MSE เป็นราคาดิบรวม 50 ตัว → หุ้นราคาสูงครอบงำ | **หลักฐานตรงที่สุดที่มี**: งานเดียวที่เทียบ naive และพบว่า **CNN บน scalogram อย่างเดียวแพ้ naive ที่ 1 ขั้น** · ได้กฎออกแบบ: scale ≤ ความยาว window, CNN ตื้นดีกว่าลึก, regression + squared loss · โค้ดเปิดบน GitHub (`zhaoyizhaoyi/icdm_wavelet_attention`) |
| P25 Chen, Gupta & Gupta (Brain Sciences 2022) | **2 คลาส** (EEG/ERP คำพ้องความหมายหรือไม่) | EEG 200 Hz, ช่วง 1 วินาที (200 จุด) · 5 คน × 8 channel | **CWT Morlet** · หา COI ด้วย "valid convolution" (เก็บเฉพาะสัมประสิทธิ์ที่ wavelet อยู่ในสัญญาณทั้งตัว) · เทียบ 3 แบบ: **S** ภาพเต็ม · **Z** ใส่ศูนย์นอก COI · **V** ตัดนอก COI ทิ้ง | SVM, RF, k-NN, MLP, CNN-1 (conv 1D) และ CNN-2 (conv 2D 3 ชั้น 3×3) · ไม่ได้จูน | accuracy เฉลี่ยทุก classifier: S 69.2% → **Z 74.5%** → **V 82.6%** · CNN-2: S 81.2% → Z 92.7% · ใช้แต่ส่วนนอก COI ได้ 52% (≈ สุ่ม) · CNN 2D รับภาพ V ไม่ได้เพราะแต่ละแถวยาวไม่เท่ากัน | 5-fold CV แบบสุ่ม × 50 รอบ (ไม่ใช่อนุกรมเวลาต่อเนื่อง จึงไม่มีปัญหาเรื่องเวลา) | คนละโดเมน (EEG ที่มีสัญญาณชัด) · ข้อมูลเฉลี่ยหลาย trial ก่อน · ไม่ได้จูนโมเดล | **ใช้ได้ตรงกับ D4**: ส่วนนอก COI แทบไม่มีข้อมูล และทำให้ classifier แย่ลง · ถ้าใช้ CWT กับ CNN 2D ให้ใช้แบบ **Z (ใส่ศูนย์นอก COI)** · แต่ของเรา**ขอบขวาคือข้อมูลล่าสุด** การตัดทิ้งหมายถึง scale ใหญ่จะไม่เห็นช่วงท้ายวัน — ต่างจาก EEG ที่ขอบไม่ได้สำคัญกว่าส่วนอื่น |
| P22 Zeng et al. (ICAIF 2023, J.P. Morgan) | **regression** หลายขั้น: ดู 80 วัน ทาย 20 วัน · ประเมินด้วย SMAPE, MASE, sign accuracy | ราคาปิด**รายวัน**หุ้น S&P 500 (~58k ชุด) · scale เป็น [0, 1] · เพิ่ม**แถบตัวเลขดิบ**ด้านบนภาพเพื่อเก็บเครื่องหมาย (spectrogram ไม่บอกขึ้น/ลง) | **CWT Morlet** → ภาพ 128×128 (spectrogram 112 + แถบตัวเลข 16) · เลือก CWT แทน STFT เพราะไม่ติด window ตายตัว | **ViT** (patch 16×16 ตามแกนเวลา, embed 128) + MLP · AdamW, early stopping · เทียบ ViT-lineplot, ViT-num (ตัวเลขอย่างเดียว) | **มี naive** + EMA, ARIMA, DeepAR · **หุ้น: MASE naive 3.486 · ViT-num 3.464 · ViT-num-spec 3.461 (ดีกว่า naive 0.7%, std 2.8)** · SMAPE เท่ากันหมด 0.036 · sign accuracy 54.4% แพ้ "ทายตามแนวโน้มหลัก" 55.7% (ชนะเฉพาะเมื่อตั้ง threshold: 58.4%) · lineplot แย่สุด (MASE 6.38) | train สุ่มจาก 2000–2014 (val สุ่ม 20% ในช่วงเดียวกัน) · test 2016–2019 → train/test ตามเวลา | seed เดียว (42) · ไม่ชัดว่า scale [0, 1] ใช้ช่วง 100 วัน (รวมอนาคต) หรือ 80 วัน · ผู้เขียนยอมรับเองว่าหุ้นทุกวิธีใกล้กันหมด | **หลักฐานซ้ำครั้งที่ 3**: กับหุ้น spectrogram ≈ ตัวเลขอย่างเดียว ≈ naive · **ไอเดียใช้ได้**: (1) spectrogram ทิ้งเครื่องหมาย → ต้องเติม channel/แถบ return ดิบ (2) ภาพกราฟเส้นแย่กว่า spectrogram มาก (3) ablation "ตัวเลขอย่างเดียว" แบบเดียวกับ H5 |
| P23 Sim, Kim & Ahn (Complexity 2019) | **2 คลาส** ราคาปิดนาทีถัดไปขึ้น/ลง (เท่ากันนับเป็นขึ้น) | ดัชนี S&P 500 **1 นาที แค่ 1 เดือน** (เม.ย. 2017) · ภาพกราฟเส้น 64×64 ของราคา + indicator 0/2/4/9 ตัว ทุก 30 นาที → train 1,100 / test 275 ภาพ | **ไม่ใช้ spectrogram** | LeNet-5 ดัดแปลง (2 conv + FC 512×2) · batch 1, 2,500 epoch | hit ratio เทียบ ANN, SVM · **ไม่มี majority/naive** · CNN ราคาอย่างเดียว dropout 0 = **0.85** · ANN/SVM 0.47–0.57 | แบ่ง 80/20 ตามเวลา (ไม่มี validation) | **ตารางจูนทุกตาราง (3–6) วัดบน "test period" แล้วเลือกค่าที่ดีที่สุด (Table 8)** → เลือกด้วย test ชัดเจน · ความแม่น 85% สำหรับทิศทางนาทีถัดไปของดัชนี **เป็นไปไม่ได้ในทางปฏิบัติ** → น่าจะรั่วหรือมี bug · ข้อมูล 1 เดือน | **ไม่ใช้เป็นหลักฐาน** · ข้อสังเกตเดียวที่ใช้ได้: indicator ที่ได้จากราคาเดียวกันไม่ช่วย CNN (ตรงกับที่ P1 พบ) · ใช้เป็นตัวอย่างการเลือก hyperparameter บน test |
| P24 Zhang & Hua (Mathematics 2025, survey) | survey 151 + 14 ฉบับ ไม่มีการทดลอง | ปัญหาหลักของข้อมูลความถี่สูง: nonstationarity, **SNR ต่ำ**, ข้อมูลไม่พร้อมกัน, ข้อมูลไม่สมดุล, **ฤดูกาลระหว่างวัน (intraday seasonality)** | wavelet ใช้ลด noise (DWT, MODWT) และแยกฤดูกาลระหว่างวัน · มีงานแปลงความผันผวนเป็นภาพแล้วใช้ CNN แบบ filterbank · dilated causal conv ทายความผันผวนวันถัดไป | — | — | — | — (survey) | **D2: ควร deseasonalize return 1 นาที** — หาร return ด้วยระดับความผันผวนตามช่วงเวลาของวัน (multiplicative component GARCH) ไม่งั้น spectrogram ทุกวันจะเห็นรูปตัว U ช่วงเปิด/ปิดตลาดเหมือนกัน · ค่าเฉลี่ยตามช่วงเวลาต้องประมาณจาก train ของแต่ละ fold เท่านั้น · label ที่นิยม = log return |

### วัดเอง: รูปแบบความผันผวนระหว่างวันของ KBANK / ADVANC (แทน P26)

วัด 2026-10-17 บน development 1m (2021-01 – 2025-08, `is_complete` เท่านั้น) · RMS ของ log return 1 นาที ต่อช่วง 15 นาที · เป็นการสำรวจข้อมูล ไม่ใช่ผลโมเดล
ใน pipeline จริง รูปแบบนี้ต้องประมาณจาก train ของแต่ละ fold เท่านั้น

| ช่วง | KBANK (bp/นาที) | ADVANC (bp/นาที) | สัดส่วนนาทีที่ราคาไม่ขยับ |
|---|---:|---:|---:|
| 09:45–10:00 (เปิดตลาด) | 28.8 | 28.3 | 36–37% |
| 10:00–10:15 | 25.1 | 25.4 | 60–63% |
| 10:15–12:30 | 21.6–22.4 | 23.0–23.9 | 64–66% |
| 14:00–16:15 | 20.5–22.8 | 23.2–24.6 | 61–66% |
| 16:30 (ATC, หลัง cutoff 15:59) | 29.2 | 33.6 | 44–49% |

**ข้อค้นพบ:**
1. **ไม่ใช่รูป U หรือ W** — ความผันผวนแทบคงที่ทั้งวัน มีพุ่งแค่ช่วง 15 นาทีแรก และช่วงปิดตลาด (ATC) ซึ่งอยู่หลัง cutoff อยู่แล้ว
   → deseasonalize ช่วยน้อย มีผลแค่ช่วงเปิดตลาด · ข้อสรุปจาก P24/P26 ใช้กับหุ้นไทยคู่นี้ไม่ได้ตรง ๆ
2. **~64% ของแท่ง 1 นาทีราคาไม่ขยับเลย** และที่ขยับส่วนใหญ่ขยับ 1 ช่อง (tick 0.50 บาท ≈ 30–40 bp ที่ราคา 130–170 บาท)
   → return 1 นาทีเป็นสัญญาณ**ไม่ต่อเนื่อง** (0 หรือ ±1 tick) spectrogram ความถี่สูงจะสะท้อน "ราคากระพริบระหว่าง bid/ask" มากกว่าข้อมูลจริง
   → **D2 ต้องพิจารณา**: ใช้แท่ง 5 นาที (มีอยู่แล้วใน snapshot peer) หรือรวมเป็นช่วงก่อนทำภาพ แทน 1 นาทีดิบ
3. **เวลาเริ่มช่วงบ่ายไม่คงที่ตลอดช่วงข้อมูล** — มีแท่งตั้งแต่ 13:45, 14:00, 14:15 และ 14:30 ในบางช่วงปี → แกนเวลาของภาพต้องจัดตามลำดับแท่งในแต่ละ session ไม่ใช่ตามนาฬิกา · ตรวจใน M0

### ข้อสรุป P8, P22–P24 — รูปแบบที่ซ้ำกัน 3 ครั้ง

งานที่เทียบ naive มี 3 ฉบับ และทั้ง 3 ฉบับบอกเหมือนกัน:

| งาน | ภาพอย่างเดียว vs naive | ภาพ + ตัวเลข vs naive |
|---|---|---|
| P18 (scalogram, ทาย 1 วัน) | **แพ้** (MSE 5.65 vs 5.62) | ชนะ 0.9% MSE ไม่มีสถิติ |
| P8 (ภาพกราฟ, 5 นาที) | **แพ้** (RMSE 0.126 vs 0.111) | ชนะ 11.8% แต่เลือกด้วย test และดีเกินจริง |
| P22 (spectrogram, หุ้นรายวัน) | — | ≈ naive (MASE −0.7%, std 2.8) และ ≈ ตัวเลขอย่างเดียว |

**ข้อสรุป:** ภาพอย่างเดียวไม่เคยชนะ naive ในการทายราคา · ส่วนที่ชนะมาจากการรวมกับตัวเลข และชนะน้อยหรือมีปัญหาการวัดผล
→ **H5 (hybrid) ต้องเป็นการทดลองหลัก** ไม่ใช่ทางเลือก · และต้องมีตัวเทียบ "ตัวเลขอย่างเดียว" (แบบ ViT-num ของ P22) เพื่อพิสูจน์ว่าภาพเพิ่มอะไรจริง

**กฎออกแบบเพิ่ม:**
- **D2:** deseasonalize return 1 นาทีด้วยรูปแบบความผันผวนตามช่วงเวลาของวัน ที่ประมาณจาก train (P24)
- **D2/D4:** spectrogram ทิ้งเครื่องหมาย ขึ้น/ลง → เติม channel หรือแถบ return ดิบ (P22)
- **D4:** CWT Morlet ถูกเลือกใน P7, P18, P22 · STFT ใน P6 · ยังไม่มีใครเทียบกันตรง ๆ
- ภาพกราฟเส้นแย่กว่า spectrogram ชัด (P22) → ยืนยันว่าใช้ spectrogram ตามที่อาจารย์กำหนดเป็นทางเลือกที่ดี

### ข้อสรุป P18 — งานแรกที่เทียบ naive

P18 คืองานเดียวจาก 10 ฉบับที่เทียบ "ใช้ค่าล่าสุด" ตรง ๆ และผลบอกว่า:

- **CNN บน scalogram อย่างเดียว แพ้ naive ที่ 1 ขั้น** (MSE 5.65 vs 5.62) · ชนะเล็กน้อยที่ 3–10 ขั้น
- โมเดลเต็ม (CNN + LSTM + attention) ชนะ naive ที่ 1 ขั้นแค่ 0.9% MSE ไม่มี seed หรือสถิติยืนยัน และ config ดูเหมือนเลือกจากชุดที่รายงานผล
- สอดคล้องกับ v5.3: ทายวันถัดไปชนะ "ราคาไม่เปลี่ยน" ได้ยากมาก

**กฎออกแบบที่ได้:** (1) ภาพไม่ต้องใหญ่ — 20×20 ก็ใช้ได้ (2) จำนวน scale ไม่ควรเกินความยาว window (3) CNN ตื้นดีกว่าลึก (4) regression + squared loss (5) การเติมข้อมูลแนวโน้ม (LSTM) เข้าไปคู่กับภาพช่วย → สนับสนุน H5 (hybrid)

### ข้อสรุป P14–P16

ทั้งสามฉบับ**ไม่ใช้ spectrogram** และคุณภาพหลักฐานต่ำ: P14 แพ้ baseline ง่าย ๆ ตามตารางของตัวเอง และเลือก epoch ด้วย test, P15 ไม่มีผล, P16 ไม่มีรายละเอียดให้ตรวจ
ใช้ในรายงานได้ในฐานะ "งาน CNN กับหุ้นจำนวนมากวัดผลไม่เป็นธรรม" ซึ่งเป็นเหตุผลที่ v6 ต้องเทียบ B0 บนข้อมูลเดียวกันและล็อก test
บทเรียนเชิงออกแบบ: (1) pretrained ImageNet + head ใหญ่บนข้อมูลหลักร้อย overfit ทันที → **D9 เริ่มจาก CNN เล็ก** (2) CNN 1D แยกหัวตามสเกลเวลาเป็นตัวเลือกของ H3 ที่ลองได้

### ข้อสรุป P6–P7 — งาน spectrogram/scalogram จริง

ทั้งสองงาน**ไม่ได้เทียบ baseline ที่ถูกต้อง** (P6 ไม่มี "ราคาไม่เปลี่ยน", P7 เทียบแค่สุ่มเดา และเสมอกับ "ทายขึ้นตลอด")
จึงยังไม่มีงานไหนที่อ่านมาแสดงว่า spectrogram CNN ชนะ naive ในการทายราคา — สอดคล้องกับ v5.3 ที่ไม่มีโมเดลไหนชนะ B0
นี่คือ**ช่องว่างที่ v6 ตอบได้จริง**: วัด spectrogram CNN เทียบ B0 อย่างเป็นธรรม บนหุ้นไทย 1 นาที

บทเรียนสำหรับ decision:

- **D1a:** P6 ใช้ **regression** ทายการเปลี่ยนราคาวันถัดไปด้วย spectrogram CNN — สอดคล้องกับข้อเสนอ regression เป็นหลัก
- **D2 สัญญาณ:** P6 ใช้ราคาดิบ → ความถี่ต่ำถูกแนวโน้มราคาครอบงำ (ข้อสรุป "ความถี่ต่ำสำคัญที่สุด" ของ P6 อาจมาจากแนวโน้มนี้) · P7 ใช้ **log return** → ใช้ log return ตามแผน
- **D3 ความยาวภาพ:** P6 ใช้ ~10 วัน (window STFT 1,024 นาที) · P7 ใช้ 1 วัน (360 นาที) · ของเรา 1 วัน ≈ 257 แท่ง → ถ้าภาพ 1 วัน window STFT ต้องสั้น (เช่น 32–64 นาที) · H3 (1 vs 5 วัน) ยังจำเป็น
- **D4 transform:** ยังไม่มีงานไหนเทียบ STFT กับ CWT ตรง ๆ · STFT (P6) ง่าย และมี filter bank แบบ mel ช่วยลดจำนวน bin · CWT (P7) มี **cone of influence** บอกตรง ๆ ว่าขอบขวา (ข้อมูลล่าสุด) เชื่อได้เฉพาะ scale เล็ก
- **Denoise:** P7 ใช้ DWT denoise ภายในแต่ละวัน — ถ้าทำต้องทำใน window ของแต่ละ origin เท่านั้น (AGENTS.md §2) · ไม่ทำในรอบแรก
- **D9:** P6 ใช้ CNN เล็กมาก (2 conv, FC 16) — สอดคล้องกับข้อมูลเราน้อย
- **Ablation ใหม่ (ไอเดียจาก P6):** "ตัดทีละแถบความถี่" ตอบโจทย์ "องค์ประกอบใดของ input มีผล" ได้ตรง
- **บทเรียนการวัดผล (P7):** ต้องเทียบ majority class / B0 เสมอ และ label ห้ามเทียบกับค่าเฉลี่ยของช่วง input · ของเราใช้ `L_t` (ราคาล่าสุด) อยู่แล้ว

อ่านต่อถ้าจะใช้ CWT: **Torrence & Compo (1998) *A Practical Guide to Wavelet Analysis*** — ที่มาของ COI ที่ P7 ใช้

### ข้อสรุป P1 — ใช้กับ v6 อย่างไร

1. **ต่างจากเราที่โจทย์และขนาดข้อมูล** เขาจัดอันดับหุ้นหลายพันตัวว่าตัวไหนน่าขึ้นกว่ากัน ความแม่นแค่ ~53% แต่พอกระจายพอร์ตก็ได้กำไร
   เรามี 2 หุ้น ~1,100 วัน และต้องทายราคา ซึ่งยากกว่ามาก แม้ในงานนี้เอง ตลาดเล็กที่เทรนด้วยข้อมูลท้องถิ่นยังได้ผลอ่อน (§5.2)
2. **การ normalize แต่ละภาพคือหัวใจ** (§6.2) โมเดลเชิงเส้นที่ใช้ scaling แบบเดียวกับภาพได้ผลใกล้ CNN และ CNN 1D ที่ใช้ scaling นี้ก็ได้ผลเท่า 2D
   → **D4:** ต้องเลือกให้ดีว่าจะ normalize spectrogram ต่อภาพหรือไม่ ถ้า normalize ต่อภาพ ระดับความผันผวนจะหายไป
   → **H5 / ตัวเทียบ:** ควรมีโมเดลเชิงเส้นบนข้อมูลภาพเดียวกัน เพื่อดูว่า CNN ได้อะไรเพิ่มจริง
   → **D9:** CNN 1D บน spectrogram เป็นทางเลือกที่สมเหตุสมผล
3. **แม่แบบ architecture สำหรับ D9** ใช้ blocks ของ conv → BN → LeakyReLU → maxpool, dropout 0.5 ที่ FC, early stopping, เฉลี่ยหลาย seed
   จากการทดลองของเขา: จำนวน filter ไม่ค่อยมีผล, maxpool 2×2 แย่กว่า 2×1 (ตาราง 18) — เราต้องเล็กกว่านี้มากเพราะข้อมูลน้อยกว่า
4. **volume (H2)** ภาพสั้น 5 วัน ตัด volume/MA ออกกลับดีขึ้นเล็กน้อย แต่ภาพ 20/60 วัน ตัดแล้วแย่ลง (ตาราง 17) → H2 กับ H3 อาจมีผลร่วมกัน
5. **Transfer / รวมหลายหุ้น (H4)** โมเดลที่เทรนจากหุ้นจำนวนมากแล้วไปใช้กับตลาดเล็ก ชนะโมเดลที่เทรนจากข้อมูลท้องถิ่นใน 19 จาก 26 ประเทศ → สนับสนุน H4 อย่างแรง
6. **Output (D1a)** เขาทายทิศทาง ไม่ใช่ราคา ความแม่นทิศทางระดับ 53% แปลงเป็น RMSE ราคาที่ดีขึ้นได้น้อยมาก → ต้องตั้งความคาดหวังกับ R2 ตามจริง
7. **บทเรียนการวัดผล** เขาแบ่ง validation แบบสุ่มซึ่งเราห้ามทำ (ภาพซ้อนวันกัน) แต่การแช่แข็งโมเดลแล้วทดสอบตามเวลา 19 ปีเป็นแบบที่ดี

ควรอ่านเองทวน: §2 (วิธีสร้างภาพ), §3.1 (architecture), §6.2 (ทำไม image scaling สำคัญ), ตาราง 17–18 ใน appendix

## Definition of done

- [x] อ่าน core 4/5 เรื่อง (P2 ข้าม — เหตุผลใน reading list) + อ่านเพิ่ม 12 เรื่อง และกรอกตารางบันทึก
- [x] เขียนสรุปท้ายวัน: คำแนะนำสำหรับ D1a–D9 ข้อละ 1–2 บรรทัด พร้อมอ้าง paper
- [x] อัปเดตคอลัมน์สถานะใน `src/task3/versions6/01_RESEARCH_PLAN.md` §9
- [x] รายการคำถามที่ยังตอบไม่ได้ (ไปต่อ grilling session)

## สรุปท้ายวัน

เขียน 2026-10-17 · อ่าน 16 เรื่อง (ticket 01: 13, ticket 02: 3) + วัดข้อมูล development เอง 2 ครั้ง

### ข้อค้นพบหลัก 5 ข้อ

1. **ไม่มีงานไหนแสดงว่าภาพอย่างเดียวชนะ naive ในการทายราคา** — 3 งานที่เทียบจริง (P18, P8, P22) ภาพอย่างเดียวแพ้หรือเสมอ naive ที่ชนะคือภาพ + ตัวเลข และชนะน้อยหรือวัดผลมีปัญหา
2. **งานส่วนใหญ่วัดผลไม่เป็นธรรม** — ไม่มี naive (P6, P15, P23), เสมอ "ทายขึ้นตลอด" (P7), แพ้ baseline ในตารางตัวเอง (P14), เลือก config ด้วย test (P8, P14, P18?, P23) · ช่องว่างที่ v6 ตอบได้คือ**วัด spectrogram CNN เทียบ B0 อย่างเป็นธรรม บนหุ้นไทยข้อมูล 1 นาที**
3. **classification แบบ one-hot แพ้ regression** แต่ soft label + ค่าคาดหวัง (HL-Gauss) ชนะได้ (P11, P12) — ทุกหลักฐานมาจากข้อมูลใหญ่ที่ไม่ใช่การเงิน
4. **ข้อมูลเรา: return 1 นาทีเป็นค่าไม่ต่อเนื่อง** — ~64% ของแท่งราคาไม่ขยับ ที่เหลือส่วนใหญ่ ±1 tick · ความผันผวนระหว่างวันแทบคงที่ (ไม่ใช่ U/W) พุ่งแค่ 15 นาทีแรก
5. **ข้อมูลเรา: ราคาปิดวันถัดไปกระจายกว้าง** (0 tick 12–15%, ±2 tick 56–64%) ไม่ใช่ปัญหา ±1 tick แบบ same-day

### คำแนะนำต่อ decision

| D | คำแนะนำ | อ้างอิง |
|---|---|---|
| **D1a** | **LOCKED** — regression บน log return + H6 HL-Gauss (ดู ticket 02) | P6, P10–P12, P18 |
| D2 สัญญาณ | log return ของราคาปิด (ไม่ใช่ราคาดิบ) + channel return ดิบที่มีเครื่องหมาย (spectrogram ทิ้งทิศทาง) · **คำถามเปิด: 1 นาทีดิบ หรือรวมเป็น 5 นาที** เพราะ 64% เป็นศูนย์ · deseasonalize ไม่จำเป็นในรอบแรก (โปรไฟล์แบน) | P7, P22, วัดเอง |
| D3 ความยาว | M2 ใช้ 1 วัน (~257 แท่ง) · H3 เทียบหลายวัน · จัดแกนเวลาตามลำดับแท่ง ไม่ใช่นาฬิกา (เวลาเปิดบ่ายเปลี่ยนในช่วงข้อมูล) | P6, P7, P18, วัดเอง |
| D4 transform | M2 ใช้ **STFT แบบทุก frame อยู่ในข้อมูลจริง (ไม่เติมขอบ)** → ไม่มี edge artifact โดยธรรมชาติ · CWT Morlet + ใส่ศูนย์นอก COI เป็นทางเลือก · จำนวน scale/bin ไม่ต้องเยอะ | P6, P7, P18, P22, P25 |
| D5 หุ้นที่เทรน | H4 รวม peer — หลักฐานจาก P1 แรง (transfer ชนะ 19/26 ประเทศ) | P1 |
| D6 baseline | B0 ราคาไม่เปลี่ยน (ต้องมี) · **ตัวเทียบ "ตัวเลขอย่างเดียว"** แบบ ViT-num · A01 Ridge ของ v5.3 เป็นตัวอ้างอิง | P18, P22, v5.3 M4 |
| D7 metric | price RMSE บาท pooled เทียบ B0 (เหมือน v5.3) + MAE + ทิศทางในวันที่ราคาขยับ · ≥3 seed mean ± std | P18, P22 (ไม่มี seed = ปัญหา) |
| D8 fold | ใช้ 4 purged fold ของ v5.3 (`development_folds_v53.json`) → เทียบกับตาราง M4 v5.3 ได้ตรง · fold 1 train แค่ ~377 วัน | v5.3 |
| D9 architecture | CNN 2D เล็ก 2–3 block (conv → BN → LeakyReLU → maxpool) + dropout 0.5 + early stopping · **ไม่ใช้ pretrained ImageNet** · CNN ลึกขึ้นแย่ลง | P1, P6, P14, P18 |

### คำถามที่ยังเปิด (ไป grilling session)

1. ~~H5 (ภาพ + ตัวเลข) ควรเป็นโมเดลหลักของ M2 หรือไม่~~ → **ตอบแล้ว: ใช่ (D11 `LOCKED` 2026-10-17)**
2. **D2: 1 นาทีดิบ vs รวมเป็น 5 นาที** — ตัดสินหลังวาด spectrogram ตัวอย่างใน M0
3. **งบจำนวนสมมติฐาน** — ตอนนี้มี H1–H6 แล้ว · ตัวเลือกย่อย (COI, deseasonalize, ตัดแถบความถี่, 1m vs 5m) ควรตัดสินใน M0/M2 ด้วยการดูข้อมูล ไม่ใช่เพิ่มเป็น H7, H8, …
4. **เวลาเปิดช่วงบ่ายเปลี่ยน** ในช่วงข้อมูล — ตรวจใน M0

ยังไม่อ่าน แต่อาจใช้ภายหลัง: P4 SpecAugment (augmentation ตอนข้อมูลน้อย, D9) · P17 Torrence & Compo (ถ้าเลือก CWT) · P3, P5 ไม่จำเป็นแล้ว

## Answer

Resolved 2026-10-17 — คำแนะนำต่อ D1a–D9 อยู่ใน "สรุปท้ายวัน" ข้างบน · D1a ล็อกผ่าน [ticket 02](02-research-regression-vs-classification.md) · D2–D9 เป็น `PROPOSED` ใน [decision register](../../../src/task3/versions6/README.md#decision-register) รอ grilling ทีละข้อ

## Comments
