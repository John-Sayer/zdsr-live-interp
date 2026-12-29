#Requires -Version 5.1
<#
  首次安装脚本：一次装好 Python 依赖、transcribe.cpp、llama-server.exe 和模型。

  用法（在仓库根目录）：
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
  或者直接双击仓库根目录的 setup.cmd。

  可选参数：
    -Profile gpu | cpu   安装方案，不填会在开始时询问
    -SkipModels          不下载模型
#>
param(
    [string]$Profile = '',
    [switch]$SkipModels
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
} catch {}

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step([string]$Text) {
    Write-Host ""
    Write-Host "== $Text ==" -ForegroundColor Cyan
}

function Fail([string]$Text) {
    Write-Host "错误：$Text" -ForegroundColor Red
    exit 1
}

$apiHeaders = @{ 'User-Agent' = 'zdsr-live-interp-setup' }

function Save-Asset($Asset, [string]$Dir) {
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    $dest = Join-Path $Dir $Asset.name
    if (Test-Path $dest) {
        Write-Host "已存在，跳过下载：$dest"
        return $dest
    }
    $mb = [math]::Round($Asset.size / 1MB, 1)
    Write-Host "下载 $($Asset.name)（$mb MB）……"
    Invoke-WebRequest -Uri $Asset.browser_download_url -OutFile $dest -UseBasicParsing
    return $dest
}

Step "1/6 检查 Python 和安装方案"

if (-not $Profile) {
    $ans = Read-Host "有 NVIDIA 显卡（6 GB 以上显存）吗？选 GPU 会多下几个 GB 的 CUDA 版 PyTorch；不确定就直接回车按 CPU 方案"
    if ($ans -match '^[Gg]') { $Profile = 'gpu' } else { $Profile = 'cpu' }
}
if ($Profile -notin @('gpu', 'cpu')) { Fail "Profile 只能是 gpu 或 cpu" }
Write-Host "安装方案：$Profile"

$pyExe = $null
$pyArgs = @()
$probe = 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c $probe 2>$null
    if ($LASTEXITCODE -eq 0) { $pyExe = 'py'; $pyArgs = @('-3') }
}
if (-not $pyExe) {
    foreach ($name in @('python', 'python3')) {
        $c = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $c) { continue }
        & $c.Source -c $probe 2>$null
        if ($LASTEXITCODE -eq 0) { $pyExe = $c.Source; $pyArgs = @(); break }
    }
}
if (-not $pyExe) {
    Fail "没有找到 Python 3.11 或更高版本。请先到 https://www.python.org/downloads/ 安装（安装时勾选 Add python.exe to PATH），再重新运行本脚本。"
}
Write-Host "使用 Python：$(& $pyExe @pyArgs --version)"

Step "2/6 创建虚拟环境并安装 Python 依赖"

$venvDir = Join-Path $root '.venv'
$venvPy = Join-Path $venvDir 'Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    Write-Host "创建虚拟环境 .venv ……"
    & $pyExe @pyArgs -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { Fail "创建虚拟环境失败" }
}

& $venvPy -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { Fail "pip 升级失败" }

$torchIndex = if ($Profile -eq 'gpu') { 'https://download.pytorch.org/whl/cu128' } else { 'https://download.pytorch.org/whl/cpu' }
Write-Host "安装 PyTorch 和 torchaudio（$Profile 版，可能需要几分钟）……"
& $venvPy -m pip install torch torchaudio --index-url $torchIndex
if ($LASTEXITCODE -ne 0) { Fail "PyTorch 安装失败" }

Write-Host "安装 requirements.txt ……"
& $venvPy -m pip install -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Fail "requirements.txt 安装失败" }

Step "3/6 安装 transcribe.cpp"

try {
    $tcppRelease = Invoke-RestMethod -Headers $apiHeaders -Uri 'https://api.github.com/repos/handy-computer/transcribe.cpp/releases/latest'
} catch {
    Fail "查询 transcribe.cpp 最新发布失败：$($_.Exception.Message)"
}
$whlAsset = $tcppRelease.assets | Where-Object { $_.name -match '^transcribe_cpp-[\d.]+-py3-none-any\.whl$' } | Select-Object -First 1
$nativeAsset = $tcppRelease.assets | Where-Object { $_.name -match '^transcribe-native-.*-windows-x86_64-cpu-vulkan\.tar\.gz$' } | Select-Object -First 1
if (-not $whlAsset -or -not $nativeAsset) {
    Fail "transcribe.cpp $($tcppRelease.tag_name) 的发布里找不到需要的 Windows 文件"
}

$tcppDir = Join-Path $root 'vendor\transcribe.cpp'
$whlPath = Save-Asset $whlAsset $tcppDir
$nativePath = Save-Asset $nativeAsset $tcppDir

& $venvPy -m pip install $whlPath
if ($LASTEXITCODE -ne 0) { Fail "transcribe_cpp 安装失败" }

$nativeOut = Join-Path $tcppDir 'native'
New-Item -ItemType Directory -Force -Path $nativeOut | Out-Null
$tcppDll = Get-ChildItem $nativeOut -Recurse -Filter 'transcribe.dll' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $tcppDll) {
    Write-Host "解压原生包 ……"
    tar -xzf $nativePath -C $nativeOut
    if ($LASTEXITCODE -ne 0) { Fail "解压 transcribe.cpp 原生包失败（需要 Windows 10 1803 以上自带的 tar 命令）" }
    $tcppDll = Get-ChildItem $nativeOut -Recurse -Filter 'transcribe.dll' | Select-Object -First 1
}
if (-not $tcppDll) { Fail "解压后找不到 transcribe.dll" }
$transcribeLibRel = $tcppDll.FullName.Substring($root.Length + 1).Replace('\', '/')
Write-Host "transcribe.dll：$transcribeLibRel"

Step "4/6 下载 llama-server.exe"

$llamaDir = Join-Path $root 'vendor\llama.cpp'
$llamaPattern = if ($Profile -eq 'gpu') { '^llama-b\d+-bin-win-vulkan-x64\.zip$' } else { '^llama-b\d+-bin-win-cpu-x64\.zip$' }

try {
    $llamaRels = Invoke-RestMethod -Headers $apiHeaders -Uri 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=40'
} catch {
    Fail "查询 llama.cpp 发布失败：$($_.Exception.Message)"
}
$llamaAsset = $null
foreach ($rel in $llamaRels) {
    $hit = $rel.assets | Where-Object { $_.name -match $llamaPattern } | Select-Object -First 1
    if ($hit) { $llamaAsset = $hit; break }
}
if (-not $llamaAsset) { Fail "在 llama.cpp 最近的发布里没找到 $Profile 版 Windows 压缩包" }

$llamaZip = Save-Asset $llamaAsset $llamaDir
$llamaExe = Get-ChildItem $llamaDir -Recurse -Filter 'llama-server.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $llamaExe) {
    Write-Host "解压 llama.cpp 压缩包 ……"
    $binDir = Join-Path $llamaDir 'bin'
    Expand-Archive -Path $llamaZip -DestinationPath $binDir -Force
    $llamaExe = Get-ChildItem $binDir -Recurse -Filter 'llama-server.exe' | Select-Object -First 1
}
if (-not $llamaExe) { Fail "解压后找不到 llama-server.exe" }
$llamaServerRel = $llamaExe.FullName.Substring($root.Length + 1).Replace('\', '/')
Write-Host "llama-server.exe：$llamaServerRel"

Step "5/6 写入 config.toml 和编译 proccap"

$cfgPath = Join-Path $root 'config.toml'
if (-not (Test-Path $cfgPath)) {
    Copy-Item (Join-Path $root 'config.example.toml') $cfgPath
    Write-Host "已从 config.example.toml 复制 config.toml"
}

$text = Get-Content $cfgPath -Raw -Encoding UTF8

if ($text.Contains('transcribe_lib = ""')) {
    $text = $text.Replace('transcribe_lib = ""', ('transcribe_lib = "' + $transcribeLibRel + '"'))
}
if ($text.Contains('llama_server = ""')) {
    $text = $text.Replace('llama_server = ""', ('llama_server = "' + $llamaServerRel + '"'))
}
if ($Profile -eq 'cpu') {
    $text = $text.Replace('device = "cuda:0"', 'device = "cpu"')
    $text = $text.Replace('engine = "transcribe-cpp"', 'engine = "sensevoice"')
    $text = $text.Replace('gguf = "models/Hy-MT3-1.8B-Q8_0.gguf"', 'gguf = "models/HY-MT1.5-1.8B-Q6_K.gguf"')
    $text = $text.Replace('model = "hy-mt3-1.8b"', 'model = "hy-mt1.5-1.8b"')
}
[System.IO.File]::WriteAllText($cfgPath, $text, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "config.toml 已更新"

$proccap = Join-Path $root 'native\proccap.exe'
if (-not (Test-Path $proccap)) {
    Write-Host "编译 native/proccap.exe ……"
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'native\build.ps1')
}

if ($SkipModels) {
    Write-Host "已跳过模型下载（-SkipModels）"
} else {
    Step "6/6 下载模型"
    $modelSet = if ($Profile -eq 'gpu') { 'core' } else { 'legacy' }
    & $venvPy (Join-Path $root 'tools\download_models.py') --set $modelSet
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "模型下载没有完成，可以稍后手动运行：.venv\Scripts\python.exe tools\download_models.py --set $modelSet"
    }
}

Write-Host ""
Write-Host "全部完成。" -ForegroundColor Green
Write-Host "启动：双击 start.cmd，或运行 .venv\Scripts\python.exe live_interp.py --gui"
Write-Host "注意：--file 回放还需要 ffmpeg（可放到 PATH 里）；实时字幕不需要。"
