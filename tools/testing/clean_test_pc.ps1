# Makes a test PC clean again before trying a new release zip, so nothing installed on it can hide a
# file missing from the package.
#
#   clean_test_pc.ps1           list what is there: changes nothing
#   clean_test_pc.ps1 -Clean    the same list, then asks before removing each item
#
# A release installs nothing into Windows: its build tools, Python and FFmpeg stay in its own folder.
# What this finds is everything else that could stand in for a missing file: Visual Studio and its
# Build Tools, the Visual C++ runtime, Windows SDKs, Python, Git, CMake, LLVM, MinGW, Qt, and old
# extracted release folders (which hold that copy's saves). Run it on the test PC, never on a PC
# you build on. Removing needs administrator rights; with -Clean it asks Windows for them.
#
# Windows PowerShell 5.1, nothing else needed. clean_test_pc.bat runs it with a double-click.
param(
    [switch]$Clean,
    # More folders to search for extracted releases, besides Downloads, Desktop and Documents.
    [string[]]$SearchFolder = @()
)

$ErrorActionPreference = "Stop"

# 32-bit PowerShell on 64-bit Windows sees a redirected registry and misses most 64-bit programs, so
# run again in the 64-bit one (SysNative is how a 32-bit process reaches it).
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $ps64 = Join-Path $env:WINDIR "SysNative\WindowsPowerShell\v1.0\powershell.exe"
    $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $PSCommandPath)
    if ($Clean) { $argList += "-Clean" }
    foreach ($f in $SearchFolder) { $argList += @("-SearchFolder", $f) }
    & $ps64 @argList
    exit $LASTEXITCODE
}

if ($Clean) {
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $admin) {
        $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Clean")
        foreach ($f in $SearchFolder) { $argList += @("-SearchFolder", "`"$f`"") }
        Start-Process powershell -Verb RunAs -ArgumentList $argList
        return
    }
}

# The lists of build tools and how to find and remove them are shared with the release's
# uninstaller: see tools/build_tools.ps1.
. (Join-Path $PSScriptRoot "..\build_tools.ps1")

# ---- Looking ------------------------------------------------------------------------------------

function Find-ReleaseFolders {
    $roots = @([Environment]::GetFolderPath("UserProfile") + "\Downloads", [Environment]::GetFolderPath("Desktop"),
               [Environment]::GetFolderPath("MyDocuments")) + $SearchFolder
    foreach ($root in $roots | Where-Object { $_ -and (Test-Path $_) }) {
        # A release is a folder with the launcher in it, at most two levels down.
        Get-ChildItem $root -Directory -ErrorAction SilentlyContinue | ForEach-Object {
            $_
            Get-ChildItem $_.FullName -Directory -ErrorAction SilentlyContinue
        } | Where-Object { Test-Path (Join-Path $_.FullName "drakengard-launcher.exe") } | ForEach-Object { $_.FullName }
    }
}

function Find-Variables {
    foreach ($scope in "User", "Machine") {
        $vars = [Environment]::GetEnvironmentVariables($scope)
        foreach ($name in $vars.Keys | Where-Object { $_ -like "PS2X_*" -or $_ -in @("QTDIR", "Qt6_DIR", "VCINSTALLDIR", "VSINSTALLDIR") }) {
            [pscustomobject]@{ Scope = $scope; Name = $name; Value = $vars[$name] }
        }
    }
}

# ---- Removing -----------------------------------------------------------------------------------

$script:YesToAll = $false
function Confirm-Step($question) {
    if ($script:YesToAll) { return $true }
    while ($true) {
        $a = (Read-Host "$question [y = yes, n = no, a = yes to all, q = quit]").Trim().ToLower()
        switch ($a) {
            "y" { return $true }
            "n" { return $false }
            "a" { $script:YesToAll = $true; return $true }
            "q" { exit 0 }
        }
    }
}

# ---- Report -------------------------------------------------------------------------------------

Write-Host "Looking for build tools and old releases on $env:COMPUTERNAME..." -ForegroundColor Cyan
# PowerShell names ignore case: none of these may reuse a name from build_tools.ps1 ($Products and so on).
$foundVs = @(Find-VisualStudioInstances)
$foundPrograms = @(Find-Products)
$foundOnPath = @(Find-Commands)
$foundFolders = @(Find-LooseFolders)
$foundReleases = @(Find-ReleaseFolders | Sort-Object -Unique)
$foundVariables = @(Find-Variables)

Write-Host ""
Write-Host "Installed programs:" -ForegroundColor Yellow
if ($foundVs.Count -eq 0 -and $foundPrograms.Count -eq 0) { Write-Host "  none" }
foreach ($vs in $foundVs) { Write-Host ("  Visual Studio instance  {0} {1}  ({2})" -f $vs.displayName, $vs.installationVersion, $vs.installationPath) }
foreach ($p in $foundPrograms) { Write-Host ("  {0,-22} {1} {2}" -f $p.Kind, $p.Name, $p.Version) }

Write-Host "On PATH:" -ForegroundColor Yellow
if ($foundOnPath.Count -eq 0) { Write-Host "  none" }
foreach ($c in $foundOnPath) { Write-Host ("  {0,-12} {1}" -f $c.Name, $c.Path) }

Write-Host "Loose folders:" -ForegroundColor Yellow
if ($foundFolders.Count -eq 0) { Write-Host "  none" }
foreach ($f in $foundFolders) { Write-Host "  $f" }

Write-Host "Extracted releases (each holds that copy's saves in mc0):" -ForegroundColor Yellow
if ($foundReleases.Count -eq 0) { Write-Host "  none" }
foreach ($r in $foundReleases) { Write-Host "  $r" }

Write-Host "Environment variables:" -ForegroundColor Yellow
if ($foundVariables.Count -eq 0) { Write-Host "  none" }
foreach ($v in $foundVariables) { Write-Host ("  {0,-8} {1} = {2}" -f $v.Scope, $v.Name, $v.Value) }

$total = $foundVs.Count + $foundPrograms.Count + $foundFolders.Count + $foundReleases.Count + $foundVariables.Count
Write-Host ""
if ($total -eq 0 -and $foundOnPath.Count -eq 0) {
    Write-Host "This PC is clean: nothing here can stand in for a file the release needs." -ForegroundColor Green
    if ($Clean) { Read-Host "Press Enter to close" | Out-Null }
    return
}
if (-not $Clean) {
    Write-Host "Nothing was changed. Run with -Clean (or clean_test_pc.bat) to remove these, one question each." -ForegroundColor Cyan
    return
}

# ---- Clean --------------------------------------------------------------------------------------

Write-Host "Removing, one question each. Other programs may need the Visual C++ runtime; most games" -ForegroundColor Cyan
Write-Host "reinstall it themselves, but say no if this PC is used for more than testing." -ForegroundColor Cyan
$failed = @()

foreach ($vs in $foundVs) {
    if (-not (Confirm-Step "Uninstall $($vs.displayName) from $($vs.installationPath)?")) { continue }
    $code = Uninstall-VisualStudio $vs.installationPath
    if ($code -ne 0 -and $code -ne 3010) { $failed += "$($vs.displayName) (exit code $code)" }
}

# Visual Studio's own entries go with its instances; read the list again before the rest.
foreach ($p in @(Find-Products)) {
    if ($p.Name -match $VisualStudioEntry) { continue }
    if (-not (Confirm-Step "Uninstall $($p.Name) $($p.Version)?")) { continue }
    $line = Get-UninstallCommand $p.Entry
    Write-Host "  $line"
    $code = Invoke-CommandLine $line
    if ($code -ne 0 -and $code -ne 3010 -and $code -ne 1605) { $failed += "$($p.Name) (exit code $code)" }
}

foreach ($f in $foundFolders + $foundReleases) {
    if (-not (Test-Path $f)) { continue }
    if (-not (Confirm-Step "Move $f to the Recycle Bin?")) { continue }
    try { Remove-ToRecycleBin $f } catch { $failed += "$f ($($_.Exception.Message))" }
}

foreach ($v in $foundVariables) {
    if (-not (Confirm-Step "Remove the $($v.Scope) environment variable $($v.Name)?")) { continue }
    [Environment]::SetEnvironmentVariable($v.Name, $null, $v.Scope)
}

Write-Host ""
if ($failed.Count -gt 0) {
    Write-Host "These were not removed:" -ForegroundColor Red
    foreach ($f in $failed) { Write-Host "  $f" }
}
Write-Host "Done. Restart Windows, then run clean_test_pc.ps1 again to check: PATH entries left by" -ForegroundColor Green
Write-Host "removed programs are only gone once Windows has restarted." -ForegroundColor Green
Read-Host "Press Enter to close" | Out-Null
