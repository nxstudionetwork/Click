import { useEffect, useRef, useState } from 'react';
import type { Map as MLMap, Marker } from 'maplibre-gl';
import type { WorkItem } from '@click/api';

/**
 * Trip map for drivers and delivery partners: pickup (A), drop (B) and the partner's own position, on the same open map
 * as the customer app (MapLibre GL + OpenFreeMap vector tiles; no key, no Google services). Production can point
 * VITE_MAP_STYLE_URL at its own style. The line between A and B is a dashed preview, never presented as the road route —
 * "Navigate" opens turn-by-turn directions in the partner's own maps app. The partner's position is only read on this
 * device to show the blue dot; sharing it with Click is the separate "Share my location" switch on Home.
 */
const STYLE = import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/liberty';
type Trip = NonNullable<WorkItem['trip']>;

function webgl(): boolean {
  try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch { return false; }
}

function pin(kind: 'a' | 'b' | 'me', title: string) {
  const el = document.createElement('div');
  el.className = `tmap-pin tmap-pin--${kind}`;
  el.title = title;
  el.setAttribute('aria-hidden', 'true');
  el.textContent = kind === 'a' ? 'A' : kind === 'b' ? 'B' : '';
  return el;
}

export default function TripMap({ trip, headingTo }: { trip: Trip; headingTo?: 'pickup' | 'drop' }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const me = useRef<Marker | null>(null);
  const [failed, setFailed] = useState(false);
  const { pickup, drop } = trip;

  useEffect(() => {
    if (!el.current || map.current) return;
    if (!webgl()) { setFailed(true); return; }
    let cancelled = false;
    let watch: number | null = null;
    let ro: ResizeObserver | null = null;
    void Promise.all([import('maplibre-gl'), import('maplibre-gl/dist/maplibre-gl.css')]).then(([ml]) => {
      if (cancelled || !el.current) return;
      const m = new ml.Map({ container: el.current, style: STYLE, center: [pickup.lng, pickup.lat], zoom: 13, attributionControl: { compact: true }, dragRotate: false });
      map.current = m;
      m.addControl(new ml.NavigationControl({ showCompass: false }), 'top-right');
      m.on('styleimagemissing', (e) => { if (!m.hasImage(e.id)) m.addImage(e.id, { width: 1, height: 1, data: new Uint8Array(4) }); });
      m.on('error', (e) => { if (String(e?.error?.message ?? '').includes('style')) setFailed(true); });
      new ml.Marker({ element: pin('a', `Pickup: ${pickup.label}`) }).setLngLat([pickup.lng, pickup.lat]).addTo(m);
      new ml.Marker({ element: pin('b', `Drop: ${drop.label}`) }).setLngLat([drop.lng, drop.lat]).addTo(m);
      m.on('load', () => {
        m.addSource('tmap-line', { type: 'geojson', data: { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [[pickup.lng, pickup.lat], [drop.lng, drop.lat]] } } });
        m.addLayer({ id: 'tmap-line', type: 'line', source: 'tmap-line', layout: { 'line-cap': 'round' }, paint: { 'line-color': '#2f3cff', 'line-width': 3, 'line-dasharray': [0.6, 2] } });
      });
      const b = new ml.LngLatBounds([pickup.lng, pickup.lat], [pickup.lng, pickup.lat]).extend([drop.lng, drop.lat]);
      m.fitBounds(b, { padding: 48, maxZoom: 15, duration: 0 });
      ro = new ResizeObserver(() => m.resize());
      ro.observe(el.current);
      if ('geolocation' in navigator) {
        watch = navigator.geolocation.watchPosition((p) => {
          const at: [number, number] = [p.coords.longitude, p.coords.latitude];
          if (!me.current) me.current = new ml.Marker({ element: pin('me', 'You') }).setLngLat(at).addTo(m);
          else me.current.setLngLat(at);
        }, () => undefined, { enableHighAccuracy: true, maximumAge: 10_000, timeout: 20_000 });
      }
    }).catch(() => setFailed(true));
    return () => {
      cancelled = true;
      if (watch !== null) navigator.geolocation.clearWatch(watch);
      ro?.disconnect();
      map.current?.remove();
      map.current = null;
      me.current = null;
    };
  }, [pickup.lat, pickup.lng, drop.lat, drop.lng, pickup.label, drop.label]);

  if (failed) return null; // The pickup and drop stay listed in the card; Navigate still works.
  return (
    <figure className="tmap">
      <div ref={el} className="tmap__canvas" role="img" aria-label={`Map from ${pickup.label} to ${drop.label}`} />
      {headingTo && <figcaption className="tmap__cap small">{headingTo === 'pickup' ? `Heading to pickup · ${pickup.label}` : `Heading to drop · ${drop.label}`}</figcaption>}
    </figure>
  );
}
