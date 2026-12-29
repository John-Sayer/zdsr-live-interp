#Requires -Version 5.1
<#
  首次安装脚本：一次装好 Python、Python 依赖、transcribe.cpp、llama-server.exe 和模型。

  用法（在仓库根目录）：
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
  或者直接双击仓库根目录的 setup.cmd。

  脚本在自己这台电脑上现场测速，从镜像或官网里挑最快的源下载。
  没有 Python 3.11+ 时会自动从镜像或官网下载安装。
  可选参数：
    -Profile gpu | cpu   强制指定方案；不填会自动检测 NVIDIA 显卡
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
$browserHeaders = @{ 'User-Agent' = 'Mozilla/5.0' }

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

# 用系统自带的 curl.exe 下 前 1 MB，返回速度（KB/s）；失败返回 $null。
function Measure-RangeKbps([string]$Url) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if (-not $curl) { return $null }
    $out = & $curl.Source -L -s -A 'Mozilla/5.0' --max-time 15 --max-filesize 2097152 -r '0-1048575' -o NUL -w '%{http_code} %{size_download} %{speed_download}' $Url 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    $line = ($out | Select-Object -Last 1)
    if ($line -match '^(\d{3})\s+(\d+)\s+(\d+)') {
        $code = [int]$Matches[1]
        $bytes = [int64]$Matches[2]
        $bps = [double]$Matches[3]
        if (($code -eq 200 -or $code -eq 206) -and $bytes -gt 0) {
            return [math]::Round($bps / 1KB, 1)
        }
    }
    return $null
}

function Get-HtmlViaCurl([string]$Url) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if (-not $curl) { return $null }
    $out = & $curl.Source -L -s -A 'Mozilla/5.0' --max-time 20 $Url 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    return ($out -join "`n")
}

# PyTorch 镜像：先确认 torch 和 torchaudio 都有 Windows 的 cp311 包，再下 1 MB 实测速度。
function Select-TorchIndex([string]$Tag) {
    $candidates = @(
        @{ Name = '上交镜像'; Base = "https://mirror.sjtu.edu.cn/pytorch-wheels/$Tag" },
        @{ Name = '清华镜像'; Base = "https://mirrors.tuna.tsinghua.edu.cn/pytorch-wheels/$Tag" },
        @{ Name = 'PyTorch 官方'; Base = "https://download.pytorch.org/whl/$Tag" }
    )
    $best = $null
    $bestKbps = 0
    foreach ($c in $candidates) {
        $ok = $true
        $testUrl = $null
        foreach ($pkg in @('torch', 'torchaudio')) {
            $idx = $c.Base + '/' + $pkg + '/'
            $html = Get-HtmlViaCurl $idx
            if (-not $html) { $ok = $false; break }
            $m = [regex]::Matches($html, 'href="([^"#]*cp311-cp311-win_amd64\.whl)')
            if ($m.Count -eq 0) { $ok = $false; break }
            if ($pkg -eq 'torch') {
                $href = $m[$m.Count - 1].Groups[1].Value
                $testUrl = ([System.Uri]::new([Uri]$idx, $href)).AbsoluteUri
            }
        }
        if (-not $ok -or -not $testUrl) {
            Write-Host ("PyTorch 源 {0}：不可用" -f $c.Name)
            continue
        }
        $kbps = Measure-RangeKbps $testUrl
        if ($null -eq $kbps) {
            Write-Host ("PyTorch 源 {0}：测速失败" -f $c.Name)
            continue
        }
        Write-Host ("PyTorch 源测速 {0}：{1} KB/s" -f $c.Name, $kbps)
        if ($kbps -gt $bestKbps) { $bestKbps = $kbps; $best = $c }
    }
    return $best
}

function Select-HfEndpoint([string]$TestPath) {
    $candidates = @(
        @{ Name = 'hf-mirror 镜像'; Endpoint = 'https://hf-mirror.com' },
        @{ Name = 'Hugging Face 官方'; Endpoint = 'https://huggingface.co' }
    )
    $best = $null
    $bestKbps = 0
    foreach ($c in $candidates) {
        $kbps = Measure-RangeKbps ($c.Endpoint + $TestPath)
        if ($null -eq $kbps) {
            Write-Host ("Hugging Face 源 {0}：不可用" -f $c.Name)
            continue
        }
        Write-Host ("Hugging Face 源测速 {0}：{1} KB/s" -f $c.Name, $kbps)
        if ($kbps -gt $bestKbps) { $bestKbps = $kbps; $best = $c }
    }
    return $best
}

function Select-ModelscopeEndpoint {
    $candidates = @(
        @{ Name = 'ModelScope 国内站'; Endpoint = 'https://www.modelscope.cn' },
        @{ Name = 'ModelScope 国际站'; Endpoint = 'https://www.modelscope.ai' }
    )
    $testPath = '/models/iic/speech_fsmn_vad_zh-cn-16k-common-pytorch/resolve/master/model.pt'
    $best = $null
    $bestKbps = 0
    foreach ($c in $candidates) {
        $kbps = Measure-RangeKbps ($c.Endpoint + $testPath)
        if ($null -eq $kbps) {
            Write-Host ("ModelScope 源 {0}：不可用" -f $c.Name)
            continue
        }
        Write-Host ("ModelScope 源测速 {0}：{1} KB/s" -f $c.Name, $kbps)
        if ($kbps -gt $bestKbps) { $bestKbps = $kbps; $best = $c }
    }
    return $best
}

function Find-Python311 {
    $probe = 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -c $probe 2>$null
        if ($LASTEXITCODE -eq 0) { return @{ Exe = 'py'; Args = @('-3') } }
    }
    foreach ($name in @('python', 'python3')) {
        $c = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $c) { continue }
        & $c.Source -c $probe 2>$null
        if ($LASTEXITCODE -eq 0) { return @{ Exe = $c.Source; Args = @() } }
    }
    foreach ($p in @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'),
        (Join-Path $env:ProgramFiles 'Python311\python.exe')
    )) {
        if (Test-Path $p) {
            & $p -c $probe 2>$null
            if ($LASTEXITCODE -eq 0) { return @{ Exe = $p; Args = @() } }
        }
    }
    return $null
}

function Test-GpuPresent {
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if (-not $smi) { return $false }
    try {
        $mb = & nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1
        return ($mb -and ([int]$mb -ge 6000))
    } catch {
        return $false
    }
}

Step "1/6 检查 Python 和安装方案"

if (-not $Profile) {
    if (Test-GpuPresent) {
        $Profile = 'gpu'
        Write-Host "检测到 NVIDIA 显卡（显存 6 GB 以上），使用 GPU 方案"
    } else {
        $Profile = 'cpu'
        Write-Host "未检测到满足条件的 NVIDIA 显卡，使用 CPU 方案"
    }
}
if ($Profile -notin @('gpu', 'cpu')) { Fail "Profile 只能是 gpu 或 cpu" }

$py = Find-Python311
if (-not $py) {
    Write-Host "没有找到 Python 3.11+，自动安装 Python 3.11.9 ……"
    $pyVer = '3.11.9'
    $sources = @(
        @{ Name = '华为云镜像'; Url = "https://mirrors.huaweicloud.com/python/$pyVer/python-$pyVer-amd64.exe" },
        @{ Name = 'npmmirror 镜像'; Url = "https://registry.npmmirror.com/-/binary/python/$pyVer/python-$pyVer-amd64.exe" },
        @{ Name = 'Python 官网'; Url = "https://www.python.org/ftp/python/$pyVer/python-$pyVer-amd64.exe" }
    )
    $bestSource = $null
    $bestMs = [int]::MaxValue
    foreach ($s in $sources) {
        try {
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            Invoke-WebRequest -Uri $s.Url -Method Head -UseBasicParsing -TimeoutSec 10 -Headers $apiHeaders | Out-Null
            $sw.Stop()
            $ms = [int]$sw.ElapsedMilliseconds
            Write-Host ("测速 {0}：{1} ms" -f $s.Name, $ms)
            if ($ms -lt $bestMs) { $bestMs = $ms; $bestSource = $s }
        } catch {
            Write-Host ("测速 {0}：不可用" -f $s.Name)
        }
    }
    if (-not $bestSource) { Fail "Python 安装源都不可用，请检查网络后再试。" }

    $installer = Join-Path $env:TEMP ("python-" + $pyVer + "-amd64.exe")
    if (-not (Test-Path $installer)) {
        Write-Host ("从{0}下载 Python 安装包 ……" -f $bestSource.Name)
        Invoke-WebRequest -Uri $bestSource.Url -OutFile $installer -UseBasicParsing
    }
    Write-Host "静默安装 Python（按用户安装，自动加入 PATH）……"
    $proc = Start-Process -FilePath $installer -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_test=0' -Wait -PassThru
    if ($proc.ExitCode -ne 0) { Fail "Python 安装失败，退出码 $($proc.ExitCode)" }

    $py = Find-Python311
    if (-not $py) { Fail "Python 已安装但找不到，请打开新的命令行窗口后再运行本脚本。" }
}
$pyExe = $py.Exe
$pyArgs = $py.Args
Write-Host "使用 Python：$(& $pyExe @pyArgs --version)"

Step "2/6 创建虚拟环境并安装 Python 依赖（先测速选最快的源）"

$pipMirrors = @(
    @{ Name = '清华 TUNA'; Url = 'https://pypi.tuna.tsinghua.edu.cn/simple' },
    @{ Name = '阿里云'; Url = 'https://mirrors.aliyun.com/pypi/simple' },
    @{ Name = '华为云'; Url = 'https://repo.huaweicloud.com/repository/pypi/simple' },
    @{ Name = 'PyPI 官方'; Url = 'https://pypi.org/simple' }
)
$pipMirror = $null
$pipScore = 0
foreach ($m in $pipMirrors) {
    try {
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $r = Invoke-WebRequest -Uri ($m.Url + '/pip/') -UseBasicParsing -TimeoutSec 10 -Headers $browserHeaders
        $sw.Stop()
        $kb = [math]::Round($r.RawContentLength / 1KB / [math]::Max($sw.Elapsed.TotalSeconds, 0.001), 1)
        Write-Host ("pip 源测速 {0}：{1} KB/s" -f $m.Name, $kb)
        if ($kb -gt $pipScore) { $pipScore = $kb; $pipMirror = $m }
    } catch {
        Write-Host ("pip 源测速 {0}：不可用" -f $m.Name)
    }
}
if (-not $pipMirror) { Fail "所有 pip 源都不可用，请检查网络。" }
Write-Host ("使用 pip 源：{0}" -f $pipMirror.Name)
$pipIndex = @('-i', $pipMirror.Url)

$venvDir = Join-Path $root '.venv'
$venvPy = Join-Path $venvDir 'Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    Write-Host "创建虚拟环境 .venv ……"
    & $pyExe @pyArgs -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { Fail "创建虚拟环境失败" }
}

& $venvPy -m pip install @pipIndex --upgrade pip
if ($LASTEXITCODE -ne 0) { Fail "pip 升级失败" }

$torchTag = if ($Profile -eq 'gpu') { 'cu128' } else { 'cpu' }
$torchMirror = Select-TorchIndex $torchTag
if ($torchMirror) {
    $torchIndex = $torchMirror.Base
    Write-Host ("使用 PyTorch 源：{0}" -f $torchMirror.Name)
} else {
    $torchIndex = "https://download.pytorch.org/whl/$torchTag"
    Write-Host "PyTorch 源测速都失败，改用官方源"
}
Write-Host "安装 PyTorch 和 torchaudio（$Profile 版，可能需要几分钟）……"
& $venvPy -m pip install torch torchaudio --index-url $torchIndex
if ($LASTEXITCODE -ne 0) { Fail "PyTorch 安装失败" }

Write-Host "安装 requirements.txt ……"
& $venvPy -m pip install @pipIndex -r (Join-Path $root 'requirements.txt')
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
    Step "6/6 下载模型（先测速选最快的模型源）"
    if ($Profile -eq 'gpu') {
        $hfTestPath = '/tencent/Hy-MT3-1.8B-GGUF/resolve/main/Hy-MT3-1.8B-Q8_0.gguf'
    } else {
        $hfTestPath = '/tencent/HY-MT1.5-1.8B-GGUF/resolve/main/HY-MT1.5-1.8B-Q6_K.gguf'
    }
    $hfPick = Select-HfEndpoint $hfTestPath
    if ($hfPick) {
        $env:HF_ENDPOINT = $hfPick.Endpoint
        Write-Host ("使用 Hugging Face 源：{0}" -f $hfPick.Name)
    } else {
        Write-Host "Hugging Face 源测速都失败，按默认地址下载"
    }
    $msPick = Select-ModelscopeEndpoint
    if ($msPick) {
        $env:MODELSCOPE_ENDPOINT = $msPick.Endpoint
        $env:MODELSCOPE_DOMAIN = ($msPick.Endpoint -replace '^https?://', '')
        Write-Host ("使用 ModelScope 源：{0}" -f $msPick.Name)
    } else {
        Write-Host "ModelScope 源测速都失败，按默认地址下载"
    }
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
