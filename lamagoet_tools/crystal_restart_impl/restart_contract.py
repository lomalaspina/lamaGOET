"""Restricted ordinary input grammar for validated Natrolite restart reuse."""
from dataclasses import dataclass
import hashlib
import math
import re
from .geometry_evidence import validate_orbits


class Unsupported(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Unsupported(message)


def canonical(text):
    return '\n'.join(' '.join(s.split()) for s in text.splitlines()[1:] if s.strip())


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass
class Deck:
    title: str
    geometry: list[str]  # CRYSTAL ... edits, excluding its terminator
    basis: list[str]     # starts with END (explicit) or BASISSET (named)
    scf: list[str]       # including final END
    numbers: list[int]
    positions: list[list[float]]
    lengths: list[float]

    def plain(self):
        return '\n'.join([self.title,*self.geometry,*self.basis,*self.scf])+'\n'

    def invariants(self):
        return [self.geometry[:5],self.numbers,self.geometry[5+len(self.numbers):],self.basis,self.scf]


def parse(text):
    rows=[' '.join(s.split()) for s in text.splitlines() if s.strip()]
    require(len(rows)>10 and rows[1]=='CRYSTAL','Only ordinary 3D CRYSTAL input is supported')
    require(rows[2]=='0 0 0','Only the validated conventional-cell setting is supported')
    require(rows[3].isdigit() and 16<=int(rows[3])<=74,'Changed-geometry reuse currently requires orthorhombic numeric space group')
    lengths=[float(x) for x in rows[4].split()]
    require(len(lengths)==3 and all(math.isfinite(x) and x>0 for x in lengths),'Invalid orthorhombic cell')
    require(rows[5].isdigit() and 0<int(rows[5])<10000,'Invalid independent atom count')
    n=int(rows[5]);numbers=[];positions=[]
    for row in rows[6:6+n]:
        fields=row.split();require(len(fields)==4 and fields[0].isdigit(),'Invalid atom row')
        z=int(fields[0]);xyz=[float(s.replace('D','E')) for s in fields[1:]]
        require(1<=z<=118 and all(math.isfinite(x) for x in xyz),'Unsupported element/coordinate')
        numbers.append(z);positions.append(xyz)
    end=6+n
    while end<len(rows) and rows[end] in ('KEEPSYMM','NOSHIFT'):
        end+=1
    require(end<len(rows) and rows[end] in ('END','BASISSET'),'Unsupported geometry editing/supercell directive')
    require(len(rows[6+n:end])==len(set(rows[6+n:end])),'Duplicate geometry directive')
    if rows[end]=='BASISSET':
        require(end+2<len(rows),'Missing named basis')
        basis_end=end+2
    else:
        require('ENDBS' in rows[end+1:],'Explicit restart basis must terminate with ENDBS')
        basis_end=rows.index('ENDBS',end+1)+1
        require('99 0' in rows[end+1:basis_end],'Incomplete explicit basis')
    scf=rows[basis_end:]
    require(scf and scf[-1]=='END','Incomplete SCF block')
    # Positive whitelist of supported plain block3 options; do not reinterpret
    # spin, optimization, frequency, external geometry or unusual SCF commands.
    arity={'BIPOSIZE':1,'ILASIZE':1,'SHRINK':1,'TOLINTEG':1,'TOLDEE':1,'MAXCYCLE':1,
           'FMIXING':1,'DIIS':0,'NODIIS':0,'TOLPSEUD':1,'EXCHSIZE':1}
    i=0;seen=set()
    while i<len(scf)-1:
        key=scf[i];require(key not in seen,'Duplicate SCF directive');seen.add(key)
        if key=='DFT':
            require(i+2<len(scf) and scf[i+1] in ('PBE','PBE0','B3LYP','BLYP','HF') and scf[i+2]=='END',
                    'Unsupported functional/spin/grid block')
            i+=3
        else:
            require(key in arity,'Unsupported SCF directive: '+key)
            count=arity[key];require(i+count<len(scf)-1,'Missing SCF option value')
            if count:
                try:values=[float(s.replace('D','E')) for s in scf[i+1].split()]
                except ValueError:raise Unsupported('Invalid SCF option value')
                require(values and all(math.isfinite(x) for x in values),'Nonfinite SCF option')
            i+=count+1
    return Deck(rows[0],rows[1:end],rows[end:basis_end],scf,numbers,positions,lengths)


def maximum_displacement(a,b):
    # No wrapping: a jump to another periodic image must be reconciled before
    # restart, not quietly declared a small displacement by this guard.
    require(len(a.positions)==len(b.positions),'Atom count changed')
    return max(math.sqrt(sum(((x-y)*l)**2 for x,y,l in zip(p,q,a.lengths)))
               for p,q in zip(a.positions,b.positions))
