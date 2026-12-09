"""OCSM classes of the THI."""

from typing import List, Optional

from pydantic import Field
from src.ocsm.base import Observation, Result


class THIResult(Result):
    """A THI value."""
    hasValue: float
    unit: Optional[str] = None


class THIObservation(Observation):
    """A THI observation."""
    type: List[str] = Field(["Observation", "THI"], alias="@type")
    hasResult: THIResult

