<#
.SYNOPSIS
    Downloads the newest AuctionForever.exe built by GitHub Actions and puts it
    in this folder, replacing the old one.

.DESCRIPTION
    Put this file (and Update-AuctionForever.bat) in the same folder as
    AuctionForever.exe and double-click the .bat file.

    - Only AuctionForever.exe is replaced. config.json, data\ and every other
      file in the folder are left untouched.
    - The previous exe is kept as AuctionForever.exe.old.
    - If the app is running, you are asked whether to close it; it is started
      again after the update.
    - The repository is private, so a GitHub token is needed. The first run
      asks for it and stores it encrypted (Windows DPAPI) in
      updater-token.dat. Only your Windows user on this PC can decrypt it.

.PARAMETER Branch
    Only use builds from this branch. The default is "main", the released
    version. Pass "" for the newest build from any branch.

.PARAMETER Force
    Download and install even if the newest build is already installed.

.PARAMETER ResetToken
    Forget the stored token and ask for a new one.
#>
param(
    [string]$Branch = "main",
    [switch]$Force,
    [switch]$ResetToken
)

$ErrorActionPreference = "Stop"

$Repo         = "jlnunezfv/auction-forever"
$ArtifactName = "AuctionForever-windows"
$ExeName      = "AuctionForever.exe"

$Here      = $PSScriptRoot
$ExePath   = Join-Path $Here $ExeName
$OldPath   = "$ExePath.old"
$TokenFile = Join-Path $Here "updater-token.dat"
$StateFile = Join-Path $Here "updater-state.json"

$StallSeconds     = 60   # give up on a download that sends nothing for this long
$DownloadAttempts = 3

# Windows PowerShell 5.1 does not enable TLS 1.2 by default.
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.Net.Http

function Write-Step($text) { Write-Host "==> $text" -ForegroundColor Cyan }

# ---------------------------------------------------------------- token ---

function Read-StoredToken {
    if (-not (Test-Path $TokenFile)) { return $null }
    try {
        $secure = (Get-Content $TokenFile -Raw).Trim() | ConvertTo-SecureString
        return [Net.NetworkCredential]::new("", $secure).Password
    } catch {
        Write-Host "The stored token could not be read; it will be asked again." -ForegroundColor Yellow
        Remove-Item $TokenFile -Force
        return $null
    }
}

function Request-NewToken {
    Write-Host ""
    Write-Host "A GitHub token is needed to download builds from the private repository."
    Write-Host "See updater\README.md for how to create one (read-only, this repository only)."
    Write-Host "The text you paste is hidden. Right-click pastes in this window."
    $secure = Read-Host "Paste your GitHub token and press Enter" -AsSecureString
    $plain = [Net.NetworkCredential]::new("", $secure).Password.Trim()
    if (-not $plain) { throw "No token entered." }
    $secure = ConvertTo-SecureString $plain -AsPlainText -Force
    $secure | ConvertFrom-SecureString | Set-Content $TokenFile
    return $plain
}

# ----------------------------------------------------------------- http ---

function New-HttpClient([string]$token) {
    $handler = [System.Net.Http.HttpClientHandler]::new()
    # Artifact downloads redirect to a signed storage URL that must NOT get
    # the GitHub token, so redirects are followed by hand.
    $handler.AllowAutoRedirect = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromMinutes(10)
    $client.DefaultRequestHeaders.UserAgent.ParseAdd("AuctionForever-Updater/1.0")
    if ($token) {
        $client.DefaultRequestHeaders.Authorization =
            [System.Net.Http.Headers.AuthenticationHeaderValue]::new("Bearer", $token)
    }
    return $client
}

function Invoke-GitHubApi([string]$token, [string]$path) {
    $client = New-HttpClient $token
    try {
        $request = [System.Net.Http.HttpRequestMessage]::new("GET", "https://api.github.com$path")
        $request.Headers.Accept.ParseAdd("application/vnd.github+json")
        $request.Headers.Add("X-GitHub-Api-Version", "2022-11-28")
        $response = $client.SendAsync($request).GetAwaiter().GetResult()
        $body = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        return [pscustomobject]@{ Status = [int]$response.StatusCode; Body = $body }
    } finally { $client.Dispose() }
}

function Format-MB([double]$bytes) { return "{0:N1}" -f ($bytes / 1MB) }

function Save-UrlOnce([string]$token, [string]$url, [string]$outFile, [double]$expectedBytes) {
    # First request carries the token; the redirect target does not.
    $client = New-HttpClient $token
    $stream = $null
    $file = $null
    try {
        $response = $client.GetAsync($url).GetAwaiter().GetResult()
        $status = [int]$response.StatusCode
        if ($status -ge 300 -and $status -lt 400) {
            $url = $response.Headers.Location.AbsoluteUri
            $client.Dispose()
            $client = New-HttpClient $null
            $response = $client.GetAsync($url, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
            $status = [int]$response.StatusCode
        }
        if ($status -ne 200) { throw "Download failed (HTTP $status)." }

        $total = $response.Content.Headers.ContentLength
        if (-not $total) { $total = $expectedBytes }

        $stream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
        $file = [IO.File]::Create($outFile)
        $buffer = New-Object byte[] 262144
        $done = 0
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $lastShown = -1000
        while ($true) {
            $read = $stream.ReadAsync($buffer, 0, $buffer.Length)
            if (-not $read.Wait([TimeSpan]::FromSeconds($StallSeconds))) {
                throw "The download stalled (no data for $StallSeconds seconds)."
            }
            $n = $read.Result
            if ($n -le 0) { break }
            $file.Write($buffer, 0, $n)
            $done += $n
            $ms = $clock.ElapsedMilliseconds
            if ($ms - $lastShown -ge 500) {
                $lastShown = $ms
                $speed = if ($ms -gt 0) { Format-MB ($done * 1000.0 / $ms) } else { "0.0" }
                if ($total) {
                    $pct = [Math]::Min(100, [int](100.0 * $done / $total))
                    $line = "    $(Format-MB $done) / $(Format-MB $total) MB  ($pct%)  $speed MB/s"
                } else {
                    $line = "    $(Format-MB $done) MB  $speed MB/s"
                }
                Write-Host ("`r" + $line.PadRight(60)) -NoNewline
            }
        }
        $secs = [Math]::Max(1, [int]$clock.Elapsed.TotalSeconds)
        Write-Host ("`r" + "    $(Format-MB $done) MB downloaded in $secs s.".PadRight(60))
        if ($total -and $done -lt $total -and $response.Content.Headers.ContentLength) {
            throw "The download was cut off ($(Format-MB $done) of $(Format-MB $total) MB)."
        }
    } catch {
        Write-Host ""
        throw
    } finally {
        if ($file) { $file.Dispose() }
        if ($stream) { $stream.Dispose() }
        $client.Dispose()
    }
}

function Save-Url([string]$token, [string]$url, [string]$outFile, [double]$expectedBytes) {
    for ($attempt = 1; ; $attempt++) {
        try {
            Save-UrlOnce $token $url $outFile $expectedBytes
            return
        } catch {
            $err = $_.Exception
            while ($err.InnerException) { $err = $err.InnerException }
            if ($attempt -ge $DownloadAttempts) {
                throw "$($err.Message) Gave up after $DownloadAttempts attempts; check your internet connection and try again."
            }
            Write-Host "    $($err.Message) Retrying ($($attempt + 1) of $DownloadAttempts)..." -ForegroundColor Yellow
            Start-Sleep -Seconds 3
        }
    }
}

# --------------------------------------------------------------- console ---

# Clicking inside a console window with "QuickEdit" on starts a text
# selection (the title then begins with "Select") and freezes the script
# until Esc is pressed. Turn QuickEdit off while the updater runs.
$ConsoleModeSaved = $null
function Disable-QuickEdit {
    try {
        Add-Type -Namespace AuctionForever -Name ConsoleMode -MemberDefinition @"
[DllImport("kernel32.dll", SetLastError = true)] public static extern IntPtr GetStdHandle(int nStdHandle);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool GetConsoleMode(IntPtr hConsoleHandle, out uint lpMode);
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool SetConsoleMode(IntPtr hConsoleHandle, uint dwMode);
"@
        $handle = [AuctionForever.ConsoleMode]::GetStdHandle(-10)  # STD_INPUT_HANDLE
        $mode = [uint32]0
        if ([AuctionForever.ConsoleMode]::GetConsoleMode($handle, [ref]$mode)) {
            $script:ConsoleModeSaved = $mode
            # Clear ENABLE_QUICK_EDIT_MODE (0x40); ENABLE_EXTENDED_FLAGS (0x80) is needed for that to apply.
            $newMode = [uint32]$mode
            if ($newMode -band 0x40) { $newMode = [uint32]($newMode - 0x40) }
            $newMode = [uint32]($newMode -bor 0x80)
            [void][AuctionForever.ConsoleMode]::SetConsoleMode($handle, $newMode)
        }
    } catch {
        # Not a real console (for example when run from another program): nothing to do.
    }
}

function Restore-QuickEdit {
    if ($null -eq $script:ConsoleModeSaved) { return }
    try {
        $handle = [AuctionForever.ConsoleMode]::GetStdHandle(-10)
        [void][AuctionForever.ConsoleMode]::SetConsoleMode($handle, $script:ConsoleModeSaved)
    } catch { }
}

# ------------------------------------------------------- find the build ---

function Get-ExpectedHash([string]$folder) {
    # "<sha256>  AuctionForever.exe" written by the build, or $null when absent.
    $file = Get-ChildItem -Path $folder -Filter "$ExeName.sha256" -Recurse | Select-Object -First 1
    if (-not $file) { return $null }
    $text = (Get-Content $file.FullName -Raw).Trim()
    if ($text -notmatch '^([0-9a-fA-F]{64})') { throw "The checksum file of the download is not valid." }
    return $Matches[1].ToLower()
}

function Get-LatestArtifact([string]$token) {
    $result = Invoke-GitHubApi $token "/repos/$Repo/actions/artifacts?name=$ArtifactName&per_page=100"
    if ($result.Status -in 401, 403, 404) { return "unauthorized" }
    if ($result.Status -ne 200) { throw "GitHub answered HTTP $($result.Status): $($result.Body)" }

    $artifacts = ($result.Body | ConvertFrom-Json).artifacts | Where-Object { -not $_.expired }
    if ($Branch) {
        $artifacts = $artifacts | Where-Object { $_.workflow_run.head_branch -eq $Branch }
    }
    return $artifacts | Sort-Object { [DateTime]$_.created_at } -Descending | Select-Object -First 1
}

# ------------------------------------------------------------------ main ---

function Main {
    Write-Host "Auction Forever updater" -ForegroundColor Green
    Write-Host "Folder: $Here"

    if ($ResetToken -and (Test-Path $TokenFile)) { Remove-Item $TokenFile -Force }

    $token = Read-StoredToken
    if (-not $token) { $token = Request-NewToken }

    Write-Step "Looking for the newest build on GitHub"
    $artifact = Get-LatestArtifact $token
    if ($artifact -eq "unauthorized") {
        Write-Host "GitHub did not accept the token (it may be wrong or expired)." -ForegroundColor Yellow
        Remove-Item $TokenFile -Force -ErrorAction SilentlyContinue
        $token = Request-NewToken
        $artifact = Get-LatestArtifact $token
        if ($artifact -eq "unauthorized") {
            Remove-Item $TokenFile -Force -ErrorAction SilentlyContinue
            throw "GitHub still does not accept the token. Check that it has 'Actions: Read-only' access to $Repo."
        }
    }
    if (-not $artifact) {
        $where = if ($Branch) { " on branch '$Branch'" } else { "" }
        throw "No build$where was found. Run the 'Build downloader' workflow on GitHub first."
    }

    $built = ([DateTime]$artifact.created_at).ToLocalTime()
    $commit = $artifact.workflow_run.head_sha.Substring(0, 7)
    Write-Host "    Newest build: $($built.ToString('yyyy-MM-dd HH:mm')) (branch $($artifact.workflow_run.head_branch), commit $commit)"

    $state = $null
    if (Test-Path $StateFile) {
        try { $state = Get-Content $StateFile -Raw | ConvertFrom-Json } catch { $state = $null }
    }
    if (-not $Force -and $state -and $state.artifact_id -eq $artifact.id -and (Test-Path $ExePath)) {
        Write-Host ""
        Write-Host "You already have the newest version. Nothing to do." -ForegroundColor Green
        return
    }

    $temp = Join-Path ([IO.Path]::GetTempPath()) ("AuctionForeverUpdate-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $temp | Out-Null
    try {
        Write-Step "Downloading ($([Math]::Round($artifact.size_in_bytes / 1MB, 1)) MB)"
        $zip = Join-Path $temp "build.zip"
        Save-Url $token $artifact.archive_download_url $zip $artifact.size_in_bytes

        Write-Step "Unpacking"
        $unzipped = Join-Path $temp "unzipped"
        Expand-Archive -Path $zip -DestinationPath $unzipped -Force
        $newExe = Get-ChildItem -Path $unzipped -Filter $ExeName -Recurse | Select-Object -First 1
        if (-not $newExe) { throw "The download does not contain $ExeName." }

        # The build writes the SHA-256 of the exe next to it: a damaged or
        # incomplete download is never installed.
        $expectedHash = Get-ExpectedHash $unzipped
        if ($expectedHash) {
            Write-Step "Checking the download (SHA-256)"
            $actual = (Get-FileHash $newExe.FullName -Algorithm SHA256).Hash.ToLower()
            if ($actual -ne $expectedHash) {
                throw "The downloaded $ExeName is damaged (SHA-256 $actual, expected $expectedHash). Nothing was changed; run the updater again."
            }
        } else {
            Write-Host "This build has no checksum (built before checksums were added): not checked." -ForegroundColor Yellow
        }

        # Close the app if it is running from this folder.
        $running = @(Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($ExeName)) -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -and ([IO.Path]::GetFullPath($_.Path) -eq [IO.Path]::GetFullPath($ExePath)) })
        $wasRunning = $running.Count -gt 0
        if ($wasRunning) {
            Write-Host ""
            Write-Host "Auction Forever is running. It must be closed to update it." -ForegroundColor Yellow
            $answer = Read-Host "Close it now and continue? (Y/N)"
            if ($answer -notmatch '^(y|yes|s|si)$') {
                Write-Host "Update cancelled. Nothing was changed."
                return
            }
            Write-Step "Closing Auction Forever"
            $running | Stop-Process -Force
            $running | Wait-Process -Timeout 15 -ErrorAction SilentlyContinue
        }

        Write-Step "Replacing $ExeName"
        $replaced = $false
        for ($try = 1; $try -le 10 -and -not $replaced; $try++) {
            try {
                if (Test-Path $ExePath) { Move-Item $ExePath $OldPath -Force }
                try {
                    Copy-Item $newExe.FullName $ExePath -Force
                    $replaced = $true
                } catch {
                    # Put the old exe back so the folder is never left without one.
                    if ((Test-Path $OldPath) -and -not (Test-Path $ExePath)) { Move-Item $OldPath $ExePath }
                    throw
                }
            } catch {
                if ($try -eq 10) { throw "Could not replace $ExeName (is it still open?). $($_.Exception.Message)" }
                Start-Sleep -Seconds 1
            }
        }

        if ($expectedHash) {
            $installed = (Get-FileHash $ExePath -Algorithm SHA256).Hash.ToLower()
            if ($installed -ne $expectedHash) {
                if (Test-Path $OldPath) { Move-Item $OldPath $ExePath -Force }
                throw "The copied $ExeName does not match its checksum; the previous version was put back."
            }
        }

        [pscustomobject]@{
            artifact_id = $artifact.id
            branch      = $artifact.workflow_run.head_branch
            commit      = $artifact.workflow_run.head_sha
            built_at    = $artifact.created_at
            updated_at  = (Get-Date).ToString("o")
        } | ConvertTo-Json | Set-Content $StateFile

        Write-Host ""
        Write-Host "Updated to the build from $($built.ToString('yyyy-MM-dd HH:mm')). The previous version is in $ExeName.old." -ForegroundColor Green

        if ($wasRunning) {
            Write-Step "Starting Auction Forever again"
            Start-Process -FilePath $ExePath -WorkingDirectory $Here
        }
    } finally {
        Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Disable-QuickEdit
try {
    Main
} catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Restore-QuickEdit
    exit 1
}
Restore-QuickEdit
