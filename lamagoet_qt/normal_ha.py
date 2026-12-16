"""Translate GUI model starts for the ordinary, opt-in Tonto ha_fit driver."""
import math
import re
from pathlib import Path

from .curved_job import angular_targets, enabled, vector, resolve_angular_geometry
from . import positive_options, lissajous_options

BOHR = .5291772108
FAMILIES = {'shared_u_mixture':'mixture', 'independent_overtone':'independent_overtone',
            'lissajous':'lissajous', 'free_surface':'angular', 'surface':'angular',
            'planar':'angular', 'harmonic_surface':'angular'}


def selected(o):
    return o.get('CURVED_MODEL', 'off') != 'off' and (
        o.get('FACTOR_MODE') == 'replay' or o.get('CURVED_ELECTRONIC_SOURCE') == 'current_har')


def labels(o):
    family = FAMILIES[o['CURVED_MODEL']]
    if family == 'angular':
        result = [row['target'] for row in angular_targets(o)]
    else:
        module = lissajous_options if family == 'lissajous' else positive_options
        result = module.require_production_route(o)['target_labels']
    for tag in result:
        check_label(tag)
    return result


def check_label(tag):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.()\-]{0,126}',tag):
        raise ValueError(f'Unsupported joint ha_fit label: {tag}')


def validate(o):
    targets = set(labels(o))
    if o.get('CURVED_ELECTRONIC_SOURCE') != 'current_har':
        raise ValueError('Normal ha_fit uses the selected HAR density or saved factors')
    if enabled(o.get('POSONLY')):
        raise ValueError('Positions-only refinement cannot refine a displacement distribution')
    for flag, field, kind in (('REFNOTHING','ATOMLIST','fixed'),
                              ('REFUISO','ATOMUISOLIST','isotropic')):
        if not enabled(o.get(flag)):
            continue
        conflicts = targets.intersection(str(o.get(field,'')).split())
        if conflicts:
            raise ValueError('Distribution targets need free anisotropic local U; '
                             +kind+' selection includes '+', '.join(sorted(conflicts)))
    if str(o.get('NUMPROCTONTO',1)) != '1':
        raise ValueError('Select one Tonto process for joint ha_fit')
    for key in ('REFANHARM','XCW','XWR','XCWONLY','POWDER_HAR','USENOSPHERA2',
                'OUTPUT_ANHARMONIC_PDF_CUBES','ONLYIAMTONTO'):
        if enabled(o.get(key)):
            raise ValueError(f'Normal joint ha_fit does not yet support {key}')
    if enabled(o.get('CALCULATE_FLACK_PARAMETER')):
        if enabled(o.get('LAMBDA_HALF')):
            raise ValueError('Post-refinement Flack analysis cannot be combined with λ/2')
        if str(o.get('MERGCODE')) != '2' or not enabled(o.get('DISP')):
            raise ValueError('Post-refinement Flack analysis requires MERG 2 and anomalous dispersion')
    if o.get('TONTO_LEAST_SQUARES_SOLVER','gauss-newton') not in {
            'gauss-newton','gauss-newton-direct','shelxl-damped','levenberg-marquardt'}:
        raise ValueError('Choose an existing Tonto least-squares solver')
    if o.get('FACTOR_MODE') == 'replay':
        return
    if o.get('SCFCALCPROG') == 'Tonto':
        if (o.get('METHOD','').lower() not in ('rhf','pbe','pbepbe','blyp','b3lyp')
                or str(o.get('MULTIPLICITY')) != '1' or enabled(o.get('GAUSSREL'))
                or o.get('PARTITION_MODEL') not in ('auto','oc-hirshfeld','tonto')
                or o.get('STOCKHOLDER_MODEL') != 'cluster'):
            raise ValueError('Choose a restricted molecular singlet and conventional Hirshfeld partition')
    elif o.get('SCFCALCPROG') == 'Crystal14' and o.get('LAMAGOET_CRYSTAL_DENSITY_INTERFACE','gred')=='gred':
        if o.get('STOCKHOLDER_MODEL') != 'periodic':
            raise ValueError('Choose periodic stockholder weights for CRYSTAL23')
    elif o.get('SCFCALCPROG') in ('OCC','Gaussian','Orca'):
        if (str(o.get('MULTIPLICITY')) != '1' or enabled(o.get('GAUSSREL'))
                or o.get('PARTITION_MODEL') not in ('auto','oc-hirshfeld','tonto')
                or o.get('STOCKHOLDER_MODEL') != 'cluster'):
            raise ValueError('Choose a restricted closed-shell calculation with molecular Hirshfeld weights')
    elif o.get('SCFCALCPROG') == 'CP2K':
        if (o.get('CP2K_DENSITY_INTERFACE') != 'native' or o.get('STOCKHOLDER_MODEL') != 'periodic'
                or str(o.get('CP2K_CELL_MULTIPLICITY')) != '1' or o.get('METHOD','').lower().startswith('u')):
            raise ValueError('Choose native restricted CP2K and periodic stockholder weights')
    else:
        raise ValueError('Use saved factors, molecular Tonto/Gaussian/ORCA/OCC, periodic CP2K or CRYSTAL23 GRED')
    if not all(o.get(k) for k in ('CIF','HKL','JOBNAME')):
        raise ValueError('Specify the job, input CIF and reflection file')
    if not 2 <= int(o['MAXCYCLE']) <= 10000 or not all(
            math.isfinite(float(o[k])) and float(o[k])>0 for k in ('CONVTOL','CONVTOLE')):
        raise ValueError('Choose at least two HAR cycles and positive shift and energy limits')
    complete, explicit = enabled(o.get('COMPLETESTRUCT')), enabled(o.get('EXPLICITMOL'))
    if complete or explicit:
        if o['SCFCALCPROG'] not in ('Tonto','Gaussian','Orca','OCC'):
            raise ValueError('Molecular growth cannot replace the periodic asymmetric unit')
        if explicit:
            radius = float(o['EXPLRADIUS'])
            if not math.isfinite(radius) or radius <= 0:
                raise ValueError('Choose a finite positive molecular radius')
    if enabled(o.get('DEFRAGEXPL')) and not explicit:
        raise ValueError('Explicit cluster completion requires a molecular radius')
    for key in ('IAMTONTO','XHALONG','INITADP','SCCHARGES','DOUBLE_SCF','FREQ','HARMONIC_ONLY',
                'DEFRAG','DEFRAGNETW',
                'PERIODIC_WAVEFUNCTION_EXPORT','FINITE_WAVEFUNCTION_EXPORT',
                'OUTPUT_HIRSHFELD_ATOM_CUBES','PLOT_TONTO'):
        if enabled(o.get(key)):
            raise ValueError(f'Normal joint ha_fit does not yet support {key}')


def make_namelist(o, cif):
    """No LS options here: the existing CRYSTAL_BLOCK owns the objective and solver."""
    from .crystal import CrystalStructure
    model = o['CURVED_MODEL']
    family = FAMILIES[model]
    tags = labels(o)
    structure = CrystalStructure.from_cif(Path(cif))
    available = {a.label for a in structure.asymmetric_unit()}
    lines = ['&ha_adp', f" family='{family}',"]
    if o.get('SCFCALCPROG')=='Tonto' and o.get('FACTOR_MODE')!='replay':
        lines.append(' require_molecular_scf=.true.,')
    def values(key, vals):
        if not all(math.isfinite(v) for v in vals):
            raise ValueError('Nonfinite starting value for ' + key)
        lines.append(f' {key}='+','.join(f'{v:.17g}' for v in vals)+',')
    def flag(key, bit):
        lines.append(' '+key+'='+('.true.' if bit else '.false.')+',')
    if family=='angular':
        rows=resolve_angular_geometry(o,structure)
    elif family=='lissajous':
        cfg=lissajous_options.require_production_route(o)
        dim=cfg['dimensions']
        lines.append(f' dim={dim},')
        values(f'ratio(1:{dim})',cfg['winding_ratio'])
        p=[x/BOHR for x in cfg['amplitudes_A']]+cfg['phases_rad']+cfg['orientation_rad']
    else:
        cfg=positive_options.require_production_route(o)
        flag('site_start',positive_options.site_start_enabled(o))
        if family=='mixture':
            auto=cfg['automatic_start_direction']
            flag('automatic_direction',auto)
            sep=[cfg['initial_separation_A'],0,0] if auto else cfg['separation_A']
            w=cfg['population']
            p=[x/BOHR for x in sep]+[math.log(w)-math.log1p(-w)]
        else:
            dim=cfg['dimensions']
            lines.append(f' dim={dim},')
            mask=cfg['overtone_enabled']
            for j,bit in enumerate(mask,1):
                flag(f'enabled({j})',bit)
            over=[x for x,bit in zip(cfg['overtones_A'],mask) if bit]
            p=[x/BOHR for x in cfg['amplitudes_A']+over]+cfg['orientation_rad']
    for i,tag in enumerate(tags,1):
        if tag not in available:
            raise ValueError(f'Target {tag} is not in the asymmetric unit')
        lines.append(f" targets({i})='{tag}',")
        if family=='angular':
            row=rows[i-1]
            a,b=[list(vector(row[k])) for k in ('transverse_1','transverse_2')]
            if row['model']=='free_surface':
                p=a+b+list(vector(row['orientation']))+[math.log(float(row['mean_length'])/BOHR)]
            else:
                pivot=row['pivot']
                check_label(pivot)
                if pivot not in available:
                    raise ValueError(f'Unknown angular pivot {pivot}')
                lines.append(f" pivots({i})='{pivot}',")
                values(f'reference(:,{i})',vector(row['reference']))
                values(f'offset(:,{i})',[x/BOHR for x in vector(row['pivot_shift'])])
                p={'planar':a,'surface':a+b,'harmonic_surface':[a[0],b[0]]}[row['model']]
                p=p+[float(row['plane_angle'])]
        values(f'parameters(1:{len(p)},{i})',p)
    return '\n'.join(lines+['/',''])
