# WinUI 3 Build Prerequisites

## Development machine

- Windows 10 version 1809 (build 17763) or later; Windows 11 is recommended.
- Visual Studio Build Tools or Visual Studio with the Desktop development with C++ workload, Windows 10/11 SDK, MSVC toolset, and .NET desktop build tools.
- .NET SDK compatible with the project target (`net8.0-windows10.0.19041.0`).
- NuGet access to Microsoft.WindowsAppSDK 1.6.x (the current restore resolved `1.6.250205002`).
- Python environment with the project requirements, Vosk models, and FFmpeg/FFprobe available through the existing resolver.

Official references: [WinUI 3](https://learn.microsoft.com/windows/apps/winui/winui3/), [Windows App SDK](https://learn.microsoft.com/windows/apps/windows-app-sdk/), and [Visual Studio desktop C++ workload](https://learn.microsoft.com/visualstudio/install/modify-visual-studio).

## Verification

```powershell
dotnet --info
Get-Command msbuild
& "${env:ProgramFiles(x86)}\Microsoft Visual Studio\18\BuildTools\MSBuild\Current\Bin\amd64\MSBuild.exe" `
  .\winui\Teleprompter.WinUI\Teleprompter.WinUI.csproj /restore /t:Build `
  /p:Configuration=Debug /p:Platform=x64
```

Run the migration shell with:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\run_winui.ps1
```

The output must be tested on a clean machine before distribution. The repository does not yet contain a self-contained Python runtime or installer; packaging is therefore a later migration phase.
