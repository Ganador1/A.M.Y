"""Offline consistency check. An optional externally retained tail anchors history.

Rehashing a wholly rewritten journal can pass without a trusted external tail.
Neither form authenticates an author or establishes scientific truth.
"""
import hashlib
import json
from pathlib import Path

def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def verify_journal(directory,expected_tail=None):
    errors=[];count=0;tail='0'*64;run_id=None;protocol_hash=None;assessments={}
    try:
        directory=Path(directory)
        status=json.loads((directory/'checkpoint.json').read_bytes())
        with (directory/'events.jsonl').open('rb') as f:
            for count,line in enumerate(f,1):
                if not line.endswith(b'\n'):raise ValueError('incomplete event line')
                def pairs(items):
                    d={}
                    for k,v in items:
                        if k in d:raise ValueError('duplicate key')
                        d[k]=v
                    return d
                row=json.loads(line,object_pairs_hook=pairs)
                if set(row)!={'schema','run_id','seq','previous_hash','time_utc','kind','payload','hash'}:
                    raise ValueError('event fields mismatch')
                if row['schema']!='amy.portfolio.event.v2' or type(row['seq']) is not int or row['seq']!=count-1:
                    raise ValueError('event sequence/schema mismatch')
                if count==1:
                    run_id=row['run_id']
                    if row['kind']!='run_started':raise ValueError('missing start event')
                    protocol_hash=row['payload'].get('protocol_sha256')
                    if protocol_hash is not None:
                        protocol=json.loads((directory/'protocol.json').read_bytes())
                        if _digest(protocol)!=protocol_hash or protocol['source_hashes']!=row['payload']['sources']:
                            raise ValueError('protocol/source binding mismatch')
                    for rel,digest in row['payload']['sources'].items():
                        p=directory/'sources'/rel
                        if p.is_symlink() or (directory/'sources').resolve() not in p.resolve().parents:
                            raise ValueError('source path escape')
                        if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('source snapshot mismatch')
                if row['run_id']!=run_id or row['previous_hash']!=tail:raise ValueError('event linkage mismatch')
                payload=row['payload']
                if row['kind']=='candidate_assessed' and 'witness' in payload:
                    witness_path=directory/payload['witness']
                    if witness_path.is_symlink() or (directory/'assessments').resolve() not in witness_path.resolve().parents:
                        raise ValueError('assessment path escape')
                    witness=json.loads(witness_path.read_bytes())
                    if (_digest(witness)!=payload['witness_sha256'] or witness['run_id']!=run_id or
                        witness['protocol_sha256']!=protocol_hash or
                        witness['verifier_sources_sha256']!=_digest(protocol['source_hashes']) or
                        _digest(witness['proposal'])!=witness['proposal_sha256'] or
                        _digest(witness['result'])!=witness['result_sha256'] or
                        witness['result']!=payload['result'] or witness['classification']!=payload['classification']):
                        raise ValueError('assessment input/result/protocol binding mismatch')
                    assessments[row['hash']]=(payload,witness)
                if row['kind']=='candidate_duplicate':
                    ref=payload['duplicate_of']
                    if ref['assessment_event_hash'] not in assessments:
                        raise ValueError('duplicate references an unrecorded assessment')
                recorded=row.pop('hash')
                tail=hashlib.sha256(json.dumps(row,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
                if recorded!=tail:raise ValueError('event content hash mismatch')
        if count==0:raise ValueError('empty history')
        if status['run_id']!=run_id or status['journal_events']!=count or status['journal_tail']!=tail:
            raise ValueError('checkpoint does not bind complete journal')
        if protocol_hash is not None:
            if status.get('protocol_sha256')!=protocol_hash:raise ValueError('status protocol mismatch')
            for section in ('leaderboard','prior_incumbents'):
                for key,entry in status.get(section,{}).items():
                    payload,witness=assessments[entry['assessment_event_hash']]
                    allowed=('prior_incumbent',) if section=='prior_incumbents' else ('verified_finite','numerical_observation')
                    if (entry['classification'] not in allowed or entry['classification']!=payload['classification'] or
                        entry['run_id']!=run_id or entry['protocol_sha256']!=protocol_hash or
                        entry['candidate_hash']!=witness['canonical_candidate_sha256'] or
                        entry['verifier_sources_sha256']!=witness['verifier_sources_sha256'] or
                        entry['witness']!=payload['witness'] or entry['witness_sha256']!=payload['witness_sha256'] or
                        entry['score']!=str(witness['result']['score']) or
                        entry['upper']!=witness['result'].get('score_upper') or
                        key!=witness['result']['comparison_key']):
                        raise ValueError('leaderboard is not bound to its assessment')
            board=json.loads((directory/'leaderboard.json').read_bytes())
            if (board['observed']!=status['leaderboard'] or board['prior_incumbents']!=status['prior_incumbents'] or
                board['run_id']!=run_id or board['protocol_sha256']!=protocol_hash):
                raise ValueError('leaderboard/checkpoint mismatch')
        if expected_tail is not None and tail!=expected_tail:raise ValueError('externally retained tail mismatch')
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:errors.append(str(exc))
    return {'integrity_verified':not errors,'external_tail_matched':not errors and expected_tail is not None,
            'event_count':count,'tail':tail,'errors':errors,'authenticated':False,
            'scientific_truth_verified':False,'novelty_verified':False}
