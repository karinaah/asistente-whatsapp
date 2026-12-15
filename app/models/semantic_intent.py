from enum import Enum

from pydantic import (
    BaseModel,
    ConfigDict,
)


class SemanticIntent(str, Enum):

    conversation = "conversation"

    task_query = "task_query"
    task_creation = "task_creation"

    planning = "planning"
    replanning = "replanning"

    active_task_delay = "active_task_delay"
    remaining_minutes = "remaining_minutes"

    recommendation = "recommendation"
    learning = "learning"
    explanation = "explanation"
    follow_up = "follow_up"

    clarification = "clarification"
    cancellation = "cancellation"
    unsupported = "unsupported"


class SemanticIntentResult(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
    )

    intent: SemanticIntent