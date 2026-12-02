import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.models.amenity import Amenity
from app.models.area import Area
from app.models.tenant_rental_profile import (
    TenantRentalProfile,
    tenant_rental_profile_amenities,
    tenant_rental_profile_locations,
)
from app.models.user import User
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileService,
)


class ReadyToMoveDiscoveryRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        User.__table__.create(self.engine)
        Area.__table__.create(self.engine)
        Amenity.__table__.create(self.engine)
        TenantRentalProfile.__table__.create(self.engine)
        tenant_rental_profile_locations.create(self.engine)
        tenant_rental_profile_amenities.create(self.engine)
        self.db = Session(self.engine)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_discovery_filters_consent_status_and_completeness_then_paginates(
        self,
    ) -> None:
        today = date(2026, 12, 1)
        area_one = Area(area_id=3, name="Rosebank")
        area_two = Area(area_id=4, name="Sandton")
        amenity = Amenity(amenity_id=5, name="Parking")
        self.db.add_all([area_one, area_two, amenity])
        consented_at = datetime(2026, 11, 1, tzinfo=timezone.utc)

        def add_user_and_profile(
            profile_id: int,
            *,
            status: str = "active",
            consent_version: str = "v1",
            move_in_date: date | None = None,
            maximum_budget: Decimal | None = Decimal("6000.00"),
            area: Area | None = area_one,
            consented: bool = True,
        ) -> None:
            tenant_id = profile_id + 100
            self.db.add(
                User(
                    user_id=tenant_id,
                    full_name=f"Tenant {tenant_id}",
                    phone_no=f"+2712345{tenant_id:04}",
                    email=f"tenant{tenant_id}@example.com",
                ),
            )
            self.db.add(
                TenantRentalProfile(
                    profile_id=profile_id,
                    tenant_id=tenant_id,
                    minimum_budget=Decimal("3000.00"),
                    maximum_budget=maximum_budget,
                    preferred_room_type="single_room",
                    expected_move_in_date=move_in_date or today + timedelta(days=14),
                    expected_duration_months=12,
                    participation_status=status,
                    consent_version=consent_version if consented else None,
                    consented_at=consented_at if consented else None,
                    preferred_locations=[] if area is None else [area],
                    required_amenities=[amenity],
                ),
            )

        add_user_and_profile(1, area=area_one)
        add_user_and_profile(2, area=area_two, move_in_date=today)
        add_user_and_profile(3, status="paused")
        add_user_and_profile(4, status="inactive")
        add_user_and_profile(5, consent_version="old-terms")
        add_user_and_profile(6, area=None)
        add_user_and_profile(7, maximum_budget=None)
        add_user_and_profile(8, move_in_date=today - timedelta(days=1))
        add_user_and_profile(9, status="inactive", consented=False)
        self.db.commit()

        service = TenantRentalProfileService(self.db)
        first_page = service.discover_eligible_profiles(
            limit=1,
            offset=0,
            today=today,
        )
        second_page = service.discover_eligible_profiles(
            limit=1,
            offset=1,
            today=today,
        )

        self.assertEqual(first_page.total, 2)
        self.assertEqual(first_page.items[0].preferred_locations, ["Rosebank"])
        self.assertTrue(first_page.has_more)
        self.assertEqual(second_page.items[0].preferred_locations, ["Sandton"])
        self.assertFalse(second_page.has_more)
        self.assertEqual(first_page.items[0].required_amenities, ["Parking"])


if __name__ == "__main__":
    unittest.main()
