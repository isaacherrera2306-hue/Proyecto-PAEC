@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo  Primaria Nezahualcoyotl - Instalador
echo ========================================
echo.

echo Instalando dependencias SOLO en esta PC de build (van empaquetadas en el Setup)...
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo ERROR: no se pudieron instalar dependencias de compilacion.
  pause
  exit /b 1
)
python -c "import fitz, PIL, mysql.connector, openpyxl; print('OK deps visor/PDF:', fitz.__doc__ and 'pymupdf')"
if errorlevel 1 (
  echo ERROR: falta pymupdf/Pillow/mysql/openpyxl en esta PC de build.
  pause
  exit /b 1
)

echo.
echo Limpiando builds anteriores...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo.
echo [1/2] Generando aplicacion (entrada del instalador)...
python -m PyInstaller --noconfirm PrimariaNezahualcoyotl.spec
if errorlevel 1 (
  echo ERROR: PyInstaller fallo.
  pause
  exit /b 1
)

echo.
echo [2/2] Compilando instalador Setup.exe...
set "ISCC="
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"

if "%ISCC%"=="" (
  echo ERROR: No se encontro Inno Setup 6 ^(ISCC.exe^).
  echo Instala desde https://jrsoftware.org/isinfo.php
  echo o: winget install JRSoftware.InnoSetup
  pause
  exit /b 1
)

"%ISCC%" "installer\paec_setup.iss"
if errorlevel 1 (
  echo ERROR: fallo al compilar el instalador.
  pause
  exit /b 1
)

echo.
echo ========================================
echo  LISTO - Archivo instalable:
echo  %cd%\dist_installer\PrimariaNezahualcoyotl_Setup_1.0.exe
echo ========================================
echo.
echo Ese Setup.exe es el que se entrega e instala en cada PC
echo ^(acceso directo, desinstalador, carpeta en Program Files^).
echo.
pause
