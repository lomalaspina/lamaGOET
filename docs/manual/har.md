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
   step 3 of job `example` archives `3.tonto_cycle.example/3.example.tsf.gz`.
   When Tonto computes multiple partitions inside one invocation, look
   for `3.example.tsf.part-2.tsf.gz`, `3.example.tsf.part-3.tsf.gz`, etc. in
   that folder. Both runners verify the [cycle backups](outputs.md#saved-atomic-scattering-factors-tsf)
   before removing the original files. Allow space for the plain and compressed copies:
   the complex array alone takes 16 bytes per unique atom per scattering vector.
2. To test any saved step, open the job, select **One refinement from saved
   atomic factors — no new SCF**, and choose the corresponding `.tsf.gz`
   or an older uncompressed `.tsf`. No manual decompression is needed. Allow
   room for one temporary plain file in the new result directory. The runner
   checks the restored data and removes this temporary file on exit.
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
compatibility rules. With a new displacement model, replay uses the
same joint design as the normal HAR structural step described below.
There is no electronic calculation and no claim of outer HAR convergence.

Use a matching Tonto build and a conventional in-memory HAR partition.
This is not a wavefunction or a real-space density: it cannot replace a
new SCF for XCW, observed-density reconstruction or wavefunction exports.
The table is checked for corruption, cell, symmetry, site identities and
reciprocal-space coverage. Reflections can be reordered or omitted; a
request for an unavailable scattering vector stops the fit. If necessary
save a new partition with wider coverage. In particular, changing the
structural model does **not** update the electronic density. For a final
self-consistent HAR, run the chosen model through the full HAR loop.

For [λ/2 contamination](#half-wavelength-contamination), use **one measured
reflection file**, as usual. A TSF is a table of **calculated atomic factors**.
With the correction enabled when saving, Tonto also calculates and stores
the doubled scattering vectors. An older TSF can be replayed only if it
covers every requested vector, including those partners. If any are missing,
regenerate the table from the electronic density with the correction enabled.
Do not add artificial observations to the HKL file.

### How Tonto constructs the TSF

A TSF is a snapshot **between the electronic partition and the structural
fit**. It stores one complex number per unique fragment atom and required
scattering vector. Saving the individual contributions, rather than only
their sum, is what lets a later fit change one atom's position or displacement
model without recalculating the electronic density. As related prior work,
[Midgley et al. (2019), §2](https://arxiv.org/abs/1911.08847) describe the
Olex2 TSC format for tabulating complex atomic form factors by reflection.
Tonto's TSF was developed independently. The files are not interchangeable:
TSC tabulates atom-centred factors, whereas TSF includes the phase of each
atom at its saved reference position. Neither table is the summed crystal
structure factor reported in an FCF.

**1. Partition the density.** Let $\rho(\mathbf r)$ be the static electron
density for the current geometry. In the usual Hirshfeld construction the
proatom densities $\rho_b^0$ define the fraction of that density assigned
to atom $a$:

$$
w_a(\mathbf r)=
\frac{\rho_a^0(\mathbf r-\mathbf r_a^0)}
     {\sum_b \rho_b^0(\mathbf r-\mathbf r_b^0)},\qquad
\rho_a(\mathbf r)=w_a(\mathbf r)\rho(\mathbf r).
$$

Here $\mathbf r_a^0$ is the Cartesian position at partitioning. The denominator
uses the environment of the selected stockholder model, including the
appropriate images for periodic weights. An iterative stockholder model
uses its updated proatoms. The TSF records the resulting Fourier samples,
not the proatoms or the grid. It cannot be used to change the partition.

**2. Fourier transform each atom.** If the direct cell vectors form the
columns of $D$, the scattering vector for Miller indices $\mathbf h$ is
$\mathbf q_{\mathbf h}=2\pi D^{-T}\mathbf h$. Tonto uses Cartesian coordinates
in bohr and vectors in inverse bohr. With its positive phase convention,

$$
b_a(\mathbf q)=\int \rho_a(\mathbf r)e^{i\mathbf q\cdot\mathbf r}
\,d^3\mathbf r
\simeq\sum_p v_{ap}\,w_a(\mathbf r_{ap})\,\rho(\mathbf r_{ap})
\,e^{i\mathbf q\cdot\mathbf r_{ap}} .
$$

The grid point $\mathbf r_{ap}$ has quadrature weight $v_{ap}$ before the
stockholder weight. The real and imaginary parts are the corresponding
cosine and sine sums. This transform uses the **absolute** grid positions:
the reference atom phase is already present. Even a real atomic density
can have a complex transform.

**3. Apply site symmetry and normalization.** Write $H_a$ for the operations
that leave the reference site fixed modulo a lattice translation, and
$m_a=|H_a|$. For an operation $s$, let $R_s$ and $\mathbf t_s$ be its Cartesian
rotation and translation. The site average of an absolute-position transform
at reciprocal-lattice vectors is

$$
\mathcal P_a b_a(\mathbf q)=
\frac{1}{m_a}\sum_{s\in H_a} e^{i\mathbf q\cdot\mathbf t_s}
 b_a(R_s^T\mathbf q),\qquad
B_a(\mathbf q)=c_a\,\mathcal P_a b_a(\mathbf q).
$$

$B_a$ is the static factor saved by Tonto. Averaging enforces the site
symmetry of the density. The separate factor $1/m_a$ in $c_a$ corrects
for counting the same site repeatedly when summing over all space-group
operations in one cell. For example, two operations mapping an atom onto
itself must not double its contribution.

In the standard molecular Hirshfeld path $c_a=o_a/m_a$, where $o_a$ is
the site occupancy used by Tonto. The CRYSTAL23 partition instead uses
$c_a=1/m_a$ on the grid integral of the imported density, **without an
additional occupancy multiplication at that step**. These agree for fully
occupied sites. The writer stores the already normalized, symmetrized array
unchanged. Do not multiply it by occupancy again on input. A recorded
occupancy is also an identity check, not a way to generate missing
disorder-component wavefunctions.

### What changes when a TSF is replayed?

The stored geometry and ADPs define the starting point. In a rigid-atom fit
the electronic shape is held fixed in the reference frame. For a trial
position $\mathbf r_a$, Tonto changes the phase by the **shift**, not by
the absolute position a second time:

$$
B_a^{\rm trial}(\mathbf q)=B_a(\mathbf q)
  e^{i\mathbf q\cdot(\mathbf r_a-\mathbf r_a^0)} .
$$

For a displacement $\mathbf u_a$ about the trial position, the motion factor
is $\Phi_a(\mathbf q)=\langle e^{i\mathbf q\cdot\mathbf u_a}\rangle$.
A Gaussian ADP gives $\Phi_a=\exp[-\mathbf q^TU_a\mathbf q/2]$. For another
supported ADP model the fit evaluates that model's factor instead. The
reference $U_a$ is saved as metadata, **not** multiplied into $B_a$.

Let $G$ contain all symmetry operations in one cell and set
$\mathbf q_g=R_g^T\mathbf q_{\mathbf h}$. The electronic contribution is

$$
F_{\rm el}(\mathbf h)=\sum_{g\in G} e^{i\mathbf q_{\mathbf h}\cdot\mathbf t_g}
 \sum_a B_a^{\rm trial}(\mathbf q_g)\,\Phi_a(\mathbf q_g).
$$

For example, in P1 a shift of one atom by a fractional $\Delta x$ along
$\mathbf a$ multiplies its term by $e^{2\pi i h\Delta x}$, leaving every
other atom's term unchanged. An FCF containing only the summed result
cannot recover this decomposition.

For the convention that adds anomalous scattering to the calculation,
$F_{\rm calc}=F_{\rm el}+F_{\rm disp}$. The fit constructs $F_{\rm disp}$
separately from the selected $f'_a+i f''_a$, positions, occupancy, symmetry
and thermal factors. Real electronic density gives
$B_a(-\mathbf q)=B_a(\mathbf q)^*$; this conjugation rule does **not** apply
to the anomalous term. Without extinction, examples of the predicted
amplitude and intensity are $k|F_{\rm calc}|$ and $k^2|F_{\rm calc}|^2$,
where $k$ denotes an amplitude scale. Scale, weighting and any supported
extinction correction belong to the fit, not the saved array.

**Comparing a reconstructed factor with an FCF.** The final FCF uses the
updated coordinates and ADPs. After the last conventional Gauss–Newton
shift, Tonto refreshes the calculated factors without applying another
structural shift or recomputing the electronic partition. Use the
high-precision CIF coordinates and tensors for comparisons; the standard
CIF and FCF columns are rounded. Older builds could export the evaluation
before the last shift when fitting against $F$.

**File and reflection checks.** The V1 binary stream records the cell,
space-group symbol and operations, partition label, ordered atom identities,
site factors, occupancies, reference Cartesian positions and ADP tensors.
Each subsequent vector row contains three real coordinates and the real
and imaginary parts for every unique atom, all in double precision. For
$N_q$ vector rows and $N_a$ atoms, the rows alone take
$N_q(24+16N_a)$ bytes before compression. Symmetry-related directions can
require more rows than the number of measured reflections.

The reader checks the format, exact length, CRC32, cell, operations,
ordered sites and reference geometry. It matches vectors by reciprocal
indices and Cartesian agreement, preferring a direct match over a conjugated
mate. It does not interpolate a missing direction. Reordering or omitting
reflections is possible; adding reflections outside the saved coverage
requires another partition. Keep the original calculation records for
the electronic method and basis: a checksum verifies data integrity, not
the scientific suitability of a partition.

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

### Which CIF carries the geometry between cycles?

For molecular HAR, keep the **whole calculation fragment**. The
`.fractional.cif1` and `.cartesian.cif2` files include the generated neighbours
in the user's selected cluster. The latter preserves the Cartesian geometry
used for the final external molecular wavefunction. Do not substitute
`.archive.cif`: it contains the independent sites only. A symmetry mate
translated by a unit cell is crystallographically equivalent but may be a
different neighbour in a finite calculation.

For ordinary periodic HAR with **CRYSTAL23 or CP2K**, subsequent fits read
the previous cycle's `.archive.cif` to keep the original choice of asymmetric
unit, labels and tensor orientations. This does not wrap coordinates into
the unit cell or change an existing result. A model with a separate local
Gaussian displacement tensor must continue from its matching local tensor
and model state, not from the total displacement tensor in a reporting CIF.

(normal-ha-distributions)=
## Refining a displacement distribution in HAR

Choose the electronic program and the usual HAR settings, then choose a
displacement model and list the independent target labels from the input
CIF. No extra solver or scattering-source switch is needed. **Off** keeps
the ordinary harmonic model. **Only perform Tonto IAM** is a separate
spherical-atom control, not an alternative source of HAR factors.

The joint route requires a build advertising `ha_adp_v2` and one Tonto
process. Each cycle runs one normal `ha_fit` using the current density.
The standalone displacement driver's time budget does not apply to
normal HAR. Set the maximum number of HAR cycles in Advanced HAR.
The fit and outer convergence tests still apply at every cycle.
The QC calculation supplies the electronic scattering factors; the
least-squares step fits coordinates, local Gaussian U and shape together.
Select one family: [multi-harmonic angular](curved-adp.md),
[shared-phase Lissajous or independent overtones](lissajous-adp.md), or
[shared-U mixture](shared-u-mixture-adp.md). Targets must have free
anisotropic local U. Other atoms can use the ordinary H position, riding,
isotropic or fixed-atom settings. Do not select symmetry-generated copies.

* **Molecular:** use a restricted singlet, no embedding and conventional
  molecular Hirshfeld partitioning. Use Tonto, Gaussian, ORCA or OCC.
  Choose molecular completion, a radius selection, or both. With both
  enabled, Tonto first completes the molecule in the initial folder's
  `completion/` subdirectory. The radius step reads that completed
  fractional CIF. Both steps run only during setup. A missing or duplicated
  label stops preparation before the electronic calculation.
  The next cycle keeps every atom, image, label and local tensor in the
  ordered fragment. Do not use a reporting archive to rebuild the cluster.
* **Periodic:** use CRYSTAL23 GRED or restricted native CP2K with periodic
  stockholder weights. Carry the original asymmetric-unit representatives
  forward, not the molecular image nearest some chosen centre.
* **Saved factors:** select the TSF and matching reflections for a single
  structural fit. No new SCF is performed. A table without calculated
  doubled-index factors cannot be used for the half-wavelength correction.

Choose Gauss–Newton or Levenberg–Marquardt in the ordinary refinement
controls. SHELXL-style fixed damping is a Gauss–Newton variant, independent
of the reflection weighting scheme. Use F with sigma weights, or F² with
sigma or SHELXL weights. Scalar Zachariasen extinction, dispersion and a
refined half-wavelength fraction are optional. Simultaneous Gram–Charlier
terms, multiple scales, Becker–Coppens extinction and XCW are not available
in this path. Normal `ha_fit` handles [specific shared-U symmetry
boundaries](shared-u-mixture-adp.md#conditional-uncertainties-in-normal-har)
with the selected solver. It does not switch to a standalone boundary solver.

For a noncentrosymmetric structure, **Advanced HAR → Absolute-structure
analysis → Calculate post-refinement Flack x** also works with these
distributions, including a single saved-factor fit. Use **MERG 2** and
anomalous dispersion, and leave the λ/2 correction off. Tonto estimates
the inversion fraction from Friedel pairs **after** the structural fit;
it does not add a parameter to the normal equations. The archive CIF
reports the estimate with its standard uncertainty. The cycle or replay
receipt records the CIF value and quotient count under
`post_refinement_flack`. If the estimate is unavailable (for example,
no informative pairs), a dot in the CIF does **not** mean zero.

The ordinary stopping checks still apply. The additional undamped metric
and relative parameter step must each be below $10^{-9}$, and the relative
weight change below $10^{-8}$. A small damped step is insufficient.
A rank loss or uncertified boundary stops the calculation. These checks
test numerical convergence, not whether the data uniquely determine a
physical motion. In an outer HAR, at least two accepted fits are needed;
both the energy change and maximum shift/ESD must meet the chosen limits.

Keep the [complete numbered cycle folder](outputs.md#finding-a-non-gaussian-adp-result).
For a full joint HAR, **converged fit** and **final residual map** are
different steps. The last `ha_fit` changes the geometry. lamaGOET therefore
runs the selected electronic-structure program once more at that refined
geometry, partitions the new density, and asks Tonto for
`ha_residuals_only`. The accepted positions, local U, displacement
distribution, scale, extinction and λ/2 fraction are held fixed. There is
no additional least-squares step. This final SCF does not count against
the limit on fitting cycles.

The standard map is automatic. The optional nominal SHELXL FMAP 2 map
uses the same new complex factors, accepted observations and grid. Omitted
reflections are not restored. A saved-factor replay is different by design:
it evaluates the supplied density without an SCF. Do not reconstruct the
maps by applying a Gaussian to the reporting CIF.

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

### Optional KRED verification for CRYSTAL23 HAR

Select **CRYSTAL23**, choose the **GRED** density interface and enable
**Verify Bloch orbitals with KRED before each HAR fit**. In batch input use
`CRYSTAL_CHECK_KRED="true"`. The default is off. This requires a Tonto
build with `check_har_kred=`. It applies to ordinary periodic HAR, including
joint displacement-model refinement, not IAM, saved-factor replay or XCW.
It does not enable unrestricted periodic XCW.

For a fresh calculation, lamaGOET runs NEWK on the SCF mesh in the
properties step before CRYAPI_OUT. The orbitals require extra time, disk
and memory. Both GRED and KRED are archived as gzip files in that SCF
cycle. Automatic reuse with this option on requires **both files from
the same successful cycle**. A GRED-only archive remains usable with
this option off. Reusing a completed density differs from using a
previous wavefunction as a guess for a new SCF.

GRED supplies the basis and the real-space matrices. HAR uses the total
charge density (alpha plus beta for a collinear unrestricted calculation).
KRED supplies real or complex Bloch coefficients on the full mesh, with
energies, occupations and integration weights indexed by irreducible
k point. Before fitting, Tonto checks the reciprocal lattice, mesh,
symmetry stars and occupations. For each spin it verifies
$C^\dagger S C=I$ and the electron count, tests the space-group
symmetry of the occupied projector and spectral operator, and compares
$SC\varepsilon C^\dagger S$ with the Fourier-transformed GRED
operator. Individual orbital phases are not compared. The reported
central density difference is diagnostic: the direct SCF density and
the projector from NEWK need not be identical. No KRED density replaces
the GRED density in the fit.

For a centred cell the comparison uses the **primitive** direct lattice
$D$ from GRED and reciprocal vectors $B$ from KRED, both as columns, with
$D^{\mathsf{T}} B = 2\pi I$. This is a consistency check, not a change of
the input asymmetric unit. A matching lattice does not certify the
orbitals: the opposite-$k$ and space-group tests must still pass for
each spin. A failure stops the checked fit; the runner does not silently
switch to another properties executable or discard the failed check.

Look for **HAR KRED checks passed for all spin channels; GRED density
retained** in the Tonto output. Missing files, failed checks or unsupported
occupations stop the checked fit. This implementation assumes integer
occupations, a full unshifted mesh and spatial symmetry preserved within
each spin channel; it does not handle magnetic operations exchanging
the spins. The workspace guard limits the number of full-mesh points
times the square of the basis size to 30 million. Passing the checks
does not establish that the electronic state is the physical ground state.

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
only at an output boundary that requires Cartesian primitives. The OCC
reader (`read_occ_fchk_file`) checks the producer marker and requires
a finite SCF energy. A separate total energy, if present, must agree.
Do not remove Gaussian checkpoint lines starting with `#`: they can
belong to the route array rather than being comments. ELMOdb does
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
requested for named atoms using third- and/or fourth-order Gram–Charlier coefficients.
Use the **exact asymmetric-unit labels** in the input CIF, not the labels
of symmetry copies in a grown view or the CRYSTAL atom listing. For example,
if the CIF lists `V` and `Ni`, select `V` with third order only and put
`Ni` with fourth order only in a separate row. Do not change these to
`V1` and `Ni1` unless those are the actual site labels. For a saved-factor
replay the reference is the **TSF**, even if another CIF is displayed.
lamaGOET checks the main entry and the additional rows before running;
it reports unknown or ambiguous labels without renaming atoms.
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

### Half-wavelength contamination

Select **Refine λ/2 contamination fraction** below the extinction controls.
Use the original measured reflection list. Each integrated spot is one
observation: a reflection at $\mathbf h=(h,k,l)$ for wavelength $\lambda$
can coincide with scattering at $2\mathbf h=(2h,2k,2l)$ for $\lambda/2$.
Tonto calculates both, including partners beyond the measured resolution.
An omitted observation contributes no residual or weight. Its indices can
still occur as a **calculated** partner of a retained observation.

For the multi-harmonic angular, shared-phase Lissajous, shared-U mixture
and independent-axis overtone routes, let $F_1$ and $F_2$ be the complex
structure factors of the **same** structure and displacement model at
$\mathbf q$ and $2\mathbf q$. With intensity scale $k$ and amplitude
attenuation $E_j$ (one without extinction),

$
I_{\rm pred}(\mathbf h)=k\left[E_1^2|F_1|^2+
                   \alpha E_2^2|F_2|^2\right].
$

The two contributions add as intensities, not amplitudes. The $F$ target
uses $\sqrt{I_{\rm pred}}$ with $\sigma(F)$; the $F^2$ target uses
$I_{\rm pred}$ with sigma or SHELXL weights. If selected, the same scalar
Zachariasen parameter applies at both wavelengths: the $\lambda^3$ factor
is eight times smaller for the second term at the same Bragg angle.
Dispersion uses separate tables. Manual $f',f''$ at the primary wavelength
are retained; the second table is evaluated at $\lambda/2$ from the
selected source. The effective fraction $\alpha$ absorbs the relative
instrumental response. It is one nonnegative parameter for the dataset,
not an occupancy or a parameter per atom.

A starting value of zero **still requests refinement**. Uncheck the box
to omit the correction. Tonto estimates the starting contamination and
optional extinction at the input geometry, then refines them jointly
with the structural and shape parameters, profiling the common scale.
The ordinary convergence and rank tests still apply. These opt-in fits
require an interior solution for a conventional covariance: zero fraction,
an unresolved shape boundary or rank loss does not certify a usable
uncertainty. For a [certified shared-U symmetry boundary](shared-u-mixture-adp.md#conditional-uncertainties-in-normal-har),
normal `ha_fit` can propagate the correlations with the refined fraction
within the boundary. No ESD is available for a direction excluded by
the symmetry reduction. This option does not enable XCW,
XWR, Flack estimation or fixed-parameter evaluation with a refined fraction.

For normal HAR, check `lambda_half_fraction` in `ha_adp.summary` and
the joint `ha_adp.covariance`. For the standalone model command the LIST 6
FCF subtracts the calculated $\lambda/2$ intensity and removes the
primary scale and attenuation for the map. It keeps the primary phase,
and records the complex partner separately. The observation sigma there
is conditional on the fitted corrections. Do not subtract the partner
again or treat it as another measured reflection.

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
