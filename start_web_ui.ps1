param(
    [switch]$BuildOnly,
    [switch]$NoBrowser,
    [switch]$ForceNpmInstall
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$WebSource = Join-Path $ProjectRoot "web-ui"
$WebDistTarget = Join-Path $WebSource "dist"
$LocalWorkRoot = Join-Path $env:LOCALAPPDATA "Boss_Anti"
$LocalBuildDir = Join-Path $LocalWorkRoot "web-ui-build"
$LocalDistDir = Join-Path $LocalBuildDir "dist"

if (-not (Test-Path $WebSource)) {
    Write-Error "Khong tim thay thu muc web-ui tai: $WebSource"
    exit 1
}

New-Item -ItemType Directory -Force -Path $LocalBuildDir | Out-Null

Write-Host "[1/4] Dong bo web-ui sang NTFS cuc bo ($LocalBuildDir)..." -ForegroundColor Cyan
robocopy $WebSource $LocalBuildDir /MIR /XD node_modules dist .vite /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
if ($LASTEXITCODE -ge 8) {
    Write-Error "Robocopy dong bo web-ui that bai (exit=$LASTEXITCODE)."
    exit $LASTEXITCODE
}

Push-Location $LocalBuildDir
try {
    $NeedInstall = $ForceNpmInstall -or (-not (Test-Path (Join-Path $LocalBuildDir "node_modules")))
    if (-not $NeedInstall) {
        $PkgTime = (Get-Item (Join-Path $LocalBuildDir "package.json")).LastWriteTimeUtc
        $ModulesTime = (Get-Item (Join-Path $LocalBuildDir "node_modules")).LastWriteTimeUtc
        if ($PkgTime -gt $ModulesTime) {
            $NeedInstall = $true
        }
    }

    if ($NeedInstall) {
        Write-Host "[2/4] Cai dat npm packages tren NTFS cuc bo..." -ForegroundColor Cyan
        & npm.cmd install
        if ($LASTEXITCODE -ne 0) {
            Write-Error "npm install that bai (exit=$LASTEXITCODE)."
            exit $LASTEXITCODE
        }
    } else {
        Write-Host "[2/4] Da co node_modules hop le, bo qua npm install." -ForegroundColor DarkGray
    }

    Write-Host "[3/4] Build giao dien React + TypeScript (tsc -b && vite build)..." -ForegroundColor Cyan
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) {
        Write-Error "npm run build that bai (exit=$LASTEXITCODE)."
        exit $LASTEXITCODE
    }
}
finally {
    Pop-Location
}

if (-not (Test-Path (Join-Path $LocalDistDir "index.html"))) {
    Write-Error "Khong tim thay ket qua build tai: $LocalDistDir"
    exit 1
}

New-Item -ItemType Directory -Force -Path $WebDistTarget | Out-Null
Write-Host "[4/4] Copy dist/ ve web-ui/dist/ (khong commit len Git)..." -ForegroundColor Cyan
robocopy $LocalDistDir $WebDistTarget /MIR /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null
if ($LASTEXITCODE -ge 8) {
    Write-Error "Robocopy dist that bai (exit=$LASTEXITCODE)."
    exit $LASTEXITCODE
}

if ($BuildOnly) {
    Write-Host "Hoan tat build web-ui -> $WebDistTarget" -ForegroundColor Green
    exit 0
}

Write-Host "Kiem tra thu vien Python backend..." -ForegroundColor Cyan
python -c "import fastapi, uvicorn, requests, google.genai" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Dang cai dat thu vien tu requirements.txt..." -ForegroundColor Yellow
    python -m pip install -r (Join-Path $ProjectRoot "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Khong the cai dat requirements.txt."
        exit $LASTEXITCODE
    }
}

$Url = "http://127.0.0.1:8767"
Write-Host "Khoi dong Boss Anti Command Center tai $Url ..." -ForegroundColor Green
if (-not $NoBrowser) {
    Start-Process $Url
}

Set-Location $ProjectRoot
python -m uvicorn api_server:app --host 127.0.0.1 --port 8767
