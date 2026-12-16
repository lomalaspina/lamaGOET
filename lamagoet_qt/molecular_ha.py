"""Check external molecular densities before supplying them to one normal ha_fit."""
import json
import math
from pathlib import Path
import shutil
import subprocess

from .qc_archive_restart import sha

EXTENSIONS = {'Gaussian': ('com','fchk'), 'Orca': ('inp','molden.input'), 'OCC': ('xyz','fchk')}


def check_fragment_labels(original, grown):
    """Growth can add unique labels, but must not replace the supplied ones."""
    import gemmi
    def labels(path):
        block = gemmi.cif.read_file(str(path)).sole_block()
        names = [gemmi.cif.as_string(x) for x in block.find_values('_atom_site_label')]
        if not all(names) or not names or len(set(x.casefold() for x in names)) != len(names):
            raise ValueError('Missing or duplicate atom labels in molecular growth')
        return names
    before, after = labels(original), set(labels(grown))
    missing = [x for x in before if x not in after]
    if missing:
        raise ValueError('Missing molecular labels after growth: ' + ', '.join(missing))


def complete_before_radius(folder, source, exe, timeout):
    """Finish the molecule first; never overwrite cycle 0 or the input CIF."""
    folder.mkdir()
    start = folder/'input.cif'
    shutil.copyfile(source, start)
    if sha(start) != sha(source):
        raise ValueError('Starting CIF changed during molecular completion')
    (folder/'stdin').write_text("""{
   CIF= { file_name= input.cif }
   process_CIF
   name= complete
   cluster= {
      defragment= true
      make_info
   }
   create_cluster
   name= complete
   put_cif
}
""")
    with (folder/'process.log').open('xb') as log:
        subprocess.run([str(exe)], cwd=folder, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=timeout)
    result = folder/'complete.fractional.cif1'
    if 'Wall-clock time taken' not in (folder/'stdout').read_text(errors='replace'):
        raise ValueError('Initial molecular completion did not finish')
    check_fragment_labels(start, result)
    return result


def verified_wave(folder, job, program, density, cycle, src):
    """Reject a stale wave, failed SCF, or changed set of archive artifacts."""
    from . import qc_gaussian_archive, qc_orca_archive, qc_occ_archive
    inp, ext = EXTENSIONS[program]
    base = src.parent
    regular = Path.cwd()/f'{density}.{program}.cycle.{job}'
    if src.is_symlink() or base.is_symlink() or not src.is_file():
        raise ValueError('Invalid molecular wavefunction')
    if base == regular:
        if src != base/f'{density}.{job}.{ext}':
            raise ValueError('Wrong numbered wavefunction')
        if program == 'OCC':
            stem = f'{density}.{job}.'
            receipt = json.loads((base/(stem+'occ-archive.json')).read_text())
            files = {key:base/(stem+key) for key in ('xyz','out','fchk')}
            if (receipt['schema'] != 'lamagoet-occ-output-v1' or receipt['exit_code'] != 0
                    or receipt['status'] != 'validated_completed_SCF_with_unchanged_dependencies'
                    or any(p.is_symlink() for p in files.values())
                    or receipt['archived_files_sha256'] != {k:sha(v) for k,v in files.items()}):
                raise ValueError('OCC calculation not certified')
            result = qc_occ_archive.validate_outputs(files['xyz'],files['out'],src,receipt['input'])
            checksum = receipt['archived_files_sha256'][ext]
        else:
            reader = qc_gaussian_archive if program=='Gaussian' else qc_orca_archive
            deck = Path(job+'.'+inp)
            result = reader.inspect_archive(base,job,deck)
            checksum = result['hashes'][ext]
    else:
        if not base.is_relative_to(Path.cwd()/'.lamagoet_qc_reuse'):
            raise ValueError('Outside the current molecular HAR')
        result = json.loads((base/'qc-reuse.json').read_text())
        if (result['status'] != 'reused_completed_SCF_no_new_SCF'
                or result['program'] != program or result['cycle'] != density
                or result['first_tonto_cycle'] != cycle or result['wavefunction'] != str(src)
                or result['generated_cif_sha256'] != sha(folder/'input.cif')
                or (base/'REUSE_TRANSACTION_PENDING').exists()
                or (base/'FAILED_REUSE_TRANSACTION').exists()):
            raise ValueError('Molecular wavefunction does not match the reuse receipt')
        checksum = result['hashes'][ext]
    energy = float(result['energy'])
    if not math.isfinite(energy):
        raise ValueError('Invalid external SCF energy')
    # Never give a relative path from the HAR root to a subprocess in a cycle folder.
    dest = folder/('density.'+ext)
    shutil.copy2(src,dest)
    if sha(dest) != checksum:
        raise ValueError('Molecular wavefunction changed while staging')
    return energy, checksum
