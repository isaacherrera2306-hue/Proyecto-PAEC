$ErrorActionPreference = "SilentlyContinue"

# bind-address = 0.0.0.0 en my.ini / my.cnf comunes
$candidatos = @(
  "C:\Program Files\MariaDB *\data\my.ini",
  "C:\Program Files\MariaDB *\my.ini",
  "C:\Program Files\MySQL\MySQL Server *\my.ini",
  "C:\xampp\mysql\bin\my.ini",
  "C:\xampp\mysql\bin\my.cnf"
)

$archivos = @()
foreach ($pat in $candidatos) {
  $archivos += Get-Item $pat -ErrorAction SilentlyContinue
}

foreach ($f in $archivos) {
  try {
    $txt = Get-Content -LiteralPath $f.FullName -Raw -ErrorAction Stop
    if ($txt -match "(?im)^\s*bind-address\s*=") {
      $nuevo = [regex]::Replace($txt, "(?im)^\s*bind-address\s*=\s*.*$", "bind-address = 0.0.0.0")
    } elseif ($txt -match "(?im)\[mysqld\]") {
      $nuevo = [regex]::Replace($txt, "(?im)\[mysqld\]", "[mysqld]`r`nbind-address = 0.0.0.0")
    } else {
      $nuevo = $txt + "`r`n[mysqld]`r`nbind-address = 0.0.0.0`r`n"
    }
    if ($nuevo -ne $txt) {
      Copy-Item -LiteralPath $f.FullName -Destination ($f.FullName + ".bak_paec") -Force
      Set-Content -LiteralPath $f.FullName -Value $nuevo -Encoding ASCII
      Write-Host "      Actualizado: $($f.FullName)"
    }
  } catch {}
}

# Reiniciar servicio MariaDB/MySQL
$svc = Get-Service | Where-Object { $_.Name -match "maria|mysql" -or $_.DisplayName -match "MariaDB|MySQL" } | Select-Object -First 1
if ($svc) {
  try {
    Restart-Service -Name $svc.Name -Force -ErrorAction Stop
    Write-Host "      Servicio reiniciado: $($svc.Name)"
  } catch {
    Write-Host "      No se pudo reiniciar el servicio automaticamente. Reinicialo en services.msc"
  }
} else {
  Write-Host "      No se encontro servicio MariaDB/MySQL. Reinicia el servicio manualmente si hace falta."
}
