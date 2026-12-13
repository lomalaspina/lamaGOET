"""Separate positive-model configuration; never reinterpret shared-phase Lissajous."""
import json
import math
import re

MODELS = {'shared_u_mixture', 'independent_overtone'}
DEFAULTS = {
    'POSITIVE_TARGET': '', 'MIXTURE_POPULATION': '0.3',
    'MIXTURE_AUTO_DIRECTION': 'true', 'MIXTURE_INITIAL_SEPARATION': '0.1',
    'MIXTURE_SEPARATION': '0.1 0 0', 'OVERTONE_DIMENSIONS': '3',
    'OVERTONE_AMPLITUDES_2D': '0.03 0.02', 'OVERTONE_AMPLITUDES_3D': '0.03 0.02 0.015',
    'OVERTONE_COEFFICIENTS_2D': '0.01 0', 'OVERTONE_COEFFICIENTS_3D': '0.01 0 0',
    'OVERTONE_ENABLED_2D': 'true false', 'OVERTONE_ENABLED_3D': 'true false false',
    'OVERTONE_ORIENTATION': '0 0 0',
}

def target_labels(options):
    """One authoritative table, with migration of the old single-target option.

    An explicitly empty table stays empty; stale legacy text must not reappear.
    Saved angular targets belong to their own model and are never reinterpreted.
    """
    if 'POSITIVE_TARGETS' in options:
        try: labels=json.loads(options['POSITIVE_TARGETS'])
        except (ValueError,TypeError) as exc:raise ValueError('Positive ADP targets must be a JSON list of atom labels') from exc
    else:
        # Some pre-table jobs put a whitespace-separated list in the one
        # text box. Each token was intended as an independent target.
        labels=str(options.get('POSITIVE_TARGET','')).split()
    if not isinstance(labels,list) or len(labels)>64:
        raise ValueError('Choose at most 64 independent positive-ADP target atoms')
    if any(not isinstance(x,str) or not re.fullmatch(r'[A-Za-z0-9_+.*-]+',x) for x in labels):
        raise ValueError('Enter one unquoted atom label per positive-ADP table row; no blank rows')
    if len(set(labels))!=len(labels):raise ValueError('Repeated positive-ADP target; select independent atoms, not symmetry equivalents')
    return labels

def configuration(options):
    o=DEFAULTS | options
    model=o.get('CURVED_MODEL')
    if model not in MODELS:raise ValueError('Choose shared-U mixture or independent-phase overtone')
    labels=target_labels(options)
    def numbers(key,n):
        try:vals=[float(x) for x in str(o[key]).replace(',',' ').split()]
        except ValueError as e:raise ValueError(key+' requires finite numeric values') from e
        if len(vals)!=n or not all(math.isfinite(v) for v in vals):
            raise ValueError(f'{key} requires {n} finite values')
        return vals
    c=dict(model=model,target_label=labels[0] if len(labels)==1 else '',target_labels=labels,
           local_gaussian_U_required=True,absolute_frequencies_refined=False)
    if model=='shared_u_mixture':
        w=numbers('MIXTURE_POPULATION',1)[0]
        if not 0<w<1:raise ValueError('Starting population must be strictly between zero and one')
        auto=str(o['MIXTURE_AUTO_DIRECTION']).lower()
        if auto not in {'true','false'}:raise ValueError('Automatic starting direction must be true or false')
        length=numbers('MIXTURE_INITIAL_SEPARATION',1)[0]
        if length<=0:raise ValueError('Starting separation length must be positive')
        c.update(population=w,automatic_start_direction=auto=='true',initial_separation_A=length,
                 separation_A=numbers('MIXTURE_SEPARATION',3),shape_parameter_count=4)
    else:
        if str(o['OVERTONE_DIMENSIONS']) not in {'2','3'}:raise ValueError('Choose two or three independent axes')
        dim=int(o['OVERTONE_DIMENSIONS']);tag=f'{dim}D'
        mask=str(o['OVERTONE_ENABLED_'+tag]).lower().split()
        if len(mask)!=dim or any(x not in {'true','false'} for x in mask):raise ValueError('Choose one enable flag per overtone axis')
        mask=[x=='true' for x in mask]
        amps=numbers('OVERTONE_AMPLITUDES_'+tag,dim);overtones=numbers('OVERTONE_COEFFICIENTS_'+tag,dim)
        if any(x<0 for x in amps):raise ValueError('Fundamental amplitudes must be nonnegative')
        if any(d!=0 and not enabled for d,enabled in zip(overtones,mask)):
            raise ValueError('Disabled overtones must be explicitly zero; no coefficients are silently discarded')
        orientation=numbers('OVERTONE_ORIENTATION',3)
        if math.hypot(*orientation)>=math.pi:raise ValueError('Starting rotation vector must have magnitude below pi')
        c.update(dimensions=dim,amplitudes_A=amps,overtones_A=overtones,overtone_enabled=mask,
                 orientation_rad=orientation,averaging='independent_uniform_phases',
                 shape_parameter_count=dim+sum(mask)+3)
    return c

def require_production_route(options):
    c=configuration(options)
    if not c['target_labels']:raise ValueError('Select at least one positive-model target atom label')
    return c

def site_start_enabled(options):
    """Only for new periodic fits, never override an explicit vector."""
    flag = str(options.get('POSITIVE_SITE_START', 'false')).lower()
    if flag not in ('true', 'false'):
        raise ValueError('Use true or false for symmetry-aware starting values')
    if flag == 'false':
        return False
    c = configuration(options)
    if c['model'] == 'shared_u_mixture':
        return c['automatic_start_direction']
    return not any(c['orientation_rad'])

def make_namelist(options, *, har_cycle=False, resume=False):
    c=require_production_route(options)
    if resume and not har_cycle:
        raise ValueError('A previous HAR state requires the current HAR factors')
    saved=options.get('FACTOR_MODE')=='replay'
    targets=([f" target_label='{c['target_labels'][0]}',"] if not (har_cycle or saved) and options.get('TONTO_REFINEMENT_TARGET')!='f' and len(c['target_labels'])==1 else
             [f" target_labels({i})='{label}'," for i,label in enumerate(c['target_labels'],1)])
    source='current_har' if har_cycle else options['CURVED_ELECTRONIC_SOURCE']
    lines=['&positive_adp',f" model_kind='{'mixture' if c['model']=='shared_u_mixture' else 'independent_overtone'}',",
           *targets,f" electronic_source='{source}',",
           " restart_file='previous/positive.restart'," if resume else ' initial_covariance_is_local=.true.,']
    if har_cycle:
        lines.append(' har_cycle=.true.,')
    if har_cycle or saved:
        if not resume and site_start_enabled(options):
            lines.append(' site_aware_start=.true.,')
    if c['model']=='shared_u_mixture':
        lines += [f" mixture_population={c['population']:.17g},",
                  f" automatic_start_direction={'.true.' if c['automatic_start_direction'] else '.false.'},",
                  f" initial_separation_angstrom={c['initial_separation_A']:.17g},"]
        rows=[('separation_angstrom',c['separation_A'])]
    else:
        lines += [f" dimensions={c['dimensions']},",
                  ' overtone_enabled='+','.join('.true.' if x else '.false.' for x in c['overtone_enabled'])+',']
        rows=[('amplitudes_angstrom',c['amplitudes_A']),('overtones_angstrom',c['overtones_A']),('orientation_rad',c['orientation_rad'])]
    for name,values in rows:lines.append(f' {name}='+','.join(f'{x:.17g}' for x in values)+',')
    lines += [f" max_cycles={int(options['CURVED_MAX_CYCLES'])}, time_limit_seconds={int(options['CURVED_TIME_LIMIT'])}",'/']
    return '\n'.join(lines)+'\n'
