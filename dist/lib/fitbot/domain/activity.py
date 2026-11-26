"""Activity: steps, distance, total calories burned, and exercise sessions.

Each measure follows the Health Connect record named in its ``adopted_from``: its fields
(in snake_case), units and valid ranges are Health Connect's.
"""

from __future__ import annotations

from fitbot.domain.record import INTERVAL, Measure
from fitbot.utils.schema import Field

GROUP = "activity"

STEPS = Measure(
    "steps", GROUP, "Steps taken over an interval.", INTERVAL,
    (Field("count", "integer", "steps taken in the interval", unit="steps", required=True,
           low=1, high=1_000_000),),
    adopted_from="Health Connect StepsRecord",
)

DISTANCE = Measure(
    "distance", GROUP, "Distance travelled over an interval.", INTERVAL,
    (Field("distance", "number", "distance travelled", unit="m", required=True,
           low=0, high=1_000_000),),
    adopted_from="Health Connect DistanceRecord",
)

TOTAL_CALORIES_BURNED = Measure(
    "total_calories_burned", GROUP,
    "All energy burned over an interval: activity and basal metabolic rate.", INTERVAL,
    (Field("energy", "number", "all energy burned", unit="kcal", required=True,
           low=0, high=1_000_000),),
    adopted_from="Health Connect TotalCaloriesBurnedRecord",
)

EXERCISE_SESSION = Measure(
    "exercise_session", GROUP, "A session of exercise of one type.", INTERVAL,
    (Field("activity_name", "text", "the activity, in the source's own words"),),
    adopted_from="Health Connect ExerciseSessionRecord; activity_name from Open mHealth "
                 "physical activity",
)

MEASURES = (STEPS, DISTANCE, TOTAL_CALORIES_BURNED, EXERCISE_SESSION)
