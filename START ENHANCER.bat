@echo off
title Prompt Enhancer
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] Prompt Enhancer failed to start. See messages above.
    pause
    exit /b 1
)
