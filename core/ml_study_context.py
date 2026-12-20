"""Deterministic current laboratory state for decisions and reflections."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def laboratory_context(root):
    root = Path(root)
    path = root / 'state.json'
    if not path.exists():
        return {'phase': 'not_initialized', 'next_operation': 'status'}
    raw = path.read_bytes()
    state = json.loads(raw)
    protocol_path = root / 'protocol.json'
    promotion_budget = json.loads(protocol_path.read_bytes())['promotions'] if protocol_path.exists() else 6
    control = state.get('control', {'trials': [], 'promotions': []})
    trials = [*state['baselines'], *state['trials'], *state['promotions'],
              *control['trials'], *control['promotions']]
    context = {
        'scope': 'Recorded laboratory state, not a scientific interpretation. Absence of a tool response does not prove absence of work.',
        'state_sha256': hashlib.sha256(raw).hexdigest(), 'phase': state['phase'],
        'adaptive_screenings': len(state['trials']), 'adaptive_promotions': len(state['promotions']),
        'remaining_promotions': max(0, promotion_budget - len(state['promotions'])),
        'control_screenings': len(control['trials']), 'control_confirmations': len(control['promotions']),
        'selected_adaptive': state.get('selected'),
        'validation_columns': ['id', 'stage', 'mean_accuracy', 'parameters', 'parents', 'depth'],
        'validation_results': [[t[k] for k in ('id', 'stage', 'mean_validation_accuracy', 'parameters', 'parents', 'depth')] for t in trials],
        'test_evaluated': (root / 'final.json').exists(),
        'next_operation': 'advance' if state['phase'] == 'control' else None,
    }
    if (root / 'active-trial.json').exists():
        context['pending_trial'] = json.loads((root / 'active-trial.json').read_bytes())
        context['recovery'] = 'Call status to obtain an interrupted-operation terminal receipt; do not infer no execution.'
    for name in ('final.json', 'terminal.json'):
        if (root / name).exists():
            final = json.loads((root / name).read_bytes())
            context['terminal_quantitative_summary'] = final['quantitative_summary']
            context['next_operation'] = 'finish_session citing actual terminal native receipt'
    return context


def unknown_experiment_references(thought, known):
    references = set()
    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == 'experiment_ids' and isinstance(item, list):
                    references.update(x for x in item if isinstance(x, str))
                else:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(thought)
    return sorted(references - set(known))
