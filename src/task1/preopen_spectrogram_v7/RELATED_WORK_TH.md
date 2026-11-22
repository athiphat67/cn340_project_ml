# งานวิจัยและการประยุกต์ — V7

ตรวจแหล่งต้นฉบับวันที่21ตุลาคม2026 อ้างอิงพร้อมนำเข้าที่[references.bib](references.bib)
เอกสารนี้ตรึงก่อนฝึก ไม่เขียนสมมติฐานย้อนหลังตามผลทดลอง

## งานที่เกี่ยวข้องและขอบเขตการนำมาใช้

| งานต้นฉบับ | โจทย์เดิม | การใช้ในโครงการนี้ |
|---|---|---|
| Jia,Gao,Deng(2022), *Stock Market Prediction Based on Time-frequency Analysis and Convolutional Neural Network*, J.Phys.:Conf.Ser.2224,012017 | Shanghai Composite,ทำนายการเปลี่ยนราคาและวัดMAE | แรงจูงใจให้ทดสอบfrequency emphasisด้วยgatesที่เรียนจากTrain ไม่ทำซ้ำfilter bankหรือpreweightsเดิม |
| Lin et al.(2017), *Focal Loss for Dense Object Detection*, ICCV,2980–2988 | ตรวจจับวัตถุ,foreground/backgroundไม่สมดุลมาก | binary focal loss,ตรึงgamma2 เพื่อเทียบกับBCE |
| Cui et al.(2019), *Class-Balanced Loss Based on Effective Number of Samples*, CVPR,9268–9277 | visual recognitionแบบlong-tailed | น้ำหนักจากจำนวนตัวอย่างTrainแต่ละคลาส แล้วประกอบกับfocal loss |
| Yao et al.(2019), *STFNets: Learning Sensing Signals from the Time-Frequency Perspective with Short-Time Fourier Neural Networks*, WWW | จำแนกสัญญาณIoT/sensors | เหตุผลประกอบการใช้หลายความละเอียดเวลา–ความถี่ที่มีอยู่แล้ว ไม่อ้างว่าCNNเดิมคือSTFNet |
| Bailey et al.(2017), *The Probability of Backtest Overfitting*, J.Comput.Finance20(4),39–69 | ความเสี่ยงเลือกผลดีที่สุดจากbacktestหลายครั้ง | ตรึงผู้สมัคร,รายงานทุกตัว,แยกDevelopmentที่ใช้ซ้ำจากTestอิสระ ไม่ได้คำนวณPBO/CSCV |

## แหล่งอ่านที่ตรวจจริง

1. Jia:[DOI/ผู้ตีพิมพ์](https://doi.org/10.1088/1742-6596/2224/1/012017),
   [ข้อความฉบับบทความที่เผยแพร่ซ้ำ](https://www.researchgate.net/publication/360106977_Stock_Market_Prediction_Based_on_Time-frequency_Analysis_and_Convolutional_Neural_Network)
   อ่านเนื้อหาบทความต้นฉบับที่mirror ส่วนpublisherถูกrobotsจำกัด ไม่ถือว่าResearchGate
   เป็นผู้วิจัยหรืออ้างบทสรุปของบุคคลอื่นแทนpaper ระบุDOIต้นฉบับเสมอ
2. Lin:[CVF proceedings](https://openaccess.thecvf.com/content_iccv_2017/html/Lin_Focal_Loss_for_ICCV_2017_paper.html),
   [ต้นฉบับHTML §3](https://arxiv.org/html/1708.02002v2)
3. Cui:[CVF proceedings](https://openaccess.thecvf.com/content_CVPR_2019/html/Cui_Class-Balanced_Loss_Based_on_Effective_Number_of_Samples_CVPR_2019_paper.html),
   [ต้นฉบับHTML §4](https://arxiv.org/html/1901.05555v1)
4. Yao:[ต้นฉบับHTML §3](https://arxiv.org/html/1902.07849v1),
   [DOI](https://doi.org/10.1145/3308558.3313426)
5. Bailey:[ต้นฉบับจากเว็บผู้เขียน](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf),
   [รายการตีพิมพ์ของผู้เขียน](https://www.davidhbailey.com/dhbpapers/)
   ไฟล์preprintแก้ไข2015 ส่วนรายการjournalตีพิมพ์2017 จึงแยกปีทั้งสองให้ชัด

## สูตรที่ประยุกต์จริง

ให้p=sigmoid(z),p_t=pเมื่อy=1และ1-pเมื่อy=0:

- BCE: `-log(p_t)`
- Focal: `-(1-p_t)^gamma * log(p_t)` ตามLin Eq.4,ไม่ใช้alpha0.25ของRetinaNet
- CB-Focal: `alpha_y * Focal`; `E_n=(1-beta^n)/(1-beta)`,
  `alpha_y`แปรผกผันกับE_nและnormalizeให้alpha_even+alpha_odd=2 ตามCui §4/Eq.13

เป็นbinary one-logit adaptation ไม่ใช่การทำซ้ำmulti-class benchmarksหรือobject detector
เลือกgamma2เหมือนกันทั้งสองตัวเพื่อแยกผลของน้ำหนักคลาส;beta0.999ตรึงก่อนทดลอง
จำนวนnคือtraining labelsของfitนั้น ไม่ใช้validation/testและไม่ตีความว่าเป็นจำนวน
ตัวอย่างอิสระทางสถิติ เพราะ60-session windowsทับกัน

frequency_gate_bceใช้gatesบวก3ย่าน:ต่ำกว่า0.125,0.125..<0.25,0.25..0.5
cycles/session คำนวณ`3*softmax(a)`เริ่ม1/1/1 แล้วเรียนผ่านgradientของTrainเท่านั้น
นี่คือข้อเสนอประยุกต์ของโครงการ ไม่ใช่ค่าหรือarchitectureที่Jiaทดสอบโดยตรง
gateคูณnormalized Fourier-image channels ไม่ใช่raw physical power และไม่ใช่
หลักฐานความสำคัญเชิงเหตุผลของตลาด เพราะชั้นCNNอาจชดเชยน้ำหนักกันได้

## สิ่งที่paperไม่ได้พิสูจน์ให้เรา

ไม่มีงานข้างต้นพิสูจน์ว่าfloor(raw closing price)%2ของADVANC/KBANKทำนายก่อน08:30
ได้60% ผลMAE,detection APหรือsensor accuracyเทียบตรงกับAccuracyของเราไม่ได้
คลาสจริงใน400วันเดิมคือ53/47 ไม่ใช่long-tailรุนแรงแบบงานต้นฉบับ จึงอาจไม่ได้
ประโยชน์จากclass weighting และfocalอาจเน้นnoiseมากขึ้น ต้องให้ผลควบคุมตอบ

V7ใช้ข้อมูลรายวันที่เคยadmitแล้วเท่านั้น เพื่อไม่ข้ามคำตอบtimezoneของV6ที่ยังค้าง
early stoppingใช้unweightedBCEเหมือนกันทุกตัว;innerเลือกตามกติกาV4เดิม
ทุกตัวทำนายครบ400วัน แม้ผลไม่ดี ไม่บังคับจำนวนคำตอบคี่ ไม่เปลี่ยนtarget/cutoff
และไม่เพิ่มการค้นหาหลังเห็นouter scores งานนี้จึงเป็นcontrolled adaptations
บนDevelopmentที่ใช้ซ้ำ ไม่ใช่replicationหรือindependent confirmation
