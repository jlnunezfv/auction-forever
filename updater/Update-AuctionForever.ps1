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
    Only use builds from this branch (for example "main"). Empty means the
    newest build from any branch.

.PARAMETER Force
    Download and install even if the newest build is already installed.

.PARAMETER ResetToken
    Forget the stored token and ask for a new one.
#>
param(
    [string]$Branch = "",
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

function Save-Url([string]$token, [string]$url, [string]$outFile) {
    # First request carries the token; the redirect target does not.
    $client = New-HttpClient $token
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
        $stream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
        $file = [IO.File]::Create($outFile)
        try { $stream.CopyTo($file) } finally { $file.Dispose(); $stream.Dispose() }
    } finally { $client.Dispose() }
}

# ------------------------------------------------------- find the build ---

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
        Save-Url $token $artifact.archive_download_url $zip

        Write-Step "Unpacking"
        $unzipped = Join-Path $temp "unzipped"
        Expand-Archive -Path $zip -DestinationPath $unzipped -Force
        $newExe = Get-ChildItem -Path $unzipped -Filter $ExeName -Recurse | Select-Object -First 1
        if (-not $newExe) { throw "The download does not contain $ExeName." }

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

try {
    Main
} catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
