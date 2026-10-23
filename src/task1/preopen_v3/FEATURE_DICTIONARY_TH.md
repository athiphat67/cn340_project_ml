# คำอธิบาย Feature — Pre-open V3

Experiment วันที่ 2026-10-17 ใช้ชุด 8/10/12 ตัว อ่านสูตรและผลที่
[BALANCED_RESULTS_TH.md](BALANCED_RESULTS_TH.md). เป็น candidate pool 12 ตัว
แยกจากชุดเล็กและ candidate pool 54 ตัวรอบแรกด้านล่าง

Experiment ชุดเล็กใช้เฉพาะ `position_mod2_sin`, `position_mod2_cos` และ
`atr_baht_20` (ตัวที่สามเฉพาะ phase3) ดู [ผลทดลอง 2–3 features](COMPACT_RESULTS_TH.md)
รายการ 54 ตัวด้านล่างเป็น candidate pool ของรอบแรก ไม่ใช่จำนวน input ของรุ่นชุดเล็ก

`t` คือ session ที่ต้องการทำนาย, `C/O/H/L/V` คือ raw official daily close/open/high/low/volume.
`t-1` คือ session ซื้อขายก่อนหน้าจริงตาม session grid ไม่ใช่ลบหนึ่งวันปฏิทิน
ทุก rolling window ใช้เฉพาะ session ที่จบแล้วและเผยแพร่ก่อน deadline ของ `t`
รายการ machine-readable ที่ตรงกับ run อยู่ใน `feature_dictionary.csv` ของ output

## Position: 7 features

| ชื่อ | สูตร/ความหมาย | เหตุผล |
|---|---|---|
| `previous_close` | `C[t-1]` หน่วยบาท | ระดับราคาและการเปลี่ยนช่วง tick |
| `previous_integer_parity` | `floor(C[t-1]) % 2` | สถานะคู่/คี่ล่าสุดและ persistence baseline |
| `previous_fraction_baht` | `C[t-1] - floor(C[t-1])` | ราคาอยู่ตรงไหนภายในช่วงหนึ่งบาท |
| `distance_up_baht` | `1 - previous_fraction_baht` | ต้องขึ้นเท่าไรจึงข้ามไปจำนวนเต็มบาทถัดไป |
| `position_mod2_sin` | `sin(pi*C[t-1])` | แทนตำแหน่งราคาเป็นคาบสองบาทแบบต่อเนื่อง |
| `position_mod2_cos` | `cos(pi*C[t-1])` | ใช้คู่กับ sine เพื่อแทนตำแหน่งรอบคาบ |
| `two_baht_tick_band` | `1[C[t-1] >= 400]` | ระบุโครงสร้าง grid 2 บาท; ราคาอาจเปลี่ยนช่วงในวันเป้าหมายได้ |

ระยะขอบบาทเป็น proxy ทางคณิตศาสตร์ ไม่ใช่จำนวน tick ที่จะทำให้ label เปลี่ยนแน่นอน
เช่น ที่จำนวนเต็มบาท การลงเพียงเล็กน้อยทางคณิตศาสตร์จะเปลี่ยน parity แต่ราคาจริง
ยังต้องขยับตาม tick grid ของช่วงราคานั้น

## History: 7 features

| ชื่อ | สูตร/ความหมาย | เหตุผล |
|---|---|---|
| `odd_share_{5,20,60}` (3 ตัว) | ค่าเฉลี่ย `floor(C)%2` ของ N session ก่อนหน้า | สัดส่วนคลาสในประวัติระยะสั้นถึงกลาง |
| `switch_share_{5,20,60}` (3 ตัว) | ค่าเฉลี่ย `parity[d] != parity[d-1]` ย้อนหลัง N session | ความถี่การสลับคู่/คี่ |
| `previous_parity_switch` | `parity[t-1] != parity[t-2]` | วันก่อนมีการสลับ parity หรือไม่ |

history ทั้งหมดสร้างใหม่จากจำนวนเต็มบาท ไม่ใช้คอลัมน์ `target/previous_parity`
ที่ติดมากับ dataset ของงาน tick parity เดิม

## Dynamics: 21 features

| ชื่อ | สูตร/ความหมาย | เหตุผล |
|---|---|---|
| `return_{1,2,5,10,20}` (5 ตัว) | `C[t-1]/C[t-1-N] - 1` | การเคลื่อนไหวและแนวโน้มหลายระยะ |
| `previous_body` | `(C-O)/O` ของ session ก่อนหน้า | ทิศทางภายในวัน |
| `previous_range` | `(H-L)/C` ของ session ก่อนหน้า | ขนาดช่วงแกว่ง |
| `previous_close_location` | `(C-L)/(H-L)` ของ session ก่อนหน้า | ปิดใกล้ high หรือ low; flat bar เป็น missing |
| `previous_open_gap` | `O[t-1]/C[t-2]-1` | overnight gap ที่เกิดเสร็จแล้ว ไม่ใช่ราคาเปิดของวันเป้าหมาย |
| `volatility_{5,20,60}` (3 ตัว) | sample standard deviation ของ daily returns N ตัวล่าสุด | ความไม่แน่นอนของการเคลื่อนไหว |
| `ma_distance_{5,20,60}` (3 ตัว) | `C/mean(C,N)-1` ณ session ก่อนหน้า | ระดับราคาเทียบกับแนวโน้ม |
| `atr_baht_{5,20,60}` (3 ตัว) | ค่าเฉลี่ย `max(H-L,abs(H-Cprev),abs(L-Cprev))` N session | ขนาดการแกว่งหน่วยบาทเทียบกับขอบ label |
| `boundary_distance_atr_{5,20,60}` (3 ตัว) | `min(fraction,1-fraction)/ATR_N` | อยู่ใกล้ขอบบาทเพียงใดเทียบกับขนาดการเคลื่อนไหวปกติ |

## Liquidity: 6 features

| ชื่อ | สูตร/ความหมาย | เหตุผล |
|---|---|---|
| `relative_volume_{5,20,60}` (3 ตัว) | `V/mean(V,N)` ณ session ก่อนหน้า | กิจกรรมซื้อขายเทียบประวัติของหุ้นตัวเอง |
| `previous_log_volume` | `log(1+V[t-1])` | ลดความต่างของ scale |
| `previous_zero_volume` | `1[V[t-1]==0]` | แยกเหตุการณ์ไม่มี volume จากค่าหาย |
| `previous_illiquidity` | `1e8*abs(return_1)/(C*V)` ของวันก่อน | proxy การขยับราคาต่อมูลค่าซื้อขายโดยประมาณ; ไม่ใช่ order-book liquidity |

ใช้ daily volume จากแหล่ง official ที่เลือกเท่านั้น ตัวหารศูนย์เป็น missing
ไม่ใช้ MT5 tick volume เป็นจำนวนหุ้นซื้อขายจริง

## Context: 6 features

| ชื่อ | สูตร/ความหมาย | เหตุผล |
|---|---|---|
| `target_weekday_sin` | `sin(2*pi*weekday/5)` | weekday ที่รู้ล่วงหน้า (Monday=0) |
| `target_weekday_cos` | `cos(2*pi*weekday/5)` | จับคู่กับ sine |
| `calendar_gap_days` | จำนวนวันปฏิทินจาก session ก่อนหน้า | ระยะข้อมูลเก่าหลังเสาร์อาทิตย์/วันหยุด |
| `other_stock_return_1` | return 1 session ของหุ้นหลักอีกตัว | สภาพแวดล้อมราคาที่ตรวจแหล่ง raw ได้ |
| `other_stock_return_5` | return 5 sessions ของหุ้นหลักอีกตัว | context หลายวัน |
| `other_stock_volatility_20` | volatility 20 sessions ของหุ้นหลักอีกตัว | ความผันผวนของหุ้นประกอบ |

ADVANC ใช้ KBANK เป็น other stock และกลับกัน นี่เป็น two-stock context
ไม่ใช่ตัวแทนภาค BANK/ICT หรือ SET index ที่ผ่านการพิสูจน์แล้ว

## Intraday: 7 optional features

ใช้เฉพาะ complete observed bars 09:55–15:45 ของ session ก่อนหน้า ต้องมีอย่างน้อย
30 แท่งและมีแท่งในช่วง 30 นาทีท้ายก่อน 15:45 ไม่มีการเติมนาทีที่หาย

| ชื่อ | สูตร/ความหมาย | เหตุผล |
|---|---|---|
| `intraday_return_observed` | `last_close / first_open - 1` | ทิศทางช่วงข้อมูลที่สังเกตได้ |
| `intraday_range_observed` | `(max(high)-min(low))/last_close` | ช่วงแกว่งที่สังเกตได้ |
| `intraday_realized_vol_observed` | `sqrt(sum(diff(log(close))^2))` | ความผันผวนตามลำดับแท่งที่มีข้อมูล |
| `intraday_return_last30` | `last_close / first_open - 1` ใน `(15:15,15:45]` | การเคลื่อนไหวช่วงท้ายของ cutoff เดิม |
| `intraday_last30_coverage` | จำนวนแท่งใน `(15:15,15:45]` หาร 30 | ความครบของข้อมูลช่วงนั้น |
| `intraday_staleness_minutes` | นาทีจาก last bar end ถึง 15:45 | ความเก่าของแท่งล่าสุด |
| `intraday_observed_bars` | จำนวนแท่งที่สังเกตได้ | บอกความหนาแน่นของข้อมูล |

Realized volatility นี้มีช่องว่างระหว่าง observations และอาจรวมการกระโดดข้ามพักกลางวัน
จึงไม่อ้างว่าเป็นความผันผวนจากนาทีที่ครบทุกนาทีหรือมีเวลาห่างเท่ากัน
หาก summary ของ session ใดหาย ใช้ training median ตามนโยบายเดียวกับ validation

## วิธีตัดสินว่าจะเก็บตัวไหน

candidate pool รวม 54 ตัว; daily-only 47 ตัว ทุก profile ใช้วันที่ประเมินเดียวกัน
ก่อน fit แต่ละ fold เติม missing ด้วย training median, ตัด constant, ตัด redundancy
ที่ absolute correlation >=0.98 แล้วใช้ ANOVA ranking เลือกไม่เกิน 24 ตัว
เมื่อจำนวนยังเกินขีดจำกัด ทั้ง selector และ scaler ไม่เห็น validation labels

มีสูตรและเหตุผลรองรับเป็นเพียงเงื่อนไขเริ่มต้นของการทดลอง Feature ที่ดูสมเหตุผล
อาจไม่มี predictive signal สำหรับ parity ได้ ผลรอบแรกยังไม่แสดงความได้เปรียบชัดเจน
จึงต้องแยก candidate pool, final retained features และ feature ที่พิสูจน์แล้วออกจากกัน
