# Census and compare

Footprint: module

This change adds the first two data verbs. Both only read.

- `denward census --source ROOT [--exclude PATH]...` walks a tree and writes a census of it to standard output.
- `denward compare --census FILE --expect-sha256 HEX --target ROOT [--map-owner OLD:NEW]... [--map-group OLD:NEW]...` checks a tree against a census whose digest is held elsewhere.

A census records every name under the root: its type, full mode, numeric owner and group, length, content digest, link text, hard-link group and times. The format is `spec/census-v1.md`, a census profile of the manifest's lexical grammar.

Everything else is unchanged. Backup, restore, verify, list, the stores, the receiver and inspection still refuse exactly as before. The tool still does not back up or restore anything.

## Forbidden

- No call that writes, creates, removes, renames, links, changes a mode or an owner, or sets a time is reachable from the command. A contract row holds this boundary, and its self-test plants a write call and sees the row red.
- No change to the codec, the archive framing or the encryption policy. There is no plaintext over SSH, no new cryptography, and no archive writer.
- No source of any tar, archiver, backup, filesystem or cryptography tool is read. The inputs are POSIX, man pages, this repository's specs, the standard library's own documentation and black-box runs.
- No real device node is made on any host.
- No timing claim from macOS. Memory is measured only on Linux, from a small parent process.
- No golden, vector or expected outcome is edited to fit the code.

## Inputs, verified

- Base: trunk `f8551cda06dbefc00f8a6bce8caf7f3c3ed7e66c`, at wolf 0.2.42, lupin 0.1.63 and std `d58f9e1c`.
- The standard library calls the walk relies on, at std `d58f9e1c` (`std/fs/fs.lu`):
  - `open_dir` and `open_dir_at`: a held directory, with a final link refused;
  - `lstat_at` and `entries_at`: no-follow records and listings relative to a held directory;
  - `open_at`, with `NOFOLLOW`;
  - `fstat_record`, `read_into` and `read_link`;
  - `Info`, with the `answered` mask.
- Not available at this pin, and not used: a bounded directory cursor, `readlinkat`, sparse-map enumeration and extended attributes.
- lupin 0.1.63 refuses the descriptor-relative calls by name, so the census and compare rows run on the native default and release builds only.

## Prediction

Written before the first change.

1. **Red first.** At the base, every new row is red by name:
   - `census` answers `denward: usage: unknown command`, exit 2;
   - `compare --census` answers a usage error, because the base's `compare` takes no `--census`;
   - the new CLI rows, the seam rows and the boundary rows are red, because the verbs and the boundary they name do not exist yet.
2. **The census agrees with an independent walker.**
   - A generated home-shaped tree is walked by a Python `os.lstat` walker that never follows a link.
   - The census lists exactly the walker's entries, with equal type, mode, uid, gid, length, sha256, mtime and atime to the nanosecond, link text and link groups.
   - Its order is Python's `sorted()` over path bytes. The fixture holds `a`, `a-b`, `a.c` and `a/x`, which shows that path order is not a preorder walk.
3. **The census parses twice.** The strict census reader (compare's) and an independent Python checker both accept it. The checker re-encodes every record and gets the same bytes back. The `CENSUS sha256=` line on standard error equals the digest of standard output.
4. **An exact copy compares clean.**
   - The copy is made by an independent copier: `cp -a`, and GNU tar 1.35 extracting with `--numeric-owner -p`.
   - Each single mutation then fails with exactly its own reason and no other.
5. **Compare never writes.** An independent observer records the target's bytes and metadata, except access times, before and after. They are identical.
6. **Memory.** This is measured on Linux, release build, under a 256 MiB address-space cap, from a small parent.
   - The census keeps only the directories on the current path, one listing each, and the hard-link groups. It does not keep the whole path list.
   - So its peak depends on the widest directory and the number of link groups, not on the number of entries. Bytes per entry are measured at 0, 1,000, 10,000, 100,000 and 300,000 entries in one directory.
   - The prediction: the peak at a 300,000-entry directory of 100-byte names stays under 128 MiB.
   - The published ceilings, `directory_budget` and `census_budget`, come from that measurement with headroom. One past each is refused by name. Falsifier: a peak over 128 MiB lowers the ceiling to what was measured; no ceiling is guessed either way.
7. **The plant.** One hunk in `src/compare/compare.lu` stops reporting target-only entries. Exactly `compare_extra_entry` goes red; every other row stays green.
8. **macOS.** The same rows are green on macOS, except rows it cannot build. Each of these prints `NOT-RUN <row> reason=...` and is never counted as a pass:
   - a name that is not UTF-8 (APFS refuses to create one);
   - owner changes and a mode-0 file read back, which need root;
   - the socket and fifo rows only if the host refuses to make one;
   - the GNU tar copy, because macOS has no GNU tar 1.35;
   - the `cp -a` copy, because the BSD `cp` neither keeps hard links nor sets times to the nanosecond.
   A sparse candidate runs wherever the generated file really has holes, and is NOT-RUN otherwise.
