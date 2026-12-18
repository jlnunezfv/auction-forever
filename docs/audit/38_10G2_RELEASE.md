# 38 — 10G.2 integrated release: Price Broker Forever 2.12.0, Auction Forever Scanner 1.10.0

## Status

- **Published** on 18-12-2026 at 07:14 UTC, by the Product Owner's authorization of 07:13 UTC: PR 140 merged at its head `fa52bc8dba8f34651b7f7e5dab51ac625c51797b` (rc4 `f0ce9548f18514ca25d7e7e636547555d640a077` plus this report). Merge commit: main `d6a86699b1161e36da0773229ff3d7a1b99e433d`. The `addon/` tree of main is identical to rc4's (git tree `79a28b60…`).
- **Published combination: app 2.0.535, Price Broker Forever 2.12.0, Auction Forever Scanner 1.10.0** (Product Owner decision, 18-12-2026 07:13 UTC). S1 ran with app 2.0.535. The manual G1 test of the app was omitted by Product Owner decision.
- **Acceptance**: 10G.2 was accepted by Product Owner decision on 18-12-2026 at 07:05 UTC:
  - S1 was accepted on the evidence of TC-01 to TC-05, with reservations (§5).
  - S2 to S6 were "accepted by Product Owner decision, without manual execution".
  - Merge approval is not deployment acceptance. Deviations will be detected in real use and by data analysis (10G.4).
- **Publication**: merging PR 140 published the release, because the app's addon updater offers builds of `main`.
  - Build addon run [50246425180](https://github.com/jlnunezfv/auction-forever/actions/runs/50246425180) on main `d6a86699`: green. Artifacts `PriceBrokerForever` 17203842112 and `AuctionForeverScanner` 17203438961.
  - **Verified on the builds of main:** these two are the newest non-expired artifacts of `main` with those names, which is the rule the updater applies (`addon_install.latest_build`, branch `main`).
  - **Still to verify from the app:** that its Price Broker and Scanner version buttons offer 2.12.0 and 1.10.0. Nobody has checked this in the app yet.

## 1. Versions

| Component | Previous | This release | How to check |
|---|---|---|---|
| Price Broker Forever | 2.11.0 | **2.12.0** | Chat at login: "Price Broker Forever v2.12.0 loaded - ... - tabs AF-Sell / AF-Buy - /pbf for details." |
| Auction Forever Scanner | 1.9.0 | **1.10.0** | Chat at login: "Auction Forever Scanner v1.10.0 loaded"; `/afs diag` |
| OribosExchange (TSM bridge, ships with Price Broker) | 1.1.0 | 1.1.0 | unchanged |
| Desktop app | 2.0.532 accepted | **2.0.535** (published combination, §4) | window title "Auction Forever 2.0.535"; database version 30 |

rc1 to rc4 all carry 2.12.0 / 1.10.0. Only rc4 has both of these:
- the load line ends in "tabs AF-Sell / AF-Buy";
- `PriceBrokerForever/UI.lua` has SHA-256 `2380fc1e477d07455dd7ff3a220973cca3863265bacd847a4a479e1761f03f0b` (111 640 bytes, LF line endings as in the package).

## 2. Release notes

What changed for the player since Price Broker 2.11.0 / Scanner 1.9.0, by delivery (reports 30–37):

- **Auction house tabs (PR 136):**
  - the tabs always read **AF-Sell** and **AF-Buy**;
  - other addons' and Blizzard's tabs keep their names;
  - with many addon tabs they wrap to a second row.
- **Sell (F1, PRs 132, 142):**
  - "The app recommends" box, shown next to a "Your post" ticket with exactly what Post will send;
  - the Post button takes the colour of the advice (green SELL, orange WAIT), which changes neither its text nor whether it can be clicked;
  - "Listed" is shown only after the auction house confirms our own post;
  - the Scanner's house switch moved to Settings;
  - golden test: suggestions and Post calls are unchanged.
- **Buy (F2, PR 128):**
  - the budget is information only;
  - Confirm dims after 30 s, and "Ask price again" re-quotes the same units;
  - an UNKNOWN purchase is resolved in two steps for that purchase only;
  - every purchase safeguard is unchanged.
- **Scanner (F3, PR 127):**
  - compact window with progress and a reading estimate;
  - the scan's local state is kept apart from the app's confirmation;
  - "Send to the app" is refused during a scan, and with a Post waiting for its dialog.
- **Test Center and evidence (B follow-ups, C, PR 135):**
  - assertions and verdicts are computed by the app (Results page); "Passed" always needs review and acceptance;
  - one shared reload guard (`AuctionForever_ReloadCheck`) for every reload button;
  - the app refuses to open a database with a missing migration (PR 138).
- **Sync & health (D, PR 131):**
  - seven synchronization stages, in game (`/af sync`) and in the app;
  - stages that are only inferred, or not visible, are labelled as such.
- **Settings and Diagnostics (E, PR 134):**
  - Settings pages Basic and Advanced; out-of-range values are refused, not rounded;
  - Diagnostics lists problems with why, impact and action, plus "Copy report" (no character, realm, item names or gold);
  - confirmations only for the five approved cases;
  - `/pbf reset` only explains, and `/pbf reset confirm` resets.
- **rc4 fixes, found in S1 on rc3 (c7ab5e9, 90b9963, f0ce954):**
  - the `/af` window is opaque, in FULLSCREEN strata, and stays above the auction house and Price Broker's panels;
  - Tests page: the header has its own box, the controls are on two rows, the list shows all 16 catalog tests, and an empty list says why;
  - "you said" check boxes, the reason line and the details no longer overlap;
  - the Settings note no longer covers the settings list;
  - the load line names the tabs;
  - the Scanner footer buttons in AF-Sell fit their labels.
  - A new layout test (`addon/tests/test_af_window_layout.py`) lays out every `/af` page at 720 x 480 and fails on rc3.

Unchanged:
- pricing and economic policy; no model fitting or recalibration;
- D1 stays neutral and D4 stays disabled;
- posting, buying and scanning safeguards;
- journal semantics.

## 3. Evidence

- **CI on the rc4 head:**
  - Build addon is green (pull request run, and dispatch run [50238658659](https://github.com/jlnunezfv/auction-forever/actions/runs/50238658659));
  - 646 addon tests OK locally.
- **Packages (run 50238658659):**

  | Package | Artifact | Digest |
  |---|---|---|
  | PriceBrokerForever (includes OribosExchange) | 17200308165 | sha256:7b985bc1147b688a6692e68e24f92873c97dec0063279185d3dac8d4e1562696 |
  | AuctionForeverScanner | 17201270073 | sha256:060472130683115bda9ce48d7ff8b36d1ffa1dcb29570be8865e245c8525a278 |

- **Independent reviews:** fresh reviewers, not the author, and not the ChatGPT review. The reports are in the project files under `phase0/pr10g2/reviews/`:
  - `rc4.md`: 0 P0, 1 P1 (fixed), 7 P2;
  - `rc4b.md`: 0 P0, 0 P1, 3 P2. The two P2s that affect players were fixed in f0ce954.
- **In-game evidence (S1, 18-12, rc4, app 2.0.535):** TC-01 to TC-05 all reached "done".
  - TC-02 continued by itself after its expected reload.
  - TC-03 recorded the reload it does not allow as a deviation.
  - TC-05: the app's receipt reached the game: 114 records acknowledged, 0 mismatches.
  - Nothing was posted or bought during the session.
  - The app computed: TC-02 and TC-03 "Technically passed"; TC-01 and TC-04 "Visual test: as expected" (both pending their evidence package); TC-05 "Not finished" as of the last import, before its final records were imported.

## 4. Which app to distribute

**Decided by the Product Owner (18-12-2026 07:13 UTC): 2.0.535** (main `00bc87e`, run 50091927203, exe SHA-256 `54af132d734d70ca670585287fcc531b304938beec623e4c206d968e470a386d`).

- S1 ran with 2.0.535, and the evidence round trip (import, receipt, verdicts) worked with it.
- Compared with the accepted 2.0.532, 2.0.535 adds only the A/B wording R1–R6 (PR 141). That is presentation text, independently reviewed.
- The app's exe updater offers the newest `main` build. Users of 2.0.532 are therefore offered 2.0.535 anyway, and distributing 2.0.532 would mean refusing an update.
- Merging PR 140 does not build a new app: it changes no file under `downloader/` or `docs/audit/tests/`.
- Both apps write `compat.addonMin = "2.11.0"`, so either one accepts 2.12.0.

The Product Owner chose 2.0.535. 2.0.532 stays accepted and works with this release as well.

The exe artifact of build 535 (17135466468) expires on 31-12-2026, or earlier if three newer `main` exes are built ("Clean artifacts" keeps the 3 newest). Keep a copy of the installed exe if that build must stay available.

## 5. Accepted reservations (S1)

These have no evidence in files:
- the load line;
- the walk through the other `/af` pages, and `/dump AuctionHouseFrame:GetFrameStrata()`;
- the Scanner refusing to reload inside TC-03;
- the AF-Sell footer on rc4;
- the rc4 UI.lua SHA on the installed copy.

The app used was 2.0.535, not the planned 2.0.532; the Product Owner then chose 2.0.535 for the release. The 10G.4 first-week data checks cover the capture-related reservations.

## 6. Installation

**Normal path (after PR 140 is merged):**
1. Close the game.
2. In the app's sidebar, the Price Broker and Scanner version buttons offer 2.12.0 and 1.10.0. They check GitHub hourly, or at once when clicked. Click each one to install.
3. Start the game and check both load lines (§1).

**Manual path (any time):**
1. Close the game and the app.
2. Back up the folders `Interface\AddOns\PriceBrokerForever`, `OribosExchange` and `AuctionForeverScanner`.
3. Back up the files `WTF\Account\<account>\SavedVariables\PriceBrokerForever.lua` and `AuctionForeverScanner.lua`.
4. Unzip both packages into `Interface\AddOns`, replacing the three folders.
5. Do not touch `PriceBrokerForever_Data` or `AuctionForeverScanner_Imported`, which the app writes.
6. Open the app, let it export prices, and enter the game. Check both load lines.

## 7. Rollback

1. Close the game.
2. Replace the three AddOns folders with the 2.11.0 / 1.9.0 copies. In S1 they were saved in `D:\AF-vuelta-atras-2.11.0`.
3. Restore the two SavedVariables files from the same backup.
   - Data recorded by 2.12.0 after the backup is lost.
   - Evidence already imported by the app stays in its database.
4. The app (2.0.532 or 2.0.535) accepts Price Broker from 2.11.0, so the app needs no rollback.
5. If the app's database ever needs one, restore its verified backup (Settings > Back up now).

## 8. What has not changed

- No migration: the database stays at version 30.
- No change to the app (§4).
- No pricing, posting, buying, scanning, journal or calibration change.
