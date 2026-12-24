@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "BASE=http://localhost:8000"
set "PASS=0"
set "FAIL=0"

docker compose --profile agent build agent >nul 2>&1
if errorlevel 1 (
    echo [FAIL] Could not build the agent image. Run: docker compose --profile agent build agent
    exit /b 1
)

set "CODE="
for /f "delims=" %%I in ('curl.exe --silent --output NUL --write-out "%%{http_code}" --max-time 5 "%BASE%/api/agent/identity"') do set "CODE=%%I"
if "%CODE%"=="401" (
    call :result 0 "Unauthenticated /api/agent/identity rejected with 401"
) else (
    call :result 1 "Unauthenticated /api/agent/identity rejected with 401 (got %CODE%)"
)

docker compose --profile agent run --rm --no-deps agent python -m agent_service get /api/agent/identity --expect-status 200 >nul 2>&1
if errorlevel 1 (
    echo [INFO] Agent identity check failed. Run this for details:
    echo        docker compose --profile agent run --rm --no-deps agent python -m agent_service get /api/agent/identity
    call :result 1 "Machine token accepted on /api/agent/identity"
) else (
    call :result 0 "Machine token accepted on /api/agent/identity"
)

docker compose --profile agent run --rm --no-deps agent python -m agent_service get /api/me --expect-status 401 >nul 2>&1
if errorlevel 1 (
    echo [INFO] Machine token denial check failed. Run this for details:
    echo        docker compose --profile agent run --rm --no-deps agent python -m agent_service get /api/me --expect-status 401
    call :result 1 "Machine token rejected by human endpoint /api/me with 401"
) else (
    call :result 0 "Machine token rejected by human endpoint /api/me with 401"
)

echo Verification: %PASS% passed, %FAIL% failed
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
