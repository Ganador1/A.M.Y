# Tests: what they cover and how to run them

The tests check the software. They do not check scientific claims, which have their own [verifiers](REPRODUCIBILITY.md).

## Run them

```bash
python -m pip install -e '.[test]'
python -m pip install -r scripts/release/requirements-validation.txt
export AMY_ATLAS_PYTHON="$(command -v python)"

python -m pytest tests -m "not network" -q                 # everything that works offline
python -m pytest tests/test_public_trace.py -q             # one file
python -m pytest tests -k "sandbox and not docker" -q      # by name
```

A run takes two or three minutes. No test above calls a model or needs an API key. Use `-m network` for the few that do.

**Skipped tests.** A test is skipped, with its reason, when it needs something that is not installed or not distributed: PyTorch, an exact solver, Docker, or third-party data. Add `-rs` to list the reasons. A skip is not a pass.

## Other checks

| Command | What it checks |
|---|---|
| `python scripts/diagnostics/verify_atlas_tools.py` | 42 deterministic tool results with known answers |
| `python release_evidence/research_2026/verify.py --quantum` | Arrays, certificates, witnesses, evaluation tables and code enumerations |
| `python release_evidence/autocorrelation/verify.py` | The exact autocorrelation witness, with altered copies that must fail |
| `python release_evidence/runtime/verify.py` | Recorded numerical calibration |
| `python scripts/verify/public_trace.py verify TRACE_DIR` | One published session |
| `python scripts/release/check_release.py` | Versions, links and package contents |
| `python scripts/diagnostics/verify_secret_hygiene.py --strict` | No secret-like files in the source tree |

Continuous integration runs these on Python 3.13 and 3.14 for every pull request.

## What is not covered

- Streaming with stall detection and the collection of files left in a workspace were exercised in long campaigns and have few dedicated tests.
- Optional Atlas services need their own libraries; a registered tool is not a tested one.
- Tests with simulated models show how the loop handles an answer. They say nothing about how good a real model is.
- Some tests of finished campaigns need private records or third-party programs and are not distributed.

## The test files

| Area | Files | Test functions |
|---|---:|---:|
| Agent loop, decisions and models | 28 | 154 |
| Evidence, provenance and traces | 18 | 125 |
| Machine-learning laboratory | 8 | 62 |
| Mathematical certificates and searches | 32 | 264 |
| Memory and learning | 10 | 50 |
| Other components | 57 | 450 |
| Physics, chemistry and biology tools | 13 | 105 |
| Safety, isolation and privacy | 13 | 175 |

### Agent loop, decisions and models

| File | Functions | What it protects |
|---|---:|---|
| `test_action_feedback.py` | 6 | For example: same request grouping preserves exact bytes |
| `test_action_repetition.py` | 6 | Real heartbeat/reasoning regression checks; only external boundaries are fixtures. |
| `test_audit_native_autonomy.py` | 2 | Explicit fixture traces, never claimed as autonomous model executions. |
| `test_cli_config.py` | 6 | Tests for the --config arg-ordering fix (2026-06-29 claims-polish review). |
| `test_continuation_resumption.py` | 3 | Regression tests for A.M.Y continuation persistence and vacuous Lean 4 rejection. |
| `test_decision_envelope.py` | 9 | Explicit final envelopes do not inherit escaped prose JSON parser state. |
| `test_full_mission_simulation.py` | 1 | Test: Full Mission Simulation — Multi-Cycle End-to-End |
| `test_goal_focus.py` | 7 | Goal focus through real planning, memory, workspace and reasoning methods. |
| `test_goal_retirement.py` | 2 | Retiring work is an operational transition, not proof of achievement. |
| `test_heartbeat_atlas_tools.py` | 1 | A.M.Y Heartbeat → Atlas Tool Invocation Test |
| `test_heartbeat_paper_pipeline.py` | 2 | Regression tests for A.M.Y heartbeat tool provenance and paper fallback. |
| `test_installed_atlas_worker.py` | 1 | Exercise the actual worker process against a separate minimal laboratory. |
| `test_metrics.py` | 10 | Hermetic tests for the observability surface (HeartbeatMetrics + snapshot). |
| `test_model_broker.py` | 11 | For example: broker never exceeds three active requests |
| `test_multi_domain_missions.py` | 1 | Test: Multi-Domain Scientific Missions |
| `test_multimodel_worker_subset.py` | 5 | Subset selection and execution guards for the native multimodel launcher. |
| `test_native_autonomy_controls.py` | 6 | The autonomy controller limits resources; it must never manufacture choices. |
| `test_native_session_finish.py` | 4 | Explicit session closure preserves evidence without claiming scientific success. |
| `test_package_native_science.py` | 7 | Portable package tests use explicitly synthetic receipts, never cloud calls. |
| `test_ranking_and_goal.py` | 10 | Hermetic tests for the Elo ranking math and mission-goal wiring. |
| `test_rapid_round_fixes.py` | 20 | Hermetic tests for the rapid-round fixes (curiosity, skills, ollama client). |
| `test_reflection_bounded_closure.py` | 1 | Closure is a model proposal, never a forced action or scientific proof. |
| `test_reflection_claim_boundaries.py` | 6 | Legacy reflection may retain hypotheses but cannot certify its own prose. |
| `test_reflection_operational_context.py` | 6 | Retained operational evidence must reach reflection without certifying its prose. |
| `test_scientific_feedback_profiles.py` | 4 | Operational feedback and certified prompt compression must preserve scope. |
| `test_summarize_native_benchmark.py` | 7 | Deterministic synthetic receipts: retries/censoring are never successes. |
| `test_verify_native_science_run.py` | 4 | Hermetic synthetic receipts: none are represented as native AMY executions. |
| `test_wire_ablation_native_v2.py` | 6 | For example: same choice and native action across wire encodings |

### Evidence, provenance and traces

| File | Functions | What it protects |
|---|---:|---|
| `test_amy_evidence_lifecycle.py` | 1 | Full native lifecycle with an explicitly synthetic HTTP response for CI. |
| `test_campaign_provenance.py` | 6 | For example: llm call retains full hashed artifacts without claiming truth |
| `test_evidence_recommendations.py` | 6 | For example: preserves history and resolves transitive update |
| `test_execution_artifact_receipts.py` | 10 | Native output/notification receipts: real bounded subprocesses, no cloud calls. |
| `test_execution_catalog_prototype.py` | 3 | For example: retains chronological requests and failure without claiming results |
| `test_execution_evidence.py` | 22 | Adversarial, hermetic tests for local execution receipts (no cloud calls). |
| `test_experiment_receipt_memory.py` | 9 | Aging receipts and repeated model claims must not become unsupported facts. |
| `test_failed_tool_receipts.py` | 4 | Actual Heartbeat action, classifier and disk provenance for rejected outputs. |
| `test_formal_receipt_integrity.py` | 13 | Adversarial promotion checks; synthetic receipts are fixtures, not math proofs. |
| `test_inherited_evidence.py` | 4 | Cross-run exact-byte binding and streaming verification regression checks. |
| `test_merkle_tree.py` | 4 | Tests for the Merkle Tree engine. |
| `test_native_runtime_evidence.py` | 10 | Hermetic receipts at native AMY boundaries; no provider/network requests. |
| `test_provenance_epoch.py` | 5 | Native startup journal isolation with no inference and no global writes. |
| `test_provenance_integration.py` | 10 | Hermetic integration tests for provenance, novelty, and paper review. |
| `test_public_trace.py` | 7 | The public trace must rebuild the sealed root and notice any change. |
| `test_runtime_provenance_hash_chain.py` | 7 | Tests for runtime provenance continuous hash-chaining and journal integrity. |
| `test_timestamp_rfc3161.py` | 3 | Tests for RFC 3161 timestamping and anchor generation. |
| `test_timestamp_verifier_status.py` | 1 | CI regression for subprocess-status handling, not a real TSA attestation. |

### Machine-learning laboratory

| File | Functions | What it protects |
|---|---:|---|
| `test_ml_architecture_lab.py` | 9 | For example: invalid architecture rejected |
| `test_ml_code_architecture_lab.py` | 8 | For example: candidate program compiles to valid graph |
| `test_ml_evolution.py` | 12 | For example: expanded safe operators have gradients and profiles |
| `test_ml_mission_limits.py` | 8 | Mission heuristics cannot close an unfinished externally validated ML study. |
| `test_ml_portfolio_lab.py` | 4 | Portfolio integration: real tiny training, policy barriers and CPU admission. |
| `test_ml_portfolio_policy.py` | 9 | For example: optional strict json profile |
| `test_ml_portfolio_runtime.py` | 3 | Native lifecycle integration for portfolio operator cleanup, without inference. |
| `test_ml_reliable_closure.py` | 9 | Regression tests for real failure modes from the previous native campaign. |

### Mathematical certificates and searches

| File | Functions | What it protects |
|---|---:|---|
| `test_adaptive_math_frontier.py` | 19 | For example: review obligations are concrete and deduplicated |
| `test_candidate_contracts_v3.py` | 17 | For example: original pilot contract outcomes |
| `test_h2_rhf_certificate.py` | 10 | Meaningful numerical identities, malformed inputs, and forged-result checks. |
| `test_heterogeneous_difference_search.py` | 15 | For example: numpy profile matches independent exact incumbent audit |
| `test_math_campaign_runner.py` | 3 | For example: campaign jobs are generic and have two blind rederivations |
| `test_math_campaign_scheduler.py` | 5 | For example: scheduler fills three slots and releases dependencies |
| `test_math_discovery_gates.py` | 8 | For example: verified counterexample refutes and terminal claim cannot release |
| `test_math_discovery_ledger.py` | 6 | For example: campaign rejects path traversal |
| `test_math_matrix_audit.py` | 2 | For example: matrix audit passes only with matching seal status and integrity |
| `test_math_model_benchmark.py` | 8 | For example: parse model json accepts fenced object |
| `test_math_role_isolation.py` | 9 | For example: blind roles cannot receive explicit or dependency artifacts |
| `test_math_toolchain.py` | 12 | For example: exact enumeration rejects non dsl expressions |
| `test_mathematics_deep_dive.py` | 1 | Test: Complete Mission - Mathematics Deep Dive |
| `test_no5_cached_oracle.py` | 3 | For example: every query on small grid against independent exact checker |
| `test_overnight_math_search.py` | 6 | For example: exact dataset recovers expected small moduli |
| `test_population_selection_certificate.py` | 17 | Exact closed forms, lifecycle stages, independent audit and hostile payloads. |
| `test_portfolio_integrity_v2.py` | 28 | Adversarial finite checks with independent oracles, no model calls. |
| `test_program_frontier.py` | 8 | For example: extract and validate construct program |
| `test_resilient_autocorrelation.py` | 7 | Regression cases for actual failure modes; no model calls in these tests. |
| `test_science_gates.py` | 17 | Regression tests for AMY/Atlas scientific safety gates. |
| `test_scientific_certificate_checks.py` | 13 | Real small domain certificates, exact external binding and forged displays. |
| `test_singer_affine_search.py` | 1 | For example: affine shift bitset matches brute force on small singer set |
| `test_solver_profiles_native.py` | 5 | Targeted checks for the next native solver/profile/biology experiment. |
| `test_ssh_certificate_tool.py` | 6 | Protocol and offline-verification contracts for the Atlas SSH certificate. |
| `test_ssh_spectral_certificate.py` | 11 | For example: exact recurrence matches independent dense rational inverse |
| `test_unit_distance_addition_bound.py` | 3 | For example: complete branch coverage and bound |
| `test_unit_distance_cut_milp.py` | 2 | For example: actual highs model matches input and only cut differs |
| `test_unit_distance_cut_milp_v2.py` | 2 | For example: actual highs model matches input and only cut differs |
| `test_unit_distance_exchange_bound.py` | 2 | For example: incident union matches degree subtraction |
| `test_unit_distance_native.py` | 2 | For example: invalid protocol and premature closure |
| `test_verified_math_boundaries.py` | 12 | Production math contracts checked with independent finite oracles. |
| `test_vertex_cover_native_v2.py` | 4 | For example: invalid decision rejected |

### Memory and learning

| File | Functions | What it protects |
|---|---:|---|
| `test_consolidation_wired.py` | 4 | Hermetic tests that memory consolidation actually runs (2026-06-28 re-review). |
| `test_episodic_persistence.py` | 4 | Hermetic tests for episodic-memory persistence fixes (2026-06-28 re-review). |
| `test_learning_wired.py` | 6 | Tests that the self-retrain + meta-review feedback loop is wired into the |
| `test_memory_namespacing.py` | 5 | Mission memory paths must be stable and isolated across unrelated goals. |
| `test_multimodel_recovery_campaign.py` | 3 | For example: frozen five models two identical tasks isolated |
| `test_multimodel_recovery_labs.py` | 4 | For example: fixed cells and canonical distances |
| `test_persistent_operating_contract.py` | 4 | Real mission transitions retain operator constraints across all three prompts. |
| `test_runtime_recovery.py` | 8 | Recovery regression tests; real local sandbox, model boundary fixtures, no network. |
| `test_semantic_persistence.py` | 9 | Hermetic tests for semantic-memory persistence fixes (2026-06-28 re-review). |
| `test_semantic_write_recovery.py` | 3 | For example: failed disk write keeps dirty and old file then retries |

### Other components

| File | Functions | What it protects |
|---|---:|---|
| `test_additional_scientific_contracts.py` | 5 | Real local numerical methods extracted by AST; no service/model initialization. |
| `test_all_domains.py` | 1 | Test ALL remaining Atlas domains through the worker. |
| `test_amy_atlas_integration.py` | 6 | A.M.Y → Atlas End-to-End Integration Test. |
| `test_amy_generates_paper.py` | 0 | Test: A.M.Y genera un paper usando su ciclo cognitivo completo, |
| `test_amy_quick.py` | 7 | Quick test script to verify A.M.Y core functionality. |
| `test_atlas_bridge_robustness.py` | 22 | Hermetic tests for the Atlas bridge robustness fixes (2026-06-27 audit). |
| `test_atlas_contract_regressions.py` | 18 | Focused scientific-contract regressions, with synthetic local inputs only. |
| `test_atlas_exhaustive.py` | 0 | Exhaustive Atlas Tool Testing — Tests EVERY tool one by one. |
| `test_atlas_lazy_startup.py` | 2 | Focused Atlas imports must not initialize unrelated AI models or services. |
| `test_atlas_no_mocks.py` | 20 | Regression tests against re-introducing mock/random/hardcoded outputs. |
| `test_atlas_real_tools.py` | 67 | Deterministic tests for core.atlas_real_tools. |
| `test_atlas_tools.py` | 0 | Test Atlas scientific tools across domains. |
| `test_atlas_tools_end_to_end.py` | 8 | End-to-end verification that EVERY registered Atlas tool computes correctly. |
| `test_audit_43dd53ad_fixes.py` | 11 | Regression tests for 43dd53ad audit fixes, FrontierBoard, macOS RSS watchdog, and Lean tautology guards. |
| `test_audit_tool_contracts.py` | 10 | Offline tests of the QA oracles and the explicit execution boundary. |
| `test_autonomous_science_ablation.py` | 2 | Regression tests for the autonomous science gate ablation study. |
| `test_branch_quality.py` | 3 | For example: branch quality flags repair and score bottlenecks |
| `test_citation_verifier_async.py` | 5 | Hermetic tests for bounded asynchronous citation verification. |
| `test_cognitive_cycle.py` | 1 | A.M.Y Full Cognitive Cycle with Atlas Tools — Real Science Test |
| `test_connection.py` | 2 | Test de conexión y ciclo cognitivo básico de A.M.Y. |
| `test_core.py` | 13 | Tests unitarios básicos para A.M.Y core. |
| `test_detector_characterization.py` | 15 | Contract and fail-safe policy tests for automated detector evidence. |
| `test_double_blind_evaluator.py` | 8 | Regression tests for the double-blind evaluator validity controls. |
| `test_edge_cases.py` | 1 | Test: Edge Cases and Error Handling |
| `test_embedding_recall.py` | 6 | Hermetic tests for embedding-backed recall (2026-06-28 re-review, L item). |
| `test_end_to_end_pipeline.py` | 1 | Test: End-to-End Scientific Pipeline |
| `test_engineering_tool_contracts.py` | 9 | Scientific/transport regressions from operator QA; no Atlas startup or models. |
| `test_enhanced_e2e.py` | 1 | Test enhanced paper generation end-to-end. |
| `test_enhancer.py` | 0 | Test paper enhancer module. |
| `test_full_enhancement.py` | 1 | Test full paper enhancement pipeline. |
| `test_grounding_repair.py` | 2 | For example: grounding repair removes only unsupported discussion decimals |
| `test_honesty_fixes.py` | 8 | Hermetic tests for the honesty/provenance fixes from the 2026-06-27 audit. |
| `test_integrity_and_bounds.py` | 12 | Hermetic coverage for integrity + bounded-memory guarantees (2026-06-27 audit gaps). |
| `test_literature_search.py` | 15 | Tests for core.literature_search — the fast concurrent literature client. |
| `test_literature_sources.py` | 0 | Test literature_search across multiple domains. |
| `test_llm_discussion_completion.py` | 3 | A long model fragment must not become a final manuscript Discussion. |
| `test_mo_novelty.py` | 0 | Test MO novelty detector with real data. |
| `test_neuroscience_band_partition.py` | 4 | Band integration must partition the represented one-sided PSD without gaps. |
| `test_novelty_tools.py` | 0 | Test novelty-capable Atlas tools to find ones that generate novel findings. |
| `test_paper_quality.py` | 1 | Test: Paper Generation Quality Across Domains |
| `test_paper_tools_integration.py` | 1 | Test: Paper Writing + Atlas Tools Integration |
| `test_paper_with_literature.py` | 0 | Test final: PaperGenerator con literatura real + templates por dominio. |
| `test_peer_review_safe.py` | 1 | Test: Peer Review with Safety Timeouts |
| `test_production_harnesses.py` | 19 | For example: e2e validation script compiles |
| `test_publication_artifacts.py` | 11 | Publication-artifact manifest, figure and claim-boundary checks. |
| `test_public_content.py` | 4 | Public source must contain runnable defaults and omit working notes/caches. |
| `test_related_service_integrity.py` | 10 | Run production method bodies without booting optional models or API services. |
| `test_reproducibility.py` | 2 | Reproducibility Test for A.M.Y |
| `test_robustness.py` | 1 | Test: Robustness & Recovery After System Restart |
| `test_robustness_fixes.py` | 11 | Hermetic tests for the robustness-tail fixes from the 2026-06-27 audit. |
| `test_science_assurance_regression.py` | 4 | For example: legacy self assertion never becomes science certificate |
| `test_scientific_hardening.py` | 69 | Regression tests for audit, provenance, and novelty hardening. |
| `test_scientific_method.py` | 1 | Test: Scientific Method Verification |
| `test_score_scientific_assessments.py` | 18 | Synthetic local traces with real small certificates, never native cloud runs. |
| `test_service_error_classification.py` | 2 | One real Heartbeat._act integration case with the worker response doubled. |
| `test_tool_dispatch_rejections.py` | 2 | Known dispatcher errors cannot be promoted into successful evidence. |
| `test_web_sensor_async.py` | 4 | Hermetic tests for the web_sensor async-I/O fix (2026-06-28 re-review). |

### Physics, chemistry and biology tools

| File | Functions | What it protects |
|---|---:|---|
| `test_decision_schema.py` | 6 | Consumer-specific selection of complete model JSON, without byte repair. |
| `test_h2_tool_assessment.py` | 4 | The runtime accepts H2 numerical certificates only after recomputation. |
| `test_neuroscience_climate_contracts.py` | 12 | Production EEG/climate contracts from isolated operator QA, without models. |
| `test_plasma_audit_schemas.py` | 4 | Replay retained real-worker outputs and reject unit/schema corruption. |
| `test_plasma_frequency_units.py` | 5 | Unit and consumer regressions for real plasma service values; no network. |
| `test_plasma_scalar_inputs.py` | 2 | Production plasma regressions adapted from the retained integer-density failure. |
| `test_promoted_reflection_ssh_context.py` | 5 | Post-promotion regressions: real production imports, synthetic inputs/provider. |
| `test_quantum_api_integrity_v3.py` | 29 | Real ASGI contracts and source modules; no real quantum backend execution. |
| `test_quantum_ase_runtime_contracts.py` | 9 | Real dependency regressions for the bounded engineering QA fixes. |
| `test_ssh_column_strategy.py` | 9 | Exact dense oracles and bounded-output contracts for optional SSH auto. |
| `test_ssh_disorder_benchmark.py` | 12 | For example: condition seed pairs orientations but separates replicates |
| `test_typed_biology_native.py` | 4 | Adversarial protocol gates and a real certificate-backed closure. |
| `test_verify_native_h2_run.py` | 4 | Explicitly synthetic trace fixtures, never represented as native AMY runs. |

### Safety, isolation and privacy

| File | Functions | What it protects |
|---|---:|---|
| `test_atlas_misuse_guard.py` | 7 | Regression tests for Atlas app/security misuse policy. |
| `test_public_release_hygiene.py` | 8 | Release hygiene tests for the public repository surface. |
| `test_release_atlas_syntax.py` | 3 | Release blockers: legacy syntax and reconstructed middleware configuration. |
| `test_release_http.py` | 1 | Real ASGI requests; run with the Atlas optional dependencies installed. |
| `test_release_privacy.py` | 4 | For example: private identifiers and machine paths become public derivatives |
| `test_safety_log_destination.py` | 4 | Log destination isolation changes no decisions or event-chain semantics. |
| `test_sandbox_atlas_integration.py` | 1 | Test: Sandbox + Atlas Integration (Simplified) |
| `test_sandbox_cancellation.py` | 3 | Cancelled experiments must release their execution resources. |
| `test_sandbox_isolation.py` | 9 | Hermetic tests for the sandbox isolation guarantees. |
| `test_security_guardrails.py` | 12 | Security guardrail smoke tests for A.M.Y and direct Atlas usage. |
| `test_security_hardening.py` | 48 | Tests for `core/security_hardening.py` — security hardening module. |
| `test_security_hardening_v2.py` | 51 | Tests for `core/security_hardening_v2.py` — additional security fixes. |
| `test_trust_boundaries_v4.py` | 24 | Offline route, gate-sequence and trust-boundary regressions; no quantum SDK or LLM. |
