#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Transparent wrapper for the real independently built core checker.
# For the negative run, only the final theorem invocation may count as refusal.
set -u
: "${REAL_ANTT_CORE:?}" "${NEGATIVE_CORE_RECORD:?}"
final=false both=false prev=
for arg in "$@"; do
  case "$arg" in final.core.antt|*/final.core.antt) final=true;; esac
  if [ "$prev" = --kernel ] && [ "$arg" = both ]; then both=true; fi
  prev=$arg
done
"$REAL_ANTT_CORE" "$@"
code=$?
if $final; then
  printf '%s %s\n' "$both" "$code" >> "$NEGATIVE_CORE_RECORD"
fi
exit "$code"
