"""Input-only CIF to full-site inventory. No molecular connectivity is inferred."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re

import gemmi
import numpy as np

from .disorder_groups import SCHEMA, edit_groups, require
from .disorder_job import digest


def _operations(block, direct):
    loops = [list(block.find_values(key)) for key in
             ('_space_group_symop_operation_xyz', '_symmetry_equiv_pos_as_xyz')]
    declared = [entries for entries in loops if entries]
    require(declared, 'The CIF must list the symmetry operations, including identity')
    operations = {}
    for entries in declared:
        require(len(entries) <= 384, 'Too many symmetry operations')
        group = {}
        for token in entries:
            op = gemmi.Op(gemmi.cif.as_string(token))
            r = np.array(op.rot)/gemmi.Op.DEN
            cart = direct @ r @ np.linalg.inv(direct)
            require(np.array_equal(r, np.rint(r)) and
                    np.max(abs(cart.T @ cart - np.eye(3))) < 1e-7,
                    'Symmetry operation is incompatible with this cell')
            key = op.wrap().triplet()
            require(key not in group, 'Duplicate symmetry operations')
            group[key] = op
        require('x,y,z' in group, 'Identity symmetry operation missing')
        require(not operations or group.keys() == operations.keys(), 'Conflicting symmetry loops')
        operations = group
    return [operations[k] for k in sorted(operations, key=lambda k: (k != 'x,y,z', k))]


def _initial_rows(sites):
    # Only copy explicit, positive, paired P1 identifiers. Never deduce a
    # group from an occupancy, label suffix, negative PART or a close contact.
    rows = []
    alternatives = {}
    prefill = True
    for site in sites:
        aid, gid = site['tags']
        if (aid in ('.', '?', '') or gid in ('.', '?', '', '0') or
                gid.startswith('-') or aid.startswith('-') or
                any(s != s.strip() for s in (aid, gid))):
            aid = gid = ''
        q = site['occupancy']
        if q < 1:
            prefill = prefill and bool(aid)
            if aid and alternatives.setdefault((aid, gid), q) != q:
                prefill = False
        elif aid:
            prefill = False
        rows.append((site['label'], aid, gid))
    states = []
    if prefill and len({a for a, g in alternatives}) == 1 and len(alternatives) >= 2:
        if abs(math.fsum(alternatives.values()) - 1) <= 1e-14:
            states = [dict(choices={a: g}, probability=q) for (a, g), q in alternatives.items()]
    return rows, states


def inventory(cif, *, require_dispersion=False):
    path = Path(cif).expanduser().resolve(strict=True)
    require(path.is_file() and path.stat().st_size <= 64*1024*1024, 'Select a CIF up to 64 MiB')
    data = path.read_bytes()
    blocks = [b for b in gemmi.cif.read_string(data) if len(b.find_values('_atom_site_label'))]
    require(len(blocks) == 1, 'Exactly one structural CIF block is required')
    block = blocks[0]
    numbers = [gemmi.cif.as_number(block.find_value('_cell_'+tag) or '?')
               for tag in ('length_a', 'length_b', 'length_c', 'angle_alpha', 'angle_beta', 'angle_gamma')]
    require(all(math.isfinite(x) and x > 0 for x in numbers) and max(numbers[3:]) < 180,
            'Explicit valid cell required')
    cell = gemmi.UnitCell(*numbers)
    require(math.isfinite(cell.volume) and cell.volume > 0, 'Invalid unit cell')
    direct = np.array(cell.orth.mat)
    ops = _operations(block, direct)
    tags = ('label','type_symbol','fract_x','fract_y','fract_z','occupancy',
            'disorder_assembly','disorder_group')
    loop = block.find_loop('_atom_site_label').get_loop()
    require(loop is not None and 1 <= loop.length() <= 1000, 'A bounded atom-site loop is required')
    names = [t.lower() for t in loop.tags]
    columns = []
    for name in tags:
        tag = '_atom_site_'+name
        if tag not in names:
            require(name.startswith('disorder_') and not list(block.find_values(tag)),
                    'Required explicit atom-site column missing or in another loop: '+tag)
            columns.append(['.']*loop.length())
        else:
            columns.append([loop[i, names.index(tag)] for i in range(loop.length())])
    atoms = []
    used = set()
    for row in zip(*columns):
        label, symbol = map(gemmi.cif.as_string, row[:2])
        elem = gemmi.Element(symbol)
        require(re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}', label) and label.lower() not in used,
                'Each original atom needs a unique native label (letters, digits, underscore; max 32)')
        require(1 <= elem.atomic_number <= 118 and elem.name == symbol and symbol != 'D',
                'Explicit ordinary element symbol required for '+label)
        used.add(label.lower())
        xyz = list(map(gemmi.cif.as_number, row[2:5]))
        q = gemmi.cif.as_number(row[5])
        require(all(math.isfinite(t) for t in xyz) and 0 < q <= 1, 'Invalid coordinate or occupancy: '+label)
        group = tuple(t if t in ('.','?') else gemmi.cif.as_string(t) for t in row[6:])
        atoms.append(dict(label=label, parent=label, xyz=xyz, Z=elem.atomic_number, occupancy=q, tags=group))
    require(any(a['occupancy'] < 1 for a in atoms), 'No partially occupied sites in this CIF')
    if require_dispersion:
        table = block.find(['_atom_type_symbol', '_atom_type_scat_dispersion_real',
                            '_atom_type_scat_dispersion_imag'])
        entries = {gemmi.cif.as_string(el) for el, a, b in table
                   if math.isfinite(gemmi.cif.as_number(a)) and math.isfinite(gemmi.cif.as_number(b))
                   and gemmi.Element(gemmi.cif.as_string(el)).name == gemmi.cif.as_string(el)}
        require(len(entries) == len(table) and {gemmi.Element(s['Z']).name for s in atoms} <= entries,
                'Include dispersion requires real and imaginary CIF coefficients for every element, '
                'including explicit zeros. Supply the table or uncheck Include dispersion.')
    sites = []
    coords = np.empty((1000, 3))
    for number, op in enumerate(ops):
        for atom in atoms:
            point = op.apply_to_xyz(atom['xyz']) if number else atom['xyz']
            delta = coords[:len(sites)] - point
            close = np.flatnonzero(np.linalg.norm((delta - np.rint(delta)) @ direct.T, axis=1) <= 1e-7)
            if len(close):
                require(len(close) == 1 and sites[close[0]]['parent'] == atom['parent'],
                        'Different ASU sites have coincident or ambiguous symmetry images: '+atom['label'])
                continue  # one orbit member, e.g. atom fixed by a mirror
            require(len(sites) < 1000, 'Full-site inventory exceeds 1000 sites')
            label = atom['label']
            if number:
                index = number+1
                while True:
                    suffix = '_s'+str(index)
                    label = atom['label'][:32-len(suffix)]+suffix
                    if label.lower() not in used:
                        break
                    index += 1
                used.add(label.lower())
            coords[len(sites)] = point
            sites.append(dict(atom, label=label, xyz=point, operation=op.triplet()))
    if len(ops) == 1:
        rows, states = _initial_rows(sites)
    else:
        rows, states = [(s['label'], '', '') for s in sites], []
    w = gemmi.cif.as_number(block.find_value('_diffrn_radiation_wavelength') or '?')
    return dict(path=str(path), sha256=hashlib.sha256(data).hexdigest(), sites=sites, rows=rows, states=states,
                direct=direct.tolist(),
                wavelength=w if math.isfinite(w) and w > 0 else None, operations=len(ops))


def begin(cif, observations, basis, wavelength, dispersion, iterations, *,
          wght=None, extinction_start=None, uncorrected=False):
    """Bind the input byte hashes before presenting the user with an editable draft."""
    if wght is not None or extinction_start is not None:
        require(uncorrected is True, 'Confirm that both measured F² and sigmas are uncorrected for extinction.')
    draft = inventory(cif, require_dispersion=dispersion)
    hkl = Path(observations).expanduser().resolve(strict=True)
    require(hkl.is_file() and str(hkl) != draft['path'], 'Select a separate reflection file')
    require(re.fullmatch(r'[A-Za-z0-9+(),*_-]{1,80}', basis), 'Enter a Tonto basis name')
    wave = float(wavelength) if wavelength else draft['wavelength']
    require(wave is not None and math.isfinite(wave) and wave > 0, 'Enter a positive wavelength in Angstrom')
    require(type(dispersion) is bool and type(iterations) is int and 1 <= iterations <= 10000,
            'Explicit dispersion setting and valid iteration limit required')
    draft.update(observations=str(hkl), obs_sha256=digest(hkl), basis=basis,
                 fit_options=dict(refine_scale=True, fixed_intensity_scale=1., max_iterations=iterations,
                     wavelength_A=wave, correct_dispersion=dispersion,
                     refinement_policy='all_positions_anisotropic_ADP2_with_native_site_constraints',
                     absolute_prior_sigmas_confirmed=True, priors=[]))
    if wght is not None or extinction_start is not None:
        values=None
        if wght is not None:
            values=[float(v) for v in wght.split()]
            require(len(values) in (2,6) and all(map(math.isfinite,values)),
                    'Use WGHT a b or a b c d e f (numbers only).')
            if len(values)==2:values += [0.,0.,0.,1./3]
            require(0<=values[5]<=1,'WGHT f must be in [0,1].')
        x=0. if extinction_start is None else float(extinction_start)
        require(math.isfinite(x) and x>=0,'EXTI starting coefficient must be finite and nonnegative.')
        draft['fit_options']['observation_model']=dict(wght=values,refine_extinction=extinction_start is not None,
            extinction_start=x,uncorrected_intensities_confirmed=True)
    return draft


def shifted(xyz, text):
    parts = text.split()
    require(len(parts) == 3 and all(re.fullmatch(r'[+-]?[0-9]{1,4}', t) for t in parts),
            'Use three integer lattice shifts, e.g. 0 -1 0')
    return [x + int(t) for x, t in zip(xyz, parts)]


def recipe(draft, rows, shifts, states):
    sites = draft['sites']
    require(len(shifts) == len(sites), 'One explicit lattice image per site required')
    full = dict(site_labels=[s['label'] for s in sites], atomic_numbers=[s['Z'] for s in sites],
                fractional_sites=[shifted(s['xyz'], t) for s, t in zip(sites, shifts)])
    spec = edit_groups(dict(schema=SCHEMA, fullcell=full, input_cif=draft['path'],
                            observations=draft['observations'], basis_name=draft['basis'],
                            fit_options=draft['fit_options']), rows, states)
    for s, (label, aid, gid) in zip(sites, rows):
        q = math.fsum(t['probability'] for t in states if not aid or t['choices'][aid] == gid)
        require(abs(q-s['occupancy']) < 1e-12,
                f"{label}: complete-state occupancy {q:.12g} differs from CIF {s['occupancy']:.12g}")
    from .disorder_pairs import check_mates
    check_mates(sites, rows, states)
    formula = None
    for state in states:
        counts = Counter(s['Z'] for s, (_, a, g) in zip(sites, rows) if not a or state['choices'][a] == g)
        require(counts and (formula is None or formula == counts),
                'Each complete configuration needs the same nonempty composition')
        require(sum(z*n for z, n in counts.items()) % 2 == 0, 'Odd electron count is not neutral closed-shell RHF')
        formula = counts
    return spec


def save(draft, rows, shifts, states, destination, *, confirmed):
    require(confirmed is True, 'Confirm the complete neutral molecules, images and joint probabilities')
    spec = recipe(draft, rows, shifts, states)
    spec.update(complete_molecules_confirmed=True, neutral_closed_shell_confirmed=True,
                explicit_joint_state_model_confirmed=True)
    path = Path(destination).expanduser().absolute()
    require(path.parent.is_dir() and not path.is_symlink() and not path.exists(), 'Select a new recipe path')
    text = json.dumps(spec, indent=2, allow_nan=False)+'\n'
    require(digest(Path(draft['path'])) == draft['sha256'] and
            digest(Path(draft['observations'])) == draft['obs_sha256'], 'Input changed; reload CIF and reflections')
    with path.open('x', encoding='utf8') as stream:
        stream.write(text)
    return dict(path=str(path), sha256=digest(path), source=draft['path'], source_sha256=draft['sha256'],
                observations_sha256=draft['obs_sha256'], status='new_recipe_native_preparation_required',
                source_QM_verified=False)
