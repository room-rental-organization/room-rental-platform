import logging
from datetime import date
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Path,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import require_role
from app.db.session import get_db
from app.models.user import User
from app.schemas.landlord_listing import (
    ListingAvailabilityUpdate,
    LandlordListingCreateRequest,
    ListingCreateRequest,
    ListingUpdateRequest,
)
from app.schemas.landlord_dashboard import LandlordBusinessDashboardResponse
from app.schemas.landlord_performance_analytics import (
    LandlordAnalyticsGrain,
    LandlordPerformanceAnalyticsResponse,
)
from app.schemas.listing import LandlordListingResponse
from app.services.inventory_service import InventoryConflictError, InventoryNotFoundError, InventoryStaleVersionError
from app.services.landlord_dashboard_service import (
    LandlordBusinessDashboardService,
)
from app.services.landlord_listing_service import (
    LandlordListingService,
    ListingAmenityNotFoundError,
    ListingAreaNotFoundError,
    ListingNotFoundError,
    ListingStateError,
)
from app.services.landlord_performance_analytics_service import (
    LandlordAnalyticsListingNotFoundError,
    LandlordPerformanceAnalyticsService,
    LandlordPerformanceRangeError,
)
from app.services.photo_storage import (
    photo_content_matches_type,
    PhotoStorageConfigurationError,
    PhotoStorageError,
)


logger = logging.getLogger(__name__)

router = APIRouter(tags=["landlord listings"])
landlord_dependency = require_role("landlord")
MAX_PHOTO_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}


def get_landlord_listing_service(
    db: Session = Depends(get_db),
) -> LandlordListingService:
    return LandlordListingService(db)


def get_landlord_dashboard_service(
    db: Session = Depends(get_db),
) -> LandlordBusinessDashboardService:
    return LandlordBusinessDashboardService(db)


def get_landlord_performance_analytics_service(
    db: Session = Depends(get_db),
) -> LandlordPerformanceAnalyticsService:
    return LandlordPerformanceAnalyticsService(db)


@router.get(
    "/users/me/business-dashboard",
    response_model=LandlordBusinessDashboardResponse,
)
def get_business_dashboard(
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordBusinessDashboardService = Depends(
        get_landlord_dashboard_service,
    ),
) -> LandlordBusinessDashboardResponse:
    try:
        return service.get_summary(current_landlord.user_id)
    except SQLAlchemyError as exc:
        logger.exception("Failed to retrieve landlord business dashboard")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Dashboard data is temporarily unavailable.",
        ) from exc


@router.get(
    "/users/me/performance-analytics",
    response_model=LandlordPerformanceAnalyticsResponse,
)
def get_performance_analytics(
    response: Response,
    start_date: date,
    end_date: date,
    grain: LandlordAnalyticsGrain = "weekly",
    listing_id: Annotated[int | None, Query(gt=0)] = None,
    property_listing_id: Annotated[
        int | None,
        Query(
            gt=0,
            description=(
                "An owned room listing used to select its property by Google "
                "Place ID, or exact stored address when no Place ID exists."
            ),
        ),
    ] = None,
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordPerformanceAnalyticsService = Depends(
        get_landlord_performance_analytics_service,
    ),
) -> LandlordPerformanceAnalyticsResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return service.report(
            current_landlord.user_id,
            start_date,
            end_date,
            grain,
            listing_id=listing_id,
            property_listing_id=property_listing_id,
        )
    except LandlordPerformanceRangeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except LandlordAnalyticsListingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Failed to retrieve landlord performance analytics")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Performance analytics are temporarily unavailable.",
        ) from exc


@router.get(
    "/users/me/listings",
    response_model=list[LandlordListingResponse],
)
def list_my_listings(
    response: Response,
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordListingService = Depends(get_landlord_listing_service),
) -> list[LandlordListingResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return service.list_for_landlord(current_landlord.user_id)
    except SQLAlchemyError as exc:
        logger.exception("Failed to retrieve landlord listings")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Listing data is temporarily unavailable.",
            headers={"Cache-Control": "private, no-store"},
        ) from exc


@router.post(
    "/listings",
    response_model=LandlordListingResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_listing(
    changes: LandlordListingCreateRequest,
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordListingService = Depends(get_landlord_listing_service),
) -> LandlordListingResponse:
    draft = ListingCreateRequest.model_validate(
        changes.model_dump(exclude={"rentable_space_id", "rentable_space_version"}),
    )
    try:
        if changes.rentable_space_id is None:
            if changes.rentable_space_version is not None:
                raise HTTPException(422, "A room must be supplied with its version.")
            return service.create_listing(current_landlord.user_id, draft)
        return service.create_listing(
            current_landlord.user_id,
            draft,
            rentable_space_id=changes.rentable_space_id,
            **({"expected_version": changes.rentable_space_version} if changes.rentable_space_version is not None else {}),
        )
    except InventoryStaleVersionError:
        raise HTTPException(412, "This room changed. Refresh and review it before saving.") from None
    except InventoryNotFoundError:
        raise HTTPException(404, "Inventory resource not found.") from None
    except InventoryConflictError as exc:
        raise HTTPException(409, str(exc)) from None
    except ListingAreaNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Area does not exist.",
        ) from exc
    except ListingAmenityNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.warning("Failed to create listing")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Listing could not be created right now.",
        ) from exc


@router.patch(
    "/listings/{listing_id}",
    response_model=LandlordListingResponse,
)
def update_listing(
    changes: ListingUpdateRequest,
    listing_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordListingService = Depends(get_landlord_listing_service),
) -> LandlordListingResponse:
    try:
        return service.update_listing(
            current_landlord.user_id,
            listing_id,
            changes,
        )
    except ListingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found.",
        ) from exc
    except ListingAreaNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Area does not exist.",
        ) from exc
    except ListingAmenityNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except ListingStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Failed to update listing %s", listing_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Listing could not be updated right now.",
        ) from exc


@router.post(
    "/listings/{listing_id}/submit",
    response_model=LandlordListingResponse,
)
def submit_listing(
    listing_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordListingService = Depends(get_landlord_listing_service),
) -> LandlordListingResponse:
    try:
        return service.submit_listing(current_landlord.user_id, listing_id)
    except ListingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found.",
        ) from exc
    except ListingStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Failed to submit listing %s", listing_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Listing could not be submitted right now.",
        ) from exc


@router.post(
    "/listings/{listing_id}/withdraw",
    response_model=LandlordListingResponse,
)
def withdraw_listing(
    listing_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordListingService = Depends(get_landlord_listing_service),
) -> LandlordListingResponse:
    try:
        return service.withdraw_listing(current_landlord.user_id, listing_id)
    except ListingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Failed to withdraw listing %s", listing_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Listing could not be withdrawn right now.",
        ) from exc


@router.patch(
    "/listings/{listing_id}/availability",
    response_model=LandlordListingResponse,
)
def update_listing_availability(
    changes: ListingAvailabilityUpdate,
    listing_id: Annotated[int, Path(gt=0)],
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordListingService = Depends(get_landlord_listing_service),
) -> LandlordListingResponse:
    try:
        return service.update_availability(
            current_landlord.user_id,
            listing_id,
            changes.availability_status,
        )
    except ListingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Listing not found.",
        ) from exc
    except ListingStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        logger.exception("Failed to update availability for listing %s", listing_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Listing availability could not be updated right now.",
        ) from exc


@router.post(
    "/listings/{listing_id}/photos",
    response_model=LandlordListingResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_listing_photo(
    listing_id: Annotated[int, Path(gt=0)],
    photo: Annotated[UploadFile, File()],
    current_landlord: User = Depends(landlord_dependency),
    service: LandlordListingService = Depends(get_landlord_listing_service),
) -> LandlordListingResponse:
    try:
        if photo.content_type not in ALLOWED_PHOTO_TYPES:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Upload a JPEG, PNG, or WebP image.",
            )

        content = photo.file.read(MAX_PHOTO_UPLOAD_BYTES + 1)
        if not content:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The uploaded image is empty.",
            )
        if len(content) > MAX_PHOTO_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="The image must be 10 MB or smaller.",
            )
        if not photo_content_matches_type(photo.content_type, content):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="The uploaded file does not match its image type.",
            )
        photo.file.seek(0)

        try:
            return service.upload_photo(
                current_landlord.user_id,
                listing_id,
                photo.file,
            )
        except ListingNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Listing not found.",
            ) from exc
        except ListingStateError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        except PhotoStorageConfigurationError as exc:
            logger.error(
                "Cloudinary photo storage is not configured",
                extra={
                    "event_name": "external_provider_failure",
                    "provider": "cloudinary",
                    "failure_type": type(exc).__name__,
                },
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Photo uploads are not configured.",
            ) from exc
        except PhotoStorageError as exc:
            logger.exception(
                "Cloudinary photo upload failed",
                extra={
                    "event_name": "external_provider_failure",
                    "provider": "cloudinary",
                    "failure_type": type(exc).__name__,
                },
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Photo upload is temporarily unavailable.",
            ) from exc
        except SQLAlchemyError as exc:
            logger.exception(
                "Failed to save listing photo for listing %s",
                listing_id,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Photo upload is temporarily unavailable.",
            ) from exc
    finally:
        photo.file.close()
