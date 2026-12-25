# Builds screen.jar from Screen.java. Needed only after changing Screen.java.
# Uses the Android SDK and a JDK 11 or newer (Android Studio brings one).
$ErrorActionPreference = 'Stop'
$sdk = @($env:ANDROID_HOME, (Join-Path $env:LOCALAPPDATA 'Android\Sdk')) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $sdk) { throw 'Android SDK not found. Set ANDROID_HOME.' }
$d8 = Get-ChildItem (Join-Path $sdk 'build-tools\*\lib\d8.jar') | Sort-Object FullName | Select-Object -Last 1
$android = Get-ChildItem (Join-Path $sdk 'platforms\*\android.jar') | Sort-Object FullName | Select-Object -Last 1
$javac = @("$env:ProgramFiles\Android\Android Studio\jbr", $env:JAVA_HOME) | Where-Object { $_ } |
    ForEach-Object { Join-Path $_ 'bin\javac.exe' } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $javac) { throw 'No JDK found. Install Android Studio or set JAVA_HOME.' }
$java = Join-Path (Split-Path $javac) 'java.exe'
$out = Join-Path $env:TEMP 'mossqa-reader'
New-Item -ItemType Directory -Force $out | Out-Null
& $javac -encoding UTF-8 --release 8 -Xlint:-options -d $out (Join-Path $PSScriptRoot 'Screen.java')
if ($LASTEXITCODE -ne 0) { throw 'javac failed' }
& $java -cp $d8.FullName com.android.tools.r8.D8 --release --min-api 26 --lib $android.FullName --output (Join-Path $PSScriptRoot '..\screen.jar') (Join-Path $out 'Screen.class')
if ($LASTEXITCODE -ne 0) { throw 'd8 failed' }
