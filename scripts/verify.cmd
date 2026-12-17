@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0.."
set "PASS=0"
set "FAIL=0"
set "ISSUER=http://localhost:8080/realms/master"

docker info >nul 2>&1
call :result %errorlevel% "Docker Engine available"
docker compose config --quiet >nul 2>&1
call :result %errorlevel% "Compose configuration valid"

set "PG="
set "KC="
for /f "delims=" %%I in ('docker compose ps -q postgres 2^>nul') do set "PG=%%I"
for /f "delims=" %%I in ('docker compose ps -q keycloak 2^>nul') do set "KC=%%I"
docker inspect --format "{{.State.Status}} {{.State.Health.Status}}" "%PG%" 2>nul | findstr /x /c:"running healthy" >nul
call :result %errorlevel% "PostgreSQL running and healthy"
docker inspect --format "{{.State.Status}}" "%KC%" 2>nul | findstr /x /c:"running" >nul
call :result %errorlevel% "Keycloak container running"

call :oidc
call :result %errorlevel% "OIDC discovery and expected issuer"

docker inspect --format "{{range .Mounts}}{{println .Type .Name .Destination .RW}}{{end}}" "%PG%" 2>nul | findstr /r /x /c:"volume .*postgres_data /var/lib/postgresql/data true" >nul
call :result %errorlevel% "PostgreSQL named volume mounted"

echo Verification: %PASS% passed, %FAIL% failed
echo Manual checks: permanent admin login and persistence after recreation.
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

:oidc
rem curl and findstr provide a lightweight metadata smoke check, not JSON schema validation.
set "TMPFILE=%TEMP%\keycloak-verify-%RANDOM%-%RANDOM%.json"
curl.exe --fail --silent --show-error --max-time 15 "%ISSUER%/.well-known/openid-configuration" -o "%TMPFILE%"
if errorlevel 1 goto oidc_fail
findstr /l /c:"\"issuer\":\"%ISSUER%\"" "%TMPFILE%" >nul
if errorlevel 1 goto oidc_fail
for %%K in (authorization_endpoint token_endpoint jwks_uri) do (
    findstr /l /c:"\"%%K\"" "%TMPFILE%" >nul
    if errorlevel 1 goto oidc_fail
)
del "%TMPFILE%" >nul 2>&1
exit /b 0
:oidc_fail
if exist "%TMPFILE%" del "%TMPFILE%" >nul 2>&1
exit /b 1
