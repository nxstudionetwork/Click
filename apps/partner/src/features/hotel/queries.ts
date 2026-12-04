import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { CalendarChange } from '@click/api';
import { api } from '../../lib/api';
import { HOME_KEY, LIVE_POLL_MS, WORK_KEY } from '../home/queries';

export const HOTEL_KEY = ['partner', 'hotel'] as const;

function useInvalidate() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: HOTEL_KEY });
    void qc.invalidateQueries({ queryKey: HOME_KEY });
    void qc.invalidateQueries({ queryKey: WORK_KEY });
  };
}

export const useHotelRooms = () => useQuery({ queryKey: [...HOTEL_KEY, 'rooms'], queryFn: () => api.hotel.rooms(), staleTime: 15_000 });
export const useCalendar = (start: string, days: number) =>
  useQuery({ queryKey: [...HOTEL_KEY, 'calendar', start, days], queryFn: () => api.hotel.calendar(start, days), placeholderData: keepPreviousData,
    staleTime: 10_000, refetchInterval: LIVE_POLL_MS * 3 });
export const useReservations = (q: { view: string; q: string; date: string; page: number }) =>
  useQuery({ queryKey: [...HOTEL_KEY, 'reservations', q], queryFn: () => api.hotel.reservations(q), placeholderData: keepPreviousData,
    refetchInterval: LIVE_POLL_MS, refetchIntervalInBackground: false });
export const useReservation = (id: string | null) =>
  useQuery({ queryKey: [...HOTEL_KEY, 'reservation', id], queryFn: () => api.hotel.reservation(id!), enabled: !!id });
export const useHousekeeping = () =>
  useQuery({ queryKey: [...HOTEL_KEY, 'housekeeping'], queryFn: () => api.hotel.housekeeping(), refetchInterval: LIVE_POLL_MS * 2 });
export const useHotelOffers = () => useQuery({ queryKey: [...HOTEL_KEY, 'offers'], queryFn: () => api.hotel.offers() });
export const useHotelInsights = (days: number) =>
  useQuery({ queryKey: [...HOTEL_KEY, 'insights', days], queryFn: () => api.hotel.insights(days), placeholderData: keepPreviousData });

export function useHotelMutation<T>(fn: (v: T) => Promise<unknown>) {
  const done = useInvalidate();
  return useMutation({ mutationFn: fn, onSuccess: done });
}

export const useSetCalendar = () => useHotelMutation((body: CalendarChange) => api.hotel.setCalendar(body));
export const useReservationAction = () =>
  useHotelMutation(({ id, action, roomId, reason }: { id: string; action: string; roomId?: string; reason?: string }) =>
    api.hotel.act(id, action, { roomId, reason }));
