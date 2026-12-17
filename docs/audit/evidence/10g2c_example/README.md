# Example evidence package (10G.2-C)

Built by `evidencepkg.build` from a TC-02 run made by the real addon code
(`TestCenter.lua`) under the offline Lua mock of the test suite (lupa), then
imported by the app. It shows the layout and contents of a package. It is NOT
Forever evidence: no part of it was recorded in the game, and it must never be
reviewed or accepted as a test result. `evidencepkg.verify(folder)` returns no
problem for it, and `evidencepkg.reproduce(folder)` evaluates the
assertions again from `raw/inputs.json` alone with the same result.

Layout: `runs/<run>/<first 16 hex of the package identity>/` with `raw/` (the
stored records, run revisions, receipts, conflicts, source file names with
their sha256, the exact test definition, and `inputs.json`: every
database read of the assertion engine with its exact rows), `derived/` (assertion results,
verdict, evidence state), `summary.md` (human-readable) and `manifest.json`
(machine-readable; lists every file with its sha256; the package identity is
the sha256 of this manifest in canonical form).
