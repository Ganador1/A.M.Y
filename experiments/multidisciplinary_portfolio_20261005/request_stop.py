"""Request stop only from a v2 campaign. Does not inspect or signal any PID."""
import argparse
import json
from pathlib import Path

def request_stop(directory):
    directory=Path(directory)
    control=json.loads((directory/'control.json').read_text())
    if control.get('schema')!='amy.portfolio.control.v2' or not isinstance(control.get('run_id'),str):
        raise ValueError('unrecognized campaign control; no stop request written')
    status=json.loads((directory/'status.json').read_text())
    if status.get('run_id')!=control['run_id']:raise ValueError('status/control run IDs differ')
    if status.get('status') not in ('RUNNING','STOPPING'):return 'already terminal'
    path=directory/'stop.request.json';tmp=directory/'stop.request.json.tmp'
    tmp.write_text(json.dumps({'run_id':control['run_id']})+'\n');tmp.replace(path)
    return 'stop requested; wait for matching run_id with STOPPED in status.json'

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory');a=p.parse_args()
    print(request_stop(a.directory))
