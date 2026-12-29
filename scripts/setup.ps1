#Requires -Version 5.1
<#
  首次安装脚本：在项目目录内准备好便携 Python、虚拟环境、依赖、transcribe.cpp、
  llama-server.exe、proccap.exe 和模型，不修改系统环境变量。

  用法（在仓库根目录）：
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
  或直接双击仓库根目录的 setup.cmd。

  可选参数：
    -Profile gpu | gpu-lite | cpu   强制指定硬件方案；不填自动检测 NVIDIA 显卡
    -UseSystemPython                复用本机已有的 Python 3.11/3.12，不下便携 Python
    -SkipModels                     跳过第 6 步模型下载
    -NoShortcut                     不在桌面创建启动快捷方式
#>
param(
    [string]$Profile = '',
    [switch]$UseSystemPython,
    [switch]$SkipModels,
    [switch]$NoShortcut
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
$ghProxies = @('https://gh-proxy.org/', 'https://ghproxy.net/')

function Get-CurlPath {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if (-not $curl) { Fail "找不到系统自带的 curl.exe（需要 Windows 10 1803 或更高版本）。" }
    return $curl.Source
}

function Expand-GitHubCandidates([string]$Url) {
    $list = @()
    if ($Url -match '^https://github\.com/') {
        if ($env:GITHUB_PROXY) {
            $p = $env:GITHUB_PROXY.TrimEnd('/') + '/'
            $list += ($p + $Url)
        }
        $list += $Url
        foreach ($p in $ghProxies) {
            $u = $p + $Url
            if ($u -notin $list) { $list += $u }
        }
        if ($list.Count -gt 1) {
            $scored = @()
            foreach ($u in $list) {
                $k = Measure-RangeKbps $u
                $scored += [pscustomobject]@{ Url = $u; Kbps = if ($null -ne $k) { [double]$k } else { -1.0 } }
            }
            $list = @($scored | Sort-Object -Property Kbps -Descending | ForEach-Object { $_.Url })
        }
        return $list
    }
    return @($Url)
}

# 原子下载：先下到 .part，完整校验后再改名，避免中断留下残缺坏包。
function Download-FileAtomic([string[]]$Urls, [string]$Dest, [int64]$ExpectedSize = 0) {
    $dir = Split-Path -Parent $Dest
    New-Item -ItemType Directory -Force -Path $dir | Out-Null

    if (Test-Path $Dest) {
        $existingSize = (Get-Item $Dest).Length
        if (($ExpectedSize -gt 0 -and $existingSize -eq $ExpectedSize) -or ($ExpectedSize -le 0 -and $existingSize -gt 0)) {
            Write-Host "已存在，跳过下载：$Dest"
            return $Dest
        }
        Write-Host "检测到上次下载未完成，重新下载：$Dest"
        Remove-Item -Force $Dest -ErrorAction SilentlyContinue
    }

    $curl = Get-CurlPath
    $part = "$Dest.part"
    foreach ($u in $Urls) {
        Remove-Item -Force $part -ErrorAction SilentlyContinue
        Write-Host "正在下载：$u"
        & $curl -L --fail --retry 2 --retry-delay 2 --connect-timeout 15 --speed-limit 20480 --speed-time 20 --progress-bar -A 'Mozilla/5.0' -o $part $u
        if ($LASTEXITCODE -eq 0 -and (Test-Path $part)) {
            $got = (Get-Item $part).Length
            if (($ExpectedSize -gt 0 -and $got -eq $ExpectedSize) -or ($ExpectedSize -le 0 -and $got -gt 0)) {
                Move-Item -Force $part $Dest
                return $Dest
            }
            Write-Host "文件大小不匹配（预期 $ExpectedSize，实际 $got），尝试下一个源……" -ForegroundColor Yellow
        } else {
            Write-Host "下载失败，尝试下一个源……" -ForegroundColor Yellow
        }
        Remove-Item -Force $part -ErrorAction SilentlyContinue
    }
    Fail "下载失败，所有候选地址均不可用：$Dest"
}

function Save-Asset($Asset, [string]$Dir) {
    $dest = Join-Path $Dir $Asset.name
    if ($Asset.size -gt 0) {
        $mb = [math]::Round($Asset.size / 1MB, 1)
        Write-Host "准备获取 $($Asset.name)（$mb MB）……"
    } else {
        Write-Host "准备获取 $($Asset.name) ……"
    }
    $urls = Expand-GitHubCandidates $Asset.browser_download_url
    return Download-FileAtomic -Urls $urls -Dest $dest -ExpectedSize ([int64]$Asset.size)
}

# 免 GitHub API 配额解析某个 tag 的全部下载资产，避免共享出口 IP 遇到 api.github.com 403 限流。
function Get-GitHubTagAssetsViaWeb([string]$Repo, [string]$Tag) {
    $html = Get-HtmlViaCurl ("https://github.com/$Repo/releases/expanded_assets/$Tag")
    if (-not $html) { return @() }
    $assets = @()
    $seen = @{}
    foreach ($m in [regex]::Matches($html, 'href="(/[^"]+/releases/download/[^"]+)"')) {
        $rel = $m.Groups[1].Value
        if ($seen.ContainsKey($rel)) { continue }
        $seen[$rel] = $true
        $name = [System.Uri]::UnescapeDataString(($rel -split '/')[-1])
        $assets += [pscustomobject]@{
            name                 = $name
            size                 = [int64]0
            browser_download_url = 'https://github.com' + $rel
        }
    }
    return $assets
}

function Get-GitHubLatestTagViaWeb([string]$Repo) {
    $curl = Get-CurlPath
    $headers = & $curl -s -I -A 'Mozilla/5.0' --max-time 15 "https://github.com/$Repo/releases/latest" 2>$null
    $loc = ($headers | Select-String -Pattern '^location:' -CaseSensitive:$false | Select-Object -First 1)
    if ($loc -and ($loc.ToString() -match '/tag/([^\s\r\n]+)')) {
        return $Matches[1].Trim()
    }
    return $null
}

function Find-GitHubReleaseAssets([string]$Repo, [string[]]$Patterns, [switch]$ScanRecentBuildTags) {
    # 优先走 GitHub REST API（能拿到精确字节大小）；遇到 403 限流等异常自动回退网页解析。
    try {
        if ($ScanRecentBuildTags) {
            $rels = Invoke-RestMethod -Headers $apiHeaders -Uri "https://api.github.com/repos/$Repo/releases?per_page=30" -TimeoutSec 15
            foreach ($rel in $rels) {
                $matched = @()
                foreach ($pat in $Patterns) {
                    $hit = $rel.assets | Where-Object { $_.name -match $pat } | Select-Object -First 1
                    if ($hit) { $matched += $hit }
                }
                if ($matched.Count -eq $Patterns.Count) { return $matched }
            }
        } else {
            $rel = Invoke-RestMethod -Headers $apiHeaders -Uri "https://api.github.com/repos/$Repo/releases/latest" -TimeoutSec 15
            $matched = @()
            foreach ($pat in $Patterns) {
                $hit = $rel.assets | Where-Object { $_.name -match $pat } | Select-Object -First 1
                if ($hit) { $matched += $hit }
            }
            if ($matched.Count -eq $Patterns.Count) { return $matched }
        }
    } catch {
        Write-Host ("GitHub API 查询 {0} 受限，切换网页方式解析发布文件……" -f $Repo) -ForegroundColor Yellow
    }

    $tags = @()
    if ($ScanRecentBuildTags) {
        $html = Get-HtmlViaCurl "https://github.com/$Repo/releases"
        if ($html) {
            $seen = @{}
            $patTag = [regex]::Escape("/$Repo/releases/tag/") + '(b\d+)'
            foreach ($m in [regex]::Matches($html, $patTag)) {
                $t = $m.Groups[1].Value
                if (-not $seen.ContainsKey($t)) {
                    $seen[$t] = $true
                    $tags += $t
                    if ($tags.Count -ge 10) { break }
                }
            }
        }
    } else {
        $latest = Get-GitHubLatestTagViaWeb $Repo
        if ($latest) { $tags += $latest }
    }

    foreach ($tag in $tags) {
        $assets = Get-GitHubTagAssetsViaWeb $Repo $tag
        if (-not $assets -or $assets.Count -eq 0) { continue }
        $matched = @()
        foreach ($pat in $Patterns) {
            $hit = $assets | Where-Object { $_.name -match $pat } | Select-Object -First 1
            if ($hit) { $matched += $hit }
        }
        if ($matched.Count -eq $Patterns.Count) { return $matched }
    }
    return $null
}

function Measure-RangeKbps([string]$Url) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if (-not $curl) { return $null }
    $out = & $curl.Source -L -s -A 'Mozilla/5.0' --max-time 12 --max-filesize 2097152 -r '0-1048575' -o NUL -w '%{http_code} %{size_download} %{speed_download}' $Url 2>$null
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
    $out = & $curl.Source -L -s -A 'Mozilla/5.0' --max-time 15 $Url 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    return ($out -join "`n")
}

function Select-TorchIndex([string]$Tag, [string]$PyTag) {
    $candidates = @(
        @{ Name = '上交镜像'; Base = "https://mirror.sjtu.edu.cn/pytorch-wheels/$Tag" },
        @{ Name = '清华镜像'; Base = "https://mirrors.tuna.tsinghua.edu.cn/pytorch-wheels/$Tag" },
        @{ Name = 'PyTorch 官方'; Base = "https://download.pytorch.org/whl/$Tag" }
    )
    $wheelPattern = ('href="([^"#]*{0}-{0}-win_amd64\.whl)' -f [regex]::Escape($PyTag))
    $best = $null
    $bestKbps = 0
    foreach ($c in $candidates) {
        $ok = $true
        $testUrl = $null
        foreach ($pkg in @('torch', 'torchaudio')) {
            $idx = $c.Base + '/' + $pkg + '/'
            $html = Get-HtmlViaCurl $idx
            if (-not $html) { $ok = $false; break }
            $m = [regex]::Matches($html, $wheelPattern)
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

function Test-NativeCommandOk([string]$Exe, [string[]]$CmdArgs) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Exe @CmdArgs *> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Test-PythonSupported([string]$Exe, [string[]]$ExtraArgs) {
    $probe = 'import sys, tkinter, venv; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 12) else 1)'
    $allArgs = @()
    if ($ExtraArgs) { $allArgs += $ExtraArgs }
    $allArgs += @('-c', $probe)
    return (Test-NativeCommandOk $Exe $allArgs)
}

function Find-SystemPython311Or312 {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($ver in @('-3.12', '-3.11')) {
            if (Test-PythonSupported 'py' @($ver)) {
                return @{ Exe = 'py'; Args = @($ver) }
            }
        }
    }
    foreach ($name in @('python', 'python3')) {
        $c = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $c) { continue }
        if ($c.Source -like '*\WindowsApps\*') { continue }
        if (Test-PythonSupported $c.Source @()) {
            return @{ Exe = $c.Source; Args = @() }
        }
    }
    foreach ($p in @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'),
        (Join-Path $env:ProgramFiles 'Python312\python.exe'),
        (Join-Path $env:ProgramFiles 'Python311\python.exe')
    )) {
        if ((Test-Path $p) -and (Test-PythonSupported $p @())) {
            return @{ Exe = $p; Args = @() }
        }
    }
    return $null
}

# 下载独立便携版 Python 3.12 到 vendor/python（含 tkinter 与 venv，不改系统环境变量）。
function Ensure-PortablePython {
    $pyDir = Join-Path $root 'vendor\python'
    $pyExe = Join-Path $pyDir 'python.exe'
    if ((Test-Path $pyExe) -and (Test-PythonSupported $pyExe @())) {
        Write-Host "已存在便携 Python，直接复用：$pyExe"
        return @{ Exe = $pyExe; Args = @() }
    }

    $tarName = $null
    $tarSize = 0
    $candidateUrls = @()

    try {
        Write-Host "查询 npmmirror 便携 Python 3.12 镜像……"
        $dirs = Invoke-RestMethod -Uri 'https://registry.npmmirror.com/-/binary/python-build-standalone/' -Headers $apiHeaders -TimeoutSec 12
        $latestDir = $dirs | Where-Object { $_.type -eq 'dir' } | Sort-Object name | Select-Object -Last 1
        if ($latestDir -and $latestDir.url) {
            $files = Invoke-RestMethod -Uri $latestDir.url -Headers $apiHeaders -TimeoutSec 12
            $pick = $files | Where-Object { $_.name -match '^cpython-3\.12\.\d+\+\d+-x86_64-pc-windows-msvc-install_only\.tar\.gz$' } | Select-Object -First 1
            if ($pick) {
                $tarName = $pick.name
                $tarSize = [int64]$pick.size
                $candidateUrls += $pick.url
            }
        }
    } catch {
        Write-Host "查询 npmmirror 失败，回退至 GitHub 官方发布……" -ForegroundColor Yellow
    }

    if ($candidateUrls.Count -eq 0) {
        $ghMatched = Find-GitHubReleaseAssets -Repo 'astral-sh/python-build-standalone' -Patterns @(
            '^cpython-3\.12\.\d+\+\d+-x86_64-pc-windows-msvc-install_only\.tar\.gz$'
        )
        if ($ghMatched -and $ghMatched.Count -ge 1) {
            $ghPick = $ghMatched[0]
            $tarName = $ghPick.name
            $tarSize = [int64]$ghPick.size
            $candidateUrls += (Expand-GitHubCandidates $ghPick.browser_download_url)
        }
    }

    if ($candidateUrls.Count -eq 0 -or -not $tarName) {
        Fail "未找到可用的便携 Python 3.12 下载包。"
    }

    $archivePath = Join-Path $root ("vendor\downloads\" + $tarName)
    Download-FileAtomic -Urls $candidateUrls -Dest $archivePath -ExpectedSize $tarSize | Out-Null

    $extractTmp = Join-Path $root 'vendor\python-extract'
    if (Test-Path $extractTmp) { Remove-Item -Recurse -Force $extractTmp }
    if (Test-Path $pyDir) { Remove-Item -Recurse -Force $pyDir }
    New-Item -ItemType Directory -Force -Path $extractTmp | Out-Null

    Write-Host "解压便携 Python 3.12 ……"
    & tar -xzf $archivePath -C $extractTmp
    if ($LASTEXITCODE -ne 0) { Fail "解压便携 Python 失败（需要 Windows 10 1803 以上自带的 tar 命令）。" }

    $inner = Join-Path $extractTmp 'python'
    if (-not (Test-Path (Join-Path $inner 'python.exe'))) {
        Fail "解压便携 Python 后找不到 python.exe。"
    }
    Move-Item -Force $inner $pyDir
    Remove-Item -Recurse -Force $extractTmp -ErrorAction SilentlyContinue

    if (-not (Test-PythonSupported $pyExe @())) {
        Fail "便携 Python 自检失败（缺少 tkinter 或 venv）。"
    }
    return @{ Exe = $pyExe; Args = @() }
}

function Get-NvidiaVramMb {
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if (-not $smi) { return 0 }
    try {
        $mb = & nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1
        if ($mb -and ($mb.Trim() -match '^\d+$')) {
            return [int]$mb.Trim()
        }
    } catch {}
    return 0
}

function Set-TomlKey([string]$Content, [string]$Key, [string]$ValueLiteral) {
    $pattern = ('(?m)^({0}\s*=\s*)"[^"]*"' -f [regex]::Escape($Key))
    if ([regex]::IsMatch($Content, $pattern)) {
        return [regex]::Replace($Content, $pattern, ('$1"' + $ValueLiteral + '"'), 1)
    }
    return $Content
}

Step "1/6 检查硬件方案并准备便携 Python"

if (-not $Profile) {
    $vram = Get-NvidiaVramMb
    if ($vram -ge 6000) {
        $Profile = 'gpu'
        Write-Host "检测到 NVIDIA 显卡（显存 $vram MB），使用标准 GPU 方案"
    } elseif ($vram -ge 3500) {
        $Profile = 'gpu-lite'
        Write-Host "检测到 4 GB 级 NVIDIA 显卡（显存 $vram MB），使用轻量 GPU 方案（SenseVoice + HY-MT1.5）"
    } else {
        $Profile = 'cpu'
        Write-Host "未检测到满足条件的 NVIDIA 显卡，使用 CPU 方案（SenseVoice + HY-MT1.5）"
    }
}
if ($Profile -notin @('gpu', 'gpu-lite', 'cpu')) {
    Fail "Profile 只能是 gpu、gpu-lite 或 cpu"
}

$py = $null
if ($UseSystemPython) {
    $py = Find-SystemPython311Or312
    if (-not $py) {
        Write-Host "未找到可用的系统 Python 3.11/3.12，改用项目内便携 Python 3.12……" -ForegroundColor Yellow
    }
}
if (-not $py) {
    $py = Ensure-PortablePython
}
$pyExe = $py.Exe
$pyArgs = $py.Args
Write-Host "使用 Python：$(& $pyExe @pyArgs --version)"

function Repair-CorruptedPipCache {
    $cacheRoot = Join-Path $env:LOCALAPPDATA 'pip\cache\http-v2'
    if (-not (Test-Path $cacheRoot)) { return }
    $bad = Get-ChildItem $cacheRoot -Recurse -File -Filter '*.body' -ErrorAction SilentlyContinue | Where-Object { $_.Length -eq 0 }
    if (-not $bad) { return }
    $n = 0
    foreach ($f in $bad) {
        $meta = $f.FullName.Substring(0, $f.FullName.Length - 5)
        Remove-Item -Force $f.FullName -ErrorAction SilentlyContinue
        if (Test-Path $meta) { Remove-Item -Force $meta -ErrorAction SilentlyContinue }
        $n++
    }
    if ($n -gt 0) {
        Write-Host ("检测到并清理了 {0} 个损坏的 0 字节 pip 缓存条目。" -f $n) -ForegroundColor Yellow
    }
}

Step "2/6 创建虚拟环境并安装 Python 依赖（现场测速选源）"

Repair-CorruptedPipCache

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

$pyTag = (& $venvPy -c "import sys; print(f'cp{sys.version_info.major}{sys.version_info.minor}')").Trim()
if (-not $pyTag) { Fail "无法识别虚拟环境 Python 版本标签" }

& $venvPy -m pip install @pipIndex --upgrade pip
if ($LASTEXITCODE -ne 0) { Fail "pip 升级失败" }

$torchTag = if ($Profile -eq 'cpu') { 'cpu' } else { 'cu128' }
$wantCuda = ($Profile -ne 'cpu')
$probeTorch = if ($wantCuda) {
    'import torch, torchaudio, sys; sys.exit(0 if torch.version.cuda else 1)'
} else {
    'import torch, torchaudio, sys; sys.exit(0 if not torch.version.cuda else 1)'
}
$torchReady = Test-NativeCommandOk $venvPy @('-c', $probeTorch)

if ($torchReady) {
    Write-Host "已安装匹配的 PyTorch（$torchTag 版），跳过重复下载。"
} else {
    $torchMirror = Select-TorchIndex $torchTag $pyTag
    if ($torchMirror) {
        $torchIndex = $torchMirror.Base
        Write-Host ("使用 PyTorch 源：{0}" -f $torchMirror.Name)
    } else {
        $torchIndex = "https://download.pytorch.org/whl/$torchTag"
        Write-Host "PyTorch 源测速均不可用，改用官方源"
    }
    Write-Host "安装 PyTorch 和 torchaudio（$torchTag 版，可能需要几分钟）……"
    & $venvPy -m pip install torch torchaudio --index-url $torchIndex
    if ($LASTEXITCODE -ne 0) {
        Write-Host "PyTorch 安装失败，尝试跳过本地 pip 缓存重试一次……" -ForegroundColor Yellow
        Repair-CorruptedPipCache
        & $venvPy -m pip install --no-cache-dir torch torchaudio --index-url $torchIndex
        if ($LASTEXITCODE -ne 0) { Fail "PyTorch 安装失败" }
    }
}

Write-Host "安装 requirements.txt ……"
& $venvPy -m pip install @pipIndex -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Fail "requirements.txt 安装失败" }

$transcribeLibRel = ''
if ($Profile -eq 'gpu') {
    Step "3/6 安装 transcribe.cpp"
    $tcppDir = Join-Path $root 'vendor\transcribe.cpp'
    $nativeOut = Join-Path $tcppDir 'native'
    $tcppProbe = "import importlib.metadata as m, transcribe_cpp; m.version('transcribe-cpp-native')"
    $tcppReady = Test-NativeCommandOk $venvPy @('-c', $tcppProbe)

    if ($tcppReady) {
        Write-Host "已安装 transcribe-cpp 及内置原生库，跳过下载。"
    } else {
        Write-Host "优先从国内 pip 源安装 transcribe-cpp（含 Windows Vulkan 原生库）……"
        & $venvPy -m pip install @pipIndex transcribe-cpp
        if ($LASTEXITCODE -eq 0) {
            $tcppReady = Test-NativeCommandOk $venvPy @('-c', $tcppProbe)
        }
    }

    if (-not $tcppReady) {
        Write-Host "pip 源未提供内置原生库，回退至 GitHub Releases 获取……" -ForegroundColor Yellow
        New-Item -ItemType Directory -Force -Path $nativeOut | Out-Null
        $tcppDll = Get-ChildItem $nativeOut -Recurse -Filter 'transcribe.dll' -ErrorAction SilentlyContinue | Select-Object -First 1
        $tcppPkgReady = Test-NativeCommandOk $venvPy @('-c', 'import transcribe_cpp')

        if (-not $tcppPkgReady -or -not $tcppDll) {
            $tcppMatched = Find-GitHubReleaseAssets -Repo 'handy-computer/transcribe.cpp' -Patterns @(
                '^transcribe_cpp-[\d.]+-py3-none-any\.whl$',
                '^transcribe-native-.*-windows-x86_64-cpu-vulkan\.tar\.gz$'
            )
            if (-not $tcppMatched -or $tcppMatched.Count -lt 2) {
                Fail "无法在 transcribe.cpp 最新发布里找到所需的 Windows 文件"
            }
            if (-not $tcppPkgReady) {
                $whlPath = Save-Asset $tcppMatched[0] $tcppDir
                & $venvPy -m pip install @pipIndex $whlPath
                if ($LASTEXITCODE -ne 0) { Fail "transcribe_cpp 安装失败" }
            }
            if (-not $tcppDll) {
                $nativePath = Save-Asset $tcppMatched[1] $tcppDir
                Write-Host "解压 transcribe.cpp 原生包……"
                & tar -xzf $nativePath -C $nativeOut
                if ($LASTEXITCODE -ne 0) { Fail "解压 transcribe.cpp 原生包失败（需要 Windows 10 1803 以上自带的 tar 命令）" }
                $tcppDll = Get-ChildItem $nativeOut -Recurse -Filter 'transcribe.dll' | Select-Object -First 1
            }
        }
        if (-not $tcppDll) { Fail "找不到 transcribe.dll" }
        $transcribeLibRel = $tcppDll.FullName.Substring($root.Length + 1).Replace('\', '/')
        Write-Host "transcribe.dll：$transcribeLibRel"
    }
} else {
    Step "3/6 跳过 transcribe.cpp（当前方案 $Profile 使用 SenseVoice）"
}

Step "4/6 下载 llama-server.exe"

$llamaDir = Join-Path $root 'vendor\llama.cpp'
$binDir = Join-Path $llamaDir 'bin'
$llamaExe = Get-ChildItem $binDir -Recurse -Filter 'llama-server.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $llamaExe) {
    $llamaPattern = if ($Profile -eq 'cpu') { '^llama-b\d+-bin-win-cpu-x64\.zip$' } else { '^llama-b\d+-bin-win-vulkan-x64\.zip$' }
    $llamaMatched = Find-GitHubReleaseAssets -Repo 'ggml-org/llama.cpp' -Patterns @($llamaPattern) -ScanRecentBuildTags
    if (-not $llamaMatched -or $llamaMatched.Count -lt 1) {
        Fail "在 llama.cpp 最近的发布里没找到 $Profile 版 Windows 压缩包"
    }
    $llamaZip = Save-Asset $llamaMatched[0] $llamaDir
    Write-Host "解压 llama.cpp 压缩包……"
    Expand-Archive -Path $llamaZip -DestinationPath $binDir -Force
    $llamaExe = Get-ChildItem $binDir -Recurse -Filter 'llama-server.exe' | Select-Object -First 1
} else {
    Write-Host "已存在 llama-server.exe，跳过下载。"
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
$text = Set-TomlKey $text 'llama_server' $llamaServerRel
if ($Profile -eq 'gpu') {
    $text = Set-TomlKey $text 'transcribe_lib' $transcribeLibRel
    $text = Set-TomlKey $text 'device' 'cuda:0'
    $text = Set-TomlKey $text 'engine' 'transcribe-cpp'
    $text = Set-TomlKey $text 'gguf' 'models/Hy-MT3-1.8B-Q8_0.gguf'
    $text = Set-TomlKey $text 'model' 'hy-mt3-1.8b'
} elseif ($Profile -eq 'gpu-lite') {
    $text = Set-TomlKey $text 'device' 'cuda:0'
    $text = Set-TomlKey $text 'engine' 'sensevoice'
    $text = Set-TomlKey $text 'gguf' 'models/HY-MT1.5-1.8B-Q6_K.gguf'
    $text = Set-TomlKey $text 'model' 'hy-mt1.5-1.8b'
} else {
    $text = Set-TomlKey $text 'device' 'cpu'
    $text = Set-TomlKey $text 'engine' 'sensevoice'
    $text = Set-TomlKey $text 'gguf' 'models/HY-MT1.5-1.8B-Q6_K.gguf'
    $text = Set-TomlKey $text 'model' 'hy-mt1.5-1.8b'
}
[System.IO.File]::WriteAllText($cfgPath, $text, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "config.toml 已更新（方案：$Profile）"

function New-DesktopShortcut([string]$ShortcutPath, [string]$TargetPath, [string]$WorkingDir, [string]$Description) {
    $shell = New-Object -ComObject WScript.Shell
    $sc = $shell.CreateShortcut($ShortcutPath)
    $sc.TargetPath = $TargetPath
    $sc.WorkingDirectory = $WorkingDir
    $sc.Description = $Description
    $sc.Save()
}

$proccap = Join-Path $root 'native\proccap.exe'
if (-not (Test-Path $proccap)) {
    Write-Host "编译 native/proccap.exe ……"
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'native\build.ps1')
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $proccap)) {
        Fail "编译 native/proccap.exe 失败"
    }
}

$shortcutCreated = ''
if (-not $NoShortcut) {
    try {
        $desktop = [Environment]::GetFolderPath('Desktop')
        if ($desktop -and (Test-Path $desktop)) {
            $parentDir = Split-Path -Parent $root
            $outerZh = Join-Path $parentDir '02_启动同传.cmd'
            $outerEn = Join-Path $parentDir '02_start.cmd'
            if (Test-Path $outerZh) {
                $targetStart = $outerZh
                $lnkName = '争渡实时同传.lnk'
                $lnkDesc = '启动争渡实时同传（读屏独立通道朗读与置顶字幕窗）'
            } elseif (Test-Path $outerEn) {
                $targetStart = $outerEn
                $lnkName = 'ZDSR Live Interp.lnk'
                $lnkDesc = 'Start ZDSR Live Interpreter (speech channel + subtitle window)'
            } else {
                $targetStart = Join-Path $root 'start.cmd'
                $lnkName = '争渡实时同传.lnk'
                $lnkDesc = '启动争渡实时同传（读屏独立通道朗读与置顶字幕窗）'
            }
            $lnkPath = Join-Path $desktop $lnkName
            $workDir = Split-Path -Parent $targetStart
            New-DesktopShortcut -ShortcutPath $lnkPath -TargetPath $targetStart -WorkingDir $workDir -Description $lnkDesc
            $shortcutCreated = $lnkPath
            Write-Host "已创建桌面快捷方式：$lnkPath"
        }
    } catch {
        Write-Host ("创建桌面快捷方式失败（不影响使用）：{0}" -f $_.Exception.Message) -ForegroundColor Yellow
    }
}

if ($SkipModels) {
    Write-Host ""
    Write-Host "环境与组件已就绪（已按 -SkipModels 跳过模型下载）。" -ForegroundColor Green
    exit 0
}

Step "6/6 下载模型（需手动确认第三方模型许可）"

$msPick = Select-ModelscopeEndpoint
if ($msPick) {
    $env:MODELSCOPE_ENDPOINT = $msPick.Endpoint
    $env:MODELSCOPE_DOMAIN = ($msPick.Endpoint -replace '^https?://', '')
    Write-Host ("使用 ModelScope 源：{0}" -f $msPick.Name)
} else {
    Write-Host "ModelScope 源测速不可用，按默认地址尝试下载"
}

if ($Profile -eq 'gpu') {
    $hfPick = Select-HfEndpoint '/handy-computer/Qwen3-ASR-1.7B-gguf/resolve/main/Qwen3-ASR-1.7B-Q8_0.gguf'
    if ($hfPick) {
        $env:HF_ENDPOINT = $hfPick.Endpoint
        Write-Host ("使用 Hugging Face 源：{0}" -f $hfPick.Name)
    } else {
        Write-Host "Hugging Face 源测速暂不可用，下载时将依次尝试镜像与官方地址"
    }
}

$modelSet = if ($Profile -eq 'gpu') { 'core' } else { 'legacy' }
& $venvPy (Join-Path $root 'tools\download_models.py') --set $modelSet
$dlCode = $LASTEXITCODE
if ($dlCode -eq 2) {
    Write-Host ""
    Write-Host "你已取消模型下载，软件暂时还不能启动。" -ForegroundColor Yellow
    Write-Host "如需继续，请重新运行 setup.cmd 并在确认模型许可时输入 y 回车。"
    exit 2
}
if ($dlCode -ne 0) {
    Write-Host ""
    Write-Host "模型下载未完成（退出码 $dlCode）。已下载完的模型无需重下。" -ForegroundColor Red
    Write-Host "稍后可重新双击 setup.cmd，或运行：.venv\Scripts\python.exe tools\download_models.py --set $modelSet"
    exit $dlCode
}

Write-Host ""
Write-Host "全部完成。" -ForegroundColor Green
if ($shortcutCreated) {
    Write-Host "启动：双击桌面上的「争渡实时同传」快捷方式，或双击目录里的 start.cmd。"
} else {
    Write-Host "启动：直接双击 start.cmd（默认同时开启读屏朗读与置顶字幕窗）。"
}
Write-Host "仅显示字幕（不连争渡）：.venv\Scripts\python.exe live_interp.py --speak none --gui"
Write-Host "注意：--file 离线文件回放需要 ffmpeg；实时同传不需要。"
