from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import case, or_, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.rental_interest_notification import (
    RentalInterestNotification,
)
from app.models.tenant_rental_profile import TenantRentalProfile
from app.repositories.amenity_repository import AmenityRepository
from app.repositories.area_repository import AreaRepository
from app.repositories.tenant_rental_profile_repository import (
    TenantRentalProfileRepository,
)
from app.schemas.tenant_rental_profile import (
    ReadyToMoveActivationRequest,
    ReadyToMoveDiscoveryPage,
    ReadyToMoveDiscoveryProfile,
    TenantRentalProfileCompleteness,
    TenantRentalProfileResponse,
    TenantRentalProfileUpdateRequest,
    ReadyToMoveStatusResponse,
)


class TenantRentalProfileError(Exception):
    pass


class TenantRentalProfileNotFoundError(TenantRentalProfileError):
    pass


class TenantRentalProfileStateError(TenantRentalProfileError):
    pass


class TenantRentalProfileIncompleteError(TenantRentalProfileError):
    def __init__(self, missing_fields: list[str]) -> None:
        super().__init__("Complete the required rental profile fields first.")
        self.missing_fields = missing_fields


class TenantRentalProfileConsentRequiredError(TenantRentalProfileError):
    pass


class TenantRentalProfileConsentVersionError(TenantRentalProfileError):
    pass


class TenantRentalProfileBudgetError(TenantRentalProfileError):
    pass


class TenantRentalProfileMoveInDateError(TenantRentalProfileError):
    pass


class TenantRentalProfileLocationError(TenantRentalProfileError):
    pass


class TenantRentalProfileAmenityError(TenantRentalProfileError):
    pass


class TenantRentalProfileService:
    CURRENT_CONSENT_VERSION = "v1"
    ACTIVE_STATUS = "active"
    PAUSED_STATUS = "paused"
    INACTIVE_STATUS = "inactive"
    REQUIRED_COMPLETENESS_FIELDS = (
        "preferred_locations",
        "maximum_budget",
        "expected_move_in_date",
    )

    def __init__(self, db: Session) -> None:
        self._db = db
        self._profiles = TenantRentalProfileRepository(db)
        self._areas = AreaRepository(db)
        self._amenities = AmenityRepository(db)

    def create_for_tenant(
        self,
        tenant_id: int,
    ) -> tuple[TenantRentalProfileResponse, bool]:
        existing = self._profiles.get_for_tenant(tenant_id)
        if existing is not None:
            return self._profile_response(existing), False

        profile = TenantRentalProfile(
            tenant_id=tenant_id,
            participation_status=self.INACTIVE_STATUS,
        )
        try:
            self._profiles.add(profile)
            self._db.commit()
        except IntegrityError:
            self._db.rollback()
            existing = self._profiles.get_for_tenant(tenant_id)
            if existing is None:
                raise
            return self._profile_response(existing), False
        except SQLAlchemyError:
            self._db.rollback()
            raise

        return self._profile_response(
            self._get_profile_or_raise(tenant_id),
        ), True

    def get_for_tenant(
        self,
        tenant_id: int,
    ) -> TenantRentalProfileResponse:
        return self._profile_response(
            self._get_profile_or_raise(tenant_id),
        )

    def update_preferences(
        self,
        tenant_id: int,
        changes: TenantRentalProfileUpdateRequest,
    ) -> TenantRentalProfileResponse:
        profile = self._get_profile_or_raise(tenant_id, for_update=True)
        values = changes.model_dump(exclude_unset=True)

        minimum_budget = values.get("minimum_budget", profile.minimum_budget)
        maximum_budget = values.get("maximum_budget", profile.maximum_budget)
        if (
            minimum_budget is not None
            and maximum_budget is not None
            and Decimal(minimum_budget) > Decimal(maximum_budget)
        ):
            raise TenantRentalProfileBudgetError(
                "minimum_budget cannot exceed maximum_budget.",
            )

        move_in_date = values.get(
            "expected_move_in_date",
            profile.expected_move_in_date,
        )
        if move_in_date is not None and move_in_date < date.today():
            raise TenantRentalProfileMoveInDateError(
                "expected_move_in_date cannot be in the past.",
            )

        area_ids = values.pop("preferred_area_ids", None)
        areas = None
        if area_ids is not None:
            areas = self._areas.list_by_ids(area_ids)
            if len(areas) != len(area_ids):
                raise TenantRentalProfileLocationError(
                    "One or more preferred locations are unavailable.",
                )

        amenity_names = values.pop("required_amenities", None)
        amenities = None
        if amenity_names is not None:
            amenities = self._amenities.get_by_names(amenity_names)
            if {amenity.name for amenity in amenities} != set(amenity_names):
                raise TenantRentalProfileAmenityError(
                    "One or more selected amenities are unavailable.",
                )

        if areas is not None:
            profile.preferred_locations = areas
        if amenities is not None:
            profile.required_amenities = amenities

        for field_name, value in values.items():
            setattr(profile, field_name, value)

        if not changes.model_fields_set:
            return self._profile_response(profile)

        self._commit()
        return self._profile_response(
            self._get_profile_or_raise(tenant_id),
        )

    def get_participation_status(
        self,
        tenant_id: int,
    ) -> ReadyToMoveStatusResponse:
        profile = self._get_profile_or_raise(tenant_id)
        return self._status_response(profile)

    def discover_eligible_profiles(
        self,
        *,
        limit: int,
        offset: int,
        today: date | None = None,
    ) -> ReadyToMoveDiscoveryPage:
        discovery_date = today or date.today()
        total = self._profiles.count_discoverable(
            self.CURRENT_CONSENT_VERSION,
            discovery_date,
        )
        profiles = self._profiles.list_discoverable(
            self.CURRENT_CONSENT_VERSION,
            discovery_date,
            limit=limit,
            offset=offset,
        )
        items: list[ReadyToMoveDiscoveryProfile] = []
        for profile in profiles:
            if (
                profile.maximum_budget is None
                or profile.expected_move_in_date is None
                or not profile.preferred_locations
            ):
                raise RuntimeError(
                    "Discovery query returned an incomplete tenant profile.",
                )
            items.append(
                ReadyToMoveDiscoveryProfile(
                    preferred_locations=[
                        area.name for area in profile.preferred_locations
                    ],
                    minimum_budget=profile.minimum_budget,
                    maximum_budget=profile.maximum_budget,
                    preferred_room_type=profile.preferred_room_type,
                    expected_move_in_date=profile.expected_move_in_date,
                    expected_duration_months=profile.expected_duration_months,
                    required_amenities=[
                        amenity.name
                        for amenity in profile.required_amenities
                    ],
                ),
            )
        return ReadyToMoveDiscoveryPage(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + len(items) < total,
        )

    def activate(
        self,
        tenant_id: int,
        request: ReadyToMoveActivationRequest,
    ) -> ReadyToMoveStatusResponse:
        profile = self._get_profile_or_raise(tenant_id, for_update=True)
        if not request.consent_accepted:
            raise TenantRentalProfileConsentRequiredError(
                "Explicit Ready-to-Move consent is required.",
            )
        if request.consent_version != self.CURRENT_CONSENT_VERSION:
            raise TenantRentalProfileConsentVersionError(
                "The consent terms changed. Review and accept the current "
                "terms before continuing.",
            )

        completeness = self._completeness(profile)
        if not completeness.is_complete:
            raise TenantRentalProfileIncompleteError(
                completeness.missing_fields,
            )
        if (
            profile.participation_status == self.ACTIVE_STATUS
            and self._consent_is_current(profile)
        ):
            return self._status_response(profile)

        profile.participation_status = self.ACTIVE_STATUS
        profile.consent_version = self.CURRENT_CONSENT_VERSION
        profile.consented_at = self._now()
        profile.updated_at = profile.consented_at
        try:
            self._enqueue_ready_to_move_event(profile)
            self._commit()
        except Exception:
            self._db.rollback()
            raise
        return self._status_response(
            self._get_profile_or_raise(tenant_id),
        )

    def pause(self, tenant_id: int) -> ReadyToMoveStatusResponse:
        profile = self._get_profile_or_raise(tenant_id, for_update=True)
        if profile.participation_status == self.PAUSED_STATUS:
            return self._status_response(profile)
        if profile.participation_status != self.ACTIVE_STATUS:
            raise TenantRentalProfileStateError(
                "Only an active Ready-to-Move profile can be paused.",
            )

        profile.participation_status = self.PAUSED_STATUS
        self._cancel_pending_discovery_notifications(profile.profile_id)
        self._commit()
        return self._status_response(
            self._get_profile_or_raise(tenant_id),
        )

    def reactivate(self, tenant_id: int) -> ReadyToMoveStatusResponse:
        profile = self._get_profile_or_raise(tenant_id, for_update=True)
        if profile.participation_status == self.ACTIVE_STATUS:
            if self._consent_is_current(profile):
                return self._status_response(profile)
            raise TenantRentalProfileConsentVersionError(
                "Accept the current Ready-to-Move consent terms to reactivate.",
            )
        if profile.participation_status != self.PAUSED_STATUS:
            raise TenantRentalProfileStateError(
                "Only a paused profile can be reactivated. Rejoin using the "
                "activation action.",
            )
        if not self._consent_is_current(profile):
            raise TenantRentalProfileConsentVersionError(
                "Accept the current Ready-to-Move consent terms to reactivate.",
            )
        completeness = self._completeness(profile)
        if not completeness.is_complete:
            raise TenantRentalProfileIncompleteError(
                completeness.missing_fields,
            )

        profile.participation_status = self.ACTIVE_STATUS
        profile.updated_at = self._now()
        try:
            self._enqueue_ready_to_move_event(profile)
            self._commit()
        except Exception:
            self._db.rollback()
            raise
        return self._status_response(
            self._get_profile_or_raise(tenant_id),
        )

    def withdraw(self, tenant_id: int) -> ReadyToMoveStatusResponse:
        profile = self._get_profile_or_raise(tenant_id, for_update=True)
        if profile.participation_status == self.INACTIVE_STATUS:
            return self._status_response(profile)

        profile.participation_status = self.INACTIVE_STATUS
        self._cancel_pending_discovery_notifications(profile.profile_id)
        self._commit()
        return self._status_response(
            self._get_profile_or_raise(tenant_id),
        )

    def _get_profile_or_raise(
        self,
        tenant_id: int,
        *,
        for_update: bool = False,
    ) -> TenantRentalProfile:
        profile = self._profiles.get_for_tenant(
            tenant_id,
            for_update=for_update,
        )
        if profile is None:
            raise TenantRentalProfileNotFoundError(
                "Tenant rental profile does not exist.",
            )
        return profile

    def _enqueue_ready_to_move_event(
        self,
        profile: TenantRentalProfile,
    ) -> None:
        from app.services.notification_outbox_service import (
            NotificationOutboxService,
        )

        NotificationOutboxService(
            self._db,
        ).enqueue_tenant_ready_to_move(profile)

    def _cancel_pending_discovery_notifications(
        self,
        profile_id: int,
    ) -> None:
        notification = RentalInterestNotification
        self._db.execute(
            update(notification)
            .where(
                notification.tenant_profile_id == profile_id,
                notification.event_type.in_(
                    ("vacancy_match", "vacancy_updated"),
                ),
                or_(
                    notification.status == "pending",
                    notification.whatsapp_delivery_status == "pending",
                ),
            )
            .values(
                in_app_visible=case(
                    (notification.status == "pending", False),
                    else_=notification.in_app_visible,
                ),
                status=case(
                    (notification.status == "sent", "sent"),
                    else_="cancelled",
                ),
                whatsapp_delivery_status=case(
                    (
                        notification.whatsapp_delivery_status == "pending",
                        "skipped",
                    ),
                    else_=notification.whatsapp_delivery_status,
                ),
                whatsapp_next_attempt_at=None,
            ),
        )

    def _profile_response(
        self,
        profile: TenantRentalProfile,
    ) -> TenantRentalProfileResponse:
        completeness = self._completeness(profile)
        return TenantRentalProfileResponse(
            profile_id=profile.profile_id,
            minimum_budget=profile.minimum_budget,
            maximum_budget=profile.maximum_budget,
            preferred_room_type=profile.preferred_room_type,
            expected_move_in_date=profile.expected_move_in_date,
            expected_duration_months=profile.expected_duration_months,
            preferred_locations=profile.preferred_locations,
            required_amenities=[
                amenity.name for amenity in profile.required_amenities
            ],
            participation_status=profile.participation_status,
            consent_version=profile.consent_version,
            consented_at=profile.consented_at,
            completeness=completeness,
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        )

    def _status_response(
        self,
        profile: TenantRentalProfile,
    ) -> ReadyToMoveStatusResponse:
        return ReadyToMoveStatusResponse(
            participation_status=profile.participation_status,
            consent_version=profile.consent_version,
            consented_at=profile.consented_at,
            current_consent_version=self.CURRENT_CONSENT_VERSION,
            consent_is_current=self._consent_is_current(profile),
        )

    @classmethod
    def _completeness(
        cls,
        profile: TenantRentalProfile,
    ) -> TenantRentalProfileCompleteness:
        missing_fields: list[str] = []
        if not profile.preferred_locations:
            missing_fields.append("preferred_locations")
        if profile.maximum_budget is None:
            missing_fields.append("maximum_budget")
        if (
            profile.expected_move_in_date is None
            or profile.expected_move_in_date < date.today()
        ):
            missing_fields.append("expected_move_in_date")

        complete_count = len(cls.REQUIRED_COMPLETENESS_FIELDS) - len(
            missing_fields,
        )
        return TenantRentalProfileCompleteness(
            percentage=round(
                complete_count * 100 / len(cls.REQUIRED_COMPLETENESS_FIELDS),
            ),
            is_complete=not missing_fields,
            missing_fields=missing_fields,
        )

    @classmethod
    def _consent_is_current(
        cls,
        profile: TenantRentalProfile,
    ) -> bool:
        return (
            profile.consent_version == cls.CURRENT_CONSENT_VERSION
            and profile.consented_at is not None
        )

    def _commit(self) -> None:
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)
