"""Checksums and runtime validation; no FIXINDEX record construction."""
import hashlib,json,math,re
from . import geometry_evidence as g
from . import restart_contract as r


def payload_hash(record):
    return hashlib.sha256(json.dumps({k:v for k,v in record.items() if k!='payload_sha256'},sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def check_hash(value):
    r.require(isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value),'Missing or invalid checksum')


def check_context(context):
    r.require(isinstance(context,dict) and set(context)=={'runner_sha256','executable_sha256','nproc','version'},'Incomplete runtime provenance')
    check_hash(context['runner_sha256']);check_hash(context['executable_sha256'])
    r.require(type(context['nproc']) is int and context['nproc']>0,'Invalid MPI rank count')
    r.require(context['version']=='v1.0.1','Unvalidated CRYSTAL runtime version')
