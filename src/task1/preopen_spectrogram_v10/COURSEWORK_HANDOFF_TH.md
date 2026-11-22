# คู่มือส่งงานและใช้งาน V10

วันที่จัดชุดส่ง: 23 ตุลาคม 2026
สถานะ: **ผู้ใช้เลือกส่งรายวิชา / PROVISIONAL / NOT LIVE**

อ่าน [Final report](FINAL_REPORT_TH.md) ก่อนนำคะแนนไปอ้างอิง การเลือกส่งงานไม่ได้เปลี่ยนผลวิจัยเดิม: ทั้งสองหุ้นผ่าน inner qualification เพียง3/4outerfolds, primary selected Accuracy=null และยังไม่มี Test อิสระ

## 1. รุ่นที่ใช้ส่ง

| หุ้น | Candidate ID | ไฟล์โมเดลสุดท้ายที่มีอยู่แล้ว | Development Accuracy |
|---|---|---|---:|
| ADVANC | `m1_no_parity` | `ADVANC_final_m1_no_parity.joblib` | 54.50% |
| KBANK | `prior_m1` | `KBANK_final_prior_m1.joblib` | 56.00% |

ทั้งสองไฟล์อยู่ใน `result/task1/task1-preopen-spectrogram-v10-controlled-m1/` มี normalizer ที่ fit แล้ว, spec, diagnostics และ weights ของ3seedsอยู่ใน object เดียว ไม่ต้องแยก fit scaler ใหม่ และไม่ใช่โมเดล width2 ที่ KBANK ตอบคู่ตลอด

คะแนน54.50%/56.00%มาจาก fixed-candidate chronological OOF predictions ไม่ใช่การให้ final model ทำนาย Train ของตนเอง และไม่ใช่ combined selected-workflow score ที่ผ่านครบทุกfold

## 2. สิ่งที่อยู่ใน Git กับสิ่งที่ต้องส่งแยก

**เข้า Git:** โค้ด/config/เอกสาร/งานอ้างอิง/testsของV10 รวมโค้ดฐานที่ import จริงและข้อกำหนด PyTorch

**ไม่เพิ่มเข้า Git ในรอบนี้:** raw/processed datasets, `result/`, weights, virtual environments, secrets และ temporary files ตาม [นโยบายโครงการ](../../../CONTRIBUTING.md)

การ push โค้ดอย่างเดียวจึงให้เพื่อนอ่านรายงานและรัน synthetic tests ได้ แต่ยังไม่ทำให้มีโมเดล/ข้อมูลส่วนตัวบนเครื่องเพื่อน ต้องส่ง artifact ที่มีสิทธิ์แจกผ่านช่องทางส่วนตัวแยกกัน ไม่ใช้ `git add -f` ข้ามนโยบาย

### 2.1 Artifact สำหรับส่งโมเดลและตรวจรายงาน

ส่งไฟล์ต่อไปนี้โดยรักษาชื่อและ bytes เดิมใต้โครงสร้าง `result/task1/task1-preopen-spectrogram-v10-controlled-m1/`:

- โมเดลสองไฟล์ในตารางข้างต้น และ `registration.json` สำหรับ config/environment/ที่มาของรุ่น
- `predictions.csv`, `summary.csv`, `generalization_gaps.csv` สำหรับตรวจคะแนนและปัญหา overfitting
- `manifest.json`, `verification.json` สำหรับหลักฐานการตรวจรอบทดลอง

คู่มือนี้ระบุไฟล์ที่มีอยู่แล้ว ไม่ได้สร้าง ZIP หรืออัปโหลด artifact ให้โดยอัตโนมัติ
ชุด8ไฟล์นี้เพียงพอสำหรับตรวจไฟล์โมเดล/อ่านหลักฐานที่ส่ง แต่ **ไม่ใช่** inputs ครบสำหรับรัน full verifier หรือฝึกใหม่

| ไฟล์สำคัญ | SHA-256 |
|---|---|
| `ADVANC_final_m1_no_parity.joblib` | `61dbdc8237fbc438a9fcc2ff09fe3be22c26f5ce88c8a261556d21c7647ebc11` |
| `KBANK_final_prior_m1.joblib` | `8b420509f2fe0c48c45736ed8d618f0c427a789106b7e4bb91c5397433d12103` |
| `registration.json` | `e72f3d3d913a1285826c11b188927a8135fc6df1e318fbb869f36924e93461f1` |
| `predictions.csv` | `86d80efcd272e65a7a5e779e5af3fd1416a790ce09d3b1656227011b4ef9ea48` |
| `summary.csv` | `9d9e816b0ef99e8454dac503e1db675f0eaedc97cb15436ab813f6665c2ade82` |
| `generalization_gaps.csv` | `df2434561df3ffedf684fa64620366788f9da2cbb8ee7557bb54bcce90eb0206` |
| `manifest.json` | `b384ab9ff077e81800106ce275246b1c731f58bc8fead2b6d05b4a20d2d017cf` |
| `verification.json` | `bd319e63d71467f239a8dfaaa722f81be394c903a8b3bf25fc6759b47cb8bacc` |

### 2.2 ถ้าจะฝึกหรือใช้ full verifier ซ้ำ

ต้องมี daily master,4Parquetตาม [V8config](../preopen_spectrogram_v8/config.json),READMEผู้ส่ง, V8/V9 completed artifacts พร้อม lineage และ generated V10 checkpointsที่ verifier อ้างถึงครบ ไม่ใช่แค่สอง weights

daily master เดิมคือ `data/processed/task1-provisional/master_prices_v1_1.parquet` SHA-256:

```text
2f463c6e5abecde07f248a366e4f4ea73637721f549c2a4dfdbbeba0df5a79a7
```

config ที่ตรึงไว้มี absolute paths ของเครื่องผู้ทดลอง รวม path ใต้ `C:/Users/Alt 3/AppData/Local/Temp/` และ path daily master ของ workspace เดิม จึง **ไม่ portable แบบ clone แล้วฝึกได้ทันที** ห้ามแก้ path/config/METHOD หรือถอด integrity guards ของ frozen run เพื่อให้ผ่านเงียบ ๆ ต้องจัด input location ให้ตรงเดิม หรือออกแบบ portable adapter/run ใหม่ที่บันทึกต่างหากก่อน

## 3. Environment และการทดสอบโดยไม่ใช้ข้อมูลส่วนตัว

ใช้ Python3.11 และ [requirements Task1](../requirements_task1.txt) เดิม ไม่มี dependency ใหม่ในรอบจัดเอกสาร Environment ทดลองคือ Python3.11.9,torch2.11.0+cu128,numpy2.4.6,pandas3.0.6,sklearn1.9.1,joblib1.6.0,pyarrow23.0.1 และ RTX4050LaptopGPU

จาก repository root ใน PowerShell ถ้ายังไม่มี environment เท่านั้น:

```powershell
if (-not (Test-Path -LiteralPath '.venv/cnn/Scripts/python.exe')) {
    py -3.11 -m venv .venv/cnn
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create Python 3.11 environment' }
    & .venv/cnn/Scripts/python.exe -m pip install -r src/task1/requirements_task1.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
}
& .venv/cnn/Scripts/python.exe -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed' }
& .venv/cnn/Scripts/python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v10 -v
if ($LASTEXITCODE -ne 0) { throw 'V10 tests failed' }
```

นี่ไม่บังคับติดตั้ง CUDA/driver ใหม่ เครื่อง CPU ใช้รัน synthetic tests ได้ การติดตั้งจาก ranges ปัจจุบันไม่ได้รับประกัน environment ตรง frozen run ให้ดู [CNN environment](../preopen_cnn/README.md#environment) และ registration ก่อนต้องการ reproduce แบบ bitwise

V10 มี17tests ส่วน95testsที่รายงานในผลทดลองรวม regression suites V4/V7/V8/V8verification/V9ด้วย ไม่ใช่17testsให้คะแนนหุ้นใหม่ และไม่เท่ากับ full-repository/cross-platform certification

## 4. ตรวจและโหลดโมเดลที่ส่งมาอย่างปลอดภัย

joblib สามารถ execute Python ระหว่าง load ได้ จึงโหลดเฉพาะไฟล์ที่เชื่อถือแหล่งที่มาและตรวจ hash กับเอกสารที่เชื่อถือได้ก่อน ไม่โหลด model จากผู้ส่งที่ยังไม่ตรวจสอบ

คำสั่งนี้ตรวจ hash และแสดง model metadata เท่านั้น ไม่อ่านราคาหรือสร้างคะแนน forecast:

```powershell
$inspectModels = @'
import hashlib
import json
from pathlib import Path
import joblib

run = Path("result/task1/task1-preopen-spectrogram-v10-controlled-m1")
registration = run / "registration.json"
assert hashlib.sha256(registration.read_bytes()).hexdigest() == "e72f3d3d913a1285826c11b188927a8135fc6df1e318fbb869f36924e93461f1"
config = json.loads(registration.read_text(encoding="utf-8"))["config"]
assert config["target_definition"] == "floor(raw_official_close_in_baht) % 2"
assert config["deadline_exclusive"] == "08:30:00"
models = [
    ("ADVANC", "m1_no_parity", "61dbdc8237fbc438a9fcc2ff09fe3be22c26f5ce88c8a261556d21c7647ebc11"),
    ("KBANK", "prior_m1", "8b420509f2fe0c48c45736ed8d618f0c427a789106b7e4bb91c5397433d12103"),
]
for symbol, candidate, expected in models:
    path = run / f"{symbol}_final_{candidate}.joblib"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
    model = joblib.load(path)
    assert model.spec["id"] == candidate
    assert model.diagnostics["seeds"] == [340, 341, 342]
    print(symbol, candidate, "shape", model.diagnostics["input_shape"],
          "trained_through", model.diagnostics["training_end"], "seeds", len(model.states))
'@
$inspectModels | & .venv/cnn/Scripts/python.exe -B -
if ($LASTEXITCODE -ne 0) { throw 'Model inspection failed; do not use mismatched files' }
```

APIที่มีอยู่จริงคือ `training.predict_probability(model, causal_pack, indices, config)` ใน [training.py](training.py) จะใช้ normalizer เดิม ไม่ fit ใหม่ตอนทำนาย `causal_pack` ต้องมี signals/masks/dates ตาม contract และไม่ต้องมี labels (`y=None`)

**ยังไม่มี CLI ที่รับ CSV ใหม่ arbitrary แล้วตรวจครบและทำนายสดได้ทันที** การสร้าง pack สำหรับวันใหม่ การพิสูจน์ timezone/availability และ live cutoff gate ต้องทำ adapter/acceptance work เพิ่มต่างหาก ห้ามใช้แถวที่ final model เคยฝึกเป็นตัวอย่างทดสอบอนาคต หรือแทนที่ input builder ด้วยข้อมูลหลังเปิดตลาด

## 5. อ่านคะแนนที่ส่งโดยไม่ฝึกซ้ำ

เมื่อได้รับไฟล์ผลส่วนตัวครบแล้ว คำสั่งนี้อ่านแถวผลที่อ้างในรายงานเท่านั้น:

```powershell
Import-Csv -LiteralPath 'result/task1/task1-preopen-spectrogram-v10-controlled-m1/summary.csv' |
    Where-Object {
        ($_.symbol -eq 'ADVANC' -and $_.workflow -eq 'm1_no_parity') -or
        ($_.symbol -eq 'KBANK' -and $_.workflow -eq 'prior_m1')
    } |
    Select-Object symbol,workflow,rows,accuracy,balanced_accuracy,roc_auc,predicted_odd_share
```

ผลคาดหมาย: rows400,Accuracy0.545/0.56 ตามลำดับ การอ่าน summary ไม่ได้ยืนยันความถูกต้องทั้งหมดโดยตัวมันเอง หลักฐาน verifier และข้อจำกัดอยู่ใน [ผลฉบับเต็ม](RESULTS_TH.md)

อย่ารัน `experiment --resume` บน completed canonical run เพื่อสรุปอีกรอบ เพราะจะถูกปฏิเสธ `Completed experiment cannot be overwritten` ตามที่ตั้งใจ ถ้าต้องการ reproduce จริง ต้องมี private inputs/reference artifacts/source hashes/environment ครบ และใช้ `--output` ใหม่ที่ยังไม่เคยสร้าง ตาม [คำสั่งงานทดลอง](README.md#รันจาก-repository-root-ด้วย-python311) ไม่เริ่มฝึกใหม่เพียงเพื่อดูคะแนนในรายงาน

## 6. คำสั่ง commit/push แบบระบุ whitelist

คำสั่งต่อไปนี้ให้ผู้ใช้รันเองบนเครื่องนี้ ผู้ช่วยไม่ได้ stage/commit/push ให้ การคงไฟล์ไม่เกี่ยวข้องไว้ใน working tree หลังทำเสร็จเป็นเรื่องปกติ ไม่ต้องใช้ `git add .` เพื่อให้ status ดูสะอาด

### 6.1 Stage เฉพาะชุดส่งและตรวจรายการก่อน

โค้ดฐานรุ่นก่อนยัง untracked จึงต้องรวม dependencies ที่ใช้จริง ไม่ใช่เฉพาะ V10 โฟลเดอร์ V6,legacy `preopen_v1/data.py`,งาน Task2/3 และ experiments กลุ่มอื่นไม่อยู่ใน whitelist นี้

```powershell
Set-Location -LiteralPath 'C:\Users\Working\cn340\cn340_project_ml'
if ((git branch --show-current).Trim() -ne 'task/1-Plan') { throw 'Stop: unexpected branch' }
$stagedBefore = @(git diff --cached --name-only)
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect Git index' }
if ($stagedBefore.Count -gt 0) { throw 'Index already contains staged work; review it first. Nothing was unstaged.' }

$packages = @(
    'preopen_v3', 'preopen_cnn', 'preopen_cnn_v2',
    'preopen_spectrogram', 'preopen_spectrogram_v2', 'preopen_spectrogram_v3',
    'preopen_spectrogram_v4', 'preopen_spectrogram_v5', 'preopen_spectrogram_v7',
    'preopen_spectrogram_v8', 'preopen_spectrogram_v9', 'preopen_spectrogram_v10'
)
$stagePaths = @('README.md', 'src/task1/README.md', 'src/task1/requirements_task1.txt')
foreach ($package in $packages) {
    $stagePaths += "src/task1/$package"
    $stagePaths += "tests/task1/$package"
}
foreach ($path in $stagePaths) {
    if (-not (Test-Path -LiteralPath $path)) { throw "Missing path: $path" }
}
git diff --check -- $stagePaths
if ($LASTEXITCODE -ne 0) { throw 'Fix whitespace before staging' }
$candidateFiles = @(git ls-files --cached --others --exclude-standard -- $stagePaths)
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect candidate files' }
if (@($candidateFiles | Where-Object { $_ -notmatch '\.(py|json|md|bib|txt)$' }).Count -gt 0) {
    throw 'Unexpected file type in whitelist; inspect before staging'
}
if (@($candidateFiles | ForEach-Object { Get-Item -LiteralPath $_ } | Where-Object Length -gt 1MB).Count -gt 0) {
    throw 'Large file in whitelist; inspect before staging'
}
git add -- $stagePaths
if ($LASTEXITCODE -ne 0) { throw 'Staging failed; inspect the index before continuing' }
git diff --cached --check
if ($LASTEXITCODE -ne 0) { throw 'Staged whitespace check failed' }
git diff --cached --stat
git diff --cached --name-only
```

หยุดอ่านรายการก่อน: ต้องไม่มี raw/processed data,`result/`,weights,`.env`,`.venv`,`tmp/` หรือ legacy changes ที่ไม่เกี่ยวข้อง ดูเนื้อหาเพิ่มเติมด้วย `git diff --cached` ได้ ไม่ใช้ `git add -f`

### 6.2 Commit และ push หลังตรวจรายการแล้ว

รันใน PowerShell terminal เดียวกับข้อ6.1 เพื่อให้ `$stagePaths` ยังอยู่ หาก push ถูก reject ให้หยุดตรวจ upstream/history ไม่ force-push หรือ reset งานเพื่อให้ผ่าน

```powershell
if (-not (Get-Variable -Name stagePaths -ErrorAction SilentlyContinue)) { throw 'Run block 6.1 in this terminal first' }
if ((git branch --show-current).Trim() -ne 'task/1-Plan') { throw 'Stop: unexpected branch' }
$staged = @(git diff --cached --name-only)
if ($LASTEXITCODE -ne 0 -or $staged.Count -eq 0) { throw 'No staged coursework files' }
foreach ($file in $staged) {
    $allowed = @($stagePaths | Where-Object { $file -eq $_ -or $file.StartsWith($_ + '/') })
    if ($allowed.Count -eq 0) { throw "Unexpected staged file: $file" }
}
git diff --cached --check
if ($LASTEXITCODE -ne 0) { throw 'Staged check failed' }
git commit -m "feat(task1): prepare V10 spectrogram CNN coursework handoff" -m "Record ADVANC m1_no_parity and KBANK prior_m1 with final report and usage guide. Preserve provisional evaluation caveats and sealed Test exclusion."
if ($LASTEXITCODE -ne 0) { throw 'Commit failed; push was not attempted' }
git push -u origin task/1-Plan
if ($LASTEXITCODE -ne 0) { throw 'Push failed; do not force-push. Inspect remote/authentication/history.' }
git status --short
```

GitHub/source push ไม่ได้แนบ8privateartifactsในข้อ2.1 และไม่ได้เปลี่ยนผลวิจัยให้เป็น Test score หากอาจารย์ต้องรันโมเดลต้องส่งไฟล์ส่วนตัวตามสิทธิ์เพิ่มด้วย

## 7. เอกสาร/หลักฐานที่คงเดิมและขอบเขตการตรวจ

รอบจัดส่งแก้เฉพาะ README3ไฟล์และเพิ่มรายงาน/คู่มือ2ไฟล์ ไม่แก้ `.py`,config,tests,METHOD,RELATED_WORK,references.bib หรือ frozen model/result artifacts ไม่ติดตั้ง dependency หรือฝึกโมเดลหุ้นใหม่ การทดสอบ synthetic ใช้ข้อมูลจำลองใน temporary directory เท่านั้น

ผลตรวจรอบจัดเอกสารวันที่23ตุลาคม2026:

- V10 synthetic/regression tests **17/17 PASS** บน Python3.11.9; ไม่ใช่การรัน95testsทั้งหมดซ้ำ
- `pip check` และ imports ตาม CI ผ่านใน environment เดิม ตรวจ syntax ของ Python source272ไฟล์ใน memory โดยไม่เขียน pycache
- PowerShellทั้ง5บล็อก parse ผ่าน รันจริงเฉพาะบล็อกตรวจโมเดลและอ่านsummary ไม่รัน stage/commit/push
- Local links32จุดในเอกสารใหม่/ส่วน README ที่แก้ resolve ได้ทั้ง path/heading และปลายทางอยู่ใน tracked files หรือ whitelist
- Whitelist169ไฟล์ผ่านชนิด/ขนาด/whitespace checks และครอบคลุม local Python import closure77modules; ไม่รวมข้อมูล/weights/legacy changes ที่ไม่เกี่ยวข้อง
- ไฟล์โมเดลทั้งสองและ registration ตรง SHA-256; metadata/คะแนนตรงตาราง Source fingerprints114รายการและ frozen generated artifacts90รายการไม่เปลี่ยน
- `git diff --check` ผ่าน และ Git index ยังว่าง; modified/untracked work ที่อยู่นอกขอบเขตถูกเก็บไว้ตามเดิม

ไม่ได้รัน clean installation,GitHub-hosted CI,full-repository tests,full artifact verifier ซ้ำ,cross-platform/hardware replay หรือสร้าง portable/live adapter ในรอบเอกสารนี้ ผล95testsและ verifierPASS เป็นหลักฐานจากรอบทดลองเดิมที่เก็บไว้ ไม่มีการ commit,push,merge หรือเปลี่ยน remote
