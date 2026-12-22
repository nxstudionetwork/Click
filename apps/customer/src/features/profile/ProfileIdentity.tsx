import { tr } from '../../i18n';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError } from '@click/api';
import { maskPhone } from '@click/phone-auth';
import { useAuth } from '../../auth/AuthProvider';
import { Button, Icon, Sheet, TextField, useToast } from '../../components/ui';
import { api } from '../../lib/api';
import { PhotoSheet } from './PhotoSheet';

export const displayPhone = (phone: string) => maskPhone(phone.replace(/[^\d+]/g, ''));

/** Name rules (mirrors the server): 2–150 characters, letters required. */
export function validateName(name: string): string | null {
  const n = name.trim();
  if (n.length < 2) return tr('s.p_enter_at_least_2_characters');
  if (n.length > 150) return tr('s.p_keep_it_under_150_characters');
  if (!/\p{L}/u.test(n)) return tr('s.p_use_letters_in_your_name');
  return null;
}

/** Who the customer is: photo (editable), name (editable), immutable Click. ID (copyable), verified phone, email. */
export function ProfileIdentity() {
  const { user } = useAuth();
  const toast = useToast();
  const [photoOpen, setPhotoOpen] = useState(false);
  const [nameOpen, setNameOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [copied, setCopied] = useState(false);
  if (!user) return null;
  const initial = (user.fullName || user.email || '?').trim()[0]!.toUpperCase();

  async function copyId() {
    try {
      await navigator.clipboard.writeText(user!.customerCode ?? '');
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast(tr('s.p_couldnt_copy_select_the_id_to'), 'error');
    }
  }

  return (
    <section className="pid" aria-label={tr('s.your_click_identity')}>
      <div className="pid__avatar-wrap">
        <button type="button" className={`pid__avatar ${uploading ? 'is-busy' : ''}`} onClick={() => setPhotoOpen(true)}
          aria-label={user.avatarUrl ? tr('s.change_profile_photo') : tr('s.p_add_a_profile_photo')} disabled={uploading}>
          {user.avatarUrl ? <img src={user.avatarUrl} alt="" /> : <span aria-hidden="true">{initial}</span>}
          {uploading && <span className="pid__uploading" role="status">Uploading…</span>}
        </button>
        <span className="pid__edit" aria-hidden="true"><Icon name="edit" size={14} /></span>
      </div>

      <div className="pid__name">
        <h2>{user.fullName || 'Your name'}</h2>
        <button type="button" className="icon-btn pid__name-edit" aria-label={tr('s.edit_your_name')} onClick={() => setNameOpen(true)}><Icon name="edit" size={16} /></button>
      </div>

      {user.customerCode && (
        <div className="pid__id">
          <span className="pid__id-label">Click. ID</span>
          <code>{user.customerCode}</code>
          <button type="button" className="pid__copy" onClick={copyId} aria-label={copied ? tr('s.p_click_id_copied') : tr('s.p_copy_your_click_id')}>
            <Icon name={copied ? 'check' : 'copy'} size={14} />{copied ? tr('s.p_copied') : tr('s.copy')}
          </button>
        </div>
      )}

      <dl className="pid__facts">
        {user.phone && (
          <div><dt>{tr('help.phone')}</dt><dd>{displayPhone(user.phone)} {user.phoneVerified && <span className="pid__verified"><Icon name="check" size={12} />{tr('settings.verified')}</span>}</dd></div>
        )}
        <div><dt>{tr('help.email')}</dt><dd>{user.email || <span className="muted">{tr('s.not_added')}</span>}</dd></div>
      </dl>

      <PhotoSheet open={photoOpen} onClose={() => setPhotoOpen(false)} onBusy={setUploading} />
      <NameSheet open={nameOpen} onClose={() => setNameOpen(false)} />
    </section>
  );
}

function NameSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { user, refreshUser } = useAuth();
  const toast = useToast();
  const [name, setName] = useState(user?.fullName ?? '');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (open) { setName(user?.fullName ?? ''); setError(''); } }, [open, user?.fullName]);

  async function save(e: FormEvent) {
    e.preventDefault();
    const problem = validateName(name);
    if (problem) { setError(problem); return; }
    setSaving(true);
    try {
      refreshUser(await api.auth.updateMe({ fullName: name.trim() }));
      toast(tr('settings.nameSaved'));
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.fieldErrors().fullName ?? err.message : tr('s.p_couldnt_save_try_again'));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Sheet open={open} onClose={onClose} label={tr('s.edit_your_name')}>
      <form className="psheet" onSubmit={save} noValidate>
        <h2>{tr('s.your_name')}</h2>
        <TextField label={tr('settings.fullName')} value={name} onChange={(e) => { setName(e.target.value); setError(''); }} error={error} autoComplete="name" maxLength={150} autoFocus />
        <p className="small muted">{tr('s.shown_on_your_click_card_and_to_part')}</p>
        <div className="row"><Button type="submit" loading={saving}>{tr('common.save')}</Button><Button variant="ghost" onClick={onClose}>{tr('common.cancel')}</Button></div>
      </form>
    </Sheet>
  );
}
