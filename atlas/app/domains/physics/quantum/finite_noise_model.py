"""Post-circuit computational-basis populations, not gate-level noise or tomography.

Depolarizing: (1-p) P + p/d. Phase damping leaves these populations unchanged.
Amplitude damping acts independently on each final qubit with decay probability p.
No off-diagonal density-matrix elements or quantum-state fidelity are computed.
"""
import math
from numbers import Real


def validate_noise_parameters(num_qubits, noise_model, strength):
    if type(num_qubits) is not int or not 1 <= num_qubits <= 12:
        raise ValueError('population model supports 1..12 qubits')
    if isinstance(strength, bool) or not isinstance(strength, Real) or not 0 <= strength <= 1 or not math.isfinite(strength):
        raise ValueError('noise strength must be finite in [0,1]')
    if not isinstance(noise_model, str) or noise_model not in {'depolarizing', 'amplitude_damping', 'phase_damping'}:
        raise ValueError('unsupported post-circuit population noise model')
    return float(strength)


def post_circuit_population_noise(probabilities, num_qubits, noise_model, strength):
    strength = validate_noise_parameters(num_qubits, noise_model, strength)
    if not isinstance(probabilities, dict) or not probabilities:
        raise ValueError('a nonempty ideal population distribution is required')
    d = 1 << num_qubits
    values = [0.0] * d
    for state, value in probabilities.items():
        if not isinstance(state, str) or len(state) != num_qubits or set(state) - {'0', '1'}:
            raise ValueError('population keys must be full binary computational-basis states')
        if isinstance(value, bool) or not isinstance(value, Real) or not 0 <= value <= 1 or not math.isfinite(value):
            raise ValueError('population values must be finite probabilities')
        values[int(state, 2)] = float(value)
    if not math.isclose(math.fsum(values), 1.0, rel_tol=0, abs_tol=1e-10):
        raise ValueError('ideal populations must already sum to one')
    if noise_model == 'depolarizing':
        values = [(1-strength)*v + strength/d for v in values]
    elif noise_model == 'amplitude_damping':
        for qubit in range(num_qubits):
            mask = 1 << qubit
            for ground in range(d):
                if ground & mask:
                    continue
                excited = ground | mask
                transfer = strength * values[excited]
                values[ground] += transfer
                values[excited] -= transfer
    # Phase damping is identity on final computational-basis populations.
    return {format(i, f'0{num_qubits}b'): value for i, value in enumerate(values)}
