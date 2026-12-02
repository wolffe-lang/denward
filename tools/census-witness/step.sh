#!/usr/bin/env bash
# One census-witness step in the toolchain image: the take's tree and output are the only
# writable mounts, the network is off, and swap cannot extend the memory limit. The memory
# step's trees live on a memory-backed mount counted inside the same limit.
set -eu
: "${CENSUS_ROOT:?}" "${CENSUS_OUT:?}" "${CENSUS_CPUS:?}" "${CENSUS_ENGINE:?}" "${CENSUS_IMAGE:?}"
mkdir -p "$CENSUS_OUT/tmp" "${CENSUS_TASKSET_LOGDIR:?}"
scratch=()
case "$1" in memory|smoke) scratch=(--mount "type=tmpfs,destination=/census-memory,tmpfs-size=3g") ;; esac
exec "$CENSUS_ENGINE" run --rm --network none --memory 6g --memory-swap 6g --pids-limit 2048 \
  --volume "$CENSUS_ROOT:$CENSUS_ROOT" --volume "$CENSUS_OUT:$CENSUS_OUT" \
  --volume "$CENSUS_TASKSET_LOGDIR:/work/notes/s263-evidence" ${scratch[@]+"${scratch[@]}"} \
  --workdir "$CENSUS_ROOT" \
  --env "CENSUS_ROOT=$CENSUS_ROOT" --env "CENSUS_OUT=$CENSUS_OUT" --env "CENSUS_CPUS=$CENSUS_CPUS" \
  --env "TMPDIR=$CENSUS_OUT/tmp" --env CARGO_BUILD_JOBS=2 --env RAYON_NUM_THREADS=2 \
  --env PATH=/opt/s263-rust/bin:/usr/local/bin:/usr/bin:/bin \
  "$CENSUS_IMAGE" bash -c 'taskset -c "$CENSUS_CPUS" bash "$CENSUS_ROOT/tools/census-witness/inner.sh" "$1"; exit $?' bash "$1"
