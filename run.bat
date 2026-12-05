@echo off
chcp 65001 >nul
cd /d "%~dp0"
title CGV 알림 봇 - 이 창을 닫으면 봇이 꺼져요
:loop
python cgv_bot.py
if %errorlevel%==3 goto loop
echo.
echo 봇이 멈췄어요. 10초 뒤 다시 켭니다. 완전히 끄려면 이 창을 닫으세요.
timeout /t 10 >nul
goto loop
