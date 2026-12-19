"""Independent dense rational verification of retained finite-gap witnesses.

The producer applies two recurrences to a vector. This verifier explicitly
constructs every entry of C=|B^-1|, multiplies the two matrices by the witness,
and checks the Perron enclosures with rational arithmetic. It imports no AMY
spectral code. It verifies a finite rational Hamiltonian, not physical inputs.
"""
import copy
import json
from fractions import Fraction
from pathlib import Path

HERE=Path(__file__).resolve().parent


def decode(obj):
    return Fraction(int(obj["numerator_hex"],16),int(obj["denominator_hex"],16))


def verify(record):
    try:
        t=[decode(v) for v in record["hoppings"]]
        x=[decode(v) for v in record["witness"]]
        lo=decode(record["gap_squared_lower"]); hi=decode(record["gap_squared_upper"])
        m=len(x)
        if len(t)!=2*m-1 or m<2 or min(t+x)<=0 or not 0<lo<=hi:
            return False
        a=t[::2]; b=t[1::2]
        C=[[Fraction(0) for _ in range(m)] for _ in range(m)]
        for j in range(m):
            value=1/a[j]
            C[j][j]=value
            for i in range(j+1,m):
                value=value*b[i-1]/a[i]
                C[i][j]=value
        y=[sum(C[i][j]*x[j] for j in range(m)) for i in range(m)]
        z=[sum(C[i][j]*y[i] for i in range(m)) for j in range(m)]
        ratios=[z[i]/x[i] for i in range(m)]
        return lo==4/max(ratios) and hi==4/min(ratios)
    except (KeyError,ValueError,ZeroDivisionError,TypeError):
        return False


def main():
    records=json.loads((HERE/"certificates.json").read_text())
    valid=0; negative=0
    for row in records:
        assert verify(row), "certificate rejected"
        valid+=1
        bad=copy.deepcopy(row); bad["gap_squared_upper"]["numerator_hex"]="0x0"
        assert not verify(bad), "tampered upper bound accepted"
        negative+=1
        bad=copy.deepcopy(row); bad["hoppings"][0]["numerator_hex"]="-0x1"
        assert not verify(bad), "invalid Hamiltonian accepted"
        negative+=1
    result={"valid_certificates":valid,"tampered_or_invalid_certificates_rejected":negative,
        "method":"explicit_dense_inverse_entries_exact_Fraction; no AMY spectral imports",
        "scope":"conditional on classical Collatz-Wielandt theorem; not machine-formalized proof"}
    (HERE/"verification.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
