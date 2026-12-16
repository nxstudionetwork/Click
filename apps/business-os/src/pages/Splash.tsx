import { ClickMark } from '@click/ui';

export function Splash({ status }: { status: string }) {
  return (
    <div className="splash" role="status" aria-live="polite">
      <div className="splash__inner">
        <ClickMark size={56} />
        <div className="splash__word">click</div>
        <div className="splash__sub">Business OS</div>
        <div className="splash__bar" aria-hidden="true"><span /></div>
        <div className="splash__status">{status}</div>
      </div>
    </div>
  );
}
