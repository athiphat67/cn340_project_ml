# V8: แผนทดลองที่ตรึงก่อนฝึก

## ขอบเขตและข้อสมมติ

ผู้ใช้อนุมัติ 21 ตุลาคม 2026 ให้สมมติ raw MT5 เป็นเวลาไทยสำหรับงานวิจัย
สถานะ **PROVISIONAL / NOT LIVE** ไม่ใช่ยืนยัน server timezone จาก metadata
`source_timezone=null` แม้ provider จะตั้ง `timezone_verified=true`
ไม่เปลี่ยน target `floor(raw official daily close in baht) % 2` หรือ cutoff ก่อน08:30
Asia/Bangkok และไม่เปลี่ยน Development/Test boundary 2026-06-12
ข้อมูลราคาถูกกรองด้วย Arrow ก่อน pandas ทั้ง daily และ intraday

เริ่มด้วยปี2021ขึ้นไปเท่านั้น ข้อขัดแย้งราคาก่อน2021ยังไม่ปิด
M1/M5 Parquet ของผู้ใช้เป็น input; CSV ไม่ใช้และยังไม่ตรวจ value-equivalence กับ Parquet
M5 ตรวจ OHLC เทียบการ aggregate M1 ทุก bucket ในช่วงที่ใช้ เป็นแหล่งเดียวกัน
ไม่ถือเป็นจำนวนวันฝึกเพิ่ม ข้อมูลราคาใหม่หลัง sealed boundary ไม่ถูกอ่านหรือประเมิน
raw input ไม่ถูกแก้ไข และ hash ทั้งไฟล์เป็นเพียงการตรวจ bytes ไม่ใช่ประเมินราคา Test

## ผู้สมัครสามตัวและสัญญาณ

1. `daily_control`: V7 Class-Balanced Focal เดิมทุกขั้นตอน ต้องสร้าง OOF probabilities
   เทียบ V7 ได้ทั้ง800symbol-days ภายใน1e-15 ไม่เลือกใหม่จากคะแนนเก่า
2. `prior_m1`: ภาพจากเส้นทางราคา M1 ของ previous official session เท่านั้น
3. `prior_m1_m5`: encoder ร่วมกันสองภาพ M1 และ M5 แล้วเฉลี่ย embedding ที่มี support

ใช้สัญญาณสี่ช่อง: `10000*log(C_t/C_(t-1))`, `10000*log(H_t/L_t)`,
`sin(pi*(C_t mod 2))`, `cos(pi*(C_t mod 2))`
return แสดงการเคลื่อนราคา; range แสดงการแกว่ง; sin/cos รักษาตำแหน่งราคาบนวงรอบสองบาท
ซึ่งสอดคล้องกับขอบเปลี่ยน parity ไม่ใช่ label ของวันเป้าหมาย
ใช้เฉพาะราคา ไม่ใช้ broker volume แทน SET shares ไม่ใช้ราคาหรือ feature ของวันเป้าหมาย
ไม่มี raw numerical bypass เข้า classifier

## Clock grid, mask และ extraction

grid คงที่09:55..16:40 เป็นช่วง timestamp ที่พบใน source ไม่ใช่ยืนยันเวลาเปิด/ปิดตลาด
เก็บ lunch break และทุกช่องว่างไว้ ไม่เอา last N rows มาเรียกว่า N minutes
M1: Hann STFT N8 hop2, M5: N4 hop1; เลือกสั้นอย่างมีเหตุผลจากความขาดช่วงที่ audit ก่อนหน้า
ไม่ค้นขนาด FFT จาก outer score ความถี่มีหน่วย cycles/bar (M1/M5 ต่างกัน) ไม่ใช่ Hz
ไม่มี padding/centering/detrending หน้าต่างเรียงตาม clock จากซ้ายไปขวา

M1 support ต้องมี bar ปัจจุบันและก่อนหน้าติดกันสำหรับ return
M5 support เลือกแบบอนุรักษนิยม: bucket ปัจจุบันและก่อนหน้าต้องมี M1 ครบ5รายการ
partial M5 ยังเก็บอยู่ ไม่เรียก OHLC นั้นว่าผิด การไม่มีแถวอาจเป็น no-trade หรือ feed หาย
ที่ยังแยกไม่ได้ แต่ไม่เติมราคาเพื่อสร้างสัญญาณที่ดูต่อเนื่อง
STFT frame valid ก็ต่อเมื่อสัญญาณครบทุก bar ใน window รวม predecessor ที่ return ต้องใช้
วันที่ไม่มี valid frame ยังอยู่ใน cohort ใช้ learned intercept ไม่ลบทิ้งเพื่อเพิ่มคะแนน

fit signal mean/std เฉพาะ valid observations ของ TRAIN แล้วแปลงเป็น log-power,
asinh(real), asinh(imag) รวม12spectral channels fit image mean/std เฉพาะ valid TRAIN pixels
ทุกขั้นตอน fit ใหม่เฉพาะ early-train เมื่อเลือก epoch และ full training prefix เมื่อ refit
invalid pixels เป็นศูนย์หลัง normalize พร้อม mask แยก ไม่ใช่การเติมราคา

## CNN และการฝึก

ต่อยอด V4 compact CNN: conv3x3 สองชั้น width4 GELU dropout0.25
mask หลังทุก conv และ masked ordered pooling3frequency x3time รวม latest clock frame
crop ภาพแต่ละ resolution ก่อน convolution ไม่ให้ frequency padding/จุดต่อภาพกลายเป็น pattern
mask ใช้ควบคุม support ไม่ใช่ numeric bypass; all-empty day เป็น learned output bias
M1+M5 ใช้น้ำหนัก encoder ร่วมกัน ไม่เพิ่มจำนวน network parameters
daily และ minute channel count ต่างกัน จึงไม่ใช่ capacity-matched feature-only attribution

CB-Focal gamma2 beta0.999 จาก V7; alpha/count fit TRAIN ของรอบนั้นเท่านั้น
optimizer, early-tail unweighted BCE, min-run12/patience12, max100epochs,
สาม seeds340/341/342 และ probability averaging คงเดิม
ไม่เลือก seed ไม่ปรับ threshold จาก0.5 และไม่บังคับสัดส่วนคำตอบ
tiny32-example memorization/gradient เป็น TRAIN-only diagnostics ไม่ใช่ Accuracy ทำนายอนาคต

## การประเมินและการตัดสิน

cohort เดิม1,197eligibleexamples/หุ้น; outer4fold x100วัน; inner2fold x60วัน; gap1session
400outer dates/หุ้น: 2024-10-11..2026-06-11 ไม่ลดวันเมื่อ minute support ไม่พอ
เลือกด้วย inner Accuracy, Balanced Accuracy, registered order ตาม V4
ต้องมี recallทั้งสองclass>0, BAcc>50%, Accuracy>majority ที่ fit แยกแต่ละ inner train
หากไม่มีผู้ผ่าน ให้None ไม่เติม constant fallback ไม่รายงาน selected เฉพาะ fold ที่ผ่าน
primary selected Accuracy มีได้เมื่อครบ4foldผ่านทั้งหมด; otherwise null

รายงานทุก fixed candidate ครบ400วันพร้อม Accuracy, Balanced Accuracy, confusion,
Odd recall, AUC, seed variability และ baseline majority_train / previous parity / alwaysEven
ดู outer score หลังทั้งสองหุ้นฝึก inner/outer/final refit ครบแล้วเท่านั้น
bootstrap paired10-session blocks1000repeats เป็น descriptive interval บน Development
ที่ถูกใช้วิจัยหลายรอบ ไม่ใช่ independent confirmation ไม่จูนต่อจากตารางผลรอบนี้
ไม่เลือกชุดส่งอัตโนมัติ ไม่แตะ sealed Test ไม่รับประกัน60% และไม่ commit/push

งานวิจัยและข้อจำกัดการประยุกต์ใช้ดู [V7 related work](../preopen_spectrogram_v7/RELATED_WORK_TH.md)
V8 เป็น masked short-time-image adaptation ไม่ใช่การ reproduce architecture ทั้งหมดใน paper
