# Multi-harmonic angular ADP

:::{admonition} Experimental, explicitly selected model
:class: important
This chapter documents the native Tonto **planar**, **two-direction surface**
and compact **two harmonic angular directions** displacement models, plus the
**target-only, free-orientation/free-curvature** extension. The compact
option and joint-target interfaces were added on 23 November 2026. The original
models were checked against the implementation on 19 November 2026; displayed terminology
updated on 21 November 2026.
They do not replace conventional harmonic ADPs by default. Both the native
command and lamaGOET's **Multi-harmonic angular ADP refinement - opt-in** selector activate
this refinement explicitly. The separate displacement-cloud viewer only
displays saved results. The existing
**Refine anharmonic ADPs** control selects Gram–Charlier coefficients, not this
model.
:::

**Multi-harmonic angular ADP** is the displayed name of this atomic
displacement model. "Multi-harmonic" refers to the angular expansion functions,
not to measured frequencies or identified phonon modes. The probability-cloud
shape is refined within the selected angular geometry, which can be bond-anchored
or target-only; a banana,
mushroom or ellipsoid is not prescribed. This name does not change the
equations, constraints or fitted parameters described below.

For compatibility, the command `--curved-adp`, `CURVED_*` settings,
`curved_adp` namelist, `curved.*` result files and this chapter's existing URL
are retained. Existing inputs and saved model artifacts remain valid.

The additional {doc}`lissajous-adp` option has a separate 2D/3D selector and
phase-averaged sinusoidal model. It does not replace the angular models in this
chapter, and its experimental CuCl fits are not yet converged.

## What is being refined?

The selected atom has a normalized, non-negative distribution of displacements
about its refined mean position. A curved angular distribution supplies the
non-Gaussian part; a positive local Gaussian supplies additional broadening.
Both belong to **one atomic probability distribution**. Other atoms retain
their ordinary displacement treatment. The mean coordinates, allowed local
ADPs, angular parameters and diffraction scale are refined together.

The older models are geometrically referenced to a selected pivot atom and an
explicit pivot image. The `free_surface` model instead refines its orientation
and radial length independently, without any selected bond. They can describe
an arc-like cloud, or bending in two transverse
directions. Its shape is not forced to be a banana, mushroom or ellipsoid.
Site symmetry can generate several related parts of the cloud.

This is an atomic displacement model, not a new electron-density model. It can
be combined with spherical IAM factors or, within the supported restricted
molecular interface, with a single frozen set of Hirshfeld atomic factors.
Changing the displacement distribution does not turn an IAM into a HAR.

It is **not** a phonon calculation, a whole-cell oscillator, a correlated-motion
model for all atoms, or a measurement of vibrational frequencies. No frequency
calculation is required. The pivot defines geometry, but this implementation
does not infer a joint time-dependent trajectory of the target and pivot.
Normal Mode Refinement (NoMoRe) instead uses a calculated lattice-dynamical
model and refines selected mode frequencies or their scale factors; the two
procedures are not equivalent. See [Butkiewicz et al.
(2025)](https://journals.iucr.org/m/issues/2025/01/00/pen5001/).

## Coordinates and the harmonic reference

All vector and tensor equations below use an orthonormal Cartesian frame.
Let $D$ map fractional coordinates to Cartesian coordinates and let
$\mathbf h=(h,k,l)^T$. Define the scattering vector in radians per unit length:

$$
\mathbf q=2\pi D^{-T}\mathbf h.
$$

Use consistent length units throughout. Tonto's native kernels use bohr;
the explicit pivot shift in the user namelist uses Å. Angles are in radians.
Crystallographic CIF $U^{ij}$ values must be transformed into Cartesian
covariances before using these equations; they are not interchangeable in a
non-orthogonal cell.

For displacement $\mathbf u$ about a mean atomic position, a conventional
Gaussian model is

$$
G(\mathbf u;U)=\frac{\exp[-\tfrac12\mathbf u^TU^{-1}\mathbf u]}
 {(2\pi)^{3/2}\sqrt{\det U}},\qquad U\succ0.
$$

Its characteristic function, the displacement factor in the structure factor,
is

$$
\Phi_G(\mathbf q)=\int G(\mathbf u;U)e^{i\mathbf q^T\mathbf u}\,d^3u
 =\exp(-\tfrac12\mathbf q^TU\mathbf q).
$$

Thus an ordinary ellipsoid specifies a second moment. A non-Gaussian
distribution can have the same second moment but a different diffraction
signature at larger scattering vectors. The distinction between a Gaussian
approximation, generalized displacement parameters and their coordinate
conventions follows the [IUCr ADP nomenclature
report](https://www.iucr.org/who-we-are/commissions/commission-on-crystallographic-nomenclature/published-reports/adp).

## Bond frame and angular coordinates

This section defines the **bond-anchored** models. The target-only alternative
uses the Cartesian construction in its separate section below, not a hidden
or automatically invented bond.

Let $\bar{\mathbf r}_t$ and $\bar{\mathbf r}_p$ be the target and pivot mean
positions, and let $\boldsymbol\Delta$ be the explicitly selected Cartesian
pivot-image shift. The code uses

$$
\mathbf b=\bar{\mathbf r}_t-(\bar{\mathbf r}_p+\boldsymbol\Delta),
\qquad \ell=|\mathbf b|,\qquad \mathbf e=\mathbf b/\ell.
$$

There is no automatic nearest-image wrapping. The selected pivot image must
remain the intended one throughout the fit.

For a user-supplied Cartesian reference vector $\mathbf a$, construct

$$
\mathbf v=\frac{\mathbf a-\mathbf e(\mathbf e^T\mathbf a)}
 {|\mathbf a-\mathbf e(\mathbf e^T\mathbf a)|},\qquad
\mathbf w=\mathbf e\mathbin{\times}\mathbf v,
$$

and rotate the transverse frame by the refined angle $\varphi$:

$$
\begin{aligned}
\mathbf t_1&=\cos\varphi\,\mathbf v+\sin\varphi\,\mathbf w,\\
\mathbf t_2&=-\sin\varphi\,\mathbf v+\cos\varphi\,\mathbf w.
\end{aligned}
$$

The reference is a coordinate chart, not a physical preferred vibration
direction. A nearly bond-parallel reference is singular and is rejected.
Derivatives include changes of this frame as either mean endpoint moves.

## Phase distribution and its Chebyshev interpretation

For the first transverse direction, the angular coordinate is

$$
\alpha(\theta)=A_1\cos\theta+B_1\cos2\theta+C_1\cos3\theta,
\qquad \theta\sim\operatorname{Uniform}[0,2\pi).
$$

The surface model adds an independent phase and transverse coordinate:

$$
\beta(\psi)=A_2\cos\psi+B_2\cos2\psi+C_2\cos3\psi,
\qquad \psi\sim\operatorname{Uniform}[0,2\pi).
$$

There are seven angular variables: the six coefficients and $\varphi$.
The planar model uses the first triple and $\varphi$, with $\beta=0$.
These coefficients are signed angles, **not** ADPs in Å$^2$, frequencies,
mode populations, or Gram–Charlier cumulants.

The identity $T_n(\cos\theta)=\cos n\theta$ permits the equivalent notation

$$
\alpha=A_1T_1(x)+B_1T_2(x)+C_1T_3(x),\qquad x=\cos\theta.
$$

Uniform phase implies the arcsine measure
$p(x)=1/[\pi\sqrt{1-x^2}]$ on $(-1,1)$, **not uniform sampling of $x$**.
The present code uses this cosine/first-kind representation. It does not use
second-kind Chebyshev or Legendre polynomials. Orthogonality of an angular
basis does not make the parameters uncorrelated after the nonlinear geometry,
site-symmetry average and diffraction fit.

The harmonic indices 1, 2 and 3 describe a chosen phase parameterization.
They do not establish a measured 1:2:3 frequency ratio. In particular, adding
$T_3$ is not equivalent to adding third-order Gram–Charlier terms. Finite-angle
geometry produces displacement moments of several orders even from a simple
angular function.

## Mean-preserving angular geometry

### Compact alternative: nine displacement parameters

The compact `harmonic_surface` option restricts the two angular coordinates to

$$
\alpha(\theta)=A_1\cos\theta,\qquad
\beta(\psi)=A_2\cos\psi.
$$

The independent phases, mean-preserving nonlinear geometry below and
site-symmetry averaging are unchanged. There are just **three angular
parameters**, $A_1,A_2,\varphi$. Together with the six local Gaussian $U_{ij}$
components this gives **nine displacement parameters for an anisotropic atom
at a general position**, excluding its mean coordinates and the common scale.
Special-position constraints still apply. T2/T3 are absent from the parameter
vector, not frozen parameters counted as refined.

This option is not the sum of two independent Cartesian Gaussian
displacements: their covariances add and the resulting displacement remains
Gaussian. A weighted mixture of alternative distributions is a different
model. The compact angular option retains a bond-defined geometry and does
not become a general pivot-free ADP or a shared molecular-motion model.
Suppressing higher angular harmonics reduces flexibility; synthetic recovery
does not establish that this compact alternative removes the experimental Cl
residual pattern. The matched experimental comparisons later in this chapter
refer to the **seven-angular-parameter surface model**, not this new compact
candidate.

Both amplitudes need nonzero starting values. Near the ordinary harmonic
limit, local Gaussian broadening and angular broadening can be difficult to
separate; the same rank, physical-tensor and full-covariance checks are required.
Fewer parameters do not guarantee adequate information at a chosen resolution.

### Two-direction surface

Write $\rho=(\alpha^2+\beta^2)^{1/2}$ and
$\operatorname{sinc}\rho=\sin\rho/\rho$, with value 1 at zero. The unit direction is

$$
\mathbf n(\theta,\psi)=\cos\rho\,\mathbf e+
 \operatorname{sinc}\rho\,(\alpha\mathbf t_1+\beta\mathbf t_2).
$$

The phase average is denoted by angle brackets; for this surface it is the
normalized double integral over $\theta,\psi$. Define

$$
\mathbf m=\langle\mathbf n\rangle,\qquad
\mu=|\mathbf m|,\qquad \mathbf k=\mathbf m/\mu.
$$

The implementation uses the minimal proper rotation $Q$ taking $\mathbf k$
to $\mathbf e$. With $\mathbf d=\mathbf k\times\mathbf e$ and
$[\mathbf d]_\times\mathbf x=\mathbf d\times\mathbf x$,

$$
Q=I+[\mathbf d]_\times+
 \frac{[\mathbf d]_\times^2}{1+\mathbf k^T\mathbf e}.
$$

The centered displacement and bending radius are

$$
R=\ell/\mu,\qquad
\mathbf u_b(\theta,\psi)=R\,Q[\mathbf n(\theta,\psi)-\mathbf m].
$$

Consequently $\langle\mathbf u_b\rangle=0$ and

$$
\bar{\mathbf r}_t+\mathbf u_b
 =\bar{\mathbf r}_p+\boldsymbol\Delta+RQ\mathbf n.
$$

The bending component therefore lies on a sphere about the selected mean
pivot image while preserving the refined target mean position. Its radius
$R$ need not equal the mean bond length $\ell$: averaging a curved trajectory
shortens the vector between mean positions. This is why simply drawing an arc
of radius $\ell$ would not implement the same model.

### Planar limit

For $\beta=0$, let $c=\langle\cos\alpha\rangle$,
$s=\langle\sin\alpha\rangle$ and $\mu=(c^2+s^2)^{1/2}$. The implemented planar
expression is

$$
\mathbf u_b=\frac{\ell}{\mu}\left[
 \left(\frac{c\cos\alpha+s\sin\alpha}{\mu}-\mu\right)\mathbf e
 +\frac{c\sin\alpha-s\cos\alpha}{\mu}\mathbf t_1\right].
$$

It agrees with the surface construction in the zero-second-direction limit.
That limit is useful for evaluating factors, but a seven-variable refinement
started with an exactly zero second triple has unidentifiable columns.

### Domain and numerical integration

The surface guard requires

$$
\sqrt{(|A_1|+|B_1|+|C_1|)^2+(|A_2|+|B_2|+|C_2|)^2}<1.2\ \mathrm{rad}.
$$

For the planar model the corresponding sum is below 1.2 rad. This retains a
single-hemisphere domain for centering; it is not a physical amplitude limit
inferred from the experiment. The bond and reference must be nonzero, and the
reference's transverse projection must be at least 10% of its norm.

Uniform phase quadrature uses 128/256 points for the planar model and
$32^2/64^2$ points for the surface, with a possible $64^2/128^2$ retry.
Both values and derivatives must agree at the prescribed tolerances. Geometry
derivatives use complex-step differentiation; the structure-factor chain rule
also includes endpoint motion. Failed quadrature or invalid geometry is
rejected, not accepted after reducing numerical accuracy.

## Target-only orientation and curvature

The `free_surface` model does **not** need a bond direction, pivot atom,
connectivity, or pivot-image translation. It uses the same two independent
phase expansions and mean-centering construction above in a fixed numerical
Cartesian chart, with $\mathbf e=(0,0,1)^T$, $\mathbf t_1=(1,0,0)^T$ and
$\mathbf t_2=(0,1,0)^T$. The former bond length is replaced by an independently
refined positive mean radial length $L$. This is **not a bond length**.

Let $\mathbf u_0$ be the centered surface displacement constructed with this
chart and $\ell=L$. Introduce a freely refined rotation vector $\boldsymbol\omega$
and write

$$
\mathbf u_b=O(\boldsymbol\omega)\mathbf u_0,\qquad
O=\exp([\boldsymbol\omega]_\times),\qquad
L=a_0e^\lambda,\qquad R=L/\mu,
$$

where $a_0$ is one bohr, $\lambda$ is dimensionless, and $\mu$ is the magnitude
of the mean unit direction defined above. This notation uses physical length
units; internally the value in bohr is simply $e^\lambda$. Orientation is
refined from the data; the fixed axes only define parameter coordinates.
The local rotation-vector chart requires $|\boldsymbol\omega|<\pi$ and the
implemented length chart requires $-20\le\lambda\le20$. Trials outside these
numerical domains are rejected, not wrapped into a different fit.

The parameter block is the six Fourier angular coefficients, three rotation
coordinates, and $\lambda$: **ten shape parameters**, plus up to six local
Gaussian components, or at most **16 displacement parameters** at a general
position. Mean atomic coordinates and the common scale are additional.
The model still chooses a positive angular-surface-plus-Gaussian family; it
does not describe every conceivable probability density. It does not impose
a particular visible banana, mushroom or ellipsoid.

The complete site-symmetry probability average applies without a bond.
The original native constraints on positions and local U are retained.
Special positions and the measured reflections can reduce independent
information, but invariance of the cloud alone does not prove that all its
shape coefficients are identifiable. The joint design must be full rank after
the known native constraints and origin freedom are applied. Rank-deficient
fits are rejected, not reported with invented independent uncertainties.
At zero angular amplitude, neither the radial length nor orientation is
identifiable. Small-angle fits may also correlate strongly with local U.

The derivative $\partial\mathbf u_b/\partial\lambda=\mathbf u_b$ is included
with orientation and angular derivatives in the joint covariance and the
propagated total-U covariance. Native artifacts therefore use
`shape_parameters` and explicit mixed units for this model, not
`parameters_rad` for the whole block. The last unit is `log_bohr`, meaning
$\log(L/a_0)$; it is **not radians**. GUI lengths are entered in Å and are
converted at the native interface. The displayed total U remains only the
second moment of the complete probability cloud.

### Separate Lissajous development

An additional, isolated component explores a different fixed-amplitude path

$$
\mathbf v(\tau)=\big(A\sin(m\tau+\delta),\ B\sin(n\tau),\ 0\big)^T,
\qquad \tau\sim\mathrm{Uniform}[0,2\pi).
$$

It is **not a replacement** for `free_surface`, and is not yet a native/GUI
refinement option. For $a=m\Omega$, $b=n\Omega$, substituting
$\tau=\Omega t$ into the complete-period average removes $\Omega$ exactly.
Ordinary time-averaged Bragg data cannot determine two independent absolute
frequencies from this model. Candidate small coprime integer ratios are
discrete model choices; amplitudes, phase and orientation may be fitted within
a choice if identifiable, without a frequency calculation.

If phases are independent, or frequencies are incommensurate in the
infinite-time limit, the characteristic factor becomes
$J_0(Aq_x)J_0(Bq_y)$: the phase offset and ratio disappear. This follows from
the [Bessel integral](https://dlmf.nist.gov/10.9.E1), not from an assumed
experimental frequency estimate. For phase-locked 1:2, by direct integration,
$\langle x^2y\rangle=A^2B\sin(2\delta)/4$, which can be nonzero. Thus the
path distribution can be asymmetric while each coordinate is sinusoidal.
Site inversion removes its odd component. With free spatial orientation,
the 1:1 elliptical case has redundant parameters and needs a reduced model.
Positive probability and synthetic recovery do not establish that such a
phase-locked path is the physical cause of experimental residuals.

## Local broadening, positivity and double counting

Let $\boldsymbol\epsilon\sim G(0,U_{\rm loc})$, independent of the phase
variables, with $U_{\rm loc}\succ0$. The complete seed displacement is
$\mathbf u=\mathbf u_b+\boldsymbol\epsilon$, so

$$
P_{\rm seed}(\mathbf u)=
 \left\langle G(\mathbf u-\mathbf u_b;U_{\rm loc})\right\rangle.
$$

This is a positive, normalized Gaussian mixture with zero mean. It can be
asymmetric, curved or nearly ellipsoidal. Its covariance is

$$
U_{\rm seed}=U_{\rm loc}+\langle\mathbf u_b\mathbf u_b^T\rangle.
$$

The **bending component** has fixed radius; the complete cloud does not enforce
an exactly fixed instantaneous bond because it includes local Gaussian
broadening. Nor does it model the pivot's correlated instantaneous motion.

An ordinary harmonic ADP fitted to the data already attempts to represent the
atom's *total* displacement variance. Keeping that tensor unchanged as
$U_{\rm loc}$ and adding a new bending variance generally counts part of the
width twice. The solution is not to forbid both contributions: it is to fit
them as parts of a single distribution and report their sum. The input
acknowledgment `initial_covariance_is_local=.true.` makes this interpretation
explicit. No automatic subtraction or covariance clipping is performed.

Two independent Gaussian translations simply give
$U_{\rm total}=U_1+U_2$ and another Gaussian. Different frequencies alone do
not change that conclusion for a harmonic thermal Gaussian ensemble.
A weighted mixture of alternative Gaussians, or the nonlinear curved
construction above, is a different statistical model. A fixed-amplitude,
uniform-phase oscillator is also not the same ensemble as an equilibrium
harmonic Gaussian. These distinctions prevent attributing a non-Gaussian
fit automatically to collective harmonic cell vibrations.

## Special positions and crystal symmetry

Let $\mathcal G_t$ be the stabilizer of the target site. Its Cartesian
rotations are obtained from fractional rotations as $R_g=D S_gD^{-1}$, with
the further transformation to the selected fragment representative's frame.
The full site distribution is

$$
P_t(\mathbf u)=\frac{1}{|\mathcal G_t|}
 \sum_{g\in\mathcal G_t}P_{\rm seed}(R_g^{-1}\mathbf u).
$$

This averages **probability distributions, not coordinates**. Every orbit
member has the corresponding transformed pivot and path. The normalization
remains one; occupancy and crystallographic multiplicity are separate.
In particular, inversion removes odd displacement moments at an inversion
site, and a mirror or rotation can require several related arcs. A single
arbitrarily oriented banana is not permitted to break a special site's
symmetry.

The local Gaussian tensor must already obey the site symmetry. The code
rejects an incompatible tensor rather than silently changing it. The exported
total second moment is

$$
U_{\rm total}=\frac{1}{|\mathcal G_t|}\sum_g
 R_g\left[U_{\rm loc}+\langle\mathbf u_b\mathbf u_b^T\rangle\right]R_g^T.
$$

The existing native structural constraint Jacobian is retained. Appending
angular variables does not release fixed coordinates, symmetry-related ADPs,
or the isotropic-H constraints of other atoms. A two-direction surface is
therefore not an arbitrary unrestricted density on a special site.

## Structure factors and electronic density

For the seed distribution,

$$
\Phi_{\rm seed}(\mathbf q)=
 e^{-\mathbf q^TU_{\rm loc}\mathbf q/2}
 \left\langle e^{i\mathbf q^T\mathbf u_b}\right\rangle,
\qquad
\Phi_t(\mathbf q)=\frac{1}{|\mathcal G_t|}\sum_g
 \Phi_{\rm seed}(R_g^T\mathbf q).
$$

The single-atom contribution is schematically

$$
F_t(\mathbf q)=o_t f_t^{\rm static}(\mathbf q)
 e^{i\mathbf q^T\bar{\mathbf r}_t}\Phi_t(\mathbf q),
$$

where $o_t$ is occupancy. Tonto supplies the full crystal sum with the correct
symmetry transformations, multiplicities and electronic-factor mapping.
The equivalent duplicate stabilizer average is removed algebraically inside
that sum; it must not be applied a second time by a caller. Aspherical atomic
factors also require their correctly transformed electronic orientation.

In IAM, the static factors are spherical tabulated factors with the selected
dispersion treatment. In the supported frozen-density HAR extension, a
Hirshfeld partition is captured once. Its electronic shape translates as
mean coordinates change; it is **not rotated along the angular path**.
Thus this is a rigid translated-electronic-shape approximation, not a fully
coupled electronic response to bending. Complex dispersion is retained
separately; inversion must not reverse the sign of $if''$ by incorrectly
conjugating the whole atomic factor.

The normal molecular HAR command requires a converged restricted native SCF
in the same input, followed by one partition. There is no repeated SCF or
repartitioning during its structural trial steps. It is a one-cycle,
fixed-electronic-density refinement, not an outer self-consistent HAR and
not an XCW optimization.

## Objective, scale and numerical convergence

Let $I_h$ be the signed observed intensity, $a_h(\mathbf x)=|F_h(\mathbf x)|^2$
and $k>0$ the **intensity** scale. At fixed weights $w_h$, the objective is

$$
S(\mathbf x,k)=\sum_h w_h[k a_h(\mathbf x)-I_h]^2.
$$

The scale is profiled analytically at each geometry:

$$
N=\sum_h w_h a_h I_h,\qquad D_s=\sum_h w_h a_h^2,
\qquad k=N/D_s.
$$

A non-positive or undefined scale is rejected. Negative observations are not
discarded or replaced by positive values in this residual. Scale derivatives
are included:

$$
\frac{\partial k}{\partial x_j}=
 \frac{D_s\sum_h w_h I_h\,\partial_j a_h
       -2N\sum_h w_h a_h\,\partial_j a_h}{D_s^2},
\qquad
\partial_j a_h=2\operatorname{Re}(F_h^*\partial_jF_h).
$$

For sigma weights $w_h=1/\sigma_h^2$. The supported SHELXL-style law is

$$
w_h=\frac{1}{\sigma_h^2+(a_w P_h)^2+k b_w P_h},\qquad
P_h=\frac{\max(I_h,0)+2k a_h}{3}.
$$

Here $a_w,b_w$ are weight-law constants, not angular coefficients. This is the
two-coefficient case expressed on the **measured intensity scale**; $k$ is the
profiled intensity scale above, not the amplitude scale. On the absolute scale,
$I_h$, $\sigma_h$ and $P_h$ are divided by $k$. Converting the absolute-scale
weight back to the measured scale therefore multiplies the linear $b_wP_h$
term by $k$. In the full six-coefficient law, the constant $d_w$ and
resolution-linear $e_w\sin\theta/\lambda$ terms are multiplied by $k^2$;
the $a_w$, $c_w$ and mixing $f_w$ conventions are unchanged. Sigma-only weights
are unchanged. The non-Gaussian drivers pass their own current profiled scale,
including fixed-parameter evaluation with a supplied training scale.

Weights
are **frozen during an inner trial comparison** and updated in the outer
iteratively reweighted least-squares procedure. A reweighted printed sum is
not the same function as the frozen trial objective and need not decrease on
every outer update. The implementation and the conventional weighting law
are distinct from claiming the same solver as SHELXL; see its [instruction
reference](https://shelx.uni-goettingen.de/shelxl_html.php).

The solver uses the native reduced structural Jacobian, scaled QR and
Levenberg–Marquardt trial steps. Only known crystallographic origin freedoms
are gauged out. Rank deficiency is not hidden by deleting arbitrary weak
parameters. Convergence requires both the undamped objective metric and
relative undamped step below $10^{-9}$, and outer relative weight change below
$10^{-8}$. Small damped steps alone are not success. A checked residual-curvature
correction can propose a Newton step in a weak nonzero-residual valley; it
does not waive full-rank, physical-domain or actual-descent checks.

The solver's damping parameter is numerical step control, **not** an XCW
experimental-restraint parameter. The new command performs joint refinement;
it does not implement the earlier proposed alternating cell-motion/ADP schedule.

## Uncertainties and identifiability

For a converged interior solution, the full joint weighted design includes
structural, angular and scale variables. In the supported independent
coordinates its local Gauss–Newton approximation is

$$
C_{\mathbf z}\simeq s^2(J^TJ)^{-1},\qquad
s^2=\frac{\sum_h w_h(k a_h-I_h)^2}{N_r-N_p}.
$$

The implementation uses a rank-checked factorization rather than relying on
this displayed inverse as a numerical algorithm. For any derived quantity
$\mathbf y$, including the selected atom's total second moment,

$$
C_{\mathbf y}=A C_{\mathbf z}A^T,\qquad
A=\partial\mathbf y/\partial\mathbf z.
$$

This propagation includes the local-U/angular/coordinate correlations.
Adding component standard uncertainties in quadrature while ignoring their
cross-covariances would not give the same result. Fixed-weight Gauss–Newton
errors are local approximations: they do not include all effects of
model-dependent weighting, systematic data errors, electronic-model error,
nonlinearity or model selection. They are not boundary confidence intervals.
Failed fits do not receive successful-fit uncertainty artifacts.

A full-rank design is necessary but insufficient for a well-determined shape.
Large angular uncertainties or strong parameter correlations can coexist
with a relatively precise total second moment. Phase/sign or direction
reparameterizations can also describe equivalent distributions. Compare
distributions, predictions and propagated moments, not coefficients alone.

There is no established universal resolution cutoff for this model analogous
to a chosen Gram–Charlier order. At small $\mathbf q$,

$$
\Phi(\mathbf q)=1-\tfrac12\langle(\mathbf q^T\mathbf u)^2\rangle
 -\tfrac{i}{6}\langle(\mathbf q^T\mathbf u)^3\rangle
 +\tfrac1{24}\langle(\mathbf q^T\mathbf u)^4\rangle+\cdots .
$$

Higher-shape information can therefore be weak when only the mean and second
moment are resolved. The angular $T_3$ parameter is not a third-order
displacement expansion, so Kuhs' order-based criterion cannot simply be
relabelled for it. Test directional coverage, precision, profile sensitivity,
resolution stability and held-out prediction; retain the full intended
reflection population for the final fit. For the established generalized-ADP
context see [Kuhs (1992)](https://doi.org/10.1107/S0108767391009510).

### Quantitative resolution estimates: what can and cannot be predicted

Here distinguish $s=\sin\theta/\lambda$ (in Å$^{-1}$), the real-space
resolution $d=1/(2s)$ (in Å), and $q=|\mathbf q|=4\pi s=2\pi/d$.
A larger $s_{\max}$, or a smaller $d_{\min}$, means higher resolution.
For Gram–Charlier order $n$, a commonly used form of Kuhs' estimate is

$$
s_{\rm Kuhs,n}=\frac{\sqrt{2\ln2}}{(2\pi)^{3/2}}
 \sqrt{\frac{n}{\langle u^2\rangle}}
 \simeq 0.074758\sqrt{\frac{n}{\langle u^2\rangle}},\qquad
d_{\rm Kuhs,n}=\frac{1}{2s_{\rm Kuhs,n}}.
$$

Use the mean-square displacement convention required by the particular Kuhs
implementation; a tensor component, a principal variance and an averaged
variance are not interchangeable for an anisotropic atom. The equation is
reproduced in [Zwolenik and Makal (2025), equation
7](https://journals.iucr.org/m/issues/2025/01/00/pen5002/index.html).
It is an estimate of the resolution needed to resolve the chosen expansion,
not a guarantee of reliable parameters. Independent precision, correlation
and probability-density checks remain necessary, as illustrated by
[Krause et al. (2017)](https://doi.org/10.1107/S2052252517005103).

For our angular displacement distribution there is no fixed displacement order $n$ to
insert: even a single angular coefficient generates several displacement
cumulants through the nonlinear geometry. This does **not** mean that a
quantitative resolution assessment is impossible. The following two levels
separate a useful shape-resolution estimate from actual statistical support.
They are derived diagnostics, not an established universal replacement for
Kuhs' empirical criterion.

#### A directional Fourier-contrast estimate

Compare the angular-model characteristic function $\Phi_C$ with a Gaussian $\Phi_G$
having the **same mean and total covariance**. Along a unit direction
$\mathbf n$, let $\kappa_m(\mathbf n)$ be the first nonzero cumulant beyond
second order of $\mathbf n^T\mathbf u$. For a small leading correction,

$$
\frac{\Phi_C(q\mathbf n)}{\Phi_G(q\mathbf n)}-1
 \simeq \frac{(iq)^m\kappa_m(\mathbf n)}{m!},\qquad m\ge3.
$$

For a specified dimensionless contrast threshold $\epsilon$, this gives

$$
q_{\rm req}\simeq\left(\frac{m!\epsilon}
 {|\kappa_m(\mathbf n)|}\right)^{1/m},\qquad
\boxed{d_{\min}\ \lesssim\ d_{\rm contrast}
 =2\pi\left(\frac{|\kappa_m(\mathbf n)|}{m!\epsilon}\right)^{1/m}}.
$$

The cumulant has units Å$^m$, so $d_{\rm contrast}$ has units Å. If the
directional third cumulant vanishes, for example by site symmetry, it cannot
supply a third-order estimate; inspect the next nonzero cumulant. An angular
coefficient called $T_3$ must not be substituted for $\kappa_3$.
For larger corrections, evaluate the exact quadrature characteristic function
and find the first $q$ satisfying
$|\Phi_C-\Phi_G|/|\Phi_G|\ge\epsilon$ instead of using the truncated formula.

This equation estimates **Fourier contrast**, not the minimum resolution
that guarantees a successful refinement. $\epsilon$ must be stated, not
silently assigned a universal value. A relative change can be large where
the absolute scattering has already been attenuated below the measurement
noise. Atomic form factors, interference with other atoms, experimental
uncertainties and directional coverage also determine whether the change is
measurable. The strongest direction alone does not validate all shape terms.

#### A dataset-specific minimum-resolution equation

A statistical criterion uses the actual intensity derivatives. At a fixed
candidate geometry, weight model and electronic density, form the weighted
Jacobian for reflections with $s_h\le s_{\max}$. Let $A$ contain nuisance
columns (coordinates, local ADPs and scale) and $B$ the independent angular-model
shape columns. Remove the part that nuisance parameters can mimic:

$$
B_\perp=(I-AA^+)B,\qquad
\mathcal I_\alpha(s_{\max})=B_\perp^TB_\perp,\qquad
C_\alpha(s_{\max})\simeq \hat\sigma^2\mathcal I_\alpha^{-1}.
$$

Here $A^+$ is a rank-aware pseudoinverse, implemented by a QR/SVD projection,
not by forming a large observation-space projector. $\hat\sigma^2$ is one
fixed, declared residual-variance estimate; it is one when the observation
uncertainties are treated as known absolute errors. Hold weights and this
estimate fixed across the resolution scan. For declared desired standard
uncertainties $\delta_j$ in the independent shape coordinates, define

$$
s_{\rm req}=\inf\left\{s:\ \mathcal I_\alpha(s)\succ0\ \text{and}\quad
 \sqrt{[C_\alpha(s)]_{jj}}\le\delta_j\ \text{for every }j\right\},
\qquad \boxed{d_{\min}\le d_{\rm req}=\frac{1}{2s_{\rm req}}}.
$$

This is an explicit, **conditional** minimum-resolution definition. It asks
whether every selected shape parameter can reach the specified precision
after correlations with the ordinary model are accounted for. The required
precision, parameter convention and reference model must be reported. A
derived moment or other invariant shape observable can be tested instead by
propagating $C_\alpha$ through its derivative. If no available resolution shell
meets the conditions, report **not supported by this dataset**, not a guessed
cutoff beyond the measured data. This local linearized criterion still needs
nonlinear profile, alternate-start and predictive validation.

The refinement already performs full-design rank and joint-uncertainty
checks. The resolution-scan criterion above is a definition for a separate
diagnostic, not a claim that a validated automatic cutoff is currently
enforced by the command. Final scientific refinements retain the full intended
reflection set. In particular, weak second-direction parameters must not be
declared well determined merely because the fitted residual map is clean.

## Joint refinement of several independent atoms

Several independent atoms may use the angular model in the **same** refinement.
Each target has its own shape parameters. Bond-anchored targets have a selected
mean bond pivot; target-only `free_surface` targets have none.
Targets can share a pivot, and one target may also be another target's pivot.
Coordinates, ordinary/local ADPs, the native symmetry constraints and one
intensity scale remain shared parts of one parameter vector. Duplicate targets
are rejected; symmetry-equivalent copies must not be entered as additional
independent targets.

Writing the angular characteristic function of target $a$ as $D_a$, the
schematic structure-factor expression is

$$
F_{\mathbf h}=\sum_a f_a(\mathbf q)\,
e^{i\mathbf q\cdot\bar{\mathbf r}_a}D_a(\mathbf q),
\qquad I_{\mathbf h}=k|F_{\mathbf h}|^2.
$$

Here the usual crystallographic symmetry sum and occupancy factors are
understood as in the preceding sections. Non-target atoms retain their ordinary
Gaussian characteristic functions. Every target's contribution is combined
in the **complex amplitude before squaring**; separate atom-by-atom fits or a
sum of their intensities would not implement this joint model. The derivative
of a shared pivot includes contributions from every target that uses it.

Let $\mathbf z$ contain all structural parameters, all angular parameter blocks
and the intensity scale, and let $M$ map independent parameters into this full
vector, including the original site constraints and explicit origin gauge.
With final weights held fixed, the joint weighted design is

$$
A= W^{1/2}\frac{\partial\mathbf I}{\partial\mathbf z}M,
\qquad C_{\mathbf z}=\mathrm{GoF}^2\,
M(A^{\mathsf T}A)^{-1}M^{\mathsf T}.
$$

The implementation evaluates the covariance using a column-scaled SVD, not by
forming and inverting the normal matrix. It retains cross-target blocks and
rejects a rank-deficient model. For the six Cartesian total-second-moment
components $\mathbf u_a$, define $G_a=\partial\mathbf u_a/\partial\mathbf z$.
Then

$$
\operatorname{Cov}(\mathbf u_a,\mathbf u_b)
=G_a C_{\mathbf z}G_b^{\mathsf T}.
$$

This includes uncertainty in each target's local covariance, angular shape,
target position and pivot position. Cross-target blocks are exported, not
discarded after calculating individual standard uncertainties. These remain
the frozen-weight Gauss–Newton approximations described above; a full-rank
numerical fit alone does not establish an accurate physical model.

**Joint parameter refinement is not shared molecular motion.** This option
fits separate marginal atomic distributions. Correlations between estimated
parameters do not measure the physical displacement correlation
$\langle\mathbf u_a\mathbf u_b^{\mathsf T}\rangle$. In particular, selecting
both water hydrogens with the oxygen as their pivot does not impose one
phase-locked motion of the entire water molecule. A shared-water model and an
oxygen-only, no-bond distribution are not aliases for shared molecular motion.
The latter can use `free_surface`; it does not impose correlated water motion.

## How to run an opt-in refinement

### Select the model in lamaGOET

In the refinement controls, open **Multi-harmonic angular ADP refinement - opt-in** and
choose **Target only - free orientation and curvature (up to 16 displacement
parameters)**, **Two harmonic angular directions (9 displacement parameters)**,
**One transverse direction (planar)** or **Two transverse directions
(surface)**. **Off** is the default and retains the ordinary
workflow. **Refine anharmonic ADPs** remains the separate Gram-Charlier option;
it cannot be combined with the multi-harmonic angular model in this GUI route.

1. Select the input CIF and reflection file. Choose **F** with sigma weights
   or **F²** with sigma or SHELXL weights. Either target allows one refined
   Zachariasen extinction coefficient. The job uses the wavelength, merging, dispersion, weights
   and hydrogen settings from the main window. Numeric Tonto reflection files,
   five-column/fixed-format SHELX HKL files and FCF input are supported. Signed
   intensities, ordering and duplicate observations are preserved before the
   selected native merging/cutoff operation. With SHELXL weights, all merged
   observations enter the fit; the reporting threshold does not prune them.
2. Choose **IAM** for spherical atoms with no SCF, or **Single-density HAR**
   for one converged native molecular SCF followed by the angular ADP fit. IAM
   does not use the quantum-chemistry controls. For this HAR route select
   **Tonto**, a restricted singlet RHF/PBE/BLYP/B3LYP calculation and its basis
   library. Supply a complete molecule and confirm that no fragment is missing.
   This route is nonrelativistic and unembedded; it does not import an arbitrary
   Gaussian checkpoint, perform periodic partitioning or run an outer HAR loop.

   **Periodic alternative (target-only).** Select CRYSTAL23 with GRED and
   periodic stockholder weights, turn off the IAM-only option, and choose
   **Target only** for every independent target. The scattering source is
   then automatic. Each fit uses the atomic factors from that cycle's
   CRYSTAL23 density. Use one Tonto process; the CRYSTAL process count is
   separate. Use F with sigma weights or F² with sigma or SHELXL weights.
   Scalar Zachariasen extinction and dispersion are optional.

   Start from a harmonic CIF, not an earlier model's display CIF. During
   cycling, the runner writes the asymmetric-unit coordinates and **local**
   Gaussian U to the next input. The accepted shape coefficients, rotation
   and length are the next starting values. The archived display CIF contains
   **total** U; adding the angular contribution to it again would broaden
   the distribution twice. Keep the complete `J.tonto_cycle.JOBNAME`
   directory, including `curved.model.json`, its target files, the
   covariance, `curved.har_geometry` and `accepted.json`.
   An accepted inner fit alone is not HAR convergence. At least two cycles
   are required, with both the energy change and maximum shift/ESD within
   the chosen HAR tolerances. A failed fit cannot advance to another SCF.

3. For **Target only**, enter the exact target label or use **Choose target
   atom…**. No pivot, bond direction, reference vector or image translation is
   requested, including for non-terminal atoms such as water oxygen. The
   suggested initial radial length is 1 Å and the initial rotation vector is
   zero; these are editable numerical starts, not distances inferred from bonds
   or restraint targets. To edit them and the angular starts, clear **Use
   suggested starting coefficients** and open the advanced settings.
   For the **bond-anchored alternatives**, enter the label or use **Choose target atom and bonded
   neighbour…**. With **Determine bond and directions automatically**, a
   unique bonded neighbour supplies the pivot. For a multiply bonded atom,
   the selector lists **all** covalent neighbours, with distances, and requires
   an explicit choice; it does not silently prefer the shortest bond. This is
   not restricted to terminal atoms or particular elements. Connectivity uses
   the viewer's Tonto-compatible covalent radii and periodic images, not a
   guaranteed chemical bond assignment from the CIF bond table. Inspect unusual
   coordination environments. The program resolves the selected lattice image and
   chooses a Cartesian reference that is not parallel to the bond. It refuses
   ambiguous choices, including an unspecified pivot for water oxygen, rather
   than guessing a physical model. A selected reference bond defines this
   model's geometry: it is **not** just a disposable numerical label. Add other independent atoms in the
   **Additional independent targets** table. For example, hydrogen targets
   `H6A` and `H6B` may both use `O6` as pivot. Each target may use the compact,
   planar or surface model, including different models in the same joint fit.
   These are illustrative labels, not an automatic assignment for every CIF.
   Use **Choose atom/bond for selected row…** for additional targets. The present
   bond-anchored model still has **one reference bond per target**. Using several bonds
   together to define a frame or a shared molecular motion requires a separate
   geometric model and derivatives; the neighbour selector does not implement
   it. Choose `free_surface` for a target-only model instead of inventing a
   neighbour. Site-symmetry averaging remains enforced in the native fit.
4. Start from an **ordinary harmonic CIF**. lamaGOET uses the anisotropic ADP of
   each target as the initial guess for its local Gaussian covariance. No
   separate local-U file or confirmation is needed. A result CIF reports
   the **total** second moment, including the angular motion; it is not a
   restart. For successive periodic target-only HAR cycles, the runner carries
   forward the checked local tensors and angular parameters automatically.
   Each target must have an anisotropic starting tensor. Turn off isotropic H
   treatment when selecting a hydrogen target. Set both the refinement and
   whole-job time bounds.
5. Run locally or submit through the usual runner. For periodic HAR, use
   the numbered Tonto folders described above. For standalone fits,
   lamaGOET creates `1.tonto_cycle.JOBNAME` by default (or the specified
   override), copies the CIF/reflections, saves the options snapshot,
   generates `stdin` and `curved.nml`, and invokes `tonto --curved-adp`.
   `run.json` records input/executable hashes, limits and completion status.
   Previous output directories are refused. A zero process exit code is not
   enough: the wrapper requires `status converged` in `curved.summary`.

This GUI activation supports **1–64 independent targets, one scale and free/fixed
hydrogen positions**. See {ref}`targets and extinction <positive-amplitudes>`.
For F or refined extinction, check `scaled_profile_singular_ratio` in the
summary. This is the smallest divided by the largest singular value of the
column-normalized, weighted design after profiling the scale. A small ratio
can signal a weak combination of radius and angular amplitudes. A small
change in the residual alone does not certify convergence. Unsupported
combinations are rejected rather than silently ignored: riding H,
simultaneous Gram-Charlier, atom-freezing/growth options, XCW, periodic HAR
outside the CRYSTAL23 GRED target-only route,
external basis definitions and the ordinary map/cube export checkboxes are
not connected to this route. Use its model-aware `curved.fcf` for subsequent
residual mapping and `curved.model.json` for the cloud viewer. For multiple
targets this JSON is a manifest linking one `curved.target-N.json` per atom;
the cloud viewer offers a target selector. All those files must remain together.
`curved.covariance` contains the full parameter covariance, with labelled target
blocks, and `curved.uncertainty.json` includes the joint total-moment covariance
in Å⁴, ordered by target and then $U_{11},U_{22},U_{33},U_{12},U_{13},U_{23}$.
The angular-model
solver, not the ordinary least-squares solver widgets, controls convergence.
The runner uses one CPU thread and a 10 GiB process address-space limit.
The whole-job time limit includes SCF and factor capture; the refinement
limit starts in the native angular ADP solver. Reaching either limit is failure
to finish, not evidence of convergence.

**Use suggested starting coefficients (not restraints)** is independent of
automatic bond geometry. For a typical two-direction surface job, selecting
the target and resolving its bond is sufficient: no direction vectors or image
translations need to be typed. To customize the coefficients, clear that
checkbox; **automatic geometry can remain enabled**. The initial coefficients
and transverse orientation become editable. **Show advanced angular settings**
also reveals the numerical reference and lattice-image translation; these are
editable only when automatic geometry is disabled. The same controls apply to
additional targets, including mixed models.

Suggested starts are small nonzero triples `(0.05, 0.01, 0.005)` and `(0.03, 0.006, 0.003)`
in radians for the higher-order surface; the compact option uses `(0.05, 0, 0)`
and `(0.03, 0, 0)`. Nonzero T2/T3 values entered manually for the compact option
are rejected rather than silently discarded. These are numerical starting values, not physical estimates or
universal recommendations. They are **not restraint targets or uncertainties**:
no additional penalty is added to the least-squares objective and the
coefficients/orientation remain free to refine. There is no demonstrated
globally optimal starting set. Check convergence from alternative sensible
starts, especially near zero amplitudes and weakly identified directions.
The pivot translation is a Cartesian **lattice-image** shift in Å; a general
rotated symmetry mate needs a different coordinate chain rule and is not
silently represented by a constant shift. Old saved active jobs retain manual
geometry and coefficients unless automatic setup/defaults are explicitly
selected. The resolved choices and numerical starts are saved in `curved.nml`
and `run.json`; the original CIF is not changed.

The supported single-density HAR command has passed a small converged native
SCF/capture test. This does not resolve the separate large-system native SCF
convergence investigation, or guarantee that any chosen molecular SCF converges.

The same saved options can be prepared without starting a calculation:

```sh
python3 /path/to/lamaGOET/curved_refinement.py \
  --job-options /path/to/job_options.txt --prepare-only
```

Preparation also reserves a fresh output directory. To run that prepared
job, enter it and execute the native command below; do not ask the GUI to
overwrite it. The existing command-line interface remains available for
audited exact restarts and held-out fixed-parameter evaluations.

### Prepare the input

1. Use a Tonto executable compiled with the experimental angular ADP command.
   The build option is `TONTO_EXPERIMENTAL_CURVED_PATH=ON`; an ordinary older
   executable does not gain the model from opening a JSON file in lamaGOET.
2. Work in a **new output directory**. Keep the source CIF, observations and
   successful harmonic baseline unchanged.
3. Prepare ordinary Tonto `stdin` to read the crystal and the full intended
   $F$ or $F^2$ observations, with the correct wavelength, dispersion, weights,
   atom identities, space group and hydrogen treatment. Do not also execute
   an ordinary harmonic fit or an outer HAR loop in that input.
4. Select each anisotropic target by its exact unique fragment label. Only
   bond-referenced models need a distinct pivot, a checked Cartesian bond
   image and a reference vector with a component perpendicular to the bond.
5. Supply a physically sensible positive **local** starting covariance for
   every target. Non-target atoms keep their conventional ADPs. Use nonzero starts
   in both directions for a surface refinement and investigate more than one
   sensible start; the following numbers are an input illustration, not
   fitted values or a universal recommendation.

### Namelist and command

Save a separate `curved.nml`:

```fortran
&curved_adp
 ! One atomic distribution, not a whole-cell vibration.
 model='surface',
 electronic_source='iam',
 target_label='Cl1', pivot_label='Cu1',
 ! Three signed angular coefficients per direction, in radians.
 transverse_1=0.10,0.03,0.01,
 transverse_2=0.06,0.02,0.01,
 plane_angle=0.0,
 reference_cartesian=0.0,0.0,1.0,
 ! Cartesian shift ADDED to the pivot position, in Angstrom.
 pivot_shift_angstrom=0.0,0.0,0.0,
 initial_covariance_is_local=.true.,
 max_cycles=100, time_limit_seconds=3600
/
```

Run from that directory:

```sh
/path/to/validated/tonto --curved-adp curved.nml
```

Tonto reads the ordinary file named `stdin` in the working directory. For
`model='planar'`, only the first angular triple and the plane angle participate.
The run bounds are 1–10000 cycles and a positive time limit up to 86400 s;
reaching a bound is not convergence. Existing angular-model result files are refused
instead of being overwritten.

For the supported native single-cycle HAR, change
`electronic_source='molecular_hirshfeld'` and include a converged restricted
`rhf` or `rks` SCF in the ordinary input before capture. The complete basis-atom
list must match the refinement fragment, with no intervening change to basis,
geometry or density. The command checks actual finite orbitals, density,
energies and native convergence conditions; archive-only or unconverged input
is rejected. The separately audited external-wavefunction comparison in the
validation record used a library/test harness. It is **not** evidence that
the ordinary command accepts an arbitrary Gaussian archive.

### Restart and held-out evaluation

`initial_parameters='curved.accepted.parameters'` reads an exact structural
checkpoint and checks labels/order. Angular values still come from the
namelist and must be copied from the matching saved model. Keep the same
reference frame, pivot image, cell, symmetry and electronic provenance.
Do not restart from the total-U CIF and call its tensor the local covariance.

For a genuinely fixed-parameter prediction, use
`evaluation_only=.true., evaluation_scale=...`, supplying the positive
**intensity** scale learned on the training observations. This mode does not
refit scale to the evaluation set. `derivative_audit=.true.` is a diagnostic
allowed only with fixed evaluation. Evaluation status is distinct from
refinement convergence.

## Outputs and viewing the atomic shape

| Artifact | Interpretation |
|---|---|
| `curved.summary` | Authoritative status and residuals. For F or refined extinction see the process log for iteration history |
| `curved.iterations`, `curved.trials`, `curved.accepted.parameters` | Additional history and local-U checkpoint on the F² solver without extinction |
| `curved.model.json` | Reproducible distribution: model/status, nodes, weights, cell, identities, site operations, local and total moments |
| `curved.cif` | Conventional structural interchange; the target anisotropic tensor is the **total** second moment |
| `curved.factors`, `curved.fcf` | Factors calculated from the full angular displacement distribution, not merely its equivalent ellipsoid |
| `curved.covariance`, `curved.uncertainty.json` | Labelled joint covariance and propagated total-moment errors for accepted converged interior fits |

Retain all artifacts together. A conventional CIF containing only the total
tensor cannot reconstruct the angular displacement distribution. In the LIST6-style FCF,
calculated $F_c$ is an amplitude with the full model phase; measured $F^2$ and
its uncertainty are placed on the model scale by removing the fitted
intensity scale and any extinction attenuation. For F refinement, the
corrected amplitude is also recorded and its square supplies the LIST6
intensity. Do not apply a second correction or restore omitted reflections.
When [λ/2 contamination](har.md#half-wavelength-contamination) is selected,
the model FCF already removes the fitted partner intensity. Supply only
the original measured reflection list.

In lamaGOET, choose **Open displacement cloud…** and select
`curved.model.json`. This opens a separate view and does not change the loaded
CIF or activate a new refinement model. Select either:

- **Actual displacement probability cloud**, the non-Gaussian distribution; or
- **Equivalent second-moment ellipsoid**, a Gaussian with $U_{\rm total}$.

The enclosed-probability selector defaults to 50%. For the actual cloud the
contour level $c_p$ is chosen so that

$$
\int_{P_t(\mathbf u)\ge c_p}P_t(\mathbf u)\,d^3u=p.
$$

For the equivalent Gaussian, the corresponding ellipsoid satisfies
$\mathbf u^TU_{\rm total}^{-1}\mathbf u=\chi^2_3(p)$.
These are different surfaces even at the same $p$. A general non-Gaussian
contour can be non-ellipsoidal or disconnected. The viewer checks moments,
normalization, symmetry, numerical grid convergence and enclosed probability;
it refuses an invalid artifact. A displayed failed-fit cloud remains a failed
fit, not a validated structure.

A probability cloud describes the atomic displacement distribution, not
electron density and not a residual map. To compare residual maps, retain
identical reflections, electronic factors, phase convention, scale treatment,
grid, view and positive/negative electron-density isovalues. The same-looking
50% probability surface is not a substitute for a matched residual comparison.

### Wireframe, zoom and cube controls

The viewer defaults to a wireframe of **all asymmetric-unit atom
representatives supplied in the model artifact**, with inferred bonds, so the
cloud can be interpreted relative to its neighbours. It does not invent
missing atoms or silently load a different CIF. The local-environment checkbox
restricts this to 4 Å around the target. **Zoom in**, **Zoom out** and **Fit
view** change the camera only; the mouse wheel also zooms, left drag rotates
and right drag pans. None of these actions changes the distribution or fit.

For independent-overtone artifacts, display phase quadrature is automatically
increased from the recorded order through 16/32/64 if the original N/2N
accuracy test fails. The acceptance threshold is unchanged. The display
order and error are reported; fitted amplitudes, covariances and the source
artifact remain unchanged. A memory-limit or final accuracy failure produces
no surface, not an ellipsoid fallback.

**Export probability cube…** exports the numerically verified normalized
three-dimensional displacement PDF, not electron density. The cube records
Bohr coordinates and probability/Bohr³, includes the supplied atoms, and
cannot overwrite an existing file. The PDF is not rescaled to hide a failed
normalization check. Export is unavailable until the grid and surface pass.

**Open residual cube…** opens a separate, read-only signed scalar-density
viewer. Select the cube's density units explicitly if they are not recorded,
then choose a positive magnitude for the ± isovalue, in e/Å³. Positive
surfaces are green and negative surfaces red. Coordinate units alone do not
specify the scalar units. Non-orthogonal voxel vectors are preserved;
multi-orbital/multi-field cubes are rejected. Atom labels in an ordinary cube
identify element and record number, not necessarily the original CIF labels.
The viewer uses the cube's own coordinates and does not align an unrelated CIF.
It does not calculate new Fourier coefficients or establish spatial-grid
convergence for a supplied map. A displacement-probability cube is explicitly
rejected as a residual-density input.

## Limitations and validation checklist

The GUI supports independent targets with bond-referenced or target-only
geometry. Each selected atom requires
anisotropic local U. Riding H, selected-target total-Uiso coupling,
Gram–Charlier/angular-model combinations and amplitude-subtraction dispersion are
not supported. Ordinary isotropic-H constraints on other atoms remain intact.
The standalone molecular command does not run a periodic angular HAR loop.
The periodic target-only route runs inside the normal CRYSTAL23 loop. Joint targets
share the scale and structural fit, not a collective-motion constraint.

Positive local covariance, geometry guards and rank checks are mandatory.
There is no certified physical-boundary inference: do not clip a covariance,
freeze an offending atom, change hydrogen treatment or relax tolerances just
to obtain a convergence label. Atomic Gaussian widths and angular shape can
be strongly correlated. Synthetic recovery and numerical convergence do not
prove that a real-data shape is uniquely determined.

IAM can confound an imperfect spherical electronic model with displacement
shape. Frozen HAR reduces that particular approximation but still neglects
electronic relaxation and orientation changes along the path. Absorption,
disorder, twinning, truncation, integration and scaling errors can also leave
structured residuals. An improved fit does not identify their physical cause.

Gram–Charlier is an essential separate comparator, not an automatically
invalid alternative. Its truncated probability density can have negative
regions, which must be measured and reported rather than clipped. Conversely,
positivity by construction does not prove the multi-harmonic angular model's physical truth.
Use the existing signed-PDF tools described in {doc}`plots` for the
Gram–Charlier control and preserve the different model definitions.

For each scientific use:

1. Check an ordinary harmonic baseline and its site constraints.
2. Match data, weights, dispersion, electronic source and H treatment across
   harmonic, multi-harmonic angular and any Gram–Charlier comparisons.
3. Require actual numerical convergence, positive local tensors, preserved
   symmetry and independent factor/statistics checks.
4. Inspect uncertainty, correlations, alternative starts and sensitivity to
   resolution and model choices. Where feasible, test held-out predictions
   without refitting their scale.
5. Inspect matched residual maps **and** the probability distribution; retain
   negative-PDF diagnostics for Gram–Charlier.
6. Report software/build identity, all model and quadrature settings, the
   pivot image/reference, electronic provenance and unresolved limitations.

(curved-cucl-example)=
### Matched Cl example: harmonic, multi-harmonic angular and Gram–Charlier HAR

The comparison collected on 19 November 2026 uses all 10,593 observations,
the same frozen, audited Gaussian RB3LYP/def2-TZVP/DKH electronic density,
$F^2$ target, SHELXL weights ($a=0.0494$, $b=0.1307$), dispersion corrections
and free isotropic-H treatment, without extinction. It is one refinement
against one electronic density, not a converged outer QM/HAR cycle. All four
fits converged under their respective validated stopping criteria; the GC
fits use a $10^{-5}$ maximum shift/esd criterion, whereas the angular ADP fit also
uses its stricter undamped objective-metric certificate.

```{list-table}
:header-rows: 1
:widths: 36 14 18 16 16

* - Model
  - Total parameters
  - Added shape parameters
  - $R_1$ (all)
  - $wR_2$ (all)
* - Harmonic HAR
  - 647
  - 0
  - 0.0296594
  - 0.0649855
* - Multi-harmonic angular HAR
  - 654
  - 7
  - 0.0278696
  - 0.0603187
* - GC third-order HAR
  - 657
  - 10
  - 0.0277796
  - 0.0601194
* - GC third- plus fourth-order HAR
  - 672
  - 25
  - 0.0278516
  - 0.0599201
```

```{figure} _static/curved-adp-cl-matched-slices.png
:width: 90%
:alt: Four matched Cl residual-density slices: harmonic, multi-harmonic angular (two-direction), Gram-Charlier third order, and third plus fourth order. All use the same colour scale; the strong alternating harmonic lobes are substantially reduced in the other three panels.

Matched Cl residual-density slices from the full 10,593-reflection nominal
difference Fourier. The grid, view and colour scale are identical; no new
resolution cutoff or weak-reflection attenuation is applied.
```

The strong alternating lobes in the harmonic HAR are much smaller in all
three alternatives. Their Cl-local residual minima/maxima are, respectively,
$-0.891/+1.058$, $-0.237/+0.236$, $-0.283/+0.308$ and $-0.411/+0.240$
e/Å$^3$. The multi-harmonic angular model has the smallest largest-magnitude local residual
in this comparison. GC third plus fourth order has the lowest overall
$wR_2$, but uses more parameters. These are distinct diagnostics, not a
statistical ranking or proof of a motion mechanism.

Both GC models reduce the Cl residual pattern substantially, as does the
multi-harmonic angular model. The fitted GC probability distributions nevertheless have
negative regions. Defining their integrated negative mass by

$$
P_-=-\int\min[P(\mathbf u),0]\,d^3u,
$$

the third-order fit gives $100P_-=0.219568\%$ and the third- plus fourth-order
fit gives $0.856207\%$. The signed integrals remain normalized to one; no
negative values were clipped. Numerical integration was checked at two grid
spacings. These negative regions are a physical limitation of these particular
truncated expansions, not evidence that every Gram–Charlier refinement is
invalid.

The multi-harmonic angular model avoids this **negative-probability** problem by construction:
its probability density is an average of nonnegative, normalized local
Gaussian densities with nonnegative normalized weights. It uses seven added
shape parameters here, compared with ten or twenty-five for the two GC
models. Positivity does not eliminate negative **residual electron density**,
prove that every shape parameter is identifiable, or guarantee a better
physical interpretation. The second angular direction remains weakly
determined. This is an in-sample implementation comparison, not an independent
held-out validation or a transferable guarantee.

The large native molecular SCF attempted for that example did not converge;
the successful comparison used a separately validated external wavefunction.
The native-SCF diagnosis remains a separate ongoing check. The matched GC
comparison above is complete. A separately validated signed-PDF precision
correction brings the saved GC endpoints into agreement with an independent
Cholesky/Hermite evaluator to below $7\times10^{-16}$ without changing fitted
coefficients or residual maps. A separate constrained-variance export correction
removes roundoff-negative variances in fixed directions; neither correction
turns weakly identified shape parameters into precise measurements.

Despite inexpensive IAM atomic factors, this model evaluates angular
quadrature, geometry derivatives, symmetry and rank/convergence checks.
It can therefore be substantially slower than a harmonic IAM, especially in
a weakly identified valley. No SCF is hidden inside an IAM angular-model trial; a
single-partition HAR also reuses its captured factors during refinement.

The subsequent {ref}`six-model CuCl comparison <positive-adp-cucl-comparison>`
adds the shared-U mixture and a separately identified single-axis overtone,
with matched central-slice extrema and an identical five-fold held-out test.
It reuses these full-data results; it is not a rerun of the original comparison.

Implementation provenance for this chapter is Tonto's
`native/curved_path` kernels, command, profile, covariance and artifact modules,
and lamaGOET's `adp_cloud` viewer. General ADP and NoMoRe references establish
their respective context; they do not independently validate this experimental
finite-angle model.
