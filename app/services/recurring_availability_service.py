from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.models.recurring_availability import (
    RecurringAvailability,
)
from app.models.recurring_availability_db import (
    RecurringAvailabilityDB,
)
from app.models.time_block import (
    BlockType,
    TimeBlock,
)
from app.repositories.recurring_availability_repository import (
    RecurringAvailabilityRepository,
)


class RecurringAvailabilityService:
    def __init__(
        self,
        repository: RecurringAvailabilityRepository | None = None,
    ):
        self.repository = (
            repository
            or RecurringAvailabilityRepository()
        )

    def create(
        self,
        db: Session,
        availability: RecurringAvailability,
    ) -> RecurringAvailabilityDB:
        return self.repository.create(
            db,
            availability,
        )

    def get_for_user(
        self,
        db: Session,
        user_id: int,
    ) -> list[RecurringAvailabilityDB]:
        return self.repository.get_by_user_id(
            db,
            user_id,
        )

    def set_active(
        self,
        db: Session,
        availability_id: int,
        user_id: int,
        active: bool,
    ) -> RecurringAvailabilityDB | None:
        return self.repository.set_active(
            db,
            availability_id=availability_id,
            user_id=user_id,
            active=active,
        )

    def get_active_for_date(
        self,
        db: Session,
        user_id: int,
        target_date: date,
    ) -> list[RecurringAvailabilityDB]:
        weekday = target_date.weekday()

        return [
            availability
            for availability
            in self.repository.get_active_by_user_id(
                db,
                user_id,
            )
            if availability.weekday == weekday
        ]

    def resolve_day_hours(
        self,
        db: Session,
        user_id: int,
        target_date: date,
        fallback_start_hour: int,
        fallback_end_hour: int,
    ) -> tuple[int, int]:
        availabilities = self.get_active_for_date(
            db,
            user_id=user_id,
            target_date=target_date,
        )

        if not availabilities:
            return (
                fallback_start_hour,
                fallback_end_hour,
            )

        start_hour = min(
            availability.start_time.hour
            for availability in availabilities
        )

        latest_end = max(
            availability.end_time
            for availability in availabilities
        )

        end_hour = latest_end.hour

        if (
            latest_end.minute > 0
            or latest_end.second > 0
            or latest_end.microsecond > 0
        ):
            end_hour += 1
        return start_hour, end_hour

    def build_unavailable_blocks(
        self,
        db: Session,
        user_id: int,
        target_date: date,
    ) -> list[TimeBlock]:

        availabilities = self.get_active_for_date(
            db,
            user_id=user_id,
            target_date=target_date,
        )

        if not availabilities:
            return []

        intervals = sorted(
            [
                (
                    datetime.combine(
                        target_date,
                        availability.start_time,
                    ),
                    datetime.combine(
                        target_date,
                        availability.end_time,
                    ),
                )
                for availability in availabilities
            ],
            key=lambda interval: interval[0],
        )

        merged_intervals = []

        for start, end in intervals:

            if not merged_intervals:
                merged_intervals.append((start, end))
                continue

            previous_start, previous_end = (
                merged_intervals[-1]
            )

            if start <= previous_end:

                merged_intervals[-1] = (
                    previous_start,
                    max(previous_end, end),
                )

            else:
                merged_intervals.append((start, end))

        first_start = merged_intervals[0][0]
        last_end = merged_intervals[-1][1]

        day_start = first_start.replace(
            minute=0,
            second=0,
            microsecond=0,
        )

        day_end = last_end.replace(
            minute=0,
            second=0,
            microsecond=0,
        )

        if last_end > day_end:
            day_end += timedelta(hours=1)

        blocks: list[TimeBlock] = []

        def add_unavailable_block(
            start: datetime,
            end: datetime,
        ) -> None:

            if start >= end:
                return

            blocks.append(
                TimeBlock(
                    start_time=start,
                    end_time=end,
                    title="No disponible",
                    block_type=BlockType.BREAK,
                )
            )

        add_unavailable_block(
            day_start,
            first_start,
        )

        for current, following in zip(
            merged_intervals,
            merged_intervals[1:],
        ):

            add_unavailable_block(
                current[1],
                following[0],
            )

        add_unavailable_block(
            last_end,
            day_end,
        )

        return blocks