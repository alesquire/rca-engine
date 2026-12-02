@echo off
chcp 65001 >nul
cd /d "%~dp0"
for %%I in (git.exe) do set "APM_GIT=%%~$PATH:I"
if not defined APM_GIT (
    echo ERROR: Git for Windows must be on PATH.
    exit /b 1
)
for %%I in ("%APM_GIT%") do "%%~dpI..\bin\bash.exe" -l -c "bash setup.sh"
