# Build Moss QA. Chạy bằng build.cmd, hoặc cap-nhat.cmd để lấy bản mới rồi build.
#   -Test    chạy toàn bộ test trước khi build
#   -CI      dùng trên GitHub Actions: không hỏi, không thay bản trong dist, không mở app
param([switch]$Test, [switch]$CI)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'  # tải tệp nhanh hơn nhiều
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$env:PYTHONUTF8 = '1'  # nếu không, đường dẫn có dấu như "Nguyễn" bị sai khi Python in ra
Set-Location -LiteralPath $PSScriptRoot
$data = Join-Path $env:LOCALAPPDATA 'MossQA'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'

function Step($text) { Write-Host "`n== $text" -ForegroundColor Green }
function Stop-Build($text) { Write-Host "`n$text" -ForegroundColor Yellow; exit 1 }
trap {
    Write-Host "`nCó lỗi ngoài dự kiến: $_" -ForegroundColor Yellow
    Write-Host "Dòng $($_.InvocationInfo.ScriptLineNumber). Bản đang dùng vẫn giữ nguyên. Hãy chụp lại cửa sổ này gửi cho người phụ trách."
    exit 1
}
function Confirm-Step($text) {
    if ($CI) { return $true }
    return (Read-Host "$text (Enter = đồng ý, N = không)") -notmatch '^[nN]'
}

# --- Python -----------------------------------------------------------------

$versions = '3.12', '3.13', '3.11', '3.10'
function Find-Python {
    $check = 'import sys, struct; print(sys.executable if (3, 10) <= sys.version_info[:2] <= (3, 13) and struct.calcsize(chr(80)) == 8 else 0)'
    $tries = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { foreach ($v in $versions) { $tries += , @('py', "-$v") } }
    foreach ($v in $versions) {
        $tries += , @((Join-Path $env:LOCALAPPDATA "Programs\Python\Python$($v.Replace('.', ''))\python.exe"))
    }
    $tries += , @('python')
    foreach ($try in $tries) {
        # Bản "python" của Microsoft Store chỉ mở cửa hàng, nên phải chạy thử mới biết.
        $command = Get-Command $try[0] -ErrorAction SilentlyContinue
        if (-not $command) { continue }
        $rest = @($try | Select-Object -Skip 1)
        $ErrorActionPreference = 'SilentlyContinue'
        $found = & $command.Source @rest -c $check 2>$null | Select-Object -Last 1
        $ErrorActionPreference = 'Stop'
        if ($found -and $found -ne '0' -and (Test-Path -LiteralPath $found)) { return $found }
    }
}

$works = $false
if (Test-Path -LiteralPath $python) {
    # Môi trường cũ hỏng nếu Python gốc đã bị gỡ hoặc thư mục bị chuyển chỗ.
    $ErrorActionPreference = 'SilentlyContinue'
    & $python -c 'import sys, pip' 2>$null  # pip thiếu khi lần cài trước bị tắt giữa chừng
    $works = $LASTEXITCODE -eq 0
    $ErrorActionPreference = 'Stop'
}
if (-not $works) {
    Step 'Chuẩn bị Python'
    $base = Find-Python
    if (-not $base) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            Stop-Build 'Chưa có Python 3.10 đến 3.13 (64-bit). Tải tại https://www.python.org/downloads/ rồi chạy lại build.cmd.'
        }
        if (-not (Confirm-Step 'Máy chưa có Python. Cài Python 3.12 bằng winget?')) {
            Stop-Build 'Đã dừng. Cài Python rồi chạy lại build.cmd.'
        }
        winget install --id Python.Python.3.12 --exact --scope user --silent --accept-source-agreements --accept-package-agreements
        $base = Find-Python
        if (-not $base) { Stop-Build 'Đã cài Python nhưng chưa thấy. Đóng cửa sổ này, mở lại rồi chạy build.cmd.' }
    }
    Write-Host $base
    if (Test-Path -LiteralPath '.venv') { Remove-Item -LiteralPath '.venv' -Recurse -Force }
    & $base -m venv .venv
    if ($LASTEXITCODE -ne 0) { Stop-Build 'Không tạo được môi trường Python.' }
}

$stamp = Join-Path $PSScriptRoot '.venv\moss-requirements.txt'
$wanted = Get-Content -Raw -LiteralPath 'requirements.txt'
if (-not (Test-Path -LiteralPath $stamp) -or (Get-Content -Raw -LiteralPath $stamp) -ne $wanted) {
    Step 'Cài thư viện'
    & $python -m pip install --disable-pip-version-check --quiet -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Stop-Build 'Không cài được thư viện. Kiểm tra mạng rồi chạy lại build.cmd.' }
    Copy-Item -LiteralPath 'requirements.txt' -Destination $stamp -Force
}

# --- adb --------------------------------------------------------------------

& $python -B phone_adb.py | Out-Null
if ($LASTEXITCODE -ne 0) {
    Step 'Tải adb'
    Write-Host 'Moss QA cần adb của Google để nói chuyện với điện thoại (khoảng 7 MB, từ dl.google.com).'
    Write-Host 'Điều khoản sử dụng: https://developer.android.com/tools/releases/platform-tools'
    if (-not (Confirm-Step 'Tải về và chấp nhận điều khoản?')) { Stop-Build 'Đã dừng. Moss QA không chạy được nếu thiếu adb.' }
    New-Item -ItemType Directory -Force -Path $data | Out-Null
    $zip = Join-Path $env:TEMP 'mossqa-platform-tools.zip'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    try {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://dl.google.com/android/repository/platform-tools-latest-windows.zip' -OutFile $zip
    } catch { Stop-Build "Không tải được adb. Kiểm tra mạng rồi chạy lại build.cmd. ($_)" }
    Expand-Archive -LiteralPath $zip -DestinationPath $data -Force
    Remove-Item -LiteralPath $zip -Force
}

# --- test và build ----------------------------------------------------------

if ($Test) {
    Step 'Chạy test'
    & $python -B -m unittest discover -q
    if ($LASTEXITCODE -ne 0) { Stop-Build 'Có test không đạt nên không build.' }
}

Step 'Build (khoảng 1 phút)'
$commit = ''
if ((Get-Command git -ErrorAction SilentlyContinue) -and (Test-Path -LiteralPath '.git')) {
    $commit = "$(git rev-parse --short HEAD)"
    if (git status --porcelain) { $commit += '+' }  # có sửa đổi chưa commit
}
New-Item -ItemType Directory -Force -Path 'build' | Out-Null
[IO.File]::WriteAllText((Join-Path $PSScriptRoot 'build\commit.txt'), $commit)
$options = @('--noconfirm', '--log-level', 'ERROR', '--onefile', '--windowed', '--noupx', '--name', 'MossQA',
    '--icon', (Join-Path $PSScriptRoot 'moss.ico'),
    '--specpath', 'build', '--workpath', 'build\work', '--distpath', 'build\new')
foreach ($file in 'index.html', 'style.css', 'ui.js', 'screen.jar', 'build\commit.txt') {
    $options += '--add-data', ((Join-Path $PSScriptRoot $file) + ';.')
}
foreach ($name in 'tkinter', 'IPython', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'matplotlib', 'numpy', 'pandas', 'torch',
    'scipy', 'PIL', 'pytest', 'playwright') {
    $options += '--exclude-module', $name
}
& $python -m PyInstaller @options main.py
if ($LASTEXITCODE -ne 0) { Stop-Build 'Build không thành công. Bản đang dùng vẫn giữ nguyên.' }

Step 'Kiểm tra bản vừa build'
$new = Join-Path $PSScriptRoot 'build\new\MossQA.exe'
$report = Join-Path $env:TEMP 'MossQA-ui-smoke.json'
$check = Start-Process -FilePath $new -ArgumentList '--self-test' -WindowStyle Hidden -PassThru
[void]$check.Handle  # nếu không, ExitCode sẽ trống
if (-not $check.WaitForExit(120000)) { $check.Kill(); Stop-Build 'Bản mới không phản hồi. Bản đang dùng vẫn giữ nguyên.' }
if ($check.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $report) { Get-Content -LiteralPath $report -Encoding UTF8 }
    Stop-Build 'Bản mới không qua bước kiểm tra. Bản đang dùng vẫn giữ nguyên.'
}
Write-Host 'Đạt.'
if ($CI) { exit 0 }

# --- thay bản đang dùng -----------------------------------------------------

$target = Join-Path $PSScriptRoot 'dist\MossQA.exe'
$mine = { Get-Process MossQA -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $target } }
if (& $mine) {
    Step 'Đóng Moss QA đang mở'
    & $mine | Where-Object { $_.MainWindowTitle } | ForEach-Object { [void]$_.CloseMainWindow() }
    for ($i = 0; $i -lt 15 -and (& $mine); $i++) { Start-Sleep 1 }
    # Moss QA không chịu đóng khi đang có lượt chạy. Không bao giờ ép tắt.
    if (& $mine) { Stop-Build 'Moss QA đang chạy thử nên chưa thay được. Dừng lượt hoặc đợi xong rồi chạy lại build.cmd.' }
}
New-Item -ItemType Directory -Force -Path 'dist' | Out-Null
Copy-Item -LiteralPath $new -Destination $target -Force

# Lối tắt luôn trỏ tới bản vừa build, kể cả khi thư mục đã được chuyển chỗ.
try {
    # Windows cũng không lưu được lối tắt vào thư mục có chữ như vậy, nên lưu tạm ở chỗ khác rồi chuyển vào.
    $draft = Join-Path $env:PUBLIC 'moss-qa.lnk'
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($draft)
    try { $shortcut.TargetPath = $target } catch {
        # Windows không nhận chữ như "ễ" ở đây, nhưng nhận tên ngắn của cùng tệp đó.
        $shortcut.TargetPath = (New-Object -ComObject Scripting.FileSystemObject).GetFile($target).ShortPath
    }
    $shortcut.IconLocation = "$($shortcut.TargetPath),0"
    $shortcut.Save()
    Move-Item -LiteralPath $draft -Destination (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Moss QA.lnk') -Force
} catch { Write-Host "Không tạo được lối tắt trên Desktop. Mở trực tiếp tệp $target" }
if (Get-Process MossQA -ErrorAction SilentlyContinue) {
    Stop-Build "Đã build xong, nhưng một bản Moss QA khác đang mở. Đóng cửa sổ đó rồi mở lại từ lối tắt trên Desktop."
}
$number = & $python -B -c 'import version; print(version.VERSION)'
Step "Xong. Moss QA $number $commit"
explorer.exe $target  # mở qua Explorer để app không phụ thuộc cửa sổ lệnh này
exit 0
