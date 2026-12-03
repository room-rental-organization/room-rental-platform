import unittest

from sqlalchemy import CheckConstraint, Date, DateTime, Numeric

from app.models.tenant_rental_profile import TenantRentalProfile


class TenantRentalProfileModelTests(unittest.TestCase):
    def test_profile_has_reusable_preferences_and_consent_fields(self) -> None:
        profile_table = TenantRentalProfile.__table__

        self.assertEqual(
            set(profile_table.columns.keys()),
            {
                "profile_id",
                "tenant_id",
                "minimum_budget",
                "maximum_budget",
                "preferred_room_type",
                "expected_move_in_date",
                "expected_duration_months",
                "participation_status",
                "consent_version",
                "consented_at",
                "created_at",
                "updated_at",
            },
        )
        self.assertIsInstance(profile_table.c.minimum_budget.type, Numeric)
        self.assertIsInstance(profile_table.c.maximum_budget.type, Numeric)
        self.assertIsInstance(
            profile_table.c.expected_move_in_date.type,
            Date,
        )
        self.assertIsInstance(profile_table.c.consented_at.type, DateTime)
        self.assertEqual(
            profile_table.c.participation_status.server_default.arg,
            "inactive",
        )
        self.assertEqual(
            next(
                iter(profile_table.c.tenant_id.foreign_keys),
            ).target_fullname,
            "users.user_id",
        )
        self.assertIn(
            "tenant_rental_profiles_tenant_id_key",
            {constraint.name for constraint in profile_table.constraints},
        )
        self.assertIn(
            "tenant_rental_profiles_status_consent_idx",
            {index.name for index in profile_table.indexes},
        )

    def test_profile_reuses_area_and_amenity_entities(self) -> None:
        self.assertEqual(
            TenantRentalProfile.preferred_locations.property.secondary.name,
            "tenant_rental_profile_locations",
        )
        self.assertEqual(
            TenantRentalProfile.required_amenities.property.secondary.name,
            "tenant_rental_profile_amenities",
        )
        self.assertEqual(
            TenantRentalProfile.tenant.property.mapper.class_.__tablename__,
            "users",
        )

    def test_profile_has_status_budget_and_consent_constraints(self) -> None:
        constraints = {
            constraint.name
            for constraint in TenantRentalProfile.__table__.constraints
            if isinstance(constraint, CheckConstraint)
        }

        self.assertTrue(
            {
                "tenant_rental_profiles_participation_status_check",
                "tenant_rental_profiles_minimum_budget_check",
                "tenant_rental_profiles_maximum_budget_check",
                "tenant_rental_profiles_budget_range_check",
                "tenant_rental_profiles_room_type_check",
                "tenant_rental_profiles_duration_check",
                "tenant_rental_profiles_consent_pair_check",
                "tenant_rental_profiles_participation_consent_check",
            }.issubset(constraints),
        )

    def test_discoverable_profile_does_not_duplicate_account_private_fields(
        self,
    ) -> None:
        profile_columns = set(TenantRentalProfile.__table__.columns.keys())

        self.assertTrue(
            {"phone_no", "email", "identity_document"}.isdisjoint(
                profile_columns,
            ),
        )


if __name__ == "__main__":
    unittest.main()
