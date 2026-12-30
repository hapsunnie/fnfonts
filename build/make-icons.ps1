<#
  make-icons.ps1 · 把应用图标做成四角透明的圆角图形
  用法: pwsh -NoProfile -File build/make-icons.ps1 [-RadiusRatio 0.22]
  输入: build/art/icon-master.png（原始方图）
  输出: build/fpk-template/ICON_256.PNG、ICON.PNG、src/ui/images/icon-256.png、icon-64.png
  说明: 只在 Windows 上跑（依赖 System.Drawing），不参与 fpk 打包。
#>
param([double]$RadiusRatio = 0.22)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$root = Split-Path -Parent $PSScriptRoot
$master = Join-Path $root 'build\art\icon-master.png'
if (-not (Test-Path -LiteralPath $master)) { throw "缺少母图 $master" }

function Round-Corners([System.Drawing.Image]$src, [double]$ratio) {
    $w = $src.Width; $h = $src.Height; $r = [int]([Math]::Min($w, $h) * $ratio)
    $bmp = New-Object System.Drawing.Bitmap($w, $h, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try {
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $g.Clear([System.Drawing.Color]::Transparent)
        $path = New-Object System.Drawing.Drawing2D.GraphicsPath
        $d = $r * 2
        $path.AddArc(0, 0, $d, $d, 180, 90)
        $path.AddArc($w - $d, 0, $d, $d, 270, 90)
        $path.AddArc($w - $d, $h - $d, $d, $d, 0, 90)
        $path.AddArc(0, $h - $d, $d, $d, 90, 90)
        $path.CloseFigure()
        $g.SetClip($path)
        $g.DrawImage($src, 0, 0, $w, $h)
        $g.ResetClip()
        $path.Dispose()
    } finally { $g.Dispose() }
    return $bmp
}

function Save-Resized([System.Drawing.Image]$src, [int]$size, [string]$dest) {
    $bmp = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try {
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $g.Clear([System.Drawing.Color]::Transparent)
        $g.DrawImage($src, 0, 0, $size, $size)
    } finally { $g.Dispose() }
    $dir = Split-Path -Parent $dest
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $bmp.Save($dest, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
}

$src = [System.Drawing.Image]::FromFile($master)
try {
    $big = Round-Corners $src $RadiusRatio
    Save-Resized $big 256 (Join-Path $root 'build\fpk-template\ICON_256.PNG')
    Save-Resized $big 256 (Join-Path $root 'src\ui\images\icon-256.png')
    Save-Resized $big 64  (Join-Path $root 'build\fpk-template\ICON.PNG')
    Save-Resized $big 64  (Join-Path $root 'src\ui\images\icon-64.png')
    $big.Dispose()
} finally { $src.Dispose() }

foreach ($p in @('build\fpk-template\ICON.PNG','build\fpk-template\ICON_256.PNG','src\ui\images\icon-64.png','src\ui\images\icon-256.png')) {
    $full = Join-Path $root $p
    $img = [System.Drawing.Bitmap]::FromFile($full)
    try {
        $c1 = $img.GetPixel(0, 0); $c2 = $img.GetPixel($img.Width - 1, 0)
        $mid = $img.GetPixel([int]($img.Width / 2), [int]($img.Height / 2))
        "{0,-32} {1}x{2} 角alpha={3}/{4} 中心alpha={5}" -f $p, $img.Width, $img.Height, $c1.A, $c2.A, $mid.A
    } finally { $img.Dispose() }
}