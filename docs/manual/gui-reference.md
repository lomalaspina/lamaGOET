# Graphical interface reference

The Qt interface is an input editor and monitor. It does not calculate a
wavefunction or fit a structure itself. Every save writes a complete
`job_options.txt`, including explicit defaults for controls hidden by the
selected program. Hidden does not mean omitted.

## HAR tab: job and input

| Interface entry | `job_options.txt` key | Meaning / visibility |
|---|---|---|
| Job name | `JOBNAME` | one-word base name for inputs, outputs, cycle directories, and `.lst` |
| SCF program | `SCFCALCPROG` | selects Tonto, Gaussian, ORCA, OCC, ELMOdb, CP2K, Crystal23, or SCCC optimization route |
| CIF or PDB | `CIF` | starting structure; CIF is required for crystallographic symmetry/cell workflows |
| Complete molecule(s) in CIF with Tonto | `COMPLETESTRUCT` | use Tonto `defragment` during the run; distinct from manual viewer growth |
| Load precise ADPs and coordinates from a CIF | `INITADP`, `INITADPFILE` | ELMOdb-only initial-parameter source |
| Reflection file | `HKL` | hidden for Gaussian/ORCA SCCC optimizations |
| Write header | `WRITEHEADER` | create a Tonto-formatted runtime reflection file while leaving the supplied HKL unchanged |
| on F / on F² | `ONF`, `ONF2` | declared observation type when header writing is enabled |
| MERG code | `MERGCODE` | SHELXL-compatible merging rule 0–4; live explanation appears below the selector |
| Method | `METHOD` | editable program-specific electronic method; hidden for CP2K, which has a dedicated functional |
| Basis set | `BASISSETG` or `BASISSETT` | editable program-specific basis; Crystal23 retains this field; CP2K uses its own basis selector |
| Extra Gaussian keywords | `EXTRAKEY` | literal route additions for Gaussian and Gaussian SCCC only |

The method/basis menus close after selection and change when the program
changes. The text remains editable for expert keywords, but unsupported text
is not automatically validated by Tonto.

When header writing is enabled for a raw SHELX HKL file, lamaGOET accepts both
whitespace-separated records and the fixed-width `4,4,4,8,8` layout in which
the `l` and intensity fields can touch. Conversion stops at the `0 0 0`
terminator and writes `JOBNAME.tonto_runtime.hkl`; the user's source HKL is
never rewritten. A file that already contains a Tonto `reflection_data` header
is used unchanged.

## External/custom basis definition

| Entry | Key/file | Meaning |
|---|---|---|
| Input external basis set manually | `GAUSGEN` | stage a program-specific custom basis |
| Basis path | program-specific `basis_gen*` | `basis_gen.txt` for Gaussian/ORCA/Crystal23/CP2K, `basis_gen.json` for OCC, and native library `basis_gen` for Tonto |
| Load file | file action | select an existing definition |
| Edit definition | file action | open/edit the staged text definition |
| Basis Set Exchange | file action | choose an all-electron basis per element and render the selected Gaussian, ORCA, OCC, Tonto, Crystal23, or CP2K syntax; hidden for ELMOdb |
| Tonto reference basis for Crystal23 HAR | `CRYSTAL_TONTO_BASIS_NAME` | legacy XML only; exact matching Tonto basis, never the literal Crystal `GEN` keyword |
| Manual DKH-basis confirmation | `DKH_BASIS_CONFIRMED` | Gaussian DKH safeguard for an expert-supplied all-electron, DKH-optimized basis whose name cannot be verified automatically |

For periodic programs the orange warning is intentional: a basis can be
all-electron yet unusable because diffuse periodic replicas become linearly
dependent. Basis Set Exchange conversion guarantees syntax and element
coverage, not periodic conditioning.

The element menus are filtered through the formatter for the selected
program. A basis that cannot be represented for that element is therefore not
offered. This validates conversion, not SCF convergence or suitability for a
particular charge state, lattice, or relativistic Hamiltonian.

Basis metadata and element coverage come from the [Basis Set
Exchange](https://www.basissetexchange.org/) and its published data model
([Pritchard *et al.*,
2019](https://doi.org/10.1021/acs.jcim.9b00725)); lamaGOET's program-specific
rendering and periodic suitability checks remain separate responsibilities.

## Gaussian options

| Entry | Key | Meaning |
|---|---|---|
| Use Grimme dispersion (GD3BJ) | `GAUSSEMPDISP` | add the supported Gaussian empirical-dispersion route |
| Use relativistic method | `GAUSSREL` | activate the runner's supported scalar-relativistic Gaussian input |

These controls are visible only for Gaussian; they are not Tonto experimental
dispersion or generic controls for another program. The empirical option is
the D3 correction with Becke--Johnson damping described by [Grimme *et al.*
(2010)](https://doi.org/10.1063/1.3382344) and [Grimme, Ehrlich and Goerigk
(2011)](https://doi.org/10.1002/jcc.21759). The scalar-relativistic option uses
the Douglas--Kroll--Hess family ([Douglas and Kroll,
1974](https://doi.org/10.1016/0003-4916(74)90333-9); [Hess,
1986](https://doi.org/10.1103/PhysRevA.33.3742)) and therefore requires a
compatible all-electron basis.

## Charge, spin, resources, and convergence

| Entry | Key | Meaning |
|---|---|---|
| Charge | `CHARGE` | finite-fragment charge; also copied to CP2K cell charge |
| Multiplicity | `MULTIPLICITY` | spin multiplicity; also copied to CP2K cell multiplicity; for Crystal23 M > 1 requests unrestricted DFT with cell spin difference M−1 |
| Crystal23 spin-lock cycles | `CRYSTAL_SPINLOCK_CYCLES` | appears immediately below multiplicity only for Crystal23 and M > 1; default 30; see [spin-lock limitations](periodic-har.md#open-shell-dft-and-spin-locking) |
| Wavelength | `WAVE` | diffraction wavelength in Å; opening a CIF adopts its `_diffrn_radiation_wavelength`, while reopening saved options preserves the explicitly saved value |
| Significance cutoff | `FCUT` | before merging, applies as $F/u(F)$ for an $F$ target or $I/u(I)$ for an $F^2$ target with inverse-sigma weighting; SHELXL WGHT instead fits all merged observations and reports the conventional `gt` subset at $I>2u(I)$ |
| SCF processors | `NUMPROC` | external electronic-structure process/thread count; selects parallel Crystal driver when >1 |
| Tonto processors | `NUMPROCTONTO` | Tonto parallel process count |
| Maximum shift/s.u. | `CONVTOL` | main structural HAR convergence criterion |
| Maximum HAR cycles | `MAXCYCLE` | outer-cycle safety cap |
| SCF memory | `MEM` | external-program memory string |
| PBS memory per processor | `MEMPBS` | cluster resource request |
| Notification email | `EMAIL` | cluster GUI only |

## Crystal23 structure options

These entries appear only for Crystal23. Interface, LDREMO, and the other
expert Crystal controls are grouped on **Advanced HAR**.

| Entry | Key | Meaning |
|---|---|---|
| Use Hermann-Mauguin symbol | `USEHMSYM` | use the supported symbol-based structure route |
| Network compound outputs | `DEFRAGNETW` | activate outputs/geometry handling for extended networks |
| Reuse previous-cycle guess | `USEGUESS` | request reuse of the preceding periodic SCF state, subject to restart compatibility checks |
| Rhombohedral setting | `CRYSTAL_SETTING` | automatic, hexagonal axes, or rhombohedral axes |
| Integral screening (TOLINTEG) | `CRYSTAL_TOLINTEG` | `auto`, default, or explicit five integers |
| SCF energy (TOLDEE) | `CRYSTAL_TOLDEE` | total-energy threshold 10⁻ⁿ hartree; default n = 7, larger is tighter |
| Crystal23 density interface | `LAMAGOET_CRYSTAL_DENSITY_INTERFACE` | native GRED (recommended) or legacy XML |
| Overlap-eigenvector removal | `CRYSTAL_LDREMO` | expert LDREMO integer; blank disables it |

TOLINTEG and TOLDEE share the row immediately below **Rhombohedral setting**.
TOLDEE controls the CRYSTAL SCF, not the structural or outer HAR convergence
criteria. Both local and cluster runners use the saved `CRYSTAL_TOLDEE`;
older options without it retain lamaGOET's previous value of 7. Excessively
tight thresholds may be unattainable. See the SCF TOLDEE entry in the
[CRYSTAL23 manual](https://www.crystal.unito.it/include/manuals/crystal23.pdf).

On opening a window or selecting an SCF program, the setup panel is sized
from the controls' actual width. The divider remains freely draggable; narrow
screens retain horizontal scrolling rather than hiding controls.

(restart-safety-and-validated-natrolite-reuse)=
### Restart safety and validated reuse scopes

`USEGUESS` is a request, not an instruction to reuse an arbitrary `.f9` file.
CRYSTAL's `GUESSP` requires compatible symmetry and atom, shell and basis-function
ordering; the program does not establish the old-to-new atom correspondence.
Even a geometry change with unchanged atom order can change integral-distribution
indexing. See `GUESSP` and `FIXINDEX` in the
[CRYSTAL23 manual](https://www.crystal.unito.it/include/manuals/crystal23.pdf).

For unchanged inputs, lamaGOET retains the checksum- and provenance-guarded
`GUESSP` route. The complete ordered input must match, apart from title,
whitespace and the `GUESSP` keyword.

For changed geometries, a separate, narrowly validated **GUESSYMP** route has
three supported scopes:

- The tested closed-shell Natrolite PBE0 setup, using **two MPI ranks**.
- The tested tetragonal Ni/V-phosphate unrestricted PBE0 setup, using **one
  serial process**: space group 87, cell $a=6.24660$, $c=13.30489$ Angstrom,
  `POB-TZVP-REV2`, `SHRINK 4 4`, `TOLINTEG 8 8 8 8 16`, `TOLDEE 9`, and
  `SPINLOCK 4 30`. Its source has 27 primitive-cell atoms, 206 shells,
  464 basis functions, 224 electrons and alpha-minus-beta population 4.
- The tested tetragonal Co/V-phosphate unrestricted PBE0 setup, also using
  **one serial process**: space group 87, cell $a=6.25550$, $c=13.38984$
  Angstrom, the same basis/shrink/integral/energy settings as above, and
  `SPINLOCK 5 30`. Its source has 27 primitive-cell atoms, 206 shells,
  464 basis functions, 223 electrons and alpha-minus-beta population 5.

Each scope requires the exact validated cell, space group, ordered elements,
basis and SCF settings, and the validated CRYSTAL23 v1.0.1 Linux binaries and
launcher. This is not a general permission to reuse arbitrary Crystal
wavefunctions or run at an untested processor count. Different settings or
installations instead use a fresh SCF from scratch, without the previous
wavefunction. The executable
directory must come from the configured installation environment
(`CRY23_EXEDIR`), not a guessed directory.

With **Reuse previous-cycle guess** enabled, a successfully completed supported
SCF is bound to its input, effective geometry, atom labels and `.f9` checksum.
A small, density-only properties calculation prepares the matching reducible
density (`fort.13`); this is not another SCF. For the next supported geometry,
lamaGOET verifies both files, unchanged labels/order, cell, basis, symmetry-site
multiplicities and runtime. It stages a private matching pair and submits
`GUESSYMP` plus `SAVEPRED`, retaining the destination's ordinary integral
classification. CRYSTAL's initial mapping report and final geometry and SCF
completion must pass explicit checks. No binary density matrix is permuted.

The two tested small Natrolite updates each required **3 SCF cycles instead of
11** for their saved fresh SCFs from scratch. Final energy differences were
$8.00\times10^{-10}$ and $9.91\times10^{-11}$ hartree; density and precise
structure-factor comparisons also passed the predeclared tolerances. These
tests support this scoped acceleration, not a guarantee for every geometry.
The larger tested LM update was refused by CRYSTAL with `PGGP: G-VECTOR NOT
FOUND IN PREVIOUS DENSITY MATRIX` **before any SCF iteration**.

For the serial Ni/V unrestricted case, an unchanged-geometry restart took 2 SCF
iterations versus 23 in the saved calculation started from scratch. A small changed-geometry
step took 5 versus 24. Both charge and spin normalization, charge/spin structure
factors, and total/alpha/beta/spin density comparisons were checked. The larger
tested step (about 0.115 Angstrom maximum displacement) instead encountered the
pre-SCF missing-vector refusal; it is **not** a successful restart reference.

Reference accuracy matters in interpreting the small-step test. Its original
comparison to the saved `TOLDEE 9` fresh-SCF result missed the spin-density limit
($1.56\times10^{-6}$ relative L2, limit $10^{-6}$). An independent continuation
of that wavefunction at the same accuracy did not fully resolve this.
Tightening **only the diagnostic calculations** to `TOLDEE 11` made the two
independent starting densities agree within the original limits; the saved
fresh-SCF reference itself shifted by $1.24\times10^{-6}$ in spin-density relative
L2. The **original, unchanged `TOLDEE 9` restart result** then agreed with the
independently improved fresh-SCF reference: spin-density relative L2
$5.45\times10^{-7}$, with all other density channels and both factor sets also
passing. The original failed comparisons remain recorded. No acceptance
tolerance was relaxed, no failed reference was relabelled as passing, and
lamaGOET does **not** silently increase the user's `TOLDEE` setting. Energy
convergence alone is not a certificate of a more stringent density accuracy.

For Co/V, an unchanged-geometry control and the saved HAR cycle-8-to-9
geometry change passed the same original gates without tightening the reference
or relaxing acceptance criteria. The changed-geometry restart mapped all
13,389 destination lattice vectors; its energy differed from the saved
fresh-SCF result by $1.00\times10^{-9}$ hartree. Total, spin, alpha and beta
density relative L2 errors were at most $7.88\times10^{-7}$, and both charge
and spin factor checks passed. In contrast, cycle 7 to 8 was refused before
SCF because only 13,388 of 13,389 required vectors mapped. Consecutive HAR
cycles are therefore **not automatically compatible**. That failed transition
remains a failure record; the narrowly classified fresh-SCF retry below applies.

For exactly that pre-SCF missing-vector refusal, lamaGOET preserves the failed
output and launcher log, restores the original input without a restart guess
byte-for-byte, and tries one fresh SCF from scratch. Other failures, including a failure after SCF has begun,
stop for diagnosis; they are not automatically retried or treated as converged.
Unsupported inputs, ambiguous labels or mismatched provenance fall back to a
fresh SCF from scratch before launching the restart. The saved `USEGUESS` preference and
scientific model are unchanged.

Evidence is retained in `.lamagoet_crystal_mpi/`: source-pair preparation logs,
checksummed provenance, per-attempt inputs and restart pairs, completion checks,
and any failed-restart/fallback records. Existing jobs without this provenance
must establish it with a completed supported SCF; do not fabricate it from an
arbitrary `.f9`. A known `fort.13` staging typo in the tested vendor launcher is
handled by a hash-checked job-local copy; the installed CRYSTAL scripts are not
modified. `FIXINDEX` changed-geometry reuse remains disabled: a converged test
failed the energy/density checks against a fresh SCF from scratch. This mechanism does not read
XML or GRED and does not change the density importer.

## Density partition

| Entry | Key | Meaning / scope |
|---|---|---|
| Density model | `PARTITION_MODEL` | Tonto SCF (`oc-hirshfeld`) or experimental observed density (`oc-observed`); selector is applicable only to Tonto SCF jobs |
| Stockholder model | `STOCKHOLDER_MODEL` | finite cluster or neutral periodic procrystal where supported; Crystal23/CP2K additionally expose experimental periodic Hirshfeld-I |
| Maximum charge iterations | `HIRSHFELD_I_MAX_ITERATIONS` | Advanced HAR; maximum inner iterations, shown only for `periodic-hi` |
| Charge tolerance | `HIRSHFELD_I_CHARGE_TOLERANCE` | Advanced HAR; largest independent-atom fixed-point charge residual in e; default $5\times10^{-4}$ e |
| Charge mixing | `HIRSHFELD_I_MIXING` | Advanced HAR; damping for the new charge vector, (0,1] |
| Reconstruction | `OBSERVED_DENSITY_RECONSTRUCTION` | constrained positive model (recommended) or legacy deconvolution; observed density only |
| Motion treatment | `OBSERVED_DENSITY_MOTION_MODEL` | static density + ADPs, or experimental dynamic atom shapes; observed density only |
| Held-out reflections | `OBSERVED_DENSITY_R_FREE_PERCENTAGE` | deterministic validation fraction excluded from reconstruction and structural LS |
| IAM-prior strength | `OBSERVED_DENSITY_PRIOR_STRENGTH` | explicit Tikhonov pull toward IAM; zero is the documented default |
| Smoothness β | `OBSERVED_DENSITY_SMOOTHNESS` | reciprocal damping 1 / [1 + β \|k\|²] in bohr² |
| Reconstruction step | `OBSERVED_DENSITY_STEP_SIZE` | initial projected-density step; line search may backtrack/grow it |
| Reconstruction iterations | `OBSERVED_DENSITY_MAX_ITERATIONS` | inner projected iterations per outer phase cycle |
| Residual-density shrinkage | `OBSERVED_DENSITY_SHRINKAGE` | reliability-weighted residual fraction; must be <1 |
| Minimum thermal factor | `OBSERVED_DENSITY_MIN_TF` | lower bound used by the legacy/static conversion where applicable |
| Zero-model phase | `OBSERVED_ZERO_PHASE_SIGN` | omit, positive, or negative sign for a symmetry-allowed exactly-zero model coefficient |
| Output Hirshfeld atoms after partition | `OUTPUT_HIRSHFELD_ATOM_CUBES` | write live per-independent-atom density cubes after partition |
| Atom label | `HIRSHFELD_ATOM_CUBE_LABEL` | exact CIF label; blank writes all independent atoms |

Dynamic observed density replaces the ordinary refinement-mode row with
**dynamic shapes only** and disables coordinate/ADP controls. This prevents a
non-identifiable second motion model.

## Molecular cluster environment

| Entry | Key | Meaning |
|---|---|---|
| Use SC cluster charges | `SCCHARGES` | update a point-charge environment self-consistently |
| radius | `SCCRADIUS` | charge-environment radius in Å |
| Complete molecules | `DEFRAG` | complete charge-environment molecules |
| Use dipoles | `SCDIPOLES` | include supported environmental dipoles |
| Nuclear interaction (ORCA) | `ADDNUCINTER` | ORCA-only interaction option |
| Use explicit cluster of molecules | `EXPLICITMOL` | include neighboring molecules quantum mechanically |
| within radius | `EXPLRADIUS` | explicit-cluster radius in Å |
| Complete molecules | `DEFRAGEXPL` | complete explicit neighboring molecules |

The group is hidden for ELMOdb, Crystal23, and CP2K. Crystal23 and CP2K have a
periodic environment; ELMOdb has its own transfer/tail controls.

## Tonto refinement options

| Entry | Key | Meaning |
|---|---|---|
| positions and ADPs | `POSADP` | refine both general coordinates and displacement parameters |
| positions only | `POSONLY` | refine coordinates while fixing ADPs |
| ADPs only | `ADPSONLY` | refine ADPs while fixing coordinates |
| Start with Tonto IAM | `IAMTONTO` | run/report an IAM starting refinement |
| Only perform Tonto IAM | `ONLYIAMTONTO` | stop after IAM; control calculation |
| Refine nothing for atom labels | `REFNOTHING`, `ATOMLIST` | fix exact listed atom labels |
| Refine these atoms isotropically | `REFUISO`, `ATOMUISOLIST` | use isotropic displacement for listed labels |
| H positions | `H_POSITION_MODEL`, `REFHPOS` | refine freely, keep fixed, or ride on the single bonded non-H parent; the legacy boolean is retained as a mirror |
| Refine H ADPs | `REFHADP` | allow hydrogen displacement parameters |
| H atoms isotropic | `HADP` | use isotropic H displacement treatment; particularly useful for an IAM control, while anisotropic H remains supported in HAR |
| Save atomic scattering factors (.tsf) in every Tonto cycle folder | `FACTOR_MODE=save` | During normal HAR, save verified `.tsf.gz` backups in each [cycle directory](outputs.md#saved-atomic-scattering-factors-tsf). Use one Tonto process. |
| One refinement from saved atomic factors — no new SCF | `FACTOR_MODE=replay`, `FACTOR_FILE` | Choose a `.tsf.gz` or `.tsf` with **Browse**. Use the saved partition for one structural refinement. This disables saving new factors. |
| Refine anharmonic ADPs | `REFANHARM`, `ANHARMATOMS` | enable selected Gram–Charlier atoms; not the experimental multi-harmonic angular model |
| 3rd / 4th order | `THIRDORD`, `FOURTHORD` | select Gram-Charlier orders |
| Add anharmonic group | `ANHARMONIC_GROUPS_JSON` | additional disjoint atom-label rows, each with independent third/fourth-order checkboxes |
| Export anharmonic atomic probability-density cubes | `OUTPUT_ANHARMONIC_PDF_CUBES` | request final-model per-atom Gaussian cubes |
| Select atoms... | `ANHARMONIC_PDF_CUBE_ATOMS` | checkbox-select asymmetric-unit labels; automatic mode selects all eligible atoms |
| Elongate X-H bond lengths | `XHALONG` | modify starting X-H geometry |
| B-H, C-H, N-H, O-H | `BHBOND`, `CHBOND`, `NHBOND`, `OHBOND` | starting bond lengths in Å |
| Apply anomalous dispersion correction | `DISP` | apply wavelength-dependent crystallographic $f'$ and $f''$ values |
| source | `DISPERSION_SOURCE` | FPRIME or Brennan--Cowan coefficient calculation |
| Review / override by element | `DISPERSION_MANUAL_OVERRIDES`, `DISPERSION_COEFFICIENTS` | inspect the resolved CIF elements and optionally replace either coefficient for selected elements |
| Refine extinction correction | `EXTI` | expose and activate the selected extinction model |

The H-position choice is independent of **Refine H ADPs** and **H atoms
isotropic**. The riding option applies the parent coordinate shift to H while
leaving the selected H displacement-parameter treatment unchanged. Dynamic
observed density has fixed coordinates by definition, so the interface selects
and locks **Keep fixed** in that mode.

When an IAM stage combines anharmonic coefficients and freely refined
anisotropic H ADPs, the interface displays a conditioning warning.  It does
not silently rewrite the job, and it does not disable anisotropic H refinement
for HAR.  For the IAM stage, select **H atoms isotropic**, clear **Refine H
ADPs**, or use the riding model when that is the intended treatment.

**Mixed Gram–Charlier orders.** Keep the first atom/order row for one group;
use **Add anharmonic group** for further groups. For example, select only
third order for `O1 H1`, only fourth order for `O2 H2`, and both orders for
`Cl1`. Each atom belongs to exactly one row. All groups are refined together
with the same structural parameters and covariance calculation, not in separate
fits. Native site symmetry reduces the allowed tensor components independently
for each atom. Inactive coefficients have no fitted ESD; a pre-existing value
in the input remains fixed rather than being silently erased.

Mixed groups require the updated native Tonto keyword support. The runner
writes `refine_3rd_order_for_atoms`, `refine_4th_order_only_for_atoms`, and
`refine_3rd_and_4th_order_for_atoms` inside the same `xray_data` block. The old
`refine_4th_order_for_atoms` remains an alias for third plus fourth order.
The legacy global `refine_4th_order_only=true` is retained for old single-order
jobs; it must not be combined with the new per-atom fourth-only selector.
Conflicting or unknown atom labels are errors, not silently ignored selections.

The implemented riding control is intentionally narrower than the full
SHELXL `AFIX`/`HFIX` family documented in the [official instruction
reference](https://shelx.uni-goettingen.de/shelxl_html.php). Third- and
fourth-order coefficients use the crystallographic Gram--Charlier/ADP
conventions discussed by [Johnson
(1969)](https://doi.org/10.1107/S0567739469000325) and [Trueblood *et al.*
(1996)](https://doi.org/10.1107/S0108767396005697). Experimental dispersion
uses the CIF $f'$/$f''$ quantities defined by the [IUCr CIF Core
dictionary](https://www.iucr.org/resources/cif/dictionaries/cif_core).

### Extinction panel

| Entry | Key | Meaning |
|---|---|---|
| Correction | `EXTINCTION_MODEL` | Zachariasen or Becker-Coppens |
| Becker-Coppens type | `EXTINCTION_TYPE` | type 1, type 2, or mixed |
| Mosaic distribution | `EXTINCTION_DISTRIBUTION` | Gaussian or Lorentzian |
| Nature | `EXTINCTION_ANISOTROPIC` | isotropic or Tonto's reciprocal-vector tensor approximation |
| Absorption-weighted mean path | `EXTINCTION_MEAN_PATH_MM` | fixed path in mm; default 0.3, versus XD's isotropic fallback of 0.5 |
| Inspect input CIF geometry | read-only inspection, no saved option | reports UB, run-list text, angle rows, faces and absorption coefficient; does not enable measured-beam extinction |

The explanation box changes with the selected model and is part of the
scientific warning, not merely interface decoration. The terminology and CIF
reporting requirements follow the [IUCr extinction-method
definition](https://www.iucr.org/__data/iucr/cifdic_html/3/CORE_DIC/Irefine_ls.extinction_method.html),
with the underlying Zachariasen--Larson and Becker--Coppens sources collected
in {doc}`references`.

## CP2K periodic all-electron settings

Visible only for CP2K:

| Entry | Key | Meaning |
|---|---|---|
| Basis name | `CP2K_BASIS_SET` | parsed from the selected CP2K basis file; editable |
| XC functional | `CP2K_XC_FUNCTIONAL` | supported BLYP or PBE |
| Density interface | `CP2K_DENSITY_INTERFACE` | native density/overlap/Fock or legacy XML bridge |
| k-point grid | `CP2K_KPOINT_GRID` | three periodic mesh dimensions |
| Cutoff | `CP2K_CUTOFF` | GAPW plane-wave cutoff |
| Relative cutoff | `CP2K_REL_CUTOFF` | GAPW relative grid cutoff |
| Maximum SCF cycles | `CP2K_MAX_SCF` | electronic iteration cap |
| SCF tolerance | `CP2K_EPS_SCF` | CP2K SCF convergence target |
| Added MOs | `CP2K_ADDED_MOS` | virtual space; -1 requests all available |

Executable and basis-file paths are on **Settings**.

## Periodic wavefunction export

These controls are in the **XCW** tab, not the HAR tab. Moving the panel does
not activate XCW: the export options still apply independently to the selected
Crystal23/CP2K job. The same opt-in key selects the external HAR state or,
after a successful periodic XCW, its accepted refined state with a required
direct-density sidecar. They have distinct filenames and never substitute for
one another. See [periodic-XCW export](periodic-xcw.md#exporting-the-accepted-state).

| Entry | Key | Meaning |
|---|---|---|
| Export periodic HAR / accepted XCW wavefunction as TREXIO | `PERIODIC_WAVEFUNCTION_EXPORT` | external SCF orbitals for HAR; accepted refined orbitals plus mandatory direct-density sidecar for native periodic XCW |
| Run finite all-electron crystal-cluster calculation | `FINITE_WAVEFUNCTION_EXPORT` | separate finite approximation producing `.47`/WFN/WFX |
| Finite basis directory/name | `FINITE_WAVEFUNCTION_BASIS_DIR`, `FINITE_WAVEFUNCTION_BASIS_NAME` | Tonto all-electron basis for new finite SCF |
| Active-region centre atom | `FINITE_WAVEFUNCTION_CENTER_ATOM` | one-based unit-cell atom index |
| Active-region radius | `FINITE_WAVEFUNCTION_ACTIVE_RADIUS` | quantum active sphere in Å |
| Quantum-buffer radii | `FINITE_WAVEFUNCTION_BUFFER_RADII` | comma-separated radii for boundary sensitivity testing |
| Cap severed bonds | `FINITE_WAVEFUNCTION_CAP_BOUNDARIES` | optional H capping for extended covalent networks |
| Prepare only | `FINITE_WAVEFUNCTION_PREPARE_ONLY` | validate clusters/inputs without running Tonto |

The periodic container follows the [TREXIO
specification](https://trex-coe.github.io/trexio/) and published format
description ([Posenitskiy *et al.*,
2023](https://doi.org/10.1063/5.0148161)); it is not interchangeable with the
finite `.47`/WFN/WFX exports.

## Advanced HAR tab

| Entry | Key | Meaning |
|---|---|---|
| Energy convergence | `CONVTOLE` | energy/density-cycle threshold where used |
| Tonto linear-dependence tolerance | `LINEDEP` | explicit Tonto AO linear-dependence control |
| Least-squares target | `TONTO_REFINEMENT_TARGET` | refine against $F$ amplitudes (default) or $F^2$ intensities independently of the weighting law |
| Weighting scheme | `TONTO_WEIGHTING_SCHEME` | keep Tonto inverse-sigma weighting (default, supports either target) or use SHELXL WGHT, which automatically requires $F^2$ |
| WGHT parameters A--F | `SHELXL_WEIGHT_A` ... `SHELXL_WEIGHT_F` | complete coefficients from the corresponding SHELXL `WGHT` instruction; shown only for the SHELXL scheme |
| Nonlinear least-squares solver | `TONTO_LEAST_SQUARES_SOLVER` | automatic (Gauss--Newton for harmonic fits; LM for anharmonic fits), explicit undamped Gauss--Newton, SHELXL-style fixed damping, or adaptive Levenberg--Marquardt; applies to the Tonto geometry fit for every HAR backend |
| DAMP / LIMSE | `SHELXL_DAMP`, `SHELXL_LIMSE` | fixed diagonal multiplier control and uniform structural shift/esd ceiling; visible only for SHELXL-style damping |
| LM initial lambda / up / down / maximum trials | `LM_INITIAL_LAMBDA`, `LM_LAMBDA_UP`, `LM_LAMBDA_DOWN`, `LM_MAX_TRIALS` | adaptive retry controls; visible only for Levenberg--Marquardt |
| Calculate post-refinement Flack x | `CALCULATE_FLACK_PARAMETER` | apply the Parsons quotient estimator after the accepted structural fit; default off |
| Maximum Crystal cycles | `MAXXTALCYCLE` | Crystal23 SCF cap; blank automatic |
| Crystal BIPOSIZE | `BIPOSIZE` | optional Crystal Coulomb buffer size |
| Crystal ILASIZE | `ILASIZE` | optional Crystal ILA array dimension |
| Use Crystal SUPERCON | `SUPERCON` | enable the supported Crystal keyword |
| SHRINK A/B | `SHRINKA`, `SHRINKB` | Crystal23 k-point shrinking factors |
| Maximum least-squares cycles | `MAXLSCYCLE` | Tonto inner LS cap; dynamic observed mode uses it as the phase-updated outer cap; effective minimum 200 for lamaGOET anharmonic jobs using adaptive LM |
| Maximum pHAR cycles | `MAXPHARCYCLE` | powder-HAR outer cap |
| NoSpherA2 accuracy | `NSA2ACC` | accuracy integer passed to legacy NoSpherA2 route |
| Minimum correlation coefficient | `MINCORCOEF` | supported correlation pruning threshold |
| Powder HAR | `POWDER_HAR` | activate legacy powder-HAR/Jana workflow |
| Use NoSpherA2 | `USENOSPHERA2` | activate legacy NoSpherA2/Jana transfer workflow |
| Use a non-default Becke grid | `USEBECKE` | emit explicit Tonto Becke integration controls |
| Becke accuracy | `ACCURACY` | `very_low`, `sg-1`, `low`, `medium`, `high`, `very_high`, `extreme`, or `best` |
| Becke pruning scheme | `BECKEPRUNINGSCHEME` | `none`, `sg1`, or `robust` |
| Stationary-wavefunction energy tolerance | `HAR_ENERGY_REPEAT_TOL` | repeated-cycle energy threshold |
| Stationary-wavefunction RMSD tolerance | `HAR_SCF_RMSD_TOL` | repeated-cycle SCF-density threshold |

For Gram--Charlier refinement, **Gauss-Newton (explicit undamped)** writes
`least_squares_solver= gauss-newton-direct`. Unlike the automatic/default
choice, it is not changed to LM when anharmonicity is enabled. It requires a
Tonto binary supporting that explicit value; the runner rejects an older
binary before starting a QC calculation. The existing rejection and
convergence checks remain active. Undamped steps can fail on a nonlinear
model, so inspect the final fit status before using its parameters or ESDs.
The default remains guarded LM for anharmonic fits.

After updating lamaGOET, open a new window to load the new controls. A window
that was already open retains its previously loaded Python code. Do not close
a window managing a running refinement just to refresh the interface.

For an $F^2$/SHELXL calculation, Tonto reports a variance-flattening A--B
recommendation for the **next** least-squares fit.  lamaGOET never adopts it
silently during the fit that generated it; copy the proposed values into the
WGHT fields only after reviewing the refinement and the binned variance.

The solver selector changes how Tonto accepts a nonlinear parameter step; it
does not change the target or weighting selected above it.  Gauss--Newton is
the compatibility default and emits no solver keyword.  The explanatory text
in the GUI states the active algorithm and the uncertainty limitation of fixed
damping.

The `MERG`, `WGHT`, and `DAMP` names and fixed-damping convention follow the
[official SHELXL instruction
reference](https://shelx.uni-goettingen.de/shelxl_html.php). The adaptive
solver follows the original [Levenberg
(1944)](https://doi.org/10.1090/qam/10666) and [Marquardt
(1963)](https://doi.org/10.1137/0111030) algorithms; selecting it does not make
Tonto a SHELXL implementation.

Tonto's multicentre integration grid is based on Becke's partitioning scheme
([Becke, 1988](https://doi.org/10.1063/1.454033)). The retained NoSpherA2 route
should be cited to [Kleemiss *et al.*
(2021)](https://doi.org/10.1039/D0SC05526C); the legacy powder-transfer route
also depends on the separately installed [JANA crystallographic computing
system](https://jana.fzu.cz/).

### Absolute-structure analysis

**Calculate post-refinement Flack x** is available in the **Absolute-structure
analysis** group on **Advanced HAR** for workflows that refine diffraction
data; it is hidden for the two SCCC-only optimization choices. When selected,
the GUI requires all of
the following before it saves or starts the job:

- `MERG 2`, so symmetry equivalents are merged but Friedel opposites remain
  separate;
- **Apply anomalous dispersion correction**, with physically appropriate
  $f'$ and $f''$ values for the measurement wavelength; and
- a data set containing both members of enough Friedel pairs to support the
  regression.

The space group itself must be acentric and noncentrosymmetric; that condition
is checked by Tonto from the loaded structure.  The estimator follows
[Parsons, Flack and Wagner
(2013)](https://doi.org/10.1107/S2052519213010014) and runs only after the
ordinary coordinate/ADP least-squares fit.  It neither places the Flack
parameter in the structural normal matrix nor changes the residual map.  See
{doc}`principles` for the equations and the distinction from explicit
inversion-twin refinement, and {doc}`outputs` for the CIF fields.

## ELMO advanced tab

| Entry | Key | Meaning |
|---|---|---|
| Use GAMESS-US through ELMOdb | `USEGAMESS` | request legacy overlap/integral support |
| Number of disulfide bonds | `NSSBOND` | number of explicit disulfide definitions |
| Disulfide-bond atoms | `SSBONDATOMS` | atom-number pairs, one per line |
| Number of tailored residues | `NTAIL` | count of manual tailored residues |
| Tail atom limit | `ATAIL` | ELMO tail atom limit |
| Tail fragment limit | `FRTAIL` | ELMO tail fragment limit |
| Tailor-made residue definition | `MANUALRESIDUE` | literal ELMO residue block |

## XCW tab

The molecular and periodic controls are described in {doc}`xcw` and
{doc}`periodic-xcw`. Their exact variable mapping is listed in
{doc}`options-reference`.

The **Periodic wavefunction export** block is also here, including the optional
finite-cluster export settings described above. It remains available for
Crystal23/CP2K even when **Perform XCW only** and **Perform XWR** are unchecked.

## Plots tab

**Output anharmonic atomic probability-density cubes** writes one signed
Gaussian cube for every selected asymmetric-unit atom. **Select atoms...**
opens a scrollable checkbox list populated from the loaded CIF. Automatic mode
retains the legacy behavior and exports every atom carrying a coefficient for
one of the selected anharmonic orders; an explicit selection preserves the CIF
labels and their asymmetric-unit order.

The export toggle and atom selector are in the **HAR** tab; their grid and
display controls are in **Plots**. The **2nd (harmonic)**, **3rd**, and **4th**
checkboxes choose which additive
probability-density terms are written. They are independent of the refinement
order controls: an existing anharmonic CIF can therefore be inspected as a
harmonic reference, an isolated signed third- or fourth-order correction, or
any sum of those terms. At least one contribution must be selected. The
**Symmetric contour probability** sets the harmonic-reference isoprobability
level reported in the cube header and standard output. The same absolute level
is reported for positive and negative surfaces; the percentage does not clip,
normalize, or rescale the cube and does not reproduce MoleCoolQt's special
-99% negative-contour convention.

The default 0.1 Å spacing and 0.001 Å$^{-3}$ boundary criterion automatically
enlarge the initial 4 Å box; manual x/y/z widths and automatic sizing can
instead be selected explicitly. With **Include adjacent atoms** enabled,
atoms from the unit cell and neighboring periodic images are placed in the
cube header and filtered to the final box. The cube values are probability
density in the Gaussian-cube atomic-unit convention (bohr$^{-3}$), not
electron density. Negative regions are deliberately preserved as a diagnostic
of a nonphysical truncated Gram--Charlier model.

**Also calculate the nominal SHELXL FMAP 2 coefficient comparison**
(`SHELXL_RESIDUAL_MAP`) leaves Tonto's established final residual path
unchanged and writes a second cube from an independent implementation of the
nominal published coefficient $(F_o-F_c)\exp(i\phi_c)$. Both paths use the
same final merged reflection set and the same grid, so the paired files isolate
the coefficient implementation. The standard and comparison files are
`JOBNAME.residual_density,cell.cube` and
`JOBNAME.shelxl_residual_density,cell.cube`, respectively.

This option does not invoke Olex2/CCTBX and does not guess SHELXL's unpublished
sigma-dependent attenuation. The explicit grid-spacing or grid-point controls
also govern both final residual maps. See {doc}`plots` for the equation,
interpretation, and validation boundary. It is not a claim to reproduce the
complete SHELXL executable. The other plot types remain retained,
unvalidated legacy paths.

## Settings tab

The settings panel records executable and data paths:

| Entry | Key |
|---|---|
| Tonto executable | `TONTO` |
| Gaussian executable | `GAUSSIAN_BIN` |
| ORCA executable | `ORCA_BIN` |
| OCC executable | `OCC_BIN` |
| Crystal23 serial driver | `CRYSTAL_BIN` |
| Crystal23 parallel driver | `CRYSTAL_PARALLEL_BIN` |
| ELMOdb executable | `ELMODB_BIN` |
| GAMESS-US interface | `GAMESS` |
| Jana executable | `JANAEXE` |
| CP2K executable | `CP2K_BIN` |
| Tonto basis-set directory | `BASISSETDIR` |
| XCW basis-set directory | `BASISSETDIRXCW` |
| ELMO libraries directory | `ELMOLIB` |
| CP2K/Tonto Slater basis directory | `TONTO_BASIS_DIR` |
| CP2K all-electron basis file | `CP2K_BASIS_SET_FILE` |

Discovery fills empty fields from common installations. A path entered by the
user is not overwritten silently.

## Structure viewer

The viewer loads only the CIF chosen by the user and its subsequent live Tonto
CIFs. It does not scan the working directory for an arbitrary structure.

- left drag rotates; wheel zooms; right/middle drag pans;
- click two atoms for their distance;
- click three ordered atoms for angle A-B-C with B as the vertex;
- a fourth click begins a new selection; Esc clears it;
- **ADP ellipsoids** use the CIF Uij tensor and selected probability, not an
  element-radius sphere;
- native Tonto Cartesian CIF2 ADP tensors are converted to the same Cartesian
  ellipsoids as conventional fractional CIFs (including nonorthogonal cells);
- **Follow latest Tonto CIF** monitors only files belonging to the current job;
- after an external final residual calculation without ADPs, the viewer retains
  the ADPs from the last refinement cycle at the final coordinates.

The grow controls can complete connected fragments or add short-contact/van
der Waals neighbors. Press **Apply** before **Export grown CIF**. The source
space group and cell are retained.

**Asymmetric unit → Apply** reduces a grown Tonto fragment to its independent
sites for display. It does not rewrite the source CIF, discard atoms from the
stored QM fragment, or change the running calculation. These viewing controls
remain usable during refinement. **Follow latest Tonto CIF** reloads a completed
cycle's geometry; uncheck it to keep a manually grown view while later cycles
arrive. Do not restart a GUI that owns a running job just to load a viewer update.

In **Open residual cube**, **Atom labels** toggles the labels without rebuilding
the density surfaces. Standard cube files do not contain crystallographic labels:
the displayed names are the element and cube atom order. The mouse wheel (or
touchpad) zooms, left-drag rotates, and right/middle-drag pans, just as in the
structure viewer. These actions do not change the grid or chosen isovalue.

## Save, run, submit, and cancel

### Reuse a completed first QC calculation

The GUI now discovers matching **Crystal23 cycle archives automatically**, after
writing and ordering the first actual `.d12` input. There is no folder-selection
field and no reuse prompt merely on opening a CIF. The runner examines
`I.Crystal14.cycle.JOBNAME` directories inside the working directory. It
prefers the most recent valid match under the current job name, then checks
other job names. The generated and archived CRYSTAL inputs must match exactly
except for the first-line title and the sign of an exactly zero atomic
coordinate. No tolerance is applied to nonzero coordinates or method settings.
The archived SCF must have terminated successfully, with complete labelled
atom-order evidence. Changing the new job name does not require editing
the archived input: its original checksum is still checked.
Required restart files and the selected GRED or legacy XML archive must exist,
either uncompressed or gzip-compressed. Leave `.GRED.gz`, `.KRED.gz` and `.XML.gz`
compressed: lamaGOET restores their contents automatically after consent and
checks the gzip CRC/trailer. If both raw and compressed copies exist, they must
contain identical data. A unique element's `Ni`/`Ni1`-style label alias is
accepted only with matching ordered inputs and an unambiguous current
geometry mapping; arbitrary label changes and atom permutations are rejected.
Your current CIF labels are not changed by archive reuse.

For a match, a **Yes/No** popup names the source directory and the next cycle
number. **No** is the default. Yes skips the first SCF and full density-export calculation,
then starts a Tonto refinement with the restored density and the newly selected
starting CIF. Subsequent HAR cycles calculate new densities normally. This is
not `USEGUESS`: it reuses a completed calculation, not merely an initial SCF
density. It does not, by itself, certify a changed-geometry restart for a later
cycle. If **Reuse previous-cycle guess** is also enabled and the input/runtime
is in a supported scope, a separate, inexpensive properties-only check binds
the restored binary wavefunction to its archived formatted wavefunction,
energy and ordered geometry. It checks the charge and, for unrestricted
calculations, both spin channels, and prepares the matching reducible density.
Only a successful check supplies provenance for the next SCF guess. That next
geometry must still pass the usual identity, symmetry, mapping and completion
checks. A failed guess-certification check does not invalidate an otherwise
valid completed-density reuse for the first Tonto refinement.

All numbered cycle directories are retained. **Only after Yes** do the counters
advance. Normally the new cycle number is
the matched source number plus one; if later SCF or Tonto archives exist, the
runner chooses a number above them instead. For a source SCF in cycle 1 with no
later results, the sequence is **reused SCF 1, Tonto 2, new SCF 2, Tonto 3**.
The first resumed Tonto fit and the following new SCF use the same number:
the SCF counter is not incremented twice. Reuse evidence is kept separately in
`.lamagoet_qc_reuse/N.tonto_cycle.JOBNAME.attempt-ID`, not in the future SCF's numbered
directory. Each retry gets a distinct evidence directory. Hidden evidence from
an earlier or killed attempt does **not** consume a calculation cycle number;
only actual numbered result paths in the working directory do. Older evidence
directories are retained unchanged. `qc-reuse.json` records the actual source, source hashes, restored
hashes and both counter meanings. Previous working outputs
are backed up there before replacement. An absent optional KRED/XML channel
cannot accidentally inherit a stale working file. The original cycle-zero CIF
and input remain intact; new initial geometry evidence is stored separately.

After a periodic fit, atom-order certification compares the d12 with that
cycle's asymmetric-unit `.archive.cif`. A grown fragment may contain
symmetry-related representatives rather than simple cell translations, so it
is not the correct coordinate evidence for that check. This does not change
atom labels, edit the CIF or replace grown molecular inputs for other programs.
Completed-density reuse does not broaden the separately validated `USEGUESS`
scopes. Serial unrestricted reuse is limited to the tested scope described
above; unsupported settings or a missing-vector mapping refusal still require
a fresh SCF from scratch. No vendor executable or globally installed vendor launcher is edited.

**Older CRYSTAL archives with a failed atom-order record:** a successful SCF is
not, by itself, enough to bypass that record. An explicit retrospective audit
can instead produce a separate `I.JOBNAME.atom-order-revalidated.json`. It checks
the exact saved input against a uniquely labelled precise asymmetric CIF, the
completed output and symmetry orbits, the binary/formatted wavefunction binding
using a properties-only calculation, and the GRED ordered geometry and spin-channel
count. It does not rerun SCF or replace the original failed record. All
archived artifacts are hash-bound; changing one invalidates the certificate.
The normal input-match check and Yes/No popup still apply. This certificate
validates completed-density reuse only, not a future `USEGUESS` restart.
The private Tonto validation utility is
`scripts/certify_crystal_archive_mapping.py`; it is an explicit audit, not an
automatic repair whenever an archive is rejected.

CRYSTAL input comparison permits one exact equivalence: `-0` and `0` in atomic
coordinate fields. This can arise during a fractional/Cartesian round trip.
It is not a coordinate tolerance: every nonzero coordinate and all remaining
input bytes, including the electronic settings, must still agree. The popup
and reuse receipt state when this signed-zero exception was used.

If there is no eligible match, or the answer is No, counters remain at cycle 1
and a fresh calculation can start in an unused working directory. If numbered
results already exist, the runner stops before SCF with a clear instruction to
choose a new working directory; it does not overwrite those results or silently
advance the counters. Rejected candidates and their reasons appear in the
terminal and in `.lamagoet_qc_discovery`. If the source changes after Yes or restoration fails,
the runner stops instead of importing a partial restore. A headless job without
a graphical display never assumes Yes. `QC_ARCHIVE_DISCOVERY=false` disables the
lookup. Legacy `QC_REUSE_DIRECTORY` remains a command-line compatibility option
for its earlier, separately validated new-directory/GRED contract; the GUI clears
that legacy setting when saving options.

**Gaussian molecular HAR** also has exact-input discovery, after the first
`.com` is generated. It searches `I.Gaussian.cycle.JOBNAME` and requires the
matching `.com`, a normally terminated single-SCF `.log`, and a complete `.fchk`.
The checkpoint route, ordered elements and Cartesian geometry, charge,
multiplicity, orbital/density dimensions and SCF energy must agree with the
input/output. This also checks both orbital channels for unrestricted files.
The small coordinate allowance only accounts for printed FCHK precision;
matching two input files remains byte-exact. External file dependencies,
checkpoint-based geometry/guesses, geometry optimisation and post-SCF density
selection are refused rather than guessed from filenames.

The Gaussian Yes/No prompt and cycle numbering follow the same rules above.
The first Tonto input reads the immutable FCHK copy in the new hidden reuse
directory directly, together with the **newly generated starting CIF**, including
its grown fragment when requested. It does not read an old CIF because its
cycle number happens to match. The next SCF and subsequent fits use the ordinary
new cycle files. Gaussian reuse does not replace old working outputs and does
not automatically use a previous binary checkpoint as an SCF guess.

This Gaussian adapter currently supports the ordinary molecular HAR loop with
`nosymm` and direct Cartesian input. Embedded-charge double-SCF workflows,
powder HAR, NoSpherA2/Jana dispatch, XCW/XWR and bond-length preprocessing are
not enabled for archive reuse. When existing numbered results are present,
these unsupported modes stop safely instead of overwriting them. A newly
generated inlined basis is covered by the byte-exact input comparison.

**ORCA molecular HAR** uses the same consent, preserved cycle-zero geometry,
hidden evidence and first-fit numbering policy. Its adapter requires matching
`.inp`, successful `.out` and complete `.molden.input` files from an
`I.Orca.cycle.JOBNAME` directory. A normal termination banner alone is not
sufficient: there must be one explicitly converged SCF. The echoed input,
ordered Cartesian atoms, basis dimensions, charge and multiplicity, complete
MO coefficients, and final orbital energies/occupations/spin channels must
agree. Orbital comparisons allow only the rounding of the printed output table.
Inline Cartesian geometry and inlined basis definitions are supported; external
file dependencies, optimisation and the specialised workflows excluded above
are not enabled. The first fit reads the verified Molden copy directly; it does
not run `orca_2mkl` or `orca_2aim`, delete a GBW file, or assume that the old
wavefunction is a guess for later calculations.

**OCC molecular HAR** now records more than the XYZ: the exact geometry bytes,
CLI method/basis/charge/spin settings, executable hash, external basis-file hash
when applicable, and hashes of the OCC data files (including auxiliary bases
and method definitions). Dependencies are checked before and after the SCF.
Only a successful process with consistent output and FCHK geometry, electron
count, basis dimensions and energy receives an `I.JOBNAME.occ-archive.json`
receipt beside its XYZ/output/FCHK files. This evidence is created for the
initial calculation and subsequent cycles; it does not change the SCF settings.

On a later launch, an exact match to that receipt can offer the same Yes/No
popup. The accepted FCHK and newly generated starting CIF are passed directly
to the first fit; the first SCF is skipped and numbering follows the rules
above. Old XYZ-only archives, changed external basis files, incomplete
wavefunctions or mismatching energies are **not** automatically reused. Current
basis files are never used to invent missing historical provenance.

The validated OCC reuse scope is ordinary, restricted, integer-charge singlet
HF/DFT molecular HAR with all-electron basis sets and consistent FCHK export.
Unrestricted, embedded-charge, post-SCF, ECP and the specialised workflows
excluded above are not certified for reuse. If evidence cannot be recorded,
the normal calculation can still run, with a warning that its archive is not
eligible for automatic reuse. A nonzero OCC exit status is a calculation failure
even if its output happens to contain a success banner.

**CP2K native periodic HAR** prepares its initial input in a unique hidden
directory before touching any numbered result. The reuse record binds the
generated ENERGY deck, included cell/atom data, external all-electron basis
bytes and executable. Only the locations of the included file and basis file
are normalized; their contents and all other input bytes must agree. A
successful restricted SCF must provide consistent MO_KP geometry, occupations,
electron count, and complete native P/S/KS real-space matrix families. Checks
include inverse-image transpose pairs and the density-overlap electron trace.

New eligible calculations receive `I.JOBNAME.cp2k-archive.json`. On explicit
**Yes**, the verified density is copied to a new hidden attempt directory and
passed to Tonto without recalculating the SCF or modifying the original
archive. Source SCF 1 therefore feeds Tonto 2, followed by new SCF 2. Actual
source-density cycle numbers remain recorded separately when later result
folders require a higher unused destination number. **No**, a missing display,
or a rejected archive never advances counters or overwrites numbered results.

This reuse scope is the generated restricted, all-electron, native GAPW
periodic ENERGY route with an atomic-start input deck. Restart-started decks
are not treated as byte-equivalent to newly generated atomic-start decks.
Historical archives without producer evidence, legacy XML, unrestricted native
import and custom launch commands are not certified for this automatic reuse.

**Previous-density guesses are separate.** Between CP2K HAR cycles the runner
copies an available previous `JOBNAME-RESTART.kp` and requests
`SCF_GUESS RESTART`. Following archive reuse, it takes this file from the
verified staged source, if present. A new SCF still runs at the next geometry;
the completed-density reuse popup does not imply skipping subsequent SCFs.
The restart is referenced by a short local filename, avoiding quoted restart
pathname handling problems in the tested CP2K build. A small same-geometry
control required 18 SCF steps from an atomic guess and 1 from its saved restart,
with energies agreeing within $1.4\times10^{-9}$ hartree. This is not a blanket
validation of changed basis sets, cell/spin changes, or arbitrary restart files.
See the [CP2K restart documentation](https://manual.cp2k.org/trunk/methods/restarting.html).

**ELMOdb transfer reuse** uses a separate, explicitly labelled Yes/No prompt.
An ELMO transfer is not an SCF calculation and supplies no SCF convergence
energy. After writing the initial PDB-mode transfer input, the runner searches
`I.elmodb.cycle.JOBNAME` folders for a successful transfer with matching PDB
bytes, transfer settings, executable, basis files and orbital-library files.
New eligible transfers retain a producer-bound `I.JOBNAME.elmo-archive.json`
receipt. Output geometry, atom order, charge, electron count, basis dimensions
and complete restricted FCHK data must also agree. Moving unchanged input and
library trees is permitted; changing their content is not.

On Yes, the first Tonto fit reads a protected copy of that FCHK via
`read_elmo_fchk_file`. It does not load an old refinement CIF merely because
the cycle number matches. Reusing transfer 1 gives Tonto 2, followed by a new
transfer 2 using the refined XYZ geometry. Existing numbered results are never
overwritten. No or an ineligible archive leaves the counters unchanged; an
occupied result directory then stops safely rather than starting over it.

This initial reuse contract is limited to complete-occupancy standard
amino-acid PDB input, a singlet transfer, and native overlap evaluation.
Custom residues/tails, disulfide definitions, GAMESS overlaps, initial-ADP
overrides, and later XYZ-mode transfers are not certified for automatic reuse.
Historical transfers without their original producer receipt cannot be
certified from today's library files. Unsupported modes may run normally in
a fresh directory, but do not receive a reuse certificate. The native reader
marks absent total energy as **unavailable**; it never reports a computed
energy of zero. The original FCHK is retained. Automatic legacy WFN/WFX energy
exports are skipped for ELMO rather than supplying fictitious energy metadata.

Automatic archive reuse for native molecular Tonto and the
separate non-Gaussian ADP commands is **not yet implemented**. External input
dependencies and optimized geometries are not accepted by the CRYSTAL adapter.

**Save without running/submitting** writes only `job_options.txt` and any
prepared sidecars. **OK - run locally** writes options and starts
`lamaGOET.sh`. **OK - submit to cluster** writes options and PBS script and
calls `qsub`. **Kill job** is available only for a process started by the local
GUI; it is not a cluster cancellation command. **Cancel** closes the form
without authorizing a calculation.

**Cancel**, **Kill job** and **OK** are placed in the fixed header to the right of
the lama logo, outside the scrolling tabs. Manual splitter resizing is retained.
