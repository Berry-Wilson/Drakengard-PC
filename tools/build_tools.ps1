# The build tools a PC can have that a Drakengard release doesn't need: Visual Studio and its Build
# Tools, the Visual C++ runtime, Windows SDKs, Python, Git, CMake, LLVM, MinGW and Qt. A release
# brings its own build tools, Python and FFmpeg in its folder; these are installed separately, and
# other programs on the PC may use them.
#
#   build_tools.ps1 -List                          what is installed, as JSON: one item per line of
#                                                  {Id, Kind, Name, Detail}
#   build_tools.ps1 -RemoveList <file> -ResultFile <file>
#                                                  removes the items whose Id is a line of the first
#                                                  file, quietly, and writes what failed to the second.
#                                                  Needs administrator rights.
#
# The launcher's uninstaller (tools/uninstall.ps1) runs it; tools/testing/clean_test_pc.ps1 loads it
# with ". build_tools.ps1" for the same lists. Windows PowerShell 5.1, nothing else needed.
param(
    [switch]$List,
    [string]$RemoveList,
    [string]$ResultFile
)

# ---- What counts --------------------------------------------------------------------------------

# Installed programs, matched on their name in Apps & features, in the order they are removed:
# Visual Studio first, because it holds on to the SDKs and the runtime.
$Products = @(
    @{ Kind = "Visual Studio";        Pattern = '^Visual Studio (Build Tools|Community|Professional|Enterprise)' },
    @{ Kind = "Visual Studio";        Pattern = '^Microsoft Visual Studio Installer$' },
    @{ Kind = "Windows SDK";          Pattern = '^Windows Software Development Kit' },
    # Only the v14 runtime (2015 and later) is what the release's renderer uses; older ones are left alone.
    @{ Kind = "Visual C++ runtime";   Pattern = '^Microsoft Visual C\+\+ (v14|2015|2017|2019|2022).*Redistributable' },
    @{ Kind = "Python";               Pattern = '^Python \d+\.\d+\.\d+ \((32|64)-bit\)$|^Python Launcher$' },
    @{ Kind = "Git";                  Pattern = '^Git( version [\d.]+)?$' },
    @{ Kind = "CMake";                Pattern = '^CMake$' },
    @{ Kind = "Ninja";                Pattern = '^Ninja' },
    @{ Kind = "LLVM";                 Pattern = '^LLVM' },
    @{ Kind = "MSYS2 / MinGW";        Pattern = '^MSYS2|MinGW' },
    @{ Kind = "Qt";                   Pattern = '^Qt( \d|$)|^Qt Maintenance' }
)
# Visual Studio's own entries in Apps & features go with its instances, which its installer removes.
$VisualStudioEntry = '^Visual Studio (Build Tools|Community|Professional|Enterprise)'

# Programs a build would look for on PATH.
$Commands = @("cl", "link", "python", "python3", "py", "pip", "git", "cmake", "ninja", "clang", "clang++", "gcc", "g++",
              "mingw32-make", "qmake", "windeployqt")

# Folders tools leave without an entry in Apps & features (aqtinstall's Qt, unpacked toolchains).
$LooseFolders = @("C:\Qt", "C:\msys64", "C:\mingw64", "C:\llvm-mingw", "C:\Program Files\LLVM", "C:\Program Files\CMake",
                  "$env:LOCALAPPDATA\Programs\Python", "C:\Python312", "C:\Python311", "C:\Python310")

# ---- Looking ------------------------------------------------------------------------------------

function Get-InstalledPrograms {
    $keys = @("HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
              "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
              "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*")
    foreach ($key in $keys) {
        Get-ItemProperty $key -ErrorAction SilentlyContinue |
            Where-Object { $_.DisplayName -and $_.UninstallString -and -not $_.SystemComponent -and -not $_.ParentKeyName }
    }
}

function Find-Products {
    # An empty pattern matches every program on the PC, so refuse to run with one.
    foreach ($product in $Products) {
        if (-not ($product -is [hashtable]) -or [string]::IsNullOrWhiteSpace($product.Pattern)) {
            throw "A product pattern is missing; nothing was searched or removed."
        }
    }
    $installed = @(Get-InstalledPrograms)
    $found = @()
    $seen = @{}
    foreach ($product in $Products) {
        foreach ($p in $installed | Where-Object { $_.DisplayName -match $product.Pattern } | Sort-Object DisplayName) {
            if ($seen.ContainsKey($p.DisplayName)) { continue }
            $seen[$p.DisplayName] = $true
            $found += [pscustomobject]@{ Kind = $product.Kind; Name = $p.DisplayName; Version = $p.DisplayVersion; Entry = $p }
        }
    }
    $found
}

function Find-VisualStudioInstances {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path $vswhere)) { return @() }
    $json = & $vswhere -all -products * -format json -utf8
    if (-not $json) { return @() }
    @($json | Out-String | ConvertFrom-Json)
}

function Find-Commands {
    foreach ($name in $Commands) {
        foreach ($c in @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            # Windows' "App execution alias" python.exe only opens the Store; it is no Python.
            if ($c.Source -like "*\Microsoft\WindowsApps\*") { continue }
            [pscustomobject]@{ Name = $name; Path = $c.Source }
        }
    }
}

function Find-LooseFolders {
    $LooseFolders | Where-Object { Test-Path $_ }
}

# Everything above that can be removed, each with an Id that -RemoveList names it by.
function Find-BuildTools {
    foreach ($vs in @(Find-VisualStudioInstances)) {
        [pscustomobject]@{ Id = "vs:$($vs.installationPath)"; Kind = "Visual Studio"
                           Name = "$($vs.displayName) $($vs.installationVersion)"; Detail = $vs.installationPath }
    }
    foreach ($p in @(Find-Products)) {
        if ($p.Name -match $VisualStudioEntry) { continue }
        [pscustomobject]@{ Id = "program:$($p.Name)"; Kind = $p.Kind; Name = "$($p.Name) $($p.Version)".Trim(); Detail = "" }
    }
    foreach ($f in @(Find-LooseFolders)) {
        [pscustomobject]@{ Id = "folder:$f"; Kind = "Folder"; Name = $f; Detail = "" }
    }
}

# ---- Removing -----------------------------------------------------------------------------------

# The command that removes a program quietly, from what its installer registered.
function Get-UninstallCommand($entry) {
    if ($entry.QuietUninstallString) { return $entry.QuietUninstallString }
    $u = $entry.UninstallString.Trim()
    # The Visual Studio Installer takes its own flags; its uninstaller runs as registered.
    if ($entry.DisplayName -eq "Microsoft Visual Studio Installer") { return $u }
    if ($u -match '(?i)msiexec(\.exe)?\s+/[IX]\s*(\{[0-9A-F-]+\})') {
        return "msiexec.exe /x $($Matches[2]) /passive /norestart"
    }
    if ($u -match '(?i)\\unins\d+\.exe"?\s*$') { return "$u /SILENT /NORESTART" }   # Inno Setup (Git)
    if ($u -match '(?i)\s/uninstall\b') { return "$u /passive /norestart" }          # WiX bundles (VC++ runtime, Python)
    $u
}

function Invoke-CommandLine($line) {
    # Split "C:\path\to.exe" args, or C:\path\to.exe args, into the program and its arguments.
    if ($line -match '^\s*"([^"]+)"\s*(.*)$' -or $line -match '^\s*(\S+)\s*(.*)$') {
        $p = Start-Process -FilePath $Matches[1] -ArgumentList $Matches[2] -Wait -PassThru
        return $p.ExitCode
    }
    throw "Can't run: $line"
}

function Uninstall-VisualStudio($installationPath) {
    $installer = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\setup.exe"
    (Start-Process $installer -ArgumentList @("uninstall", "--installPath", "`"$installationPath`"", "--passive", "--norestart") -Wait -PassThru).ExitCode
}

function Remove-ToRecycleBin($path) {
    Add-Type -AssemblyName Microsoft.VisualBasic
    [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($path, "OnlyErrorDialogs", "SendToRecycleBin")
}

# Removes the items named by Id, in the order Find-BuildTools lists them; returns what failed.
function Remove-BuildTools([string[]]$ids) {
    $wanted = @{}
    foreach ($id in $ids) { if ($id) { $wanted[$id] = $true } }
    $failed = @()
    foreach ($item in @(Find-VisualStudioInstances)) {
        if (-not $wanted.ContainsKey("vs:$($item.installationPath)")) { continue }
        Write-Host "Uninstalling $($item.displayName)..."
        $code = Uninstall-VisualStudio $item.installationPath
        if ($code -ne 0 -and $code -ne 3010) { $failed += "$($item.displayName) (exit code $code)" }
    }
    # Read the list again: Visual Studio's instances take some of these with them.
    foreach ($p in @(Find-Products)) {
        if ($p.Name -match $VisualStudioEntry -or -not $wanted.ContainsKey("program:$($p.Name)")) { continue }
        Write-Host "Uninstalling $($p.Name)..."
        $code = Invoke-CommandLine (Get-UninstallCommand $p.Entry)
        if ($code -ne 0 -and $code -ne 3010 -and $code -ne 1605) { $failed += "$($p.Name) (exit code $code)" }
    }
    foreach ($f in @(Find-LooseFolders)) {
        if (-not $wanted.ContainsKey("folder:$f")) { continue }
        Write-Host "Moving $f to the Recycle Bin..."
        try { Remove-ToRecycleBin $f } catch { $failed += "$f ($($_.Exception.Message))" }
    }
    $failed
}

# ---- Run directly -------------------------------------------------------------------------------

# Loaded with ". build_tools.ps1", only the definitions above are wanted.
if ($MyInvocation.InvocationName -eq '.') { return }

$ErrorActionPreference = "Stop"
# 32-bit PowerShell on 64-bit Windows sees a redirected registry and misses most 64-bit programs.
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    throw "Run build_tools.ps1 in 64-bit PowerShell."
}
if ($List) {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    foreach ($item in @(Find-BuildTools)) { $item | ConvertTo-Json -Compress }
    exit 0
}
if ($RemoveList) {
    $ids = @(Get-Content -LiteralPath $RemoveList -Encoding UTF8)
    $failed = @()
    try { $failed = @(Remove-BuildTools $ids) } catch { $failed += $_.Exception.Message }
    if ($ResultFile) { Set-Content -LiteralPath $ResultFile -Value $failed -Encoding UTF8 }
    exit 0
}
Write-Host "Use -List or -RemoveList: see the top of this file."
exit 1
