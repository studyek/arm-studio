$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path '.venv/Scripts/python.exe')) {
 $pythonPath=Join-Path $env:USERPROFILE 'anaconda3/python.exe'
 if (Test-Path -LiteralPath $pythonPath) { & $pythonPath -m venv .venv } else { py -3 -m venv .venv }
 if ($LASTEXITCODE -ne 0) { throw 'Can Python 3.11-3.13 de cai dat.' }
}
& ./.venv/Scripts/python.exe -c "import sys; assert (3,11) <= sys.version_info[:2] <= (3,13), 'Can Python 3.11-3.13'"
if ($LASTEXITCODE -ne 0) { throw 'Can Python 3.11-3.13; khuyen nghi 3.12.' }
& ./.venv/Scripts/python.exe -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw 'Khong cai duoc PyTorch CPU.' }
& ./.venv/Scripts/python.exe -m pip install -r local_controller/requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Khong cai duoc dependency.' }
Write-Host 'Da san sang. Mo CHAY_ROBOT.cmd. Ung dung PyQt5, khong can Node/Docker.'
