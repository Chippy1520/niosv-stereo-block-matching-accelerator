# Run in Windows PowerShell from any folder. Keep console enabled for CLI use.
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path "$PSScriptRoot/../..").Path
Push-Location $repo
try {
  python -m PyInstaller --noconfirm --clean --onefile --console --name StereoUSB --distpath build/windows-dist --workpath build/windows-work --specpath build --add-data "$repo/host/windows/bridge.tcl;." --add-data "$repo/host/windows/mock.tcl;." host/windows/desktop.py
  if ($LASTEXITCODE) { exit $LASTEXITCODE }
  & .\build\windows-dist\StereoUSB.exe --self-test
  if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally { Pop-Location }
