$target = "AI协作说明"
Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like "*$target*" } |
    ForEach-Object {
        Write-Output ("PID " + $_.ProcessId + " : " + $_.CommandLine.Substring(0, [Math]::Min(120, $_.CommandLine.Length)))
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
