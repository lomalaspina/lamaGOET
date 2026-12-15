"""Per-atom Gram–Charlier selections shared by GUI and both shell runners."""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

if __name__ == '__main__' and not __package__:
    # The two runners invoke this script by absolute path outside the repo.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'lamagoet_qt'

def groups_from_options(atoms: str, third: bool, fourth: bool, extra: str) -> list[dict]:
    rows = json.loads(extra or '[]')
    if not isinstance(rows, list):
        raise ValueError('Additional Gram–Charlier groups must be a JSON list.')
    rows = ([dict(atoms=atoms, third=third, fourth=fourth)] if atoms.strip() else []) + rows
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'atoms', 'third', 'fourth'}:
            raise ValueError('Each Gram–Charlier group needs atom labels and third/fourth flags.')
        if not isinstance(row['atoms'], str) or any(type(row[k]) is not bool for k in ('third','fourth')):
            raise ValueError('Invalid Gram–Charlier group types.')
        labels = row['atoms'].split()
        if not labels and not row['third'] and not row['fourth']:
            continue
        if not labels or not (row['third'] or row['fourth']):
            raise ValueError('Every Gram–Charlier group needs labels and at least one order.')
        for label in labels:
            # Do not allow an atom label to inject Tonto commands or braces.
            if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.()+-]*', label):
                raise ValueError(f'Invalid Gram–Charlier atom label: {label}')
            if label.casefold() in seen:
                raise ValueError(f'Gram–Charlier groups must be disjoint; repeated label: {label}')
            seen.add(label.casefold())
        result.append(dict(atoms=' '.join(labels),third=row['third'],fourth=row['fourth']))
    if not result:
        raise ValueError('Select at least one Gram–Charlier atom and order.')
    return result

def _input_labels(path: Path) -> list[str]:
    from .crystal import CifError, CrystalStructure, _parse
    try:
        structure = CrystalStructure.from_cif(path)
    except CifError as exc:
        # Tonto can resolve a space group without explicit operations. In
        # that case check membership only; never infer symmetry or aliases.
        if 'no explicit symmetry operations' in str(exc):
            _, loops = _parse(path.read_text(encoding='utf-8', errors='replace'))
            for tags, rows in loops:
                for key in ('_atom_site_label', '_atom_site_cartn_label'):
                    if key in tags:
                        return [row[tags.index(key)] for row in rows]
        raise ValueError(f'Cannot check Gram–Charlier labels in {path.name}: {exc}') from exc
    return [atom.label for atom in structure.asymmetric_unit()]


def validate_targets(groups: list[dict], *, cif=None, tsf=None) -> None:
    """Check the input used by the fit, not a grown/latest image in the viewer."""
    if tsf is not None:
        from .saved_factors import reference_labels
        source = 'saved TSF'
        labels = reference_labels(tsf)
    else:
        path = Path(cif)
        if path.suffix.lower() == '.pdb':
            return  # The ELMO/PDB route has no CIF label loop.
        source = 'input CIF'
        labels = _input_labels(path)
    counts = Counter(labels)
    invalid = [label for group in groups for label in group['atoms'].split()
               if counts[label] != 1]
    if invalid:
        available = [label for label, n in counts.items() if n == 1]
        examples = ', '.join(available[:32]) + (' …' if len(available) > 32 else '')
        raise ValueError(
            f'Unknown or ambiguous Gram–Charlier labels in the {source}: '
            f'{", ".join(invalid)}. Use exact asymmetric-unit labels, not '
            f'numbered symmetry copies. Available labels: {examples or "none"}.')


def keywords(groups: list[dict]) -> str:
    selectors = {(True,False):'refine_3rd_order_for_atoms',
                 (False,True):'refine_4th_order_only_for_atoms',
                 (True,True):'refine_3rd_and_4th_order_for_atoms'}
    lines=[]
    for flags,word in selectors.items():
        labels=' '.join(g['atoms'] for g in groups if (g['third'],g['fourth']) == flags)
        if labels: lines.append(f'         {word}= {{ {labels} }}')
    return '\n'.join(lines)+'\n'

def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument('--atoms',default='')
    parser.add_argument('--third',choices=['true','false'],default='false')
    parser.add_argument('--fourth',choices=['true','false'],default='false')
    parser.add_argument('--extra',default='[]')
    parser.add_argument('--validate',action='store_true')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--cif')
    source.add_argument('--tsf')
    args=parser.parse_args()
    try:
        groups=groups_from_options(args.atoms,args.third=='true',args.fourth=='true',args.extra)
        if args.cif is not None or args.tsf is not None:
            validate_targets(groups, cif=args.cif, tsf=args.tsf)
        if not args.validate: print(keywords(groups),end='')
    except (ValueError,TypeError,OSError) as exc:
        print(f'lamaGOET Gram–Charlier selection error: {exc}',file=sys.stderr)
        return 2
    return 0

if __name__=='__main__': raise SystemExit(main())
