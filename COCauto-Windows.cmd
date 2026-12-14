@echo off
rem COCauto one-click launcher for Windows. Just double-click this file.
setlocal
title COCauto
chcp 65001 >nul
set "COC_SELF=%~f0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:COC_SELF,[Text.Encoding]::UTF8);Invoke-Expression $t.Substring($t.LastIndexOf('#==PS==')+7)"
exit /b %errorlevel%
#==PS==
# COCauto Windows 一键启动
#
# 双击本文件：找最新版 → 下载（没有现成的包就在这台电脑上打一个 exe）→ 装好 → 打开。
# 装在 %LOCALAPPDATA%\COCauto，桌面会出现 COCauto 图标；以后双击图标，有新版会先问要不要更新。
# 更新只换程序，设置和数据库（数据库、数据集文件夹）不动；旧程序留在“旧版”文件夹。
#
# 要兼容 Windows 自带的 PowerShell 5.1：不能用 ?: 、?? 、&& 这些新语法。
$ErrorActionPreference = 'Stop'
$Repo = 'xiang0825/COCauto'
$ExeName = '部落冲突.exe'
$AppDir = '部落冲突'
$Root = $env:COC_INSTALL_DIR
if (-not $Root) { $Root = Join-Path $env:LOCALAPPDATA 'COCauto' }
# 打包工具 uv 固定版本和校验值，来自 https://github.com/astral-sh/uv/releases
$UvUrl = 'https://github.com/astral-sh/uv/releases/download/0.13.15/uv-x86_64-pc-windows-msvc.zip'
$UvSha = 'acd56d3aa1f34368c52f7f5d3230abdf3e17f43247c396c0096821f5219b5c6c'

function Say([string]$Text, [string]$Color = 'Gray') { Write-Host $Text -ForegroundColor $Color }

function Get-Rc([string]$Text) {
    if ($Text -match 'rc[-_ ]?(\d+)') { return [int]$Matches[1] }
    return 0
}

# ---------------------------------------------------------------- 网络
function Open-Url([string]$Url, [bool]$Follow) {
    $q = [Net.HttpWebRequest]::Create($Url)
    $q.AllowAutoRedirect = $Follow
    $q.UserAgent = 'COCauto-launcher'
    $q.Timeout = 10000
    $q.ReadWriteTimeout = 10000
    return $q.GetResponse()
}

function Get-Text([string]$Url) {
    $r = Open-Url $Url $true
    try {
        $s = New-Object IO.StreamReader($r.GetResponseStream(), [Text.Encoding]::UTF8)
        return $s.ReadToEnd()
    } finally { $r.Close() }
}

function Get-LatestTag {
    # 用“最新发布”网页的跳转地址；GitHub 的查询接口每小时有次数限制，不用它。
    $r = Open-Url "https://github.com/$Repo/releases/latest" $false
    try { return ([string]$r.Headers['Location'] -split '/')[-1] } finally { $r.Close() }
}

function Get-CandidateUrls([string]$Url) {
    $list = @($Url)
    if ($Url.StartsWith('https://github.com/') -or $Url.StartsWith('https://raw.githubusercontent.com/') -or $Url.StartsWith('https://codeload.github.com/')) {
        if ($env:COCAUTO_UPDATE_MIRROR) {
            $m = $env:COCAUTO_UPDATE_MIRROR.TrimEnd('/') + '/'
            $list += ($m + $Url)
        }
        $list += ('https://gh-proxy.com/' + $Url)
        $list += ('https://ghfast.top/' + $Url)
    }
    return $list
}

function Get-File([string]$Url, [string]$Out) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    $lastErr = $null
    foreach ($candidate in (Get-CandidateUrls $Url)) {
        try {
            if ($candidate -ne $Url) { Say "直连较慢或受阻，切换加速镜像继续下载…" 'Yellow' }
            if ($curl) {
                & $curl.Source -L --fail --retry 2 --connect-timeout 20 --progress-bar -o $Out $candidate
                if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $Out) -and (Get-Item -LiteralPath $Out).Length -gt 0) { return }
                throw "curl 退出码 $LASTEXITCODE"
            } else {
                (New-Object Net.WebClient).DownloadFile($candidate, $Out)
                if ((Test-Path -LiteralPath $Out) -and (Get-Item -LiteralPath $Out).Length -gt 0) { return }
            }
        } catch {
            $lastErr = $_
        }
    }
    throw "下载失败：$Url（$lastErr）"
}

function Test-Sha([string]$File, [string]$Expected) {
    $real = (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash
    if ($real -ne $Expected.Trim()) { throw "文件校验不一致，可能下载坏了：$(Split-Path -Leaf $File)" }
}

# ---------------------------------------------------------------- 找最新版
function Get-LatestPackage {
    # 现成的 Windows 包；没有就返回 $null。文件名由标签推出来，和发布脚本一致。
    $tag = Get-LatestTag
    if ($tag -notmatch '^v(\d{4})\.(\d{2})\.(\d{2})-(rc\d+)$') { return $null }
    $name = "COCauto-Windows-$($Matches[1])-$($Matches[2])-$($Matches[3])-$($Matches[4]).zip"
    $url = "https://github.com/$Repo/releases/download/$tag/$name"
    try { $sha = ((Get-Text "$url.sha256").Trim() -split '\s+')[0] } catch { return $null }
    if ($sha -notmatch '^[0-9a-fA-F]{64}$') { return $null }
    return @{ Rc = (Get-Rc $tag); Url = $url; Sha = $sha }
}

function Get-SourceRc {
    $name = [Uri]::EscapeDataString('版本号.txt')
    return Get-Rc (Get-Text "https://raw.githubusercontent.com/$Repo/main/$name")
}

# ---------------------------------------------------------------- 本机已装的
function Get-InstalledRc {
    $f = Join-Path $Root '_internal/版本号.txt'
    if (-not (Test-Path -LiteralPath (Join-Path $Root $ExeName)) -or -not (Test-Path -LiteralPath $f)) { return 0 }
    return Get-Rc ([IO.File]::ReadAllText($f, [Text.Encoding]::UTF8))
}

function Test-Running {
    $exe = Join-Path $Root $ExeName
    $name = [IO.Path]::GetFileNameWithoutExtension($ExeName)
    $hit = Get-Process -Name $name -ErrorAction SilentlyContinue | Where-Object {
        try { $_.Path -eq $exe } catch { $false }
    }
    return [bool]$hit
}

function Test-OtherCopyRunning {
    # 以前手动解压的旧版还开着时，新版打开只会把旧窗口叫出来。
    $exe = Join-Path $Root $ExeName
    $hit = Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($ExeName)) -ErrorAction SilentlyContinue |
        Where-Object { try { $_.Path -and ($_.Path -ne $exe) } catch { $false } }
    return [bool]$hit
}

function Start-App {
    if (Test-OtherCopyRunning) { throw '另一个文件夹里的旧版 COCauto 还开着，请先关掉它，再双击桌面的 COCauto' }
    Open-App
}

function Open-App { Start-Process -FilePath (Join-Path $Root $ExeName) -WorkingDirectory $Root }

function Confirm-Update([int]$Have, [int]$New, [bool]$NeedBuild) {
    if ($env:COC_AUTO_UPDATE -eq '1') {
        Say "已由应用内确认更新至 rc$New（当前 rc$Have），立即开始自动更新…" 'Cyan'
        return $true
    }
    $how = '下载约 180 MB'
    if ($NeedBuild) { $how = '要在这台电脑上打包，约 10~20 分钟' }
    Say "发现新版 rc$New（现在是 rc$Have，$how）。" 'Yellow'
    Say '按 Y 现在更新，按 N 先用现在的版本；20 秒不选就更新。'
    & choice.exe /C YN /T 20 /D Y
    return ($LASTEXITCODE -ne 2)
}

# ---------------------------------------------------------------- 安装
function New-EmptyDir([string]$Path) {
    if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Recurse -Force }
    New-Item -ItemType Directory -Path $Path -Force | Out-Null
    return $Path
}

function Expand-Zip([string]$Zip, [string]$To) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($Zip, $To)
}

function Invoke-SelfTest([string]$Dir) {
    # 让新程序自己检查一遍：识别模型、图片、界面都能加载才算好。不连模拟器、不点游戏。
    $report = Join-Path $Dir 'selftest.txt'
    $env:COC_SELFTEST_NO_DEVICE = '1'
    try {
        $p = Start-Process -FilePath (Join-Path $Dir $ExeName) -WorkingDirectory $Dir -PassThru `
            -ArgumentList '--自检', ('"' + $report + '"')
        if (-not $p.WaitForExit(300000)) { $p.Kill(); throw '新程序自检 5 分钟没结束' }
    } finally { $env:COC_SELFTEST_NO_DEVICE = $null }
    if (-not (Test-Path -LiteralPath $report)) { throw '新程序打不开（没有自检结果）' }
    return [IO.File]::ReadAllText($report, [Text.Encoding]::UTF8)
}

function Assert-SelfTest([string]$Report) {
    # 没连模拟器、没填 Token 不算问题，只看程序本身。
    $core = '版本号|数据库|OpenCV/Numpy|OCR 模型|YOLO 模型|模板/页面识别|任务模块导入|界面|随包资源'
    if ($Report -match "(?m)^\[失败\] ($core)[^\r\n]*") { throw "新程序自检没通过：$($Matches[0])" }
    if ($Report -notmatch '\[通过\] OCR 模型' -or $Report -notmatch '\[通过\] YOLO 模型') { throw '新程序自检没做完' }
}

function Install-App([string]$Stage) {
    $parts = @($ExeName, '_internal')
    foreach ($n in $parts) {
        if (-not (Test-Path -LiteralPath (Join-Path $Stage $n))) { throw "新程序不完整，缺少 $n" }
    }
    Say '检查新程序能不能正常运行…'
    Assert-SelfTest (Invoke-SelfTest $Stage)
    if (Test-Running) { throw '请先关闭正在运行的 COCauto，再重新双击' }
    $old = New-EmptyDir (Join-Path $Root '旧版')
    $moved = @()
    try {
        foreach ($n in $parts) {
            $now = Join-Path $Root $n
            if (Test-Path -LiteralPath $now) { Move-Item -LiteralPath $now -Destination (Join-Path $old $n); $moved += $n }
        }
        # 只搬程序本身；自检留下的数据库等不带过去，用户自己的设置原样保留。
        foreach ($n in $parts) { Move-Item -LiteralPath (Join-Path $Stage $n) -Destination (Join-Path $Root $n) }
    } catch {
        $why = $_
        foreach ($n in $moved) {
            $now = Join-Path $Root $n
            if (Test-Path -LiteralPath $now) { Remove-Item -LiteralPath $now -Recurse -Force -ErrorAction SilentlyContinue }
            Move-Item -LiteralPath (Join-Path $old $n) -Destination $now
        }
        throw "替换程序时出错，已恢复原来的版本：$why"
    }
}

function Install-ReadyMade($Pkg) {
    Say "下载 rc$($Pkg.Rc)（约 180 MB）…" 'Cyan'
    $d = New-EmptyDir (Join-Path $Root 'download')
    try {
        $zip = Join-Path $d 'app.zip'
        Get-File $Pkg.Url $zip
        Test-Sha $zip $Pkg.Sha
        Say '解压…'
        Expand-Zip $zip $d
        Install-App (Join-Path $d $AppDir)
    } finally { Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue }
}

# ---------------------------------------------------------------- 没有现成的包：在本机打一个
function Invoke-Tool([string]$What, [string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$What 没成功（代码 $LASTEXITCODE）" }
}

function Install-FromSource([int]$Rc) {
    Say "rc$Rc 还没有现成的 Windows 包，现在在这台电脑上打一个 exe。" 'Cyan'
    Say '大约 10~20 分钟，窗口放着别关就行。用到的工具都在临时文件夹，打完自动删掉。'
    $free = (New-Object IO.DriveInfo([IO.Path]::GetPathRoot($Root))).AvailableFreeSpace / 1GB
    if ($free -lt 5) { throw ('磁盘空间不够：要 5 GB，现在剩 {0:N1} GB' -f $free) }
    $b = New-EmptyDir (Join-Path $Root 'build')
    $saved = Get-Location
    try {
        Say '[1/5] 下载打包工具…'
        Get-File $UvUrl (Join-Path $b 'uv.zip')
        Test-Sha (Join-Path $b 'uv.zip') $UvSha
        Expand-Zip (Join-Path $b 'uv.zip') (Join-Path $b 'uv')
        $uv = (Get-ChildItem -LiteralPath (Join-Path $b 'uv') -Recurse -Filter 'uv.exe' | Select-Object -First 1).FullName

        Say '[2/5] 下载最新程序…'
        Get-File "https://codeload.github.com/$Repo/zip/refs/heads/main" (Join-Path $b 'src.zip')
        Expand-Zip (Join-Path $b 'src.zip') (Join-Path $b 'src')
        $src = (Get-ChildItem -LiteralPath (Join-Path $b 'src') -Directory | Select-Object -First 1).FullName

        Say '[3/5] 准备运行环境…'
        # 全部放进临时文件夹，不动电脑上已有的 Python 和设置。
        $env:UV_CACHE_DIR = Join-Path $b 'cache'
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $b 'python'
        $env:UV_NO_CONFIG = '1'
        $env:PYTHONUTF8 = '1'
        $env:PYTHONIOENCODING = 'utf-8'
        $py = Join-Path $b 'venv\Scripts\python.exe'
        Invoke-Tool '安装 Python' $uv @('venv', '--managed-python', '--python', 'cpython-3.12-windows-x86_64', (Join-Path $b 'venv'))
        Invoke-Tool '安装依赖' $uv @('pip', 'install', '--python', $py, '--only-binary', ':all:',
            '-r', (Join-Path $src 'requirements.txt'), 'setuptools==80.10.2')

        Say '[4/5] 打包 exe（这一步最久）…'
        Set-Location -LiteralPath $src
        Invoke-Tool '打包' $py @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
            '--distpath', (Join-Path $b 'dist'), '--workpath', (Join-Path $b 'work'), '自动脚本.spec')
        $stage = Join-Path (Join-Path $b 'dist') $AppDir
        Invoke-Tool '核对打包结果' $py @('scripts\verify_packaged_modules.py', (Join-Path $stage $ExeName))
        Set-Location $saved

        Say '[5/5] 安装…'
        Install-App $stage
    } finally {
        Set-Location $saved
        foreach ($n in 'UV_CACHE_DIR', 'UV_PYTHON_INSTALL_DIR', 'UV_NO_CONFIG', 'PYTHONUTF8', 'PYTHONIOENCODING') {
            [Environment]::SetEnvironmentVariable($n, $null, 'Process')
        }
        Remove-Item -LiteralPath $b -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------- 桌面图标
function Set-Shortcut {
    # 图标指向安装目录里的这份启动文件，所以每次打开都会顺便看有没有新版。
    try {
        $here = Join-Path $Root 'COCauto.cmd'
        if ($env:COC_SELF -and ($env:COC_SELF -ne $here)) { Copy-Item -LiteralPath $env:COC_SELF -Destination $here -Force }
        $ico = Join-Path $Root 'COCauto.ico'
        Copy-Item -LiteralPath (Join-Path $Root '_internal/城控.ico') -Destination $ico -Force
        $shell = New-Object -ComObject WScript.Shell
        $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'COCauto.lnk'))
        $link.TargetPath = $here
        $link.WorkingDirectory = $Root
        $link.IconLocation = $ico
        $link.Save()
        Say '桌面已放好 COCauto 图标，以后双击它就行。' 'Green'
    } catch { Say "桌面图标没放成（不影响使用）：$_" 'Yellow' }
}

# ---------------------------------------------------------------- 主流程
function Main {
    $have = Get-InstalledRc
    if ($have -gt 0 -and (Test-Running)) { Start-App; return }      # 已经开着：把窗口叫到前面
    Say '正在看有没有新版…'
    $pkg = $null
    $src = 0
    try { $pkg = Get-LatestPackage } catch { }
    try { $src = Get-SourceRc } catch { }
    $pkgRc = 0
    if ($pkg) { $pkgRc = $pkg.Rc }
    $new = [Math]::Max($pkgRc, $src)
    if ($new -eq 0 -and $have -eq 0) { throw '连不上 GitHub，请检查网络后再双击一次' }
    if ($new -eq 0) { Say '连不上 GitHub，先打开现在的版本。' 'Yellow' }
    if ($have -ge $new) { Start-App; return }
    $needBuild = $pkgRc -lt $new
    if ($have -gt 0 -and -not (Confirm-Update $have $new $needBuild)) { Start-App; return }
    New-Item -ItemType Directory -Path $Root -Force | Out-Null
    try {
        if ($needBuild) { Install-FromSource $new } else { Install-ReadyMade $pkg }
    } catch {
        $why = $_
        if ($have -gt 0) {
            Say "更新没成功，先打开现在的 rc$have。原因：$why" 'Yellow'
            Start-App
            return
        }
        if (-not $needBuild -or $pkgRc -eq 0) { throw $why }
        Say "在本机打包没成功：$why" 'Yellow'
        Say "改装现成的 rc$pkgRc（旧一些，但能用）。" 'Yellow'
        Install-ReadyMade $pkg
    }
    Set-Shortcut
    Say "已装好 rc$(Get-InstalledRc)，正在打开…" 'Green'
    Start-App
}

if ($env:COC_LAUNCHER_TEST -ne '1') {
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        if (-not [Environment]::Is64BitOperatingSystem) { throw '需要 64 位的 Windows 10 或更新版本' }
        Main
        Start-Sleep -Seconds 2
        exit 0
    } catch {
        Say ''
        Say "没有成功：$_" 'Red'
        Say '可以重新双击再试；还是不行就把这个窗口截图发过来。'
        if ($env:COC_NO_PAUSE -ne '1') { Read-Host '按回车关闭' | Out-Null }
        exit 1
    }
}
