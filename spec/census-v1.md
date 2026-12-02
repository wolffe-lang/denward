# Census v1

A census is a record of one tree: every name under a root, with its type, full mode, numeric owner and group, length, content digest, link text, hard-link group and times. `denward census` writes one. `denward compare` checks a tree against one. Neither command writes, creates, removes, renames, links, changes a mode or an owner, or sets a time on any file. Both are claims about a quiescent tree: a tree nobody changes while they run.

A census is plaintext metadata. It is not part of an encrypted backup, and the backup path never emits one. denward writes a census only to its own standard output and never sends one over SSH. Where it is kept is the operator's choice; it reveals what a listing of the tree reveals, plus content digests.

## Encoding

A census uses the lexical grammar of manifest-v1: UTF-8 JSON Lines, one object per LF-terminated line, no BOM, no duplicate or unknown keys, canonical decimal integers, a 1048576-byte line limit including its LF, and decoded strings of at most 4096 bytes. The census profile has its own record kinds and keys, listed below; a manifest reader rejects them and a census reader rejects manifest-only records.

The canonical writer, which `denward census` is, writes the keys in the order below with no insignificant whitespace. Inside a string it escapes `"` as `\"`, `\` as `\\`, U+0008, U+000C, U+000A, U+000D and U+0009 as `\b`, `\f`, `\n`, `\r` and `\t`, and every other character below U+0020 as `\u00` followed by two lowercase hexadecimal digits. Every other character is written as itself.

## Records

In order: one `census` header, then path-sorted `exclusion` records, then path-sorted `file` records, then one `end` record. Nothing follows `end`. A census without `end` is truncated.

- `census`: `record` = `census`, `schema` = 1, `tool_version` (nonempty), `root` (the root exactly as it was given on the command line), `root_dev` (the root directory's device number, nonnegative) and `answered` (the root's answered-word mask, below).
- `exclusion`: manifest-v1's keys: `record`, `path`, `reason` = `explicit_owner_choice`, `explicit` = true. Paths are strictly increasing, without duplicates.
- `file`: manifest-v1's file-record keys, all of them, in manifest-v1's order: `record`, `path`, `type`, `mode`, `uid`, `gid`, `user`, `group`, `length`, `sha256`, `object`, `link_group`, `target`, `atime_sec`, `atime_nsec`, `mtime_sec`, `mtime_nsec`, `ctime_sec`, `ctime_nsec`, `birthtime_present`, `birthtime_sec`, `birthtime_nsec`, `sparse`, `extent_count`.
- `end`: `record` = `end`, `file_count` (the number of `file` records), `logical_bytes` (the sum of `length` over them), `sparse_candidates` (the number of sparse candidates, below).

File records follow manifest-v1's rules, with these census values:

- `type` is `file`, `dir`, `symlink` or `hardlink`. There is no `deleted`.
- `mode` is the twelve permission bits, set-user-ID, set-group-ID and sticky included.
- `uid` and `gid` are the numbers the host answered. `user` and `group` are always empty: a census names no accounts.
- A regular file's `length` is its size, `sha256` is the digest of its whole content with holes read as zeros, `object` equals `sha256`, `sparse` is false and `extent_count` is 0.
- A symbolic link's `target` is its text, byte for byte. Its `length` is the text's length, and `sha256` and `object` are the text's digest. The text is never followed.
- A directory has length 0 and empty `sha256`, `object`, `link_group` and `target`.
- The root has no record. Every other directory has one, so every parent of a path is declared before it.
- No path equals or lies under an exclusion path.

Paths are relative, at most 4096 bytes, with components of at most 255 bytes, and follow manifest-v1's path rules: UTF-8, no NUL, no control characters (U+0000 to U+001F and U+007F to U+009F), no backslash, no empty, `.` or `..` component. The order is ascending by path bytes, compared unsigned, shorter first on a shared prefix. That is not a preorder walk: `a`, `a-b`, `a.c`, `a/x` is the order of those four names.

### Hard links

A regular file whose link count is above one is a link group. Its first census name in path order is a `file` record whose `link_group` is its own path. Every later census name is a `hardlink` record whose `target` and `link_group` are that path, and which repeats the first record's length, digest, mode, owner, group, times and birthtime presence. A group can have one census name when the inode's other names are excluded.

The census refuses `hardlink_outside_selection` unless every name of a group's inode is either in the census or excluded. An excluded name is counted when the walk meets it in its directory's listing. A name outside the root is never met, so the name inside the root must be excluded.

### Times and the answered mask

Times are the host's answer for each word: whole seconds from the epoch and nanoseconds. `answered` is a bit mask of the host's twenty record words: bit 0 kind, 1 size, 2 modified_ms, 3 the mask itself, 4 mode, 5 nlink, 6 uid, 7 gid, 8 blocks, 9 dev, 10 ino, 11 rdev, 12 and 13 atime seconds and nanoseconds, 14 and 15 mtime, 16 and 17 ctime, 18 and 19 birthtime. A word the host did not answer is written as 0.

The words kind, size, mode, nlink, uid, gid, blocks, dev, ino, and the seconds of atime, mtime and ctime are required: an entry missing any of them refuses `metadata_capability_unavailable`. For every entry, the answered bits of the six atime, mtime and ctime words must equal the root's, or the census refuses `metadata_capability_unavailable`. `birthtime_present` is true exactly when that entry's birthtime was answered. ctime and birthtime are observed only.

### Sparse candidates

A regular file is a sparse candidate when its allocated blocks times 512 are fewer than its length. Its record is still dense: holes are read as zeros and digested as content, and no extent map is written. Each candidate is counted in `end.sparse_candidates` and named on standard error as `SPARSE "<path>"`. This standard library has no way to enumerate holes, so the census cannot say where they are.

## `denward census --source ROOT [--exclude PATH]...`

`--exclude` takes a relative path under the root, in census path form, and may be given more than once; the same path twice is a usage error. An excluded name gets an `exclusion` record and is neither recorded nor descended into. An exclusion that names nothing is still recorded.

Standard output receives the census and nothing else. On success, standard error receives any `SPARSE` lines and then one line `CENSUS sha256=<hex> entries=<n> bytes=<n> sparse_candidates=<n>`, where the digest is of every byte written to standard output, `entries` is `file_count` and `bytes` is `logical_bytes`. The exit status is 0.

The walk is descriptor-relative and never follows a link. The root is opened as a directory with a final link refused. The walk goes down only by opening one name at a time inside a directory it holds, with a link refused, and asks for each entry's record without following it. A regular file is opened inside its held directory with a final link refused and read through one bounded buffer. A symbolic link's text is read by the composed path, because this standard library has no `readlinkat`, and the link's record is asked again after the read. Reading moves access times; the census records each entry's times before it reads that entry.

The census keeps the directories on the current path, one listing each, and the hard-link groups. It does not keep the list of every path. Four ceilings bound it, and compare's walk and census reader keep the same ones:

- `directory_budget`: one directory listing more than 65536 entries, or the directories on the current path listing more than 131072 entries together, is refused after the listing that passes it.
- `census_budget`: more than 65536 hard-link groups, or first paths of the groups longer than 8388608 bytes together, are refused. compare's reader refuses the same census as `manifest_budget`.

### Ceilings

The ceilings come from the census's measured peak resident size on Linux x86-64, release build, under a 256 MiB address-space cap, each point measured from a fresh small parent whose own size is recorded as the floor. The target is a peak under 128 MiB at every ceiling, alone. The floor plus the measured growth at every ceiling, added together, must also stay under the 256 MiB cap; that sum is an estimate from the measured points, not a measurement of one tree that reaches every ceiling at once.

- One directory of 100-byte names measured 13.0 MiB (the floor) at 0 entries, 14.6 MiB at 10,000 and 93.5 MiB at 100,000, about 845 bytes per entry. At 300,000 it reached 212.7 MiB and aborted (signal 6) under the cap, the shape of an allocation refused at the address-space limit: past the memory it can have, the program does not refuse, it ends. 65,536 entries is about two-thirds of the largest directory measured under 128 MiB.
- 300,000 link groups measured 182.8 MiB.
- `tests/census/memory.py` holds every ceiling: one directory at 65,536 entries with 100-byte and with 255-byte names, two directories on one path at 131,072 entries together, 65,536 groups, and groups whose first paths fill the 8 MiB. It fails above 128 MiB, and it requires one past each ceiling to be refused by name. compare is measured on the same trees.

A census that passes a ceiling refuses by name and writes nothing more; its partial output has no `end`.

A refusal prints `denward: refused: <name>`, followed by ` path="<path>"` when one entry is at fault, on standard error, and exits 1. Standard output may then hold a census without `end`, which every reader rejects. The names:

| Name | When |
|---|---|
| `source_not_found`, `source_not_directory`, `source_denied`, `source_io` | the root cannot be opened as a directory without following a link, or a read failed |
| `source_name_utf8` | a name is not UTF-8; the path is that of its directory |
| `source_path_unsupported` | a component over 255 bytes, a path over 4096 bytes, or a name with a control character or a backslash |
| `source_link_utf8` | a symbolic link's text is not UTF-8 or is over 4096 bytes |
| `unsupported_fifo`, `unsupported_socket`, `unsupported_device`, `unsupported_type` | a fifo, a socket, a character or block device, or a type the host does not name |
| `metadata_capability_unavailable` | a required record word was not answered, or the time words answered differ from the root's |
| `source_changed` | an entry's record before it was read and the open handle's record after disagree on type, identity, size, mtime or ctime, or the bytes read differ from the size, or a listed type differs from the record |
| `hardlink_outside_selection` | a link group has names that are neither censused nor excluded |
| `directory_budget`, `census_budget` | a ceiling above is passed |
| `output_io` | standard output refused a write |

Exit 2 is a usage error, as in cli-v1.

## `denward compare --census FILE --expect-sha256 HEX --target ROOT [--map-owner OLD:NEW]... [--map-group OLD:NEW]...`

Compare first reads the whole census file and checks its SHA-256 against `HEX`, a digest the operator holds apart from the census. A mismatch refuses `census_digest` before the target is opened.

It then opens the target as a directory with a final link refused, and reads the census again one record at a time with the strict census reader, holding no more of it than the current record, the pending directories and the link groups. It walks the target in the same path order, by the same descriptor-relative, no-follow walk as the census, and merges the two:

- A census name the target lacks is `missing`. A target name the census lacks is `extra`, unless it equals or lies under an exclusion. Neither is descended into. A target name that is not UTF-8 is always `extra`, and its path is written with each byte at or above 0x80 as U+FFFD.
- For a name on both sides, it checks, in this order, and reports the first difference only: `type`; then `mode` (all twelve bits); `owner` and `group` after the maps; for a regular file `length`, then `content` by rehashing the target's bytes; for a symbolic link `link_text`, byte for byte; then `mtime`. Directories are checked for mode, owner, group and mtime.
- A census directory whose target name is missing, of another type or a link is reported once, at that name; nothing under it is reported or followed.
- Hard links: every name of a census group must be one target inode (`link_split` otherwise), and an ungrouped regular file must have a link count of one on the target (`link_joined` otherwise). A group's leader is `link_joined` when its target inode has more names than the census group.
- `mtime` compares seconds always, and nanoseconds when both the census header and the target root answered the mtime nanosecond word (`precision=ns`; `precision=s` otherwise).
- An atime difference is reported as `NOTE atime "<path>"` and never fails. ctime and birthtime are not compared.

`--map-owner OLD:NEW` makes a census owner `OLD` expected as `NEW` on the target; `--map-group` does the same for groups. Both sides are canonical decimal numbers up to 4294967295, and one `OLD` may be mapped once. An unmapped number is compared as it is.

Standard output receives one `MISMATCH <reason> "<path>"` line per finding and the `NOTE` lines, in path order, except that a leader's `link_joined`, which needs the whole census, comes after the last record; then either `COMPARE ok entries=<n> precision=ns|s` with exit 0 or `COMPARE failed mismatches=<n>` with exit 1. A path is written in the census string encoding.

Refusals print `denward: refused: <name>` on standard error and exit 1: `census_digest` (also when the census changes between the two reads), `census_io` (the census file cannot be read), the census reader's names `manifest_syntax`, `manifest_duplicate_key`, `manifest_schema`, `manifest_budget`, `manifest_order`, `manifest_relation`, `manifest_path`, `manifest_truncated` and `manifest_io`, `target_not_found`, `target_not_directory`, `target_denied`, `target_io`, `target_changed` (an entry changed or vanished while it was read), `directory_budget`, and `output_io`. The reader's `manifest_budget` also covers a census with more link groups, or longer first paths, than `census_budget` allows.

Compare never opens the target for writing and never follows a link in it. The only change it makes is the access times its own reads move.
