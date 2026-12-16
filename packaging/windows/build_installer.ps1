# Gèle Iris avec PyInstaller puis construit l'installeur NSIS à partir du
# même build (jamais deux gels PyInstaller séparés — même raison que
# packaging/linux/build_all.sh).
#
# Usage : powershell -File packaging\windows\build_installer.ps1
# Doit tourner sur un vrai Windows (PyInstaller ne fait pas de cross-compilation)
# avec pyinstaller installé (requirements-dev.txt) et NSIS (makensis.exe —
# `winget install NSIS.NSIS`, ou https://nsis.sourceforge.io/).

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path

Write-Host "=== 1/2 : gel PyInstaller (dist\iris-agent\) ==="
Push-Location $ProjectRoot
try {
    pyinstaller packaging\iris_agent.spec --distpath dist --workpath build --noconfirm
} finally {
    Pop-Location
}

$Version = (Get-Content (Join-Path $ProjectRoot "VERSION") -Raw).Trim()

Write-Host "=== 2/2 : installeur NSIS (version $Version) ==="
$MakensisCmd = Get-Command makensis.exe -ErrorAction SilentlyContinue
if ($MakensisCmd) {
    $MakensisPath = $MakensisCmd.Source
} elseif (Test-Path "C:\Program Files (x86)\NSIS\makensis.exe") {
    $MakensisPath = "C:\Program Files (x86)\NSIS\makensis.exe"
} else {
    throw "makensis.exe introuvable - installe NSIS (winget install NSIS.NSIS) ou ajoute-le au PATH."
}

& $MakensisPath "/DVERSION=$Version" (Join-Path $ScriptDir "installer.nsi")
if ($LASTEXITCODE -ne 0) {
    throw "makensis a échoué (code $LASTEXITCODE)."
}

Write-Host "=== Terminé : voir dist\ ==="
Get-ChildItem (Join-Path $ProjectRoot "dist") -Filter "Iris-Agent-Setup-*.exe"
