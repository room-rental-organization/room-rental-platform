import logging
from datetime import date
from typing import Annotated, NoReturn

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Path,
    Query,
    status,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin_permission, require_role
from app.core.admin_permissions import ADMIN_PERMISSIONS
from app.db.session import get_db
from app.models.account_moderation import AdminRoleAssignmentHistory
from app.models.user import User
from app.schemas.account_moderation import (
    AccountModerationHistoryResponse,
    AccountModerationRequest,
    AccountModerationResponse,
)
from app.schemas.admin_operations import (
    AdminAuditEventResponse,
    AdminOperationsOverviewResponse,
    AdminPermissionGrantRequest,
    AdminPermissionHistoryResponse,
    AdminPermissionResponse,
    AdminPermissionValue,
    AdminUserResponse,
)
from app.schemas.admin import (
    AdminRoleAssignmentHistoryResponse,
    LandlordRoleGrantRequest,
    LandlordRoleGrantResponse,
)
from app.schemas.listing import ListingResponse
from app.schemas.listing_moderation import (
    ListingModerationResponse,
    ModerationApprovalRequest,
    ModerationReasonRequest,
)
from app.schemas.marketplace_analytics import (
    AnalyticsGrain,
    MarketplaceAnalyticsResponse,
)
from app.schemas.matching_notification_analytics import (
    MatchingNotificationAnalyticsResponse,
)
from app.schemas.tenant_journey_analytics import (
    TenantJourneyAnalyticsResponse,
)
from app.services.listing_moderation_service import (
    ListingModerationService,
    ModerationListingNotFoundError,
    ModerationReasonRequiredError,
    ModerationStateError,
)
from app.services.admin_operations_service import AdminOperationsService
from app.services.admin_permission_service import (
    AdminPermissionNotFoundError,
    AdminPermissionService,
    AdminPermissionStateError,
)
from app.services.role_service import (
    RoleConfigurationError,
    RoleService,
    UserNotFoundError,
)
from app.services.account_moderation_service import (
    AccountModerationNotFoundError,
    AccountModerationService,
    AccountModerationStateError,
)
from app.services.security_audit_query_service import SecurityAuditQueryService
from app.services.marketplace_analytics_service import (
    MarketplaceAnalyticsRangeError,
    MarketplaceAnalyticsService,
)
from app.services.matching_notification_analytics_service import (
    MatchingNotificationAnalyticsRangeError,
    MatchingNotificationAnalyticsService,
)
from app.services.tenant_journey_analytics_service import (
    TenantJourneyAnalyticsRangeError,
    TenantJourneyAnalyticsService,
)


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["administration"])
operations_read_dependency = require_admin_permission("operations.read")
accounts_read_dependency = require_admin_permission("accounts.read")
accounts_restrict_dependency = require_admin_permission("accounts.restrict")
accounts_roles_dependency = require_admin_permission("accounts.roles")
listings_review_dependency = require_admin_permission("listings.review")
vacancies_read_dependency = require_admin_permission("vacancies.read")
permissions_manage_dependency = require_admin_permission("permissions.manage")
audit_read_dependency = require_admin_permission("audit.read")
admin_role_dependency = require_role("admin")


def get_listing_moderation_service(
    db: Session = Depends(get_db),
) -> ListingModerationService:
    return ListingModerationService(db)


def get_account_moderation_service(
    db: Session = Depends(get_db),
) -> AccountModerationService:
    return AccountModerationService(db)


def get_admin_operations_service(
    db: Session = Depends(get_db),
) -> AdminOperationsService:
    return AdminOperationsService(db)


def get_admin_permission_service(
    db: Session = Depends(get_db),
) -> AdminPermissionService:
    return AdminPermissionService(db)


def get_security_audit_query_service(
    db: Session = Depends(get_db),
) -> SecurityAuditQueryService:
    return SecurityAuditQueryService(db)


def get_marketplace_analytics_service(
    db: Session = Depends(get_db),
) -> MarketplaceAnalyticsService:
    return MarketplaceAnalyticsService(db)


def get_matching_notification_analytics_service(
    db: Session = Depends(get_db),
) -> MatchingNotificationAnalyticsService:
    return MatchingNotificationAnalyticsService(db)


def get_tenant_journey_analytics_service(
    db: Session = Depends(get_db),
) -> TenantJourneyAnalyticsService:
    return TenantJourneyAnalyticsService(db)


def _raise_permission_http_error(error: Exception) -> NoReturn:
    if isinstance(error, AdminPermissionNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    if isinstance(error, AdminPermissionStateError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    logger.exception("Administrator permission request failed")
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Administrator permissions are temporarily unavailable.",
    ) from error


@router.get(
    "/overview",
    response_model=AdminOperationsOverviewResponse,
    dependencies=[Depends(operations_read_dependency)],
)
def get_admin_overview(
    service: AdminOperationsService = Depends(get_admin_operations_service),
) -> AdminOperationsOverviewResponse:
    try:
        return service.overview()
    except SQLAlchemyError as exc:
        logger.exception("Administrator overview could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Administrator overview is temporarily unavailable.",
        ) from exc


@router.get(
    "/analytics/marketplace",
    response_model=MarketplaceAnalyticsResponse,
    dependencies=[Depends(operations_read_dependency)],
    summary="Get marketplace analytics",
    description=(
        "Returns current inventory separately from date-filtered lifecycle "
        "metrics. Only persisted event history is counted; legacy events are "
        "not reconstructed."
    ),
)
def get_marketplace_analytics(
    start_date: date,
    end_date: date,
    grain: AnalyticsGrain = Query(default="daily"),
    service: MarketplaceAnalyticsService = Depends(
        get_marketplace_analytics_service,
    ),
) -> MarketplaceAnalyticsResponse:
    try:
        return service.report(start_date, end_date, grain)
    except MarketplaceAnalyticsRangeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Marketplace analytics could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Marketplace analytics are temporarily unavailable.",
        ) from exc


@router.get(
    "/analytics/matching-notifications",
    response_model=MatchingNotificationAnalyticsResponse,
    dependencies=[Depends(operations_read_dependency)],
    summary="Get matching and notification analytics",
    description=(
        "Returns period-filtered aggregate matching and notification "
        "performance. Provider delivery is separated from user engagement; "
        "notification content and recipient identifiers are not returned."
    ),
)
def get_matching_notification_analytics(
    start_date: date,
    end_date: date,
    grain: AnalyticsGrain = Query(default="daily"),
    service: MatchingNotificationAnalyticsService = Depends(
        get_matching_notification_analytics_service,
    ),
) -> MatchingNotificationAnalyticsResponse:
    try:
        return service.report(start_date, end_date, grain)
    except MatchingNotificationAnalyticsRangeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception(
            "Matching and notification analytics could not be loaded",
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Matching and notification analytics are temporarily "
                "unavailable."
            ),
        ) from exc


@router.get(
    "/analytics/tenant-journey",
    response_model=TenantJourneyAnalyticsResponse,
    dependencies=[Depends(operations_read_dependency)],
    summary="Get tenant journey funnel analytics",
    description=(
        "Returns aggregate tenant journey counts and rates from persisted "
        "records. Stages without reliable event history are marked unavailable."
    ),
)
def get_tenant_journey_analytics(
    start_date: date,
    end_date: date,
    grain: AnalyticsGrain = Query(default="daily"),
    service: TenantJourneyAnalyticsService = Depends(
        get_tenant_journey_analytics_service,
    ),
) -> TenantJourneyAnalyticsResponse:
    try:
        return service.report(start_date, end_date, grain)
    except TenantJourneyAnalyticsRangeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Tenant journey analytics could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant journey analytics are temporarily unavailable.",
        ) from exc


@router.get(
    "/users",
    response_model=list[AdminUserResponse],
    dependencies=[Depends(accounts_read_dependency)],
)
def list_admin_users(
    query: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    role: Annotated[
        str | None,
        Query(pattern="^(tenant|landlord|admin)$"),
    ] = None,
    restricted: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    service: AdminOperationsService = Depends(get_admin_operations_service),
) -> list[AdminUserResponse]:
    try:
        return service.list_users(
            query=query,
            role=role,
            restricted=restricted,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.exception("Administrator user search failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account records are temporarily unavailable.",
        ) from exc


@router.get(
    "/users/{user_id}/moderation-history",
    response_model=list[AccountModerationHistoryResponse],
)
def get_account_moderation_history(
    user_id: Annotated[int, Path(gt=0)],
    service: AccountModerationService = Depends(
        get_account_moderation_service,
    ),
    current_admin: User = Depends(accounts_read_dependency),
) -> list[AccountModerationHistoryResponse]:
    try:
        return service.history_for_user(user_id)
    except AccountModerationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Account history query failed for user %s", user_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account history is temporarily unavailable.",
        ) from exc


@router.get(
    "/users/{user_id}/permissions",
    response_model=AdminPermissionResponse,
)
def list_admin_permissions(
    user_id: Annotated[int, Path(gt=0)],
    service: AdminPermissionService = Depends(get_admin_permission_service),
    current_admin: User = Depends(permissions_manage_dependency),
) -> AdminPermissionResponse:
    try:
        return service.list_for_user(user_id)
    except (AdminPermissionNotFoundError, AdminPermissionStateError) as exc:
        _raise_permission_http_error(exc)
    except SQLAlchemyError as exc:
        _raise_permission_http_error(exc)


@router.get(
    "/permissions/catalog",
    response_model=list[AdminPermissionValue],
    dependencies=[Depends(permissions_manage_dependency)],
)
def list_admin_permission_catalog() -> list[AdminPermissionValue]:
    return list(ADMIN_PERMISSIONS)


@router.get(
    "/me/permissions",
    response_model=list[AdminPermissionValue],
)
def list_my_admin_permissions(
    current_admin: User = Depends(admin_role_dependency),
    service: AdminPermissionService = Depends(get_admin_permission_service),
) -> list[AdminPermissionValue]:
    try:
        return service.list_for_user(current_admin.user_id).permissions
    except (AdminPermissionNotFoundError, AdminPermissionStateError) as exc:
        _raise_permission_http_error(exc)
    except SQLAlchemyError as exc:
        _raise_permission_http_error(exc)


@router.get(
    "/users/{user_id}/permissions/history",
    response_model=list[AdminPermissionHistoryResponse],
)
def get_admin_permission_history(
    user_id: Annotated[int, Path(gt=0)],
    service: AdminPermissionService = Depends(get_admin_permission_service),
    current_admin: User = Depends(permissions_manage_dependency),
) -> list[AdminPermissionHistoryResponse]:
    try:
        return service.history_for_user(user_id)
    except (AdminPermissionNotFoundError, AdminPermissionStateError) as exc:
        _raise_permission_http_error(exc)
    except SQLAlchemyError as exc:
        _raise_permission_http_error(exc)


@router.post(
    "/users/{user_id}/permissions/grant",
    response_model=AdminPermissionResponse,
)
def grant_admin_permission(
    user_id: Annotated[int, Path(gt=0)],
    request: AdminPermissionGrantRequest,
    service: AdminPermissionService = Depends(get_admin_permission_service),
    current_admin: User = Depends(permissions_manage_dependency),
) -> AdminPermissionResponse:
    try:
        return service.grant(
            user_id,
            current_admin.user_id,
            request.permission,
            request.reason,
        )
    except (AdminPermissionNotFoundError, AdminPermissionStateError) as exc:
        _raise_permission_http_error(exc)
    except SQLAlchemyError as exc:
        _raise_permission_http_error(exc)


@router.post(
    "/users/{user_id}/permissions/revoke",
    response_model=AdminPermissionResponse,
)
def revoke_admin_permission(
    user_id: Annotated[int, Path(gt=0)],
    request: AdminPermissionGrantRequest,
    service: AdminPermissionService = Depends(get_admin_permission_service),
    current_admin: User = Depends(permissions_manage_dependency),
) -> AdminPermissionResponse:
    try:
        return service.revoke(
            user_id,
            current_admin.user_id,
            request.permission,
            request.reason,
        )
    except (AdminPermissionNotFoundError, AdminPermissionStateError) as exc:
        _raise_permission_http_error(exc)
    except SQLAlchemyError as exc:
        _raise_permission_http_error(exc)


def _raise_moderation_http_error(
    error: Exception,
    listing_id: int | None = None,
) -> NoReturn:
    if isinstance(error, ModerationListingNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found.",
        ) from error
    if isinstance(error, ModerationStateError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    if isinstance(error, ModerationReasonRequiredError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error

    logger.exception("Listing moderation request failed for %s", listing_id)
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Listing moderation is temporarily unavailable.",
    ) from error


@router.get(
    "/listings/pending",
    response_model=list[ListingResponse],
    dependencies=[Depends(listings_review_dependency)],
)
def list_pending_moderation(
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> list[ListingResponse]:
    try:
        return service.list_pending_listings()
    except SQLAlchemyError as exc:
        _raise_moderation_http_error(exc)


@router.get(
    "/listings/published",
    response_model=list[ListingResponse],
    dependencies=[Depends(listings_review_dependency)],
)
def list_published_listings(
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> list[ListingResponse]:
    try:
        return service.list_published_listings()
    except SQLAlchemyError as exc:
        _raise_moderation_http_error(exc)


@router.get(
    "/listings/removed",
    response_model=list[ListingResponse],
    dependencies=[Depends(listings_review_dependency)],
)
def list_removed_listings(
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> list[ListingResponse]:
    try:
        return service.list_removed_listings()
    except SQLAlchemyError as exc:
        _raise_moderation_http_error(exc)


@router.get(
    "/listings/{listing_id}/moderation-history",
    response_model=list[ListingModerationResponse],
    dependencies=[Depends(listings_review_dependency)],
)
def get_listing_moderation_history(
    listing_id: Annotated[int, Path(gt=0)],
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> list[ListingModerationResponse]:
    try:
        return service.get_moderation_history(listing_id)
    except (
        ModerationListingNotFoundError,
        ModerationStateError,
        ModerationReasonRequiredError,
        SQLAlchemyError,
    ) as exc:
        _raise_moderation_http_error(exc, listing_id)


@router.post(
    "/listings/{listing_id}/approve",
    response_model=ListingResponse,
)
def approve_listing(
    listing_id: Annotated[int, Path(gt=0)],
    request: ModerationApprovalRequest = Body(
        default=ModerationApprovalRequest(),
    ),
    current_admin: User = Depends(listings_review_dependency),
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> ListingResponse:
    try:
        return service.approve_listing(
            listing_id,
            current_admin.user_id,
            request.reason,
        )
    except (
        ModerationListingNotFoundError,
        ModerationStateError,
        ModerationReasonRequiredError,
        SQLAlchemyError,
    ) as exc:
        _raise_moderation_http_error(exc, listing_id)


@router.post(
    "/listings/{listing_id}/reject",
    response_model=ListingResponse,
)
def reject_listing(
    listing_id: Annotated[int, Path(gt=0)],
    request: ModerationReasonRequest,
    current_admin: User = Depends(listings_review_dependency),
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> ListingResponse:
    try:
        return service.reject_listing(
            listing_id,
            current_admin.user_id,
            request.reason,
        )
    except (
        ModerationListingNotFoundError,
        ModerationStateError,
        ModerationReasonRequiredError,
        SQLAlchemyError,
    ) as exc:
        _raise_moderation_http_error(exc, listing_id)


@router.post(
    "/listings/{listing_id}/hide",
    response_model=ListingResponse,
)
def hide_listing(
    listing_id: Annotated[int, Path(gt=0)],
    request: ModerationReasonRequest,
    current_admin: User = Depends(listings_review_dependency),
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> ListingResponse:
    try:
        return service.hide_listing(
            listing_id,
            current_admin.user_id,
            request.reason,
        )
    except (
        ModerationListingNotFoundError,
        ModerationStateError,
        ModerationReasonRequiredError,
        SQLAlchemyError,
    ) as exc:
        _raise_moderation_http_error(exc, listing_id)


@router.post(
    "/listings/{listing_id}/request-corrections",
    response_model=ListingResponse,
)
def request_listing_corrections(
    listing_id: Annotated[int, Path(gt=0)],
    request: ModerationReasonRequest,
    current_admin: User = Depends(listings_review_dependency),
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> ListingResponse:
    try:
        return service.request_corrections(
            listing_id,
            current_admin.user_id,
            request.reason,
        )
    except (
        ModerationListingNotFoundError,
        ModerationStateError,
        ModerationReasonRequiredError,
        SQLAlchemyError,
    ) as exc:
        _raise_moderation_http_error(exc, listing_id)


@router.post(
    "/listings/{listing_id}/restore",
    response_model=ListingResponse,
)
def restore_listing(
    listing_id: Annotated[int, Path(gt=0)],
    request: ModerationReasonRequest,
    current_admin: User = Depends(listings_review_dependency),
    service: ListingModerationService = Depends(
        get_listing_moderation_service,
    ),
) -> ListingResponse:
    try:
        return service.restore_listing(
            listing_id,
            current_admin.user_id,
            request.reason,
        )
    except (
        ModerationListingNotFoundError,
        ModerationStateError,
        ModerationReasonRequiredError,
        SQLAlchemyError,
    ) as exc:
        _raise_moderation_http_error(exc, listing_id)


@router.post(
    "/users/{user_id}/restrict",
    response_model=AccountModerationResponse,
)
def restrict_account(
    user_id: Annotated[int, Path(gt=0)],
    request: AccountModerationRequest,
    current_admin: User = Depends(accounts_restrict_dependency),
    service: AccountModerationService = Depends(
        get_account_moderation_service,
    ),
) -> AccountModerationResponse:
    try:
        return service.restrict(
            user_id,
            current_admin.user_id,
            request.reason,
        )
    except AccountModerationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AccountModerationStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Account restriction failed for user %s", user_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account moderation is temporarily unavailable.",
        ) from exc


@router.post(
    "/users/{user_id}/restore",
    response_model=AccountModerationResponse,
)
def restore_account(
    user_id: Annotated[int, Path(gt=0)],
    request: AccountModerationRequest,
    current_admin: User = Depends(accounts_restrict_dependency),
    service: AccountModerationService = Depends(
        get_account_moderation_service,
    ),
) -> AccountModerationResponse:
    try:
        return service.restore(
            user_id,
            current_admin.user_id,
            request.reason,
        )
    except AccountModerationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AccountModerationStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Account restoration failed for user %s", user_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Account moderation is temporarily unavailable.",
        ) from exc


@router.post(
    "/users/{user_id}/roles/landlord",
    response_model=LandlordRoleGrantResponse,
)
def grant_landlord_role(
    user_id: Annotated[int, Path(gt=0)],
    request: LandlordRoleGrantRequest,
    current_admin: User = Depends(accounts_roles_dependency),
    db: Session = Depends(get_db),
) -> LandlordRoleGrantResponse:
    if user_id == current_admin.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrators cannot grant the landlord role to themselves.",
        )

    try:
        granted = RoleService(db).grant_landlord_role(
            target_user_id=user_id,
            granted_by_user_id=current_admin.user_id,
            reason=request.reason,
        )
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User does not exist.",
        ) from exc
    except RoleConfigurationError as exc:
        logger.exception("Landlord role grant is unavailable")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Role assignment is temporarily unavailable.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Failed to grant landlord role")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Role assignment is temporarily unavailable.",
        ) from exc

    return LandlordRoleGrantResponse(user_id=user_id, granted=granted)


@router.get(
    "/users/{user_id}/role-history",
    response_model=list[AdminRoleAssignmentHistoryResponse],
)
def get_admin_role_history(
    user_id: Annotated[int, Path(gt=0)],
    current_admin: User = Depends(accounts_read_dependency),
    db: Session = Depends(get_db),
) -> list[AdminRoleAssignmentHistoryResponse]:
    try:
        rows = db.scalars(
            select(AdminRoleAssignmentHistory)
            .where(AdminRoleAssignmentHistory.target_user_id == user_id)
            .order_by(
                AdminRoleAssignmentHistory.created_at,
                AdminRoleAssignmentHistory.history_id,
            ),
        ).all()
    except SQLAlchemyError as exc:
        logger.exception("Administrator role history query failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Role history is temporarily unavailable.",
        ) from exc
    return [
        AdminRoleAssignmentHistoryResponse.model_validate(row)
        for row in rows
    ]


@router.get(
    "/audit-events",
    response_model=list[AdminAuditEventResponse],
)
def list_security_audit_events(
    actor_user_id: Annotated[int | None, Query(gt=0)] = None,
    action_type: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    resource_type: Annotated[
        str | None,
        Query(min_length=1, max_length=64),
    ] = None,
    resource_id: Annotated[
        str | None,
        Query(min_length=1, max_length=128),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    current_admin: User = Depends(audit_read_dependency),
    service: SecurityAuditQueryService = Depends(
        get_security_audit_query_service,
    ),
) -> list[AdminAuditEventResponse]:
    try:
        return service.list_events(
            actor_user_id=actor_user_id,
            action_type=action_type,
            resource_type=resource_type,
            resource_id=resource_id,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as exc:
        logger.exception("Security audit events could not be retrieved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Security audit records are temporarily unavailable.",
        ) from exc
