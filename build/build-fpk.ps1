# =============================================================================
#  fnfonts fpk 打包器
#  用法: pwsh -File build\build-fpk.ps1 -Version 0.1.0 -Platform all [-Sign]
#  产物: dist\fnfonts-<ver>-<platform>.fpk (+ .sha256 / .contents.txt)
# =============================================================================
[CmdletBinding()]
param(
    [string]$Version  = "0.1.0",
    [ValidateSet("x86","arm","all")] [string]$Platform = "all",
    [switch]$Sign
)

$ErrorActionPreference = "Stop"
$Root    = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$SrcDir  = Join-Path $Root "src"
$TplDir  = Join-Path $Root "build\fpk-template"
$FpkDir  = Join-Path $Root "fpk\fnfonts"
$DistDir = Join-Path $Root "dist"
$Fnpack  = Join-Path $Root "build\tools\fnpack.exe"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Say([string]$m, [string]$c = "Gray") { Write-Host $m -ForegroundColor $c }
function Fail([string]$m) { Write-Host "[x] $m" -ForegroundColor Red; exit 1 }

function Write-Lf([string]$path, [string]$text) {
    $t = $text -replace "`r`n", "`n" -replace "`r", "`n"
    $t = $t.TrimStart([char]0xFEFF)
    [IO.File]::WriteAllText($path, $t, $Utf8NoBom)
}
function Copy-Lf([string]$from, [string]$to) {
    $dir = Split-Path -Parent $to
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    Write-Lf $to ([IO.File]::ReadAllText($from, [Text.Encoding]::UTF8))
}

if (-not (Test-Path -LiteralPath $Fnpack)) { Fail "缺少 build\tools\fnpack.exe" }
if (-not (Test-Path -LiteralPath $SrcDir))  { Fail "缺少 src 目录" }
if (-not (Test-Path -LiteralPath (Join-Path $SrcDir "README.md"))) { Fail "缺少 src\README.md" }

Say ""
Say "  fnfonts fpk 打包  $Version / $Platform" Cyan
Say "  ------------------------------------------------"

if (Test-Path -LiteralPath $FpkDir) { Remove-Item -Recurse -Force -LiteralPath $FpkDir }
foreach ($d in @("app", "cmd", "config", "wizard")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $FpkDir $d) | Out-Null
}

# --- manifest / config / wizard / 图标 ---
$mf = [IO.File]::ReadAllText((Join-Path $TplDir "manifest"), [Text.Encoding]::UTF8)
$mf = $mf.Replace("__VER__", $Version).Replace("__PLATFORM__", $Platform)
Write-Lf (Join-Path $FpkDir "manifest") $mf

Copy-Lf (Join-Path $TplDir "config\privilege") (Join-Path $FpkDir "config\privilege")
Copy-Lf (Join-Path $TplDir "config\resource")  (Join-Path $FpkDir "config\resource")
Copy-Lf (Join-Path $TplDir "wizard\install")   (Join-Path $FpkDir "wizard\install")
Copy-Lf (Join-Path $TplDir "wizard\config")    (Join-Path $FpkDir "wizard\config")
foreach ($ico in @("ICON.PNG", "ICON_256.PNG")) {
    Copy-Item -LiteralPath (Join-Path $TplDir $ico) -Destination (Join-Path $FpkDir $ico) -Force
}

# --- cmd 生命周期脚本 ---
$cmds = @("main","install_init","install_callback","uninstall_init","uninstall_callback",
          "upgrade_init","upgrade_callback","config_init","config_callback")
foreach ($c in $cmds) {
    $s = Join-Path $TplDir "cmd\$c"
    if (-not (Test-Path -LiteralPath $s)) { Fail "模板缺少 cmd/$c" }
    Copy-Lf $s (Join-Path $FpkDir "cmd\$c")
}

# --- app 载荷 ---
$appRoot = Join-Path $FpkDir "app"
$map = @(
    @{ Src = "bin\fnfonts";        Dst = "bin\fnfonts" },
    @{ Src = "etc\fnfonts.conf";   Dst = "etc\fnfonts.conf" },
    @{ Src = "systemd\fnfonts-action.path";    Dst = "systemd\fnfonts-action.path" },
    @{ Src = "systemd\fnfonts-action.service"; Dst = "systemd\fnfonts-action.service" },
    @{ Src = "ui\config";          Dst = "ui\config" },
    @{ Src = "bin\fnfontd.py";      Dst = "bin\fnfontd.py" },
    @{ Src = "bin\fontconv.py";     Dst = "bin\fontconv.py" },
    @{ Src = "ui\index.html";      Dst = "ui\index.html" },
    @{ Src = "README.md";          Dst = "README.md" }
)
foreach ($m in $map) {
    $from = Join-Path $SrcDir $m.Src
    if (-not (Test-Path -LiteralPath $from)) { Fail "缺少源文件 src\$($m.Src)" }
    Copy-Lf $from (Join-Path $appRoot $m.Dst)
}

# --- 内置 fontTools（纯 Python，双架构通用，运行时由 fontconv.py 加进 sys.path）---
$vendorSrc = Join-Path $SrcDir "vendor"
if (-not (Test-Path -LiteralPath $vendorSrc)) { Fail "缺少 src\vendor（内置 fontTools）" }
$vendorDst = Join-Path $appRoot "vendor"
New-Item -ItemType Directory -Force -Path $vendorDst | Out-Null
Get-ChildItem -LiteralPath $vendorSrc -Force | Copy-Item -Destination $vendorDst -Recurse -Force
Get-ChildItem -LiteralPath $vendorDst -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Get-ChildItem -LiteralPath $vendorDst -Recurse -File -Include "*.pyc","*.pyo" | Remove-Item -Force
Say "  [i] 内置 fontTools: $((Get-ChildItem -LiteralPath $vendorDst -Recurse -File).Count) 个文件"

$uiImg = Join-Path $appRoot "ui\images"
New-Item -ItemType Directory -Force -Path $uiImg | Out-Null
Copy-Item -LiteralPath (Join-Path $TplDir "ICON.PNG")     -Destination (Join-Path $uiImg "icon-64.png")  -Force
Copy-Item -LiteralPath (Join-Path $TplDir "ICON_256.PNG") -Destination (Join-Path $uiImg "icon-256.png") -Force

# --- 打包 ---
Push-Location $Root
try {
    if ($Sign) {
        $st = (& $Fnpack cert status 2>&1 | Out-String)
        if ($st -notmatch "certificate is ready") { Say $st.Trim() DarkGray; Fail "本机没有可用开发者证书，先 fnpack cert import" }
        $out = & $Fnpack build -d $FpkDir 2>&1
    } else {
        $out = & $Fnpack build --nosign -d $FpkDir 2>&1
    }
} finally { Pop-Location }
$out | ForEach-Object { Say "    $_" DarkGray }
if ($LASTEXITCODE -ne 0) { Fail "fnpack build 失败" }
$produced = Join-Path $Root "fnfonts.fpk"
if (-not (Test-Path -LiteralPath $produced)) { Fail "未生成 fnfonts.fpk" }

# --- 落 dist 并校验 ---
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
$final = Join-Path $DistDir ("fnfonts-{0}-{1}.fpk" -f $Version, $Platform)
Copy-Item -LiteralPath $produced -Destination $final -Force
Remove-Item -LiteralPath $produced -Force

$b0 = [IO.File]::ReadAllBytes($final)
if ($b0[0] -ne 0x1F -or $b0[1] -ne 0x8B) { Fail "产物不是 gzip(tar)，fpk 外壳丢失" }
Say "  [ok] fpk 外壳 gzip 魔数正确" Green

$work = Join-Path $env:TEMP ("fnfonts-check-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $work | Out-Null
& tar -xzf $final -C $work
if ($LASTEXITCODE -ne 0) { Fail "fpk 无法解包" }

$pkgManifest = [IO.File]::ReadAllText((Join-Path $work "manifest"), [Text.Encoding]::UTF8)
$declared = (($pkgManifest -split "`n" | Where-Object { $_ -match "^\s*checksum\s*=" } | Select-Object -First 1) -replace ".*=\s*", "").Trim()
$actual = (Get-FileHash -LiteralPath (Join-Path $work "app.tgz") -Algorithm MD5).Hash.ToLower()
if ($declared -ne $actual) { Fail "checksum 不符: manifest=$declared 实际=$actual" }
Say "  [ok] checksum 匹配 app.tgz" Green

$entries = & tar -tzf (Join-Path $work "app.tgz")
$needList = @("bin/fnfonts","etc/fnfonts.conf",
              "systemd/fnfonts-action.path","systemd/fnfonts-action.service",
              "ui/config","ui/index.html","bin/fontconv.py",
              "vendor/fontTools/__init__.py","vendor/fontTools/ttLib/__init__.py",
              "ui/images/icon-64.png","ui/images/icon-256.png","README.md")
foreach ($need in $needList) {
    if (-not ($entries -contains $need)) { Fail "app.tgz 缺少 $need" }
}
Say "  [ok] app.tgz 载荷齐全 ($($entries.Count) 个条目)" Green

foreach ($c in @("main","install_callback","uninstall_callback","upgrade_callback","config_callback")) {
    $b = [IO.File]::ReadAllBytes((Join-Path $work "cmd\$c"))
    if ($b -contains 13) { Fail "cmd/$c 含 CR，会在设备上执行失败" }
}
foreach ($s in @("bin\fnfonts","bin\fnfontd.py","bin\fontconv.py")) {
    $b = [IO.File]::ReadAllBytes((Join-Path $appRoot $s))
    if ($b -contains 13) { Fail "$s 含 CR，设备上会直接失败" }
}
Say "  [ok] 脚本全部 LF，无 CR" Green

$mode_sh = (& tar -tvzf (Join-Path $work "app.tgz") | Select-String "/?bin/fnfonts$").Line
if ($mode_sh -notmatch "^-rwx") {
    Say "  [i] app.tgz 内 bin/fnfonts 无执行位（Windows 打包必然如此），由 install_callback 的 chmod 补齐" DarkGray
    $cbText = [IO.File]::ReadAllText((Join-Path $work "cmd\install_callback"), [Text.Encoding]::UTF8)
    foreach ($need in @("bin/fnfonts","bin/fnfontd.py")) {
        if ($cbText -notmatch [regex]::Escape($need)) { Fail "install_callback 没有对 $need 做 chmod" }
    }
    Say "  [ok] install_callback 覆盖了需要执行位的文件" Green
} else {
    Say "  [ok] app.tgz 内 bin/fnfonts 带执行位" Green
}

# --- 指纹 ---
& tar -xzf (Join-Path $work "app.tgz") -C $work
if ($LASTEXITCODE -ne 0) { Fail "app.tgz 无法解包" }
$appX = $work
$lines = New-Object System.Collections.Generic.List[string]
$lines.Add("# fnfonts $Version / $Platform  fpk 内容指纹")
$lines.Add("# manifest.checksum (app.tgz md5) = $actual")
$lines.Add("# 生成时间 = $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')")
$lines.Add("# 签名 = $(if($Sign){'是'}else{'否 (侧载包)'})")
$lines.Add("")
Get-ChildItem -LiteralPath @((Join-Path $appX "bin"),(Join-Path $appX "etc"),(Join-Path $appX "ui"),(Join-Path $appX "systemd"),(Join-Path $appX "vendor")) -Recurse -File |
    Sort-Object FullName | ForEach-Object {
        $rel = $_.FullName.Substring($appX.Length + 1).Replace("\", "/")
        $lines.Add(("{0}  {1}  {2}" -f (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower(), $rel, $_.Length))
    }
[IO.File]::WriteAllLines("$final.contents.txt", $lines, $Utf8NoBom)

$sha = (Get-FileHash -LiteralPath $final -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText("$final.sha256", ("{0}  fnfonts-{1}-{2}.fpk`n" -f $sha, $Version, $Platform), $Utf8NoBom)

Remove-Item -Recurse -Force -LiteralPath $work

$sizeKB = [math]::Round((Get-Item -LiteralPath $final).Length / 1KB, 1)
Say ""
Say "  产物: $final"
Say "  大小: $sizeKB KB"
Say "  SHA256: $sha"
Say ""