"""Verified SOTA constructions and host-side verifiers for Shannon capacity of C_7.

Sources:
- Sven C. Polak & Alexander Schrijver, "New lower bound on the Shannon capacity of C_7
  from circular graphs", arXiv:1808.07438 / Information Processing Letters 143 (2019), 37-40.
- Yu Gao, "A Recursive Construction Improving the Lower Bound on the Shannon Capacity of C_7",
  arXiv:2607.27869 (July 2026).
"""
from __future__ import annotations

import hashlib
import itertools
import json
from typing import Any
import mpmath

_POLAK_SCHRIJVER_367_RAW = (
    "02020, 02112, 02204, 02306, 02461, 02553, 03645, 03040, 03032, 03124, 03226, 03311, 03403, "
    "14144, 14231, 14323, 14415, 14510, 15602, 15064, 15166, 15251, 15343, 15430, 15522, 16614, "
    "16016, 16101, 16263, 16355, 16450, 16542, 10636, 10021, 10113, 10205, 10300, 10462, 10554, "
    "11656, 11041, 11033, 11125, 11220, 11312, 11404, 11506, 12661, 12053, 12145, 12240, 12232, "
    "12324, 12426, 12511, 13603, 13065, 13160, 13252, 13344, 13446, 13431, 24010, 24102, 24264, "
    "24366, 24451, 24543, 25630, 25022, 25114, 25216, 25301, 25463, 25555, 26650, 26042, 26034, "
    "26136, 26221, 26313, 26405, 26500, 20662, 20054, 20156, 20241, 20233, 20325, 20420, 20512, "
    "21604, 21006, 21161, 21253, 21345, 21440, 21432, 22626, 22011, 22103, 22265, 22360, 22452, "
    "22544, 23631, 23023, 23115, 23210, 23302, 23464, 23566, 34130, 34222, 34314, 34416, 34501, "
    "35663, 35055, 35150, 35242, 35234, 35336, 35421, 35513, 36605, 36000, 36162, 36254, 36356, "
    "36441, 36433, 30620, 30012, 30104, 30206, 30361, 30453, 30545, 31632, 31024, 31126, 31211, "
    "31303, 31465, 31560, 32652, 32044, 32131, 32223, 32315, 32410, 32502, 33664, 33066, 33151, "
    "33243, 33235, 33330, 33422, 44616, 44001, 44163, 44255, 44350, 44442, 44434, 44536, 45621, "
    "45013, 45105, 45200, 45362, 45454, 45556, 46633, 46025, 46120, 46212, 46304, 46406, 46561, "
    "40653, 40045, 40132, 40224, 40326, 40411, 40503, 41665, 41060, 41152, 41244, 41331, 41423, "
    "41515, 42610, 42002, 42164, 42266, 42351, 42443, 42435, 43622, 43014, 43116, 43201, 43363, "
    "43455, 43550, 54634, 54036, 54121, 54213, 54305, 54400, 54562, 55654, 55056, 55141, 55133, "
    "55225, 55320, 55412, 55504, 56606, 56061, 56153, 56245, 56332, 56424, 56526, 50611, 50003, "
    "50165, 50260, 50352, 50444, 51623, 51015, 51110, 51202, 51364, 51551, 52643, 52635, 52030, "
    "52122, 52214, 53655, 53134, 64332, 64424, 64526, 65611, 65003, 65260, 65352, 65444, 65546, "
    "66623, 66110, 66202, 66364, 66466, 66551, 60643, 60645, 60030, 60122, 60214, 60316, 60401, "
    "60563, 61050, 61142, 61134, 61236, 61321, 61413, 62600, 62062, 62154, 62256, 62341, 62333, "
    "62520, 63612, 63004, 63106, 63261, 63353, 63445, 63540, 64532, 04026, 04111, 04203, 04460, "
    "04552, 05644, 05031, 05123, 05310, 05402, 05564, 06666, 06051, 06143, 06230, 06322, 06414, "
    "06516, 00601, 00063, 00155, 00250, 00342, 00334, 00436, 01613, 01100, 01262, 01354, 01456, "
    "01541, 02625, 00521, 01005, 02533, 03565, 04052, 04365, 04624, 04660, 05046, 05225, 10534, "
    "14246, 15435, 22524, 24615, 24651, 32046, 34035, 34043, 36525, 40040, 41246, 42530, 43514, "
    "45641, 50531, 51456, 52400, 52563, 53050, 53142, 53320, 53412, 56340, 61505, 62425, 64154, "
    "64340, 65105, 66025"
)


def tuple_to_flat(coord: tuple[int, ...] | list[int]) -> int:
    val = 0
    for d in coord:
        val = val * 7 + int(d)
    return val


def flat_to_tuple(x: int, dim: int) -> tuple[int, ...]:
    digits = [0] * dim
    v = int(x)
    for idx in range(dim - 1, -1, -1):
        digits[idx] = v % 7
        v //= 7
    return tuple(digits)


def _normalize_vertices(vertices: Any, dim: int) -> list[tuple[int, ...]] | None:
    if not isinstance(vertices, (list, tuple)):
        return None
    out: list[tuple[int, ...]] = []
    limit = 7 ** dim
    for item in vertices:
        if isinstance(item, int) and not isinstance(item, bool):
            if item < 0 or item >= limit:
                return None
            out.append(flat_to_tuple(item, dim))
        elif isinstance(item, (list, tuple)) and len(item) == dim:
            tup = tuple(int(c) for c in item)
            if any(c < 0 or c >= 7 for c in tup):
                return None
            out.append(tup)
        else:
            return None
    return out


def c7_close(u: tuple[int, ...], v: tuple[int, ...]) -> bool:
    """Return True iff u and v are equal or adjacent in C_7^d (strong product)."""
    return all(a == b or (a + 1) % 7 == b or (b + 1) % 7 == a for a, b in zip(u, v))


POLAK_SCHRIJVER_367: tuple[tuple[int, ...], ...] = tuple(
    tuple(int(ch) for ch in tok.strip())
    for tok in _POLAK_SCHRIJVER_367_RAW.split(",")
    if tok.strip()
)
POLAK_SCHRIJVER_367_FLAT: tuple[int, ...] = tuple(tuple_to_flat(w) for w in POLAK_SCHRIJVER_367)

YU_GAO_PAIRS: tuple[tuple[tuple[int, ...], tuple[int, ...]], ...] = (
    ((1, 3, 4, 4, 6), (2, 3, 5, 4, 6)),
    ((3, 4, 0, 3, 5), (2, 4, 6, 3, 5)),
    ((5, 3, 1, 3, 4), (5, 3, 2, 3, 5)),
    ((4, 4, 6, 1, 6), (5, 4, 6, 0, 6)),
    ((6, 0, 6, 4, 5), (6, 1, 6, 5, 5)),
    ((0, 3, 5, 6, 5), (6, 3, 5, 0, 5)),
    ((6, 4, 3, 4, 0), (6, 4, 2, 4, 6)),
    ((6, 4, 5, 3, 2), (6, 5, 5, 3, 1)),
)
YU_GAO_J0: tuple[int, ...] = (0, 5, 6)
YU_GAO_PH: tuple[tuple[int, ...], ...] = tuple(
    YU_GAO_PAIRS[j][0] if j in YU_GAO_J0 else YU_GAO_PAIRS[j][1] for j in range(len(YU_GAO_PAIRS))
)
YU_GAO_PV: tuple[tuple[int, ...], ...] = tuple(
    YU_GAO_PAIRS[j][1] if j in YU_GAO_J0 else YU_GAO_PAIRS[j][0] for j in range(len(YU_GAO_PAIRS))
)
_X0 = tuple(((2 - w[1]) % 7, w[3], w[0], (2 - w[2]) % 7, w[4]) for w in POLAK_SCHRIJVER_367)
YU_GAO_X: tuple[tuple[int, ...], ...] = tuple(w for w in _X0 if w != (2, 4, 6, 3, 5)) + ((1, 5, 6, 3, 5),)

YU_GAO_M40: int = 4085567963379990282748597333793399773399910167372462112610203714626938509773125898252337545387866277249
YU_GAO_SOTA_RATE: float = 3.2587891539086910161967650155206769

AMY_O322_X: tuple[tuple[int, ...], ...] = tuple(
    w for w in YU_GAO_X if w != (5, 3, 6, 4, 2)
) + ((4, 3, 6, 4, 1),)
AMY_O322_M40: int = 4089635995108338053456272492117641008738901835089431264388780413340766441486608118807897325023935704961
AMY_O322_RATE: float = 3.2588053698854655725829750306238068

AMY_I10_FLAT: tuple[int, ...] = tuple(
    sorted((set(POLAK_SCHRIJVER_367_FLAT) - {14733, 16046}) | {15083, 16388})
)
AMY_I10_367: tuple[tuple[int, ...], ...] = tuple(flat_to_tuple(x, 5) for x in AMY_I10_FLAT)
AMY_I10_PAIRS: tuple[tuple[tuple[int, ...], tuple[int, ...]], ...] = (
    ((0, 3, 5, 6, 5), (6, 3, 5, 0, 5)),
    ((1, 3, 4, 4, 6), (2, 3, 5, 4, 6)),
    ((3, 4, 0, 3, 5), (2, 4, 6, 3, 5)),
    ((4, 4, 6, 1, 6), (5, 4, 6, 0, 6)),
    ((5, 2, 6, 4, 3), (5, 3, 6, 4, 2)),
    ((5, 3, 1, 3, 4), (5, 3, 2, 3, 5)),
    ((5, 6, 5, 2, 6), (5, 0, 5, 3, 6)),
    ((6, 1, 6, 5, 5), (6, 0, 6, 4, 5)),
    ((6, 4, 3, 4, 0), (6, 4, 2, 4, 6)),
    ((6, 5, 5, 3, 1), (6, 4, 5, 3, 2)),
)

SHANNON_C7_SOTA_BASELINES: dict[str, dict[str, Any]] = {
    "C_7^3": {"exact": 33, "lower": 33, "upper": 33, "source": "Baumert et al. 1971"},
    "C_7^4": {"lower": 108, "upper": 115, "source": "Vesel-Zerovnik 2002 / Baumert"},
    "C_7^5": {"lower": 367, "upper": 401, "source": "Polak-Schrijver 2018 (arXiv:1808.07438)"},
    "capacity_rate": {
        "lower": YU_GAO_SOTA_RATE,
        "upper": 3.317667181,
        "source": "Yu Gao July 2026 (arXiv:2607.27869, M_40 in C_7^200)",
    },
}

SHANNON_C7_PASS05_BASELINES: dict[str, dict[str, Any]] = {
    **SHANNON_C7_SOTA_BASELINES,
    "C_7^10": {
        "lower": 134753,
        "upper": 160801,
        "source": "Yu Gao / A.M.Y explicit I_12 in C_7^10",
    },
    "capacity_rate": {
        "lower": AMY_O322_RATE,
        "upper": 3.317667181,
        "source": "A.M.Y pass-04 Lean 4 verified o=322 (M_40 in C_7^200)",
    },
}


def build_yu_gao_i12(
    I: Any,
    pairs: Any,
    PH: Any,
    PV: Any,
    X: Any,
    *,
    dim: int = 5,
) -> list[tuple[int, ...]]:
    """Construct explicit 2*dim witness I_12 = A×A ∪ B ∪ C via transversal choice."""
    I_coords = _normalize_vertices(I, dim)
    PH_coords = _normalize_vertices(PH, dim)
    PV_coords = _normalize_vertices(PV, dim)
    X_coords = _normalize_vertices(X, dim)
    if None in (I_coords, PH_coords, PV_coords, X_coords) or not isinstance(pairs, (list, tuple)):
        raise ValueError("invalid vertex or pairs format")
    pairs_norm: list[tuple[tuple[int, ...], tuple[int, ...]]] = []
    for pair in pairs:
        norm = _normalize_vertices(pair, dim)
        if not norm or len(norm) != 2:
            raise ValueError("invalid pair entry")
        pairs_norm.append((norm[0], norm[1]))

    R = {r for r, _ in pairs_norm}
    A = [v for v in I_coords if v not in R]
    H = [any(c7_close(x, p) for p in PH_coords) for x in X_coords]
    V = [any(c7_close(x, p) for p in PV_coords) for x in X_coords]
    if any(hv and vv for hv, vv in zip(H, V)):
        raise ValueError("X hits both N(PH) and N(PV)")

    ts = (PH_coords, PV_coords)
    verts = [a + b for a in A for b in A]
    for i, x in enumerate(X_coords):
        t_block = ts[1] if V[i] else ts[0]
        u_block = ts[1] if H[i] else ts[0]
        verts.extend(e + x for e in t_block)
        verts.extend(x + e for e in u_block)
    return verts


def verify_c7_independent_set(vertices: Any, dim: int) -> dict[str, Any]:
    """Verify distinctness, Z_7^dim range, and zero strong-product conflicts."""
    if dim < 1 or dim > 12:
        return {"valid": False, "error": f"unsupported dim {dim}", "size": 0, "dim": dim, "conflicts": -1}
    coords = _normalize_vertices(vertices, dim)
    if coords is None:
        return {"valid": False, "error": "invalid vertex format or range", "size": 0, "dim": dim, "conflicts": -1}
    if len(set(coords)) != len(coords):
        return {"valid": False, "error": "duplicate vertices", "size": len(coords), "dim": dim, "conflicts": -1}

    conflicts = 0
    if len(coords) > 2000 and dim >= 6:
        prefix_map: dict[tuple[int, ...], list[tuple[int, ...]]] = {}
        for c in coords:
            prefix_map.setdefault(c[:5], []).append(c[5:])
        offs = (-1, 0, 1)
        for p, sufs in prefix_map.items():
            if len(sufs) > 1:
                for s1, s2 in itertools.combinations(sufs, 2):
                    if c7_close(s1, s2):
                        conflicts += 1
                        break
                if conflicts:
                    break
            d0, d1, d2, d3, d4 = p
            for a0 in offs:
                n0 = (d0 + a0) % 7
                for a1 in offs:
                    n1 = (d1 + a1) % 7
                    for a2 in offs:
                        n2 = (d2 + a2) % 7
                        for a3 in offs:
                            n3 = (d3 + a3) % 7
                            for a4 in offs:
                                p2 = (n0, n1, n2, n3, (d4 + a4) % 7)
                                if p2 > p and p2 in prefix_map:
                                    sufs2 = prefix_map[p2]
                                    for s1 in sufs:
                                        for s2 in sufs2:
                                            if c7_close(s1, s2):
                                                conflicts += 1
                                                break
                                        if conflicts:
                                            break
                                if conflicts:
                                    break
                            if conflicts:
                                break
                        if conflicts:
                            break
                    if conflicts:
                        break
                if conflicts:
                    break
            if conflicts:
                break
    else:
        for u, v in itertools.combinations(coords, 2):
            if c7_close(u, v):
                conflicts += 1
                break

    flats = sorted(tuple_to_flat(c) for c in coords)
    sha = hashlib.sha256(json.dumps(flats, separators=(",", ":")).encode("utf-8")).hexdigest()
    rate = float(len(coords) ** (1.0 / dim)) if coords else 0.0
    return {
        "valid": conflicts == 0 and len(coords) > 0,
        "size": len(coords),
        "dim": dim,
        "conflicts": conflicts,
        "sha256": sha,
        "rate": rate,
    }


def eval_yu_gao_dp(a: int, t: int, s: int, o: int, dim: int = 5, max_k: int = 60) -> dict[str, Any]:
    """Compute exact integer DP M_k and maximum Shannon rate for a Yu Gao gadget (a, t, s, o)."""
    if min(a, t, s, o) < 0 or o > s or t > a:
        raise ValueError("invalid gadget parameters")
    s_seq = {k: s ** k for k in range(1, max_k + 1)}
    o_seq = {1: o}
    t_seq = {1: t}
    # Generalized recurrence from Lemma 2.3:
    # t_{i+j} = t_i*o_j + o_i*t_j
    # o_{i+j} = o_i*o_j + (s_i - o_i)*(s_j - o_j)
    for k in range(2, max_k + 1):
        i = k // 2
        j = k - i
        o_seq[k] = o_seq[i] * o_seq[j] + (s_seq[i] - o_seq[i]) * (s_seq[j] - o_seq[j])
        t_seq[k] = t_seq[i] * o_seq[j] + o_seq[i] * t_seq[j]

    m_seq = {1: a}
    for k in range(2, max_k + 1):
        m_seq[k] = max(
            (m_seq[i] - t_seq[i]) * (m_seq[k - i] - t_seq[k - i])
            + t_seq[i] * s_seq[k - i]
            + s_seq[i] * t_seq[k - i]
            for i in range(1, k // 2 + 1)
        )

    old_dps = mpmath.mp.dps
    try:
        mpmath.mp.dps = 50
        best_k = 1
        best_rate_mp = mpmath.mpf(m_seq[1]) ** (mpmath.mpf(1) / dim)
        for k in range(2, max_k + 1):
            cand = mpmath.mpf(m_seq[k]) ** (mpmath.mpf(1) / (dim * k))
            if cand > best_rate_mp:
                best_rate_mp = cand
                best_k = k
        ref_rate_mp = mpmath.mpf(YU_GAO_M40) ** (mpmath.mpf(1) / 200)
        return {
            "best_k": best_k,
            "best_M": str(m_seq[best_k]),
            "best_rate_str": mpmath.nstr(best_rate_mp, 35),
            "best_rate": float(best_rate_mp),
            "beats_yu_gao_2026": bool(best_rate_mp > ref_rate_mp + mpmath.mpf("1e-30")),
            "m2": str(m_seq.get(2, "")),
        }
    finally:
        mpmath.mp.dps = old_dps


def verify_yu_gao_gadget(
    I: Any,
    pairs: Any,
    PH: Any,
    PV: Any,
    X: Any,
    *,
    dim: int = 5,
    max_k: int = 60,
) -> dict[str, Any]:
    """Independently verify all 5 conditions of Yu Gao Definition 2.2 on C_7^dim."""
    I_coords = _normalize_vertices(I, dim)
    PH_coords = _normalize_vertices(PH, dim)
    PV_coords = _normalize_vertices(PV, dim)
    X_coords = _normalize_vertices(X, dim)
    if None in (I_coords, PH_coords, PV_coords, X_coords) or not isinstance(pairs, (list, tuple)):
        return {"valid": False, "error": "invalid vertex or pairs format"}

    vI = verify_c7_independent_set(I_coords, dim)
    vPH = verify_c7_independent_set(PH_coords, dim)
    vPV = verify_c7_independent_set(PV_coords, dim)
    vX = verify_c7_independent_set(X_coords, dim)
    if not (vI["valid"] and vPH["valid"] and vPV["valid"] and vX["valid"]):
        return {"valid": False, "error": "one of I, PH, PV, X is not independent"}

    I_set = set(I_coords)
    PH_set = set(PH_coords)
    PV_set = set(PV_coords)
    endpoints: set[tuple[int, ...]] = set()
    centers: set[tuple[int, ...]] = set()

    for idx, pair in enumerate(pairs):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return {"valid": False, "error": f"bad pair at {idx}"}
        pair_norm = _normalize_vertices(pair, dim)
        if not pair_norm:
            return {"valid": False, "error": f"bad pair coords at {idx}"}
        r, q = pair_norm
        if r not in I_set or q in I_set:
            return {"valid": False, "error": f"pair {idx} fails r in I, q not in I"}
        if r in endpoints or q in endpoints or r == q:
            return {"valid": False, "error": f"pair {idx} endpoints not disjoint"}
        endpoints.update((r, q))
        centers.add(r)

        nbrs = [w for w in I_coords if c7_close(q, w)]
        if nbrs != [r]:
            return {"valid": False, "error": f"q_{idx} not private to r_{idx}: hits={len(nbrs)}"}

        in_h = (r in PH_set, q in PH_set)
        in_v = (r in PV_set, q in PV_set)
        if sorted(in_h) != [False, True] or sorted(in_v) != [False, True] or in_h == in_v:
            return {"valid": False, "error": f"pair {idx} fails complementary transversals PH/PV"}

    t = len(pairs)
    if len(PH_coords) != t or len(PV_coords) != t:
        return {"valid": False, "error": "PH/PV size mismatch with number of pairs"}

    X_set = set(X_coords)
    if X_set & endpoints:
        return {"valid": False, "error": "X intersects private pair endpoints"}

    in_H = [x for x in X_coords if any(c7_close(x, p) for p in PH_coords)]
    in_V = [x for x in X_coords if any(c7_close(x, p) for p in PV_coords)]
    both = set(in_H) & set(in_V)
    if both:
        return {"valid": False, "error": f"X intersects N(PH) and N(PV) at {len(both)} vertices"}

    o = len(X_coords) - len(in_H) - len(in_V)
    dp = eval_yu_gao_dp(len(I_coords), t, len(X_coords), o, dim=dim, max_k=max_k)
    canon = {
        "dim": dim,
        "I_sha256": vI["sha256"],
        "X_sha256": vX["sha256"],
        "params": [len(I_coords), t, len(X_coords), o, len(in_H), len(in_V)],
    }
    sha = hashlib.sha256(json.dumps(canon, sort_keys=True).encode("utf-8")).hexdigest()
    return {
        "valid": True,
        "params": {"a": len(I_coords), "t": t, "s": len(X_coords), "o": o, "h": len(in_H), "v": len(in_V)},
        "sha256": sha,
        **dp,
    }
