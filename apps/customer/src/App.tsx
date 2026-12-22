import { tr } from './i18n';
import { lazy, Suspense, useState } from 'react';
import { Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from './auth/AuthProvider';
import { LoginPage } from './onboarding/LoginPage';
import { SignupPage } from './onboarding/SignupPage';
import { Splash, splashAlreadyShown } from './onboarding/Splash';
import { VerifyPage } from './onboarding/VerifyPage';
import { RequireAuth } from './auth/RequireAuth';
import { AppShell } from './components/layout/AppShell';
import { EmptyState } from './components/ui';
import { useAppearance } from './appearance';
import { HomePage } from './pages/HomePage';
import { SERVICES } from './config/services';

// Pages load on demand (smaller first download on low-end phones); the shell shows a placeholder meanwhile.
const AddressesPage = lazy(() => import('./pages/AddressesPage').then((m) => ({ default: m.AddressesPage })));
const ActivityPage = lazy(() => import('./pages/ActivityPage').then((m) => ({ default: m.ActivityPage })));
const WalletEntryPage = lazy(() => import('./pages/WalletEntryPage').then((m) => ({ default: m.WalletEntryPage })));
const PaymentDetailPage = lazy(() => import('./pages/PaymentDetailPage').then((m) => ({ default: m.PaymentDetailPage })));
const HelpArticlePage = lazy(() => import('./pages/HelpArticlePage').then((m) => ({ default: m.HelpArticlePage })));
const ReviewsPage = lazy(() => import('./pages/ReviewsPage').then((m) => ({ default: m.ReviewsPage })));
const InvoicePage = lazy(() => import('./pages/InvoicesPage').then((m) => ({ default: m.InvoicePage })));
const InvoicesPage = lazy(() => import('./pages/InvoicesPage').then((m) => ({ default: m.InvoicesPage })));
const GiftCardDetailPage = lazy(() => import('./pages/GiftCardsPage').then((m) => ({ default: m.GiftCardDetailPage })));
const GiftCardsPage = lazy(() => import('./pages/GiftCardsPage').then((m) => ({ default: m.GiftCardsPage })));
const MyGiftCardsPage = lazy(() => import('./pages/GiftCardsPage').then((m) => ({ default: m.MyGiftCardsPage })));
const SafetyPage = lazy(() => import('./pages/SafetyPage').then((m) => ({ default: m.SafetyPage })));
const DiscoverPage = lazy(() => import('./pages/DiscoverPage').then((m) => ({ default: m.DiscoverPage })));
const PharmaPage = lazy(() => import('./pages/PharmaPage').then((m) => ({ default: m.PharmaPage })));
const PharmaProductPage = lazy(() => import('./pages/PharmaPage').then((m) => ({ default: m.PharmaProductPage })));
const PrescriptionsPage = lazy(() => import('./pages/PharmaPage').then((m) => ({ default: m.PrescriptionsPage })));
const JoinPage = lazy(() => import('./pages/ReferralsPage').then((m) => ({ default: m.JoinPage })));
const ReferralsPage = lazy(() => import('./pages/ReferralsPage').then((m) => ({ default: m.ReferralsPage })));
const LegalPage = lazy(() => import('./pages/LegalPage').then((m) => ({ default: m.LegalPage })));
const BookingPage = lazy(() => import('./pages/BookingPage').then((m) => ({ default: m.BookingPage })));
const BookingsPage = lazy(() => import('./pages/BookingsPage').then((m) => ({ default: m.BookingsPage })));
const BuddyGoPage = lazy(() => import('./pages/BuddyGoPage').then((m) => ({ default: m.BuddyGoPage })));
const BuddyPage = lazy(() => import('./pages/BuddyPage').then((m) => ({ default: m.BuddyPage })));
const BuzzPage = lazy(() => import('./pages/BuzzPage').then((m) => ({ default: m.BuzzPage })));
const ShowPage = lazy(() => import('./pages/ShowPage').then((m) => ({ default: m.ShowPage })));
const ShowtimeCheckoutPage = lazy(() => import('./pages/ShowtimeCheckoutPage').then((m) => ({ default: m.ShowtimeCheckoutPage })));
const ShowtimePage = lazy(() => import('./pages/ShowtimePage').then((m) => ({ default: m.ShowtimePage })));
const LiveChannelPage = lazy(() => import('./pages/LivePage').then((m) => ({ default: m.LiveChannelPage })));
const LivePage = lazy(() => import('./pages/LivePage').then((m) => ({ default: m.LivePage })));
const LiveTitlePage = lazy(() => import('./pages/LivePage').then((m) => ({ default: m.LiveTitlePage })));
const LiveWatchPage = lazy(() => import('./pages/LivePage').then((m) => ({ default: m.LiveWatchPage })));
const ShowtimeSearchPage = lazy(() => import('./pages/ShowtimeSearchPage').then((m) => ({ default: m.ShowtimeSearchPage })));
const ShowtimeTitlePage = lazy(() => import('./pages/ShowtimeTitlePage').then((m) => ({ default: m.ShowtimeTitlePage })));
const WalletPage = lazy(() => import('./pages/WalletPage').then((m) => ({ default: m.WalletPage })));
const CartPage = lazy(() => import('./pages/CartPage').then((m) => ({ default: m.CartPage })));
const CheckoutPage = lazy(() => import('./pages/CheckoutPage').then((m) => ({ default: m.CheckoutPage })));
const ExplorePage = lazy(() => import('./pages/ExplorePage').then((m) => ({ default: m.ExplorePage })));
const HelpPage = lazy(() => import('./pages/HelpPage').then((m) => ({ default: m.HelpPage })));
const NewTicketPage = lazy(() => import('./pages/NewTicketPage').then((m) => ({ default: m.NewTicketPage })));
const NotificationsPage = lazy(() => import('./pages/NotificationsPage').then((m) => ({ default: m.NotificationsPage })));
const OffersPage = lazy(() => import('./pages/OffersPage').then((m) => ({ default: m.OffersPage })));
const OrderPage = lazy(() => import('./pages/OrderPage').then((m) => ({ default: m.OrderPage })));
const OrdersPage = lazy(() => import('./pages/OrdersPage').then((m) => ({ default: m.OrdersPage })));
const PaymentsPage = lazy(() => import('./pages/PaymentsPage').then((m) => ({ default: m.PaymentsPage })));
const ProductPage = lazy(() => import('./pages/ProductPage').then((m) => ({ default: m.ProductPage })));
const ProfilePage = lazy(() => import('./pages/ProfilePage').then((m) => ({ default: m.ProfilePage })));
const RewardsPage = lazy(() => import('./pages/RewardsPage').then((m) => ({ default: m.RewardsPage })));
const SearchPage = lazy(() => import('./pages/SearchPage').then((m) => ({ default: m.SearchPage })));
const ServiceComingSoonPage = lazy(() => import('./pages/ServiceComingSoonPage').then((m) => ({ default: m.ServiceComingSoonPage })));
const SettingsPage = lazy(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
const ServicePage = lazy(() => import('./pages/ServicePage').then((m) => ({ default: m.ServicePage })));
const StorePage = lazy(() => import('./pages/StorePage').then((m) => ({ default: m.StorePage })));
const TicketPage = lazy(() => import('./pages/TicketPage').then((m) => ({ default: m.TicketPage })));
const TicketsPage = lazy(() => import('./pages/TicketPage').then((m) => ({ default: m.TicketsPage })));
const WishlistPage = lazy(() => import('./pages/WishlistPage').then((m) => ({ default: m.WishlistPage })));
const CheckoutDonePage = lazy(() => import('./pages/CheckoutDonePage').then((m) => ({ default: m.CheckoutDonePage })));
const ShopBrandsPage = lazy(() => import('./pages/ShopBrandsPage').then((m) => ({ default: m.ShopBrandsPage })));
const ShopComparePage = lazy(() => import('./pages/ShopComparePage').then((m) => ({ default: m.ShopComparePage })));
const ShopResultsPage = lazy(() => import('./pages/ShopResultsPage').then((m) => ({ default: m.ShopResultsPage })));
const ShoppingPage = lazy(() => import('./pages/ShoppingPage').then((m) => ({ default: m.ShoppingPage })));
const GroceriesPage = lazy(() => import('./pages/GroceriesPage').then((m) => ({ default: m.GroceriesPage })));
const ParcelDetailPage = lazy(() => import('./pages/ParcelDetailPage').then((m) => ({ default: m.ParcelDetailPage })));
const ParcelHistoryPage = lazy(() => import('./pages/ParcelHistoryPage').then((m) => ({ default: m.ParcelHistoryPage })));
const ParcelPage = lazy(() => import('./pages/ParcelPage').then((m) => ({ default: m.ParcelPage })));
const ParcelSharedPage = lazy(() => import('./pages/ParcelSharedPage').then((m) => ({ default: m.ParcelSharedPage })));
const EventBookingPage = lazy(() => import('./pages/EventBookingPage').then((m) => ({ default: m.EventBookingPage })));
const EventBookPage = lazy(() => import('./pages/EventBookPage').then((m) => ({ default: m.EventBookPage })));
const EventPlanFlowPage = lazy(() => import('./pages/EventPlanFlowPage').then((m) => ({ default: m.EventPlanFlowPage })));
const EventPlanPage = lazy(() => import('./pages/EventPlanPage').then((m) => ({ default: m.EventPlanPage })));
const EventProviderPage = lazy(() => import('./pages/EventProviderPage').then((m) => ({ default: m.EventProviderPage })));
const EventsMinePage = lazy(() => import('./pages/EventsMinePage').then((m) => ({ default: m.EventsMinePage })));
const EventsPage = lazy(() => import('./pages/EventsPage').then((m) => ({ default: m.EventsPage })));
const EventTeamsPage = lazy(() => import('./pages/EventTeamsPage').then((m) => ({ default: m.EventTeamsPage })));
const HotelBookingPage = lazy(() => import('./pages/HotelBookingPage').then((m) => ({ default: m.HotelBookingPage })));
const HotelBookingsPage = lazy(() => import('./pages/HotelBookingsPage').then((m) => ({ default: m.HotelBookingsPage })));
const HotelBookPage = lazy(() => import('./pages/HotelBookPage').then((m) => ({ default: m.HotelBookPage })));
const HotelComparePage = lazy(() => import('./pages/HotelComparePage').then((m) => ({ default: m.HotelComparePage })));
const HotelPropertyPage = lazy(() => import('./pages/HotelPropertyPage').then((m) => ({ default: m.HotelPropertyPage })));
const HotelSearchPage = lazy(() => import('./pages/HotelSearchPage').then((m) => ({ default: m.HotelSearchPage })));
const HotelsPage = lazy(() => import('./pages/HotelsPage').then((m) => ({ default: m.HotelsPage })));
const TravelPage = lazy(() => import('./pages/TravelPage').then((m) => ({ default: m.TravelPage })));
const TravelSearchPage = lazy(() => import('./pages/TravelSearchPage').then((m) => ({ default: m.TravelSearchPage })));
const TravelJourneyPage = lazy(() => import('./pages/TravelJourneyPage').then((m) => ({ default: m.TravelJourneyPage })));
const TravelBookPage = lazy(() => import('./pages/TravelBookPage').then((m) => ({ default: m.TravelBookPage })));
const TravelBookingPage = lazy(() => import('./pages/TravelBookingPage').then((m) => ({ default: m.TravelBookingPage })));
const TravelBookingsPage = lazy(() => import('./pages/TravelBookingsPage').then((m) => ({ default: m.TravelBookingsPage })));
const TravelComparePage = lazy(() => import('./pages/TravelBookingsPage').then((m) => ({ default: m.TravelComparePage })));
const TravelMePage = lazy(() => import('./pages/TravelMePage').then((m) => ({ default: m.TravelMePage })));
const TravelPlanPage = lazy(() => import('./pages/TravelPlanPage').then((m) => ({ default: m.TravelPlanPage })));
const BookingsHubPage = lazy(() => import('./pages/BookingsHubPage').then((m) => ({ default: m.BookingsHubPage })));
const BookingsSearchPage = lazy(() => import('./pages/BookingsSearchPage').then((m) => ({ default: m.BookingsSearchPage })));
const AttractionPage = lazy(() => import('./pages/AttractionPage').then((m) => ({ default: m.AttractionPage })));
const ExperienceBookPage = lazy(() => import('./pages/ExperienceBookPage').then((m) => ({ default: m.ExperienceBookPage })));
const ExperienceBookingPage = lazy(() => import('./pages/ExperienceBookingPage').then((m) => ({ default: m.ExperienceBookingPage })));
const MyBookingsPage = lazy(() => import('./pages/MyBookingsPage').then((m) => ({ default: m.MyBookingsPage })));
const ProProfilePage = lazy(() => import('./pages/ProProfilePage').then((m) => ({ default: m.ProProfilePage })));
const ServiceBookingPage = lazy(() => import('./pages/ServiceBookingPage').then((m) => ({ default: m.ServiceBookingPage })));
const ServiceBookPage = lazy(() => import('./pages/ServiceBookPage').then((m) => ({ default: m.ServiceBookPage })));
const ServiceCategoryPage = lazy(() => import('./pages/ServiceCategoryPage').then((m) => ({ default: m.ServiceCategoryPage })));
const ServiceHistoryPage = lazy(() => import('./pages/ServiceHistoryPage').then((m) => ({ default: m.ServiceHistoryPage })));
const ServiceRequestPage = lazy(() => import('./pages/ServiceRequestPage').then((m) => ({ default: m.ServiceRequestPage })));
const ServicesPage = lazy(() => import('./pages/ServicesPage').then((m) => ({ default: m.ServicesPage })));
const GroceryBasketPage = lazy(() => import('./pages/GroceryBasketPage').then((m) => ({ default: m.GroceryBasketPage })));
const GroceryBuyAgainPage = lazy(() => import('./pages/GroceryBuyAgainPage').then((m) => ({ default: m.GroceryBuyAgainPage })));
const GroceryCheckoutPage = lazy(() => import('./pages/GroceryCheckoutPage').then((m) => ({ default: m.GroceryCheckoutPage })));
const GroceryListsPage = lazy(() => import('./pages/GroceryListsPage').then((m) => ({ default: m.GroceryListsPage })));
const GroceryProductPage = lazy(() => import('./pages/GroceryProductPage').then((m) => ({ default: m.GroceryProductPage })));
const GrocerySearchPage = lazy(() => import('./pages/GrocerySearchPage').then((m) => ({ default: m.GrocerySearchPage })));
const GroceryStorePage = lazy(() => import('./pages/GroceryStorePage').then((m) => ({ default: m.GroceryStorePage })));

const guard = (el: React.ReactNode) => <RequireAuth>{el}</RequireAuth>;
// The Click card (QR rendering) is only needed after signup / from Account, so it loads on demand.
// Ride pages carry the map library (Leaflet), so they load on first visit rather than with the app.
const RidePage = lazy(() => import('./pages/RidePage').then((m) => ({ default: m.RidePage })));
const RideTripPage = lazy(() => import('./pages/RideTripPage').then((m) => ({ default: m.RideTripPage })));
const rideFallback = <div className="stack"><div className="skeleton" style={{ height: 320, borderRadius: 20 }} /><div className="skeleton" style={{ height: 160, borderRadius: 20 }} /></div>;
const CardPage = lazy(() => import('./onboarding/CardPage').then((m) => ({ default: m.CardPage })));
const lazyCard = (onboardingStep: boolean) => <Suspense fallback={<div className="state"><div className="skeleton" style={{ width: 320, height: 200, borderRadius: 26 }} /></div>}><CardPage onboardingStep={onboardingStep} /></Suspense>;

export function App() {
  useAppearance(); // keeps the saved White / Dark / device appearance applied (and follows device changes)
  const [splash, setSplash] = useState(() => !splashAlreadyShown());
  const { status } = useAuth();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const finishSplash = () => {
    setSplash(false);
    // First open of Click, not signed in, landing on Home: go to sign in (guests can still explore).
    if (status !== 'authenticated' && pathname === '/' && !search.includes('guest')) navigate('/login', { replace: true });
  };
  return (
    <>
      {splash && <Splash onDone={finishSplash} />}
      <AppRoutes />
    </>
  );
}

function AppRoutes() {
  return (
    <Suspense fallback={<div className="state" role="status" aria-label={tr('s.loading')}><div className="skeleton" style={{ width: "min(92vw, 420px)", height: 260, borderRadius: 24 }} /></div>}>
    <Routes>
      {/* Onboarding & sign-in: full-screen, outside the app shell */}
      <Route path="login" element={<LoginPage />} />
      <Route path="login/verify" element={<VerifyPage />} />
      <Route path="signup" element={<SignupPage />} />
      <Route path="join/:code" element={<JoinPage />} />
      <Route path="welcome/card" element={guard(lazyCard(true))} />
      <Route path="register" element={<Navigate to="/login" replace />} />
      {/* Immersive experiences with their own layouts (no app header / bottom navigation) */}
      <Route path="buddy" element={<BuddyPage />} />
      <Route path="buddy/go" element={<BuddyGoPage />} />
      <Route path="buzz" element={<BuzzPage />} />
      {/* Profile: a dedicated personal page with its own header (no app header or bottom navigation) */}
      <Route path="account" element={guard(<ProfilePage />)} />
      {/* Activity: a dedicated timeline with its own Back / Activity / Home header (no app header or bottom navigation) */}
      <Route path="activity" element={guard(<ActivityPage />)} />
      <Route element={<AppShell />}>
        {/* Discovery (public) */}
        <Route index element={<HomePage />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="food" element={<ServicePage key="restaurant" storeType="restaurant" />} />
        <Route path="groceries" element={<GroceriesPage />} />
        <Route path="groceries/search" element={<GrocerySearchPage />} />
        <Route path="groceries/store/:slug" element={<GroceryStorePage />} />
        <Route path="groceries/p/:id" element={<GroceryProductPage />} />
        <Route path="groceries/basket" element={guard(<GroceryBasketPage />)} />
        <Route path="groceries/checkout" element={guard(<GroceryCheckoutPage />)} />
        <Route path="groceries/lists" element={guard(<GroceryListsPage />)} />
        <Route path="groceries/buy-again" element={guard(<GroceryBuyAgainPage />)} />
        <Route path="shopping" element={<ShoppingPage />} />
        <Route path="shopping/search" element={<ShopResultsPage key="search" mode="search" />} />
        <Route path="shopping/c/:slug" element={<ShopResultsPage key="category" mode="category" />} />
        <Route path="shopping/brands" element={<ShopBrandsPage />} />
        <Route path="shopping/brands/:slug" element={<ShopResultsPage key="brand" mode="brand" />} />
        <Route path="shopping/compare" element={<ShopComparePage />} />
        <Route path="shop" element={<Navigate to="/shopping" replace />} />
        <Route path="stores/:slug" element={<StorePage />} />
        <Route path="products/:id" element={<ProductPage />} />
        <Route path="offers" element={<OffersPage />} />
        <Route path="showtime" element={<ShowtimePage />} />
        <Route path="live" element={<LivePage />} />
        <Route path="live/t/:slug" element={<LiveTitlePage />} />
        <Route path="live/watch/:id" element={<LiveWatchPage />} />
        <Route path="live/channel/:slug" element={<LiveChannelPage />} />
        <Route path="showtime/search" element={<ShowtimeSearchPage />} />
        <Route path="showtime/checkout/:holdId" element={guard(<ShowtimeCheckoutPage />)} />
        <Route path="showtime/:slug" element={<ShowtimeTitlePage />} />
        <Route path="shows/:id" element={<ShowPage />} />
        {/* Old Movies links keep working */}
        <Route path="movies" element={<MoviesRedirect />} />
        <Route path="movies/:slug" element={<ParamRedirect to="/showtime/:slug" />} />
        <Route path="rides" element={<Suspense fallback={rideFallback}><RidePage /></Suspense>} />
        <Route path="rides/:id" element={guard(<Suspense fallback={rideFallback}><RideTripPage /></Suspense>)} />
        <Route path="parcels" element={<ParcelPage />} />
        <Route path="parcels/history" element={guard(<ParcelHistoryPage />)} />
        <Route path="parcels/:id" element={guard(<ParcelDetailPage />)} />
        <Route path="track/:token" element={<ParcelSharedPage />} />
        <Route path="parcel" element={<Navigate to="/parcels" replace />} />
        <Route path="hotels" element={<HotelsPage />} />
        <Route path="hotels/search" element={<HotelSearchPage />} />
        <Route path="hotels/compare" element={<HotelComparePage />} />
        <Route path="hotels/book" element={guard(<HotelBookPage />)} />
        <Route path="hotels/bookings" element={guard(<HotelBookingsPage />)} />
        <Route path="hotels/bookings/:id" element={guard(<HotelBookingPage />)} />
        <Route path="hotels/:id" element={<HotelPropertyPage />} />
        <Route path="travel" element={<TravelPage />} />
        <Route path="travel/search" element={<TravelSearchPage />} />
        <Route path="travel/journey/:journey/:from/:to" element={<TravelJourneyPage />} />
        <Route path="travel/compare" element={<TravelComparePage />} />
        <Route path="travel/plan" element={<TravelPlanPage />} />
        <Route path="travel/book" element={guard(<TravelBookPage />)} />
        <Route path="travel/bookings" element={guard(<TravelBookingsPage />)} />
        <Route path="travel/bookings/:id" element={guard(<TravelBookingPage />)} />
        <Route path="travel/me" element={guard(<TravelMePage />)} />
        <Route path="bookings" element={<BookingsHubPage />} />
        <Route path="bookings/search" element={<BookingsSearchPage />} />
        <Route path="bookings/places/:slug" element={<AttractionPage />} />
        <Route path="bookings/book" element={guard(<ExperienceBookPage />)} />
        <Route path="bookings/mine" element={guard(<MyBookingsPage />)} />
        <Route path="bookings/r/:id" element={guard(<ExperienceBookingPage />)} />
        <Route path="events" element={<EventsPage />} />
        <Route path="events/teams" element={<EventTeamsPage />} />
        <Route path="events/venues" element={<EventTeamsPage key="venues" venues />} />
        <Route path="events/providers/:id" element={<EventProviderPage />} />
        <Route path="events/plan" element={guard(<EventPlanFlowPage />)} />
        <Route path="events/plans/:id" element={guard(<EventPlanPage />)} />
        <Route path="events/book" element={guard(<EventBookPage />)} />
        <Route path="events/bookings/:id" element={guard(<EventBookingPage />)} />
        <Route path="events/mine" element={guard(<EventsMinePage />)} />
        <Route path="services" element={<ServicesPage />} />
        <Route path="services/book" element={guard(<ServiceBookPage />)} />
        <Route path="services/request" element={<ServiceRequestPage />} />
        <Route path="services/bookings" element={guard(<ServiceHistoryPage />)} />
        <Route path="services/bookings/:id" element={guard(<ServiceBookingPage />)} />
        <Route path="services/pro/:id" element={<ProProfilePage />} />
        <Route path="services/:slug" element={<ServiceCategoryPage />} />
        <Route path="experiences" element={<Navigate to="/bookings/search?group=experiences" replace />} />
        {/* Services announced but not live yet get an honest coming-soon page at their registry path. */}
        {SERVICES.filter((s) => s.status === 'soon').map((s) => <Route key={s.id} path={s.path.slice(1)} element={<ServiceComingSoonPage serviceId={s.id} />} />)}
        <Route path="tickets" element={guard(<BookingsPage />)} />
        <Route path="tickets/:id" element={guard(<BookingPage />)} />
        <Route path="deliveries" element={<Navigate to="/parcels" replace />} />
        <Route path="help" element={<HelpPage />} />
        <Route path="assistant" element={<Navigate to="/buddy" replace />} />
        {/* Friendly aliases for the primary destinations */}
        <Route path="home" element={<Navigate to="/" replace />} />
        <Route path="ride" element={<Navigate to="/rides" replace />} />
        <Route path="profile" element={<Navigate to="/account" replace />} />

        {/* Customer-owned data (authenticated; API enforces ownership) */}
        <Route path="explore" element={guard(<ExplorePage />)} />
        <Route path="cart" element={guard(<CartPage />)} />
        <Route path="checkout" element={guard(<CheckoutPage />)} />
        <Route path="checkout/done/:id" element={guard(<CheckoutDonePage />)} />
        <Route path="orders" element={guard(<OrdersPage />)} />
        <Route path="orders/:id" element={guard(<OrderPage />)} />
        <Route path="wishlist" element={guard(<WishlistPage />)} />
        <Route path="rewards" element={guard(<RewardsPage />)} />
        <Route path="notifications" element={guard(<NotificationsPage />)} />
        <Route path="account/addresses" element={guard(<AddressesPage />)} />
        <Route path="account/card" element={guard(lazyCard(false))} />
        <Route path="account/payments" element={guard(<PaymentsPage />)} />
        <Route path="account/payments/:id" element={guard(<PaymentDetailPage />)} />
        <Route path="account/invoices" element={guard(<InvoicesPage />)} />
        <Route path="account/invoices/:id" element={guard(<InvoicePage />)} />
        <Route path="account/reviews" element={guard(<ReviewsPage />)} />
        <Route path="gift-cards" element={<GiftCardsPage />} />
        <Route path="gift-cards/mine" element={guard(<MyGiftCardsPage />)} />
        <Route path="gift-cards/mine/:id" element={guard(<GiftCardDetailPage />)} />
        <Route path="safety" element={guard(<SafetyPage />)} />
        <Route path="discover" element={<DiscoverPage />} />
        <Route path="pharma" element={<PharmaPage />} />
        <Route path="referrals" element={guard(<ReferralsPage />)} />
        <Route path="about" element={<LegalPage doc="about" />} />
        <Route path="terms" element={<LegalPage doc="terms" />} />
        <Route path="privacy" element={<LegalPage doc="privacy" />} />
        <Route path="pharma/p/:id" element={<PharmaProductPage />} />
        <Route path="pharma/prescriptions" element={guard(<PrescriptionsPage />)} />
        <Route path="settings" element={guard(<SettingsPage />)} />
        <Route path="wallet" element={guard(<WalletPage />)} />
        <Route path="wallet/activity/:id" element={guard(<WalletEntryPage />)} />
        <Route path="bookings/:id" element={<ParamRedirect to="/tickets/:id" />} />
        <Route path="help/new" element={guard(<NewTicketPage />)} />
        <Route path="help/tickets" element={guard(<TicketsPage />)} />
        <Route path="help/tickets/:id" element={guard(<TicketPage />)} />
        <Route path="help/articles/:slug" element={<HelpArticlePage />} />
        <Route path="*" element={<EmptyState icon="alert" title={tr('s.page_not_found')} action={<Link to="/" className="btn btn--outline">{tr('order.goHome')}</Link>} />} />
      </Route>
    </Routes>
    </Suspense>
  );
}

/** /movies?tab=events -> live shows; /movies -> Showtime. */
function MoviesRedirect() {
  const { search } = useLocation();
  return <Navigate to={search.includes('tab=events') ? '/showtime/search?kind=event' : '/showtime'} replace />;
}

function ParamRedirect({ to }: { to: string }) {
  const params = useParams();
  return <Navigate to={to.replace(/:(\w+)/g, (_, k: string) => params[k] ?? '')} replace />;
}
