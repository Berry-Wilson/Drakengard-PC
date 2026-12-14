# Removes Drakengard from this PC, as the launcher's Uninstall window chose. The launcher copies the
# saves first, then copies this script and build_tools.ps1 to a folder in Temp, writes plan.json
# beside them and closes; this runs from there, because a program can't delete the folder it runs
# from. plan.json holds:
#
#   Folder       the release folder, deleted for good (refused unless it is one: see Test-ReleaseFolder);
#                empty when it stays
#   LauncherPid  the launcher, waited for
#   Paths        files and folders the release used outside its folder (a saves folder, a controls file)
#   Variables    the user's PS2X_ environment variables
#   BuildTools   Ids from build_tools.ps1 -List; removed with administrator rights
#   SavesCopy    where the launcher copied the saves, for the last message
#
# Windows PowerShell 5.1, nothing else needed.
param([Parameter(Mandatory)][string]$Plan)

$ErrorActionPreference = "Stop"
$Host.UI.RawUI.WindowTitle = "Uninstalling Drakengard"
$here = Split-Path -Parent $PSCommandPath
$todo = Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
$failed = @()

# Folders that hold more than Drakengard, which nothing here may delete or be inside of.
function Test-ProtectedPath([string]$path) {
    $full = [IO.Path]::GetFullPath($path).TrimEnd('\')
    if ($full.Length -le 3) { return $true } # a drive
    $kept = @("UserProfile", "Desktop", "MyDocuments", "ProgramFiles", "ProgramFilesX86", "Windows", "ApplicationData",
              "LocalApplicationData", "CommonApplicationData", "MyPictures", "MyMusic", "MyVideos") |
        ForEach-Object { [Environment]::GetFolderPath($_) } | Where-Object { $_ }
    $kept += Join-Path ([Environment]::GetFolderPath("UserProfile")) "Downloads"
    foreach ($k in $kept) {
        $k = $k.TrimEnd('\')
        # The folder itself, or one that holds it (C:\Users holds the profile).
        if ($full -ieq $k -or $k.StartsWith($full + "\", [StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    $false
}

# A release folder as make_release.py makes it, and not a developer's checkout.
function Test-ReleaseFolder([string]$path) {
    if (-not $path -or -not (Test-Path -LiteralPath $path -PathType Container)) { return "it doesn't exist" }
    if (Test-ProtectedPath $path) { return "it holds more than Drakengard" }
    foreach ($name in "drakengard-launcher.exe", "README.txt", "THIRD_PARTY_NOTICES.txt", "tools\setup_game.py") {
        if (-not (Test-Path -LiteralPath (Join-Path $path $name))) { return "it has no $name, so it isn't a Drakengard release" }
    }
    if (Test-Path -LiteralPath (Join-Path $path ".git")) { return "it is a git checkout, not a release" }
    $null
}

function Remove-ForGood([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return }
    if (Test-Path -LiteralPath $path -PathType Container) {
        # rd is much faster than Remove-Item on a folder of many files, and takes long paths.
        & cmd.exe /d /c "rd /s /q `"\\?\$path`"" 2>$null
    }
    else {
        Remove-Item -LiteralPath $path -Force
    }
    if (Test-Path -LiteralPath $path) { throw "some files are still in use" }
}

$folder = if ($todo.Folder) { [IO.Path]::GetFullPath($todo.Folder).TrimEnd('\') } else { "" }
Write-Host "Uninstalling Drakengard" -ForegroundColor Cyan
Write-Host ""
$problem = if ($folder) { Test-ReleaseFolder $folder } else { $null }
if ($problem) {
    Write-Host "Nothing was removed: $folder can't be uninstalled, because $problem." -ForegroundColor Red
    Read-Host "Press Enter to close" | Out-Null
    exit 1
}

# ---- Wait for the launcher and the game ---------------------------------------------------------

if ($todo.LauncherPid) {
    Write-Host "Waiting for the launcher to close..."
    try { Wait-Process -Id $todo.LauncherPid -Timeout 30 -ErrorAction Stop } catch [Microsoft.PowerShell.Commands.ProcessCommandException] { }
}
while ($folder) {
    $running = @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($folder + "\", [StringComparison]::OrdinalIgnoreCase) })
    if ($running.Count -eq 0) { break }
    Write-Host "These programs from the Drakengard folder are still running:" -ForegroundColor Yellow
    foreach ($p in $running) { Write-Host "  $($p.ProcessName) ($($p.Path))" }
    $answer = Read-Host "Close them, then press Enter (or type q to stop without removing anything)"
    if ($answer.Trim().ToLower() -eq "q") { exit 1 }
}

# ---- Build tools --------------------------------------------------------------------------------

$tools = @($todo.BuildTools | Where-Object { $_ })
if ($tools.Count -gt 0) {
    Write-Host "Removing $($tools.Count) build tool(s). Windows asks for administrator rights..."
    $ids = Join-Path $here "build_tools.txt"
    $result = Join-Path $here "build_tools_failed.txt"
    Set-Content -LiteralPath $ids -Value $tools -Encoding UTF8
    $ps = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
    try {
        $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$(Join-Path $here 'build_tools.ps1')`"",
                  "-RemoveList", "`"$ids`"", "-ResultFile", "`"$result`"")
        $p = Start-Process $ps -Verb RunAs -ArgumentList $argList -Wait -PassThru
        if (Test-Path -LiteralPath $result) { $failed += @(Get-Content -LiteralPath $result -Encoding UTF8 | Where-Object { $_ }) }
        elseif ($p.ExitCode -ne 0) { $failed += "The build tools (exit code $($p.ExitCode))" }
    }
    catch {
        $failed += "The build tools: administrator rights weren't given, so none were removed"
    }
}

# ---- Environment variables ----------------------------------------------------------------------

foreach ($name in @($todo.Variables | Where-Object { $_ -like "PS2X_*" })) {
    Write-Host "Removing the environment variable $name..."
    [Environment]::SetEnvironmentVariable($name, $null, "User")
}

# ---- Files outside the folder, then the folder --------------------------------------------------

foreach ($path in @($todo.Paths | Where-Object { $_ })) {
    if (Test-ProtectedPath $path) { $failed += "$path (it holds more than Drakengard)"; continue }
    Write-Host "Deleting $path..."
    try { Remove-ForGood $path } catch { $failed += "$path ($($_.Exception.Message))" }
}

if ($folder) {
    Write-Host "Deleting $folder..."
    try { Remove-ForGood $folder } catch { $failed += "$folder ($($_.Exception.Message))" }
}

# ---- Done ---------------------------------------------------------------------------------------

Write-Host ""
if ($failed.Count -gt 0) {
    Write-Host "These weren't removed:" -ForegroundColor Red
    foreach ($f in $failed) { Write-Host "  $f" }
    Write-Host ""
}
else {
    Write-Host "Drakengard was uninstalled." -ForegroundColor Green
}
if ($todo.SavesCopy) { Write-Host "Your saves, screenshots and settings are in $($todo.SavesCopy)" -ForegroundColor Green }
Read-Host "Press Enter to close" | Out-Null

# This script's own folder in Temp; the script is already read, so it can go too.
Set-Location $env:TEMP
Remove-Item -LiteralPath $here -Recurse -Force -ErrorAction SilentlyContinue
