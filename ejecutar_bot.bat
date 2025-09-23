@echo off
echo ========================================
echo    INICIANDO BOT CAJA CERCA ISP
echo ========================================
echo.

REM Cambiar a la carpeta del proyecto
cd /d "C:\Users\denny\Bot Telegram"

REM Activar entorno virtual
call venv\Scripts\activate.bat

REM Ejecutar el bot
echo Ejecutando bot...
python -m src.bot.main

REM Pausa para ver errores si los hay
pause