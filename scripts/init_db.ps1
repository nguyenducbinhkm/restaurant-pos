<#
.SYNOPSIS
  Khởi tạo CSDL RTSMS trên MySQL 8: tạo lược đồ, trigger, tài khoản ứng dụng, dữ liệu nền (+ quán mẫu).

.DESCRIPTION
  Đọc cấu hình từ tệp .env ở thư mục gốc rtsms (DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD,
  DB_ADMIN_USER, DB_ADMIN_PASSWORD). Tài khoản quản trị (DB_ADMIN_USER) phải có quyền tạo CSDL,
  tạo user và cấp quyền (ví dụ root).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\init_db.ps1 -WithDemo
#>
param(
  [switch]$WithDemo,
  [string]$MysqlExe = ""
)

$ErrorActionPreference = "Stop"
# PowerShell 5.1 mặc định gửi ASCII qua pipe → ép UTF-8 để giữ tiếng Việt khi đẩy SQL vào mysql.exe
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
$root = Split-Path -Parent $PSScriptRoot
$dbDir = Join-Path $root "database"
$envFile = Join-Path $root ".env"

if (-not (Test-Path $envFile)) { throw "Không tìm thấy .env — hãy sao chép .env.example thành .env và điền giá trị." }

# Đọc .env
$cfg = @{}
Get-Content $envFile -Encoding UTF8 | Where-Object { $_ -match '^\s*[A-Z_]+\s*=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2
  $cfg[$k.Trim()] = $v.Trim()
}
foreach ($k in 'DB_HOST','DB_PORT','DB_USER','DB_PASSWORD','DB_ADMIN_USER') {
  if (-not $cfg[$k]) { throw "Thiếu $k trong .env" }
}

# Tìm mysql.exe
if (-not $MysqlExe) {
  $cmd = Get-Command mysql -ErrorAction SilentlyContinue
  if ($cmd) { $MysqlExe = $cmd.Source }
  else {
    $cand = Get-ChildItem "C:\Program Files\MySQL", (Join-Path $root "..\tools") -Recurse -Filter mysql.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cand) { $MysqlExe = $cand.FullName } else { throw "Không tìm thấy mysql.exe — truyền -MysqlExe <đường dẫn>." }
  }
}
Write-Host "Dùng MySQL client: $MysqlExe"

# Truyền mật khẩu qua biến môi trường để không lộ trên dòng lệnh
$env:MYSQL_PWD = $cfg['DB_ADMIN_PASSWORD']
$base = @('--protocol=TCP', "-h$($cfg['DB_HOST'])", "-P$($cfg['DB_PORT'])", "-u$($cfg['DB_ADMIN_USER'])", '--default-character-set=utf8mb4')

function Invoke-SqlFile([string]$file) {
  Write-Host "→ $([IO.Path]::GetFileName($file))"
  $sql = Get-Content $file -Raw -Encoding UTF8
  $sql | & $MysqlExe @base
  if ($LASTEXITCODE -ne 0) { throw "Lỗi khi chạy $file" }
}
function Invoke-Sql([string]$sql) {
  $sql | & $MysqlExe @base
  if ($LASTEXITCODE -ne 0) { throw "Lỗi SQL: $sql" }
}

try {
  Invoke-SqlFile (Join-Path $dbDir 'schema.sql')
  Invoke-SqlFile (Join-Path $dbDir 'triggers.sql')

  $appUser = $cfg['DB_USER']; $appPwd = $cfg['DB_PASSWORD'].Replace("'", "''")
  Write-Host "→ tạo tài khoản ứng dụng '$appUser'@'localhost'"
  Invoke-Sql "CREATE USER IF NOT EXISTS '$appUser'@'localhost' IDENTIFIED BY '$appPwd'; ALTER USER '$appUser'@'localhost' IDENTIFIED BY '$appPwd';"
  $grants = (Get-Content (Join-Path $dbDir 'grants.sql') -Raw -Encoding UTF8).Replace("'rtsms_app'@", "'$appUser'@")
  Write-Host "→ grants.sql"
  $grants | & $MysqlExe @base
  if ($LASTEXITCODE -ne 0) { throw "Lỗi khi cấp quyền" }

  Invoke-SqlFile (Join-Path $dbDir 'seed_data.sql')
  if ($WithDemo) { Invoke-SqlFile (Join-Path $dbDir 'seed_demo.sql') }

  Write-Host "Hoàn tất khởi tạo CSDL rtsms." -ForegroundColor Green
}
finally {
  Remove-Item Env:\MYSQL_PWD -ErrorAction SilentlyContinue
}
