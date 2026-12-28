# Shared-U two-Gaussian displacement mixture

:::{admonition} Model A — experimental opt-in
:class: warning
This is a new positive displacement model, not chemical disorder support or
a replacement for ordinary ADPs. Its component mathematics has numerical
validation. Native command, joint covariance, exact restart, model-aware
CIF/FCF and GUI routing have synthetic end-to-end validation. Select
**Shared-U two-Gaussian mixture (experimental)** with a capability-enabled
Tonto executable; ordinary builds need not include the command. This does
not establish reliable global parameter uncertainties on measured data.
The read-only cloud viewer is available independently.
The shared-phase Lissajous route and Multi-harmonic angular ADP are unchanged.
:::

## Centred probability and characteristic function

The refined atom position remains the mean. For a positive-definite local
Gaussian covariance $U$ and separation vector $d$, define

$$
P(u)=w\,\mathcal N(u;(1-w)d,U)
 +(1-w)\,\mathcal N(u;-wd,U),\qquad
w=\frac1{1+e^{-s}}.
$$

Both component probabilities are positive and sum to one; their weighted
means cancel. This is a mixture of **alternative positions**, not the sum of
two simultaneous Gaussian displacements. The latter would remain Gaussian.
The mixture weight is an atom-specific displacement probability, not a
chemical site occupancy or a probability for a complete disorder component.

In orthonormal Cartesian coordinates, Tonto uses bohr internally and
$q=2\pi D_{\rm cell}^{-T}h$, so the displacement factor is

$$
\Phi(q)=e^{-q^TUq/2}
 \left[w e^{i(1-w)t}+(1-w)e^{-iwt}\right],\qquad t=q^Td.
$$

The model has four shape parameters, $(d_x,d_y,d_z,s)$, plus six local-U
parameters at a general position: ten displacement parameters in total.
It does not require a bond direction. The default numerical starting value
is $w=0.3$, $|d|=0.1$ Å along the largest principal axis of starting U, with
alternative directions and starts tested. This is an initialization, not a
restraint or a universal optimum. Separate component covariances $U_1,U_2$
would define a distinct 16-parameter extension; that extension is not enabled.

## Moments and site symmetry

Put $b=w(1-w)$. Before site averaging,

$$
U_{\rm total}=U+bdd^T,\qquad
K_3=b(1-2w)d^{\otimes3},\qquad
K_4=b(1-6b)d^{\otimes4}.
$$

Thus a non-equal-weight mixture can represent a uniaxial third cumulant
without ten independent Gram–Charlier third-order coefficients. The
special-site distribution is the complete probability orbit

$$
\Phi_G(q)=\frac1{|G|}\sum_{R\in G}\Phi(R^Tq).
$$

Local U must already be positive definite and site compatible; it is never
clipped. The total covariance and third cumulant are averaged over the orbit.
For the fourth cumulant, first average the fourth moments, then subtract the
three pairwise products of the averaged covariance. Averaging seed fourth
cumulants alone is generally incorrect. Inversion-site averaging removes
all odd moments, so seed skewness cannot survive there.

## Derivatives, canonical labels and uncertainty

Writing $e_1=e^{i(1-w)t}$, $e_2=e^{-iwt}$ and
$B=we_1+(1-w)e_2$, the analytic shape derivatives are

$$
\frac{\partial\Phi}{\partial d_j}
 =e^{-q^TUq/2}\,iq_j b(e_1-e_2),\qquad
\frac{\partial\Phi}{\partial s}
 =e^{-q^TUq/2}\,b(e_1-e_2-itB).
$$

The six U derivatives have coefficients
$(-q_x^2/2,-q_y^2/2,-q_z^2/2,-q_xq_y,-q_xq_z,-q_yq_z)$ multiplying $\Phi$,
in order $U_{11},U_{22},U_{33},U_{12},U_{13},U_{23}$.
Site averaging applies to derivatives as well as factors.

$(w,d)$ and $(1-w,-d)$ are identical distributions. Refinement should stay in
its smooth chart; reporting uses $w\le1/2$. When a report changes labels,
$(d,s)\mapsto(-d,-s)$ and its covariance must transform consistently. At
$w=1/2$, both labels already satisfy the convention; no artificial singularity
or extra directional restriction should be introduced.

At $d=0$ the mixture is exactly Gaussian and the weight column vanishes;
the separation columns also vanish to first order. Equal weights alone are
not a singularity: departure from equal weights can encode skewness. Actual
weighted sensitivity singular values determine identifiability and ESDs.
At or near numerical endpoint weights, information can also be weak. No
parameter is silently removed to obtain a full-rank result.

The uncertainty export retains the joint scale, coordinates,
local-U and shape covariance. The propagated total-U covariance is

$$
C_{U_{\rm total}}=J_U C_{\rm joint}J_U^T,
$$

including local-U/shape cross terms, not a sum of separate error estimates.
A total-U CIF is not an exact local-U restart. Failed or rank-deficient fits
must not receive invented ESDs.

## Interpretation and validation limits

Positive probability prevents the negative-density issue of a truncated
Gram–Charlier expansion. It does not by itself prove a good fit, sufficient
resolution, unique parameters, or a physical mechanism. A single-temperature
Bragg experiment cannot generally distinguish a double-well potential,
dynamic hopping and static two-site disorder from this average alone. The
[IUCr ADP nomenclature report](https://www.iucr.org/who-we-are/commissions/commission-on-crystallographic-nomenclature/published-reports/adp)
explicitly includes static displacements within the ADP concept.

The isolated tests compare analytic derivatives with high-precision complex
steps, moments with independent probability averages and small-q differences,
and Fourier factors with million-sample Monte Carlo ensembles. Positive-grid
integrals are checked at two spacings without clipping or renormalization.
Native noiseless recovery, matched full-data refinements and conditional
five-fold prediction have also been tested in isolated development harnesses.
The interface checks do not replace those scientific tests. In the noisy synthetic pilot,
some fits failed to converge and local three-ESD intervals did not reliably
contain the generating shape parameters. A full-rank covariance therefore
must not be presented as a calibrated global confidence region.

Report compatible joint distributions, not just a population estimate.
Population, separation, local covariance and mean coordinates can compensate
for one another. A two-component mixture can even have a **single** density
maximum. Confidence profiles must refit nuisance parameters and scale under
the specified weighting rule; a conditional scan with geometry fixed answers
a narrower question. Resampling linearized residuals is not equivalent to
fully reoptimizing every realization. These limitations are unchanged by
cleaner residual lobes or improved held-out prediction.

(positive-adp-cucl-comparison)=
## Matched CuCl comparison and held-out prediction

The 27 November 2026 comparison uses all 10,593 measured observations and
the same retained, audited Gaussian RB3LYP/def2-TZVP/DKH electronic density,
dispersion, free isotropic-H treatment and signed $F^2$ refinement as the
{ref}`earlier angular/Gram–Charlier example <curved-cucl-example>`.
SHELXL weighting uses $a=0.0494$, $b=0.1307$, without extinction. This is
a comparison conditional on one electronic density, not a newly converged
outer HAR loop or validation of the large native molecular SCF.

The identical five-fold split for every model groups Friedel-related
observations and balances reciprocal resolution. Each reflection is predicted
once while held out. Each training fit retains its own scale: no test-set
scale is fitted. Tonto independently verified all thirty training endpoints'
factors; all thirty passed the full-rank undamped-step and outer-IRLS tests.
Completed full-data fits and earlier folds were reused, not rerun.

```{list-table}
:header-rows: 1
:widths: 34 14 17 17 18

* - Cl displacement model
  - Total / added
  - All-data $R_1$ (%)
  - All-data $wR_2$ (%)
  - Held-out $wR_2$ (%)
* - Harmonic HAR
  - 647 / 0
  - 2.9659
  - 6.4986
  - 7.4950
* - Multi-harmonic angular
  - 654 / 7
  - 2.7870
  - 6.0319
  - 7.0067
* - Gram–Charlier third order
  - 657 / 10
  - 2.7780
  - 6.0119
  - 6.9700
* - Gram–Charlier third + fourth
  - 672 / 25
  - 2.7852
  - 5.9920
  - 6.9547
* - Shared-U mixture
  - 651 / 4
  - 2.7819
  - 6.0348
  - 7.0042
* - Single-axis overtone control
  - 651 / 4
  - 2.7900
  - 6.0579
  - 7.0232
```

Full-data $wR_2$ uses each model's self-consistent SHELXL weights. The pooled
held-out score uses **common weights** from each fold's training-harmonic
prediction. They are different diagnostics, not interchangeable columns.
GC3+4 has the lowest pooled held-out score and wins three folds; GC3 wins
the other two. The small lead does not establish superiority on another
dataset or a microscopic mechanism.

The single-axis overtone is a **separate reduced control**, with two amplitudes
and two direction coordinates. It is not unrestricted three-direction
Model B. Both full-data starts of unrestricted Model B failed convergence;
they receive neither ESDs nor a score in this table. A successful reduced
control does not retroactively validate those failed fits.

```{figure} _static/positive-adp-cl-matched-slices.png
:width: 100%
:alt: Matched Cl1 residual slices for harmonic HAR, a converged shared-U mixture, and the separately identified converged single-axis overtone control. The full reflection list, orientation and colour scale are unchanged.

Archived full-data Cl1 residual slices, reused without recalculation.
The full 10,593-reflection list, fixed view and ±1 e/Å³ colour scale match
the angular/Gram–Charlier comparison. These are residual electron-density
maps, not atomic displacement probability densities.
```

The following extrema are on the **identical central slice**, not the full
three-dimensional neighbourhood extrema in the earlier chapter.

```{list-table}
:header-rows: 1
:widths: 45 32 23

* - Model
  - Slice min / max (e/Å$^3$)
  - Negative probability mass (%)
* - Harmonic HAR
  - −0.8871 / +1.0284
  - 0
* - Multi-harmonic angular
  - −0.1889 / +0.2149
  - 0
* - Gram–Charlier third order
  - −0.1870 / +0.2143
  - 0.2196
* - Gram–Charlier third + fourth
  - −0.1901 / +0.2114
  - 0.8562
* - Shared-U mixture
  - −0.1788 / +0.2221
  - 0
* - Single-axis overtone control
  - −0.1837 / +0.3589
  - 0
```

Positive models avoid negative displacement probability by construction;
they do not guarantee zero residual density. The GC negative masses refer
to the full-data fitted distributions, not every cross-validation fold.
The largest absolute local parameter correlation is about 0.886 for the
mixture, 0.9973 for the angular model and 0.99998 for the single-axis
overtone. These include ordinary structural parameters. They are local
frozen-weight diagnostics, not globally calibrated uncertainties.
An apparently good overtone residual map does not make its two amplitudes
independently precise.

### Resolution sensitivity, not a universal cutoff

A separate nested-cutoff test retained 8,731, 6,129 and 4,446 observations
at $d_{\min}=0.80$, $0.90$ and $1.00$ Å, respectively, compared with all
10,593 observations to 0.75006 Å. It reused the same electronic density and
refinement conventions, starting each fit at its full-data endpoint.
The mixture converged at all three cutoffs: canonical weights were 0.189,
0.217 and 0.194, with separations 0.395, 0.389 and 0.392 Å. The full-data
values were 0.192 and 0.392 Å. This is a warm-start sensitivity check, not
proof of global uniqueness or a calibrated confidence interval.

Unrestricted Model B did not converge at any of these cutoffs: the 0.80 Å
case reached its time bound; the 0.90 and 1.00 Å cases had rank-deficient
designs. No ESDs were assigned. Reduced resolution did not repair its
identifiability problem. These outcomes do not define a transferable
minimum-resolution equation. Retain the full-data result as the final
reference; a lower residual from fewer observations is not a reason to
discard measured reflections.

## Using lamaGOET and the native command

1. Choose **Shared-U two-Gaussian mixture (experimental)** in the opt-in
   displacement-model box and enter the independent asymmetric atom labels
   in the **Targets** table, one per row. No bond, pivot or reference direction
   is required. Use **Add target** and **Remove selected targets**; there is no
   second positive-model label field. Saved angular-model rows remain separate.
   Normal HAR requires a build advertising `ha_adp_v2`; standalone joint
   IAM uses `positive_adp_joint_targets_v1`. Missing capability stops the
   job before the first fit.
2. Keep the defaults or expand **Edit starting values** to change population,
   separation length, or the explicit Cartesian separation vector. Automatic
   direction uses the largest principal axis of local U only as a start.
   Refinement does not constrain the separation to that initial direction.
   Starts apply to every table row, but each atom has its own shape parameters.
   All targets share the structural fit and intensity scale; the exported joint
   covariance retains cross-target, structural and scale correlations. A common
   fit does not by itself establish correlated physical motion between atoms.
3. Use an **ordinary harmonic CIF** with anisotropic ADPs for the targets.
   The starting ADP is an initial guess for local Gaussian U, not a separate
   measurement of it. No extra local-U file or confirmation is needed.
   Select F with sigma weights or F² with sigma or SHELXL weights. Either
   target allows Zachariasen extinction. Set finite time and
   iteration limits and a new output directory. Failed fits have no ESDs.
4. Choose [normal HAR or saved-factor replay](har.md#refining-a-displacement-distribution-in-har).
   The ordinary solver refines local U, separation and population together
   with the other free parameters. To run the standalone IAM control,
   choose **Only perform Tonto IAM** instead.

For standalone IAM the runner verifies `--positive-adp` before creating
the result directory. Missing capability is an error, never a fallback to
ordinary ADPs. Jobs retain the chosen reflection, merging, dispersion and H
settings. Standalone fits use one thread and a 10 GiB address-space limit.
Standalone fits default to `1.tonto_cycle.JOBNAME`. Choose a different
standalone folder or job name to keep multiple trials. The native solver
is independent of the ordinary solver widget.

(positive-amplitudes)=
### Refinement against F or F² with extinction

For all four model families, choose **F** and **sigma**, or **F²** and
**sigma** or **SHELXL**, in the normal refinement settings. For an extinction
correction, enable **Extinction** and choose **Zachariasen**. This adds
**one** coefficient for the whole dataset, not one per atom. Check `tonto --help`
for `adp_observations_v1` before using F with angular or shared-phase
Lissajous targets, or F² with extinction. For a mixture or overtone use
`target_labels` even for a single atom.

Let $r_h=|F_{c,h}|$ include the selected electronic scattering, dispersion
and all atomic displacement factors. With wavelength in Å, extinction
coefficient $e$ and fixed weights $w_h=1/\sigma(F_{o,h})^2$, Tonto uses

$
a_h = \frac{0.001\lambda^3}{\max(\sin(2\theta_h),10^{-6})},\qquad
B_h = r_h(1+e a_h r_h^2)^{-1/4}.
$

At every trial, including trials that change the atomic shape, Tonto solves
for the amplitude scale $s$ and minimizes the weighted amplitude residual:

$
s=\frac{\sum_h w_h B_h F_{o,h}}{\sum_h w_h B_h^2},\qquad
S=\sum_h w_h(sB_h-F_{o,h})^2.
$

With extinction off, $e=0$ and $B_h=r_h$. Otherwise the solver refines $e$
jointly with the structural and shape parameters. It differentiates both
the attenuation and the fitted scale. The reported covariance includes the
intensity scale $k=s^2$ and, when enabled, $e$ as its last entry. Each HAR
fit re-estimates both quantities; both enter the between-cycle shift check.

Use `positive.summary` to check `least_squares_target f`, `amplitude_scale`,
`wR_F_all` and, when selected, `extinction_factor`. The weighted residual
on F is not a weighted residual on F². In `positive.factors`, the prediction
is on the measured amplitude scale. The LIST 6 FCF instead retains the raw
calculated amplitude and phase, and divides the observed F and its sigma by
the scale and attenuation. It includes the corrected amplitudes directly as
well as their squares with first-order propagated intensity uncertainties.

For **F²**, write $I_h=F_{o,h}^2$ for the signed measured intensity. Replace
$B_h$ by $B_h^2$ in the linear scale fit:

$
k=\frac{\sum_h w_h B_h^2 I_h}{\sum_h w_h B_h^4},\qquad
S=\sum_h w_h(kB_h^2-I_h)^2.
$

Weights are held fixed during a trial. With SHELXL weights, the next update
uses the current intensity scale and prediction. The FCF divides both the
measured intensity and its uncertainty by $k(1+e a_h r_h^2)^{-1/2}$.
The complex calculated factor includes dispersion when selected; apply
extinction only once, after summing all atomic contributions.

Zero refined extinction or a vanishing overtone fundamental is not an
ordinary interior estimate. For shared-U fits on **F with sigma weights**,
the fourfold-site solver includes the optional λ/2 contribution with or
without extinction. The same contamination fraction applies to all atoms.
Tonto tests whether moving away from the symmetry axis could lower the
residual, even when the first derivatives in those directions are zero.
At a 4/m site with equal populations on the axis, it also checks fourth-order
changes in the loss as the separation and populations vary together.

#### Continuing HAR at a fourfold symmetry boundary

The file names in this subsection apply to the **separate** positive-ADP
driver. For the ordinary lamaGOET workflow, read `ha_adp.summary` and
see [conditional uncertainties in normal HAR](#conditional-uncertainties-in-normal-har).

Check `positive.summary` first. The status `constrained_converged`
means the fit converged for the **current density**, not that HAR is over.
For a shared-U mixture on F with sigma weights, a certified fourfold
boundary can pass to the next SCF, including when both extinction and
λ/2 are refined. Look for `exported_conditional_fourfold_tangent`,
`positive.tangent.json` and `positive.har_geometry`. The runner checks the
site, rank, curvature, atom identities and restart before continuing.
An unverified boundary or an ordinary rank failure is not accepted.

For example, the two transverse separation components on a fourfold axis
can have zero first derivatives. At a 4/m site with equal populations the
population logit also has zero first derivative. An ordinary ESD for any
of these would be misleading. Their shape ESDs are **null**, not zero.
Tonto still tests whether moving away from that solution improves the fit
on every density. No atom or population is fixed for the next refinement.

The uncertainty is conditional on remaining on the same symmetry boundary.
Let $J_T$ be the weighted, unprofiled design restricted to the estimable
directions, including scale and any refined extinction and λ/2 columns.
With $M_T$ mapping those directions to the reported coordinates, Tonto uses

$
 C_T = \mathrm{GoF}^2 M_T (J_T^{\mathsf{T}}J_T)^{-1} M_T^{\mathsf{T}}.
$

The implementation uses a full-rank SVD, not normal-matrix inversion.
The GoF retains the original nominal parameter count. Zero rows in the
padded matrix for excluded directions are placeholders. Total-U propagation
includes the local-U/shape cross terms. These uncertainties describe local
precision **within** the boundary, not confidence limits on leaving it.

For a new launch, choose an unused output directory and the original
harmonic input CIF. During HAR the runner supplies the exact local-U
restart and updated geometry automatically. Never restart from
`positive.cif`: it contains total U, not the local Gaussian U.

There is no automatic switch to another target or to a fit with extinction
disabled. Becker–Coppens extinction, SHELXL weights on F, fixed evaluation
on F and fixed evaluation with extinction are not supported by this solver.

(positive-periodic-har)=
### Joint targets in CRYSTAL23 periodic HAR

Select **CRYSTAL23**, **GRED** and **periodic** stockholder weights.
Choose the shared-U mixture or independent-phase overtone. List each
independent target once, for example Co1 and V1 on separate rows. Use the
exact CIF labels. There is no second electronic-model choice: every fit
uses the current CRYSTAL density. For a spherical control instead, enable
**Only perform Tonto IAM**. Do not combine a preliminary IAM with this HAR.

The joint route requires Tonto capability `ha_adp_v2`,
one Tonto process and an ordinary harmonic starting CIF. From the second fit
onwards, lamaGOET checks the preceding accepted cycle and transfers its
local-U CIF and exact shape restart automatically. The CIF intended for
display reports **total U**, including the separation contribution. It cannot
replace the restart. Keep the original harmonic CIF: if model tags have been
stripped, the six tensor entries alone do not identify where they came from.

For [λ/2 contamination](har.md#half-wavelength-contamination), use the
same measured reflections. Tonto calculates both contributions and
refines a single fraction for all targets.
Use {ref}`F with sigma weights and optional extinction <positive-amplitudes>`
or F² with sigma or SHELXL weights and optional extinction. Use a separate job
folder and match the target, weights and reflection set for comparisons.
After the last joint HAR fit, lamaGOET runs a final SCF at the fitted
geometry and calculates the standard residual map without changing the fit.
The optional nominal FMAP 2 comparison uses that same final wavefunction.
Simultaneous wavefunction export is not supported here.

The SCF supplies static atomic scattering factors. Tonto fits displacement
parameters in least squares, not in the SCF. It retains atom identities,
the original site constraints and a common scale. The next SCF uses the
refined mean positions. The next fit restores **local U** and shape from
the exact restart. The display CIF contains **total U**; using it as the
local tensor would count part of the motion twice.

Open `positive.model.json` in `J.tonto_cycle.JOBNAME` with the cloud
viewer. The same folder contains the fitted archive FCF and CIF, the
individual target files, `ha_adp.covariance` and `ha_adp.restart`.
`accepted.json` identifies both the density cycle and Tonto cycle J.
The archived fractional input is geometry for the next cycle, not the
final reporting CIF. There is no separate ADP refinement after Tonto's
joint structural fit.

An inner fit alone does not establish HAR convergence. The runner requires
at least two fitted densities, unchanged working observations and sigmas,
and both the maximum parameter shift/ESD and the absolute SCF energy change
within the job thresholds. Look for `converged.json` in the final Tonto cycle.
Normal HAR requires full rank in the fitted directions. The separate
boundary solver described above is not invoked automatically. Small
H/He tests with synthetic intensities
exercise the interface; they do not establish identifiability in a measured
metal complex.

#### Conditional uncertainties in normal HAR

In normal `ha_fit`, the selected solver fits the structural and shape
parameters together. At certain **exact** starting values the diffraction
data have no first-order sensitivity to a particular change of shape.
Tonto removes only those directions from the linear solve, then tests
whether leaving that boundary would reduce the loss. It does not round a
small separation to zero or a nearly equal mixture to 50:50.

* On a **4 or 4/m** site with the fourfold axis along Cartesian z, an
  exactly axial separation has two missing transverse derivatives. For
  unequal weights, the profiled loss must curve upward in both directions.
* On **4/m** at equal weights the population derivative also vanishes.
  Off the axis the population curvature must be positive. On the axis
  Tonto tests the fourth-order terms together, including the mixed term.
* At an **inversion centre** (site symmetry −1) and equal weights, Tonto
  removes the population parameter but retains all three components of
  the separation vector. The change in the local tensor required for the
  test must be allowed by the actual structural constraints.

For example, at the inversion centre let $h=w-1/2$. Along
$\mathbf d'=\mathbf d/(1-4h^2)$ and
$U'=U-h^2\mathbf d\mathbf d^{\mathsf T}/(1-4h^2)$ the total second
moment is unchanged. The leading change in the site-averaged factor is
fourth order in $h$. Tonto requires a positive fourth-order loss
coefficient on this path, not just a small first derivative.

At the axial 4/m intersection let $r$ and $\phi$ be the transverse
separation in bohr and its azimuth. The five coefficients in
`boundary_quartics` describe the leading change of half the frozen-weight
sum of squared residuals:

$$
[c + u\cos(4\phi) + v\sin(4\phi)]r^4 + a h^4 + b h^2r^2 .
$$

With $C=c-\sqrt{u^2+v^2}$, all three of $C$, $a$ and $b+2\sqrt{Ca}$
must clear the positive numerical guard. Testing each direction alone
would miss a possible decrease along a combination of directions.

**Reading a result.** Look for `status constrained_converged` and
`uncertainty tangent_only` in `ha_adp.summary`. This certifies a fit at the
current density, not the end of HAR. The one-based `excluded_shape_indices` refer to the
shape block. Their zero covariance rows and columns are placeholders,
**not zero uncertainties**. The remaining covariance includes correlations
with the structural parameters, scale and any refined extinction and λ/2.
The runner compares shifts only on a matching boundary with the same
structural constraints. A change of excluded directions requires another
cycle. A failed curvature check, loss of rank in the fitted directions
or an unsupported singularity does not yield an accepted fit.
These checks are local; they neither find a global optimum nor give a
confidence interval for leaving the boundary.

(positive-site-start)=
#### Starting on a special position

Under **Edit starting values**, **Avoid symmetry-aligned automatic starts at
special sites** is on for new periodic jobs. Earlier saved active jobs keep
their previous setting. At a fourfold site, for example, a separation
exactly along the axis can give zero first derivatives for both transverse
components. When a non-identity operation leaves the principal-axis start
unchanged, Tonto tries an oblique direction of the same length. An explicit
mixture vector always takes precedence. For the independent overtone model,
the option replaces a zero starting rotation on sites with operations other
than identity and inversion by the rotation vector (0.37, −0.51, 0.23) rad.
To request an exactly aligned start, turn the option off.

These are numerical starts, not restraints. Each target still uses the full
site symmetry. An inversion centre forces all odd displacement moments to
zero even with an oblique seed. A nonzero starting derivative does not
guarantee that the data determine a parameter. Inspect the fit status and
covariance, and compare independent starts before interpreting a shape.
Normal `ha_fit` uses `site_start=.true.` in the `ha_adp` namelist.
The separate native model command's `site_aware_start=.true.` requires
`positive_adp_site_start_v1` and the `target_labels` list. It is for a new
fit only, never for exact restart or fixed evaluation.

### Native positive-ADP command

For native use, supply normal CIF/reflection setup in `stdin` and run
`tonto --positive-adp model.nml`. A minimal mixture namelist is:

```fortran
&positive_adp
 model_kind='mixture', target_label='Cl1',
 initial_covariance_is_local=.true., electronic_source='iam',
 max_cycles=100, time_limit_seconds=3600
/
```

For a joint fit, replace `target_label='Cl1'` with, for example,
`target_labels='Co1','V1'`. Do not specify both forms. The joint
`positive.model.json` is a manifest: the cloud viewer lets you select each
target, while retaining the same refined structural context. For normal
HAR, lamaGOET instead generates `cycle.nml` for `--ha-adp` and selects
the current density. There is no additional harmonic fit.

For **standalone** fits, `positive.summary` is authoritative. A missing summary means the output is
incomplete, even if other files exist. `positive.model.json` supplies the cloud;
`.factors` and `.fcf` contain model-aware factors/phases; `.cif` contains total
second moments, not local U. Only certified full-rank fits write
`.uncertainty.json`, including structure/shape/scale cross covariance and
total-U propagation. Its ESDs are **local frozen-weight approximations**, not
calibrated global shape confidence intervals.

For an exact native restart, retain the original input identity/cell/constraints
and set `restart_file='input.restart'` to a copy of `positive.restart` in a
new directory. Do not feed the total-U CIF back as local U. New fits profile
their own scale; fixed prediction uses `evaluation_only=.true.` plus an explicit
`evaluation_scale` from training, with no held-out scale refit. A stored
convergence label never certifies a new fit.

### Read-only displacement-cloud viewer

Choose **Model only — no local Gaussian** to see the symmetry-related
component centres alone. The viewer combines coincident centres and shows
their weights by marker area. **Local Gaussian ellipsoid only** shows the
shared Gaussian centred at the mean. Neither view alone is the full PDF.

Use **Open displacement cloud…** to select the **archive CIF** from a
joint U-mix fit or its final residual cycle. Select the atom if several
targets are present. A version-1 Tonto U-mix CIF includes the
[parameter and standard-uncertainty table](outputs.md#reading-the-fitted-shape-parameters-and-standard-uncertainties)
and `_tonto_umix_matrix_*` rows. The population is reported alongside
the logit, with $u(w)=w(1-w)u(s)$ when an ordinary logit SU exists.
The other component has population $1-w$ and the same SU.

To reconstruct the distribution, $D$ maps fractional to Cartesian
coordinates in Å, $S$ carries asymmetric-unit vectors into the fitted
frame, and each $R$ rotates a displacement at the fitted site. In the
asymmetric unit, use $S^T U_{\mathrm{local}} S$ and the offsets
$(1-w)S^T R d$ and $-w S^T R d$, with weights $w/|G|$ and $(1-w)/|G|$ for
each site operation. Do not add the standard total U a second time.
The table reconstructs the cloud, not the full refinement covariance or
the wavefunction. Keep the numbered folder for an exact HAR restart.

An older CIF without the extension cannot determine the distribution.
Open its `positive.model.json` instead. The viewer checks the
canonical component weights, target identity, site orbit, local covariance
and total second moment. It plots the weighted positive Gaussian mixture,
not an unweighted pair of point clouds. The equivalent ellipsoid represents
only its second moment. Probability mass and grid convergence must pass
before a probability surface is displayed.

Opening this artifact does not activate a refinement and does not convert
an ordinary CIF into a fitted mixture. Use the artifact's authoritative
status to distinguish a certified result from a diagnostic distribution.
