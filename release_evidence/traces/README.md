# Complete sessions

Nine sealed sessions of the agent, from the first prompt to the last cycle, with failures included. Read [Inside a run](../../docs/INSIDE_A_RUN.md) first: it explains the files and walks through the session in which the agent found the idea behind the covering arrays.

```bash
python scripts/verify/public_trace.py show   release_evidence/traces/stalled_worker_glm
python scripts/verify/public_trace.py show   release_evidence/traces/stalled_worker_glm --cycle 8
python scripts/verify/public_trace.py verify release_evidence/traces/stalled_worker_glm
```

| Session | Cycles | Outcome |
|---|---:|---|
| [covering_array_120_found](covering_array_120_found/TIMELINE.md) | 55 | CA(120; 3, 15, 4), better than the table |
| [covering_array_55_found](covering_array_55_found/TIMELINE.md) | 121 | CA(55; 3, 18, 3), better than the table |
| [covering_array_112x17_found](covering_array_112x17_found/TIMELINE.md) | 117 | CA(112; 3, 17, 4), better than the table |
| [covering_array_replicate_without_idea](covering_array_replicate_without_idea/TIMELINE.md) | 109 | No improvement |
| [quantum_codes_exclusions](quantum_codes_exclusions/TIMELINE.md) | 53 | Several symmetric families excluded |
| [reflection_guard_old_rule](reflection_guard_old_rule/TIMELINE.md) | 24 | 39 model calls, 15 reflections |
| [reflection_guard_new_rule](reflection_guard_new_rule/TIMELINE.md) | 24 | 27 model calls, 3 reflections |
| [ten_agent_hour_worker](ten_agent_hour_worker/TIMELINE.md) | 228 | 119 checked tool results in one hour |
| [stalled_worker_glm](stalled_worker_glm/TIMELINE.md) | 24 | Stopped after repeated incomplete answers |

The sessions were chosen to show different behaviour; they are not a random sample and give no success rate. The first three and the fourth are public because they explain a published result and its failed repetition. Paths and names were replaced where they were private, and each such item is marked.

Model answers and reasoning text come from third-party models through a provider. They can contain errors, invented references and unsupported claims. Nothing in them is endorsed unless a verifier or a results page says so.
