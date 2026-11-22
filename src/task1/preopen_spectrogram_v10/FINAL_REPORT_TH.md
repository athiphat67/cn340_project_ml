# รายงานฉบับส่งงาน: Spectrogram CNN สำหรับทำนายคู่–คี่ราคาปิดหุ้น

รุ่นงาน: V10 — `task1-preopen-spectrogram-v10-controlled-m1`

หุ้น: ADVANC และ KBANK

วันที่เลือกส่งรายวิชา: 23 ตุลาคม 2026
สถานะ: **COURSEWORK CHOICE / PROVISIONAL / NOT LIVE**

## บทคัดย่อ

งานนี้ศึกษาการจำแนกคู่–คี่ของจำนวนเต็มบาทของราคาปิดหุ้น ADVANC และ KBANK โดยต้องทำนายก่อนเวลา 08:30 น. ของวันเป้าหมาย ใช้เฉพาะข้อมูลที่ทราบได้ก่อนเวลานั้น สัญญาณราคานาทีของวันซื้อขายก่อนหน้าถูกแปลงเป็นภาพเวลา–ความถี่ด้วย Short-Time Fourier Transform (STFT) แล้วป้อนเข้า Convolutional Neural Network (CNN) ขนาดเล็ก มีการ Normalize โดยเรียนรู้ค่าจากชุดฝึกเท่านั้น และประเมินตามลำดับเวลา

V10 เปรียบเทียบวิธีฝึกและการลดสัญญาณ 7 แบบที่กำหนดก่อนเริ่มทดลอง ผู้ใช้เลือกนำรุ่น `m1_no_parity` ของ ADVANC และ `prior_m1` ของ KBANK เป็นชุดส่งรายวิชา ได้ Accuracy บน Development 400 วันต่อหุ้นเท่ากับ 54.50% และ 56.00% ตามลำดับ ตัวเลขนี้เป็นผลคำทำนายแบบ out-of-fold ของแต่ละผู้สมัคร ไม่ใช่ Test อิสระหรือคะแนนจากการทำนายข้อมูลฝึกด้วยโมเดลสุดท้าย

ผลทดลองยังไม่ถึงเป้าหมาย 60% และไม่ผ่านเกณฑ์คัดเลือกอัตโนมัติครบทุกช่วงเวลา การเลือกส่งรายวิชาจึงไม่ใช่การยืนยันว่าโมเดลพร้อมใช้งานจริง งานยังมีข้อจำกัดเรื่องการเอียงตอบคู่ ความผันผวนตามช่วงเวลา overfitting และหลักฐาน timezone ต้นทาง

## 1. โจทย์และนิยามเป้าหมาย

ให้ `C_d` เป็นราคาปิด official แบบ raw/unadjusted หน่วยบาทของวันซื้อขาย `d` กำหนด

```text
y_d = floor(C_d) % 2
0 = Even / คู่
1 = Odd / คี่
```

| ราคาปิด | จำนวนเต็มบาทที่ใช้ | คำตอบ |
|---:|---:|---|
| 150.25 | 150 | คู่ |
| 151.50 | 151 | คี่ |
| 506.00 | 506 | คู่ |

ไม่มีการปัดทศนิยมขึ้นหรือหารด้วย tick size เพื่อสร้าง label เวลา 08:30 น. คือ deadline ของงานนี้ ไม่ใช่คำกล่าวอ้างว่าเป็นเวลาเปิดซื้อขายจริงของ SET ห้ามใช้ open/high/low/close หรือสัญญาณหลังเริ่มวันเป้าหมายมาเป็น feature

## 2. ข้อมูลและการควบคุมคุณภาพ

ใช้ official daily master สำหรับ label ปฏิทินและการจับคู่วันก่อนหน้า ส่วนภาพ CNN ใช้ราคาจาก M1 ของวันซื้อขายก่อนหน้า M5 ที่ได้รับเป็นการ aggregate จาก M1 จึงใช้ตรวจความสอดคล้อง ไม่ถือเป็นข้อมูลอิสระหรือ input เพิ่มใน V10

| รายการ | ADVANC | KBANK |
|---|---:|---:|
| Daily sessions ในช่วงที่รับเข้าทดลอง | 1,316 | 1,316 |
| M1 rows ในช่วงเดียวกัน | 337,889 | 356,854 |
| ตัวอย่างรายวันที่ผ่าน warmup/cohort rules | 1,197 | 1,197 |
| วันประเมิน Development | 400 | 400 |
| วันจริงคู่ / คี่ ในช่วงประเมิน | 212 /188 | 212 /188 |

ช่วงข้อมูลที่รับเข้าโมเดลคือ 2021-01-04 ถึง 2026-06-11 แม้ไฟล์ที่ได้รับจะครอบคลุมยาวกว่านั้น ข้อมูลตั้งแต่ 2026-06-12 เป็น sealed Test และไม่ใช้ฝึก ประเมิน หรือจูนรอบนี้ ตัวกรองวันที่ถูกส่งเข้า Arrow ก่อนแปลงเป็น pandas; การอ่าน bytes ทั้งไฟล์เพื่อ SHA-256 ไม่ใช่การนำ label หลัง boundary มาประเมิน

การตรวจประกอบด้วย checksum, duplicate/key/order, OHLC bounds, bar duration, previous-session join และการตรวจว่า bar พร้อมก่อน deadline ไม่แก้ข้อมูลดิบ ไม่ forward-fill ราคา ไม่ interpolate ข้ามช่วงพัก และไม่ลบวันประเมินที่ไม่มี spectral support เพื่อเพิ่มคะแนน

การตรวจข้อมูลเก่าก่อนปี 2021 พบวันราคานาทีอยู่นอก daily high/low 11 วันสำหรับ ADVANC และ 6 วันสำหรับ KBANK อีกทั้งวัน 2017-05-05 จับคู่ daily master ไม่ได้ทั้งสองหุ้น จึงยังไม่เพิ่มข้อมูลเก่าเข้า Train ไม่สรุปว่า source ใดผิดหรือเป็นวันหยุดโดยไม่มีหลักฐานเพิ่ม

## 3. สัญญาณ Feature extraction และ Normalization

ใช้สัญญาณจากวันซื้อขายก่อนหน้า ดังนี้ โดย `c_t`, `h_t`, `l_t` เป็นราคาของแท่งนาทีในวันก่อนหน้า

| สัญญาณ | สูตร | เหตุผลในการทดลอง |
|---|---|---|
| `log_return_bps` | `10000 * log(c_t / c_(t-1))` | การเปลี่ยนราคาที่ลดผลของระดับราคาตั้งต้น |
| `log_range_bps` | `10000 * log(h_t / l_t)` | การแกว่งราคาภายในแท่ง |
| `position_mod2_sin` | `sin(pi * (c_t mod 2))` | ตำแหน่งราคาแบบคาบสองบาท |
| `position_mod2_cos` | `cos(pi * (c_t mod 2))` | ประกอบกับ sine เพื่อเก็บตำแหน่งในคาบ |

return ต้องมีแท่งที่สังเกตได้ติดกันจริง support mask ของ V8 ถูกคงเดิมทุก ablation เพื่อให้เปลี่ยนเฉพาะปัจจัยที่ระบุ ช่วงที่ไม่มีข้อมูลไม่ถูกบีบมาชนกันและไม่สร้างราคาใหม่

ADVANC รุ่นส่งใช้เฉพาะ return/range ส่วน KBANK คงทั้ง 4 สัญญาณ สัญญาณ sin/cos เป็นราคาวันก่อน ไม่ใช่ label ราคาปิดวันเป้าหมาย การตัดออกไม่เปลี่ยนนิยามคู่–คี่ของงาน

### 3.1 การแปลงเป็นภาพ

ใช้ periodic Hann STFT ขนาดหน้าต่าง 8 นาทีและ hop 2 นาที ไม่มี padding หรือ centering บนกริดเวลา 09:55–16:40 ตาม contract ที่ตรึงไว้ แต่ละสัญญาณให้ภาพ log-power, asinh(real) และ asinh(imaginary) แล้วเพิ่ม support mask

- ADVANC: 2 สัญญาณ ×3 spectral components +1 mask = **7×5×200**
- KBANK: 4 สัญญาณ ×3 spectral components +1 mask = **13×5×200**

ความถี่เป็น cycles/minute ไม่ใช่ Hz ภาพหลายหน้าต่างในหนึ่งวันไม่ได้เพิ่มจำนวน label อิสระให้เป็นหลายร้อยตัวอย่างต่อวัน

### 3.2 การ Normalize

คำนวณค่าเฉลี่ยและส่วนเบี่ยงเบนมาตรฐานของสัญญาณจาก valid support ใน Train แล้วจึงคำนวณสถิติภาพจาก valid pixels ใน Train ของรอบเดียวกัน ใช้ std floor ตาม config ไม่ใช้ Validation/Test มาหาค่าสเกล

ในช่วงเลือก epoch ใช้ normalizer ที่ fit เฉพาะ early-Train หลังเลือก epoch แล้วจึง fit normalizer ใหม่บน Train prefix เต็มและ refit network จากศูนย์ ภาพที่ invalid ถูกตั้งเป็นศูนย์หลัง Normalize และ mask ถูกบังคับใช้หลัง convolution/pooling ด้วย

## 4. โมเดลและการฝึก

ใช้ masked 2D CNN เดิมจาก V8: convolution 3×3 สองชั้น, width4, GELU, dropout และ masked frequency/time pooling ก่อน linear head หนึ่ง logit ไม่มีการ bypass ภาพด้วย raw numerical features

| รายการ | ADVANC | KBANK |
|---|---|---|
| Candidate ID ที่เลือกส่ง | `m1_no_parity` | `prior_m1` |
| Trainable parameters ต่อ seed | 417 | 633 |
| Input signals | return/range | return/range/sin/cos |
| Seeds ที่เฉลี่ย | 340,341,342 | 340,341,342 |

ใช้ Class-Balanced Focal Loss เดิม gamma2, beta0.999 โดยนับคลาสจาก Train labels ของ fit นั้นเท่านั้น น้ำหนัก effective-count ของสองคลาสถูก normalize ให้รวมเป็น2 ไม่ใช้สัดส่วนคลาสจาก Validation/Test

ค่าฝึกหลัก: AdamW learning rate0.001, weight decay0.02, dropout0.25, batch256, gradient clipping1, maximum100epochs, patience12 และ min-delta0.0001 ช่วง early-tail15% ขั้นต่ำ60แถวและ gap1 session ใช้ unweighted BCE เลือก epoch ไม่ใช้ Accuracy รอบนอก

หลังเฉลี่ย sigmoid scores ของทั้ง3seeds ใช้ threshold0.5 โดยไม่เลือก seed หรือ threshold จากผลที่ชนะ sigmoid จาก Focal Loss ไม่ถูกถือว่าเป็น probability ที่ calibrated แล้วโดยอัตโนมัติ

## 5. วิธีประเมินและความหมายของการเลือกส่ง

ใช้ nested chronological evaluation: outer4×100วัน ช่วง 2024-10-11 ถึง 2026-06-11; inner2×60วันภายใน Train prefix และ gap1 session เดิม เลือกผู้สมัครจาก inner evidence เท่านั้น

เกณฑ์เดิมกำหนดให้ recall ทั้งสองคลาสมากกว่า0, Balanced Accuracy มากกว่า50% และ Accuracy ชนะ majority ที่ fit จาก inner Train หากไม่มีผู้ผ่านคืน None ต้องผ่านครบ4 outer folds จึงมี primary selected Accuracy

V10 ได้ผู้ผ่านเพียง3/4foldsทั้งสองหุ้น จึงคง **primary selected Accuracy=null** และไม่มี statistical/live promotion การเลือกชุดส่งโดยผู้ใช้วันที่23ตุลาคม2026เป็นการเลือกเพื่ออธิบายและส่งรายวิชา แยกจากผล gate ที่บันทึกไว้เมื่อ22ตุลาคม2026 ไม่แก้ manifest/คะแนนย้อนหลังให้กลายเป็นผ่าน

ไฟล์โมเดลสุดท้าย refit บน Development ที่อนุญาตครบ1,197ตัวอย่างต่อหุ้นถึง2026-06-11 ใช้สำหรับเก็บรุ่นส่ง ไม่ใช่โมเดลแต่ละ fold ที่สร้าง OOF scores ห้ามนำโมเดลสุดท้ายย้อนทำนายข้อมูลฝึกแล้วอ้างคะแนนนั้นเป็น54.50%/56.00%

## 6. ผลทดลองครบ7แบบ

| การเปลี่ยนจาก M1 control | ADVANC Accuracy | KBANK Accuracy |
|---|---:|---:|
| Control เดิม | 52.75% | 56.00% |
| Unweighted BCE | 52.00% | 55.25% |
| ลด width4→2 | 52.50% | 53.00% |
| Weight decay0.05 | 52.75% | 56.00% |
| Dropout0.40 | 51.25% | 54.25% |
| Power-only | 52.25% | 52.50% |
| ตัด sin/cos | 54.50% | 51.75% |
| ตอบคู่ทุกวัน | 53.00% | 53.00% |

### 6.1 ผลของผู้สมัครที่เลือกส่ง

| Metric | ADVANC `m1_no_parity` | KBANK `prior_m1` |
|---|---:|---:|
| Accuracy | 54.50% | 56.00% |
| Balanced Accuracy | 52.47% | 54.40% |
| ROC AUC | 0.5218 | 0.5068 |
| จริงคู่ ทายคู่ (TN) | 183 | 172 |
| จริงคู่ ทายคี่ (FP) | 29 | 40 |
| จริงคี่ ทายคู่ (FN) | 153 | 136 |
| จริงคี่ ทายคี่ (TP) | 35 | 52 |
| ทายคี่ทั้งหมด/400 | 64 | 92 |
| Odd recall | 18.62% | 27.66% |

ทั้งสองโมเดลไม่ตอบคู่ตลอดทั้ง400วัน แต่ยังเอียงตอบคู่ ADVANC รุ่นนี้มี Odd recall ลดจาก M1 control34.04% เป็น18.62% แม้ Accuracy เพิ่ม1.75จุดเปอร์เซ็นต์ จึงไม่อ้างว่าทำนายคี่เก่งขึ้น คะแนน54.50%ยังเท่ากับ fixed fusion ใน V9 ไม่ใช่คะแนนสูงสุดใหม่

paired10-session block bootstrap1,000ครั้งให้ส่วนต่าง ADVANC no-parity เทียบ M1เดิม +1.75pp ช่วง95% [−2.50,+5.25] และเทียบตอบคู่ทุกวัน +1.50pp ช่วง [−2.25,+5.00] ส่วน KBANK control เทียบตอบคู่ทุกวัน +3.00pp ช่วง [−2.76,+7.75] ทุกช่วงนี้คร่อมศูนย์และเป็น descriptive intervals บน Development ที่ใช้ซ้ำ ไม่ยืนยันผลเหนือ baseline อย่างมั่นคง

## 7. Overfitting และข้อค้นพบที่ไม่ควรละเลย

| หุ้น/แบบ | เฉลี่ย Train Accuracy | outer Validation | Train−Validation |
|---|---:|---:|---:|
| ADVANC M1เดิม | 59.99% | 52.75% | +7.24pp |
| ADVANC รุ่นส่ง | 53.81% | 54.50% | −0.69pp |
| KBANK รุ่นส่ง | 58.35% | 56.00% | +2.35pp |
| KBANK width2 | 50.89% | 53.00% | −2.11pp |

Train เป็น resubstitution diagnostic และค่าเฉลี่ยของ4 Train prefixes ที่ทับซ้อนกัน ไม่ใช่ตัวอย่างทดสอบอิสระ gap ที่ติดลบไม่ได้พิสูจน์ว่าไม่มี overfitting เพราะความยากและสัดส่วนคลาสของแต่ละช่วงเวลาเปลี่ยนได้

ADVANC รุ่นส่งมี gap บวกสูงสุดลดจาก control17.09pp เหลือ4.74pp แต่ fold สุดท้ายยังตอบคู่ตลอด100วันและได้ Accuracy50% ส่วน KBANK control บาง fold มี Train64.46% เทียบ Validation48% (gap16.46pp) จึงยังมี generalization problem

KBANK width2 มี gap เล็กแต่ตอบคู่ตลอด400วัน ตัวอย่างนี้แสดงว่าการลดความจุโมเดลหรือทำให้ gap แคบไม่เท่ากับแก้ปัญหาหรือเพิ่มทักษะพยากรณ์ จึงไม่ใช้รุ่นนี้เป็นชุดส่ง

## 8. การตรวจ leakage และหลักฐานความทำซ้ำได้

ตรวจ Train-only normalization/class weights, previous-session cutoff, future/target-price poisoning, future-label poisoning, masked-value invariance และ label-free inference รวมทั้งการ reconstruct final normalizers จาก Train เท่านั้น

ผลตรวจ artifact verifier: **PASS** —70candidate-prefix scores,140innerfits,56outerfits,14finalmodelrecords,10negativecontrols,64metricrows,25,600predictionrows และ196Train–Validationgaprows ไม่มี fit warnings ที่บันทึกไว้

M1 control ตรง V8 ครบ800symbol-days ด้วย max difference0.0 ภายใน tolerance1e-15 และ class decisions ตรงทุกวัน ตรวจเพิ่มเติมพบว่า final control weights/normalizers ทั้งสองหุ้นตรง V8 ทุก tensor/array แหล่งโค้ด/config/method/references/tests ที่ตรึงไว้114รายการและ generated artifacts90รายการไม่เปลี่ยน

การทดสอบที่บันทึกในรอบทดลองผ่าน95รายการ แยก V10ใหม่17,V9เดิม18,V8เดิม18,V8verification5,V7เดิม17,V4เดิม20 ส่วนผลการตรวจเอกสารส่งงานรอบนี้บันทึกในคู่มือ โดยไม่อ้างว่าได้ติดตั้งและทดสอบครบทุกเครื่องหรือทุกระบบปฏิบัติการ

negative control สลับเฉพาะ Train labels5ครั้งต่อหุ้น โดย held-out labelsคงเดิมและฝึก fixed20epochs ได้ held-out mean Accuracy44.33% สำหรับ ADVANC และ51.33% สำหรับ KBANK บน60วันของ inner fold ที่กำหนด นี่เป็น diagnostic ไม่ใช่ formal permutation test หรือการรับรองว่าปราศจาก leakage/memorization ทุกชนิด

## 9. งานวิจัยที่นำมาประยุกต์

| งานต้นฉบับ | การใช้ในโครงการ | ขอบเขตข้อกล่าวอ้าง |
|---|---|---|
| Lin et al.(2017), Focal Loss | ลดน้ำหนักตัวอย่างที่ทายง่ายใน objective | เดิมทดสอบ object detection ไม่ใช่หุ้นคู่–คี่ |
| Cui et al.(2019), Class-Balanced Loss | น้ำหนักจาก effective count ของ Train แต่ละคลาส | ไม่ได้ทำให้ windows ที่ทับกันกลายเป็นข้อมูลอิสระ |
| Srivastava et al.(2014), Dropout | ทดลอง0.25เทียบ0.40 | ค่าที่เหมาะกับข้อมูลนี้ต้องทดลอง ไม่ใช่ข้อสรุปจาก paper |
| Loshchilov & Hutter(2019), AdamW | ใช้ decoupled weight decay เดิมและทดสอบค่ามากขึ้น | เพิ่ม decay ไม่รับประกัน Accuracy ดีขึ้น |
| Cawley & Talbot(2010), Selection bias | ตรึงผู้สมัคร ใช้ inner selection และรายงานทุกแบบ | ไม่ลบ optimism จากการเห็น Development เดิมซ้ำ |

แหล่งต้นฉบับ: [Lin](https://arxiv.org/abs/1708.02002), [Cui](https://arxiv.org/abs/1901.05555), [Srivastava](https://jmlr.org/papers/v15/srivastava14a.html), [Loshchilov & Hutter](https://arxiv.org/abs/1711.05101), [Cawley & Talbot](https://jmlr.org/papers/v11/cawley10a.html)

สูตรและรายละเอียดการประยุกต์อยู่ใน [V10 related work](RELATED_WORK_TH.md) และ [V7 related work](../preopen_spectrogram_v7/RELATED_WORK_TH.md) ไม่มี paper เหล่านี้พิสูจน์ว่า ADVANC/KBANK ตาม target นี้จะทำนายก่อน08:30ได้60%

## 10. ข้อจำกัดและข้อสรุป

1. ผลทั้งหมดเป็น Development ที่ใช้วิจัยซ้ำ ยังไม่มี independent Test score และเป้าหมาย60%ยังไม่บรรลุ
2. raw MT5 source timezone ไม่มี metadata อิสระ แม้ไฟล์ถูกติดป้าย Asia/Bangkok; การสมมติเวลาไทยได้รับอนุมัติสำหรับงาน provisional เท่านั้น
3. เวลาที่ official EOD พร้อมในอดีตถูกสมมติเป็น18:00 ไม่ใช่หลักฐาน publication-time หรือข้อมูลทุก vintage
4. ความเอียงตอบคู่ class collapse บาง fold และความผันผวนระหว่าง seeds ยังไม่ถูกแก้หมด
5. SHA-256 และ tests ยืนยันเฉพาะคุณสมบัติที่ตรวจ ไม่ใช่พิสูจน์ว่าไม่มี leakage ทุกกรณี
6. โค้ดปัจจุบันเป็น historical research pipeline ยังไม่มี live/CSV prediction service ที่ตรวจรับแล้ว; path/input/reference artifacts ผูกกับเครื่องที่ทำการทดลอง

งานนี้ส่งมอบกระบวนการทดลองที่อธิบายและตรวจย้อนกลับได้ พร้อมผลบวกและผลลบ โดยไม่เปลี่ยน target หรือเปิด Test เพื่อให้คะแนนสูงขึ้น ขั้นต่อไปควรยืนยัน timezone/การ export และสะสางข้อมูลเก่า ก่อนออกแบบการยืนยันผลด้วยข้อมูลที่ยังไม่เคยใช้ตัดสินใจ

## เอกสารประกอบและความหมายของสถานะ

- [คู่มือใช้งานและคำสั่ง commit/push](COURSEWORK_HANDOFF_TH.md)
- [ผลทดลองฉบับเต็ม ณ22ตุลาคม2026](RESULTS_TH.md)
- [วิธีที่ตรึงก่อนฝึก](METHOD_TH.md)
- [README รุ่นส่ง](README.md)

`RESULTS_TH.md` และ manifest เดิมบันทึกว่า ณวันทดลองยังไม่ได้เลือกส่ง; เอกสารฉบับนี้บันทึกการเลือกของผู้ใช้ในวันถัดมา ไม่เปลี่ยน primary Accuracy=null,เกณฑ์วิจัย,Test boundary หรือ evidence hashes เดิม ไม่มีการฝึกใหม่หรือแก้โมเดลเพื่อจัดรายงานฉบับนี้
