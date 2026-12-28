"""Prequential Witten-Bell / fixed-share byte predictor."""
from __future__ import annotations
import math
from collections import defaultdict

class AdaptiveByteModel:
    """Strictly prequential hierarchical byte predictor; not a byte codec."""
    def __init__(self, max_order=8, beta=0.4, share=0.005):
        if not isinstance(max_order, int) or max_order < 1:
            raise ValueError("max_order must be a positive integer")
        if not math.isfinite(beta) or beta <= 0:
            raise ValueError("beta must be finite and positive")
        if not math.isfinite(share) or not 0 <= share <= 1:
            raise ValueError("share must be between 0 and 1")
        self.max_order, self.beta, self.share = max_order, float(beta), float(share)
        self.history = bytearray()
        self.weights = [1.0 / max_order] * max_order
        self.counts = [defaultdict(lambda: [0, {}]) for _ in range(max_order)]

    @staticmethod
    def _symbol(x):
        if not isinstance(x, int) or isinstance(x, bool):
            raise TypeError("symbol must be an integer byte")
        if not 0 <= x <= 255:
            raise ValueError("symbol must be in [0, 255]")
        return x

    def _contexts(self):
        return [tuple(self.history[-k:]) if k else ()
                for k in range(self.max_order)]

    def component_probabilities(self, symbol):
        symbol = self._symbol(symbol)
        parent = 1.0 / 256.0
        result = []
        for depth, context in enumerate(self._contexts()):
            total, counts = self.counts[depth].get(context, (0, {}))
            escape = self.beta * len(counts)
            p = ((counts.get(symbol, 0) + escape * parent) / (total + escape)
                 if total + escape else parent)
            result.append(p)
            parent = p
        return result

    def predict_proba(self, symbol):
        parts = self.component_probabilities(symbol)
        return math.fsum(w * p for w, p in zip(self.weights, parts))

    def observe(self, symbol):
        symbol = self._symbol(symbol)
        contexts = self._contexts()
        parts = self.component_probabilities(symbol)
        p = math.fsum(w * q for w, q in zip(self.weights, parts))
        if not math.isfinite(p) or p <= 0:
            raise ArithmeticError("invalid predictive probability")
        updated = [(1-self.share)*w*q/p + self.share/self.max_order
                   for w, q in zip(self.weights, parts)]
        z = math.fsum(updated)
        self.weights = [w/z for w in updated]
        # Update only after every component has been scored.
        for depth, context in enumerate(contexts):
            entry = self.counts[depth][context]
            entry[0] += 1
            entry[1][symbol] = entry[1].get(symbol, 0) + 1
        self.history.append(symbol)
        return -math.log2(p)

    def score(self, data):
        return math.fsum(self.observe(int(x)) for x in data)


    def predict_distribution(self):
        """Return the complete 256-symbol mixture without mutating state."""
        parent = [1.0 / 256.0] * 256
        components = []
        for depth, context in enumerate(self._contexts()):
            total, counts = self.counts[depth].get(context, (0, {}))
            escape = self.beta * len(counts)
            denominator = total + escape
            if denominator:
                current = [
                    (counts.get(symbol, 0) + escape * parent[symbol]) / denominator
                    for symbol in range(256)
                ]
            else:
                current = list(parent)
            components.append(current)
            parent = current
        distribution = [
            math.fsum(self.weights[k] * components[k][symbol]
                      for k in range(self.max_order))
            for symbol in range(256)
        ]
        normalizer = math.fsum(distribution)
        return [p / normalizer for p in distribution]

    def reset(self):
        self.history.clear()
        self.weights = [1.0/self.max_order] * self.max_order
        self.counts = [defaultdict(lambda: [0, {}]) for _ in range(self.max_order)]
