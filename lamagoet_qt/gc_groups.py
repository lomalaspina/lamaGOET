"""Per-atom Gram–Charlier selections shared by GUI and both shell runners."""
from __future__ import annotations
import argparse
import json
import re
import sys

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
    args=parser.parse_args()
    try:
        groups=groups_from_options(args.atoms,args.third=='true',args.fourth=='true',args.extra)
        if not args.validate: print(keywords(groups),end='')
    except (ValueError,TypeError) as exc:
        print(f'lamaGOET Gram–Charlier selection error: {exc}',file=sys.stderr)
        return 2
    return 0

if __name__=='__main__': raise SystemExit(main())
