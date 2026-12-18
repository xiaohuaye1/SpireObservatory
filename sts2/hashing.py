"""Game-compatible string hashing helpers.

``StringHelper.GetDeterministicHashCode`` uses XXH64 over the UTF-8 bytes with
seed zero.  The run seed and the per-event/player RNG derivation both depend on
it, so it is needed for arbitrary-save simulations.
"""
from __future__ import annotations

PRIME64_1 = 0x9E3779B185EBCA87
PRIME64_2 = 0xC2B2AE3D27D4EB4F
PRIME64_3 = 0x165667B19E3779F9
PRIME64_4 = 0x85EBCA77C2B2AE63
PRIME64_5 = 0x27D4EB2F165667C5
MASK64 = (1 << 64) - 1


def _rotl(value: int, amount: int) -> int:
    return ((value << amount) | (value >> (64 - amount))) & MASK64


def _round(acc: int, lane: int) -> int:
    acc = (acc + lane * PRIME64_2) & MASK64
    acc = _rotl(acc, 31)
    return (acc * PRIME64_1) & MASK64


def _merge_round(acc: int, value: int) -> int:
    value = _round(0, value)
    acc ^= value
    return (acc * PRIME64_1 + PRIME64_4) & MASK64


def xxh64(data: bytes, seed: int = 0) -> int:
    """XXH64 of bytes with the default Microsoft ``System.IO.Hashing`` setup."""
    length = len(data)
    index = 0
    if length >= 32:
        v1 = (seed + PRIME64_1 + PRIME64_2) & MASK64
        v2 = (seed + PRIME64_2) & MASK64
        v3 = seed & MASK64
        v4 = (seed - PRIME64_1) & MASK64
        limit = length - 32
        while index <= limit:
            v1 = _round(v1, int.from_bytes(data[index : index + 8], "little"))
            v2 = _round(
                v2, int.from_bytes(data[index + 8 : index + 16], "little")
            )
            v3 = _round(
                v3, int.from_bytes(data[index + 16 : index + 24], "little")
            )
            v4 = _round(
                v4, int.from_bytes(data[index + 24 : index + 32], "little")
            )
            index += 32
        acc = (
            _rotl(v1, 1) + _rotl(v2, 7) + _rotl(v3, 12) + _rotl(v4, 18)
        ) & MASK64
        acc = _merge_round(acc, v1)
        acc = _merge_round(acc, v2)
        acc = _merge_round(acc, v3)
        acc = _merge_round(acc, v4)
    else:
        acc = (seed + PRIME64_5) & MASK64
    acc = (acc + length) & MASK64
    while index + 8 <= length:
        lane = int.from_bytes(data[index : index + 8], "little")
        k1 = _round(0, lane)
        acc ^= k1
        acc = (_rotl(acc, 27) * PRIME64_1 + PRIME64_4) & MASK64
        index += 8
    if index + 4 <= length:
        lane = int.from_bytes(data[index : index + 4], "little")
        acc ^= (lane * PRIME64_1) & MASK64
        acc = (_rotl(acc, 23) * PRIME64_2 + PRIME64_3) & MASK64
        index += 4
    while index < length:
        acc ^= (data[index] * PRIME64_5) & MASK64
        acc = (_rotl(acc, 11) * PRIME64_1) & MASK64
        index += 1
    acc ^= acc >> 33
    acc = (acc * PRIME64_2) & MASK64
    acc ^= acc >> 29
    acc = (acc * PRIME64_3) & MASK64
    acc ^= acc >> 32
    return acc & MASK64


def deterministic_hash(text: str) -> int:
    """StringHelper.GetDeterministicHashCode: XXH64(UTF-8, seed=0)."""
    return xxh64(text.encode("utf-8"), 0)
