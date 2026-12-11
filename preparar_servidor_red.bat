@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo  PAEC - Preparar servidor MySQL (1 clic)
echo  Solo ejecutar EN LA PC DEL SERVIDOR
echo  (donde esta instalado MariaDB/MySQL)
echo ========================================
echo.

net session >nul 2>&1
if errorlevel 1 (
  echo Este script necesita permisos de Administrador.
  echo Clic derecho sobre el archivo - Ejecutar como administrador.
  pause
  exit /b 1
)

set "USUARIO=paec"
set "CLAVE=paec123"
set "PUERTO=3306"

echo [1/4] Abriendo firewall puerto %PUERTO%...
powershell -NoProfile -Command "New-NetFirewallRule -DisplayName 'PAEC MySQL 3306' -Direction Inbound -Protocol TCP -LocalPort 3306 -Action Allow -ErrorAction SilentlyContinue | Out-Null; Get-NetFirewallRule -DisplayName 'PAEC MySQL 3306' -ErrorAction SilentlyContinue | Out-Null"
echo      Listo.

echo [2/4] Buscando MariaDB/MySQL...
set "MYSQL_EXE="
for %%P in (
  "C:\Program Files\MariaDB 11.4\bin\mysql.exe"
  "C:\Program Files\MariaDB 11.3\bin\mysql.exe"
  "C:\Program Files\MariaDB 11.2\bin\mysql.exe"
  "C:\Program Files\MariaDB 10.11\bin\mysql.exe"
  "C:\Program Files\MariaDB 10.6\bin\mysql.exe"
  "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe"
  "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe"
  "C:\xampp\mysql\bin\mysql.exe"
) do if exist %%~P set "MYSQL_EXE=%%~P"

if "%MYSQL_EXE%"=="" (
  where mysql >nul 2>&1 && for /f "delims=" %%A in ('where mysql') do set "MYSQL_EXE=%%A"
)

if "%MYSQL_EXE%"=="" (
  echo.
  echo No se encontro mysql.exe automaticamente.
  echo Instala MariaDB/XAMPP o agrega mysql al PATH y vuelve a correr este script.
  pause
  exit /b 1
)
echo      Usando: %MYSQL_EXE%

echo [3/4] Creando usuario de red %USUARIO% ...
"%MYSQL_EXE%" -u root -e "CREATE USER IF NOT EXISTS '%USUARIO%'@'%%' IDENTIFIED BY '%CLAVE%'; GRANT ALL PRIVILEGES ON *.* TO '%USUARIO%'@'%%' WITH GRANT OPTION; FLUSH PRIVILEGES;" 2>nul
if errorlevel 1 (
  echo      root sin clave no funciono; probando pedir clave...
  "%MYSQL_EXE%" -u root -p -e "CREATE USER IF NOT EXISTS '%USUARIO%'@'%%' IDENTIFIED BY '%CLAVE%'; GRANT ALL PRIVILEGES ON *.* TO '%USUARIO%'@'%%' WITH GRANT OPTION; FLUSH PRIVILEGES;"
  if errorlevel 1 (
    echo ERROR: no se pudo crear el usuario. Revisa la clave de root.
    pause
    exit /b 1
  )
)
echo      Usuario listo.

echo [4/4] Ajustando bind-address y reiniciando servicio...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0_preparar_servidor_red_helper.ps1"
echo.

echo ========================================
echo  LISTO EN ESTE SERVIDOR
echo ========================================
echo.
echo En las OTRAS laptops, en Ajustes de red pon:
echo   Servidor:   (IP de ESTA PC - la ves abajo)
echo   Puerto:     3306
echo   Usuario:    %USUARIO%
echo   Contrasena: %CLAVE%
echo.
for /f "tokens=2 delims=:" %%I in ('ipconfig ^| findstr /c:"IPv4"') do echo   IP de este servidor:%%I
echo.
echo Guarda esos datos; con eso las laptops quedan Online.
echo.
pause
