# Code for the cutoff-$26$ meander bound

This repository contains the code that certified the upper bound

$$
\mu\leq\frac{200069}{15625}=12.804416
$$

for the meander growth constant $\mu=\lim_{n\to\infty}M_n^{1/n}$, where $M_n$
is the number of closed meanders with $2n$ crossings.

- Note: <https://www.math.utah.edu/~earnshaw/notes/cutoff-26-meander-bound/>
- Release, with the input family, certificate and verification kit:
  <https://www.math.utah.edu/~earnshaw/downloads/meanders/cutoff26/v1/>

## What is here

The certificate was produced and checked by a frozen set of $45$ source files,
pinned by SHA-256 in `verification/source-files.json` inside the release's
verification kit. This repository is a **byte-identical subset** of that frozen
source: the $28$ files the verification route actually uses, and the wrapper
used to generate the input family. No file under `src/`, `tools/` or `data/`
has been edited, so the certificate applies to exactly this code.
`FROZEN-SUBSET.json` lists every frozen file here with its hash, and each
omitted file with the reason it was left out. The omitted files are mostly
CHPC/Slurm job scripts and campaign orchestration.

| Path | Contents |
|---|---|
| `src/meanders/` | The library: word families, overlap graphs, exact interval arithmetic, the grouped linear system and its certified solves, the sharded audit, and the staged run with its resource guards. Pure Python standard library; no third-party packages. |
| `src/meanders/data/cluster_family14.json` | The cutoff-$14$ input family, for the pilot below. |
| `data/growth_bound_cutoff{12,14,24}.json` | Earlier certificates. The cutoff-$24$ one is the prefix certificate for the cutoff-$26$ audit. |
| `tools/family_bundle.py` | Restores the cutoff-$26$ family from the release's compressed parts. |
| `tools/audit_word_shards.py` | Fingerprints the family and runs the sharded word audit. |
| `tools/staged_growth.py` | Initialization and the four numerical stages. |
| `tools/export_growth_family.cpp`, `tools/check_growth_family.py` | Family generation (see below). |
| `scripts/` | New helpers, not part of the frozen source: `check_frozen_subset.py`, the stage scripts in `scripts/verify/`, and `pilot14.sh`. |

## Check the provenance

```bash
python3 scripts/check_frozen_subset.py
```

To tie the files to the release itself, download and extract the verification
kit (`meanders-cutoff26-verification-public-v5.tar.gz`) and run

```bash
python3 scripts/check_frozen_subset.py --kit-manifest verification/source-files.json
```

This checks the kit manifest against its pinned hash, then checks every frozen
file here against that manifest.

## Run the cutoff-$14$ pilot

```bash
scripts/pilot14.sh /path/to/new/work-directory
```

The pilot runs every stage script below at cutoff $14$, in one process:

1. It fingerprints the packaged family and audits it against the cutoff-$12$
   prefix certificate.
2. It recomputes the four numerical stages.
3. It requires the result to equal the archived cutoff-$14$ certificate,
   $\mu\leq12.925273$.

It takes about a minute and well under $1$ GiB of memory. It exercises the
same code and scripts as the cutoff-$26$ route; it does not verify the
cutoff-$26$ bound. The original runs used CPython $3.14.5$; the pilot has been
tested on CPython $3.12.3$. Set `PYTHON` to choose an interpreter.

## Verify the cutoff-$26$ bound

The verification guide is authoritative:
<https://www.math.utah.edu/~earnshaw/notes/cutoff-26-meander-bound/verification.html>.
It is also included in the kit as `verification/verification.md`. The scripts
in `scripts/verify/` transcribe it, one script per step, with the same pins,
resource stops and checks. Read the guide before launching anything.

The full route is cluster-scale. Restoring the family needs $7.23$ GiB. The
audit takes eight single-CPU slots of up to $64$ hours. Each numerical stage
needs up to $320$ GiB of memory and up to $60$ hours. Run each step below in
its own allocation, using whatever scheduler you have; the scripts do not
submit jobs.

First, in a release directory, download the five release files, check them
and extract the family and the kit, as the guide's first section describes.
That directory must contain `bundle/` and `verification/`. Then, with `PYTHON`
set to CPython $3.14.5$ and `WORK` a new directory on scratch:

| Step | Command | Allocation |
|---|---|---|
| 1 | `scripts/verify/setup.sh "$WORK" RELEASE_DIR` | small |
| 2 | `scripts/verify/prepare.sh "$WORK"` | $4$ GiB, $2$ hours |
| 3 | `scripts/verify/audit-slot.sh "$WORK" SLOT` for each `SLOT` from $0$ to $7$ | $4$ GiB, $64$ hours each |
| 4 | `scripts/verify/reduce.sh "$WORK"` | $4$ GiB, $9$ hours |
| 5 | `scripts/verify/init.sh "$WORK"` | $320$ GiB, $36$ hours |
| 6 | `scripts/verify/stage.sh "$WORK" STAGE` for `setup`, `cluster`, `majorant`, `majorant_derivative`, in order | $320$ GiB, $36$ hours for `setup` and $60$ hours for each solve |
| 7 | `scripts/verify/final-check.sh "$WORK"` | enough memory to load the checkpoints |

Every step does the following:
- It checks the pins before and after its commands.
- It refuses to overwrite an existing log.
- It records the values later steps need (`AUDIT_SHA256`, `RUN_SHA256`) in
  `$WORK/pins.env`.
- Before each solve, `stage.sh` applies the guide's planning gate.
- Step 7 requires the recomputed record to equal the pinned certificate.

Step 2 restores the family into
`src/meanders/data/cluster_family26.json`, where the code expects it.

The scripts differ from the guide in one respect. The guide checks all $45$
frozen files in the kit's `source/` tree. The scripts run from this repository
and check its $28$ frozen files against the kit's manifest. The other $17$
files are not used by this route.

At cutoff $14$, the scripts have been tested end to end through the pilot. At
cutoff $26$, they have not been run: their pins were checked against the
release files, but not their resource stops or the cutoff-$26$ setup.

## Generate the input family

The release supplies the cutoff-$26$ input family
($224356801$ representative words and $5564606$ primitive jumps), so
verification does not need this step. To regenerate it, you need the generator
`meander_upper.cpp` by Caroppo, Da Lozzo, Di Battista and Vihrovs:

- software, Zenodo (2026): [doi:10.5281/zenodo.23102167](https://doi.org/10.5281/zenodo.23102167);
- paper: arXiv:2610.11944.

That code is not part of this repository and is not covered by its licenses.
The family was generated from the file with SHA-256
`d81895ca308863e7ad4dca4ab24df4f77e2199247592fed6cd06e007824d6d96`.
We have not checked whether the copy on Zenodo has exactly these bytes; check
before compiling:

```bash
echo "d81895ca308863e7ad4dca4ab24df4f77e2199247592fed6cd06e007824d6d96  meander_upper.cpp" | sha256sum -c -
c++ -O3 -std=c++17 -pthread "-DMEANDER_SOURCE=\"$PWD/meander_upper.cpp\"" \
    tools/export_growth_family.cpp -o export_growth_family
./export_growth_family 10 cluster_family10.json --abort-mib 960 --max-seconds 600
PYTHONPATH=src python3 tools/check_growth_family.py --cutoff 10 \
    --family cluster_family10.json --profile family10.json
./export_growth_family 26 cluster_family26.json --abort-mib 57344 --max-seconds 129000
```

The wrapper exports only combinatorial data. It runs no cluster solve or
floating-point root search. The cutoff-$26$ command above stops itself at
$56$ GiB of memory or $129000$ seconds (about $36$ hours).
Compare the regenerated family with the released one by its fingerprint
(`tools/audit_word_shards.py fingerprint`), as the verification guide does.

## Licenses

| What | License |
|---|---|
| Lab-owned code: frozen `.py` and `.cpp` files and the new `scripts/` | MIT, [`LICENSE`](LICENSE) |
| Lab-owned data: the JSON families and certificates; this README | CC BY 4.0, [`LICENSE-CC-BY-4.0-NOTICE.txt`](LICENSE-CC-BY-4.0-NOTICE.txt) |

Both grants cover lab-owned contributions only. The per-file scopes are in
`FROZEN-SUBSET.json`; the complete inventory is `verification/LICENSE-INVENTORY.json`
in the verification kit. They do not cover the external generator, Python, or
other dependencies.

## Citing

Cite the note above and, for the input family, Caroppo, Da Lozzo, Di Battista
and Vihrovs (arXiv:2610.11944; doi:10.5281/zenodo.23102167).
