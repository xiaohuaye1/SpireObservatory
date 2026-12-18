"""The exact RNG used by Slay the Spire 2.

The underlying generator is xoshiro256** seeded through SplitMix64.  The game
wraps it in ``MegaCrit.Sts2.Core.Random.Rng`` and stores the four state words
plus a call counter in save files.  The counter is incremented by every public
``Next*`` call; this module preserves that convention.

Important save-file rule: a serialized RNG is the *next* state.  Rewind it only
when replaying history, never to "preview" the next reward.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any, Iterable, TypeVar

MASK64 = (1 << 64) - 1
_INV_2_53 = 1.0 / 9007199254740992.0


def shuffle(items, rng):
    """ListExtensions.UnstableShuffle on a private list."""
    values = list(items)
    for i in range(len(values) - 1, 0, -1):
        j = rng.next_int(0, i + 1)
        values[i], values[j] = values[j], values[i]
    return values


def f32(value: float) -> float:
    """Round-trip a value through a C# ``float`` (IEEE binary32)."""
    return struct.unpack("f", struct.pack("f", float(value)))[0]


def _rotl64(value: int, shift: int) -> int:
    return ((value << shift) | (value >> (64 - shift))) & MASK64


def _rotr64(value: int, shift: int) -> int:
    return ((value >> shift) | (value << (64 - shift))) & MASK64


def _splitmix64(state: int) -> tuple[int, int]:
    state = (state + 0x9E3779B97F4A7C15) & MASK64
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    z ^= z >> 31
    return state, z


@dataclass(frozen=True)
class RngState:
    s0: int
    s1: int
    s2: int
    s3: int
    counter: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RngState":
        return cls(
            s0=int(data["s0"]),
            s1=int(data["s1"]),
            s2=int(data["s2"]),
            s3=int(data["s3"]),
            counter=int(data.get("counter", 0)),
        )


class Rng:
    """Python replica of ``MegaCrit.Sts2.Core.Random.Rng``."""

    def __init__(self, s0: int, s1: int, s2: int, s3: int, counter: int = 0) -> None:
        self.s = [s0 & MASK64, s1 & MASK64, s2 & MASK64, s3 & MASK64]
        self.counter = int(counter)

    @classmethod
    def from_state(cls, state: RngState) -> "Rng":
        return cls(state.s0, state.s1, state.s2, state.s3, state.counter)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rng":
        return cls.from_state(RngState.from_dict(data))

    @classmethod
    def from_seed(cls, seed: int) -> "Rng":
        """Replicate ``new Rng(seed)`` (SplitMix64 -> xoshiro256**)."""
        state = seed & MASK64
        words = []
        for _ in range(4):
            state, word = _splitmix64(state)
            words.append(word)
        return cls(*words, counter=0)

    def copy(self) -> "Rng":
        return Rng(*self.s, counter=self.counter)

    def state(self) -> RngState:
        return RngState(*self.s, counter=self.counter)

    # ------------------------------------------------------------------ core
    def _next_raw(self) -> int:
        s0, s1, s2, s3 = self.s
        result = (_rotl64((s1 * 5) & MASK64, 7) * 9) & MASK64
        t = (s1 << 17) & MASK64
        s2 ^= s0
        s3 ^= s1
        s1 ^= s2
        s0 ^= s3
        s2 ^= t
        s3 = _rotl64(s3, 45)
        self.s = [s0 & MASK64, s1 & MASK64, s2 & MASK64, s3 & MASK64]
        return result

    def _next_double_raw(self) -> float:
        return (self._next_raw() >> 11) * _INV_2_53

    # ------------------------------------------------------------ public API
    def next_ulong(self) -> int:
        self.counter += 1
        return self._next_raw()

    def next_double(self) -> float:
        self.counter += 1
        return self._next_double_raw()

    def next_float(self, maximum: float = 1.0) -> float:
        """Equivalent to ``Rng.NextFloat(0, maximum)``."""
        return self.next_float_range(0.0, maximum)

    def next_float_range(self, minimum: float, maximum: float) -> float:
        """Equivalent to ``Rng.NextFloat(float min, float max)``.

        C# takes float32 arguments and performs ``max - min`` in float32 before
        widening to double for the multiply.  Round the bounds and the width to
        float32 here as well; otherwise price rolls can differ by 1 ulp.
        """
        minimum = f32(minimum)
        maximum = f32(maximum)
        if minimum > maximum:
            raise ValueError("minimum must not exceed maximum")
        self.counter += 1
        value = self._next_double_raw()
        width = f32(maximum - minimum)
        return f32(value * width + minimum)

    def next_int(self, minimum: int, maximum: int) -> int:
        """Equivalent to ``Rng.NextInt(int minInclusive, int maxExclusive)``."""
        if minimum >= maximum:
            raise ValueError("minimum must be lower than maximum")
        self.counter += 1
        return minimum + int(self._next_double_raw() * (maximum - minimum))

    def next_bool(self) -> bool:
        self.counter += 1
        # Rng.NextBool is `Random.Next(2) == 0`; Next(2) takes the top bit of
        # the underlying xoshiro word, so it is true when that bit is zero.
        return ((self._next_raw() >> 63) & 1) == 0

    T = TypeVar("T")

    def next_item(self, items: Iterable[T]) -> T:
        items = list(items)
        if not items:
            raise ValueError("cannot select from an empty sequence")
        return items[self.next_int(0, len(items))]

    # --------------------------------------------------------------- history
    def _reverse_state_one(self) -> None:
        a1, b1, c2, d2 = self.s
        d1 = _rotr64(d2, 45)
        k = (b1 ^ c2) & MASK64
        b = k
        # 17 is invertible modulo 64, so six applications of x -> k ^ (x << 17)
        # recover b after the initial (b << 17) xor.
        for _ in range(6):
            b = (k ^ ((b << 17) & MASK64)) & MASK64
        b = (k ^ ((b << 17) & MASK64)) & MASK64
        if (b ^ c2 ^ ((b << 17) & MASK64)) & MASK64 != b1:
            raise ValueError("RNG state cannot be reversed with this algorithm")
        c1 = (c2 ^ ((b << 17) & MASK64)) & MASK64
        d = (d1 ^ b) & MASK64
        a = (a1 ^ d1) & MASK64
        c = (c1 ^ a) & MASK64
        self.s = [a, b, c, d]

    def rewind(self, draws: int) -> "Rng":
        """Undo ``draws`` public RNG calls, including their counter increments."""
        if draws < 0:
            raise ValueError("draws must be non-negative")
        if draws > self.counter:
            raise ValueError(
                f"cannot rewind {draws} draws from counter {self.counter}"
            )
        for _ in range(draws):
            self._reverse_state_one()
        self.counter -= draws
        return self

    def skip(self, draws: int) -> "Rng":
        """Consume raw RNG outputs without computing their consumer values."""
        if draws < 0:
            raise ValueError("draws must be non-negative")
        for _ in range(draws):
            self._next_raw()
        self.counter += draws
        return self


# Historical name used in the exploratory scripts.
StsRng = Rng
