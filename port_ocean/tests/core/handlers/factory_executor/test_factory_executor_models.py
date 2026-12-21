from typing import Any

import pytest
from pydantic import ValidationError

from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor
from port_ocean.core.handlers.actions.action_input import AbstractActionInput
from port_ocean.core.handlers.factory_executor.models import FactoryExecutor
from port_ocean.core.models import IntegrationRun


class _Executor(AbstractExecutor):
    async def is_close_to_rate_limit(self, run: IntegrationRun) -> bool:
        return False

    async def get_remaining_seconds_until_rate_limit(
        self, run: IntegrationRun
    ) -> float:
        return 0

    async def execute(self, run: IntegrationRun) -> None:
        pass


class _StartInputs(AbstractActionInput):
    prompt: str
    sessionId: str | None = None
    agentId: str
    reportSessionStatus: bool = False
    model: str | None = None


class _StartExecutor(_Executor):
    ACTION_NAME = "start_session"
    ACTION_INPUTS = _StartInputs


class _ResumeExecutor(_Executor):
    ACTION_NAME = "resume_session"


class _CancelExecutor(_Executor):
    ACTION_NAME = "cancel_session"


def test_definition_names_the_actions_and_hides_factory_inputs() -> None:
    # Arrange
    executor = FactoryExecutor(
        title="Demo",
        start=_StartExecutor,
        resume=_ResumeExecutor,
        cancel=_CancelExecutor,
        pinned_inputs={"reportSessionStatus": True},
        instructions=["Report with the Port MCP"],
    )

    # Act
    definition = executor.to_definition()

    # Assert
    assert definition["actions"] == {
        "start": "start_session",
        "resume": "resume_session",
        "cancel": "cancel_session",
    }
    assert set(definition["settingsSchema"]["properties"]) == {"agentId", "model"}
    assert definition["settingsSchema"]["required"] == ["agentId"]
    assert definition["pinnedInputs"] == {"reportSessionStatus": True}
    assert definition["instructions"] == ["Report with the Port MCP"]


def test_resume_defaults_to_start_and_cancel_to_none() -> None:
    # Act
    definition = FactoryExecutor(title="Demo", start=_StartExecutor).to_definition()

    # Assert
    assert definition["actions"] == {
        "start": "start_session",
        "resume": "start_session",
        "cancel": None,
    }


def test_settings_schema_drops_required_when_nothing_is_left() -> None:
    # Arrange
    class Inputs(AbstractActionInput):
        prompt: str

    class Start(_Executor):
        ACTION_NAME = "start"
        ACTION_INPUTS = Inputs

    # Act
    schema = FactoryExecutor(title="Demo", start=Start).settings_schema()

    # Assert
    assert schema["properties"] == {}
    assert "required" not in schema


def test_settings_schema_is_an_empty_object_without_declared_inputs() -> None:
    # Act
    schema = FactoryExecutor(title="Demo", start=_ResumeExecutor).settings_schema()

    # Assert
    assert schema == {"type": "object", "properties": {}}


def test_pinned_inputs_must_be_inputs_of_the_start_action() -> None:
    # Arrange
    executor = FactoryExecutor(
        title="Demo", start=_StartExecutor, pinned_inputs={"nope": 1}
    )

    # Act / Assert
    with pytest.raises(ValueError, match="nope"):
        executor.to_definition()


@pytest.mark.parametrize("overrides", [{"unknown": 1}, {"title": None}, {"start": "x"}])
def test_rejects_invalid_fields(overrides: dict[str, Any]) -> None:
    # Arrange
    fields: dict[str, Any] = {"title": "Demo", "start": _StartExecutor, **overrides}

    # Act / Assert
    with pytest.raises(ValidationError):
        FactoryExecutor(**fields)
