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

## Amended before any guest run

How the guests work became known after the prediction above, and one host measurement came in. The guest-related items now read as follows.

- **The guests.** Each case installs the old system fresh onto a new raw disk, with an ext2 root. Later it installs the new system, with an ordered ext3 root, and restores the home there. Nothing is kept between cases, and there are no overlays. Every plant acts on that case's own disk.
- **How the step runs.** The step is `tests/census/guest/step.sh`. It runs as root through a staged static helper that supplies every tool, and it checks each tool flag it depends on before using it (`GUEST-CHECK` lines).
- **Item 2, the fixture.** The fixture is not seeded by tar. The step builds it itself from a fixed recipe, under `census-fixture` in the account's home:
  - 61 entries;
  - whole-second times;
  - owner 1000:1000, except one file at 4242:4343;
  - set-user-ID, set-group-ID and sticky modes;
  - hard links and symbolic links;
  - a 255-byte name and a path over 256 bytes.

  The same recipe run on Linux as root gives the reference census. In the old system, compare against that reference prints `COMPARE ok entries=61 precision=ns`. `equal.py` then finds the two censuses equal.
- **Item 3.** Compare in the new system, against the census the old system returned, prints `COMPARE ok entries=61 precision=ns`. Named falsifiers:
  - a restore that sets owners after modes loses the set-user-ID bit of `bin/suid`, which shows as `mode`;
  - a restore that sets a directory's or a link's time before its contents are written shows as `mtime`.
- **Item 4, the plants.** They act one at a time on the restored fixture. Each is reverted before the next, and a last compare must pass:
  - `mode` on `.bashrc`;
  - `owner` on `.profile`;
  - `mtime` on `bin/tool`;
  - `content` on `a0`, with its length kept;
  - `missing` for `Documents/empty`, with `mtime` for `Documents`;
  - `link_text` for `src/current`, with `mtime` for `src`.

  `tests/census/guest/expected-2.txt` holds every line.
- **The one-byte-short transfer, measured on the host.** The prediction was that it is red. That is false when the lost byte is the archive's last:
  - That byte is end-of-archive padding. GNU tar exits 0 and compare passes. Only the archive's own digest can see the loss, and the guest route checks that digest before the restore.
  - One byte short inside the last member's content is red: tar exits 2, and compare names the member (`length`).
  - Both are host rows (`rehearsal_short_padding`, `rehearsal_short_content`). In the guests the short transfer is the route's own digest check, not a step of this change.

## Measured on Linux (x86-64, as root)

These results come before any guest run.

- **Item 1, the static command.**
  - Two release builds from one commit, each with its compiler cache removed and its own home, are one file. It has sha256 `ebd7f75b44669d0c22cb424a7d4bbe4d9e7faeef4f5c56268d5bd9ba70d04b58` and is 16,795,816 bytes. It is statically linked with no `INTERP`, and its debug information is not stripped, which accounts for most of its size.
  - It prints `denward 0.0.0-dev (census-only)`.
  - The build records each source path as it was given. From the tree's root those paths are relative (`src/cli/cli.lu`), so the digest does not depend on where the tree lies. A build given an absolute path records that path, and its digest changes with the path.
- **Item 1, the system calls.** One census and one compare of the fixture, counted by `strace -f -c`, make the same set of calls:
  - `arch_prctl`, `brk`, `close`, `execve`, `fcntl`, `fstat`, `getdents64`, `getrandom`, `lseek`, `mmap`, `mprotect`, `openat`, `prlimit64`, `read`, `readlink`, `readlinkat`, `rseq`, `rt_sigaction`, `set_robust_list`, `set_tid_address`, `sigaltstack`, `statx`, `write`;
  - and `exit_group`, which strace does not count.

  The PAX kernel at the old installation's commit, `0e11e2932ce79462610052dddd403f82e7dcbacc` (`kernel/user/user.lu`, sha256 `9e38019256d6397d0a9411adf77b0013d84f3f376e0fd89d818dbe35acad5854`), has a handler for each call except two. `set_robust_list` and `rseq` answer -ENOSYS, as at trunk; the kernel's notes say glibc tolerates both. So the prediction that every call is one the kernel serves is false as written, for those two.
  - The arguments came from a second run. It traced `fcntl`, `getrandom` and `prlimit64` with their arguments over one census and one compare of the fixture. Both made only these calls, every one of which that kernel serves:
    - `fcntl` with F_DUPFD_CLOEXEC, F_GETFL, and F_SETFD with FD_CLOEXEC (that kernel serves F_DUPFD, F_DUPFD_CLOEXEC, F_GETFD, F_SETFD, F_GETFL, F_SETFL and F_GETPIPE_SZ, and refuses any other command by name);
    - one `getrandom` of 8 bytes with GRND_NONBLOCK;
    - one `prlimit64` that only reads RLIMIT_STACK.

    `getrandom` without GRND_INSECURE takes the kernel's strict path, which needs RDRAND in the guest's processor.
- **Item 2, the reference.** On Linux the guest step's recipe gives a census with sha256 `be52fe2791440c0ffdaac9f9067a9faf33e4d5119c159c4b4e729e5795335281`.
  - A second build of the fixture, in another home, compares equal to it.
  - The fixture carried by GNU tar into a third home passes moment 2, with every plant red by its own lines and the last compare ok.
- **Item 5.** The host rehearsal as root passes all 8 rows, the owner plant included.
- **Red.** Against the command before census and compare, built from `f8551cd`'s source:
  - all 8 rehearsal rows are red with `unknown command`;
  - all 5 guest rows are red: the moments at their version line (`refusal-only`), and the equality rows on an empty census.
  - That command was built twice, once for a trial run and once for the record. The two builds have different digests, because each was given its source by an absolute path under its own output directory, and the build records the path. No claim rests on that digest.

## The guest run

One reinstall case ran the route:
1. The old system was installed fresh (6.6, ext2 root), and the step's moment 1 ran there, before the backup.
2. The new system was installed (6.9, ordered ext3 root), and the home was restored.
3. Moment 2 ran after the restore.

The inputs went in by digest:

| input | sha256 |
|---|---|
| step | `4bdf72735df92b3593a28b72dfd4e3907e427f2fc6c08c856eb9bf15a41fafaf` |
| command | `ebd7f75b…` |
| reference census | `be52fe27…` |
| `expected-1.txt` | `84fd316e…` |
| `expected-2.txt` | `2b47dd8d…` |

- **Item 1 held.** The static command ran on both systems, and the kernel logged no refusal. Its console was quiet, so the expected -ENOSYS lines for `set_robust_list` and `rseq` were not visible.
- **Item 2 held.** At moment 1:
  - The step's output matched `expected-1.txt` byte for byte, ending `GUEST-1 PASS`.
  - The fixture built on 6.6 compared equal to the Linux reference: `COMPARE ok entries=61 precision=ns`.
  - `equal.py` finds the reference and the moment-1 census (`88ea665e97419e64d7547163de3a2c4cfe93dfe9afb9b22c31cbb91517ce0de3`) equal.
- **Item 3 was falsified, by the second falsifier named for it.** After the restore, compare printed `COMPARE failed mismatches=32`, every one `mtime`:
  - which entries: all 26 directories that hold entries, and all 6 symbolic links;
  - what still agreed: type, mode (set-user-ID included), owner, group, length, content, link text and hard links. `equal.py` finds the moment-1 and moment-2 censuses (`d931a972f36fcaff9ee89f940b59df476fcdf6b37a09c3e4f3a5f8b87f84fe09`) different in those 32 mtimes only;
  - the one directory that kept its time is the empty one, `tmp`.

  The new times fall in two consecutive 10 ms ticks of the unpack, plus one tick 12 seconds later. That later tick holds the two directories whose hard-linked names were made again, and the two links whose targets are absolute or climb with `..`.

  The reading: the restore sets a directory's time when it makes the directory, then writes the entries, which move that time. It never sets a link's time.

  The restore's own comparison reported the home identical, because it does not compare the times of directories and links.

  Two side notes:
  - The `.ssh` in the first mismatch is the fixture's own `census-fixture/.ssh`, not the account's. It comes first in path order.
  - The new system's ext3 keeps nanoseconds for times the system sets itself, such as `.720569572`. The restored files kept their whole seconds.
- **Item 4 was not run in a guest.** By design, the step plants only on a restore that compares equal, and it printed `GUEST-2 plants not-run reason=restored-not-equal`. The host rehearsal and the Linux guest-step rows stand for item 4.
- **What would make the restore pass:** setting each directory's time after its last entry is written, deepest first and after any re-linking, and each link's time without following it. The step needs no change to check that. With such a restore, moment 2 must pass and the plants run.

## The guest run after the restore was fixed

A second reinstall case ran once the restore set directory and link times after their contents. It used the same step, inputs and expected files: step `4bdf7273…`, command `ebd7f75b…`, reference census `be52fe27…`, `expected-1.txt` `84fd316e…` and `expected-2.txt` `2b47dd8d…`.

- **Item 1 held again.** The command ran on both systems, and the kernel logged no refusal.
- **Item 2 held again.** Moment 1's output matched `expected-1.txt` byte for byte. `equal.py` finds the Linux reference and the moment-1 census (`efef1e7c35cb4df635b97b235ea0de23115c6c9631a1dc4ef8d287f3723df4a8`) equal.
- **Item 3 held.** Moment 2's first compare printed `COMPARE ok entries=61 precision=ns`.
  - All 26 directories that hold entries and all 6 links kept their times this time.
  - `equal.py` finds the moment-1 and moment-2 censuses (`f75de3da7c37d54619cc29c065c331c60f4729f89bbe72f3f1b9b9f26868f080`) equal.
- **Item 4 held in a guest.** Moment 2's output matched `expected-2.txt` byte for byte, ending `GUEST-2 PASS`:
  - each of the six plants (mode, owner, mtime, content, missing, link_text) was red with exactly its own lines, eight `MISMATCH` lines in all;
  - each plant was reverted;
  - the last compare printed `COMPARE ok entries=61 precision=ns`.

The step did not change between the two runs: the first run's 32 `mtime` mismatches were the restore's, and this run is the check of its fix.
