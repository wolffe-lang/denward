#!/usr/bin/env bash
# Inside the image: the native gate as root (owner rows run); the boundary, CLI or census rows
# alone; the census memory row on the memory-backed mount, or a dry's smoke check of that path.
set -eu
cd "$CENSUS_ROOT"
python3 -I tools/age-witness/affinity.py "$CENSUS_CPUS"
state=.wolf-bin/toolchain.json
wolf=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["wolf"])' "$state")
std=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["std"])' "$state")
export WOLF_STD="$std" LUPIN_STD="$std" SHELL=/bin/sh HOME="$CENSUS_OUT/home"
mkdir -p "$HOME"
build() { # mode output: a static release or default command, linked as the gate links it
  mkdir -p "$CENSUS_OUT/linker" "$(dirname "$2")"
  cp tools/link-static "$CENSUS_OUT/linker/cc"
  chmod 700 "$CENSUS_OUT/linker/cc"
  local extra=()
  [ "$1" = release ] && extra=(--release)
  DENWARD_REAL_CC=$(command -v cc) PATH="$CENSUS_OUT/linker:$PATH" WOLF_LD=cc \
    "$wolf" build ${extra[@]+"${extra[@]}"} --deny-warnings src/denward.lu -o "$2"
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
  *) exit 2 ;;
esac
