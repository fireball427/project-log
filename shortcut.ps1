# Puts a "Project log" shortcut on the desktop. Run it again if this folder moves.
$ErrorActionPreference = 'Stop'
# The first run asks for the settings, which nobody would see in the shortcut's minimized window.
if (-not (Test-Path (Join-Path $PSScriptRoot 'config.toml'))) {
    Push-Location $PSScriptRoot
    try { uv run --locked project-log } finally { Pop-Location }
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
$path = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Project log.lnk'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$link.TargetPath = Join-Path $PSScriptRoot 'log.cmd'
$link.WorkingDirectory = $PSScriptRoot
$link.IconLocation = Join-Path $PSScriptRoot 'assets\star.ico'
$link.Description = 'Rebuild and open the project log'
$link.WindowStyle = 7  # minimized, because the page is what matters
$link.Save()
"Made $path"
