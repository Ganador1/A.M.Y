"""Exact ranking of retained feasible lower bounds, including the seed."""
from fractions import Fraction as F

def rank(records,seed_ratio):
    values={'seed':F(seed_ratio)}
    for row in records:
        name=row['measurement_id']
        if not isinstance(name,str) or name in values: raise ValueError('duplicate or invalid measurement ID')
        ratio=F(row['exact_ratio'])
        if ratio<=0: raise ValueError('positive feasible bound required')
        values[name]=ratio
    groups=[]
    for value in sorted(set(values.values()),reverse=True):
        groups.append(sorted(k for k,v in values.items() if v==value))
    comparisons=[]
    keys=list(values)
    for i,left in enumerate(keys):
        for right in keys[i+1:]:
            a,b=values[left],values[right]
            comparisons.append({'left':left,'right':right,'relation':'gt' if a>b else 'lt' if a<b else 'eq'})
    best=max(values.values())
    summary='Best retained feasible lower bound: '+str(best)+'; achieved by '+', '.join(groups[0])+'. No global optimality or novelty established.'
    return {'objective':'maximize_C6.6_lower_bound','ordered_groups':groups,
            'best_measurement_ids':groups[0],'best_exact_ratio':str(best),
            'comparisons':comparisons,'summary':summary}
