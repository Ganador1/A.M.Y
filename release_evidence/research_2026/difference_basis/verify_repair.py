"""Independent integer verifier for an exact conditional one-exchange optimum."""
import hashlib,json,sys,time
from pathlib import Path

def require(ok,message):
 if not ok:raise ValueError(message)
def integer_list(values):
 return isinstance(values,list) and all(type(x) is int for x in values) and values==sorted(set(values))
def verify(c):
 require(isinstance(c,dict) and set(c)=={'schema','basis','target','required_difference','possible_additions','lower_bound_missing','removal_witnesses','attaining_exchange'},'certificate schema')
 require(c['schema']=='amy.one_exchange_gap_optimum.v1','certificate kind')
 s=c['basis'];target=c['target'];required=c['required_difference'];bound=c['lower_bound_missing']
 require(integer_list(s) and 2<=len(s)<=360 and all(abs(x)<=100000 for x in s),'basis')
 require(type(target) is int and 1<=target<=49110 and type(required) is int and 1<=required<=target,'target/required difference')
 require(type(bound) is int and 1<=bound<=target,'positive lower bound')
 old=set(s);require(not any(x+required in old for x in old),'required difference is already covered')
 possible=sorted(({x+required for x in old}|{x-required for x in old})-old)
 require(integer_list(c['possible_additions']) and c['possible_additions']==possible,'complete addition set')
 rows=c['removal_witnesses'];require(isinstance(rows,list) and len(rows)==len(s),'all removals required');seen=set();cases=0;min_proved=target
 for row in rows:
  require(isinstance(row,dict) and set(row)=={'remove','private_gaps'},'removal schema')
  r=row['remove'];gaps=row['private_gaps'];require(type(r) is int and r in old and r not in seen,'removal identity');seen.add(r)
  require(integer_list(gaps) and bound<=len(gaps)<=target and all(1<=d<=target for d in gaps),'private gap list')
  remaining=old-{r}
  for d in gaps:require(not any(x+d in remaining for x in remaining),'private gap is present')
  for a in possible:
   # The bound is conditional on retaining the repaired required difference.
   if a-required not in remaining and a+required not in remaining:continue
   repaired=sum(a-d in remaining or a+d in remaining for d in gaps)
   missing=len(gaps)-repaired;require(missing>=bound,'lower bound violated');cases+=1;min_proved=min(min_proved,missing)
 require(seen==old,'missing removal')
 witness=c['attaining_exchange'];require(isinstance(witness,dict) and set(witness)=={'add','remove'} and all(type(x) is int for x in witness.values()),'attaining witness schema')
 a,r=witness['add'],witness['remove'];require(a in possible and r in old,'attaining exchange')
 candidate=sorted((old-{r})|{a});require(len(candidate)==len(s),'witness cardinality')
 actual={y-x for i,x in enumerate(candidate) for y in candidate[i+1:]}
 require(required in actual,'witness loses required difference')
 missing=[d for d in range(1,target+1) if d not in actual];require(len(missing)==bound,'upper witness does not attain lower bound')
 return {'verified':True,'basis_size':len(s),'target':target,'required_difference':required,'max_exchanges':1,'minimum_missing_conditioned_on_required_coverage':bound,'possible_additions':len(possible),'removals':len(seen),'feasible_add_remove_cases_checked':cases,'attaining_exchange':witness,'attaining_basis_sha256':hashlib.sha256(json.dumps(candidate,separators=(',',':')).encode()).hexdigest(),'attaining_missing_first_24':missing[:24],
 'scope':'Exact minimum only over one-exchange modifications of this explicit basis that cover the required difference; arbitrary integer additions. No conclusion about two or more exchanges or other bases.',
 'family_optimality_verified':True,'global_optimality_verified':False,'novelty_verified':False,'Lean_verified':False}
def load(path):
 def unique(items):
  out={}
  for k,v in items:require(k not in out,'duplicate key');out[k]=v
  return out
 raw=Path(path).read_bytes();require(len(raw)<=4000000,'certificate byte bound');return json.loads(raw,object_pairs_hook=unique)
if __name__=='__main__':
 start=time.monotonic();result=verify(load(sys.argv[1]));print(json.dumps(result|{'verification_seconds':time.monotonic()-start}))
