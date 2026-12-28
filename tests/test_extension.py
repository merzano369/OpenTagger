"""Новий крок конвеєра — це новий клас і один рядок у списку, без змін в інших."""

from __future__ import annotations

from dataclasses import replace

from opentagger.core.control import JobControl
from opentagger.core.pipeline import Phase, Pipeline, Step
from opentagger.core.service import OpenTagger
from opentagger.db.plan import PlanStore
from tests.library import Library


class ShoutStep:
    name = "shout"
    phase = Phase.ARRANGE

    def run(self, plan: PlanStore, control: JobControl) -> None:
        for items in plan.batches():
            for item in items:
                item.tags = replace(item.tags, title=item.tags.title.upper())
            plan.save(items)


def test_new_step_works_with_existing_ones(library: Library) -> None:
    library.add("a.mp3", "Snow", "Anna Lind")
    app: OpenTagger = library.app
    with app._client() as client:
        steps: list[Step] = [*app._pipeline(library.root, client)._steps]
        steps.insert(-1, ShoutStep())
        pipeline = Pipeline(app.plan, steps)
        pipeline.run(JobControl())
        [item] = app.plan.get(app.plan.ids())
        assert item.target == library.root / "Singles" / "Anna Lind - SNOW.mp3"
        pipeline.rearrange(JobControl())
        assert app.plan.get(app.plan.ids()) == [item]
    assert app.apply(JobControl()).errors == []
    assert (library.root / "Singles" / "Anna Lind - SNOW.mp3").exists()
