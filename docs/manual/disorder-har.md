# Molecular disorder HAR (experimental)

## What is available

The separate **Experimental → Molecular disorder HAR** window can prepare
explicit configuration recipes, calculate their initial sources and start HAR,
start from a verified-source fit plan, or
continue an accepted molecular disorder
fit using the compatible private Tonto tools. It alternates complete molecular RHF densities
with joint structural/population refinements and checks an independent outer
fixed point. It does **not** alter the ordinary HAR panel, loaded CIF or normal
Tonto executable.

:::{warning}
An explicit configuration recipe is required. You can create one from a
CIF in the preparation window, but must specify the complete configurations
and review the molecular images. Starting HAR accepts a completed preparation,
a verified initial source/fit plan or an accepted fit, with original provenance
files. A preparation alone does not certify a QM density.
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

### What the site occupancies determine

After input preparation and when reopening prepared inputs, lamaGOET
reports how many independent combinations of orbit populations the CIF site
occupancies constrain **for the specified states**. Write $C=MB$. Eliminating
the last weight gives the site-occupancy derivatives

$$
J_{ao}=C_{ao}-C_{aN_o},\qquad o=1,\ldots,N_o-1.
$$

The displayed count is the rank of $J$. To calculate it exactly, lamaGOET
multiplies each column by $n_o n_{N_o}$ and eliminates integer rows.
No diffraction fit is involved. If symmetry fixes all populations there are
no free weights to check.

For example, two groups with alternatives A and B can have states AA, AB,
BA and BB. If symmetry exchanges AB and BA, there are three orbit weights
and two free parameters. Each group has A occupancy
$W_{AA}+W_{AB/BA}/2$. Thus the occupancies constrain only one of the two
parameters. A warning means that different joint populations give the same
site occupancies. Check which states can coexist; do not remove a state
just to make the warning disappear. The conditional electronic densities
may still distinguish those populations in the measured intensities.
Conversely, a full count is not a guarantee of precise fitted populations.

### Complete-state probabilities

In **Verify and preview populations**, the orbit weight is the **sum**
over the complete states related by symmetry. The state numbers follow the
input order (starting at 1). For each state $c$ in orbit $o$, the probability
is $P_c=W_o/n_o$. In an accepted fit its conditional standard uncertainty is
$\sigma(P_c)=\sigma(W_o)/n_o$. Symmetry copies are not independent samples.
The display reads the propagated state covariance and checks it against
this relation. Before a fit, the preview shows starting values only.

For the example above, write $p=P_{AA}+P_{AB}$ and
$t=P_{AB}=P_{BA}$. The four probabilities are $p-t,t,t,1-p-t$.
For instance, if $p=0.6$ and $t=0.2$, the mixed orbit has weight 0.4,
but each mixed state has probability 0.2. Choosing $t=p(1-p)$ as a
start does not impose independence during refinement. With only AA and
BB admitted, there is no mixed-state parameter.

The current preparation verifier rebuilds the orbit map from the symmetry
operations and the complete-state membership. It compares the preview,
the fit plan and each representative source before calculating a density.
The finite molecule must use its declared **unwrapped** coordinates: moving
one atom by a unit cell preserves its diffraction phase but can break a
molecular bond. Older deployments may only display starting orbit totals.
Neither preview proves that the diffraction data resolve a joint population.

Large general-group preparations use the same observed reflections. When
the symmetry-expanded electronic data exceed ten million complex values,
use a deployment with `measured_bridge_supported`. It verifies complete
reciprocal orbits, including Friedel mates, before passing just the observed
indices to the fit. All conditional factors still enter the outer convergence
check. Each expanded state and the measured array must separately fit the
ten-million-value limit. Allow up to 512 MiB of temporary storage per
expanded assembly, with two assemblies needed for an outer comparison.
This storage limit is separate from the memory and disk space needed for
the QM calculation, least squares and results.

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

The molecular route uses signed measured $F^2$, sigma weights by default, a profiled
intensity scale, all-position/ordinary anisotropic-ADP refinement with the native
site constraints, and the explicit origin gauge. Optional Cartesian ADP
similarity/isotropy priors have stated absolute sigmas. They are not a parser or
an exact substitute for all SHELXL restraints and hydrogen treatments.

With fixed electronic densities, the default experimental weights and no
extinction correction, the target is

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

The standard uncertainties are **conditional on the electronic densities and
the final weights**. Only the default inverse-variance weights correspond
directly to the experimental intensity uncertainties. With SHELXL weights,
the covariance treats the final weights as fixed. Neither calculation
includes the response of the electronic densities to another SCF.
Weak data can give population ESDs larger than the physical interval;
the GUI reports these honestly rather than truncating them. Calibrated profile
intervals, population-boundary inference and experimental coverage are not
established by the synthetic recovery tests.

### Optional SHELXL weights and isotropic extinction

In **New disorder recipe from CIF**, choose **SHELXL weights** and enter
the two numbers $a,b$ or all six $a,b,c,d,e,f$ from the final refinement
instructions. Do not copy a proposed next-cycle WGHT unless you mean to
change the fit. Two numbers imply $c=d=e=0,\ f=1/3$. **Refine extinction**
adds one coefficient $x$; enter its starting value. Either option works
separately, with or without riding groups. Neither changes the molecular SCFs.

Use one merged list of signed intensities and their original standard
uncertainties. Confirm that extinction has not already been removed from
either column. In particular, a SHELXL LIST 4 file from a refinement with
EXTI can contain **corrected observations**. Verify the source; do not
apply EXTI twice. If including dispersion, retain both CIF anomalous
coefficients for every element, including explicit zeros. This requirement
also applies with the default weights and extinction switched off. The
workflow checks the table during preparation and compares it with the
next geometry before starting a new SCF. Missing values are not zeros.
With **Include dispersion** off, the original CIF is kept intact, but
unused coefficients are omitted from the result and next-cycle CIFs.

Check the preview before submitting a job. It shows the dispersion setting,
wavelength, weighting scheme and extinction setting. For a new fit the
extinction value is a **starting value**. After an accepted fit, the
preview shows the fitted coefficient and, when available, its conditional
standard uncertainty. This is not a test of convergence of the outer HAR.

First sum the complex amplitudes of all atoms and configurations. With
$S_h=|F_h|^2$, wavelength in Å and $k$ the **intensity** scale, substitute
the following prediction for $k|F_h|^2$ in the objective above:

$$
Y_h=\frac{k S_h}{\sqrt{1+0.001\,x\,S_h\lambda^3/\sin(2\theta_h)}}.
$$

With $s=\sin\theta/\lambda$ in Å⁻¹, form $P=f\max(I_h,0)+(1-f)Y_h$.
The weight on the measured scale is

$$
w_h=\frac{Q}{\sigma_{I,h}^2+(aP)^2+k bP+k^2(d+es)}.
$$

Here $Q=1$ for $c=0$, $\exp(cs^2)$ for $c>0$, or $1-\exp(cs^2)$
for $c<0$. The residual still uses **signed** $I_h$. Each trial and
its starting structure use identical weights. The weights are refreshed
from accepted predictions; the maximum relative inconsistency must be
below $10^{-8}$ in addition to both undamped tests. For EXTI the
covariance includes the coefficient and its cross terms. A negative
trial is rejected, and a solution at zero is not certified as an interior
fit. These local uncertainties condition on the final weights and density.
The FCF includes extinction and scale once; the next cycle starts with
the accepted extinction coefficient. The outer convergence checks also
include changes in fitted extinction and in iterated weights when active.

Before the next SCF, the runner checks the proposed fit against the last
accepted one. The measured intensities and uncertainties must be unchanged.
The next fit must carry forward the accepted configuration populations and
extinction coefficient, along with the weighting, restraint and riding-H
settings. To change the model, prepare a new calculation instead of editing
a generated cycle.

### Inner convergence is not full HAR convergence

After each accepted fit, complete densities are recalculated at the new
geometry before another fit. The outer gate requires all applicable changes below
$10^{-9}$: structural parameters, orbit weights, intensity scale, and every
conditional electronic atomic factor after its positional phase is removed.
For structural parameters, scale, factors and a refined extinction coefficient it uses

$$
\Delta(a,b)=\max_i\frac{|b_i-a_i|}{\max(1,|a_i|,|b_i|)}.
$$

Structural coordinates are in bohr, ADPs in bohr squared; the factor denominator
has a one-electron floor. Orbit weights use the largest absolute change.
Conditional factors are compared separately, not averaged first to conceal
compensating changes. With SHELXL weights, the outer test also requires
$\max_h |w_h^{\mathrm{new}}/w_h^{\mathrm{old}}-1|<10^{-9}$. The numerical
weights can change as the prediction changes. The weighting formula and
its coefficients, observations, atom identities, symmetry, electronic model,
priors and scale policy must remain unchanged.

Two synthetic 726-reflection tests with AFIX 33 riding hydrogens reached
the outer criterion on cycle five. One continued an accepted fit with
dispersion on. The other started with verified densities, a negative
observation, all six weight terms, ISOR restraints and dispersion off.
Both refined extinction. These tests check the calculation and transfer
of parameters between cycles; they do not show that experimental data
can determine a particular extinction coefficient or disorder population.

## Using the molecular disorder window

### Preparing explicit configuration inputs

The **Prepare explicit configuration inputs… (no SCF)** button opens a separate
input-only dialog. Select the validated `deployment.json`, an explicit recipe
JSON file, and a new preparation directory whose parent already exists. Confirm
that the recipe describes the intended complete molecules and group correlations,
then click **Prepare input files only**. The loaded main-job CIF and settings
are not changed. No SCF or refinement is launched by this button.

Two existing native recipe schemas are supported:

- `tonto_explicit_P1_disorder_group_job_v1`: one P1 assembly whose common and
  alternative groups are explicitly recorded in the input CIF.
- `tonto_explicit_general_disorder_groups_v1`: explicit unwrapped full-cell
  sites, assemblies, complete joint choices and probabilities. This includes
  symmetry-exclusive configurations and several assemblies, without assuming
  their statistical independence.

These are recipes for complete configurations, not arbitrary CIFs, reporting
CIFs, SHELXL instruction files, or initial fit plans. Preparation calls the
validated native Python preparer and preserves its original-label, symmetry,
occupancy, whole-molecule and integer-electron checks. Explicit geometry-responsive
riding groups are retained. Unsupported fixed-reference outer-HAR riding is
rejected before preparation; DELU is not enabled by this interface.

The summary reports the number of complete states and distinct QM representatives,
integer electron counts, starting orbit weights and independent population count.
Symmetry-related exclusive states can therefore give two states but only one QM
representative and no free population. These are **input counts and starting
values**, not refined populations, ESDs, rank verification or molecular-completeness
proof. A human still has to specify a chemically meaningful complete model.

The output retains `preparation.json`, the hash-checked GUI receipt
`gui-preparation.json`, original CIF/reflection copies, the prepared `source-run/`
and future `fit-plan.json`. The source family is explicitly **not run or verified**.
With a compatible prepared-source HAR deployment, **Use prepared inputs for HAR…**
transfers its directory to the parent window. This button does **not** start a
calculation: verify the preview, choose a new result directory and explicitly
confirm in the parent window before starting. Closing the preparation dialog
without that button leaves the parent selection unchanged.

The prepared mode runs an untouched source family once, verifies every required
complete density, and then starts the initial joint fit and outer HAR. If all
sources have already passed native verification, it reuses them instead. An
active, partial or failed family is refused, not silently restarted. Legacy
deployments retain input-only preparation: use their bounded
`disorder_sources.py run` interface and verified initial-fit mode, or select a
new compatible deployment. Do not launch a second equivalent family. Reuse
requires verified identity and geometry, not simply a similar filename. Existing
result directories are refused, and partial outputs remain for inspection.
The group editor can change explicit membership and joint probabilities in
an existing general recipe. To start without a recipe, use the CIF workflow below.

### Starting a disorder recipe from a CIF

In **Experimental → Molecular disorder HAR → Prepare explicit configuration
inputs… (no SCF)**, select **New disorder recipe from CIF…**. This creates
a new general recipe, not a density or an accepted fit.

1. Choose a structural CIF and a separate list of unique, whitespace-separated
   `h k l I sigma(I)` records. Keep signed intensities and positive standard
   uncertainties; omit the `0 0 0` terminator. Use one structural block with
   explicit symmetry operations, element symbols, fractional coordinates and
   physical site occupancies. This is a molecular RHF route, not a model of a
   periodic disordered solid.
2. Enter a basis name available in Tonto. Supply the wavelength in Å or
   leave it blank to use the single CIF wavelength. Review dispersion and
   the inner iteration limit. The new recipe starts with a fitted scale,
   sigma-weighted intensities, site-constrained positions and anisotropic
   ADPs. It starts **without** riding H or restraints.
3. Select **Review sites and states…**. The table keeps original labels and
   gives a unique suffix only to new symmetry images. Operations that leave
   a site in place modulo a lattice translation do not add a second atom.
   **ASU** and **Operation** identify the source of each row. **CIF q**
   is the occupancy per physical site, not divided by the site multiplicity.
4. **Shift a b c** adds three integers to the displayed fractional coordinates
   to choose an unwrapped molecular image. For example, `0 -1 0` subtracts
   one cell along b. Do not change images merely to place every atom in
   the unit cell. The program does not guess which neighbours form a molecule.
5. Fill in **Assembly** and **Group** and update the state-table columns.
   Leave both blank only for common atoms. In P1, explicit ordinary CIF
   assembly/group pairs can prefill rows. A single unambiguous assembly can
   also suggest probabilities from consistent occupancies. For several
   assemblies specify the joint states yourself. With nontrivial symmetry,
   review the CIF tags and assign the full-site rows explicitly.

For example, if a half-occupied H and its mirror mate are mutually exclusive,
give both the same assembly and use groups `p` and `m`. Add states choosing
`p` and `m` at 0.5 each. Keep all shared atoms common. If the **entire** states
are mirror-related, native preparation reports two configurations, one QM
representative and no free population. An unrelated pair in P1 instead
has one free population and its complement. Equal occupancies by themselves
do not establish the mirror relationship.

Confirm the complete neutral molecules, images and correlations, then save
a new recipe. Saving checks group marginals against the CIF, equal composition
and even electron counts. These checks cannot establish a singlet ground
state or chemical completeness. If required, use **Riding / restraints**
on this recipe and select the edited copy before **Prepare input files only**.
The native tools check the symmetry of the complete states and the unwrapped
images. Inspect that summary before proceeding to HAR. Neither initial
populations nor conditional electron counts are a refinement result.

### Editing groups and joint populations

In the input-preparation window, **Edit explicit groups and joint populations…**
opens an input-only editor. Choose **Load general recipe…** to load
`tonto_explicit_general_disorder_groups_v1`. This editor does not reinterpret a
CIF, an implicit P1-group recipe, a SHELXL file or a fitted result as that schema.

The first table lists every explicit full-site label, atomic number and
unwrapped fractional position. These three fields are read-only. The coordinate
display is shortened for readability; saving retains the original full-precision
values. Enter an **Assembly** and **Group** for an alternative site. Leave both
blank for a common atom present in every configuration. An entire CH3 group can
therefore share one pair of identifiers rather than four independent populations.
Atom identity, positions, image definitions, riding constraints and restraints
are preserved; they are not reconstructed from the edited groups.

The second table specifies **complete joint states**: one group choice in every
assembly, followed by its probability. Add or remove states explicitly. Use
**Update state-table assembly columns (preserve choices)** after changing the
assembly list. Removing or renaming an assembly cannot silently discard existing
choices: clear those cells explicitly first, then supply the new choices. Empty,
unknown or duplicate states are rejected at saving. Probabilities must be finite,
strictly between zero and one, and sum to one; the editor never normalizes them.
Every declared group must occur in at least one state. Missing combinations are
not generated and do not imply independent assemblies.

For example, two binary assemblies can have the explicit joint probabilities
$(0.35,0.15,0.15,0.35)$ for states $(a,a),(a,b),(b,a),(b,b)$. Each assembly has
half-occupied alternatives, but their choices are correlated. Changing these to
$(0.40,0.10,0.10,0.40)$ retains those marginals while changing the correlation.
The native symmetry calculation, not the table size, determines the number of
independent population parameters. Two symmetry-equivalent exclusive states may
have fixed half probabilities and no free population parameter.

Confirm the intended complete model and select **Save new recipe and return to
preparation…**. Existing files are refused. Input CIF and reflection paths are
made absolute so they still refer to the same files when the new recipe is saved
elsewhere. Changed source recipes or referenced inputs require reloading. The
saved file is **not yet a validated preparation or density**. The parent clears
any earlier acceptance/confirmation and does not start a calculation.

Next select the validated deployment, confirm the model again, and click
**Prepare input files only**. Native checks still enforce site and whole-state
symmetry, original CIF occupancies, composition, integer electrons and coexistence
of riding-group references. A changed marginal inconsistent with the original CIF
is refused; the editor does not silently rewrite that CIF. Chemically complete,
neutral finite RHF molecules still require explicit confirmation. This facility
does not enable periodic disorder, charge/spin inference, automatic molecular
growing, or an unrestricted set of SHELXL AFIX/restraint codes.

### Linking whole PARTs and excluding symmetry mates

Select **Link whole PARTs…** from the CIF site review or the general group
editor. Each row contains **two alternatives**, never two parts that coexist.
Put the blocks that should occur together in the **same column** across
rows. Use the exact expanded site labels, separated by spaces or commas.
Include all the partially occupied atoms of each block, including its riding
H atoms. Fully occupied sites are already common. PART names are local
identifiers in the recipe, not commands read from a SHELXL file.

| Assembly | Left PART | Left sites | Right PART | Right sites |
|---|---|---|---|---|
| End1 | 1 | C1A H1A H2A H3A | 2 | C1B H1B H2B H3B |
| End2 | 3 | O2A H4A | 4 | O2B H4B |

This example links **PARTs 1 and 3** and **PARTs 2 and 4**. Only those two
complete states are proposed. At general positions one free population $p$
controls the entire left column, and the right column has $1-p$.
The starting populations must reproduce every physical site occupancy.

- **Ordinary CIF groups (AA / BB)** suggests two blocks per assembly and
  symmetry operation when the CIF supplies ordinary binary group tags.
  Check the order. Matching labels across images is a hypothesis, not a
  determination of the correlation.
- **Exclusive symmetry mates** proposes one row per split ASU site with
  exactly two half-occupied images. For example, put `A` opposite `A_s2`
  and `B` opposite `B_s2`. Use **Swap** on the B row to obtain
  $AB'$ and $A'B$. Neither state contains $AA'$ or $BB'$. If symmetry
  exchanges the complete states, there is one QM representative and
  **no free population**. An image fixed by symmetry is not a second site.
- **Include both mixed states** is an alternative for two binary rows with
  the same left-hand occupancy. Enter the probability $t$ of **each**
  mixed state, with $0<t<\min(p,1-p)$. The four starting weights are
  $p-t,t,t,1-p-t$. The native fit varies symmetry-allowed orbit populations;
  it does not impose independence or hold $t$ fixed.

The [IUCr disorder group definition](https://www.iucr.org/__data/iucr/cifdic_html/1/cif_core.dic/Iatom_site_disorder_group.html)
uses a minus sign for disorder about a special position. For a minus-tagged
CIF site with just two physical images, general preparation rejects simultaneous
occupation. With larger orbits, define the local alternatives explicitly:
other copies of a group need not be excluded. A negative
[SHELXL PART](https://shelx.uni-goettingen.de/shelxl_html.php) affects automatic
bonding and special-position constraints; it does not list complete molecular
states. These are not imported NoSpherA2 instructions; compare the
[NoSpherA2 disorder settings](https://www.olexsys.org/olex2/docs/nosphera2/settings/).

Review the displayed state memberships, confirm replacement and select
**Apply to draft**. This replaces the assignments and state table, not the
lattice shifts, riding references or restraints. Check that the chosen parent
and reference atoms still exist together whenever each riding group is present.
Confirm again, save a new recipe and run **Prepare input files only** before
any QM step. Use the full tables for more than two alternatives or unequal
mixed probabilities.

### Starting or continuing HAR from verified sources

1. Start lamaGOET inside Linux/WSL and open **Experimental → Molecular disorder
   HAR**. Native-Windows execution is not offered by this route.
2. Select the compatible isolated tools' `deployment.json`. The launcher checks
   installed Python tool hashes and both native endpoint hashes. It does not
   substitute the ordinary Tonto executable.
3. Choose the **Starting point**:
   - **Continue an accepted fit** takes the fit directory containing
     `workflow.json`, its numerical result and all original source/input receipts.
   - **Initial fit from verified completed QM sources** takes an explicit
     V1/V2 fixed-density or V3 explicit riding-H JSON plan. Its initial
     complete conditional densities must already have passed source verification.
     This mode requires a deployment that includes `disorder_har_start.py`.
   - **Prepared configurations (calculate/reuse sources)** takes a completed
     native preparation directory containing `preparation.json`. It requires
     `prepared_plan_supported=true` in the validated deployment and its
     hash-checked `disorder_prepared_har.py` controller.
   None of these inputs is just a reporting CIF, a generic wavefunction file or a
   `har.json` directory. Changing the mode clears the old selection/preview.
4. Click **Verify and preview populations**. This is read-only: it verifies
   source provenance and model identity without starting an SCF or fit.
   Accepted fits also undergo native symmetry/covariance verification and show
   conditional ESDs. Initial plans show **starting values, not fitted estimates**,
   with no ESDs or claim of structural rank. Orbit populations are distinct from
   their linked site occupancies; initial-plan sites are explicitly full-cell
   sites, while an accepted-fit preview lists the asymmetric unit.
   Prepared mode instead shows QM representative counts, integer electron counts
   and starting orbit weights, with an explicit **not run** or **verified reuse**
   status. It does not invent fitted values, ESDs or a structural-rank certificate.
5. Choose a new, nonexistent result directory outside the accepted input and
   deployment. Set the maximum number of additional HAR cycles. The GUI imposes
   no elapsed-time limit on a configuration SCF, a fit or the whole job.
   Use **Stop this continuation** to interrupt it. Convergence criteria,
   cycle limits and memory safeguards still apply. Use matching disorder
   tools: older integer-only launchers cannot accept the new `none` setting.
   Confirm that this explicit complete-molecule model is intended, then start.
   Initial mode reuses the completed source densities for the first joint fit;
   only after that fit is accepted does it enter the outer QM/refinement loop.
   Prepared mode calculates unrun initial sources first; verified completed
   sources are not repeated. Changed-geometry sources are still calculated
   during the subsequent outer HAR cycles.
6. Monitor the recorded status. **Stop this continuation** terminates only this
   launcher's private process group and retains its logs. It does not stop
   unrelated ordinary HAR calculations. Keep the window open while it runs.

Current ordinary GUI options do not override the accepted ensemble's method,
weights, atom selection, priors or geometry. Such changes need a newly validated
initial model, not an undocumented change halfway through a continuation.

## Explicit riding-H groups in molecular disorder HAR

Use the compatible riding-H deployment and an explicit
`tonto_verified_fullcell_riding_fixed_density_fit_v3` plan. It must declare
`explicit_riding_groups_with_native_site_constraints` and a `riding` object
with the model, every full-site source image, groups, and angles. The experimental
window reports the selected model and number of groups in its verified preview.
This is not an automatic AFIX/PART interpreter or a change to the ordinary HAR
panel. A reporting CIF alone cannot reconstruct the configuration model.

For complete HAR use `geometry_response`: each H position follows its parent
and the explicitly selected coexisting neighbours as they refine. Bond lengths
and H/parent Uiso multipliers are explicit inputs. Supported geometry kinds are
tertiary H (1), methylene (2), external-bisector H (4), terminal planar
two-H (9, mode 3), linear acetylenic C-H
(16, mode 3), and rotating methyl (13, mode 7). Native special-position constraints
may remove a rotation. A group may
not use a neighbour belonging only to an incompatible alternative configuration.
The methyl azimuth is implicit in the geometry; it is not duplicated as another
torsion parameter. Nonrotating methyl geometry-response (13/3) is not supported.
The isolated `fixed_reference` numerical model is not accepted for outer HAR.

The H thermal constraint is

$$
U_{\mathrm{iso},H}=m_H\,\frac{\operatorname{tr}U_{\mathrm{parent,Cart}}}{3}.
$$

Its ESD is propagated from the **same joint constrained covariance** as the
parent, geometry, group populations and scale, including cross terms. It is
not an independent H Uiso variable. For a group population $p$, all its atoms
still share $p$, and the complementary group shares $1-p$; riding constraints
do not introduce separate occupancy parameters.

`site_images` contains integer lattice translations relative to the verified
**source-bridge** fractional positions. These are not Cartesian displacements
or indices of whichever representatives a later CIF reader wraps into the cell.
The native handoff checks and applies the exact integer representative change,
preserving atom identity and finite bond geometry across cycles.

Riding-H CIF output uses Uiso with propagated ESDs and includes the explicit
group/model/image metadata. Model-aware FCF files use the actual ensemble
factors. The exact numerical snapshot is `accepted-riding.json`; its byte-copy
restart and all source receipts must be retained. An accepted inner snapshot
does not establish source-QM validity or full HAR convergence: those are checked
separately by `workflow.json` and the outer certificate.

The integrated workflow supports sigma or SHELXL $F^2$ weights and explicitly declared
SIMU/ISOR or Cartesian ADP priors. It has not established full SHELXL equivalence,
matched DELU normalization, automatic group inference or population-boundary
uncertainties. No periodic, open-shell, charged or external-QC disorder sources
are enabled by this addition.

## Riding / restraints table

The **Riding / restraints** tab inventories the atoms with attached H atoms.
**Read loaded CIF** uses explicit AFIX blocks from an embedded `_shelx_res_file`
when present. Identity/geometry discrepancies are reported. Without an explicit
block, connectivity is a suggestion only; it does not silently activate AFIX or
construct disorder parts. Includes, HFIX expansion and executable instructions
in embedded text are not followed.

The AFIX table contains the parent, H labels, `mn` code, defining heavy
neighbours, X-H length and H/parent Uiso multiplier. In SHELXL notation, `m`
specifies geometry and `n` the refinement mode. This molecular route currently
implements **13, 23, 33, 43, 93, 137, 147 and 163**, not just methyl, but **not every SHELXL code**.
Other codes remain visible for inspection and are refused if selected for
activation. Heavy-atom rigid-group codes are not reinterpreted as H riding.

**AFIX 33** gives a staggered methyl group with no adjustable torsion.
Use a deployment listing 33 in its supported AFIX codes. Select the methyl
carbon C as parent and supply three existing H labels. Under **Heavy references**
enter **X first, Y second**: X is bonded to C, and X–Y is the shortest other
bond from X in the selected configuration, as in the
[SHELXL AFIX definition](https://shelx.uni-goettingen.de/shelxl_html.php).
Supply the C–H length and H/parent Uiso multiplier. The program retains the
specified reference identities; it does not search for or switch the shortest
bond. Both heavy references must coexist with the methyl group.

For unwrapped positions $c,x,y$, let $e=(c-x)/\lVert c-x\rVert$ and let $t$
be the **negative** unit projection of $y-x$ onto the plane normal to $e$.
The three H positions, with $\theta_j=2\pi j/3$ for $j=0,1,2$, are

$$
h_j=c+\frac{l}{3}\left[e+\sqrt{8}
  \left(t\cos\theta_j+(e\times t)\sin\theta_j\right)\right].
$$

One H therefore lies opposite Y when viewed down X–C. All six assignments
of H labels are compared to the supplied coordinates. A tie, a collinear
reference or incompatible site symmetry stops the calculation. The native
model differentiates the geometry with respect to C, X and Y in each trial;
it is not a parent-only translation. Use **137** for a rotating methyl with
an existing H direction instead. Code 33 cannot be used without a suitable Y.

**AFIX 93** defines a terminal planar $X=CH_2$ or $X=NH_2^+$ group, following
the geometry described in the [SHELXL AFIX manual](https://shelx.uni-goettingen.de/shelxl_html.php).
Select the terminal C or N as **Parent** and its two distinct H labels. The
**Heavy references** column is ordered: first the bonded atom $X$, then a
substituent $Y$ on $X$ that defines the plane. The second reference is **not**
another bond to the terminal parent. Neither the nearest substituent, formal
charge nor complete disorder configurations are inferred from code 93.
All selected atoms must coexist in each complete state containing the H pair.

With explicit unwrapped Cartesian positions $c,x,y$, define

$$
e=\frac{x-c}{\lVert x-c\rVert},\qquad
t=\frac{(y-c)-e[e\cdot(y-c)]}{\lVert(y-c)-e[e\cdot(y-c)]\rVert},\qquad
h_{\pm}=c+l\left(-\tfrac12e\pm\tfrac{\sqrt3}{2}t\right).
$$

This fixes the three angles at the terminal parent to $120^\circ$ and uses the
explicit X-H length $l$ and H/parent Uiso multiplier. The closest unique H-label
assignment is retained; ambiguous assignments, coincident or collinear
references, incompatible site symmetry and noncoexisting atoms are rejected.
The full response to both reference coordinates enters the constraint Jacobian
and joint covariance. This differs from SHELXL's within-cycle parent-only
riding shift: the geometry responds during each native trial. No independent
H-position or bond-length parameter is added; codes 94, 97 and 98 are not
enabled. Tests cover analytical derivatives, synthetic recovery, complementary
populations, DFIX/SADI and serialized covariance at general, inversion and
mirror positions. They do not establish a new experimental result or a
separate complete-HAR benchmark for 93. Use a deployment explicitly supporting
93; older deployments must reject it.

**AFIX 147** is a rotating hydroxyl group. Enter the oxygen as **Parent**,
one existing H label and one bonded heavy reference $X$. Enter the O-H length
$l$ and the H/parent Uiso multiplier explicitly. The current O-H direction
sets the initial rotation; there is no search for a hydrogen-bond acceptor or
a peak in a difference map.

For unwrapped Cartesian positions $o,x,h$, define the outward unit vector
$e=(o-x)/\lVert o-x\rVert$ and the projection $p=(h-o)-e[e\cdot(h-o)]$.
Tonto updates the H position to

$
h'=o+l\left(\frac{e}{3}+\frac{\sqrt{8}}{3}\frac{p}{\lVert p\rVert}\right).
$

Thus $\cos\angle XOH=-1/3$. The geometry-response model carries the
derivatives with respect to all three positions. The H direction supplies
one rotational degree of freedom before site constraints, not an additional
independent angle. For example, a mirror containing all three sites can
remove that freedom. A missing transverse direction, a non-oxygen parent or
a reference absent from a state containing H is rejected. This is not AFIX 83
and does not refine the O-H length.

**AFIX 163** is linear acetylenic C-H with a fixed, explicitly supplied bond
length and a linked H/parent Uiso multiplier. It requires a carbon parent and
one explicit coexisting heavy neighbour. For their unwrapped Cartesian
positions $x_C,x_N$, the H coordinate is

$$
x_H=x_C-l\,\frac{x_N-x_C}{\lVert x_N-x_C\rVert}.
$$

The direction responds to both heavy-atom positions during refinement; it is
not a frozen vector and adds no independent H-position parameter. Its full
geometric derivative enters the shared constraint Jacobian and covariance.
Explicit lattice images and site symmetry are retained. A coincident neighbour,
incompatible geometry or non-carbon parent is rejected. This does not activate
bond-length refinement (164), arbitrary rotating linear groups or missing-H
generation. Validation includes synthetic recovery and independent covariance
and artifact checks at general, inversion and mirror positions; it is not a
new experimental refinement or a separate complete-HAR benchmark for 163.

The second table has a restraint dropdown, value/sigma boxes and multiple atom
labels. Explicit DFIX, DANG and SADI can be applied from imported rows. Other imported SHELXL cards are
retained with their original text for inspection; they are not silently converted.
DFIX's value is a positive fixed distance in Angstrom and its sigma is in
Angstrom. SADI has no target value: leave that box empty and enter its distance
sigma. Consecutive labels form pairs, for example `C1 H1 C2 H2`. The default
SHELXL distance sigma is 0.02 Angstrom; an unambiguous embedded DEFS value is
shown. **DANG** uses the same fixed-distance equation as DFIX but normally
connects the two endpoints of a 1,3 path. Enter a **distance in Å, not an
angle in degrees**. For example, `DANG 1.96 C1 H0` restrains C1 to H0;
the intervening oxygen is not listed. With no explicit sigma, an imported
DANG uses twice the first DEFS value (0.04 Å by default). The new manual
row starts at 0.04 Å. The exported CIF keeps the DANG label. Do not duplicate
a fixed pair under both names. See the [SHELXL DANG and DEFS instructions](https://shelx.uni-goettingen.de/shelxl_html.php).

FVAR-encoded targets, negative antibump DFIX, EQIV/residue/wildcard
expansion, SAME and overlapping SADI groups are not implemented here.

1. Read the CIF and review the imported definitions. For unsupported imported
   syntax, create a new explicit row rather than assuming its meaning.
   A difference in letter case is accepted only for unambiguous labels,
   with the original CIF spelling retained. For unverified AFIX rows (including
   a parent or H coordinate mismatch), **Use** is disabled. Inspect the geometry
   and use **Add explicit riding group** for a new definition if appropriate.
   The CIF in the recipe must match the one used to import selected rows.
   Reload a changed recipe before applying table edits.
2. Load an **explicit molecular-disorder preparation recipe**. Its complete
   configurations, chemical populations and source-image definitions remain
   authoritative. A CIF/AFIX table alone cannot establish complete molecules.
3. Check **Use** for the AFIX groups or supported restraint rows to change. New distance
   pairs use the **ASU coordinates as written**, with zero lattice translations;
   there is no nearest-bond search. Previously explicit recipe images are retained.
4. **Apply to new recipe** writes a new file without overwriting the old recipe
   or modifying a running job. Checked distance rows replace that recipe's
   distance list; if none is checked, the previous distance list is preserved.
   By default AFIX edits must match existing explicit groups. **Save table** saves an
   inventory only, not an active refinement or a successful result.
5. In **Experimental molecular disorder**, choose the compatible validated
   deployment and prepare/inspect the new recipe before starting HAR. Older
   deployments reject the new fields; they do not silently ignore restraints.

The tab scrolls when necessary and the viewer divider remains manually resizable.
These controls do not change the separate ordinary HAR riding option.

### Adding an explicit riding group

For a **general full-site configuration recipe**, **Add explicit riding group**
adds an unchecked table row. Enter the parent, H labels, AFIX code, defining
heavy neighbours, bond length and Uiso multiplier. Check **Use** and explicitly
enable **Allow new full-site groups in a general recipe** before applying it.
All labels must already exist as unique full-site identities in that recipe;
an ASU label is not silently mapped to an unspecified symmetry partner.

This operation adds a constraint definition, **not atoms, disorder parts or
configurations**. The original full-site coordinates, populations and existing
image definitions remain unchanged. If the recipe has no riding definition,
zero relative translations are created for its already explicit, unwrapped
full-site positions as written; there is no shortest-image search. The fit
policy then changes explicitly from free atomic positions to the defined
riding groups. Conflicting H assignments, unsupported codes and missing
identities are refused. The P1 implicit-group recipe is not extended this way.

Run **Prepare inputs** in the experimental molecular-disorder window afterwards.
The installed native checks remain authoritative for complete-state membership,
integer-electron molecules, occupancy and symmetry. A checked row or a saved
recipe is not a validated geometry or a calculation result. Input-only tests
reconstruct the earlier two-methyl-group definition exactly and prepare two
mirror-plane HCN alternatives with AFIX163; an incompatible-state neighbour is
rejected before any QM job. They do not rerun or establish another full HAR.

### Distance objective, images and covariance

For explicit images $n_i,n_j$, the distance is

$$
d_{ij}=\left\|x_i-x_j+D(n_i-n_j)\right\|,
$$

where $D$ is the direct-cell matrix and $x$ is orthonormal Cartesian position.
DFIX or DANG adds $[(d_{ij}-d_0)/\sigma]^2$ to the weighted diffraction objective.
For a SADI group containing $n$ distances, the implemented objective is

$$
S_{\rm SADI}=\frac{2}{\sigma^2}\sum_{i=1}^{n}(d_i-\bar d)^2
=\frac{2}{n\sigma^2}\sum_{i<j}(d_i-d_j)^2.
$$

Thus each pairwise residual has multiplier $\sqrt{2/n}$; using every pair
at full weight would generally change the group strength. Saved two- and
three-distance controls with installed SHELXL2019/3 support this normalization
within printed covariance precision. This is not a claim of equivalence to
every SHELXL restraint-expansion or weighting option. See the
[SHELXL instruction definitions](https://shelx.uni-goettingen.de/shelxl_html.php).

Each bond must exist in at least one complete configuration. SADI can compare
bonds from alternative parts; it does not require those alternatives to coexist.
No occupancy factor weakens the restraint. Native derivatives use the original
site-symmetry and riding-H constraint Jacobians. Joint covariance includes their
contribution and cross terms, with no changed convergence tolerance.

Integer image changes caused by native wrapping are checked against the input
CIF and transported to the next cycle. A non-lattice reference mismatch is an
error, not permission to snap coordinates. Versioned native snapshots, CIF
metadata, JSON and exact restarts retain the images, sigmas and normalization.

### Explicit ADP restraints in the table

In the AFIX and restraints tab, choose **Add restraint**, then a type. Leave
**Value** blank. Enter a positive **Sigma** in Å², not Å, and use the original
asymmetric-unit labels. Changing type clears both numbers and unchecks **Use**.

- **SIMU:** enter consecutive pairs, for example `C1 C2 C3 C4` for two pairs.
  Each pair contributes six equally weighted differences in crystallographic
  ADP components. Explicit alternatives can be compared.
- **ISOR:** enter individual labels, for example `O1 O2`. Each site contributes
  six components relative to its own isotropic tensor. Its mean U is not fixed.
- **rigid_bond_cartesian:** enter consecutive pairs of coexisting atoms.
  Check that the ASU endpoints as written define the intended bonds. See below
  for the projection used and the difference from DELU.

Check **Use**, then **Apply to new recipe**. The GUI divides the sigma by
$0.5291772108^2$ to convert Å² to bohr². Existing ADP restraints are retained;
to change the strength, edit the sigma in the loaded row and check **Use**.
Removing a row from the table does not delete an existing ADP restraint from
the recipe. No distance cutoff or terminal-atom weighting is inferred. Embedded
ADP instructions remain for inspection only: add explicit rows after reviewing
the intended metric, sites and units. This applies to molecular disorder HAR,
not the ordinary HAR runner.

### Coordinate-invariant rigid-bond restraint is not a DELU alias

The explicit native kind `rigid_bond_cartesian` uses one residual

$$
r_{ij}=\frac{e^T(U_i-U_j)e}{\sigma_U},\qquad
e=\frac{x_i-x_j}{\|x_i-x_j\|}.
$$

The tensors and unit bond vector are Cartesian; $\sigma_U$ has squared-length
units. The full derivative includes the change of $e$ with coordinates as well
as changes in both tensors. Orthogonal rotation of the coordinate frame leaves
the objective unchanged. The explicit ASU endpoints must coexist; no neighbour
or symmetry-image inference is made for this restraint.

This is intentionally not named or imported as SHELXL DELU. For the installed
SHELXL2019/3 executable, a physically identical triclinic control changed its
reported DELU quantity on cyclic relabelling of cell axes, while the invariant
formula and calculated structure factors did not. Orthogonal controls agreed.
That observation is specific to the tested implementation and setup; it is
not a universal claim about all SHELXL versions. An imported DELU row is therefore
inspection-only, not silently mapped to this formula. To use the invariant
kind, add the explicit table row above or specify it in the native recipe's ADP-prior list, including
`first`, `second` and `sigma_cartesian_bohr2`.

The new distance/riding integration passed numerical derivative, special-site,
recovery, covariance and artifact checks in optimized and IEEE-trapping debug
builds. A separate **synthetic** mirror-methanol HAR with a changed DFIX target
and a SADI group converged in seven new outer cycles, retaining two complete
18-electron states and one shared population/complement. All four outer changes
were below the unchanged $10^{-9}$ limits.

A second synthetic test combined AFIX 147 on the shared O-H group and AFIX 137
on both methyl alternatives, with DFIX, DANG and SADI. Using the saved initial
electronic sources, the new model converged in four additional HAR cycles
with 12 independent parameters. Site symmetry removed the hydroxyl rotation
at this mirror site. These tests check the implementation, not a measured
structure. Select a disorder deployment that supports AFIX 147 and DANG.

Matched experimental comparisons
and broader AFIX support remain to be completed; this is not proof that an
unrestrained or restrained disorder description is physically correct.

## Records, bounded stops and restarts

The new directory retains `job.json` and `process.log`; `HAR/har.json` is the
native outer status for continuation. Initial mode instead retains
`initial-HAR/start.json`, `initial-HAR/initial-fit/` and
`initial-HAR/HAR/har.json`. Prepared mode retains
`prepared-HAR/prepared-HAR.json`; its initial fit and outer records are under
`prepared-HAR/initial-HAR/`. `job.json` identifies the authoritative record.
Per-cycle source receipts, accepted fits and outer certificates are retained.
Only `converged_complete_molecular_disorder_HAR` with
`self_consistent_HAR=true` and successful process completion is accepted by the
launcher. A cycle limit, timeout, interrupted process, failed SCF or missing
record is not success.

An exclusive seed lock prevents a second continuation from repeating the same
run. Initial mode similarly retains a `.initial-har.lock` sidecar beside the
generated input plan, including after failure; the plan contents and original
CIF are not changed. The first fit must pass before any new source cycle starts.
Prepared mode also claims `prepared-har-execution.lock` in the preparation
directory. Its original preparation receipt remains historical and unchanged;
the separate source receipts record whether QM has actually completed.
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

- The riding-H workflow also converged with genuine molecular RHF densities in
  a **synthetic**, mirror-site methanol test: two complete 18-electron states,
  linked methyl H, one population/complement, 405 synthetic reflections and
  18 independent parameters. Eight new density/refinement cycles met all four
  unchanged $10^{-9}$ outer criteria. Cell-boundary image transport, retained
  joint covariance and result-file handoff were checked independently. This is
  not a fit to the confidential experimental structure or an ESD-coverage test.
- A separate preparation-to-full-HAR integration started from newly displaced
  synthetic mirror-methanol geometry, calculated its two complete 18-electron
  RHF sources, and converged in seven outer cycles with the same four
  $10^{-9}$ criteria. It retained linked riding H and one population/complement;
  the fitted population was 0.370000000005. GUI lifecycle tests separately check
  explicit handoff, read-only audits, verified reuse, duplicate/partial-family
  refusal and the authoritative status without repeating this numerical run.

Still required are matched experimental restrained comparisons, broader
AFIX and electronic-source support and appropriate
population-boundary uncertainty treatment. The application does not convert a
numerical fixed point or reduced residual into proof of a microscopic disorder
mechanism. No confidential experimental structures accompany these examples.
