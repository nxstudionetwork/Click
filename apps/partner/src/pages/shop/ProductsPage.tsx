import { useEffect, useRef, useState } from 'react';
import { Button, Icon, Skeleton, useToast } from '@click/ui';
import type { ShopProduct, PartnerShopProductDetail } from '@click/api';
import { AppShell } from '../../components/AppShell';
import { Empty } from '../../features/home/sections';
import { useShopHistory, useShopMutation, useShopProduct, useShopProducts } from '../../features/shop/queries';
import { api } from '../../lib/api';
import { apiMessage, fieldErrors } from '../../lib/format';
import { formatMoney } from '../../lib/money';

const STATE: Record<ShopProduct['state'], [string, string]> = { ok: ['success', 'In stock'], low: ['urgent', 'Low stock'], out: ['urgent', 'Out of stock'],
  untracked: ['info', 'Stock not tracked'], off: ['muted', 'Unavailable'], hidden: ['muted', 'Hidden'] };
const inDays = (n: number) => { const d = new Date(Date.now() + n * 86_400_000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

function Field({ label, value, onChange, error, mode, type = 'text' }: { label: string; value: string; onChange: (v: string) => void; error?: string; mode?: 'decimal' | 'numeric'; type?: string }) {
  return (
    <label className="field"><span className="field__label">{label}</span>
      <input className="field__input" type={type} inputMode={mode} value={value} onChange={(e) => onChange(e.target.value)} />
      {error && <span className="field__error">{error}</span>}</label>
  );
}

function NewProduct({ onDone, onCreated }: { onDone: () => void; onCreated: (id: string) => void }) {
  const toast = useToast();
  const save = useShopMutation((body: Record<string, unknown>) => api.shop.createProduct(body));
  const [f, setF] = useState({ name: '', brand: '', unit: '', price: '', mrp: '', stock: '', barcode: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: keyof typeof f) => (v: string) => setF((x) => ({ ...x, [k]: v }));
  return (
    <form className="mod editor" noValidate onSubmit={(e) => {
      e.preventDefault(); setErrors({});
      save.mutate(f, { onSuccess: (p) => { toast('Product added'); onCreated((p as PartnerShopProductDetail).id); },
        onError: (err) => { setErrors(fieldErrors(err)); toast(apiMessage(err), 'error'); } });
    }}>
      <h2 className="mod__title">Add a product</h2>
      <div className="editor__grid">
        <Field label="Product name" value={f.name} onChange={set('name')} error={errors.name} />
        <Field label="Brand" value={f.brand} onChange={set('brand')} />
        <Field label="Pack / size, e.g. 1 L, Pack of 6" value={f.unit} onChange={set('unit')} />
        <Field label="Barcode (optional)" value={f.barcode} onChange={set('barcode')} error={errors.barcode} mode="numeric" />
        <Field label="Selling price (₹)" value={f.price} onChange={set('price')} error={errors.price} mode="decimal" />
        <Field label="MRP (₹, optional)" value={f.mrp} onChange={set('mrp')} error={errors.mrp} mode="decimal" />
        <Field label="Stock (units, empty = not tracked)" value={f.stock} onChange={set('stock')} error={errors.stock} mode="numeric" />
      </div>
      <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onDone}>Cancel</button>
        <Button type="submit" loading={save.isPending}>Add product</Button></div>
    </form>
  );
}

function ProductPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useShopProduct(id);
  const history = useShopHistory();
  const toast = useToast();
  const ref = useRef<HTMLDialogElement>(null);
  const update = useShopMutation((body: Record<string, unknown>) => api.shop.updateProduct(id, body));
  const stock = useShopMutation((body: { change: number; reason: string; note?: string }) => api.shop.adjustStock(id, body));
  const variant = useShopMutation(({ vid, ...body }: { vid?: string } & Record<string, unknown>) => (vid ? api.shop.updateVariant(id, vid, body) : api.shop.addVariant(id, body)));
  const photo = useShopMutation((file: File) => api.shop.addPhoto(id, file));
  const removePhoto = useShopMutation((imageId: string) => api.shop.removePhoto(id, imageId));
  const deal = useShopMutation((body: { percentOff?: number; endsAt?: string; kind?: string; dealId?: string }) => api.shop.deal(id, body));
  const [f, setF] = useState<Record<string, string>>({});
  const [s, setS] = useState({ change: '', reason: 'received', note: '' });
  const [v, setV] = useState({ name: 'Size', value: '', price: '', stock: '' });
  const [dl, setDl] = useState({ percentOff: '15', end: inDays(7), kind: 'limited' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal?.(); }, []);
  const d = q.data;
  useEffect(() => { if (d) setF({ name: d.name, brand: d.brand, unit: d.unit, price: d.price, mrp: d.mrp ?? '', barcode: d.barcode, description: d.description,
    returnDays: d.returnDays === null ? '' : String(d.returnDays), warranty: d.warranty }); }, [d]);
  const fail = (e: unknown) => { setErrors(fieldErrors(e)); toast(apiMessage(e), 'error'); };

  return (
    <dialog ref={ref} className="dialog dialog--wide" aria-labelledby="pp-t" onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className="dialog__body">
        {q.isPending || !d ? <Skeleton height={300} radius={16} /> : (
          <>
            <div className="spread"><h2 id="pp-t">{d.name}</h2><span className={`tag tag--${STATE[d.state][0]}`}>{STATE[d.state][1]}</span></div>
            {d.grocery && <p className="small muted">Listed from Click’s grocery catalogue: you set price, MRP, stock and availability; product details are Click’s.</p>}
            <form className="editor" noValidate onSubmit={(e) => { e.preventDefault(); setErrors({}); update.mutate(f, { onSuccess: () => toast('Saved. Customers see it now.'), onError: fail }); }}>
              <div className="editor__grid">
                {!d.grocery && <Field label="Name" value={f.name ?? ''} onChange={(x) => setF((y) => ({ ...y, name: x }))} error={errors.name} />}
                {!d.grocery && <Field label="Brand" value={f.brand ?? ''} onChange={(x) => setF((y) => ({ ...y, brand: x }))} />}
                {!d.grocery && <Field label="Pack / size" value={f.unit ?? ''} onChange={(x) => setF((y) => ({ ...y, unit: x }))} />}
                <Field label="Selling price (₹)" value={f.price ?? ''} onChange={(x) => setF((y) => ({ ...y, price: x }))} error={errors.price} mode="decimal" />
                <Field label="MRP (₹)" value={f.mrp ?? ''} onChange={(x) => setF((y) => ({ ...y, mrp: x }))} error={errors.mrp} mode="decimal" />
                {!d.grocery && <Field label="Returns (days, empty = no returns)" value={f.returnDays ?? ''} onChange={(x) => setF((y) => ({ ...y, returnDays: x }))} error={errors.returnDays} mode="numeric" />}
                {!d.grocery && <Field label="Warranty" value={f.warranty ?? ''} onChange={(x) => setF((y) => ({ ...y, warranty: x }))} />}
                {!d.grocery && <Field label="Barcode" value={f.barcode ?? ''} onChange={(x) => setF((y) => ({ ...y, barcode: x }))} error={errors.barcode} mode="numeric" />}
              </div>
              {!d.grocery && <label className="field"><span className="field__label">Description</span>
                <textarea className="field__input" rows={3} value={f.description ?? ''} onChange={(e) => setF((y) => ({ ...y, description: e.target.value }))} /></label>}
              <div className="work__actions">
                <Button type="submit" size="sm" loading={update.isPending}>Save details</Button>
                <Button type="button" size="sm" variant="outline" onClick={() => update.mutate({ isActive: !d.isActive }, { onError: fail })}>{d.isActive ? 'Hide from customers' : 'Show to customers'}</Button>
              </div>
            </form>

            <section className="editor rate-form">
              <strong>Stock: {d.stock ?? 'not tracked'}</strong>
              <div className="editor__grid">
                <label className="field"><span className="field__label">Reason</span>
                  <select className="field__input" value={s.reason} onChange={(e) => setS((x) => ({ ...x, reason: e.target.value }))}>
                    {(history.data?.reasons ?? []).map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}</select></label>
                <Field label={['damaged', 'expired'].includes(s.reason) ? 'Units to remove' : 'Units (− to remove)'} value={s.change} onChange={(x) => setS((y) => ({ ...y, change: x }))} error={errors.change} mode="numeric" />
                <Field label="Note (optional)" value={s.note} onChange={(x) => setS((y) => ({ ...y, note: x }))} />
              </div>
              <Button size="sm" variant="outline" disabled={!s.change} loading={stock.isPending} onClick={() => {
                const n = Math.abs(Number(s.change)) * (['damaged', 'expired'].includes(s.reason) || s.change.trim().startsWith('-') ? -1 : 1);
                setErrors({}); stock.mutate({ change: n, reason: s.reason, note: s.note || undefined }, { onSuccess: () => { toast('Stock updated'); setS((x) => ({ ...x, change: '', note: '' })); }, onError: fail });
              }}>Update stock</Button>
            </section>

            {!d.grocery && (
              <section className="editor">
                <strong>Photos</strong>
                <div className="img-pick">
                  {d.images.map((i) => (
                    <span key={i.id} className="shop-thumb"><img src={i.src} alt={i.alt} />
                      <button type="button" className="icon-btn icon-btn--sm" aria-label="Remove photo" onClick={() => removePhoto.mutate(i.id, { onError: fail })}><Icon name="close" size={12} /></button></span>
                  ))}
                  {d.images.length < 8 && <label className="btn btn--outline btn--sm"><Icon name="camera" size={14} /> {photo.isPending ? 'Uploading…' : 'Add photo'}
                    <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" className="visually-hidden" disabled={photo.isPending}
                      onChange={(e) => { const file = e.target.files?.[0]; if (file) photo.mutate(file, { onSuccess: () => toast('Photo added'), onError: fail }); if (fileRef.current) fileRef.current.value = ''; }} /></label>}
                </div>
              </section>
            )}

            {!d.grocery && (
              <section className="editor">
                <strong>Variants</strong>
                {d.variants.length > 0 && (
                  <ul className="txn">{d.variants.map((x) => (
                    <li key={x.id}><span><strong>{x.options.map((o) => `${o.name}: ${o.value}`).join(' · ')}</strong>
                      <span className="small muted"> · {formatMoney(x.price)} · stock {x.stock ?? '—'}</span></span>
                      <label className="switch"><input type="checkbox" role="switch" aria-label={`${x.options.map((o) => o.value).join(' ')} on sale`} checked={x.isActive}
                        onChange={() => variant.mutate({ vid: x.id, isActive: !x.isActive }, { onError: fail })} /><span className="switch__track" aria-hidden="true" /></label></li>))}</ul>
                )}
                <div className="editor__grid">
                  <Field label="Option" value={v.name} onChange={(x) => setV((y) => ({ ...y, name: x }))} />
                  <Field label="Value, e.g. M or Black" value={v.value} onChange={(x) => setV((y) => ({ ...y, value: x }))} error={errors.options} />
                  <Field label="Price (₹)" value={v.price} onChange={(x) => setV((y) => ({ ...y, price: x }))} mode="decimal" />
                  <Field label="Stock" value={v.stock} onChange={(x) => setV((y) => ({ ...y, stock: x }))} mode="numeric" />
                </div>
                <Button size="sm" variant="outline" disabled={!v.value || !v.price} loading={variant.isPending} onClick={() => {
                  setErrors({}); variant.mutate({ options: [{ name: v.name, value: v.value }], price: v.price, stock: v.stock }, { onSuccess: () => { toast('Variant added'); setV((y) => ({ ...y, value: '', stock: '' })); }, onError: fail });
                }}>Add variant</Button>
              </section>
            )}

            <section className="editor">
              <strong>Deal</strong>
              {d.deal ? (
                <p className="small">{d.deal.percentOff}% off · {d.deal.kind} · until {new Date(d.deal.endsAt).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}
                  {' '}<button type="button" className="btn btn--ghost btn--sm" onClick={() => deal.mutate({ dealId: d.deal!.id }, { onSuccess: () => toast('Deal ended'), onError: fail })}>End deal</button></p>
              ) : (
                <div className="search-row">
                  <input className="field__input" inputMode="numeric" aria-label="Percent off" value={dl.percentOff} onChange={(e) => setDl((x) => ({ ...x, percentOff: e.target.value }))} style={{ maxWidth: 90 }} />
                  <span className="small">% off until</span>
                  <input type="date" className="field__input search-row__date" aria-label="Deal ends" value={dl.end} onChange={(e) => setDl((x) => ({ ...x, end: e.target.value }))} />
                  <select className="field__input" aria-label="Deal type" value={dl.kind} onChange={(e) => setDl((x) => ({ ...x, kind: e.target.value }))} style={{ maxWidth: 170 }}>
                    <option value="limited">Limited-time deal</option><option value="flash">Flash deal</option><option value="price_drop">Price drop</option></select>
                  <Button size="sm" variant="outline" loading={deal.isPending} onClick={() => { setErrors({}); deal.mutate({ percentOff: Number(dl.percentOff), endsAt: `${dl.end}T23:59:00`, kind: dl.kind }, { onSuccess: () => toast('Deal live'), onError: fail }); }}>Start deal</Button>
                </div>
              )}
              {(errors.percentOff || errors.endsAt) && <span className="field__error">{errors.percentOff || errors.endsAt}</span>}
            </section>
            <div className="dialog__actions"><button type="button" className="btn btn--ghost" onClick={onClose}>Close</button></div>
          </>
        )}
      </div>
    </dialog>
  );
}

/** Products customers can buy: price vs MRP, stock, availability, variants, photos and deals. */
export function ProductsPage() {
  const [view, setView] = useState('all');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const res = useShopProducts({ view, q, page });
  const toast = useToast();
  const toggle = useShopMutation((p: ShopProduct) => api.shop.updateProduct(p.id, { isAvailable: !p.isAvailable }));
  const d = res.data;
  return (
    <AppShell>
      <div className="page page--wide">
        <div className="page__head spread"><div><h1>Products</h1><p className="muted small">{d ? `${d.store.name} · ` : ''}What customers can buy from you. Orders deduct stock automatically.</p></div>
          {!adding && d?.store.type !== 'grocery' && <Button size="sm" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> Product</Button>}</div>
        {adding && <NewProduct onDone={() => setAdding(false)} onCreated={(id) => { setAdding(false); setOpen(id); }} />}
        <div className="seg seg--wrap" role="tablist" aria-label="Filter products">
          {(d?.views ?? []).map((v) => <button key={v.key} type="button" role="tab" aria-selected={view === v.key} className={`seg__btn ${view === v.key ? 'is-active' : ''}`} onClick={() => { setView(v.key); setPage(1); }}>{v.label} · {v.count}</button>)}
        </div>
        <div className="search-row"><input className="field__input" type="search" placeholder="Search name, brand or barcode" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        {res.isPending ? <Skeleton height={220} radius={20} /> : res.isError ? (
          <div className="dash__error" role="alert"><p className="muted">{apiMessage(res.error)}</p><Button onClick={() => void res.refetch()}>Try again</Button></div>
        ) : d!.results.length === 0 ? <Empty icon="bag" title="No products here." message={q ? 'Nothing matches your search.' : 'Add the products you sell, with price and stock.'} /> : (
          <section className="mod"><ul className="mlist">{d!.results.map((p) => (
            <li key={p.id} className={`mitem ${p.isAvailable && p.isActive ? '' : 'mitem--off'}`}>
              <button type="button" className="mitem__main shop-row" onClick={() => setOpen(p.id)} aria-label={`Open ${p.name}`}>
                {p.image ? <img className="shop-row__img" src={p.image} alt="" loading="lazy" /> : <span className="shop-row__img" aria-hidden="true"><Icon name="bag" size={18} /></span>}
                <span className="mitem__text">
                  <span className="mitem__name">{p.name}<span className={`tag tag--${STATE[p.state][0]}`}>{STATE[p.state][1]}</span>{p.deal && <span className="tag tag--success">{p.deal.percentOff}% off</span>}</span>
                  <span className="small muted">{[p.brand, p.unit, p.category].filter(Boolean).join(' · ')} · {formatMoney(p.price, true)}{p.mrp ? ` (MRP ${formatMoney(p.mrp, true)})` : ''} · stock {p.stock ?? '—'}{p.variants ? ` · ${p.variants} variants` : ''} · {p.unitsSold} sold</span>
                </span>
              </button>
              <label className="switch"><input type="checkbox" role="switch" aria-label={`${p.name} available to order`} checked={p.isAvailable}
                onChange={() => toggle.mutate(p, { onError: (e) => toast(apiMessage(e), 'error') })} /><span className="switch__track" aria-hidden="true" /></label>
            </li>))}</ul></section>
        )}
        {d && (page > 1 || d.hasMore) && <div className="pager"><Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage((x) => x - 1)}>Previous</Button>
          <span className="small muted">Page {page} · {d.total} products</span><Button size="sm" variant="outline" disabled={!d.hasMore} onClick={() => setPage((x) => x + 1)}>Next</Button></div>}
        {open && <ProductPanel id={open} onClose={() => setOpen(null)} />}
      </div>
    </AppShell>
  );
}
