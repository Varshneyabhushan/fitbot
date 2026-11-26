"""Vitals: resting heart rate, heart-rate variability, oxygen saturation and respiratory
rate.

Each measure follows the Health Connect record named in its ``adopted_from``: its fields
(in snake_case), units and valid ranges are Health Connect's.
"""

from __future__ import annotations

from fitbot.domain.record import POINT, Measure
from fitbot.utils.schema import Field

GROUP = "vitals"

RESTING_HEART_RATE = Measure(
    "resting_heart_rate", GROUP, "Resting heart rate at a point in time.", POINT,
    (Field("beats_per_minute", "integer", "resting heart rate", unit="bpm", required=True,
           low=1, high=300),),
    adopted_from="Health Connect RestingHeartRateRecord",
)

HEART_RATE_VARIABILITY_RMSSD = Measure(
    "heart_rate_variability_rmssd", GROUP,
    "Heart-rate variability at a point in time, as the root mean square of successive "
    "differences between beats.", POINT,
    (Field("heart_rate_variability_millis", "number", "RMSSD", unit="ms", required=True,
           low=1, high=200),),
    adopted_from="Health Connect HeartRateVariabilityRmssdRecord",
)

OXYGEN_SATURATION = Measure(
    "oxygen_saturation", GROUP, "Blood oxygen saturation at a point in time.", POINT,
    (Field("percentage", "number", "oxygen saturation", unit="%", required=True,
           low=0, high=100),),
    adopted_from="Health Connect OxygenSaturationRecord",
)

RESPIRATORY_RATE = Measure(
    "respiratory_rate", GROUP, "Breathing rate at a point in time.", POINT,
    (Field("rate", "number", "breaths per minute", unit="/min", required=True,
           low=0, high=1000),),
    adopted_from="Health Connect RespiratoryRateRecord",
)

MEASURES = (RESTING_HEART_RATE, HEART_RATE_VARIABILITY_RMSSD, OXYGEN_SATURATION,
            RESPIRATORY_RATE)
