"""Runner-agnostic operator prompt surface."""

from testerkit.prompts.core import (
    NO_STAND_IN,
    PromptCancelledError,
    PromptHandler,
    PromptUnavailableError,
    ask,
    auto_answer,
    auto_confirm_active,
    current_stand_in,
    current_suggestions,
    get_prompt_handler,
    record_answer,
    set_prompt_handler,
)

__all__ = [
    "NO_STAND_IN",
    "PromptCancelledError",
    "PromptHandler",
    "PromptUnavailableError",
    "ask",
    "auto_answer",
    "auto_confirm_active",
    "current_stand_in",
    "current_suggestions",
    "get_prompt_handler",
    "record_answer",
    "set_prompt_handler",
]
