# Molecular disorder HAR (experimental)

## What is available

The separate **Experimental → Molecular disorder HAR** window starts from an
explicit verified-source fit plan or continues an accepted molecular disorder
fit using the compatible private Tonto tools. It alternates complete molecular RHF densities
with joint structural/population refinements and checks an independent outer
fixed point. It does **not** alter the ordinary HAR panel, loaded CIF or normal
Tonto executable.

:::{warning}
This is not yet a general disorder job builder. The window needs a verified
initial source/fit plan or an accepted fit, with original provenance files.
It does not infer complete
molecules from a split-site CIF or import SHELXL PART/FVAR instructions.
Periodic, charged, open-shell and external-QC disorder sources are not supported
by this continuation. The ordinary partial-occupancy molecular-SCF safeguard
remains in force.
:::

## Complete configurations and linked occupancies

Let $c$ denote a complete alternative nuclear configuration. Each configuration
contains whole nuclei, a specified integer electron count, and one complete
molecular density $\rho_c$. Its probability is $p_c$, with

$$
p_c\geq 0,\qquad \sum_c p_c=1.
$$

Let $M_{ac}$ be one if full-cell site $a$ belongs to configuration $c$, and zero
otherwise. The site's crystallographic occupancy is the marginal probability

$$
q_a=\sum_c M_{ac}p_c.
$$

This $q_a$ is not a fractional nuclear charge. Within a conditional QM
calculation every included atom has occupancy one; absent alternative atoms
are omitted. The QM calculation therefore does not see the superposition of
all partially occupied nuclei in the average CIF.

For two alternative CH3 groups, one independent parameter $p$ controls the
populations:

| Sites | Occupancy | Derivative with respect to $p$ |
|---|---|---|
| C and three H in the first group | $p$ | $+1$ |
| C and three H in the second group | $1-p$ | $-1$ |
| Common atoms present in both configurations | $1$ | $0$ |

Thus eight split sites do **not** introduce eight occupancy parameters. This
is the linked-population principle familiar from a shared free variable;
it does not mean that SHELXL free-variable syntax is parsed by this route.
Several independent disorder assemblies can require several joint
configuration probabilities. Their marginal occupancies alone do not specify
correlations between the assemblies.

### Symmetry and the number of free populations

The crystallographic operations permute complete configurations as well as
atomic sites. Configurations related by an exact symmetry of the **whole**
conditional environment form an orbit $o$ of size $n_o$. The refined orbit
weight $W_o$ gives

$$
p_c=\sum_o B_{co}W_o,\qquad
B_{co}=\begin{cases}1/n_o,&c\in o,\\0,&c\notin o,\end{cases}
\qquad q=MBW.
$$

With $N_o$ allowed orbits there are $N_o-1$ independent population parameters;
the last is one minus the sum of the others. A single orbit containing two
symmetry-equivalent exclusive states fixes their probabilities at one half.
Common atoms then remain fully occupied. A local atom pair being related by
symmetry is not sufficient to reuse a density if the rest of the complete
molecule, electronic state or environment is different.

The current variable-population solver accepts only strictly interior orbit
weights. It does not clip a failed boundary solution into the allowed interval.
The one-orbit case $W_1=1$ is supported as a fixed population, not as an
estimated boundary parameter.

## Conditional partitioning and diffraction

Each complete density is partitioned separately into conditional Hirshfeld
atoms. Let $F_{a|c}(h)$ include the conditional atomic factor and its positional
phase. The coherent Bragg amplitude is assembled as

$$
F(h)=\sum_c p_c\sum_a M_{ac}\,
 T_a(h)\,[F_{a|c}(h)+F^{\mathrm{disp}}_a(h)],
\qquad I_{\mathrm{pred}}(h)=k|F(h)|^2,
$$

where $T_a$ is the supported ordinary ADP factor and the dispersive contribution
uses the same positional convention. Common atoms can have different
conditional electronic factors in different configurations. Their density
response is retained even though their total occupancy is one.

Probabilities multiply amplitudes exactly once. The code does not also multiply
the same contribution by $q_a$, does not average intensities as a substitute for
the coherent Bragg model, and does not form a quantum superposition of molecular
wavefunctions. This is an average-structure Bragg model, not a calculation of
disorder diffuse scattering or intercell correlations.

For exact whole-environment symmetry, one QM representative per orbit can be
reused by transforming all of its conditional atomic factors. For fractional
operation $(R,t)$ the implemented phase convention is

$$
F_{ga|gc}(h)=e^{2\pi i h\cdot t}F_{a|c}(R^{T}h).
$$

Changed physical geometries require new conditional densities. Geometry handoff
preserves original asymmetric-unit labels and the complete molecules' unwrapped
images; it does not choose a new atom by nearest-neighbour matching.

## Refinement and uncertainty

The current route uses signed measured $F^2$, explicit sigma weights, a profiled
intensity scale, all-position/ordinary anisotropic-ADP refinement with the native
site constraints, and the explicit origin gauge. Optional Cartesian ADP
similarity/isotropy priors have stated absolute sigmas. They are not a parser or
an exact substitute for all SHELXL restraints and hydrogen treatments.

At fixed density the target has the form

$$
S=\sum_h w_h\{k|F(h)|^2-I_h\}^2+
\sum_r\{r_r(X)/\sigma_r\}^2,
\qquad w_h=1/\sigma_{I,h}^2.
$$

Every accepted inner fit must satisfy both the undamped objective-metric and
relative-step criteria below $10^{-9}$, positive local ADPs and the rank checks.
A small damped step is not convergence. The covariance includes structural,
scale and population cross terms. If $\theta$ denotes the independent variables,

$$
C_q=J_q C_\theta J_q^T,
\qquad J_q=MB\,\frac{\partial W}{\partial\theta}.
$$

For the two-group example, all first-group occupancies have the same ESD as
$p$, all complementary occupancies have that ESD too, and their occupancy
covariance is negative across groups. Within either group it is positive.
Common sites and symmetry-fixed half occupancies have zero occupancy ESD
because these values are constrained, not separately measured.

These are **conditional-density, absolute-sigma Gaussian uncertainties**.
The current covariance does not differentiate the electronic response of a
new SCF. Weak data can give population ESDs larger than the physical interval;
the GUI reports these honestly rather than truncating them. Calibrated profile
intervals, population-boundary inference and experimental coverage are not
established by the synthetic recovery tests.

### Inner convergence is not full HAR convergence

After each accepted fit, complete densities are recalculated at the new
geometry before another fit. The outer gate requires all four changes below
$10^{-9}$: structural parameters, orbit weights, intensity scale, and every
conditional electronic atomic factor after its positional phase is removed.
For structural parameters, scale and factors it uses

$$
\Delta(a,b)=\max_i\frac{|b_i-a_i|}{\max(1,|a_i|,|b_i|)}.
$$

Structural coordinates are in bohr, ADPs in bohr squared; the factor denominator
has a one-electron floor. Orbit weights use the largest absolute change.
Conditional factors are compared separately, not averaged first to conceal
compensating changes. Identity, symmetry, electronic model, observations,
weights, priors and scale policy must remain unchanged.

## Using the molecular disorder window

1. Start lamaGOET inside Linux/WSL and open **Experimental → Molecular disorder
   HAR**. Native-Windows execution is not offered by this route.
2. Select the compatible isolated tools' `deployment.json`. The launcher checks
   installed Python tool hashes and both native endpoint hashes. It does not
   substitute the ordinary Tonto executable.
3. Choose the **Starting point**:
   - **Continue an accepted fit** takes the fit directory containing
     `workflow.json`, its numerical result and all original source/input receipts.
   - **Initial fit from verified completed QM sources** takes an explicit
     `tonto_verified_fullcell_fixed_density_fit_v1` JSON plan. Its initial
     complete conditional densities must already have passed source verification.
     This mode requires a deployment that includes `disorder_har_start.py`.
   Neither input is just a reporting CIF, a generic wavefunction file or a
   `har.json` directory. Changing the mode clears the old selection/preview.
4. Click **Verify and preview populations**. This is read-only: it verifies
   source provenance and model identity without starting an SCF or fit.
   Accepted fits also undergo native symmetry/covariance verification and show
   conditional ESDs. Initial plans show **starting values, not fitted estimates**,
   with no ESDs or claim of structural rank. Orbit populations are distinct from
   their linked site occupancies; initial-plan sites are explicitly full-cell
   sites, while an accepted-fit preview lists the asymmetric unit.
5. Choose a new, nonexistent result directory outside the accepted input and
   deployment. Set finite cycle, per-source, per-fit and whole-job time bounds.
   Confirm that this explicit complete-molecule model is intended, then start.
   Initial mode reuses the completed source densities for the first joint fit;
   only after that fit is accepted does it enter the outer QM/refinement loop.
6. Monitor the recorded status. **Stop this continuation** terminates only this
   launcher's private process group and retains its logs. It does not stop
   unrelated ordinary HAR calculations. Keep the window open while it runs.

Current ordinary GUI options do not override the accepted ensemble's method,
weights, atom selection, priors or geometry. Such changes need a newly validated
initial model, not an undocumented change halfway through a continuation.

## Records, bounded stops and restarts

The new directory retains `job.json` and `process.log`; `HAR/har.json` is the
native outer status for continuation. Initial mode instead retains
`initial-HAR/start.json`, `initial-HAR/initial-fit/` and
`initial-HAR/HAR/har.json`. `job.json` identifies the authoritative record.
Per-cycle source receipts, accepted fits and outer certificates are retained.
Only `converged_complete_molecular_disorder_HAR` with
`self_consistent_HAR=true` and successful process completion is accepted by the
launcher. A cycle limit, timeout, interrupted process, failed SCF or missing
record is not success.

An exclusive seed lock prevents a second continuation from repeating the same
run. Initial mode similarly retains a `.initial-har.lock` sidecar beside the
generated input plan, including after failure; the plan contents and original
CIF are not changed. The first fit must pass before any new source cycle starts.
Changed input provenance or executable hashes are rejected at that handoff.
To continue a genuinely bounded, unfinished calculation, first inspect its
records and select its **last accepted fit** as the new seed, with a fresh
output directory. Do not delete locks, edit acceptance flags, or reuse an
incomplete source family. The previous bounded/failed record is retained.

## Retained validation and remaining gates

The native molecular implementation was validated on synthetic complete NH3
alternatives, not claimed as an experimental disorder result:

- A resolved 40:60 two-orbit case with 2196 reflections reached the unchanged
  outer criteria after 35 cycles, with known-position error $1.70\times10^{-9}$ Å,
  population error $2.58\times10^{-9}$ and ADP error $2.51\times10^{-10}$ Å².
  Its initial 20-cycle stop remains recorded as not converged; only new cycles
  were run on continuation.
- A mirror-site case converged in 13 cycles, retaining native special-position
  constraints, common-site occupancy one and fixed half occupancies for the
  exclusive pair. Final states and full covariances also passed independent
  zero-step IEEE-debug certification, without repeating their refinements.
- Explicit CH3-group controls check the one-parameter linkage and covariance,
  and the symmetry-fixed limit. An earlier weak, low-resolution test remains
  not converged; its very large population ESDs are not a passing reference.
- GUI lifecycle tests check provenance failures, duplicate seeds, output
  protection, authoritative status, timeouts and previewed linked populations.
  Read-only previews are checked against both saved native examples.
- Initial-plan lifecycle tests distinguish starting populations from fitted
  ESDs, reject input changes before outer cycling, and preserve an accepted
  first fit if a later step fails. They do not repeat the completed QM sources
  or constitute a new experimental validation.

Still required are the initial-model/group-building GUI, matched experimental
restrained comparisons, broader electronic-source support and appropriate
population-boundary uncertainty treatment. The application does not convert a
numerical fixed point or reduced residual into proof of a microscopic disorder
mechanism. No confidential experimental structures accompany these examples.
