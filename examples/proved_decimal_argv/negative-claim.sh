#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Mutate only the fixed claim in the fresh pinned sibling verifier checkout.
# This is a trusted runner guard, not hostile concurrent-process isolation.
set -euo pipefail
die() { echo "$*" >&2; exit 1; }
(( $# == 0 )) || die "negative claim helper accepts no path arguments"
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
workspace="$(cd -- "$root/../../.." && pwd -P)"
verifier="$workspace/verifier/rattle"
[[ "$root" == "$workspace/candidate/examples/proved_decimal_argv" ]] ||
  die "expected candidate checkout layout"
claim_dir=bootstrap/recheck/claims
claim="$claim_dir/decimal_argv.antt"

claim_identity() {
  [[ "$(pwd -P)" == "$verifier" ]] || return 1
  local part
  for part in bootstrap bootstrap/recheck "$claim_dir"; do
    [[ -d "$part" && ! -L "$part" ]] || return 1
  done
  [[ -f "$claim" && ! -L "$claim" ]] || return 1
  [[ "$(stat -c %h -- "$claim")" == 1 ]] || return 1
  stat -c '%d:%i:%h:%s' -- "$claim"
}

before="$(claim_identity)" || die "unexpected verifier claim path or file type"
tmp="$(mktemp -- "$claim_dir/.decimal_argv.antt.XXXXXX")"
trap 'rm -f -- "$tmp"' EXIT
python3 "$root/acceptance.py" --negative-claim < "$claim" > "$tmp"
# Refuse altered input or an unexpected replacement before atomic publication.
[[ "$(claim_identity)" == "$before" ]] || die "verifier claim identity changed"
cmp -s -- "$claim" "$root/claims/decimal_argv.antt" || die "verifier claim changed"
chmod --reference="$claim" -- "$tmp"
mv -T -- "$tmp" "$claim"
