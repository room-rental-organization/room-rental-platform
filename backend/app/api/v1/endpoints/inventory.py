import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Header, HTTPException, Path, Query, Request, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import require_role
from app.db.session import get_db
from app.models.user import User
from app.schemas.inventory import (
    MAX_INVENTORY_ID,
    BulkRoomRegistration,
    BulkRoomRegistrationResponse,
    InventorySummary,
    InventoryPortfolioSummary,
    LifecycleConfirmation,
    SpaceArchiveEligibility,
    ListingLinkRequest,
    MembershipConfirmation,
    PropertyCreate,
    PropertyPage,
    PropertyPageWithSpaceCounts,
    PropertyResponse,
    PropertyRoomDefaultsUpdate,
    PropertyUpdate,
    RentableSpaceCreate,
    RentableSpacePage,
    RentableSpacePreparationPage,
    RentableSpacePreparationRead,
    RentableSpaceReadResponse,
    RentableSpaceResponse,
    RentableSpaceUpdate,
)
from app.schemas.listing_draft_batch import (
    BulkListingDraftRequest, BulkListingDraftResponse, DraftBatchIssue, DraftTarget, DraftTargetDetails,
    SharedDraftFields,
)
from app.schemas.vacancy_batch import BulkVacancyRequest, BulkVacancyResponse, VacancyBatchIssue, VacancyTarget
from app.services.photo_storage import photo_content_matches_type
from app.services.rental_state_token import BUSINESS_ZONE
from app.services.vacancy_batch_service import VacancyBatchError, VacancyBatchService
from app.services.listing_draft_batch_service import ListingDraftBatchError, ListingDraftBatchService
from app.services.inventory_service import (
    InventoryAmenityError,
    InventoryAreaError,
    InventoryBulkRegistrationError,
    InventoryConflictError,
    InventoryLifecycleConflict,
    InventoryLifecycleUnavailableError,
    InventoryNotFoundError,
    InventoryService,
    InventoryStaleVersionError,
    PropertyRegistrationMetadataUnavailable,
)


router = APIRouter(prefix="/users/me", tags=["landlord inventory"])
Landlord = Annotated[User, Depends(require_role("landlord"))]
ResourceId = Annotated[int, Path(gt=0, le=MAX_INVENTORY_ID)]
Cursor = Annotated[int | None, Query(gt=0, le=MAX_INVENTORY_ID)]
Limit = Annotated[int, Query(ge=1, le=100)]
PropertyFilter = Annotated[int | None, Query(gt=0, le=MAX_INVENTORY_ID)]
_VERSION_PATTERN = re.compile(r'"([1-9][0-9]{0,18})"')
_PRIVATE_HEADERS = {"Cache-Control": "private, no-store"}


class _BulkRegistrationRoute(APIRoute):
    """Apply the private response policy before dependencies and parsing can fail."""

    def validation_detail(self, exc: RequestValidationError):
        return [
            {key: error[key] for key in ("loc", "msg", "type")}
            for error in exc.errors()
        ]

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise HTTPException(
                    422, jsonable_encoder(self.validation_detail(exc)), headers=_PRIVATE_HEADERS,
                ) from None
            except HTTPException as exc:
                headers = {**(exc.headers or {}), **_PRIVATE_HEADERS}
                raise HTTPException(exc.status_code, exc.detail, headers=headers) from None

        return handle


class _BulkDatabaseRoute(_BulkRegistrationRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except SQLAlchemyError:
                raise HTTPException(503, "Inventory is temporarily unavailable.", headers=_PRIVATE_HEADERS) from None

        return handle


class _BulkDraftRoute(_BulkDatabaseRoute):
    def validation_detail(self, exc: RequestValidationError):
        issues = []
        for error in exc.errors():
            loc = error["loc"][1:]
            indices = []
            field = None
            if len(loc) >= 2 and loc[0] == "targets" and isinstance(loc[1], int):
                indices = [loc[1]]
                if len(loc) >= 3 and loc[2] in DraftTarget.model_fields:
                    field = loc[2]
                    if field == "details" and len(loc) >= 4 and loc[3] in DraftTargetDetails.model_fields:
                        field = loc[3]
            elif len(loc) >= 2 and loc[0] == "defaults" and loc[1] in SharedDraftFields.model_fields:
                field = loc[1]
            elif loc and loc[0] in BulkListingDraftRequest.model_fields:
                field = loc[0]
            issues.append(DraftBatchIssue(
                code="invalid_request_field", item_indices=indices, field=field,
            ).model_dump(exclude_none=True))
        return {"code": "invalid_draft_batch", "issues": issues}


class _BulkVacancyRoute(_BulkDatabaseRoute):
    def validation_detail(self, exc: RequestValidationError):
        issues = []
        for error in exc.errors():
            loc = error["loc"][1:] if error["loc"][0:1] == ("body",) else ()
            indices = [loc[1]] if len(loc) >= 2 and loc[0] == "targets" and isinstance(loc[1], int) else []
            field = None
            if indices and len(loc) >= 3 and loc[2] in VacancyTarget.model_fields:
                field = loc[2]
                if field == "overrides" and len(loc) >= 4 and loc[3] in {"availability_date", "monthly_rent"}:
                    field = loc[3]
            elif len(loc) >= 2 and loc[0] == "defaults" and loc[1] in {"availability_date", "monthly_rent"}:
                field = loc[1]
            elif loc and loc[0] in BulkVacancyRequest.model_fields:
                field = loc[0]
            code = {
                "monthly_rent": "invalid_monthly_rent",
                "availability_date": "invalid_availability_date",
            }.get(field, "invalid_request_field")
            issues.append(VacancyBatchIssue(code=code, item_indices=indices, field=field).model_dump(exclude_none=True))
        return {"code": "invalid_vacancy_batch", "issues": issues}


def get_inventory_service(db: Annotated[Session, Depends(get_db)]) -> InventoryService:
    return InventoryService(db)


Service = Annotated[InventoryService, Depends(get_inventory_service)]


def _require_version(values: Annotated[list[str] | None, Header(alias="If-Match")] = None) -> int:
    if not values:
        raise HTTPException(428, "An If-Match version is required.", headers=_PRIVATE_HEADERS)
    match = _VERSION_PATTERN.fullmatch(values[0].strip()) if len(values) == 1 else None
    if match is None or int(match[1]) > MAX_INVENTORY_ID:
        raise HTTPException(422, "If-Match must contain one quoted version.", headers=_PRIVATE_HEADERS)
    return int(match[1])


Version = Annotated[int, Depends(_require_version)]


@contextmanager
def _inventory_errors() -> Iterator[None]:
    try:
        yield
    except InventoryNotFoundError:
        raise HTTPException(404, "Inventory resource not found.", headers=_PRIVATE_HEADERS) from None
    except InventoryLifecycleConflict as exc:
        detail = {
            "code": "inventory_lifecycle_conflict",
            "blockers": [blocker.model_dump() for blocker in exc.blockers],
        }
        raise HTTPException(409, detail, headers=_PRIVATE_HEADERS) from None
    except InventoryLifecycleUnavailableError:
        raise HTTPException(503, "Inventory lifecycle changes are unavailable.", headers=_PRIVATE_HEADERS) from None
    except InventoryBulkRegistrationError as exc:
        detail = {"code": exc.code, "issues": [issue.model_dump() for issue in exc.issues]}
        status = 422 if exc.code == "invalid_bulk_registration" else 409
        raise HTTPException(status, detail, headers=_PRIVATE_HEADERS) from None
    except InventoryConflictError as exc:
        raise HTTPException(409, str(exc), headers=_PRIVATE_HEADERS) from None
    except InventoryStaleVersionError:
        raise HTTPException(412, "Inventory version no longer matches.", headers=_PRIVATE_HEADERS) from None
    except InventoryAreaError:
        raise HTTPException(422, "Area does not exist.", headers=_PRIVATE_HEADERS) from None
    except InventoryAmenityError:
        raise HTTPException(422, "Select amenities from the current catalogue.", headers=_PRIVATE_HEADERS) from None
    except PropertyRegistrationMetadataUnavailable:
        raise HTTPException(503, {
            "code": "property_registration_schema_outdated",
            "message": "The property was not saved. Saved map details and facilities require a database update.",
        }, headers=_PRIVATE_HEADERS) from None
    except SQLAlchemyError:
        raise HTTPException(503, "Inventory is temporarily unavailable.", headers=_PRIVATE_HEADERS) from None


def _resource_headers(response: Response, row_version: int) -> None:
    response.headers.update(_PRIVATE_HEADERS)
    response.headers["ETag"] = f'"{row_version}"'


@router.get("/properties", response_model=PropertyPageWithSpaceCounts | PropertyPage)
def list_properties(
    response: Response, landlord: Landlord, service: Service,
    cursor: Cursor = None, limit: Limit = 50, archived: bool | None = None,
    space_counts: bool = False, query: Annotated[str | None, Query(max_length=150)] = None,
) -> PropertyPage:
    with _inventory_errors():
        result = service.list_properties(
            landlord.user_id, cursor=cursor, limit=limit, archived=archived, space_counts=space_counts, search=query,
        )
    response.headers.update(_PRIVATE_HEADERS)
    return result


@router.post("/properties", status_code=201, response_model=PropertyResponse, responses={200: {"model": PropertyResponse}})
def create_property(
    changes: PropertyCreate, request: Request, response: Response, landlord: Landlord, service: Service,
) -> PropertyResponse:
    with _inventory_errors():
        result, created = service.create_property(landlord.user_id, changes)
    _resource_headers(response, result.row_version)
    if created:
        response.headers["Location"] = request.url_for(
            "get_inventory_property", property_id=result.property_id,
        ).path
    else:
        response.status_code = 200
    return result


@router.get("/properties/{property_id}/cover-photo", response_class=Response)
def get_property_cover(property_id: ResourceId, landlord: Landlord, service: Service) -> Response:
    with _inventory_errors():
        cover = service.get_property_cover(landlord.user_id, property_id)
        return Response(cover.content, media_type=cover.content_type,
                        headers={**_PRIVATE_HEADERS, "X-Content-Type-Options": "nosniff"})


@router.put("/properties/{property_id}/cover-photo", status_code=204, response_class=Response)
def put_property_cover(
    property_id: ResourceId, landlord: Landlord, service: Service, photo: Annotated[UploadFile, File()],
) -> Response:
    max_bytes = 2 * 1024 * 1024
    with photo.file:
        content = photo.file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(413, "Choose an image of 2 MB or less.", headers=_PRIVATE_HEADERS)
    if not photo.content_type or not photo_content_matches_type(photo.content_type, content):
        raise HTTPException(415, "Choose a JPEG, PNG, or WebP image.", headers=_PRIVATE_HEADERS)
    with _inventory_errors():
        service.save_property_cover(landlord.user_id, property_id, photo.content_type, content)
    return Response(status_code=204, headers=_PRIVATE_HEADERS)


@router.delete("/properties/{property_id}/cover-photo", status_code=204, response_class=Response)
def delete_property_cover(property_id: ResourceId, landlord: Landlord, service: Service) -> Response:
    with _inventory_errors():
        service.delete_property_cover(landlord.user_id, property_id)
    return Response(status_code=204, headers=_PRIVATE_HEADERS)


@router.patch("/properties/{property_id}/room-defaults", response_model=list[RentableSpaceResponse])
def update_property_room_defaults(
    property_id: ResourceId, response: Response, landlord: Landlord, service: Service,
    changes: PropertyRoomDefaultsUpdate,
) -> list[RentableSpaceResponse]:
    with _inventory_errors():
        rooms = service.update_property_room_defaults(landlord.user_id, property_id, changes)
    response.headers.update(_PRIVATE_HEADERS)
    return rooms


@router.get("/properties/{property_id}", response_model=PropertyResponse, name="get_inventory_property")
def get_property(
    property_id: ResourceId, response: Response, landlord: Landlord, service: Service,
) -> PropertyResponse:
    with _inventory_errors():
        result = service.get_property(landlord.user_id, property_id)
    _resource_headers(response, result.row_version)
    return result


@router.patch("/properties/{property_id}", response_model=PropertyResponse)
def update_property(
    property_id: ResourceId, changes: PropertyUpdate, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> PropertyResponse:
    with _inventory_errors():
        result = service.update_property(landlord.user_id, property_id, version, changes)
    _resource_headers(response, result.row_version)
    return result


@router.get("/rentable-spaces", response_model=RentableSpacePreparationPage | RentableSpacePage)
def list_spaces(
    response: Response, landlord: Landlord, service: Service, db: Annotated[Session, Depends(get_db)],
    property_id: PropertyFilter = None, provisional: bool | None = None,
    archived: bool | None = None, cursor: Cursor = None, limit: Limit = 50,
    vacancy_preparation: bool = False, management_status: bool = False,
) -> RentableSpacePage:
    with _inventory_errors():
        now = datetime.now(BUSINESS_ZONE) if vacancy_preparation or management_status else None
        result = service.list_spaces(
            landlord.user_id, property_id=property_id, provisional=provisional,
            archived=archived, cursor=cursor, limit=limit, as_of_date=now.date() if now else None,
            management_now=now if management_status else None,
        )
        if vacancy_preparation:
            facts = VacancyBatchService(db).preview(
                landlord.user_id, [room.rentable_space_id for room in result.items], now=now,
            )
            if len(facts) != len(result.items):
                raise InventoryNotFoundError
            result = RentableSpacePreparationPage(
                next_cursor=result.next_cursor,
                items=[
                    RentableSpacePreparationRead(
                        **room.model_dump(exclude={"membership_state"}),
                        vacancy_preparation=facts[room.rentable_space_id],
                    )
                    for room in result.items
                ],
            )
    response.headers.update(_PRIVATE_HEADERS)
    return result


@router.get(
    "/rentable-spaces/{rentable_space_id}",
    response_model=RentableSpaceReadResponse,
    name="get_inventory_space",
)
def get_space(
    rentable_space_id: ResourceId, response: Response, landlord: Landlord, service: Service,
) -> RentableSpaceReadResponse:
    with _inventory_errors():
        result = service.get_space(landlord.user_id, rentable_space_id)
    _resource_headers(response, result.row_version)
    return result


@router.post(
    "/properties/{property_id}/rentable-spaces",
    status_code=201,
    response_model=RentableSpaceResponse,
    responses={200: {"model": RentableSpaceResponse}},
)
def create_space(
    property_id: ResourceId, changes: RentableSpaceCreate, request: Request,
    response: Response, landlord: Landlord, service: Service,
) -> RentableSpaceResponse:
    with _inventory_errors():
        result, created = service.create_space(landlord.user_id, property_id, changes)
    _resource_headers(response, result.row_version)
    if created:
        response.headers["Location"] = request.url_for(
            "get_inventory_space", rentable_space_id=result.rentable_space_id,
        ).path
    else:
        response.status_code = 200
    return result


def create_spaces_bulk(
    property_id: ResourceId, changes: BulkRoomRegistration, response: Response,
    landlord: Landlord, service: Service,
) -> BulkRoomRegistrationResponse:
    with _inventory_errors():
        result = service.create_spaces_bulk(landlord.user_id, property_id, changes)
    response.headers.update(_PRIVATE_HEADERS)
    if result.created_count == 0:
        response.status_code = 200
    return result


router.add_api_route(
    "/properties/{property_id}/rentable-spaces/bulk",
    create_spaces_bulk,
    methods=["POST"],
    status_code=201,
    response_model=BulkRoomRegistrationResponse,
    responses={200: {"model": BulkRoomRegistrationResponse}},
    route_class_override=_BulkRegistrationRoute,
)


def create_listing_drafts_bulk(
    property_id: ResourceId, changes: BulkListingDraftRequest, response: Response,
    landlord: Landlord, db: Annotated[Session, Depends(get_db)],
) -> BulkListingDraftResponse:
    with _inventory_errors():
        try:
            result = ListingDraftBatchService(db).create(landlord.user_id, property_id, changes)
        except ListingDraftBatchError as exc:
            status = 422 if exc.code == "invalid_draft_batch" else 409
            detail = {"code": exc.code, "issues": [issue.model_dump(exclude_none=True) for issue in exc.issues]}
            raise HTTPException(status, detail) from None
    response.headers.update(_PRIVATE_HEADERS)
    if result.outcome == "replayed":
        response.status_code = 200
    return result


router.add_api_route(
    "/properties/{property_id}/listing-drafts/bulk",
    create_listing_drafts_bulk,
    methods=["POST"],
    status_code=201,
    response_model=BulkListingDraftResponse,
    responses={200: {"model": BulkListingDraftResponse}},
    route_class_override=_BulkDraftRoute,
)


def create_vacancies_bulk(
    property_id: ResourceId, changes: BulkVacancyRequest, response: Response,
    landlord: Landlord, db: Annotated[Session, Depends(get_db)],
) -> BulkVacancyResponse:
    with _inventory_errors():
        try:
            result = VacancyBatchService(db).create(landlord.user_id, property_id, changes)
        except VacancyBatchError as exc:
            status = 422 if exc.code == "invalid_vacancy_batch" else 409
            detail = {"code": exc.code, "issues": [issue.model_dump(exclude_none=True) for issue in exc.issues]}
            raise HTTPException(status, detail) from None
    response.headers.update(_PRIVATE_HEADERS)
    if result.outcome == "replayed":
        response.status_code = 200
    return result


router.add_api_route(
    "/properties/{property_id}/vacancies/bulk",
    create_vacancies_bulk,
    methods=["POST"],
    status_code=201,
    response_model=BulkVacancyResponse,
    responses={200: {"model": BulkVacancyResponse}},
    route_class_override=_BulkVacancyRoute,
)


@router.patch("/rentable-spaces/{rentable_space_id}", response_model=RentableSpaceResponse)
def update_space(
    rentable_space_id: ResourceId, changes: RentableSpaceUpdate, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> RentableSpaceResponse:
    with _inventory_errors():
        result = service.update_space(landlord.user_id, rentable_space_id, version, changes)
    _resource_headers(response, result.row_version)
    return result


@router.post("/rentable-spaces/{rentable_space_id}/confirm-membership", response_model=RentableSpaceResponse)
def confirm_membership(
    rentable_space_id: ResourceId, changes: MembershipConfirmation, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> RentableSpaceResponse:
    with _inventory_errors():
        result = service.confirm_membership(landlord.user_id, rentable_space_id, version, changes)
    _resource_headers(response, result.row_version)
    return result

@router.post("/rentable-spaces/{rentable_space_id}/link-listing", response_model=RentableSpaceResponse)
def link_listing(
    rentable_space_id: ResourceId, changes: ListingLinkRequest, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> RentableSpaceResponse:
    with _inventory_errors():
        result = service.link_listing(landlord.user_id, rentable_space_id, version, changes)
    _resource_headers(response, result.row_version)
    return result


@router.get("/inventory/summary", response_model=InventoryPortfolioSummary)
def inventory_portfolio_summary(
    response: Response, landlord: Landlord, service: Service,
) -> InventoryPortfolioSummary:
    with _inventory_errors():
        result = service.summarize(landlord.user_id)
    response.headers.update(_PRIVATE_HEADERS)
    return result


@router.get("/properties/{property_id}/summary", response_model=InventorySummary)
def inventory_property_summary(
    property_id: ResourceId, response: Response, landlord: Landlord, service: Service,
) -> InventorySummary:
    with _inventory_errors():
        result = service.summarize(landlord.user_id, property_id)
    response.headers.update(_PRIVATE_HEADERS)
    return result


@router.get("/rentable-spaces/{rentable_space_id}/archive-eligibility", response_model=SpaceArchiveEligibility)
def space_archive_eligibility(
    rentable_space_id: ResourceId, response: Response, landlord: Landlord, service: Service,
) -> SpaceArchiveEligibility:
    with _inventory_errors():
        result = service.space_archive_eligibility(landlord.user_id, rentable_space_id)
    response.headers.update(_PRIVATE_HEADERS)
    return result


@router.post("/properties/{property_id}/archive", response_model=PropertyResponse)
def archive_property(
    property_id: ResourceId, confirmation: LifecycleConfirmation, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> PropertyResponse:
    with _inventory_errors():
        result = service.transition_property(landlord.user_id, property_id, version, archive=True)
    _resource_headers(response, result.row_version)
    return result


@router.post("/properties/{property_id}/restore", response_model=PropertyResponse)
def restore_property(
    property_id: ResourceId, confirmation: LifecycleConfirmation, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> PropertyResponse:
    with _inventory_errors():
        result = service.transition_property(landlord.user_id, property_id, version, archive=False)
    _resource_headers(response, result.row_version)
    return result


@router.post("/rentable-spaces/{rentable_space_id}/archive", response_model=RentableSpaceResponse)
def archive_space(
    rentable_space_id: ResourceId, confirmation: LifecycleConfirmation, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> RentableSpaceResponse:
    with _inventory_errors():
        result = service.transition_space(landlord.user_id, rentable_space_id, version, archive=True)
    _resource_headers(response, result.row_version)
    return result


@router.post("/rentable-spaces/{rentable_space_id}/restore", response_model=RentableSpaceResponse)
def restore_space(
    rentable_space_id: ResourceId, confirmation: LifecycleConfirmation, response: Response,
    landlord: Landlord, service: Service, version: Version,
) -> RentableSpaceResponse:
    with _inventory_errors():
        result = service.transition_space(landlord.user_id, rentable_space_id, version, archive=False)
    _resource_headers(response, result.row_version)
    return result
