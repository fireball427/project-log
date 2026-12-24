# Puts a "Project log" shortcut on the desktop. Run it again if this folder moves.
$ErrorActionPreference = 'Stop'
$path = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Project log.lnk'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$link.TargetPath = Join-Path $PSScriptRoot 'log.cmd'
$link.WorkingDirectory = $PSScriptRoot
$link.IconLocation = Join-Path $PSScriptRoot 'assets\star.ico'
$link.Description = 'Rebuild and open the project log'
$link.WindowStyle = 7  # minimized, because the page is what matters
$link.Save()
"Made $path"
