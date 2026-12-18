from __future__ import annotations

import unittest

from sts2.rng import Rng, f32

from tests.helpers import load_fixture


class RngTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, _, _ = load_fixture()

    def test_saved_state_and_rewind_counter(self) -> None:
        rng = self.save.player(0).rewards_rng
        original = rng.copy()
        self.assertEqual(rng.counter, 104)
        rng.rewind(15)
        self.assertEqual(rng.counter, 89)
        # Advancing again consumes the same stream, restoring the saved state.
        for _ in range(15):
            rng.next_float(1.0)
        self.assertEqual(rng.counter, original.counter)
        self.assertEqual(rng.s, original.s)

    def test_copy_is_independent(self) -> None:
        rng = self.save.player(0).rewards_rng
        clone = rng.copy()
        clone.next_float()
        self.assertNotEqual(clone.counter, rng.counter)
        self.assertEqual(rng.counter, 104)

    def test_rewind_rejects_underflow(self) -> None:
        rng = Rng(1, 2, 3, 4, counter=2)
        with self.assertRaises(ValueError):
            rng.rewind(3)

    def test_next_float_is_float32(self) -> None:
        rng = Rng(1, 2, 3, 4, counter=0)
        value = rng.next_float(1.0)
        self.assertTrue(0.0 <= value < 1.0)
        self.assertEqual(rng.counter, 1)

    def test_next_float_range_rounds_bounds_and_width_to_float32(self) -> None:
        # The old all-double formula returns 0.9959494471549988 for draw 7.
        rng = Rng(1, 2, 3, 4, counter=0)
        values = [rng.next_float_range(0.95, 1.05) for _ in range(8)]
        self.assertEqual(values[7], 0.995949387550354)
        self.assertEqual(rng.counter, 8)
        # Both the bounds and the width are float32 constants in the game.
        self.assertEqual(f32(0.95), 0.949999988079071)
        self.assertEqual(f32(1.05), 1.0499999523162842)

    def test_next_bool_matches_next_int_two(self) -> None:
        rng = Rng(1, 2, 3, 4, counter=0)
        reference = rng.copy()
        for _ in range(256):
            self.assertEqual(rng.next_bool(), reference.next_int(0, 2) == 0)
        self.assertEqual(rng.counter, reference.counter)


if __name__ == "__main__":
    unittest.main()
