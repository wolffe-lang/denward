#!/usr/bin/env bash
set -eu
: "${CENSUS_ENGINE:?}"
exec "$CENSUS_ENGINE" "$@"
