$ErrorActionPreference = 'Stop'
if (-not (Test-Path '.\manage.py')) { throw 'Відкрийте термінал у папці з manage.py' }
$python = if (Test-Path '.\.venv\Scripts\python.exe') { '.\.venv\Scripts\python.exe' } else { 'python' }
& $python manage.py check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python manage.py makemigrations --check --dry-run
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python manage.py test assessment
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host 'Усі Django-перевірки завершилися успішно.'
