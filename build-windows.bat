@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Сборка DravcoinCore.exe
echo.
set PY=py
where py >nul 2>nul || set PY=python
%PY% -m pip install --upgrade pyinstaller pillow
if errorlevel 1 goto fail

set ICON=dravcoin.ico
set LOGO=
if exist logo.png set ICON=logo.png
if exist logo.png set LOGO=--add-data "logo.png;."

%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name DravcoinCore --icon %ICON% --add-data "src\english.txt;." %LOGO% src\wallet.py
if errorlevel 1 goto fail

copy /y dist\DravcoinCore.exe DravcoinCore.exe >nul
if errorlevel 1 goto fail
echo.
echo ГОТОВО: DravcoinCore.exe лежит в этой папке.
echo Контрольная сумма (пригодится для сайта):
certutil -hashfile DravcoinCore.exe SHA256
pause
exit /b 0

:fail
echo.
echo НЕ ПОЛУЧИЛОСЬ. Сделайте снимок этого окна и пришлите.
pause
exit /b 1
