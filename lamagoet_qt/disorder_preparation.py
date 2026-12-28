"""Prepare explicit molecular-disorder recipes using hash-checked native tools.

Preparation writes input files only. It never invokes a QM endpoint, fits data,
assigns a disorder group automatically, or certifies a prepared density.
"""
from pathlib import Path
import argparse
import datetime
import json
import os
import subprocess
from .disorder_job import deployment, digest, require
from .disorder_populations import occupancy_information


PREPARE_CODE = '''
import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from disorder_general_prepare import SCHEMA as GENERAL,prepare_general_job
from disorder_group_prepare import SCHEMA as P1,prepare_group_job
from disorder_fullcell_workflow import RIDING_SCHEMA,require_outer_policy
recipe=Path(sys.argv[2]);spec=json.loads(recipe.read_text())
if spec.get('schema') not in (GENERAL,P1):
    raise ValueError('Select an explicit general-group or P1 disorder recipe, not a CIF or fit plan')
options=spec.get('fit_options',{})
if 'riding' in options:
    require_outer_policy(dict(schema=RIDING_SCHEMA,riding=options['riding']))
prepare=prepare_general_job if spec['schema']==GENERAL else prepare_group_job
record=prepare(recipe,sys.argv[3])
print(json.dumps(record,allow_nan=False))
'''


def preparation_summary(output, record):
    """Only read a completed preparation; no rank, ESD or QM claims."""
    output=Path(output)
    require(record.get('status')=='prepared_complete_sources_not_run' and
            record.get('source_QM_verified') is False and record.get('self_consistent_HAR') is False,
            'No authoritative unrun preparation record returned')
    fit=json.loads((output/'fit-plan.json').read_text())
    manifest=json.loads((output/'fullcell-sources.json').read_text())
    electrons=record.get('electrons_per_representative',record.get('electrons_per_configuration'))
    require(isinstance(electrons,list) and electrons and all(type(n) is int and n>0 and n%2==0 for n in electrons),
            'Missing complete neutral closed-shell electron counts')
    labels=manifest['site_labels'];member=manifest['membership']
    require(labels and len(member)==len(labels) and len(member[0])>0,'Missing complete-state membership')
    riding=fit.get('riding',{})
    detail = {}
    if 'orbits' in record:
        index = record['orbits']['orbit_index']
        weights = record['starting_orbit_weights']
        detail = dict(configuration_orbits=index, configuration_probabilities=[
            weights[i]/index.count(i) for i in index])
    return dict(schema='lamagoet_disorder_preparation_summary_v1',
        status='prepared_complete_sources_not_run',output=str(output),
        states=len(member[0]),QM_representatives=len(electrons), **detail,
        electrons_per_representative=electrons,site_labels=labels,
        occupancy_information=occupancy_information(record,manifest),
        starting_orbit_weights=record['starting_orbit_weights'],
        free_population_parameters=record['free_population_parameters'],
        riding_model=riding.get('model'),riding_groups=len(riding.get('groups',[])),
        source_QM_verified=False,self_consistent_HAR=False,
        source_run=str(output/'source-run'),fit_plan=str(output/'fit-plan.json'),
        limitations=record['limitations'])


def prepare_recipe(deployment_file, recipe, output):
    require(os.name!='nt','Run experimental disorder preparation from lamaGOET inside Linux/WSL.')
    path,tools=deployment(deployment_file)
    needed={'disorder_general_prepare.py','disorder_group_prepare.py','disorder_fullcell_workflow.py'}
    require(needed <= set(tools['installed_sha256']),
            'This deployment lacks validated group preparation. Choose a compatible deployment.')
    recipe=Path(recipe).expanduser().resolve();output=Path(output).expanduser().resolve()
    require(recipe.is_file(),'Select an explicit recipe JSON file')
    require(not output.exists() and output.parent.is_dir(),
            'Use a new result directory with an existing parent; prepared results are never overwritten')
    require(not output.is_relative_to(path.parent),'Prepare outside the validated deployment')
    before=digest(recipe)
    recipe_data=json.loads(recipe.read_bytes())
    require(isinstance(recipe_data,dict) and isinstance(recipe_data.get('fit_options',{}),dict),
            'Expected an explicit disorder recipe with a fit options object.')
    options=recipe_data.get('fit_options',{})
    if 'observation_model' in options:
        require('disorder_observation_contract.py' in tools['installed_sha256'],
                'This deployment does not support disorder WGHT/EXTI. Select a validated observation-model deployment.')
    command=[tools['python'],'-c',PREPARE_CODE,str(path.parent),str(recipe),str(output)]
    process=subprocess.run(command,capture_output=True,text=True,timeout=120,
        env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'})
    require(process.returncode==0,'Input preparation failed; no SCF or fit was launched. '
            'Retain any partial preparation record for inspection.\n'+process.stderr[-6000:])
    record=json.loads(process.stdout)
    require(record.get('recipe')==str(recipe) and record.get('recipe_sha256')==before and digest(recipe)==before,
            'Recipe changed during preparation')
    native_record=output/'preparation.json'
    require(json.loads(native_record.read_text())==record,'Preparation output does not match its retained record')
    for name,expected in record.get('generated_sha256',{}).items():
        candidate=(output/name).resolve()
        require(candidate.is_relative_to(output) and candidate.is_file() and digest(candidate)==expected,
                'Prepared input changed: '+name)
    result=preparation_summary(output,record)
    result.update(deployment=str(path),deployment_sha256=digest(path),recipe=str(recipe),recipe_sha256=before,
        prepared_plan_supported=tools.get('prepared_plan_supported') is True and
                                'disorder_prepared_har.py' in tools['installed_sha256'],
        native_record_sha256=digest(native_record),command=command,returncode=process.returncode,
        finished_UTC=datetime.datetime.now(datetime.timezone.utc).isoformat())
    with (output/'gui-preparation.json').open('x') as stream:
        stream.write(json.dumps(result,indent=2)+'\n')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('deployment');parser.add_argument('recipe');parser.add_argument('output')
    args=parser.parse_args()
    print(json.dumps(prepare_recipe(args.deployment,args.recipe,args.output),indent=2))


if __name__=='__main__':main()
