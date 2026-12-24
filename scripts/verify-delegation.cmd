@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "BASE=http://localhost:8000"
set "PASS=0"
set "FAIL=0"

docker compose exec -T agent python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health', timeout=3)" >nul 2>&1
call :result %errorlevel% "Agent service health endpoint reachable inside Compose"

docker compose exec -T wallet-resource python -c "import urllib.request; urllib.request.urlopen('http://localhost:8002/health', timeout=3)" >nul 2>&1
call :result %errorlevel% "Wallet resource health endpoint reachable inside Compose"

curl.exe --fail --silent --show-error --max-time 5 "%BASE%/health" >nul 2>&1
call :result %errorlevel% "Backend health endpoint reachable"

set "CODE="
for /f "delims=" %%I in ('curl.exe --silent --output NUL --write-out "%%{http_code}" --max-time 5 "%BASE%/api/wallets"') do set "CODE=%%I"
if "%CODE%"=="401" (
    call :result 0 "Unauthenticated /api/wallets rejected with 401"
) else (
    call :result 1 "Unauthenticated /api/wallets rejected with 401 (got %CODE%)"
)

set "CODE="
set "BODY_FILE=%TEMP%\keycloak-wallet-probe.json"
>"%BODY_FILE%" echo {"wallet_id":"wallet-test-main"}
for /f "delims=" %%I in ('curl.exe --silent --output NUL --write-out "%%{http_code}" --max-time 5 -X POST -H "Content-Type: application/json" --data-binary "@%BODY_FILE%" "%BASE%/api/agent/wallet-balance"') do set "CODE=%%I"
del "%BODY_FILE%" >nul 2>&1
if "%CODE%"=="401" (
    call :result 0 "Unauthenticated /api/agent/wallet-balance rejected with 401"
) else (
    call :result 1 "Unauthenticated /api/agent/wallet-balance rejected with 401 (got %CODE%)"
)

docker compose run --rm --no-deps agent python -m agent_service probe-wallet --expect-status 401 >nul 2>&1
if errorlevel 1 (
    echo [INFO] Machine-only wallet probe failed. Run this for details:
    echo        docker compose run --rm --no-deps agent python -m agent_service probe-wallet
    call :result 1 "Machine token without delegated user token rejected by wallet resource with 401"
) else (
    call :result 0 "Machine token without delegated user token rejected by wallet resource with 401"
)

echo Verification: %PASS% passed, %FAIL% failed
echo Manual allowed/denied check: sign in at http://localhost:5173/ as a user with role wallet-reader and scope wallet:balance:read, open Agent Playground, get a wallet balance, then probe an unowned wallet and confirm 403.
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
