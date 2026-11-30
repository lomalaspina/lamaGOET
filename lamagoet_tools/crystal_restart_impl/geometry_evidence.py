"""Read-only CRYSTAL output geometry audit; no nearest-atom reassignment.

Reference and target FIXINDEX tables are deliberately read separately. All
coordinates compared below are the engine's primitive, ordered atom table.
"""
import math
import re

FLOAT = r'[+\-]?(?:\d+\.?\d*|\.\d+)(?:[EeDd][+\-]?\d+)?'


def numbers(row):
    return [float(x.replace('D','E')) for x in re.findall(FLOAT,row)]


def geometry_tables(text):
    tables=[]
    for section in text.split('GEOMETRY FOR WAVE FUNCTION')[1:]:
        m=re.search(r'ATOMS IN THE ASYMMETRIC UNIT\s+(\d+) - ATOMS IN THE UNIT CELL:\s+(\d+)',section)
        if not m:raise ValueError('Missing geometry dimensions')
        n_asym,n_full=map(int,m.groups())
        table=section[m.end():].split('TRANSFORMATION MATRIX')[0]
        rows=re.findall(r'^\s*(\d+)\s+([TF])\s+(\d+)\s+([A-Z]+)\s+('+FLOAT+r')\s+('+FLOAT+r')\s+('+FLOAT+r')\s*$',table,re.M)
        if len(rows)!=n_full:raise ValueError('Truncated primitive atom table')
        atoms=[dict(index=int(row[0]),asymmetric=row[1]=='T',z=int(row[2]),xyz=[float(x) for x in row[4:]]) for row in rows]
        if [a['index'] for a in atoms]!=list(range(1,n_full+1)) or sum(a['asymmetric'] for a in atoms)!=n_asym:
            raise ValueError('Bad ordered atom indices')
        lattice=section.split('DIRECT LATTICE VECTORS CARTESIAN COMPONENTS (ANGSTROM)',1)[1].splitlines()[2:5]
        lattice=[numbers(row) for row in lattice]
        if len(lattice)!=3 or any(len(row)!=3 for row in lattice):raise ValueError('Missing primitive lattice')
        transform=section.split('TRANSFORMATION MATRIX PRIMITIVE-CRYSTALLOGRAPHIC CELL',1)[1].splitlines()[1]
        transform=numbers(transform)
        if len(transform)!=9:raise ValueError('Missing cell transformation')
        ops=[]
        op_section=section.split('ROTATION MATRICES                   TRANSLATORS',1)[1].split('DIRECT LATTICE VECTORS')[0]
        for line in op_section.splitlines():
            fields=numbers(line)
            if not fields:continue
            if len(fields)!=14:raise ValueError('Malformed symmetry operation')
            ops.append(dict(matrix=[fields[2:5],fields[5:8],fields[8:11]],translation=fields[11:14]))
        if not ops:raise ValueError('Missing symmetry operations')
        declared=re.search(r'\*\*\*\*\s+(\d+) SYMMOPS',section)
        if not declared or int(declared[1])!=len(ops):raise ValueError('Incomplete symmetry operation table')
        tables.append(dict(atoms=atoms,lattice=lattice,n_asym=n_asym,n_full=n_full,
                           transform=[transform[:3],transform[3:6],transform[6:]],operations=ops))
    if not tables:raise ValueError('No CRYSTAL wavefunction geometry table')
    return tables


def cartesian_difference(a,b,lattice):
    # Fractional differences are intentionally not wrapped/reassigned.
    d=[x-y for x,y in zip(a,b)]
    return math.sqrt(sum(sum(d[j]*lattice[j][i] for j in range(3))**2 for i in range(3)))


def compare(left,right):
    if (left['n_asym'],left['n_full'])!=(right['n_asym'],right['n_full']):
        raise ValueError('Primitive atom multiplicity changed')
    if left['lattice']!=right['lattice'] or left['transform']!=right['transform'] or left['operations']!=right['operations']:
        raise ValueError('Primitive lattice, setting or symmetry changed')
    if [(a['index'],a['asymmetric'],a['z']) for a in left['atoms']]!=[(a['index'],a['asymmetric'],a['z']) for a in right['atoms']]:
        raise ValueError('Ordered primitive atom identity/multiplicity changed')
    changes=[cartesian_difference(a['xyz'],b['xyz'],left['lattice']) for a,b in zip(left['atoms'],right['atoms'])]
    periodic=[];wrapped=[]
    for a,b in zip(left['atoms'],right['atoms']):
        delta=[x-y for x,y in zip(a['xyz'],b['xyz'])]
        integers=[round(x) for x in delta]
        if any(integers):wrapped.append(a['index'])
        periodic.append(cartesian_difference([x-n for x,n in zip(delta,integers)],[0,0,0],left['lattice']))
    return dict(maximum_ordered_cartesian_difference_A=max(changes),displacements_A=changes,
                maximum_periodic_difference_A=max(periodic),wrapped_primitive_indices=wrapped,
                n_asym=left['n_asym'],n_full=left['n_full'])


def validate_target(table,deck,tolerance=2e-9):
    asymmetric=[a for a in table['atoms'] if a['asymmetric']]
    if [a['z'] for a in asymmetric]!=deck.numbers:raise ValueError('Target asymmetric identity changed')
    errors=[]
    for atom,position in zip(asymmetric,deck.positions):
        expected=[sum(row[j]*position[j] for j in range(3)) for row in table['transform']]
        delta=[x-y-round(x-y) for x,y in zip(atom['xyz'],expected)]
        error=cartesian_difference(delta,[0,0,0],table['lattice']);errors.append(error)
    if max(errors)>tolerance:raise ValueError('Printed effective geometry does not equal destination input')
    return dict(maximum_destination_geometry_error_A=max(errors),tolerance_A=tolerance)


def orbit_partition(table,positions,tolerance=1e-8):
    """Partition operation images by exact site, preserving operation identities.

    Used to reject altered site stabilizers/multiplicities, not to assign labels.
    The engine's operators and conventional-to-primitive transformation are
    bound to the saved successful SCF; unknown output layouts fail closed.
    """
    result=[];all_sites=[]
    for conventional in positions:
        primitive=[sum(row[j]*conventional[j] for j in range(3)) for row in table['transform']]
        representatives=[];partition=[]
        for op in table['operations']:
            xyz=[sum(row[j]*primitive[j] for j in range(3))+t for row,t in zip(op['matrix'],op['translation'])]
            matches=[i for i,p in enumerate(representatives) if all(abs(x-y-round(x-y))<tolerance for x,y in zip(xyz,p))]
            if len(matches)>1:raise ValueError('Ambiguous symmetry orbit')
            if matches:partition.append(matches[0])
            else:partition.append(len(representatives));representatives.append(xyz)
        result.append(partition)
        for point in representatives:
            if any(all(abs(x-y-round(x-y))<tolerance for x,y in zip(point,other)) for other in all_sites):
                raise ValueError('Independent atom sites overlap under symmetry')
        all_sites.extend(representatives)
    return result


def validate_orbits(table,reference,previous,current):
    validate_target(table,reference)
    reference_partition=orbit_partition(table,reference.positions)
    # The generated orbit counts must reproduce the actual ordered full atom
    # table. This checks interpretation of the printed matrices/transformation.
    group_counts=[]
    for atom in table['atoms']:
        if atom['asymmetric']:group_counts.append(0)
        if not group_counts:raise ValueError('Malformed ordered orbit table')
        group_counts[-1]+=1
    if [len(set(part)) for part in reference_partition]!=group_counts:
        raise ValueError('Symmetry orbit interpretation does not match CRYSTAL atom table')
    for deck in (previous,current):
        if orbit_partition(table,deck.positions)!=reference_partition:
            raise ValueError('Site stabilizer or primitive multiplicity changed')
    return dict(reference_site_partition=reference_partition,primitive_multiplicities=group_counts)
