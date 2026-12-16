@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Starting W-Cut Voice Studio (DeepFilterNet3 AI) ===
python voice_studio_server.py
pause
