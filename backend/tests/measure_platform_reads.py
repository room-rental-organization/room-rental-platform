"""Reproducible C1.9 read measurements. Creates only in-memory SQLite data."""

import argparse
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import UUID

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.api.v1.router import api_router  # Registers model dependencies.
from app.db.base import Base
from app.models.amenity import Amenity, listing_amenities
from app.models.area import Area
from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.role import Role
from app.models.tenant_rental_profile import (
    TenantRentalProfile, tenant_rental_profile_amenities, tenant_rental_profile_locations,
)
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Vacancy
from app.repositories.vacancy_matching_repository import VacancyMatchingRepository
from app.services.inventory_service import InventoryService


DAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 12)


def setup(engine, tenants=0):
    assert engine.url.get_backend_name() == "sqlite" and engine.url.database == ":memory:"
    Base.metadata.create_all(engine)
    with engine.begin() as db:
        db.execute(User.__table__.insert(), [
            {"user_id": i, "full_name": f"Fixture user {i}", "email": f"user{i}@example.test",
             "phone_no": f"07{i:08d}"}
            for i in range(1, tenants + 2)
        ])
        db.execute(Area.__table__.insert(), [{"area_id": 1, "name": "Synthetic area"}])
        db.execute(Amenity.__table__.insert(), [{"amenity_id": 1, "name": "Parking"}])


def listings(db, size, *, linked):
    if not size:
        return
    db.execute(Listing.__table__.insert(), [
        {"listing_id": i, "landlord_id": 1, "area_id": 1, "title": f"Fixture room {i}",
         "description": "Fixture advertisement", "room_type": "single_room",
         "monthly_rent": 2200 + i % 2000, "deposit_amount": 1100, "address": "Synthetic area",
         "date_available": DAY, "status": "active", "availability_status": "available",
         "rentable_space_id": i if linked else None}
        for i in range(1, size + 1)
    ])
    db.execute(Vacancy.__table__.insert(), [
        {"vacancy_id": i, "listing_id": i, "availability_date": DAY + timedelta(days=i % 19),
         "monthly_rent": 2200 + i % 2000, "status": "open"}
        for i in range(1, size + 1)
    ])


def measure(engine, label, operation):
    times, counts = [], []
    statement_count = 0

    def count(*_args):
        nonlocal statement_count
        statement_count += 1

    event.listen(engine, "before_cursor_execute", count)
    try:
        for sample in range(4):
            with Session(engine) as db:
                statement_count = 0
                start = perf_counter()
                result = operation(db)
                elapsed = (perf_counter() - start) * 1000
                if sample:
                    times.append(elapsed)
                    counts.append(statement_count)
        assert len(set(counts)) == 1
        print(f"{label} queries={counts[0]} median_ms={median(times):.2f} results={result}", flush=True)
    finally:
        event.remove(engine, "before_cursor_execute", count)


def measure_portfolio(size, variant):
    engine = create_engine("sqlite:///:memory:")
    try:
        setup(engine)
        properties = min(20, max(3, size // 5))
        with engine.begin() as db:
            db.execute(Property.__table__.insert(), [
                {"property_id": i, "landlord_id": 1, "name": f"Property {i}",
                 "client_request_id": UUID(int=i), "create_request_hash": bytes(32)}
                for i in range(1, properties + 1)
            ])
            db.execute(RentableSpace.__table__.insert(), [
                {"rentable_space_id": i, "landlord_id": 1, "property_id": 1 + ((i - 1) % properties),
                 "name": f"Room {i}", "space_key": f"room-{i}", "origin": "manual",
                 "membership_confirmed_at": NOW, "membership_confirmed_by_user_id": 1,
                 "client_request_id": UUID(int=i), "create_request_hash": bytes(32)}
                for i in range(1, size + 1)
            ])
            listings(db, max(1, size // 5), linked=True)

        def read(db):
            service = InventoryService(db)
            if variant == "before":
                page = service.list_properties(1, limit=6, archived=False)
                return sum(service.summarize(1, p.property_id).active_managed_spaces for p in page.items)
            page = service.list_properties(1, limit=6, archived=False, space_counts=True)
            return sum(p.space_counts.active_managed_spaces for p in page.items)

        measure(engine, f"{variant} portfolio spaces={size} properties={properties}", read)
    finally:
        engine.dispose()


def measure_matching(tenants, vacancies, variant):
    engine = create_engine("sqlite:///:memory:")
    try:
        setup(engine, tenants)
        with engine.begin() as db:
            listings(db, vacancies, linked=False)
            db.execute(ListingModeration.__table__.insert(), [
                {"moderation_id": i, "listing_id": i, "admin_id": 1, "decision": "approved"}
                for i in range(1, vacancies + 1)
            ])
            db.execute(Role.__table__.insert(), {"role_id": 1, "name": "tenant"})
            db.execute(UserRole.__table__.insert(), [
                {"user_id": i + 1, "role_id": 1} for i in range(1, tenants + 1)
            ])
            db.execute(TenantRentalProfile.__table__.insert(), [
                {"profile_id": i, "tenant_id": i + 1, "maximum_budget": 3500 + i % 2100,
                 "minimum_budget": 1900 + i % 800, "preferred_room_type": "single_room",
                 "expected_move_in_date": DAY + timedelta(days=20), "participation_status": "active",
                 "consent_version": "v1", "consented_at": NOW}
                for i in range(1, tenants + 1)
            ])
            db.execute(tenant_rental_profile_locations.insert(), [
                {"profile_id": i, "area_id": 1} for i in range(1, tenants + 1)
            ])
            db.execute(tenant_rental_profile_amenities.insert(), [
                {"profile_id": i, "amenity_id": 1} for i in range(1, tenants + 1, 3)
            ])
            db.execute(listing_amenities.insert(), [
                {"listing_id": i, "amenity_id": 1} for i in range(1, vacancies + 1, 2)
            ])

        def tenant_read(db):
            repository = VacancyMatchingRepository(db)
            options = {"consent_version": "v1", "today": DAY, "now": NOW}
            total = repository.count_eligible_vacancies(1, **options)
            rows = repository.list_eligible_vacancies(1, **options, limit=20, offset=0, scored=True)
            return total, [row[0].vacancy_id for row in rows][:3]

        def landlord_read(db):
            repository = VacancyMatchingRepository(db)
            vacancy = db.get(Vacancy, 2)
            listing = db.get(Listing, 2)
            options = {"consent_version": "v1", "today": DAY}
            total = repository.count_eligible_profiles(vacancy, listing, **options)
            rows = repository.list_eligible_profiles(vacancy, listing, **options, limit=20, offset=0, scored=True)
            return total, [row[0].profile_id for row in rows][:3]

        for side, read in (("tenant", tenant_read), ("landlord", landlord_read)):
            measure(engine, f"{variant} {side} profiles={tenants} vacancies={vacancies}", read)
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("variant", choices=["before", "after"])
    options = parser.parse_args()
    for size in (3, 30, 100, 1000):
        measure_portfolio(size, options.variant)
    for tenants, vacancies in ((1000, 500), (10000, 5000)):
        measure_matching(tenants, vacancies, options.variant)
