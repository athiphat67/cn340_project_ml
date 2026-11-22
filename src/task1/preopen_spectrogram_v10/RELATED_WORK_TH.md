# งานวิจัยและเอกสารต้นทาง — V10

อ่านต้นฉบับ22ตุลาคม2026 ใช้เพื่อกำหนดการทดลอง ไม่ใช่หลักฐานว่าADVANC/KBANKคู่คี่ทำนายได้

1. Srivastava et al. (2014), *Dropout: A Simple Way to Prevent Neural Networks from Overfitting*,
   [JMLR](https://jmlr.org/papers/v15/srivastava14a.html).
   ใช้แนวคิดสุ่มปิดunitsเพื่อลดการพึ่งพากัน;V8มีdropoutแล้ว
   V10เปรียบเทียบ.25กับ.40หนึ่งfactor ไม่อ้างว่าpaperกำหนด.40หรือรับประกันผลหุ้น
2. Lin et al. (2017), *Focal Loss for Dense Object Detection*,
   [ต้นฉบับ](https://arxiv.org/abs/1708.02002).
   lossลดน้ำหนักeasyexamplesเพื่อเน้นhardexamplesในงานobjectdetection
   V10ใช้CB-Focalเดิมเป็นcontrolและทดสอบunweightedBCEบนM1
   การเน้นnoisy/hardexamplesอาจไม่ช่วยเป็นสมมติฐาน ไม่ใช่ข้อสรุปว่าFocalทำให้เกิดoverfittingในข้อมูลนี้
   BCEรายวันเคยลองV7แล้ว;รอบนี้เปลี่ยนinputเป็นM1จึงเป็นmatchedcomparisonใหม่ ไม่เรียกBCEว่าเทคนิคใหม่
3. Loshchilov & Hutter (2019), *Decoupled Weight Decay Regularization*,
   [ต้นฉบับ](https://arxiv.org/abs/1711.05101).
   AdamWมีweightdecayแยกจากadaptivegradientupdate;reuseoptimizerที่มีอยู่แล้ว
   เปรียบเทียบ.02กับ.05 ไม่อ้างว่าpaperระบุค่าที่เหมาะกับงานนี้
4. Cawley & Talbot (2010), *On Over-fitting in Model Selection and Subsequent Selection Bias in Performance Evaluation*,
   [JMLR](https://jmlr.org/papers/v11/cawley10a.html).
   ใช้เหตุผลเรื่องoverfittingของselectioncriterion:ตรึง7candidates/budget,innerselection,outerreportครบ
   nestedselectionไม่ได้ลบoptimismจากการเห็นDevelopmentเดิมในหลายรอบวิจัย
   ต้องมีindependentconfirmationภายหลัง ไม่เปิดsealedTestมาค้นparameters
5. MetaQuotes, *copy_rates_range — Python Integration*,
   [เอกสารทางการ](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py).
   อธิบายUTCของPythonAPI แต่ไฟล์ที่ได้รับมาจากCSVexportไม่ระบุtimezone
   จึงใช้เป็นรายการหลักฐานที่ต้องขอเพิ่ม ไม่ใช้ตัดสินว่าCSVนี้เป็นUTCหรือเลื่อนเวลาอัตโนมัติ

การตัดช่องpower/phaseและsin/cosเป็นablationของV8ที่ออกแบบสำหรับงานนี้
ไม่ใช่การทำซ้ำpublishedstockparitybenchmark และไม่มีpaperข้างต้นรับรองAccuracy60%
บรรณานุกรมเครื่องอ่าน: [references.bib](references.bib)
