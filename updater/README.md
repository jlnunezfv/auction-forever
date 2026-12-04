# Auction Forever updater

A small script that downloads the newest `AuctionForever.exe` built by GitHub
Actions and puts it in your folder, so you don't have to go to GitHub and
download the zip by hand every time.

## What it does

1. Asks GitHub for the newest **AuctionForever-windows** build of the
   **Build downloader** workflow.
2. If you already have that build, it stops ("Nothing to do").
3. Otherwise it downloads and unzips it, and checks the exe against the
   SHA-256 checksum the build put next to it (`AuctionForever.exe.sha256`).
   A damaged or incomplete download is never installed: nothing changes and
   it says so. (Builds made before checksums existed are installed without
   the check, with a note.)
4. If Auction Forever is running from that folder, it asks whether to close
   it.
5. It renames your current exe to `AuctionForever.exe.old` and puts the new
   one in its place. If the app was running, it starts it again.

Only `AuctionForever.exe` is replaced. `config.json`, the `data\` folder and
every other file stay exactly as they are. It also works in an empty folder,
to install the app for the first time.

## Install (once)

Copy these two files into the folder where `AuctionForever.exe` lives (for
example `C:\AuctionForever\`):

- `Update-AuctionForever.bat`
- `Update-AuctionForever.ps1`

## Create a GitHub token (once)

The repository is private, so GitHub only gives the builds to someone who
proves they have access. A *fine-grained personal access token* does that.
The one below can only **read** build results of this one repository; it
cannot change anything.

1. Open <https://github.com/settings/personal-access-tokens/new> (signed in
   to GitHub).
2. **Token name:** `AuctionForever updater`.
3. **Expiration:** pick the longest option you are comfortable with (for
   example 1 year). When it expires, the updater will simply ask for a new
   one.
4. **Repository access:** choose **Only select repositories** and pick
   `auction-forever`.
5. **Permissions → Repository permissions:** set **Actions** to
   **Read-only**. (GitHub adds *Metadata: Read-only* by itself. Leave
   everything else at *No access*.)
6. Click **Generate token** and copy it. It starts with `github_pat_`.
   GitHub shows it only once; if you lose it, just create a new one.

Keep the token private: don't send it to anyone or paste it in chats.

## Update

Double-click `Update-AuctionForever.bat`.

The first time it asks for the token: right-click in the black window to
paste it (nothing appears on screen, that is normal) and press Enter. The
token is saved encrypted in `updater-token.dat` with Windows' own protection
(DPAPI): only your Windows user on this PC can read it. After that, updating
is just a double-click.

## Options

Run from a terminal in that folder:

```bat
Update-AuctionForever.bat -Force          :: reinstall even if up to date
Update-AuctionForever.bat -Branch ""      :: newest build from any branch
Update-AuctionForever.bat -ResetToken     :: forget the token and ask again
```

Without `-Branch`, the newest build from `main` is used. GitHub only keeps
the 3 newest exes of `main` builds, because its artifact storage is small.
The `Clean artifacts` workflow deletes every other build (addons included)
every day.

## Files it creates

| File | What it is |
| --- | --- |
| `updater-token.dat` | Your token, encrypted. Delete it to forget the token. |
| `updater-state.json` | Which build is installed, so it can skip repeats. |
| `AuctionForever.exe.old` | The previous version, in case you want to go back. |

## Troubleshooting

- **It looks stuck**: while downloading it shows the MB done, the percent and
  the speed, refreshed twice a second. If a download sends nothing for 60
  seconds it is retried (up to 3 times) and then stops with an error. The
  updater also turns off the console's "QuickEdit" while it runs: with it on,
  a click inside the window starts a selection (the title starts with
  "Select") and pauses the script until you press Esc.

- **"GitHub did not accept the token"**: it is wrong, expired, or lacks
  *Actions: Read-only* on `auction-forever`. Paste a new one when asked.
- **"No build was found"**: GitHub deletes builds after 90 days. Run the
  *Build downloader* workflow again on GitHub (Actions → Build downloader →
  Run workflow).
- **"Could not replace AuctionForever.exe"**: the app is still open. Close it
  from the tray icon and run the updater again.
- **Windows asks whether to run the .bat**: click *More info* → *Run anyway*.
  This only happens for files downloaded from the internet.
