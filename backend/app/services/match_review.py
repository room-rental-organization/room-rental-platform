"""Authenticated review state for enquiries, separate from daily exposure deduplication."""

MATCH_REVIEW_PURPOSE = "room-rental:enquiry-match-review:v1"


def reviewed_match_facts(tenant_id, vacancy, listing, profile, revision):
    return [
        tenant_id, listing.listing_id, vacancy.vacancy_id, revision,
        listing.updated_at, listing.area_id, listing.room_type,
        vacancy.status, vacancy.updated_at, vacancy.availability_date, format(vacancy.monthly_rent, ".2f"),
        vacancy.expires_at, profile.profile_id, profile.updated_at, profile.consented_at,
        profile.consent_version, profile.participation_status,
        profile.minimum_budget, profile.maximum_budget, profile.expected_move_in_date, profile.preferred_room_type,
        sorted(area.area_id for area in profile.preferred_locations),
        sorted(amenity.amenity_id for amenity in profile.required_amenities),
    ]
