"""Exact CRYSTAL deck matching apart from the title and exact signed coordinate zeros."""
from decimal import Decimal,InvalidOperation
from pathlib import Path
import re
from lamagoet_tools.crystal_geometry import input_geometry

def coordinate_zero_canonical(path):
    _,atoms,_=input_geometry(path)
    rows=Path(path).read_bytes().decode('utf-8').splitlines(keepends=True)
    for index in range(6,6+len(atoms)):
        tokens=list(re.finditer(r'\S+',rows[index]))
        # Replace only the sign character, preserving every other input byte.
        line=list(rows[index])
        for token in tokens[1:]:
            value=token.group()
            try:zero=Decimal(value.replace('D','E').replace('d','e'))==0
            except InvalidOperation:zero=False
            if value.startswith('-') and zero:line[token.start()]=' '
        rows[index]=''.join(line)
    return ''.join(rows)

def input_match(saved,current):
    old, new = Path(saved).read_bytes(), Path(current).read_bytes()
    if old == new:
        return 'byte_exact'
    # Parse both before discarding the first record: this rule is specific
    # to the title of a CRYSTAL deck, not arbitrary text or another backend.
    a, b = coordinate_zero_canonical(saved), coordinate_zero_canonical(current)
    if a == b:
        return 'coordinate_signed_zero_only'
    if a.partition('\n')[2] == b.partition('\n')[2]:
        if old.partition(b'\n')[2] == new.partition(b'\n')[2]:
            return 'title_only'
        return 'title_and_coordinate_signed_zero'
    raise ValueError('Generated input is not byte-identical apart from the CRYSTAL title and exact signed coordinate zero')
