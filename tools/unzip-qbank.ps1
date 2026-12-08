param(
    [Parameter(Mandatory = $true)][string]$ZipPath,
    [Parameter(Mandatory = $true)][string]$DestDir
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
Add-Type -AssemblyName System.IO.Compression.FileSystem

if (-not (Test-Path -LiteralPath $ZipPath)) {
    Write-Host "`n[错误] 找不到压缩包: $ZipPath"
    exit 1
}

$dest = [System.IO.Path]::GetFullPath($DestDir)
if (-not [System.IO.Directory]::Exists($dest)) {
    [System.IO.Directory]::CreateDirectory($dest) | Out-Null
}

$zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
try {
    # 只取文件条目，跳过目录条目
    $entries = @($zip.Entries | Where-Object { $_.FullName -notmatch '/$' -and $_.FullName -ne '' })
    $total = $entries.Count
    if ($total -eq 0) { Write-Host "`n[错误] 压缩包里没有文件"; exit 1 }

    $totalBytes = 0
    foreach ($e in $entries) { $totalBytes += $e.Length }
    $totalMB = [math]::Max(1, [int]($totalBytes / 1MB))

    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $done = 0
    $doneBytes = 0
    $lastPct = -1

    Write-Host ""
    foreach ($e in $entries) {
        $rel = $e.FullName -replace '/', '\'
        $target = [System.IO.Path]::Combine($dest, $rel)
        $dir = [System.IO.Path]::GetDirectoryName($target)
        if (-not [System.IO.Directory]::Exists($dir)) {
            [System.IO.Directory]::CreateDirectory($dir) | Out-Null
        }
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($e, $target, $true)

        $done++
        $doneBytes += $e.Length
        $pct = [int](100 * $done / $total)

        # 每 1% 或每 200 个文件刷新一次，避免刷屏也避免看起来不动
        if ($pct -ne $lastPct -or $done -eq $total) {
            $lastPct = $pct
            $filled = [int](40 * $done / $total)
            if ($filled -gt 40) { $filled = 40 }
            $bar = ('█' * $filled) + ('░' * (40 - $filled))
            $mb = [int]($doneBytes / 1MB)
            $el = $sw.Elapsed
            $rate = if ($sw.Elapsed.TotalSeconds -gt 0) { [int]($done / $sw.Elapsed.TotalSeconds) } else { 0 }
            Write-Host ("`r  解压中 [{0}] {1,3}%  {2}/{3} 文件  {4}/{5} MB  {6} 文件/秒  {7:mm\:ss}" -f `
                $bar, $pct, $done, $total, $mb, $totalMB, $rate, $el) -NoNewline
        }
    }
    Write-Host ""
    Write-Host ("  解压完成: {0} 个文件, {1:N1} MB, 用时 {2:mm\:ss}" -f $total, ($totalBytes / 1MB), $sw.Elapsed)
    exit 0
}
catch {
    Write-Host "`n[错误] 解压失败: $($_.Exception.Message)"
    exit 1
}
finally {
    if ($null -ne $zip) { $zip.Dispose() }
}
