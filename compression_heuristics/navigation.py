"""Blank-slate active context navigator derived from source Nav."""
from __future__ import annotations

import math
import random


class Nav:
    """Model-based context navigator with local decay and epistemic bonuses.

    Observations must be hashable. The agent learns transition and reward
    statistics online; no task-specific action weights are initialized.
    """
    def __init__(self, actions=4, context_order=1, local_decay=0.75,
                 stale_decay=0.992, exploration=0.18, discount=0.85,
                 planning_steps=16, seed=0):
        if not isinstance(actions, int) or actions < 1:
            raise ValueError("actions must be a positive integer")
        if not isinstance(context_order, int) or context_order < 1:
            raise ValueError("context_order must be a positive integer")
        if not 0 < local_decay <= 1 or not 0 < stale_decay <= 1:
            raise ValueError("decay factors must be in (0, 1]")
        if exploration < 0 or discount < 0 or discount >= 1:
            raise ValueError("invalid exploration or discount")
        if not isinstance(planning_steps, int) or planning_steps < 1:
            raise ValueError("planning_steps must be positive")
        self.actions = actions
        self.context_order = context_order
        self.local_decay = float(local_decay)
        self.stale_decay = float(stale_decay)
        self.exploration = float(exploration)
        self.discount = float(discount)
        self.planning_steps = planning_steps
        self.transitions = {}
        self.rewards = {}
        self.history = ()
        self.last_state_action = None
        self.rng = random.Random(seed)

    def _context(self, observation):
        hash(observation)
        if self.context_order == 1:
            return (observation,)
        if self.history and self.history[-1] == observation:
            return self.history
        return (self.history + (observation,))[-self.context_order:]

    def _q(self, state, action, values):
        key = (state, action)
        transitions = self.transitions.get(key)
        if not transitions:
            return 4.0
        reward_sum, reward_count = self.rewards.get(key, (0.0, 0.0))
        mean_reward = reward_sum / (reward_count + 1e-9)
        bonus = self.exploration / math.sqrt(reward_count + 0.05)
        total = math.fsum(transitions.values())
        future = math.fsum(
            count * values.get(next_state, 0.0)
            for next_state, count in transitions.items()
        ) / total
        return mean_reward + bonus + self.discount * future

    def __call__(self, observation, reward=0.0):
        if not isinstance(reward, (int, float)) or not math.isfinite(reward):
            raise ValueError("reward must be finite")
        context = self._context(observation)

        if self.last_state_action is not None:
            key = self.last_state_action
            edges = self.transitions.setdefault(key, {})
            edges = {
                state: count * self.local_decay
                for state, count in edges.items()
                if count * self.local_decay > 1e-3
            }
            edges[context] = edges.get(context, 0.0) + 1.0
            self.transitions[key] = edges

            old_sum, old_count = self.rewards.get(key, (0.0, 0.0))
            self.rewards[key] = [
                old_sum * self.local_decay + float(reward),
                old_count * self.local_decay + 1.0,
            ]

        for stats in self.rewards.values():
            stats[0] *= self.stale_decay
            stats[1] *= self.stale_decay

        states = {context}
        states.update(state for state, _ in self.transitions)
        states.update(
            next_state
            for edges in self.transitions.values()
            for next_state in edges
        )
        values = {state: 0.0 for state in states}
        for _ in range(self.planning_steps):
            values = {
                state: max(self._q(state, action, values)
                           for action in range(self.actions))
                for state in states
            }

        action = max(
            range(self.actions),
            key=lambda candidate: (
                self._q(context, candidate, values)
                + self.rng.random() * 1e-6
            ),
        )
        self.last_state_action = (context, action)
        self.history = context
        return action

    def reset(self, clear_model=True):
        self.history = ()
        self.last_state_action = None
        if clear_model:
            self.transitions.clear()
            self.rewards.clear()
