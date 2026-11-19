import argparse
import json
from .llm.settings import Settings
from .simulation.engine import Engine

def main():
    parser = argparse.ArgumentParser(description="Liminal Loop | Registry Annex")
    parser.add_argument("--headless", type=int, metavar="DECISIONS",
                        help="execute N sequential decisions and emit Overseer JSON")
    args = parser.parse_args()
    if args.headless is not None and args.headless < 0:
        parser.error("decision count must be nonnegative")
    try:
        settings = Settings.load()
    except ValueError as exc:
        parser.error(str(exc))
    engine = Engine(active_agents=settings.active_agents)
    if settings.mode == "llm":
        from .llm.controller import groq_controllers
        engine.controllers.update(groq_controllers(settings, engine.roster))
    try:
        if args.headless is not None:
            for _ in range(args.headless):
                engine.scheduler.step_decision()
                if engine.complete or engine.scheduler.error:
                    break
            print(json.dumps(dict(**engine.summary(), positions=engine.positions, events=list(engine.events),
                                  conversation=engine.conversation, error=engine.scheduler.error)))
            if engine.scheduler.error:
                parser.exit(1, engine.scheduler.error + "\n")
        else:
            from .rendering.viewer import run
            run(engine)
    finally:
        engine.scheduler.close()

if __name__ == "__main__":
    main()
