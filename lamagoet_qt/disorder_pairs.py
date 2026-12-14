"""Compile reviewed binary alternatives into the ordinary whole-state recipe."""
from collections import defaultdict
import math

from .disorder_groups import require, edit_groups


def mapped_sites(loaded):
    """Keep recipe identities and unwrapped coordinates, even for renamed mates."""
    if 'sites' in loaded:
        return loaded['sites']
    import numpy as np
    from .disorder_cif import inventory
    source = loaded['references']['input_cif']
    draft = inventory(source['path'])
    require(draft['sha256'] == source['sha256'], 'CIF changed; reload the recipe')
    full, sites = loaded['spec']['fullcell'], draft['sites']
    require(len(sites) == len(full['site_labels']), 'Full-site inventory differs from the CIF')
    xyz = np.array([s['xyz'] for s in sites])
    direct = np.asarray(draft['direct'])
    used, result = set(), []
    for label, point, z in zip(full['site_labels'], full['fractional_sites'], full['atomic_numbers']):
        delta = xyz - point
        matches = np.flatnonzero(np.linalg.norm((delta - np.rint(delta)) @ direct.T, axis=1) <= 1e-7)
        require(len(matches) == 1 and matches[0] not in used and sites[matches[0]]['Z'] == z,
                'No unique CIF image for ' + label)
        used.add(matches[0])
        result.append(dict(sites[matches[0]], label=label, xyz=point))
    return result


def families(sites):
    parents = defaultdict(list)
    for site in sites:
        parents[site['parent']].append(site)
    return parents


def check_mates(sites, rows, states):
    """Never take both images of a minus-tagged pair, even at identical q."""
    by_label = {label: (a, g) for label, a, g in rows}
    for parent, images in families(sites).items():
        if not images[0]['tags'][1].startswith('-') or len(images) != 2:
            continue
        for state in states:
            if all(not a or state['choices'][a] == g
                   for a, g in (by_label[s['label']] for s in images)):
                raise ValueError(f'{parent}: mutually exclusive CIF symmetry mates occur together')


def exclusive_pairs(sites):
    """Requested template for two images per split site. No suffix guessing."""
    pairs = []
    for parent, images in families(sites).items():
        if images[0]['occupancy'] == 1:
            continue
        require(len(images) == 2 and images[0]['occupancy'] == .5,
                f'{parent}: expected two half-occupied images; specify local alternatives manually')
        images = sorted(images, key=lambda s: s['operation'] != 'x,y,z')
        a, b = (s['label'] for s in images)
        pairs.append((parent, a, a, b, b))
    return pairs


def ordinary_pairs(sites):
    """Suggest one binary choice per CIF assembly and operation, by explicit tags."""
    groups = {}
    for s in sites:
        if s['occupancy'] == 1:
            continue
        aid, gid = s['tags']
        require(all(v not in ('', '.', '?', '0') and not v.startswith('-') for v in (aid, gid)),
                'Ordinary pairing needs explicit ordinary CIF assembly and group tags. '
                'Use symmetry mates or enter the pairs manually.')
        groups.setdefault((aid, s['operation']), {}).setdefault(gid, []).append(s['label'])
    result = []
    for i, ((aid, op), parts) in enumerate(groups.items(), 1):
        require(len(parts) == 2, f'{aid} at {op}: expected two alternatives; review the full-site table')
        a, b = sorted(parts)
        result.append((f'{aid}_{i}', a, ' '.join(parts[a]), b, ' '.join(parts[b])))
    return result


def compile_pairs(sites, pairs, mixed=None):
    """Every row gives assembly, first ID/sites, second ID/sites. Link by column."""
    require(1 <= len(pairs) <= 64, 'Enter 1 to 64 pairs; combine sites in one PART where appropriate')
    partial = {s['label']: s for s in sites if s['occupancy'] < 1}
    selected = {}
    left, right = {}, {}
    for assembly, g1, labels1, g2, labels2 in pairs:
        require(assembly and assembly not in left, 'Each row needs a different assembly name')
        require(g1 and g2 and g1 != g2, f'{assembly}: name both alternative PARTs differently')
        left[assembly], right[assembly] = g1, g2
        for group, names in ((g1, labels1), (g2, labels2)):
            labels = names.replace(',', ' ').split()
            require(labels, f'{assembly}: add the sites for {group}')
            for label in labels:
                require(label in partial, f'{label}: unknown or fully occupied site')
                require(label not in selected, f'{label}: assign each site only once')
                selected[label] = (assembly, group)
    missing = partial.keys() - selected.keys()
    require(not missing, 'Missing partially occupied sites: ' + ', '.join(sorted(missing)))
    rows = [(s['label'], *selected.get(s['label'], ('',''))) for s in sites]
    p = partial[next(iter(selected))]['occupancy']
    if mixed is None:
        configs = [(left, p), (right, 1-p)]
    else:
        require(len(pairs) == 2, 'Four-state template requires exactly two binary assemblies')
        require(math.isfinite(mixed) and 0 < mixed < min(p, 1-p),
                'Enter a mixed-state probability strictly between 0 and min(p, 1-p)')
        a, b = left
        configs = [(left, p-mixed), ({a:left[a], b:right[b]}, mixed),
                   ({a:right[a], b:left[b]}, mixed), (right, 1-p-mixed)]
    states = [dict(choices=choice, probability=q) for choice, q in configs]
    edit_groups({'fullcell': {'site_labels': [s['label'] for s in sites]}}, rows, states)
    check_mates(sites, rows, states)
    for label, (a, g) in selected.items():
        expected = math.fsum(q for choice, q in configs if choice[a] == g)
        require(abs(expected - partial[label]['occupancy']) < 1e-12,
                f'{label}: linked probabilities disagree with CIF occupancy. Check the row order or swap sides.')
    return rows, states
