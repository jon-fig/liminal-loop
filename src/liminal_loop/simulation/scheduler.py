"""Sequential decisions on a simulation clock. There is at most one active route."""


class DecisionScheduler:
    def __init__(self, engine):
        self.engine = engine
        self.order = tuple(engine.profiles)
        self.interval = 1 / engine.config["ticks_per_second"]
        self.running = False
        self.elapsed = 0.0
        self.restart()

    def restart(self):
        self.index = 0

    @property
    def next_agent(self):
        return self.order[self.index]

    def pause(self):
        self.running = False

    def resume(self):
        self.running = True

    def pulse(self, manual=None):
        """Execute one movement tile or start the next decision, in profile order."""
        e = self.engine
        if e.movement:
            actor = e.movement.agent
            return actor, e.continue_move()
        actor = self.next_agent
        self.index = (self.index + 1) % len(self.order)
        action = (manual or {}).get(actor)
        if action is None:
            action = e.controllers[actor].decide(e.context(actor))
        return actor, e.start_action(actor, action)

    def step_decision(self, manual=None):
        """Finish the in-flight decision, or execute exactly one new decision."""
        actor, result = self.pulse(manual)
        while self.engine.movement:
            result = self.engine.continue_move()
        return actor, result

    def update(self, seconds):
        if not self.running:
            return
        self.elapsed += seconds
        # Treat a boundary reached in smaller frame increments as the same pulse.
        due = int(self.elapsed / self.interval + 1e-10)
        self.elapsed = max(0.0, self.elapsed - due*self.interval)
        for _ in range(due):
            self.pulse()
