"""Deterministic round-robin decision scheduler for The Crossing."""

import asyncio
import inspect

from .actions import validate_action, ActionExecutor, ActionOutcome
from .controller import Controller
from .observation import build_observation


class CrossingScheduler:
    def __init__(self, engine, controller_factory=None):
        self.engine = engine
        mode = getattr(engine, "participation_mode", "spectator")
        if mode == "solo":
            self.order = [a for a in ["overseer"] if a in engine.agents]
        elif mode == "cooperative":
            self.order = [a for a in ["overseer", "jay", "mark", "stan"] if a in engine.agents]
        else:
            self.order = [a for a in ["jay", "mark", "stan"] if a in engine.agents]
        self.human_participant = getattr(engine, "human_participant", None)
        self.waiting_for_human = False
        self.human_turn_agent = None
        self.human_action = None
        self.controller_factory = controller_factory or (lambda aid: None)
        self.controllers = {}
        for aid in engine.agents:
            if aid == "overseer":
                self.controllers[aid] = None
            else:
                self.controllers[aid] = self.controller_factory(aid)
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

        # Async request state.
        self.pending = None
        self.pending_agent = None
        self.pending_observation = None
        self.discard = False
        self.waiting_for_human = False
        self.human_turn_agent = None
        self.pending_attempt = None
        self.pending_level = None
        self.pending_invalidated = False
        self._sync_stats()
        self.loop = None
        self.error = None
        self.last_observations = {}
        self.last_requested_actions = {}
        self.last_accepted_actions = {}
        self.pending_attempt = None
        self.pending_level = None
        self.pending_decision_count = None
        self.pending_invalidated = False

    def set_controller(self, agent_id, controller):
        if self.pending is not None and self.pending_agent == agent_id:
            self.cancel_pending()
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

    def _get_loop(self):
        if self.loop is None:
            self.loop = asyncio.new_event_loop()
        return self.loop

    def cancel_pending(self):
        if self.pending is not None:
            self.discard = True
            self.pending_invalidated = True
            try:
                self.pending.cancel()
            except Exception:
                pass

    def submit_human_action(self, action):
        return self.engine.submit_human_action(action)

    def pass_human_turn(self):
        return self.engine.pass_human_turn()

    def start(self):
        self.running = True
        self.paused = False
        self.single_step = False

    def pause(self):
        self.running = False
        self.paused = True
        self.single_step = False
        self.cancel_pending()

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
        self.decision_count = 0
        self.error = None
        self.pending = None
        self.pending_agent = None
        self.pending_observation = None
        self.discard = False

    def _sync_stats(self):
        self.decision_count = getattr(self.engine, "total_decisions", 0)

    def _record(self, aid, outcome):
        self.last_outcome = outcome
        self.last_outcomes[aid] = outcome
        self.engine.last_outcome = outcome
        self.engine.last_outcomes[aid] = outcome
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
        self.engine.total_decisions += 1
        self.engine.decisions_this_attempt += 1
        self.engine.decisions_this_level += 1
        self.decision_count += 1
        if aid == "overseer":
            self.engine.human_decisions += 1
        else:
            self.engine.autonomous_decisions += 1
        if getattr(self.engine, "_pending_completion_finalization", False):
            self.engine._pending_completion_finalization = False
            self.engine._finalize_attempt("completed")

    def _reset_for_new_attempt(self):
        self.active_executor = None
        self.active_agent = None
        self.current_action = None
        self.index = 0
        self.failed = False
        self.completed = False
        self.pause()

    def _make_rejected_outcome(self, aid, action, reason):
        body = self.engine.agents[aid]
        return ActionOutcome(
            agent=aid, action=action if isinstance(action, dict) else {"action": str(action)},
            valid=False, status="rejected", start_position=(body.x, body.y),
            end_position=(body.x, body.y), requested_displacement=0.0,
            actual_displacement=0.0, ticks=0, grounded=body.grounded,
            collision=False, exited=body.exited, out_of_bounds=body.out_of_bounds,
            reason=reason,
        )

    def _validate_and_prepare(self, aid, action, obs):
        self.last_observations[aid] = obs
        self.last_requested_actions[aid] = action
        ok, normalized, reason = validate_action(action, aid, self.engine)
        if not ok:
            outcome = self._make_rejected_outcome(aid, action, reason)
            self._record(aid, outcome)
            self.index = (self.index + 1) % len(self.order)
            if outcome.out_of_bounds:
                self.engine.trigger_shared_reset(aid, outcome,
                                                decision_number=self.engine.total_decisions)
                self._reset_for_new_attempt()
            if self.engine.completed:
                self.completed = True
                self.pause()
            return ("rejected", aid, outcome)
        # Speech becomes visible when accepted.
        if isinstance(normalized, dict) and normalized.get("speech"):
            try:
                self.engine.add_message(aid, normalized.get("speech"),
                                       attempt=self.engine.attempt_number,
                                       decision=self.engine.total_decisions + 1,
                                       kind="speech")
            except Exception:
                pass
        self.last_accepted_actions[aid] = normalized
        self.current_action = normalized
        executor = ActionExecutor(self.engine, aid, normalized)
        self.active_executor = executor
        self.active_agent = aid
        return ("accepted", aid, None)

    def _start_pending(self, aid, obs, awaitable):
        loop = self._get_loop()
        self.pending_observation = obs
        self.pending_agent = aid
        self.pending = loop.create_task(awaitable)
        self.pending_attempt = getattr(self.engine, "attempt_number", None)
        self.pending_level = getattr(self.engine, "level_id", None)
        self.pending_decision_count = getattr(self.engine, "total_decisions", None)
        self.pending_invalidated = False
        self.last_observations[aid] = obs

    def _poll(self, block=False):
        if self.pending is None:
            return None
        task = self.pending
        loop = self._get_loop()
        if block and not task.done():
            try:
                loop.run_until_complete(task)
            except Exception:
                pass
        if not task.done():
            return None
        agent = self.pending_agent
        self.pending = None
        self.pending_agent = None
        obs = self.pending_observation
        self.pending_observation = None
        # Stale response detection after attempt/session/level resets.
        stale = self.pending_invalidated or self.pending_attempt != getattr(self.engine, "attempt_number", None) or self.pending_level != getattr(self.engine, "level_id", None)
        if stale:
            self.discard = True
        if self.discard or task.cancelled():
            if not task.cancelled():
                try:
                    task.result()
                except Exception:
                    pass
            self.discard = False
            self.pending_invalidated = False
            self.pending_attempt = None
            self.pending_level = None
            return ("cancelled", agent, None)
        try:
            action = task.result()
            self.last_requested_actions[agent] = action
        except Exception as exc:
            from .actions import DecisionError as DE
            from ..llm.provider import DecisionError as PDE
            if isinstance(exc, (DE, PDE, Exception)):
                pass
            self.error = str(exc)
            self.pause()
            return ("error", agent, None)
        res = self._validate_and_prepare(agent, action, obs)
        return res

    def step_decision(self):
        """Blocking: execute one full agent decision; return (agent, outcome) or None."""
        if self._budget_exhausted():
            self.engine.termination_reason = "request_budget_exhausted"
            self.pause()
            return None
        while True:
            if self.engine.failed or self.engine.completed:
                if self.engine.completed and not self.completed:
                    self.completed = True
                return None
            if self.engine.reset_pending:
                self.engine.reset_pending = False
                self.engine.reset_timer = 0.0
                continue
            if self.error:
                return None
            if self.active_executor is not None:
                aid = self.active_agent
                while not self.active_executor.done:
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
                        return aid, out
                continue
            if self.pending is not None:
                res = self._poll(block=True)
                if res is None:
                    continue
                if res[0] in ("cancelled", "error"):
                    return None
                if res[0] == "rejected":
                    aid, outcome = res[1], res[2]
                    if self.engine.completed:
                        self.completed = True
                        self.pause()
                    return aid, outcome
                if res[0] == "accepted":
                    continue
            aid, idx = self._next_agent()
            if aid is None:
                if self.engine.completed:
                    self.completed = True
                self.pause()
                return None
            self.index = idx
            controller = self.controllers.get(aid)
            if aid == self.human_participant and not (controller is not None and getattr(controller, "scripted", False)):
                self.waiting_for_human = True
                self.human_turn_agent = aid
                return None
            if controller is None:
                from .controller import OfflineController
                controller = OfflineController()
                self.controllers[aid] = controller
            obs = build_observation(self.engine, aid, self.last_outcomes.get(aid))
            self.last_observations[aid] = obs
            try:
                action_or_await = controller.decide(obs)
            except Exception as exc:
                self.error = str(exc)
                self.pause()
                return None
            if inspect.isawaitable(action_or_await):
                self._start_pending(aid, obs, action_or_await)
                continue
            res = self._validate_and_prepare(aid, action_or_await, obs)
            if res[0] == "rejected":
                aid, outcome = res[1], res[2]
                if self.engine.completed:
                    self.completed = True
                    self.pause()
                return aid, outcome
            continue

    def update(self, dt):
        """Incremental update for graphical mode."""
        if self._budget_exhausted():
            self.engine.termination_reason = "request_budget_exhausted"
            self.pause()
            return None
        if self.paused and not self.single_step:
            return None
        if self.engine.failed or self.engine.completed:
            self.pause()
            return None
        if self.engine.reset_pending:
            return None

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

        if self.pending is not None:
            res = self._poll(block=False)
            if res is None:
                return None
            if res[0] in ("cancelled", "error"):
                if self.single_step:
                    self.single_step = False
                    self.pause()
                return None
            if res[0] == "rejected":
                outcome = res[2]
                if self.single_step:
                    self.single_step = False
                    self.pause()
                return outcome
            if res[0] == "accepted":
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

        aid, idx = self._next_agent()
        if aid is None:
            if self.engine.completed:
                self.completed = True
            self.pause()
            return None
        self.index = idx
        controller = self.controllers.get(aid)
        if aid == self.human_participant and not (controller is not None and getattr(controller, "scripted", False)):
            self.waiting_for_human = True
            self.human_turn_agent = aid
            return None
        if controller is None:
            from .controller import OfflineController
            controller = OfflineController()
            self.controllers[aid] = controller
        obs = build_observation(self.engine, aid, self.last_outcomes.get(aid))
        try:
            action_or_await = controller.decide(obs)
        except Exception as exc:
            self.error = str(exc)
            self.pause()
            return None
        if inspect.isawaitable(action_or_await):
            self._start_pending(aid, obs, action_or_await)
            return None
        res = self._validate_and_prepare(aid, action_or_await, obs)
        if res[0] == "rejected":
            outcome = res[2]
            if self.single_step:
                self.single_step = False
                self.pause()
            return outcome
        out = self.active_executor.step()
        if out is not None:
            aid2 = self.active_agent
            self._record(aid2, out)
            self.active_executor = None
            self.active_agent = None
            self.current_action = None
            self.index = (self.index + 1) % len(self.order)
            if out.out_of_bounds:
                self.engine.trigger_shared_reset(aid2, out,
                                                decision_number=self.engine.total_decisions)
                self._reset_for_new_attempt()
            if self.engine.completed:
                self.completed = True
                self.pause()
            if self.single_step:
                self.single_step = False
                self.pause()
        return out

    def _budget_exhausted(self):
        req_budget = getattr(self.engine, "request_budget", None)
        tok_budget = getattr(self.engine, "token_budget", None)
        if req_budget is None and tok_budget is None:
            # Check shared controller budgets too.
            controllers = getattr(self, "controllers", {}) or {}
            for c in controllers.values():
                if getattr(c, "max_requests", None) is not None or getattr(c, "request_budget", None) is not None:
                    req_budget = getattr(c, "max_requests", None)
                    if req_budget is None:
                        req_budget = getattr(c, "request_budget", None)
                    break
        agg_req = 0
        agg_tok = 0
        controllers = getattr(self, "controllers", {}) or {}
        for c in controllers.values():
            d = c.diagnostics() if hasattr(c, "diagnostics") else {}
            agg_req += int(d.get("requests", 0) or 0)
            agg_tok += int(d.get("total_tokens", 0) or 0)
        if req_budget is not None and agg_req >= req_budget:
            return True
        if tok_budget is not None and agg_tok >= tok_budget:
            return True
        # Controller-level shared budgets.
        for c in controllers.values():
            limit = getattr(c, "max_requests", None)
            if limit is None:
                limit = getattr(c, "request_budget", None)
            if limit is not None and agg_req >= limit:
                return True
            tlimit = getattr(c, "max_tokens", None)
            if tlimit is None:
                tlimit = getattr(c, "token_budget", None)
            if tlimit is not None and agg_tok >= tlimit:
                return True
        return False

    def run_headless(self, max_decisions=1000, max_attempts=100, progression=False, auto_advance=None,
                     max_ticks=None):
        results = []
        self.engine.headless = True
        if progression:
            self.engine.progression_enabled = True
        if auto_advance is None:
            auto_advance = bool(progression)
        while True:
            if self._budget_exhausted():
                self.engine.termination_reason = "request_budget_exhausted"
                break
            if self.engine.campaign_completed:
                break
            if self.engine.completed:
                if progression and auto_advance:
                    advanced = self.engine.advance_level()
                    if advanced:
                        continue
                    # final level completed
                    break
                break
            if self.engine.total_decisions >= max_decisions:
                self.engine.termination_reason = "decision_limit_reached"
                break
            if max_ticks is not None and self.engine.total_ticks >= max_ticks:
                self.engine.termination_reason = "tick_limit_reached"
                break
            if self.engine.attempt_number > max_attempts and not self.engine.completed:
                # max_attempts is per campaign? keep global guard
                if self.engine.attempt_number > max_attempts:
                    self.engine.termination_reason = "max_attempts_reached"
                    break
            if self.error:
                self.engine.termination_reason = "controller_error"
                break
            r = self.step_decision()
            if r is None:
                if self.engine.reset_pending:
                    self.engine.reset_pending = False
                    self.engine.reset_timer = 0.0
                    continue
                if self.error:
                    self.engine.termination_reason = "controller_error"
                    break
                break
            results.append(r)
        if self.engine.completed and self.engine.termination_reason is None:
            self.engine.termination_reason = "completed"
        if getattr(self.engine, "campaign_completed", False):
            self.engine.termination_reason = "campaign_completed"
        if self.engine.termination_reason is None:
            self.engine.termination_reason = "no_progress"
        self.engine.scheduler = self
        return results

    def run_campaign(self, max_decisions=1000, max_attempts=100, auto_advance=True, **kwargs):
        self.engine.progression_enabled = True
        return self.run_headless(max_decisions=max_decisions, max_attempts=max_attempts,
                                 progression=True, auto_advance=auto_advance, **kwargs)
