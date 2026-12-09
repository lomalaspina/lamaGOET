"""Accepted Tonto periodic-XCW state -> TREXIO plus exact direct-density bundle.

TREXIO alone represents the variational Bloch projector. The mandatory NPZ
sidecar preserves Tonto's physical P0(R)+inverseFT(delta P(k)) representation;
it must not be replaced by an inverse transform of the absolute projector.
No reference Fock diagonalization, SCF, or invented orbital energies occurs.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile

import numpy as np

from periodic_wavefunction_export import (
    EXPORT_VERSION, ExportError, PeriodicOrbitals, _crystal_to_trexio_permutation,
    read_crystal23_gred_basis, validate_trexio, write_trexio,
)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def read_state(path: Path) -> dict:
    """Parse the versioned native text boundary with bounded dimensions."""
    with path.open() as stream:
        if stream.readline().strip() != 'TONTO_PERIODIC_XCW_EXPORT_V1':
            raise ExportError('not a supported accepted Tonto XCW export')
        def row(n: int, integer: bool = False) -> np.ndarray:
            parts = stream.readline().split()
            if len(parts) != n:
                raise ExportError('truncated or malformed XCW state record')
            values = np.array([float(x.replace('D', 'E')) for x in parts])
            if not np.isfinite(values).all():
                raise ExportError('nonfinite XCW state record')
            if integer:
                if not np.equal(values, np.rint(values)).all():
                    raise ExportError('noninteger XCW dimension or index')
                return values.astype(np.int64)
            return values
        n, nk, ng, na, spin, ne = map(int, row(6, True))
        if min(n, nk, ng, na, ne) < 1 or spin != 1 or ne % 2 or ne > 2*n:
            raise ExportError('unsupported XCW dimensions/spin/electron count')
        # Count the expected minimum text size before allocating dense arrays.
        if n*n*(nk*8+ng*2)*2 > path.stat().st_size:
            raise ExportError('XCW dimensions exceed available state records')
        control = row(4)
        if control[0] < 0 or control[3] <= 0 or control[2] < 0 or control[2] >= control[3]:
            raise ExportError('XCW state lacks a passing orbital-gradient certificate')
        cell = np.array([row(3) for _ in range(3)])
        atoms = np.array([row(5) for _ in range(na)])
        native_basis = []
        for _ in range(na):
            ns = int(row(1, True)[0])
            if not 1 <= ns <= n:
                raise ExportError('invalid native basis shell count')
            atom_basis = []
            for _ in range(ns):
                angular, count = map(int, row(2, True))
                if not 0 <= angular <= 5 or not 1 <= count <= 10000:
                    raise ExportError('invalid native Gaussian shell')
                primitive = np.array([row(2) for _ in range(count)])
                if np.min(primitive[:,0]) <= 0 or np.linalg.norm(primitive[:,1]) == 0:
                    raise ExportError('invalid native Gaussian exponent or contraction')
                atom_basis.append((angular, primitive))
            native_basis.append(atom_basis)
        ao_map = np.array([row(1, True)[0] for _ in range(n)]) - 1
        if not np.array_equal(np.sort(ao_map), np.arange(n)):
            raise ExportError('XCW source AO map is not bijective')
        k = np.zeros((nk, 3)); matrices = np.zeros((4, nk, n, n), dtype=complex)
        for ik in range(nk):
            k[ik] = row(3)
            for i in range(n):
                for j in range(n):
                    v = row(8); matrices[:, ik, i, j] = v[::2] + 1j*v[1::2]
        lattice = np.zeros((ng, 3), dtype=np.int64)
        direct = np.zeros((2, ng, n, n))
        for ig in range(ng):
            lattice[ig] = row(3, True)
            for i in range(n):
                for j in range(n):
                    direct[:, ig, i, j] = row(2)
        if stream.readline().strip() != 'END_TONTO_PERIODIC_XCW_EXPORT' or stream.read().strip():
            raise ExportError('XCW state has no valid end marker or has trailing data')
    return dict(n=n, nk=nk, ng=ng, na=na, ne=ne, control=control, cell=cell,
                atoms=atoms, ao_map=ao_map, k=k, matrices=matrices,
                lattice=lattice, direct=direct, native_basis=native_basis)


def prepare_xcw(state_path: Path, gred_path: Path):
    data = read_state(state_path)
    basis = read_crystal23_gred_basis(gred_path)
    if basis.nao != data['n'] or len(basis.atoms) != data['na']:
        raise ExportError('XCW/GRED basis or atom count mismatch')
    if not np.allclose(basis.cell_bohr, data['cell'], rtol=0, atol=1e-8):
        raise ExportError('XCW/GRED primitive cells differ')
    source_atoms = data['atoms'][:, 0]
    if not np.array_equal(np.sort(source_atoms), np.arange(1, data['na']+1)):
        raise ExportError('XCW source atom map is not bijective')
    for ia, row in enumerate(data['atoms']):
        atom = basis.atoms[int(row[0])-1]
        if row[1] != atom.z_nuc or not np.allclose(row[2:], atom.position_bohr, rtol=0, atol=1e-8):
            raise ExportError('XCW/GRED source atom coordinates or identities differ')
        shells = basis.shells_by_atom[int(row[0])-1]
        native = data['native_basis'][ia]
        if len(shells) != len(native):
            raise ExportError('XCW/GRED Gaussian shell counts differ')
        for shell, (angular, primitive) in zip(shells, native):
            if shell.l != angular or len(shell.exponents) != len(primitive):
                raise ExportError('XCW/GRED Gaussian angular or primitive dimensions differ')
            if not np.allclose(shell.exponents, primitive[:,0], rtol=1e-12, atol=1e-14):
                raise ExportError('XCW/GRED Gaussian exponents differ')
            # Tonto stores unnormalized-primitive coefficients. The GRED
            # adapter returns coefficients relative to normalized primitives;
            # restore the exponent-dependent factor and compare relative
            # coefficients. Common positive shell normalization cancels.
            expected=np.asarray(shell.coefficients)*np.asarray(shell.exponents)**(.5*angular+.75)
            actual=primitive[:,1]
            if not np.allclose(expected/np.linalg.norm(expected),actual/np.linalg.norm(actual),rtol=1e-10,atol=1e-12):
                raise ExportError('XCW/GRED Gaussian contractions differ')
    n = data['n']; C, S, P, P0 = data['matrices']
    checks = {}
    checks['overlap_hermiticity_max'] = float(np.max(abs(S-S.swapaxes(1, 2).conj())))
    checks['overlap_min_eigenvalue'] = float(np.linalg.eigvalsh(S).min())
    checks['orbital_orthonormality_max'] = float(np.max(abs(C.swapaxes(1,2).conj()@S@C-np.eye(n))))
    occ = C[:, :, :data['ne']//2]
    computed = 2*(occ@occ.swapaxes(1,2).conj())
    checks['accepted_projector_relative_error'] = float(np.linalg.norm(computed-P)/max(np.linalg.norm(P), 1e-300))
    checks['projector_hermiticity_max'] = float(np.max(abs(P-P.swapaxes(1,2).conj())))
    checks['electron_count_max_error'] = float(np.max(abs(np.trace(P@S,axis1=1,axis2=2)-data['ne'])))
    checks['reference_electron_count_max_error'] = float(np.max(abs(np.trace(P0@S,axis1=1,axis2=2)-data['ne'])))
    checks['reference_projector_relative_error'] = float(np.linalg.norm(P0@S@P0-2*P0)/max(np.linalg.norm(2*P0),1e-300))
    for name, value in checks.items():
        if not np.isfinite(value) or (value <= 0 if name=='overlap_min_eigenvalue' else value > 1e-7):
            raise ExportError(f'XCW state validation failed: {name}={value:.9g}')
    k = data['k']; lattice = data['lattice']
    if len(set(map(tuple, np.round(k % 1, 12)))) != data['nk']:
        raise ExportError('duplicate XCW full-zone k points')
    by_r = {tuple(r):i for i,r in enumerate(lattice)}
    if len(by_r) != data['ng'] or (0,0,0) not in by_r:
        raise ExportError('duplicate lattice blocks or absent central block')
    direct, reference = data['direct']
    rebuild_error = 0.; pairing_error = 0.; alias_norm = 0.
    # Stream lattice blocks to avoid an ng*nk*n*n temporary.
    for ig, r in enumerate(lattice):
        phase = np.exp(-2j*np.pi*(k@r))/data['nk']
        delta = np.einsum('k,kij->ij', phase, P-P0)
        if np.max(abs(delta.imag)) > 1e-8:
            raise ExportError('XCW direct-density update is complex')
        rebuild_error = max(rebuild_error, float(np.max(abs(direct[ig]-reference[ig]-delta.real))))
        partner = by_r.get(tuple(-r))
        if partner is None:
            raise ExportError('XCW direct density lacks an R/-R partner')
        pairing_error = max(pairing_error, float(np.max(abs(direct[ig]-direct[partner].T))))
        absolute_inverse = np.einsum('k,kij->ij', phase, P)
        alias_norm += float(np.linalg.norm(direct[ig]-absolute_inverse)**2)
    if rebuild_error > 1e-8 or pairing_error > 1e-8:
        raise ExportError(f'XCW physical density reconstruction/pairing failed: {rebuild_error}, {pairing_error}')
    checks.update(direct_density_rebuild_max=rebuild_error, direct_density_pairing_max=pairing_error,
        direct_vs_absolute_inverse_relative=float(np.sqrt(alias_norm)/max(np.linalg.norm(direct),1e-300)))
    # Native canonical AO -> original GRED AO -> TREXIO spherical AO.
    perm = np.argsort(data['ao_map'])[_crystal_to_trexio_permutation(basis.shells_by_atom)]
    coeff = C[:,perm,:][:,None,:,:]
    occupation = np.zeros((data['nk'],1,n));occupation[:,:,:data['ne']//2] = 2
    orbitals = PeriodicOrbitals('Tonto periodic XCW', basis.cell_bohr, basis.atoms,
        basis.shells_by_atom, k, np.full(data['nk'],1/data['nk']), np.zeros_like(occupation),
        occupation, coeff,
        'Accepted refined Tonto periodic-XCW Bloch orbitals, not external reference orbitals. '
        'Physical real-space density requires the accompanying .density.npz and JSON manifest; '
        'it is P0(R)+inverseFT(P_lambda(k)-P0(k)), not inverseFT(P_lambda(k)). '
        'Canonical energies are not asserted for these occupied/virtual subspaces.',
        orbital_kind='Accepted periodic XCW Bloch subspaces', write_orbital_energies=False,
        state_kind='accepted_refined_periodic_XCW')
    arrays = dict(lattice_vectors=lattice, cell_bohr=basis.cell_bohr, kpoints=k,
        kpoint_weights=orbitals.weights,
        accepted_direct_density=direct[:,perm,:][:,:,perm],
        reference_direct_density=reference[:,perm,:][:,:,perm],
        accepted_bloch_density=P[:,perm,:][:,:,perm],
        reference_bloch_density=P0[:,perm,:][:,:,perm],
        bloch_overlap=S[:,perm,:][:,:,perm])
    return orbitals, arrays, checks, data['control']


def export_xcw(state: Path, gred: Path, output: Path) -> dict:
    density = output.with_name(output.name+'.density.npz')
    manifest = output.with_name(output.name+'.json')
    if any(p.exists() for p in (output, density, manifest)):
        raise ExportError('refusing to overwrite an existing XCW export bundle')
    before = {str(p):digest(p) for p in (state,gred)}
    orbitals, arrays, checks, control = prepare_xcw(state, gred)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.xcw-export-', dir=output.parent) as temp:
        folder = Path(temp); staged = folder/output.name
        write_trexio(orbitals, staged)
        validation = validate_trexio(staged, orbitals)
        np.savez_compressed(folder/density.name, **arrays)
        with np.load(folder/density.name, allow_pickle=False) as reread:
            if any(not np.array_equal(reread[k], v) for k,v in arrays.items()):
                raise ExportError('XCW physical-density sidecar readback differs')
        if before != {str(p):digest(p) for p in (state,gred)}:
            raise ExportError('XCW input changed while exporting')
        result = dict(format='TREXIO periodic XCW bundle', exporter_version=EXPORT_VERSION,
            state_kind=orbitals.state_kind, source=orbitals.source, lambda_value=float(control[0]),
            orbital_gradient=float(control[2]), convergence_threshold=float(control[3]),
            inputs_sha256=before, validation=validation, accepted_state_checks=checks,
            trexio_file=output.name, density_file=density.name,
            files_sha256={p.name:digest(folder/p.name) for p in (output,density)},
            standalone_TREXIO_reproduces_Tonto_direct_density=False,
            physical_density='P0(R)+inverseFT(P_lambda(k)-P0(k)) on retained lattice blocks',
            density_AO_order='TREXIO spherical', orbital_energies_exported=False,
            limitation='Use the density sidecar for the native physical real-space density. '
              'A TREXIO-only reader sees the refined Bloch projector, not the GRED anchor correction. '
              'This is not a CRYSTAL fort.9 or a TOPOND interface.')
        (folder/manifest.name).write_text(json.dumps(result,indent=2)+'\n')
        # Exclusive publication: no overwrite, manifest last marks completion.
        for path in (density,output,manifest):
            os.link(folder/path.name,path)
    return result


def validate_bundle(output: Path, coefficient_rows, occupations, kpoints, weights) -> dict:
    """A TREXIO-only dimensions check cannot validate this XCW bundle."""
    manifest = output.with_name(output.name+'.json')
    density = output.with_name(output.name+'.density.npz')
    if not manifest.is_file() or not density.is_file():
        raise ExportError('accepted XCW TREXIO requires its JSON and density NPZ sidecars')
    info = json.loads(manifest.read_text())
    if info.get('state_kind') != 'accepted_refined_periodic_XCW':
        raise ExportError('XCW bundle manifest has the wrong state identity')
    for path in (output,density):
        if info.get('files_sha256',{}).get(path.name) != digest(path):
            raise ExportError('XCW bundle hash mismatch: '+path.name)
    with np.load(density,allow_pickle=False) as a:
        if not np.array_equal(kpoints,a['kpoints']) or not np.array_equal(weights,a['kpoint_weights']):
            raise ExportError('XCW bundle k mesh differs from TREXIO')
        nk = len(kpoints); n = coefficient_rows.shape[1]
        if coefficient_rows.shape != (nk*n,n) or occupations.shape != (nk*n,):
            raise ExportError('XCW bundle orbital dimensions differ')
        C=coefficient_rows.reshape(nk,n,n).transpose(0,2,1)
        occ=occupations.reshape(nk,n)
        P=(C*occ[:,None,:])@C.swapaxes(1,2).conj()
        err=float(np.max(abs(P-a['accepted_bloch_density'])))
        if err>1e-7:
            raise ExportError('XCW TREXIO orbitals do not reproduce bundled accepted projector')
        direct_err=0.
        for ig, r in enumerate(a['lattice_vectors']):
            phase=np.exp(-2j*np.pi*(kpoints@r))*weights
            update=np.einsum('k,kij->ij',phase,P-a['reference_bloch_density'])
            direct_err=max(direct_err,float(np.max(abs(a['accepted_direct_density'][ig]-a['reference_direct_density'][ig]-update))))
        if direct_err>1e-8:
            raise ExportError('XCW bundle physical-density reconstruction differs')
    return dict(state_kind=info['state_kind'],hashes_verified=True,
        projector_max_error=err,direct_density_max_error=direct_err,
        density_sidecar_required=True)
