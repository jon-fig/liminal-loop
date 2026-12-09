import argparse
import json
from .llm.settings import Settings
from .simulation.engine import Engine


def main():
    parser = argparse.ArgumentParser(description="Liminal Loop")
    parser.add_argument("--scenario", choices=["registry", "crossing"], default="registry",
                        help="scenario to run (default: registry)")
    parser.add_argument("--headless", type=int, metavar="DECISIONS",
                        help="execute N sequential decisions/ticks and emit JSON")
    args = parser.parse_args()
    if args.headless is not None and args.headless < 0:
        parser.error("decision count must be nonnegative")

    if args.scenario == "crossing":
        from .crossing.engine import Engine as CrossingEngine
        engine = CrossingEngine()
        try:
            settings = Settings.load()
        except ValueError as exc:
            # Crossing can run offline without provider config.
            settings = None
        if settings is not None and settings.mode == "llm":
            try:
                from .crossing.llm_controller import crossing_llm_controllers
                controllers = crossing_llm_controllers(settings, engine.agent_ids)
                engine.controllers.update(controllers)
                for aid, c in controllers.items():
                    engine.scheduler.set_controller(aid, c)
            except ValueError as exc:
                parser.error(str(exc))
        try:
            if args.headless is not None:
                # Run autonomous decisions until limit/completion/failure.
                limit = args.headless if args.headless > 0 else 1000
                engine.scheduler.run_headless(max_decisions=limit)
                st = engine.status()
                st["termination_reason"] = engine.termination_reason
                print(json.dumps(st))
            else:
                from .crossing.viewer import run
                run(engine)
        finally:
            pass
        return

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