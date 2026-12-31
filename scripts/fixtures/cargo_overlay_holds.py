"""Typical holds for the cargo overlay, shared by the saved text and the check that compares it."""

from types import SimpleNamespace


def _hold(items, current, capacity, materials=None, names=None):
    return SimpleNamespace(cargo_items=items, current_cargo=current, max_cargo=capacity,
                           materials_collected=materials or {}, materials_localized_names=names or {},
                           MATERIAL_GRADES={'Iron': 1, 'Selenium': 4})


# name: (hold, tph, eta, value)
HOLDS = {
    'empty': (_hold({}, 0, 512), None, None, 0),
    'no_capacity': (_hold({}, 0, 0), 0.0, None, 0),
    'total_only': (_hold({}, 37, 200), None, None, 0),
    'mining': (_hold({'Platinum': 120, 'Limpet': 64, 'Low Temperature Diamonds': 8, 'Osmium': 140}, 332, 512),
               412.6, '23 min', 34_560_000),
    'value_off': (_hold({'Painite': 12, 'Limpet': 300}, 312, 720), 88.2, '3 min', 0),
    'long_names': (_hold({'Methanol Monohydrate Crystals': 5, '$liquid_oxygen': 1024}, 1029, 1200), None, None, 1_250_000_000),
    'materials': (_hold({'Platinum': 3}, 3, 512, {'Iron': 9, 'Selenium': 3, 'Unknownium': 1}, {'Selenium': 'Selen'}),
                  10.0, None, 900_000),
}
