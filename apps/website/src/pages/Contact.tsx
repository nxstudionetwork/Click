import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiError } from '@click/api';
import { Icon } from '@click/ui';
import { PageHero } from '../components/blocks';
import { SocialLinks } from '../components/SocialLinks';
import { useAuth } from '../auth/AuthProvider';
import { CITIES, CONTACT } from '../content/site';
import { api } from '../lib/api';
import { checkEmail, checkPhone, TOPICS } from '../lib/contact';
import { withAttribution } from '../lib/attribution';
import { CUSTOMER } from '../lib/config';

const MAX = 3000;
/** Older links (?topic=support etc.) still land on a sensible type. */
const LEGACY: Record<string, string> = { support: 'customer', press: 'business', investors: 'business' };

type Form = { topic: string; name: string; email: string; phone: string; organization: string; message: string; consent: boolean; mayPublish: boolean; website: string };
/** Types that reach the partnerships team (a Sales lead in Business OS): for these we also ask for the business name. */
const BUSINESS_TOPICS = ['become_partner', 'partner', 'partnership', 'business'];
type Errors = Partial<Record<keyof Form | '_', string>>;

function validate(f: Form): Errors {
  const e: Errors = {};
  if (f.name.trim().length < 2) e.name = 'Enter your name.';
  const email = checkEmail(f.email);
  if (email) e.email = email;
  const phone = checkPhone(f.phone);
  if (phone) e.phone = phone;
  if (!f.topic) e.topic = 'Choose what your message is about.';
  if (!f.message.trim()) e.message = 'Write your message.';
  else if (f.message.trim().length < 10) e.message = 'Tell us a little more (at least 10 characters).';
  if (!f.consent) e.consent = 'Please agree so we can reply to you.';
  return e;
}

export function ContactPage() {
  const [params] = useSearchParams();
  const { user } = useAuth();
  const [topics, setTopics] = useState(TOPICS);
  const initialTopic = (() => { const t = params.get('topic') ?? ''; return LEGACY[t] ?? (TOPICS.some((x) => x.value === t) ? t : ''); })();
  const cityAsk = params.get('about') === 'city';
  const [f, setF] = useState<Form>({ topic: initialTopic, name: '', email: '', phone: '', organization: '', message: cityAsk ? 'I’d like Click. in my city: ' : '', consent: false, mayPublish: false, website: '' });
  const [errors, setErrors] = useState<Errors>({});
  const [touched, setTouched] = useState<Partial<Record<keyof Form, boolean>>>({});
  const [state, setState] = useState<'idle' | 'sending' | 'sent'>('idle');
  const [reference, setReference] = useState('');
  const [mailed, setMailed] = useState(false);
  const card = useRef<HTMLDivElement>(null);

  // The server's list of types is the source of truth; the local copy matches it and covers a slow or failed request.
  useEffect(() => { void api.site.topics().then((r) => { if (r.topics.length) setTopics(r.topics); }).catch(() => undefined); }, []);
  useEffect(() => {
    const t = params.get('topic');
    if (t) setF((x) => ({ ...x, topic: LEGACY[t] ?? t }));
  }, [params]);
  // Prefill from the signed-in Click. account.
  useEffect(() => { if (user) setF((x) => ({ ...x, name: x.name || user.fullName, email: x.email || user.email || '', phone: x.phone || user.phone || '' })); }, [user]);
  useEffect(() => { if (state === 'sent') card.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }); }, [state]);

  const set = <K extends keyof Form>(k: K, v: Form[K]) => {
    const next = { ...f, [k]: v };
    setF(next);
    // Once a field has been left (or the form submitted), keep its message in step with what is typed.
    setErrors((e) => ({ ...e, _: '', [k]: touched[k] ? validate(next)[k] ?? '' : '' }));
  };
  const blur = (k: keyof Form) => {
    setTouched((t) => ({ ...t, [k]: true }));
    if (k === 'consent') return;
    const value = f[k];
    if (typeof value === 'string' && !value.trim() && k !== 'topic') return; // don't scold an untouched empty field
    setErrors((e) => ({ ...e, [k]: validate(f)[k] ?? '' }));
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    const err = validate(f);
    setErrors(err);
    setTouched({ topic: true, name: true, email: true, phone: true, message: true, consent: true });
    const first = (['name', 'email', 'phone', 'topic', 'message', 'consent'] as const).find((k) => err[k]);
    if (first) { document.getElementById(`f-${first}`)?.focus(); return; }
    setState('sending');
    try {
      const r = await api.site.sendEnquiry({
        topic: f.topic, name: f.name.trim(), email: f.email.trim(), phone: f.phone.trim(), message: f.message.trim(),
        organization: BUSINESS_TOPICS.includes(f.topic) ? f.organization.trim() : '',
        consent: f.consent, mayPublish: f.topic === 'feedback' && f.mayPublish, website: f.website, page: withAttribution(cityAsk ? '/contact?about=city' : '/contact').slice(0, 200),
      });
      setReference(r.reference);
      setMailed(!!r.confirmationSent);
      setState('sent');
    } catch (ex) {
      setState('idle');
      if (ex instanceof ApiError && ex.code === 'validation_error') setErrors({ ...ex.fieldErrors(), _: 'Please check the highlighted fields.' });
      else if (ex instanceof ApiError && ex.status === 429) setErrors({ _: 'You’ve sent a few messages in a row. Please wait a minute and try again.' });
      else if (ex instanceof ApiError && ex.code === 'network_error') setErrors({ _: 'We couldn’t reach Click. Check your connection and try again. Your message is still here.' });
      else setErrors({ _: `Something went wrong while sending. Please try again, or email us at ${CONTACT.email}.` });
    }
  }

  const reset = () => { setState('idle'); setReference(''); setTouched({}); setErrors({}); setF((x) => ({ ...x, message: '', consent: false, mayPublish: false })); };
  const fieldProps = (k: keyof Form) => ({
    id: `f-${k}`, 'aria-invalid': !!errors[k], 'aria-describedby': errors[k] ? `e-${k}` : undefined, onBlur: () => blur(k),
  });

  return (
    <>
      <PageHero eyebrow="Contact" title={<>Let’s talk.</>}
        lead="Questions, partnerships, careers or an idea for Click.: send us a message and the right person will reply by email." />
      <section className="section">
        <div className="container contact">
          <div id="contact-card" ref={card} className="contact__form-wrap">
            {state === 'sent' ? (
              <div className="sent" role="status">
                <span className="sent__check"><Icon name="check" size={34} /></span>
                <h2 className="h3">Message received</h2>
                <p>Thank you{f.name ? `, ${f.name.trim().split(' ')[0]}` : ''}. Your message is with the Click. team and we’ll reply to <strong>{f.email.trim()}</strong>.</p>
                <p className="sent__ref">Your reference <strong>{reference}</strong></p>
                {mailed && <p className="sent__mail"><Icon name="send" size={16} /> We’ve emailed you a copy with this reference. If you can’t see it, check your spam folder.</p>}
                <button type="button" className="cta cta--outline" onClick={reset}>Send another message</button>
              </div>
            ) : (
              <form className="form" onSubmit={submit} noValidate aria-describedby={errors._ ? 'form-error' : undefined}>
                <div className="form__head">
                  <h2 className="h3">Send us a message</h2>
                  <p className="muted">Fields marked <span aria-hidden="true">*</span><span className="sr-only">with an asterisk</span> are required.</p>
                </div>
                <div className="form__grid">
                  <Field id="name" label="Name" required error={errors.name}>
                    <input {...fieldProps('name')} value={f.name} onChange={(e) => set('name', e.target.value)} autoComplete="name" maxLength={120} required />
                  </Field>
                  <Field id="email" label="Email" required error={errors.email}>
                    <input {...fieldProps('email')} type="email" value={f.email} onChange={(e) => set('email', e.target.value)} autoComplete="email" inputMode="email" maxLength={254} required placeholder="you@example.com" />
                  </Field>
                  <Field id="phone" label="Phone" optional error={errors.phone}>
                    <input {...fieldProps('phone')} type="tel" value={f.phone} onChange={(e) => set('phone', e.target.value)} autoComplete="tel" inputMode="tel" maxLength={20} placeholder="98765 43210" />
                  </Field>
                  <Field id="topic" label="Type" required error={errors.topic}>
                    <div className="select">
                      <select {...fieldProps('topic')} value={f.topic} onChange={(e) => set('topic', e.target.value)} required>
                        <option value="" disabled>Choose a type</option>
                        {topics.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                      </select>
                      <Icon name="chevron" size={18} className="select__arrow" />
                    </div>
                  </Field>
                  {f.topic === 'customer' && (
                    <p className="hint-box fld--wide"><Icon name="help" size={18} /> About an order, ride or booking? <a href={CUSTOMER.help}><strong>Help & Support in the Click. app</strong></a> is fastest: it already knows what you ordered.</p>
                  )}
                  {BUSINESS_TOPICS.includes(f.topic) && (
                    <Field id="organization" label="Business name" optional wide>
                      <input {...fieldProps('organization')} value={f.organization} onChange={(e) => set('organization', e.target.value)} autoComplete="organization" maxLength={150} placeholder="e.g. your restaurant, shop or agency" />
                    </Field>
                  )}
                  <Field id="message" label="Message" required error={errors.message} wide hint={`${f.message.length} / ${MAX}`}>
                    <textarea {...fieldProps('message')} aria-describedby={errors.message ? 'e-message' : 'h-message'} rows={6} value={f.message}
                      onChange={(e) => set('message', e.target.value.slice(0, MAX))} required placeholder="How can we help?" />
                  </Field>
                </div>
                {/* Honeypot for bots: hidden from people and assistive technology. */}
                <div className="hp" aria-hidden="true"><label>Website<input tabIndex={-1} autoComplete="off" value={f.website} onChange={(e) => set('website', e.target.value)} /></label></div>
                <label className={`check ${errors.consent ? 'check--error' : ''}`}>
                  <input id="f-consent" type="checkbox" checked={f.consent} onChange={(e) => set('consent', e.target.checked)} aria-invalid={!!errors.consent} aria-describedby={errors.consent ? 'e-consent' : undefined} />
                  <span>I agree that Click. may use these details to reply to me, as described in the <Link to="/privacy">privacy policy</Link>.</span>
                </label>
                {errors.consent && <span id="e-consent" className="field-error">{errors.consent}</span>}
                {f.topic === 'feedback' && (
                  <label className="check">
                    <input id="f-publish" type="checkbox" checked={f.mayPublish} onChange={(e) => set('mayPublish', e.target.checked)} />
                    <span>Click. may show my words, first name and city under “Voices of Click.” on this website (optional; you can ask us to remove them at any time).</span>
                  </label>
                )}
                {errors._ && <p id="form-error" className="form-error" role="alert"><Icon name="alert" size={18} />{errors._}</p>}
                <button type="submit" className="cta cta--lg" disabled={state === 'sending'} aria-busy={state === 'sending'}>
                  {state === 'sending' ? <><span className="spinner" aria-hidden="true" /> Sending…</> : <>Send message <Icon name="send" size={18} /></>}
                </button>
              </form>
            )}
          </div>

          <aside className="contact__side" aria-label="Other ways to reach Click.">
            <div className="side-card">
              <h2 className="h4">Reach us directly</h2>
              <ul className="reach">
                <li><Icon name="send" size={20} /><div><strong>Email</strong><a href={`mailto:${CONTACT.email}`}>{CONTACT.email}</a></div></li>
                <li><Icon name="phone" size={20} /><div><strong>Phone</strong>{CONTACT.phone
                  ? <><a href={`tel:${CONTACT.phone.replace(/\s/g, '')}`}>{CONTACT.phone}</a>
                    <a href={`https://wa.me/${CONTACT.phone.replace(/\D/g, '')}`} target="_blank" rel="noopener noreferrer" className="reach__wa">Message on WhatsApp</a>
                    {CONTACT.hours && <small>{CONTACT.hours}</small>}</>
                  : <span>Our phone line opens soon. Email us meanwhile.</span>}</div></li>
                <li><Icon name="help" size={20} /><div><strong>Help with an order</strong><a href={CUSTOMER.help}>Help & Support in the Click. app</a></div></li>
              </ul>
              <SocialLinks note />
            </div>
            <div className="side-card">
              <h2 className="h4">See where Click. is</h2>
              <ul className="where">
                {CITIES.map((c) => <li key={c.name}><span className="where__dot" /><strong>{c.name}</strong><span>{c.region}</span></li>)}
              </ul>
              {CONTACT.address && <p className="where__addr"><Icon name="building" size={18} />{CONTACT.address}</p>}
              <Link to="/contact?topic=other&about=city" className="arrow-link">Want Click. in your city?<Icon name="right" size={16} /></Link>
            </div>
            <div className="side-card side-card--brand">
              <h2 className="h4">Partner with Click.</h2>
              <p>Run a business? Choose “Want to be a Partner” and we’ll get in touch, or sign up in the Partner app.</p>
              <Link to="/partners" className="arrow-link arrow-link--light">Learn more<Icon name="right" size={16} /></Link>
            </div>
            <p className="emergency"><Icon name="alert" size={18} /> In an emergency, call <a href="tel:112"><strong>112</strong></a>.</p>
          </aside>
        </div>
      </section>
    </>
  );
}

function Field({ id, label, error, hint, wide, required, optional, children }: {
  id: string; label: string; error?: string; hint?: string; wide?: boolean; required?: boolean; optional?: boolean; children: ReactNode;
}) {
  return (
    <div className={`fld ${error ? 'fld--error' : ''} ${wide ? 'fld--wide' : ''}`}>
      <label htmlFor={`f-${id}`} className="label">
        {label}{required && <span className="req" aria-hidden="true"> *</span>}{optional && <span className="opt"> (optional)</span>}
      </label>
      {children}
      {error ? <span id={`e-${id}`} className="field-error" role="alert">{error}</span> : hint ? <span id={`h-${id}`} className="field-hint field-hint--count">{hint}</span> : null}
    </div>
  );
}
