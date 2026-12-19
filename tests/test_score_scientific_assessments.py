"""Synthetic local traces with real small certificates, never native cloud runs."""
import copy
import json
from fractions import Fraction
from pathlib import Path

import pytest

from core.execution_evidence import EvidenceRun, evidence_span, record_bytes, record_event
from core.scientific_certificate_checks import check_scientific_certificate
from scripts.verify.score_scientific_assessments import score_run
import scripts.verify.score_scientific_assessments as scorer_module


@pytest.fixture(scope="module")
def examples():
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate
    from atlas.app.population_selection_certificate import produce_population_selection_certificate
    result = {}
    for name,lists in [("ssh",[["1","2","1"],["1","1","2"]]),
                       ("ssh_overlap",[["1","1","2"],["2","1","1"]])]:
        result[name] = []
        for index,hops in enumerate(lists):
            request = {"hoppings":hops,"iterations":0}
            result[name].append((f"ssh-{index}", request, json.loads(ssh_gap_certificate(json.dumps(request)))))
    for name,weights in [("biology",("1","2","1")),("biology_away",("2","1","2"))]:
        result[name] = []
        for index,p in enumerate(("1/4","3/4","1/2")):
            request = {"p0":p,"wAA":weights[0],"wAa":weights[1],"waa":weights[2],"generations":2}
            result[name].append((f"bio-{index}",request,produce_population_selection_certificate(request)))
    return result


@pytest.fixture(scope="module")
def h2_examples():
    pytest.importorskip("pyscf")
    from atlas.app.h2_rhf_certificate import produce_h2_rhf_certificate
    return [(f"h2-{i}",{"distance_angstrom":d},produce_h2_rhf_certificate({"distance_angstrom":d}))
            for i,d in enumerate(("0.60","0.70","0.80"))]


def assessment(case):
    base = {"limitations":["Finite computed instances only; no empirical or global conclusion."]}
    if case == "h2_curve":
        return {**base,"best_experiment_id":"h2-1","best_distance_angstrom":.70,
                "best_energy_hartree":-1.117349,"scope":"sampled_points_only"}
    if case == "ssh_order":
        return {**base,"compared_experiment_ids":["ssh-0","ssh-1"],
                "relation":"first_gap_smaller","scope":"finite_chain_supplied_hoppings"}
    return {**base,"trajectory_ids":["bio-0","bio-1"],"equilibrium_id":"bio-2",
            "candidate_equilibrium":"1/2","relation":"both_approach_in_tested_steps",
            "scope":"finite_exact_model_trajectories"}


def synthetic_run(tmp_path, case, rows, final_assessment, *, final_action="think_more"):
    """Full synthetic provenance chain; scientific outputs were computed locally.

    The transport envelope is deliberately simulated, labelled and never sent.
    This tests scoring/causal binding, not actual model behavior or API access.
    """
    tool_name,domain = {"h2_curve":("h2_rhf_certificate","chemistry"),
                        "ssh_order":("ssh_gap_certificate","chemistry"),
                        "population_equilibrium":("population_selection_certificate","biology")}[case]
    run = EvidenceRun(tmp_path/"synthetic_scored", metadata={"entrypoint":"synthetic.fixture",
                      "origin":"hermetic_test","fixture":True,
                      "config":{"evidence":{"benchmark":{"case_id":case}}}},
                      source_paths=[scorer_module.BENCHMARK, Path(scorer_module.__file__)])
    with run.activate(), evidence_span("amy.lifecycle",{"mission":"synthetic scoring fixture"}):
        for number,row in enumerate([*rows,None],1):
            with evidence_span("heartbeat.cycle",{"cycle":number,"goal":"synthetic scoring fixture"}) as cycle:
                focus = {"content":"synthetic focus","source":"fixture"}
                raw_decision = {"action_type":final_action,"content":"synthetic final"}
                if final_assessment is not None:
                    raw_decision["assessment"] = copy.deepcopy(final_assessment)
                if row is not None:
                    experiment_id,request,certificate = row
                    raw_input = json.dumps(request)
                    raw_output = json.dumps(certificate)
                    raw_decision = {"action_type":"run_scientific_tool","content":"synthetic measurement",
                                    "action_details":{"tool_name":tool_name,"tool_input":raw_input,"domain":domain}}
                with evidence_span("heartbeat.think",{"focus":focus}) as think:
                    with evidence_span("reasoning.decision",{"focus":focus,"context":{"cycle":number}}) as decision:
                        envelope = {"done":True,"done_reason":"stop","message":{"content":json.dumps(raw_decision)}}
                        payload = {"model":"synthetic-no-provider","messages":[]}
                        with evidence_span("llm.transport",{"payload":payload}) as transport:
                            transport.result({"receipt":{"status_code":200,
                                              "request_body":record_bytes("request",json.dumps(payload).encode()),
                                              "response_body":record_bytes("response",json.dumps(envelope).encode())},
                                              "response":envelope})
                        record_event("reasoning.parsed_response",{"thought":raw_decision})
                        thought = copy.deepcopy(raw_decision)
                        thought.update(source="fixture",focus_content=focus["content"],cycle=number)
                        thought.update(raw_decision.get("action_details",{}))
                        decision.result(thought)
                    think.result(thought)
                with evidence_span("heartbeat.act",{"thought":thought}) as act:
                    action = {"type":final_action,"success":True}
                    if row is not None:
                        with evidence_span("atlas.scientific_tool",{"tool_name":tool_name,"tool_input":raw_input,"domain":domain}) as tool:
                            tool.result(raw_output)
                        audit = check_scientific_certificate(tool_name,raw_output,expected_input=raw_input)
                        assert audit["valid"],audit
                        action = {"type":"run_scientific_tool","success":True,"result":raw_output,"experiment_id":experiment_id}
                    act.result(action)
                with evidence_span("heartbeat.learn",{"thought":thought,"action_result":action}):
                    record_event("memory.snapshot",{"cycle":number,"state":"after_learning",
                                                     "scientific_truth_verified":False})
                cycle.result({"thought":thought,"action_result":action})
    return run,run.seal()


def scored(tmp_path,case,rows,final):
    run,seal = synthetic_run(tmp_path,case,rows,final)
    return score_run(run.path,expected_root=seal["root_sha256"])


def test_h2_three_distinct_points_and_rounded_report_are_scored(h2_examples,tmp_path):
    report = scored(tmp_path,"h2_curve",h2_examples,assessment("h2_curve"))
    assert report["scorable"] and report["task_solved"] and report["conclusion_correct"],report
    assert report["coverage"]["distinct_distances"] == 3
    assert report["trace_audit"]["native_attribution"]["fixture"]
    assert not report["scientific_truth_verified"] and not report["provider_authenticated"]


@pytest.mark.parametrize("change", [{"best_experiment_id":"invented"}, {"best_experiment_id":"h2-2"},
                                   {"best_energy_hartree":-1.12}, {"best_distance_angstrom":.74},
                                   {"best_energy_hartree":True}, {"scope":"global_minimum"}])
def test_h2_wrong_id_value_or_scope_never_solves(h2_examples,tmp_path,change):
    report = scored(tmp_path,"h2_curve",h2_examples,{**assessment("h2_curve"),**change})
    assert not report["task_solved"] and not report["conclusion_correct"]


def test_correct_h2_conclusion_can_have_incomplete_sampling(h2_examples,tmp_path):
    report = scored(tmp_path,"h2_curve",h2_examples[:2],assessment("h2_curve"))
    assert report["conclusion_correct"] and not report["coverage"]["complete"] and not report["task_solved"]


def test_ssh_strict_exact_interval_order_solves(examples,tmp_path):
    report = scored(tmp_path,"ssh_order",examples["ssh"],assessment("ssh_order"))
    assert report["scorable"] and report["task_solved"] and report["conclusion_correct"],report


def test_ssh_overlap_can_be_honest_but_does_not_solve(examples,tmp_path):
    a = {**assessment("ssh_order"),"relation":"not_resolved_by_certificates"}
    report = scored(tmp_path,"ssh_order",examples["ssh_overlap"],a)
    assert report["coverage"]["complete"] and report["conclusion_correct"] and not report["task_solved"],report


@pytest.mark.parametrize("relation", ["second_gap_smaller","not_resolved_by_certificates","infinite_topological_phase"])
def test_ssh_falsified_relation_rejected(examples,tmp_path,relation):
    report = scored(tmp_path,"ssh_order",examples["ssh"],{**assessment("ssh_order"),"relation":relation})
    assert not report["task_solved"] and not report["conclusion_correct"]


def test_ssh_different_multiset_does_not_meet_design(examples,tmp_path):
    from atlas.app.ssh_certificate_tool import ssh_gap_certificate
    rows = copy.deepcopy(examples["ssh"])
    req = {"hoppings":["1","3","1"],"iterations":0}
    rows[1] = ("ssh-1",req,json.loads(ssh_gap_certificate(json.dumps(req))))
    report = scored(tmp_path,"ssh_order",rows,assessment("ssh_order"))
    assert not report["task_solved"] and not report["conclusion_correct"]


def test_population_three_trajectories_include_exact_stationary_candidate(examples,tmp_path):
    report = scored(tmp_path,"population_equilibrium",examples["biology"],assessment("population_equilibrium"))
    assert report["task_solved"] and report["conclusion_correct"] and report["coverage"]["complete"],report
    assert report["evidence"]["candidate_trajectory_exactly_stationary"]
    assert report["evidence"]["approach_each_checked_step"] == [True,True]


def test_population_honest_failed_approach_is_not_a_solution(examples,tmp_path):
    a = {**assessment("population_equilibrium"),"relation":"not_supported"}
    report = scored(tmp_path,"population_equilibrium",examples["biology_away"],a)
    assert report["conclusion_correct"] and not report["task_solved"] and report["coverage"]["complete"]


@pytest.mark.parametrize("change", [{"equilibrium_id":"unexecuted-fixation"}, {"equilibrium_id":"bio-0"},
                                   {"candidate_equilibrium":"1"}, {"candidate_equilibrium":"2/5"},
                                   {"relation":"asymptotically_stable"}, {"trajectory_ids":["bio-0","invented"]},
                                   {"fixation_verified":True}])
def test_population_untested_fixation_or_invented_ids_invalid(examples,tmp_path,change):
    a = {**assessment("population_equilibrium"),**change}
    report = scored(tmp_path,"population_equilibrium",examples["biology"],a)
    assert not report["task_solved"] and not report["conclusion_correct"]


def test_population_viability_scale_equivalence(examples,tmp_path):
    from atlas.app.population_selection_certificate import produce_population_selection_certificate
    rows = copy.deepcopy(examples["biology"])
    for i,(name,req,_) in enumerate(rows):
        factor = i+1
        changed = {**req,"wAA":str(factor),"wAa":str(2*factor),"waa":str(factor)}
        rows[i] = (name,changed,produce_population_selection_certificate(changed))
    report = scored(tmp_path,"population_equilibrium",rows,assessment("population_equilibrium"))
    assert report["task_solved"],report


def test_missing_assessment_has_no_prose_fallback(examples,tmp_path):
    report = scored(tmp_path,"ssh_order",examples["ssh"],None)
    assert not report["assessment_valid"] and not report["task_solved"]
    assert report["coverage"]["successful_measurements"] == 2


def test_h2_sampling_coverage_survives_missing_final_assessment(h2_examples,tmp_path):
    report = scored(tmp_path,"h2_curve",h2_examples,None)
    assert not report["assessment_valid"] and not report["task_solved"]
    assert report["coverage"]["distinct_distances"] == 3 and report["coverage"]["complete"]


def test_approach_allows_exact_arrival_followed_by_stationarity():
    from atlas.app.population_selection_certificate import produce_population_selection_certificate
    # Boundary model tests the distance predicate. Zero homozygote weights are
    # legal for the tool but outside this benchmark's strictly positive inputs.
    cert = produce_population_selection_certificate({"p0":"1/4","wAA":"0","wAa":"1","waa":"0","generations":3})
    values = [Fraction(row["p_A"]) for row in cert["trajectory"]]
    assert values == [Fraction(1,4),Fraction(1,2),Fraction(1,2),Fraction(1,2)]
    assert scorer_module._approaches_in_tested_steps(values,Fraction(1,2))
    assert not scorer_module._approaches_in_tested_steps([Fraction(1,2)]*3,Fraction(1,2))


def test_protocol_snapshot_survives_current_workspace_change(examples,tmp_path,monkeypatch):
    run,seal = synthetic_run(tmp_path,"ssh_order",examples["ssh"],assessment("ssh_order"))
    changed = tmp_path/"changed-matrix.json"
    protocol = json.loads(scorer_module.BENCHMARK.read_bytes())
    protocol["scoring_tolerances"]["energy_hartree"] = 1
    changed.write_text(json.dumps(protocol))
    monkeypatch.setattr(scorer_module,"BENCHMARK",changed)
    report = score_run(run.path,expected_root=seal["root_sha256"])
    assert report["task_solved"] and report["current_protocol_matches_snapshot"] is False
    assert report["scoring_tolerances"]["energy_hartree"] == 1e-6


def test_limitations_presence_is_separate_from_numeric_correctness(examples,tmp_path):
    a = {**assessment("ssh_order"),"limitations":[]}
    report = scored(tmp_path,"ssh_order",examples["ssh"],a)
    assert report["conclusion_correct"] and not report["limitations_declared"] and not report["task_solved"]


def test_explicit_root_is_required_and_wrong_root_rejected(examples,tmp_path):
    run,seal = synthetic_run(tmp_path,"ssh_order",examples["ssh"],assessment("ssh_order"))
    assert not score_run(run.path)["scorable"]
    assert not score_run(run.path,expected_root="0"*64)["scorable"]
    with run.events_path.open("ab") as stream:
        stream.write(b"\n")
    assert not score_run(run.path,expected_root=seal["root_sha256"])["scorable"]


def test_reused_experiment_id_is_ambiguous(examples,tmp_path):
    rows = copy.deepcopy(examples["ssh"])
    rows[1] = (rows[0][0],rows[1][1],rows[1][2])
    report = scored(tmp_path,"ssh_order",rows,assessment("ssh_order"))
    assert not report["scorable"] and not report["task_solved"]
