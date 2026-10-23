# งานวิจัยอ้างอิง V9

## Baltrušaitis, Ahuja และ Morency (2017)

[Multimodal Machine Learning: A Survey and Taxonomy](https://arxiv.org/abs/1705.09406)
จัดกรอบrepresentation/alignment/fusionและearly/latefusionในงานหลายmodalities
V9ประยุกต์เฉพาะแนวคิดfeaturefusionและdecisionfusion:
ภาพdailyกับภาพminuteเป็นสองviews/temporalresolutionsของราคา ไม่ใช่สองmodalitiesอิสระ
late50/50และdualCNNเป็นimplementationที่กำหนดสำหรับโจทย์นี้ ไม่ใช่reproductionของmodelจากpaper
paperไม่ยืนยันว่าจะทำนายคู่คี่หุ้นได้หรือถึง60%

## Cawley และ Talbot (2010)

[On Over-fitting in Model Selection and Subsequent Selection Bias in Performance Evaluation](https://www.jmlr.org/papers/v11/cawley10a.html)
อธิบายว่าการเลือกmodelเองก็overfitเกณฑ์validationได้ และทำให้performanceevaluationมีselectionbias
V9จึงจำกัดผู้สมัครล่วงหน้า เลือกด้วยchronologicalinnerfolds ไม่ใช้TRAINscoreหรือoutertableจูน
และยอมรับว่าDevelopmentเดิมถูกใช้วิจัยแล้ว ไม่อ้างว่าnestedfoldsทำให้มันกลับเป็นข้อมูลอิสระ
Testยังปิดและต้องได้อนุมัติแยกก่อนใช้รายงานสุดท้าย

## Loss และ spectrogram base

ใช้[เอกสารวิจัย V7](../preopen_spectrogram_v7/RELATED_WORK_TH.md)สำหรับCB-Focal/STFTbase
และ[V8method](../preopen_spectrogram_v8/METHOD_TH.md)สำหรับmaskedclockgrid/validsupport
ไม่เพิ่มlosssearchหรืออ้างว่าpaperเหล่านี้พิสูจน์การทำนายinteger-bahtparity

[BibTeX](references.bib) เก็บสองแหล่งเพิ่มเติมของV9 แหล่งlossเดิมยังอยู่กับV7
