"""Exact extension oracle for a fixed verified base, with bounded int64 math."""
from itertools import combinations, permutations
import numpy as np
from experiments.no5_exact_audit_20260912.verify import verify


def row(point):
    x,y,z=point
    return (x,y,z,x*x+y*y+z*z,1)


def point_checked(point,n):
    if not isinstance(point,(tuple,list)) or len(point)!=3:
        raise ValueError('three coordinates required')
    if any(type(x)is not int or not 0<=x<n for x in point):
        raise ValueError('integer coordinates in grid required, no coercion')
    return tuple(point)


class ExtensionOracle:
    """A query tests adding ONE point; accepted queries are not mutually certified."""
    def __init__(self, points, grid_n):
        if type(grid_n)is not int or not 1<=grid_n<=13:
            raise ValueError('bounded oracle supports grid_n in 1..13')
        # Every matrix entry <= M. Each 4x4 cofactor has 24 terms of
        # magnitude <= M^4. A 5-term dot product is <= 120*M^5.
        # This also bounds every intermediate partial sum/product.
        m=max(1,3*(grid_n-1)**2)
        self.arithmetic_bound=120*m**5
        if self.arithmetic_bound>np.iinfo(np.int64).max:
            raise ValueError('int64 bound exceeded')
        self.base_check=verify(points,grid_n)
        if not self.base_check['valid']:
            raise ValueError('base has a forbidden quintet')
        self.grid_n=grid_n
        self.points=tuple(point_checked(p,grid_n)for p in points)
        self.members=frozenset(self.points)
        quads=list(combinations(range(len(self.points)),4))
        self.coefficients=np.zeros((len(quads),5),dtype=np.int64)
        if quads:
            matrices=np.asarray([row(p)for p in self.points],dtype=np.int64)[np.asarray(quads)]
            for c in range(5):
                cols=[j for j in range(5)if j!=c]
                for perm in permutations(range(4)):
                    inv=sum(perm[i]>perm[j]for i in range(4)for j in range(i+1,4))
                    term=np.ones(len(quads),dtype=np.int64)
                    for i in range(4):term*=matrices[:,i,cols[perm[i]]]
                    self.coefficients[:,c]+=(-1 if (inv+c)%2 else 1)*term
        self.coefficients.flags.writeable=False

    def can_add(self,point):
        p=point_checked(point,self.grid_n)
        if p in self.members:return False
        values=self.coefficients@np.asarray(row(p),dtype=np.int64)
        return bool(np.all(values!=0))
