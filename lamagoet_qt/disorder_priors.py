"""Explicit ADP prior editing for the molecular full-cell workflow."""
from copy import deepcopy
import math
import re

from .restraint_table import apply_distance_rows, number


BOHR2 = .5291772108**2
COMPONENT = ('SIMU', 'ISOR')
METRICS = (*COMPONENT, 'rigid_bond_cartesian')
DISTANCES = ('DFIX', 'DANG', 'SADI')


def sigma_key(kind):
    return 'sigma_component_bohr2' if kind in COMPONENT else 'sigma_cartesian_bohr2'


def _key(prior):
    return prior['kind'], tuple(sorted(s for s in (prior['first'], prior['second']) if s is not None))


def check_rigid_pair(recipe, first, second):
    """Reject explicit conflicts early; the native orbit map remains authoritative."""
    if recipe.get('schema') != 'tonto_explicit_general_disorder_groups_v1':
        return
    conditions = [(assembly['id'], group['id']) for assembly in recipe['assemblies']
                  for group in assembly['groups']
                  if first in group['sites'] or second in group['sites']]
    if not any(all(row['choices'][a] == g for a, g in conditions)
               for row in recipe['joint_states']):
        raise ValueError('Rigid-bond endpoints must coexist in a complete configuration')


def prior_rows(recipe):
    """Return editable native rows, never expand an imported SHELXL card."""
    for prior in recipe['fit_options'].get('priors', []):
        kind = prior['kind']
        if kind not in METRICS:
            continue  # e.g. Cartesian similarity is not SIMU. Preserve verbatim.
        key = sigma_key(kind)
        if set(prior) != {'kind', 'first', 'second', key}:
            raise ValueError('Invalid ADP prior fields or metric')
        sigma = prior[key]
        if type(sigma) not in (float, int) or not math.isfinite(sigma) or sigma <= 0:
            raise ValueError('Invalid ADP prior sigma')
        names = [prior['first']] if kind == 'ISOR' else [prior['first'], prior['second']]
        yield dict(kind=kind, value=None, sigma=sigma * BOHR2, labels=names,
                   source_text='Recipe: explicit ADP prior (Å²)', issues=[],
                   native_prior=deepcopy(prior), origin='explicit recipe')


def apply_rows(recipe, rows, labels):
    """Apply selected distances as before. Merge only explicitly selected ADP priors."""
    distances = [r for r in rows if r['kind'] in DISTANCES]
    if any(r.get('native_prior') for r in distances):
        raise ValueError('Do not convert an ADP prior to a distance; add a new row')
    result = apply_distance_rows(recipe, distances, labels)
    adps = [r for r in rows if r['kind'] not in DISTANCES]
    if not adps:
        return result
    opts = result['fit_options']
    if opts.get('absolute_prior_sigmas_confirmed') is not True:
        raise ValueError('ADP restraints require an explicit absolute-sigma molecular recipe')
    priors = opts['priors']
    locations = {_key(prior): i for i, prior in enumerate(priors)}
    if len(locations) != len(priors):
        raise ValueError('Duplicate prior in recipe; resolve explicitly first')
    seen = set()
    for r in adps:
        kind = r['kind']
        if (kind not in METRICS or r.get('issues') or r.get('native_group')
                or r.get('origin') not in ('manual', 'explicit recipe')):
            raise ValueError('For ADP restraints use new explicit rows; imported cards are inspection only')
        if r.get('value') not in (None, ''):
            raise ValueError('An ADP restraint uses the sigma field only; leave Value empty')
        sigma = number(r.get('sigma'))
        if sigma is None or sigma <= 0 or not math.isfinite(sigma/BOHR2):
            raise ValueError('Enter a finite positive ADP sigma in Å²')
        names = r['labels']
        size = 1 if kind == 'ISOR' else 2
        if not names or len(names) % size or any(
                not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}', s) or s not in labels for s in names):
            raise ValueError('Use known original ASU labels: individual sites for ISOR, consecutive pairs otherwise')
        original = r.get('native_prior')
        if original and (original['kind'] != kind or len(names) != size):
            raise ValueError('Add a new row for new ADP restraints; edit only sigma on a recipe row')
        for start in range(0, len(names), size):
            first = names[start]
            second = names[start+1] if size == 2 else None
            if first == second:
                raise ValueError('An ADP pair requires two distinct labels')
            if kind == 'rigid_bond_cartesian':
                check_rigid_pair(recipe, first, second)
            p = dict(kind=kind, first=first, second=second)
            key = _key(p)
            if key in seen:
                raise ValueError('Duplicate or reversed ADP restraint selection')
            seen.add(key)
            metric = sigma_key(kind)
            p[metric] = sigma/BOHR2
            if original:
                if (key not in locations or priors[locations[key]] != original
                        or (first, second) != (original['first'], original['second'])):
                    raise ValueError('Prior mismatch: edit only the sigma of a loaded recipe restraint')
                if sigma != original[metric]*BOHR2:
                    priors[locations[key]] = p
            elif key in locations:
                raise ValueError('This prior already exists; edit its original row')
            else:
                priors.append(p)
    if len(priors) > 512:
        raise ValueError('At most 512 explicit prior entries supported')
    return result
