"""H4: stable acceptance-criterion ids and the versioned Reviewer contract (docs/REVIEW_CONTRACT.md)."""

import asyncio
import json

import pytest
from conftest import ScriptedLLM, needs_git

from ai_lab.agents import DeveloperAgent, ReviewerAgent, parse_review
from ai_lab.config import load_settings
from ai_lab.evaluation import EvaluationEngine, EvaluationInput, Status
from ai_lab.evaluation.criteria import match_criteria
from ai_lab.orchestrator import Orchestrator, StateStore
from ai_lab.orchestrator.state import RunState
from ai_lab.planning import Roadmap

# ------------------------------------------------------------------ helpers
C1, C2, C3 = "add(2, 3) returns 5", "The CLI prints the sum", "Errors exit with code 2"


def phase_criteria():
    roadmap = Roadmap.from_dict({"goal": "g", "phases": [
        {"id": "04-calc", "title": "Calc", "goal": "g", "acceptance_criteria": [C1, C2, C3]}]})
    roadmap.assign_criteria_ids()
    return roadmap.phases[0]


def review(criteria, version=2):
    data = {"approved": True, "issues": [], "criteria": criteria}
    if version is not None:
        data["review_schema_version"] = version
    return parse_review(json.dumps(data))


def requirements(phase, rev):
    data = EvaluationInput(review=rev.to_dict(),
                           acceptance_criteria=[{"id": i, "text": t} for i, t in phase.criteria()])
    return EvaluationEngine().evaluate(data).check("requirements")


def by_id(check):
    return {i["id"]: i for i in check.items}


# ------------------------------------------------------------ 1-7: matching
def test_1_matched_by_id():
    phase = phase_criteria()
    assert [cid for cid, _ in phase.criteria()] == ["phase-04-c01", "phase-04-c02", "phase-04-c03"]
    rev = review([{"id": f"phase-04-c0{n}", "met": True, "evidence": f"test_{n}"} for n in (1, 2, 3)])
    check = requirements(phase, rev)
    assert check.status == Status.PASS and {i["matched_by"] for i in check.items} == {"id"}


def test_2_reviewer_translates_the_text_but_keeps_the_id():
    phase = phase_criteria()
    rev = review([{"id": "phase-04-c01", "criterion": "add(2, 3) devuelve 5", "met": "sí", "evidence": "test_add"},
                  {"id": "phase-04-c02", "criterion": "La CLI imprime la suma", "met": True, "evidence": "test_cli"},
                  {"id": "phase-04-c03", "criterion": "Los errores salen con código 2", "met": True, "evidence": "t"}])
    assert requirements(phase, rev).status == Status.PASS


def test_3_unrecognized_id_falls_back_to_text_and_it_is_recorded():
    phase = phase_criteria()
    rev = review([{"id": "phase-04-c01", "met": True, "evidence": "e1"},
                  {"id": "c2", "criterion": C2, "met": True, "evidence": "e2"},        # wrong id, same text
                  {"id": "phase-04-c03", "met": True, "evidence": "e3"}])
    check = requirements(phase, rev)
    assert check.status == Status.PASS and by_id(check)["phase-04-c02"]["matched_by"] == "text"
    assert "phase-04-c02: not matched by id; matched by normalized text" in check.detail
    assert "id the phase does not have: 'c2'" in check.detail


def test_4_legacy_text_fallback_normalizes_case_accents_quotes_and_spacing():
    phase = phase_criteria()
    rev = review([{"criterion": "  `ADD(2, 3)` returns 5. ", "met": True, "evidence": "e1"},
                  {"criterion": "the cli   prints the SUM", "met": True, "evidence": "e2"},
                  {"criterion": "Errors exit with code 2", "met": True, "evidence": "e3"}], version=None)
    check = requirements(phase, rev)
    assert check.status == Status.PASS and {i["matched_by"] for i in check.items} == {"text"}
    items, _ = match_criteria([("x", "Configuración: añadir")], {"criteria": [{"criterion": "configuracion: AÑADIR"}]})
    assert items[0]["matched_by"] == "text"


def test_5_and_7_unmatchable_criterion_is_unavailable_never_pass():
    phase = phase_criteria()
    rev = review([{"id": "phase-04-c01", "met": True, "evidence": "e1"},
                  {"id": "phase-04-c02", "met": True, "evidence": "e2"},
                  {"id": "zzz", "criterion": "something completely different", "met": True, "evidence": "e3"}])
    check = requirements(phase, rev)
    item = by_id(check)["phase-04-c03"]
    assert item["status"] == "UNAVAILABLE" and item["matched_by"] is None
    assert check.status == Status.UNAVAILABLE  # never PASS, even though every reviewer entry said met


PLAN_03 = [
    ("Las funciones puras de fecha en JS (cálculo de la cuadrícula mensual empezando en lunes, días de la semana, "
     "rango visible) tienen tests automatizados que pasan, incluidos cambios de año y febrero bisiesto."),
    ("La función de render usa textContent o escapa el contenido; un test verifica que el título "
     "`<img src=x onerror=alert(1)>` se muestra como texto literal."),
    ("Al cargar la vista, el frontend pide GET /api/events solo con el rango visible (verificable en un test del "
     "módulo de API con fetch simulado)."),
    ("Manualmente: se puede cambiar entre mes, semana y día, navegar con anterior/siguiente/hoy, y crear, editar y "
     "borrar un evento desde el modal; los cambios se reflejan sin recargar."),
]
# The real reviewer reply of projecto_prueba iteration 4: criterion 1 came back reworded ("cálculo de la" dropped).
REVIEW_03 = [PLAN_03[0].replace("cálculo de la cuadrícula", "cuadrícula"), *PLAN_03[1:]]


def test_6_real_projecto_prueba_case():
    roadmap = Roadmap.from_dict({"goal": "g", "phases": [
        {"id": "03-interfaz-de-calendario", "title": "UI", "goal": "g", "acceptance_criteria": PLAN_03}]})
    roadmap.assign_criteria_ids()
    phase = roadmap.phases[0]
    legacy = review([{"criterion": t, "met": True, "evidence": f"e{n}"} for n, t in enumerate(REVIEW_03)], None)
    check = requirements(phase, legacy)
    assert [i["status"] for i in check.items] == ["UNAVAILABLE", "PASS", "PASS", "PASS"]  # today: 3 of 4
    assert check.status == Status.UNAVAILABLE  # the reworded one is not silently accepted
    with_ids = review([{"id": cid, "criterion": t, "met": True, "evidence": f"e{n}"}
                       for n, ((cid, _), t) in enumerate(zip(phase.criteria(), REVIEW_03, strict=True))])
    assert requirements(phase, with_ids).status == Status.PASS  # with ids: 4 of 4


# ------------------------------------------------------- 9-11: stability
def test_9_inserting_a_criterion_keeps_existing_ids():
    phase = phase_criteria()
    before = dict(phase.criteria())
    data = phase.to_dict()
    data["acceptance_criteria"].insert(1, {"text": "new criterion in the middle"})  # hand edit of roadmap.json
    edited = Roadmap.from_dict({"goal": "g", "phases": [data]})
    assert edited.assign_criteria_ids() == ["phase-04-c04"]
    after = dict(edited.phases[0].criteria())
    assert {cid: after[cid] for cid in before} == before and after["phase-04-c04"] == "new criterion in the middle"


def test_10_editing_text_or_reordering_keeps_ids():
    phase = phase_criteria()
    data = phase.to_dict()
    data["acceptance_criteria"].reverse()
    data["acceptance_criteria"][0]["text"] = "Errors exit with code 2 and print a message"
    edited = Roadmap.from_dict({"goal": "g", "phases": [data]})
    assert edited.assign_criteria_ids() == []
    assert edited.phases[0].criteria() == [("phase-04-c03", "Errors exit with code 2 and print a message"),
                                           ("phase-04-c02", C2), ("phase-04-c01", C1)]


def test_11_a_deleted_id_is_never_reused():
    phase = phase_criteria()
    data = phase.to_dict()
    del data["acceptance_criteria"][2]  # phase-04-c03 removed
    data["acceptance_criteria"].append({"text": "replacement"})
    edited = Roadmap.from_dict({"goal": "g", "phases": [data]})
    assert edited.assign_criteria_ids() == ["phase-04-c04"]  # not c03
    # Even when the removed id was the highest one: the persisted counter only grows.
    assert edited.phases[0].criteria_seq == 4
    duplicate = edited.phases[0].to_dict()
    duplicate["acceptance_criteria"].append(dict(duplicate["acceptance_criteria"][0]))  # copy-pasted with its id
    again = Roadmap.from_dict({"goal": "g", "phases": [duplicate]})
    assert again.assign_criteria_ids() == ["phase-04-c05"]


# --------------------------------------------------- 12-13: schema version
def test_12_reply_without_schema_version_goes_through_the_legacy_adapter():
    phase = phase_criteria()
    translated = [{"id": "phase-04-c01", "criterion": "add(2, 3) devuelve 5", "met": True, "evidence": "e"}]
    rev = review(translated, version=None)
    assert rev.schema_version is None
    items, notes = match_criteria(phase.criteria(), rev.to_dict())
    assert items[0]["matched_by"] is None and notes == []  # legacy: text only, ids are not trusted
    assert requirements(phase, review(translated)).items[0]["matched_by"] == "id"  # same reply as v2


def test_13_unknown_schema_version_is_recorded_and_treated_as_legacy():
    phase = phase_criteria()
    rev = review([{"id": "phase-04-c01", "criterion": C1, "met": True, "evidence": "e"}], version=7)
    assert rev.schema_version == 7
    check = requirements(phase, rev)
    assert "unknown review_schema_version 7: treated as legacy" in check.detail
    assert by_id(check)["phase-04-c01"]["matched_by"] == "text"
    assert review([], version="2").schema_version == 2 and review([], version="v9").schema_version == "v9"


# ------------------------------------------ 8: old states, crash, persistence
OLD_ROADMAP = {"goal": "calc", "summary": "", "requirements": [], "planned_by": "planner", "phases": [
    {"id": "01-calc", "title": "Calc", "goal": "calc", "requirements": [], "acceptance_criteria": [C1, C2],
     "tasks": [], "status": "pending", "iterations": 0, "verification": "", "evaluation": None}]}


def _old_state(settings):
    state = RunState(run_id="run_old", goal="calc", mode="autonomous", status="planned", roadmap=OLD_ROADMAP)
    StateStore(settings.state_dir).save(state)
    return state


def test_8_old_state_without_ids_loads_and_a_crash_before_saving_cannot_change_the_ids(lab_home):
    settings = load_settings(lab_home, mode="autonomous")
    store = StateStore(settings.state_dir)
    _old_state(settings)
    orch = Orchestrator(settings, out=lambda _: None)
    orch.prepare("run_old")

    loaded = store.load()
    roadmap = Roadmap.from_dict(loaded.roadmap)  # old format still loads
    real_save = orch.store.save

    def crash(_state):
        raise OSError("simulated crash between assignment and save")
    orch.store.save = crash
    with pytest.raises(OSError):
        orch._ensure_criteria_ids(loaded, roadmap)
    in_memory = roadmap.phases[0].criteria()
    assert "phase-01-c01" not in json.dumps(store.load().roadmap)  # nothing was persisted...

    orch.store.save = real_save
    reloaded = store.load()
    roadmap2 = Roadmap.from_dict(reloaded.roadmap)
    orch._ensure_criteria_ids(reloaded, roadmap2)
    assert roadmap2.phases[0].criteria() == in_memory  # ...and the next run assigns exactly the same ids
    persisted = Roadmap.from_dict(store.load().roadmap)
    assert persisted.phases[0].criteria() == in_memory and persisted.phases[0].criteria_seq == 2
    assert persisted.assign_criteria_ids() == []  # assigned once


class StateSpyLLM(ScriptedLLM):
    """Reviewer that records what is on disk at the moment it is called."""

    def __init__(self, replies, store):
        super().__init__(replies)
        self.store, self.seen = store, []

    async def generate(self, messages, system=None, json_mode=False):
        self.seen.append(json.dumps(self.store.load().roadmap))
        return await super().generate(messages, system, json_mode)


DEV = """SUMMARY: calc
<<<FILE: calc.py
def add(a, b):
    return a + b
FILE>>>
<<<FILE: test_calc.py
from calc import add

def test_add():
    assert add(2, 3) == 5
FILE>>>
"""


@needs_git
def test_8_ids_are_persisted_before_the_reviewer_runs_and_travel_to_it(lab_home):
    settings = load_settings(lab_home, mode="autonomous", overrides={"SECURITY_REVIEW": "off"})
    _old_state(settings)
    approve = json.dumps({"review_schema_version": 2, "approved": True, "score": 9, "summary": "ok", "issues": [],
                          "criteria": [{"id": "phase-01-c01", "met": True, "evidence": "test_add"},
                                       {"id": "phase-01-c02", "met": True, "evidence": "calc.py"}]})
    reviewer_llm = StateSpyLLM([approve], StateStore(settings.state_dir))
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([DEV])),
                        reviewer=ReviewerAgent(reviewer_llm), out=lambda _: None)
    state = asyncio.run(orch.run())
    assert state.status == "completed", state.stop_reason
    assert "phase-01-c01" in reviewer_llm.seen[0]  # already on disk when the reviewer was called
    prompt = reviewer_llm.calls[0]["messages"][0]["content"]
    assert f"- [phase-01-c01] {C1}" in prompt and '"review_schema_version": 2' in reviewer_llm.calls[0]["system"]
    it = state.iterations[0]
    assert it["review"]["schema_version"] == 2 and it["review"]["criteria"][0]["criterion"] == C1  # text filled in
    items = {i["id"]: i for i in it["evaluation"]["checks"][0]["items"]}
    assert items["phase-01-c01"]["status"] == "PASS" and items["phase-01-c01"]["matched_by"] == "id"
    verification = (settings.workspace / ".project" / "phases" / "01-calc" / "VERIFICATION.md").read_text("utf-8")
    assert f"- [x] [phase-01-c01] {C1} - evidence: test_add" in verification
    roadmap_json = json.loads((settings.workspace / ".project" / "roadmap.json").read_text("utf-8"))
    assert roadmap_json["phases"][0]["acceptance_criteria"][0] == {"id": "phase-01-c01", "text": C1}


@needs_git
def test_13_unknown_version_during_a_run_is_logged_and_the_run_continues(lab_home):
    settings = load_settings(lab_home, mode="autonomous", overrides={"SECURITY_REVIEW": "off"})
    _old_state(settings)
    reply = json.dumps({"review_schema_version": 99, "approved": True, "score": 9, "summary": "ok", "issues": [],
                        "criteria": [{"criterion": C1, "met": True, "evidence": "test_add"},
                                     {"criterion": C2, "met": True, "evidence": "calc.py"}]})
    lines = []
    orch = Orchestrator(settings, developer=DeveloperAgent(ScriptedLLM([DEV])),
                        reviewer=ReviewerAgent(ScriptedLLM([reply])), out=lines.append)
    state = asyncio.run(orch.run())
    assert state.status == "completed", state.stop_reason
    assert any("unknown review_schema_version 99" in line for line in lines)
    events = "\n".join(p.read_text(encoding="utf-8") for p in settings.logs_dir.rglob("*.log"))
    assert "review_schema_unknown" in events
