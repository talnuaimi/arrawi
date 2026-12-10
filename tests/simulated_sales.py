"""A made-up sales table for the package tests: no real rows, no real figures.

The columns follow the shape of a property sales download (area, type, price, size, rooms, month), but every
area name and every number is invented here, the same way each time.

    frame = sales()                          # a pandas DataFrame
    documentation = DOCUMENTATION            # one line for each column, as a user would write it
"""
import numpy as np
import pandas as pd

# (area, flats, share of flats sold off-plan, typical flat size in square metres, price per square metre in AED)
AREAS = [
    ("Al Waha", 420, 1.00, 70, 13000), ("Creek Side", 330, 0.70, 80, 16000), ("Harbour Point", 260, 0.40, 95, 22000),
    ("Sand Dunes", 210, 0.90, 60, 11000), ("Green Park", 180, 0.50, 85, 14000), ("Old Town", 150, 0.10, 75, 15000),
    ("PALM GARDENS", 120, 0.30, 170, 30000), ("Sea View", 100, 0.60, 110, 20000), ("Date Grove", 80, 0.80, 65, 12000),
    ("Lake District", 64, 0.50, 90, 17000), ("North Bay", 55, 0.20, 100, 18000), ("Pearl Square", 30, 0.50, 120, 25000),
    ("Falcon Ridge", 20, 0.00, 140, 9000), ("Coral Hills", 12, 1.00, 80, 10000),
]
ROOMS = ["Studio", "1 B/R", "2 B/R", "3 B/R"]
VILLAS = 250
OFFICES = 90
MONTHS = {"2026-08-01": 0.34, "2026-09-01": 0.31, "2026-10-01": 0.35}

DOCUMENTATION = {
    "transaction_number": "The registration number of the sale.",
    "transaction_date": "The day the sale was registered.",
    "transaction_month": "The first day of the month of transaction_date.",
    "registration_type": "'Off-Plan' (sold before the building is finished) or 'Ready'.",
    "area": "The area, as the land department names it. Some names are in capitals.",
    "property_sub_type": "What the property is: 'Flat', 'Villa' or 'Office'.",
    "amount_aed": "The amount registered for the sale, in UAE dirhams.",
    "property_size_sqm": "The area of the whole property, in square metres.",
    "rooms": "'Studio', '1 B/R', '2 B/R' or '3 B/R'. Offices say 'Office'.",
    "buyers": "The number of buyers.",
}


def sales(seed=7):
    """About 2,400 made-up sales, the same every time."""
    random = np.random.default_rng(seed)
    rows = []

    def add(area, kind, off_plan, size, per_metre, rooms):
        size = round(float(size * random.uniform(0.7, 1.3)), 2)
        price = round(size * per_metre * random.uniform(0.85, 1.15) * (1.08 if off_plan else 1.0), -3)
        rows.append({"area": area, "property_sub_type": kind, "registration_type": "Off-Plan" if off_plan else "Ready",
                     "amount_aed": price, "property_size_sqm": size, "rooms": rooms})

    for area, flats, share, size, per_metre in AREAS:
        off = round(flats * share)
        for number in range(flats):
            rooms = ROOMS[number % len(ROOMS)]
            add(area, "Flat", number < off, size * (0.5 + 0.35 * ROOMS.index(rooms)), per_metre, rooms)
    for number in range(VILLAS):
        add(AREAS[number % 5][0], "Villa", number % 3 == 0, 350, 9000, "3 B/R")
    for number in range(OFFICES):
        add(AREAS[number % 4][0], "Office", number % 2 == 0, 120, 15000, "Office")

    frame = pd.DataFrame(rows).sample(frac=1, random_state=seed).reset_index(drop=True)
    months = random.choice(list(MONTHS), size=len(frame), p=list(MONTHS.values()))
    frame.insert(0, "transaction_month", pd.to_datetime(months))
    frame.insert(0, "transaction_date", frame["transaction_month"] + pd.to_timedelta(random.integers(0, 28, len(frame)), unit="D"))
    frame.insert(0, "transaction_number", [f"T-{10000 + n}" for n in range(len(frame))])
    frame["buyers"] = random.choice([1, 1, 1, 2], size=len(frame))
    return frame
