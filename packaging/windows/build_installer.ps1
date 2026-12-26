# Gèle Iris avec PyInstaller puis construit l'installeur NSIS à partir du
# même build (jamais deux gels PyInstaller séparés — même raison que
# packaging/linux/build_all.sh).
#
# Usage : powershell -File packaging\windows\build_installer.ps1 [-WithSharedKey]
# -WithSharedKey : demande une clé Groq et la livre dans un installeur "-prive",
# à donner seulement à des proches (elle peut en être extraite), jamais à publier.
#
# À lancer avec l'environnement Python du projet activé. Doit tourner sur un vrai Windows (PyInstaller ne fait pas de cross-compilation)
# avec pyinstaller installé (requirements-dev.txt) et NSIS (makensis.exe —
# `winget install NSIS.NSIS`, ou https://nsis.sourceforge.io/).

param([switch]$WithSharedKey)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$Version = (Get-Content (Join-Path $ProjectRoot "VERSION") -Raw).Trim()
$NsisOptions = @("/INPUTCHARSET", "UTF8", "/DVERSION=$Version")
$KeyFile = Join-Path $env:TEMP "iris-shared-$PID.key"

$MakensisCmd = Get-Command makensis.exe -ErrorAction SilentlyContinue
if ($MakensisCmd) {
    $MakensisPath = $MakensisCmd.Source
} elseif (Test-Path "C:\Program Files (x86)\NSIS\makensis.exe") {
    $MakensisPath = "C:\Program Files (x86)\NSIS\makensis.exe"
} else {
    throw "makensis.exe introuvable - installe NSIS (winget install NSIS.NSIS) ou ajoute-le au PATH."
}

Push-Location $ProjectRoot
try {
    if ($WithSharedKey) {
        python scripts\export_shared_key.py $KeyFile
        if ($LASTEXITCODE -ne 0) { throw "Pas de cle, pas d'installeur prive." }
        $NsisOptions += "/DSHARED_KEY_FILE=$KeyFile"
    }

    Write-Host "=== 1/3 : correcteur de Writing Coach, voix d'Iris ==="
    if (Test-Path (Join-Path $env:APPDATA "iris_agent\language_tool\java")) {
        Write-Host "Correcteur deja pret."
    } else {
        python scripts\build_language_tool.py
        if ($LASTEXITCODE -ne 0) { throw "Correcteur non construit (code $LASTEXITCODE)." }
    }
    # Le dernier fichier copie : un dossier prepare avant le podcast n'a pas sa seconde voix.
    if (Test-Path (Join-Path $env:APPDATA "iris_agent\voice\en\second_speaker.safetensors")) {
        Write-Host "Voix deja prete."
    } else {
        python scripts\build_voice.py
        if ($LASTEXITCODE -ne 0) { throw "Voix non construite (code $LASTEXITCODE)." }
    }

    Write-Host "=== 2/3 : gel PyInstaller (dist\iris-agent\) ==="
    python -m PyInstaller packaging\iris_agent.spec --distpath dist --workpath build --noconfirm
    # Sans cet arret, l'installeur contiendrait le gel precedent.
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller a echoue (code $LASTEXITCODE)." }

    Write-Host "=== 3/3 : installeur NSIS (version $Version) ==="
    & $MakensisPath $NsisOptions packaging\windows\installer.nsi
    if ($LASTEXITCODE -ne 0) { throw "makensis a echoue (code $LASTEXITCODE)." }
} finally {
    if (Test-Path $KeyFile) { Remove-Item $KeyFile -Force }
    Pop-Location
}

Write-Host "=== Termine : voir dist\ ==="
Get-ChildItem (Join-Path $ProjectRoot "dist") -Filter "Iris-Agent-Setup-*.exe"
