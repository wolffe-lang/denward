#!/usr/bin/env bash
set -eu
cd "$AGE_ROOT"
python3 -I tools/age-witness/affinity.py "$AGE_CPUS"
case "$1" in
  default|release)
    python3 -I tools/age-gate.py --workspace "$AGE_OUT/codec" --data "$AGE_ROOT/.work/age-vectors" --build "$1"
    ;;
  admission-default|admission-release)
    mode=${1#admission-}
    release_arg=()
    if [ "$mode" = release ]; then release_arg=(--release); fi
    python3 -I tests/age/boundaries.py --program "$AGE_OUT/codec/$mode/driver" --parser "$AGE_OUT/codec/$mode/parser" --data "$AGE_ROOT/.work/age-vectors" --workspace "$AGE_OUT/admission-$mode" "${release_arg[@]}"
    ;;
  fuzz-default|fuzz-release)
    mode=${1#fuzz-}
    python3 -I tests/age/fuzz.py --program "$AGE_OUT/codec/$mode/parser" --data "$AGE_ROOT/.work/age-vectors" --workspace "$AGE_OUT/fuzz-$mode"
    ;;
  native)
    export DENWARD_WORKSPACE="$AGE_OUT/cli"
    python3 -I tools/gate.py --suite native
    ;;
  code)
    python3 -I tools/capture-age-code.py --workspace "$AGE_OUT/generated-code"
    ;;
  interop)
    python3 -I tests/age/interop.py --program "$AGE_OUT/codec/release/driver" --reference "$AGE_REF" --workspace "$AGE_OUT/interop"
    ;;
  lifetimes)
    python3 -I tests/age/lifetimes.py --program "$AGE_OUT/codec/release/driver" --workspace "$AGE_OUT/lifetimes"
    ;;
  primitives)
    python3 -I tools/age-witness/postures.py
    ;;
  *) exit 2 ;;
esac
