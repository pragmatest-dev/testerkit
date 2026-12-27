"""Runner-agnostic operator prompt surface."""

from testerkit.prompts.core import (
    NO_AUTO_ANSWER,
    PromptCancelledError,
    PromptHandler,
    PromptUnavailableError,
    UnansweredInCIError,
    ask,
    auto_answer,
    auto_answers_active,
    current_suggestions,
    get_prompt_handler,
    record_answer,
    set_prompt_handler,
)

__all__ = [
    "NO_AUTO_ANSWER",
    "PromptCancelledError",
    "PromptHandler",
    "PromptUnavailableError",
    "UnansweredInCIError",
    "ask",
    "auto_answer",
    "auto_answers_active",
    "current_suggestions",
    "get_prompt_handler",
    "record_answer",
    "set_prompt_handler",
]
