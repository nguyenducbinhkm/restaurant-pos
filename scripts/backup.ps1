<#
.SYNOPSIS
  Sao lưu CSDL RTSMS bằng mysqldump (NFR-REL-06) — chạy hằng ngày lúc 23:30 qua Task Scheduler, giữ 30 ngày.

.DESCRIPTION
  Đọc .env (DB_HOST, DB_PORT, DB_NAME, DB_ADMIN_USER, DB_ADMIN_PASSWORD). Mật khẩu truyền qua biến môi trường MYSQL_PWD
  (không lộ trên dòng lệnh / nhật ký Task Scheduler). Tệp nén .sql.gz lưu ở backups\rtsms_yyyyMMdd_HHmm.sql.gz.
  --single-transaction: chụp nhất quán InnoDB không khóa bảng (quán vẫn phục vụ được).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
  powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 -Restore backups\rtsms_20261217_2330.sql.gz   # khôi phục
  # Đăng ký chạy 23:30 hằng ngày (chạy 1 lần, quyền quản trị):
  powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 -Register
#>
param(
  [string]$OutDir = "",
  [int]$KeepDays = 30,
  [string]$Restore = "",
  [switch]$Register
)

$ErrorActionPreference = "Stop"
# PowerShell 5.1 mặc định đẩy ASCII qua pipe → ép UTF-8 để khôi phục đúng tiếng Việt
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
$root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $root "backups" }

if ($Register) {
  $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
  $trigger = New-ScheduledTaskTrigger -Daily -At "23:30"
  Register-ScheduledTask -TaskName "RTSMS Backup" -Action $action -Trigger $trigger -Description "Sao lưu CSDL RTSMS hằng ngày" -Force | Out-Null
  Write-Host "Đã đăng ký tác vụ 'RTSMS Backup' chạy 23:30 hằng ngày."
  return
}

$cfg = @{}
Get-Content (Join-Path $root ".env") -Encoding UTF8 | Where-Object { $_ -match '^\s*[A-Z_]+\s*=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2
  $cfg[$k.Trim()] = $v.Trim()
}
$db = if ($cfg['DB_NAME']) { $cfg['DB_NAME'] } else { "rtsms" }

function Find-Tool([string]$name) {
  $cmd = Get-Command $name -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  $cand = Get-ChildItem "C:\Program Files\MySQL", (Join-Path $root "..\tools") -Recurse -Filter "$name.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $cand) { throw "Không tìm thấy $name.exe" }
  return $cand.FullName
}

$env:MYSQL_PWD = $cfg['DB_ADMIN_PASSWORD']
$conn = @('--protocol=TCP', "-h$($cfg['DB_HOST'])", "-P$($cfg['DB_PORT'])", "-u$($cfg['DB_ADMIN_USER'])", '--default-character-set=utf8mb4')

try {
  if ($Restore) {
    $mysql = Find-Tool "mysql"
    Write-Host "Khôi phục $Restore vào CSDL $db …"
    $in = [IO.File]::OpenRead((Resolve-Path $Restore))
    $gz = New-Object IO.Compression.GZipStream($in, [IO.Compression.CompressionMode]::Decompress)
    $tmp = [IO.Path]::GetTempFileName()
    $outFile = [IO.File]::Create($tmp); $gz.CopyTo($outFile); $outFile.Close(); $gz.Close(); $in.Close()
    Get-Content $tmp -Raw -Encoding UTF8 | & $mysql @conn $db
    Remove-Item $tmp
    if ($LASTEXITCODE -ne 0) { throw "Khôi phục thất bại" }
    Write-Host "Khôi phục xong."
    return
  }

  $dump = Find-Tool "mysqldump"
  New-Item -ItemType Directory -Force $OutDir | Out-Null
  $stamp = Get-Date -Format "yyyyMMdd_HHmm"
  $sqlFile = Join-Path $OutDir "rtsms_$stamp.sql"
  & $dump @conn --single-transaction --routines --triggers --events --hex-blob --no-tablespaces --result-file="$sqlFile" $db
  if ($LASTEXITCODE -ne 0) { throw "mysqldump thất bại" }

  # Nén gzip
  $gzFile = "$sqlFile.gz"
  $src = [IO.File]::OpenRead($sqlFile); $dst = [IO.File]::Create($gzFile)
  $gz = New-Object IO.Compression.GZipStream($dst, [IO.Compression.CompressionMode]::Compress)
  $src.CopyTo($gz); $gz.Close(); $src.Close()
  Remove-Item $sqlFile
  Write-Host ("Đã sao lưu: {0} ({1:N0} KB)" -f $gzFile, ((Get-Item $gzFile).Length / 1KB))

  # Giữ KeepDays ngày gần nhất
  Get-ChildItem $OutDir -Filter "rtsms_*.sql.gz" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) } |
    ForEach-Object { Remove-Item $_.FullName; Write-Host "Xóa bản cũ: $($_.Name)" }
}
finally {
  Remove-Item Env:\MYSQL_PWD -ErrorAction SilentlyContinue
}
