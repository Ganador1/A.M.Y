#!/usr/bin/env python3
"""Finite exact certificates for universal-in-n polynomial divisibility.

Scope: k=2..192 individually, n arbitrary integer. No theorem for arbitrary k.
Newton's identity f(n)=sum_j Delta^j f(0) binom(n,j), valid for every integer n,
shows that gcd of forward differences equals the universal fixed divisor.
The triangular integer difference transform preserves gcd, so values 0..k suffice.
"""
import hashlib,json,math
from pathlib import Path
OUT=Path(__file__).resolve().parent

def is_prime(n):
    return n>=2 and all(n%d for d in range(2,math.isqrt(n)+1))

def row(k):
    values=[n**k-n for n in range(k+1)]
    current=list(values);coefficients=[]
    while current:
        coefficients.append(current[0]);current=[b-a for a,b in zip(current,current[1:])]
    fixed=math.gcd(*coefficients);candidate=math.prod(p for p in range(2,k+1) if is_prime(p) and (k-1)%(p-1)==0)
    assert fixed==math.gcd(*values)==candidate
    # Independent integer evaluation of Newton expansion off the interpolation grid.
    for n in [-193,-7,-1,k+1,2*k+1]:
        c=1;value=0
        for j,a in enumerate(coefficients):
            if j:c=c*(n-j+1)//j
            value+=a*c
        assert value==n**k-n
    return {'k':k,'degree':k,'universal_fixed_divisor':fixed,'formula_matches':True,'newton_coefficient_count':len(coefficients),'newton_coefficients_sha256':hashlib.sha256(json.dumps(coefficients,separators=(',',':')).encode()).hexdigest()}

def main():
    report={'method':'Newton integer-valued polynomial basis','universal_variable':'n in Z','finite_variable':'k in {2,...,192}','novelty':'classical method; new AMY certificate only','rows':[row(k) for k in range(2,193)],'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'formal_proof_assistant_verified':False}
    (OUT/'fixed_divisor_result.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'rows':len(report['rows']),'all_match':all(r['formula_matches'] for r in report['rows']),'scope':'each k=2..192, every integer n; no arbitrary-k certificate'}))
if __name__=='__main__':main()
