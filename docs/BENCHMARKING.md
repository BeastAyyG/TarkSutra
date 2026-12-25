# TarkSutra benchmark baseline

The benchmark harness implements issue [#5](https://github.com/BeastAyyG/TarkSutra/issues/5). It executes real upstream examples using the compiler released from our independently reproduced source build, rather than publishing upstream benchmark numbers as our own.

- **Expression compiler:** compiles a fixed expression into a Linux ELF and executes it, requiring byte-identical output `-21\n`. After the timed baseline, a separate untimed differential roster covers all eight operations over signed-64 boundary operands, 64 deterministic composed expressions, and 10 invalid driver inputs. The published source defines 13 constants, 26 unary, 1,014 binary, 64 composed valid cases (1,117 actual generated ELF executions in a passing run), plus 10 malformed-input refusal cases. No new runtime success claim until the real release-artifact run completes.
- **Zlib (faster variant):** compresses a fixed deterministic mixed payload, verifies exact round-trip, checks that Python can decode our result and our decoder can read Python's result.
- **External module:** separately builds and executes the actual external Bazel fixture in `rattle/tests/outside`; expected exit 0 and no stdout, not merely analysis success.

The Python standard-library harness validates exact compiler SHA-256 and source commit, rejects dirty tracked source, runs with an isolated Bazel output root and repository-pinned version, records system/platform, input SHA, tool SHA, executable SHA, complete raw timing samples and medians, and leaves explicit failed status if correctness fails. Build flags use `checked=off` to recheck instead of relying on published proof files, not `--unproved`. Only trusted, fixed upstream examples are used; see the project's security policy.

## Reproduce

Install the exact released Linux x86-64 compiler into a fresh clone of its tag as in [preview instructions](PREVIEW-RELEASE.md). Use Python 3.11+ and Bazelisk as `bazel`. In the tooling checkout:

```sh
python3 -m unittest discover -s tools -p test_benchmark_preview.py -v
python3 tools/benchmark_preview.py \
  --repo /absolute/path/to/release/source \
  --suite exprc \
  --output /tmp/tarksutra-exprc-trial1 \
  --source-commit "$(git -C /absolute/path/to/release/source rev-parse HEAD)" \
  --compiler-sha256 f4d876899f2d9836f8f09e56bfcf66f4159ca0611248b1d97a76530cc70f2a75 \
  --jobs 2 --repeats 5
```

For `exprc`, the additional `exprc_runtime_oracle` report is separate from the unchanged fixed-input timing samples. Its independent Python arbitrary-precision oracle reduces each operation modulo 2^64 and formats signed decimal newline. Each positive case requires a new x86-64 ELF, execution exit 0, byte-exact stdout, and no compiler or generated-program stderr. Bad syntax must compile with exit 1, emit no executable bytes and emit the exact documented usage stderr; this tests the driver empirically, not its functional proof. `exprc-corpus-manifest.json` freezes all inputs/expected outputs, `exprc-corpus-results.jsonl` records exact per-case exits, output and ELF hashes, and the summary records counts, hashes and first failure. A mismatch or the 180-second corpus wall-clock budget fails the benchmark, stops further cases, and leaves evidence; each child is also bounded by the smaller of its run timeout and remaining corpus budget. The generated programs are trusted fixed test workloads using the exact published compiler; not arbitrary hostile programs. Child stdout/stderr are PIPE-captured; the time budget is not a memory/output sandbox.

Repeat with `--suite zlib` and a unique output directory. The output report and logs remain on the machine. CI prints reports to public Actions logs rather than using paid artifact retention. The external module command is `bazel run --define=checked=off :program` from its directory after installing the compiler.

## Interpretation and limits

- Fresh output root = isolated Bazel build state, not a globally cold machine; includes tool setup and any downloads. Warm = same root without edits, not edited incremental compilation. Runtime wall time includes process launch and transfer. Do not compare them with different upstream workloads.
- Use at least three independent runs on equivalent hardware with identical input hashes and tool versions before comparing candidate performance. Report individual timings and median; collect peak memory only with process-tree/cgroup measurement (timing only the Bazel client misses its server).
- The examples have upstream formal theorem statements with assumptions. Running them and checking outputs is not a security audit, independent proof of the compiler executable or a complete benchmark suite.
- Native WSL2, ray tracer and editor/LSP diagnostics are subsequent work. No numerical performance claim until real CI runs succeed, and failed/timed-out jobs remain explicit.

[Verified-example benchmark workflow](https://github.com/BeastAyyG/TarkSutra/actions/workflows/benchmark-preview.yml).
