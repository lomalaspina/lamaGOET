"""Site-occupancy information in a specified complete-state model, not fit rank."""
import math


def _integer_rank(rows, columns):
    """Exact elimination of integer rows, with common factors removed."""
    basis = {}
    for row in rows:
        for column in range(columns):
            value = row[column]
            if not value:
                continue
            if column not in basis:
                basis[column] = row
                break
            pivot = basis[column]
            row = [pivot[column]*a - value*b for a, b in zip(row, pivot)]
            divisor = math.gcd(*row)
            if divisor > 1:
                row = [a//divisor for a in row]
        if len(basis) == columns:
            break
    return len(basis)


def occupancy_information(record, manifest):
    """Rank of d(M B W)/dW, eliminating the last normalized orbit weight."""
    orbits = record.get('orbits')
    if orbits is None:  # Legacy input-only previews without a stored action.
        return None
    labels = orbits['orbit_index']
    free = record['free_population_parameters']
    if not (type(free) is int and 0 <= free < 64 and orbits['index_base'] == 0
            and 0 < len(labels) <= 256 and all(type(o) is int for o in labels)
            and set(labels) == set(range(free+1))
            and len(record['starting_orbit_weights']) == free+1):
        raise ValueError('Invalid complete-state population map')
    sizes = [labels.count(o) for o in range(free+1)]
    membership = manifest['membership']
    if not (0 < len(membership) == len(manifest['site_labels']) <= 10000
            and len(orbits['occupancy_map']) == len(membership)):
        raise ValueError('Incomplete occupancy map')
    rows = set()
    for member, expected in zip(membership, orbits['occupancy_map']):
        if len(member) != len(labels) or any(type(m) is not bool for m in member):
            raise ValueError('Invalid complete-state membership')
        counts = [0]*(free+1)
        for present, orbit in zip(member, labels):
            counts[orbit] += present
        if [c/n for c,n in zip(counts,sizes)] != expected:
            raise ValueError('Inconsistent orbit occupancies')
        # Scale column o by n_o*n_last to avoid a numerical rank tolerance.
        rows.add(tuple(counts[o]*sizes[-1] - counts[-1]*sizes[o] for o in range(free)))
    rank = _integer_rank(rows, free) if free else 0
    return dict(rank=rank, undetermined=free-rank)


def occupancy_lines(data):
    info = data.get('occupancy_information')
    if info is None:
        return []
    free = data['free_population_parameters']
    if not free:
        return ['Symmetry fixes the state populations. There is no free population parameter.']
    lines = [f"Site occupancies constrain {info['rank']} of {free} population combinations for these states."]
    if info['undetermined']:
        lines += ['Different joint populations give the same site occupancies. Check the allowed states.',
                  'This is not a test of whether the diffraction data distinguish their densities.']
    return lines


def configuration_lines(data):
    """Show individual state probabilities, never the orbit sum as each state."""
    if not any(key in data for key in ('configuration_orbits', 'configuration_probabilities',
                                       'configuration_esds')):
        return []  # Older starting previews: do not infer the ordering.
    orbit = data.get('configuration_orbits', [])
    prob = data.get('configuration_probabilities', [])
    fitted = data.get('source_mode') == 'continue'
    errors = data.get('configuration_esds')
    groups = data.get('orbits', [])
    weights = data.get('starting_orbit_weights', [row['population'] for row in groups])
    if not (0 < len(orbit) == len(prob) <= 256 and 0 < len(weights) <= 64
            and len(weights) == data['free_population_parameters']+1
            and all(type(i) is int for i in orbit) and set(orbit) == set(range(len(weights)))
            and all(type(p) in (int,float) and 0 < p <= 1 for p in prob)
            and abs(math.fsum(prob)-1) <= 1e-12
            and len(orbit) == data.get('states', len(orbit))):
        raise ValueError('Invalid complete-state probabilities')
    if fitted:
        if not (len(groups) == len(weights) and isinstance(errors,list) and len(errors) == len(prob)
                and all(math.isfinite(s) and s >= 0 for s in errors)):
            raise ValueError('Incomplete conditional state uncertainties')
    elif errors is not None:
        raise ValueError('Starting probabilities have no fitted uncertainties')
    sizes = [orbit.count(i) for i in range(len(weights))]
    lines = ['Complete-state probabilities (conditional ESDs):' if fitted else
             'Complete-state probabilities (starting values only):']
    for c, (i, value) in enumerate(zip(orbit,prob),1):
        if not math.isclose(value, weights[i]/sizes[i], rel_tol=1e-12, abs_tol=1e-14):
            raise ValueError('State probability disagrees with its symmetry orbit')
        suffix = ''
        if fitted:
            sigma = errors[c-1]
            if not math.isclose(sigma, groups[i]['conditional_esd']/sizes[i], rel_tol=1e-9, abs_tol=1e-14):
                raise ValueError('State uncertainty disagrees with its symmetry orbit')
            suffix = f' ± {sigma:.8g}' if len(weights)>1 else ' (fixed by symmetry)'
        lines.append(f'  State {c}, orbit {i+1}: {value:.10g}{suffix}')
    return lines
