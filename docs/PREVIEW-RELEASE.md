# TarkSutra v0.1.0-preview.1 — तर्कसूत्र

Independent research preview based on Anthropic's Rattle. The release asset is the TarkSutra Linux x86-64 compiler, not a native Windows executable or a standalone SDK. It provides the byte-identical `tarksutra-compiler` and legacy `rattle` command names. The release workflow builds stages 0–1 from source on one runner, transfers only the digest-checked stage 1 executable using a same-run cache, replays stage 0 and builds stages 2–5 on a fresh runner, compares stages 4 and 5, checks the earlier compiler SHA-256, runs a Bazel cat sample, checks the primer, extracts the package, and runs both compiler CLI names.

## Quick start

On x86-64 Linux with AVX2, Bash, git, GCC and Bazelisk installed as `bazel` (16 GiB RAM and roughly 10 GB disk for development are recommended upstream):

```sh
git clone --branch v0.1.0-preview.1 https://github.com/BeastAyyG/TarkSutra.git
cd TarkSutra
# Download the release in a separate temporary directory; keep the source checkout clean.
download="$(mktemp -d)"
curl -fL https://github.com/BeastAyyG/TarkSutra/releases/download/v0.1.0-preview.1/tarksutra-linux-x86_64.tar.gz -o "$download/tarksutra-linux-x86_64.tar.gz"
curl -fL https://github.com/BeastAyyG/TarkSutra/releases/download/v0.1.0-preview.1/SHA256SUMS -o "$download/SHA256SUMS"
(cd "$download" && sha256sum -c SHA256SUMS && tar -xzf tarksutra-linux-x86_64.tar.gz)
mkdir -p rattle/build
install -m 755 "$download/tarksutra-linux-x86_64/rattle" rattle/build/rattle
"$download/tarksutra-linux-x86_64/tarksutra-compiler" --help
cd rattle
build/rattle --help
printf 'hello TarkSutra\n' | bazel run //tests/programs/cat
```

The first Bazel build checks the library and needs network access. Windows users may use WSL2 on an x86-64 AVX2 machine: install Ubuntu in WSL2 and clone inside its Linux filesystem. Native Windows execution has not been tested or established by this project.

## Evidence and limitations

- [First source-bootstrap and sample run](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315984), completed 2026-12-22.
- [Linux crate tests and Windows checkout](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315902).
- Built compiler SHA-256 expected from the first source run: `f4d876899f2d9836f8f09e56bfcf66f4159ca0611248b1d97a76530cc70f2a75`.
- The compiler binary itself is not formally verified; do not use this research preview for production, deployment, or verification of untrusted code. See the repository's threat model.
- This is an independent derivative. The source, LICENSE and NOTICE and additional third-party notices remain available in the exact tagged source tree. The bundle includes copied notices and build information.

The source tag and empty unpublished draft are created before expensive compilation to verify actual release permission; the tag may exist before any release assets are published. Failed jobs never publish that draft; it may require human review before a subsequent attempt. It is not evidence of a successful release on its own. The local project SDK remains experimental and must be updated and tested against this tagged source (the earlier draft pinned a previous commit). The checkpoint cache is bounded by a verified free storage cap; this does not reuse proof caches or establish a compiler theorem.
