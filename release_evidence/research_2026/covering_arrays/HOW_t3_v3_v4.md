# Three strength-3 arrays: CA(55; 3, 18, 3), CA(112; 3, 17, 4), CA(260; 3, 128, 4)

Construction: Starter rows developed under the additive group of the symbols, then (for the first two arrays) changed without keeping that symmetry.

CA(55; 3, 18, 3). (1) Simulated annealing on a 19 x 17 array over Z_3 whose development by the translations of Z_3 is a CA(57; 3, 17, 3): for every three columns the 19 rows must show all 9 difference patterns. (2) Row deletion with simulated annealing repair on the full array, without symmetry: 57 to 56 to 55 rows. 48 of the 57 developed rows remain in the final array and 7 rows are new. (3) One more column on the 55 fixed rows: for every two columns and every pair of values, the rows that show that pair must take all 3 symbols in the new column (solved exactly with CP-SAT). The same test for a 19th column on this array is infeasible.

CA(112; 3, 17, 4). The first 16 columns are 28 F_2-linear maps F_2^4 -> F_2^2 evaluated at all 16 points and developed by the 4 translations of the symbols, the construction of ca-tools pull request 300 with a different set of 28 maps, found as a set cover by integer programming (HiGHS, randomly perturbed costs). Column 17 was found with a SAT solver. With column 17 also developed by the translations the problem is infeasible for this set of maps; without that condition it has a solution, so the extended array is not closed under the translations. Column 18 is infeasible on this array.

CA(260; 3, 128, 4). The same construction as CA(264; 3, 128, 4) in ca-tools pull request 300, with 65 maps F_2^7 -> F_2^2 instead of 66. The maps were found by the same row-weighting local search for set cover, run from many short random starts. No optimality is claimed.

Built from: N/A. All three were built from scratch; no table array was used as a start.

Program: The program below writes the three files exactly. The annealing in steps (1) and (2) had wall-clock cooling schedules, so a rerun gives another array; the program therefore contains the 19 starter rows, the developed rows that were dropped, the rows that replaced them, and the added column. For the maps, column j is the point whose coordinates are the binary digits of j, least significant first, and an index a = f0 + 2^m f1 holds the coefficients of the two coordinates of the map.

```python
import itertools
def maps(m, S):
    par = lambda x: bin(x).count("1") % 2
    for a in S:
        f0, f1 = a % 2**m, a >> m
        for c0, c1 in itertools.product(range(2), repeat=2):
            yield [(par(f0 & j) ^ c0) + 2 * (par(f1 & j) ^ c1) for j in range(2**m)]
def starters(H, drop, new, col):
    rows = [[(int(x) + b) % 3 for x in h] for h in H for b in range(3)]
    rows = [r for i, r in enumerate(rows) if i not in drop] + [list(map(int, r)) for r in new]
    return [r + [int(c)] for r, c in zip(rows, col)]

H = """
00000111222000221
00022022110102022
00101101100122111
00112020221021212
00202121011211001
00222211020201100
01011000012202201
01012201101020000
01101012122221020
01120220010020121
01220110210111112
01221021202210112
02010001200211122
02011122021100110
02100210001202012
02102221212112200
02210210100112220
02220122102220202
02221202221012021
""".split()
drop = [12, 30, 31, 32, 34, 35, 48, 49, 50]
new = """
00210210120112200
01202110011111011
10021121211221001
12002221020222220
20110002101000001
22102102012001122
22110202120002220
""".split()
col18 = "2102101021022110210221002102120210212100211021020201011"

S17 = [7, 8, 19, 41, 44, 50, 68, 72, 81, 90, 101, 107, 121, 124, 133, 139, 159, 160, 173, 190, 192,
    198, 212, 221, 225, 234, 246, 247]
col17 = "0000222200003333222211112222111122221111333311111111000000002222111100003333222222223333333300003333000011113333"

S260 = [0, 214, 607, 695, 836, 1019, 1462, 2565, 2800, 2849, 3693, 3804, 3960, 4014, 4143, 4295,
    4404, 5092, 5740, 5853, 5937, 6119, 6217, 6303, 6739, 7077, 7186, 7347, 7520, 7590, 7696, 8537,
    8584, 8726, 8983, 9233, 9263, 9465, 9571, 9619, 10269, 10565, 10986, 11095, 11137, 11399, 11541,
    12159, 12330, 12490, 13086, 13256, 13396, 13631, 13900, 14046, 14202, 14381, 14726, 14859,
    15131, 15330, 15462, 15536, 16367]

def save(name, rows):
    open(name, "w").write("".join(" ".join(map(str, r)) + "\n" for r in rows))
save("CA_55_3_18_3.txt", starters(H, drop, new, col18))
save("CA_112_3_17_4.txt", [r + [int(c)] for r, c in zip(maps(4, S17), col17)])
save("CA_260_3_128_4.txt", maps(7, S260))
```

AI tools used: yes

The first two arrays were found by an autonomous research agent (A.M.Y, running a DeepSeek model) directed by the submitter. The third was found with Claude (Anthropic), which also checked all three. The submitter takes responsibility for the submission.

