from django.urls import path

from apps.ai.views import PartnerAssistantFeedbackView, PartnerAssistantView
from apps.buzz import views as BuzzViews
from apps.bookings import partner_views as cv
from apps.experiences import partner_views as tv
from apps.hotels import partner_views as hv
from apps.orders import restaurant_views as rv
from apps.parcels import partner_views as pv
from apps.pharma import partner_views as phv
from apps.stores import partner_views as shv
from apps.rides import driver_views as dv

from . import views

from .team import MANAGER, OWNER, STAFF, member_route

urlpatterns = [
    path("categories", views.PartnerCatalogView.as_view(), name="partner-categories"),
    path("me", views.PartnerMeView.as_view(), name="partner-me"),
    path("onboarding/category", views.ChooseCategoryView.as_view(), name="partner-onboarding-category"),
    path("onboarding/profile", views.ProfileView.as_view(), name="partner-onboarding-profile"),
    path("onboarding/location", views.LocationView.as_view(), name="partner-onboarding-location"),
    path("onboarding/submit", views.SubmitView.as_view(), name="partner-onboarding-submit"),
    # Partner Home / operations
    path("home", views.HomeView.as_view(), name="partner-home"),
    path("assistant", PartnerAssistantView.as_view(), name="partner-assistant"),
    path("assistant/<uuid:pk>/feedback", PartnerAssistantFeedbackView.as_view(), name="partner-assistant-feedback"),
    path("availability", views.AvailabilityView.as_view(), name="partner-availability"),
    path("work", views.WorkView.as_view(), name="partner-work"),
    path("work/<slug:kind>/<uuid:pk>/<slug:action>", views.WorkActionView.as_view(), name="partner-work-action"),
    path("earnings", views.EarningsView.as_view(), name="partner-earnings"),
    path("notifications", views.NotificationListView.as_view(), name="partner-notifications"),
    path("notifications/read-all", views.NotificationReadView.as_view(), name="partner-notifications-read-all"),
    path("notifications/<uuid:pk>/read", views.NotificationReadView.as_view(), name="partner-notification-read"),
    # Restaurant mode (apps.orders.restaurant): menu, kitchen operations, order history, offers, insights
    path("restaurant/menu", rv.MenuView.as_view(), name="partner-restaurant-menu"),
    path("restaurant/menu/categories", rv.MenuCategoriesView.as_view(), name="partner-restaurant-categories"),
    path("restaurant/menu/categories/order", rv.MenuCategoryOrderView.as_view(), name="partner-restaurant-categories-order"),
    path("restaurant/menu/categories/<uuid:pk>", rv.MenuCategoryView.as_view(), name="partner-restaurant-category"),
    path("restaurant/menu/items", rv.MenuItemsView.as_view(), name="partner-restaurant-items"),
    path("restaurant/menu/items/order", rv.MenuItemOrderView.as_view(), name="partner-restaurant-items-order"),
    path("restaurant/menu/items/<uuid:pk>", rv.MenuItemView.as_view(), name="partner-restaurant-item"),
    path("restaurant/operations", rv.OperationsView.as_view(), name="partner-restaurant-operations"),
    path("restaurant/orders", rv.OrdersView.as_view(), name="partner-restaurant-orders"),
    path("restaurant/kitchen", rv.KitchenView.as_view(), name="partner-restaurant-kitchen"),
    path("restaurant/offers", rv.OffersView.as_view(), name="partner-restaurant-offers"),
    path("restaurant/offers/<uuid:pk>/<slug:action>", rv.OfferActionView.as_view(), name="partner-restaurant-offer-action"),
    path("restaurant/insights", rv.InsightsView.as_view(), name="partner-restaurant-insights"),
    # Driver mode (apps.rides.driver): profile & vehicle, earnings, trip history, rate rider, safety
    path("driver/profile", dv.ProfileView.as_view(), name="partner-driver-profile"),
    path("driver/earnings", dv.EarningsView.as_view(), name="partner-driver-earnings"),
    path("driver/trips", dv.TripsView.as_view(), name="partner-driver-trips"),
    path("driver/trips/<uuid:pk>/rate-rider", dv.RateRiderView.as_view(), name="partner-driver-rate-rider"),
    path("driver/trips/<uuid:pk>/safety", dv.SafetyView.as_view(), name="partner-driver-safety"),
    # Click. Buzz posts (every partner type with a live listing)
    path("buzz", BuzzViews.PartnerBuzzView.as_view(), name="partner-buzz"),
    path("buzz/media", BuzzViews.PartnerBuzzMediaView.as_view(), name="partner-buzz-media"),
    path("buzz/media/<uuid:pk>", BuzzViews.PartnerBuzzMediaView.as_view(), name="partner-buzz-media-item"),
    path("buzz/community", BuzzViews.PartnerBuzzCommunityView.as_view(), name="partner-buzz-community"),
    path("buzz/<uuid:pk>", BuzzViews.PartnerBuzzPostView.as_view(), name="partner-buzz-post"),
    path("buzz/<uuid:pk>/<slug:action>", BuzzViews.PartnerBuzzActionView.as_view(), name="partner-buzz-action"),
    # Hotel mode (hotels, resorts, homestays, lodges, serviced apartments)
    path("hotel/room-types", hv.RoomsView.as_view(), name="partner-hotel-rooms"),
    path("hotel/room-types/<uuid:pk>", hv.RoomView.as_view(), name="partner-hotel-room"),
    path("hotel/room-types/<uuid:pk>/rates", hv.RatesView.as_view(), name="partner-hotel-rates"),
    path("hotel/rates/<uuid:pk>", hv.RatesView.as_view(), name="partner-hotel-rate"),
    path("hotel/calendar", hv.CalendarView.as_view(), name="partner-hotel-calendar"),
    path("hotel/reservations", hv.ReservationsView.as_view(), name="partner-hotel-reservations"),
    path("hotel/reservations/<uuid:pk>", hv.ReservationView.as_view(), name="partner-hotel-reservation"),
    path("hotel/reservations/<uuid:pk>/<slug:action>", hv.ReservationActionView.as_view(), name="partner-hotel-reservation-action"),
    path("hotel/housekeeping", hv.HousekeepingView.as_view(), name="partner-hotel-housekeeping"),
    path("hotel/housekeeping/<uuid:pk>", hv.HousekeepingRoomView.as_view(), name="partner-hotel-housekeeping-room"),
    path("hotel/offers", hv.OffersView.as_view(), name="partner-hotel-offers"),
    path("hotel/offers/<uuid:pk>/<slug:action>", hv.OfferActionView.as_view(), name="partner-hotel-offer-action"),
    path("hotel/insights", hv.InsightsView.as_view(), name="partner-hotel-insights"),
    # Parcel mode (parcel partners, couriers, delivery agencies, delivery riders)
    path("parcel/deliveries", pv.DeliveriesView.as_view(), name="partner-parcel-deliveries"),
    path("parcel/deliveries/<uuid:pk>", pv.DeliveryView.as_view(), name="partner-parcel-delivery"),
    path("parcel/deliveries/<uuid:pk>/<slug:action>", pv.DeliveryActionView.as_view(), name="partner-parcel-delivery-action"),
    path("parcel/preferences", pv.PrefsView.as_view(), name="partner-parcel-prefs"),
    path("parcel/performance", pv.PerformanceView.as_view(), name="partner-parcel-performance"),
    # Pharmacy mode
    path("pharmacy/prescriptions", phv.PrescriptionsView.as_view(), name="partner-pharmacy-rx"),
    path("pharmacy/prescriptions/<uuid:pk>/review", phv.ReviewView.as_view(), name="partner-pharmacy-rx-review"),
    path("pharmacy/medicines", phv.MedicinesView.as_view(), name="partner-pharmacy-medicines"),
    path("pharmacy/medicines/<uuid:pk>", phv.MedicineView.as_view(), name="partner-pharmacy-medicine"),
    path("pharmacy/medicines/<uuid:pk>/stock", phv.StockView.as_view(), name="partner-pharmacy-stock"),
    path("pharmacy/stock-history", phv.StockHistoryView.as_view(), name="partner-pharmacy-stock-history"),
    path("pharmacy/compliance", phv.ComplianceView.as_view(), name="partner-pharmacy-compliance"),
    path("pharmacy/insights", phv.InsightsView.as_view(), name="partner-pharmacy-insights"),
    # Shop mode (retail shops, supermarkets, general and grocery stores)
    path("shop/products", shv.ProductsView.as_view(), name="partner-shop-products"),
    path("shop/products/<uuid:pk>", shv.ProductView.as_view(), name="partner-shop-product"),
    path("shop/products/<uuid:pk>/stock", shv.StockView.as_view(), name="partner-shop-stock"),
    path("shop/products/<uuid:pk>/variants", shv.VariantsView.as_view(), name="partner-shop-variants"),
    path("shop/products/<uuid:pk>/variants/<uuid:vid>", shv.VariantView.as_view(), name="partner-shop-variant"),
    path("shop/products/<uuid:pk>/photos", shv.PhotosView.as_view(), name="partner-shop-photos"),
    path("shop/products/<uuid:pk>/photos/<uuid:image_id>", shv.PhotosView.as_view(), name="partner-shop-photo"),
    path("shop/products/<uuid:pk>/deals", shv.DealsView.as_view(), name="partner-shop-deals"),
    path("shop/stock-history", shv.StockHistoryView.as_view(), name="partner-shop-stock-history"),
    path("shop/hours", shv.HoursView.as_view(), name="partner-shop-hours"),
    path("shop/insights", shv.InsightsView.as_view(), name="partner-shop-insights"),
    path("cinema/schedule", cv.ScheduleView.as_view(), name="partner-cinema-schedule"),
    path("cinema/shows", cv.ShowsView.as_view(), name="partner-cinema-shows"),
    path("cinema/shows/<uuid:pk>", cv.ShowView.as_view(), name="partner-cinema-show"),
    path("cinema/shows/<uuid:pk>/cancel", cv.ShowCancelView.as_view(), name="partner-cinema-show-cancel"),
    path("cinema/bookings", cv.BookingsView.as_view(), name="partner-cinema-bookings"),
    path("cinema/bookings/<uuid:pk>", cv.BookingView.as_view(), name="partner-cinema-booking"),
    path("cinema/bookings/<uuid:pk>/cancel", cv.BookingCancelView.as_view(), name="partner-cinema-booking-cancel"),
    path("cinema/check-in", cv.CheckInView.as_view(), name="partner-cinema-check-in"),
    path("cinema/screens", cv.ScreensView.as_view(), name="partner-cinema-screens"),
    path("cinema/screens/<uuid:pk>", cv.ScreenView.as_view(), name="partner-cinema-screen"),
    path("cinema/titles", cv.TitlesView.as_view(), name="partner-cinema-titles"),
    path("cinema/food", cv.FoodView.as_view(), name="partner-cinema-food"),
    path("cinema/food/<uuid:pk>", cv.FoodItemView.as_view(), name="partner-cinema-food-item"),
    path("cinema/offers", cv.OffersView.as_view(), name="partner-cinema-offers"),
    path("cinema/offers/<uuid:pk>", cv.OfferView.as_view(), name="partner-cinema-offer"),
    path("cinema/insights", cv.InsightsView.as_view(), name="partner-cinema-insights"),
    path("travel/listings", tv.ListingsView.as_view(), name="partner-travel-listings"),
    path("travel/listings/<uuid:pk>", tv.ListingView.as_view(), name="partner-travel-listing"),
    path("travel/closures", tv.ClosuresView.as_view(), name="partner-travel-closures"),
    path("travel/closures/<uuid:pk>", tv.ClosureView.as_view(), name="partner-travel-closure"),
    path("travel/trips", tv.TripsView.as_view(), name="partner-travel-trips"),
    path("travel/bookings", tv.BookingsView.as_view(), name="partner-travel-bookings"),
    path("travel/bookings/<uuid:pk>", tv.BookingView.as_view(), name="partner-travel-booking"),
    path("travel/bookings/<uuid:pk>/cancel", tv.BookingCancelView.as_view(), name="partner-travel-booking-cancel"),
    path("travel/check-in", tv.CheckInView.as_view(), name="partner-travel-check-in"),
    path("travel/photos", tv.PhotosView.as_view(), name="partner-travel-photos"),
    path("travel/photos/<uuid:pk>", tv.PhotoView.as_view(), name="partner-travel-photo"),
    path("travel/offers", tv.OffersView.as_view(), name="partner-travel-offers"),
    path("travel/offers/<uuid:pk>", tv.OfferView.as_view(), name="partner-travel-offer"),
    path("travel/policy", tv.PolicyView.as_view(), name="partner-travel-policy"),
    path("travel/reviews", tv.ReviewsView.as_view(), name="partner-travel-reviews"),
    path("travel/insights", tv.InsightsView.as_view(), name="partner-travel-insights"),
    # Account: profile edits (Click inspects them in the Business OS), payments, wallet, settings, status & activity
    path("profile", views.ProfileAccountView.as_view(), name="partner-profile"),
    path("profile/media", views.ProfileMediaView.as_view(), name="partner-profile-media"),
    path("changes/<uuid:pk>", views.ChangeWithdrawView.as_view(), name="partner-change"),
    path("payments", views.PaymentsView.as_view(), name="partner-payments"),
    path("payments/payout-account", views.PayoutAccountView.as_view(), name="partner-payout-account"),
    path("wallet", views.WalletView.as_view(), name="partner-wallet"),
    path("settings", views.SettingsView.as_view(), name="partner-settings"),
    path("activity", views.ActivityView.as_view(), name="partner-activity"),
    path("team", views.TeamView.as_view(), name="partner-team"),
    path("reviews", views.ReviewsView.as_view(), name="partner-reviews"),
    path("support/requests", views.SupportRequestsView.as_view(), name="partner-support-requests"),
    path("support/requests/<uuid:pk>", views.SupportRequestView.as_view(), name="partner-support-request"),
    path("team/<uuid:pk>", views.TeamMemberView.as_view(), name="partner-team-member"),
    # Verification documents (every partner type)
    path("documents", views.DocumentsView.as_view(), name="partner-documents"),
    # Legal: terms acceptance, the owner's copy of their data, account closure request
    path("legal", views.LegalView.as_view(), name="partner-legal"),
    path("account/my-data", views.MyDataView.as_view(), name="partner-my-data"),
    path("account/close", views.CloseAccountView.as_view(), name="partner-account-close"),
    path("dev-login", views.DevPartnerLoginView.as_view(), name="partner-dev-login"),  # 404 unless DEBUG
]


# --- Who in the business may use each route (apps.partners.team) ------------------------------------------------
# (read, write) minimum roles. A route not listed here is for the owner only: payments, payout account, wallet,
# documents, profile and its media, inspected changes, onboarding and the driver's own account.
_S, _M, _O = STAFF, MANAGER, OWNER
ACCESS: dict[str, tuple[str, str]] = {
    # every member: who am I, Home, the work queue and its actions, notifications
    "partner-me": (_S, _O), "partner-home": (_S, _S), "partner-work": (_S, _S), "partner-work-action": (_S, _S),
    "partner-notifications": (_S, _S), "partner-assistant": (_S, _S), "partner-assistant-feedback": (_S, _S), "partner-notifications-read-all": (_S, _S), "partner-notification-read": (_S, _S),
    "partner-availability": (_S, _M), "partner-earnings": (_M, _M), "partner-activity": (_M, _M),
    "partner-settings": (_M, _O), "partner-team": (_M, _M), "partner-reviews": (_M, _M),
    "partner-legal": (_S, _O), "partner-support-requests": (_M, _M), "partner-support-request": (_M, _M), "partner-team-member": (_M, _M),
    # restaurant
    **{n: (_S, _M) for n in ("partner-restaurant-menu", "partner-restaurant-categories", "partner-restaurant-categories-order",
                            "partner-restaurant-category", "partner-restaurant-items", "partner-restaurant-items-order",
                            "partner-restaurant-item", "partner-restaurant-operations")},
    "partner-restaurant-orders": (_S, _S), "partner-restaurant-kitchen": (_S, _S),
    "partner-restaurant-offers": (_M, _M), "partner-restaurant-offer-action": (_M, _M), "partner-restaurant-insights": (_M, _M),
    # Click. Buzz
    **{n: (_M, _M) for n in ("partner-buzz", "partner-buzz-media", "partner-buzz-media-item", "partner-buzz-community",
                            "partner-buzz-post", "partner-buzz-action")},
    # hotel
    "partner-hotel-rooms": (_S, _M), "partner-hotel-room": (_S, _M), "partner-hotel-rates": (_S, _M), "partner-hotel-rate": (_S, _M),
    "partner-hotel-calendar": (_S, _M), "partner-hotel-reservations": (_S, _S), "partner-hotel-reservation": (_S, _S),
    "partner-hotel-reservation-action": (_S, _S), "partner-hotel-housekeeping": (_S, _S), "partner-hotel-housekeeping-room": (_S, _S),
    "partner-hotel-offers": (_M, _M), "partner-hotel-offer-action": (_M, _M), "partner-hotel-insights": (_M, _M),
    # parcel
    "partner-parcel-deliveries": (_S, _S), "partner-parcel-delivery": (_S, _S), "partner-parcel-delivery-action": (_S, _S),
    "partner-parcel-prefs": (_M, _M), "partner-parcel-performance": (_M, _M),
    # pharmacy: prescription decisions stay with the owner / manager (the registered pharmacist's account)
    "partner-pharmacy-rx": (_S, _M), "partner-pharmacy-rx-review": (_M, _M), "partner-pharmacy-medicines": (_S, _M),
    "partner-pharmacy-medicine": (_S, _M), "partner-pharmacy-stock": (_S, _S), "partner-pharmacy-stock-history": (_S, _S),
    "partner-pharmacy-compliance": (_M, _M), "partner-pharmacy-insights": (_M, _M),
    # shop
    "partner-shop-products": (_S, _M), "partner-shop-product": (_S, _M), "partner-shop-stock": (_S, _S),
    "partner-shop-variants": (_S, _M), "partner-shop-variant": (_S, _M), "partner-shop-photos": (_S, _M), "partner-shop-photo": (_S, _M),
    "partner-shop-deals": (_M, _M), "partner-shop-stock-history": (_S, _S), "partner-shop-hours": (_S, _M), "partner-shop-insights": (_M, _M),
    # cinema
    "partner-cinema-schedule": (_S, _M), "partner-cinema-shows": (_S, _M), "partner-cinema-show": (_S, _M),
    "partner-cinema-show-cancel": (_M, _M), "partner-cinema-bookings": (_S, _S), "partner-cinema-booking": (_S, _S),
    "partner-cinema-booking-cancel": (_M, _M), "partner-cinema-check-in": (_S, _S), "partner-cinema-screens": (_S, _M),
    "partner-cinema-screen": (_S, _M), "partner-cinema-titles": (_S, _M), "partner-cinema-food": (_S, _M),
    "partner-cinema-food-item": (_S, _M), "partner-cinema-offers": (_M, _M), "partner-cinema-offer": (_M, _M),
    "partner-cinema-insights": (_M, _M),
    # trips & experiences
    "partner-travel-listings": (_S, _M), "partner-travel-listing": (_S, _M), "partner-travel-closures": (_S, _M),
    "partner-travel-closure": (_S, _M), "partner-travel-trips": (_S, _S), "partner-travel-bookings": (_S, _S),
    "partner-travel-booking": (_S, _S), "partner-travel-booking-cancel": (_M, _M), "partner-travel-check-in": (_S, _S),
    "partner-travel-photos": (_M, _M), "partner-travel-photo": (_M, _M), "partner-travel-offers": (_M, _M),
    "partner-travel-offer": (_M, _M), "partner-travel-policy": (_S, _M), "partner-travel-reviews": (_S, _M),
    "partner-travel-insights": (_M, _M),
}
_names = {p.name for p in urlpatterns}
assert not set(ACCESS) - _names, set(ACCESS) - _names  # a typo here would silently leave a route owner-only
urlpatterns = [path(str(p.pattern), member_route(p.callback, read=ACCESS[p.name][0], write=ACCESS[p.name][1]), name=p.name)
               if p.name in ACCESS else p for p in urlpatterns]
