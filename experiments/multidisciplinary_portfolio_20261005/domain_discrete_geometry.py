"""Exact d=1 triangular-lattice graph; every such graph is three-colourable.

(a,b) represents (a+b/2,sqrt(3)*b/2). No general LP optimum is claimed.
"""
from fractions import Fraction
from functools import lru_cache
try:
    from .strict_inputs import parse_json
except ImportError:
    from strict_inputs import parse_json

def _independence(adj, budget=100000):
    visits = 0
    @lru_cache(None)
    def solve(mask):
        nonlocal visits
        visits += 1
        if visits > budget:
            raise RuntimeError('independence search budget exhausted')
        if not mask:
            return 0
        vertices = [i for i in range(len(adj)) if mask >> i & 1]
        v = max(vertices, key=lambda i: (adj[i] & mask).bit_count())
        if not adj[v] & mask:
            return mask
        a = solve(mask & ~(1 << v))
        b = (1 << v) | solve(mask & ~(adj[v] | (1 << v)))
        return b if b.bit_count() >= a.bit_count() else a
    try:
        mask = solve((1 << len(adj))-1)
        return [i for i in range(len(adj)) if mask >> i & 1]
    except RuntimeError:
        return None

def verify_unit_distance_graph(points, d=1):
    if type(d) is not int or d != 1:
        return {'valid': False, 'reason': 'only d=1 is supported'}
    if not isinstance(points, list) or not 1 <= len(points) <= 64:
        return {'valid': False, 'reason': 'expected 1..64 coordinate pairs'}
    if any(not isinstance(p, (list, tuple)) or len(p) != 2 or
           any(type(x) is not int or abs(x) > 1000000 for x in p) for p in points):
        return {'valid': False, 'reason': 'bounded integer coordinates required; bool rejected'}
    pts = list(dict.fromkeys(tuple(p) for p in points)); n = len(pts)
    edges, adj = [], [0]*n
    for i, (a,b) in enumerate(pts):
        for j in range(i):
            u,v = a-pts[j][0], b-pts[j][1]
            if u*u+u*v+v*v == 1:
                edges.append([j,i]); adj[i] |= 1 << j; adj[j] |= 1 << i
    colors = [(a+2*b)%3 for a,b in pts]
    classes = [[i for i,c in enumerate(colors) if c == k] for k in range(3)]
    upper = sum(bool(c) for c in classes)
    two = [-1]*n; bipartite = True
    for start in range(n):
        if two[start] >= 0: continue
        two[start] = 0; queue = [start]
        for v in queue:
            for u in range(n):
                if not adj[v] >> u & 1: continue
                if two[u] < 0: two[u] = 1-two[v]; queue.append(u)
                elif two[u] == two[v]: bipartite = False
    if bipartite: colors = two; upper = 2 if edges else 1
    clique = edges[0] if edges else [0]
    for i,j in edges:
        common = adj[i] & adj[j]
        if common:
            clique = [i,j,(common & -common).bit_length()-1]; break
    independent = _independence(adj); exact = independent is not None
    if independent is None: independent = max(classes, key=len)
    alpha_upper = len(independent) if exact else n
    lower = max(Fraction(len(clique)), Fraction(n,alpha_upper))
    return {'valid': True, 'schema':'amy.triangular_unit_distance.v2',
            'scope':'finite d=1 triangular lattice graph', 'points':[list(p) for p in pts],
            'd':1, 'n_vertices':n, 'n_edges':len(edges), 'edges':edges,
            'edge_density':2*len(edges)/(n*(n-1)) if n>1 else 0,
            'max_degree':max(map(int.bit_count,adj)),
            'independent_set_witness':independent, 'independent_set_lower':len(independent),
            'independent_set_upper':alpha_upper, 'independence_exact':exact,
            'coloring':colors, 'chromatic_upper_bound':upper, 'clique_witness':clique,
            'fractional_chromatic_lower_bound':float(lower),
            'fractional_chromatic_lower_exact':str(lower),
            'fractional_chromatic_upper_bound':upper,
            'fractional_chromatic_exact':str(lower) if lower==upper else None,
            'lp_solver_used':False, 'novelty_verified':False}

def build_discrete_geom_prompt(agent_role,best_edges,best_n):
    comparison = 'No observed incumbent in this run.' if best_edges is None else f'Observed score at 16 vertices: {best_edges}.'
    return ('Triangular lattice edge count at fixed size',
            'Propose exactly 16 distinct integer coordinate pairs [a,b], each coordinate in [-20,20], '
            'maximizing pairs with da^2+da*db+db^2=1. '+comparison+' '
            'Every graph in this family has at most three colours. Do not target a '
            'larger chromatic number or claim a Moser spindle. Return only one JSON array '
            'of 16 arrays of two integers. Coordinate syntax: [0,1], never ["0, 1"]. '
            'No prose, comments, ellipsis or code fences.',0.5)

def parse_discrete_geom_points(text):
    try:
        pts = parse_json(text)
        if isinstance(pts,list) and 1 <= len(pts) <= 64 and all(
            isinstance(p,list) and len(p)==2 and all(type(x) is int for x in p) for p in pts):
            return pts
    except (ValueError,TypeError,RecursionError): pass
    return []
