# 由 tests/test_windows_launcher.py 调用：把网络、exe、界面换成假的，真的跑安装 / 更新 / 失败恢复。
param([string]$Launcher, [string]$Work)
$ErrorActionPreference = 'Stop'
$env:COC_LAUNCHER_TEST = '1'
$env:COC_INSTALL_DIR = Join-Path $Work '安装 目录'
$t = [IO.File]::ReadAllText($Launcher, [Text.Encoding]::UTF8)
Invoke-Expression $t.Substring($t.LastIndexOf('#==PS==') + 7)
Add-Type -AssemblyName System.IO.Compression.FileSystem

$script:Good = "[通过] 版本号`n[通过] OCR 模型：1/7`n[通过] YOLO 模型`n[失败] 模拟器一键检测：没有`n"
function Reset-World {
    if (Test-Path -LiteralPath $Root) { Remove-Item -LiteralPath $Root -Recurse -Force }
    $script:Log = @(); $script:Tag = 'v2026.12.20-rc202'; $script:Main = 'rc202'; $script:Report = $script:Good
    $script:Answer = $true; $script:Offline = $false; $script:BuildFails = $false; $script:BadSha = $false
    $script:Running = $false; $script:PackageRc = 202; $script:NoPackage = $false
}
function New-App([string]$Dir, [string]$Ver) {
    New-Item -ItemType Directory -Path (Join-Path $Dir '_internal') -Force | Out-Null
    [IO.File]::WriteAllText((Join-Path $Dir $ExeName), "exe $Ver")
    [IO.File]::WriteAllText((Join-Path $Dir '_internal/版本号.txt'), $Ver)
}
function Have([string]$Ver) {
    New-App $Root $Ver
    New-Item -ItemType Directory -Path (Join-Path $Root '数据库') -Force | Out-Null
    [IO.File]::WriteAllText((Join-Path $Root '数据库/任务系统.db'), 'my settings')
}
function Read-Exe { [IO.File]::ReadAllText((Join-Path $Root $ExeName)) }
function Check([bool]$Ok, [string]$What) {
    if (-not $Ok) { throw "没通过：$What`n记录：$($script:Log -join ' | ')" }
    Write-Output "ok $What"
}

# ---- 换成假的 ----
function Say([string]$Text, [string]$Color) { $script:Log += $Text }
function Get-LatestTag { if ($script:Offline) { throw 'offline' }; return $script:Tag }
function Get-Text([string]$Url) {
    if ($script:Offline) { throw 'offline' }
    if ($Url -like '*raw.githubusercontent.com*') { return $script:Main }
    if ($script:NoPackage) { throw '404' }
    if ($Url -notlike "*/$($script:Tag)/COCauto-Windows-*-rc*.zip.sha256") { throw "意外的地址 $Url" }
    if ($script:BadSha) { return ('0' * 64) + '  x.zip' }
    $z = New-Zip
    return (Get-FileHash -LiteralPath $z -Algorithm SHA256).Hash.ToLower() + '  x.zip'
}
function New-Zip {
    $z = Join-Path $Work "pkg$($script:PackageRc).zip"
    if (-not (Test-Path -LiteralPath $z)) {
        $d = Join-Path $Work "pkg$($script:PackageRc)"
        New-App (Join-Path $d $AppDir) "rc$($script:PackageRc)"
        [IO.Compression.ZipFile]::CreateFromDirectory($d, $z)
    }
    return $z
}
function Get-File([string]$Url, [string]$Out) { $script:Log += "下载 $Url"; Copy-Item -LiteralPath (New-Zip) -Destination $Out }
function Invoke-SelfTest([string]$Dir) {
    New-Item -ItemType Directory -Path (Join-Path $Dir '数据库') -Force | Out-Null      # 试运行会留下空数据库
    [IO.File]::WriteAllText((Join-Path $Dir '数据库/任务系统.db'), 'EMPTY')
    return $script:Report
}
function Test-Running { return $script:Running }
function Test-OtherCopyRunning { return $false }
function Open-App { $script:Log += "打开 $(Read-Exe)" }
function Confirm-Update([int]$Have, [int]$New, [bool]$NeedBuild) { $script:Log += "问 rc$Have rc$New 打包=$NeedBuild"; return $script:Answer }
function Set-Shortcut { $script:Log += '桌面图标' }
function Install-FromSource([int]$Rc) {
    $script:Log += "打包 rc$Rc"
    if ($script:BuildFails) { throw '打包坏了' }
    $d = New-EmptyDir (Join-Path $Root 'build')
    New-App (Join-Path $d $AppDir) "rc$Rc"
    Install-App (Join-Path $d $AppDir)
}
function Last { $script:Log[-1] }

Reset-World; Main
Check ((Last) -eq '打开 exe rc202' -and $script:Log -contains '桌面图标') '第一次：下载现成的包并打开'
Check ($script:Log -contains '下载 https://github.com/xiang0825/COCauto/releases/download/v2026.12.20-rc202/COCauto-Windows-2026-12-20-rc202.zip') '下载地址和发布脚本的命名一致'
Check (-not (Test-Path -LiteralPath (Join-Path $Root '数据库'))) '自检产生的空数据库不会带进来'
Check (-not (Test-Path -LiteralPath (Join-Path $Root 'download'))) '临时文件删掉了'

Reset-World; Have 'rc202'; Main
Check ($script:Log.Count -eq 2 -and (Last) -eq '打开 exe rc202') '已是最新：直接打开，不问不下载'

Reset-World; Have 'rc201'; Main
Check ((Last) -eq '打开 exe rc202') '有新版：更新后打开'
Check ([IO.File]::ReadAllText((Join-Path $Root '数据库/任务系统.db')) -eq 'my settings') '更新保留用户的数据库'
Check ([IO.File]::ReadAllText((Join-Path $Root "旧版/$ExeName")) -eq 'exe rc201') '旧程序留了备份'

Reset-World; Have 'rc201'; $script:Answer = $false; Main
Check ((Last) -eq '打开 exe rc201' -and -not ($script:Log -like '下载*')) '选择不更新：打开现在的'

Reset-World; $script:Tag = 'v2026.11.27-rc165'; $script:PackageRc = 165; $script:Main = 'rc201'; Main
Check ($script:Log -contains '打包 rc201' -and (Last) -eq '打开 exe rc201') '没有最新的现成包：在本机打包'

Reset-World; $script:Tag = 'v2026.11.27-rc165'; $script:PackageRc = 165; $script:Main = 'rc201'; $script:BuildFails = $true; Main
Check ((Last) -eq '打开 exe rc165') '本机打包失败：退而装现成的旧包'

Reset-World; Have 'rc200'; $script:Tag = 'v2026.11.27-rc165'; $script:Main = 'rc201'; $script:BuildFails = $true; Main
Check ((Last) -eq '打开 exe rc200') '已有较新的：打包失败不会退回更旧的包'

Reset-World; Have 'rc201'; $script:BadSha = $true; Main
Check ((Last) -eq '打开 exe rc201' -and ($script:Log -like '*校验不一致*')) '下载坏了：不安装，打开原来的'

Reset-World; Have 'rc201'; $script:Report = "[通过] OCR 模型`n[失败] YOLO 模型：缺 DLL`n"; Main
Check ((Last) -eq '打开 exe rc201' -and ($script:Log -like '*自检没通过*')) '新程序自检不过：不替换'

Reset-World; Have 'rc201'
function Move-Item { param([string]$LiteralPath, [string]$Destination)
    if ($LiteralPath -like '*download*_internal') { throw '文件被占用' }
    Microsoft.PowerShell.Management\Move-Item -LiteralPath $LiteralPath -Destination $Destination }
Main
Remove-Item Function:\Move-Item
Check ((Last) -eq '打开 exe rc201' -and (Get-InstalledRc) -eq 201) '替换到一半失败：完整恢复原来的'

Reset-World; Have 'rc201'; $script:Offline = $true; Main
Check ((Last) -eq '打开 exe rc201') '没网：照样打开现在的'

Reset-World; $script:Offline = $true; $err = ''
try { Main } catch { $err = "$_" }
Check ($err -like '*连不上 GitHub*') '没网又没装过：说清楚原因'

Reset-World; Have 'rc201'; $script:Running = $true; Main
Check ($script:Log.Count -eq 1) '已经开着：只叫出窗口，不检查更新'

Reset-World; $script:Tag = 'v2026.12.20-rc202'; $script:NoPackage = $true; Main
Check ($script:Log -contains '打包 rc202') '发布了但 Windows 包还没传上来：在本机打包'
Write-Output '全部通过'
