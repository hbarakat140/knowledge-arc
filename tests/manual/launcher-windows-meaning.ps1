param([string]$D, [switch]$Browser, [int]$Hold = 0)
# Manual test (10 Dec 2026, A5): search by meaning from the Windows small window.
# Usage: launcher-windows-meaning.ps1 -D <drive folder> [-Browser] [-Hold <s>]
# The drive needs arc\software\windows\llama\ (llama.cpp b12977 win-cpu-x64,
# unpacked flat), both models in arc\software\ai\ under their drive names, and
# a placed arc\software\ai\www (meaning_index.py place). Opens the launcher
# as a double-click does, presses "Start search by meaning" (WinForms buttons
# show to UI Automation as panes with no Invoke pattern, so a BM_CLICK message
# is posted to the button's handle), waits for both engines, queries them
# (the embedding engine must refuse another site's origin), closes the small
# window and checks the library and both engines stopped.
# Without -Browser it sets ARC_NO_BROWSER=1 (the log says what would open).
# With -Browser and -Hold 20, the drive's Firefox writes its tabs to
# <profile>\sessionstore-backups\recovery.jsonlz4 (mozLz40 + LZ4 block): the
# library and http://127.0.0.1:8643/ should both be there.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -Namespace W -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern System.IntPtr SendMessage(System.IntPtr h, int m, System.IntPtr w, System.IntPtr l); [DllImport("user32.dll")] public static extern bool PostMessage(System.IntPtr h, int m, System.IntPtr w, System.IntPtr l);'
function Press($el) { [void][W.U]::PostMessage([System.IntPtr]$el.Current.NativeWindowHandle, 0x00F5, [System.IntPtr]::Zero, [System.IntPtr]::Zero) }
$AE = [System.Windows.Automation.AutomationElement]
$TS = [System.Windows.Automation.TreeScope]
function Find-Window {
    $c = New-Object System.Windows.Automation.PropertyCondition($AE::NameProperty, 'Knowledge Arc')
    return $AE::RootElement.FindFirst($TS::Children, $c)
}
function Find-Button($w, $name) {
    $c = New-Object System.Windows.Automation.PropertyCondition($AE::NameProperty, $name)
    return $w.FindFirst($TS::Descendants, $c)
}
function Listening($p) {
    [bool]([System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | ? { $_.Port -eq $p })
}
$log = Join-Path $env:TEMP 'knowledge-arc.log'
if ($Browser) { Remove-Item Env:ARC_NO_BROWSER -ErrorAction SilentlyContinue } else { $env:ARC_NO_BROWSER = '1' }
$bat = Join-Path $D '1 Open Knowledge Arc (Windows).bat'
$t0 = Get-Date
Start-Process cmd.exe -ArgumentList @('/c', 'start', '""', ('"' + $bat + '"'))
$w = $null
for ($i = 0; $i -lt 60 -and -not $w; $i++) { Start-Sleep -Milliseconds 500; $w = Find-Window }
if (-not $w) { throw 'no small window' }
"small window after {0:N1} s" -f ((Get-Date) - $t0).TotalSeconds
$b = $null
for ($i = 0; $i -lt 120; $i++) {
    $b = Find-Button $w 'Start search by meaning'
    if ($b -and $b.Current.IsEnabled) { break }
    Start-Sleep -Milliseconds 500
}
if (-not $b) { throw 'no search-by-meaning button' }
"button enabled: $($b.Current.IsEnabled) after {0:N1} s" -f ((Get-Date) - $t0).TotalSeconds
$wr = $w.Current.BoundingRectangle
"window size: $($wr.Width) x $($wr.Height)"
$t1 = Get-Date
Press $b
Start-Sleep -Milliseconds 800
"button now: [" + (($w.FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | % { $_.Current.Name + '/' + $_.Current.IsEnabled }) -join '] [') + ']'
$ready = $false
for ($i = 0; $i -lt 240; $i++) {
    if (Find-Button $w 'Open search by meaning') { $ready = $true; break }
    Start-Sleep -Milliseconds 500
}
"ready: $ready after {0:N1} s" -f ((Get-Date) - $t1).TotalSeconds
"8643 listening: $(Listening 8643)  8644 listening: $(Listening 8644)"
Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" | % { 'engine: ' + $_.CommandLine }
"--- log"
Get-Content $log
if ($ready) {
    # The page, the embedding engine from the page's origin and from another, the re-ranker.
    $page = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8643/'
    "page: $($page.StatusCode) $($page.Content.Length) bytes, title: " + ([regex]::Match($page.Content, '<title>(.*?)</title>').Groups[1].Value)
    $body = '{"input":"how do I make water safe to drink","model":"e"}'
    $r = Invoke-WebRequest -UseBasicParsing -Method Post -Uri 'http://127.0.0.1:8644/v1/embeddings' -Body $body -ContentType 'application/json' -Headers @{ Origin = 'http://127.0.0.1:8643' }
    "embedding from the page's origin: $($r.StatusCode), allow-origin: $($r.Headers['Access-Control-Allow-Origin'])"
    try {
        $r2 = Invoke-WebRequest -UseBasicParsing -Method Post -Uri 'http://127.0.0.1:8644/v1/embeddings' -Body $body -ContentType 'application/json' -Headers @{ Origin = 'http://evil.example' }
        "embedding from another site: $($r2.StatusCode), allow-origin: [$($r2.Headers['Access-Control-Allow-Origin'])]"
    } catch { "embedding from another site: refused ($($_.Exception.Message))" }
    $rb = '{"model":"r","query":"how do I make water safe to drink","documents":["Boil water for one minute to kill germs.","Paint the fence on a dry day."]}'
    $t2 = Get-Date
    $rr = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8643/v1/rerank' -Body $rb -ContentType 'application/json'
    "rerank: " + (($rr.results | % { "$($_.index)=$([Math]::Round($_.relevance_score,3))" }) -join ' ') + (" in {0:N1} s" -f ((Get-Date) - $t2).TotalSeconds)
    $info = Invoke-RestMethod 'http://127.0.0.1:8643/index/info.json'
    "index: $($info.passages) passages"
}
if ($Hold) { "holding $Hold s"; Start-Sleep $Hold }
# Close the small window like a person would.
[void][W.U]::PostMessage([System.IntPtr]$w.Current.NativeWindowHandle, 0x0010, [System.IntPtr]::Zero, [System.IntPtr]::Zero)
Start-Sleep 4
"after close: 8642 $(Listening 8642)  8643 $(Listening 8643)  8644 $(Listening 8644)"
"engines left: " + @(Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'").Count + ", kiwix left: " + @(Get-CimInstance Win32_Process -Filter "Name='kiwix-serve.exe'").Count
