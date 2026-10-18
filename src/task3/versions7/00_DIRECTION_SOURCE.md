# ทิศทางวิจัย v7: ทำอย่างไรให้มีโอกาสชนะ B0 (no-change) อย่างซื่อตรง — KBANK/ADVANC, Spectrogram→CNN

## TL;DR
- **ทางที่ได้ผลจริงและใหญ่ที่สุดคือการชดเชยวัน XD (ex-dividend) ไม่ใช่การปรับ CNN** วันที่ราคาปิดดิบร่วงตามเงินปันผลรู้ล่วงหน้าเป็นสัปดาห์ ตัวอย่างคือ ADVANC ขึ้น XD 27 ก.พ. 2026 ด้วยเงินปันผล 27.41 บาท/หุ้น ซึ่งตกอยู่ในช่วง test ของ v6 เพียงวันเดียวนี้ก็คิดเป็นสัดส่วน MSE ที่ใหญ่กว่าผลของโมเดลทั้งหมดใน v6 หลายเท่า (เป็นค่าประมาณจากการคำนวณคร่าว ๆ ดูหัวข้อ Details)
- **อันดับ 2–3 คือการทำให้ CNN "ไม่ทำร้าย" B0** ได้แก่ shrinkage ด้วยค่า λ ที่ล็อกไว้ล่วงหน้า บังคับ drift = 0, ensemble หลาย seed, และ train ด้วย label ที่ตัดผลปันผลออก อีกทางหนึ่งคือ **ทำความสะอาด spectrogram จาก bid-ask bounce** ด้วย pre-averaging หรือ sampling 5 นาที ซึ่งเป็นทางเดียวที่ปรับ "ตัวภาพ" ตามโจทย์อาจารย์ แต่หลักฐานว่าช่วยทำนายได้จริงยังไม่มี
- **ต้องออกแบบการประเมินใหม่เพราะ test ถูกเผาแล้ว** ให้ทำ pre-registration ล็อกโมเดลภายใน ~25 ต.ค. 2026 แล้ววัดผลบนข้อมูลที่ยังไม่เคยเปิด (ข้อมูลหลัง 4 ก.ย. 2026 + forward test สด) พร้อมรวม cross-section ของ peers 16 ตัวเพื่อเพิ่ม power และรายงานตาราง decomposition B0 → B0+XD → +F0-shrunk → +CNN-shrunk ให้เห็นว่า spectrogram มีส่วนเท่าไร โดยคาดผลไว้ตามจริงว่า spectrogram น่าจะเพิ่ม skill ได้ ≤0.5% ซึ่งต่ำกว่า MDE

## Key Findings

**1) XD เป็นสัญญาณที่ "รู้ล่วงหน้า" และใหญ่มากเมื่อเทียบกับ skill ที่โมเดลทำได้**
- ADVANC: คณะกรรมการประชุม 3 ก.พ. 2026 เสนอปันผลปกติ 15.30 บาท รวมกับปันผลพิเศษ 19.00 บาท เมื่อหักปันผลระหว่างกาล 6.89 บาทที่จ่ายไปแล้ว จะเหลือจ่าย 27.41 บาท XD 27 ก.พ. 2026, record date 2 มี.ค. 2026\[1\] (Kaohoon International ยืนยันว่า "the remaining dividend for this period stands at THB 27.41 per share, with the XD sign scheduled for February 27, 2026" ส่วนปันผลพิเศษได้รับอนุมัติใน AGM วันที่ 7 เม.ย. 2026 และจ่ายวันที่ 30 เม.ย. 2026) ประวัติ XD ก่อนหน้า ได้แก่ 20 ก.พ. 2025 (5.74 บาท) และ 19 ส.ค. 2025 (6.89 บาท) ส่วน XD ถัดมาคือ 19 ส.ค. 2026 (8.69 บาท ตามแหล่งรอง) สรุปได้ว่า ADVANC ขึ้น XD ปีละ 2 ครั้ง ช่วง **ปลาย ก.พ.** และ **กลาง ส.ค.**
- KBANK: XD 17 เม.ย. 2025 (8.00 บาท ประกาศ 27 ก.พ. 2025), 15 พ.ค. 2025 (ปันผลพิเศษ 2.50 บาท), 10 ก.ย. 2025 (ปันผลระหว่างกาล 2.00 บาท ประกาศ 28 ส.ค. 2025) และ 21 เม.ย. 2026 รูปแบบคือ **เม.ย.** (ปันผลประจำปี/ครึ่งหลัง) กับ **ก.ย.** (ระหว่างกาล) และบางปีมีปันผลพิเศษเพิ่มใน **พ.ค.**\[2\]\[3\]\[4\]
- **ยอดปันผลต่างกันตามแหล่ง:** XD ของ KBANK วันที่ 21 เม.ย. 2026 มียอดรวม 12.00 บาท ตามรายงานของ Kaohoon ซึ่งเขียนว่า "KBANK จ่ายเงินปันผลปกติจากกำไรสะสม 10 บาท/หุ้น พ่วงปันผลพิเศษ 2 บาท/หุ้น รวมรับ 12 บาท เตรียมขึ้น XD 21 เม.ย. 69" ตัวเลข "Special 200" ของ dividendmax น่าจะหมายถึงเฉพาะส่วนพิเศษ 2.00 บาท กรณีนี้แสดงว่าไม่ควรเชื่อ ledger จาก Yahoo หรือฐานข้อมูลรองเพียงแหล่งเดียว
- **Point-in-time:** ตามเกณฑ์ SET บริษัทจดทะเบียนต้องแจ้งมติกรรมการเรื่องอัตราปันผลและ record date ผ่านระบบของ SET ล่วงหน้า **≥14 วัน** ก่อนวันกำหนดสิทธิ\[5\] ในตัวอย่างจริง XD คือวันทำการก่อน record date หนึ่งวัน (ADVANC: XD 27 ก.พ. / RD 2 มี.ค. 2026) และระยะจากวันประกาศถึง XD มักยาวหลายสัปดาห์ (ADVANC 3 ก.พ.→27 ก.พ., KBANK 27 ก.พ.→17 เม.ย. 2025 และ KBANK บอร์ดมีมติ 26 ก.พ. 2026 → XD 21 เม.ย. 2026 ห่างกันราว 8 สัปดาห์) ดังนั้น ณ 15:59 ของวัน t จึงรู้ทั้งวันและยอดปันผลของ XD ในวัน t+1 แล้วแทบทุกกรณี
- **Drop ratio ในไทย:** ยังไม่พบตัวเลขค่าเฉลี่ย drop/dividend ของ SET ที่ตีพิมพ์ไว้ (subagent ค้นแล้วไม่พบทั้งระดับตลาดและระดับ KBANK/ADVANC) งานที่ใกล้ที่สุดคือวิทยานิพนธ์ของ Sarin Anantarak (UNT, 2011; ข้อมูลไทย 1975–2010) ซึ่งสรุปว่า "the ex-dividend day anomaly exists in Thailand, is governed by the tax differential and is driven by short-term trading activities" หมายความว่าโดยเฉลี่ยราคาลดลงน้อยกว่าเงินปันผล กลยุทธ์ซื้อ cum ขาย ex ได้ abnormal return สูงสุดราว 0.15% ต่อวัน\[6\] ด้านภาษี: ผู้ลงทุนบุคคลถูกหัก ณ ที่จ่าย 10% สำหรับเงินปันผลจากบริษัทจดทะเบียน ขณะที่กำไรจากการขายหุ้นใน SET ได้รับยกเว้นภาษี\[7\] ตามทฤษฎีภาษีแบบ Elton–Gruber จึงคาดได้ว่า drop ratio อยู่ราว 0.9 ถ้าผู้ลงทุนบุคคลเป็น marginal investor (ตัวเลขนี้เป็นการอนุมานเชิงทฤษฎี ไม่ใช่ค่าที่วัดได้)

**2) Shrinkage/การรวมพยากรณ์ มีหลักฐานแข็งว่าเป็นวิธีที่ทำให้พยากรณ์ผลตอบแทนแบบอ่อนไม่แพ้ benchmark**
- Welch & Goyal (2008) แสดงว่าค่าเฉลี่ยในอดีตเป็น benchmark นอกตัวอย่างที่เข้มงวดมาก ตัวแปรทำนายรายตัวส่วนใหญ่ไม่ชนะ\[8\]\[9\]
- Campbell & Thompson (2008) แสดงว่า "many predictive regressions beat the historical average return, once weak restrictions are imposed on the signs of coefficients and return forecasts" หมายความว่าข้อจำกัดง่าย ๆ ช่วยได้จริง\[9\]\[10\]
- Rapach, Strauss & Zhou (2010) ชี้ว่าการเฉลี่ยพยากรณ์อย่างง่ายเป็น shrinkage ชนิดหนึ่ง ซึ่ง "stabilizes individual forecasts" และให้ประโยชน์นอกตัวอย่างสม่ำเสมอกว่า\[11\]
- Claeskens et al. (2016, IJF) อธิบาย forecast combination puzzle ไว้ว่า เมื่อน้ำหนักต้องประมาณจากข้อมูล ผลรวมจะ biased และมี variance สูงขึ้น "there is no guarantee that the 'optimal' forecast combination will be better than the equal-weight case"\[12\] ข้อนี้ใช้ตรงกับ v6 ที่พบว่า scale ที่ดีที่สุดหลังดูผลคือ ≈0.1 การประมาณ λ จากข้อมูลน้อยจะยิ่งเพิ่ม variance ควรล็อกค่า λ แบบหยาบไว้ล่วงหน้า

**3) Drift: ควรบังคับให้เป็นศูนย์**
- ผลตอบแทนรายวันมีค่าเฉลี่ยราว 0.0x% ต่อวัน ขณะที่ SD ราว 1.5% ค่า standard error ของค่าเฉลี่ยที่ประมาณจาก 1,118 วันจึงอยู่ราว 1.5%/√1118 ≈ 0.045% ซึ่งใหญ่กว่าหรือพอ ๆ กับ drift เอง (คำนวณคร่าว ๆ) การใส่ drift จึงเพิ่ม variance โดยไม่ได้ลด bias อย่างมีนัย ผลนี้สอดคล้องกับที่ v6 พบว่าโมเดล "carry positive drift" ไปหุ้นอื่นแล้วแพ้ ใน v7 จึงควร demean ŷ หรือตัด intercept ออก และรายงาน "B0 + historical mean" เป็นเพียง benchmark รอง

**4) Bid-ask bounce: มีเครื่องมือทางเศรษฐมิติที่ลด noise ได้ชัดเจน แต่ยังไม่มีหลักฐานว่าช่วยทำนายทิศทาง**
- Zhang, Mykland & Aït-Sahalia (2005) ชี้ว่าที่ความถี่สูง realized volatility "estimates not the true integrated volatility, but rather the variance of the contamination noise"\[13\] งานทั่วไปจึงสุ่มที่ 5–30 นาที (sparse sampling) หรือใช้ TSRV\[14\]
- Pre-averaging (Jacod, Li, Mykland, Podolskij & Vetter 2009) เฉลี่ยราคาในหน้าต่างขนาด k ทำให้ "variance of the noise ... reduced by a factor of about 1/K"\[15\] และเลือก k ∝ √n\[16\]
- ทั้งสองวิธีแก้ปัญหาที่ v6 เจอได้ตรงจุด (autocorrelation −0.44 และ power เพิ่มตามความถี่) แต่วรรณกรรมเหล่านี้มีเป้าหมายเพื่อ **ประมาณความผันผวน** ไม่ได้มุ่งพยากรณ์ผลตอบแทน การทำ spectrogram ให้สะอาดจึงน่าจะช่วยด้าน magnitude/regularization มากกว่าด้าน direction

**5) แยก target ช่วงท้ายวัน: SET ยังมีการซื้อขายต่อหลัง 15:59 อีกกว่า 30 นาที แล้วตามด้วย ATC**
- SET Trading Session II จบ 16:30 ตามด้วย pre-close จนถึงเวลาปิดแบบสุ่มระหว่าง 16:35–16:40 ราคาปิดคำนวณด้วยวิธี auction\[17\]\[18\] ดังนั้น y = (L_t → close_t) + (close_t → close_t+1) และส่วนแรกครอบคลุม "last half-hour" ทั้งช่วงพอดี
- Gao, Han, Li & Zhou (2018, JFE): ผลตอบแทนครึ่งชั่วโมงแรก (วัดจากราคาปิดวันก่อน) ทำนายครึ่งชั่วโมงสุดท้ายได้ใน S&P 500 ETF แต่หลักฐานในเอเชียไม่สม่ำเสมอ Limkriangkrai, Chai & Zheng (2023, Pacific-Basin Finance Journal 80, 102086) ใช้ข้อมูล ETF แล้วสรุปว่า "Intraday momentum is mainly evident in China and Japan ... Overall, the intraday momentum effect is not as pervasive in the APAC markets when compared to the US evidence" โดยพบ "weak evidence" ใน South Korea และ "Hong Kong SAR and Singapore appear to have no intraday momentum" ส่วนไทยยังไม่พบงานศึกษาโดยตรง
- Bogousslavsky & Muravyev (2023, JFM): ราคาปิดจาก auction ตรงกับ bid/ask ก่อนปิดใน 68.5% ของกรณี และ "Auction price deviations revert quickly and almost completely"\[19\] ราคาที่เบี่ยงเบนตอนปิดจะกลับตัวข้ามคืน\[20\] ทำให้สองส่วนของ y มีแนวโน้มหักล้างกัน การแยก target จึงช่วยอธิบายว่า signal มาจากส่วนไหน แต่ไม่น่าจะเพิ่ม skill รวมมากนัก

**6) ข้อมูลระดับตลาด ณ 15:59**
- TFEX SET50 Index Futures ซื้อขายช่วงบ่าย 13:45–16:55 จึงมีราคาให้ใช้ ณ 15:59 (ถ้ามีข้อมูล 1 นาที)\[21\]\[22\]
- ข้อมูลมูลค่าซื้อขายแยกตามประเภทผู้ลงทุน (ต่างชาติ/สถาบัน/บุคคล) เผยแพร่เป็นยอดรวมรายวันหลังปิดตลาด ณ 15:59 จึงใช้ได้เฉพาะของวัน t−1 และเป็นข้อมูลระดับตลาด ไม่ใช่รายหุ้น\[23\]\[24\]
- Realized skewness: Amaya et al. (2015, JFE) พบว่า long-short แบบ decile ได้ "19 basis points the following week with a t-statistic of 3.70"\[25\] แต่เป็นผล **cross-sectional รายสัปดาห์** และ "We do not find a strong relation between realized volatility and next week's stock returns"\[26\] ผลนี้ไม่น่าแปลงเป็นการลด MSE ของราคาปิดรายวันของหุ้นตัวเดียวได้มาก

## Details

### ก. การจัดอันดับทิศทาง v7

| อันดับ | ทิศทาง | Gain ที่คาดเทียบ B0 (RMSE) | ความแข็งของหลักฐาน | ความเสี่ยง leakage/p-hacking | Effort (5 สัปดาห์) | เข้ากับ spectrogram→CNN |
|---|---|---|---|---|---|---|
| 1 | XD calendar offset (+ label ที่ตัดปันผล) | **สูงมากในหน้าต่างที่มี XD ใหญ่** (อาจหลาย % สำหรับ ADVANC ในหน้าต่างที่มี XD 27.41 บาท) แต่เป็น 0 ในวันอื่น | แข็ง (กลไก + ภาษี + Anantarak) | ต่ำ ถ้าเช็ควันประกาศ < t | ต่ำ (1–3 วัน) | เป็น wrapper ไม่แตะภาพ ต้องรายงานแยก |
| 2 | Shrinkage λ คงที่ + drift=0 + ensemble seeds | ~0 ถึง +0.3% (หน้าที่หลักคือกันไม่ให้แพ้) | แข็ง (CT 2008, RSZ 2010, Claeskens 2016) | ต่ำ–กลาง (λ ต้องมาจาก dev เท่านั้น) | ต่ำ | สูง |
| 3 | Spectrogram ไร้ bounce (pre-averaging / 5-min / ตัดแถวความถี่สูง) | ไม่ทราบ น่าจะ ≤0.3% | แข็งด้านลด noise แต่ **ไม่มี** หลักฐานด้านทำนาย | กลาง (มีหลาย variant ต้องจำกัดจำนวน) | กลาง | **สูงสุด** (ปรับตัวภาพโดยตรง) |
| 4 | แยก target 15:59→close และ close→close | ~0–0.2% | กลาง (US แข็ง, เอเชียปนกัน, ไทยไม่มีงาน) | กลาง | กลาง (ต้องมีข้อมูลราคาปิด/ATC) | สูง |
| 5 | Feature ตลาด ณ 15:59 (peers intraday, S50 futures) | ไม่ทราบ | อ่อน (ไม่พบงานไทยในรอบนี้) | กลาง–สูง (ระวัง timestamp) | กลาง | กลาง (ใส่เป็น tabular) |
| 6 | Realized skew/semivariance/intraday momentum ใน F0 | ≤0.1% | กลาง แต่เป็น cross-section/รายสัปดาห์ | กลาง | ต่ำ | กลาง |
| 7 | ทำนาย volatility/range แทน | ~0 สำหรับ MSE ของราคา | — | — | — | ใช้เป็นตัวถ่วงน้ำหนักได้เท่านั้น |

เหตุผลของข้อ 7: ภายใต้ MSE พยากรณ์ที่ดีที่สุดคือ conditional mean การรู้ความผันผวนไม่ได้เปลี่ยน mean (ยกเว้นในกรณีที่การกระจายไม่สมมาตร) ประโยชน์ที่เป็นไปได้มีทางเดียว คือใช้ vol กำหนด λ แบบ heteroskedastic (ย่อ ŷ มากขึ้นในวันที่ vol สูง) ซึ่งควรเป็น sub-analysis ไม่ใช่สมมติฐานหลัก

### ข. ทำไม XD ถึงสำคัญขนาดนี้ (คำนวณคร่าว ๆ ไม่ใช่ผลวัดจริง)
- ก่อน XD ราคา ADVANC อยู่ราว 390–410 บาท (TradingView บันทึก all-time high 410 บาทเมื่อ 25 ก.พ. 2026 และราคาปิดวัน XD 27 ก.พ. 2026 อยู่ที่ 359.00 บาท ตาม Digrin) ด้วยความผันผวนรายวันราว 1.5% RMSE ของ B0 จะอยู่ราว 6 บาท/วัน หรือ MSE ≈ 36 วัน XD ที่ราคาลด ~27 บาทจะมี squared error ≈ 730 เมื่อเฉลี่ยบน 249 วันจะเพิ่ม MSE ราว 2.9 (≈8% ของ MSE) **การชดเชย XD จึงลด RMSE ได้ราว 4% ในหน้าต่างนั้น** มากกว่า skill +0.69% ของ hybrid ใน v6 หลายเท่า ตัวเลขนี้ต้องคำนวณใหม่จากราคาจริงของโปรเจกต์
- KBANK ราคาราว 150 บาท\[2\] ถ้าปันผล 8 บาท squared error ≈ 64 เทียบกับ MSE รายวันราว 4 เมื่อเฉลี่ยบน 249 วันเพิ่ม MSE ≈ 0.26 (≈6%) ลด RMSE ได้ราว 3%
- **ผลข้างเคียงใน v6:** วัน XD อยู่ใน label ของ training ด้วย กลายเป็น outlier ลบขนาดใหญ่ที่โมเดลไม่มีทางรู้ได้จากภาพ ซึ่งอาจทำให้ loss มี noise และทำให้ early-stop เร็ว (สมมติฐาน ยังไม่ได้ทดสอบ)

### ค. Spec สำหรับ 5 ทิศทางแรก

**(1) XD offset — "B0+XD"**
- พยากรณ์ราคา: P̂ = L_t·exp(ŷ) − ρ·D_{t+1}·𝟙[XD วัน t+1] โดย D คือเงินปันผลสดต่อหุ้น (บาท)
- ล็อก ρ ไว้ล่วงหน้า ตัวเลือกหลักคือ **ρ = 1.0** (เรียบง่าย ไม่ต้องประมาณ) และให้ ρ = 0.9 (ตามตรรกะภาษี 10%) เป็น sensitivity ห้ามเลือก ρ จากผล evaluation ถ้าจะประมาณ ρ ให้ใช้เฉพาะเหตุการณ์ XD ใน dev period ของหุ้นทั้ง 18 ตัว (ราว 2 ครั้ง/ปี × 18 × 4.6 ปี ≈ 160 เหตุการณ์ ซึ่งเป็นค่าประมาณ) แล้วประมาณ ρ̂ = median[(C_cum − C_ex − ส่วนที่ตลาดเคลื่อน)/D] โดยปรับด้วยผลตอบแทนตลาดหรือ peers ของวันนั้น
- Point-in-time: ledger ต้องมี "announcement date" และใช้เหตุการณ์ได้ก็ต่อเมื่อ announcement date < t (ก่อน 15:59) ต้องตรวจยอดกับประกาศ SET/ข่าว (ดูกรณีขัดกันของ KBANK เม.ย. 2026) ปันผลที่ยังรอ AGM อนุมัติให้ใช้ยอดตามมติกรรมการ เพราะ ณ เวลานั้นตลาดก็ใช้ยอดนั้น\[1\]
- Training: เปลี่ยน label เป็น y_adj = log((C_{t+1} + ρ·D)/L_t) ในวัน XD เพื่อให้ CNN เรียนเฉพาะส่วนที่ไม่ใช่ปันผล
- เกณฑ์สำเร็จ: B0+XD มี MSE ต่ำกว่า B0 ในทุกหน้าต่างที่มี XD (คาดว่าแทบแน่นอน) และ **ต้องรายงานแยกให้ชัดว่าเป็น gain จากปฏิทิน ไม่ใช่จาก spectrogram** เกณฑ์ล้มเหลว: ราคาวัน XD ลดลงห่างจาก ρ·D มาก ซึ่งจะบ่งชี้ว่าข้อมูลปันผลผิด

**(2) Shrinkage + drift=0 + seed ensemble**
- ŷ_final = λ·(ŷ_ens − mean_train(ŷ_ens)) โดย ŷ_ens คือค่าเฉลี่ยของ ≥10 seeds แบบ equal weight (ตาม Claeskens et al.)\[27\]
- เลือก λ จาก dev เท่านั้น: ใน purged folds ให้ประมาณ slope ของ y บน ŷ (ผ่านจุดกำเนิด) รวมทุก fold และหุ้น แล้ว **ปัดลงเป็นค่าในกริดหยาบ {0, 0.05, 0.1, 0.2}** และล็อกไว้ ถ้าค่า 0.1 ของ v6 ได้มาจากการดู test ห้ามนำมาใช้ตรง ๆ ให้คำนวณใหม่จาก dev
- ทางเลือกตาม Campbell–Thompson: clip |ŷ| ไม่ให้เกินเปอร์เซ็นไทล์ที่ 95 ของ |y| × λ เพื่อกันวันที่โมเดล "มั่นใจผิด"\[11\]
- เกณฑ์สำเร็จ: skill ≥ 0 บน dev และ evaluation โดยไม่มีหุ้นใดแย่ลงเกิน −0.2% เกณฑ์ล้มเหลว: λ ที่ล็อกได้เป็น 0 ซึ่งแปลว่าโมเดลไม่มีข้อมูล (ให้รายงานตามนั้นอย่างซื่อตรง)

**(3) Spectrogram ไร้ bounce** (ล็อก variant ไว้ไม่เกิน 2 แบบ)
- V-A Pre-averaging: คำนวณ log price เฉลี่ยเคลื่อนที่ k = 5 นาทีก่อนหา return แล้วทำ STFT เหมือนเดิม (Hann 32, hop 8) วิธีนี้ลด noise variance ราว 1/k ตาม Jacod et al.\[28\]
- V-B Sparse 5-min: ใช้ return 5 นาทีย้อนหลังทั้งวัน (ตัดช่วงพักเที่ยง/pre-open ออก) ทำ STFT ด้วยหน้าต่าง 8 จุด hop 2
- ทางเสริมที่ไม่นับเป็น variant: ตัดแถวความถี่บนสุด 25% ทิ้ง
- Diagnostic ก่อนเทรน: autocorrelation ระดับ lag-1 ของ return ที่ใช้ทำภาพควรขยับจาก −0.44 เข้าใกล้ 0 และ power spectrum ไม่ควรเพิ่มตามความถี่อีก
- เกณฑ์สำเร็จ: ใน dev ภาพแบบใหม่ทำให้ CNN-only (ไม่มี F0) มี skill เหนือ F0-linear-shrunk หรือทำให้ hybrid ดีกว่า v6-hybrid อย่างสม่ำเสมอทั้ง 4 folds ถ้าไม่ผ่านให้สรุปว่า "ภาพที่ไร้ bounce ยังไม่มีข้อมูลเชิงทิศทาง" ซึ่งถือเป็นข้อค้นพบที่มีค่า

**(4) แยก target**
- y₁ = log(C_t/L_t) (15:59→ราคาปิดจาก auction) และ y₂ = log(C_{t+1}/C_t) ให้ฝึก head แยกหรือ multi-task
- Feature สำหรับ y₁: ผลตอบแทนครึ่งชั่วโมงแรกนับจากราคาปิดวันก่อน และครึ่งชั่วโมง 15:30–15:59 (ตาม Gao et al.)\[29\]
- รายงานผลแยก y₁/y₂ เพื่อดู reversal แบบ Bogousslavsky–Muravyev ถ้า y₁ ทำนายได้แต่ y₂ กลับทิศ gain รวมจะหักล้างกัน ต้องมีราคาปิดทางการรายวันของ C_t (ซึ่งมีอยู่แล้วในฐานะ target ของวันก่อน)

**(5) Feature ตลาด ณ 15:59**
- ใช้ peers 16 ตัวสร้าง "market intraday return" แบบ equal-weight ตั้งแต่เปิดถึง 15:59 และใช้ residual return ของหุ้นเป้าหมาย ถ้าหาข้อมูล 1 นาทีของ S50 futures ได้ ให้ใช้ return ของ futures 15:00–15:59 ส่วน flow ต่างชาติใช้ได้เฉพาะ t−1
- ข้อนี้เป็น **การคาดเดา** ไม่มีหลักฐานไทยรองรับในรอบค้นนี้ จึงควรเป็น exploratory ไม่ใช่สมมติฐานหลัก

### ง. การออกแบบการประเมิน v7 แบบ pre-registered

**ข้อมูล**
1. **Primary evaluation (ใหม่ ยังไม่เคยเปิด):** ทุกวันทำการตั้งแต่ 7 ก.ย. 2026 (ถัดจาก test เดิม) จนถึง ~20 พ.ย. 2026 (ราว 50 วัน) สำหรับหุ้นทั้ง 18 ตัว ส่วนที่ผ่านมาแล้ว (ก.ย.–กลาง ต.ค.) ใช้ได้ **ก็ต่อเมื่อยังไม่มีใครดู** และต้องล็อกโมเดลก่อนดาวน์โหลด
2. **Live forward test:** ล็อกโค้ด น้ำหนัก และ λ พร้อม commit hash/timestamp ภายใน ~25 ต.ค. แล้วบันทึกพยากรณ์ทุกวันเวลา 15:59 ก่อนรู้ราคาปิด ข้อนี้ใช้แสดงความซื่อตรง ไม่ได้มี power
3. **Secondary (ถูกปนเปื้อนบางส่วน):** test เดิม 2025-08-26 ถึง 2026-09-04 ของ peers 16 ตัว ใช้ได้เฉพาะถ้า v6 ไม่ได้ใช้ช่วงนี้ของ peers เลือกโมเดล และต้องระบุสถานะให้ชัด
- เรื่อง power: 50 วัน × 18 หุ้นที่สหสัมพันธ์กัน ให้ n ที่มีผลน้อยกว่า 900 มาก ถ้า ρ ระหว่างหุ้นราว 0.3 จะได้ n_eff ≈ 50×18/(1+17×0.3) ≈ 150 วัน-เทียบเท่า (คำนวณคร่าว ๆ) MDE จึงยังสูงกว่าผลที่เป็นไปได้ ต้อง **ประกาศล่วงหน้าว่าคาดผล null** ยกเว้นในส่วนของ XD

**สมมติฐาน (ไม่เกิน 3 ข้อ ควบคุมด้วย Holm)**
- H1: B0+XD < B0 (MSE ราคา) สำหรับ KBANK/ADVANC ในหน้าต่างที่มี XD
- H2: CNN-hybrid-shrunk + XD < B0+XD (loss แบบ scale-free = squared log error รวม 18 หุ้น; DM แบบ one-sided ใช้ Newey–West + การแก้ small-sample)
- H3: CNN(ภาพไร้ bounce)+F0 < F0-linear-shrunk (ablation วัดส่วนเพิ่มของ spectrogram)
- เสริม: ใช้ Model Confidence Set ของ Hansen, Lunde & Nason (2011) ซึ่ง "will contain the best model with a given level of confidence" แทนการเลือกผู้ชนะตัวเดียว และใช้ moving block bootstrap สำหรับ CI ของ ΔRMSE\[30\]

**ตาราง decomposition ที่ต้องรายงาน (ต่อหุ้น + pooled)**

| ขั้น | โมเดล | สิ่งที่วัด |
|---|---|---|
| 0 | B0 (ŷ=0) | baseline ของอาจารย์ |
| 1 | B0 + XD (ρ=1) | gain จากปฏิทินล้วน ๆ |
| 2 | ขั้น 1 + historical mean drift | ยืนยันว่า drift ไม่ช่วย |
| 3 | ขั้น 1 + F0-linear (λ คงที่) | ส่วนของ tabular |
| 4 | ขั้น 1 + CNN-only spectrogram (λ คงที่, ensemble) | ส่วนของภาพล้วน |
| 5 | ขั้น 1 + hybrid v7 (ภาพไร้ bounce + F0, λ คงที่) | โมเดลหลัก |
| 6 | ขั้น 5 − ขั้น 3 | **ส่วนเพิ่มสุทธิของ spectrogram** |
| (sens.) | ρ=0.9; ภาพ v6 เดิม; ไม่ตัดปันผลใน label | ความทนทาน |

แต่ละแถวให้รายงาน RMSE (บาท), skill % เทียบ B0 และ B0+XD, DM p, bootstrap 95% CI, จำนวนวันที่ชนะ/แพ้ และ "% ของ gain ที่มาจาก top-7 days" (ต่อยอดจากข้อค้นพบ v6)

**เกณฑ์สำเร็จ/ล้มเหลว (เขียนลง pre-registration)**
- สำเร็จระดับ "ใช้งานได้": ขั้น 5 ≤ ขั้น 1 ทั้งสองหุ้น (ไม่แย่กว่า) และ CI ของขั้น 6 ครอบ 0 หรือเป็นบวก
- สำเร็จระดับ "ค้นพบ": H2 หรือ H3 ผ่าน Holm ที่ α=0.05 ซึ่งไม่น่าเป็นไปได้จาก power ที่มี
- ล้มเหลว: ขั้น 4/5 แย่กว่าขั้น 1 ให้สรุปว่า spectrogram ไม่มี marginal information ภายใต้ข้อมูลนี้ และ gain ทั้งหมดมาจาก XD

### จ. ไทม์ไลน์ 5 สัปดาห์ (ถึง 26 พ.ย. 2026)
- สัปดาห์ 1 (19–25 ต.ค.): สร้าง ledger XD ที่มี announcement date และตรวจกับประกาศ SET; คำนวณ diagnostic ของภาพ V-A/V-B; ประมาณ λ และ ρ จาก dev; **ล็อก pre-registration**
- สัปดาห์ 2: เทรน ensemble บน dev ทั้งหมด (expanding) แล้ว freeze; เริ่ม live logging
- สัปดาห์ 3–4: รัน evaluation บนข้อมูลใหม่ (ทีละครั้งเดียว) และเก็บ forward test ต่อ
- สัปดาห์ 5: เขียนรายงาน ทำตาราง decomposition และส่วนวิเคราะห์ power/MDE

## Recommendations
1. **ทำ XD ก่อนอย่างอื่น** และแยกรายงานให้ชัดว่าเป็น gain นอกตัวภาพ วิธีนี้ทำให้ v7 "ชนะ B0" อย่างซื่อตรงและอธิบายได้ ถ้าผู้ประเมินต้องการ B0 ดิบ ก็ยังมีตัวเลขนั้นให้ดู
2. **ล็อก λ, ρ, variant ของภาพ และ seeds ก่อนแตะข้อมูลประเมิน** ใช้กริดหยาบและ equal-weight ensemble ห้ามปรับหลังดูผล
3. **บังคับ drift = 0** และตัดปันผลออกจาก label ตอน train
4. **ลงทุนกับภาพไร้ bounce เพียง 2 variant** ในฐานะการทดสอบสมมติฐานเชิงวิทยาศาสตร์ ("ถ้าตัด bounce ออก ภาพเหลือข้อมูลทิศทางไหม") ไม่ควรตั้งเป็นความหวังหลักที่จะชนะ B0
5. **ตั้งความคาดหวังในรายงาน** ว่าผลที่เป็นไปได้ของ spectrogram ≤0.5% ต่ำกว่า MDE ผล null ที่ออกแบบดีจึงเป็นผลลัพธ์ที่ยอมรับได้

## Caveats
- **หลักฐานแข็ง:** กลไก XD และวันที่/ยอดปันผลของ ADVANC 2025–2026, กฎแจ้งล่วงหน้า ≥14 วันของ SET, ภาษีหัก ณ ที่จ่าย 10%, เวลาซื้อขาย SET/TFEX, งาน shrinkage/combination และ MCS, งาน microstructure noise
- **หลักฐานปานกลาง/อนุมาน:** drop ratio ราว 0.9 ในไทย (ทฤษฎี + Anantarak เชิงคุณภาพ ไม่มีตัวเลขเผยแพร่), intraday momentum ในไทย (ไม่มีงานโดยตรง และเอเชียให้ผลปนกัน), การคำนวณ % ลด RMSE จาก XD และ n_eff ซึ่งเป็นการคำนวณคร่าว ๆ ด้วยราคาและความผันผวนโดยประมาณ ต้องคำนวณจริงจากข้อมูลของโปรเจกต์
- **การคาดเดา:** ประโยชน์ของ S50 futures/peers ณ 15:59, ผลของภาพไร้ bounce ต่อการทำนาย และสมมติฐานว่า label วัน XD ทำให้ training มี noise
- ยอดปันผลรวมของ KBANK เดือน เม.ย. 2026 คือ 12.00 บาท (ปันผลปกติ 10 บาท + ปันผลพิเศษ 2 บาท ตาม Kaohoon ซึ่งตรงกับประชาชาติและฐานเศรษฐกิจ) ส่วนยอด XD 19 ส.ค. 2026 ของ ADVANC คือ 8.69 บาทตาม StockAnalysis ("Aug 19, 2026 | 8.690 THB") ซึ่งตรงกับ Stock Events และ TradingView แต่ทั้งสามแหล่งเป็นแหล่งรอง ยังไม่ได้ตรวจกับประกาศ SET
- รอบค้นนี้ยังไม่ได้ตรวจงานปี 2023–2026 ที่ใช้ spectrogram/scalogram กับ CNN/ViT แล้วอ้างว่าชนะ random walk สำหรับราคาวันถัดไปอย่างมี out-of-sample test ที่เข้มงวด ควรถือว่าข้ออ้างแบบนั้นยังไม่ยืนยัน จนกว่าจะเห็นการเทียบกับ no-change พร้อม DM test

## Sources

1. [ADVANC proposes special dividend; Gulf and Singtel set for biggest payouts](https://www.nationthailand.com/business/corporate/40062146)
2. [KBANK Rises 2% as Broker Sees Positive Trajectory in 2025 amid Attractive Dividend Payout Ratio - KAOHOON INTERNATIONAL](https://www.kaohooninternational.com/markets/554313)
3. [KBANK Surges 2% after Announcing Robust Dividend Payout for 2H24 - KAOHOON INTERNATIONAL](https://www.kaohooninternational.com/markets/553352)
4. [Kasikornbank Public Co. Ltd (KBANK) Dividends](https://www.dividendmax.com/thailand/thailand-stock-exchange/financial-services/kasikornbank-public-co-ltd/dividends)
5. [date rights entitlement shareholders](https://www.set.or.th/en/listing/listed-company/simplified-regulations/disclosure/date-rights-entitlement-shareholders)
6. <https://digital.library.unt.edu/ark:/67531/metadc103283/>
7. [Related information](https://www.set.or.th/en/market/information/tax)
8. [Joint News, Attention Spillover,and Stock Returns](https://arxiv.org/pdf/1703.02715)
9. [Predicting Excess Stock Returns Out of Sample: Can Anything Beat the Historical Average?](https://ideas.repec.org/a/oup/rfinst/v21y2008i4p1509-1531.html)
10. [Predicting Excess Stock Returns Out of Sample: Can Anything Beat the](https://dash.harvard.edu/bitstreams/7312037c-4c39-6bd4-e053-0100007fdf3b/download)
11. [Singapore Management University](https://files01.core.ac.uk/download/pdf/13243654.pdf)
12. [EconPapers: The forecast combination puzzle: A simple theoretical explanation](https://econpapers.repec.org/RePEc:eee:intfor:v:32:y:2016:i:3:p:754-762)
13. [A Tale of Two Time Scales: Determining Integrated Volatility ...](https://galton.uchicago.edu/~mykland/paperlinks/Twoscales-090404.pdf)
14. [Ultra High Frequency Volatility Estimation with Dependent Microstructure Noise∗](http://www.princeton.edu/~yacine/depnoise.pdf)
15. [Microstructure Noise in the Continuous Case: The Pre-Averaging Approach ∗](https://public.econ.duke.edu/~get/browse/courses/201/spr10/DOWNLOADS/MicroStructureNoise/jacod_li_mykland_podolskij_vetter_2007.pdf)
16. [On the inference about the spectra of high-dimensional covariance matrix based on noisy observations-with applications to integrated covolatility matrix inference in the presence of microstructure noise](https://arxiv.org/pdf/1409.2121)
17. [Trading Procedure](https://www.set.or.th/en/market/information/trading-procedure/trading-hours)
18. [Trading Procedure](https://www.set.or.th/en/market/information/trading-procedure/opening-closing-price-calculation)
19. [Who trades at the close? Implications for price discovery and liquidity - ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S1386418123000502)
20. [Closing auctions: Nasdaq versus NYSE - ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0304405X21005092)
21. [SET50 Index Futures Contract Specification - TFEX : Thailand Futures Exchange](https://www.tfex.co.th/en/products/equity/set50-index-futures/contract-specification)
22. [TFEX News :TFEX to extend the afternoon trading hours, effective from March 25 - TFEX : Thailand Futures Exchange](https://www.tfex.co.th/en/market-data/news-and-notice/trading-notice/newsdetails?id=86865400&symbol=TFEX)
23. [Total Trading Value of Stocks and Bonds on 25 September 2026 by Investor Types - KAOHOON INTERNATIONAL](https://www.kaohooninternational.com/markets/591527)
24. [Market statistics - Investor type - The Stock Exchange of Thailand](https://www.set.or.th/en/market/statistics/investor-type)
25. [Does Realized Skewness Predict the Cross-Section of Equity Returns? - CBS Research Portal](https://research.cbs.dk/en/publications/does-realized-skewness-predict-the-cross-section-of-equity-return/)
26. [Does realized skewness predict the cross-section of equity returns? - ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0304405X15001257)
27. [A Simple Explanation of the Forecast Combination Puzzle](https://www.researchgate.net/publication/226652594_A_Simple_Explanation_of_the_Forecast_Combination_Puzzle)
28. [Simulating Claeskens et al. Explanation of the Forecast Combination Puzzle](https://rstudio-pubs-static.s3.amazonaws.com/220818_1715209f46224afcb89fd85fc490119a.html)
29. [Market Intraday Momentum∗ Lei Gao Iowa State University and Yufeng Han](https://assets.super.so/e46b77e7-ee08-445e-b43f-4ffd88ae0a0e/files/ee7dac49-530b-4950-b5d0-e0b5eee08f2e.pdf)
30. [The Model Confidence Set - Hansen - 2011 - Econometrica - Wiley Online Library](https://onlinelibrary.wiley.com/doi/abs/10.3982/ECTA5771)
