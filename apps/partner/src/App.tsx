import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { ErrorState } from '@click/ui';
import type { OnboardingStep } from '@click/api';
import { AppShell } from './components/AppShell';
import { PageLoader } from './components/OnboardingLayout';
import { canOpen } from './lib/access';
import { apiMessage } from './lib/format';
import { LoginPage } from './pages/LoginPage';
import { BootScreen } from './pages/BootScreen';
import { VerifyPage } from './pages/VerifyPage';
import { usePartnerSession } from './session/PartnerSession';
import { canVisit, STEP_ROUTE } from './session/steps';

// Onboarding and Home are loaded only when needed, keeping startup light.
const CategoryPage = lazy(() => import('./pages/onboarding/CategoryPage').then((m) => ({ default: m.CategoryPage })));
const ProfilePage = lazy(() => import('./pages/onboarding/ProfilePage').then((m) => ({ default: m.ProfilePage })));
const LocationPage = lazy(() => import('./pages/onboarding/LocationPage').then((m) => ({ default: m.LocationPage })));
const ReviewPage = lazy(() => import('./pages/onboarding/ReviewPage').then((m) => ({ default: m.ReviewPage })));
const CardPage = lazy(() => import('./pages/CardPage').then((m) => ({ default: m.CardPage })));
const BusRoutesPage = lazy(() => import('./pages/travel/BusRoutesPage').then((m) => ({ default: m.BusRoutesPage })));
const EventsEnquiryPage = lazy(() => import('./pages/events/EnquiryPage').then((m) => ({ default: m.EventsEnquiryPage })));
const EventsPackagesPage = lazy(() => import('./pages/events/EventsPages').then((m) => ({ default: m.EventsPackagesPage })));
const EventsProfilePage = lazy(() => import('./pages/events/EventsPages').then((m) => ({ default: m.EventsProfilePage })));
const EventsDatesPage = lazy(() => import('./pages/events/EventsPages').then((m) => ({ default: m.EventsDatesPage })));
const EventsPortfolioPage = lazy(() => import('./pages/events/EventsPages').then((m) => ({ default: m.EventsPortfolioPage })));
const HomePage = lazy(() => import('./pages/HomePage').then((m) => ({ default: m.HomePage })));
const WorkPage = lazy(() => import('./pages/WorkPage').then((m) => ({ default: m.WorkPage })));
const EarningsPage = lazy(() => import('./pages/EarningsPage').then((m) => ({ default: m.EarningsPage })));
const KitchenPage = lazy(() => import('./pages/restaurant/KitchenPage').then((m) => ({ default: m.KitchenPage })));
const OrdersPage = lazy(() => import('./pages/restaurant/OrdersPage').then((m) => ({ default: m.OrdersPage })));
const MenuPage = lazy(() => import('./pages/restaurant/MenuPage').then((m) => ({ default: m.MenuPage })));
const OffersPage = lazy(() => import('./pages/restaurant/OffersPage').then((m) => ({ default: m.OffersPage })));
const InsightsPage = lazy(() => import('./pages/restaurant/InsightsPage').then((m) => ({ default: m.InsightsPage })));
const RidesPage = lazy(() => import('./pages/driver/RidesPage').then((m) => ({ default: m.RidesPage })));
const DriverEarningsPage = lazy(() => import('./pages/driver/DriverEarningsPage').then((m) => ({ default: m.DriverEarningsPage })));
const DriverProfilePage = lazy(() => import('./pages/driver/DriverProfilePage').then((m) => ({ default: m.DriverProfilePage })));
const DriverSafetyPage = lazy(() => import('./pages/driver/DriverSafetyPage').then((m) => ({ default: m.DriverSafetyPage })));
const DocumentsPage = lazy(() => import('./pages/DocumentsPage').then((m) => ({ default: m.DocumentsPage })));
const BuzzPage = lazy(() => import('./pages/BuzzPage').then((m) => ({ default: m.BuzzPage })));
const ReservationsPage = lazy(() => import('./pages/hotel/ReservationsPage').then((m) => ({ default: m.ReservationsPage })));
const CalendarPage = lazy(() => import('./pages/hotel/CalendarPage').then((m) => ({ default: m.CalendarPage })));
const RoomsPage = lazy(() => import('./pages/hotel/RoomsPage').then((m) => ({ default: m.RoomsPage })));
const HousekeepingPage = lazy(() => import('./pages/hotel/HotelOpsPages').then((m) => ({ default: m.HousekeepingPage })));
const HotelOffersPage = lazy(() => import('./pages/hotel/HotelOpsPages').then((m) => ({ default: m.HotelOffersPage })));
const HotelInsightsPage = lazy(() => import('./pages/hotel/HotelOpsPages').then((m) => ({ default: m.HotelInsightsPage })));
const DeliveriesPage = lazy(() => import('./pages/parcel/DeliveriesPage').then((m) => ({ default: m.DeliveriesPage })));
const ParcelPrefsPage = lazy(() => import('./pages/parcel/ParcelPages').then((m) => ({ default: m.ParcelPrefsPage })));
const ParcelPerformancePage = lazy(() => import('./pages/parcel/ParcelPages').then((m) => ({ default: m.ParcelPerformancePage })));
const PrescriptionsPage = lazy(() => import('./pages/pharmacy/PrescriptionsPage').then((m) => ({ default: m.PrescriptionsPage })));
const MedicinesPage = lazy(() => import('./pages/pharmacy/PharmacyPages').then((m) => ({ default: m.MedicinesPage })));
const PharmacyCompliancePage = lazy(() => import('./pages/pharmacy/PharmacyPages').then((m) => ({ default: m.PharmacyCompliancePage })));
const PharmacyInsightsPage = lazy(() => import('./pages/pharmacy/PharmacyPages').then((m) => ({ default: m.PharmacyInsightsPage })));
const ServiceJobsPage = lazy(() => import('./pages/services/JobsPage').then((m) => ({ default: m.ServiceJobsPage })));
const ServicesCatalogPage = lazy(() => import('./pages/services/ServicesPages').then((m) => ({ default: m.ServicesCatalogPage })));
const ServicesSchedulePage = lazy(() => import('./pages/services/ServicesPages').then((m) => ({ default: m.ServicesSchedulePage })));
const ServicesPortfolioPage = lazy(() => import('./pages/services/ServicesPages').then((m) => ({ default: m.ServicesPortfolioPage })));
const ProductsPage = lazy(() => import('./pages/shop/ProductsPage').then((m) => ({ default: m.ProductsPage })));
const ShopHoursPage = lazy(() => import('./pages/shop/ShopPages').then((m) => ({ default: m.ShopHoursPage })));
const ShopStockHistoryPage = lazy(() => import('./pages/shop/ShopPages').then((m) => ({ default: m.ShopStockHistoryPage })));
const ShopInsightsPage = lazy(() => import('./pages/shop/ShopPages').then((m) => ({ default: m.ShopInsightsPage })));
const SchedulePage = lazy(() => import('./pages/cinema/SchedulePage').then((m) => ({ default: m.SchedulePage })));
const CinemaBookingsPage = lazy(() => import('./pages/cinema/BookingsPage').then((m) => ({ default: m.CinemaBookingsPage })));
const EntryPage = lazy(() => import('./pages/cinema/BookingsPage').then((m) => ({ default: m.EntryPage })));
const ScreensPage = lazy(() => import('./pages/cinema/CinemaPages').then((m) => ({ default: m.ScreensPage })));
const CinemaTitlesPage = lazy(() => import('./pages/cinema/CinemaPages').then((m) => ({ default: m.CinemaTitlesPage })));
const CinemaFoodPage = lazy(() => import('./pages/cinema/CinemaPages').then((m) => ({ default: m.CinemaFoodPage })));
const CinemaOffersPage = lazy(() => import('./pages/cinema/CinemaPages').then((m) => ({ default: m.CinemaOffersPage })));
const CinemaInsightsPage = lazy(() => import('./pages/cinema/CinemaPages').then((m) => ({ default: m.CinemaInsightsPage })));
const TripsPage = lazy(() => import('./pages/travel/TripsPage').then((m) => ({ default: m.TripsPage })));
const TripBookingsPage = lazy(() => import('./pages/travel/TripsPage').then((m) => ({ default: m.TripBookingsPage })));
const TripCheckInPage = lazy(() => import('./pages/travel/TripsPage').then((m) => ({ default: m.TripCheckInPage })));
const PackagesPage = lazy(() => import('./pages/travel/PackagesPage').then((m) => ({ default: m.PackagesPage })));
const TripPhotosPage = lazy(() => import('./pages/travel/TravelPages').then((m) => ({ default: m.TripPhotosPage })));
const TripOffersPage = lazy(() => import('./pages/travel/TravelPages').then((m) => ({ default: m.TripOffersPage })));
const TripReviewsPage = lazy(() => import('./pages/travel/TravelPages').then((m) => ({ default: m.TripReviewsPage })));
const TripInsightsPage = lazy(() => import('./pages/travel/TravelPages').then((m) => ({ default: m.TripInsightsPage })));
const ServicesPerformancePage = lazy(() => import('./pages/services/ServicesPages').then((m) => ({ default: m.ServicesPerformancePage })));
const AppMenuPage = lazy(() => import('./pages/MenuPage').then((m) => ({ default: m.MenuPage })));
const AccountProfilePage = lazy(() => import('./pages/ProfilePage').then((m) => ({ default: m.ProfilePage })));
const ProfileEditPage = lazy(() => import('./pages/ProfilePage').then((m) => ({ default: m.ProfileEditPage })));
const PaymentsPage = lazy(() => import('./pages/PaymentsPage').then((m) => ({ default: m.PaymentsPage })));
const WalletPage = lazy(() => import('./pages/WalletPage').then((m) => ({ default: m.WalletPage })));
const SettingsPage = lazy(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
const ReviewsPage = lazy(() => import('./pages/ReviewsPage').then((m) => ({ default: m.ReviewsPage })));
const SupportRequestPage = lazy(() => import('./pages/SupportRequestPage').then((m) => ({ default: m.SupportRequestPage })));
const TeamPage = lazy(() => import('./pages/TeamPage').then((m) => ({ default: m.TeamPage })));
const HelpPage = lazy(() => import('./pages/HelpPage').then((m) => ({ default: m.HelpPage })));
const BuddyPage = lazy(() => import('./pages/BuddyPage').then((m) => ({ default: m.BuddyPage })));
const NotificationsPage = lazy(() => import('./pages/NotificationsPage').then((m) => ({ default: m.NotificationsPage })));

/** UX routing only; the API enforces authentication and ownership on every request. */
function SignedIn({ children }: { children: (step: OnboardingStep) => ReactNode }) {
  const { status, partner } = usePartnerSession();
  if (status !== 'signed_in') return <Navigate to="/login" replace />;
  if (partner.error && !partner.state) {
    return <main id="main" className="center-page"><ErrorState error={new Error(apiMessage(partner.error))} onRetry={partner.refetch} /></main>;
  }
  if (!partner.state) return <PageLoader label="Loading your Partner profile" />;
  return <>{children(partner.state.onboardingStep)}</>;
}

function Step({ step, element }: { step: OnboardingStep; element: ReactNode }) {
  return (
    <SignedIn>
      {(current) => {
        // Finishing the review step is the moment the Partner ID is created: show the card first.
        if (current === 'complete') {
          return step === 'review' ? <Navigate to="/card" replace state={{ justCreated: true }} /> : <Navigate to="/home" replace />;
        }
        if (!canVisit(step, current)) return <Navigate to={STEP_ROUTE[current]} replace />;
        return element;
      }}
    </SignedIn>
  );
}

function Onboarded({ element }: { element: ReactNode }) {
  return <SignedIn>{(current) => (current === 'complete' ? <RoleGate>{element}</RoleGate> : <Navigate to={STEP_ROUTE[current]} replace />)}</SignedIn>;
}

/** A page the person's team role can't open isn't mounted at all (no requests); AppShell explains why. */
function RoleGate({ children }: { children: ReactNode }) {
  const { partner } = usePartnerSession();
  const { pathname } = useLocation();
  return canOpen(partner.state, pathname) ? <>{children}</> : <AppShell>{null}</AppShell>;
}

/** Restaurant tools only for restaurant partners (the API refuses everyone else too; this just avoids dead screens). */
function RestaurantOnly({ element }: { element: ReactNode }) {
  return <Onboarded element={<RestaurantGate>{element}</RestaurantGate>} />;
}

function RestaurantGate({ children }: { children: ReactNode }) {
  const { partner } = usePartnerSession();
  return partner.state?.partner?.mode === 'restaurant' ? <>{children}</> : <Navigate to="/home" replace />;
}

/** Hotel tools only for hotel and stay partners (the API refuses everyone else too). */
function HotelOnly({ element }: { element: ReactNode }) {
  return <Onboarded element={<ModeGate mode="hotel">{element}</ModeGate>} />;
}

function ModeGate({ mode, children }: { mode: string; children: ReactNode }) {
  const { partner } = usePartnerSession();
  return partner.state?.partner?.mode === mode ? <>{children}</> : <Navigate to="/home" replace />;
}

/** Driver tools only for ride partners (the API refuses everyone else too). */
function DriverOnly({ element }: { element: ReactNode }) {
  return <Onboarded element={<DriverGate>{element}</DriverGate>} />;
}

function DriverGate({ children }: { children: ReactNode }) {
  const { partner } = usePartnerSession();
  return partner.state?.partner?.mode === 'driver' ? <>{children}</> : <Navigate to="/home" replace />;
}

function SignedOutOnly({ element }: { element: ReactNode }) {
  const { status } = usePartnerSession();
  return status === 'signed_in' ? <Navigate to="/" replace /> : <>{element}</>;
}

function Resolve() {
  const { status } = usePartnerSession();
  if (status !== 'signed_in') return <Navigate to="/login" replace />;
  return <SignedIn>{(current) => <Navigate to={STEP_ROUTE[current]} replace />}</SignedIn>;
}

export function App() {
  const { status, partner } = usePartnerSession();

  // While the session is restored, fetch the code of the screen the partner most likely lands on, so the network
  // request and the download overlap instead of running one after the other.
  useEffect(() => {
    void (status === 'signed_out' ? import('./pages/LoginPage') : import('./pages/HomePage'));
  }, [status]);

  // Show the start screen only until we know where the partner belongs (session + partner record) — no minimum time.
  const ready = status !== 'booting' && !(status === 'signed_in' && partner.isLoading);
  // The start screen fades out over the first page instead of cutting to it.
  const [bootGone, setBootGone] = useState(false);
  useEffect(() => {
    if (!ready) return undefined;
    const id = window.setTimeout(() => setBootGone(true), 320);
    return () => window.clearTimeout(id);
  }, [ready]);

  return (
    <>
      <a href="#main" className="skip-link">Skip to content</a>
      {ready ? (
        <Suspense fallback={<PageLoader />}>
          <Routes>
            <Route index element={<Resolve />} />
            <Route path="login" element={<SignedOutOnly element={<LoginPage />} />} />
            <Route path="verify" element={<SignedOutOnly element={<VerifyPage />} />} />
            <Route path="onboarding/category" element={<Step step="category" element={<CategoryPage />} />} />
            <Route path="onboarding/profile" element={<Step step="profile" element={<ProfilePage />} />} />
            <Route path="onboarding/location" element={<Step step="location" element={<LocationPage />} />} />
            <Route path="onboarding/review" element={<Step step="review" element={<ReviewPage />} />} />
            <Route path="card" element={<Onboarded element={<CardPage />} />} />
            <Route path="home" element={<Onboarded element={<HomePage />} />} />
            <Route path="work" element={<Onboarded element={<WorkPage />} />} />
            <Route path="earnings" element={<Onboarded element={<EarningsPage />} />} />
            <Route path="restaurant/kitchen" element={<RestaurantOnly element={<KitchenPage />} />} />
            <Route path="restaurant/orders" element={<RestaurantOnly element={<OrdersPage />} />} />
            <Route path="restaurant/menu" element={<RestaurantOnly element={<MenuPage />} />} />
            <Route path="restaurant/offers" element={<RestaurantOnly element={<OffersPage />} />} />
            <Route path="restaurant/insights" element={<RestaurantOnly element={<InsightsPage />} />} />
            <Route path="more" element={<Navigate to="/menu" replace />} />
            <Route path="driver/rides" element={<DriverOnly element={<RidesPage />} />} />
            <Route path="driver/earnings" element={<DriverOnly element={<DriverEarningsPage />} />} />
            <Route path="driver/profile" element={<DriverOnly element={<DriverProfilePage />} />} />
            <Route path="driver/menu" element={<Navigate to="/menu" replace />} />
            <Route path="driver/safety" element={<DriverOnly element={<DriverSafetyPage />} />} />
            <Route path="buzz" element={<Onboarded element={<BuzzPage />} />} />
            <Route path="documents" element={<Onboarded element={<DocumentsPage />} />} />
            <Route path="hotel/reservations" element={<HotelOnly element={<ReservationsPage />} />} />
            <Route path="hotel/calendar" element={<HotelOnly element={<CalendarPage />} />} />
            <Route path="hotel/rooms" element={<HotelOnly element={<RoomsPage />} />} />
            <Route path="hotel/housekeeping" element={<HotelOnly element={<HousekeepingPage />} />} />
            <Route path="hotel/offers" element={<HotelOnly element={<HotelOffersPage />} />} />
            <Route path="hotel/insights" element={<HotelOnly element={<HotelInsightsPage />} />} />
            <Route path="parcel/deliveries" element={<Onboarded element={<ModeGate mode="parcel"><DeliveriesPage /></ModeGate>} />} />
            <Route path="parcel/preferences" element={<Onboarded element={<ModeGate mode="parcel"><ParcelPrefsPage /></ModeGate>} />} />
            <Route path="parcel/earnings" element={<Onboarded element={<ModeGate mode="parcel"><ParcelPerformancePage /></ModeGate>} />} />
            <Route path="pharmacy/prescriptions" element={<Onboarded element={<ModeGate mode="pharmacy"><PrescriptionsPage /></ModeGate>} />} />
            <Route path="pharmacy/medicines" element={<Onboarded element={<ModeGate mode="pharmacy"><MedicinesPage /></ModeGate>} />} />
            <Route path="pharmacy/compliance" element={<Onboarded element={<ModeGate mode="pharmacy"><PharmacyCompliancePage /></ModeGate>} />} />
            <Route path="pharmacy/insights" element={<Onboarded element={<ModeGate mode="pharmacy"><PharmacyInsightsPage /></ModeGate>} />} />
            <Route path="services/jobs" element={<Onboarded element={<ModeGate mode="services"><ServiceJobsPage /></ModeGate>} />} />
            <Route path="services/catalog" element={<Onboarded element={<ModeGate mode="services"><ServicesCatalogPage /></ModeGate>} />} />
            <Route path="services/schedule" element={<Onboarded element={<ModeGate mode="services"><ServicesSchedulePage /></ModeGate>} />} />
            <Route path="services/portfolio" element={<Onboarded element={<ModeGate mode="services"><ServicesPortfolioPage /></ModeGate>} />} />
            <Route path="services/earnings" element={<Onboarded element={<ModeGate mode="services"><ServicesPerformancePage /></ModeGate>} />} />
            <Route path="shop/products" element={<Onboarded element={<ModeGate mode="store"><ProductsPage /></ModeGate>} />} />
            <Route path="shop/hours" element={<Onboarded element={<ModeGate mode="store"><ShopHoursPage /></ModeGate>} />} />
            <Route path="shop/stock-history" element={<Onboarded element={<ModeGate mode="store"><ShopStockHistoryPage /></ModeGate>} />} />
            <Route path="shop/insights" element={<Onboarded element={<ModeGate mode="store"><ShopInsightsPage /></ModeGate>} />} />
            <Route path="cinema/schedule" element={<Onboarded element={<ModeGate mode="cinema"><SchedulePage /></ModeGate>} />} />
            <Route path="cinema/bookings" element={<Onboarded element={<ModeGate mode="cinema"><CinemaBookingsPage /></ModeGate>} />} />
            <Route path="cinema/entry" element={<Onboarded element={<ModeGate mode="cinema"><EntryPage /></ModeGate>} />} />
            <Route path="cinema/screens" element={<Onboarded element={<ModeGate mode="cinema"><ScreensPage /></ModeGate>} />} />
            <Route path="cinema/titles" element={<Onboarded element={<ModeGate mode="cinema"><CinemaTitlesPage /></ModeGate>} />} />
            <Route path="cinema/food" element={<Onboarded element={<ModeGate mode="cinema"><CinemaFoodPage /></ModeGate>} />} />
            <Route path="cinema/offers" element={<Onboarded element={<ModeGate mode="cinema"><CinemaOffersPage /></ModeGate>} />} />
            <Route path="cinema/insights" element={<Onboarded element={<ModeGate mode="cinema"><CinemaInsightsPage /></ModeGate>} />} />
            <Route path="bus/routes" element={<Onboarded element={<ModeGate mode="travel"><BusRoutesPage /></ModeGate>} />} />
            <Route path="events/enquiries/:id" element={<Onboarded element={<ModeGate mode="events"><EventsEnquiryPage /></ModeGate>} />} />
            <Route path="events/packages" element={<Onboarded element={<ModeGate mode="events"><EventsPackagesPage /></ModeGate>} />} />
            <Route path="events/profile" element={<Onboarded element={<ModeGate mode="events"><EventsProfilePage /></ModeGate>} />} />
            <Route path="events/dates" element={<Onboarded element={<ModeGate mode="events"><EventsDatesPage /></ModeGate>} />} />
            <Route path="events/portfolio" element={<Onboarded element={<ModeGate mode="events"><EventsPortfolioPage /></ModeGate>} />} />
            <Route path="trips/day" element={<Onboarded element={<ModeGate mode="experiences"><TripsPage /></ModeGate>} />} />
            <Route path="trips/bookings" element={<Onboarded element={<ModeGate mode="experiences"><TripBookingsPage /></ModeGate>} />} />
            <Route path="trips/check-in" element={<Onboarded element={<ModeGate mode="experiences"><TripCheckInPage /></ModeGate>} />} />
            <Route path="trips/packages" element={<Onboarded element={<ModeGate mode="experiences"><PackagesPage /></ModeGate>} />} />
            <Route path="trips/photos" element={<Onboarded element={<ModeGate mode="experiences"><TripPhotosPage /></ModeGate>} />} />
            <Route path="trips/offers" element={<Onboarded element={<ModeGate mode="experiences"><TripOffersPage /></ModeGate>} />} />
            <Route path="trips/reviews" element={<Onboarded element={<ModeGate mode="experiences"><TripReviewsPage /></ModeGate>} />} />
            <Route path="trips/insights" element={<Onboarded element={<ModeGate mode="experiences"><TripInsightsPage /></ModeGate>} />} />
            <Route path="menu" element={<Onboarded element={<AppMenuPage />} />} />
            <Route path="profile" element={<Onboarded element={<AccountProfilePage />} />} />
            <Route path="profile/edit" element={<Onboarded element={<ProfileEditPage />} />} />
            <Route path="payments" element={<Onboarded element={<PaymentsPage />} />} />
            <Route path="wallet" element={<Onboarded element={<WalletPage />} />} />
            <Route path="settings" element={<Onboarded element={<SettingsPage />} />} />
            <Route path="team" element={<Onboarded element={<TeamPage />} />} />
            <Route path="reviews" element={<Onboarded element={<ReviewsPage />} />} />
            <Route path="help/requests/:id" element={<Onboarded element={<SupportRequestPage />} />} />
            <Route path="help" element={<Onboarded element={<HelpPage />} />} />
            <Route path="buddy" element={<Onboarded element={<BuddyPage />} />} />
            <Route path="notifications" element={<Onboarded element={<NotificationsPage />} />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      ) : null}
      {!bootGone && <BootScreen leaving={ready} />}
    </>
  );
}
