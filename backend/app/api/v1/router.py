from fastapi import APIRouter

from app.api.v1.endpoints.assistant import router as assistant_router
from app.api.v1.endpoints.admin import router as admin_router
from app.api.v1.endpoints.abuse_support import (
    admin_router as abuse_support_admin_router,
    support_router,
)
from app.api.v1.endpoints.amenities import router as amenities_router
from app.api.v1.endpoints.areas import router as areas_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.contact_requests import router as contact_requests_router
from app.api.v1.endpoints.conversations import router as conversations_router
from app.api.v1.endpoints.listings import router as listings_router
from app.api.v1.endpoints.inventory import router as inventory_router
from app.api.v1.endpoints.landlord_listings import router as landlord_listings_router
from app.api.v1.endpoints.leads import router as leads_router
from app.api.v1.endpoints.reporting import router as reporting_router
from app.api.v1.endpoints.rental_interests import router as rental_interests_router
from app.api.v1.endpoints.rental_interest_notifications import (
    router as rental_interest_notifications_router,
)
from app.api.v1.endpoints.notification_operations import (
    router as notification_operations_router,
)
from app.api.v1.endpoints.reviews import router as reviews_router
from app.api.v1.endpoints.saved_searches import router as saved_searches_router
from app.api.v1.endpoints.saved_listings import router as saved_listings_router
from app.api.v1.endpoints.users import router as users_router
from app.api.v1.endpoints.whatsapp import router as whatsapp_router
from app.api.v1.endpoints.trust_verification import router as trust_verification_router
from app.api.v1.endpoints.tenant_rental_profiles import (
    router as tenant_rental_profiles_router,
)
from app.api.v1.endpoints.vacancies import router as vacancies_router


api_router = APIRouter(prefix="/api/v1")
api_router.include_router(assistant_router)
api_router.include_router(admin_router)
api_router.include_router(abuse_support_admin_router)
api_router.include_router(support_router)
api_router.include_router(amenities_router)
api_router.include_router(auth_router)
api_router.include_router(areas_router)
api_router.include_router(contact_requests_router)
api_router.include_router(conversations_router)
api_router.include_router(listings_router)
api_router.include_router(inventory_router)
api_router.include_router(landlord_listings_router)
api_router.include_router(leads_router)
api_router.include_router(reporting_router)
api_router.include_router(rental_interests_router)
api_router.include_router(rental_interest_notifications_router)
api_router.include_router(notification_operations_router)
api_router.include_router(reviews_router)
api_router.include_router(saved_searches_router)
api_router.include_router(saved_listings_router)
api_router.include_router(users_router)
api_router.include_router(whatsapp_router)
api_router.include_router(trust_verification_router)
api_router.include_router(tenant_rental_profiles_router)
api_router.include_router(vacancies_router)