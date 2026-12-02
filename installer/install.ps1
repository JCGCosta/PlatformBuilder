# Platform Builder bootstrap for Windows. Called stage by stage by the Inno Setup installer (or run by hand with -Step all).
# Installs Python 3.12 and Node.js 22 per-user (no admin) if missing, creates a venv, installs requirements.
param(
    [Parameter(Mandatory=$true)][string]$AppDir,
    [ValidateSet("python","node","venv","all")][string]$Step = "all"
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$PyVersion = "3.12.8"; $NodeVersion = "22.12.0"
try { Start-Transcript -Path (Join-Path $AppDir "install.log") -Append | Out-Null } catch {}
$tmp = Join-Path $env:TEMP "pb_setup"; New-Item -ItemType Directory -Force $tmp | Out-Null
$defaultPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"

function Find-Python {
    foreach ($c in @("py -3.12","py -3.11","py -3.10","py -3","python")) {
        try {
            $parts = $c -split " "
            $exe = & $parts[0] @($parts[1..9]) -c "import sys,venv;assert sys.version_info>=(3,10);print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe -and $exe -notmatch "WindowsApps") { return $exe }
        } catch {}
    }
    if (Test-Path $defaultPython) { return $defaultPython }
    return $null
}

function Step-Python {
    Write-Host "==> Checking Python"
    if (Find-Python) { Write-Host "Python already installed."; return }
    Write-Host "Downloading Python $PyVersion..."
    $inst = Join-Path $tmp "python-$PyVersion-amd64.exe"
    Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-amd64.exe" -OutFile $inst
    Start-Process $inst -ArgumentList "/quiet","InstallAllUsers=0","PrependPath=1","Include_launcher=0","Include_test=0" -Wait
    if (-not (Test-Path $defaultPython)) { throw "Python installation failed." }
}

function Step-Node {
    Write-Host "==> Checking Node.js"
    $nodeDir = Join-Path $AppDir "runtime\node"
    if ((Get-Command npm -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $nodeDir "npm.cmd"))) {
        Write-Host "Node.js already installed."; return
    }
    Write-Host "Downloading Node.js $NodeVersion..."
    $zip = Join-Path $tmp "node.zip"
    Invoke-WebRequest "https://nodejs.org/dist/v$NodeVersion/node-v$NodeVersion-win-x64.zip" -OutFile $zip
    Expand-Archive $zip -DestinationPath $tmp -Force
    New-Item -ItemType Directory -Force (Split-Path $nodeDir) | Out-Null
    if (Test-Path $nodeDir) { Remove-Item $nodeDir -Recurse -Force }
    Move-Item (Join-Path $tmp "node-v$NodeVersion-win-x64") $nodeDir
}

function Step-Venv {
    Write-Host "==> Creating virtual environment and installing requirements"
    $python = Find-Python
    if (-not $python) { throw "Python was not found." }
    $venv = Join-Path $AppDir ".venv"
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." }
    & "$venv\Scripts\python.exe" -m pip install --upgrade pip
    & "$venv\Scripts\python.exe" -m pip install -r (Join-Path $AppDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip install failed." }
}

switch ($Step) {
    "python" { Step-Python }
    "node"   { Step-Node }
    "venv"   { Step-Venv }
    "all"    { Step-Python; Step-Node; Step-Venv }
}
Write-Host "Done."
