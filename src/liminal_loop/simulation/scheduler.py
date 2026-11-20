"""Sequential decisions. The viewer pumps pending async I/O once per frame."""
import asyncio
import inspect

from .controller import DecisionError, Result


class DecisionScheduler:
    def __init__(self, engine):
        self.engine = engine
        self.order = tuple(engine.profiles)
        self.interval = 1 / engine.config["ticks_per_second"]
        self.running = False
        self.loop = None
        self.pending = None
        self.pending_actor = None
        self.discard = False
        self.restart()

    def restart(self):
        self.cancel_request()
        self.index = 0
        self.elapsed = 0.0
        self.single_step = False
        self.error = None

    @property
    def next_agent(self):
        for offset in range(len(self.order)):
            actor = self.order[(self.index+offset) % len(self.order)]
            if actor not in self.engine.escaped:
                return actor
        return None

    def diagnostics(self, actor):
        controller = self.engine.controllers[actor]
        if hasattr(controller, "diagnostics"):
            data = controller.diagnostics()
            if self.pending_actor == actor:
                if self.discard:
                    data["state"] = "Cancelling"
                elif data["state"] in ("Idle", "Error", "Cancelled"):
                    data["state"] = "Queued"
            return data
        return dict(controller=type(controller).__name__, state=self.engine.activity[actor].state)

    def cancel_request(self):
        if self.pending is not None:
            self.discard = True
            self.pending.cancel()
        self.single_step = False

    def pause(self):
        self.running = False
        self.cancel_request()

    def resume(self):
        self.error = None
        self.single_step = False
        self.running = not self.engine.complete

    def _accept(self, actor, action):
        # A reset during execution can select Jay again.
        self.index = (self.order.index(actor)+1) % len(self.order)
        return actor, self.engine.start_action(actor, action)

    def _poll(self, block=False):
        task, actor = self.pending, self.pending_actor
        if block:
            self.loop.run_until_complete(asyncio.wait({task}))
        else:
            self.loop.call_soon(self.loop.stop)
            self.loop.run_forever()
        if not task.done():
            return None
        self.pending = self.pending_actor = None
        if self.discard or task.cancelled():
            if not task.cancelled():
                task.exception()
            self.discard = False
            return None
        try:
            action = task.result()
        except Exception as exc:
            self.error = str(exc) if isinstance(exc, DecisionError) else "Controller could not produce a decision."
            self.pause()
            self.engine.log(actor, self.error)
            return actor, Result(False, self.error)
        controller = self.engine.controllers[actor]
        if hasattr(controller, "record_dispatch"):
            controller.record_dispatch(self.engine.tick + 1)
        return self._accept(actor, action)

    def pulse(self, manual=None):
        """Execute one movement tile, start a decision, or poll the existing request."""
        if self.pending is not None:
            return self._poll()
        if self.engine.movement:
            actor = self.engine.movement.agent
            return actor, self.engine.continue_move()
        actor = self.next_agent
        if actor is None or self.error:
            return None
        action = (manual or {}).get(actor)
        if action is None:
            action = self.engine.controllers[actor].decide(self.engine.context(actor))
        if inspect.isawaitable(action):
            if self.loop is None:
                self.loop = asyncio.new_event_loop()
            self.pending_actor = actor
            self.pending = self.loop.create_task(action)
            return None
        return self._accept(actor, action)

    def _finish_route(self, decision):
        actor, result = decision
        while self.engine.movement:
            result = self.engine.continue_move()
        return actor, result

    def step_decision(self, manual=None):
        """Blocking headless/programmatic entry point. Return None after the last escape."""
        self.error = None
        while self.next_agent is not None:
            decision = self._poll(block=True) if self.pending is not None else self.pulse(manual)
            if decision is not None:
                return self._finish_route(decision)
        return None

    def request_step(self):
        """Pygame N finishes one decision without blocking SDL on a provider."""
        self.running = False
        self.error = None
        self.single_step = True
        return self._step_frame()

    def _step_frame(self):
        decision = self.pulse()
        if decision is not None:
            self.single_step = False
            return self._finish_route(decision)
        return None

    def update(self, seconds):
        if self.single_step:
            return self._step_frame()
        if self.pending is not None:
            return self._poll()
        if not self.running:
            return None
        self.elapsed += seconds
        due = int(self.elapsed / self.interval + 1e-10)
        self.elapsed = max(0.0, self.elapsed - due*self.interval)
        for _ in range(due):
            if not self.running or self.pending is not None:
                break
            self.pulse()

    def close(self):
        self.pause()
        if self.loop is not None:
            if self.pending is not None:
                self._poll(block=True)
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.close()
            self.loop = None
