from __future__ import annotations

import unittest

from tests.helpers import load_fixture


class PoolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save, self.db, self.pools = load_fixture()

    def test_pool_sizes_and_unlocks(self) -> None:
        p0 = self.pools.for_player(self.save.player(0), self.save, self.db)
        p1 = self.pools.for_player(self.save.player(1), self.save, self.db)
        self.assertEqual(len(p0), 91)
        self.assertEqual(len(p1), 85)
        self.assertEqual(len(self.db), 596)
        self.assertTrue(all(c.multiplayer != "SingleplayerOnly" for c in p0 + p1))


if __name__ == "__main__":
    unittest.main()
