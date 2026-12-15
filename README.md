# solGuard FYP

Run Solidity scans and inspect the findings and graphs in the Live Scan page.

## Prerequisites

Windows, PowerShell, Python 3.10 or newer, and Node.js with npm. With Git installed, if you haven’t cloned the repo yet, run:

```powershell
git clone https://github.com/sdaud111/solguard-fyp.git
cd solguard-fyp
```

## 1. Start the scan bridge

From the repo root, paste this block into PowerShell. It creates Core’s virtual environment if needed, installs Slither, and sets up Solidity 0.8.37. Keep this terminal running.

```powershell
if (-not (Test-Path '.\solguard-core\.venv\Scripts\python.exe')) {
    py -3 -m venv .\solguard-core\.venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
}
$corePython = (Resolve-Path '.\solguard-core\.venv\Scripts\python.exe').Path
& $corePython -m pip install -e .\solguard-core slither-analyzer
if ($LASTEXITCODE -ne 0) { throw "Python dependency install failed." }

$toolsDir = (New-Item -ItemType Directory -Force '.\solguard-tools').FullName
$solcBase = 'https://binaries.soliditylang.org/windows-amd64'
if (-not (Test-Path (Join-Path $toolsDir 'solc.exe'))) {
    $solcFile = (Invoke-RestMethod "$solcBase/list.json").releases.'0.8.37'
    Invoke-WebRequest "$solcBase/$solcFile" -OutFile (Join-Path $toolsDir 'solc.exe')
}
$env:Path = "$toolsDir;$(Split-Path $corePython);$env:Path"
solc --version
slither --version
& $corePython .\solguard-bridge\server.py --tools slither,solc
```

## 2. Start the website

Open a second PowerShell terminal at the repo root. This installs the frontend packages and opens Live Scan.

```powershell
cd .\solguard-web
if (Test-Path '.\package-lock.json') { npm.cmd ci } else { npm.cmd install }
if ($LASTEXITCODE -ne 0) { throw "Frontend dependency install failed." }
npm.cmd run dev -- --host localhost --port 5173 --strictPort --open /live-scan
```

On the Live Scan page, open `solguard-core/samples/Counter.sol` or paste a Solidity 0.8.x contract, then click **Run Scan**. The bridge runs on port 8787 and the website runs on port 5173.
