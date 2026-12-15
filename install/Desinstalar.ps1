# Remove o add-in TelhadoCompleto de todas as versoes do Revit (usuario atual).
$root = "$env:APPDATA\Autodesk\Revit\Addins"
Get-ChildItem $root -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $m = Join-Path $_.FullName 'TelhadoCompleto.addin'
    $d = Join-Path $_.FullName 'TelhadoCompleto'
    if ((Test-Path $m) -or (Test-Path $d)) {
        Remove-Item $m -Force -ErrorAction SilentlyContinue
        Remove-Item $d -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host "Removido do Revit $($_.Name)"
    }
}
Write-Host 'Pronto.'
