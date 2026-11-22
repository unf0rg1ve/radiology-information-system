@echo off
chcp 65001 >nul 2>&1
title RIS Server - Auto-detect IP

echo ========================================
echo   RIS Server - Auto IP Detection
echo ========================================
echo.

:: Detect local IP
for /f "tokens=*" %%i in ('python detect_ip.py') do set LOCAL_IP=%%i

if "%LOCAL_IP%"=="127.0.0.1" (
    echo [ERROR] Cannot detect network IP. Check your network connection.
    pause
    exit /b 1
)

echo [OK] Detected IP: %LOCAL_IP%
echo.

:: Write .env file for docker-compose
powershell -NoProfile -ExecutionPolicy Bypass -Command "$envPath='.env'; $lines=@(); if (Test-Path $envPath) { $lines=Get-Content $envPath | Where-Object { $_ -notmatch '^HOST_IP=' } }; $lines += 'HOST_IP=%LOCAL_IP%'; Set-Content -Path $envPath -Value $lines -Encoding ASCII"
echo [OK] Updated .env: HOST_IP=%LOCAL_IP% (other settings preserved)
echo.

:: Start docker-compose
echo [..] Starting Docker containers...
docker compose up -d 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] docker compose failed
    pause
    exit /b 1
)
echo [OK] Docker containers started
echo.

:: Wait for backend to be ready
echo [..] Waiting for backend...
timeout /t 8 /nobreak >nul

echo.
echo ========================================
echo   Server is ready!
echo ========================================
echo.
echo   Frontend:   http://%LOCAL_IP%:3000
echo   Backend:    http://%LOCAL_IP%:8000
echo   Orthanc DICOM: %LOCAL_IP%:4243 (AE: ORTHANC)
echo.
echo   Open http://%LOCAL_IP%:3000 in browser
echo ========================================
echo.
pause
