"""Source-pair provenance for the guarded lamaGOET GUESSYMP adapter.

Unlike FIXINDEX, a GUESSYMP restart uses the destination's ordinary integral
classification. Its source reference must be its LAST effective geometry.
"""
import math,re
from . import geometry_evidence as g
from . import guessymp_checks as c
from . import provenance_contract as p
from . import restart_contract as r

def check_runtime(context):
    required={'runner_sha256','executable_sha256','properties_sha256','nproc','version'}
    r.require(isinstance(context,dict) and set(context)==required,'Incomplete GUESSYMP runtime context')
    p.check_hash(context['properties_sha256'])
    p.check_context({key:value for key,value in context.items() if key!='properties_sha256'})

def plain_input(submitted):
    rows=submitted.splitlines()
    for key in ('GUESSYMP','SAVEPRED'):
        r.require(sum(line.strip()==key for line in rows)<=1,'Duplicate restart directive')
    # Accept only our exact terminal block, never erase an unexpected nested
    # directive or reinterpret any FIXINDEX/GUESSP input.
    tail=[line.strip() for line in rows if line.strip()]
    if 'GUESSYMP' in tail or 'SAVEPRED' in tail:
        r.require(tail[-3:]==['GUESSYMP','SAVEPRED','END'],'Unexpected restart input layout')
        rows=[line for line in rows if line.strip() not in ('GUESSYMP','SAVEPRED')]
    plain='\n'.join(rows)+'\n';r.parse(plain)
    return plain

def successful_output(output,deck):
    r.require(not re.search(r'\bNaN\b|\bInfinity\b|ERROR\s*\*|SIGSEGV|SIGABRT',output,re.I),
              'Failed or nonfinite SCF output')
    matches=re.findall(r'SCF ENDED - CONVERGENCE ON ENERGY\s+E\(AU\)\s+([+\-\d.E]+)\s+CYCLES\s+(\d+)',output)
    r.require(len(matches)==1 and math.isfinite(float(matches[0][0])),'Need one converged finite SCF')
    tables=g.geometry_tables(output);r.require(len(tables)==1,'Unexpected integral reference geometry')
    g.validate_target(tables[0],deck)
    g.validate_orbits(tables[0],deck,deck,deck)
    return tables[0],float(matches[0][0]),int(matches[0][1])

def make_record(submitted,output,atoms,source_pair,wavefunction,reducible,context,*,successful_exit):
    r.require(successful_exit is True,'Launcher did not finish successfully')
    check_runtime(context)
    r.require(source_pair.get('executable_sha256')==context['properties_sha256'],
              'Reducible-density producer does not match the recorded properties executable')
    pair=c.verify_source_pair(source_pair,wavefunction,reducible)
    plain=plain_input(submitted);deck=r.parse(plain)
    geometry,energy,cycles=successful_output(output,deck)
    c.prepare(plain,plain,atoms,atoms,geometry)
    mapping=c.mapping_evidence(output) if '\nGUESSYMP\n' in submitted else None
    record=dict(version=3,method='GUESSYMP',status='verified_source_pair',effective_input=plain,
        effective_geometry=geometry,ordered_atoms=atoms,context=context,
        submitted_sha256=r.digest(submitted),output_sha256=r.digest(output),
        energy_Ha=energy,cycles=cycles,initial_mapping=mapping,**pair)
    record['payload_sha256']=p.payload_hash(record)
    return record

def prepare(record,current,atoms,wavefunction,reducible,context):
    r.require(record.get('version')==3 and record.get('method')=='GUESSYMP' and
              record.get('status')=='verified_source_pair','No GUESSYMP source-pair provenance')
    r.require(record.get('payload_sha256')==p.payload_hash(record),'Source record checksum changed')
    check_runtime(context);r.require(context==record['context'],'Runtime context changed')
    r.require(c.sha(wavefunction)==record['wavefunction_sha256'],'Wavefunction changed')
    r.require(c.sha(reducible)==record['reducible_sha256'],'Reducible density changed')
    return c.prepare(record['effective_input'],current,record['ordered_atoms'],atoms,record['effective_geometry'])

def verify_completed_attempt(submitted,output,*,successful_exit):
    r.require(successful_exit is True,'Restart launcher did not finish successfully')
    plain=plain_input(submitted)
    r.require('\nGUESSYMP\n' in submitted,'Not a GUESSYMP attempt')
    geometry,energy,cycles=successful_output(output,r.parse(plain))
    mapping=c.mapping_evidence(output)
    return dict(geometry=geometry,energy_Ha=energy,cycles=cycles,mapping=mapping,
                note='Completed restart only; scientific comparison against a fresh SCF from scratch is a separate required validation')
