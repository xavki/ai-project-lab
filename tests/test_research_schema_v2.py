"""H8.5/H8.6: the Research prompt shows the full v2 structure; the validator is exactly as strict as before.

H7: qwen2.5-coder:7b failed 5/5 replies: the instructions showed `"observed": {}` and `"inferred": {}` (empty
objects) while the prose described sub-keys; the model answered `inferred` as a list or left keys out."""

import json
import re

import pytest

from ai_lab.capabilities.research import (
    INFERRED_KEYS,
    OBSERVED_KEYS,
    RESEARCH_SCHEMA,
    SYSTEM,
)
from ai_lab.errors import AgentOutputError


def full(**over):
    data = {"schema_version": 2, "summary": "s",
            "observed": {"files": ["a.py"], "symbols": [], "dependencies": [], "architecture": [], "evidence": []},
            "inferred": {"architecture": [], "dependencies": [], "risks": ["r"]},
            "unknown": ["u"], "questions": []}
    data.update(over)
    return json.dumps(data)


def instructions_example() -> dict:
    text = RESEARCH_SCHEMA.instructions()
    return json.loads(text[text.index("{"):])


def test_instructions_show_every_nested_key_not_empty_objects():
    example = instructions_example()
    assert example["schema_version"] == 2
    assert list(example["observed"]) == list(OBSERVED_KEYS) and list(example["inferred"]) == list(INFERRED_KEYS)
    assert all(v == [] for v in [*example["observed"].values(), *example["inferred"].values()])
    assert example["unknown"] == [] and example["questions"] == []
    assert '"observed": {}' not in RESEARCH_SCHEMA.instructions() and '"inferred": {}' not in SYSTEM


def test_the_example_itself_is_a_valid_reply():
    assert RESEARCH_SCHEMA.parse(json.dumps(instructions_example()))["schema_version"] == 2


def test_complete_schema_with_nested_fields_and_empty_arrays():
    data = RESEARCH_SCHEMA.parse(full())
    assert data["observed"]["files"] == ["a.py"] and data["inferred"]["architecture"] == []


@pytest.mark.parametrize(("reply", "why"), [
    (full(observed={}), "missing observed."),                                       # the model copies `{}`
    (full(inferred={}), "missing inferred."),
    (full(inferred=["a list instead of an object"]), "wrong type for ['inferred']"),  # the H7 failure
    (full(observed={"files": "a.py", "symbols": [], "dependencies": [], "architecture": [], "evidence": []}),
     "wrong type for observed.['files']"),
    (full(unknown="nothing"), "wrong type for ['unknown']"),
    (json.dumps({"schema_version": 2, "summary": "s"}), "missing"),                 # valid JSON, wrong structure
    (json.dumps({k: v for k, v in json.loads(full()).items() if k != "questions"}), "missing ['questions']"),
    (full(schema_version=1), "schema_version"),                                     # v1 is never accepted
    (full(schema_version=3), "schema_version"),                                     # unknown version
    (full(schema_version="2"), "schema_version"),
    ("not json at all", "no JSON object"),
])
def test_invalid_replies_are_rejected_whole_never_coerced(reply, why):
    with pytest.raises(AgentOutputError, match=re.escape(why)):
        RESEARCH_SCHEMA.parse(reply)


def test_other_workers_keep_their_flat_instructions():
    from ai_lab.capabilities.summary import SUMMARY_SCHEMA
    example = json.loads(SUMMARY_SCHEMA.instructions()[SUMMARY_SCHEMA.instructions().index("{"):])
    assert example == {"schema_version": 2, "summary": "", "what_changed": [], "problems_observed": [],
                       "resolved": [], "next_steps": []}


# ------------------------------------------------- H8 review: tests A and B
def test_A_the_prompt_example_passes_the_strict_validator():
    """prompt example -> strict validator -> VALID (the exact JSON the model is shown)."""
    text = RESEARCH_SCHEMA.instructions()
    shown = text[text.index("{"):]
    data = RESEARCH_SCHEMA.parse(shown)
    assert data == {"schema_version": 2, **RESEARCH_SCHEMA.example}


# The illustrative references the Research prompt itself uses (SYSTEM): a model that copies them must not
# turn them into observations of a project that does not contain them.
EXAMPLE_FILE = "src/app.py"
EXAMPLE_SYMBOL = {"symbol": "AuthService", "file": "src/auth/service.py", "kind": "class"}
EXAMPLE_RELATION = {"from": "a.py", "to": "b.py", "relation": "imports"}
EXAMPLE_CITATION = {"file": "path", "start_line": 12, "end_line": 14, "quote": "exact text from those lines",
                    "claim": "why it matters"}
EXAMPLE_UNKNOWN = "Could not determine whether Redis is used."


def test_B_copied_example_references_are_rejected_never_observed(tmp_path):
    """copied example references -> workspace verification -> rejected / unknown -> never OBSERVED."""
    from ai_lab.capabilities.research import render
    from ai_lab.execution import Workspace

    for fragment in ('"src/app.py"', '"AuthService"', '"src/auth/service.py"', '"from": "a.py"', '"to": "b.py"',
                     '"file": "path"', '"exact text from those lines"', EXAMPLE_UNKNOWN):
        assert fragment in SYSTEM  # the test follows the prompt: if the examples change, update it
    ws = Workspace(tmp_path)
    ws.write_file("calc.py", "def add(a, b):\n    return a + b\n")
    copied = json.loads(full(observed={"files": [EXAMPLE_FILE], "symbols": [EXAMPLE_SYMBOL],
                                       "dependencies": ["requests"], "architecture": [EXAMPLE_RELATION],
                                       "evidence": [EXAMPLE_CITATION]},
                             inferred={"architecture": ["src/app.py wires AuthService"], "dependencies": [],
                                       "risks": []},
                             unknown=[EXAMPLE_UNKNOWN]))
    notes = render(ws, RESEARCH_SCHEMA.parse(json.dumps(copied)))
    assert notes.observed == []                                              # never OBSERVED
    kinds = sorted(r["kind"] for r in notes.rejected)
    assert kinds == ["architecture", "citation", "dependency", "file", "relation", "symbol"]
    observed_block = notes.text.split("OBSERVED")[1].split("INFERRED")[0] if "INFERRED" in notes.text else notes.text
    for ref in (EXAMPLE_FILE, "AuthService", "src/auth/service.py", "a.py", "exact text from those lines"):
        assert ref not in observed_block and ref not in notes.text            # not even withheld by name
    assert EXAMPLE_UNKNOWN in notes.unknown and "`requests` is used" in " ".join(notes.unknown)
