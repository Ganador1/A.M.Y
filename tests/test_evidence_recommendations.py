import hashlib,json,sqlite3
from pathlib import Path
import pytest
from core.evidence_recommendations import retrieve

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def catalog(tmp,links):
    db=tmp/'catalog.sqlite';c=sqlite3.connect(db);c.executescript('CREATE TABLE records(id TEXT PRIMARY KEY,kind TEXT,source TEXT,source_sha256 TEXT,artifact_source TEXT,artifact_sha256 TEXT,payload TEXT);CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,text);')
    for ident,parent in links.items():
        p=tmp/(ident+'.json');v={'lesson':ident+' cuatro cambios'}
        if parent is not None:v['supersedes_recommendation']=parent
        p.write_text(json.dumps(v));c.execute('INSERT INTO records VALUES(?,?,?,?,?,?,?)',(ident,'lesson',str(p),sha(p),str(p),sha(p),json.dumps(v)));c.execute('INSERT INTO search VALUES(?,?)',(ident,json.dumps(v)))
    c.commit();c.close();return db,sha(db)

def test_preserves_history_and_resolves_transitive_update(tmp_path):
    db,digest=catalog(tmp_path,{'old':None,'middle':'old','new':'middle'});before=db.read_bytes();r=retrieve(db,digest,identifier='old')[0]
    assert r['matched_record']['id']=='old' and r['recommendation_status']=='superseded'
    assert [x['id'] for x in r['current_recommendations']]==['new'] and len(r['lineage'])==2
    assert not r['current_recommendations'][0]['interpretation_verified'] and db.read_bytes()==before

def test_changed_replacement_source_fails_even_when_old_is_fresh(tmp_path):
    db,digest=catalog(tmp_path,{'old':None,'new':'old'});(tmp_path/'new.json').write_text('changed')
    with pytest.raises(ValueError,match='STALE'):retrieve(db,digest,identifier='old')

def test_digest_mismatch_rejected(tmp_path):
    db,digest=catalog(tmp_path,{'old':None})
    with pytest.raises(ValueError,match='commitment'):retrieve(db,'0'*64,identifier='old')

@pytest.mark.parametrize('links',[{'a':'b','b':'a'},{'a':'missing'}])
def test_invalid_lineage_rejected(tmp_path,links):
    db,digest=catalog(tmp_path,links)
    with pytest.raises(ValueError):retrieve(db,digest,identifier='a')

def test_branches_preserved_without_silent_winner(tmp_path):
    db,digest=catalog(tmp_path,{'old':None,'a':'old','b':'old'});r=retrieve(db,digest,identifier='old')[0]
    assert r['multiple_current_recommendations'] and [x['id'] for x in r['current_recommendations']]==['a','b']

def test_lexical_input_is_data(tmp_path):
    db,digest=catalog(tmp_path,{'old':None,'new':'old'})
    assert retrieve(db,digest,query='cuatro " OR 1=1 --')
    assert retrieve(db,digest,identifier='absent')==[]
