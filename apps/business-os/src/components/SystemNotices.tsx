/* eslint-disable @typescript-eslint/no-explicit-any */
/** Administration pieces used outside the module: system notices (maintenance) above every page, and personal regional
 * formats in Settings → Preferences. Kept small so the shell doesn't load the Administration pages. */
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useToast } from '@click/ui';
import { apiMessage, sysadminApi as api } from '../lib/api';
import { fmtDateTime } from '../lib/format';
import { Alert, Card } from './ui';

const K = ['os', 'sysadmin'];
export function SystemNotices() {
  const q = useQuery<any>({ queryKey: [...K, 'me'], queryFn: () => api.get('me'), staleTime: 60_000, refetchInterval: 120_000, retry: false });
  const notices = q.data?.notices ?? [];
  if (!notices.length) return null;
  return <div className="stack" style={{ gap: 6, marginBottom: 12 }}>{notices.map((n: any) => <Alert key={n.id} tone={n.active ? 'warning' : 'info'}>
    <strong>{n.active ? 'Maintenance in progress' : `Planned maintenance · ${fmtDateTime(n.startsAt)}`}</strong>{' — '}{n.message}
    {n.active && n.readOnly && ' Changes are paused until it ends.'}</Alert>)}</div>;
}

export function RegionalFormatsCard() {
  const q = useQuery<any>({ queryKey: [...K, 'me'], queryFn: () => api.get('me'), staleTime: 60_000 });
  const toast = useToast();
  const qc = useQueryClient();
  const save = async (key: string, value: string) => {
    try { await api.post('me', { preferences: { [key]: value } }); toast('Preference saved'); void qc.invalidateQueries({ queryKey: [...K, 'me'] }); }
    catch (e) { toast(apiMessage(e), 'error'); }
  };
  if (!q.data) return null;
  return <Card title="Regional formats">
    <div className="grid grid--2">{q.data.preferences.map((p: any) => <div key={p.key} className="field">
      <label className="field__label" htmlFor={`rf-${p.key}`}>{p.label}</label>
      <select id={`rf-${p.key}`} className="field__input" value={p.value ?? ''} onChange={(e) => void save(p.key, e.target.value)}>
        {p.options.map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
      {!p.mine && <span className="xs muted">Organization default</span>}</div>)}</div>
    <p className="xs muted">Your organization sets the defaults; what you choose here applies only to you.</p>
  </Card>;
}
