# Build the Windows installer (D1): SPA -> PyInstaller onedir -> Inno Setup -> SHA-256.
# Artifacts go to .scratch/tmp/installer/ by default; temp files and caches stay under .scratch/.
# Optional signing: set WINDOWS_CERT_PFX (and WINDOWS_CERT_PASSWORD when needed) to run signtool.

[CmdletBinding()]
param(
    [string]$Version = "",
    [string]$OutputDir = "",
    [string]$WebView2Bootstrapper = "",
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Scratch = Join-Path $RepoRoot ".scratch"
$TempDir = Join-Path $Scratch "tmp"
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null
$env:TEMP = $TempDir
$env:TMP = $TempDir
$env:TMPDIR = $TempDir
$env:npm_config_cache = Join-Path $Scratch "cache\npm"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $Scratch "cache\pyinstaller"

function Invoke-Checked {
    param([string]$Label, [scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE"
    }
}

if (-not $Version) {
    $pyproject = Get-Content (Join-Path $RepoRoot "pyproject.toml") -Raw
    if ($pyproject -notmatch '(?m)^version\s*=\s*"([^"]+)"') {
        throw "Could not read the version from pyproject.toml; pass -Version."
    }
    $Version = $Matches[1]
}

if (-not $OutputDir) {
    $OutputDir = Join-Path $TempDir "installer"
}
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$OutputDir = (Resolve-Path $OutputDir).Path

$WebDist = Join-Path $RepoRoot "web\dist"
if (-not $SkipFrontend) {
    Push-Location (Join-Path $RepoRoot "web")
    try {
        Invoke-Checked "npm ci" { npm ci }
        Invoke-Checked "npm run build" { npm run build }
    } finally {
        Pop-Location
    }
}
if (-not (Test-Path (Join-Path $WebDist "index.html"))) {
    throw "The SPA build is missing at $WebDist; run without -SkipFrontend."
}

$PyWork = Join-Path $TempDir "pyinstaller\build"
$PyDist = Join-Path $TempDir "pyinstaller\dist"
New-Item -ItemType Directory -Force -Path $PyWork, $PyDist | Out-Null
Push-Location $RepoRoot
try {
    Invoke-Checked "pyinstaller" {
        uv run pyinstaller --noconfirm --clean --workpath $PyWork --distpath $PyDist `
            (Join-Path $PSScriptRoot "genealogy-pro.spec")
    }
} finally {
    Pop-Location
}
$PayloadDir = Join-Path $PyDist "GenealogyPro"
foreach ($exe in @("gpro.exe", "GenealogyPro.exe")) {
    if (-not (Test-Path (Join-Path $PayloadDir $exe))) {
        throw "PyInstaller payload is missing $exe at $PayloadDir"
    }
}

function Find-SignTool {
    $command = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $kits = Join-Path "${env:ProgramFiles(x86)}" "Windows Kits\10\bin"
    if (Test-Path $kits) {
        $found = Get-ChildItem -Path $kits -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match '\\x64\\signtool\.exe$' } |
            Sort-Object FullName -Descending |
            Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    return $null
}

function Invoke-Sign {
    param([string]$Path)
    if (-not $env:WINDOWS_CERT_PFX) { return }
    $signtool = Find-SignTool
    if (-not $signtool) {
        throw "WINDOWS_CERT_PFX is set but signtool.exe was not found."
    }
    $signArgs = @("sign", "/fd", "sha256", "/f", $env:WINDOWS_CERT_PFX)
    if ($env:WINDOWS_CERT_PASSWORD) {
        $signArgs += @("/p", $env:WINDOWS_CERT_PASSWORD)
    }
    $signArgs += @("/tr", "http://timestamp.digicert.com", "/td", "sha256", $Path)
    & $signtool @signArgs
    if ($LASTEXITCODE -ne 0) {
        throw "signtool failed for $Path with exit code $LASTEXITCODE"
    }
}

Invoke-Sign (Join-Path $PayloadDir "gpro.exe")
Invoke-Sign (Join-Path $PayloadDir "GenealogyPro.exe")

if (-not $WebView2Bootstrapper) {
    $localBootstrapper = Join-Path $PSScriptRoot "MicrosoftEdgeWebView2Setup.exe"
    if (Test-Path $localBootstrapper) {
        $WebView2Bootstrapper = $localBootstrapper
    } else {
        $cacheDir = Join-Path $Scratch "cache\webview2"
        $cached = Join-Path $cacheDir "MicrosoftEdgeWebView2Setup.exe"
        if (-not (Test-Path $cached)) {
            New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null
            Invoke-WebRequest -Uri "https://go.microsoft.com/fwlink/?linkid=2124701" -OutFile $cached -UseBasicParsing
        }
        $WebView2Bootstrapper = $cached
    }
}
$WebView2Bootstrapper = (Resolve-Path $WebView2Bootstrapper).Path

$Iscc = $env:ISCC_PATH
if (-not $Iscc) {
    $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($command) { $Iscc = $command.Source }
}
if (-not $Iscc) {
    foreach ($candidate in @(
        (Join-Path "${env:ProgramFiles(x86)}" "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
    )) {
        if ($candidate -and (Test-Path $candidate)) { $Iscc = $candidate; break }
    }
}
if (-not $Iscc) {
    throw "Inno Setup 6 (ISCC.exe) was not found; install it or set ISCC_PATH."
}

Push-Location $RepoRoot
try {
    Invoke-Checked "ISCC" {
        & $Iscc "/DAppVersion=$Version" "/DPayloadDir=$PayloadDir" "/DOutputDir=$OutputDir" `
            "/DWebView2Bootstrapper=$WebView2Bootstrapper" `
            (Join-Path $PSScriptRoot "genealogy-pro.iss")
    }
} finally {
    Pop-Location
}

$installer = Join-Path $OutputDir "GenealogyPro-Setup-$Version-x64.exe"
if (-not (Test-Path $installer)) {
    throw "Expected installer was not produced: $installer"
}
Invoke-Sign $installer
$hash = (Get-FileHash -Algorithm SHA256 -Path $installer).Hash.ToLowerInvariant()
$checksum = "$installer.sha256"
Set-Content -Path $checksum -Value "$hash  $(Split-Path $installer -Leaf)" -Encoding ascii
Write-Host "Installer: $installer"
Write-Host "SHA-256:   $hash"
Write-Host "Checksum:  $checksum"
