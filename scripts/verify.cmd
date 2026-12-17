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
for /f "delims=" %%I in ('docker compose ps -q postgres') do set "PG=%%I"
for /f "delims=" %%I in ('docker compose ps -q keycloak') do set "KC=%%I"

call :postgres
call :result %errorlevel% "PostgreSQL running and healthy"
call :keycloak
call :result %errorlevel% "Keycloak container running"
call :oidc
call :result %errorlevel% "OIDC discovery and expected issuer"
call :volume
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

:postgres
if not defined PG (
    echo [INFO] PostgreSQL container ID not found
    exit /b 1
)
set "STATE="
set "HEALTH="
for /f "delims=" %%I in ('docker inspect --format "{{.State.Status}}" "%PG%"') do set "STATE=%%I"
for /f "delims=" %%I in ('docker inspect --format "{{.State.Health.Status}}" "%PG%"') do set "HEALTH=%%I"
echo [INFO] PostgreSQL state=%STATE%, health=%HEALTH%
if not "%STATE%"=="running" exit /b 1
if not "%HEALTH%"=="healthy" exit /b 1
exit /b 0

:keycloak
if not defined KC (
    echo [INFO] Keycloak container ID not found
    exit /b 1
)
set "STATE="
for /f "delims=" %%I in ('docker inspect --format "{{.State.Status}}" "%KC%"') do set "STATE=%%I"
echo [INFO] Keycloak state=%STATE%
if not "%STATE%"=="running" exit /b 1
exit /b 0

:volume
if not defined PG exit /b 1
set "MOUNT_OK="
for /f "tokens=1,2,3,4" %%A in ('docker inspect --format "{{range .Mounts}}{{println .Type .Name .Destination .RW}}{{end}}" "%PG%"') do (
    if "%%A"=="volume" if "%%C"=="/var/lib/postgresql/data" if "%%D"=="true" (
        echo [INFO] PostgreSQL volume=%%B
        call :volume_name "%%B"
    )
)
if not defined MOUNT_OK exit /b 1
exit /b 0

:volume_name
set "VOLUME_NAME=%~1"
if "%VOLUME_NAME:~-13%"=="postgres_data" set "MOUNT_OK=1"
exit /b 0
