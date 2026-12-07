import unittest
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.area import Area
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.user import User
from app.models.vacancy import Vacancy
from app.repositories.listing_repository import ListingRepository
from app.services.listing_service import ListingService


class ListingRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.repository = ListingRepository(self.session)
        self._next_moderation_id = 0

        @event.listens_for(self.session, "before_flush")
        def assign_moderation_ids(
            session: Session,
            _flush_context: object,
            _instances: object,
        ) -> None:
            for item in session.new:
                if (
                    isinstance(item, ListingModeration)
                    and item.moderation_id is None
                ):
                    self._next_moderation_id += 1
                    item.moderation_id = self._next_moderation_id

        self.session.add_all(
            [
                User(
                    user_id=1,
                    full_name="Test Admin",
                    phone_no="555-0100",
                    email="admin@example.test",
                ),
                Area(area_id=1, name="Test area"),
            ],
        )
        self.session.commit()

    def tearDown(self) -> None:
        self.session.close()
        self.engine.dispose()

    @staticmethod
    def make_listing(
        listing_id: int,
        status: str,
        created_at: datetime,
    ) -> Listing:
        return Listing(
            listing_id=listing_id,
            landlord_id=1,
            area_id=1,
            title=f"Room {listing_id}",
            description="A test room.",
            room_type="single_room",
            monthly_rent=Decimal("4200.00"),
            deposit_amount=Decimal("4200.00"),
            address="Test address",
            date_available=date(2026, 11, 1),
            status=status,
            created_at=created_at,
        )

    def add_decision(
        self,
        listing_id: int,
        decision: str,
        decided_at: datetime,
        reason: str | None = None,
    ) -> ListingModeration:
        if self.session.get(Listing, listing_id) is None:
            self.session.add(
                self.make_listing(
                    listing_id,
                    "active",
                    decided_at,
                ),
            )
            self.session.flush()

        moderation = self.repository.add_moderation_decision(
            listing_id=listing_id,
            admin_id=1,
            decision=decision,
            reason=reason,
        )
        moderation.decided_at = decided_at
        self.session.commit()
        return moderation

    def test_lists_pending_listings_in_creation_order(self) -> None:
        self.session.add_all(
            [
                self.make_listing(10, "pending", datetime(2026, 10, 27, 10)),
                self.make_listing(20, "active", datetime(2026, 10, 26, 10)),
                self.make_listing(30, "pending", datetime(2026, 10, 26, 10)),
            ],
        )
        self.session.commit()

        result = self.repository.list_pending_listings()

        self.assertEqual([listing.listing_id for listing in result], [30, 10])

    def test_lists_active_listings_in_creation_order(self) -> None:
        self.session.add_all(
            [
                self.make_listing(10, "active", datetime(2026, 10, 27, 10)),
                self.make_listing(20, "pending", datetime(2026, 10, 28, 10)),
                self.make_listing(30, "active", datetime(2026, 10, 26, 10)),
            ],
        )
        self.session.commit()

        result = self.repository.list_active_listings()

        self.assertEqual([listing.listing_id for listing in result], [10, 30])

    def test_lists_full_moderation_history_newest_first(self) -> None:
        self.add_decision(
            10,
            "approved",
            datetime(2026, 10, 26, 10),
            "First review",
        )
        self.add_decision(
            10,
            "rejected",
            datetime(2026, 10, 27, 10),
            "Updated review",
        )

        result = self.repository.list_moderation_history(10)

        self.assertEqual(
            [moderation.decision for moderation in result],
            ["rejected", "approved"],
        )
        self.assertEqual(
            [moderation.reason for moderation in result],
            ["Updated review", "First review"],
        )

    def test_returns_latest_decision_for_each_requested_listing(self) -> None:
        self.add_decision(10, "approved", datetime(2026, 10, 26, 10))
        self.add_decision(10, "rejected", datetime(2026, 10, 27, 10))
        self.add_decision(20, "approved", datetime(2026, 10, 26, 11))
        self.add_decision(30, "approved", datetime(2026, 10, 28, 9))

        result = self.repository.get_latest_moderation_decisions([10, 20])

        self.assertEqual(result, {10: "rejected", 20: "approved"})

    def test_uses_moderation_id_to_break_timestamp_ties(self) -> None:
        decided_at = datetime(2026, 10, 27, 10, 0)
        first = self.add_decision(10, "approved", decided_at)
        second = self.add_decision(10, "rejected", decided_at)

        result = self.repository.get_latest_moderation_decisions([10])

        self.assertGreater(second.moderation_id, first.moderation_id)
        self.assertEqual(result, {10: "rejected"})

    def test_returns_empty_mapping_for_no_requested_listings(self) -> None:
        result = self.repository.get_latest_moderation_decisions([])

        self.assertEqual(result, {})

    def test_listing_reads_work_when_the_inventory_column_is_absent(self) -> None:
        listing = self.make_listing(505, "active", datetime(2026, 10, 1))
        listing.latitude = -26.13
        listing.longitude = 28.06
        self.session.add(listing)
        self.session.flush()
        self.add_decision(505, "approved", datetime(2026, 10, 2))
        self.session.commit()

        fields = ", ".join(column.name for column in Listing.__table__.columns if column.name != "rentable_space_id")
        self.session.execute(text(f"CREATE TABLE pre_inventory_listings AS SELECT {fields} FROM listings"))
        self.session.execute(text("DROP TABLE listings"))
        self.session.execute(text("ALTER TABLE pre_inventory_listings RENAME TO listings"))
        self.session.commit()
        self.session.expunge_all()

        service = ListingService(self.repository)
        self.assertEqual([row.listing_id for row in service.list_public_listings()], [505])
        self.assertEqual(service.get_public_listing(505).listing_id, 505)
        self.assertEqual(service.get_public_listing_location(505).approximate_latitude, -26.13)
        self.assertEqual([row.listing_id for row in self.repository.list_for_landlord(1)], [505])

    def test_public_listing_search_has_constant_queries_and_preserves_visibility(
        self,
    ) -> None:
        listings = [
            self.make_listing(
                listing_id,
                "active",
                datetime(2026, 10, 1, 0, listing_id % 60),
            )
            for listing_id in range(100, 140)
        ]
        open_listing = self.make_listing(
            200,
            "active",
            datetime(2026, 10, 2),
        )
        upcoming_only = self.make_listing(
            201,
            "active",
            datetime(2026, 10, 3),
        )
        rejected = self.make_listing(
            202,
            "active",
            datetime(2026, 10, 4),
        )
        self.session.add_all(
            listings + [open_listing, upcoming_only, rejected],
        )
        self.session.flush()
        self.session.add_all(
            [
                ListingModeration(
                    moderation_id=1000 + listing.listing_id,
                    listing_id=listing.listing_id,
                    admin_id=1,
                    decision=(
                        "rejected" if listing.listing_id == 202 else "approved"
                    ),
                    decided_at=datetime(2026, 10, 5),
                )
                for listing in listings + [open_listing, upcoming_only, rejected]
            ],
        )
        self.session.add_all(
            [
                Vacancy(
                    vacancy_id=300,
                    listing_id=open_listing.listing_id,
                    availability_date=date(2026, 10, 1),
                    monthly_rent=Decimal("4200.00"),
                    status="open",
                ),
                Vacancy(
                    vacancy_id=301,
                    listing_id=upcoming_only.listing_id,
                    availability_date=date(2026, 10, 1),
                    monthly_rent=Decimal("4200.00"),
                    status="upcoming",
                ),
            ],
        )
        self.session.commit()

        statements: list[str] = []

        def capture_statement(
            _connection,
            _cursor,
            statement: str,
            _parameters,
            _context,
            _executemany,
        ) -> None:
            statements.append(statement)

        event.listen(self.engine, "before_cursor_execute", capture_statement)
        try:
            result = ListingService(self.repository).list_public_listings()
        finally:
            event.remove(
                self.engine,
                "before_cursor_execute",
                capture_statement,
            )

        self.assertEqual(len(result), 41)
        self.assertIn(200, [listing.listing_id for listing in result])
        self.assertNotIn(201, [listing.listing_id for listing in result])
        self.assertNotIn(202, [listing.listing_id for listing in result])
        self.assertEqual(len(statements), 3)
        self.assertEqual(
            sum("FROM VACANCIES" in statement.upper() for statement in statements),
            1,
        )


if __name__ == "__main__":
    unittest.main()
