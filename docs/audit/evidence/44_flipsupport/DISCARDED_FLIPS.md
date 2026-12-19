# Discarded flip recommendations (herb crash, December 2026)

Registered 2026-12-19 while PR "Buy: check that a flip's resale price sold recently"
is under review. These four flips were shown as clear flips (flip_ok = 1) and are
discarded: do **not** buy them for resale. The app's database was not changed; this
register is the record.

Market: PvE Horde (house 114). Evidence window: the 24 h before the statistics
(the flip's own listing time). Units bought count (whole auctions bought, and the parts bought of auctions
cancelled, expired or still listed), as in the PR after its review.

## With the current data (statistics computed 19 Dec 2026 07:49 UTC on the scan of 07:27)

| Item | Lot (units) | Max buy | Resale | Inferred units bought last 24 h | Median sale | Inferred at resale or more | State |
|---|---:|---:|---:|---:|---:|---:|---|
| Earthroot (2449) | 4,266 | 57c | 1s 45c | 14,506 (863 auctions) | 44c | 0 | not enough recent volume at the resale price |
| Briarthorn (2450) | 4,015 | 62c | 1s 91c | 11,412 (559 auctions) | 71c | 0 | not enough recent volume at the resale price |
| Fadeleaf (3818) | 2,568 | 3s 04c | 4s 52c | 6,509 (600 auctions) | 2s 60c | 1 | not enough recent volume at the resale price |
| Mountain Silversage (13465) | 2,335 | 4s 30c | 5s 76c | 28,461 (511 auctions) | 4s 10c | 1,498 | not enough recent volume at the resale price |

Scan coverage 23 of 24 hours (96 %), data 0.4 h old when computed: the data are current, so the state is
"not enough recent volume at the resale price" (not "data out of date").

## When the flips were made

| Item | Run | Lot | Resale | Sold at resale or more (24 h) | State with the new check |
|---|---|---:|---:|---:|---|
| Earthroot | 18 Dec 13:25 | 4,103 | 1s 46c | 225 of 13,130 | not enough recent volume at the resale price |
| Earthroot | 18 Dec 19:17 (the one bought: 4,302 at 37c) | 4,302 | 1s 46c | 225 of 15,234 | not enough recent volume at the resale price |
| Briarthorn | 18 Dec 13:25 | 3,637 | 1s 88c | 0 of 11,258 | not enough recent volume at the resale price |
| Fadeleaf | 18 Dec 13:25 | 2,022 | 6s 44c | 766 of 5,629 | not enough recent volume at the resale price |
| Mountain Silversage | 18 Dec 13:25 | 1,902 | 6s 47c | 19,872 of 22,928 | supported (its crash came after) |

Mountain Silversage at 13:25 on 18 Dec had really sold above its resale price in the
previous day; the check cannot see a crash that has not happened yet. From 19 Dec it
is blocked.

Files (next to this one in docs/audit/evidence/44_flipsupport/): pit1325.json,
pit1917.json, pit0728.json (claude-fs-check.py, read-only on the history database).
