# Task 3 v3 — Economic-Mechanism Research Note

สถานะ: research note สำหรับใช้ร่าง protocol หัวข้อ 2; **ไม่ใช่หลักฐานว่ากลไกเกิดขึ้นแล้วใน
KBANK หรือ ADVANC**

ขอบเขต: official close ของ SET, ช่วงจากราคาฐานล่าสุดที่ใช้ได้เวลา `15:50` ถึง closing
auction เวลา `16:35–16:40`, และ feature ที่สรุปจาก OHLC ก่อน cutoff เท่านั้น

## 1. ข้อสรุปที่แนะนำ

กลไกที่ defensible ที่สุดไม่ใช่คำกล่าวว่า “ราคามี momentum เสมอ” แต่คือ:

> ก่อนปิดตลาดอาจยังมี **latent information/demand state** ที่การปรับราคาและการส่งคำสั่งยัง
> ไม่เสร็จสิ้น สถานะนี้อาจต่อเนื่องผ่านช่วง continuous trading ที่เหลือและเข้าสู่ closing
> auction จึงทำให้ conditional distribution ของ official closing gap ขึ้นกับข้อมูลก่อน cutoff
> ได้ หาก state สะท้อนการค่อย ๆ ดูดซับข่าว การแบ่งคำสั่ง หรือ directional demand จะคาดหวัง
> continuation; หาก state สะท้อน temporary price pressure และการรับ inventory ของผู้ให้
> สภาพคล่อง จะคาดหวัง reversal กลไกทั้งสองอาจสลับกันตาม regime และ OHLC เป็นเพียง noisy,
> lossy proxy ของ state ดังกล่าว ไม่ใช่ order imbalance โดยตรง

ข้อความนี้สอดคล้องกับกลไก microstructure ที่มีหลักฐานภายนอก แต่ส่วนที่อ้างว่า state ดังกล่าว
ทำนาย `KBANK`/`ADVANC` ใน horizon ของ v3 ยังคงเป็น **สมมติฐานที่ต้อง falsify แบบ out-of-sample**

## 2. สิ่งที่ยืนยันได้จากกติกา SET

- SET ใช้ continuous automated order matching ถึง `16:30` จากนั้นเป็น pre-close call
  auction และสุ่มเวลาคำนวณราคาปิดระหว่าง `16:35–16:40` ([SET trading hours][set-hours]).
- ระหว่าง `16:30` ถึงเวลาสุ่มปิด สมาชิกส่งคำสั่งเพิ่มได้แต่คำสั่งยังไม่จับคู่ ราคาปิดจึงไม่ใช่
  เพียง last trade ก่อน `16:30` ระบบเลือก auction price ที่ทำให้ปริมาณซื้อขายได้มากที่สุด;
  หากเสมอกันใช้ minimum imbalance และจากนั้นใช้แรงกดดันฝั่ง buy/sell เป็น tie-breaker
  ([SET closing-price calculation][set-auction]).
- สำหรับ v3 ราคาฐานล่าสุดคือ close ของแท่ง label `15:40` ซึ่งสมบูรณ์เวลา `15:50` ดังนั้น
  price-to-official-close horizon คือ `45–50` นาที: continuous trading อีก 40 นาที แล้วตามด้วย
  closing auction 5–10 นาที นี่เป็น horizon ของราคา ไม่ใช่การอ้างว่าราคาคงที่ถึง `15:59`.

ผลโดยตรงคือ random-walk baseline ไม่ใช่ identity: official close เกิดจากคำสั่งใหม่หลัง
`15:50` และกลไก auction ที่ต่างจาก last-transaction rule อย่างไรก็ดี การที่ราคามีโอกาสเปลี่ยน
ไม่ได้แปลว่าทิศทางคาดการณ์ได้

## 3. หลักฐานภายนอก: price discovery, flow persistence และ continuation

### 3.1 Gradual information incorporation

Kyle แสดงในโมเดล sequential auction ว่า informed trader เลือกกระจายการซื้อขายตามเวลาและราคา
ค่อย ๆ เปิดเผยข้อมูลผ่าน aggregate order flow ([Kyle 1985][kyle]). นี่เป็นฐานทฤษฎีสำหรับ
gradual price discovery แต่ไม่ใช่ผลทดสอบกับ SET หรือ horizon 45–50 นาทีโดยตรง

ข้อมูลจริงสนับสนุนว่าราคาในช่วงสั้นสัมพันธ์กับ order-flow state: Cont, Kukanov และ Stoikov
นิยาม order-flow imbalance จาก market orders, limit orders และ cancellations ที่ best bid/ask
และพบความสัมพันธ์เชิงเส้นกับ price change ในหุ้น NYSE 50 ตัว โดยความชันแปรผกผันกับ market
depth ([Cont et al. 2014][cont]). ข้อค้นพบนี้รองรับช่องทาง “แรงซื้อขายกระทบราคา” แต่ไม่ได้
รับรองว่า OHLC สามารถ recover order flow ได้

### 3.2 Late-day continuation

Gao et al. พบว่า first-half-hour market return ทำนาย last-half-hour return ในทิศเดียวกันทั้ง
in-sample และ out-of-sample สำหรับ SPY และ ETF ที่ซื้อขายมากอีก 10 กอง; ผลแรงขึ้นในวัน
volatility/volume สูง งานเสนอ infrequent portfolio rebalancing และ late-informed trading เป็น
คำอธิบายที่สอดคล้องกับข้อมูล ([Gao et al. 2018][gao]).

Baltussen et al. พบ continuation จาก return ของวันไปยัง 30 นาทีสุดท้ายใน futures มากกว่า 60
สัญญาหลาย asset classes และเชื่อมส่วนหนึ่งกับ directional hedging demand; การเคลื่อนไหวส่วนนี้
กลับทิศในวันถัด ๆ ไป ([Baltussen et al. 2021][baltussen]). หลักฐานนี้ทำให้ continuation เป็น
สมมติฐานที่สมเหตุผล แต่ underlying และโครงสร้างตลาดต่างจากหุ้นไทยรายตัวอย่างมีนัยสำคัญ

ผล intraday momentum ไม่ได้ universal แม้ในเอเชียแปซิฟิก: งาน ETF ใน China, Hong Kong,
Japan, Singapore และ South Korea พบผลหลักใน China/Japan, อ่อนใน South Korea และไม่พบใน
Hong Kong/Singapore ([Limkriangkrai et al. 2023][apac]). จึงห้ามยก evidence ต่างประเทศมา
ประกาศว่า SET ต้องมี continuation

## 4. หลักฐานภายนอก: temporary price pressure, liquidity provision และ reversal

Official close เป็น market-clearing price ของ order pool เฉพาะช่วงปิด จึงอาจมีทั้ง permanent
information component และ temporary liquidity component:

- Jegadeesh และ Wu ใช้ข้อมูล closing-auction imbalance ของ Nasdaq/NYSE พบ price impact และ
  temporary component ที่ค่อย ๆ reverse ใน 3–5 วัน ([Jegadeesh and Wu 2022][jegadeesh-wu]).
- Bogousslavsky และ Muravyev พบว่า auction imbalance information มีส่วนใน price discovery แต่
  closing-price deviation มี informativeness ต่ำและมัก reverse ข้ามคืน; passive ownership
  สัมพันธ์กับ auction volume มากกว่า pre-auction volume ([Bogousslavsky and Muravyev
  2023][bogousslavsky-muravyev]).

สองงานนี้เป็นหลักฐานตลาดสหรัฐ ไม่ใช่ SET และ reversal ที่วัดหลังปิดไม่เท่ากับ reversal ระหว่าง
`15:50` ถึง official close อย่างไรก็ตาม งานเหล่านี้ยืนยันว่าราคา auction อาจรวม temporary
price pressure ดังนั้นการ pre-register เฉพาะ positive momentum จะตัดกลไกคู่แข่งที่สำคัญออก
อย่างไม่มีเหตุผล

## 5. หลักฐานที่เฉพาะกับประเทศไทย/SET

หลักฐาน SET ที่พบสนับสนุนว่าความสัมพันธ์ order flow–return มีอยู่และอาจไม่เป็นเส้นตรงหรือ
ทิศเดียว แต่ยังไม่ทดสอบโจทย์ v3 โดยตรง:

- Visaltanachoti และ Luo ใช้ intraday data ของหุ้น SET 418 ตัว ช่วง 1996–2003 และ interval
  30 นาที พบความสัมพันธ์ผกผันระหว่าง lagged order imbalance กับ current return และผลฝั่ง
  excess sell ต่อ future return แรงกว่าฝั่ง excess buy โดยเฉพาะช่วงวิกฤต
  ([Visaltanachoti and Luo 2009][visaltanachoti-luo]). นี่สนับสนุน competing hypothesis แบบ
  contrarian/asymmetric ไม่ใช่หลักฐานเฉพาะ closing auction หรือหุ้นสองตัวในปี 2021–2026
- Tirapat และ Chiarawongse ใช้ SET transaction data ปี 1999–2003 แบ่ง 5-minute interval พบ
  contemporaneous price impact เป็นบวกเมื่อ net buy imbalance และเป็นลบเมื่อ net sell
  imbalance; ในบาง normal-market cases ผลหลัง largest retail buy imbalance กลับเป็นลบ
  ([official SET-hosted working paper][tirapat-chiarawongse]). เอกสารระบุว่า preliminary จึงใช้
  เป็น supporting evidence ไม่ใช่ฐานข้อสรุปหลัก
- Likitapiwat ใช้ proprietary SET order/deal files ปี 2009–2011 พบการแบ่งคำสั่งขนาดใหญ่เป็น
  คำสั่งย่อยและ clustering ของคำสั่งฝั่งเดียวกัน รวมทั้งการตอบสนองของ algorithmic traders ต่อ
  return, volatility และ liquidity ([CMRI/SET Working Paper 1/2016][likitapiwat]). นี่ทำให้
  flow persistence เป็นกลไกที่ plausible ใน SET แต่ sample เก่าและไม่ได้ทดสอบ closing gap
- Shastri, Shastri และ Sirodom พบจากข้อมูล SET รุ่นเก่าว่าราคาปรับเพียงบางส่วนจาก transaction
  หนึ่งสู่อีก transaction หนึ่ง ([Shastri et al. 1995][shastri]). ใช้ได้เพียงเป็น historical
  evidence ของ gradual adjustment ไม่ใช่หลักฐาน current predictability

ไม่พบ primary study ที่ทดสอบโดยตรงว่า OHLC ก่อน `15:59` ทำนาย official closing gap ของ
`KBANK` และ `ADVANC` ใน market regime ปัจจุบัน ดังนั้นผลนี้ต้องถือเป็น open empirical question

## 6. ทำไม OHLC เป็นเพียง lossy proxy

Order-flow imbalance ในงาน microstructure ต้องมีอย่างน้อย order side และขนาดของ market/limit
orders/cancellations หรือ signed trades; SET auction price เองขึ้นกับ valid orders, executable
volume และ remaining imbalance. ในทางกลับกัน OHLC เก็บเพียงราคาเปิด สูง ต่ำ และปิดของช่วงเวลา
โดยทิ้งลำดับ trade, side, size, bid/ask depth, cancellations, ATC orders และ indicative auction
imbalance ทั้งหมด

จึงมี order paths จำนวนมากที่ให้ OHLC ชุดเดียวกันแต่มี latent demand และ closing outcome ต่างกัน
mapping จาก order book ไป OHLC เป็น many-to-one และย้อนกลับไม่ได้ ข้อความที่อนุญาตคือ:

- `return`, `range`, `close location` และความต่อเนื่องของแท่งราคาเป็น **price-path proxies**
  ของผลกระทบสุทธิและ market state;
- OHLC **ไม่ใช่** order flow, order imbalance, liquidity หรือ informed trading measure;
- หากโมเดลชนะ baseline จะพิสูจน์เพียง conditional predictability จาก price-path proxies ไม่ได้
  identify causal channel ระหว่าง information, inventory, hedging และ auction imbalance

## 7. สมมติฐานและ null ที่ pre-register ได้

ให้

\[
y_{s,t}=P^{close}_{s,t}-L_{s,t},\qquad
\widehat y^{RW}_{s,t}=0,\qquad
\widehat P^{RW}_{s,t}=L_{s,t},
\]

โดย `L` คือราคาล่าสุดที่ผ่าน point-in-time gate และปกติคือราคา `15:50` ส่วน
\(y\) เป็น arithmetic closing gap หน่วยบาทเพื่อให้ null ตรงกับ `RMSE_raw` บนราคาที่ส่งจริง
หาก implementation ทดลอง log-gap target เพิ่มเติม จุดพยากรณ์ของ random walk ยังคงเป็นศูนย์
แต่ห้ามใช้ conditional mean บน log gap แทน null ของ squared price loss โดยไม่ปรับ loss/weight
ให้ตรงกับ prediction contract

### 7.1 Primary operational null

- สำหรับ primary squared price loss: \(H_0:E[y_{s,t}\mid F_t]=0\).
- สำหรับ absolute-loss diagnostic: \(H_0:\operatorname{Median}(y_{s,t}\mid F_t)=0\).
- ในเชิง model selection: candidate ที่ตรึงไว้ไม่มี out-of-sample loss ต่ำกว่า
  last-eligible-price random-walk baseline ตาม practical และ statistical gates ที่ protocol
  กำหนดไว้ล่วงหน้า

การ reject null ต้องมาจาก chronological out-of-sample evidence เท่านั้น ไม่ใช่ coefficient หรือ
feature importance ใน full sample

### 7.2 Directional sub-hypotheses

ต้องนิยาม windows และ thresholds จาก training data ก่อนเปิด validation:

1. **Continuation regime:** late pre-cutoff return และ close-location-in-range มีความสัมพันธ์
   ทิศเดียวกับ \(y\); ความสัมพันธ์คาดว่าแรงขึ้นเมื่อ pre-cutoff range/realized variability สูง
   ซึ่งเป็น regime proxy ของการมาถึงของข้อมูลหรือ directional demand ที่ยังไม่เสร็จ
2. **Reversal regime:** หลัง extreme late move/high-range state ความสัมพันธ์ของ late return กับ
   \(y\) อาจกลับเครื่องหมายจาก temporary pressure/liquidity provision; pre-register sell-side
   interaction แยกจาก buy-side เพราะหลักฐาน SET ในอดีตพบ asymmetry
3. **Auction-noise implication:** เมื่อไม่มี order book/auction imbalance ความสามารถทำนายควร
   จำกัด; large residuals ที่ auction ไม่ขัดกับกลไก และห้ามอธิบายย้อนหลังว่าเป็น “unexpected
   imbalance” โดยไม่มีข้อมูล direct imbalance

Continuation เป็น primary economic channel; reversal เป็น pre-specified competing channel ไม่ใช่
คำอธิบายย้อนหลัง โมเดล nonlinear อาจเรียน regime mixture ได้ แต่คำอธิบายเชิงกลไกจะยอมรับก็ต่อเมื่อ
signed effects จาก diagnostic model แบบง่ายที่ตรึงไว้มีทิศทางและความเสถียรตาม sub-hypothesis อย่างน้อยหนึ่งข้อ
บน out-of-sample folds

### 7.3 Falsification criteria

ถือว่ากลไก v3 **ไม่ผ่านหลักฐานยืนยัน** หากเกิดข้อใดข้อหนึ่ง:

- ไม่มี candidate ผ่านเกณฑ์ improvement เหนือ \(\widehat P^{RW}=L\) บน OOF/confirmation;
- continuation และ reversal effects ที่ pre-register ไว้ไม่เสถียรข้าม fold, symbol หรือ
  schedule regime และผลรวมกระจุกในวันจำนวนน้อย;
- gain หายไปเมื่อใช้ train-only thresholds/transforms, เมื่อรายงานแยก `KBANK`/`ADVANC`, หรือ
  เมื่อแยก normal days ออกจาก extreme/short-session days;
- placebo/negative-control features ให้ผลพอ ๆ กับ causal price-path features หรือผลที่แข็งแรง
  ต้องพึ่งข้อมูลหลัง cutoff;
- model ชนะด้วย price loss แต่ไม่แสดงความสัมพันธ์ OOS ที่สอดคล้องกับ directional hypotheses;
  กรณีนี้รายงานได้ว่าเป็น predictive model แต่ห้ามอ้างว่าระบุกลไก microstructure สำเร็จ

## 8. ถ้อยคำแนะนำสำหรับ protocol หัวข้อ 2

> **Economic hypothesis.** ณ เวลาที่ feature สุดท้ายพร้อมใช้ ราคาอาจยังไม่สะท้อน latent
> information and demand state ทั้งหมด เพราะการดูดซับข้อมูล การแบ่งคำสั่ง และความต้องการซื้อขาย
> อาจต่อเนื่องตลอด continuous session ที่เหลือและเข้าสู่ SET closing auction ซึ่งกำหนด official
> close จาก executable volume และ order imbalance ภายใต้ persistent state คาดว่า pre-cutoff
> price path จะสัมพันธ์กับ closing gap ในทิศ continuation; ภายใต้ temporary price-pressure state
> ความสัมพันธ์อาจเป็น reversal และ asymmetric สมมติฐานนี้ใช้ OHLC return/range/close-location
> เป็น lossy price-path proxies เท่านั้น ไม่ถือเป็น direct measures ของ order flow, liquidity หรือ
> private information และไม่อ้างว่าเกิดขึ้นใน KBANK/ADVANC จนกว่าจะผ่าน chronological
> out-of-sample tests เหนือ last-eligible-price random-walk baseline

## 9. Claim-to-source mapping

| Claim | Primary source | ขอบเขตที่อนุญาตให้อ้าง |
|---|---|---|
| SET continuous session, pre-close และ random close `16:35–16:40` | [SET trading hours][set-hours] | current official market rule |
| SET closing price มาจาก maximum executable volume/minimum imbalance/pressure tie-break | [SET auction rule][set-auction] | current official calculation rule |
| Informed trader อาจกระจายคำสั่งและราคาเปิดเผยข้อมูลตามเวลา | [Kyle 1985][kyle] | theory; ไม่ใช่ SET test |
| Short-horizon price change สัมพันธ์กับ direct OFI และ market depth | [Cont et al. 2014][cont] | 50 NYSE stocks; OFI ไม่ใช่ OHLC |
| Early/day return อาจทำนาย last-half-hour return แบบ continuation | [Gao et al. 2018][gao]; [Baltussen et al. 2021][baltussen] | ETFs/futures; ไม่ใช่ Thai single stocks |
| Intraday momentum ไม่ universal ใน APAC | [Limkriangkrai et al. 2023][apac] | ETFs 5 APAC markets; Thailand ไม่อยู่ใน sample |
| Closing-auction pressure มี temporary component/reversal | [Jegadeesh and Wu 2022][jegadeesh-wu]; [Bogousslavsky and Muravyev 2023][bogousslavsky-muravyev] | Nasdaq/NYSE; ไม่ใช่ SET |
| SET order imbalance–return relation เคยมี contrarian และ sell-side asymmetry | [Visaltanachoti and Luo 2009][visaltanachoti-luo] | SET 1996–2003, 30-minute intervals; ไม่ close-specific |
| SET intraday imbalance มี contemporaneous impact และบาง post-event reversal | [Tirapat and Chiarawongse 2008][tirapat-chiarawongse] | preliminary SET transaction study, 1999–2003 |
| SET เคยมี same-side order clustering/order splitting | [Likitapiwat 2016][likitapiwat] | SET 2009–2011; ไม่ close-specific |
| SET prices เคยแสดง partial transaction-to-transaction adjustment | [Shastri et al. 1995][shastri] | historical SET evidence |
| OHLC เป็น lossy proxy และ v3 predictability ยังไม่พิสูจน์ | inference จากนิยามข้อมูลและ sources ข้างต้น | **project hypothesis**, ไม่ใช่ sourced empirical fact |

## Primary sources

[set-hours]: https://www.set.or.th/en/market/information/trading-procedure/trading-hours
[set-auction]: https://www.set.or.th/en/market/information/trading-procedure/opening-closing-price-calculation
[kyle]: https://doi.org/10.2307/1913210
[cont]: https://doi.org/10.1093/jjfinec/nbt003
[gao]: https://doi.org/10.1016/j.jfineco.2018.05.009
[baltussen]: https://doi.org/10.1016/j.jfineco.2021.04.029
[apac]: https://doi.org/10.1016/j.pacfin.2023.102086
[jegadeesh-wu]: https://doi.org/10.1016/j.jfineco.2021.12.003
[bogousslavsky-muravyev]: https://doi.org/10.1016/j.finmar.2023.100852
[visaltanachoti-luo]: https://doi.org/10.1080/09603100802599522
[tirapat-chiarawongse]: https://media.set.or.th/common/research/871.pdf
[likitapiwat]: https://media.set.or.th/common/research/686.pdf
[shastri]: https://doi.org/10.1016/0927-538X(95)00004-5
