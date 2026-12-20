"""Bounded RHF/STO-3G numerical consistency; no rigorous energy interval.

P is spin-summed: P S P = 2 P and Tr(P S) = number of electrons.
AO integrals are shared with PySCF, not independently regenerated.
"""
import math
import numpy as np
try:
    from .strict_inputs import parse_json
except ImportError:
    from strict_inputs import parse_json

def audit_rhf_state(state):
    checks={}
    try:
        n=state['ao_count']; ne=state['electron_count']
        if type(n) is not int or not 1 <= n <= 16 or type(ne) is not int or not 0 < ne <= 2*n or ne%2:
            raise ValueError('unsupported closed-shell dimensions')
        arrays={k:np.asarray(state[k],dtype=float) for k in ['overlap','density','core_hamiltonian','eri']}
        for k,x in arrays.items():
            if x.shape != ((n,)*4 if k=='eri' else (n,n)) or not np.isfinite(x).all():
                raise ValueError('invalid finite matrix: '+k)
        s,p,h,eri=(arrays[k] for k in ['overlap','density','core_hamiltonian','eri'])
        scalars=[state['energy_hartree'],state['nuclear_repulsion_hartree']]
        if any(type(x) not in (int,float) or not math.isfinite(x) for x in scalars):
            raise ValueError('finite scalar energy required')
        if state.get('converged') is not True: raise ValueError('SCF did not converge')
        def check(name,res,tol=1e-6):
            value=float(np.max(np.abs(res)));checks[name]={'residual':value,'tolerance':tol,'passed':value<=tol}
        for name,x in [('S',s),('P',p),('Hcore',h)]: check(name+'_symmetry',x-x.T)
        if np.linalg.eigvalsh(s).min()<=1e-8: raise ValueError('overlap not positive definite/well-conditioned')
        check('electron_count',np.trace(p@s)-ne)
        check('spin_summed_idempotence',p@s@p-2*p)
        check('eri_pair_symmetry',eri-eri.transpose(2,3,0,1))
        check('eri_internal_symmetry',eri-eri.swapaxes(0,1))
        f=h+np.einsum('rs,pqrs->pq',p,eri)-0.5*np.einsum('rs,prqs->pq',p,eri)
        check('scf_stationarity',f@p@s-s@p@f)
        e=0.5*np.sum(p*(h+f))+state['nuclear_repulsion_hartree']
        check('energy_reconstruction',e-state['energy_hartree'],1e-8)
        return {'valid':all(x['passed'] for x in checks.values()),'checks':checks,
                'scope':'RHF/STO-3G numerical consistency with supplied AO integrals',
                'rigorous_interval_bound':False,'independent_integral_engine':False,'novelty_verified':False}
    except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:
        return {'valid':False,'checks':checks,'reason':str(exc)}

def h6_coordinates(delta,r0=1.0):
    if type(delta) not in (int,float) or not math.isfinite(delta) or not -0.4<=delta<=0.4:
        raise ValueError('delta must be finite in [-0.4,0.4] angstrom')
    if type(r0) not in (int,float) or not math.isfinite(r0) or not 0.4<r0<=4:
        raise ValueError('r0 must be finite in (0.4,4] angstrom')
    return [[(r0+(-1)**k*delta)*math.cos(k*math.pi/3),
             (r0+(-1)**k*delta)*math.sin(k*math.pi/3),0.] for k in range(6)]

def _evaluate(elements,coords,parameters,system):
    try:
        from pyscf import gto,scf
        import pyscf
        mol=gto.M(atom=list(zip(elements,coords)),unit='Angstrom',basis='sto-3g',charge=0,spin=0,verbose=0)
        mf=scf.RHF(mol);mf.max_cycle=64;mf.conv_tol=1e-10;mf.conv_tol_grad=1e-8
        energy=float(mf.kernel())
        if not math.isfinite(energy):raise ValueError('nonfinite SCF energy')
        dm=mf.make_rdm1();s=mf.get_ovlp();nocc=mol.nelectron//2
        state={'ao_count':mol.nao_nr(),'electron_count':mol.nelectron,'converged':bool(mf.converged),
               'energy_hartree':energy,'nuclear_repulsion_hartree':float(mol.energy_nuc()),
               'overlap':s.tolist(),'density':dm.tolist(),'core_hamiltonian':mf.get_hcore().tolist(),
               'eri':mol.intor('int2e',aosym='s1').tolist()}
        audit=audit_rhf_state(state)
        return {'valid':audit['valid'],'classification':'numerical_consistency' if audit['valid'] else 'rejected',
                'converged':bool(mf.converged),'energy_hartree':energy,
                'homo_lumo_gap_hartree':float(mf.mo_energy[nocc]-mf.mo_energy[nocc-1]),
                'system':system,'parameters':parameters,'geometry':{'elements':elements,'coordinates':coords,'unit':'angstrom'},
                'model':{'method':'RHF','basis':'sto-3g','density_convention':'spin_summed','pyscf_version':pyscf.__version__},
                'state':state,'audit':audit,'rigorous_interval_bound':False,'global_minimum_verified':False,'novelty_verified':False}
    except Exception as exc:
        return {'valid':False,'reason':f'{type(exc).__name__}: {exc}'}

def evaluate_h6_ring(delta,r0=1.0):
    try: coords=h6_coordinates(delta,r0)
    except ValueError as exc:return {'valid':False,'reason':str(exc)}
    return _evaluate(['H']*6,coords,{'delta':delta,'r0':r0},'H6_alternating_radial_displacement')

def evaluate_li2_dimer(bond_length):
    if type(bond_length) not in (int,float) or not math.isfinite(bond_length) or not 1.5<=bond_length<=6:
        return {'valid':False,'reason':'bond_length must be finite in [1.5,6] angstrom'}
    return _evaluate(['Li','Li'],[[0.,0.,0.],[0.,0.,bond_length]],{'bond_length':bond_length},'Li2_dimer')

def build_quantum_chemistry_prompt(agent_role,best_energy):
    if agent_role==0:
        return ('H6 alternating radial displacement',
                'Propose delta in [-0.4,0.4] angstrom for alternating radii 1+delta and 1-delta '
                'on a six-site ring. All nearest-neighbour bond lengths are equal: sqrt(1+3*delta^2). '
                'This is not bond alternation or a certified Peierls result. Evaluate RHF/STO-3G total '
                'energy including nuclear repulsion. Return only a JSON object with required key '
                '"delta" containing your chosen JSON number; optional "rationale" is a string. '
                'No missing key, null, boolean, string number, prose or default is accepted.',0.5)
    return ('Li2 finite-basis RHF scan','Propose bond_length in [1.5,6] angstrom for a finite-basis '
            'RHF/STO-3G numerical scan. No exact energy or global minimum is certified. '
            'Return only a JSON object with required key "bond_length" containing your chosen '
            'JSON number; optional "rationale" is a string. No missing key, null, boolean, '
            'string number, prose or default is accepted.',0.5)

def parse_chem_response(text,role):
    try:
        try:
            from .candidate_contracts import parse_proposal
        except ImportError:
            from candidate_contracts import parse_proposal
        if type(role) is not int or role not in (0,1):raise ValueError('unknown chemistry role')
        domain,key=('h6','delta') if role==0 else ('li2','bond_length')
        value=parse_proposal(domain,text)
        return {key:value[key]}
    except (ValueError,TypeError,RecursionError):
        return {}  # Legacy invalid-input sentinel; no candidate substitution.
