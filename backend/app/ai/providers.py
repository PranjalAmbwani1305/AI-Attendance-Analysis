"""LLM provider abstraction (reserved).

The shipped assistant is rule-based and fully offline, so NO attendance data is sent
to any external model. If an LLM is added later, implement this interface and pass
ONLY aggregated, de-identified numbers (see docs/SECURITY.md - privacy rule)."""
from abc import ABC, abstractmethod


class LLMProvider(ABC):
    @abstractmethod
    def complete(self, prompt: str) -> str: ...
