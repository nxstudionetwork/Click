import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { HOME_KEY } from '../home/queries';

export const CINEMA_KEY = ['partner', 'cinema'] as const;

export const useCinemaSchedule = (q: { date: string; days: number; screen?: string }) =>
  useQuery({ queryKey: [...CINEMA_KEY, 'schedule', q], queryFn: () => api.cinema.schedule(q), placeholderData: keepPreviousData, refetchInterval: 30_000 });
export const useCinemaShow = (id: string | null) =>
  useQuery({ queryKey: [...CINEMA_KEY, 'show', id], queryFn: () => api.cinema.show(id!), enabled: !!id, refetchInterval: 20_000 });
export const useCinemaBookings = (q: { view: string; q: string; page: number }) =>
  useQuery({ queryKey: [...CINEMA_KEY, 'bookings', q], queryFn: () => api.cinema.bookings(q), placeholderData: keepPreviousData, refetchInterval: 30_000 });
export const useCinemaBooking = (id: string | null) =>
  useQuery({ queryKey: [...CINEMA_KEY, 'booking', id], queryFn: () => api.cinema.booking(id!), enabled: !!id });
export const useCinemaScreens = () => useQuery({ queryKey: [...CINEMA_KEY, 'screens'], queryFn: () => api.cinema.screens() });
export const useCinemaTitles = () => useQuery({ queryKey: [...CINEMA_KEY, 'titles'], queryFn: () => api.cinema.titles(), staleTime: 300_000 });
export const useCinemaFood = () => useQuery({ queryKey: [...CINEMA_KEY, 'food'], queryFn: () => api.cinema.food() });
export const useCinemaOffers = () => useQuery({ queryKey: [...CINEMA_KEY, 'offers'], queryFn: () => api.cinema.offers() });
export const useCinemaInsights = (days: number) =>
  useQuery({ queryKey: [...CINEMA_KEY, 'insights', days], queryFn: () => api.cinema.insights(days), placeholderData: keepPreviousData });

export function useCinemaMutation<T, R = unknown>(fn: (v: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => { void qc.invalidateQueries({ queryKey: CINEMA_KEY }); void qc.invalidateQueries({ queryKey: HOME_KEY }); },
  });
}
