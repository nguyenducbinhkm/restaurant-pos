<#
.SYNOPSIS
  Bật / tắt / xem trạng thái MySQL 8.4 bản ZIP (không cài dạng dịch vụ) dùng cho phát triển.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\mysql_dev.ps1 start
  powershell -ExecutionPolicy Bypass -File scripts\mysql_dev.ps1 stop
  powershell -ExecutionPolicy Bypass -File scripts\mysql_dev.ps1 status
#>
param([ValidateSet('start','stop','status')][string]$Action = 'status',
      [string]$ToolsDir = '')

# Thư mục chứa mysql\, my.ini, mysql-data\: -ToolsDir > MYSQL_TOOLS_DIR trong .env > thư mục 'tools' cạnh rtsms.
# MySQL cài dạng dịch vụ Windows thì KHÔNG cần script này.
if (-not $ToolsDir) {
  $envFile = Join-Path (Split-Path -Parent $PSScriptRoot) '.env'
  if (Test-Path $envFile) {
    $line = Get-Content $envFile -Encoding UTF8 | Where-Object { $_ -match '^\s*MYSQL_TOOLS_DIR\s*=\s*\S' } | Select-Object -First 1
    if ($line) { $ToolsDir = ($line -split '=', 2)[1].Trim() }
  }
  if (-not $ToolsDir) { $ToolsDir = Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'tools' }
}

$mysqld = Join-Path $ToolsDir 'mysql\bin\mysqld.exe'
$ini    = Join-Path $ToolsDir 'my.ini'

function Test-MySqlUp { [bool](Get-NetTCPConnection -LocalPort 3306 -State Listen -ErrorAction SilentlyContinue) }

switch ($Action) {
  'start' {
    if (Test-MySqlUp) { Write-Host 'MySQL đang chạy (cổng 3306).'; break }
    Start-Process -FilePath $mysqld -ArgumentList "--defaults-file=`"$ini`"" -WindowStyle Hidden
    for ($i = 0; $i -lt 30 -and -not (Test-MySqlUp); $i++) { Start-Sleep -Seconds 1 }
    if (Test-MySqlUp) { Write-Host 'Đã bật MySQL (cổng 3306).' -ForegroundColor Green }
    else { Write-Host 'Không bật được MySQL — xem tools\mysql-data\mysqld.err' -ForegroundColor Red; exit 1 }
  }
  'stop' {
    $p = Get-Process mysqld -ErrorAction SilentlyContinue
    if (-not $p) { Write-Host 'MySQL không chạy.'; break }
    $p | Stop-Process
    Write-Host 'Đã tắt MySQL.'
  }
  'status' {
    if (Test-MySqlUp) { Write-Host 'MySQL: ĐANG CHẠY (cổng 3306)' } else { Write-Host 'MySQL: ĐÃ TẮT' }
  }
}
