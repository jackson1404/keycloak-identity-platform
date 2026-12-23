@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "BASE=http://localhost:8000"
set "PASS=0"
set "FAIL=0"

curl.exe --fail --silent --show-error --max-time 5 "%BASE%/health" >nul 2>&1
call :result %errorlevel% "Backend health endpoint reachable"

set "CODE="
for /f "delims=" %%I in ('curl.exe --silent --output NUL --write-out "%%{http_code}" --max-time 5 "%BASE%/api/me"') do set "CODE=%%I"
if "%CODE%"=="401" (
    call :result 0 "Unauthenticated /api/me rejected with 401"
) else (
    call :result 1 "Unauthenticated /api/me rejected with 401 (got %CODE%)"
)

echo Verification: %PASS% passed, %FAIL% failed
echo Manual check: sign in at http://localhost:5173/ and call /api/me and /api/manager/summary.
if not "%FAIL%"=="0" exit /b 1
exit /b 0

:result
if "%~1"=="0" (
    echo [PASS] %~2
    set /a PASS+=1 >nul
) else (
    echo [FAIL] %~2
    set /a FAIL+=1 >nul
)
exit /b 0
