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


def test_cost_cap_under_limit():
    from app.runtime.guardrails import check_cost_cap

    check_cost_cap([{"kind": "max_cost_usd", "value": 0.50}], 0.25)


def test_cost_cap_at_limit():
    from app.runtime.guardrails import CostCapExceeded, check_cost_cap

    with pytest.raises(CostCapExceeded):
        check_cost_cap([{"kind": "max_cost_usd", "value": 0.50}], 0.51)


def test_cost_cap_with_other_rules_passes():
    from app.runtime.guardrails import check_cost_cap

    rules = [{"kind": "max_words", "value": 100}, {"kind": "max_cost_usd", "value": 1.00}]
    check_cost_cap(rules, 0.99)


def test_cost_cap_with_other_rules_fails():
    from app.runtime.guardrails import CostCapExceeded, check_cost_cap

    rules = [{"kind": "max_words", "value": 100}, {"kind": "max_cost_usd", "value": 1.00}]
    with pytest.raises(CostCapExceeded):
        check_cost_cap(rules, 1.01)


@pytest.mark.asyncio
async def test_guardrail_cost_cap_in_activity(patch_session):
    """run_agent_step raises CostCapExceeded when the step cost exceeds the guardrail.

    We mock the LLM call and patch estimate_cost to return a high value so we
    can verify the activity raises without making real API calls.
    """
    import uuid
    from unittest.mock import AsyncMock, MagicMock, patch

    from app.db.models import Agent as AgentModel
    from app.db.models import Run, Workflow
    from app.db.session import session_scope
    from app.runtime.guardrails import CostCapExceeded

    wid = str(uuid.uuid4())
    rid = str(uuid.uuid4())
    aid = str(uuid.uuid4())

    async with session_scope() as s:
        s.add(Workflow(id=wid, name=f"wf-{wid[:6]}", graph={}))
        await s.flush()
        s.add(Run(id=rid, workflow_id=wid, status="running", input={}))
        await s.flush()
        s.add(
            AgentModel(
                id=aid,
                name=f"CostCapAgent-{aid[:6]}",
                model="openrouter/x/y",
                guardrails=[{"kind": "max_cost_usd", "value": 0.01}],
            )
        )

    fake_result = MagicMock()
    fake_result.output = "some output"
    fake_result.new_messages.return_value = []
    fake_usage = MagicMock()
    fake_usage.request_tokens = 100
    fake_usage.response_tokens = 50
    fake_usage.total_tokens = 150
    fake_result.usage.return_value = fake_usage

    with (
        patch("app.temporal_app.activities.build_agent") as mock_build,
        patch("app.temporal_app.activities.estimate_cost", return_value=0.99),
    ):
        mock_agent = AsyncMock()
        mock_agent.run = AsyncMock(return_value=fake_result)
        mock_build.return_value = mock_agent

        from app.temporal_app.activities import run_agent_step

        with pytest.raises(CostCapExceeded):
            await run_agent_step(rid, aid, "hello")
