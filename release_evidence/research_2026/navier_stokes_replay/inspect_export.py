"""Streamed export identity and scope checks; not a replacement type checker."""
import hashlib,json,sys
from pathlib import Path
def require(ok,why):
 if not ok:raise ValueError(why)
def key(text):return tuple(('str',part) for part in text.split('.'))
def inspect(path,targets,permitted,primitive):
 require(isinstance(targets,list) and targets and all(type(t) is str and t for t in targets),'nonempty theorem selection')
 require(len(targets)==len(set(targets)),'duplicate theorem selection')
 names={0:()};declared={};axioms=[];counts={};meta=None;digest=hashlib.sha256();lines=0
 def unique(items):
  result={}
  for k,v in items:require(k not in result,'duplicate JSON key');result[k]=v
  return result
 with Path(path).open('rb') as f:
  for raw in f:
   digest.update(raw);lines+=1;require(len(raw)<=8*1024**2,'line byte limit')
   row=json.loads(raw,object_pairs_hook=unique);require(isinstance(row,dict),'row object')
   if lines==1:
    require(set(row)=={'meta'},'initial metadata');meta=row['meta'];continue
   require('meta' not in row,'duplicate metadata')
   if 'in' in row:
    index=row['in'];require(type(index) is int and index>0 and index not in names,'name index')
    kind='str' if 'str' in row else 'num';part=row[kind];pre=part['pre']
    require(type(pre) is int and pre in names,'name prefix')
    value=part['str'] if kind=='str' else part['i']
    require((kind=='str' and type(value) is str) or (kind=='num' and type(value) is int and value>=0),'name component')
    names[index]=names[pre]+((kind,value),)
   for kind in ['axiom','def','thm','opaque','quot']:
    if kind not in row:continue
    info=row[kind];index=info['name'];require(type(index) is int and index in names,'declaration name')
    name=names[index];require(name not in declared,'duplicate declaration');declared[name]=kind
    counts[kind]=counts.get(kind,0)+1
    if kind=='axiom':axioms.append(name)
   if 'inductive' in row:
    for group in ['types','ctors','recs']:
     for info in row['inductive'][group]:
      index=info['name'];require(type(index) is int and index in names,'inductive name');name=names[index]
      require(name not in declared,'duplicate inductive declaration');declared[name]=group;counts[group]=counts.get(group,0)+1
 require(meta is not None and meta['lean']['version']=='4.34.0-rc2' and meta['format']['version']=='3.1.0','pinned export format')
 require(all(declared.get(key(t))=='thm' for t in targets),'selected theorem missing')
 require(all(key(t) in declared for t in primitive),'selected primitive missing')
 require(set(axioms)<=set(map(key,permitted)),'unpermitted exported axiom')
 return {'passed':True,'sha256':digest.hexdigest(),'bytes':Path(path).stat().st_size,'lines':lines,'metadata':meta,
         'declaration_count':len(declared),'declaration_kinds':counts,'selected_theorems':targets,
         'exported_axioms':['.'.join(str(v) for _,v in name) for name in axioms],
         'scope':'Export identity, name presence and axiom inventory; type validity and challenge equivalence are separate checks.'}
if __name__=='__main__':
 cfg=json.loads(Path(sys.argv[2]).read_text());print(json.dumps(inspect(sys.argv[1],cfg['config']['theorem_names'],cfg['config']['permitted_axioms'],cfg['primitive_targets'])))
