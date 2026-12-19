"""Finite Pauli input contracts; conversion must never substitute another model."""
import math
from numbers import Real


def canonical_pauli_terms(terms, num_qubits):
    """Preserve legacy right-padding of short words; reject invalid operators."""
    if type(num_qubits) is not int or not 1 <= num_qubits <= 20:
        raise ValueError('num_qubits must be an integer in 1..20')
    if not isinstance(terms, dict) or not 1 <= len(terms) <= 256:
        raise ValueError('expected 1..256 Pauli terms')
    result = {}
    for word, coefficient in terms.items():
        if not isinstance(word, str) or not 1 <= len(word) <= num_qubits or set(word) - set('IXYZ'):
            raise ValueError('Pauli words must contain only I/X/Y/Z and fit num_qubits')
        if isinstance(coefficient, bool) or not isinstance(coefficient, Real):
            raise ValueError('Pauli coefficients must be real finite numbers')
        try:
            value = float(coefficient)
        except (ValueError, OverflowError):
            raise ValueError('Pauli coefficient outside supported range') from None
        if not math.isfinite(value) or abs(value) > 1e12:
            raise ValueError('Pauli coefficient outside supported finite range')
        word = word.ljust(num_qubits, 'I')
        result[word] = result.get(word, 0.0) + value
    if any(not math.isfinite(v) or abs(v) > 1e12 for v in result.values()):
        raise ValueError('combined Pauli coefficient outside supported range')
    return result


def http_pauli_terms(value):
    """HTTP contract uses full, equal-width words, with no implicit padding."""
    if not isinstance(value, dict) or not value:
        raise ValueError('hamiltonian must be a nonempty object')
    if set(value) == {'pauli_strings', 'coefficients'}:
        words, coefficients = value['pauli_strings'], value['coefficients']
        if not isinstance(words, list) or not isinstance(coefficients, list) or not 1 <= len(words) <= 256 or len(words) != len(coefficients):
            raise ValueError('Pauli and coefficient arrays must have the same bounded length')
        if any(not isinstance(w, str) for w in words) or len(set(words)) != len(words):
            raise ValueError('Pauli words must be strings without duplicate terms')
        terms = dict(zip(words, coefficients))
    else:
        terms = value
    words = list(terms)
    if any(not isinstance(w, str) for w in words) or not 1 <= len(words[0]) <= 10 or any(len(w) != len(words[0]) for w in words):
        raise ValueError('HTTP Pauli words must have equal length for 1..10 qubits')
    n = len(words[0])
    return canonical_pauli_terms(terms, n), n


def validate_grover_input(database_size, marked_items, max_iterations):
    """Bounded binary search space; repeated phase flips must not cancel targets."""
    if type(database_size) is not int or not 2 <= database_size <= 2**20 or database_size & (database_size-1):
        raise ValueError('database_size must be an integer power of two in 2..2**20')
    if not isinstance(marked_items, list) or not 1 <= len(marked_items) <= database_size:
        raise ValueError('marked_items must be a nonempty bounded list')
    if any(type(item) is not int or not 0 <= item < database_size for item in marked_items):
        raise ValueError('marked_items must be integer indices in the database')
    if len(set(marked_items)) != len(marked_items):
        raise ValueError('marked_items must not contain duplicates')
    if max_iterations is not None and (type(max_iterations) is not int or not 0 <= max_iterations <= 100):
        raise ValueError('max_iterations must be None or an integer in 0..100')
    return database_size.bit_length()-1
