# Evidence package: TC-02 v1, run d764c8ccb900:6955b900-1-e9:r1

Built by the Auction Forever app (10G.2-C). This package is evidence for an independent review; it is not a review or an acceptance.

* Run revision 8, character Tester-Testrealm, market pve_horde
* Definition 862da4d4 (catalog 91372968b0fcd673da49edb6d6843632cea7ce8a777824e98807edfbe997f93c)
* Price Broker test, app 2.0.example, engine 10g2c-1
* Data.lua loaded at start: generatedAt 1767218400
* Settings at start: smart;8h;auto

## Dimensions

* Execution: done (steps done (not a verdict))
* Evidence: complete
* Technical: pass
* Player observation: as_expected (1 of 1 answered)
* Independent review and Product Owner acceptance: recorded apart, against this package's identity

## Assertions

* `tc.run_record_complete` v1 (structural): **pass**
  * start, every step, every step completion and the end are stored, with no seq missing
* `tc.checkpoint_at_expected_reload` v1 (positive): **pass**
  * step 2: reload observed, load kind reload, checkpoint 6955b93c-2-32:7
* `tc.no_seq_gap` v1 (negative): **pass**
  * 2 session(s) contiguous from the start to the end
  * coverage established
* `tc.no_post_sent` v1 (negative): **pass**
  * no posting call in the capture windows step 1 6955b900-1-e9:6-8; scope: the steps that capture calls only
  * coverage established

## Known gaps

* none found

## Files

* `derived/assertions.json` 16a8d2251890106d8a7cc3bca9370a763c30771c2810846b6ed59a17ced544b5
* `derived/evidence.json` a171c8f763b626d0db20328da5e5d92b62dbd28eae01be37d0206702ea656c22
* `derived/verdict.json` 330fdf73724411a1886a9ecbb45a6a64626b1287e8f97359600aa90e183445f3
* `raw/conflicts.json` 37517e5f3dc66819f61f5a7bb8ace1921282415f10551d2defa5c3eb0985b570
* `raw/definition.txt` 497f008fdfab4b6178d779ce5df53335550551c970ae2a5b156e55aa53a4f081
* `raw/receipts.json` 0700b113689c6df442c2dfd1a43acc0691bb16eb3ecfbd4cc05f2f0763a394c3
* `raw/records.json` 0d567c888d0ce932208ccae7d887ad4af87092c6790b952d5ea2cda66a954337
* `raw/run_revisions.json` b0e15c2a91a780cce829a272b9e3764b3411b1cd9792b7bd5eb93e5825ab10b3
* `raw/sources.json` 2931e0f1fc3582d66304222bee31c6b404887637d335966cfc1c110ebbdc38d5
