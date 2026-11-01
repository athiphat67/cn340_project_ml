# การส่งต่อและคำสั่ง Git

## สิ่งที่ต้องส่ง

1. Branch `task2-evening/Plan` ในrepository `athiphat67/cn340_project_ml`
2. [FINAL_REPORT_TH.md](FINAL_REPORT_TH.md) และ [คู่มือ](README.md)
3. ZIP `outputs/task2/evening-submission-20261101.zip` แยกต่างหาก

Gitมีโค้ด/config/tests/คู่มือและsummaryเล็ก ๆ ส่วนweights/data/feature examples/
historical predictionsอยู่ในignored outputsตามกฎrepository ไม่ใช้`git add -f`
ZIPขนาดประมาณ1MB ต้องเก็บคู่กับsourceของbranchนี้เพราะjoblibอ้างอิงPython classes
อย่าย้ายเฉพาะjoblibไปเครื่องอื่นโดยไม่มีsource/dependenciesตรงกัน

โค้ดเดิมที่นำมามีเฉพาะimport dependenciesของV10/V16 พร้อมsourcehash
ไฟล์ใต้Task1ที่เพิ่มเป็นshared encoder/preprocessing dependenciesที่เดิมไม่มีบนmain
ไม่ได้พางานทดลองTask1ที่ยังไม่commit,raw data,Task3,หรือ V22–V25มารวมในชุดนี้
ไม่เปลี่ยนTask1ไฟล์เดิมของmain

## รับงานบนเครื่องใหม่

รันในโฟลเดอร์ที่ต้องการสร้างcheckoutใหม่ ชื่อ `cn340-task2-evening` ต้องยังไม่มี:

```powershell
git clone --single-branch --branch task2-evening/Plan https://github.com/athiphat67/cn340_project_ml.git cn340-task2-evening
Set-Location -LiteralPath '.\cn340-task2-evening'
py -3.11 -m venv outputs/task2/evening-submission-env/.venv
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m pip install -r src/task2/evening_submission/requirements.txt
```

นำZIPไปวางที่rootของcheckout แล้วแตกไฟล์:

```powershell
Expand-Archive -LiteralPath '.\evening-submission-20261101.zip' -DestinationPath '.\outputs\task2'
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m src.task2.evening_submission verify --package outputs/task2/evening-submission-20261101
& .\outputs\task2\evening-submission-env\.venv\Scripts\python.exe -m src.task2.evening_submission results --package outputs/task2/evening-submission-20261101
```

ใช้เฉพาะZIPที่ได้รับจากเจ้าของงานและเทียบSHA256ที่แจ้งไว้ เนื่องจากjoblibเป็นPython serialization
การverifyในคู่มือเป็นreproducibility check ไม่ใช่ลายเซ็นดิจิทัลรับรองแหล่งที่มา

## Commit message

```text
feat(task2): freeze V10 ADVANC and V16 KBANK coursework submission
```

ข้อความเต็มอยู่ใน [COMMIT_MESSAGE.md](COMMIT_MESSAGE.md) ใช้กับ`git commit --file`ได้ตรง ๆ
ชื่อbranchผู้ใช้ระบุเอง จึงคงตัวพิมพ์ใหญ่/เครื่องหมายตาม`task2-evening/Plan`

## คำสั่งเผยแพร่ที่ใช้ในงานนี้

สร้างbranchจาก`origin/main`ในworktreeแยกแล้ว เพื่อไม่แตะworking treeเดิม
คำสั่งสร้างbranchใช้ครั้งแรกเท่านั้น ไม่ต้องสร้างซ้ำหลังรับงานนี้:

```powershell
Set-Location -LiteralPath 'C:\Users\Alt 3\.codex\worktrees\task2-evening-plan\cn340_project_ml'
git switch -c task2-evening/Plan
```

เมื่อทดสอบผ่านและต้องcommitไฟล์ในขอบเขตที่เตรียมไว้:

```powershell
Set-Location -LiteralPath 'C:\Users\Alt 3\.codex\worktrees\task2-evening-plan\cn340_project_ml'
git status --short
git add --pathspec-from-file=src/task2/evening_submission/GIT_SCOPE.txt
git diff --cached --check
git diff --cached --stat
git commit --file=src/task2/evening_submission/COMMIT_MESSAGE.md
git push -u origin task2-evening/Plan
```

ผู้ช่วยดำเนินการcommit/pushรอบแรกให้ตามคำขอแล้ว ไม่จำเป็นต้องรันซ้ำหากยังไม่ได้แก้ไฟล์
รายการscopeใช้pathตรงรายไฟล์ ไม่stageทุกอย่างในrepository
ถ้าจะเปลี่ยนไฟล์นอกscope ต้องตรวจและเพิ่มเฉพาะที่เกี่ยวข้องเอง
ไม่ใช้`git add .`,`git add -f`,`reset --hard`,`clean`หรือforce-push

## ข้อจำกัดการส่งงาน

ส่งเป็นresearch courseworkโดยเปิดเผยว่าเลือกจากDevelopmentย้อนหลัง,
openingเป็นproxy และfinal thresholdทั้งคู่1.01
ไม่เปลี่ยนชื่อคะแนนนี้เป็นindependentTest/live performance
ยังไม่มีPRหรือmergeเข้าmain;ถ้าจะทำเป็นขั้นถัดไปต้องให้reviewตามกติกาทีม
