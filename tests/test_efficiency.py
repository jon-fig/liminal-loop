import json
from liminal_loop.llm.controller import messages_for
from liminal_loop.simulation.engine import Engine


def test_revisiting_corridor_follows_one_decision():
    e = Engine(active_agents=["jay"])
    e.positions["jay"] = (17,14)
    def move(x):
        return e.act("jay", dict(action="move_to", target=(x,14)))
    assert move(20).message == "Entered a room"
    assert move(20).observation["arrived"]
    assert move(17).observation["arrived"]
    tick = e.tick
    assert move(20).observation["arrived"]
    assert e.tick == tick + 1


def test_private_inspection_state_and_failed_target():
    e = Engine()
    e.positions["jay"] = (30,4)
    e.act("jay", dict(action="inspect", object_id="left"))
    e.unlock()
    e.act("jay", dict(action="move_to", target=(0,0)))
    prompt = json.loads(messages_for(e.context("jay"))[1]["content"])
    assert prompt["last_result"]["target"] == [0,0] and not prompt["last_result"]["ok"]
    assert prompt["inspections"]["left"]["state"] == "LOCKED"
    assert next(f for f in prompt["fixtures"] if f["id"]=="left")["state"] == "CLOSED"
    e.reset()
    assert "left" in e.memory["jay"].inspections and not e.memory["mark"].inspections
