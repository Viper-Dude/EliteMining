"""Cargo sharing between mining missions."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
from mining_missions import share_cargo


def mission(mission_id, count, delivered=0, commodity='Platinum', expiry=''):
    return {'mission_id': mission_id, 'commodity': commodity, 'count': count,
            'delivered': delivered, 'expiry': expiry}


def to_mine(shares):
    return sum(left - held for held, left in shares.values())


class ShareCargoTest(unittest.TestCase):
    def test_cargo_counts_once_and_deliveries_are_subtracted(self):
        missions = [mission(1, 100, 20, expiry='2026-01-01'), mission(2, 150, expiry='2026-01-02')]
        shares = share_cargo(missions, {'Platinum': 120})
        self.assertEqual(shares, {1: (80, 80), 2: (40, 150)})
        self.assertEqual(to_mine(shares), 110)

    def test_soonest_deadline_first_and_no_deadline_last(self):
        missions = [mission(1, 50), mission(2, 50, expiry='2026-01-01')]
        self.assertEqual(share_cargo(missions, {'Platinum': 50}), {2: (50, 50), 1: (0, 50)})

    def test_minerals_stay_separate_and_input_is_unchanged(self):
        cargo = {'Platinum': 30, 'Painite': 10}
        shares = share_cargo([mission(1, 40), mission(2, 25, commodity='Painite')], cargo)
        self.assertEqual(to_mine(shares), 25)
        self.assertEqual(cargo, {'Platinum': 30, 'Painite': 10})


if __name__ == '__main__':
    unittest.main()
