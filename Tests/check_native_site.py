"""Integration test: pass one or more synthetic verify_site.py job directories."""
from pathlib import Path
import sys
import shutil
import tempfile
import json
import numpy as np
from lamagoet_qt.normal_cycle import read_cycle
from lamagoet_qt.options_schema import complete_job_options
from lamagoet_qt.positive_cycle import cycle_shift


def check(p):
    doc = (p/'ha_adp.summary').read_text()
    report = dict(line.split(maxsplit=1) for line in doc.splitlines())
    opts=complete_job_options(dict(JOBNAME='curved_site_interface',
        TONTO_REFINEMENT_TARGET=report['target'], TONTO_LEAST_SQUARES_SOLVER=report['solver'],
        CURVED_MODEL='shared_u_mixture', POSITIVE_TARGETS='["Cl1","C1"]',
        EXTI='yes' if 'extinction_factor' in report else 'no',
        LAMBDA_HALF='true' if 'lambda_half_fraction' in report else 'false',
        SCFCALCPROG='Crystal14', RESDENS='false',CALCULATE_FLACK_PARAMETER='false'))
    def read(path):
        return read_cycle(path,path/'model.cif',opts=opts,crystal23=False)
    v=read(p)
    assert cycle_shift(v,v)['max_shift_over_esd'] == 0
    if (p.parent/'next').exists():
        shift=cycle_shift(v, read(p.parent/'next'))
        print('Restart shift', shift)
        assert shift['max_shift_over_esd'] < .01
    kinds = v.provenance['boundary_kinds']
    assert kinds[1] == 'regular'
    with tempfile.TemporaryDirectory() as tmp:
        q=Path(tmp)/'joint'
        shutil.copytree(p,q)
        def corrupt(name,new):
            path=q/name
            original=path.read_text()
            assert new != original
            path.write_text(new)
            try:
                read(q)
            except ValueError:
                pass
            else:
                raise AssertionError('Accepted corrupt '+name)
            path.write_text(original)
        def change(key, value):
            line=next(line for line in doc.splitlines() if line.startswith(key+' '))
            corrupt('ha_adp.summary', doc.replace(line,key+' '+value,1))
        change('boundary_slopes','-1 0')
        change('excluded_shape_indices','3')
        change('status','converged')
        corrupt('ha_adp.covariance',(p/'ha_adp.covariance').read_text().replace('# Structural tangent:', '# removed:',1))
        quartics=np.array(report['boundary_quartics'].split(),float)
        quartics[4]=-99
        change('boundary_quartics',' '.join(map(str,quartics)))
        model='positive.target-000001.model.json'
        cloud=json.loads((p/model).read_text())
        cloud['site_rotations']=[np.eye(3).tolist()]
        corrupt(model,json.dumps(cloud))
        cloud=json.loads((p/model).read_text())
        cloud['mixture_weight']=.23
        corrupt(model,json.dumps(cloud))
    print('PASS', p.parent.name, kinds, 'rank',v.provenance['tangent_rank'], '7 corruption guards')
    return v


if __name__=='__main__':
    assert sys.argv[1:]
    for path in sys.argv[1:]:
        check(Path(path))
