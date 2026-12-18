"""Restricted native CP2K archive inspection and explicit-consent staging."""
from pathlib import Path
from .qc_output import artifact_hashes, read_log, select_log, copy_artifact
import argparse
import json
import re
import shutil
import sys
import tempfile
import numpy as np

from .qc_archive_restart import (sha,safe_job,next_cycle,evidence_directory,
                                question,print_stage_result)
from lamagoet_tools.cp2k_archive_contract import regular,numeric,current_input

BOHR_A=0.529177210903


def image_maps(text):
    lines=text.splitlines();maps={}
    for i,line in enumerate(lines):
        match=re.search(r'\b(P|S|KS) CSR write\|\s*(\d+) periodic images',line)
        if not match:continue
        kind,n=match[1],int(match[2])
        if kind in maps or not 0<n<=100000:raise ValueError('Ambiguous CP2K CSR image map')
        cells=[]
        for row in lines[i+2:i+2+n]:
            fields=list(map(int,row.split()))
            if len(fields)!=4 or fields[0]!=len(cells)+1:raise ValueError('Malformed CSR image row')
            cells.append(tuple(fields[1:]))
        if len(cells)!=n or len(set(cells))!=n or (0,0,0) not in cells:
            raise ValueError('Incomplete/duplicate CSR images')
        if any(tuple(-x for x in g) not in cells for g in cells):raise ValueError('Missing inverse CSR image')
        maps[kind]=cells
    if set(maps)!={'P','S','KS'}:raise ValueError('Missing native CP2K image maps; no XML fallback')
    return maps


def artifact_files(output,mokp):
    output=regular(output);mokp=regular(mokp)
    if output.parent.resolve()!=mokp.parent.resolve():raise ValueError('CP2K artifacts must share an archive')
    maps=image_maps(read_log(output));files={output.name.removesuffix('.gz'):output,mokp.name:mokp}
    expected=set()
    for kind,cells in maps.items():
        for i in range(1,len(cells)+1):
            name=f'native-{kind}_SPIN_1_R_{i}.csr';expected.add(name)
            files[name]=regular(output.parent/name,empty=True)
    actual={p.name for p in output.parent.glob('native-*_SPIN_*_R_*.csr')}
    if actual!=expected:raise ValueError('Unexpected spin/stale/missing native CSR family')
    restart=output.parent/(mokp.stem+'-RESTART.kp')
    if restart.exists() or restart.is_symlink():files[restart.name]=regular(restart)
    return files


def read_csr(path,nao):
    # Sparse dictionary keeps preflight memory independent of nao squared.
    values={}
    with regular(path,empty=True).open() as f:
        for line in f:
            if not line.strip():continue
            if len(line.rstrip())<17:raise ValueError('Truncated CP2K CSR triplet')
            i,j=int(line[:8]),int(line[8:16]);v=numeric(line[16:])
            if not 1<=i<=nao or not 1<=j<=nao or (i,j) in values:
                raise ValueError('Duplicate/out-of-range CP2K CSR index')
            values[i,j]=v
    return values


def converged_energy(text):
    if text.count('PROGRAM ENDED AT')!=1 or len(re.findall(r'SCF run converged in\s+\d+ steps',text))!=1:
        raise ValueError('Expected one converged CP2K SCF and normal termination')
    if re.search(r'ABORT|SIGSEGV|SIGABRT|\bNaN\b|SCF run NOT converged',text,re.I):
        raise ValueError('CP2K output contains a failure')
    energies=re.findall(r'^\s*ENERGY\| Total FORCE_EVAL[^\n]*?([-+0-9.DEde]+)\s*$',text,re.M)
    if len(energies)!=1:raise ValueError('Expected one CP2K FORCE_EVAL energy')
    return numeric(energies[0])


def validate_outputs(output,mokp,settings):
    from cp2k_tonto_bridge import read_mokp,BridgeError
    output=Path(output);text=read_log(output)
    energy=converged_energy(text)
    files=artifact_files(output,Path(mokp))
    try:wave=read_mokp(Path(mokp),retain_orbitals=True,build_density=False)
    except BridgeError as exc:raise ValueError('Invalid CP2K MOKP: '+str(exc)) from exc
    if wave.nspins!=1:raise ValueError('CP2K archive native UKS is not supported')
    for array in (wave.kpoints,wave.weights,wave.cell_bohr,wave.eigenvalues_by_kpoint_spin,
                  wave.occupations_by_kpoint_spin,wave.coefficients_by_kpoint_spin):
        if not np.all(np.isfinite(array)):raise ValueError('Nonfinite CP2K MO_KP data')
    if np.any(wave.weights<=0) or np.any(wave.occupations_by_kpoint_spin<0) or np.any(wave.occupations_by_kpoint_spin>2):
        raise ValueError('Invalid CP2K weights/occupations')
    geom=settings['geometry'];cell=np.asarray(geom['cell_A']);atoms=geom['atoms']
    if np.linalg.det(cell)<=0:raise ValueError('CP2K cell must be nonsingular and right handed')
    if len(atoms)!=wave.natom or np.max(np.abs(wave.cell_bohr*BOHR_A-cell))>1e-6:
        raise ValueError('CP2K input/MOKP cell or atom count differs')
    delta=0.
    for expected,found in zip(atoms,wave.atoms):
        if found.element!=expected['element'] or found.z_nuc!=found.z_eff:
            raise ValueError('CP2K atom order/element or all-electron identity differs')
        delta=max(delta,float(np.max(np.abs(np.asarray(expected['fractional'])@cell-np.asarray(found.position_bohr)*BOHR_A))))
    if delta>1e-6:raise ValueError('CP2K input/MOKP geometry differs')
    electrons=sum(a.z_nuc for a in wave.atoms)-settings['charge']
    occ=float(np.sum(wave.weights[:,None,None]*wave.occupations_by_kpoint_spin))
    counts=re.findall(r'^\s*Number of electrons:\s*(\d+)\s*$',text,re.M)
    if counts!=[str(electrons)] or abs(occ-electrons)>max(1e-5,1e-7*electrons):
        raise ValueError('CP2K input/output/occupation electron count differs')
    maps=image_maps(text);pair_error=0.;trace=0.
    for kind,cells in maps.items():
        lookup={g:i+1 for i,g in enumerate(cells)}
        for i,g in enumerate(cells,1):
            a=read_csr(files[f'native-{kind}_SPIN_1_R_{i}.csr'],wave.nao)
            inverse=lookup[tuple(-x for x in g)]
            b=read_csr(files[f'native-{kind}_SPIN_1_R_{inverse}.csr'],wave.nao)
            keys=set(a)|{(j,k) for k,j in b}
            error=max((abs(a.get((k,j),0)-b.get((j,k),0)) for k,j in keys),default=0.)
            pair_error=max(pair_error,error)
            scale=max((abs(v) for v in a.values()),default=0.)
            if error>1e-9+1e-8*scale:raise ValueError('CP2K inverse CSR blocks are not transpose pairs')
            if g==(0,0,0) and kind=='S' and any(a.get((j,j),0)<=0 for j in range(1,wave.nao+1)):
                raise ValueError('CP2K central overlap diagonal is not positive')
            if g==(0,0,0) and kind=='KS' and scale==0:raise ValueError('Empty CP2K central KS matrix')
            if kind=='P' and g in maps['S']:
                overlap=read_csr(files[f"native-S_SPIN_1_R_{maps['S'].index(g)+1}.csr"],wave.nao)
                trace+=sum(v*overlap.get(ij,0.) for ij,v in a.items())
    if abs(trace-electrons)>max(1e-5,1e-7*electrons):raise ValueError('CP2K Tr(P S) differs from electron count')
    return dict(energy=energy,atoms=wave.natom,electrons=electrons,basis_functions=wave.nao,
                kpoints=wave.nkp,geometry_max_A=delta,trace_PS=trace,pair_max_abs=pair_error)


def inspect_archive(archive,job,generated_input):
    safe_job(job);archive=Path(archive)
    match=re.fullmatch(r'(\d+)\.CP2K\.cycle\.'+re.escape(job),archive.name)
    if not match or archive.is_symlink() or not archive.is_dir():raise ValueError('Not a regular CP2K cycle archive')
    cycle=int(match[1]);stem=f'{cycle}.{job}'
    receipt_path=regular(archive/(stem+'.cp2k-archive.json'))
    receipt=json.loads(receipt_path.read_text());settings=current_input(generated_input)
    if receipt.get('schema')!='lamagoet-cp2k-output-v1' or receipt.get('exit_code')!=0 or receipt.get('status')!='validated_completed_SCF_with_unchanged_dependencies':
        raise ValueError('Missing successful CP2K producer evidence')
    if receipt.get('input')!=settings:raise ValueError('CP2K deck/geometry/basis/executable differs')
    output=archive/(stem+'.cp2k.out');mokp=archive/(job+'.mokp')
    if receipt.get('output_name')!=output.name or receipt.get('mokp_name')!=mokp.name:raise ValueError('CP2K receipt names differ')
    output=select_log(output)
    files=artifact_files(output,mokp);before=artifact_hashes(files,sha)
    if receipt.get('files')!=before:raise ValueError('CP2K archived density artifacts changed')
    for ext,key in [('cp2k.inp','raw_input_sha256'),('subsys.inc','subsystem_sha256')]:
        if sha(regular(archive/(stem+'.'+ext)))!=receipt.get(key):raise ValueError('CP2K archived input changed')
    validation=validate_outputs(output,mokp,settings)
    if before!=artifact_hashes(files,sha):raise ValueError('CP2K archive changed during inspection')
    files[receipt_path.name]=receipt_path;before[receipt_path.name]=sha(receipt_path)
    return dict(program='CP2K',cycle=cycle,archive=str(archive.resolve()),files=files,hashes=before,**validation)


def discover(root,job,generated_input):
    safe_job(job);accepted=[];rejected=[]
    for path in Path(root).iterdir():
        if not re.fullmatch(r'\d+\.CP2K\.cycle\.'+re.escape(job),path.name):continue
        try:accepted.append(inspect_archive(path,job,generated_input))
        except (ValueError,OSError,KeyError,TypeError,EOFError) as exc:rejected.append(dict(folder=path.name,reason=str(exc)))
    return sorted(accepted,key=lambda a:a['cycle'],reverse=True),rejected


def stage(candidate,root,job,generated_input,cif,number):
    checked=inspect_archive(candidate['archive'],job,generated_input)
    if checked['hashes']!=candidate['hashes'] or sha(cif)!=candidate['cif_sha256']:
        raise ValueError('CP2K archive/current CIF changed while awaiting consent')
    if next_cycle(root,job,'CP2K')!=number:raise ValueError('New result appeared while awaiting consent')
    dest=evidence_directory(root,job,number);dest.mkdir(parents=True,exist_ok=False)
    (dest/'REUSE_TRANSACTION_PENDING').touch()
    try:
        for name,path in checked['files'].items():
            copy_artifact(path,dest/name)
            if sha(dest/name)!=checked['hashes'][name]:raise ValueError('CP2K archive changed during copy')
        # Source density keeps its true cycle; counters refer to NEW results.
        record={k:v for k,v in checked.items() if k!='files'}
        record.update(status='reused_completed_SCF_no_new_SCF',first_tonto_cycle=number,
                      next_new_scf_cycle=number,current_scf_counter=number-1,
                      evidence_directory=str(dest.resolve()),generated_input_sha256=sha(generated_input),
                      generated_cif_sha256=sha(cif),mokp=str((dest/(job+'.mokp')).resolve()),
                      output=str((dest/f"{checked['cycle']}.{job}.cp2k.out").resolve()),
                      csr_prefix=str(dest.resolve()/'native-'))
        (dest/'qc-reuse.json').write_text(json.dumps(record,indent=2)+'\n')
        (dest/'REUSE_TRANSACTION_PENDING').unlink();return record
    except BaseException:
        (dest/'FAILED_REUSE_TRANSACTION').write_text('Incomplete CP2K staging retained for diagnosis\n');raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('job','input','cif'):p.add_argument('--'+key,required=True)
    p.add_argument('--root',default='.');p.add_argument('--result-json',action='store_true');a=p.parse_args()
    try:
        candidates,rejected=discover(a.root,a.job,a.input);number=next_cycle(a.root,a.job,'CP2K')
        audit=Path(a.root)/'.lamagoet_qc_discovery'
        if audit.is_symlink():raise ValueError('Nonregular discovery directory')
        audit.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=audit,prefix=a.job+'.CP2K.',suffix='.json',mode='w',delete=False) as f:
            json.dump(dict(candidates=[x['archive'] for x in candidates],rejected=rejected,next_cycle=number),f,indent=2)
        if not candidates:
            for item in rejected:print('Completed-QC archive not reused: '+item['folder']+': '+item['reason'],file=sys.stderr)
            return 1
        candidate=candidates[0];candidate['cif_sha256']=sha(regular(a.cif))
        if not question(candidate,number):return 1
        record=stage(candidate,a.root,a.job,a.input,a.cif,number);print_stage_result(record,a.result_json);return 0
    except (ValueError,OSError,KeyError,TypeError,EOFError) as exc:p.exit(2,'CP2K archive reuse refused: '+str(exc)+'\n')


if __name__=='__main__':sys.exit(main())
