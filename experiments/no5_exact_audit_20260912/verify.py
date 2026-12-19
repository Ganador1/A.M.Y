"""Independent, exhaustive integer checker. Does not import the search producer."""
from itertools import combinations
from math import comb


def determinant(matrix):
    a = [list(row) for row in matrix]
    sign, previous = 1, 1
    for k in range(len(a)-1):
        if not a[k][k]:
            pivot = next((i for i in range(k+1, len(a)) if a[i][k]), None)
            if pivot is None:
                return 0
            a[k], a[pivot] = a[pivot], a[k]
            sign = -sign
        pivot = a[k][k]
        for i in range(k+1, len(a)):
            for j in range(k+1, len(a)):
                numerator = a[i][j]*pivot-a[i][k]*a[k][j]
                if numerator % previous:
                    raise ArithmeticError("non-exact Bareiss division")
                a[i][j] = numerator // previous
            a[i][k] = 0
        previous = pivot
    return sign*a[-1][-1]


def verify(points, grid_n):
    if type(grid_n) is not int or not 1 <= grid_n <= 1000:
        raise ValueError("grid_n must be an integer in 1..1000")
    if not isinstance(points, (list, tuple)) or len(points) > 50:
        raise ValueError("at most 50 points required for bounded exhaustive verification")
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) != 3:
            raise ValueError("each point must have exactly three coordinates")
        if any(type(t) is not int or not 0 <= t < grid_n for t in point):
            raise ValueError("coordinates must be integers in grid, without coercion")
    pts = [tuple(p) for p in points]
    if len(set(pts)) != len(pts):
        raise ValueError("duplicate points")
    rows = [[x, y, z, x*x+y*y+z*z, 1] for x, y, z in pts]
    count = 0
    for indices in combinations(range(len(rows)), 5):
        count += 1
        if determinant([rows[i] for i in indices]) == 0:
            return dict(valid=False, count=len(pts), grid_n=grid_n,
                        checked_quintets=count, bad_indices=list(indices))
    assert count == comb(len(pts), 5)
    return dict(valid=True, count=len(pts), grid_n=grid_n,
                checked_quintets=count, method="exhaustive integer Bareiss",
                novelty_verified=False, optimality_verified=False)
