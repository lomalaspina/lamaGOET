"""Editable AFIX inventory, not a SHELXL interpreter or automatic PART model.

Embedded instructions are data only: includes, commands and expressions are
never executed. Applying a table is restricted to an already explicit riding
recipe, retaining its complete-state definitions and source-relative images.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import itertools
import json
import math
from pathlib import Path
import re

SUPPORTED={13:(1,3),23:(2,2),33:(3,2),43:(1,2),93:(2,2),137:(3,1),147:(1,1),163:(1,1)}
GEOMETRY={0:'No idealization',1:'Tertiary CH',2:'Methylene CH2',3:'Staggered methyl',
  4:'Aromatic CH / amide NH',5:'Pentagonal rigid group',6:'Hexagonal rigid group',
  7:'Hexagonal rigid group (reserved)',8:'Hydroxyl, H-bond orientation',9:'Terminal planar CH2 / NH2',
  10:'Pentamethylcyclopentadienyl rigid group',11:'Naphthalene rigid group',12:'Two 60-degree methyl alternatives',
  13:'Methyl, existing H azimuth',14:'Hydroxyl, existing H azimuth',15:'Borane BH',16:'Linear CH'}
MODES={0:'Unconstrained',1:'Fixed coordinates/occupancy/U',2:'Fixed occupancy/U',3:'Riding',
  4:'Riding, refine bond length',5:'Rigid-group member',6:'Rigid-group pivot',7:'Rotating riding',
  8:'Rotating riding, refine bond length',9:'Variable-metric rigid group'}


def afix_description(code):
    if type(code)!=int or not 0<=code<=999:raise ValueError('AFIX must be a nonnegative integer, at most 999')
    m,n=divmod(code,10)
    shape=GEOMETRY.get(m,'User FRAG/FEND geometry' if m>16 else 'Unknown geometry')
    status='Supported in explicit molecular-disorder HAR' if code in SUPPORTED else 'Not implemented in this HAR route'
    roles=' References in order: bonded heavy atom, then its plane-defining substituent.' if code==93 else ''
    if code==33:roles=' Staggered CH3. In order: bonded heavy X, then Y on the shortest other X bond. No free torsion.'
    if code==147:roles=' Oxygen parent, one H and one bonded heavy reference. Existing H sets the initial rotation.'
    return f'{shape}; {MODES[n]}. {status}.'+roles


def parse_res(text):
    """Read explicit atom blocks/AFIX; preserve RESI/PART and report exclusions.

    This deliberately does not generate missing H from HFIX or resolve FVAR,
    symmetry contacts, restraint instructions or arbitrary rigid fragments.
    """
    atoms=[];groups=[];warnings=[];sfac=[];resi='0';part=0;previous=None;active=None;pending='';fragment=False
    instructions=set('TITL CELL ZERR LATT SYMM UNIT TEMP SIZE DISP FVAR WGHT L.S. CGLS SHEL BOND CONF LIST PLAN FMAP ACTA MORE OMIT EXTI SWAT TWIN BASF MERG ANIS ISOR SIMU DELU RIGU SADI DFIX DANG FLAT CHIV SAME SUMP BUMP MPLA RTAB HTAB EQIV CONN BIND FREE MOVE WPDB REM DAMP SPEC WIGL DEFS BLOC DILS BEEP TIME HKLF END'.split())
    if len(text)>10_000_000:raise ValueError('Embedded RES exceeds the input bound')
    for raw in text.splitlines():
        raw=raw.split('!')[0].strip()
        if not raw:continue
        pending+=raw.rstrip('=')+' '
        if raw.endswith('='):continue
        tokens=pending.split();pending='';key=tokens[0].upper()
        if key.startswith('+'):
            warnings.append('RES include not followed: '+tokens[0]);continue
        if key=='SFAC':
            import gemmi
            names=tokens[1:] if all(re.fullmatch('[A-Za-z]{1,2}',s) for s in tokens[1:]) else tokens[1:2]
            for s in names:
                try:z=gemmi.Element(s).atomic_number
                except ValueError:z=0
                if z:sfac.append(z)
            continue
        if key=='FRAG':fragment=True;warnings.append('FRAG/FEND heavy-group templates are not H riding groups');continue
        if key=='FEND':fragment=False;continue
        if fragment:continue
        if key=='RESI':resi=' '.join(tokens[1:]) or '0';previous=None;active=None;continue
        if key=='PART':
            try:part=int(tokens[1]) if len(tokens)>1 else 0
            except ValueError:warnings.append('Unparsed PART record');part=None
            continue
        if key=='AFIX':
            active=None
            try:code=int(tokens[1])
            except (IndexError,ValueError):warnings.append('Unparsed AFIX record');continue
            if code:
                afix_description(code)
                active=dict(parent=previous,hydrogens=[],code=code,residue=resi,part=part,
                  length=float(tokens[2]) if len(tokens)>2 else None,uisos=[])
                groups.append(active)
            continue
        if key=='HFIX':warnings.append('HFIX is not expanded; explicit H/AFIX atom records are required');continue
        if key in ('END','HKLF'):break
        if key in instructions:continue
        if len(tokens)<7 or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',tokens[0]):continue
        try:
            index=int(tokens[1]);xyz=list(map(float,tokens[2:5]));occupancy=float(tokens[5]);u=float(tokens[6])
        except ValueError:continue
        if not 1<=index<=len(sfac) or not all(math.isfinite(v) for v in xyz+[occupancy,u]):continue
        atom=dict(label=tokens[0],z=sfac[index-1],fractional=xyz,residue=resi,part=part,occupancy=occupancy,u=u)
        atoms.append(atom)
        if atom['z']==1 and active is not None:
            active['hydrogens'].append(atom['label']);active['uisos'].append(u)
        elif atom['z']>1:previous=atom['label']
    if pending:warnings.append('Incomplete RES continuation line')
    return atoms,groups,sorted(set(warnings))


def read_cif_inventory(path):
    import gemmi
    import numpy as np
    path=Path(path).resolve();content=path.read_bytes();doc=gemmi.cif.read_string(content.decode('utf-8-sig'))
    blocks=[b for b in doc if b.find_values('_atom_site_label')]
    if len(blocks)!=1:raise ValueError('Choose a CIF with exactly one atom-bearing block')
    block=blocks[0];structure=gemmi.make_small_structure_from_block(block)
    sites=list(structure.sites);labels=[s.label for s in sites]
    if len(labels)!=len(set(labels)):raise ValueError('Duplicate CIF labels require explicit residue/atom mapping')
    by_label={s.label:s for s in sites};cell=np.array(structure.cell.orth.mat)
    if not np.isfinite(cell).all() or np.linalg.det(cell)<=0:raise ValueError('Valid cell is required')
    frac={s.label:np.array([s.fract.x,s.fract.y,s.fract.z]) for s in sites}
    def distance(a,b):
        delta=frac[a]-frac[b];centre=np.rint(delta)
        choices=[(np.linalg.norm(cell@(delta-centre-n)),centre+n) for n in map(np.array,itertools.product((-1,0,1),repeat=3))]
        return min(choices,key=lambda row:row[0])
    rows=[];warnings=[];assigned=set();res_atoms=[]
    embedded=block.find_value('_shelx_res_file')
    if embedded:
        res_atoms,groups,warnings=parse_res(gemmi.cif.as_string(embedded))
        # Match a change of case only when the identity is unique on both sides.
        counts=Counter(a['label'].upper() for a in res_atoms)
        label_counts=Counter(s.upper() for s in labels)
        spelling={s.upper():s for s in labels if label_counts[s.upper()]==1}
        source={a['label'].upper():a for a in res_atoms if counts[a['label'].upper()]==1}
        for group in groups:
            if not group['hydrogens']:continue
            raw=[group['parent'] or '',*group['hydrogens']];issues=[]
            names=[spelling.get(n.upper(),n) for n in raw]
            if any(n.upper() not in spelling or n.upper() not in source for n in names):
                issues.append('Missing/ambiguous RES-to-CIF identity')
            else:
                for name in names:
                    atom=source[name.upper()]
                    delta=np.array(atom['fractional'])-frac[name];delta-=np.rint(delta)
                    if not np.isfinite(delta).all() or np.linalg.norm(cell@delta)>2e-4 or atom['z']!=by_label[name].element.atomic_number:
                        issues.append('Embedded RES geometry/element differs from CIF');break
            u=group['uisos'];mult=-u[0] if u and u[0]<0 and all(v==u[0] for v in u) else None
            row=dict(parent=names[0],hydrogens=names[1:],afix=group['code'],neighbors=[],source_labels=raw,
              bond_length_A=group['length'] if group['length'] and group['length']>0 else None,Uiso_multiplier=mult,
              origin='embedded RES',residue=group['residue'],part=group['part'],issues=issues)
            rows.append(row);assigned.update(names[1:])
    # Inventory only: no bond, group, code, PART or image is silently imposed.
    for h in (s for s in sites if s.element.atomic_number==1 and s.label not in assigned):
        candidates=[]
        for p in (s for s in sites if s.element.atomic_number>1):
            dist,shift=distance(h.label,p.label)
            limit=h.element.covalent_r+p.element.covalent_r+.35
            if .35<dist<limit:candidates.append((p.label,dist,shift))
        if len(candidates)==1:
            p,dist,shift=candidates[0]
            match=next((r for r in rows if r['parent']==p and r['origin']=='CIF distance suggestion'),None)
            if match is not None:match['hydrogens'].append(h.label);continue
            issue='Connectivity suggestion only; review group, neighbours and source images'
        else:p='';issue='No unique H parent; explicit assignment required'
        rows.append(dict(parent=p,hydrogens=[h.label],afix=0,neighbors=[],bond_length_A=None,Uiso_multiplier=None,
          origin='CIF distance suggestion',residue='',part=None,issues=[issue]))
    return dict(schema='lamagoet_afix_inventory_v1',source_cif=str(path),source_sha256=hashlib.sha256(content).hexdigest(),
                rows=rows,warnings=warnings,ordinary_HAR_changed=False)


def update_explicit_recipe(recipe,rows,allow_new=False):
    """Edit groups; optionally add explicit identities to a general recipe.

    AFIX never determines the complete-state model or symmetry images. A new
    group's labels must already be unique full-site identities in the recipe.
    Native preparation still verifies chemistry, membership and site symmetry.
    """
    if not isinstance(recipe,dict):raise ValueError('Explicit recipe object required')
    output=deepcopy(recipe);options=output.get('fit_options',{})
    if not isinstance(options,dict):raise ValueError('Explicit fit-options object required')
    riding=options.get('riding',{})
    if not isinstance(riding,dict):raise ValueError('Explicit riding definition object required')
    if type(allow_new)!=bool:raise ValueError('Explicit new-group choice required')
    if not rows:return output
    if not riding and allow_new:
        _full_site_identities(output)
        if options.get('refinement_policy')!='all_positions_anisotropic_ADP2_with_native_site_constraints':
            raise ValueError('Cannot silently replace an unsupported refinement policy')
        riding=dict(model='geometry_response',groups=[],angles_rad=[],site_images=[
            dict(site=s,lattice_translation=[0,0,0]) for s in output['fullcell']['site_labels']])
        options['riding']=riding
        options['refinement_policy']='explicit_riding_groups_with_native_site_constraints'
    if riding.get('model')!='geometry_response':raise ValueError('Select an explicit geometry-response riding recipe first')
    groups=riding.get('groups')
    if not isinstance(groups,list):raise ValueError('An explicit group list is required')
    selected_h=set()
    for row in rows:
        if row.get('origin')=='embedded RES' and row.get('issues'):
            raise ValueError('Unverified embedded AFIX group. Review the CIF and add a new explicit group instead.')
        code=row['afix'];afix_description(code)
        if code not in SUPPORTED:raise ValueError(f'AFIX {code} is not implemented in this HAR route; no substitution was made')
        matches=[g for g in groups if g['parent']==row['parent'] and set(g['hydrogens'])==set(row['hydrogens'])]
        if len(matches)>1:raise ValueError('Ambiguous duplicate explicit recipe group')
        if not matches and not allow_new:raise ValueError('Each selected row must match exactly one existing explicit recipe group')
        nh,nn=SUPPORTED[code]
        if len(row['hydrogens'])!=nh or len(row['neighbors'])!=nn:raise ValueError('Wrong H/neighbour count for AFIX code')
        names=[row['parent'],*row['hydrogens'],*row['neighbors']]
        if len(names)!=len(set(names)) or any(not re.fullmatch('[A-Za-z][A-Za-z0-9_]*',s) for s in names):raise ValueError('Explicit unique atom labels required')
        if selected_h.intersection(row['hydrogens']):raise ValueError('Selected rows cannot assign the same H twice')
        selected_h.update(row['hydrogens'])
        for key in ('bond_length_A','Uiso_multiplier'):
            if type(row[key]) not in (int,float) or not math.isfinite(row[key]) or row[key]<=0:raise ValueError('Positive explicit '+key+' required')
        if code==33 and 'fullcell' in output:
            atoms=_full_site_identities(output)
            if atoms.get(row['parent'])!=6 or any(atoms.get(a,0)<=1 for a in row['neighbors']):
                raise ValueError('AFIX33 requires a carbon parent and two ordered heavy references')
        if code==147 and 'fullcell' in output and _full_site_identities(output).get(row['parent'])!=8:
            raise ValueError('AFIX147 requires an oxygen parent')
        if not matches:
            atomic=_full_site_identities(output)
            if not all(n in atomic for n in names):raise ValueError('New groups require exact full-site labels, not inferred ASU/symmetry images')
            if atomic[row['parent']]<=1 or any(atomic[n]<=1 for n in row['neighbors']) or any(atomic[n]!=1 for n in row['hydrogens']):
                raise ValueError('New group H/heavy chemical identities disagree')
            if code==163 and atomic[row['parent']]!=6:raise ValueError('AFIX163 requires a carbon parent')
            if code==93 and atomic[row['parent']] not in (6,7):raise ValueError('AFIX93 requires a carbon or nitrogen parent')
            images=riding.get('site_images',[])
            if not isinstance(images,list) or len(images)!=len(atomic) or not all(isinstance(im,dict) for im in images) or {im.get('site') for im in images}!=set(atomic):
                raise ValueError('Complete explicit source images required before adding groups')
            if any(set(row['hydrogens']) & set(g['hydrogens']) for g in groups):
                raise ValueError('A new group cannot silently replace an existing H assignment')
            matches=[dict(parent=row['parent'])];groups.append(matches[0])
        matches[0].update(geometry=code//10,mode=code%10,hydrogens=list(row['hydrogens']),neighbors=list(row['neighbors']),
          bond_length_A=row['bond_length_A'],Uiso_multiplier=row['Uiso_multiplier'])
    return output


def _full_site_identities(recipe):
    """No growing, ASU remapping, state inference or shortest-image choice."""
    if recipe.get('schema')!='tonto_explicit_general_disorder_groups_v1':
        raise ValueError('New groups require an explicit general full-site recipe')
    full=recipe.get('fullcell',{})
    if not isinstance(full,dict):raise ValueError('Explicit full-site inventory required')
    labels=full.get('site_labels',[]);z=full.get('atomic_numbers',[]);xyz=full.get('fractional_sites',[])
    if not isinstance(labels,list) or not 1<=len(labels)<=1000 or not all(isinstance(s,str) for s in labels) or len(set(labels))!=len(labels):
        raise ValueError('Unique bounded full-site identities required')
    if not isinstance(z,list) or len(z)!=len(labels) or any(type(n)!=int or not 1<=n<=118 for n in z):
        raise ValueError('Explicit full-site atomic numbers required')
    if not isinstance(xyz,list) or len(xyz)!=len(labels) or any(not isinstance(v,list) or len(v)!=3 or
            any(type(x) not in (int,float) or not math.isfinite(x) for x in v) for v in xyz):
        raise ValueError('Explicit finite unwrapped full-site coordinates required')
    return dict(zip(labels,z))
