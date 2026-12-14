# Molecular Hirshfeld atom refinement

## Purpose and supported engines

Molecular HAR alternates an electronic-structure calculation on a finite
fragment with Tonto's stockholder partition and crystallographic least-squares
fit. The SCF-program selector determines the wavefunction producer and the
interchange format:

The partition is based on Hirshfeld's stockholder construction
([Hirshfeld, 1977](https://doi.org/10.1007/BF00549096)); its use in
wavefunction-based X-ray refinement follows the HAR formulations of
[Jayatilaka and Dittrich (2008)](https://doi.org/10.1107/S0108767308005709)
and [Capelli *et al.* (2014)](https://doi.org/10.1107/S2052252514014845).
These papers define the method; the engine adapters and safeguards described
below are lamaGOET/Tonto implementation details.

| GUI selection | Density/wavefunction route | Principal boundary |
|---|---|---|
| Tonto | native Tonto SCF | simplest and best-integrated molecular route |
| Gaussian | formatted checkpoint read by Tonto | Gaussian and Tonto methods/bases must be mutually interpretable |
| ORCA | Molden/ORCA-derived data | orbital convention and basis representation must be supported |
| OCC | formatted checkpoint | OCC output and requested method must be supported by the runner |
| ELMO database | transferred ELMOs, optional GAMESS-US overlap | protein/fragment-tail definitions require ELMO expertise |
| SC cluster optimization: Gaussian + Tonto | geometry optimization with a refreshed self-consistent cluster-charge field | theoretical optimization, not a crystallographic HAR; see {doc}`sccc` |
| SC cluster optimization: ORCA + Tonto | as above through ORCA | theoretical optimization, not a crystallographic HAR |

Crystal23 and CP2K are periodic routes and are described in
{doc}`periodic-har`. The lamaGOET/Tonto pHAR implementation and its original
legacy-XML applications were published by
[Chu *et al.* (2026)](https://doi.org/10.1021/acs.jpclett.5c03918); current
native-interface corrections and their validation scope are distinguished on
that page.

For publication, cite the exact external engine and version as well as the
HAR method: use Gaussian's [release-specific citation
guidance](https://gaussian.com/citation/), the
[ORCA program paper](https://doi.org/10.1063/5.0004608) and its
[method-specific guidance](https://orca-manual.mpi-muelheim.mpg.de/contents/appendix/public.html),
the [OCC paper](https://doi.org/10.21105/joss.09609), the
[ELMOdb databank paper](https://doi.org/10.1021/acs.jpca.8b09056), and, when
the ELMO route invokes it, the [GAMESS-US program
paper](https://doi.org/10.1063/5.0005188). Full citations and reporting rules
are collected in {doc}`references`.

## Saving atomic factors and trying a different refinement

Use this for molecular or periodic HAR when you want to compare structural
models with the **same electronic partition**.

1. On the **HAR** tab, scroll to **Tonto refinement options**. Just below
   **H positions**, select **Save atomic scattering factors (.tsf) in every
   Tonto cycle folder**. If disabled, uncheck the replay option on the next
   line. Run the job as usual, using one Tonto process.
   The electronic calculations and the HAR loop still run. For example,
   step 3 of job `example` writes `3.tonto_cycle.example/3.example.tsf`.
   When Tonto computes multiple partitions inside one invocation, look
   for `3.example.tsf.part-2.tsf`, `3.example.tsf.part-3.tsf`, etc. in
   that folder. Files are not overwritten. Check available disk space:
   the complex array alone takes 16 bytes per unique atom per scattering vector.
2. To test any saved step, open the job, select **One refinement from saved
   atomic factors — no new SCF**, and choose the corresponding `.tsf`.
   Keep the matching reflection data, wavelength and dispersion settings for
   a like-for-like comparison. The starting cell, sites, occupancies and
   displacement tensors come from the **selected partition**, not the
   currently displayed CIF or the coordinates at the end of that step.
3. Change the structural refinement settings and run. One fit can take
   many least-squares iterations, but it does not launch any electronic
   calculation or repartition the density. Inspect the new
   `JOBNAME.fixed.XXXXXXXX` folder, including the options snapshot,
   input checksums, `reference.cif`, and fit output. Check convergence
   before interpreting a result; a saved partition is not a certificate
   that the fit which followed it converged.

The table contains complex **atomic** contributions before thermal motion
and dispersion. An FCF contains summed structure factors and cannot replace
this file. The ordinary fit uses the structural settings, including
hydrogen treatment, fixed atoms, harmonic or Gram–Charlier ADPs, target,
weights, solver, extinction and dispersion, subject to their normal
compatibility rules. Multi-harmonic angular, Lissajous, shared-U mixture
and independent overtone fits use their own native joint solvers and
restrictions. Choosing a table does not make an unsupported combination
valid or turn these fits into conventional Gram–Charlier refinements.

Use a matching Tonto build and a conventional in-memory HAR partition.
This is not a wavefunction or a real-space density: it cannot replace a
new SCF for XCW, observed-density reconstruction or wavefunction exports.
The table is checked for corruption, cell, symmetry, site identities and
reciprocal-space coverage. Reflections can be reordered or omitted; a
request for an unavailable scattering vector stops the fit. If necessary
save a new partition with wider coverage. In particular, changing the
structural model does **not** update the electronic density. For a final
self-consistent HAR, run the chosen model through the full HAR loop.

## Molecular HAR cycle

For an external molecular program, lamaGOET performs:

1. Tonto reads the CIF, symmetry, ADPs, and reflections and creates the
   chemically complete calculation fragment requested by the user.
2. The selected program computes the current molecular wavefunction.
3. Tonto reads that program's output, constructs Hirshfeld atoms, calculates
   aspherical form factors, preprocesses the observations, and performs
   the Hirshfeld atom fit (`ha_fit`).
4. The cycle directory retains the electronic-structure input/output and
   Tonto input/output.
5. The refined geometry becomes the next electronic-structure geometry.
6. The loop ends when the maximum shift/s.u. is at or below the set convergency
   tolerance (`CONVTOL`), the maximum cycle limit is reached, or when the guarded
   stationary-wavefunction test establishes that the external calculation is repeating.
7. A final theoretical calculation is run at the accepted final geometry, then
   Tonto calculates residual density and final artifacts.

The terminal prints `maximum shift/esd` after each fit cycle. Inspect the
cycle-wise geometry, energy, and residuals rather than relying only on the
final line.

With Tonto selected, the equivalent wavefunction/fit loop is performed inside
Tonto. lamaGOET still writes and preserves the complete input and result set.

## Preparing a meaningful fragment

If the asymmetric unit cuts through a molecule, select **Complete molecule(s)
in CIF with Tonto**. Tonto's `defragment` path creates the finite fragment used
by the electronic-structure calculation while the crystallographic asymmetric
unit remains the object refined. Do not use this option for an infinite
connected periodic network: recursive completion can continue through the
network and exhaust memory.

The 3D viewer's manual grow modes serve a different purpose. They let the user
inspect and export a chosen starting fragment:

- **Complete fragments/molecules** follows connectivity;
- **Short contacts** includes neighbors within a user distance; and
- **van der Waals radii** uses radii plus a tolerance.

Similar options are also available using the options to include explicit cluster.

Export retains the source unit cell and symmetry. It does not convert the CIF
to P1. Tonto still refines the asymmetric unit after reading the exported
structure. Always inspect the export for duplicate atoms like an unintended
polymeric expansion.

## Method and basis

The method and basis boxes are editable. Their menus are conservative
program-specific suggestions, not an exhaustive statement of what an external
program can execute. Tonto has to reconstruct atomic form factors and
therefore an external method is suitable only when its exchange/correlation
content and the interchange file are supported at that boundary.

For Gaussian, the GUI canonicalizes legacy PBE aliases:

| User/legacy name | Gaussian route keyword |
|---|---|
| `pbe`, `pbepbe` | `PBEPBE` |
| `upbe`, `upbepbe` | `uPBEPBE` |
| `pbe0`, `pbe1pbe` | `PBE1PBE` |
| `upbe0`, `upbe1pbe` | `uPBE1PBE` |

Only choices known to have a matching Tonto treatment are suggested (which are
the ones shown as suggestions). The box remains editable for experts, but
entering a keyword does not implement a missing Tonto functional.

For BLYP, cite the Becke exchange and Lee--Yang--Parr correlation papers; for
PBE and PBE0, cite their primary functional papers. For a def2-family basis,
cite Weigend and Ahlrichs. These references are listed in
{doc}`references`; other methods and basis families require their own primary
citations.

### External and Basis Set Exchange definitions

Select **Input external basis set manually** to stage `basis_gen.txt`. The
Basis Set Exchange dialog selects an all-electron basis independently for each
element found in the loaded CIF. lamaGOET filters the menus through the
selected program's formatter, then writes its native external-basis file:

Basis definitions obtained this way come from the
[Basis Set Exchange](https://www.basissetexchange.org/) described by
[Pritchard *et al.* (2019)](https://doi.org/10.1021/acs.jcim.9b00725).
For reproducibility, archive the generated basis file and record the exact
per-element basis names, Basis Set Exchange revision/date, output format, and
lamaGOET revision; a menu label alone is not sufficient provenance.

- Gaussian general-basis blocks in `basis_gen.txt`, with one `****` delimiter
  for every element and no empty line between consecutive blocks;
- an ORCA `%basis` container with `NewGTO` records in `basis_gen.txt`;
- one MolSSI/Basis Set Exchange JSON document in `basis_gen.json` for OCC;
- a Tonto `gamess-us` basis library named `basis_gen`;
- CRYSTAL shell records with validated neutral-atom `CHE` populations and one
  final `99 0`; or
- CP2K basis records plus the element-to-basis mapping.

CRYSTAL23 expands its general-basis D, F, G, ... records as pure spherical
shells containing 5, 7, 9, ... functions. The native GRED importer retains
that same 2L+1 representation in Tonto and validates the imported basis
against CRYSTAL's central-cell overlap matrix before form factors are made.
This representation check is distinct from periodic conditioning: a correctly
converted spherical molecular basis can still be linearly dependent in a
crystal.

ELMOdb has no supported BSE export contract, so the button is hidden for that
program. Formatter acceptance proves that the file can be represented; it
does not prove that an SCF will converge or that a molecular basis will be
well conditioned in a periodic lattice.

An all-electron definition is necessary because Tonto forms a total electron
density. Effective-core-potential valence-only bases are not equivalent. For a
molecular calculation, additionally verify:

- the basis covers every element and charge state;
- spherical/Cartesian shell convention matches the interchange file;
- contractions and normalization are preserved; and
- diffuse functions do not cause numerical instability.

Gaussian jobs, including `gen` jobs produced from BSE, explicitly request
`6D 10F`; their formatted checkpoints therefore follow Tonto's established
Cartesian import path. OCC's generated MolSSI JSON declares `gto_spherical`,
so OCC is invoked with the staged JSON path, charge, multiplicity, and
`--spherical`. Tonto retains the resulting 5D/7F representation and converts
only at an output boundary that requires Cartesian primitives. ELMOdb does
not expose BSE; its formatted checkpoints use the Cartesian reader path through
`read_elmo_fchk_file`. A transferred ELMO density need not contain a total
energy: Tonto explicitly records this as unavailable, while ordinary Gaussian
FCHK imports still require total-energy metadata. ELMO's archived FCHK remains
the wavefunction artifact; legacy WFN/WFX energy exports are not fabricated.
See [completed-transfer reuse](gui-reference.md#save-run-submit-and-cancel)
for the supported PDB/library provenance checks. OCC's
non-orbital auxiliary bases are still resolved from the OCC installation data
directory. Tonto reads the generated native library from the calculation
directory rather than interpreting the external-basis sentinel `gen` as a
library name.

For Gaussian, **Use relativistic method** selects the supported scalar
Douglas--Kroll--Hess input route (`int=dkh`). It must be paired with an
explicitly DKH-optimized all-electron basis; an ordinary all-electron basis is
not automatically compatible. The underlying scalar-relativistic
transformation is due to
[Douglas and Kroll (1974)](https://doi.org/10.1016/0003-4916(74)90333-9)
and [Hess (1986)](https://doi.org/10.1103/PhysRevA.33.3742). This lamaGOET
route is a guarded Gaussian interface, not a claim that every Tonto or
external-program pathway implements DKH; see {doc}`limitations`.

## Crystal environment controls

### Self-consistent cluster charges

**Use SC cluster charges** surrounds the quantum fragment with charges
generated from the preceding Tonto description. The radius is in Å. **Complete
molecules** prevents the environmental construction from truncating neighboring
molecules. **Use dipoles** includes the supported multipoles. The ORCA-only
**Nuclear interaction** option requests the corresponding interaction in the
ORCA input.

The field is self-consistent only if the charges are regenerated as the model
changes. Compare a radius series and monitor whether central geometry and ADPs
are stable. A larger cluster is not automatically better if it introduces an
unbalanced boundary.

### Explicit molecules

**Use explicit cluster of molecules** adds complete quantum-mechanical
neighbors within the selected radius. It is more expensive than point charges
and can substantially change hydrogen bonds and polarization. Check the grown
cluster visually and test cluster-size convergence.

These environment controls are hidden for ELMOdb, Crystal23, and CP2K because
those workflows use different density/environment models.

## Reflection controls

**Write header** tells lamaGOET to describe whether the reflection values are
on F or F² and to pass the selected MERG code. For an unmerged data set, use a
code consistent with the anomalous-scattering treatment and intended Friedel
handling:

The MERG meanings and the optional SHELXL-compatible $F^2$ weighting and
damping controls follow the published
[SHELXL description](https://doi.org/10.1107/S2053229614024218) and its
[official instruction reference](https://shelx.uni-goettingen.de/shelxl_html.php).
They are alternative Tonto paths and do not silently replace Tonto's default
$F$ target and $1/u(F)^2$ weights.

| MERG | Rule implemented by lamaGOET/Tonto |
|---:|---|
| 0 | retain every observation and original indices |
| 1 | transform to the standard setting but do not merge observations |
| 2 | merge space-group equivalents; keep Friedel pairs separate for non-centrosymmetric groups |
| 3 | merge space-group equivalents and Friedel opposites |
| 4 | as MERG 3 and suppress anomalous-scattering corrections (`f''=0`) |

The significance cutoff is applied to individual observations before merging:
$F/u(F)$ for an $F$ target, or $I/u(I)$ for an $F^2$ target with inverse-sigma
weighting. A SHELXL-WGHT fit retains all merged observations in the least-
squares objective and reports its conventional `gt` subset at $I>2u(I)$; the
GUI therefore disables the editable cutoff for that mode. The current
aspherical $F_{calc}$ determines model-zero/systematic-absence pruning, and
the immutable unmerged observations are revisited after every new partition.
See {doc}`principles` for the lifecycle.

## Refinement controls

### Global atom mode

- **positions and ADPs** refines both for ordinary atoms;
- **positions only** fixes ADPs;
- **ADPs only** fixes coordinates; and
- **dynamic shapes only** appears only for experimental dynamic observed
  density and fixes both conventional coordinates and ADPs.

### Selective constraints

**Refine nothing for atom labels** fixes the listed labels. **Refine these
atoms isotropically** replaces their anisotropic displacement treatment with
the isotropic path. Enter exact CIF labels separated in the syntax accepted by
the existing runner; retain the generated `stdin` as the authoritative record.

Hydrogen positions and ADPs are separately selectable; **H atoms isotropic**
uses isotropic hydrogen displacement parameters. An anharmonic model can be
requested for named atoms at third and/or fourth order Gram-Charlier coefficients.
The number of parameters grows quickly, so verify data resolution, parameter
correlations, positive density/probability behavior, and significance.
Anisotropic H ADPs are supported in an aspherical HAR model.  They are usually
poorly determined by a spherical IAM, however, so lamaGOET warns when an IAM
stage combines Gram--Charlier parameters with freely refined anisotropic H
ADPs.  The warning does not alter the HAR setting.  For an IAM control, prefer
isotropic or fixed H ADPs (or a riding model) unless the data and conditioning
demonstrably support the larger parameter set.
Because this high-order objective is strongly nonlinear, enabling anharmonic
refinement promotes the undamped default to adaptive Levenberg--Marquardt and
uses minimum budgets of 20 trial steps and 200 inner iterations.  This rejects
objective-increasing/nonfinite trial geometries instead of carrying them into
the fragment rebuild.  An explicitly selected SHELXL-style damped solver is
retained.
The interpretation and reporting of such higher-order displacement models
should follow Johnson and Levy's Gram--Charlier treatment and the
crystallographic ADP conventions discussed by
[Johnson (1969)](https://doi.org/10.1107/S0567739469000325) and the
[IUCr ADP nomenclature report](https://doi.org/10.1107/S0108767396005697).
The per-atom PDF export can decompose the harmonic, third-order, and
fourth-order contributions without changing the refinement; see
{doc}`principles`, {doc}`plots`, and the XD comparison in {doc}`validation`.

**Elongate X-H bond lengths** sets starting B-H, C-H, N-H, and O-H distances.
These are starting-geometry controls, not restraints on the final HAR unless a
separate constraint is explicitly generated.

### IAM controls

**Start with Tonto IAM** provides an IAM fit before the aspherical cycles.
**Only perform Tonto IAM** is a control calculation and must not be presented
as HAR. An IAM comparison is strongly recommended because it checks reflection
processing and provides the baseline that the aspherical model is expected to
improve or explain.

## Convergence and safeguards

`Maximum shift/s.u.` is the structural stopping criterion. `Maximum HAR
cycles` is a safety cap, not a convergence criterion. The advanced energy and
SCF-RMSD tolerances detect a repeating external wavefunction, including a
two-cycle numerical oscillation caused by limited geometry precision. When the
wavefunction has demonstrably stopped changing, lamaGOET proceeds to final
residual calculation rather than consuming cycles indefinitely.

Do not lower thresholds merely to force termination. Inspect whether:

- the same geometry alternates at printed precision;
- the electronic energy and SCF RMSD repeat within configured tolerances;
- the largest shift belongs to a weak/disordered/anharmonic parameter; and
- the final residuals and geometry are stable over the last cycles.

## Experimental and extinction corrections

**Apply anomalous dispersion correction** resolves crystallographic $f'$ and
$f''$ for every element in the selected CIF at the wavelength shown in the
GUI. **FPRIME** uses the traditional Cromer--Liberman orbital-table algorithm
with the Kissel--Pratt correction and without the Jensen term. The table is
installed and checksum-verified by `install.sh`. **Brennan--Cowan** uses
Gemmi's implementation of that approximation. Hydrogen and helium are assigned
zero, as in the traditional tables. The review dialog shows the calculated
baseline and permits an explicit per-element override; an unchecked row keeps
the selected table value.

The GUI writes the *resolved numerical coefficients* to `job_options.txt`.
Consequently a cluster node does not recalculate them, require Gemmi or the
FPRIME table, or silently change after a library update. These are neutral
free-atom corrections; near-edge experiments should use measured or otherwise
experiment-specific values through the manual overrides.

This treatment is distinct from Gaussian's **Use Grimme dispersion (GD3BJ)**,
which modifies the electronic energy/model.

GD3BJ combines Grimme's D3 correction
([Grimme *et al.*, 2010](https://doi.org/10.1063/1.3382344)) with
Becke--Johnson damping
([Grimme, Ehrlich and Goerigk, 2011](https://doi.org/10.1002/jcc.21759));
it is not the crystallographic anomalous-dispersion correction applied to
atomic scattering factors.

**Refine extinction correction** exposes Zachariasen or Becker-Coppens. For
Becker-Coppens, select type, mosaic distribution, isotropic/anisotropic nature,
and a fixed absorption-weighted mean path length. Isotropic refinement can use
an ordinary HKL file: XD assumes 0.5 mm if its path column is missing, while
Tonto defaults to 0.3 mm. The anisotropic Tonto approximation is different from
XD's direction-cosine treatment. See {doc}`principles` and the CIF
reporting rules in {doc}`outputs`.
The terminology and required reporting follow the
[IUCr CIF extinction-method definition](https://www.iucr.org/__data/iucr/cifdic_html/3/CORE_DIC/Irefine_ls.extinction_method.html);
SHELXL's commonly used Zachariasen/Larson expression and refinement behavior
are documented in the
[SHELXL paper](https://doi.org/10.1107/S2053229614024218).

## Acceptance checklist

Before reporting a molecular HAR:

1. confirm chemical completeness and charge/multiplicity;
2. match every external atom and AO to the Tonto import;
3. compare IAM and HAR on the same reflection set and weights;
4. demonstrate fragment/environment and basis stability;
5. verify cycle convergence and positive, physically oriented ADPs;
6. inspect residual-density extrema and chemically meaningful features; and
7. archive all generated inputs, external outputs, `stdout`, `.lst`, CIF, and
   FCF/FCO files.
