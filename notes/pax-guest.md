# Census and compare in PAX guests

Footprint: module

This change adds no code to the command. It adds a host control of the reinstall route, a check that two censuses agree except named words, and the census rig's steps that build the static command for a PAX guest and list the system calls it makes. The guest steps themselves run in the PAX image rig, which is not in this repository; this note states what they must show.

The route: a census of the home on the old installation's guest, the home carried across by tar, restored onto the new installation's guest, and compared there against that census, whose digest is held outside both guests.

## Forbidden

- No change to `src/`, `spec/` or the CI workflow. If the guest work forces one, this change is cross-cutting and says so.
- No source of any tar, archiver, backup or filesystem tool is read. GNU tar is a black-box copier in the host control.
- No disk of the machine being reinstalled is touched. Plants are applied to the guests' own throwaway overlays.
- No timing claim and no memory figure.

## Inputs, verified

- Base: trunk `e881e57de9a94a26c83cb44408298c9466ab683a`, with census and compare.
- The PAX kernel at trunk `27589292b931b6a6d3a83ac340928bfd7a08e068`, read for the calls the walk needs: `kernel/user/user.lu` (sha256 `ee4a20fbc9eae7068095f6262c4338ec02d4067ce10ae00671956a8b196494cd`), `kernel/files/files.lu` (`00e75194f9b0643a21b13ebf91ebbc9659e0671095529c8b88f6450132cbaeb8`).
  - Present: `statx`, `newfstatat` with `AT_SYMLINK_NOFOLLOW`, `getdents64`, `readlinkat`, `readlink`, and `openat` with `O_NOFOLLOW` and `O_DIRECTORY`.
  - `statx` sets `stx_mask` to `0xfff` for an inode (the basic stats and the birth time) and writes nanoseconds for every time; on ext2 they are zero.
  - The guest image is older than this trunk, so a missing call is possible.

## Prediction

Written before the first change.

1. **The static command runs on the old installation.**
   - The release command built statically twice from the same commit has one digest, and `readelf -l` shows no `INTERP`.
   - Every system call it makes during a census and a compare on Linux, as `strace -f -c` lists them, is one the PAX kernel's trunk serves.
   - In the old installation's guest, `denward version` prints `denward 0.0.0-dev (census-only)`.
   - Falsifier: a call that guest lacks. It must give a named refusal (`source_io`, or `metadata_capability_unavailable` for an unanswered word), never a crash. Then the work stops and the missing call is reported to PAX.
2. **The guest's census agrees with the census of the same tree on Linux.** The fixture home is made on Linux with whole-second times, and its census is taken there before the home is seeded into the guest's image.
   - `tests/census/equal.py` finds the two censuses equal in path, type, mode, owner, group, length, digest, object, link group, link text, and mtime in seconds and nanoseconds, in the same order.
   - It ignores only the access, change and birth times and the header's root fields.
   - The guest's header answers every required word.
   - Falsifier: a difference in a compared word. If seeding the image itself changed an owner, a mode or a time, that is a seeding finding, named, not a census defect.
3. **Compare passes after the restore.** In the new installation's guest (ordered ext3), after the home is restored from the tar, `compare` against the old guest's census, with its digest held outside both guests, prints `COMPARE ok entries=N precision=ns` and exits 0. Both sides answer nanoseconds, and both are zero.
4. **Each plant is red by name, and only by its own reason.** Each plant is applied to its own fresh restore:
   - a removed file: `missing` for the file and `mtime` for its directory;
   - a mode change: `mode`;
   - an owner change: `owner`;
   - an mtime one second later: `mtime`;
   - a symbolic link's text changed: `link_text` for the link and `mtime` for its directory.

   Every run ends `COMPARE failed mismatches=N` with exit 1. A transfer one byte short is red: either the restore itself fails, or compare names what the short member lost. The exact outcome is taken from the host control.
5. **The host control agrees.** `tests/census/rehearsal.py` runs the same route on Linux as root and on macOS, with GNU tar 1.35 in its default format, on a generated home with whole-second times:
   - census;
   - archive;
   - restore into a fresh directory;
   - `compare` passes;
   - then each plant above, red with exactly the predicted set.

   On macOS the owner plant is NOT-RUN, because it needs root. Against the command before census and compare (trunk `f8551cd`), every row is red with `unknown command`.
