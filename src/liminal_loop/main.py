import argparse
import json
from .simulation.engine import Engine

def main():
    parser = argparse.ArgumentParser(description="Liminal Loop | Registry Annex")
    parser.add_argument("--headless", type=int, metavar="DECISIONS",
                        help="execute N sequential decisions and emit Overseer JSON")
    args = parser.parse_args()
    engine = Engine()
    if args.headless is not None:
        if args.headless < 0:
            parser.error("decision count must be nonnegative")
        for _ in range(args.headless):
            engine.scheduler.step_decision()
        print(json.dumps(dict(tick=engine.tick, cycle=engine.cycle, positions=engine.positions,
                              events=list(engine.events), conversation=engine.conversation)))
    else:
        from .rendering.viewer import run
        run(engine)

if __name__ == "__main__":
    main()
