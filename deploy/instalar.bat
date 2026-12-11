@echo off
rem Feche o Revit antes de instalar.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
pause
