@echo off
rem Get the newest version, then build it.
rem Everything is in one block: Windows reads a batch file while it runs, and git may replace this one.
cd /d "%~dp0"
(
  git pull --ff-only
  if errorlevel 1 (
    echo.
    echo Khong lay duoc ban moi. Kiem tra mang, hoac xem muc Cap nhat trong README.md.
    pause
    exit /b 1
  )
  call "%~dp0build.cmd" %*
  exit /b
)
