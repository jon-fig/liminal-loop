from itertools import combinations
import pytest
from liminal_loop.llm.settings import Settings
from liminal_loop.simulation.engine import Engine


@pytest.mark.parametrize("names", [s for n in (1, 2, 3) for s in combinations(("jay","mark","stan"), n)])
def test_selected_world_and_escape(names):
    settings = Settings.load(environ={"ACTIVE_AGENTS": ",".join(names), "CONTROLLER_MODE":"deterministic"})
    e = Engine(active_agents=settings.active_agents)
    assert tuple(e.positions) == e.scheduler.order == names
    inactive = e.roster.keys() - names
    for a in inactive:
        assert not e.act(a, {"action":"wait"}).ok
    assert all(inactive.isdisjoint(e.observe(a)["agents"]) for a in names)
    e.unlock()
    for a in names:
        assert not e.complete
        e.positions[a] = (30,4)
        if e.doors["left"] == "CLOSED":
            e.act(a, dict(action="interact", object_id="left"))
        for y in (3,2):
            e.act(a, dict(action="move_to",target=(30,y)))
    assert e.complete and set(e.escaped) == set(names)
    e.restart_experiment(["stan"])
    assert tuple(e.positions) == ("stan",) and not e.escaped and e.tick == 0
    assert not e.memory["stan"].visited_rooms[1:]


@pytest.mark.parametrize("value", ["", "jay,", "jay,jay", "missing"])
def test_invalid_selection(value):
    with pytest.raises(ValueError, match="ACTIVE_AGENTS"):
        Settings.load(environ={"ACTIVE_AGENTS":value})
