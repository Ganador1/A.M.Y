"""Check retained solver coefficients and candidates, without building or solving."""
from itertools import combinations

def require(c,m):
    if not c:raise ValueError(m)
def geometry(points):
    require(all(type(p)==list and len(p)==4 and all(type(x)==int for x in p) for p in points),'Integer coordinates required')
    require(len({tuple(p) for p in points})==len(points),'Duplicate coordinates')
    result=[]
    for i,j in combinations(range(len(points)),2):
        a,b,c,d=[points[i][k]-points[j][k] for k in range(4)];A=12*a+6*b+10*c+5*d;B=6*b+5*d;C=2*c+d
        if A*A+33*d*d+3*B*B+11*C*C==144 and -A*d+B*C==0:result.append([i,j])
    return result

def verify_model(m,p,arm):
    require(arm in ('at_most_four','exactly_four'),'Arm required')
    pool=p['pool'];n=len(pool);edges=geometry(pool);require(edges==p['pool_edges'],'Pool geometry differs')
    base=p['baseline'];require(base['denominator']==1 and base['n']==100 and geometry(base['points'])==base['edges'] and len(base['edges'])==439,'Baseline geometry differs')
    inside=[pool.index(x) for x in base['points']];nv=n+len(edges)
    require(m['variables']==nv and m['vertex_variables']==n,'Variable counts')
    require(m['column_lower']==[0]*nv and m['column_upper']==[1]*nv and m['cost']==[0]*nv and m['integrality']==[1]*n+[0]*len(edges),'Variable semantics')
    require(m['objective_offset']==0 and m['minimize'] is True,'Objective semantics')
    rs=m['rows'];require(len(rs)==2*len(edges)+3,'Row count')
    for k,(a,b) in enumerate(edges):
        for r,v in ((rs[2*k],a),(rs[2*k+1],b)):
            require(r=={'lower':None,'upper':0,'terms':[[v,-1],[n+k,1]]},'Edge activation row differs')
    require(rs[-3]=={'lower':100,'upper':100,'terms':[[i,1] for i in range(n)]},'Cardinality differs')
    require(rs[-2]=={'lower':96,'upper':96 if arm=='exactly_four' else None,'terms':[[i,1] for i in sorted(inside)]},'Exchange constraint differs')
    require(rs[-1]=={'lower':440,'upper':None,'terms':[[n+i,1] for i in range(len(edges))]},'Target differs')
    return {'input_bound':True,'variables':nv,'constraints':len(rs),'pool_edges':len(edges),'scope':'Exact coefficients of the finite binary feasibility model. No certificate of solver search or infeasibility.'}

def candidate(values,p,arm):
    n=len(p['pool']);selected=[i for i,v in enumerate(values[:n]) if v>.5];points=[p['pool'][i] for i in selected];edges=geometry(points)
    old={tuple(x) for x in p['baseline']['points']};removed=len(old-{tuple(x) for x in points});valid=len(points)==100 and (removed==4 if arm=='exactly_four' else removed<=4) and len(edges)>=440
    return {'n':len(points),'denominator':1,'points':points,'edges':edges,'edge_count':len(edges),'removed':removed,'target_verified':valid,'scope':'Exact geometric candidate only; no optimality or novelty assertion.'}
