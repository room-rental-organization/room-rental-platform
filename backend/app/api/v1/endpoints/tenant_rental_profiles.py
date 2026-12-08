import logging
from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.observability import log_database_failure
from app.api.dependencies import require_role
from app.db.session import get_db
from app.models.user import User
from app.schemas.tenant_rental_profile import (
    ReadyToMoveActivationRequest,
    ReadyToMoveDiscoveryPage,
    ReadyToMoveStatusResponse,
    TenantRentalProfileResponse,
    TenantRentalProfileUpdateRequest,
)
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileAmenityError,
    TenantRentalProfileBudgetError,
    TenantRentalProfileConsentRequiredError,
    TenantRentalProfileConsentVersionError,
    TenantRentalProfileError,
    TenantRentalProfileIncompleteError,
    TenantRentalProfileLocationError,
    TenantRentalProfileMoveInDateError,
    TenantRentalProfileNotFoundError,
    TenantRentalProfileService,
    TenantRentalProfileStateError,
)


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/users", tags=["tenant rental profiles"])
tenant_dependency = require_role("tenant")
landlord_dependency = require_role("landlord")


def get_tenant_rental_profile_service(
    db: Session = Depends(get_db),
) -> TenantRentalProfileService:
    return TenantRentalProfileService(db)


@router.get(
    "/me/ready-to-move/discovery",
    response_model=ReadyToMoveDiscoveryPage,
    tags=["landlord discovery"],
)
def discover_ready_to_move_profiles(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=100_000),
    _current_landlord: User = Depends(landlord_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> ReadyToMoveDiscoveryPage:
    try:
        return service.discover_eligible_profiles(
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        log_database_failure(logger, "ready_to_move_discovery", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant discovery is temporarily unavailable.",
        ) from exc


def _raise_profile_error(exc: TenantRentalProfileError) -> NoReturn:
    if isinstance(exc, TenantRentalProfileNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    if isinstance(exc, TenantRentalProfileIncompleteError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "profile_incomplete",
                "message": str(exc),
                "missing_fields": exc.missing_fields,
            },
        ) from exc
    if isinstance(exc, TenantRentalProfileConsentRequiredError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "consent_required",
                "message": str(exc),
            },
        ) from exc
    if isinstance(exc, TenantRentalProfileConsentVersionError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "consent_version_mismatch",
                "message": str(exc),
                "current_consent_version":
                    TenantRentalProfileService.CURRENT_CONSENT_VERSION,
            },
        ) from exc
    if isinstance(exc, TenantRentalProfileStateError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if isinstance(
        exc,
        (
            TenantRentalProfileAmenityError,
            TenantRentalProfileBudgetError,
            TenantRentalProfileLocationError,
            TenantRentalProfileMoveInDateError,
        ),
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    raise exc


@router.post(
    "/me/rental-profile",
    response_model=TenantRentalProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_my_rental_profile(
    response: Response,
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> TenantRentalProfileResponse:
    try:
        profile, created = service.create_for_tenant(current_tenant.user_id)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "create_rental_profile", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant rental profile is temporarily unavailable.",
        ) from exc

    if not created:
        response.status_code = status.HTTP_200_OK
    return profile


@router.get(
    "/me/rental-profile",
    response_model=TenantRentalProfileResponse,
)
def get_my_rental_profile(
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> TenantRentalProfileResponse:
    try:
        return service.get_for_tenant(current_tenant.user_id)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "read_rental_profile", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant rental profile is temporarily unavailable.",
        ) from exc


@router.patch(
    "/me/rental-profile",
    response_model=TenantRentalProfileResponse,
)
def update_my_rental_profile(
    changes: TenantRentalProfileUpdateRequest,
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> TenantRentalProfileResponse:
    try:
        return service.update_preferences(current_tenant.user_id, changes)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "update_rental_profile", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant rental preferences could not be updated right now.",
        ) from exc


@router.get(
    "/me/ready-to-move",
    response_model=ReadyToMoveStatusResponse,
)
def get_my_ready_to_move_status(
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> ReadyToMoveStatusResponse:
    try:
        return service.get_participation_status(current_tenant.user_id)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "read_ready_to_move_status", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ready-to-Move status is temporarily unavailable.",
        ) from exc


@router.post(
    "/me/ready-to-move/activate",
    response_model=ReadyToMoveStatusResponse,
)
def activate_ready_to_move(
    changes: ReadyToMoveActivationRequest,
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> ReadyToMoveStatusResponse:
    try:
        return service.activate(current_tenant.user_id, changes)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "activate_ready_to_move", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ready-to-Move participation could not be activated.",
        ) from exc


@router.post(
    "/me/ready-to-move/pause",
    response_model=ReadyToMoveStatusResponse,
)
def pause_ready_to_move(
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> ReadyToMoveStatusResponse:
    try:
        return service.pause(current_tenant.user_id)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "pause_ready_to_move", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ready-to-Move participation could not be paused.",
        ) from exc


@router.post(
    "/me/ready-to-move/reactivate",
    response_model=ReadyToMoveStatusResponse,
)
def reactivate_ready_to_move(
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> ReadyToMoveStatusResponse:
    try:
        return service.reactivate(current_tenant.user_id)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "reactivate_ready_to_move", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ready-to-Move participation could not be reactivated.",
        ) from exc


@router.post(
    "/me/ready-to-move/withdraw",
    response_model=ReadyToMoveStatusResponse,
)
def withdraw_ready_to_move(
    current_tenant: User = Depends(tenant_dependency),
    service: TenantRentalProfileService = Depends(
        get_tenant_rental_profile_service,
    ),
) -> ReadyToMoveStatusResponse:
    try:
        return service.withdraw(current_tenant.user_id)
    except TenantRentalProfileError as exc:
        _raise_profile_error(exc)
    except SQLAlchemyError as exc:
        log_database_failure(logger, "withdraw_ready_to_move", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ready-to-Move participation could not be withdrawn.",
        ) from exc
