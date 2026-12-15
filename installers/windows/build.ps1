<#
.SYNOPSIS
    Build the Windows app and its installer (task 5.6).

.DESCRIPTION
    From the repository root, in order:
      1. uv sync --group build    (app dependencies, dev tools and PyInstaller)
      2. uv run pytest            (skip with -SkipTests)
      3. build/icons              (NotesHelper.ico from the logo)
      4. build/licenses           (third-party notices for what is bundled)
      5. PyInstaller              -> dist/windows/NotesHelper/NotesHelper.exe
      6. bundle check             (runs the built exe with --check-bundle: pdfium, GIF/WebP
                                   plugins, logo, version; fails the build if any is missing)
      7. Inno Setup               -> dist/windows/NotesHelper-<version>-windows-x64-setup.exe
                                   (skip with -SkipInstaller)

    Needs uv on PATH and, for step 7, Inno Setup 6 (https://jrsoftware.org/isdl.php or
    "winget install JRSoftware.InnoSetup"). Set $env:ISCC to ISCC.exe's path if it is installed
    somewhere unusual.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File installers\windows\build.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File installers\windows\build.ps1 -SkipTests -SkipInstaller
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$SkipInstaller
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$DistDir = Join-Path $Root 'dist\windows'
$WorkDir = Join-Path $Root 'build\pyinstaller-windows'
$IconDir = Join-Path $Root 'build\icons'
$LicenseDir = Join-Path $Root 'build\licenses'
$AppDir = Join-Path $DistDir 'NotesHelper'
$AppExe = Join-Path $AppDir 'NotesHelper.exe'
$Report = Join-Path $Root 'build\bundle-check.txt'

function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "==> $Text" -ForegroundColor Cyan
}

# Run a native command; stop the build if it fails. uv and PyInstaller write progress to
# stderr, which Windows PowerShell would otherwise turn into errors.
function Invoke-Native([string]$Label, [scriptblock]$Command) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $global:LASTEXITCODE = 0
        & $Command
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed (exit code $LASTEXITCODE)."
    }
}

function Find-Iscc {
    if ($env:ISCC -and (Test-Path $env:ISCC)) { return $env:ISCC }
    $onPath = Get-Command 'ISCC.exe' -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }
    $roots = @(${env:ProgramFiles(x86)}, $env:ProgramFiles, (Join-Path $env:LOCALAPPDATA 'Programs'))
    foreach ($base in $roots) {
        if (-not $base) { continue }
        $found = Get-ChildItem -Path $base -Filter 'Inno Setup*' -Directory -ErrorAction SilentlyContinue |
            Sort-Object Name -Descending |
            ForEach-Object { Join-Path $_.FullName 'ISCC.exe' } |
            Where-Object { Test-Path $_ } |
            Select-Object -First 1
        if ($found) { return $found }
    }
    throw 'Inno Setup not found. Install it (winget install JRSoftware.InnoSetup), set $env:ISCC, or pass -SkipInstaller.'
}

if (-not (Get-Command 'uv' -ErrorAction SilentlyContinue)) {
    throw 'uv is not on PATH: https://docs.astral.sh/uv/getting-started/installation/'
}

Push-Location $Root
try {
    Write-Step 'Installing dependencies and PyInstaller (uv sync --group build)'
    Invoke-Native 'uv sync' { uv sync --group build }

    if (-not $SkipTests) {
        Write-Step 'Running tests'
        Invoke-Native 'pytest' { uv run --group build pytest -q }
    }

    Write-Step 'Making icons'
    Invoke-Native 'make_icons' { uv run --group build python installers/make_icons.py $IconDir }

    Write-Step 'Collecting licence notices'
    Invoke-Native 'collect_notices' { uv run --group build python installers/collect_notices.py $LicenseDir }

    $ErrorActionPreference = 'Continue'
    $Version = "$(uv run -q --group build python installers/bundle.py version | Select-Object -Last 1)".Trim()
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -ne 0 -or -not $Version) { throw 'Could not read the version from pyproject.toml.' }
    Write-Host "Version $Version"

    Write-Step 'Building the app with PyInstaller'
    Invoke-Native 'PyInstaller' {
        uv run --group build pyinstaller installers/windows/notes_helper.spec `
            --noconfirm --clean --distpath $DistDir --workpath $WorkDir
    }
    if (-not (Test-Path $AppExe)) { throw "PyInstaller did not produce $AppExe" }

    Write-Step 'Checking the built app (no window opens)'
    if (Test-Path $Report) { Remove-Item $Report }
    $check = Start-Process -FilePath $AppExe -ArgumentList "--check-bundle=`"$Report`"" -Wait -PassThru
    if (Test-Path $Report) {
        Get-Content $Report | ForEach-Object { Write-Host "    $_" }
    } else {
        Write-Host '    (no report written: the app failed before it could check anything)'
    }
    if ($check.ExitCode -ne 0) {
        throw "Bundle check failed (exit code $($check.ExitCode)). Send build\bundle-check.txt and the PyInstaller warnings in $WorkDir\notes_helper\warn-notes_helper.txt."
    }

    if (-not $SkipInstaller) {
        Write-Step 'Building the installer with Inno Setup'
        $iscc = Find-Iscc
        Write-Host "Using $iscc"
        Invoke-Native 'Inno Setup' {
            & $iscc /Qp "/DAppVersion=$Version" "/DSourceDir=$AppDir" "/DLicenseDir=$LicenseDir" `
                "/DIconFile=$(Join-Path $IconDir 'NotesHelper.ico')" "/DOutputDir=$DistDir" `
                (Join-Path $PSScriptRoot 'notes_helper.iss')
        }
    }

    Write-Step 'Done'
    Write-Host "App folder: $AppDir"
    if (-not $SkipInstaller) {
        Write-Host "Installer:  $(Join-Path $DistDir "NotesHelper-$Version-windows-x64-setup.exe")"
    }
} finally {
    Pop-Location
}
