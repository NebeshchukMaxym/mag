$ErrorActionPreference = "Stop"
$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Не знайдено .venv. Виконайте: py -m venv .venv" }
& $python manage.py check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python manage.py test assessment
exit $LASTEXITCODE
