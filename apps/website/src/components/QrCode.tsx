import { useEffect, useState } from 'react';

/** A QR code (SVG) for a URL, generated in the browser. */
export function QrCode({ value, label }: { value: string; label: string }) {
  const [svg, setSvg] = useState('');
  useEffect(() => {
    let live = true;
    void import('qrcode').then((QR) => QR.toString(value, { type: 'svg', margin: 1, errorCorrectionLevel: 'M', color: { dark: '#0b1f44', light: '#ffffff' } }))
      .then((s) => { if (live) setSvg(s); }).catch(() => undefined);
    return () => { live = false; };
  }, [value]);
  return <div className="qr" role="img" aria-label={label} dangerouslySetInnerHTML={svg ? { __html: svg } : undefined} />;
}
