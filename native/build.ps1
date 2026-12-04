# 编译 native/proccap.cs。需要 .NET Framework 4.x 自带的 csc.exe。
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
    $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe"
}
if (-not (Test-Path $csc)) {
    throw "找不到 csc.exe，请安装 .NET Framework 4.x。"
}

& $csc /nologo /optimize /codepage:65001 /platform:x64 /out:"$root\proccap.exe" "$root\proccap.cs"
if ($LASTEXITCODE -ne 0) {
    throw "编译失败，退出码 $LASTEXITCODE"
}

Write-Host "已生成 $root\proccap.exe"
Write-Host "试运行： $root\proccap.exe sessions"
