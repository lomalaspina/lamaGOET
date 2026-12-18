"""Read-only, fail-closed validation of completed molecular Gaussian archives.

Input matching is byte exact. The small coordinate tolerance ONLY reconciles
the rounded FCHK representation with that identical input, never two inputs.
"""
from pathlib import Path
from .qc_output import copy_artifact
import argparse
import json
import math
import re
import shutil
import tempfile

from .qc_archive_restart import safe_job, sha, next_cycle, question, evidence_directory, print_stage_result
from lamagoet_tools.crystal_geometry import ELEMENTS

BOHR_ANGSTROM = 0.529177210903
GEOMETRY_PRINT_TOLERANCE = 1e-6
NUMBER = r'[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][-+]?\d+)?'


def numeric(value):
    number = float(value.replace('D', 'E').replace('d', 'e'))
    if not math.isfinite(number):
        raise ValueError('Nonfinite Gaussian evidence')
    return number


def input_geometry(path):
    rows = Path(path).read_text().splitlines()
    text = '\n'.join(rows)
    # Do not infer external dependencies, rotated geometries or multiple jobs.
    if '@' in text or re.search(r'--link1--|%oldchk|%subst', text, re.I):
        raise ValueError('External/multi-job Gaussian dependencies are unsupported')
    starts = [i for i, row in enumerate(rows) if row.lstrip().startswith('#')]
    if len(starts) != 1:
        raise ValueError('Expected one Gaussian route')
    i = starts[0]
    route = []
    while i < len(rows) and rows[i].strip():
        route.append(rows[i].strip()); i += 1
    route = ' '.join(route)
    if not re.search(r'\bnosymm\b', route, re.I):
        raise ValueError('Gaussian archive reuse requires nosymm Cartesian geometry')
    if re.search(r'\b(opt|freq|force|scan|irc|geom|units|guess|external|density|stable)\b', route, re.I):
        raise ValueError('Only direct single-point SCF input is validated for reuse')
    i += 1
    while i < len(rows) and rows[i].strip(): i += 1  # title
    i += 1
    if i >= len(rows) or not re.fullmatch(r'\s*[-+]?\d+\s+\d+\s*', rows[i]):
        raise ValueError('Missing Gaussian charge/multiplicity')
    charge, multiplicity = map(int, rows[i].split()); i += 1
    if multiplicity < 1: raise ValueError('Invalid multiplicity')
    atoms = []
    while i < len(rows) and rows[i].strip():
        fields = rows[i].split(); i += 1
        if len(fields) != 4:
            raise ValueError('Only explicit three-coordinate atoms are supported')
        element = re.fullmatch(r'([A-Z][a-z]?)(?:\d+[A-Za-z0-9_]*)?', fields[0])
        if not element or element[1] not in ELEMENTS[1:]:
            raise ValueError('Unsupported Gaussian atomic label')
        atoms.append((ELEMENTS.index(element[1]), tuple(numeric(v) for v in fields[1:])))
    if not atoms: raise ValueError('Empty Gaussian geometry')
    return dict(route=route, charge=charge, multiplicity=multiplicity, atoms=atoms)


def read_fchk(path, require_total_energy=True, *, require_scf_energy=True):
    """Stream quadratic MO/density arrays; retain only small identity arrays.

    Gaussian's documented A40 labels and numeric I/R records are used. Unknown
    fields are skipped; required arrays are counted and checked for finite data.
    """
    arrays = {'Atomic numbers', 'Current cartesian coordinates', 'Shell types',
              'Shell to atom map', 'Number of primitives per shell',
              'Primitive exponents', 'Contraction coefficients',
              'Alpha MO coefficients', 'Beta MO coefficients', 'Total SCF Density',
              'Spin SCF Density', 'Alpha Orbital Energies', 'Beta Orbital Energies'}
    retained = {'Atomic numbers', 'Current cartesian coordinates', 'Shell types',
                'Shell to atom map', 'Number of primitives per shell'}
    scalars = {'Charge', 'Multiplicity', 'Number of atoms', 'Number of electrons',
               'Number of alpha electrons', 'Number of beta electrons',
               'Number of basis functions', 'Number of independent functions',
               'Number of contracted shells', 'Number of primitive shells',
               'SCF Energy', 'Total Energy'}
    required_scalars=scalars if require_total_energy else scalars-{'Total Energy'}
    if not require_scf_energy:
        # ELMO transfers have no SCF energy. Gaussian/OCC keep their strict
        # defaults; the ELMO-specific validator checks transfer evidence.
        required_scalars=required_scalars-{'SCF Energy'}
    result = {}; counts = {}
    with Path(path).open() as stream:
        next(stream, '')
        header = next(stream, '')
        if header[:10].strip() != 'SP': raise ValueError('FCHK is not a single point')
        result['method'] = header[10:40].strip()
        for row in stream:
            if len(row) < 44: continue
            label = row[:40].strip()
            if label == 'Route':
                if 'Route' in result: raise ValueError('Duplicate FCHK Route')
                match = re.fullmatch(r'\s*C\s+N=\s*(\d+)\s*', row[40:])
                if not match: raise ValueError('Malformed FCHK Route')
                # C arrays are 5A12 per line, not whitespace-delimited words.
                count = int(match[1]); chunks = []
                if count < 1: raise ValueError('Empty FCHK Route')
                for _ in range((count+4)//5):
                    line = next(stream, '')
                    if not line: raise ValueError('Truncated FCHK Route')
                    chunks.append(line.rstrip('\r\n'))
                result['Route'] = ''.join(chunks).rstrip()
                continue
            if label not in arrays | scalars: continue
            if label in result or label in counts: raise ValueError('Duplicate FCHK field: '+label)
            match = re.fullmatch(r'\s*([IR])\s+(?:(N=)\s*)?(\S+)\s*', row[40:])
            if not match: raise ValueError('Malformed FCHK field: '+label)
            kind, array, raw = match.groups()
            convert = int if kind == 'I' else numeric
            if label in scalars:
                if array: raise ValueError('Expected scalar: '+label)
                result[label] = convert(raw); continue
            if not array: raise ValueError('Expected array: '+label)
            count = int(raw)
            if count < 1: raise ValueError('Empty FCHK array: '+label)
            counts[label] = count; n = 0; data = []
            while n < count:
                values = next(stream, '').split()
                if not values: raise ValueError('Truncated FCHK array: '+label)
                values = [convert(v) for v in values]
                n += len(values)
                if label in retained: data.extend(values)
            if n != count: raise ValueError('Wrong FCHK array length: '+label)
            if label in retained: result[label] = data
    if not required_scalars <= result.keys(): raise ValueError('Missing required FCHK scalar')
    n = result['Number of atoms']; nb = result['Number of basis functions']
    ni = result['Number of independent functions']; ns = result['Number of contracted shells']
    np = result['Number of primitive shells']
    if min(n, nb, ni, ns, np) < 1 or ni > nb: raise ValueError('Invalid FCHK dimensions')
    required = {'Atomic numbers':n, 'Current cartesian coordinates':3*n,
                'Shell types':ns, 'Shell to atom map':ns, 'Number of primitives per shell':ns,
                'Primitive exponents':np, 'Contraction coefficients':np,
                'Alpha MO coefficients':nb*ni, 'Alpha Orbital Energies':ni,
                'Total SCF Density':nb*(nb+1)//2}
    if result['method'].upper().startswith('U'):
        required.update({'Beta MO coefficients':nb*ni, 'Beta Orbital Energies':ni,
                         'Spin SCF Density':nb*(nb+1)//2})
    if any(counts.get(k) != v for k,v in required.items()):
        raise ValueError('Missing or inconsistent FCHK basis/orbital/density arrays')
    if sum(result['Number of primitives per shell']) != np or any(v < 1 for v in result['Number of primitives per shell']):
        raise ValueError('Invalid FCHK primitive-shell map')
    if any(v < 1 or v > n for v in result['Shell to atom map']):
        raise ValueError('Invalid FCHK atom-shell map')
    na = result['Number of alpha electrons']; nbeta = result['Number of beta electrons']
    if min(na, nbeta) < 0 or na+nbeta != result['Number of electrons'] or na-nbeta != result['Multiplicity']-1:
        raise ValueError('Inconsistent FCHK electron/spin counts')
    result['array_counts'] = counts
    return result


def inspect_archive(archive, job, generated_input):
    safe_job(job); archive = Path(archive)
    match = re.fullmatch(r'(\d+)\.Gaussian\.cycle\.'+re.escape(job), archive.name)
    if not match or archive.is_symlink() or not archive.is_dir():
        raise ValueError('Not a regular Gaussian cycle archive')
    if any((archive/name).exists() for name in ('FAILED_REUSE_TRANSACTION','REUSE_TRANSACTION_PENDING')):
        raise ValueError('Incomplete previous reuse transaction')
    cycle = int(match[1]); stem = f'{cycle}.{job}'
    files = {ext:archive/(stem+'.'+ext) for ext in ('com','log','fchk')}
    for path in files.values():
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError('Missing/nonregular Gaussian artifact: '+str(path))
    before = {k:sha(p) for k,p in files.items()}
    if files['com'].read_bytes() != Path(generated_input).read_bytes():
        raise ValueError('Generated input is not byte-identical')
    geometry = input_geometry(generated_input)
    output = files['log'].read_text(errors='replace')
    if output.count('Normal termination of Gaussian') != 1 or re.search(
            r'Error termination|Convergence failure|convergence criterion not met|SIGSEGV|SIGABRT|\bNaN\b', output, re.I):
        raise ValueError('Gaussian output does not certify successful completion')
    energies = re.findall(r'SCF Done:\s+E\([^\n]+?\)\s*=\s*('+NUMBER+')', output)
    if len(energies) != 1: raise ValueError('Expected exactly one completed SCF energy')
    wave = read_fchk(files['fchk'])
    if ' '.join(wave.get('Route','').lower().split()) != ' '.join(geometry['route'].lower().split()):
        raise ValueError('FCHK route does not match explicit input settings')
    if abs(numeric(energies[0])-wave['SCF Energy']) > 1e-7 or abs(wave['Total Energy']-wave['SCF Energy']) > 1e-9:
        raise ValueError('FCHK and SCF output energies disagree or contain post-SCF density')
    if any(geometry[k.lower()] != wave[k] for k in ('Charge','Multiplicity')):
        raise ValueError('FCHK charge or multiplicity does not match input')
    if wave['Atomic numbers'] != [a[0] for a in geometry['atoms']]:
        raise ValueError('FCHK atom count/order/elements do not match input')
    xyz = [x for _, row in geometry['atoms'] for x in row]
    discrepancy = max(abs(x-BOHR_ANGSTROM*y) for x,y in zip(xyz,wave['Current cartesian coordinates']))
    if discrepancy > GEOMETRY_PRINT_TOLERANCE:
        raise ValueError('FCHK geometry does not match explicit input')
    if before != {k:sha(p) for k,p in files.items()}:
        raise ValueError('Gaussian archive changed while being inspected')
    return dict(program='Gaussian',cycle=cycle,archive=str(archive.resolve()),files=files,
                hashes=before,energy=wave['SCF Energy'],atoms=len(geometry['atoms']),
                electrons=wave['Number of electrons'],multiplicity=wave['Multiplicity'],
                basis_functions=wave['Number of basis functions'],geometry_max_A=discrepancy)


def discover(root, job, generated_input, program='Gaussian', inspector=None):
    if program not in ('Gaussian','Orca','OCC','elmodb'): raise ValueError('Unsupported molecular archive program')
    inspector=inspector or inspect_archive
    safe_job(job); accepted=[]; rejected=[]
    for path in Path(root).iterdir():
        if not re.fullmatch(r'\d+\.'+re.escape(program)+r'\.cycle\.'+re.escape(job),path.name): continue
        try: accepted.append(inspector(path,job,generated_input))
        except (OSError,ValueError,EOFError) as exc:
            rejected.append(dict(folder=path.name,reason=str(exc)))
    return sorted(accepted,key=lambda x:x['cycle'],reverse=True),rejected


def stage(candidate, root, job, generated_input, cif, number, inspector=None):
    """Use new evidence files directly; never replace any old QC or root output."""
    root=Path(root); checked=(inspector or inspect_archive)(candidate['archive'],job,generated_input)
    program=checked['program']
    if program not in ('Gaussian','Orca','OCC','elmodb'): raise ValueError('Unsupported molecular archive program')
    wave_extension='molden.input' if program=='Orca' else 'fchk'
    if checked['hashes']!=candidate['hashes']:
        raise ValueError('Molecular archive changed while awaiting the answer')
    if next_cycle(root,job,program)!=number:
        raise ValueError('A new cycle appeared while awaiting the answer')
    if not Path(cif).is_file(): raise ValueError('Current first-fit CIF is missing')
    if candidate.get('cif_sha256',sha(cif))!=sha(cif):
        raise ValueError('First-fit CIF changed while awaiting the answer')
    evidence=root/'.lamagoet_qc_reuse'
    if evidence.is_symlink() or (evidence.exists() and not evidence.is_dir()):
        raise ValueError('Nonregular reuse evidence directory')
    evidence.mkdir(exist_ok=True); dest=evidence_directory(root,job,number)
    dest.mkdir()  # exclusive: never overwrite a numbered result or receipt
    (dest/'REUSE_TRANSACTION_PENDING').write_text(program+' wavefunction staging incomplete\n')
    try:
        for ext,path in checked['files'].items():
            copy=dest/f'{number}.{job}.{ext}';copy_artifact(path,copy)
            if sha(copy)!=checked['hashes'][ext]: raise ValueError('Archive changed while staging')
        record={k:v for k,v in checked.items() if k!='files'}
        record.update(status='reused_completed_SCF_no_new_SCF',current_scf_counter=number-1,
                      first_tonto_cycle=number,next_new_scf_cycle=number,
                      generated_input_sha256=sha(generated_input),generated_cif_sha256=sha(cif),
                      evidence_directory=str(dest.resolve()),
                      wavefunction=str((dest/f'{number}.{job}.{wave_extension}').resolve()),
                      policy='Exact input; successful SCF; program-specific geometry, settings, charge, spin and orbital checks; explicit consent')
        record[wave_extension]=record['wavefunction']
        if program=='elmodb':
            record['status']='reused_completed_ELMO_transfer_no_new_transfer'
            record['generated_pdb_sha256']=record.pop('generated_cif_sha256')
            record['policy']='Exact PDB and transfer settings; producer-bound executable/basis/library; successful ELMO transfer and FCHK checks; explicit consent; no SCF energy asserted'
        (dest/'qc-reuse.json').write_text(json.dumps(record,indent=2)+'\n')
        (dest/'REUSE_TRANSACTION_PENDING').unlink()
        return record
    except BaseException:
        (dest/'FAILED_REUSE_TRANSACTION').write_text('Incomplete molecular staging; retained for diagnosis\n')
        raise


def main(program='Gaussian',inspector=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job',required=True);parser.add_argument('--input',required=True)
    parser.add_argument('--cif',required=True);parser.add_argument('--root',default='.')
    parser.add_argument('--result-json',action='store_true',help='Return the exact receipt path as well as the cycle')
    args=parser.parse_args()
    try:
        candidates,rejected=discover(args.root,args.job,args.input,program,inspector)
        number=next_cycle(args.root,args.job,program)
        audit=Path(args.root)/'.lamagoet_qc_discovery'
        if audit.is_symlink(): raise ValueError('Nonregular discovery directory')
        audit.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=audit,prefix=args.job+'.'+program+'.',suffix='.json',mode='w',delete=False) as f:
            json.dump(dict(input_sha256=sha(args.input),candidates=[x['archive'] for x in candidates],
                           rejected=rejected,next_cycle=number),f,indent=2)
        if not candidates:
            for item in rejected: print('Completed-QC archive not reused: '+item['folder']+': '+item['reason'],file=__import__('sys').stderr)
            return 1
        candidate=candidates[0];candidate['cif_sha256']=sha(args.cif)
        if not question(candidate,number): return 1
        record=stage(candidate,args.root,args.job,args.input,args.cif,number,inspector)
        print_stage_result(record,args.result_json);return 0
    except (ValueError,OSError,EOFError,KeyError,TypeError) as exc:
        parser.exit(2,program+' archive reuse refused: '+str(exc)+'\n')


if __name__=='__main__':raise SystemExit(main())
