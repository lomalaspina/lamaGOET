"""Bounded scalar Gaussian-cube I/O. Cartesian Å internally, explicit field units.

Positive voxel counts denote Bohr coordinates; consistently negative counts
support the common Å-coordinate convention. Scalar units are NOT inferred
from coordinate units. Orbital/multifield cubes are rejected explicitly.
"""
from dataclasses import dataclass
from pathlib import Path
import numpy as np

BOHR=0.529177210903
MAX_VOXELS=4_000_000
ELEMENTS=('X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og').split()

@dataclass
class CubeGrid:
    origin: np.ndarray
    axes: np.ndarray  # three voxel vectors, rows
    values: np.ndarray
    atoms: list  # (atomic number, charge, Cartesian Å)
    comments: tuple
    value_units: str = 'unspecified'
    field_kind: str = 'unspecified'

    def validate(self):
        if self.values.ndim!=3 or any(n<2 for n in self.values.shape) or self.values.size>MAX_VOXELS:
            raise ValueError('Cube grid must have 2+ points per axis and at most4,000,000 voxels')
        if self.origin.shape!=(3,) or self.axes.shape!=(3,3) or abs(np.linalg.det(self.axes))<1e-16:
            raise ValueError('Invalid or singular cube geometry')
        if not all(np.isfinite(a).all() for a in (self.origin,self.axes,self.values)):
            raise ValueError('Cube contains nonfinite geometry or values')
        if len(self.atoms)>10000:raise ValueError('Cube atom count exceeds limit')
        for z,charge,position in self.atoms:
            if not 0<=z<len(ELEMENTS) or np.shape(position)!=(3,) or not np.isfinite([charge,*position]).all():
                raise ValueError('Invalid cube atom')
        return self

    def in_density_A3(self, input_units):
        if input_units not in ('bohr^-3','angstrom^-3'):
            raise ValueError('Explicit density units are required')
        if self.value_units!='unspecified' and self.value_units!=input_units:
            raise ValueError('Selected scalar units conflict with explicit cube metadata')
        return self.values/BOHR**3 if input_units=='bohr^-3' else self.values.copy()

    def surfaces(self,isovalue,input_units):
        from .adp_cloud import _isosurface
        if not np.isfinite(isovalue) or isovalue<=0:raise ValueError('Isovalue must be finite and positive')
        data=self.in_density_A3(input_units);result=[]
        for sign in (1,-1):
            field=sign*data
            if not field.min()<isovalue<field.max():continue
            v,f=_isosurface(field,isovalue,np.zeros(3),np.ones(3))
            # A cube may be nonorthogonal or left handed; preserve world geometry
            # and outward normals after the affine transform.
            v=self.origin+v@self.axes
            if np.linalg.det(self.axes)<0:f=f[:,[0,2,1]]
            result.append((sign,v,f))
        return result


def read_cube(filename):
    path=Path(filename)
    if path.stat().st_size>256*1024*1024:raise ValueError('Cube exceeds256MiB input limit')
    with path.open() as stream:
        comments=(stream.readline().rstrip(),stream.readline().rstrip())
        row=stream.readline().split()
        if len(row) not in (4,5):raise ValueError('Invalid cube origin/header')
        n=int(row[0]);origin=np.array([float(v.replace('D','E').replace('d','e')) for v in row[1:4]])
        if n<0 or (len(row)==5 and int(row[4])!=1):raise ValueError('Orbital/multiple-field cubes are not supported')
        if n>10000:raise ValueError('Cube atom count exceeds limit')
        sizes=[];axes=[]
        for _ in range(3):
            row=stream.readline().split()
            if len(row)!=4:raise ValueError('Invalid cube axis')
            sizes.append(int(row[0]));axes.append([float(v.replace('D','E').replace('d','e')) for v in row[1:]])
        if not(all(s>0 for s in sizes) or all(s<0 for s in sizes)):
            raise ValueError('Mixed-sign/zero cube axis counts are ambiguous')
        factor=BOHR if sizes[0]>0 else 1.
        shape=tuple(abs(s) for s in sizes)
        if min(shape)<2 or np.prod(shape,dtype=object)>MAX_VOXELS:raise ValueError('Unsupported cube size: maximum4,000,000 voxels')
        atoms=[]
        for _ in range(n):
            row=stream.readline().split()
            if len(row)!=5:raise ValueError('Invalid cube atom record')
            vals=[float(v.replace('D','E').replace('d','e')) for v in row[1:]]
            atoms.append((int(row[0]),vals[0],np.array(vals[1:])*factor))
        # Strict token parsing: no truncated, trailing or malformed values accepted.
        values=np.empty(int(np.prod(shape)));i=0
        for line in stream:
            for token in line.split():
                if i==len(values):raise ValueError('Cube has excess scalar values')
                values[i]=float(token.replace('D','E').replace('d','e'));i+=1
        if i!=len(values):raise ValueError('Cube scalar field is truncated')
    text=' '.join(comments)
    units='bohr^-3' if 'LAMAGOET_UNITS=bohr^-3' in text else ('angstrom^-3' if 'LAMAGOET_UNITS=angstrom^-3' in text else 'unspecified')
    kind='probability_density' if 'LAMAGOET_FIELD=probability_density' in text else ('residual_density' if 'LAMAGOET_FIELD=residual_density' in text else 'unspecified')
    return CubeGrid(origin*factor,np.asarray(axes)*factor,values.reshape(shape),atoms,comments,units,kind).validate()


def write_probability_cube(filename,model):
    """Export only a tested PDF grid. Never overwrite an existing file."""
    origin,axes,field=model.verified_grid()
    atoms=[]
    for a in model.data['atoms']:
        if a['element'] not in ELEMENTS:raise ValueError('Unsupported cube element '+a['element'])
        z=ELEMENTS.index(a['element']);atoms.append((z,float(z),np.array(a['mean_cartesian'])))
    cube=CubeGrid(origin,axes,field,atoms,(), 'angstrom^-3','probability_density').validate()
    mass=float(cube.values.sum()*abs(np.linalg.det(cube.axes)))
    if abs(mass-1)>=2e-4 or cube.values.min()<0:raise ValueError('Probability cube fails normalization/positivity')
    path=Path(filename)
    # All checks precede exclusive creation; no silent renormalization.
    try:
        with path.open('x') as stream:
            stream.write('lamaGOET '+model.data['target_label']+' displacement probability, NOT electron density\n')
            stream.write('LAMAGOET_FIELD=probability_density LAMAGOET_UNITS=bohr^-3; coordinates Bohr\n')
            stream.write(f'{len(atoms):5d} '+' '.join(f'{x/BOHR:.12e}' for x in origin)+'\n')
            for n,axis in zip(field.shape,axes):stream.write(f'{n:5d} '+' '.join(f'{x/BOHR:.12e}' for x in axis)+'\n')
            for z,c,p in atoms:stream.write(f'{z:5d} {c:.8e} '+' '.join(f'{x/BOHR:.12e}' for x in p)+'\n')
            values=field.ravel()*BOHR**3
            for i in range(0,len(values),6):stream.write(' '.join(f'{x:.12e}' for x in values[i:i+6])+'\n')
    except FileExistsError:raise
    return dict(path=str(path),integral=mass,shape=field.shape,units='probability/bohr^3',coordinate_units='bohr')
