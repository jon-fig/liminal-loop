import json
from liminal_loop.llm.controller import messages_for
from liminal_loop.simulation.engine import Engine


def test_revisiting_corridor_follows_one_decision():
    e = Engine(active_agents=["jay"])
    e.positions["jay"] = (17,14)
    def move(x):
        return e.act("jay", dict(action="move_to", target=(x,14)))
    assert move(20).message == "Arrived"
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
    assert "target" not in prompt["last_result"] and not prompt["last_result"]["ok"]
    assert prompt["inspections"]["left"]["state"] == "LOCKED"
    assert next(f for f in prompt["fixtures"] if f["id"]=="left")["state"] == "CLOSED"
    e.reset()
    assert "left" in e.memory["jay"].inspections and not e.memory["mark"].inspections


def test_render_frames_and_route_ticks_share_one_model_request():
    import httpx
    from liminal_loop.llm.controller import groq_controllers
    from liminal_loop.llm.provider import GroqProvider
    from liminal_loop.llm.settings import Settings

    e = Engine(active_agents=["jay"])
    def respond(request):
        return httpx.Response(200, json={"choices":[{"finish_reason":"stop","message":{
            "content":json.dumps(dict(action="move",target="corridor"))}}]})
    settings = Settings(mode="llm",api_key="mock-only",min_interval=0)
    provider = GroqProvider(settings,httpx.MockTransport(respond))
    e.controllers.update(groq_controllers(settings,e.profiles,provider))
    scheduler = e.scheduler
    try:
        scheduler.resume()
        scheduler.update(scheduler.interval)
        for _ in range(40):
            scheduler.update(0)
        assert e.movement and e.tick == 1
        while e.movement:
            scheduler.update(scheduler.interval)
        assert e.observe("jay")["room"] == "corridor"
        assert e.controllers["jay"].stats.requests == 1
    finally:
        scheduler.close()
