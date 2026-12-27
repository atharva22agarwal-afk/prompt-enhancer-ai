@echo off
title Stopping Prompt Enhancer
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] Prompt Enhancer shutdown encountered an error.
    pause
    exit /b 1
)
