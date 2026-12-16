import { ErrorState as BaseErrorState } from '@click/ui';
import { useT } from '../../i18n';

/**
 * The shared error screen in the customer's language. A lost connection gets a translated message; a message the
 * server sent (already a precise, customer-facing sentence) is shown as is.
 */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const t = useT();
  const code = (error as { code?: string } | null)?.code;
  const message = code === 'network_error' ? t('err.network') : error instanceof Error ? undefined : t('err.generic');
  return <BaseErrorState error={error} onRetry={onRetry} title={t('err.loadTitle')} retryLabel={t('common.retry')} message={message} />;
}
