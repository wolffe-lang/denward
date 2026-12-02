#!/bin/sh
# One step of the census route inside a PAX guest, run as root by a staged static helper:
#
#     HELPER sh step.sh HELPER WORKDIR HOME MOMENT
#
# Every tool runs through HELPER (`HELPER chmod ...`); on Linux a shim that runs the named tool stands in.
# Only shell built-ins run without it. MOMENT is one of:
#
#   reference  Linux: build the fixture under HOME, census it to WORKDIR/census-reference.census.
#   1          The old system, before the backup: build the fixture under HOME, compare it with
#              WORKDIR/census-reference.census, census it to WORKDIR/census-moment-1.census.
#   2          The new system, after the restore: compare the restored fixture with WORKDIR/census-moment-1.census,
#              census it to WORKDIR/census-moment-2.census, then plant one change at a time, each red by name and
#              reverted, and a last compare that must pass.
#
# WORKDIR holds `denward`, the static command, at every moment. The fixture is HOME/census-fixture, with
# whole-second times set from a fixed list, owner 1000:1000 except one file. Lines starting `GUEST-`,
# `COMPARE`, `MISMATCH` or `denward ` are the step's findings; `NOTE` lines are free. The step checks its
# own compare outputs and ends `GUEST-<MOMENT> PASS` with exit 0, or `GUEST-<MOMENT> FAIL` with exit 1.
set -u
umask 022
TZ=UTC0
export TZ
if [ "$#" -ne 4 ]; then printf 'GUEST-USAGE FAIL args=%s\n' "$#"; exit 2; fi
H=$1 W=$2 FH=$3 M=$4
case "$M" in
  reference) tag=GUEST-REFERENCE ;;
  1) tag=GUEST-1 ;;
  2) tag=GUEST-2 ;;
  *) printf 'GUEST-USAGE FAIL moment=%s\n' "$M"; exit 2 ;;
esac
F=$FH/census-fixture
D=$W/denward
ENTRIES=61
bad=0

fail() { bad=1; printf '%s FAIL %s\n' "$tag" "$*"; }
finish() {
  if [ "$bad" = 0 ]; then printf '%s PASS\n' "$tag"; exit 0; fi
  printf '%s FAIL\n' "$tag"; exit 1
}
# A stamp for touch -t, and its time in seconds: index N is 2023-11-14 22:00:00 UTC plus N seconds.
stamp() { printf '2023111422%02d.%02d' $(( $1 / 60 )) $(( $1 % 60 )); }
epoch() { printf '%s' $(( 1699999200 + $1 )); }
t() { "$H" touch -h -t "$(stamp "$2")" "$F/$1" || fail "touch $1"; } # path index
own() { "$H" chown -h "$2" "$1" || fail "chown $1"; }
dir() { "$H" mkdir "$F/$1" || fail "mkdir $1"; own "$F/$1" 1000:1000; "$H" chmod "$2" "$F/$1" || fail "chmod $1"; }
file() { # path mode line...: the lines, each ended by a newline
  p=$1 m=$2; shift 2
  printf '%s\n' "$@" > "$F/$p" || fail "write $p"
  own "$F/$p" 1000:1000; "$H" chmod "$m" "$F/$p" || fail "chmod $p"
}
fill() { # path mode word bytes: the word repeated, cut to the length
  "$H" yes "$3" | "$H" head -c "$4" > "$F/$1" || fail "fill $1"
  own "$F/$1" 1000:1000; "$H" chmod "$2" "$F/$1" || fail "chmod $1"
}
link() { "$H" ln -s "$1" "$F/$2" || fail "link $2"; own "$F/$2" 1000:1000; }
long=nnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnn
c=component-of-forty-bytes-in-a-deep-path
deep=p/$c-1/$c-2/$c-3/$c-4/$c-5/$c-6/$c-7

build() {
  if [ -e "$F" ] || [ -h "$F" ]; then fail fixture-exists; finish; fi
  "$H" mkdir "$F" || { fail fixture-mkdir; finish; }
  own "$F" 1000:1000; "$H" chmod 0755 "$F" || fail "chmod root"
  file .profile 0644 'export EDITOR=vi'
  file .bashrc 0644 'alias ll="ls -l"'
  dir .ssh 0700
  file .ssh/id_ed25519 0600 'fixture key, not a key'
  : > "$F/.ssh/authorized_keys" || fail 'write authorized_keys'
  own "$F/.ssh/authorized_keys" 1000:1000; "$H" chmod 0644 "$F/.ssh/authorized_keys" || fail 'chmod authorized_keys'
  dir a 0755
  file a/x 0644 'under a'
  for n in a-b a.c 'a b' a0 B 'zé' 'été' 'quote"d' 'semi;colon'; do file "$n" 0644 "$n"; done
  dir src 0755; dir src/proj 0755; dir src/proj/.git 0755; dir src/proj/.git/objects 0755
  dir src/proj/.git/objects/ab 0755
  fill src/proj/.git/objects/ab/cdef0123 0444 object 300
  file src/proj/main.lu 0644 'fn main() {}'
  link proj src/current
  dir Documents 0755
  file 'Documents/notes é.txt' 0644 notes
  : > "$F/Documents/empty" || fail 'write empty'
  own "$F/Documents/empty" 1000:1000; "$H" chmod 0644 "$F/Documents/empty" || fail 'chmod empty'
  dir Pictures 0755
  fill Pictures/big.bin 0644 'big picture' 200003
  dir bin 0755
  file bin/tool 0755 '#!/bin/sh' 'exit 0'
  file bin/suid 4755 '#!/bin/sh' 'exit 0'
  dir shared 2775
  file shared/f 0644 shared
  own "$F/shared/f" 4242:4343
  dir tmp 1777
  dir Music 0755
  fill Music/a.flac 0644 flac 5000
  dir backup 0755
  "$H" ln "$F/Music/a.flac" "$F/Music/b.flac" || fail 'hardlink b.flac'
  "$H" ln "$F/Music/a.flac" "$F/backup/a.flac" || fail 'hardlink backup'
  link /nonexistent/target absolute
  link missing dangling
  link ../.. up
  link Documents docs
  link "$(printf 'line\nbreak')" odd-link
  dir d1 0755; dir d1/d2 0755; dir d1/d2/d3 0755; dir d1/d2/d3/d4 0750
  file d1/d2/d3/d4/file 0640 deep
  dir long 0755
  file "long/$long" 0644 'a name of 255 bytes'
  dir p 0755
  i=1; q=p
  while [ "$i" -le 7 ]; do q=$q/$c-$i; dir "$q" 0755; i=$(( i + 1 )); done
  file "$deep/file" 0600 'a path over 256 bytes'
  # Times last, children before their directory, so nothing moves a time once it is set.
  t .profile 1; t .bashrc 2; t .ssh/id_ed25519 3; t .ssh/authorized_keys 4; t a/x 5
  t a-b 6; t a.c 7; t 'a b' 8; t a0 9; t B 10; t 'zé' 11; t 'été' 12; t 'quote"d' 13; t 'semi;colon' 14
  t src/proj/.git/objects/ab/cdef0123 15; t src/proj/main.lu 16; t src/current 17
  t 'Documents/notes é.txt' 18; t Documents/empty 19; t Pictures/big.bin 20; t bin/tool 21; t bin/suid 22
  t shared/f 23; t Music/a.flac 24; t absolute 25; t dangling 26; t up 27; t docs 28; t odd-link 29
  t d1/d2/d3/d4/file 30; t "long/$long" 31; t "$deep/file" 32
  t src/proj/.git/objects/ab 40; t src/proj/.git/objects 41; t src/proj/.git 42; t src/proj 43; t src 44
  t d1/d2/d3/d4 45; t d1/d2/d3 46; t d1/d2 47; t d1 48; t .ssh 49; t a 50; t Documents 51; t Pictures 52
  t bin 53; t shared 54; t tmp 55; t Music 56; t backup 57; t long 58
  i=7; q=$deep
  while [ "$i" -ge 1 ]; do t "$q" $(( 66 - i )); q=${q%/*}; i=$(( i - 1 )); done
  t p 66
  printf '%s fixture made\n' "$tag"
}

# Each tool flag the fixture and the plants depend on, checked on a scratch file first.
checks() {
  P=$W/census-probe
  "$H" rm -rf "$P" && "$H" mkdir "$P" || { fail probe-dir; finish; }
  : > "$P/f"
  printf abc > "$P/abc"
  "$H" touch -h -t "$(stamp 7)" "$P/f"
  got=$("$H" stat -c %Y "$P/f")
  if [ "$got" = "$(epoch 7)" ]; then echo 'GUEST-CHECK touch-t ok'; else fail "check touch-t got=$got"; fi
  "$H" ln -s f "$P/l"
  "$H" touch -h -t "$(stamp 9)" "$P/l"
  got=$("$H" stat -c %Y "$P/l"):$("$H" stat -c %Y "$P/f")
  if [ "$got" = "$(epoch 9):$(epoch 7)" ]; then echo 'GUEST-CHECK touch-h ok'; else fail "check touch-h got=$got"; fi
  before=$("$H" stat -c %u:%g "$P/f")
  "$H" chown -h 4242:4343 "$P/l"
  got=$("$H" stat -c %u:%g "$P/l"):$("$H" stat -c %u:%g "$P/f")
  if [ "$got" = "4242:4343:$before" ]; then echo 'GUEST-CHECK chown-h ok'; else fail "check chown-h got=$got"; fi
  "$H" chown -h 1000:1000 "$P/f"
  "$H" chmod 4755 "$P/f"
  got=$("$H" stat -c %a:%u:%g "$P/f")
  if [ "$got" = 4755:1000:1000 ]; then echo 'GUEST-CHECK chmod-after-chown ok'; else fail "check chmod-after-chown got=$got"; fi
  "$H" ln "$P/f" "$P/h"
  n=$("$H" stat -c %h "$P/f"); i1=$("$H" stat -c %i "$P/f"); i2=$("$H" stat -c %i "$P/h")
  if [ "$n" = 2 ] && [ -n "$i1" ] && [ "$i1" = "$i2" ]; then
    echo 'GUEST-CHECK hardlink ok'; else fail "check hardlink got=$n:$i1:$i2"; fi
  "$H" yes ab | "$H" head -c 5 > "$P/y"
  got=$("$H" stat -c %s "$P/y")
  if [ "$got" = 5 ]; then echo 'GUEST-CHECK head-c ok'; else fail "check head-c got=$got"; fi
  got=$("$H" sha256sum "$P/abc")
  if [ "${got%% *}" = ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad ]; then
    echo 'GUEST-CHECK sha256sum ok'; else fail "check sha256sum got=${got%% *}"; fi
  "$H" rm -rf "$P" || fail probe-remove
}

unnoted() { # standard input without its NOTE lines
  while IFS= read -r l; do
    case $l in
      'NOTE '*) ;;
      *) printf '%s\n' "$l" ;;
    esac
  done
}

# Run compare against a census, print all it says, and hold every line but NOTE lines to WANT exactly.
# Usage: held LABEL CENSUS WANT_EXIT WANT_LINES...
held() {
  label=$1 census=$2 want_rc=$3; shift 3
  want=$(printf '%s\n' "$@")
  sum=$("$H" sha256sum "$census") || { fail "$label digest"; return; }
  printf '%s %s\n' "$tag" "$label"
  "$D" compare --census "$census" --expect-sha256 "${sum%% *}" --target "$F" > "$W/census-compare.out" 2> "$W/census-compare.err"
  rc=$?
  "$H" cat "$W/census-compare.out"
  while IFS= read -r l; do printf 'NOTE stderr %s\n' "$l"; done < "$W/census-compare.err"
  got=$(unnoted < "$W/census-compare.out")
  if [ "$rc" = "$want_rc" ] && [ "$got" = "$want" ] && [ ! -s "$W/census-compare.err" ]; then
    printf '%s %s ok\n' "$tag" "$label"
  else
    fail "$label exit=$rc"
  fi
  "$H" rm -f "$W/census-compare.out" "$W/census-compare.err"
}

census() { # output file
  "$D" census --source "$F" > "$1" 2> "$W/census-census.err"
  rc=$?
  while IFS= read -r l; do printf 'NOTE census %s\n' "$l"; done < "$W/census-census.err"
  "$H" rm -f "$W/census-census.err"
  if [ "$rc" = 0 ]; then printf '%s census ok\n' "$tag"; else fail "census exit=$rc"; fi
}

ok_line="COMPARE ok entries=$ENTRIES precision=ns"

checks
"$H" chmod 0755 "$D" || fail 'chmod denward'
"$D" version || fail "version exit=$?"
case "$M" in
  reference)
    build
    census "$W/census-reference.census"
    held self "$W/census-reference.census" 0 "$ok_line"
    ;;
  1)
    [ -f "$W/census-reference.census" ] || { fail 'reference-census-missing'; finish; }
    build
    held against-reference "$W/census-reference.census" 0 "$ok_line"
    census "$W/census-moment-1.census"
    held self "$W/census-moment-1.census" 0 "$ok_line"
    ;;
  2)
    C=$W/census-moment-1.census
    [ -f "$C" ] || { fail 'm1-census-missing'; finish; }
    [ -d "$F" ] && [ ! -h "$F" ] || { fail 'fixture-not-restored'; finish; }
    held restored "$C" 0 "$ok_line"
    census "$W/census-moment-2.census"
    if [ "$bad" != 0 ]; then printf '%s plants not-run reason=restored-not-equal\n' "$tag"; finish; fi
    "$H" chmod 0600 "$F/.bashrc" || fail 'plant mode'
    held 'plant mode' "$C" 1 'MISMATCH mode ".bashrc"' 'COMPARE failed mismatches=1'
    "$H" chmod 0644 "$F/.bashrc" || fail 'revert mode'
    own "$F/.profile" 4343
    held 'plant owner' "$C" 1 'MISMATCH owner ".profile"' 'COMPARE failed mismatches=1'
    own "$F/.profile" 1000
    "$H" touch -h -t "$(stamp 22)" "$F/bin/tool" || fail 'plant mtime'
    held 'plant mtime' "$C" 1 'MISMATCH mtime "bin/tool"' 'COMPARE failed mismatches=1'
    t bin/tool 21
    printf 'b0\n' > "$F/a0" || fail 'plant content'
    held 'plant content' "$C" 1 'MISMATCH content "a0"' 'COMPARE failed mismatches=1'
    printf 'a0\n' > "$F/a0" || fail 'revert content'
    t a0 9
    "$H" rm "$F/Documents/empty" || fail 'plant missing'
    held 'plant missing' "$C" 1 'MISMATCH mtime "Documents"' 'MISMATCH missing "Documents/empty"' 'COMPARE failed mismatches=2'
    : > "$F/Documents/empty" || fail 'revert missing'
    own "$F/Documents/empty" 1000:1000; "$H" chmod 0644 "$F/Documents/empty" || fail 'revert missing mode'
    t Documents/empty 19; t Documents 51
    # A link made by root is root's: give the new link the old one's owner, so the plant moves
    # only the text (and its directory's time), as a user re-pointing their own link would.
    "$H" rm "$F/src/current" && "$H" ln -s proj-old "$F/src/current" || fail 'plant link_text'
    own "$F/src/current" 1000:1000
    held 'plant link_text' "$C" 1 'MISMATCH mtime "src"' 'MISMATCH link_text "src/current"' 'COMPARE failed mismatches=2'
    "$H" rm "$F/src/current" && "$H" ln -s proj "$F/src/current" || fail 'revert link_text'
    own "$F/src/current" 1000:1000; t src/current 17; t src 44
    held reverted "$C" 0 "$ok_line"
    ;;
esac
finish
