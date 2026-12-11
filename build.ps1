# Compila o add-in para cada versão do Revit e monta:
#   dist\<versão>\TelhadoCompleto.addin + dist\<versão>\TelhadoCompleto\TelhadoCompleto.dll
#   dist\TelhadoCompleto-<versão do plugin>.zip   (para anexar no GitHub Releases)
#   .\build.ps1                 -> todas as versões (2021 a 2026)
#   .\build.ps1 -Versoes 2026   -> só uma
param(
    [string[]]$Versoes = @('2021', '2022', '2023', '2024', '2025', '2026'),
    [string]$Config = 'Release'
)
$ErrorActionPreference = 'Stop'
$raiz = $PSScriptRoot
$proj = Join-Path $raiz 'src\TelhadoCompleto\TelhadoCompleto.csproj'

# .NET SDK: o instalado no usuário (sem administrador) ou o do sistema
$dotnet = Join-Path $env:LOCALAPPDATA 'Microsoft\dotnet-sdk\dotnet.exe'
if (-not (Test-Path $dotnet)) { $dotnet = 'dotnet' }

foreach ($v in $Versoes) {
    Write-Host "=== Revit $v ===" -ForegroundColor Cyan
    $destino = Join-Path $raiz "dist\$v"
    if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
    & $dotnet build $proj -c $Config "-p:RevitVersion=$v" -o (Join-Path $destino 'TelhadoCompleto') -v q
    if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar para o Revit $v" }
    Get-ChildItem (Join-Path $destino 'TelhadoCompleto') -Filter *.pdb | Remove-Item
    Copy-Item (Join-Path $raiz 'deploy\TelhadoCompleto.addin') $destino
}

# Pacote para distribuir: pastas das versões + instalador
$versao = ([xml](Get-Content $proj)).Project.PropertyGroup.Version | Where-Object { $_ } | Select-Object -First 1
$pacote = Join-Path $raiz "dist\pacote"
if (Test-Path $pacote) { Remove-Item $pacote -Recurse -Force }
New-Item -ItemType Directory $pacote | Out-Null
foreach ($v in $Versoes) { Copy-Item (Join-Path $raiz "dist\$v") (Join-Path $pacote $v) -Recurse }
Copy-Item (Join-Path $raiz 'deploy\instalar.bat') $pacote
Copy-Item (Join-Path $raiz 'deploy\instalar.ps1') $pacote
Copy-Item (Join-Path $raiz 'deploy\LEIA-ME.txt') $pacote
$zip = Join-Path $raiz "dist\TelhadoCompleto-$versao.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $pacote '*') -DestinationPath $zip
Write-Host "Pronto: $zip" -ForegroundColor Green
