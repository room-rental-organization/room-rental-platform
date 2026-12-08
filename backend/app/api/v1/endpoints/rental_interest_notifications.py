import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_role
from app.db.session import get_db
from app.models.user import User
from app.schemas.rental_interest_notification import (
    NotificationHistoryPageResponse,
    NotificationMarkAllReadResponse,
    NotificationPreferenceCategory,
    NotificationPreferenceChannel,
    NotificationPreferenceUpdateRequest,
    NotificationDeliveryScheduleUpdateRequest,
    NotificationPreferencesResponse,
    NotificationPreferenceResponse,
    NotificationResponse,
    NotificationUnreadCountResponse,
    RentalInterestNotificationResponse,
)
from app.services.notification_preference_service import (
    NotificationPreferenceConsentError,
    NotificationPreferenceService,
    NotificationPreferenceUnavailableError,
    NotificationWhatsAppUnavailableError,
)
from app.services.rental_interest_notification_service import (
    RentalInterestNotificationNotFoundError,
    RentalInterestNotificationService,
)


logger = logging.getLogger(__name__)

router = APIRouter(tags=["notifications"])
tenant_dependency = require_role("tenant")


def get_rental_interest_notification_service(
    db: Session = Depends(get_db),
) -> RentalInterestNotificationService:
    return RentalInterestNotificationService(db)


def get_notification_preference_service(
    db: Session = Depends(get_db),
) -> NotificationPreferenceService:
    return NotificationPreferenceService(db)


@router.get(
    "/users/me/notifications",
    response_model=list[NotificationResponse],
)
def list_my_notifications(
    limit: int = Query(default=100, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> list[NotificationResponse]:
    try:
        return service.list_for_user(current_user.user_id, limit=limit)
    except SQLAlchemyError as exc:
        logger.exception("Notifications could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notifications are temporarily unavailable.",
        ) from exc


@router.get(
    "/users/me/notifications/history",
    response_model=NotificationHistoryPageResponse,
)
def list_my_notification_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    current_user: User = Depends(get_current_user),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> NotificationHistoryPageResponse:
    try:
        items = service.list_for_user(
            current_user.user_id,
            limit=limit,
            offset=offset,
        )
        total = service.count_for_user(current_user.user_id)
        return NotificationHistoryPageResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + len(items) < total,
        )
    except SQLAlchemyError as exc:
        logger.exception("Notification history could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification history is temporarily unavailable.",
        ) from exc


@router.get(
    "/users/me/notifications/unread-count",
    response_model=NotificationUnreadCountResponse,
)
def get_my_notification_unread_count(
    current_user: User = Depends(get_current_user),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> NotificationUnreadCountResponse:
    try:
        return NotificationUnreadCountResponse(
            unread_count=service.unread_count_for_user(current_user.user_id),
        )
    except SQLAlchemyError as exc:
        logger.exception("Notification unread count could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification count is temporarily unavailable.",
        ) from exc


@router.patch(
    "/users/me/notifications/read-all",
    response_model=NotificationMarkAllReadResponse,
)
def mark_all_my_notifications_read(
    current_user: User = Depends(get_current_user),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> NotificationMarkAllReadResponse:
    try:
        updated_count, read_at = service.mark_all_read(current_user.user_id)
        return NotificationMarkAllReadResponse(
            updated_count=updated_count,
            read_at=read_at,
        )
    except SQLAlchemyError as exc:
        logger.exception("Notifications could not be marked read")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notifications could not be updated right now.",
        ) from exc


@router.get(
    "/users/me/rental-interest-notifications",
    response_model=list[RentalInterestNotificationResponse],
)
def list_my_rental_interest_notifications(
    current_user: User = Depends(get_current_user),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> list[RentalInterestNotificationResponse]:
    try:
        return service.list_rental_interest_for_user(current_user.user_id)
    except SQLAlchemyError as exc:
        logger.exception("Rental-interest notifications could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notifications are temporarily unavailable.",
        ) from exc


@router.patch(
    "/users/me/notifications/{notification_id}/read",
    response_model=NotificationResponse,
)
@router.patch(
    "/users/me/rental-interest-notifications/{notification_id}/read",
    response_model=NotificationResponse,
)
def mark_rental_interest_notification_read(
    notification_id: Annotated[int, Path(gt=0)],
    current_user: User = Depends(get_current_user),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> NotificationResponse:
    try:
        return service.mark_read(current_user.user_id, notification_id)
    except RentalInterestNotificationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception(
            "Notification %s could not be marked read",
            notification_id,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The notification could not be updated right now.",
        ) from exc


@router.get(
    "/users/me/notification-preferences/vacancy-match",
    response_model=NotificationPreferenceResponse,
)
@router.get(
    "/users/me/notification-preferences/vacancy-match-whatsapp",
    response_model=NotificationPreferenceResponse,
)
def get_vacancy_match_whatsapp_preference(
    current_tenant: User = Depends(tenant_dependency),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> NotificationPreferenceResponse:
    try:
        return service.get_vacancy_match_preferences(
            current_tenant.user_id,
        )
    except SQLAlchemyError as exc:
        logger.exception("Vacancy notification preference could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification preferences are temporarily unavailable.",
        ) from exc


@router.put(
    "/users/me/notification-preferences/vacancy-match/whatsapp",
    response_model=NotificationPreferenceResponse,
    operation_id="update_vacancy_match_whatsapp_channel_preference",
)
@router.put(
    "/users/me/notification-preferences/vacancy-match-whatsapp",
    response_model=NotificationPreferenceResponse,
)
def update_vacancy_match_whatsapp_preference(
    request: NotificationPreferenceUpdateRequest,
    current_tenant: User = Depends(tenant_dependency),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> NotificationPreferenceResponse:
    try:
        return service.update_vacancy_match_whatsapp_preference(
            current_tenant.user_id,
            request,
        )
    except NotificationPreferenceConsentError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except NotificationWhatsAppUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Vacancy notification preference could not be saved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification preferences are temporarily unavailable.",
        ) from exc


@router.put(
    "/users/me/notification-preferences/vacancy-match/in-app",
    response_model=NotificationPreferenceResponse,
)
def update_vacancy_match_in_app_preference(
    request: NotificationPreferenceUpdateRequest,
    current_tenant: User = Depends(tenant_dependency),
    service: RentalInterestNotificationService = Depends(
        get_rental_interest_notification_service,
    ),
) -> NotificationPreferenceResponse:
    try:
        return service.update_vacancy_match_preference(
            current_tenant.user_id,
            "in_app",
            request,
        )
    except NotificationPreferenceConsentError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("In-app vacancy alert preference could not be saved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification preferences are temporarily unavailable.",
        ) from exc


@router.get(
    "/users/me/notification-preferences",
    response_model=NotificationPreferencesResponse,
)
def get_my_notification_preferences(
    current_user: User = Depends(get_current_user),
    service: NotificationPreferenceService = Depends(
        get_notification_preference_service,
    ),
) -> NotificationPreferencesResponse:
    try:
        return service.get_for_user(current_user.user_id)
    except SQLAlchemyError as exc:
        logger.exception("Notification preferences could not be loaded")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification preferences are temporarily unavailable.",
        ) from exc


@router.put(
    "/users/me/notification-schedule",
    response_model=NotificationPreferencesResponse,
)
def update_my_notification_schedule(
    request: NotificationDeliveryScheduleUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: NotificationPreferenceService = Depends(
        get_notification_preference_service,
    ),
) -> NotificationPreferencesResponse:
    try:
        return service.update_delivery_schedule(
            current_user.user_id,
            request,
        )
    except SQLAlchemyError as exc:
        logger.exception("Notification schedule could not be saved")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification schedule is temporarily unavailable.",
        ) from exc


@router.put(
    "/users/me/notification-preferences/{event_category}/{channel}",
    response_model=NotificationPreferencesResponse,
)
def update_my_notification_preference(
    event_category: NotificationPreferenceCategory,
    channel: NotificationPreferenceChannel,
    request: NotificationPreferenceUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: NotificationPreferenceService = Depends(
        get_notification_preference_service,
    ),
) -> NotificationPreferencesResponse:
    try:
        return service.update_for_user(
            current_user.user_id,
            event_category,
            channel,
            request,
        )
    except NotificationPreferenceConsentError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except NotificationWhatsAppUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except NotificationPreferenceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Notification preference could not be updated")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notification preferences are temporarily unavailable.",
        ) from exc
