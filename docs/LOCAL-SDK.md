# TarkSutra project SDK (managed preview)

The original compiler uses Bazel. This independent SDK adds a small, fail-closed project workflow without requiring developers to write Bazel files manually. The upstream external-project fixture and rule architecture are retained with Apache-2.0 attribution.

**The managed SDK on main pins the published compiler preview, not an arbitrary main compiler.** With v0.1.0-preview.1 published, follow the preview installation instructions in a separate dedicated toolchain checkout at `249675a02b25415ae6456af04810283c08f3bc27` with the installed compiler matching the documented SHA-256. The dedicated checkout must have no untracked or ignored files except rattle/build/rattle (keep the downloaded archive and Bazel outputs elsewhere). Install Python 3.11+ and Bazelisk as bazel. Linux x86-64 AVX2 and upstream build resources are required.

From a separate checkout of current main (the [SDK was merged in PR #11](https://github.com/BeastAyyG/TarkSutra/pull/11)):

```sh
SDK="$PWD/tools/tarksutra.py"
TOOLCHAIN=/path/to/exact-preview-checkout
cd /tmp
python3 "$SDK" new example
# Edit example/src/main.rt as desired.
python3 "$SDK" check example --toolchain "$TOOLCHAIN" --output example-check
python3 "$SDK" build example --toolchain "$TOOLCHAIN" --output example-build
python3 "$SDK" run example --toolchain "$TOOLCHAIN" --output example-run
```

`--jobs` accepts only 1, 2, 4 or 8 (default 2) to bound build parallelism. The output path must not exist and must be outside the project and dedicated toolchain. Each invocation creates a fresh private-in-scope Bazel root, generates an external module against the pinned toolchain, checks Bazel 9.3.1, stages a fixed `proofs/Lib.antt` importing the pinned upstream `auto` as `default_tactic`, and builds the fixed target with `checked=off` (actual proof-producing build, not `--unproved` or trusted released proof blobs). `check` does the same proof-producing build in this initial version; it is not a faster syntax checker. `run` executes only the artifact produced by that invocation. `run` starts the managed executable with no forwarded arguments. A developer may manually invoke the built executable with arguments in a trusted local environment; typed and validated program argument forwarding is future SDK scope. Inspect the generated `report.json` and `program` in the output folder.

Managed v1 intentionally accepts a single src/main.rt and exact TarkSutra.toml only. Generated build files are kept outside project source, and user-supplied build/proof files, symlinks and alternate manifests are rejected. The staged default tactic attempts to discharge open goals with the original checked proof engine. It is not an axiom, does not bypass checks, and cannot prove every valid contract; custom proofs are not yet supported. The report records the digest of the generated proof file. It is not a sandbox for malicious programs/projects/toolchains; it trusts the local environment and dependency sources. A successful report identifies a checked build, not a proof of the compiler executable nor security certification. With `--lockfile_mode=off` the pin is not a full transitive dependency graph lock. Package resolution, multiple crates, lockfiles for dependency reproducibility, IDE integration, installer, native Windows and Hindi syntax are future scope. Raw legacy compiler commands remain unchanged.

## Verification status

The [real public-release acceptance run 51439962414](https://github.com/BeastAyyG/TarkSutra/actions/runs/51439962414) passed its public-release preflight and all three Linux x86-64 cases (positive, negative and exact quickstart output). The [unit run 51439962349](https://github.com/BeastAyyG/TarkSutra/actions/runs/51439962349) passed 17 mocked dispatcher tests; those are not compiler or proof tests. Acceptance requires a real fresh build of the external project using the exact published compiler, run exit 0 and empty stdout, a proof-required well-typed but invalid contract fixture rejected, and reports inspected. Run `python3 -m unittest discover -s tools -p test_tarksutra.py -v` for SDK tests. Real proof acceptance runs only against a published release. The `TarkSutra SDK real release acceptance` pull-request workflow deliberately fails its release-metadata preflight on a missing or non-published release (read-only repository token, no redirects). Public binary availability is independently required by each real matrix job's unauthenticated download and pinned archive SHA-256 check. For a new release or SDK change, rerun that workflow (all jobs); all three matrix cases must pass, not merely setup or syntax checks. The `quickstart` case independently installs the public archive into a fresh checkout of the pinned release tag, runs both compiler names with `--help`, then executes exactly the documented `printf 'hello TarkSutra\n' | bazel run //tests/programs/cat` from the released source's `rattle/` directory and compares stdout byte for byte with `hello TarkSutra` followed by a newline. This is a Linux x86-64 acceptance check, not a WSL2 or native Windows test. The positive run also tests refusal to reuse a prior successful output after source changes. The negative must give an exact identity proof-goal refusal (compiler `sources.rt`, `Error::TacticFailed`; missing `proofs/` answers alone are not sufficient) and leave no published executable or success report fields. The two SDK jobs use separately fresh proof output roots and a public unauthenticated download, with the exact tag, archive checksum and compiler SHA independently checked. To reproduce after installing the compiler in the clean pinned toolchain checkout, run `python3 tools/sdk_acceptance.py --toolchain /path/to/toolchain --scratch /tmp/sdk-positive --case positive` (then `--scratch /tmp/sdk-negative --case negative`). Both scratch paths must not already exist.

The real positive/negative proof twin after publication is the following (then change only the function body from `{ x }` to `{ 0 }`; rejection must concern proof obligations, not parsing):

```rust
#[total]
fn identity(x: u8) -> u8
    ensures { result ≡ x }
{ x }

fn main() { let _ = identity(1); }
```
