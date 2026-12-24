"""O2: reproducible Developer-context comparison without / with Research and the iteration summary."""

from conftest import needs_git
from test_iteration_summary import FAILING
from test_patches import _setup
from test_research import INVENTED, _run, research_reply


@needs_git
def test_context_comparison_script_measures_with_and_without(lab_home, monkeypatch, tmp_path):
    import importlib.util

    from conftest import REPO_ROOT
    settings = _setup(lab_home, {"SECURITY_REVIEW": "off", "MAX_ITERATIONS": "1"})
    _run(settings, [FAILING])  # leaves a saved iteration with failing tests
    sample = tmp_path / "sample.json"
    evidence = [{"file": "calc.py", "start_line": 1, "end_line": 1, "quote": "def add(a, b):", "claim": "real"},
                {"file": "calc.py", "start_line": 1, "end_line": 2, "quote": INVENTED, "claim": "fake"}]
    sample.write_text(research_reply(evidence=evidence), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("context_baseline", REPO_ROOT / "scripts" / "context_baseline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("AI_LAB_HOME", str(lab_home))
    result = module.compare_o2("project", 4.0, sample)
    assert result["research"]["verified_citations"] == 1 and result["research"]["rejected_citations"] == 1
    hybrid = result["developer_user_message"]["hybrid"]
    notes = result["research"]["notes_chars"]
    assert hybrid["with_research"]["delta_chars"] == notes + 2  # added in full, plus the section separator
    assert hybrid["with_summary"]["delta_chars"] == result["summary"]["context_chars"] + 2
    assert result["summary"]["raw_history_chars"] > 0
