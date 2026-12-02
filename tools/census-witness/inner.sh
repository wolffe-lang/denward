#!/usr/bin/env bash
# Inside the image: the native gate as root (owner rows run); the boundary, CLI or census rows
# alone; the census memory row on the memory-backed mount, or a dry's smoke check of that path;
# the static command for PAX guests, the guest step's Linux run and the host rehearsal, and the
# same rows against the command before census and compare.
set -eu
cd "$CENSUS_ROOT"
python3 -I tools/age-witness/affinity.py "$CENSUS_CPUS"
state=.wolf-bin/toolchain.json
wolf=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["wolf"])' "$state")
std=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["std"])' "$state")
export WOLF_STD="$std" LUPIN_STD="$std" SHELL=/bin/sh HOME="$CENSUS_OUT/home"
mkdir -p "$HOME"
build() { # mode output [source]: a static release or default command, linked as the gate links it
  mkdir -p "$CENSUS_OUT/linker" "$(dirname "$2")"
  cp tools/link-static "$CENSUS_OUT/linker/cc"
  chmod 700 "$CENSUS_OUT/linker/cc"
  local extra=()
  [ "$1" = release ] && extra=(--release)
  DENWARD_REAL_CC=$(command -v cc) PATH="$CENSUS_OUT/linker:$PATH" WOLF_LD=cc \
    "$wolf" build ${extra[@]+"${extra[@]}"} --deny-warnings "${3:-src/denward.lu}" -o "$2"
}
static_bin="$CENSUS_OUT/bin/static/denward"
calls() { # label program args...: the system calls the command makes, as strace counts them
  local label=$1 rc=0; shift
  strace -f -c -o "$CENSUS_OUT/strace-$label.txt" "$@" > "$CENSUS_OUT/strace-$label.out" || rc=$?
  echo "SYSCALLS $label exit=$rc $(awk 'NR > 2 && $NF ~ /^[a-z_0-9]+$/ && $NF != "total" {print $NF}' "$CENSUS_OUT/strace-$label.txt" | sort | tr '\n' ' ')"
}
case "$1" in
  boundary)
    bad=0
    python3 -I tools/check-boundary.py || bad=1
    python3 -I tools/check-boundary.py --self-test || bad=1
    exit $bad
    ;;
  cli)
    build release "$CENSUS_OUT/bin/denward-cli"
    python3 -I tests/cli/check.py --program "$CENSUS_OUT/bin/denward-cli" --workspace "$CENSUS_OUT/cli"
    ;;
  native)
    export DENWARD_WORKSPACE="$CENSUS_OUT/gate" DENWARD_REQUIRE_ROOT=1
    python3 -I tools/gate.py --suite native
    ;;
  rows)
    bad=0
    for mode in release default; do
      build "$mode" "$CENSUS_OUT/bin/denward-$mode"
      python3 -I tests/census/check.py --program "$CENSUS_OUT/bin/denward-$mode" --workspace "$CENSUS_OUT/rows-$mode" --require-root || bad=1
    done
    python3 -I tests/census/seam.py --wolf "$wolf" --workspace "$CENSUS_OUT/seam" || bad=1
    exit $bad
    ;;
  smoke)
    # A dry's check of the memory take's path: the same build, then one census under the same cap
    # on the same memory-backed mount.
    build release "$CENSUS_OUT/bin/denward-smoke"
    "$CENSUS_OUT/bin/denward-smoke" version
    mkdir -p /census-memory/smoke/d
    echo smoke > /census-memory/smoke/d/f
    prlimit --as=268435456 "$CENSUS_OUT/bin/denward-smoke" census --source /census-memory/smoke > /dev/null
    echo "PASS census-smoke"
    ;;
  memory)
    build release "$CENSUS_OUT/bin/denward-release"
    python3 -I tests/census/memory.py --program "$CENSUS_OUT/bin/denward-release" --workspace /census-memory/work
    ;;
  static)
    # Two static release builds of one commit, each with no compiler cache and its own home,
    # must be one file, with no program interpreter.
    for x in a b; do
      find src -name .lu-cache -type d -prune -exec rm -rf {} +
      rm -rf "$CENSUS_OUT/home-$x"; mkdir -p "$CENSUS_OUT/home-$x"
      HOME="$CENSUS_OUT/home-$x" build release "$CENSUS_OUT/bin/static-$x/denward"
    done
    a=$(sha256sum < "$CENSUS_OUT/bin/static-a/denward" | cut -c1-64)
    b=$(sha256sum < "$CENSUS_OUT/bin/static-b/denward" | cut -c1-64)
    echo "STATIC sha256 a=$a b=$b size=$(stat -c %s "$CENSUS_OUT/bin/static-a/denward")"
    [ "$a" = "$b" ] || { echo "FAIL static-reproducible"; exit 1; }
    echo "PASS static-reproducible"
    if readelf -l "$CENSUS_OUT/bin/static-a/denward" | grep -q INTERP; then echo "FAIL static-interp"; exit 1; fi
    echo "PASS static-no-interp $(readelf -h "$CENSUS_OUT/bin/static-a/denward" | awk '/Machine:/ {$1=""; print}')"
    mkdir -p "$(dirname "$static_bin")"
    cp "$CENSUS_OUT/bin/static-a/denward" "$static_bin"
    "$static_bin" version
    ;;
  guest)
    # The guest step's three moments on Linux as root with the static command, the censuses
    # equal; then the system calls of one census and one compare of the reference fixture.
    [ -x "$static_bin" ] || { echo "FAIL guest no-static-command"; exit 1; }
    bad=0
    python3 -I tests/census/guest.py --program "$static_bin" --workspace "$CENSUS_OUT/guest" --require-root || bad=1
    ref="$CENSUS_OUT/guest/reference/census-reference.census"
    sha256sum "$ref" | sed 's/^/REFERENCE-SHA256 /'
    calls census "$static_bin" census --source "$CENSUS_OUT/guest/home-ref/census-fixture"
    calls compare "$static_bin" compare --census "$ref" --expect-sha256 "$(sha256sum < "$ref" | cut -c1-64)" \
      --target "$CENSUS_OUT/guest/home-ref/census-fixture"
    grep -q '^COMPARE ok entries=61 precision=ns$' "$CENSUS_OUT/strace-compare.out" || { echo "FAIL guest strace-compare"; bad=1; }
    exit $bad
    ;;
  rehearsal)
    [ -x "$static_bin" ] || { echo "FAIL rehearsal no-static-command"; exit 1; }
    python3 -I tests/census/rehearsal.py --program "$static_bin" --workspace "$CENSUS_OUT/rehearsal" --require-root
    ;;
  base)
    # The rows against the command before census and compare, built from the source the take
    # placed in $CENSUS_OUT/base-src: every row must be red. A build failure exits 3.
    build release "$CENSUS_OUT/bin/base/denward" "$CENSUS_OUT/base-src/src/denward.lu" || { echo "FAIL base-build"; exit 3; }
    sha256sum "$CENSUS_OUT/bin/base/denward" | sed 's/^/BASE-SHA256 /'
    echo "BASE-VERSION $("$CENSUS_OUT/bin/base/denward" version)"
    r=0; g=0
    python3 -I tests/census/rehearsal.py --program "$CENSUS_OUT/bin/base/denward" --workspace "$CENSUS_OUT/base-rehearsal" --require-root || r=$?
    python3 -I tests/census/guest.py --program "$CENSUS_OUT/bin/base/denward" --workspace "$CENSUS_OUT/base-guest" --require-root || g=$?
    echo "BASE-ROWS rehearsal_exit=$r guest_exit=$g"
    [ "$r" = 1 ] && [ "$g" = 1 ] && exit 1
    exit 2
    ;;
  *) exit 2 ;;
esac
