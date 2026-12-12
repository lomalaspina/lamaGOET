"""GUESSYMP input and initialization contracts used by the guarded adapter.

Input/initialization checks are necessary, not a scientific validation result.
No runtime fallback or permissive GUESSP is performed by this module.
"""
import hashlib,re
from pathlib import Path
from . import geometry_evidence as g
from . import restart_contract as r

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def verify_source_pair(record,wavefunction,reducible):
    r.require(record.get('status')=='pass_source_pair' and
              record.get('source_unchanged') is True and
              record.get('clean_properties_completion') is True,
              'No clean source-bound reducible density evidence')
    r.require(record.get('no_SCF') is True and record.get('exit_code')==0,
              'Unexpected density preparation result')
    r.require(record.get('source_sha256')==sha(wavefunction), 'Source wavefunction changed')
    r.require(record.get('reducible_sha256')==sha(reducible), 'Reducible density changed')
    scope=record.get('validation_scope','natrolite_closed_shell')
    limits={'natrolite_closed_shell':(dict(atoms=46,shells=360,AOs=776),380.,1,0.),
            'tetragonal_serial_uks':(dict(atoms=27,shells=206,AOs=464),224.,2,4.),
            'tetragonal_co_serial_uks':(dict(atoms=27,shells=206,AOs=464),223.,2,5.)}
    r.require(scope in limits,'Unknown source-pair validation scope')
    dimensions,electrons,nspin,spin=limits[scope]
    r.require(record.get('dimensions')==dimensions,'Source dimensions differ from the validation scope')
    r.require(record.get('F000')==[electrons,0.0], 'Source electron normalization mismatch')
    r.require(record.get('n_spin',1)==nspin,'Source spin-channel count mismatch')
    r.require(record.get('spin_F000',[0.,0.])==[spin,0.],'Source spin normalization mismatch')
    return {'wavefunction_sha256':record['source_sha256'],
            'reducible_sha256':record['reducible_sha256']}

def prepare(previous,current,previous_atoms,current_atoms,source_geometry):
    old,new=map(r.parse,(previous,current))
    r.require(old.invariants()==new.invariants(),'Cell, symmetry, basis or SCF settings changed')
    r.require(previous_atoms==current_atoms and len(current_atoms)==len(new.numbers),
              'Accepted atom identities/order changed')
    r.require(len({a['label'] for a in current_atoms})==len(current_atoms), 'Duplicate accepted identity')
    r.require([a['atomic_number'] for a in current_atoms]==new.numbers, 'Element identity mismatch')
    orbits=g.validate_orbits(source_geometry,old,old,new)
    # The bounded experimental input envelope is NOT a passing final-result
    # certificate. The large-shift LM case inside it is known to fail mapping.
    shift=r.maximum_displacement(old,new)
    r.require(shift<=0.25,'Outside the bounded experimental geometry envelope')
    deck='\n'.join([new.title,*new.geometry,*new.basis,*new.scf[:-1],
                    'GUESSYMP','SAVEPRED','END'])+'\n'
    return deck,dict(orbit_evidence=orbits,max_displacement_A=shift,
                     unchanged_destination_integral_classification=True)

def mapping_evidence(output):
    r.require(not re.search(r'ERROR\s*\*|\bNaN\b|\bInfinity\b|SIGSEGV|SIGABRT',output,re.I),
              'Restart output contains an error')
    sets=re.findall(r'NUMBER OF COUPLE SETS \(NEW, OLD, FOUND\):\s+(\d+)\s+(\d+)\s+(\d+)',output)
    vectors=re.findall(r'NUMBER OF IRREDUCIBLE G VECTORS\s*:\s+(\d+)\s+(\d+)\s+(\d+)',output)
    r.require(len(sets)==len(vectors)==1,'Need exactly one explicit restart-mapping report')
    result={}
    for key,values in [('couple_sets',sets[0]),('irreducible_vectors',vectors[0])]:
        new,old,found=map(int,values)
        r.require(0<new==found<=old,'Not every destination entry is mapped from source')
        result[key]=dict(new=new,old=old,found=found)
    return result

def is_pre_scf_missing_vector_failure(output):
    """Classify a known refusal only; caller must preserve failure before retry.

    Other failures and any attempted SCF cycle require independent diagnosis.
    This function never interprets a failed SCF as a successful restart.
    """
    errors=[line.strip() for line in output.splitlines() if 'ERROR' in line]
    expected='ERROR **** PGGP **** G-VECTOR NOT FOUND IN PREVIOUS DENSITY MATRIX'
    return (errors==[expected] and 'SCF ENDED' not in output and
            not re.search(r'^\s*CYC\s+\d+',output,re.M) and
            not re.search(r'\bNaN\b|\bInfinity\b|SIGSEGV|SIGABRT',output,re.I))
