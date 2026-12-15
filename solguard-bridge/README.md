# solGuard Live Scan bridge

Place `solguard-bridge` beside `solguard-core` and `solguard-web`. The bridge uses the existing Core CLI and does not require changes to the Core files.

1. Copy `solguard-bridge/frontend/LiveScan.jsx` into `solguard-web/src/pages/LiveScan.jsx`. Keep your existing `/live-scan` route.
2. From the parent folder, start the bridge in PowerShell.

   ```powershell
   py .\solguard-bridge\server.py
   ```

3. Start the React site in a second PowerShell terminal.

   ```powershell
   cd .\solguard-web
   npm.cmd run dev
   ```

4. Open Live Scan, paste or open a Solidity contract, then press **Run Scan**.

The bridge looks for Core’s `.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on Unix. If you use a different environment or folder, give it explicitly.

```powershell
py .\solguard-bridge\server.py --core "C:\path\to\solguard-core" --python "C:\path\to\python.exe"
```

The default analyzer set is Slither, Aderyn, and solc. These need to work in your existing Core setup. To test with just solc, add `--tools solc`. If Vite prints a different local port, restart the bridge with `--origin http://localhost:5174`, replacing the URL with Vite’s origin. The default bridge endpoint is `http://127.0.0.1:8787/api/scan`. Set `VITE_SCAN_URL` in the frontend if you change the bridge port.

Analysis starts when the CLI starts. The bridge shows structural progress when Core logs that it is extracting graphs. The existing CLI writes graph counts and findings into its report at the end, so the Unified Graph checkpoint and final findings update from that report. An incomplete scan can still show available findings. Encoder is marked skipped for the current setup without a checkpoint.

**Stop waiting** closes the browser request. Core may finish its current run before another scan can start. The bridge binds to loopback, serves one scan at a time, and uses temporary files. It scans a single file, so imports that depend on missing project files may fail.
