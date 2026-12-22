import { tr } from '../../i18n';
import { useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { api } from '../../lib/api';
import { Icon, Sheet } from '../ui';
import { BuddyMark } from './BuddyMark';

/**
 * The header Buddy icon. It never jumps straight into a chat: it offers the two Buddy experiences, which share the
 * same intelligence, conversations and action layer —
 *   MAN  the visual, conversational workspace (/buddy)
 *   GO   voice first, hands-free (/buddy/go)
 */
export function BuddySelector() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const { status } = useAuth();
  const authed = status === 'authenticated';
  const go = (mode: 'man' | 'go') => {
    if (authed) api.buddy.track(mode === 'man' ? 'mode_man' : 'mode_go');
    setOpen(false);
    navigate(mode === 'man' ? '/buddy' : '/buddy/go');
  };
  return (
    <>
      <button className="icon-btn buddy-btn" aria-label={tr('s.buddy_your_click_assistant')} aria-haspopup="dialog"
        onClick={() => { setOpen(true); if (authed) api.buddy.track('opened'); }}>
        <BuddyMark size={34} />
      </button>
      {/* Portalled: the header's backdrop blur would otherwise trap a fixed-position sheet inside the header. */}
      {createPortal(<Sheet open={open} onClose={() => setOpen(false)} label={tr('s.choose_buddy')} variant="full">
        <div className="bd-choose" data-theme="buddy">
          <div className="bd-choose__head">
            <BuddyMark size={44} />
            <div><h2>Buddy</h2><span className="small bd-muted">{tr('s.your_click_intelligence_choose_how_t')}</span></div>
            <button type="button" className="bd-icon" aria-label={tr('common.close')} onClick={() => setOpen(false)}><Icon name="close" size={18} /></button>
          </div>
          <div className="bd-modes">
            <button type="button" className="bd-mode bd-mode--man" onClick={() => go('man')}>
              <span className="bd-mode__icon"><BuddyMark size={34} /></span>
              <span className="bd-mode__name">Man</span>
              <span className="bd-mode__desc">{tr('s.talk_ask_search_plan_and_control_cli')}</span>
              <span className="bd-mode__go small">{tr('s.open_workspace')} <Icon name="right" size={12} /></span>
            </button>
            <button type="button" className="bd-mode bd-mode--go" onClick={() => go('go')}>
              <span className="bd-mode__icon"><Icon name="mic" size={26} /></span>
              <span className="bd-mode__name">{tr('s.go')}</span>
              <span className="bd-mode__desc">{tr('s.just_speak_tell_click_what_you_need')}</span>
              <span className="bd-mode__go small">{tr('s.start_talking')} <Icon name="right" size={12} /></span>
            </button>
          </div>
          <p className="small bd-muted bd-choose__note"><Icon name="shield" size={12} /> {tr('s.buddy_asks_before_anything_important')}</p>
        </div>
      </Sheet>, document.body)}
    </>
  );
}
