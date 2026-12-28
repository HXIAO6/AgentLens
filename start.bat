@echo off
chcp 65001 >nul
rem 固定工作目录，避免双击时相对路径出错
cd /d "%~dp0"
".venv\Scripts\python.exe" launch.py
if errorlevel 1 pause
