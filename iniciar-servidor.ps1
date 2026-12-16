# Arranca el servidor de Manga -> Anime en este ordenador (Windows) y muestra la dirección para la app.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "backend")

function Fail($msg) { Write-Host ""; Write-Host $msg -ForegroundColor Red; exit 1 }

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "Falta Docker Desktop. Instálalo desde https://www.docker.com/products/docker-desktop/ y vuelve a ejecutar este script."
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { Fail "Docker Desktop no está en marcha. Ábrelo, espera a que diga 'Engine running' y vuelve a ejecutar." }

if (-not (Test-Path ".env")) {
    $secret = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
    $lines = Get-Content ".env.example" | ForEach-Object { if ($_ -match '^JWT_SECRET=') { "JWT_SECRET=$secret" } else { $_ } }
    [IO.File]::WriteAllLines((Join-Path (Get-Location) ".env"), $lines)   # UTF-8 sin BOM (Docker no acepta BOM)
    Write-Host "Creado backend\.env (puedes poner ahí tu ANTHROPIC_API_KEY para traducir entre idiomas)."
}

Write-Host "Construyendo y arrancando el servidor (la primera vez tarda varios minutos)..." -ForegroundColor Cyan
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Fail "No se pudo arrancar. Revisa el mensaje de arriba." }

Write-Host "Esperando a que responda..." -NoNewline
$ok = $false
for ($i = 0; $i -lt 90; $i++) {
    try { if ((Invoke-RestMethod "http://localhost:8000/v1/health" -TimeoutSec 2).ok) { $ok = $true; break } } catch {}
    Write-Host "." -NoNewline; Start-Sleep 2
}
Write-Host ""
if (-not $ok) { Fail "El servidor no responde. Mira los registros con: docker compose -f backend\docker-compose.yml logs api" }

# Permitir conexiones desde el móvil (redes privadas). Requiere permisos de administrador.
$rule = "Manga a Anime (puerto 8000)"
try {
    if (-not (Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private,Domain | Out-Null
        Write-Host "Abierto el puerto 8000 en el firewall de Windows (redes privadas)."
    }
} catch {
    Write-Host "Aviso: no pude abrir el puerto 8000 en el firewall (ejecuta este script como administrador una vez," -ForegroundColor Yellow
    Write-Host "o acepta el aviso de Windows si aparece). Sin eso el móvil no podrá conectar." -ForegroundColor Yellow
}

$ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and
    $_.InterfaceAlias -notmatch "vEthernet|WSL|Docker|Loopback|VirtualBox|VMware|Hyper-V"
} | Select-Object -ExpandProperty IPAddress

Write-Host ""
Write-Host "Servidor en marcha." -ForegroundColor Green
Write-Host "En la app: Cuenta -> Servidor, escribe esta dirección y pulsa 'Probar y guardar':"
foreach ($ip in $ips) { Write-Host ("    http://{0}:8000" -f $ip) -ForegroundColor Yellow }
Write-Host "(el móvil tiene que estar en la misma wifi que este ordenador)"
Write-Host ""
Write-Host "Para pararlo:  docker compose -f backend\docker-compose.yml down"
