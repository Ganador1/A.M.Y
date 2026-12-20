"""Focused scientific-contract regressions, with synthetic local inputs only."""
import math
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"atlas"))
from app.run_agent_with_tools_legacy import DynamicToolRegistry
from app import extended_science_tools as extended


@pytest.fixture(scope="module")
def registry():
    # The selected pure methods need no service initialization or model client.
    return DynamicToolRegistry.__new__(DynamicToolRegistry)


def number(text, label):
    match = re.search(re.escape(label)+r"\s*([-+\d.eE]+)", text)
    assert match, text
    return float(match.group(1))


@pytest.mark.parametrize("query", ["mean:[1e309,2]", "var:[1e309,2]", "std:[True,False]",
                                   "mean:['1','2']", "mean:[]", "mean:[[1,2],[3,4]]"])
def test_numeric_arrays_reject_nonfinite_or_ambiguous_shapes(registry, query):
    assert registry._numpy_statistics(query).startswith("Error:")


@pytest.mark.parametrize("query,label,expected", [("mean:[1,2,3,4]", "Mean:", 2.5),
    ("var:[1,2,3,4]", "Variance:", 1.25), ("std:(1,2,3,4)", "Standard Deviation:", math.sqrt(1.25)),
    ("median:[4,2,1,3]", "Median:", 2.5)])
def test_known_population_moments_preserved(registry, query, label, expected):
    assert number(registry._numpy_statistics(query), label) == pytest.approx(expected, abs=5e-7)


@pytest.mark.parametrize("query", ["[1,1,1];[1,2,3]", "[1];[2]", "[1,2];[1,2,3]",
                                   "[1,1e309];[2,3]", "[True,False];[1,2]"])
def test_undefined_correlations_are_explicit_errors(registry, query):
    assert registry._numpy_correlation(query).startswith("Error:")


def test_positive_and_negative_affine_correlations_preserved(registry):
    for output, expected in ((registry._numpy_correlation("[1,2,3];[2,4,6]"), 1.),
                             (registry._numpy_correlation("[1,2,3];[6,4,2]"), -1.)):
        assert number(output, "coefficient:") == expected


def test_dna_canonical_counts_and_complement_preserved(registry):
    result = registry._dna_analyzer("ACGTAC")
    assert "A=2, T=1, G=1, C=2" in result and "GC content: 50.0%" in result
    assert "Reverse complement: GTACGT" in result


@pytest.mark.parametrize("sequence", ["ACGTN", "", "ACGTX"])
def test_dna_unsupported_or_empty_sequence_rejected_explicitly(registry, sequence):
    result = registry._dna_analyzer(sequence)
    assert result.startswith("Error:"), result
    assert "Reverse complement" not in result


@pytest.mark.parametrize("sequence", ["", "AX", "A1", "A G"])
def test_peptide_does_not_invent_unknown_residue_mass(registry, sequence):
    result = registry._protein_properties(sequence)
    assert result.startswith("Error:"), result
    assert "Molecular weight" not in result


def test_known_coarse_peptide_convention_preserved(registry):
    assert number(registry._protein_properties("A"), "Molecular weight:") == 89.1
    assert number(registry._protein_properties("AG"), "Molecular weight:") == 146.2


@pytest.mark.parametrize("formula,mass", [("H2O",18.015),("NaCl",58.443),("Ca(OH)2",74.092),
                                         ("C6H12O6",180.156),("Mg(OH)2",58.319)])
def test_formula_stoichiometry_and_case_preserved(registry, formula, mass):
    result = registry._molecular_weight_calc(formula)
    assert number(result, f"{formula}:") == pytest.approx(mass, abs=.0005)


@pytest.mark.parametrize("formula", ["H2O!!", "H0", "H01", "Ca(OH2", "Ca)OH(", "()2", "Xx2", "2H2O", "Na+", "H2O.nH2O"])
def test_formula_must_be_consumed_without_unknown_fallbacks(registry, formula):
    assert registry._molecular_weight_calc(formula).startswith("Error:")
    assert "Error:" in registry._computational_chemistry(f"analyze_molecule:{formula}")


def test_chemistry_adapter_preserves_element_capitalization(registry):
    text = registry._computational_chemistry("analyze_molecule:NaCl")
    assert "for NaCl" in text
    assert number(text, "Molecular Weight:") == pytest.approx(58.443, abs=.005)
    assert "Total atoms: 2" in text


@pytest.mark.parametrize("query", ["hydrogen:-2", "hydrogen:0", "hydrogen:2:extra", "harmonic:-1,1",
                                   "harmonic:1,nan", "harmonic:1,inf", "harmonic:1,-1", "harmonic:1,2,3",
                                   "particle_box:1,0", "particle_box:-1,1", "particle_box:1,nan"])
def test_quantum_model_domain_is_explicit(registry, query):
    assert registry._quantum_energy_levels(query).startswith("Error:")


def test_energy_quantum_is_applied_once(registry):
    text = registry._quantum_energy_levels("harmonic:1,0.5")
    assert "0.7500 eV" in text
    assert "1.5000" in text
    assert number(registry._quantum_energy_levels("hydrogen:2"), "E_2 =") == -3.4


@pytest.mark.parametrize("query", ["nan:km:m", "inf:km:m", "1e309:km:m"])
def test_conversion_rejects_nonfinite_values(query):
    pytest.importorskip("astropy")
    assert extended.astropy_unit_convert(query).startswith("Error:")


def test_thermal_and_metric_conversions_are_real():
    pytest.importorskip("astropy")
    assert number(extended.astropy_unit_convert("1:km:m"), "=") == 1000.
    expected = 5000*1.380649e-23/1.602176634e-19
    assert number(extended.astropy_unit_convert("5000:K:eV"), "=") == pytest.approx(expected, abs=5e-7)


def test_diamond_has_eight_atoms_per_conventional_cube():
    pytest.importorskip("pymatgen.core")
    result = extended.pymatgen_structure("Si")
    atoms, volume = number(result, "Number of sites:"), number(result, "Volume:")
    assert atoms/volume == pytest.approx(8/5.431**3, abs=1e-6)
    assert number(result, "Density:") == pytest.approx(2.329, abs=.002)


@pytest.mark.parametrize("name,a,c,atoms", [("NaCl",5.640,None,2), ("TiO2",4.594,2.958,6), ("Cu",3.615,3.615,4)])
def test_other_prototype_cell_conventions(name, a, c, atoms):
    pytest.importorskip("pymatgen.core")
    result = extended.pymatgen_structure(name)
    assert number(result, "Number of sites:") == atoms
    expected = a**3/4 if name == "NaCl" else a*a*c
    assert number(result, "Volume:") == pytest.approx(expected, abs=.00005)
    assert "Fixed prototype model" in result


def test_silicon_primitive_cell_has_four_tetrahedral_neighbors(monkeypatch):
    core = pytest.importorskip("pymatgen.core")
    original = core.Structure
    built = []

    def capture(*args, **kwargs):
        structure = original(*args, **kwargs)
        built.append(structure)
        return structure

    monkeypatch.setattr(core, "Structure", capture)
    result = extended.pymatgen_structure("Si")
    assert not result.startswith("Error:"), result
    structure = built[0]
    expected_distance = 5.431*math.sqrt(3)/4
    neighbors = structure.get_neighbors(structure[0], expected_distance+1e-6)
    assert len(neighbors) == 4
    assert all(neighbor.nn_distance == pytest.approx(expected_distance, abs=1e-9) for neighbor in neighbors)
