# WinUI 3 migration shell

This is the first migration slice. The existing PySide6 application remains
the production UI and starts a localhost-only JSON bridge on port `8765`.
The WinUI 3 shell connects to that bridge and demonstrates the native Fluent
surface, device state, preview settings, and basic listening commands.

## Run

1. Run `powershell -ExecutionPolicy Bypass -File .\tools\run_winui.ps1`.
   This starts the Python service host with its legacy window hidden and then
   launches the WinUI shell. Alternatively, start the Python app with
   `python -m teleprompter_app.main` and open the project manually.
2. Open `winui/Teleprompter.WinUI/Teleprompter.WinUI.csproj` in Visual Studio
   with the Windows App SDK / WinUI workload installed.
3. Run the `x64` target. The shell reports when the Python bridge is unavailable.

The bridge can be moved to another port with `TELEPROMPTER_IPC_PORT`; update
`MainWindow.xaml.cs` to use the same port. The next migration slices can move
script editing, preview frames, recording controls, and speech events behind
the same protocol without changing the current PySide6 fallback.
