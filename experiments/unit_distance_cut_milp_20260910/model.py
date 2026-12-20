"""Equivalent finite feasibility models; exact geometry checks remain separate."""
import math
import highspy
import numpy as np

def formulation(problem,arm):
    if arm not in ('at_most_four','exactly_four'):raise ValueError('Declared cut arm required')
    pool=problem['pool'];n=len(pool);edges=problem['pool_edges'];old={tuple(p) for p in problem['baseline']['points']};inside=[i for i,p in enumerate(pool) if tuple(p) in old]
    rows=[]
    for k,(a,b) in enumerate(edges):
        rows.extend([{'lower':None,'upper':0,'terms':[[a,-1],[n+k,1]]},{'lower':None,'upper':0,'terms':[[b,-1],[n+k,1]]}])
    rows.extend([{'lower':100,'upper':100,'terms':[[i,1] for i in range(n)]},
                 {'lower':96,'upper':96 if arm=='exactly_four' else None,'terms':[[i,1] for i in inside]},
                 {'lower':440,'upper':None,'terms':[[n+k,1] for k in range(len(edges))]}])
    return {'variables':n+len(edges),'vertex_variables':n,'column_lower':[0]*(n+len(edges)),'column_upper':[1]*(n+len(edges)),'integrality':[1]*n+[0]*len(edges),'cost':[0]*(n+len(edges)),'objective_offset':0,'minimize':True,'rows':rows}

def build(data,options):
    h=highspy.Highs()
    def ok(status):
        if status!=highspy.HighsStatus.kOk:raise ValueError('HiGHS operation failed: '+str(status))
    for k,v in options.items():ok(h.setOptionValue(k,v))
    ok(h.addVars(data['variables'],np.array(data['column_lower'],dtype=float),np.array(data['column_upper'],dtype=float)))
    ok(h.changeColsIntegrality(data['vertex_variables'],np.arange(data['vertex_variables'],dtype=np.int32),np.ones(data['vertex_variables'],dtype=np.uint8)))
    starts=[0];cols=[];values=[]
    for r in data['rows']:
        for c,v in r['terms']:cols.append(c);values.append(v)
        starts.append(len(cols))
    lo=np.array([-math.inf if r['lower'] is None else r['lower'] for r in data['rows']],dtype=float)
    up=np.array([math.inf if r['upper'] is None else r['upper'] for r in data['rows']],dtype=float)
    ok(h.addRows(len(data['rows']),lo,up,len(cols),np.array(starts,dtype=np.int32),np.array(cols,dtype=np.int32),np.array(values,dtype=float)))
    return h

def snapshot(h):
    p=h.getLp();m=p.a_matrix_;rows=[[] for _ in range(p.num_row_)]
    if m.format_==highspy.MatrixFormat.kColwise:
        for c in range(p.num_col_):
            for j in range(m.start_[c],m.start_[c+1]):rows[m.index_[j]].append([c,float(m.value_[j])])
    elif m.format_==highspy.MatrixFormat.kRowwise:
        for r in range(p.num_row_):
            for j in range(m.start_[r],m.start_[r+1]):rows[r].append([int(m.index_[j]),float(m.value_[j])])
    else:raise ValueError('Unsupported sparse matrix layout')
    return {'variables':p.num_col_,'vertex_variables':sum(int(x)==1 for x in p.integrality_),
            'column_lower':list(p.col_lower_),'column_upper':list(p.col_upper_),'integrality':[int(x) for x in p.integrality_],
            'cost':list(p.col_cost_),'objective_offset':p.offset_,'minimize':p.sense_==highspy.ObjSense.kMinimize,
            'rows':[{'lower':None if math.isinf(p.row_lower_[i]) else p.row_lower_[i],'upper':None if math.isinf(p.row_upper_[i]) else p.row_upper_[i],'terms':sorted(terms)} for i,terms in enumerate(rows)]}
