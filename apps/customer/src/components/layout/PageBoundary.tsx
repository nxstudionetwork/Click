import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Icon } from '../ui';
import { tr } from '../../i18n';

/** A lazy page file that no longer exists on the server (a new version was deployed while the app was open). */
const isStaleChunk = (e: unknown) => e instanceof Error && /dynamically imported module|Importing a module script failed|error loading dynamically|Failed to fetch dynamically/i.test(e.message);

/**
 * Catches a page that fails while rendering, so the header and navigation keep working and the customer can retry
 * or go home instead of seeing a blank screen. Keyed by path in the shell, so moving to another page resets it.
 */
export class PageBoundary extends Component<{ children: ReactNode }, { error: unknown }> {
  state: { error: unknown } = { error: null };

  static getDerivedStateFromError(error: unknown) { return { error }; }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error('Page failed to render', error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const stale = isStaleChunk(error);
    return (
      <div className="state state--error page-crash" role="alert">
        <span className="state__icon"><Icon name="alert" size={22} /></span>
        <h2>{tr('s.crash_title')}</h2>
        <p className="muted">{stale ? tr('s.crash_update') : tr('s.crash_body')}</p>
        <div className="row page-crash__actions">
          {stale
            ? <button type="button" className="btn btn--primary" onClick={() => window.location.reload()}>{tr('s.crash_reload')}</button>
            : <button type="button" className="btn btn--primary" onClick={() => this.setState({ error: null })}>{tr('common.retry')}</button>}
          <a href="/" className="btn btn--outline">{tr('s.crash_home')}</a>
        </div>
      </div>
    );
  }
}
