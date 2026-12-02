/* eslint-disable @typescript-eslint/no-explicit-any */
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { opsApi } from '../../lib/api';
import { ModuleTitle } from '../../components/ModuleShell';
import { Card, LoadingRows, QueryError } from '../../components/ui';

export const api = opsApi;
export const K = ['os', 'operations'];
export const T = (title: string, desc?: React.ReactNode, actions?: React.ReactNode) => <ModuleTitle module="Operations" root="/operations" title={title} desc={desc} actions={actions} />;
export function useO<R = any>(path: string, query: Record<string, any> = {}, enabled = true) {
  return useQuery<R>({ queryKey: [...K, path, query], queryFn: () => api.get<R>(path, query), enabled });
}
export function Load({ q, children }: { q: any; children: () => React.ReactNode }) {
  if (q.isPending) return <Card><LoadingRows /></Card>;
  if (q.error) return <QueryError error={q.error} />;
  return <>{children()}</>;
}
export const tone = (s: string) => (['completed', 'met', 'ok', 'resolved', 'verified', 'closed', 'reviewed', 'approved', 'done', 'active', 'on_target', 'pass'].includes(s) ? 'approved'
  : ['breached', 'blocked', 'failed', 'critical', 'shortage', 'rejected', 'fail', 'high'].includes(s) ? 'rejected' : 'pending');
export function useOpen() {
  const [params, setParams] = useSearchParams();
  return { params, open: params.get('open'), show: (id: string) => setParams({ open: id }), close: () => setParams({}), set: setParams };
}
