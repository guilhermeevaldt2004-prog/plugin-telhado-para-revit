# Instala o Telhado Completo em todas as versões do Revit encontradas neste computador.
# Não precisa de administrador: copia para %APPDATA%\Autodesk\Revit\Addins\<versão>.
$ErrorActionPreference = 'Stop'
$aqui = $PSScriptRoot
$feitas = @()
foreach ($pasta in Get-ChildItem $aqui -Directory | Where-Object { $_.Name -match '^\d{4}$' }) {
    $v = $pasta.Name
    $temRevit = (Test-Path "C:\Program Files\Autodesk\Revit $v") -or (Test-Path "$env:APPDATA\Autodesk\Revit\Addins\$v")
    if (-not $temRevit) { continue }
    $dest = "$env:APPDATA\Autodesk\Revit\Addins\$v"
    New-Item -ItemType Directory -Force $dest | Out-Null
    try {
        Copy-Item (Join-Path $pasta.FullName 'TelhadoCompleto.addin') $dest -Force
        Copy-Item (Join-Path $pasta.FullName 'TelhadoCompleto') $dest -Recurse -Force
        $feitas += $v
    } catch {
        Write-Host "Revit $v : não consegui copiar (feche o Revit e rode de novo)." -ForegroundColor Yellow
    }
}
if ($feitas.Count -eq 0) {
    Write-Host 'Nenhuma versão do Revit (2021 a 2026) encontrada.' -ForegroundColor Yellow
} else {
    Write-Host ("Instalado no Revit " + ($feitas -join ', ') + '. Abra o Revit: aba "Telhado".') -ForegroundColor Green
}
