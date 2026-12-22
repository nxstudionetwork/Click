import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { HOME_KEY } from '../home/queries';

export const TRAVEL_KEY = ['partner', 'travel'] as const;

export const useTripListings = () => useQuery({ queryKey: [...TRAVEL_KEY, 'listings'], queryFn: () => api.travel.listings() });
export const useTripListing = (id: string | null) =>
  useQuery({ queryKey: [...TRAVEL_KEY, 'listing', id], queryFn: () => api.travel.listing(id!), enabled: !!id });
export const useTripDay = (date: string) =>
  useQuery({ queryKey: [...TRAVEL_KEY, 'trips', date], queryFn: () => api.travel.trips(date), placeholderData: keepPreviousData, refetchInterval: 30_000 });
export const useTripBookings = (q: { view: string; q: string; page: number }) =>
  useQuery({ queryKey: [...TRAVEL_KEY, 'bookings', q], queryFn: () => api.travel.bookings(q), placeholderData: keepPreviousData, refetchInterval: 30_000 });
export const useTripBooking = (id: string | null) =>
  useQuery({ queryKey: [...TRAVEL_KEY, 'booking', id], queryFn: () => api.travel.booking(id!), enabled: !!id });
export const useTripPhotos = () => useQuery({ queryKey: [...TRAVEL_KEY, 'photos'], queryFn: () => api.travel.photos() });
export const useTripOffers = () => useQuery({ queryKey: [...TRAVEL_KEY, 'offers'], queryFn: () => api.travel.offers() });
export const useTripReviews = () => useQuery({ queryKey: [...TRAVEL_KEY, 'reviews'], queryFn: () => api.travel.reviews() });
export const useTripInsights = (days: number) =>
  useQuery({ queryKey: [...TRAVEL_KEY, 'insights', days], queryFn: () => api.travel.insights(days), placeholderData: keepPreviousData });

export function useTravelMutation<T, R = unknown>(fn: (v: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => { void qc.invalidateQueries({ queryKey: TRAVEL_KEY }); void qc.invalidateQueries({ queryKey: HOME_KEY }); },
  });
}
