# Task 3 EDA images

โฟลเดอร์นี้เก็บภาพ EDA จำนวน 14 ภาพของ Task 3 โดยภาพเชิงสำรวจคำนวณจาก
`train.parquet` เท่านั้น เพื่อป้องกันการใช้ข้อมูล `valid` หรือ `test` ชี้นำการเลือก feature
ก่อนถึงขั้นตอนประเมินผล ส่วน `13_split_overview_metadata.png` ใช้เฉพาะจำนวนแถวจาก Parquet
metadata และช่วงเวลาจาก config จึงไม่เปิดอ่านค่าใน `test` เช่นกัน

สร้างภาพใหม่จาก repository root ด้วยคำสั่ง:

```bash
python -m src.task3.versions1.eda_14_plots
```

หรือระบุโฟลเดอร์ปลายทางเอง:

```bash
python -m src.task3.versions1.eda_14_plots --output-dir src/task3/versions1/eda_images
```

การรันซ้ำจะ refresh เฉพาะไฟล์ PNG 14 ชื่อเดิมในโฟลเดอร์นี้

| ลำดับ | ไฟล์ | คำอธิบาย |
|---:|---|---|
| 1 | `01_close_history_train.png` | ราคาปิดของ KBANK และ ADVANC ตามเวลา |
| 2 | `02_ohlc_history_train.png` | Open, High, Low และ Close ตามเวลา |
| 3 | `03_volume_history_train.png` | ปริมาณการซื้อขายรายวัน |
| 4 | `04_moving_average_train.png` | ราคาปิดเทียบกับ trailing MA 7 และ 30 แถว |
| 5 | `05_daily_return_history_train.png` | ผลตอบแทนรายวันเป็นเปอร์เซ็นต์ |
| 6 | `06_close_distribution_train.png` | การกระจายตัวของราคาปิด |
| 7 | `07_daily_return_distribution_train.png` | การกระจายตัวของผลตอบแทนรายวัน |
| 8 | `08_close_boxplot_by_year_train.png` | ช่วงราคาและ outlier แยกตามปี |
| 9 | `09_volume_vs_close_train.png` | ความสัมพันธ์ระหว่าง volume กับราคาปิด |
| 10 | `10_correlation_heatmap_train.png` | Correlation ระหว่างตัวแปร OHLCV |
| 11 | `11_trading_gap_distribution_train.png` | วันปฏิทินระหว่างแถวซื้อขายติดกัน |
| 12 | `12_missing_values_train.png` | จำนวน missing values ของแต่ละคอลัมน์ |
| 13 | `13_split_overview_metadata.png` | จำนวนแถวและช่วงเวลาของ train/valid/test |
| 14 | `14_rolling_volatility_train.png` | ความผันผวน rolling 30 แถวของผลตอบแทน |

กราฟ `Actual vs Predicted` ยังไม่อยู่ในชุดนี้ เพราะโมเดลและ prediction artifact ของ Task 3
ยังไม่ถูกสร้าง กราฟดังกล่าวควรสร้างใน Phase 10 หลังเปิดค่า test ตาม protocol
