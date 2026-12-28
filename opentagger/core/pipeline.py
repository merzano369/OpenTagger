"""Конвеєр: послідовність незалежних кроків над планом змін."""

from __future__ import annotations

from collections.abc import Sequence
from enum import Enum
from typing import Protocol

from opentagger.core.control import JobControl
from opentagger.db.plan import PlanStore


class Phase(Enum):
    """Розкладку перераховують після кожного ручного вибору, аналіз — лише під час сканування."""

    ANALYSE = 1
    ARRANGE = 2


class Step(Protocol):
    """Крок конвеєра. Читає план, змінює рядки й зберігає їх."""

    @property
    def name(self) -> str: ...

    @property
    def phase(self) -> Phase: ...

    def run(self, plan: PlanStore, control: JobControl) -> None: ...


class Pipeline:
    """Виконує кроки в заданому порядку."""

    def __init__(self, plan: PlanStore, steps: Sequence[Step]) -> None:
        self._plan = plan
        self._steps = steps

    def run(self, control: JobControl) -> None:
        """Повний прохід: аналіз і розкладка."""
        self._run(Phase.ANALYSE, control)
        self._plan.remember_analysis()
        self._run(Phase.ARRANGE, control)

    def rearrange(self, control: JobControl) -> None:
        """Перерахувати лише розкладку."""
        self._plan.reset_arrangement()
        self._run(Phase.ARRANGE, control)

    def _run(self, phase: Phase, control: JobControl) -> None:
        for step in self._steps:
            if step.phase is phase:
                control.step(step.name)
                step.run(self._plan, control)
