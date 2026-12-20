import asyncio
import json
import threading
from unittest.mock import patch
import pytest
from memory.semantic import SemanticMemory

@pytest.mark.asyncio
async def test_failed_disk_write_keeps_dirty_and_old_file_then_retries(tmp_path):
    path=tmp_path/'graph.json';m=SemanticMemory({'knowledge_graph_path':str(path),'knowledge_graph_save_interval':0})
    await m.add_fact('first','is','retained')
    original=path.read_bytes()
    with patch('memory.semantic.os.replace',side_effect=OSError('disk full')):
        with pytest.raises(OSError):await m.add_fact('second','is','pending')
    assert m._dirty and path.read_bytes()==original
    await m.flush()
    assert not m._dirty and len(json.loads(path.read_text())['facts'])==2

@pytest.mark.asyncio
async def test_mutation_during_write_is_not_lost_and_writes_serialized(tmp_path):
    path=tmp_path/'graph.json';m=SemanticMemory({'knowledge_graph_path':str(path),'knowledge_graph_save_interval':999})
    entered=threading.Event();release=threading.Event();original=m._write_to_disk;calls=[]
    def held(snapshot):
        calls.append(snapshot)
        if len(calls)==1:
            entered.set()
            assert release.wait(3)
        original(snapshot)
    with patch.object(m,'_write_to_disk',side_effect=held):
        first=asyncio.create_task(m.add_fact('a','b','c'))
        await asyncio.to_thread(entered.wait,3)
        second=asyncio.create_task(m.add_claim('new','claim','pending'))
        await asyncio.sleep(0)
        release.set()
        await asyncio.gather(first,second)
        assert m._dirty
        await m.flush()
    document=json.loads(path.read_text())
    assert len(document['facts'])==1 and len(document['claims'])==1 and not m._dirty
    assert not calls[0]['claims'], 'the first snapshot mutated while the writer held it'
    reloaded=SemanticMemory({'knowledge_graph_path':str(path)})
    assert reloaded.facts==m.facts and reloaded.claims==m.claims

@pytest.mark.asyncio
async def test_cancellation_does_not_release_writer_lock_while_thread_runs(tmp_path):
    m=SemanticMemory({'knowledge_graph_path':str(tmp_path/'graph.json'),'knowledge_graph_save_interval':0})
    entered=threading.Event();release=threading.Event();write=m._write_to_disk
    def held(snapshot):
        entered.set();assert release.wait(3);write(snapshot)
    with patch.object(m,'_write_to_disk',side_effect=held):
        task=asyncio.create_task(m.add_fact('a','b','c'));await asyncio.to_thread(entered.wait,3)
        task.cancel();await asyncio.sleep(0)
        assert m._save_lock.locked()
        release.set()
        with pytest.raises(asyncio.CancelledError):await task
    assert m._dirty
    await m.flush();assert not m._dirty
