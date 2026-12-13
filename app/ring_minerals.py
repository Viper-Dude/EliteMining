"""Ring Mining Reference and the ring types each mineral can be mined in."""

RING_DATA = {
    "Icy": {
        "laser_high": ["Low Temperature Diamonds"],
        "laser_low": ["Bromellite", "Hydrogen Peroxide", "Liquid Oxygen", "Lithium Hydroxide",
                     "Methane Clathrate", "Methanol Monohydrate Crystals", "Tritium", "Water"],
        "core_high": ["Alexandrite", "Grandidierite", "Low Temperature Diamonds", "Void Opals"],
        "core_low": ["Bromellite"]
    },
    "Metallic": {
        "laser_high": ["Osmium", "Painite", "Platinum"],
        "laser_low": ["Bertrandite", "Gallite", "Gold", "Indite", "Palladium", "Praseodymium", "Samarium", "Silver"],
        "core_high": ["Monazite", "Rhodplumsite", "Serendibite"],
        "core_low": ["Painite", "Platinum"]
    },
    "Metal-Rich": {
        "laser_high": ["Osmium"],
        "laser_low": ["Bertrandite", "Coltan", "Gallite", "Gold", "Indite", "Lepidolite",
                     "Praseodymium", "Samarium", "Silver", "Uraninite"],
        "core_high": ["Alexandrite", "Monazite", "Rhodplumsite", "Serendibite"],
        "core_low": ["Painite", "Platinum"]
    },
    "Rocky": {
        "laser_high": [],
        "laser_low": ["Bauxite", "Cobalt", "Coltan", "Gallite", "Indite", "Lepidolite",
                     "Rutile", "Samarium", "Uraninite"],
        "core_high": ["Alexandrite", "Benitoite", "Monazite", "Musgravite", "Serendibite"],
        "core_low": []
    }
}


def _mining_methods_by_ring():
    methods = {}
    for ring_type, groups in RING_DATA.items():
        # The Reference's saved section names use a hyphen. Search uses the journal name.
        ring_type = ring_type.replace("-", " ")
        for group, minerals in groups.items():
            method = group.split("_", 1)[0]
            for mineral in minerals:
                rings = methods.setdefault(mineral, {})
                existing = rings.get(ring_type)
                rings[ring_type] = "both" if existing and existing != method else method
    return methods


MINING_METHOD_BY_RING = _mining_methods_by_ring()
