# Platform Builder bootstrap for Windows. Called stage by stage by the Inno Setup installer (or run by hand with -Step all).
# Installs Python 3.12 and Node.js 22 per-user (no admin) if missing, creates a venv, installs requirements.
param(
    [Parameter(Mandatory=$true)][string]$AppDir,
    [ValidateSet("vcredist","python","node","venv","all")][string]$Step = "all",
    [string]$StatusFile = ""   # the Inno Setup wizard shows the last line written here under its progress bar
)
$ErrorActionPreference = "Stop"
function Say([string]$Message) {
    Write-Host $Message
    if ($StatusFile) { try { Add-Content -Path $StatusFile -Value $Message -Encoding ASCII } catch {} }
}
# Runs a native command, sending every output line to the log and the wizard. Returns its exit code.
function Invoke-Logged([string]$Exe, [string[]]$CommandArgs) {
    $previous = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    & $Exe @CommandArgs 2>&1 | ForEach-Object { $line = "$_".Trim(); if ($line) { Say $line } }
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    return $code
}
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
    Say "==> Checking Microsoft Visual C++ Redistributable"
    $key = "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64"
    $v = (Get-ItemProperty $key -ErrorAction SilentlyContinue).Version
    if ($v -and ([version]($v.TrimStart("v")) -ge [version]"14.40")) { Say "Already installed ($v)."; return }
    Say "Downloading the Visual C++ Redistributable (administrator permission will be requested)..."
    $inst = Join-Path $tmp "vc_redist.x64.exe"
    Invoke-WebRequest "https://aka.ms/vs/17/release/vc_redist.x64.exe" -OutFile $inst
    $p = Start-Process $inst -ArgumentList "/install","/quiet","/norestart" -Verb RunAs -Wait -PassThru
    # 0 = ok, 3010 = ok but restart recommended, 1638 = a newer version is already installed
    if (@(0,3010,1638) -notcontains $p.ExitCode) { throw "Visual C++ Redistributable installation failed (exit code $($p.ExitCode))." }
}

function Step-Python {
    Say "==> Checking Python"
    if (Find-Python) { Say "Python already installed."; return }
    Say "Downloading Python $PyVersion (about 25 MB)..."
    $inst = Join-Path $tmp "python-$PyVersion-amd64.exe"
    Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-amd64.exe" -OutFile $inst
    Say "Installing Python $PyVersion..."
    Start-Process $inst -ArgumentList "/quiet","InstallAllUsers=0","PrependPath=1","Include_launcher=0","Include_test=0" -Wait
    if (-not (Test-Path $defaultPython)) { throw "Python installation failed." }
}

function Step-Node {
    Say "==> Checking Node.js"
    $nodeDir = Join-Path $AppDir "runtime\node"
    if ((Get-Command npm -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $nodeDir "npm.cmd"))) {
        Say "Node.js already installed."; return
    }
    Say "Downloading Node.js $NodeVersion (about 30 MB)..."
    $zip = Join-Path $tmp "node.zip"
    Invoke-WebRequest "https://nodejs.org/dist/v$NodeVersion/node-v$NodeVersion-win-x64.zip" -OutFile $zip
    Say "Extracting Node.js $NodeVersion..."
    Expand-Archive $zip -DestinationPath $tmp -Force
    New-Item -ItemType Directory -Force (Split-Path $nodeDir) | Out-Null
    if (Test-Path $nodeDir) { Remove-Item $nodeDir -Recurse -Force }
    Move-Item (Join-Path $tmp "node-v$NodeVersion-win-x64") $nodeDir
}

function Step-Venv {
    Say "==> Creating virtual environment and installing requirements"
    $python = Find-Python
    if (-not $python) { throw "Python was not found." }
    $venv = Join-Path $AppDir ".venv"
    Say "Creating the virtual environment..."
    if ((Invoke-Logged $python @("-m","venv","--clear",$venv)) -ne 0) { throw "Could not create the virtual environment." }
    Say "Updating pip..."
    Invoke-Logged "$venv\Scripts\python.exe" @("-m","pip","install","--upgrade","pip","--progress-bar","off") | Out-Null
    Say "Installing the Python packages (this is the longest step)..."
    if ((Invoke-Logged "$venv\Scripts\python.exe" @("-m","pip","install","-r",(Join-Path $AppDir "requirements.txt"),"--progress-bar","off")) -ne 0) { throw "pip install failed." }
}

try {
switch ($Step) {
    "vcredist" { Step-VCRedist }
    "python" { Step-Python }
    "node"   { Step-Node }
    "venv"   { Step-Venv }
    "all"    { Step-VCRedist; Step-Python; Step-Node; Step-Venv }
}
Say "Done."
} catch {
    Say "ERROR: $($_.Exception.Message)"
    exit 1
}
