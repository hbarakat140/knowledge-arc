# Knowledge Arc for Windows: open the library and show its small window.
# On the drive this file is arc\system\open-knowledge-arc.ps1. It is started,
# hidden, by "1 Open Knowledge Arc (Windows).bat" at the top of the drive (or
# "arc\Share over Wi-Fi (Windows).bat" with -Share). Uses only what comes with
# Windows 10 and 11: Windows PowerShell 5.1 and its window toolkit.
#
# 1. A small window appears at once: "Opening the library...".
# 2. The library program (kiwix-serve, in arc\software\windows\kiwix) starts,
#    hidden, with every collection on the drive. Only this computer can reach
#    it, unless -Share.
# 3. As soon as it answers, it is asked how many collections it opened: one
#    it could not read (a damaged file) is left out without a word, so the
#    small window says so, with the file's name. Then one browser window
#    opens: the drive's own Firefox in a fresh temporary profile, else the
#    computer's own browser.
# 4. Closing the small window stops the library. Nothing is left on the computer.
#
# Search by meaning (core and up, docs/ai-helper.md section 4): on a drive
# that carries it, a third button "Start search by meaning" checks the
# computer (8 GB of memory), starts two hidden llama-server engines from
# arc\software\windows\llama (the re-ranker, which also serves the page in
# arc\software\ai\www, on 127.0.0.1:8643; the embedding engine on
# 127.0.0.1:8644), says "Warming up..." until both answer /health, then opens
# http://127.0.0.1:8643/ in the same browser. Closing the window stops them too.
# They listen on this computer only, even when the library is shared.
#
# Keep this file plain ASCII: Windows PowerShell 5.1 reads a file without a
# byte-order mark in the computer's own code page.
#
# The plain way in "1 Open Knowledge Arc (Windows).bat" (used when PowerShell
# cannot run this script) does the same steps: keep the two in step.
#
# The plain way has no search by meaning: it needs this small window.
#
# Test hook (never needed by a reader): ARC_NO_BROWSER=1 opens no browser and
# writes what it would open to the log.

param([switch]$Share)
$ErrorActionPreference = 'Stop'
$Port = 8642
# One library at a time. Taken first thing: it is also the sign of life that
# "1 Open Knowledge Arc (Windows).bat" waits for before it closes.
$created = $false
$mutex = New-Object System.Threading.Mutex($true, "Local\KnowledgeArcLibrary$Port", [ref]$created)
$Title = 'Knowledge Arc'
$Fallback = 'Open "2 If nothing opens" at the top of the drive instead.'
$Log = Join-Path $env:TEMP 'knowledge-arc.log'                # this window's notes

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName Microsoft.VisualBasic
[System.Windows.Forms.Application]::EnableVisualStyles()

function Write-Log($text) {
    try { Add-Content -LiteralPath $Log -Value ((Get-Date -Format 's') + '  ' + $text) } catch {}
}

function New-ArcWindow($height) {
    # The look shared by the small window and the message window.
    $f = New-Object System.Windows.Forms.Form
    $f.Text = $Title
    $f.StartPosition = 'CenterScreen'
    $f.FormBorderStyle = 'FixedDialog'
    $f.MaximizeBox = $false
    $f.ClientSize = New-Object System.Drawing.Size(460, $height)
    $f.Font = New-Object System.Drawing.Font('Segoe UI', 10)
    $f.BackColor = [System.Drawing.Color]::White
    return $f
}

function New-Label($f, $top, $height, $text) {
    $l = New-Object System.Windows.Forms.Label
    $l.Location = New-Object System.Drawing.Point(20, $top)
    $l.Size = New-Object System.Drawing.Size(420, $height)
    $l.Text = $text
    $f.Controls.Add($l)
    return $l
}

function Show-Problem($text) {
    # Logged, then shown in a plain window with an OK button. (Started hidden,
    # this script cannot use Windows' standard message box: it stays invisible.)
    Write-Log "PROBLEM: $text"
    $f = New-ArcWindow 210
    $f.TopMost = $true
    [void](New-Label $f 18 130 $text)
    $ok = New-Object System.Windows.Forms.Button
    $ok.Location = New-Object System.Drawing.Point(340, 160)
    $ok.Size = New-Object System.Drawing.Size(100, 34)
    $ok.Text = 'OK'
    $ok.Add_Click({ $f.Close() })
    $f.Controls.Add($ok)
    $f.AcceptButton = $ok
    [void]$f.ShowDialog()
}

# Started hidden: any error must be shown, never lost.
trap {
    try { Show-Problem "The library could not open: $_`r`n`r`n$Fallback" } catch {}
    exit 1
}

$Local = "http://127.0.0.1:$Port/"
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)    # arc\system -> top of the drive
$Kiwix = Join-Path $Root 'arc\software\windows\kiwix\kiwix-serve.exe'
$ServerLog = Join-Path $env:TEMP 'knowledge-arc-server.log'   # the library program's own messages
$script:Server = $null
$script:FfProfile = $null
$script:Firefox = $null
$script:FirefoxLooked = $false
$script:Unpacking = $null
$script:Zims = @()               # the collections given to the library

# Search by meaning: two engines, each on its own port, this computer only.
$RerankPort = 8643               # the re-ranker; it also serves the page and its index
$EmbedPort = 8644                # turns the question into numbers
$MeaningUrl = "http://127.0.0.1:$RerankPort/"   # exactly this: the embedding engine answers only this page
$Llama = Join-Path $Root 'arc\software\windows\llama\llama-server.exe'
$AiDir = Join-Path $Root 'arc\software\ai'
$RerankLog = Join-Path $env:TEMP 'knowledge-arc-reranker.log'
$EmbedLog = Join-Path $env:TEMP 'knowledge-arc-embedding.log'
$script:Engines = @()
$script:MeaningReady = $false

# ---- one library at a time ----------------------------------------------

if (-not $created) {
    # Already open from this computer: bring its small window to the front.
    try { [Microsoft.VisualBasic.Interaction]::AppActivate($Title) } catch {}
    if ($Share) {
        Show-Problem 'The library is already open on this computer, but not shared over Wi-Fi. Click "Close the library" in its small window, then double-click "Share over Wi-Fi" again.'
    }
    exit 0
}

function Test-Listening($on = $Port) {
    # Something listens on this port (the library's, unless given). Instant:
    # no connection is made (a connection to a closed port takes about a
    # second to fail on Windows).
    $ln = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    return [bool]($ln | Where-Object { $_.Port -eq $on } | Select-Object -First 1)
}

function Get-Feed($query, $ms) {
    # The library's list of the collections it opened (its OPDS feed) as text,
    # or $null when nothing answers within $ms milliseconds.
    try {
        $req = [System.Net.HttpWebRequest]::Create($Local + 'catalog/v2/entries?' + $query)
        $req.Timeout = $ms
        $req.ReadWriteTimeout = $ms
        $req.Proxy = $null
        $resp = $req.GetResponse()
        try {
            return (New-Object System.IO.StreamReader($resp.GetResponseStream(), [System.Text.Encoding]::UTF8)).ReadToEnd()
        } finally { $resp.Close() }
    } catch { return $null }
}

function Test-Library {
    # True when the library answers on this computer.
    return (Test-Listening) -and ($null -ne (Get-Feed 'count=1' 700))
}

# ---- the browser ----------------------------------------------------------

function Get-FirefoxPlace {
    # Where the drive's own Firefox is, or will be once unpacked: @(exe, setup)
    # (setup is $null when there is nothing to unpack), or $null if none. A
    # drive built on a Mac or Linux carries Mozilla's installer still packed:
    # it is unpacked (nothing is installed) into this computer's temporary
    # folder, once. The installer's /ExtractDir takes no spaces (quoted, it
    # opens its install window instead), so the folder's short name is used;
    # if that still has a space, the computer's own browser is used.
    $ff = Join-Path $Root 'arc\software\windows\firefox\firefox.exe'
    if (Test-Path -LiteralPath $ff) { return ,@($ff, $null) }
    $setup = Get-ChildItem -LiteralPath (Join-Path $Root 'arc\software\windows') -Filter 'firefox-setup-*.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $setup) { return $null }
    try {
        $short = (New-Object -ComObject Scripting.FileSystemObject).GetFolder($env:TEMP).ShortPath
    } catch { return $null }
    $dir = Join-Path $short ('knowledge-arc-' + $setup.BaseName)
    if ($dir.Contains(' ')) { return $null }
    $exe = Join-Path $dir 'core\firefox.exe'
    if (Test-Path -LiteralPath $exe) { return ,@($exe, $null) }
    return ,@($exe, $setup.FullName)
}

function Start-FirefoxUnpack {
    # Unpack the drive's Firefox while the library starts (about 20 s the
    # first time), so the browser can open as soon as the library answers.
    $place = Get-FirefoxPlace
    if (-not $place -or -not $place[1]) { return }
    $dir = Split-Path -Parent (Split-Path -Parent $place[0])
    try {
        $script:Unpacking = Start-Process -FilePath $place[1] -ArgumentList "/ExtractDir=$dir" -WindowStyle Hidden -PassThru
    } catch { Write-Log "The drive's Firefox could not be unpacked: $_" }
}

function Find-Firefox {
    # The drive's own Firefox, ready to start, or $null.
    if ($script:Unpacking) {
        # A stalled installer must not freeze the small window: after two
        # minutes, the computer's own browser is used instead.
        if (-not $script:Unpacking.WaitForExit(120000)) { Write-Log "The drive's Firefox is still unpacking: using the computer's browser." }
        $script:Unpacking = $null
    }
    $place = Get-FirefoxPlace
    if ($place -and -not $place[1]) { return $place[0] }
    return $null
}

function Get-ArcFirefox {
    # The Firefox this window started (found by its profile), if it still runs.
    if (-not $script:FfProfile) { return $null }
    Get-CimInstance Win32_Process -Filter "Name = 'firefox.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($script:FfProfile) } | Select-Object -First 1
}

function Remove-FirefoxProfile {
    # The session's temporary profile, once its Firefox has closed.
    if ($script:FfProfile -and -not (Get-ArcFirefox)) {
        Remove-Item -LiteralPath $script:FfProfile -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Remove-OldProfiles {
    # Profiles left by earlier sessions (the small window was closed before
    # Firefox), once no Firefox uses them any more.
    $old = @(Get-ChildItem -LiteralPath $env:TEMP -Directory -Filter 'knowledge-arc-firefox-*' -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^knowledge-arc-firefox-[0-9a-f]{12}$' })
    if ($old.Count -eq 0) { return }
    $inUse = @(Get-CimInstance Win32_Process -Filter "Name = 'firefox.exe'" -ErrorAction SilentlyContinue | ForEach-Object { $_.CommandLine })
    foreach ($d in $old) {
        if (-not ($inUse | Where-Object { $_ -and $_.Contains($d.Name) })) {
            Remove-Item -LiteralPath $d.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

function Open-Browser($url = $Local) {
    if ($env:ARC_NO_BROWSER -eq '1') {
        $ff = Find-Firefox
        Write-Log ("TEST: would open " + $(if ($ff) { "$ff" } else { 'the computer''s browser' }) + " at $url")
        return
    }
    if (-not $script:FirefoxLooked) { $script:Firefox = Find-Firefox; $script:FirefoxLooked = $true }
    if ($script:Firefox) {
        $p = Get-ArcFirefox
        if ($p) {
            # Already open. The library: bring it to the front. Another page
            # (search by meaning): a new tab in it; called again with the same
            # profile and without -no-remote, Firefox hands the address to the
            # running one (checked with Firefox ESR 153.7, 10 Dec 2026).
            if ($url -eq $Local) {
                try { [Microsoft.VisualBasic.Interaction]::AppActivate([int]$p.ProcessId) } catch {}
                return
            }
            try {
                Start-Process -FilePath $script:Firefox -ArgumentList @('-profile', ('"' + $script:FfProfile + '"'), $url)
                return
            } catch { Write-Log "The drive's Firefox did not take $url : $_" }
        }
        if (-not $script:FfProfile) {
            # One fresh profile for this session: nothing is written to the drive.
            $script:FfProfile = Join-Path $env:TEMP ('knowledge-arc-firefox-' + [guid]::NewGuid().ToString('N').Substring(0, 12))
            New-Item -ItemType Directory -Path $script:FfProfile -Force | Out-Null
            $userjs = Join-Path $Root 'arc\software\firefox-user.js'
            if (Test-Path -LiteralPath $userjs) { Copy-Item -LiteralPath $userjs -Destination (Join-Path $script:FfProfile 'user.js') }
        }
        try {
            Start-Process -FilePath $script:Firefox -ArgumentList @('-no-remote', '-profile', ('"' + $script:FfProfile + '"'), $url)
            return
        } catch { Write-Log "The drive's Firefox did not start: $_" }
    }
    Start-Process $url   # the computer's own browser
}

# ---- the library ----------------------------------------------------------

function Get-Collections {
    # Every library package on the drive, as paths relative to the top (the
    # drive letter can change).
    $list = @()
    foreach ($d in @('arc\site', 'arc\collections')) {
        $full = Join-Path $Root $d
        if (Test-Path -LiteralPath $full) {
            $list += Get-ChildItem -LiteralPath $full -Filter '*.zim' | ForEach-Object { "$d\$($_.Name)" }
        }
    }
    return $list
}

function Stop-Leftover {
    # A library from this drive still running without its window (the window
    # was killed): stop it, so this one starts clean.
    Get-Process -Name 'kiwix-serve' -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and ($_.Path -ieq $Kiwix) } |
        ForEach-Object { try { $_.Kill(); $_.WaitForExit(5000) | Out-Null } catch {} }
    Stop-LeftoverEngines
}

function Stop-LeftoverEngines {
    # The same for the engines of search by meaning (about 3 GB of memory).
    Get-Process -Name 'llama-server' -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and ($_.Path -ieq $Llama) } |
        ForEach-Object { try { $_.Kill(); $_.WaitForExit(5000) | Out-Null } catch {} }
}

function Start-Library {
    if (-not (Test-Path -LiteralPath $Kiwix)) {
        return "The library program is missing from this drive ($Kiwix). $Fallback Or use another copy of the drive."
    }
    $zims = @(Get-Collections)
    $script:Zims = $zims
    if ($zims.Count -eq 0) {
        return "No library packages were found on this drive. Open ""2 If nothing opens"" at the top of the drive for the guides that are here."
    }
    Stop-Leftover
    if (Test-Library) {
        return "Another program on this computer is already using the library's address ($Local). Close it, or restart the computer, and try again."
    }
    $address = if ($Share) { 'all' } else { '127.0.0.1' }
    # -b  links to the internet show a clear "not available" page
    # -k  a damaged package is skipped instead of stopping everything
    $kargs = @('-i', $address, '-p', "$Port", '-b', '-k')
    $homePage = 'arc\system\library-home.html'
    if (Test-Path -LiteralPath (Join-Path $Root $homePage)) { $kargs += @('-c', ('"' + $homePage + '"')) }
    $kargs += ($zims | ForEach-Object { '"' + $_ + '"' })
    Write-Log ("Starting the library: " + $zims.Count + " collections" + $(if ($Share) { ', shared over Wi-Fi' } else { '' }))
    try {
        $script:Server = Start-Process -FilePath $Kiwix -ArgumentList $kargs -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $ServerLog -RedirectStandardError ($ServerLog + '.err')
    } catch {
        return "Windows did not let the library program start ($_). $Fallback"
    }
    return $null
}

function Get-Opened {
    # What the library opened: @{ Count; Missing = names of the collections it
    # left out (a damaged file is skipped silently, -k) }, or $null if its list
    # cannot be read. The library home page makes the same check in the
    # browser (LIBRARY_SCRIPT in scripts/frontdoor.py): keep the two in step.
    try { $feed = [xml](Get-Feed 'count=100000' 3000) } catch { return $null }
    if (-not $feed) { return $null }
    # No total, or a list cut short (fewer entries than its total): not trusted.
    $total = $feed.feed.totalResults
    if ($total -notmatch '^\d+$' -or [int]$total -ne @($feed.GetElementsByTagName('entry')).Count) { return $null }
    $served = @{}
    foreach ($l in $feed.GetElementsByTagName('link')) {
        if ($l.GetAttribute('href') -match '^/content/([^/?#]+)$') { $served[[uri]::UnescapeDataString($Matches[1])] = $true }
    }
    return @{
        Count   = [int]$total
        Missing = @($script:Zims | ForEach-Object { [System.IO.Path]::GetFileNameWithoutExtension($_) } | Where-Object { -not $served.ContainsKey($_) })
    }
}

function Stop-Library {
    if ($script:Server -and -not $script:Server.HasExited) {
        try { $script:Server.Kill(); $script:Server.WaitForExit(5000) | Out-Null } catch {}
    }
}

# ---- search by meaning ----------------------------------------------------

function Get-Helper {
    # The engine and both models, and the page placed for this drive's guides:
    # @{ Rerank; Embed } (full paths of the models), or $null when this drive
    # has no search by meaning (a pocket drive, or one built without it).
    if (-not (Test-Path -LiteralPath $Llama)) { return $null }
    if (-not (Test-Path -LiteralPath (Join-Path $AiDir 'www\index.html'))) { return $null }
    $r = Get-ChildItem -LiteralPath $AiDir -Filter 'reranking-model_*.gguf' -ErrorAction SilentlyContinue | Select-Object -First 1
    $e = Get-ChildItem -LiteralPath $AiDir -Filter 'embedding-model_*.gguf' -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $r -or -not $e) { return $null }
    return @{ Rerank = $r.FullName; Embed = $e.FullName }
}

function Get-MemoryBytes {
    # The memory this computer has: the larger of what is installed and what
    # Windows can use (an "8 GB" computer shows Windows a little less, some
    # kept for graphics). 0 when Windows will not say.
    $n = 0
    try { $n = [double](Get-CimInstance Win32_PhysicalMemory -ErrorAction Stop | Measure-Object Capacity -Sum).Sum } catch {}
    try { $n = [Math]::Max($n, [double](Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).TotalPhysicalMemory) } catch {}
    return $n
}

function Test-Health($on) {
    # The engine on this port has loaded its model: /health answers 200 (503
    # while it is still loading).
    if (-not (Test-Listening $on)) { return $false }
    try {
        $req = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:$on/health")
        $req.Timeout = 700
        $req.ReadWriteTimeout = 700
        $req.Proxy = $null
        $resp = $req.GetResponse()
        try { return ([int]$resp.StatusCode -eq 200) } finally { $resp.Close() }
    } catch { return $false }
}

function Start-Meaning {
    # Start both engines, hidden. Returns $null, or why they cannot start.
    $h = Get-Helper
    if (-not $h) { return 'Search by meaning is not on this drive. Everything else works: use Search.' }
    $mem = Get-MemoryBytes
    # 7.5 billion bytes: every "8 GB" computer passes (8 GB is 8.6 billion).
    if ($mem -gt 0 -and $mem -lt 7.5e9) {
        return ('This computer is too small for search by meaning: it has ' + [Math]::Round($mem / 1GB, 1) +
            ' GB of memory, and it needs 8 GB. Everything else works: use Search.')
    }
    Stop-LeftoverEngines
    foreach ($p in @($RerankPort, $EmbedPort)) {
        if (Test-Listening $p) {
            return "Another program on this computer is already using an address search by meaning needs (127.0.0.1:$p). Close it, or restart the computer, and try again. Everything else works: use Search."
        }
    }
    # Four threads at most (measured: about 18 s for a question); fewer on a
    # smaller processor. -ngl 0: the processor only, as the gate was measured.
    $threads = [Math]::Max(1, [Math]::Min(4, [Environment]::ProcessorCount))
    $both = @('-np', '1', '-t', "$threads", '--cache-ram', '0', '-ngl', '0', '--host', '127.0.0.1')
    # The re-ranker serves the page (--path). Not --no-ui: it turns --path off.
    $rargs = @('-m', ('"' + $h.Rerank + '"'), '--reranking', '-c', '8192', '-b', '8192', '-ub', '8192') + $both +
        @('--path', ('"' + (Join-Path $AiDir 'www') + '"'), '--port', "$RerankPort", '--cors-origins', 'localhost')
    # The embedding engine answers only the page (--cors-origins) and serves no page of its own (--no-ui).
    $eargs = @('-m', ('"' + $h.Embed + '"'), '--embedding', '-c', '2048') + $both +
        @('--no-ui', '--port', "$EmbedPort", '--cors-origins', $MeaningUrl.TrimEnd('/'))
    Write-Log "Starting search by meaning ($threads threads, memory $mem bytes)"
    try {
        $script:Engines = @(
            (Start-Process -FilePath $Llama -ArgumentList $rargs -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
                -RedirectStandardOutput $RerankLog -RedirectStandardError ($RerankLog + '.err')),
            (Start-Process -FilePath $Llama -ArgumentList $eargs -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
                -RedirectStandardOutput $EmbedLog -RedirectStandardError ($EmbedLog + '.err')))
    } catch {
        Stop-Meaning
        return "Windows did not let search by meaning start ($_). Everything else works: use Search."
    }
    return $null
}

function Test-EnginesRunning {
    return ($script:Engines.Count -eq 2) -and -not ($script:Engines | Where-Object { $_.HasExited })
}

function Stop-Meaning {
    foreach ($e in $script:Engines) {
        if ($e -and -not $e.HasExited) {
            try { $e.Kill(); $e.WaitForExit(5000) | Out-Null } catch {}
        }
    }
    $script:Engines = @()
    $script:MeaningReady = $false
}

function Get-ShareAddresses {
    [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
        Where-Object { $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback' } |
        ForEach-Object { $_.GetIPProperties().UnicastAddresses } |
        Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' -and -not $_.Address.ToString().StartsWith('169.254.') } |
        ForEach-Object { "http://$($_.Address):$Port/" }
}

# ---- the small window -----------------------------------------------------

$form = New-ArcWindow 230
$heading = New-Label $form 18 30 'Opening the library...'
$heading.Font = New-Object System.Drawing.Font('Segoe UI', 13, [System.Drawing.FontStyle]::Bold)
$body = New-Label $form 54 110 'This can take a minute on a big drive. Your web browser will open by itself.'

$again = New-Object System.Windows.Forms.Button
$again.Location = New-Object System.Drawing.Point(20, 178)
$again.Size = New-Object System.Drawing.Size(200, 36)
$again.Text = 'Open the library again'
$again.Enabled = $false
$again.Add_Click({ Open-Browser })
$form.Controls.Add($again)

$close = New-Object System.Windows.Forms.Button
$close.Location = New-Object System.Drawing.Point(240, 178)
$close.Size = New-Object System.Drawing.Size(200, 36)
$close.Text = 'Close the library'
$close.Add_Click({ $form.Close() })
$form.Controls.Add($close)

# Search by meaning: a third button, only on a drive that carries it.
$script:HasMeaning = [bool](Get-Helper)
$meaning = New-Object System.Windows.Forms.Button
$meaning.Location = New-Object System.Drawing.Point(20, 224)
$meaning.Size = New-Object System.Drawing.Size(420, 36)
$meaning.Text = 'Start search by meaning'
$meaning.Enabled = $false
if ($script:HasMeaning) {
    $form.ClientSize = New-Object System.Drawing.Size($form.ClientSize.Width, ($form.ClientSize.Height + 46))
    $form.Controls.Add($meaning)
}

$mtimer = New-Object System.Windows.Forms.Timer
$mtimer.Interval = 500
$script:MeaningStarted = $null
$script:MeaningSlowSaid = $false
$mtimer.Add_Tick({
    # Until both engines answer; then the page opens and the timer stops.
    if (-not (Test-EnginesRunning)) {
        $mtimer.Stop()
        Stop-Meaning
        $meaning.Text = 'Start search by meaning'
        $meaning.Enabled = $true
        Show-Problem "Search by meaning did not start. Everything else works: use Search.`r`n`r`nDetails for a helper: $RerankLog and $EmbedLog (and their .err files)"
        return
    }
    if ((Test-Health $RerankPort) -and (Test-Health $EmbedPort)) {
        # The drive's Firefox ignores an address handed to it in its first
        # seconds (measured: lost at 1 s and once at 3 s, 10 Dec 2026): give
        # it 10 s from its start before the page goes to it as a new tab.
        $ff = Get-ArcFirefox
        if ($ff -and $ff.CreationDate -and ((Get-Date) - $ff.CreationDate).TotalSeconds -lt 10) { return }
        $mtimer.Stop()
        $script:MeaningReady = $true
        Write-Log ('Search by meaning answers, after ' + [int]((Get-Date) - $script:MeaningStarted).TotalSeconds + ' s.')
        $meaning.Text = 'Open search by meaning'
        $meaning.Enabled = $true
        $form.Refresh()
        Open-Browser $MeaningUrl
        return
    }
    if (-not $script:MeaningSlowSaid -and ((Get-Date) - $script:MeaningStarted).TotalSeconds -ge 60) {
        $script:MeaningSlowSaid = $true
        $meaning.Text = 'Still warming up: a slow drive can take a few minutes...'
    }
})

$meaning.Add_Click({
    if ($script:MeaningReady -and (Test-EnginesRunning)) { Open-Browser $MeaningUrl; return }
    Stop-Meaning   # stopped by itself since: start afresh
    $why = Start-Meaning
    if ($why) { Show-Problem $why; return }
    $meaning.Enabled = $false
    $meaning.Text = 'Warming up search by meaning...'
    $script:MeaningStarted = Get-Date
    $script:MeaningSlowSaid = $false
    $mtimer.Start()
})

$script:Started = $null
$script:SlowSaid = $false
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 500
$timer.Add_Tick({
    # Until the library answers; then the timer stops.
    if ($script:Server -and $script:Server.HasExited) {
        $timer.Stop()
        $heading.Text = 'The library did not start.'
        $body.Text = "Open ""2 If nothing opens"" at the top of the drive: it has the guides and other ways to read the collections. Details for a helper: $Log and $ServerLog"
        Write-Log 'The library stopped by itself.'
        return
    }
    if (Test-Library) {
        $timer.Stop()
        $heading.Text = 'The library is open in your browser.'
        $text = 'Keep this window open while you read. You can make it small. Close it when you have finished: that stops the library.'
        if ($Share) {
            $text = "Shared over Wi-Fi. On a phone or another computer on the same Wi-Fi, open the web browser and type:`r`n" + ((Get-ShareAddresses) -join "`r`n") + "`r`nKeep this window open."
        } else {
            $text += "`r`n`r`nThe browser did not open? Type 127.0.0.1:$Port in its address bar."
        }
        Write-Log 'The library answers.'
        # Did it open every collection it was given? Checked before the
        # browser opens: finding the drive's Firefox can take a while.
        $started = $script:Zims.Count
        $opened = Get-Opened
        if (-not $opened) {
            Write-Log 'Could not read the library''s list of collections to count them.'
        } elseif ($opened.Count -lt $started) {
            $names = $opened.Missing
            Write-Log ("NOT OPENED: $($opened.Count) of $started collections opened. Left out: " + ($names -join ', '))
            $shown = ''
            if ($names.Count) {
                $shown = ' (' + (($names | Select-Object -First 3) -join ', ') + $(if ($names.Count -gt 3) { " and $($names.Count - 3) more" } else { '' }) + ')'
            }
            $text += "`r`n`r`nNote: $($opened.Count) of $started collections opened. The others could not be read " +
                "and were left out$shown. Everything else works. " +
                'The drive may be damaged: check it with arc > system > verify.bat, and see MAINTENANCE.txt there.'
            # Grow the window to fit the note (long names, or Wi-Fi addresses too).
            $need = [System.Windows.Forms.TextRenderer]::MeasureText($text, $body.Font,
                (New-Object System.Drawing.Size($body.Width, 0)), [System.Windows.Forms.TextFormatFlags]::WordBreak).Height + 10
            $grow = [Math]::Max(0, $need - $body.Height)
            $form.ClientSize = New-Object System.Drawing.Size($form.ClientSize.Width, ($form.ClientSize.Height + $grow))
            $body.Height += $grow
            $again.Top += $grow
            $close.Top += $grow
            $meaning.Top += $grow
        } else {
            Write-Log "All $started collections opened."
        }
        $body.Text = $text
        $again.Enabled = $true
        $meaning.Enabled = $true
        $form.Refresh()   # the first time, the drive's Firefox may still be unpacking
        Open-Browser
        return
    }
    if (-not $script:SlowSaid -and ((Get-Date) - $script:Started).TotalSeconds -ge 60) {
        $script:SlowSaid = $true
        $body.Text = 'Still opening. A big or slow drive can take a few minutes. If nothing happens, close this window and open "2 If nothing opens" at the top of the drive.'
    }
})

$form.Add_Shown({
    $form.Activate()
    $why = Start-Library
    if ($why) {
        $heading.Text = 'The library could not start.'
        $body.Text = $why
        Write-Log "PROBLEM: $why"
        return
    }
    Start-FirefoxUnpack
    $script:Started = Get-Date
    $timer.Start()
    Remove-OldProfiles
})
$form.Add_FormClosed({ $timer.Stop(); $mtimer.Stop(); Remove-FirefoxProfile; Write-Log 'Closed.' })

try {
    Remove-Item -LiteralPath $Log, $ServerLog, ($ServerLog + '.err'), $RerankLog, ($RerankLog + '.err'),
        $EmbedLog, ($EmbedLog + '.err') -ErrorAction SilentlyContinue
    Write-Log "Knowledge Arc on $Root"
    [void]$form.ShowDialog()
} catch {
    Show-Problem "Something went wrong while opening the library: $_`r`n`r`n$Fallback"
} finally {
    Stop-Meaning
    Stop-Library
    $mutex.ReleaseMutex()
}
