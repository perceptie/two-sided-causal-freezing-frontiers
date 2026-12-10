"""Independent exact dual LP from the companion independent_proof_audit.py.
The Bland simplex implementation and LP formulation are reproduced for portable verification.
"""
from fractions import Fraction as Q

def simplex(matrix, rhs, objective):
    """Exact primal simplex for max c*x, Ax<=b, x>=0, b>=0 (Bland pivots)."""
    m, n = len(rhs), len(objective)
    base = list(range(n, n + m))
    tab = [[Q(v) for v in row + [int(i == k) for k in range(m)] + [rhs[i]]]
           for i, row in enumerate(matrix)]
    tab.append([Q(-v) for v in objective] + [Q(0)] * (m + 1))
    while True:
        enter = next((j for j, c in enumerate(tab[-1][:-1]) if c < 0), None)
        if enter is None:
            return tab[-1][-1]
        choices = [(row[-1] / row[enter], base[i], i)
                   for i, row in enumerate(tab[:-1]) if row[enter] > 0]
        if not choices:
            raise ArithmeticError("unbounded LP")
        _, _, leave = min(choices)
        pivot = tab[leave][enter]
        tab[leave] = [v / pivot for v in tab[leave]]
        for i in range(m + 1):
            if i != leave and tab[i][enter]:
                scale = tab[i][enter]
                tab[i] = [a - scale * b for a, b in zip(tab[i], tab[leave])]
        base[leave] = enter


def lp_threshold(L, equivalent, w):
    """Dual of the original orthant LP. No corner or breakpoint information."""
    n = len(w)
    A, b = [], []
    for r in range(n):
        unit = [int(r == j) for j in range(n)]
        A.extend([unit + [1], [-x for x in unit] + [1]])
        b.extend([w[r], -w[r]])
    for H in equivalent:
        A.append([int(r in H) - int(r in L) for r in range(n)] + [0])
        b.append(0)
    return simplex([list(row) for row in zip(*A)], [0] * n + [1], b)
