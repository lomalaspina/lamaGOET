# Maps and plots

For the separate, validated **Open displacement cloud…** viewer and its
non-Gaussian probability surfaces, see {doc}`curved-adp`. It reads a native
`curved.model.json` artifact; it neither uses the legacy plot panel below nor
changes the refinement model selected in lamaGOET.

:::{admonition} Current status
:class: warning
The plot panel is preserved in the interface, but the end-to-end plot workflow
is not covered by the current automated or retained scientific regression
suite and has reported failures on the present development line. Treat it as
an unvalidated legacy interface. Inspect the generated Tonto `stdin` and
`stdout`; do not assume that selecting a box produced the requested map.
:::

## Available quantities

**Run Tonto plot calculation** activates the plot path. The selectable fields
are:

- deformation density;
- DFT exchange-correlation potential;
- electron density;
- Laplacian;
- negative Laplacian; and
- promolecule density.

The quantity must exist for the current wavefunction/density model. For
example, a DFT XC potential is not defined by an HF wavefunction in the same
sense as by the selected DFT implementation.

## Grid definition

The plot plane/volume is defined by a centre, axes, widths, and sampling:

| Control | Meaning |
|---|---|
| Plot dimensions are in Å | interpret widths/separation in Å rather than the Tonto default unit |
| Use explicit grid separation | specify point spacing directly |
| Grid separation | distance between adjacent samples when explicit separation is enabled |
| Use all grid points | request the full generated grid rather than the legacy reduction |
| Grid points X/Y/Z | explicit counts along each dimension |
| Use an atom as plot centre | centre the grid at a one-based atom index |
| Centre atom | one-based atom index in Tonto's generated structure |
| X-axis atom pair | ordered atom indices defining the first direction |
| Y-axis atom pair | ordered atom indices defining the second direction |
| Plot widths X/Y/Z | physical extents of the requested region |

The X and Y directions must be non-collinear. Atom indices refer to the Tonto
structure after completion/growth, not necessarily the row order in the
original CIF. Confirm them in `stdout` or the generated XYZ/CIF.

## Sampling and interpretation

A visually smooth map can be numerically unconverged. Test separation/point
count until extrema, integrated density, critical features, and contour shape
are stable. Report the units and sign convention. In particular:

- density and deformation density require a stated electron-density unit;
- the Laplacian sign convention must accompany plots of charge concentration;
- promolecule subtraction must use the same geometry, basis conventions, and
  grid as the total density; and
- exchange-correlation potential values depend directly on the implemented
  functional and numerical grid.

## Residual-density and Hirshfeld-atom cubes

The residual cube viewer reports the **minimum and maximum over the entire
loaded grid**, not just the visible surfaces or the current slice.
Changing the isovalue does not change those extrema. Check the indicated
units: if the units are unknown the viewer reports raw grid values.

For Gram–Charlier refinements use a current Tonto build for **both** the
fit and subsequent map generation. It preserves high-precision third- and
fourth-order coefficients and transforms the tensors when growing symmetry
images. Reopening a file in which the coefficients had already been rounded
cannot recover their original precision. For an older job compare the map
against the corresponding fitted FCF or regenerate it using the original
full-precision coefficients.

The standard final residual cube, optional nominal FMAP 2 coefficient
comparison, and optional Hirshfeld-atom cubes are separate from the legacy
plot types and have stronger regression coverage. Use a cube viewer and verify
units:

- constrained Hirshfeld-atom cubes are written in electrons/bohr³;
- for the Tonto unit-cell maps labelled `residual_density` or
  `shelxl_residual_density`, choose **e / Å³** for the scalar values.
  The atom and grid coordinates are in bohr, but Tonto converts these
  densities to electrons/Å³ before writing them. Applying the conversion
  twice makes the extrema about 6.75 times too large. This convention
  should not be inferred for a cube from another program.

The standard file is `JOBNAME.residual_density,cell.cube`. Enabling
**Also calculate the nominal SHELXL FMAP 2 coefficient comparison**
additionally writes `JOBNAME.shelxl_residual_density,cell.cube`; it never
replaces or reroutes the standard path. The independent path evaluates the
nominal displayed FMAP 2 difference-density equation

$$
\Delta\rho(\mathbf r)=\frac{1}{V}\sum_{\mathbf h}
  (F_o-F_c)\exp(i\phi_c)
  \exp(-2\pi i\,\mathbf h\!\cdot\!\mathbf r).
$$

Here the observed amplitude is placed on the absolute scale, $F_c$ and
$\phi_c$ are the magnitude and phase of the calculated structure factor, and
$V$ is the unit-cell volume. The implementation does not use least-squares
`WGHT` values as Fourier coefficients. SHELXL documentation states that poorly
measured observations are downweighted, but does not publish that exact
algorithm; lamaGOET/Tonto deliberately does not infer an undocumented
sigma-dependent factor. Consequently, this is a transparent comparison of the
nominal published coefficient, not a complete SHELXL residual-map
implementation, not a claim of byte-for-byte identity with the SHELXL
executable, and not an Olex2/CCTBX map. The coefficient and `FMAP 2` meaning
are documented in the [official SHELXL instruction
reference](https://shelx.uni-goettingen.de/shelxl_html.php); the least-squares
`WGHT` law is discussed separately in {doc}`options-reference`.

Both Tonto cubes use the identical current merged reflections and sampling
grid. Residual extrema can change substantially with grid spacing, so compare
maps only on matched grids and report the actual separations printed in
`stdout`. A smaller separation samples sharper peaks and holes more fully but
costs more memory and time.

The per-atom cube represents the density assigned by the live stockholder
partition after that partition step. Select an exact CIF atom label to limit
output, or leave it blank for all independent atoms. The cube is a diagnostic,
not proof that the partition is unique or that a subsequent refinement is
physically valid.

### Anharmonic atomic probability-density cubes

The final-model anharmonic PDF cubes are also separate from the unvalidated
legacy plot path. Atom labels are selected by checkbox from the loaded CIF;
automatic mode writes all atoms carrying a coefficient for a requested order.
The second-, third-, and fourth-order terms can be exported separately or in
combination. Grid values are signed probability density in bohr$^{-3}$, while
the standard output also reports integrated positive/negative probabilities
and the suggested symmetric contour pair in both bohr$^{-3}$ and Å$^{-3}$.

The contour percentage is a harmonic-reference isoprobability level. It does
not clip or renormalize negative parts of a truncated Gram--Charlier field. See
{doc}`principles` for the equations, {doc}`outputs` for file naming, and
{doc}`validation` for the retained XD/XDPDF O(1) comparison.

## Recovery procedure

Until the legacy plot path is revalidated:

1. save `job_options.txt`;
2. inspect the generated plot block in Tonto `stdin`;
3. run the smallest grid and confirm the expected output file exists;
4. inspect `stdout` for the plot keyword and a completed grid calculation;
5. increase the grid systematically; and
6. retain a known numerical checksum or extrema/integral baseline before using
   the plot in a publication.
