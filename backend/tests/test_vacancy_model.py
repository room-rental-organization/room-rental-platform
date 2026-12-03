import unittest

from sqlalchemy import Date, DateTime, JSON, Numeric

from app.models.listing import Listing
from app.models.vacancy import (
    Occupancy,
    Vacancy,
    VacancyLifecycleEvent,
)


class VacancyModelTests(unittest.TestCase):
    def test_vacancy_relationship_and_columns(self) -> None:
        vacancy_table = Vacancy.__table__
        self.assertFalse(vacancy_table.c.vacancy_id.nullable)
        self.assertFalse(vacancy_table.c.listing_id.nullable)
        self.assertFalse(vacancy_table.c.availability_date.nullable)
        self.assertFalse(vacancy_table.c.monthly_rent.nullable)
        self.assertFalse(vacancy_table.c.status.nullable)
        self.assertIsInstance(vacancy_table.c.availability_date.type, Date)
        self.assertIsInstance(vacancy_table.c.monthly_rent.type, Numeric)
        self.assertIsInstance(vacancy_table.c.created_at.type, DateTime)

        constraint_names = {
            constraint.name
            for constraint in vacancy_table.constraints
        }
        self.assertIn("vacancies_status_check", constraint_names)
        self.assertIn("vacancies_monthly_rent_check", constraint_names)
        self.assertIn("vacancies_expiry_date_check", constraint_names)
        self.assertIn("vacancies_terminal_status_check", constraint_names)
        self.assertIn("vacancies_listing_id_fkey", constraint_names)

        listing_column = vacancy_table.c.listing_id
        self.assertFalse(listing_column.nullable)

    def test_listing_has_vacancy_relationship(self) -> None:
        self.assertIn("vacancies", Listing.__mapper__.relationships.keys())
        self.assertEqual(
            Vacancy.listing.property.mapper.class_,
            Listing,
        )

    def test_occupancy_relationships_and_columns(self) -> None:
        occupancy_table = Occupancy.__table__
        self.assertFalse(occupancy_table.c.vacancy_id.nullable)
        self.assertFalse(occupancy_table.c.listing_id.nullable)
        self.assertFalse(occupancy_table.c.tenant_id.nullable)
        self.assertFalse(occupancy_table.c.move_in_date.nullable)
        self.assertFalse(occupancy_table.c.monthly_rent.nullable)
        self.assertTrue(occupancy_table.c.move_out_date.nullable)
        self.assertTrue(occupancy_table.c.vacancy_id.unique)

        constraint_names = {
            constraint.name
            for constraint in occupancy_table.constraints
        }
        self.assertIn("occupancies_move_out_date_check", constraint_names)
        self.assertIn("occupancies_monthly_rent_check", constraint_names)
        self.assertIn("occupancies_vacancy_id_key", constraint_names)

    def test_active_vacancy_unique_partial_index_is_present(self) -> None:
        indexes = {index.name: index for index in Vacancy.__table__.indexes}
        index = indexes["vacancies_one_active_per_listing_idx"]
        self.assertTrue(index.unique)

    def test_vacancy_lifecycle_event_model_has_audit_fields_and_index(self) -> None:
        event_table = VacancyLifecycleEvent.__table__
        self.assertTrue(event_table.c.event_id.primary_key)
        self.assertFalse(event_table.c.vacancy_id.nullable)
        self.assertFalse(event_table.c.event_type.nullable)
        self.assertFalse(event_table.c.new_status.nullable)
        self.assertFalse(event_table.c.actor_type.nullable)
        self.assertTrue(event_table.c.actor_user_id.nullable)
        self.assertIsInstance(event_table.c.occurred_at.type, DateTime)
        self.assertIsInstance(event_table.c.event_metadata.type, JSON)
        self.assertIn(
            "vacancy_events_vacancy_time_idx",
            {index.name for index in event_table.indexes},
        )
        self.assertIn(
            "vacancy_events_actor_identity_check",
            {constraint.name for constraint in event_table.constraints},
        )
        self.assertIn("events", Vacancy.__mapper__.relationships.keys())


if __name__ == "__main__":
    unittest.main()
