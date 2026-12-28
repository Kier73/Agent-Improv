"""Deterministic integer arithmetic coding for AdaptiveByteModel."""
from __future__ import annotations

import bisect
import struct
import zlib

from .byte_model import AdaptiveByteModel

_MAGIC = b"HIC2"
_TOTAL = 1 << 16
_MASK = (1 << 32) - 1
_HALF = 1 << 31
_QUARTER = 1 << 30
_THREE_QUARTERS = 3 << 30


def _frequencies(probabilities):
    if len(probabilities) != 256:
        raise ValueError("expected 256 byte probabilities")
    total_p = sum(probabilities)
    if not total_p > 0:
        raise ArithmeticError("probability distribution has no mass")
    scaled = [max(1, int((p / total_p) * _TOTAL)) for p in probabilities]
    delta = _TOTAL - sum(scaled)
    order = sorted(range(256), key=lambda i: (
        (probabilities[i] / total_p) * _TOTAL
        - int((probabilities[i] / total_p) * _TOTAL), i
    ), reverse=True)
    if delta > 0:
        q, r = divmod(delta, 256)
        if q:
            scaled = [v + q for v in scaled]
        for i in order[:r]:
            scaled[i] += 1
    elif delta < 0:
        # Remove excess from the least deserving symbols without allowing zero.
        need = -delta
        for i in reversed(order):
            take = min(need, scaled[i] - 1)
            scaled[i] -= take
            need -= take
            if not need:
                break
        if need:
            raise ArithmeticError("cannot normalize integer frequencies")
    cumulative = [0]
    for value in scaled:
        cumulative.append(cumulative[-1] + value)
    if cumulative[-1] != _TOTAL:
        raise ArithmeticError("integer frequency total mismatch")
    return scaled, cumulative


class _BitWriter:
    def __init__(self):
        self.data = bytearray()
        self.byte = 0
        self.used = 0

    def write(self, bit):
        self.byte = (self.byte << 1) | bit
        self.used += 1
        if self.used == 8:
            self.data.append(self.byte)
            self.byte = self.used = 0

    def finish(self):
        if self.used:
            self.data.append(self.byte << (8 - self.used))
            self.byte = self.used = 0
        return bytes(self.data)


class _BitReader:
    def __init__(self, data):
        self.data = data
        self.position = 0

    def read(self):
        if self.position >= len(self.data) * 8:
            self.position += 1
            return 0
        byte = self.data[self.position >> 3]
        bit = (byte >> (7 - (self.position & 7))) & 1
        self.position += 1
        return bit


class _ArithmeticEncoder:
    def __init__(self):
        self.low, self.high = 0, _MASK
        self.pending = 0
        self.writer = _BitWriter()

    def _emit(self, bit):
        self.writer.write(bit)
        for _ in range(self.pending):
            self.writer.write(1 - bit)
        self.pending = 0

    def encode(self, symbol, cumulative):
        span = self.high - self.low + 1
        self.high = self.low + (span * cumulative[symbol + 1] // _TOTAL) - 1
        self.low = self.low + (span * cumulative[symbol] // _TOTAL)
        while True:
            if self.high < _HALF:
                self._emit(0)
            elif self.low >= _HALF:
                self._emit(1)
                self.low -= _HALF
                self.high -= _HALF
            elif self.low >= _QUARTER and self.high < _THREE_QUARTERS:
                self.pending += 1
                self.low -= _QUARTER
                self.high -= _QUARTER
            else:
                break
            self.low = (self.low << 1) & _MASK
            self.high = ((self.high << 1) | 1) & _MASK

    def finish(self):
        self.pending += 1
        self._emit(0 if self.low < _QUARTER else 1)
        return self.writer.finish()


class _ArithmeticDecoder:
    def __init__(self, data):
        self.reader = _BitReader(data)
        self.low, self.high, self.code = 0, _MASK, 0
        for _ in range(32):
            self.code = ((self.code << 1) | self.reader.read()) & _MASK

    def decode(self, cumulative):
        span = self.high - self.low + 1
        value = ((self.code - self.low + 1) * _TOTAL - 1) // span
        symbol = bisect.bisect_right(cumulative, value) - 1
        if not 0 <= symbol < 256:
            raise ValueError("corrupt arithmetic-coded stream")
        self.high = self.low + (span * cumulative[symbol + 1] // _TOTAL) - 1
        self.low = self.low + (span * cumulative[symbol] // _TOTAL)
        while True:
            if self.high < _HALF:
                pass
            elif self.low >= _HALF:
                self.code -= _HALF
                self.low -= _HALF
                self.high -= _HALF
            elif self.low >= _QUARTER and self.high < _THREE_QUARTERS:
                self.code -= _QUARTER
                self.low -= _QUARTER
                self.high -= _QUARTER
            else:
                break
            self.low = (self.low << 1) & _MASK
            self.high = ((self.high << 1) | 1) & _MASK
            self.code = ((self.code << 1) | self.reader.read()) & _MASK
        return symbol


def compress(data, model_factory=AdaptiveByteModel):
    """Encode bytes with an adaptive model; output is self-framed and lossless."""
    raw = bytes(data)
    if len(raw) > 0xFFFFFFFFFFFFFFFF:
        raise ValueError("input too large")
    model = model_factory()
    encoder = _ArithmeticEncoder()
    for symbol in raw:
        _, cumulative = _frequencies(model.predict_distribution())
        encoder.encode(symbol, cumulative)
        model.observe(symbol)
    payload = encoder.finish() if raw else b""
    return _MAGIC + struct.pack(">QI", len(raw), zlib.crc32(raw)) + payload


def decompress(encoded, model_factory=AdaptiveByteModel):
    """Decode a stream produced by compress; rejects unknown/truncated headers."""
    encoded = bytes(encoded)
    if len(encoded) < 16 or encoded[:4] != _MAGIC:
        raise ValueError("invalid heuristic-compression header")
    length, expected_crc = struct.unpack(">QI", encoded[4:16])
    if length == 0:
        if len(encoded) != 16:
            raise ValueError("unexpected payload for empty stream")
        return b""
    if len(encoded) == 16:
        raise ValueError("missing arithmetic payload")
    model = model_factory()
    decoder = _ArithmeticDecoder(encoded[16:])
    output = bytearray()
    for _ in range(length):
        _, cumulative = _frequencies(model.predict_distribution())
        symbol = decoder.decode(cumulative)
        output.append(symbol)
        model.observe(symbol)
    result = bytes(output)\n    if zlib.crc32(result) != expected_crc:\n        raise ValueError("decoded payload checksum mismatch")\n    return result
