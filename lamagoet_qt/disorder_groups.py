"""Edit explicit full-site groups, never infer chemistry or launch a calculation."""
from pathlib import Path
import copy
import hashlib
import json
import math
import os

SCHEMA = 'tonto_explicit_general_disorder_groups_v1'
FIELDS = {'schema', 'input_cif', 'observations', 'basis_name', 'fullcell',
          'assemblies', 'joint_states', 'fit_options', 'complete_molecules_confirmed',
          'neutral_closed_shell_confirmed', 'explicit_joint_state_model_confirmed'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def assignments(spec):
    labels = spec['fullcell']['site_labels']
    assigned = {}
    ids = set()
    require(isinstance(spec['assemblies'], list) and 1 <= len(spec['assemblies']) <= 64,
            'Declare 1..64 assemblies explicitly')
    for assembly in spec['assemblies']:
        require(isinstance(assembly, dict) and set(assembly) == {'id', 'groups'},
                'Unknown/missing assembly fields cannot be discarded')
        aid = assembly['id']
        require(isinstance(aid, str) and aid and aid == aid.strip(), 'Nonempty explicit assembly identifier required')
        require(aid not in ids, 'Duplicate assembly identifier')
        ids.add(aid)
        require(isinstance(assembly['groups'], list) and len(assembly['groups']) >= 2, 'Each assembly needs alternatives')
        group_ids = set()
        for group in assembly['groups']:
            require(isinstance(group, dict) and set(group) == {'id', 'sites'},
                    'Unknown/missing group fields cannot be discarded')
            gid = group['id']
            require(isinstance(gid, str) and gid and gid == gid.strip(), 'Nonempty explicit group identifier required')
            require(gid not in group_ids, 'Duplicate group identifier')
            group_ids.add(gid)
            require(isinstance(group['sites'], list) and group['sites'], 'Every declared group needs sites')
            for label in group['sites']:
                require(label in labels and label not in assigned, 'Unknown or multiply assigned site')
                assigned[label] = (aid, gid)
    return [(label, *assigned.get(label, ('', ''))) for label in labels]


def edit_groups(spec, rows, states):
    """Preserve all geometry/options. Only explicit groups and joint states change."""
    labels = spec['fullcell']['site_labels']
    require([r[0] for r in rows] == labels, 'Site labels/order must remain unchanged')
    groups = {}
    for label, aid, gid in rows:
        require(isinstance(aid, str) and isinstance(gid, str), 'Assembly/group identifiers must be text')
        require(aid == aid.strip() and gid == gid.strip(), 'Identifiers cannot start or end with whitespace')
        require(bool(aid) == bool(gid), 'A site needs both assembly and group, or both blank for common atoms')
        if aid:
            groups.setdefault(aid, {}).setdefault(gid, []).append(label)
    require(1 <= len(groups) <= 64, 'Declare 1..64 assemblies explicitly')
    require(all(len(g) >= 2 for g in groups.values()), 'Each assembly needs at least two nonempty alternative groups')
    require(isinstance(states, list) and 2 <= len(states) <= 256, 'Declare 2..256 complete joint states explicitly')
    seen = set()
    used = set()
    probabilities = []
    for state in states:
        require(set(state) == {'choices', 'probability'} and isinstance(state['choices'], dict), 'Invalid joint state')
        require(set(state['choices']) == set(groups), 'Every joint state must choose one group in every assembly')
        for aid, gid in state['choices'].items():
            require(isinstance(gid, str) and gid in groups[aid], 'Unknown group choice in joint state')
            used.add((aid, gid))
        key = tuple(sorted(state['choices'].items()))
        require(key not in seen, 'Duplicate complete joint state')
        seen.add(key)
        probability = state['probability']
        require(type(probability) in (int, float) and math.isfinite(probability) and 0 < probability < 1,
                'Joint probabilities must be finite and strictly between zero and one')
        probabilities.append(probability)
    require(used == {(a, g) for a in groups for g in groups[a]}, 'Every group must occur in a declared joint state')
    require(abs(math.fsum(probabilities) - 1) <= 1e-14, 'Joint probabilities must sum to one; no automatic normalization')
    result = copy.deepcopy(spec)
    result['assemblies'] = [dict(id=a, groups=[dict(id=g, sites=sites) for g, sites in gs.items()]) for a, gs in groups.items()]
    result['joint_states'] = copy.deepcopy(states)
    return result


def load_recipe(path):
    path = Path(path).expanduser().resolve()
    raw = path.read_bytes()
    spec = json.loads(raw)
    require(set(spec) == FIELDS and spec['schema'] == SCHEMA,
            'Select a general full-site recipe; CIFs, P1 implicit recipes and fit plans are not editable here')
    full = spec['fullcell']
    require(set(full) == {'site_labels', 'fractional_sites', 'atomic_numbers'}, 'Explicit unwrapped full-site geometry required')
    labels = full['site_labels']
    require(isinstance(labels, list) and labels and all(isinstance(x, str) and x for x in labels)
            and len(set(labels)) == len(labels), 'Unique full-site identities required')
    require(len(full['fractional_sites']) == len(full['atomic_numbers']) == len(labels), 'Incomplete full-site geometry')
    require(all(len(x) == 3 and all(type(v) in (int, float) and math.isfinite(v) for v in x)
                for x in full['fractional_sites']), 'Non-finite full-site coordinates')
    require(all(type(z) is int and 1 <= z <= 118 for z in full['atomic_numbers']), 'Invalid atomic numbers')
    for name in ('complete_molecules_confirmed', 'neutral_closed_shell_confirmed', 'explicit_joint_state_model_confirmed'):
        require(spec[name] is True, 'Load a recipe with explicit complete-model confirmations: ' + name)
    edit_groups(spec, assignments(spec), spec['joint_states'])
    references = {}
    for name in ('input_cif', 'observations'):
        reference = (path.parent / spec[name]).resolve()
        require(reference.is_file(), 'Missing referenced input: ' + name)
        references[name] = dict(path=str(reference), sha256=digest(reference))
    return dict(path=str(path), sha256=hashlib.sha256(raw).hexdigest(), spec=spec, references=references)


def save_recipe(loaded, rows, states, destination):
    """New file only; preserve source/reference bytes, geometry, images and options."""
    require(digest(loaded['path']) == loaded['sha256'], 'Source recipe changed; reload before editing')
    for reference in loaded['references'].values():
        require(digest(reference['path']) == reference['sha256'], 'Referenced input changed; reload before editing')
    spec = edit_groups(loaded['spec'], rows, states)
    for name, reference in loaded['references'].items():
        spec[name] = reference['path']  # Keep relative inputs correct when saving elsewhere.
    destination = Path(destination).expanduser().absolute()
    require(destination.parent.is_dir(), 'Destination parent must exist')
    require(not destination.exists() and not destination.is_symlink(), 'Choose a new recipe; existing files are never overwritten')
    text = json.dumps(spec, indent=2, allow_nan=False) + '\n'
    with destination.open('x', encoding='utf-8') as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    return dict(path=str(destination), sha256=digest(destination), source=loaded['path'],
                source_sha256=loaded['sha256'], status='edited_recipe_native_preparation_required',
                references=copy.deepcopy(loaded['references']), states=len(states),
                assemblies=len(spec['assemblies']), source_QM_verified=False)
