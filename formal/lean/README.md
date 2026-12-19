# A.M.Y. Lean verifier image

The workspace pins every relevant input used by the formal verification runner:

- Ubuntu 24.04 ARM64 manifest digest;
- Lean 4.32.1 ARM64 archive and its release SHA-256;
- Mathlib commit `520045ab14e26149ee970e2e617ca04b09bde5d6` (`v4.32.1`);
- the exact Mathlib commit in `lakefile.toml` and in the optional image stage.

Build the low-footprint Lean core image with:

```bash
docker build --target core -t amy-lean-core:4.32.1 formal/lean
```

Build the larger, targeted Mathlib image only when Docker has adequate free space:

```bash
docker build --target mathlib -t amy-mathlib:4.32.1 formal/lean
```

The default Docker target is `core`; an unqualified build therefore cannot
accidentally download the Mathlib cache. The Mathlib stage fetches only the
dependency closure of the number-theory and normalization modules used by the
first campaign. The host-side `.lake` directory is excluded from the Docker
context so the external installation is never copied into BuildKit.

Campaign execution adds `--network=none`, a memory limit, a read-only bind mount
containing `Main.lean`, and runs:

```text
lean /work/Main.lean
```

For the Mathlib profile the command is
`lake --dir=/opt/mathlib env lean /work/Main.lean`.

The runner rejects `sorry`, `admit`, user-declared `axiom`, `unsafe`, `#eval`, IO and
system primitives before starting the container. A successful compilation proves
only the exact retained Lean declaration under the axioms reported by
`#print axioms`; it does not establish novelty or the surrounding prose claim.

`AmyFormal/Smoke.lean` is a core-Lean proof over all 24 residues. The stronger
`AmyFormal/PrimeMod24.lean` proves the universal prime statement with Mathlib.

For a host installation whose repository, artifacts, cache and temporary files all
live on an external volume, set `MATHLIB_CACHE_DIR`, `XDG_CACHE_HOME` and `TMPDIR` to
directories on that volume before running `lake update` or `lake exe cache get`.
