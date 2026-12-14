"""Conservative editable restraint inventory; embedded RES is data, not code.

No wildcard/residue expansion, implicit symmetry contact, FVAR expression or
negative-DFIX antibump interpretation. Unsupported text remains visible.
Distance activation is separate from importing/editing this inventory.
"""
import math,re
from copy import deepcopy
from pathlib import Path

KINDS=('DFIX','SADI','SIMU','ISOR','rigid_bond_cartesian','DELU','RIGU','DANG','SAME','FLAT','CHIV','SUMP')

def number(s):
    try:v=float(s)
    except (ValueError,TypeError):return None
    return v if math.isfinite(v) else None

def logical_lines(text):
    if len(text)>10_000_000:raise ValueError('Embedded RES exceeds the input bound')
    pending=''
    for raw in text.splitlines():
        raw=raw.split('!')[0].strip()
        if not raw:continue
        pending+=raw.rstrip('=')+' '
        if raw.endswith('='):continue
        yield pending.strip();pending=''
    if pending:raise ValueError('Incomplete embedded restraint continuation')

def parse_restraints(text,labels):
    """Explicit distance defaults only; unknown instruction variants are shown."""
    lines=list(logical_lines(text));defs=[line.split()[1:] for line in lines if line.split()[0].upper()=='DEFS']
    default=.02;default_problem=''
    if defs:
        if len(defs)!=1 or not defs[0] or number(defs[0][0]) is None or float(defs[0][0])<=0:
            default_problem='Unresolved/multiple DEFS records: enter an explicit sigma'
        else:default=float(defs[0][0])
    rows=[];known={s.upper():s for s in labels};ambiguous=len(known)!=len(labels)
    for line in lines:
        words=line.split();head=words[0].upper();base=head.split('_')[0]
        if base not in KINDS:continue
        args=words[1:];numeric=[]
        while args and number(args[0]) is not None:numeric.append(float(args.pop(0)))
        issues=[];value=None;sigma=None
        if head!=base:issues.append('Residue-qualified instruction requires explicit expansion')
        if base in ('DFIX','DANG'):
            if len(numeric) not in (1,2):issues.append(base+' requires a fixed distance and optional sigma')
            if numeric:value=numeric[0]
            sigma=numeric[1] if len(numeric)>1 else default*(2 if base=='DANG' else 1)
            if len(numeric)<2 and default_problem:issues.append(default_problem)
            if value is not None and (value<=0 or value>=10):issues.append('Antibump/FVAR-encoded distance is not imported as fixed '+base)
        elif base=='SADI':
            if len(numeric)>1:issues.append('SADI takes at most one sigma')
            sigma=numeric[0] if numeric else default
            if not numeric and default_problem:issues.append(default_problem)
        else:
            # Preserve numeric values, but do not claim an expansion compatible
            # with SHELXL topology/distance filtering or dependent equations.
            if numeric:value=numeric[0]
            if len(numeric)>1:sigma=numeric[1]
            issues.append('Inspection only: full SHELXL instruction semantics are not implemented here')
        names=[known.get(s.upper(),s) for s in args]
        if ambiguous or any(not re.fullmatch('[A-Za-z][A-Za-z0-9_]*',s) or s not in labels for s in names):
            issues.append('Unknown/ambiguous atom, wildcard, residue or EQIV reference')
        if base in ('DFIX','DANG','SADI'):
            if len(names)%2 or len(names)<(4 if base=='SADI' else 2):issues.append('Explicit consecutive atom pairs required')
            if sigma is None or not math.isfinite(sigma) or sigma<=0:issues.append('Sigma must be positive')
            pairs=[tuple(sorted(names[i:i+2])) for i in range(0,len(names),2)]
            if any(len(p)!=2 or p[0]==p[1] for p in pairs) or len(set(pairs))!=len(pairs):
                issues.append('Self or repeated distance pair')
        rows.append(dict(kind=base,value=value,sigma=sigma,labels=names,source_text=line,
                         numeric_values=numeric,issues=issues,origin='embedded RES'))
    return rows

def read_restraints(path):
    import gemmi
    doc=gemmi.cif.read_file(str(Path(path)));blocks=[b for b in doc if b.find_values('_atom_site_label')]
    if len(blocks)!=1:raise ValueError('Choose exactly one atom-bearing CIF block')
    block=blocks[0];labels=list(block.find_values('_atom_site_label'));res=block.find_value('_shelx_res_file')
    return parse_restraints(gemmi.cif.as_string(res),labels) if res else []

def row_status(row):
    if row.get('issues'):return '; '.join(row['issues'])
    if row['kind'] in ('DFIX','DANG','SADI'):
        if row['kind']=='DANG':
            return 'Fixed 1,3 distance (Å), not an angle. Explicit ASU pairs; no automatic symmetry contact.'
        return 'Explicit ASU distances (Å); select Use to apply. No automatic nearest-image or symmetry contact.'
    if row['kind'] in ('SIMU','ISOR','rigid_bond_cartesian'):
        selection='individual sites' if row['kind']=='ISOR' else 'consecutive pairs'
        return 'ADP sigma in Å²; blank Value. Explicit ASU '+selection+' only.'
    return 'Explicit metric/support must be validated before activation; table-only'

def apply_distance_rows(recipe,rows,labels):
    """Replace distance groups only when explicitly selected, preserving all else."""
    result=deepcopy(recipe)
    if not rows:return result
    groups=[]
    for row in rows:
        if row.get('issues'):raise ValueError('Resolve unsupported imported syntax in a new explicit row: '+ '; '.join(row['issues']))
        kind=row['kind']
        if kind not in ('DFIX','DANG','SADI'):raise ValueError(kind+' is inspection-only here; it was not substituted')
        names=row['labels'];sigma=number(row.get('sigma'))
        if sigma is None or sigma<=0:raise ValueError('Positive distance sigma in Å required')
        if len(names)%2 or not (2 if kind!='SADI' else 4)<=len(names)<=64:raise ValueError('Explicit consecutive pairs required')
        if any(not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',s) or s not in labels for s in names):raise ValueError('Unknown original ASU label')
        pairs=[dict(labels=names[i:i+2],images=[[0,0,0],[0,0,0]]) for i in range(0,len(names),2)]
        codes=[tuple(sorted(p['labels'])) for p in pairs]
        if any(a==b for a,b in codes) or len(set(codes))!=len(codes):raise ValueError('Self or repeated distance pair')
        original=row.get('native_group')
        if original:
            oldnames=[s for p in original['pairs'] for s in p['labels']]
            if names!=oldnames:raise ValueError('Editing labels would change existing explicit images; add a new ASU row instead')
            pairs=deepcopy(original['pairs'])
        group=dict(kind=kind,sigma_A=sigma,pairs=pairs)
        if kind!='SADI':
            value=number(row.get('value'))
            if value is None or not 0<value<10:raise ValueError(f'Enter a fixed positive {kind} distance below 10 Å, not a SHELXL FVAR encoding')
            group['target_A']=value
        elif row.get('value') not in (None,''):raise ValueError('SADI has no target value; use the sigma box')
        groups.append(group)
    options=result.setdefault('fit_options',{})
    options.update(distance_restraint_version=1,distance_restraints=groups)
    return result
