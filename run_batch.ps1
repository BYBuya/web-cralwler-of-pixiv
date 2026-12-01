<#
批量抓取 tags.txt 里的所有任务。

用法:
    .\run_batch.ps1                      # 用 tags.txt，输出到 pixiv_out
    .\run_batch.ps1 -DryRun              # 先看看会抓什么
    .\run_batch.ps1 -Pages 10            # 所有任务统一覆盖成 10 页
    .\run_batch.ps1 -TagFile other.txt -OutDir D:\图片

tags.txt 每行六个字段，用 | 分隔：
    tag | mode | exact(1/0) | min_bookmarks | pages | min_pages(可选)
    min_pages 填 100 表示只要超过 100 页的长篇作品。

中断了直接重跑即可，seen.sqlite3 会跳过已经下过的作品。
#>
param(
    [string]$TagFile = "tags.txt",
    [string]$OutDir = "pixiv_out",
    [string]$Python = "python",
    [int]$Pages = 0,
    [switch]$DryRun
)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$logDir = Join-Path $root "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir ("batch_{0}.log" -f (Get-Date -Format "yyyyMMdd_HHmmss"))

function Write-Line($s) {
    $s | Tee-Object -FilePath $log -Append
}

if (-not (Test-Path $TagFile)) {
    Write-Host "[x] 找不到 $TagFile" -ForegroundColor Red
    exit 1
}

$n = 0
$ok = 0
$fail = 0

foreach ($raw in (Get-Content $TagFile -Encoding UTF8)) {
    $line = $raw.Trim()
    if (-not $line -or $line.StartsWith("#")) { continue }

    $f = $line.Split("|") | ForEach-Object { $_.Trim() }
    $tag = $f[0]
    if (-not $tag) { continue }

    $mode  = if ($f.Count -gt 1 -and $f[1]) { $f[1] } else { "all" }
    $exact = if ($f.Count -gt 2 -and $f[2]) { $f[2] } else { "0" }
    $blt   = if ($f.Count -gt 3 -and $f[3]) { $f[3] } else { "0" }
    $pages = if ($Pages -gt 0) { $Pages } elseif ($f.Count -gt 4 -and $f[4]) { $f[4] } else { "5" }
    $minp  = if ($f.Count -gt 5 -and $f[5]) { $f[5] } else { "0" }

    $argv = @("-t", $tag, "--mode", $mode, "-p", $pages, "-o", $OutDir)
    if ($exact -eq "1") { $argv += "--exact" }
    if ($blt -ne "0")   { $argv += @("--min-bookmarks", $blt) }
    if ($minp -ne "0")  { $argv += @("--min-pages", $minp) }
    if ($DryRun)        { $argv += "--dry-run" }

    $n++
    Write-Line ("")
    Write-Line ("=== [{0}] {1}  mode={2} exact={3} blt={4} pages={5} min_pages={6}  {7}" -f `
        $n, $tag, $mode, $exact, $blt, $pages, $minp, (Get-Date -Format "HH:mm:ss"))

    & $Python "pixiv_dl.py" @argv 2>&1 | Tee-Object -FilePath $log -Append
    if ($LASTEXITCODE -eq 0) { $ok++ } else { $fail++ }

    Start-Sleep -Seconds 2
}

Write-Line ("")
Write-Line ("[=] 全部完成: 任务 {0}，成功 {1}，失败 {2}" -f $n, $ok, $fail)
Write-Line ("[=] 日志: {0}" -f $log)
