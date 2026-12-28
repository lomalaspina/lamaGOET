# Output files and scientific interpretation

lamaGOET deliberately retains both a human-readable summary and the machine
artifacts needed to audit a refinement. In the names below, `JOBNAME` is the
value entered as **Job name** and `J` is a one-based outer-cycle number.

## Primary results

```{tabularcolumns} \X{25}{100}\X{40}{100}\X{35}{100}
```

| File | Meaning | Recommended use |
|---|---|---|
| `JOBNAME.lst` | Consolidated lamaGOET report: program/cycle progress, energies, maximum shift/e.s.d., final refinement statistics, and residual-density extrema | First file to inspect; cite numerical results only after checking the corresponding CIF/FCF |
| `JOBNAME.archive.cif` | Crystallographic archive produced by Tonto | Deposition-oriented result; verify all data-quality, refinement, extinction, and uncertainty fields |
| `JOBNAME.fractional.cif` | Refined structure in fractional coordinates | Restarting a crystallographic calculation and comparing fractional parameters |
| `JOBNAME.cartesian.cif` | Refined structure expressed in Cartesian coordinates | Geometry inspection; not a replacement for the archive CIF |
| `JOBNAME.archive.fcf` | Observed and calculated reflection data from the final model | Difference maps and independent reflection-level checks |
| `J.JOBNAME.tsf.gz` | Static atomic scattering factors saved in `J.tonto_cycle.JOBNAME` when enabled | Try another structural refinement with the same electronic partition and no new SCF |
| `positive.model.json` or `curved.model.json` | Displacement-cloud manifest in the corresponding Tonto cycle | Open in the cloud viewer; keep the individual target files alongside it |
| `JOBNAME.archive.fco` | Tonto reflection output used by compatible downstream workflows | Retain with the calculation; format support varies between programs |
| `JOBNAME.residual_density,cell.cube` | Final residual density on a unit-cell grid, when requested | Three-dimensional inspection of model deficiencies |

The archive CIF and FCF are the authoritative crystallographic pair. The
listing is a readable digest, not a substitute for them.

## Cycle directories

Molecular and periodic HAR calculations create directories such as
`1.tonto_cycle.JOBNAME`, `2.tonto_cycle.JOBNAME`, and program-specific
wavefunction-cycle directories. They retain the `stdin`, `stdout`, geometry,
reflection, and density artifacts belonging to that outer cycle. XCW uses
analogous `J.XCW_cycle.JOBNAME` directories.

### Finding a non-Gaussian ADP result

In [normal HAR](har.md#refining-a-displacement-distribution-in-har),
Tonto refines shape, local Gaussian U and the other free
structural parameters **together**, using the same density and reflections.
For example, if you reuse SCF 7 and the first Tonto cycle is 8, open
`8.tonto_cycle.JOBNAME/positive.model.json` for a shared-U mixture or
independent overtone. Open `8.tonto_cycle.JOBNAME/curved.model.json` for
angular models or `8.tonto_cycle.JOBNAME/lissajous.model.json` for the
shared-phase model. The file name identifies the
model family, not another refinement. Keep the whole cycle folder:
the display CIF contains total U, not the local U needed for continuation.

Check `status converged` or `status constrained_converged` in `ha_adp.summary`
for the **structural fit**. For constrained fits read the uncertainty
qualification; directions excluded by the boundary have no ordinary ESD.
`accepted.json` records the input hashes, source density number, energy
and cycle status. Only the final converged HAR cycle has a matching
`converged.json`. An interrupted folder is not proof of success.
See `process.log` and `stdout` if the step failed.

* `J.JOBNAME.archive.cif` reports the total second moment.
  `J.JOBNAME.archive.fcf` uses the fitted model, not its Gaussian equivalent.
* `ha_adp.geometry`, `ha_adp.covariance` and `ha_adp.observations` record
  the geometry, joint parameter covariance and actual working reflections.
* `ha_adp.restart` belongs with the exact local Gaussian tensors and
  geometry: use the molecular fragment (`ha_adp.fragment.cif1`) or the
  periodic asymmetric unit (`ha_adp.local.cif`) as appropriate. The runner
  prepares the next input automatically. Do not interchange these files.
* For full HAR the **next** numbered folder holds `residuals.json`,
  `JOBNAME.residual_density,cell.cube` and, when requested, the comparison
  `JOBNAME.shelxl_residual_density,cell.cube`. These use the final SCF.

#### Reading the fitted shape parameters and standard uncertainties

In an archive CIF produced by a joint `ha_fit`, search for
`_tonto_adp_parameter_label`. Each row is keyed by the asymmetric-unit
label and parameter name. Read `_value` and `_su` side by side, in the
units in `_unit`. For example, a separation of 0.100 Å and an SU of
0.004 Å would usually be printed as 0.100(4) Å. Separate columns preserve
the full precision. These are Tonto extension fields. General CIF readers
can continue to use the conventional total U tensor.

* `local` reports the shared local Gaussian tensor in Å². The six entries
  need not be independent. A component fixed by symmetry has role
  `constrained` and SU `.`.
* `shape` reports the fitted components: angular coefficients and angles
  (and log length for a free radius), Lissajous amplitudes, relative phases
  and rotations, independent-axis amplitudes, enabled overtones and
  rotations, or U-mix separations and logit. The Cartesian frame is that
  of the unique fragment representative. Winding numbers are fixed inputs.
* `derived` gives quantities such as the population or mean length. These
  do not add parameters. `?` denotes an unavailable uncertainty, including
  an excluded shape direction at a boundary. When
  `_tonto_adp_uncertainty` is `tangent_only`, the other SUs are conditional
  on the active constraints, not confidence intervals away from them.

Standalone model fits default to `1.tonto_cycle.JOBNAME`. Check
`run.json` and the model summary for their status. Saved-factor replay
keeps its own uniquely named result folder, separate from the source cycle.
For a joint distribution replay, `verified-fit.json` records the selected
solver, objective, fitted nuisance terms, rank and output hashes after
checking the certificate and covariance. This confirms **one structural
fit**, not self-consistency of an outer HAR. A failed verification does
not produce this receipt.

### Saved atomic scattering factors (.tsf)

On the **HAR** tab, under **Tonto refinement options** just below **H positions**,
select **Save atomic scattering factors (.tsf) in every Tonto cycle folder**.
Use one Tonto process. For a job named `example`, cycle 3 writes its backup here:

```text
3.tonto_cycle.example/3.example.tsf.gz
```

Additional partitions from the same invocation are saved alongside it,
for example `3.example.tsf.part-2.tsf.gz`. Tonto writes plain `.tsf` files.
After a successful cycle, lamaGOET checks the files and verifies each gzip
archive by comparing the decompressed bytes (size and SHA-256) with the
original. Only then does it remove the plain working copies. Failed cycles
are not automatically compressed. Older backups are not changed.

Unlike the summed structure factors in an FCF, a `.tsf` stores complex
contributions for individual atoms before thermal motion and dispersion.
It is not a wavefunction. To compare refinements, select **One refinement
from saved atomic factors — no new SCF** and browse to the desired cycle's
file, either `.tsf.gz` or `.tsf`. The starting geometry and ADPs belong to that partition, not necessarily
to the final CIF. See [saving and reusing atomic factors](har.md#saving-atomic-factors-and-trying-a-different-refinement)
for reflection coverage, model restrictions and the final HAR step.
The [TSF derivation](har.md#how-tonto-constructs-the-tsf) explains the
atomic Fourier transform, site normalization and how Tonto reconstructs
the structure factors during a fit.

### CRYSTAL density archives and disk space

Both local and cluster runners save the current GRED and, when CRYSTAL
produces it, KRED in each `I.Crystal14.cycle.JOBNAME` directory as
`I.JOBNAME.GRED.gz` and `I.JOBNAME.KRED.gz`. The internal directory name
`Crystal14` also applies to CRYSTAL23. XML is archived similarly when XML
retention is enabled. Absence of KRED is normal when that properties
calculation did not request or produce it; archiving does not request a new
eigenvector calculation or change the selected GRED/XML import route.

The properties listing is different: only the **latest successful**
`JOBNAME.outp.gz` is kept in the working directory. It is not copied into
each cycle. For example, read it with `gzip -dc sample.outp.gz | less`.
The SCF output is separate. Both runners keep **each** successful SCF log
as `I.JOBNAME.out.gz` in its cycle folder. For example, use
`gzip -dc 7.Crystal14.cycle.sample/7.sample.out.gz | less`.
The uncompressed working log stays available while energy, restart and
refinement checks need it. On successful exit, an identical working copy
is removed only after comparison with that cycle's gzip. A changed copy
is retained. Failed jobs may still contain plain logs.

The same policy applies to ORCA and OCC cycle logs and to the corresponding
ELMO transfer and GAMESS overlap listings. CP2K's `.cp2k.out` is also
an input to Tonto, so compression of fresh CP2K logs waits until the
workflow finishes successfully. Archive reuse accepts plain or gzipped
logs and validates the original bytes against any producer receipt.
If both forms exist, they must agree. Unpacking happens in staging, not
in the source cycle.

The full properties listing is not used to restore a completed SCF.

Each gzip is written to a temporary file and read back to verify its exact
uncompressed SHA-256 and byte count before publication. A numbered archive
is never overwritten. The rolling log changes only when its replacement
has passed verification. A failed compression stops the runner and leaves
the source available for diagnosis.

Tonto reads uncompressed working GRED/KRED during the job, including final
maps and requested exports. At successful completion the runner rechecks
the available pair against the numbered archives before removing those
working copies. If verification fails, inspect the reported files before
restarting. Reusing a previous archive alone does not trigger cleanup.
These are lossless gzip files, not ZIP bundles.

For an **offline** historical file, the optional command below verifies the
archive before removing the uncompressed original. Do not use it on a running
or paused calculation, a file being moved, or a checkpoint another job needs.
Use the lamaGOET Python environment, with the checkout on `PYTHONPATH`:

```bash
python -m lamagoet_tools.crystal_archive \
  old.GRED old.GRED.gz --remove-source
```

Restore a working copy with `gzip -dk old.GRED.gz`; keep the archive until the
restored copy has been checked. Compressing files inside WSL frees Linux disk
space but does not necessarily reduce the Windows virtual-disk file. Offline
WSL disk compaction is a separate operation and must not interrupt calculations.

Do not compare two files solely by their cycle number. In an external-program
HAR cycle, the theoretical calculation before a Tonto fit belongs to the
starting geometry, while the calculation immediately after the fit belongs to
that cycle's final geometry. lamaGOET's energy table follows this distinction:

$$
\Delta E_J = E(\text{final geometry of cycle }J)
             - E(\text{final geometry of cycle }J-1).
$$

The `maximum shift/e.s.d.` is the geometry-refinement convergence diagnostic.
It is not a wavefunction convergence threshold and should be read together
with the energy and structural changes.

## CIF statistics

The current compatible Tonto writes data-set and refinement quantities from
the actual reflection population used at the relevant stage. Important items
include:

| CIF item | Interpretation |
|---|---|
| `_diffrn_reflns_number` | Number of measured observations represented by the unmerged data set |
| `_diffrn_reflns_av_R_equivalents` | Agreement of symmetry-equivalent measured intensities |
| `_diffrn_reflns_av_unetI/netI` | Mean uncertainty-to-net-intensity measure defined by the CIF Core dictionary |
| `_diffrn_reflns_limit_*_{min,max}` | Measured index limits before symmetry merging |
| `_diffrn_reflns_theta_{min,max,full}` | Angular limits/completeness threshold derived from the measurement set |
| `_reflns_number_total` | Unique reflections entering the reported refinement statistic |
| `_reflns_number_gt` | Unique reflections satisfying the reported observed-reflection criterion |
| `_refine_ls_R_factor_{all,gt}` | Conventional residual over all or observed reflections |
| `_refine_ls_wR_factor_{all,gt}` | Weighted residual for the indicated population |
| `_refine_ls_goodness_of_fit_{all,gt}` | Goodness of fit for the indicated population and refined-parameter count |

The suffixes `all`, `gt`, and the historical Tonto alias `ref` must not be
treated as interchangeable labels. The archive writer recomputes each value
for its stated population. The definitions follow the [IUCr CIF Core
dictionary](https://www.iucr.org/resources/cif/dictionaries/cif_core); see
{doc}`references` for the archival standard.

### Scale and extinction

Tonto refines an amplitude scale, whereas some programs display an intensity
scale or a differently normalized quantity. Squaring or comparing printed
numbers without first matching the definitions can therefore create an
apparent order-of-magnitude discrepancy with no difference in fitted
intensities. Compare calculated reflections and residuals, not just the raw
scale value.

When extinction is refined, the CIF should contain:

- `_refine_ls_extinction_method`;
- `_refine_ls_extinction_expression`;
- `_refine_ls_extinction_coef`, including its standard uncertainty when
  available.

Zachariasen--Larson and Becker--Coppens models are different physical models;
their coefficients are not directly interchangeable. For anisotropic or
mixed Becker--Coppens models, multiple parameters may additionally require a
description in `_refine_special_details`. The required nomenclature is set by
the [IUCr extinction-method
definition](https://www.iucr.org/__data/iucr/cifdic_html/3/CORE_DIC/Irefine_ls.extinction_method.html);
the primary model papers are collected in {doc}`references`.

### Post-refinement Flack result

When **Calculate post-refinement Flack x** is enabled and a valid Parsons
regression is available, Tonto prints a labelled absolute-structure block in
`stdout` containing $x$, its standard uncertainty, and the number of selected
Friedel quotients.  The archive CIF records the result as

```text
_refine_ls_abs_structure_details
;
Flack x determined using N quotients [(I+)-(I-)]/[(I+)+(I-)]
(Parsons, Flack and Wagner, Acta Cryst. B69 (2013) 249-259).
;
_refine_ls_abs_structure_Flack      x(su)
```

Here `N` is the number of pairs remaining after the published intensity and
outlier selections, and `x(su)` is written with its calculated standard
uncertainty.  If the option is off or no valid estimate exists, both CIF items
are written as unavailable (`.`); the program does not invent a value.

These data names follow the IUCr CIF Core definitions of
[`_refine_ls_abs_structure_Flack`](https://www.iucr.org/__data/iucr/cifdic_html/3/CORE_DIC/Irefine_ls.abs_structure_Flack.html)
and
[`_refine_ls_abs_structure_details`](https://www.iucr.org/__data/iucr/cifdic_html/3/CORE_DIC/Irefine_ls.abs_structure_details.html).
The method text and equations follow [Parsons, Flack and Wagner
(2013)](https://doi.org/10.1107/S2052519213010014).  This is a post-refinement
estimate: it does not state that an inversion-twin fraction was present in the
coordinate/ADP least-squares model.  See {doc}`principles` and
{doc}`limitations` before interpreting the number.

## Reading the final refinement listing

At the end of a HAR, read `JOBNAME.lst` in this order:

1. **Final refinement statistics** gives the last structural fit, including
   the target-specific R factors, reflection and parameter counts and GoF
   where reported. A starting IAM is labelled separately. When Tonto
   reports **Worst reflections**, the listing keeps the subset statistics
   and individual indexed reflections, including the signed standardised
   differences, once. Do not quote the subset R factors as the fit results.
   Tonto selects both tails of `F_z = (F_corr - F_pred) / F_sigma`.
   Positive values mean the corrected observed amplitude exceeds the
   prediction; negative values mean it falls below it. These are amplitude
   differences even for an intensity refinement. The listing preserves
   Tonto's order and signs, not a new ranking by absolute difference.
   By default Tonto lists 40 reflections for more than 1,000 observations,
   20 for 101–1,000, 10 for 51–100 and none for 50 or fewer.
2. **Final Geometry** gives the final asymmetric-unit coordinates and ADPs
   and the available bond, angle and torsion tables. A joint ADP fit that
   reports only through its archive CIF identifies that source and uses
   fractional coordinates. Consult the full fit output for diagnostics.
3. **Residual density data** gives the final grid and the unit-cell
   maximum, minimum and r.m.s. in e/Å³. An optional nominal SHELXL comparison
   is listed separately. A fit without a map does not acquire residuals
   from an earlier run.

For example, a CRYSTAL23 job can have its last fit in Tonto cycle 11 and
the map calculation in Tonto cycle 12. Cycle 12 is **not another fit**.
The listing uses the cycle 11 fit statistics and geometry and the cycle 12
map. For a saved-factor replay the listing belongs to the new replay
directory and describes one fit, not a converged multi-cycle HAR.

## Residual-density outputs

The final residual calculation rebuilds the current reflection population and
uses the final aspherical model. This matters when the input is unmerged:
weak-observation filtering, symmetry merging, and model-dependent systematic
absence pruning must be applied to the immutable original observations again,
not to a previously merged subset.

After the standard final map succeeds, lamaGOET writes its maximum, minimum
and r.m.s. in e/Å³ to `_refine_diff_density_max`, `_refine_diff_density_min`
and `_refine_diff_density_rms`. It uses the **Unit cell residual density**
section of that job's Tonto output. This replaces placeholders left when
Tonto wrote the CIF before evaluating the grid. The update applies to the
archive CIF and the fractional and Cartesian refinement CIFs before they
are copied to the final results folder. It also applies to requested maps
in joint ADP cycles and saved-factor replay. Geometry-only files and earlier
cycles are not rewritten. The optional nominal FMAP 2 map is a separate
comparison and never supplies these CIF values.

For full joint HAR with non-Gaussian ADPs, keep **both** numbered Tonto
folders. The last fit contains `converged.json`, the restart, model and
uncertainties. The next folder contains `residuals.json`, linking back to
that fit, and the FCF and cell cube(s) from a fresh SCF at the fitted
geometry. It also contains a copy of the fitted archive CIF with the
standard map statistics. No parameters are refitted. A fit receipt alone
does not establish successful completion of the final SCF or map.

For ordinary native molecular Tonto HAR the optional comparison is requested
in the same Tonto process as the standard map. An IAM-only run uses its own
reported unit-cell values when present. The CIF update itself is performed
by lamaGOET and requires no further SCF.

`JOBNAME.lst` records the standard residual-density maximum, minimum, and
r.m.s.; `JOBNAME.residual_density,cell.cube` is the spatial field. If
`SHELXL_RESIDUAL_MAP=true`, the listing also contains a labelled **Nominal
SHELXL FMAP 2 coefficient map** block and
`JOBNAME.shelxl_residual_density,cell.cube` is archived alongside the standard
cube. A requested comparison cube that is missing or empty is a hard runner
error, preventing a stale result from being reported as current. Both outputs
use the same final reflection population and grid. The comparison coefficient
is the nominal `FMAP 2` expression documented in the [official SHELXL
instruction reference](https://shelx.uni-goettingen.de/shelxl_html.php), not
an emulation of undocumented executable behavior.

At the start of every job, the runner removes the same-name working comparison
cube and any same-name cycle or CP2K archive copies. This happens even when the
option is off and before program dispatch, so a disabled or failed rerun cannot
leave an older cube that appears current.

A chemically recognizable residual feature is evidence that the fitted model
does not explain that feature; it is not by itself proof of the cause. Check
Fourier truncation, data resolution, absorption/extinction, phase quality,
basis/grid convergence, and model constraints before assigning it chemically.
Extrema from differently sampled grids are not directly comparable.

## Hirshfeld-atom cubes

With **Output Hirshfeld atoms after partition** enabled, Tonto writes one
unit-cell Gaussian cube per independent atom after a live partition. A value
in **Atom label** restricts output to that label. The cubes contain the density
assigned to the named atom while retaining the unit-cell context and atom
list; they are diagnostics of the partition, not isolated normalized atomic
wavefunctions.

The runner archives files matching `JOBNAME.Hirshfeld_atom_*,cell.cube` with
the cycle that created them. Absence of a requested cube is reported as a
warning because it usually means the chosen Tonto executable predates the
feature or the requested label did not match the current structure.

## Anharmonic atomic probability-density cubes

With **Export anharmonic atomic probability-density cubes** enabled, Tonto
writes files matching
`JOBNAME.anharmonic_pdf_*,gaussian.cube` after the final-model calculation.
The runner deletes same-name working and cycle-archive cubes before that
calculation, then archives only files produced by the current run. A requested
export that produces no cube is a hard error, preventing an older result from
being reported as current.

Each cube header identifies the atom and included second-, third-, and/or
fourth-order contributions. Values follow the Gaussian-cube atomic-unit
convention (bohr$^{-3}$). Standard output reports the signed positive and
negative integrals, and records the equal-magnitude positive/negative contour
suggestion in bohr$^{-3}$ and Å$^{-3}$. Adjacent unit-cell/image atoms may be
included in the cube atom list to preserve bonding context; they do not add
probability density to the selected atom's field. See {doc}`principles` for
the equations and {doc}`validation` for the XD/XDPDF numerical check.

## Molecular orbital exports

For a finite canonical molecular-orbital calculation, the final residual step
can write:

| File | Content and boundary |
|---|---|
| `JOBNAME.47` | NBO archive, including the basis, density, overlap, and Fock information required by the implemented analysis path |
| `JOBNAME.wfn` | AIM2000-style finite molecular wavefunction |
| `JOBNAME.wfx` | Extended finite wavefunction including the available orbital space |

These formats describe finite orbitals. They cannot exactly encode an
infinite periodic Bloch wavefunction.

## Periodic wavefunction export

For Crystal23 and CP2K, **Write final periodic wavefunction as TREXIO** writes
`JOBNAME.periodic.trexio`, its metadata sidecar when present, and
`JOBNAME.periodic-wavefunction-export.log`. TREXIO is the exact-output route
for the cell, k-point weights, complex Bloch coefficients, density, overlap,
and Fock/KS information supported by the selected native interface. The
container is defined by the [TREXIO
specification](https://trex-coe.github.io/trexio/) and [Posenitskiy *et al.*
(2023)](https://doi.org/10.1063/5.0148161).

The optional finite-cluster `.47`/WFN/WFX route is a *new finite all-electron
calculation* performed on a cluster cut from the converged periodic structure.
It is useful for molecular analysis but is not the periodic wavefunction. The
listing states this distinction explicitly and the periodic TREXIO file must
be retained as the reference result.

## Live GUI structure

The viewer follows only the CIF selected by the user and its descendants. It
does not load an arbitrary CIF merely because one exists in the working
directory. During a refinement it watches the published live CIF. The final
theoretical residual calculation may produce a geometry-only CIF without
ADPs; in that case the viewer combines the final positions with the ADPs from
the last successful refinement cycle so the final ellipsoid display is not
erased.

## Minimum archive for reproducibility

Retain at least:

1. the original CIF and unmerged or merged reflection file;
2. `job_options.txt` and the generated Tonto/external-program inputs;
3. `JOBNAME.lst`, archive CIF, archive FCF/FCO, and residual cube;
4. all cycle directories needed to reconstruct convergence;
5. native GRED/KRED or CP2K matrix/orbital exports for periodic work;
6. program versions, executable hashes where practical, basis source, grid,
   k mesh, and the lamaGOET/Tonto revisions.

Never replace the original observations with a merged file generated midway
through a refinement. The immutable unmerged set is required for a defensible
repeat of the reflection lifecycle.
