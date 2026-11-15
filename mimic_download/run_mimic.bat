@echo off
setlocal

rem ==================== SETTINGS - edit these =========================
rem Dataset root: the folder that contains SHA256SUMS.txt.
rem Do NOT put a backslash at the end.
set "DB=E:\mimic-cxr\2.1.0"

rem Checksum file
set "SUMS=%DB%\SHA256SUMS.txt"

rem S3 path of the dataset root - copy it from the "aws s3 sync s3://... "
rem command you already use for downloading (only the s3://... part).
set "S3=s3://PUT-YOUR-PHYSIONET-S3-PATH-HERE"

rem Folder for lists, reports and the hash cache (next to this .bat file)
set "WORK=%~dp0mimic_work"

rem Python 3.8 with awscli installed via pip. If "python" is not found,
rem try:  set "PY=py -3.8"
set "PY=python"

rem Parallel downloads
set "WORKERS=8"
rem ====================================================================

if "%S3%"=="s3://PUT-YOUR-PHYSIONET-S3-PATH-HERE" (
    echo Please set S3 at the top of %~nx0 first.
    goto end
)

echo.
echo ===== Step 1: checking files against SHA256SUMS =====
%PY% "%~dp0mimic_sync.py" check "%DB%" "%SUMS%" --out "%WORK%"
if errorlevel 1 goto failed

echo.
echo ===== Step 2: downloading missing and broken files with AWS CLI =====
%PY% "%~dp0mimic_sync.py" download "%DB%" "%SUMS%" --s3 "%S3%" --out "%WORK%" --workers %WORKERS%
if errorlevel 1 goto failed

echo.
echo ===== Step 3: final check (fast, uses the cache) =====
%PY% "%~dp0mimic_sync.py" check "%DB%" "%SUMS%" --out "%WORK%"
if errorlevel 1 goto failed

echo.
echo Done. Report: "%WORK%\check_report.txt"
goto end

:failed
echo.
echo Something did not finish - see the messages above.
echo Lists and reports are in "%WORK%". You can simply run this file again:
echo files that are already verified are not re-hashed.

:end
endlocal
pause
