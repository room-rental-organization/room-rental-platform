import unittest
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from app.models.amenity import Amenity
from app.models.listing import Listing
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.saved_search import SavedSearch
from app.models.vacancy import Vacancy
from app.services.saved_search_alert_service import SavedSearchAlertService


class SavedSearchAlertServiceTests(unittest.TestCase):
    @staticmethod
    def make_search(**values: object) -> SavedSearch:
        tenant_id = values.pop("tenant_id", 6)
        values.setdefault("amenities", [])
        return SavedSearch(tenant_id=tenant_id, **values)

    @staticmethod
    def make_listing(**values: object) -> Listing:
        defaults = {
            "listing_id": 12,
            "title": "Sunny room",
            "room_type": "single_room",
            "monthly_rent": Decimal("4200.00"),
            "address": "12 Example Road, Rosebank, Johannesburg",
            "area": SimpleNamespace(name="Rosebank"),
            "amenities": [],
            "status": "active",
        }
        return Listing(**(defaults | values))

    def test_matches_location_rent_room_type_and_amenities(self) -> None:
        search = self.make_search(
            location="Rosebank, Johannesburg",
            room_type="single_room",
            minimum_rent=Decimal("3000.00"),
            maximum_rent=Decimal("5000.00"),
            amenities=[Amenity(name="wifi")],
        )
        listing = self.make_listing(amenities=[Amenity(name="wifi")])

        self.assertTrue(SavedSearchAlertService._matches(search, listing))

    def test_rejects_listing_outside_search_criteria(self) -> None:
        search = self.make_search(
            location="Rosebank",
            room_type="single_room",
            maximum_rent=Decimal("4000.00"),
        )

        self.assertFalse(
            SavedSearchAlertService._matches(search, self.make_listing()),
        )

    def test_only_active_listings_are_enqueued(self) -> None:
        db = Mock()
        service = SavedSearchAlertService(db)

        service.notify_for_approved_listing(self.make_listing(status="pending"))

        db.add.assert_not_called()
        db.commit.assert_not_called()

    def test_approval_is_enqueued_without_synchronous_delivery(self) -> None:
        db = Mock()
        service = SavedSearchAlertService(db)

        service.notify_for_approved_listing(self.make_listing())

        event = db.add.call_args.args[0]
        self.assertIsInstance(event, NotificationOutboxEvent)
        self.assertEqual(event.event_type, "listing_approved")
        self.assertEqual(event.listing_id, 12)
        self.assertEqual(event.status, "pending")
        db.commit.assert_not_called()

    def test_matching_opted_in_searches_return_deduplicated_tenant_ids(
        self,
    ) -> None:
        timestamp = datetime(2026, 11, 12, 12)
        search = self.make_search(
            tenant_id=6,
            location="Rosebank",
            alerts_enabled=True,
            alerts_opted_in_at=datetime(2026, 11, 1),
        )
        matching_search = self.make_search(
            tenant_id=6,
            location="Johannesburg",
            alerts_enabled=True,
            alerts_opted_in_at=datetime(2026, 11, 2),
        )
        db = Mock()
        db.scalars.return_value.yield_per.return_value = [
            search,
            matching_search,
        ]
        service = SavedSearchAlertService(db)

        tenant_ids = service.matching_tenant_ids(
            self.make_listing(),
            event_created_at=timestamp,
        )

        self.assertEqual(tenant_ids, [6])

    def test_vacancy_search_matching_uses_vacancy_rent(self) -> None:
        search = self.make_search(
            saved_search_id=9,
            location="Rosebank",
            maximum_rent=Decimal("4000.00"),
            alerts_enabled=True,
            alerts_opted_in_at=datetime(2026, 11, 1),
        )
        db = Mock()
        db.scalars.return_value.yield_per.return_value = [search]
        service = SavedSearchAlertService(db)
        vacancy = Vacancy(monthly_rent=Decimal("3500.00"))

        search_ids = service.matching_search_ids_for_vacancy(
            vacancy,
            self.make_listing(),
            event_created_at=datetime(2026, 12, 1),
        )

        self.assertEqual(search_ids, [search.saved_search_id])


if __name__ == "__main__":
    unittest.main()
