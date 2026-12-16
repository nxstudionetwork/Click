import { useState, type FormEvent } from 'react';
import { Button, Icon, Skeleton, TextField, useToast } from '@click/ui';
import type { PartnerTeamMember } from '@click/api';
import { AppShell } from '../components/AppShell';
import { ChoiceChips } from '../components/ChoiceChips';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { COUNTRIES, PhoneField, validateNational } from '../components/PhoneField';
import { useTeam, useTeamMutations } from '../features/account/queries';
import { Empty } from '../features/home/sections';
import { apiMessage } from '../lib/format';

const ago = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : 'Not yet');

/** Owners and managers add the people who work the business with them. The server decides what each role can do. */
export function TeamPage() {
  const q = useTeam();
  const m = useTeamMutations();
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [role, setRole] = useState<'manager' | 'staff'>('staff');
  const [touched, setTouched] = useState(false);
  const [confirm, setConfirm] = useState<{ member: PartnerTeamMember; action: 'off' | 'remove' } | null>(null);
  const country = COUNTRIES[0]!;
  const d = q.data;

  const phoneError = touched ? validateNational(country, phone) : null;
  const nameError = touched && !name.trim() ? 'Enter their name.' : undefined;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (validateNational(country, phone) || !name.trim() || m.invite.isPending) return;
    m.invite.mutate({ phone: `${country.dial}${phone}`, name: name.trim(), role }, {
      onSuccess: (r) => {
        toast(`${r.name} added. They sign in to Click Partner with their phone number.`);
        setAdding(false); setName(''); setPhone(''); setTouched(false); setRole('staff');
      },
    });
  };

  const act = () => {
    if (!confirm) return;
    const { member, action } = confirm;
    const opts = { onSuccess: () => { setConfirm(null); toast(action === 'remove' ? `${member.name} removed from your team.` : `${member.name} can no longer sign in to your business.`); } };
    if (action === 'remove') m.remove.mutate(member.id, opts);
    else m.update.mutate({ id: member.id, isActive: false }, opts);
  };

  return (
    <AppShell>
      <div className="page">
        <div className="page__head">
          <h1>Team</h1>
          <p className="muted small">People who run the business with you. Each signs in with their own phone number.</p>
        </div>

        {q.isPending ? <Skeleton height={220} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert">
            <h2>Couldn’t load your team</h2><p className="muted">{apiMessage(q.error)}</p>
            <Button onClick={() => void q.refetch()}>Try again</Button>
          </div>
        ) : d && (
          <>
            <section className="mod" aria-labelledby="roles-h">
              <h2 id="roles-h" className="mod__title"><Icon name="shield" size={18} />What each role can do</h2>
              <ul className="role-list">
                {d.roles.map((r) => <li key={r.key}><strong>{r.label}</strong><span className="small muted">{r.hint}</span></li>)}
              </ul>
            </section>

            {d.canInvite && (adding ? (
              <form className="mod" onSubmit={submit} noValidate aria-labelledby="add-h">
                <h2 id="add-h" className="mod__title"><Icon name="plus" size={18} />Add a team member</h2>
                <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} error={nameError} maxLength={150} autoComplete="off" required />
                <PhoneField country={country} value={phone} onChange={setPhone} error={phoneError} />
                <ChoiceChips name="role" label="Role" required options={d.assignableRoles.map((r) => ({ value: r, label: d.roles.find((x) => x.key === r)?.label ?? r }))}
                  value={role} onChange={(v) => setRole(v as 'manager' | 'staff')} help={d.roles.find((x) => x.key === role)?.hint} />
                {m.invite.isError && <p className="field__error" role="alert">{apiMessage(m.invite.error)}</p>}
                <div className="form-actions">
                  <Button variant="outline" onClick={() => { setAdding(false); setTouched(false); m.invite.reset(); }}>Cancel</Button>
                  <Button type="submit" loading={m.invite.isPending}>Add to team</Button>
                </div>
              </form>
            ) : (
              <Button onClick={() => setAdding(true)} disabled={d.members.length >= d.limit}><Icon name="plus" size={18} /> Add team member</Button>
            ))}

            <section className="mod" aria-labelledby="members-h">
              <h2 id="members-h" className="mod__title"><Icon name="team" size={18} />Members ({d.members.length})</h2>
              {d.members.length <= 1 && (
                <Empty icon="team" title="It’s just you so far" message="Add a manager to run the business with you, or staff to handle orders, bookings and check-in." />
              )}
              <ul className="team-list">
                {d.members.map((p) => (
                  <li key={p.id} className={`team-row ${p.isActive ? '' : 'is-off'}`}>
                    <div className="team-row__who">
                      <strong>{p.name}{p.isYou && <span className="small muted"> (you)</span>}</strong>
                      <span className="small muted mono">{p.phone}</span>
                      <span className="small muted">Last sign-in: {ago(p.lastSignIn)}</span>
                    </div>
                    <div className="team-row__tags">
                      <span className="tag tag--info">{p.roleLabel}</span>
                      {!p.isActive && <span className="tag tag--muted"><Icon name="lock" size={12} /> Access off</span>}
                    </div>
                    {p.canManage && (
                      <div className="team-row__actions">
                        {d.assignableRoles.length > 1 && p.isActive && (
                          <label className="visually-hidden" htmlFor={`role-${p.id}`}>Role for {p.name}</label>
                        )}
                        {d.assignableRoles.length > 1 && p.isActive && (
                          <select id={`role-${p.id}`} className="field__input" value={p.role} disabled={m.update.isPending}
                            onChange={(e) => m.update.mutate({ id: p.id, role: e.target.value as 'manager' | 'staff' }, { onError: (err) => toast(apiMessage(err), 'error') })}>
                            {d.assignableRoles.map((r) => <option key={r} value={r}>{d.roles.find((x) => x.key === r)?.label}</option>)}
                          </select>
                        )}
                        {p.isActive ? (
                          <Button size="sm" variant="outline" onClick={() => setConfirm({ member: p, action: 'off' })}>Turn off access</Button>
                        ) : (
                          <Button size="sm" variant="outline" loading={m.update.isPending}
                            onClick={() => m.update.mutate({ id: p.id, isActive: true }, { onError: (err) => toast(apiMessage(err), 'error') })}>Turn on access</Button>
                        )}
                        <Button size="sm" variant="ghost" onClick={() => setConfirm({ member: p, action: 'remove' })}>Remove</Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          </>
        )}
      </div>

      <ConfirmDialog open={!!confirm} tone="danger"
        title={confirm?.action === 'remove' ? `Remove ${confirm.member.name}?` : `Turn off access for ${confirm?.member.name ?? ''}?`}
        message={confirm?.action === 'remove'
          ? 'They’re signed out of your business straight away. To add them again later you’ll need their number.'
          : 'They’re signed out of your business straight away. You can turn access back on at any time.'}
        confirmLabel={confirm?.action === 'remove' ? 'Remove' : 'Turn off access'}
        pending={m.remove.isPending || m.update.isPending}
        error={(m.remove.error || m.update.error) ? apiMessage(m.remove.error || m.update.error) : null}
        onConfirm={act} onClose={() => { setConfirm(null); m.remove.reset(); m.update.reset(); }} />
    </AppShell>
  );
}
