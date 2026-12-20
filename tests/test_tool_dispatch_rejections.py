"""Known dispatcher errors cannot be promoted into successful evidence."""
import json
import pytest
from core.atlas_tools import assess_tool_output


@pytest.mark.parametrize('error', [
    'Unknown test type: adf. Available: ttest, kstest, shapiro, pearson, spearman',
    'Unknown system: oscillator. Available: hydrogen, harmonic, particle_box',
    "Unknown circuit 'teleport'. Available: bell, grover, vqe, qft",
    'Unknown circuit type: teleport',
])
@pytest.mark.parametrize('envelope', ['plain', 'dict', 'json', 'nested'])
def test_unsupported_dispatch_is_rejected(error, envelope):
    output = error if envelope == 'plain' else {'error': error}
    if envelope == 'json':
        output = json.dumps(output)
    if envelope == 'nested':
        output = {'success': True, 'result': {'error': error}}
    assessment = assess_tool_output(output, tool_name='fixture_generic_tool')
    assert assessment['usable'] is False
    assert assessment['evidence_level'] == 'none'
    assert ('service reported error' if envelope == 'nested' else 'unsupported tool operation') in assessment['markers']


@pytest.mark.parametrize('output', [
    'The unknown system was identified by least squares.',
    'We compared Unknown test type: against the expected dispatcher response.',
    {'success': True, 'observed_message': 'Unknown system: test'},
    {'success': True, 'error': 0.001},
    {'success': True, 'result': {'measurement': {'error': 'Unknown system: fixture'}}},
])
def test_mentions_and_numerical_error_estimates_are_not_dispatch_errors(output):
    assessment = assess_tool_output(output, tool_name='fixture_generic_tool')
    assert assessment['usable'] is True
    assert assessment['evidence_level'] == 'operational_only'
