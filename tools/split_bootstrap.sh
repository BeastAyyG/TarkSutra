#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Phase split uses the original source bootstrap steps, without sharing proof caches.
set -euo pipefail
check() {
  local p=$1 expected=${2:-} actual
  [[ -f "$p" && ! -L "$p" && -x "$p" ]] || { echo "checkpoint is not a plain executable" >&2; return 1; }
  [[ $(stat -c%s "$p") -gt 0 && $(stat -c%s "$p") -le 536870912 ]] || { echo "checkpoint outside 512 MiB cap" >&2; return 1; }
  actual=$(sha256sum "$p" | cut -d ' ' -f1)
  if [[ -n "$expected" ]]; then
    [[ "$expected" =~ ^[0-9a-f]{64}$ && "$actual" == "$expected" ]] || { echo "checkpoint digest mismatch" >&2; return 1; }
  fi
  printf '%s\n' "$actual"
}
case ${1:-} in
  digest) [[ $# == 2 ]]; check "$2"; exit ;;
  verify) [[ $# == 3 && -n "$3" ]]; check "$2" "$3"; exit ;;
  first|last) phase=$1 ;;
  *) echo "usage: $0 first|last|digest PATH|verify PATH SHA" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/../rattle"
source bootstrap/steps.sh
mkdir -p build/stage{1..5}
export ANTT_CACHE_DIR=$PWD/build/stage1/antt-cache
if [[ "$phase" == last ]]; then
  check build/stage1/bootstrap "${STAGE1_SHA:?}"
else
  [[ ! -e build/stage1/bootstrap && ! -L build/stage1/bootstrap ]]
fi
echo "Stage 0"
build_antt
generate_sources
bootstrap/mounts/generate.sh
generated=$(sha256sum build/compiler/backend/abi/tables/listings/src/lib.rt build/compiler/proving/logic-hashes/src/lib.rt build/compiler/cli/source-hash/src/lib.rt | sha256sum | cut -d ' ' -f1)
if [[ "$phase" == first ]]; then
  echo "Stage 1"
  compile_with_antt build/stage1/bootstrap
  require_plain_files build/stage1/bootstrap
  digest=$(check build/stage1/bootstrap)
  printf 'stage1_sha=%s\ngenerated_sha=%s\n' "$digest" "$generated" >> "${GITHUB_OUTPUT:?}"
  exit
fi
[[ "$generated" == "${GENERATED_SHA:?}" ]] || { echo "regenerated source digest mismatch" >&2; exit 1; }
check build/stage1/bootstrap "$STAGE1_SHA"
echo "Stage 2"
compile_with_prover build/stage1/bootstrap build/stage2
build_image
link build/stage1/bootstrap build/stage2 rattle --image $image
echo "Stage 3"
optimize build/stage2/rattle build/stage3
link build/stage2/rattle build/stage3 rattle --image $image
for stage in 4 5; do
  echo "Stage $stage"
  optimize build/stage$((stage - 1))/rattle build/stage$stage -O3 --profile compiler/cli/rattle/profile.txt
  link build/stage$((stage - 1))/rattle build/stage$stage rattle --image $image
done
diff --recursive --brief build/stage4 build/stage5
install build/stage5/rattle build/rattle
echo "Stages 4 and 5 are equal. The compiler is build/rattle, and no theorem covers it."
sha256sum build/rattle
