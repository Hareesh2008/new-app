"""Shared abstract base interface and result container for all agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class AgentResult:
    """Standardised output returned by an agent execution."""

    agent_name: str
    success: bool
    score: float | None = None
    data: dict[str, Any] = field(default_factory=dict)
    reason: str = ""


class BaseAgent(ABC):
    """Abstract base class defining the shared interface for all campus agents."""

    agent_name: str = "BaseAgent"

    @abstractmethod
    def run(self, **kwargs: Any) -> AgentResult:
        """Execute the agent's primary operation and return an AgentResult."""
