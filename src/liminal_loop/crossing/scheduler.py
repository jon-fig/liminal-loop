"""Deterministic round-robin decision scheduler for The Crossing."""

from .actions import validate_action, ActionExecutor
from .controller import Controller
from .observation import build_observation


class CrossingScheduler:
    def __init__(self, engine, controller_factory=None):
        self.engine = engine
        self.order = ["jay", "mark", "stan"]
        self.order = [a for a in self.order if a in engine.agents]
        self.controller_factory = controller_factory or (lambda aid: None)
        self.controllers = {aid: self.controller_factory(aid) for aid in engine.agents}
        # Allow engine-level controllers dict.
        if hasattr(engine, "controllers"):
            for aid, c in engine.controllers.items():
                self.controllers[aid] = c
        self.running = False
        self.paused = True
        self.single_step = False
        self.failed = False
        self.completed = False
        self.decision_count = 0
        self.index = 0
        self.active_executor = None
        self.active_agent = None
        self.current_action = None
        self.last_outcome = None
        self.last_outcomes = {aid: None for aid in engine.agents}
        self.engine.last_outcomes = self.last_outcomes
        self.engine.last_outcome = None

    def set_controller(self, agent_id, controller):
        self.controllers[agent_id] = controller

    def _next_agent(self):
        for offset in range(len(self.order)):
            idx = (self.index + offset) % len(self.order)
            aid = self.order[idx]
            body = self.engine.agents[aid]
            if body.exited:
                continue
            if body.out_of_bounds:
                continue
            return aid, idx
        return None, None

    def start(self):
        self.running = True
        self.paused = False
        self.single_step = False

    def pause(self):
        self.running = False
        self.paused = True
        self.single_step = False

    def resume(self):
        if self.engine.failed or self.engine.completed or self.engine.reset_pending:
            return
        self.running = True
        self.paused = False

    def request_single_step(self):
        self.single_step = True
        self.paused = False

    def reset(self):
        self.pause()
        self.failed = False
        self.completed = False
        self.active_executor = None
        self.active_agent = None
        self.current_action = None
        self.last_outcome = None
        for aid in self.last_outcomes:
            self.last_outcomes[aid] = None
        self.engine.last_outcome = None
        self.index = 0
        # Attempt-specific decision count resets.
        self.decision_count = 0

    def _sync_stats(self):
        self.decision_count = self.engine.total_decisions

    def _record(self, aid, outcome):
        self.last_outcome = outcome
        self.last_outcomes[aid] = outcome
        self.engine.last_outcome = outcome
        self.engine.last_outcomes[aid] = outcome
        # Memory update.
        mem = getattr(self.engine, "agent_memories", {}).get(aid)
        if mem is not None:
            compact = outcome.to_dict() if hasattr(outcome, "to_dict") else outcome
            try:
                mem.recent_actions.append(compact)
            except Exception:
                pass
            action = compact.get("action") if isinstance(compact, dict) else None
            a_type = action.get("action") if isinstance(action, dict) else None
            status = compact.get("status") if isinstance(compact, dict) else None
            oob = compact.get("out_of_bounds") if isinstance(compact, dict) else False
            if a_type in ("walk", "jump") and (status in ("completed", "failed_oob", "blocked",
                                                         "exited", "timeout", "timeout_airborne")
                                               or oob):
                try:
                    mem.significant_movements.append(compact)
                except Exception:
                    pass
        # Session/attempt stats.
        self.engine.total_decisions += 1
        self.engine.decisions_this_attempt += 1
        self.decision_count += 1

    def _reset_for_new_attempt(self):
        self.active_executor = None
        self.active_agent = None
        self.current_action = None
        self.index = 0
        self.failed = False
        self.completed = False
        self.pause()

    def step_decision(self):
        """Blocking: execute one full agent decision; return (agent, outcome) or None."""
        if self.engine.failed or self.engine.completed:
            return None
        if self.engine.reset_pending:
            return None
        aid, idx = self._next_agent()
        if aid is None:
            return None
        self.index = idx
        controller = self.controllers.get(aid)
        if controller is None:
            from .controller import OfflineController
            controller = OfflineController()
            self.controllers[aid] = controller
        obs = build_observation(self.engine, aid, self.last_outcomes.get(aid))
        action = controller.decide(obs)
        ok, normalized, reason = validate_action(action, aid, self.engine)
        if not ok:
            body = self.engine.agents[aid]
            from .actions import ActionOutcome
            outcome = ActionOutcome(
                agent=aid, action=action if isinstance(action, dict) else {"action": str(action)},
                valid=False, status="rejected", start_position=(body.x, body.y),
                end_position=(body.x, body.y), requested_displacement=0.0,
                actual_displacement=0.0, ticks=0, grounded=body.grounded,
                collision=False, exited=body.exited, out_of_bounds=body.out_of_bounds,
                reason=reason,
            )
            self._record(aid, outcome)
            self.index = (self.index + 1) % len(self.order)
            if outcome.out_of_bounds:
                self.engine.trigger_shared_reset(aid, outcome,
                                                decision_number=self.engine.total_decisions)
                self._reset_for_new_attempt()
            return aid, outcome

        self.current_action = normalized
        executor = ActionExecutor(self.engine, aid, normalized)
        self.active_executor = executor
        self.active_agent = aid
        # Run to completion.
        while not executor.done:
            out = executor.step()
            if out is not None:
                break
        outcome = executor.outcome
        self.active_executor = None
        self.active_agent = None
        self.current_action = None
        self._record(aid, outcome)
        self.index = (self.index + 1) % len(self.order)

        # Failure/completion handling.
        if outcome.out_of_bounds:
            self.engine.trigger_shared_reset(aid, outcome,
                                            decision_number=self.engine.total_decisions)
            self._reset_for_new_attempt()
        if self.engine.completed:
            self.completed = True
            self.pause()
        return aid, outcome

    def update(self, dt):
        """Incremental update for graphical mode (one tick per call approx)."""
        if self.paused and not self.single_step:
            return None
        if self.engine.failed or self.engine.completed:
            self.pause()
            return None
        if self.engine.reset_pending:
            return None

        # If active executor, advance one tick.
        if self.active_executor is not None:
            out = self.active_executor.step()
            if out is not None:
                aid = self.active_agent
                self._record(aid, out)
                self.active_executor = None
                self.active_agent = None
                self.current_action = None
                self.index = (self.index + 1) % len(self.order)
                if out.out_of_bounds:
                    self.engine.trigger_shared_reset(aid, out,
                                                    decision_number=self.engine.total_decisions)
                    self._reset_for_new_attempt()
                if self.engine.completed:
                    self.completed = True
                    self.pause()
                if self.single_step:
                    self.single_step = False
                    self.pause()
            return out

        # Start new decision.
        aid, idx = self._next_agent()
        if aid is None:
            if self.engine.completed:
                self.completed = True
            self.pause()
            return None
        self.index = idx
        controller = self.controllers.get(aid)
        if controller is None:
            from .controller import OfflineController
            controller = OfflineController()
            self.controllers[aid] = controller
        obs = build_observation(self.engine, aid, self.last_outcomes.get(aid))
        action = controller.decide(obs)
        ok, normalized, reason = validate_action(action, aid, self.engine)
        if not ok:
            body = self.engine.agents[aid]
            from .actions import ActionOutcome
            outcome = ActionOutcome(
                agent=aid, action=action if isinstance(action, dict) else {"action": str(action)},
                valid=False, status="rejected", start_position=(body.x, body.y),
                end_position=(body.x, body.y), requested_displacement=0.0,
                actual_displacement=0.0, ticks=0, grounded=body.grounded,
                collision=False, exited=body.exited, out_of_bounds=body.out_of_bounds,
                reason=reason,
            )
            self._record(aid, outcome)
            self.index = (self.index + 1) % len(self.order)
            if outcome.out_of_bounds:
                self.engine.trigger_shared_reset(aid, outcome,
                                                decision_number=self.engine.total_decisions)
                self._reset_for_new_attempt()
            if self.single_step:
                self.single_step = False
                self.pause()
            return outcome

        self.current_action = normalized
        self.active_executor = ActionExecutor(self.engine, aid, normalized)
        self.active_agent = aid
        # Advance one tick immediately.
        out = self.active_executor.step()
        if out is not None:
            self._record(aid, out)
            self.active_executor = None
            self.active_agent = None
            self.current_action = None
            self.index = (self.index + 1) % len(self.order)
            if out.out_of_bounds:
                self.engine.trigger_shared_reset(aid, out,
                                                decision_number=self.engine.total_decisions)
                self._reset_for_new_attempt()
            if self.engine.completed:
                self.completed = True
                self.pause()
            if self.single_step:
                self.single_step = False
                self.pause()
        return out

    def run_headless(self, max_decisions=1000, max_attempts=100):
        results = []
        self.engine.headless = True
        while True:
            if self.engine.completed:
                break
            if self.engine.total_decisions >= max_decisions:
                self.engine.termination_reason = "decision_limit_reached"
                break
            if self.engine.attempt_number > max_attempts:
                self.engine.termination_reason = "max_attempts_reached"
                break
            r = self.step_decision()
            if r is None:
                if self.engine.reset_pending:
                    # Should not happen in headless; force clear.
                    self.engine.reset_pending = False
                    self.engine.reset_timer = 0.0
                    continue
                break
            results.append(r)
        if self.engine.completed:
            if self.engine.termination_reason is None:
                self.engine.termination_reason = "completed"
        if self.engine.termination_reason is None:
            self.engine.termination_reason = "no_progress"
        self.engine.scheduler = self
        return results