"""Body measurement: weight and height.

Each measure follows the Health Connect record named in its ``adopted_from``: its fields
(in snake_case), units and valid ranges are Health Connect's.
"""

from __future__ import annotations

from fitbot.domain.record import POINT, Measure
from fitbot.utils.schema import Field

GROUP = "body"

WEIGHT = Measure(
    "weight", GROUP, "Body weight at a point in time.", POINT,
    (Field("weight", "number", "body weight", unit="kg", required=True, low=0, high=1000),),
    adopted_from="Health Connect WeightRecord",
)

HEIGHT = Measure(
    "height", GROUP, "Height at a point in time.", POINT,
    (Field("height", "number", "height", unit="m", required=True, low=0, high=3),),
    adopted_from="Health Connect HeightRecord",
)

MEASURES = (WEIGHT, HEIGHT)
