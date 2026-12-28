"""Read the explicit Tonto v1 shared-U CIF extension, not a Gaussian approximation."""
from pathlib import Path
import numpy as np

AXES = 'xyz'
SIX = ('11','22','33','12','13','23')


def _tensor(values):
    return np.asarray(values, dtype=float)[[[0,3,4],[3,1,5],[4,5,2]]]


def _block(path):
    import gemmi
    try:
        doc = gemmi.cif.read_file(str(path))
        block = doc.sole_block()
    except RuntimeError as exc:
        raise ValueError("Expected one readable Tonto archive CIF block") from exc
    if (block.find_value('_tonto_adp_schema_version') != '1' or
            block.find_value('_tonto_adp_model') != 'mixture' or
            block.find_value('_tonto_adp_frame') != 'unique_fragment_cartesian' or
            block.find_value('_tonto_positive_covariance_role') != 'total_second_moment' or
            block.find_value('_tonto_adp_fit_status') not in ('converged','constrained_converged')):
        raise ValueError("This CIF has no supported fitted U-mix table. For older fits open positive.model.json.")
    return block


def labels(path):
    import gemmi
    block = _block(path)
    names = list(dict.fromkeys(gemmi.cif.as_string(s)
                              for s in block.find_values('_tonto_adp_parameter_label')))
    if not 1 <= len(names) <= 64 or not all(names):
        raise ValueError('Missing or invalid U-mix target list')
    return names


def _matrices(block, label):
    import gemmi
    cols = ['label', 'kind', 'id'] + [i+j for i in AXES for j in AXES]
    matrices = {}
    for tag, kind, identifier, *values in block.find('_tonto_umix_matrix_', cols):
        if kind == 'D':
            if tag != '.':
                raise ValueError('Invalid U-mix direct matrix label')
        elif gemmi.cif.as_string(tag) != label:
            continue
        key = (kind,int(identifier))
        matrix = np.asarray(values,float).reshape(3,3)
        if (key in matrices or kind not in ('D','S','R') or not np.isfinite(matrix).all()
                or (kind != 'D' and not np.allclose(matrix.T @ matrix,np.eye(3),atol=1e-9,rtol=0))):
            raise ValueError('Invalid or duplicate U-mix frame matrix')
        matrices[key] = matrix
    direct = matrices.pop(('D',1),None)
    frame = matrices.pop(('S',1),None)
    if (direct is None or frame is None or np.linalg.det(direct) <= 1e-9
            or not 1 <= len(matrices) <= 96
            or set(matrices) != {('R',i+1) for i in range(len(matrices))}):
        raise ValueError('Incomplete U-mix cell, frame or site rotations')
    return direct, frame, np.array([matrices['R',i+1] for i in range(len(matrices))])


def _parameters(block, label):
    import gemmi
    units = {'U_local_'+k:'angstrom2' for k in SIX}
    units.update({'separation_'+k:'angstrom' for k in AXES})
    units.update(logit='one',population='one')
    values = {}
    for tag, key, value, su, unit, role in block.find(
            '_tonto_adp_parameter_', ['label','name','value','su','unit','role']):
        if gemmi.cif.as_string(tag) != label:
            continue
        if key in values or units.get(key) != unit or not np.isfinite(float(value)):
            raise ValueError('Invalid or duplicate CIF parameter: '+key)
        if role in ('constrained','unavailable','excluded'):
            if su != ('.' if role=='constrained' else '?'):
                raise ValueError('Spurious uncertainty for a constrained parameter')
        elif role not in ('local','shape','derived') or not np.isfinite(float(su)) or float(su)<=0:
            raise ValueError('Invalid CIF standard uncertainty')
        values[key] = float(value)
    if values.keys() != units.keys():
        raise ValueError('Incomplete CIF U-mix parameters for '+label)
    return values

def read_mixture(path, label=None):
    import gemmi
    from .crystal import CrystalStructure, CifError
    if label is None:
        choices = labels(path)
        if len(choices) != 1:
            raise ValueError('Select one target from the U-mix CIF')
        label = choices[0]
    block = _block(path)
    values = _parameters(block, label)
    direct, frame, ops = _matrices(block, label)
    try:
        structure = CrystalStructure.from_cif(Path(path))
    except CifError as exc:
        raise ValueError(str(exc)) from exc
    # The shape belongs to a unique fragment representative. Bring its
    # vectors, tensor and every site operation back to this CIF's ASU.
    d = frame.T @ [values['separation_'+i] for i in AXES]
    u = frame.T @ _tensor([values['U_local_'+i] for i in SIX]) @ frame
    rotations = frame.T @ ops @ frame
    w = values['population']
    nodes = np.concatenate([np.array([(1-w)*d,-w*d]) @ r.T for r in rotations])
    weights = np.tile([w,1-w],len(rotations))/len(rotations)
    total = u + nodes.T @ (weights[:,None]*nodes)
    inv = np.linalg.inv(direct)
    frame_u = inv / np.linalg.norm(inv,axis=1)[:,None]
    # Compare to the precise CIF Uij, not the rounded parenthesized fields.
    precise = {gemmi.cif.as_string(row[0]):_tensor(list(row)[1:])
               for row in block.find('_atom_site_Cryst_ADP2_U_', ['label',*SIX])}
    if label not in precise or not np.allclose(frame_u@total@frame_u.T,precise[label],atol=2e-10,rtol=2e-9):
        raise ValueError('U-mix parameters disagree with the reported second moment')
    positions = {gemmi.cif.as_string(row[0]):np.array(list(row)[1:],float)
                 for row in block.find('_atom_site_Cryst_', ['label',*AXES])}
    if label not in positions:
        raise ValueError('Missing precise U-mix site')
    x = positions[label]
    expected = []
    for op in structure.symmetry_operations:
        delta = np.array(op.apply(x,wrap=False))-x
        if np.max(np.abs(delta-np.rint(delta))) < 1e-8:
            expected.append(direct @ op.matrix @ inv)
    if len(expected)!=len(rotations) or any(not any(np.allclose(r,g,atol=1e-9,rtol=0)
                                                   for r in rotations) for g in expected):
        raise ValueError('U-mix site operations disagree with CIF symmetry')
    atoms = []
    for site in structure.asymmetric_atoms:
        frac = positions.get(site.label, site.fractional)
        if site.label == label:
            cov = total
        elif site.label in precise:
            back = np.linalg.inv(frame_u)
            cov = back @ precise[site.label] @ back.T
        else:
            cov = np.eye(3)*(site.u_iso or 0.)
        atoms.append(dict(label=site.label, element=site.element, occupancy=site.occupancy,
                          fractional=list(frac),mean_cartesian=list(direct@frac),total_covariance=cov.tolist()))
    return dict(schema='tonto.shared-u-mixture-adp',version=1,length_unit='angstrom',
                model='shared_u_two_gaussian_mixture',averaging='full_site_probability_average',
                target_label=label,fit_status=block.find_value('_tonto_adp_fit_status'),
                mixture_weight=w,separation_A=d.tolist(),shape_parameters=[*d,values['logit']],
                shape_parameter_units=['angstrom']*3+['dimensionless'],
                mean_cartesian=list(direct@x),local_covariance=u.tolist(),total_covariance=total.tolist(),
                cell_direct=direct.tolist(),site_rotations=rotations.tolist(),atoms=atoms,
                displacement_nodes=nodes.tolist(),component_weights=weights.tolist())
