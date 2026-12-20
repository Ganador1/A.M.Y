Construction: Starter rows developed under the additive group of the symbols, with the starters restricted to linear maps over the prime field. Let v = p^s and k = p^m. Symbols are vectors of F_p^s and columns are all points x of F_p^m. For a set S of F_p-linear maps L: F_p^m -> F_p^s the array has the v|S| rows (L(x) + c), one for each L in S and each c in F_p^s.

Why it covers. For t = 2 and columns x != y, the pair (L(x)+c, L(y)+c) runs over all pairs if L(y-x) takes every value in F_p^s as L runs over S. For t = 3 and p = 2, three distinct columns x, y, z have independent differences y-x and z-x, and all triples occur if (L(y-x), L(z-x)) takes all v^2 values. So S has to restrict onto Hom(U, F_p^s) for every subspace U of dimension t-1. This is a set-cover problem with v^m maps as candidates, far smaller than a search over arrays. S was found with a row-weighting local search for unicost set cover. No optimality is claimed.

Development under a group acting on the symbols is known (Meagher and Stevens 2005; Lobb et al. 2012). What is specific here is that the starters are linear over the prime field F_p and not over GF(v), and that they are selected by set cover. Unions of cosets of linear codes, as in the work of Ozbudak and Potapov (2026), are related: each block of v rows is a coset of the repetition code.

Built from: N/A

Program: The arrays are rebuilt exactly from the lists below. Column j (0 <= j < p^m) is the point whose coordinates are the base-p digits of j, least significant first. A map index a is written in base n = p^m, least significant digit first, as a = f_0 + f_1 n + ... + f_(s-1) n^(s-1). The base-p digits of f_i, least significant first, are the coefficients of the i-th coordinate of L. The symbol for (y_0, ..., y_(s-1)) is y_0 + y_1 p + ... + y_(s-1) p^(s-1). Rows: the maps in the listed order (outer loop), then c = (c_0, ..., c_(s-1)) in lexicographic order with c_0 slowest. In Python 3:

```python
import itertools
def build(p, s, m, S):
    dig = lambda a, b, n: [a // b**i % b for i in range(n)]
    n = p**m
    for a in S:
        f = [dig(x, p, m) for x in dig(a, n, s)]
        base = [[sum(u*w for u, w in zip(g, dig(j, p, m))) % p for g in f] for j in range(n)]
        for c in itertools.product(range(p), repeat=s):
            yield [sum((b[i] + c[i]) % p * p**i for i in range(s)) for b in base]
```

AI tools used: yes

The idea of restricting to linear maps and the first array of this kind, CA(120; 3, 15, 4), came from an autonomous research agent (A.M.Y, running a DeepSeek model) directed by the submitter. The general form and the arrays here were then worked out with Claude (Anthropic). The submitter takes responsibility for the submission.

## Map lists

```text
CA_112_3_16_4.txt: p=2, s=2, m=4, |S|=28
  S = 11 14 17 29 32 40 53 67 73 91 94 98 111 118 135 154 156 160 168 178 191 196 209 221 227 233 250 252
  sha256 79512fa8eb27bca2bd3c856d5be4fd5c243ea92b2c8d82ef09227c7c882e6f23

CA_128_3_32_4.txt: p=2, s=2, m=5, |S|=32
  S = 13 60 91 107 146 185 193 247 262 291 337 366 413 440 453 489 522 560 588 612 647 693 735 756 768 822 840 879 926 930 986 1011
  sha256 08f56e8eb17aa1e24086bdc5f899f39a30a28d9edf822eed7634bce611dad105

CA_204_3_64_4.txt: p=2, s=2, m=6, |S|=51
  S = 20 88 162 353 494 549 604 766 879 973 1060 1160 1343 1398 1435 1547 1604 1705 1747 1848 1905 1946 1999 2066 2163 2201 2309 2425 2427 2467 2540 2560 2654 2730 2812 2869 2922 2925 3029 3103 3151 3286 3340 3521 3593 3755 3808 3898 3906 3992 4016
  sha256 6c94fe63f387116f2ccb2e308993d485c2581546e01b0e694632c8e895b32928

CA_264_3_128_4.txt: p=2, s=2, m=7, |S|=66
  S = 39 106 254 331 465 960 1392 1531 1597 1647 1821 1945 2288 3303 3425 4333 4481 4646 4795 5694 5878 5930 6202 6312 6494 6689 7022 7087 7390 7904 7958 8112 8196 8747 8843 9181 9315 9621 9784 9969 10169 10398 11004 11123 11519 11535 11860 12105 12215 12482 13013 13017 13093 13347 13538 13929 14148 14353 14488 14666 14927 15012 15186 15596 15642 16350
  sha256 21be539e3d6db3760489890a80961efb3f748fd364f484fd467b5471ed3788d0

CA_88_2_16_8.txt: p=2, s=3, m=4, |S|=11
  S = 89 274 759 1380 1677 2250 2355 2748 3232 3702 3915
  sha256 18df529950626c41c6972c97f6d5062e48fb1bca8f7fe466a83a6f85193d3080

CA_104_2_32_8.txt: p=2, s=3, m=5, |S|=13
  S = 2154 4365 6693 9912 13559 14674 15800 16681 18006 21313 25534 31345 32147
  sha256 78f5a099cd34165dcda1454e14bd4ad2f72ccb2e68762090bac03d41007dd4d5

CA_117_2_27_9.txt: p=3, s=2, m=3, |S|=13
  S = 61 134 182 214 227 291 337 405 454 477 514 604 694
  sha256 323f0489a3bc88e689632849d812703b6461eaee35841adbe6b782abe8d9fa28

CA_144_2_81_9.txt: p=3, s=2, m=4, |S|=16
  S = 16 231 758 1275 1701 2381 2583 3035 3345 3414 4008 4213 5394 5530 6060 6229
  sha256 0bff0ba08bf4a23fb532126c02bd89e9ab356e72330ecb01600ce374683f9c1c

CA_180_2_243_9.txt: p=3, s=2, m=5, |S|=20
  S = 36 7204 11312 15520 22931 23255 23673 29510 29884 34898 35852 36953 44965 45506 47032 51372 51802 53061 55696 59028
  sha256 06e4a586a9e48309191f414c45bfcb0151269d80f0cedbf730206e47102651f9

CA_400_2_32_16.txt: p=2, s=4, m=5, |S|=25
  S = 30246 44000 153667 205609 258203 290773 298091 329830 415471 461752 484820 500822 556682 558396 609818 630088 656893 707429 745533 760530 835244 852254 935522 1013162 1023829
  sha256 fdcf83249c22e6026115c8f156a44527d598c12727f2acd39922c1ecbedfad5b

CA_1050_2_125_25.txt: p=5, s=2, m=3, |S|=42
  S = 284 391 678 831 1105 1688 2334 2946 3561 3725 4339 4538 4791 4881 5917 6115 6227 6261 6410 6922 7180 7579 8235 8808 9599 9671 10193 10771 11189 12138 12167 12499 12830 12838 12887 13078 13233 14094 14517 14698 14952 15287
  sha256 8076b548191a170149de0d946c76f02003751e2709fe17b2a469aca15db8ad06
```
