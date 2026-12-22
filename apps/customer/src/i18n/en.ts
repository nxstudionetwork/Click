/** English — the complete source dictionary. Keys are stable ids; add new UI strings here first. */
import { FLOWS_EN } from './flows';
import { SCREENS_EN } from './screens';

const base = {
  'nav.home': 'Home', 'nav.ride': 'Ride', 'nav.food': 'Food', 'nav.shop': 'Shop', 'nav.explore': 'Explore', 'nav.primary': 'Primary',
  'common.retry': 'Try again', 'common.loading': 'Loading…', 'common.back': 'Back', 'common.save': 'Save', 'common.cancel': 'Cancel',
  'common.offline': 'You’re offline. Showing what was last loaded; actions will work again when you reconnect.',
  'common.backOnline': 'Back online',
  'explore.title': 'Explore', 'explore.subtitle': 'Everything Click. can do for you', 'explore.quick': 'Quick actions',
  'explore.features': 'Click. Features', 'explore.yours': 'Your Click.', 'explore.account': 'Account',
  'quick.offers': 'Offers', 'quick.orders': 'Orders', 'quick.rides': 'Rides', 'quick.bookings': 'Bookings', 'quick.parcels': 'Parcels',
  'quick.wishlist': 'Wishlist', 'quick.rewards': 'Rewards', 'quick.buzz': 'Click Buzz', 'quick.help': 'Help & Support', 'quick.myRides': 'My rides', 'quick.refer': 'Refer a friend', 'quick.cart': 'Cart', 'quick.invoices': 'Invoices', 'quick.reviews': 'Reviews',
  'account.profile': 'Profile', 'account.profileHint': 'Your Click. ID and details', 'account.addresses': 'Saved locations', 'account.addressesHint': 'Home, work and other places',
  'account.payments': 'Payments', 'account.paymentsHint': 'Methods and history', 'account.notifications': 'Notifications', 'account.notificationsHint': 'Updates and preferences',
  'account.settings': 'Settings & privacy', 'account.settingsHint': 'Language, personalisation, appearance', 'account.security': 'Security & safety',
  'account.securityHint': 'Sign-ins, reports and emergency help', 'account.about': 'About Click.', 'account.terms': 'Terms of use', 'account.privacy': 'Privacy policy',
  'account.logout': 'Log out',
  'settings.title': 'Settings', 'settings.language': 'Language', 'settings.languageHint': 'Names of shops, products and partners stay as they publish them.',
  'settings.personalised': 'Personalise my Click.', 'settings.personalisedHint': 'Use my orders and searches for recommendations and recent searches. Turning it off also clears saved searches.',
  'settings.subtitle': 'Your account, preferences and privacy', 'settings.account': 'Account', 'settings.preferences': 'Preferences',
  'settings.editName': 'Edit name', 'settings.fullName': 'Full name', 'settings.nameSaved': 'Name updated', 'settings.nameTooShort': 'Enter your full name.',
  'settings.verified': 'Verified', 'settings.noEmail': 'No email added', 'settings.appearance': 'Appearance',
  'settings.appearanceHint': 'White is Click.’s standard look; Dark is easier on the eyes at night.',
  'settings.notifications': 'Notifications', 'settings.notificationsHint': 'Choose what Click. tells you about. Order, payment and safety updates are always on.',
  'settings.alwaysOn': 'Always on', 'settings.privacySecurity': 'Privacy & security', 'settings.signIns': 'Sign-ins & safety',
  'settings.signInsHint': 'Where you’re signed in, safety reports and emergency help', 'settings.deleteAccount': 'Delete account',
  'settings.deleteAccountHint': 'Permanently close your Click. account',
  'settings.buddyMemory': 'What Buddy remembers', 'settings.buddyMemoryHint': 'Trip style, ride type and phrasings you taught Buddy', 'settings.buddyNothing': 'Nothing yet — Buddy learns when you tell it what you like', 'settings.buddyForget': 'Forget', 'settings.buddyForgotten': 'Buddy forgot what it learned about you', 'settings.help': 'Help & legal', 'settings.signOut': 'Sign out',
  'settings.signOutHint': 'Signs out on this device only', 'settings.saved': 'Saved', 'settings.chooseLanguage': 'Choose your language',
  'appearance.light': 'White', 'appearance.dark': 'Dark', 'appearance.system': 'Match device',
  'notif.title': 'Notifications', 'notif.unread': '{n} unread', 'notif.caughtUp': 'You’re all caught up', 'notif.search': 'Search notifications',
  'notif.unreadOnly': 'Unread only', 'notif.markAll': 'Mark all as read', 'notif.settings': 'Notification settings', 'notif.all': 'All',
  'notif.empty': 'Updates about your orders, rides, bookings, payments and offers appear here.', 'notif.noMatch': 'Nothing matches “{q}”',
  'notif.markRead': 'Mark as read', 'notif.markUnread': 'Mark as unread', 'notif.loadMore': 'Load more', 'notif.marked': 'Marked {n} as read',
  'notif.g.orders': 'Orders', 'notif.g.rides': 'Rides', 'notif.g.bookings': 'Bookings', 'notif.g.payments': 'Payments', 'notif.g.wallet': 'Wallet',
  'notif.g.offers': 'Offers', 'notif.g.rewards': 'Rewards', 'notif.g.account': 'Account',
  'common.close': 'Close', 'common.error': 'Something went wrong. Please try again.', 'common.signIn': 'Sign in', 'common.seeAll': 'See all',
  'refer.title': 'Refer a friend', 'refer.lead': 'Invite friends to Click.', 'refer.share': 'Share invite', 'refer.copy': 'Copy code', 'refer.copied': 'Code copied',
  'refer.how': 'How it works', 'refer.yours': 'Your invites', 'refer.none': 'No one has joined with your code yet.',
  'refer.reward': 'You get {referrer} points and your friend gets {referee} points when their first order is delivered.',
  'day.today': 'Today', 'day.yesterday': 'Yesterday', 'day.thisWeek': 'This week',
  'settings.waUpdates': 'Updates on WhatsApp', 'settings.waUpdatesHint': 'Orders, rides, bookings and payments, sent to your verified number', 'settings.waOffers': 'Offers on WhatsApp', 'settings.waOffersHint': 'Deals and at most one pick for you a week. Turn off any time.',
} as const;

/** Every UI string: the core dictionary plus the customer-flow strings (sign-in, cart, checkout, payment, help). */
export const en = { ...base, ...FLOWS_EN, ...SCREENS_EN } as const;

export type Key = keyof typeof en;
