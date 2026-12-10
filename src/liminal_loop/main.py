import argparse
import json
from .llm.settings import Settings
from .simulation.engine import Engine


def main():
    parser = argparse.ArgumentParser(description="Liminal Loop")
    parser.add_argument("--scenario", choices=["registry", "crossing", "horizontal-loop"], default=None,
                        help="scenario to run (default: graphical menu, or registry in --headless)")
    parser.add_argument("--level", default=None, help="Crossing level id (default first_steps)")
    parser.add_argument("--headless", type=int, metavar="DECISIONS",
                        help="execute N sequential decisions/ticks and emit JSON")
    parser.add_argument("--controller", choices=["auto", "offline", "llm"], default="auto",
                        help="controller mode for The Crossing")
    parser.add_argument("--offline", action="store_true", help="force offline controllers for The Crossing")
    parser.add_argument("--progression", action="store_true", help="enable sequential level progression")
    parser.add_argument("--campaign", action="store_true", help="enable sequential level progression")
    parser.add_argument("--participation", choices=["spectator", "solo", "cooperative"], default="spectator",
                        help="participation mode for The Crossing")
    args = parser.parse_args()
    if args.headless is not None and args.headless < 0:
        parser.error("decision count must be nonnegative")

    scenario = args.scenario
    if scenario is None and args.headless is not None:
        scenario = "registry"
    elif scenario is None:
        from .menu import run_menu
        selection = run_menu()
        if selection is None:
            return
        selected_name, hl_cfg = selection
        if selected_name == "registry":
            scenario = "registry"
        else:
            scenario = "horizontal-loop"
            args.level = hl_cfg.level
            args.participation = hl_cfg.participation
            args.progression = (hl_cfg.progression == "campaign")
            args.controller = hl_cfg.controller
            args.offline = (hl_cfg.controller == "offline")

    if scenario in ("crossing", "horizontal-loop"):
        from .crossing.engine import Engine as CrossingEngine
        level_id = args.level or "first_steps"
        engine = CrossingEngine(level=level_id, progression=(args.progression or args.campaign),
                               participation=args.participation)
        use_llm = False
        settings = None
        # Solo is purely human-controlled: no provider configuration or
        # inference requests are ever needed.
        solo_mode = args.participation == "solo"
        if not args.offline and args.controller != "offline" and not solo_mode:
            try:
                settings = Settings.load()
            except ValueError:
                settings = None
            if args.controller == "llm" and not solo_mode:
                try:
                    settings = Settings.load()
                except ValueError as exc:
                    parser.error(str(exc))
            if settings is not None and (args.controller in ("auto", "llm")) and settings.mode == "llm":
                use_llm = True
        if use_llm:
            try:
                from .crossing.llm_controller import crossing_llm_controllers
                # The human-controlled Overseer never gets an autonomous LLM
                # controller (and therefore no artificial agent memory).
                autonomous_ids = [aid for aid in engine.agent_ids
                                  if aid != engine.human_participant]
                if autonomous_ids:
                    controllers = crossing_llm_controllers(settings, autonomous_ids)
                    engine.controllers.update(controllers)
                    for aid, c in controllers.items():
                        engine.scheduler.set_controller(aid, c)
            except ValueError as exc:
                parser.error(str(exc))
        if args.headless is not None and args.participation in ("solo", "cooperative"):
            parser.error("interactive human-controlled headless modes are not supported; use spectator mode or a scripted controller")
        try:
            if args.headless is not None:
                limit = args.headless if args.headless > 0 else 1000
                engine.scheduler.run_headless(max_decisions=limit,
                                            progression=(args.progression or args.campaign))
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
    if settings.mode == "llm" and not args.offline and args.controller != "offline":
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