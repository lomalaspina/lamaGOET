# Periodic Hirshfeld atom refinement

## Why a periodic interface is different

A periodic density is represented in an atom-centred basis repeated over
lattice translations and sampled in reciprocal space. Correct transfer into
Tonto requires more than atomic coordinates and an AO count. The interface
must preserve:

- crystallographic and program atom identities;
- element-specific shell definitions, contractions, normalization, and AO
  ordering;
- the unit cell and direct-lattice translations;
- overlap, density, and where required Fock/Kohn-Sham matrices;
- k points, weights, occupations, eigenvalues, and complex phases; and
- space-group covariance and site symmetry.

An apparently reasonable molecular test does not validate these contracts for
an extended solid. Off-cell density blocks can contribute strongly to bonding
while being weakly exercised in a small molecular crystal.

The lamaGOET/Tonto implementation lineage documented here was introduced as
periodic Hirshfeld atom refinement (pHAR) by
[Chu *et al.* (2026)](https://doi.org/10.1021/acs.jpclett.5c03918). That
publication is the primary citation for the pHAR method, its Crystal23--Tonto
workflow, and its published molecular and molecular-ion applications.

The calculations reported by Chu *et al.* used the then-current legacy
Crystal23 XML transfer. They predate the later corrections to basis, AO,
contraction, normalization, translation-block, and phase handling described in
this manual. Consequently, those results do not validate the corrected native
GRED interface or extended covalent periodic networks such as diamond and
silicon. Reproduction of the published calculations should select **Legacy
XML** and record the exact historical code revision; new production work
should normally use the validated native interface.

Periodic HAR using periodic electronic densities also has precedent in the
PAW-based formulation of
[Ruth, Herbst-Irmer and Stalke (2022)](https://doi.org/10.1107/S2052252522001385).
The native GRED and CP2K interfaces documented here are separate,
branch-specific lamaGOET/Tonto implementations and must be validated on their
own import contracts; neither publication by itself validates these readers.

## Crystal23 interfaces

### Interchange filenames and archived densities

Both runners publish the current interchange files as `JOBNAME.GRED`,
`JOBNAME.KRED` and `JOBNAME.XML`. Tonto inputs and subsequent archive operations
use those names. The CRYSTAL properties input is `JOBNAME.d3`. For a custom
properties deck from an older run, copy it to that name before starting HAR.
Otherwise lamaGOET creates a deck containing `CRYAPI_OUT`. Periodic XCW writes
its own `NEWK` and `CRYAPI_OUT` deck and archives it as `JOBNAME.d3`.

Each properties attempt runs in its own directory under
`.lamagoet_crystal_mpi/`. After checking the current properties output,
the runner keeps **one** verified `JOBNAME.outp.gz` in the working directory.
This replaces the previous successful listing, not the SCF output. There
is no per-cycle copy of the properties log. The launcher log is
`.lamagoet_crystal_mpi/JOBNAME.properties-wrapper.log`. Properties outputs
cannot replace the SCF's `JOBNAME.out`, `JOBNAME.f9` or `JOBNAME.f98`.
Each successful SCF listing is archived as `I.JOBNAME.out.gz`, unlike
the single rolling properties log. Automatic SCF reuse reads both the
plain and compressed cycle listings.
If an attempt fails, check the directory reported in the terminal. Older
files are not renamed or removed.

Each cycle retains verified compressed `I.JOBNAME.GRED.gz`,
`I.JOBNAME.KRED.gz` and/or `I.JOBNAME.XML.gz`, according to what was produced.
The working GRED/KRED remain readable through the last map and export.
See [archive verification and cleanup](outputs.md#crystal-density-archives-and-disk-space).
Successful gzip operations no longer print JSON records in the terminal;
verification and failure messages are unchanged. Previously archived files are
not renamed by this update. Completed-calculation reuse and its Yes/No prompt
are described in [the GUI reference](gui-reference.md#reuse-a-completed-first-qc-calculation).

### Open-shell DFT and spin locking

With **Crystal23** selected and **Multiplicity** M greater than one, the
**Crystal23 spin-lock cycles** entry appears directly below multiplicity.
Its default is 30. Both local and cluster runners insert `SPIN` inside the
`DFT` block for every selected DFT functional, and put `SPINLOCK` outside
that block in the SCF controls. For PBE0, M=5 and 30 cycles:

```text
DFT
SPIN
PBE0
END
SPINLOCK
4 30
```

The setting is applied to each newly generated HAR-cycle input, including
restart attempts. Saved options use `CRYSTAL_SPINLOCK_CYCLES`; older option
files without it default to 30. Only positive cycle counts are exposed here,
not CRYSTAL's alternative negative energy-threshold convention. Singlet DFT
inputs are unchanged. UHF also receives the lock for M>1; RHF with M>1 is
rejected with a request to select UHF or DFT rather than silently changing
the requested Hamiltonian.

The [CRYSTAL23 manual](https://www.crystal.unito.it/include/manuals/crystal23.pdf)
(SPINLOCK, pp. 128–129; SPIN, p. 140) defines the lock as the alpha-minus-beta
electron count at all k points in the **calculation cell**, not the spin of
each atom or each molecule. Its parity must match the cell electron count.
lamaGOET does not infer a magnetic ordering, multiply a molecular spin by
the number of molecules, or assign `ATOMSPIN` automatically. A centred
conventional cell may be reduced by CRYSTAL: check the actual calculation
cell and electronic occupations. Antiferromagnetic and broken-symmetry
singlets require a separate explicit magnetic specification; M=1 here
retains the existing restricted-DFT behavior.

A finite lock is an initialization constraint, not evidence that the final
state has the requested spin. The lock shifts orbital eigenvalues while
active; convergence while still locked does not establish stability after
release. Inspect the final spin and convergence, and choose suitable atomic
spin initialization where needed. This input-writing feature does not remove
Tonto's spin/import capability checks or certify a complete magnetic HAR.
The existing changed-geometry Natrolite `GUESSYMP` validation is restricted
to its closed-shell input contract. It is not extended by this option;
unsupported spin-polarized restart attempts still fall back safely to a
fresh SCF from scratch rather than reusing an unvalidated density matrix.

### Geometry-only cycle zero and restart ordering

Before the first Crystal23 SCF, both lamaGOET runners perform an isolated
`EXTPRT`/`TESTGEOM` calculation, using the geometry block of the generated
input. No basis evaluation or SCF is requested. Crystal23's machine-readable
primitive lattice, symmetry operations and atomic positions (`fort.34`, saved
by the launcher as `geometry.gui`) are retained in
`.lamagoet_crystal_cycle0/<job>.<unique suffix>/`, together with the source CIF,
input, output and validation record. These keywords are documented in the
[CRYSTAL23 manual](https://www.crystal.unito.it/include/manuals/crystal23.pdf).

The initial asymmetric-atom order is recorded by matching the generated
fractional coordinates to labels in Tonto's CIF. Subsequent Crystal inputs
retain that labelled order, even if Tonto prints the atoms in a different
order. Only complete input rows are reordered: coordinates are not rounded
or moved, and the CIF, ADPs and quantum-chemical basis are not rewritten.
Grown-fragment CIFs are permitted; their extra symmetry-related atoms do not
become additional independent input atoms. On later cycles, matching uses
only the original asymmetric-unit labels recorded at cycle zero. Added images
can coincide modulo a lattice translation and must not compete with these
original atoms. All grown atoms remain in the CIF for molecular workflows;
this selection affects only the Crystal input-order check. Missing original
labels or ambiguous original-atom geometry still cause a safe refusal.
Invalid cycle-zero geometry stops
before SCF. If a later mapping is ambiguous or legacy Tonto has renamed the
fragment, the current input is left unchanged and restart provenance is
invalidated: SCF starts afresh, with a warning, rather than guessing a mapping.
An atom-order audit is saved with each archived Crystal input.

Tonto restart CIFs contain both publication-rounded `_atom_site_fract_*`
coordinates and precise `_atom_site_Cryst_*` coordinates. The corrected native
reader uses a complete precise fractional table when present, matched by atom
label rather than table order. Standard occupancies and disorder groups are
retained; separate precise coordinate uncertainties are used when supplied.
Incomplete or duplicate precise tables are rejected. Cartesian restart CIFs
keep their existing precedence. This avoids accidentally changing a saved SCF
geometry merely by reading its matching archive CIF again.

This is a geometry export and ordering safeguard, not a conversion of the
refinement CIF into a primitive-cell CIF. The XML/GRED importers must still
map cells and symmetry-equivalent representatives on every import. It also
does not certify arbitrary `GUESSP` reuse: geometry changes can affect
integral bookkeeping even when atom order is unchanged. `USEGUESS=true`
therefore retains the separate provenance/compatibility check and falls back
to a fresh SCF when that check fails. No binary restart matrix is permuted.
The tested Natrolite PBE0/two-rank installation additionally supports guarded
`GUESSYMP` reuse of a source-bound `.f9`/reducible-density pair, with explicit
mapping checks and a logged retry with a fresh SCF from scratch for the known missing-vector refusal
before SCF. See [restart safety and its limited validation scope](gui-reference.md#restart-safety-and-validated-reuse-scopes).
Existing interrupted jobs without a cycle-zero record use the fresh-SCF
fallback. Restart their workflow from cycle zero to establish an ordering
record; do not invent one for an unverified restart.

The **Crystal23 density interface** selector offers:

### Native GRED (recommended)

lamaGOET runs Crystal23 properties and passes the formatted
`<JOBNAME>.GRED` file to Tonto. The native reader imports Crystal23's
atom-resolved periodic basis and direct-lattice density representation rather
than asking Tonto to reconstruct it from a molecular-library basis name.
CRYSTAL input keywords, basis conventions, properties, and executable limits
are defined by the
[official CRYSTAL23 manual](https://www.crystal.unito.it/include/manuals/crystal23.pdf).

This corrected the historic failure mode in which a syntactically valid XML
contained a periodic density, but Tonto reconstructed it in an incompatible AO
space, shell/contraction order, or normalization. In diamond, the direct
Crystal23 prediction was already good before atom-centred reconstruction; the
loss appeared at this import boundary. The native path preserves the external
basis and all retained off-cell blocks.

#### Collinear unrestricted GRED

The updated private Tonto reader accepts all-electron sources with either
one or two collinear spin channels. For an unrestricted source the packed
GRED density channels are **total** and **spin difference**, not alpha and
beta individually:

$$
 P=P_\alpha+P_\beta,\qquad M=P_\alpha-P_\beta,\qquad
 P_\alpha=(P+M)/2,\quad P_\beta=(P-M)/2.
$$

HAR evaluates the total charge density from $P$. The spin difference is
retained separately. GRED's two Fock channels, in contrast, are alpha and
beta; each is retained with the same atom/AO and lattice-block mapping.
Neither is exposed as a closed-shell XCW reference. This is not an
implementation of unrestricted periodic XCW or magnetic X-ray scattering.

The native import rebuilds Tonto's **active in-memory Gaussian AO basis**
from the source shells, primitive exponents and contractions. It does not
edit the on-disk Tonto basis library. The separately selected Slater
proatom library (normally Thakkar) remains in use for Hirshfeld partitioning.
Reconstructed overlap is checked against CRYSTAL; matching a basis name or
AO count is insufficient, and the overlap tolerance is not bypassed.

Selecting **Native GRED** now means GRED for every multiplicity and method;
there is **no automatic XML fallback**. An old Tonto executable may reject
two-spin input with a closed-shell-only diagnostic: update Tonto as well as
lamaGOET. A missing GRED file, ECP source, unsupported spin-channel count or
inconsistent cell mapping fails explicitly. Select **Legacy XML** only when
that compatibility path is actually intended and its source basis is matched.
The previous silent multiplicity-dependent fallback could expose a basis
ordering mismatch even though the preceding unrestricted SCF had converged.

Both density channels are tested independently, including a compensated
spin source with zero net spin but nonzero local spin density. These import
checks do not establish a physical magnetic ordering, unlocked SCF stability,
or permit an arbitrary magnetic supercell to be reduced to a smaller
diffraction cell. Existing cell-consistency and closed-shell periodic-XCW
guards remain in force. The separate restart-reuse restrictions above are
unchanged.

### Legacy XML

The XML path remains available for reproducibility and compatibility. When an
external Crystal23 basis is written as `GEN` in the `.d12`, `GEN` is **not** a
Tonto basis-library name. The **Tonto reference basis for Crystal23 HAR** must
identify the genuinely matching Tonto representation. Do not select a merely
similar named basis.

Legacy XML is also a control path for diagnosing import differences. Its
continued presence does not make it the recommended production route.

## CP2K interfaces

The CP2K panel offers:

### Native CP2K (density, overlap and Fock)

The native path reads the CP2K `.mokp` orbital/basis description and formatted
real-space density, overlap, and Kohn-Sham/Fock CSR matrices directly in Tonto.
The implemented initial contract is restricted, all-electron GAPW with a
k-point calculation and current CP2K output support. CP2K's official manual
describes GAPW as the all-electron extension of GPW and `.mokp` as the
k-resolved MO interchange containing cell, atoms, basis/AO ranges, k points,
weights, occupations, eigenvalues, and complex coefficients.

CP2K and Quickstep are described by
[Kühne *et al.* (2020)](https://doi.org/10.1063/5.0007045); the applicable
all-electron method is the
[official CP2K GAPW formulation](https://manual.cp2k.org/trunk/methods/dft/gapw.html),
and `.mokp` generation is controlled by the
[official `MO_KP` print section](https://manual.cp2k.org/trunk/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/MO_KP.html).

The Fock/Kohn-Sham matrix is not reconstructed from occupied orbitals. Tonto
validates dimensions, mirror translations, electron trace, overlap
orthonormality, and the generalized orbital equation before refinement.

### Legacy XML bridge

The Python bridge remains selectable. It is retained for older CP2K/Tonto
installations and regression comparison. Native failures are not silently
converted to XML: an incomplete native data set must stop with a diagnostic.

## Periodic HAR sequence

For each outer cycle:

1. lamaGOET writes the current crystallographic geometry in the external
   program's crystallographic cell;
2. Crystal23 or CP2K converges the periodic SCF calculation;
3. a native GRED/CSR+MOKP or legacy XML representation is produced;
4. Tonto validates and imports the exact external basis/density;
5. Tonto constructs current Hirshfeld atoms with cluster or periodic
   stockholder denominator, applies site symmetry, recalculates atomic form
   factors, and performs `ha_fit`;
6. lamaGOET prints the maximum shift/s.u. and archives the cycle; and
7. the refined crystallographic geometry starts the next periodic SCF.

The final energy listed for a cycle is the periodic energy calculated
**after** that Tonto fit at the cycle's final geometry. The reported Δenergy is
that value minus the corresponding energy of the preceding geometry.

## Crystallographic cell preservation

The refinement operates in the input crystallographic cell and asymmetric
unit. A periodic program may internally choose a primitive representation, but
the imported atoms and density must map back to the CIF cell. A change from one
independent atom to two, a reordered equivalent atom, or an unmatched label is
an interface error, not a new refinement model.

Use **Rhombohedral setting** to resolve hexagonal versus rhombohedral axes when
the CIF alone is ambiguous. **Use Hermann-Mauguin symbol** selects the supported
symbol path. **Network compound outputs** activates the intended periodic
structure handling. **Reuse previous-cycle guess** requests the Crystal23
restart path; it affects efficiency, not the model definition.

## Basis-set requirements

All-electron is necessary but not sufficient. A periodic basis must avoid
pathological near-linear dependence in the actual lattice and must be imported
without losing contractions or off-cell support.

### Built-in and external bases

The Crystal23 menu suggests periodic-optimized POB families. External Basis
Set Exchange definitions are converted to Crystal syntax by lamaGOET, including
formal shell electron charges and a single final `99 0`. The converter preserves
separate S and P shells; it must not infer an SP shell from adjacency.

External definitions originate from the
[Basis Set Exchange](https://www.basissetexchange.org/) and its published data
model ([Pritchard *et al.*, 2019](https://doi.org/10.1021/acs.jcim.9b00725)).
Archive the generated CRYSTAL/CP2K basis text and record every per-element
basis name, BSE revision/date, formatter, and lamaGOET revision. Successful
conversion establishes syntax and provenance, not periodic numerical
conditioning.

For any external basis:

- inspect the generated shell sequence and CHE values;
- confirm unit-cell neutrality in Crystal23;
- examine overlap eigenvalues and SCF conditioning;
- compare against a periodic-optimized basis; and
- demonstrate stability of structural and residual results.

`TOLINTEG=auto` uses Crystal defaults for built-in bases and a more accurate
screening tuple for external definitions. It cannot repair a fundamentally
linearly dependent basis. **LDREMO** deliberately removes low-overlap
eigenvectors and therefore changes the variational space; leave it blank unless
the basis has been diagnosed and the altered model will be documented and
validated.

For CP2K, **All-electron CP2K basis file** is parsed to populate the basis
selector. The selected basis must be all-electron and compatible with GAPW.
Converge both plane-wave cutoff and relative cutoff; an atom-centred basis alone
does not converge the auxiliary grids.

## Crystal23 advanced controls

| Control | Meaning and use |
|---|---|
| Maximum Crystal cycles | optional SCF cycle override; blank keeps the automatic/default route |
| BIPOSIZE | optional bipolar Coulomb-buffer length in words; use a value recommended by Crystal23's `GENBUD` warning |
| ILASIZE | optional ILA array dimension; it is a compile/runtime capacity control, not an accuracy parameter |
| SUPERCON | requests the Crystal23 `SUPERCON` route supported by the runner |
| SHRINK A/B | Crystal23 reciprocal-space shrinking factors; converge the k mesh for the target property |
| TOLINTEG | five integral-screening tolerances or `auto/default` |
| LDREMO | expert overlap-eigenvector removal threshold multiplier; blank disables it |

Some vendor binaries have compile-time maxima. Printing a larger ILASIZE in a
`.d12` does not make an executable compiled with a smaller maximum accept it;
use an appropriately built Crystal23 executable.

## CP2K controls

| Control | Meaning |
|---|---|
| XC functional | currently BLYP or PBE in the supported native path |
| k-point grid | three Monkhorst-Pack dimensions; converge explicitly |
| Cutoff / relative cutoff | GAPW auxiliary-grid controls in Ry; converge both |
| Maximum SCF cycles | CP2K electronic-iteration cap |
| SCF tolerance | `EPS_SCF` convergence threshold |
| Added MOs | virtual orbitals retained; `-1` requests all available for export and can be costly |
| Charge / multiplicity | unit-cell electronic state; validate supported spin restrictions |

The k mesh controls periodic sampling but does not explain a discrepancy inside
Tonto's form-factor reconstruction by itself. Separate timing of periodic SCF,
import, partition, and `Making F_pred` before attributing a slow fit to k-point
count.

## Stockholder model and site symmetry

**Finite HS atom cluster** uses the established finite stockholder denominator.
**Periodic unit-cell procrystal** sums neutral spherical proatoms over the
periodic lattice. Both partition the same imported periodic density. The
periodic choice is particularly relevant for extended networks; it does not
substitute an observed density or change Crystal23/CP2K itself.

The established `periodic` option is the neutral-proatom Hirshfeld model (H0).
H0 can nevertheless assign a non-integer
population and net partial charge to an atom because the periodic total density,
not the neutral proatom density, is being divided. Its outputs are therefore
environment-specific aspherical atom-in-crystal scattering factors, rather than
tabulated spherical integer-ion factors.
The stockholder definition originates with
[Hirshfeld (1977)](https://doi.org/10.1007/BF00549096); periodic repetition of
the procrystal is an implementation choice and does not by itself make H0 an
iterative ionic-reference model.

Do not confuse the periodic orbital basis with Tonto's stockholder-reference
library. For example, a Crystal23 input may use `POB-TZVP-REV2`; that basis is
written in the `.d12` file and the corresponding ordered basis functions and
density matrices are imported from GRED. The Tonto lines
`basis_directory=...` and `slaterbasis_name=Thakkar` select the spherical
free-atom densities used only to construct stockholder weights. `Thakkar` is
therefore not a replacement for, or reinterpretation of, `POB-TZVP-REV2`.

**Periodic Hirshfeld-I (experimental)** is the separate `periodic-hi` choice.
It iterates population-adapted neutral/+1/-1 Thakkar references inside every
partition while leaving the imported Crystal23 or CP2K source density
unchanged. The default maximum is 50 inner iterations, the fixed-point charge
tolerance is $5\times10^{-4}$ e (the convergence criterion used by Vanpoucke
*et al.*), and charge mixing is 0.5. It fails rather than
clamping when a required ion is unavailable or a charge leaves the supported
[-1,+1] interval. It may be useful for ionic crystals, but is not guaranteed to
improve refinement statistics and is not yet publication-validated. The
equations, physical interpretation, and validation requirements are given in
{doc}`principles` and {doc}`validation`.
This branch-specific implementation is based on the periodic Hirshfeld-I
fixed-point construction of
[Vanpoucke, Bultinck and Van Driessche (2013)](https://doi.org/10.1002/jcc.23088),
but its restricted reference library, mixing, failure policy, and coupling to
Tonto form factors are implementation details that require separate ionic
validation.

After partitioning, Tonto applies the crystallographic site-symmetry treatment
so an atom on a special position produces a symmetry-compatible atomic density
and form factor. Optional per-atom cube output is a direct diagnostic: inspect
bonding/lone-pair deformation and verify symmetry-equivalent directions.

## Periodic wavefunction outputs

A conventional finite-molecule WFN/WFX or NBO `.47` file cannot exactly store
an infinite Bloch wavefunction. Select **Write the final CP2K/Crystal23
wavefunction as TREXIO** for the periodic state. Crystal23 orbitals are
reconstructed from compatible periodic overlap and Fock/Kohn-Sham matrices;
CP2K orbitals come from `.mokp` with the native Fock information.

TREXIO is the interoperable container specified by
[Posenitskiy *et al.* (2023)](https://doi.org/10.1063/5.0148161) and the
[official TREXIO documentation](https://trex-coe.github.io/trexio/).
The branch-specific exporter must still be validated for AO ordering,
periodicity, complex coefficients, occupations, and electron count; choosing
TREXIO does not make a finite WFN/WFX representation exact.

The optional **finite all-electron crystal-cluster calculation** instead starts
a new finite Tonto SCF on an active region plus buffer and writes `.47`, WFN,
and WFX. It is an approximation, not a conversion. Inspect every generated
cluster, cap severed bonds only where chemically justified, and compare active
region properties over at least two buffer radii.

## Retained validation boundaries

The retained native-interface controls include:

- GRED versus XML byte/numerical equivalence for NH3, Quartz, Natrolite, and
  Diamond at matched geometry and basis;
- phase-sensitive complex-factor comparisons in centrosymmetric,
  non-centrosymmetric, and chiral cells;
- complete one-cycle `ha_fit` replays from 13,721 unmerged Diamond observations;
- native CP2K versus legacy XML final FCF/geometry/statistics for NH3
  (`R(F)=0.007280`, 81 reflections) and Diamond (`R(F)=0.005859`, 57
  reflections); and
- CP2K electron traces and generalized-eigenproblem residuals for genuinely
  complex k meshes.

These validate the tested import boundaries and regressions. They do not prove
basis/grid convergence for a new material or validate every open-shell,
functional, disorder, or relativistic case. The complete evidence and exact
numbers are in {doc}`validation`.

## Production checklist

1. Preserve the crystallographic cell and atom mapping.
2. Use the native interface unless reproducing/diagnosing the legacy path.
3. Establish basis, integral/grid, k-mesh, and SCF convergence.
4. Verify electron count, AO dimension, symmetry leakage, and phase-sensitive
   predictions.
5. Compare cluster and periodic stockholder only as a documented model test.
6. Compare against an IAM using identical observations, merge, cutoff, weights,
   scale, and extinction.
7. Archive GRED/KRED or MOKP/CSR inputs alongside all cycle results.
