"""Run a bounded Jay-only experiment and print aggregate metrics."""
import argparse
import json
from collections import Counter

from liminal_loop.llm.controller import groq_controllers
from liminal_loop.llm.settings import Settings
from liminal_loop.simulation.engine import Engine


def measure(engine, limit):
    counts = Counter()
    first_clue = first_terminal = None
    for decision in range(1, limit + 1):
        agent, result = engine.scheduler.step_decision()
        d = engine.scheduler.diagnostics(agent)
        for row in reversed(d["history"]):
            if row["sequence"] <= counts["requests"]:
                break
            counts[row["category"]] += 1
        counts["requests"] = d["requests"]
        if engine.scheduler.error:
            break
        counts["accepted_actions" if result.ok else "world_rejections"] += 1
        if engine.memory[agent].clues and first_clue is None:
            first_clue = decision
        action = d["last_action"]
        if action.get("object_id") == engine.config["puzzle"]["id"] and action["action"] == "interact" and first_terminal is None:
            first_terminal = decision
        if engine.complete:
            break
    accepted = counts["accepted_actions"]
    elapsed = engine.summary()["elapsed_seconds"]
    return dict(requests=d["requests"], accepted_actions=accepted, world_rejections=counts["world_rejections"],
                local_invalid_responses=d["invalid_responses"], json_failures=counts["json_validate_failed"],
                input_tokens=d["input_tokens"], output_tokens=d["output_tokens"], reasoning_tokens=d["reasoning_tokens"],
                usage_reports=d["usage_reports"], reported_tokens_per_accepted=d["total_tokens"]/accepted if accepted else None,
                elapsed_s_per_accepted=elapsed/accepted if accepted else None, first_clue=first_clue,
                first_terminal_attempt=first_terminal, resets=engine.cycle-1, progress=engine.puzzle.public()["pattern"],
                escaped=engine.complete, error=engine.scheduler.error)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, action="store_true")
    parser.add_argument("--decisions", type=int, default=1)
    args = parser.parse_args()
    settings = Settings.load()
    if settings.mode != "llm" or args.decisions < 1:
        parser.error("Use CONTROLLER_MODE=llm and a positive decision count.")
    engine = Engine(active_agents=["jay"])
    engine.controllers.update(groq_controllers(settings, engine.profiles))
    try:
        print(json.dumps(measure(engine, args.decisions), indent=2))
    finally:
        engine.scheduler.close()
