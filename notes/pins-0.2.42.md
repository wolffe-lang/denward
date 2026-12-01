# Pins at wolf 0.2.42

Footprint: cross-cutting

This change moves the review set from wolf 0.2.39, lupin 0.1.61 and std `bb002f3e` to wolf 0.2.42, lupin 0.1.63 and std `d58f9e1c`. Along with the pins:

- The new standard library carries the fix for wolf-std#151, so the codec's release division exceptions are retired.
- The release division gate, which ran only in the witness rigs, now runs in the native suite on each hosted target.
- The witness rigs give each container `--memory-swap` equal to `--memory`, held by a new contract row.
- The README and the review packet now name what still blocks real use.

The codec, the archive framing, the manifest reader and the command are not changed.

## Forbidden

- No change to the codec, the archive framing, the manifest reader or the command's behaviour. If the new compiler needs a source change, that change is its own commit, named for its cause.
- No new data verb. Every data operation still refuses.
- No golden, vector or expected outcome edited to fit the new pins.
- No timing claim. Resident-size observations are recorded, not judged.

## Inputs, verified

- Base: trunk `8d17b2efa71b7f0cc7ea15f6bb230c90928196df`.
- wolf v0.2.42: tag commit `95e4053fc4cb818e18454057bc5557f75d5571c3`. Release asset digests were read twice from the release metadata:
  - `aarch64-apple-darwin` `0ff7cdd717795bb239622a51078667a46312c2f386656496fc8fb90642c9ef98`;
  - `x86_64-unknown-linux-gnu` `6c4e02cefc1caf58b3fdf53364723ffac6d7be24c57ed6a739f7cf09271d179c`.
- lupin v0.1.63: tag commit `2becebc40bfb897de99c8e38f972566a5ae3059b`. Digests read twice:
  - `aarch64-apple-darwin` `8e6a14d7192170275af558f7258f1705c70ea9b7b7721ef87db9949d20d4482a`;
  - `x86_64-unknown-linux-gnu` `45e71c6f8f577f045312d58be28e70abd5f94f2160740043976da041501df554`.
- std `d58f9e1ce3af39b65a1502db21c7e6656b9f2b64`, tree `547c2e59f78c1687def8c68a40e8f8bcc509637b`. It contains `c339a47`, the fix that closed wolf-std#151, and is 113 commits past `bb002f3e`.
- `std/os/random/random.lu` is byte-identical at both std revisions, so the codec's random seams substitute the same two lines as before.

## Prediction

Written before the first change.

1. **Red first.** The exception list is emptied while the old pins stay in place. The release capture then fails the division gate on both targets, because the old std still divides:
   - `FAIL release-secret-division-sites new-moved-or-missing-division-site`;
   - aarch64-apple-darwin has one site, `std.bech32.decode_bytes`;
   - x86_64-unknown-linux-gnu has three, two in `std.bech32.decode_bytes` and one in `std.x.crypto.curve25519.ladder`.
2. **Green.** At the new pins the release capture finds no integer division in the selected crypto and Bech32 functions on either target, and the gate passes with the empty list.
   - Falsifier: any site at all. Then this stops and the finding goes against wolf-std's fix, not into the list.
3. **No source change.** `wolf fmt --check` passes unchanged on every source file, and every package builds with `--deny-warnings` in both modes without a source change. A failure here is named in its own commit.
4. **No verdict moves.** Every existing row keeps its verdict on Linux and macOS:
   - the core gate;
   - the 53 command rows;
   - the manifest's frozen and generated rows and its 246 mutations, in both modes;
   - the codec's published vectors, hostile rows, seams, first-unwrap, keys, header and crypto rows;
   - the archive contracts;
   - on Linux, the admission, fuzz and growth rows.
5. **Recorded, not judged.** The manifest parser's memory observations move with the new runtime.
6. **Plant.** One stale x86-64 site written back into the emptied list, at the new pins, makes exactly `release-secret-division-sites` red on Linux.

## Evidence index

Commits, in order:

- the prediction (this note);
- contract row K20, red first: every container a rig starts passes `--memory-swap` equal to `--memory`;
- the codec and manifest witness rigs fixed to it;
- a one-step rig, `tools/age-witness/division.manifest`, for the release division gate alone;
- the emptied exception list, the red row, at the old pins;
- the pins, in `wolf-toolchain.toml`, row K01 and the exception list's pin identity;
- the witness rigs' std identity;
- a wiring row, red first: the native suite must run the release division gate;
- the gate step in the native suite;
- the README and the review packet;
- the note's commit list;
- a ledger-aware reporter for std's selected primitive rows, red first (`FAIL postures-self-test FAIL a/slow.lu/lupin unsupported …` before the next commit): std's ledger at the new pin calls `x/crypto/chacha20/chunk_lifetimes.lu`'s lupin cell `slow`, which std's own runner skips, while its selected-row helper knows only `unsupported` and so expected the cell to run;
- the reporter's slow rule, the rig's primitives step moved onto it, and the packet's rig list.

The records (the emptied list red at the old pins on macOS arm64 and Linux x86-64; green at the head on both; the plant), and the hosted run at the head, are listed in the pull request.

## Done-when

- [ ] The emptied list seen red at the old pins on both targets.
- [ ] Green at the head on Linux and macOS, with every END line exit 0.
- [ ] The plant red by name.
- [ ] The hosted run at the head read once.
