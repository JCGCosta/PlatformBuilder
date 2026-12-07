# Platform Builder bootstrap for Windows. Called stage by stage by the Inno Setup installer (or run by hand with -Step all).
# Installs Python 3.12 and Node.js 22 per-user (no admin) if missing, creates a venv, installs requirements.
param(
    [Parameter(Mandatory=$true)][string]$AppDir,
    [ValidateSet("vcredist","python","node","venv","all")][string]$Step = "all"
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$PyVersion = "3.12.8"; $NodeVersion = "22.12.0"
try { Start-Transcript -Path (Join-Path $AppDir "install.log") -Append | Out-Null } catch {}
$tmp = Join-Path $env:TEMP "pb_setup"; New-Item -ItemType Directory -Force $tmp | Out-Null
$defaultPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"

# Conda/Anaconda interpreters are skipped on purpose: a venv built from them loads conda's old msvcp140.dll
# and Qt fails with "DLL load failed while importing QtCore".
function Find-Python {
    foreach ($c in @("py -3.12","py -3.11","py -3.10","py -3","python")) {
        try {
            $parts = $c -split " "
            $exe = & $parts[0] @($parts[1..9]) -c "import sys,os,venv;assert sys.version_info>=(3,10);assert not os.path.exists(os.path.join(sys.base_prefix,'conda-meta'));print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe -and $exe -notmatch "WindowsApps") { return $exe }
        } catch {}
    }
    if (Test-Path $defaultPython) { return $defaultPython }
    return $null
}

function Step-VCRedist {
    # Qt (PySide6) needs a recent Microsoft Visual C++ runtime; an old/missing one gives "DLL load failed while importing QtWidgets".
    Write-Host "==> Checking Microsoft Visual C++ Redistributable"
    $key = "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64"
    $v = (Get-ItemProperty $key -ErrorAction SilentlyContinue).Version
    if ($v -and ([version]($v.TrimStart("v")) -ge [version]"14.40")) { Write-Host "Already installed ($v)."; return }
    Write-Host "Downloading the Visual C++ Redistributable (administrator permission will be requested)..."
    $inst = Join-Path $tmp "vc_redist.x64.exe"
    Invoke-WebRequest "https://aka.ms/vs/17/release/vc_redist.x64.exe" -OutFile $inst
    $p = Start-Process $inst -ArgumentList "/install","/quiet","/norestart" -Verb RunAs -Wait -PassThru
    # 0 = ok, 3010 = ok but restart recommended, 1638 = a newer version is already installed
    if (@(0,3010,1638) -notcontains $p.ExitCode) { throw "Visual C++ Redistributable installation failed (exit code $($p.ExitCode))." }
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
    & $python -m venv --clear $venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." }
    & "$venv\Scripts\python.exe" -m pip install --upgrade pip
    & "$venv\Scripts\python.exe" -m pip install -r (Join-Path $AppDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip install failed." }
}

switch ($Step) {
    "vcredist" { Step-VCRedist }
    "python" { Step-Python }
    "node"   { Step-Node }
    "venv"   { Step-Venv }
    "all"    { Step-VCRedist; Step-Python; Step-Node; Step-Venv }
}
Write-Host "Done."
