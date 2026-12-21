"""The contract an integration publishes to run as a factory executor.

The factory runs every integration executor the same way, through the
integration's own actions, so the contract only names those actions and the few
things the factory cannot infer.

Action I/O convention:
    - start / resume receive the stage ``executor_settings``, the ``prompt``, and
      the ``sessionId`` when resuming. They return ``sessionId`` and ``url``.
    - cancel receives ``sessionId``.
    - The agent / agent session catalog entities come from what the actions
      register (see ``agent_links``), as decided by the integration's mapping.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from port_ocean.core.handlers.actions.abstract_executor import AbstractExecutor

# Action inputs the factory always fills itself, so they are not stage settings.
FACTORY_INPUTS = ("prompt", "sessionId")


class FactoryExecutor(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True, extra="forbid")

    title: str
    start: type[AbstractExecutor]
    # None: ``start`` is called again with ``sessionId``.
    resume: type[AbstractExecutor] | None = None
    # None: the factory cancels the workflow run only.
    cancel: type[AbstractExecutor] | None = None
    # Action inputs always sent and hidden from the stage settings.
    pinned_inputs: dict[str, Any] = Field(default_factory=dict)
    # Extra guidance appended to the agent's report instructions.
    instructions: list[str] = Field(default_factory=list)

    @property
    def executors(self) -> list[type[AbstractExecutor]]:
        return [
            executor
            for executor in (self.start, self.resume, self.cancel)
            if executor is not None
        ]

    def settings_schema(self) -> dict[str, Any]:
        """The start action's input schema without the factory-filled inputs."""
        inputs = self.start.ACTION_INPUTS
        schema: dict[str, Any] = (
            inputs.model_json_schema() if inputs else {"type": "object"}
        )
        properties = schema.get("properties", {})
        if unknown := set(self.pinned_inputs) - set(properties):
            raise ValueError(
                f"Pinned inputs {sorted(unknown)} are not inputs of action "
                f"'{self.start.ACTION_NAME}'"
            )
        hidden = {*FACTORY_INPUTS, *self.pinned_inputs}
        schema["properties"] = {
            name: value for name, value in properties.items() if name not in hidden
        }
        required = [name for name in schema.get("required", []) if name not in hidden]
        if required:
            schema["required"] = required
        else:
            schema.pop("required", None)
        return schema

    def to_definition(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "actions": {
                "start": self.start.ACTION_NAME,
                "resume": (self.resume or self.start).ACTION_NAME,
                "cancel": self.cancel.ACTION_NAME if self.cancel else None,
            },
            "settingsSchema": self.settings_schema(),
            "pinnedInputs": self.pinned_inputs,
            "instructions": self.instructions,
        }
