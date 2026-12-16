import type { OrderStatus, StoreType } from '@click/api';
import { tr } from '../../i18n';
import type { Key } from '../../i18n/en';

const STATUSES: OrderStatus[] = ['awaiting_payment', 'placed', 'confirmed', 'preparing', 'ready', 'packed', 'shipped', 'out_for_delivery', 'delivered', 'cancelled'];
/** Translated on read, in the language in use. */
export const STATUS_LABEL = Object.defineProperties({} as Record<OrderStatus, string>,
  Object.fromEntries(STATUSES.map((s) => [s, { enumerable: true, get: () => tr(`order.status.${s}` as Key) }])));

/** Shopping orders are confirmed by the seller and travel as parcels. */
const RETAIL_LABEL: Partial<Record<OrderStatus, Key>> = { confirmed: 'order.status.confirmedRetail' };

/** Grocery orders are accepted by the store, packed, then handed to delivery. */
const GROCERY_LABEL: Partial<Record<OrderStatus, Key>> = { confirmed: 'order.status.confirmedGrocery', preparing: 'order.status.preparingGrocery', ready: 'order.status.readyGrocery' };

export const statusLabel = (s: OrderStatus, storeType?: StoreType) =>
  ((storeType === 'retail' && RETAIL_LABEL[s]) || (storeType === 'grocery' && GROCERY_LABEL[s]) ? tr(((storeType === 'retail' && RETAIL_LABEL[s]) || GROCERY_LABEL[s])!) : STATUS_LABEL[s]);

export const PROGRESS: OrderStatus[] = ['placed', 'confirmed', 'preparing', 'out_for_delivery', 'delivered'];
/** The steps a Shopping order actually goes through (only states the backend supports). */
export const RETAIL_PROGRESS: OrderStatus[] = ['placed', 'confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered'];

/** Groceries: every step the store and delivery actually record. */
export const GROCERY_PROGRESS: OrderStatus[] = ['placed', 'confirmed', 'preparing', 'ready', 'out_for_delivery', 'delivered'];

export const progressFor = (storeType?: StoreType) => (storeType === 'retail' ? RETAIL_PROGRESS : storeType === 'grocery' ? GROCERY_PROGRESS : PROGRESS);

export const isTerminal = (s: OrderStatus) => s === 'delivered' || s === 'cancelled';

export function statusTone(s: OrderStatus): string {
  if (s === 'cancelled') return 'badge--danger';
  if (s === 'delivered') return 'badge--accent';
  return 'badge--brand';
}

const PAY_STATUSES = ['pending', 'authorized', 'captured', 'failed', 'cancelled', 'refunded'] as const;
/** Translated on read, in the language in use. */
export const PAYMENT_LABEL = Object.defineProperties({} as Record<import('@click/api').PaymentStatus, string>,
  Object.fromEntries(PAY_STATUSES.map((s) => [s, { enumerable: true, get: () => tr(`paystat.${s}` as Key) }])));
