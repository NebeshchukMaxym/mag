# Етап 8 — локальна перевірка у Windows PowerShell.
# Запускайте в каталозі, де є manage.py. Тести Django використовують окрему TEST-БД.
$ErrorActionPreference = 'Stop'
if (-not (Test-Path '.\manage.py')) { throw 'Перейдіть до каталогу з manage.py.' }
$python = '.\.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Не знайдено .venv. Спочатку встановіть залежності.' }
$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$report = "stage8_test_log_$timestamp.txt"
$log = New-Object System.Collections.Generic.List[string]
function Invoke-Check {
    param([string]$Title, [string[]]$Arguments)
    Write-Host "`n=== $Title ==="
    $result = & $python @Arguments 2>&1 | Out-String
    $exit = $LASTEXITCODE
    Write-Host $result
    $log.Add("=== $Title (exit code $exit) ===`r`n$result")
    $log | Set-Content -Path $report -Encoding UTF8
    if ($exit -ne 0) { throw "Перевірка '$Title' не пройшла (код $exit). Журнал: $report" }
}
Invoke-Check -Title 'Автономні математичні тести' -Arguments @('-m','unittest','-v','math_tests','stage3_logic_tests','stage4_logic_tests','stage5_logic_tests','stage6_logic_tests','stage8_logic_tests')
Invoke-Check -Title 'Перевірка налаштувань Django' -Arguments @('manage.py','check')
Invoke-Check -Title 'Відсутність нових міграцій' -Arguments @('manage.py','makemigrations','--check','--dry-run')
Invoke-Check -Title 'Інтеграційні тести Django' -Arguments @('manage.py','test','assessment','--verbosity','2','--noinput')
Write-Host "`nУсі запущені перевірки завершилися успішно. Журнал: $report" -ForegroundColor Green
