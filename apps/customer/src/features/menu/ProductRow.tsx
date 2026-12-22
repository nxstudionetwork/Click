import { tr } from '../../i18n';
import type { Product } from '@click/api';
import { Button, DietMark, QuantityStepper, SmartImage } from '../../components/ui';
import { formatMoney } from '../../lib/format';
import { isCustomisable } from './OptionPicker';

export interface ProductRowProps {
  product: Product;
  currency: string;
  quantity: number;
  canOrder: boolean;
  busy: boolean;
  onOpen: () => void;
  onAdd: () => void;
  onChangeQuantity: (next: number) => void;
}

export function ProductRow({ product, currency, quantity, canOrder, busy, onOpen, onAdd, onChangeQuantity }: ProductRowProps) {
  const orderable = canOrder && product.isAvailable;
  const custom = isCustomisable(product);
  return (
    <article
      className={`product ${product.isAvailable ? '' : 'product--unavailable'}`}
      onClick={product.isAvailable ? onOpen : undefined}
      aria-label={product.name}
    >
      <div className="product__body">
        <div className="row">
          <DietMark dietary={product.dietary} />
          {product.isFeatured && <span className="badge badge--brand">{tr('hp.popular')}</span>}
        </div>
        <h3 style={{ fontSize: 'var(--fs-md)' }}>{product.name}</h3>
        <strong>{formatMoney(product.price, currency)}</strong>
        {product.description && <p>{product.description}</p>}
        {!product.isAvailable && <span className="badge badge--warning" style={{ alignSelf: 'flex-start' }}>{tr('s.sold_out')}</span>}
        {custom && product.isAvailable && <span className="product__custom">Customisable{quantity > 0 ? ` · ${quantity} in cart` : ''}</span>}
      </div>
      <div className="product__media">
        <SmartImage src={product.imageUrl} alt={product.name} />
        {orderable && (
          <div className="product__action" onClick={(e) => e.stopPropagation()}>
            {custom ? (
              <Button size="sm" onClick={onOpen} disabled={busy} aria-label={tr('s.c_customise_add', { name: product.name })}>{tr('s.c_add_plus')}</Button>
            ) : quantity > 0 ? (
              <QuantityStepper value={quantity} onChange={onChangeQuantity} busy={busy} label={product.name} />
            ) : (
              <Button size="sm" onClick={onAdd} disabled={busy} aria-label={tr('s.c_add_name', { name: product.name })}>{tr('s.c_add')}</Button>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
