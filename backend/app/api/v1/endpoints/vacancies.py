import logging
from decimal import Decimal
from typing import Annotated, NoReturn

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Response,
    status,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin_permission, require_role
from app.db.session import get_db
from app.models.user import User
from app.schemas.vacancy import (
    VacancyCreateRequest,
    VacancyCompletionRequest,
    VacancyCompletionResponse,
    VacancyLifecycleEventResponse,
    VacancyResponse,
    VacancySummaryResponse,
    VacancyUpdateRequest,
)
from app.schemas.admin_operations import AdminVacancyResponse
from app.services.admin_operations_service import AdminOperationsService
from app.schemas.landlord_listing import RoomType
from app.schemas.vacancy_matching import (
    TenantVacancyMatchPage,
    VacancyMatchPage,
)
from app.services.vacancy_service import (
    VacancyConflictError,
    VacancyForbiddenError,
    VacancyNotFoundError,
    VacancyService,
    VacancyStateError,
    VacancyValidationError,
)
from app.services.vacancy_matching_service import (
    VacancyMatchingForbiddenError,
    VacancyMatchingNotFoundError,
    VacancyMatchingService,
    VacancyMatchingUnavailableError,
)


logger = logging.getLogger(__name__)

router = APIRouter(tags=["vacancies"])
landlord_dependency = require_role("landlord")
admin_vacancy_read_dependency = require_admin_permission("vacancies.read")
admin_vacancy_manage_dependency = require_admin_permission("vacancies.manage")
tenant_dependency = require_role("tenant")


def get_vacancy_service(db: Session = Depends(get_db)) -> VacancyService:
    return VacancyService(db)


def get_vacancy_matching_service(
    db: Session = Depends(get_db),
) -> VacancyMatchingService:
    return VacancyMatchingService(db)


def get_admin_operations_service(
    db: Session = Depends(get_db),
) -> AdminOperationsService:
    return AdminOperationsService(db)


def _raise_vacancy_http_error(
    error: Exception,
    vacancy_id: int | None = None,
) -> NoReturn:
    if isinstance(error, VacancyNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    if isinstance(error, VacancyForbiddenError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
    if isinstance(error, VacancyConflictError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    if isinstance(error, (VacancyStateError, VacancyValidationError)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    logger.exception("Vacancy request failed for %s", vacancy_id)
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Vacancy data is temporarily unavailable.",
    ) from error


@router.post(
    "/listings/{listing_id}/vacancies",
    response_model=VacancyResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_vacancy(
    changes: VacancyCreateRequest,
    listing_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.create(
            listing_id,
            current_landlord.user_id,
            changes,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyConflictError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc)


@router.get(
    "/users/me/vacancies",
    response_model=list[VacancyResponse],
)
def list_my_vacancies(
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> list[VacancyResponse]:
    try:
        return service.list_for_landlord(current_landlord.user_id)
    except SQLAlchemyError as exc:
        _raise_vacancy_http_error(exc)


@router.get(
    "/users/me/vacancies/summary",
    response_model=VacancySummaryResponse,
)
def get_my_vacancy_summary(
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancySummaryResponse:
    try:
        return service.summary_for_landlord(current_landlord.user_id)
    except SQLAlchemyError as exc:
        _raise_vacancy_http_error(exc)


@router.get(
    "/users/me/vacancies/{vacancy_id}/matches",
    response_model=VacancyMatchPage,
)
def get_my_vacancy_matches(
    vacancy_id: Annotated[int, Path(gt=0)],
    response: Response,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=100_000),
    minimum_score: Annotated[
        Decimal | None,
        Query(ge=0, le=100, max_digits=5, decimal_places=2),
    ] = None,
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyMatchingService = Depends(
        get_vacancy_matching_service,
    ),
) -> VacancyMatchPage:
    response.headers["Cache-Control"] = "no-store"
    try:
        return service.find_for_landlord(
            vacancy_id,
            current_landlord.user_id,
            limit=limit,
            offset=offset,
            minimum_score=minimum_score,
        )
    except VacancyMatchingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except VacancyMatchingForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except VacancyMatchingUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Failed to retrieve vacancy matches for %s", vacancy_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Vacancy matches are temporarily unavailable.",
        ) from exc


@router.get(
    "/users/me/rental-profile/matches",
    response_model=TenantVacancyMatchPage,
)
def get_my_rental_profile_matches(
    response: Response,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=100_000),
    minimum_score: Annotated[
        Decimal | None,
        Query(ge=0, le=100, max_digits=5, decimal_places=2),
    ] = None,
    area_id: Annotated[int | None, Query(gt=0)] = None,
    maximum_rent: Annotated[
        Decimal | None,
        Query(gt=0, max_digits=10, decimal_places=2),
    ] = None,
    room_type: Annotated[RoomType | None, Query()] = None,
    current_tenant: User = Depends(tenant_dependency),
    service: VacancyMatchingService = Depends(
        get_vacancy_matching_service,
    ),
) -> TenantVacancyMatchPage:
    response.headers["Cache-Control"] = "no-store"
    try:
        return service.find_for_tenant(
            current_tenant.user_id,
            limit=limit,
            offset=offset,
            minimum_score=minimum_score,
            area_id=area_id,
            maximum_rent=maximum_rent,
            room_type=room_type,
        )
    except VacancyMatchingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except VacancyMatchingUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception(
            "Failed to retrieve vacancy matches for tenant %s",
            current_tenant.user_id,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Vacancy matches are temporarily unavailable.",
        ) from exc


@router.get(
    "/users/me/vacancies/{vacancy_id}",
    response_model=VacancyResponse,
)
def get_my_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.get(vacancy_id, current_landlord.user_id)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.get(
    "/users/me/vacancies/{vacancy_id}/events",
    response_model=list[VacancyLifecycleEventResponse],
)
def get_my_vacancy_events(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> list[VacancyLifecycleEventResponse]:
    try:
        return service.event_history(vacancy_id, current_landlord.user_id)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.patch(
    "/users/me/vacancies/{vacancy_id}",
    response_model=VacancyResponse,
)
def update_my_vacancy(
    changes: VacancyUpdateRequest,
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.update(vacancy_id, current_landlord.user_id, changes)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/users/me/vacancies/{vacancy_id}/open",
    response_model=VacancyResponse,
)
def open_my_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.open(vacancy_id, current_landlord.user_id)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/users/me/vacancies/{vacancy_id}/pause",
    response_model=VacancyResponse,
)
def pause_my_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.pause(vacancy_id, current_landlord.user_id)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/users/me/vacancies/{vacancy_id}/resume",
    response_model=VacancyResponse,
)
def resume_my_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.resume(vacancy_id, current_landlord.user_id)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/users/me/vacancies/{vacancy_id}/cancel",
    response_model=VacancyResponse,
)
def cancel_my_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.cancel(vacancy_id, current_landlord.user_id)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/users/me/vacancies/{vacancy_id}/fill",
    response_model=VacancyCompletionResponse,
)
def fill_my_vacancy(
    changes: VacancyCompletionRequest,
    vacancy_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyCompletionResponse:
    try:
        return service.complete(
            vacancy_id,
            current_landlord.user_id,
            changes,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyConflictError,
        VacancyStateError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/users/me/vacancies/{vacancy_id}/leads/{lead_id}/associate",
    response_model=VacancyResponse,
)
def associate_lead_with_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    lead_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        service.associate_lead(
            vacancy_id,
            lead_id,
            current_landlord.user_id,
        )
        return service.get(vacancy_id, current_landlord.user_id)
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyConflictError,
        VacancyStateError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.get(
    "/users/me/listings/{listing_id}/vacancies/history",
    response_model=list[VacancyResponse],
)
def get_my_listing_vacancy_history(
    listing_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> list[VacancyResponse]:
    try:
        return service.history_for_listing(
            listing_id,
            current_landlord.user_id,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc)


@router.post(
    "/admin/listings/{listing_id}/vacancies",
    response_model=VacancyResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_admin_vacancy(
    changes: VacancyCreateRequest,
    listing_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_manage_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.create(
            listing_id,
            current_admin.user_id,
            changes,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyConflictError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc)


@router.get(
    "/admin/listings/{listing_id}/vacancies/history",
    response_model=list[VacancyResponse],
)
def get_admin_listing_vacancy_history(
    listing_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_read_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> list[VacancyResponse]:
    try:
        return service.history_for_listing(
            listing_id,
            current_admin.user_id,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc)


@router.get(
    "/admin/vacancies",
    response_model=list[AdminVacancyResponse],
)
def list_admin_vacancies(
    query: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    vacancy_status: Annotated[
        str | None,
        Query(
            alias="status",
            pattern="^(upcoming|open|paused|filled|cancelled|expired)$",
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    service: AdminOperationsService = Depends(get_admin_operations_service),
) -> list[AdminVacancyResponse]:
    try:
        return service.list_vacancies(
            query=query,
            vacancy_status=vacancy_status,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        _raise_vacancy_http_error(exc)


@router.get(
    "/admin/vacancies/{vacancy_id}",
    response_model=VacancyResponse,
)
def get_admin_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_read_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.get(
            vacancy_id,
            current_admin.user_id,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.get(
    "/admin/vacancies/{vacancy_id}/events",
    response_model=list[VacancyLifecycleEventResponse],
)
def get_admin_vacancy_events(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_read_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> list[VacancyLifecycleEventResponse]:
    try:
        return service.event_history(
            vacancy_id,
            current_admin.user_id,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.patch(
    "/admin/vacancies/{vacancy_id}",
    response_model=VacancyResponse,
)
def update_admin_vacancy(
    changes: VacancyUpdateRequest,
    vacancy_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_manage_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.update(
            vacancy_id,
            current_admin.user_id,
            changes,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/admin/vacancies/{vacancy_id}/open",
    response_model=VacancyResponse,
)
def open_admin_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_manage_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.open(
            vacancy_id,
            current_admin.user_id,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/admin/vacancies/{vacancy_id}/pause",
    response_model=VacancyResponse,
)
def pause_admin_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_manage_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.pause(
            vacancy_id,
            current_admin.user_id,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/admin/vacancies/{vacancy_id}/resume",
    response_model=VacancyResponse,
)
def resume_admin_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_manage_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.resume(
            vacancy_id,
            current_admin.user_id,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        VacancyValidationError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)


@router.post(
    "/admin/vacancies/{vacancy_id}/cancel",
    response_model=VacancyResponse,
)
def cancel_admin_vacancy(
    vacancy_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(admin_vacancy_manage_dependency),
    service: VacancyService = Depends(get_vacancy_service),
) -> VacancyResponse:
    try:
        return service.cancel(
            vacancy_id,
            current_admin.user_id,
            is_admin=True,
        )
    except (
        VacancyNotFoundError,
        VacancyForbiddenError,
        VacancyStateError,
        SQLAlchemyError,
    ) as exc:
        _raise_vacancy_http_error(exc, vacancy_id)
