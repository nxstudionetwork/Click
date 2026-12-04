import { useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { PartnerChange, PartnerProfileView, ProfileEdit } from '@click/api';
import { AppShell } from '../components/AppShell';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DynamicField, type FieldValue } from '../components/DynamicField';
import { initials } from '../components/PartnerCard';
import { useProfile, useSubmitProfile, useUploadImage, useWithdraw } from '../features/account/queries';
import { apiMessage, fieldErrors } from '../lib/format';

const show = (v: unknown) => (Array.isArray(v) ? v.join(', ') : v === '' || v === null || v === undefined ? '—' : String(v));

/** The edit Click is inspecting, or Click's last decision. */
export function Inspection({ change, kind }: { change: PartnerChange; kind: 'profile' | 'payout' }) {
  const withdraw = useWithdraw();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const pending = change.status === 'pending';
  const cls = pending ? 'inspect' : change.status === 'approved' ? 'inspect inspect--ok' : 'inspect inspect--bad';
  return (
    <section className={cls} aria-live="polite">
      <div className="inspect__head">
        <strong><Icon name={pending ? 'eye' : change.status === 'approved' ? 'check' : 'alert'} size={16} /> {pending
          ? `${kind === 'profile' ? 'Profile changes' : 'New payout account'} in inspection`
          : change.status === 'approved' ? 'Approved by Click' : 'Not approved by Click'}</strong>
        {change.reference && <span className="mono small muted">{change.reference}</span>}
      </div>
      <p className="small">{pending
        ? 'Click is checking these changes. Customers keep seeing your current details until they’re approved, usually within a day.'
        : change.reviewNote || (change.status === 'approved' ? 'Your changes are live.' : 'Edit and send them again.')}</p>
      <dl className="diff">
        {change.changes.map((c) => (
          <div key={c.field}><dt>{c.label}</dt><dd>{c.field === 'logo_url' || c.field === 'cover_url' ? (
            c.new ? <img className="diff__img" src={String(c.new)} alt={`New ${c.label.toLowerCase()}`} /> : <ins>Removed</ins>
          ) : <>{c.old !== '' && c.old !== undefined && <><del>{show(c.old)}</del> → </>}<ins>{show(c.new)}</ins></>}</dd></div>
        ))}
      </dl>
      {pending && (
        <>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => setConfirm(true)}>Withdraw these changes</button>
          <ConfirmDialog open={confirm} title="Withdraw these changes?" message="Click stops inspecting them. Your current details stay as they are."
            confirmLabel="Withdraw" pending={withdraw.isPending} error={withdraw.error ? apiMessage(withdraw.error) : null}
            onClose={() => setConfirm(false)} onConfirm={() => withdraw.mutate(change.id, {
              onSuccess: () => { setConfirm(false); toast('Changes withdrawn'); },
            })} />
        </>
      )}
    </section>
  );
}

/** Business profile as customers see it, what's missing, and anything in Click inspection. */
export function ProfilePage() {
  const q = useProfile();
  return (
    <AppShell>
      <div className="page">
        {q.isPending ? <Skeleton height={260} radius={22} /> : q.isError ? (
          <div className="dash__error" role="alert"><h2>Couldn’t load your profile</h2><p className="muted">{apiMessage(q.error)}</p>
            <Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : <ProfileView data={q.data} />}
      </div>
    </AppShell>
  );
}

function ProfileView({ data }: { data: PartnerProfileView }) {
  const l = data.live;
  const fieldLabel = Object.fromEntries(data.fields.map((f) => [f.key, f]));
  return (
    <>
      <section className="prof-hero">
        <div className="prof-hero__cover" style={l.coverUrl ? { backgroundImage: `url(${l.coverUrl})` } : undefined} />
        <div className="prof-hero__body">
          <span className="prof-hero__logo">{l.logoUrl ? <img src={l.logoUrl} alt="" /> : initials(l.businessName)}</span>
          <div className="prof-hero__name">
            <h1>{l.businessName}</h1>
            <p className="small muted">{data.category.type} · {data.category.name}</p>
          </div>
          {!data.pending && <Link className="btn btn--primary btn--sm" to="/profile/edit"><Icon name="edit" size={16} /> Edit profile</Link>}
        </div>
      </section>

      {data.pending && <Inspection change={data.pending} kind="profile" />}
      {!data.pending && data.lastDecision && <Inspection change={data.lastDecision} kind="profile" />}

      {data.completion.percent < 100 && (
        <section className="setup-card">
          <div>
            <strong>Your profile is {data.completion.percent}% complete</strong>
            <div className="progress" aria-hidden="true"><span style={{ width: `${data.completion.percent}%` }} /></div>
            <span className="small muted">{data.completion.missing.map((m) => m.label).join(' · ')}</span>
          </div>
          {!data.pending && <Link className="btn btn--outline btn--sm" to="/profile/edit">Complete it</Link>}
        </section>
      )}

      <section className="mod">
        <h2 className="mod__title"><Icon name="store" size={18} />About</h2>
        <p>{l.description || <span className="muted">No description yet.</span>}</p>
        <dl className="ledger">
          {!data.identity.individual && <div><dt>Contact person</dt><dd>{show(l.contactName)}</dd></div>}
          <div><dt>Business email</dt><dd>{show(l.email)}</dd></div>
          <div><dt>Business phone</dt><dd>{show(l.businessPhone)}</dd></div>
          <div><dt>Website</dt><dd>{show(l.website)}</dd></div>
        </dl>
      </section>
      {data.fields.length > 0 && (
        <section className="mod">
          <h2 className="mod__title"><Icon name="briefcase" size={18} />Business details</h2>
          <dl className="ledger">
            {Object.entries(l.details).map(([k, v]) => {
              const f = fieldLabel[k];
              const label = f?.label ?? k;
              const value = f?.options ? (Array.isArray(v) ? v : [v]).map((x) => f.options!.find((o) => o.value === x)?.label ?? x) : v;
              return <div key={k}><dt>{label}</dt><dd>{show(value)}</dd></div>;
            })}
          </dl>
        </section>
      )}
      <section className="mod">
        <h2 className="mod__title"><Icon name="pin" size={18} />{data.location.title || 'Location'}</h2>
        <p>{[l.address.line1, l.address.line2, l.address.landmark, l.address.city, l.address.state, l.address.postalCode].filter(Boolean).join(', ') || '—'}</p>
        {l.address.serviceArea && <p className="small muted">Serves: {l.address.serviceArea}{l.address.serviceRadiusKm ? ` · ${l.address.serviceRadiusKm} km` : ''}</p>}
      </section>
    </>
  );
}

function ImagePick({ label, value, wide, kind, onChange }: { label: string; value: string; wide?: boolean; kind: 'logo' | 'cover'; onChange: (url: string) => void }) {
  const up = useUploadImage();
  const toast = useToast();
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div className="field">
      <span className="field__label">{label}</span>
      <div className="img-pick">
        <span className={`img-pick__preview ${wide ? 'img-pick__preview--wide' : ''}`} style={value ? { backgroundImage: `url(${value})` } : undefined} aria-hidden="true" />
        <label className="btn btn--outline btn--sm">
          <Icon name="camera" size={16} /> {up.isPending ? 'Uploading…' : value ? 'Replace' : 'Upload'}
          <input ref={ref} type="file" accept="image/jpeg,image/png,image/webp" className="visually-hidden" disabled={up.isPending}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              if (file.size > 8 * 1024 * 1024) { toast('Images must be 8 MB or smaller.', 'error'); return; }
              up.mutate({ file, kind }, { onSuccess: (r) => onChange(r.url), onError: (err) => toast(apiMessage(err), 'error') });
              if (ref.current) ref.current.value = '';
            }} />
        </label>
        {value && <button type="button" className="btn btn--ghost btn--sm" onClick={() => onChange('')}>Remove</button>}
      </div>
      <span className="small muted">JPG, PNG or WebP. Click optimises it.</span>
    </div>
  );
}

/** Edit everything at once; Click inspects it before customers see it. Also the setup screen for new profiles. */
export function ProfileEditPage() {
  const q = useProfile();
  return (
    <AppShell>
      <div className="page">
        {q.isPending ? <Skeleton height={400} radius={20} /> : q.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(q.error)}</p><Button onClick={() => void q.refetch()}>Try again</Button></div>
        ) : q.data.pending ? (
          <>
            <div className="page__head"><h1>Edit profile</h1></div>
            <Inspection change={q.data.pending} kind="profile" />
            <p className="small muted">You can edit again once Click decides, or withdraw these changes now.</p>
          </>
        ) : <ProfileForm data={q.data} />}
      </div>
    </AppShell>
  );
}

function ProfileForm({ data }: { data: PartnerProfileView }) {
  const l = data.live;
  const submit = useSubmitProfile();
  const toast = useToast();
  const navigate = useNavigate();
  const [f, setF] = useState({ businessName: l.businessName, contactName: l.contactName, email: l.email, businessPhone: l.businessPhone,
    website: l.website, description: l.description, logoUrl: l.logoUrl, coverUrl: l.coverUrl });
  const [details, setDetails] = useState<Record<string, FieldValue>>(l.details as Record<string, FieldValue>);
  const [addr, setAddr] = useState({ ...l.address });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [detailErrors, setDetailErrors] = useState<Record<string, string>>({});
  const [addrErrors, setAddrErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const set = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }));
  const text = (key: keyof typeof f, label: string, opts: { type?: string; max?: number; placeholder?: string; area?: boolean } = {}) => (
    <label className="field">
      <span className="field__label">{label}</span>
      {opts.area ? (
        <textarea className="field__input" rows={3} maxLength={opts.max} value={f[key]} placeholder={opts.placeholder} onChange={(e) => set({ [key]: e.target.value })} />
      ) : (
        <input className="field__input" type={opts.type ?? 'text'} maxLength={opts.max} value={f[key]} placeholder={opts.placeholder}
          onChange={(e) => set({ [key]: e.target.value })} />
      )}
      {errors[key] && <span className="field__error">{errors[key]}</span>}
    </label>
  );

  return (
    <form className="editor" noValidate onSubmit={(e) => {
      e.preventDefault();
      setErrors({}); setDetailErrors({}); setAddrErrors({}); setError(null);
      const body: ProfileEdit = { ...f, details, address: addr };
      submit.mutate(body, {
        onSuccess: () => { toast('Sent to Click for inspection'); navigate('/profile'); },
        onError: (err) => {
          setErrors(fieldErrors(err)); setDetailErrors(fieldErrors(err, 'details')); setAddrErrors(fieldErrors(err, 'address'));
          setError(apiMessage(err));
        },
      });
    }}>
      <div className="page__head">
        <h1>{data.completion.percent < 100 ? 'Set up your profile' : 'Edit profile'}</h1>
        <p className="muted small">Customers see this on Click. Click inspects every change before it goes live; until then your current profile stays.</p>
      </div>
      <section className="mod editor">
        <h2 className="mod__title"><Icon name="camera" size={18} />Photos</h2>
        <div className="editor__grid">
          <ImagePick label="Logo" kind="logo" value={f.logoUrl} onChange={(u) => set({ logoUrl: u })} />
          {!data.identity.individual && <ImagePick label="Cover photo" kind="cover" wide value={f.coverUrl} onChange={(u) => set({ coverUrl: u })} />}
        </div>
        {(errors.logoUrl || errors.coverUrl) && <span className="field__error">{errors.logoUrl || errors.coverUrl}</span>}
      </section>
      <section className="mod editor">
        <h2 className="mod__title"><Icon name="store" size={18} />Business</h2>
        {text('businessName', data.identity.businessNameLabel || 'Business name', { max: 150 })}
        {!data.identity.individual && text('contactName', 'Contact person', { max: 150 })}
        <div className="editor__grid">
          {text('email', 'Business email', { type: 'email', max: 254 })}
          {text('businessPhone', 'Business phone (optional)', { type: 'tel', max: 16 })}
        </div>
        {text('website', 'Website (optional)', { max: 200, placeholder: 'https://' })}
        {text('description', 'About your business', { area: true, max: 500, placeholder: 'What customers get from you, in a sentence or two.' })}
      </section>
      {data.fields.length > 0 && (
        <section className="mod editor">
          <h2 className="mod__title"><Icon name="briefcase" size={18} />{data.category.name} details</h2>
          {data.fields.map((fd) => (
            <DynamicField key={fd.key} field={fd} value={details[fd.key]} error={detailErrors[fd.key]}
              onChange={(v) => setDetails((d) => ({ ...d, [fd.key]: v }))} />
          ))}
        </section>
      )}
      <section className="mod editor">
        <h2 className="mod__title"><Icon name="pin" size={18} />{data.location.title || 'Location'}</h2>
        {(['line1', 'line2', 'landmark'] as const).map((k) => (
          <label key={k} className="field">
            <span className="field__label">{{ line1: data.location.addressLabel || 'Address', line2: 'Address line 2 (optional)', landmark: 'Landmark (optional)' }[k]}</span>
            <input className="field__input" value={addr[k] ?? ''} onChange={(e) => setAddr((a) => ({ ...a, [k]: e.target.value }))} />
            {addrErrors[k] && <span className="field__error">{addrErrors[k]}</span>}
          </label>
        ))}
        <div className="editor__grid">
          {(['city', 'state', 'postalCode'] as const).map((k) => (
            <label key={k} className="field">
              <span className="field__label">{{ city: 'City', state: 'State', postalCode: 'PIN code' }[k]}</span>
              <input className="field__input" value={addr[k] ?? ''} inputMode={k === 'postalCode' ? 'numeric' : undefined}
                onChange={(e) => setAddr((a) => ({ ...a, [k]: e.target.value }))} />
              {addrErrors[k] && <span className="field__error">{addrErrors[k]}</span>}
            </label>
          ))}
          {data.location.serviceArea && (
            <label className="field">
              <span className="field__label">Areas you serve</span>
              <input className="field__input" value={addr.serviceArea ?? ''} onChange={(e) => setAddr((a) => ({ ...a, serviceArea: e.target.value }))} />
            </label>
          )}
          {data.location.serviceRadius && (
            <label className="field">
              <span className="field__label">Service radius (km)</span>
              <input className="field__input" inputMode="numeric" value={addr.serviceRadiusKm ?? ''} onChange={(e) => setAddr((a) => ({ ...a, serviceRadiusKm: e.target.value }))} />
              {addrErrors.serviceRadiusKm && <span className="field__error">{addrErrors.serviceRadiusKm}</span>}
            </label>
          )}
        </div>
      </section>
      {error && <p className="field__error" role="alert">{error}</p>}
      <div className="dialog__actions">
        <Link className="btn btn--ghost" to="/profile">Cancel</Link>
        <Button type="submit" loading={submit.isPending}>Send for inspection</Button>
      </div>
    </form>
  );
}
