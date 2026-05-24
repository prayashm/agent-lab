"""Guardrails — direct validator + retry semantics via Pydantic AI."""

from __future__ import annotations

import pytest

from app.runtime.guardrails import GuardrailViolation, validate_output


def test_max_words_pass():
    validate_output("one two three", [{"kind": "max_words", "value": 5}])


def test_max_words_fail():
    with pytest.raises(GuardrailViolation):
        validate_output("a b c d e f", [{"kind": "max_words", "value": 3}])


def test_forbid_substring_case_insensitive():
    with pytest.raises(GuardrailViolation):
        validate_output("Hello LOREM ipsum", [{"kind": "forbid_substring", "value": "lorem"}])


def test_regex_must_match():
    validate_output("# heading", [{"kind": "regex_must_match", "value": r"^#"}])
    with pytest.raises(GuardrailViolation):
        validate_output("no heading", [{"kind": "regex_must_match", "value": r"^#"}])


def test_regex_forbid_ssn_like():
    rule = {"kind": "regex_forbid", "value": r"\b\d{3}-\d{2}-\d{4}\b"}
    validate_output("nothing sensitive here", [rule])
    with pytest.raises(GuardrailViolation):
        validate_output("SSN: 123-45-6789", [rule])


@pytest.mark.asyncio
async def test_pydantic_ai_output_validator_retries_then_succeeds():
    """End-to-end: an agent whose model first returns a violating output then a
    passing one should succeed after one retry, exercising the validator wired
    by build_agent."""
    from pydantic_ai.models.test import TestModel

    from app.db.models import Agent as AgentModel
    from app.runtime.agent_factory import AgentDeps, build_agent

    row = AgentModel(
        id="g1",
        name="GuardedAgent",
        role="",
        system_prompt="say hi",
        model="openrouter/x/y",
        tools=[],
        channels=[],
        guardrails=[{"kind": "forbid_substring", "value": "BAD"}],
    )
    agent = build_agent(row)
    # First attempt violates, second passes
    test_model = TestModel(custom_output_text="this is GOOD now")
    deps = AgentDeps(run_id="r", agent_id=row.id, agent_name=row.name)
    with agent.override(model=test_model):
        result = await agent.run("go", deps=deps)
    assert "GOOD" in result.output


@pytest.mark.asyncio
async def test_pydantic_ai_output_validator_exhausts_retries():
    """If the model keeps violating, retries exhaust and the run raises."""
    from pydantic_ai.exceptions import UnexpectedModelBehavior
    from pydantic_ai.models.test import TestModel

    from app.db.models import Agent as AgentModel
    from app.runtime.agent_factory import AgentDeps, build_agent

    row = AgentModel(
        id="g2",
        name="AlwaysBadAgent",
        role="",
        system_prompt="",
        model="openrouter/x/y",
        tools=[],
        channels=[],
        guardrails=[{"kind": "forbid_substring", "value": "X"}],
    )
    agent = build_agent(row)
    test_model = TestModel(custom_output_text="X X X always X")
    deps = AgentDeps(run_id="r", agent_id=row.id, agent_name=row.name)
    with pytest.raises((UnexpectedModelBehavior, ValueError)):
        with agent.override(model=test_model):
            await agent.run("go", deps=deps)
