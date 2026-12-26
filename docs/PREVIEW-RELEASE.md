# TarkSutra v0.1.0-preview.1 — तर्कसूत्र

**[Release and assets](https://github.com/BeastAyyG/TarkSutra/releases/tag/v0.1.0-preview.1)** · [Compiler archive (Linux x86-64)](https://github.com/BeastAyyG/TarkSutra/releases/download/v0.1.0-preview.1/tarksutra-linux-x86_64.tar.gz) · [SHA256SUMS](https://github.com/BeastAyyG/TarkSutra/releases/download/v0.1.0-preview.1/SHA256SUMS)

Independent research preview based on Anthropic's Rattle. The archive contains the Linux x86-64 compiler and notices, not a standalone SDK. It provides byte-identical `tarksutra-compiler` and legacy `rattle` executables. Both support `--help`; help still says `usage: rattle`, and `--version` is not supported.

> [!WARNING]
> The compiler executable is not formally verified or security-audited. Do not use it for production, deployment or verification of untrusted code, build files, binaries or proof caches.

## Choose your platform

- **Linux x86-64 with AVX2:** published, tested compiler and first program.
- **Windows x86-64:** [WSL2 setup](#windows-wsl2) is the suggested Linux route; actual WSL2 and native Windows execution have not been validated.
- **macOS / ARM:** no compiler archive for these platforms.

## Quick start

Use a fresh directory in your Linux filesystem. Install Bash, git, GCC, curl, GNU coreutils, tar and [Bazelisk](https://github.com/bazelbuild/bazelisk) as `bazel`. Upstream recommends 16 GiB RAM and roughly 10 GB disk for development. The first Bazel build checks the libraries and needs network access.

Run the following as one Bash block. It stops on failure, checks the pinned source commit, verifies the archive and checksum file before extraction, and checks both compiler names before running them. Only its temporary download directory is removed automatically; the fresh source checkout is retained.

```bash
(
  set -euo pipefail

  if [[ "$(uname -s)" != Linux || "$(uname -m)" != x86_64 ]] ||
     ! grep -qw avx2 /proc/cpuinfo; then
    echo "Requires x86-64 Linux with AVX2." >&2
    exit 1
  fi
  if [[ -e TarkSutra || -L TarkSutra ]]; then
    echo "Use a fresh directory without a TarkSutra checkout." >&2
    exit 1
  fi

  repo=https://github.com/BeastAyyG/TarkSutra
  tag=v0.1.0-preview.1
  source_sha=249675a02b25415ae6456af04810283c08f3bc27
  archive=tarksutra-linux-x86_64.tar.gz
  archive_sha=bfd387657ce367ef78f5fecd183ecd35eee676e57f8359dd960c8613d72195ee
  manifest_sha=225a40e8c132099d4a8cf534535c326825100fa58db3420724cf411714daa0cd
  compiler_sha=f4d876899f2d9836f8f09e56bfcf66f4159ca0611248b1d97a76530cc70f2a75

  git clone --branch "$tag" "${repo}.git"
  cd TarkSutra
  test "$(git rev-parse HEAD)" = "$source_sha"

  tmp_root="$(cd "${TMPDIR:-/tmp}" && pwd -P)"
  download="$(mktemp -d "$tmp_root/tarksutra.XXXXXXXX")"
  trap 'rm -rf -- "$download"' EXIT
  base="$repo/releases/download/$tag"

  curl -fL --proto '=https' --proto-redir '=https' \
    "$base/$archive" -o "$download/$archive"
  curl -fL --proto '=https' --proto-redir '=https' \
    "$base/SHA256SUMS" -o "$download/SHA256SUMS"
  (
    cd "$download"
    printf '%s  %s\n' "$archive_sha" "$archive" | sha256sum -c -
    printf '%s  SHA256SUMS\n' "$manifest_sha" | sha256sum -c -
    sha256sum -c SHA256SUMS
    tar -xzf "$archive"
    cd tarksutra-linux-x86_64
    printf '%s  rattle\n' "$compiler_sha" | sha256sum -c -
    cmp rattle tarksutra-compiler
  )

  bundle="$download/tarksutra-linux-x86_64"
  mkdir -p rattle/build
  install -m 755 "$bundle/rattle" rattle/build/rattle
  "$bundle/tarksutra-compiler" --help

  cd rattle
  build/rattle --help
  printf 'hello TarkSutra\n' | bazel run //tests/programs/cat \
    > "$download/hello.actual"
  printf 'hello TarkSutra\n' > "$download/hello.expected"
  cmp "$download/hello.expected" "$download/hello.actual"
  cat "$download/hello.actual"
)
```

The final program output should be:

```text
hello TarkSutra
```

Checksum matching checks the documented bytes; it is not a signature, independent compiler proof or security audit. If a step fails, stop and investigate rather than bypassing a check.

### Windows WSL2

On a supported Windows x86-64 machine, follow [Microsoft's WSL installation guide](https://learn.microsoft.com/windows/wsl/install). If WSL is not installed, run in an elevated PowerShell and restart when prompted:

```powershell
wsl --install -d Ubuntu
```

Check the installed Ubuntu distribution is version 2:

```powershell
wsl -l -v
```

Open Ubuntu, then check in Bash:

```bash
test "$(uname -m)" = x86_64
grep -qw avx2 /proc/cpuinfo
```

If both checks pass, install the quickstart prerequisites and use the Linux steps in Ubuntu's own filesystem (for example, under `~/`). These are WSL2 setup instructions, **not** evidence that WSL2 or native Windows compiler execution was tested.

## Managed projects

The [managed project SDK](LOCAL-SDK.md) is available from current main and requires Python 3.11+, the exact published toolchain in a separate clean checkout and Bazelisk. It is not part of the preview compiler archive. Use the SDK guide for its own dedicated toolchain setup; do not repurpose a quickstart checkout with generated or ignored build files.

## Evidence and limitations

- [Published preview release run](https://github.com/BeastAyyG/TarkSutra/actions/runs/51267354067): stages 0–1 built on one runner; only the digest-checked stage 1 executable transferred via same-run cache; stages 2–5 on a fresh runner; stages 4 and 5 compared; compiler SHA-256 matched; Bazel cat sample, primer, extraction and both CLI names checked. The cache does not reuse proof caches or establish a compiler theorem.
- [First source-bootstrap and sample run](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315984), completed 2026-12-22.
- [Linux crate tests and Windows checkout](https://github.com/BeastAyyG/TarkSutra/actions/runs/51047315902). A Windows checkout is not a native Windows compiler run.
- The source tag is pinned to `249675a02b25415ae6456af04810283c08f3bc27`. The tag may exist before assets are published in future release attempts; only an actual published release plus matching assets establishes download availability.
- The compiler executable itself is not formally verified. Read the [threat model](../rattle/docs/THREAT_MODEL.md) before use.
- This is an independent derivative. The source, LICENSE, NOTICE and additional third-party notices remain available in the exact tagged source tree. The bundle includes copied notices and build information.
