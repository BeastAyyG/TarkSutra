# Historical proof-evidence integrity gate (stage 1)

The first record describes the **original upstream Linux cat** example at released
source `249675a02b25415ae6456af04810283c08f3bc27`, not the compiler, not the new
TarkSutra decimal decoder, and not current `main`. Its scope comes from the
[pinned source claim](https://github.com/BeastAyyG/TarkSutra/blob/249675a02b25415ae6456af04810283c08f3bc27/rattle/bootstrap/recheck/claims/cat.antt)
and the actual [independent recheck job](https://github.com/BeastAyyG/TarkSutra/actions/runs/51552451077/job/159327559405).
That job independently built pinned AnTT tools, used `KERNEL=both`, compared the
source/cache printed claim/spec listings using the original checker’s equality
gates, printed two no-used-axiom listings with native
`nat,char,string` enabled, assembled a reference ELF and checked byte-exact
embedded NUL and empty input. This theorem concerns modeled IO and `may_panic=false`; model-allowed resource
aborts are not excluded, and `total=none` explicitly does not establish
termination. It does not establish a
source-to-MIR theorem, a verified compiler executable, or a hostile-compiler
sandbox. The original scripts and their [trust boundary](https://github.com/BeastAyyG/TarkSutra/blob/249675a02b25415ae6456af04810283c08f3bc27/rattle/bootstrap/recheck/README.md)
continue to apply.

## Validate

```sh
python3 -m unittest discover -s tools -p test_proof_evidence.py -v
python3 tools/proof_evidence.py evidence/cat-independent-recheck-v1.json
```

The second command selects the one checked-in record (a fixed selector, not an
arbitrary local path), relative to the trusted validator's own worktree regardless
of the current directory. Symlinked record paths are refused. The validator
checks the strict JSON against the reviewable pinned policy, rejecting duplicate,
missing, unknown or changed fields. It **does not
rehash historical generated artifacts, rerun AnTT, verify a remote attestation,
or establish semantic closure**. It reports `not-checked` for actual bytes.

Optional stronger byte checks can be requested explicitly:

```sh
python3 tools/proof_evidence.py evidence/cat-independent-recheck-v1.json \
  --source-root /absolute/path/to/exact-release-checkout
```

The source checkout must be a trusted local Git root at the exact released
commit, with no tracked diff as reported by Git, no assume-unchanged/skip-worktree or
other unexpected index flags, and the five recorded claim/recheck files must
match their exact SHA-256 digests. The job itself printed the digests of
`cat.antt` and `tests/programs/cat/specs/Lib.antt`; three additional source file
hashes were independently calculated from the pinned GitHub bytes during
record preparation. This is a **byte lock of a limited source roster**, not a
complete transitive semantic theorem/public-name lock. `source_roster_bytes`
means those five files, not a byte-by-byte rehash of the entire checkout.

If the complete historical artifact roster is separately available, also pass
`--artifact-root /absolute/path/to/artifacts`. Filenames match the keys under
`artifact_sha256`; use `producer-cat` for the original compiler-produced ELF
and `cat-rechecked` for the independently assembled reference ELF. The job
printed these hashes, but the generated proof, listing, and reference ELF are
not claimed to be distributed assets. If even one file is absent or changed,
the optional byte check fails. It never executes or downloads these files.
Neither optional check is a security sandbox for a malicious local filesystem.

The policy and manifest deliberately repeat immutable evidence values so an
accidental edit in either is refused; maintainers must independently review a
change to **both** against original primary evidence. This is not a signature,
secret-backed attestation, or substitute for branch protection. A malicious
maintainer changing the validator and record together is outside scope.

Future semantic claim locking requires actual AnTT-emitted statements and
transitive definitions, and real checker-derived positive and negative proof
results, not a line-oriented source parser or a claimed theorem-count metric.
