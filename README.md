```powershell
cd D:\daud-fyp\solguard-fyp
if (-not (Test-Path '.\solguard-core\.venv\Scripts\python.exe')) {
    py -3 -m venv .\solguard-core\.venv
}
$corePython = (Resolve-Path '.\solguard-core\.venv\Scripts\python.exe').Path
& $corePython -m pip install -e .\solguard-core slither-analyzer

$toolsDir = (New-Item -ItemType Directory -Force '.\solguard-tools').FullName
$solcBase = 'https://binaries.soliditylang.org/windows-amd64'
if (-not (Test-Path (Join-Path $toolsDir 'solc.exe'))) {
    $solcFile = (Invoke-RestMethod "$solcBase/list.json").releases.'0.8.37'
    Invoke-WebRequest "$solcBase/$solcFile" -OutFile (Join-Path $toolsDir 'solc.exe')
}
$env:Path = "$toolsDir;$(Split-Path $corePython);$env:Path"
solc --version
slither --version
py .\solguard-bridge\server.py --tools slither,solc
```

```powershell
cd D:\daud-fyp\solguard-fyp\solguard-web
if (Test-Path '.\package-lock.json') { npm.cmd ci } else { npm.cmd install }
npm.cmd run dev -- --host localhost --port 5173 --strictPort --open /live-scan
```
