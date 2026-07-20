param(
    [string]$Python = "python",
    [string]$ReleaseRoot = "$PSScriptRoot\release"
)

$ErrorActionPreference = "Stop"
$releaseDir = $ReleaseRoot
$workDir = Join-Path $PSScriptRoot "build\package"
$specDir = Join-Path $workDir "spec"
$cliEntryPoint = Join-Path $PSScriptRoot "code\scenario_runner\__main__.py"
$guiEntryPoint = Join-Path $PSScriptRoot "code\scenario_runner\gui_main.py"

function Remove-ExistingPath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    try {
        Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
    }
    catch {
        $message = @(
            "无法删除已有打包文件：$Path",
            "文件可能正在被使用，请关闭 CanTestRunner.exe、ScenarioRunner.exe、资源管理器预览窗口或其他占用该目录的程序后重试。",
            "原始错误：$($_.Exception.Message)"
        ) -join [Environment]::NewLine
        throw $message
    }
}

function Clear-DirectoryContents {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Force -Path $Path | Out-Null
        return
    }

    Get-ChildItem -LiteralPath $Path -Force | ForEach-Object {
        Remove-ExistingPath -Path $_.FullName
    }
}

function Assert-NoRunningReleaseExecutables {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    $releasePath = (Resolve-Path -LiteralPath $Path).Path.TrimEnd("\") + "\"
    $running = Get-CimInstance Win32_Process |
        Where-Object {
            $_.ExecutablePath -and
            ($_.Name -in @("CanTestRunner.exe", "ScenarioRunner.exe")) -and
            $_.ExecutablePath.StartsWith(
                $releasePath,
                [System.StringComparison]::OrdinalIgnoreCase
            )
        } |
        Select-Object ProcessId, Name, ExecutablePath

    if ($running) {
        $processList = ($running | ForEach-Object {
            "PID=$($_.ProcessId) $($_.Name) $($_.ExecutablePath)"
        }) -join [Environment]::NewLine
        $message = @(
            "无法清理 release 目录，打包程序仍在运行。",
            $processList,
            "请先关闭上述 CanTestRunner.exe 或 ScenarioRunner.exe 后重试。"
        ) -join [Environment]::NewLine
        throw $message
    }
}

Assert-NoRunningReleaseExecutables -Path $releaseDir
Clear-DirectoryContents -Path $releaseDir
Clear-DirectoryContents -Path $workDir
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null
New-Item -ItemType Directory -Force -Path $workDir | Out-Null
New-Item -ItemType Directory -Force -Path $specDir | Out-Null

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --name ScenarioRunner `
    --paths (Join-Path $PSScriptRoot "code") `
    --distpath $releaseDir `
    --workpath (Join-Path $workDir "cli") `
    --specpath $specDir `
    $cliEntryPoint

if ($LASTEXITCODE -ne 0) {
    throw "ScenarioRunner CLI build failed with exit code $LASTEXITCODE"
}

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name CanTestRunner `
    --paths (Join-Path $PSScriptRoot "code") `
    --distpath $releaseDir `
    --workpath (Join-Path $workDir "gui") `
    --specpath $specDir `
    $guiEntryPoint

if ($LASTEXITCODE -ne 0) {
    throw "CanTestRunner GUI build failed with exit code $LASTEXITCODE"
}

Copy-Item -LiteralPath (Join-Path $PSScriptRoot "scenarios") -Destination $releaseDir -Recurse
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "config") -Destination $releaseDir -Recurse
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "README.md") -Destination $releaseDir

Write-Host "Build completed: $releaseDir"


