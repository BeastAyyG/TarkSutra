# Security policy

TarkSutra is an experimental research compiler and proof assistant based on Rattle/AnTT. It inherits known limitations and has not had an independent security audit. Do not use it for production deployment or for checking untrusted source, proof caches, dependencies or binaries. A passing compiler bootstrap or test suite does not establish security.

Read the [Rattle threat model](rattle/docs/THREAT_MODEL.md), [AnTT trusted base](antt/README.md#trusted-base), and [AnTT soundness record](antt/docs/soundness-record.md). The existing proof model is for x86-64 Linux subject to its stated assumptions; it does not cover native Windows.

If you identify a potentially serious soundness or security issue, do not post exploitation details in a public issue. Use GitHub's private vulnerability reporting if available for this repository. Otherwise open a non-sensitive issue asking maintainers for a private reporting channel. Include affected commit, general impact, minimal safe reproduction and environment privately; do not send secrets or production data.

For ordinary correctness bugs, use GitHub issues and record actual versus expected behavior, version, test and relevant assumptions.
