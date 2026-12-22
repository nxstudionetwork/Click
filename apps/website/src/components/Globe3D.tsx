import { useEffect, useRef, useState } from 'react';
import { CITIES } from '../content/site';

const RAD = Math.PI / 180;
const DOTS = 1100;
/** Where the globe faces by default: India. */
const HOME = { lat: 22, lon: 79 };

type P = { lat: number; lon: number };

/** A simplified outline of India ([lon, lat]), enough to recognise the country on a small globe. */
const INDIA: [number, number][] = [[68.2, 23.7], [68.8, 22.3], [70.5, 20.8], [72.6, 21.2], [72.8, 19.0], [73.4, 16.0], [74.4, 14.0], [74.9, 12.8], [75.8, 11.0],
  [76.5, 9.0], [77.5, 8.1], [78.2, 8.9], [79.3, 10.3], [79.9, 11.5], [80.3, 13.4], [80.2, 15.2], [81.3, 16.4], [82.4, 17.0], [84.1, 18.3], [85.4, 19.6],
  [86.9, 20.8], [87.1, 21.6], [88.6, 21.8], [89.0, 22.0], [88.7, 24.2], [88.1, 24.9], [88.4, 26.4], [89.8, 26.0], [92.0, 25.2], [92.5, 24.0], [93.3, 23.9],
  [94.2, 25.3], [95.2, 26.5], [96.0, 27.4], [97.3, 27.9], [96.1, 28.3], [94.6, 29.2], [92.5, 27.8], [91.6, 27.8], [89.6, 26.8], [88.1, 27.9], [88.0, 26.4],
  [85.8, 27.4], [83.3, 27.4], [80.9, 28.6], [80.1, 30.2], [78.9, 31.3], [78.8, 32.5], [77.8, 35.4], [76.2, 35.8], [74.4, 34.8], [73.8, 34.3], [74.3, 32.9],
  [75.3, 32.3], [74.6, 31.1], [73.9, 30.4], [73.4, 29.9], [72.8, 28.9], [70.6, 27.9], [69.5, 26.7], [70.2, 26.0], [71.0, 24.4], [68.8, 24.3]];
const inIndia = (lon: number, lat: number) => {
  let inside = false;
  for (let i = 0, j = INDIA.length - 1; i < INDIA.length; j = i++) {
    const [xi, yi] = INDIA[i]!, [xj, yj] = INDIA[j]!;
    if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
};
const INDIA_DOTS: P[] = [];
for (let lat = 7; lat <= 36; lat += 0.85) for (let lon = 68; lon <= 97.5; lon += 0.85) if (inIndia(lon, lat)) INDIA_DOTS.push({ lat, lon });
const fib = (n: number): P[] => Array.from({ length: n }, (_, i) => {
  const y = 1 - (2 * (i + 0.5)) / n;
  return { lat: Math.asin(y) / RAD, lon: ((i * 137.508) % 360) - 180 };
});

/** Orthographic projection of a point for a view centred on (lat0, lon0). z > 0 faces the viewer. */
function project(p: P, lat0: number, lon0: number) {
  const la = p.lat * RAD, dl = (p.lon - lon0) * RAD, l0 = lat0 * RAD;
  return {
    x: Math.cos(la) * Math.sin(dl),
    y: Math.cos(l0) * Math.sin(la) - Math.sin(l0) * Math.cos(la) * Math.cos(dl),
    z: Math.sin(l0) * Math.sin(la) + Math.cos(l0) * Math.cos(la) * Math.cos(dl),
  };
}

/** A point part-way along the great circle between a and b. */
function slerp(a: P, b: P, t: number): P {
  const v = (p: P): [number, number, number] => [Math.cos(p.lat * RAD) * Math.cos(p.lon * RAD), Math.cos(p.lat * RAD) * Math.sin(p.lon * RAD), Math.sin(p.lat * RAD)];
  const [ax, ay, az] = v(a), [bx, by, bz] = v(b);
  const d = Math.acos(Math.min(1, ax * bx + ay * by + az * bz)) || 1e-6;
  const s1 = Math.sin((1 - t) * d) / Math.sin(d), s2 = Math.sin(t * d) / Math.sin(d);
  const x = s1 * ax + s2 * bx, y = s1 * ay + s2 * by, z = s1 * az + s2 * bz;
  return { lat: Math.atan2(z, Math.hypot(x, y)) / RAD, lon: Math.atan2(y, x) / RAD };
}

/**
 * An interactive 3D globe (canvas, no libraries): a dotted Earth facing India with every live city marked and
 * connected. It sways gently, can be dragged to spin, eases back to India, pauses when off screen and stays still
 * for people who prefer reduced motion. Cities come from content/site.ts, so a new city appears here automatically.
 */
export function Globe3D({ className = '' }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const zoomBy = useRef<(f: number | 'reset') => void>(() => undefined);
  const [zoomPct, setZoomPct] = useState(100);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx) return;
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const dots = fib(DOTS);
    const cities = CITIES.filter((c) => c.lat != null && c.lon != null).map((c) => ({ name: c.name, lat: c.lat!, lon: c.lon! }));
    let w = 0, h = 0, dpr = 1, raf = 0, visible = true, t0 = performance.now();
    let drag: { x: number; y: number; lon: number; lat: number } | null = null;
    let lon0 = HOME.lon, lat0 = HOME.lat, offLon = 0, offLat = 0;
    // Zoom: 1 shows the whole Earth; it eases towards `target`. On first view it flies in from space to India.
    const MIN = 0.8, MAX = 3.4, CLOSE = 1.9;
    let zoom = still ? CLOSE : 0.8, target = CLOSE, intro = !still;
    const clamp = (z: number) => Math.max(MIN, Math.min(MAX, z));
    const report = () => setZoomPct(Math.round(target * 100));
    zoomBy.current = (f) => {
      intro = false;
      target = f === 'reset' ? CLOSE : clamp(target * f);
      report();
      if (still) { zoom = target; draw(performance.now()); } else start();
    };

    const size = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = canvas.clientWidth; h = canvas.clientHeight;
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const draw = (now: number) => {
      const t = (now - t0) / 1000;
      if (!drag) { offLon *= 0.94; offLat *= 0.94; }
      zoom += (target - zoom) * (intro ? 0.035 : 0.12);
      if (Math.abs(target - zoom) < 0.002) { zoom = target; intro = false; }
      lon0 = HOME.lon + (still ? 0 : Math.sin(t * 0.25) * (18 / zoom)) + offLon;
      lat0 = Math.max(-60, Math.min(60, HOME.lat + offLat));
      const R = Math.min(w, h) * 0.42 * zoom, cx = w / 2, cy = h / 2;
      ctx.clearRect(0, 0, w, h);

      // Atmosphere and body.
      const halo = ctx.createRadialGradient(cx, cy, R * 0.9, cx, cy, R * 1.22);
      halo.addColorStop(0, 'rgba(79,107,255,0.35)'); halo.addColorStop(1, 'rgba(79,107,255,0)');
      ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(cx, cy, R * 1.22, 0, Math.PI * 2); ctx.fill();
      const body = ctx.createRadialGradient(cx - R * 0.35, cy - R * 0.4, R * 0.1, cx, cy, R);
      body.addColorStop(0, '#26339a'); body.addColorStop(0.6, '#121a55'); body.addColorStop(1, '#0a0f33');
      ctx.fillStyle = body; ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.fill();

      // Graticule (every 30°).
      ctx.lineWidth = 0.7;
      for (let lat = -60; lat <= 60; lat += 30) line(Array.from({ length: 73 }, (_, i) => ({ lat, lon: i * 5 - 180 })), 'rgba(148,170,255,0.10)');
      for (let lon = -180; lon < 180; lon += 30) line(Array.from({ length: 37 }, (_, i) => ({ lat: i * 5 - 90, lon })), 'rgba(148,170,255,0.10)');

      // Dots, brighter and larger as they face the viewer.
      for (const d of dots) {
        const p = project(d, lat0, lon0);
        if (p.z <= 0) continue;
        ctx.fillStyle = `rgba(169,184,255,${0.15 + p.z * 0.55})`;
        ctx.beginPath(); ctx.arc(cx + p.x * R, cy - p.y * R, 0.6 + p.z * 1.1, 0, Math.PI * 2); ctx.fill();
      }

      // India: a soft fill, its outline, and denser bright dots.
      ctx.beginPath();
      let first = true, any = false;
      for (const [lon, lat] of INDIA) {
        const p = project({ lat, lon }, lat0, lon0);
        if (p.z <= 0) continue;
        any = true;
        const x = cx + p.x * R, y = cy - p.y * R;
        if (first) { ctx.moveTo(x, y); first = false; } else ctx.lineTo(x, y);
      }
      if (any) {
        ctx.closePath();
        ctx.fillStyle = 'rgba(79,107,255,0.28)'; ctx.fill();
        ctx.strokeStyle = 'rgba(169,184,255,0.55)'; ctx.lineWidth = 1; ctx.stroke();
      }
      for (const d of INDIA_DOTS) {
        const p = project(d, lat0, lon0);
        if (p.z <= 0) continue;
        ctx.fillStyle = `rgba(125,211,252,${0.35 + p.z * 0.6})`;
        ctx.beginPath(); ctx.arc(cx + p.x * R, cy - p.y * R, 0.7 + p.z * 0.9, 0, Math.PI * 2); ctx.fill();
      }

      // Arcs between live cities, lifted off the surface.
      for (let i = 0; i < cities.length - 1; i++) {
        const a = cities[i]!, b = cities[i + 1]!;
        ctx.beginPath();
        let started = false;
        for (let s = 0; s <= 40; s++) {
          const q = s / 40, m = slerp(a, b, q), lift = 1 + 0.22 * Math.sin(Math.PI * q);
          const p = project(m, lat0, lon0);
          if (p.z <= 0) { started = false; continue; }
          const x = cx + p.x * R * lift, y = cy - p.y * R * lift;
          if (started) ctx.lineTo(x, y); else { ctx.moveTo(x, y); started = true; }
        }
        const g = ctx.createLinearGradient(cx - R, cy, cx + R, cy);
        g.addColorStop(0, 'rgba(251,191,36,0.9)'); g.addColorStop(1, 'rgba(34,211,238,0.9)');
        ctx.strokeStyle = g; ctx.lineWidth = 2; ctx.stroke();
        // A light travelling along the arc.
        if (!still) {
          const q = (t * 0.35) % 1, m = slerp(a, b, q), p = project(m, lat0, lon0), lift = 1 + 0.22 * Math.sin(Math.PI * q);
          if (p.z > 0) { ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(cx + p.x * R * lift, cy - p.y * R * lift, 2.6, 0, Math.PI * 2); ctx.fill(); }
        }
      }

      // City markers: a pulsing ring, a bright core and the name.
      ctx.font = '600 13px Inter, system-ui, sans-serif';
      for (const c of cities) {
        const p = project(c, lat0, lon0);
        if (p.z <= 0.05) continue;
        const x = cx + p.x * R, y = cy - p.y * R, pulse = still ? 0.5 : (t * 0.8 + c.lon / 50) % 1;
        ctx.strokeStyle = `rgba(52,211,153,${0.8 * (1 - pulse)})`; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(x, y, 5 + pulse * 16, 0, Math.PI * 2); ctx.stroke();
        ctx.fillStyle = '#34d399'; ctx.beginPath(); ctx.arc(x, y, 5, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(x, y, 2, 0, Math.PI * 2); ctx.fill();
        const label = c.name, tw = ctx.measureText(label).width;
        // Labels go out to the side of the city away from the others, so neighbouring cities never overlap.
        const west = c.lon < cities.reduce((a, k) => a + k.lon, 0) / cities.length;
        const lx = west ? x - 14 - tw : x + 14, ly = y + (west ? -10 : 14);
        ctx.fillStyle = 'rgba(10,15,51,0.8)'; roundRect(lx - 6, ly - 14, tw + 12, 22, 8); ctx.fill();
        ctx.fillStyle = '#fff'; ctx.fillText(label, lx, ly + 2);
      }

      // Specular rim.
      ctx.strokeStyle = 'rgba(169,184,255,0.35)'; ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.stroke();

      function line(pts: P[], color: string) {
        ctx!.strokeStyle = color; ctx!.beginPath();
        let on = false;
        for (const q of pts) {
          const p = project(q, lat0, lon0);
          if (p.z <= 0) { on = false; continue; }
          const x = cx + p.x * R, y = cy - p.y * R;
          if (on) ctx!.lineTo(x, y); else { ctx!.moveTo(x, y); on = true; }
        }
        ctx!.stroke();
      }
    };
    const roundRect = (x: number, y: number, rw: number, rh: number, r: number) => {
      ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + rw, y, x + rw, y + rh, r); ctx.arcTo(x + rw, y + rh, x, y + rh, r);
      ctx.arcTo(x, y + rh, x, y, r); ctx.arcTo(x, y, x + rw, y, r); ctx.closePath();
    };

    const loop = (now: number) => { draw(now); if (visible && !still) raf = requestAnimationFrame(loop); };
    const start = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); };

    const down = (e: PointerEvent) => { drag = { x: e.clientX, y: e.clientY, lon: offLon, lat: offLat }; canvas.setPointerCapture(e.pointerId); };
    const move = (e: PointerEvent) => {
      if (!drag) return;
      offLon = drag.lon - ((e.clientX - drag.x) * 0.4) / zoom; offLat = drag.lat + ((e.clientY - drag.y) * 0.3) / zoom;
      if (still) draw(performance.now());
    };
    const up = () => { drag = null; if (still) draw(performance.now()); };
    // Pinch on a trackpad (ctrl + wheel) or ctrl/⌘ + scroll zooms; a plain scroll keeps scrolling the page.
    const wheel = (e: WheelEvent) => { if (!(e.ctrlKey || e.metaKey)) return; e.preventDefault(); zoomBy.current(e.deltaY < 0 ? 1.15 : 1 / 1.15); };
    const dbl = () => zoomBy.current(target >= MAX - 0.01 ? 'reset' : 1.6);
    canvas.addEventListener('wheel', wheel, { passive: false });
    canvas.addEventListener('dblclick', dbl);
    canvas.addEventListener('pointerdown', down);
    canvas.addEventListener('pointermove', move);
    canvas.addEventListener('pointerup', up);
    canvas.addEventListener('pointercancel', up);

    size(); draw(performance.now());
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => { size(); draw(performance.now()); });
    ro?.observe(canvas);
    const io = typeof IntersectionObserver === 'undefined' ? null
      : new IntersectionObserver(([e]) => { visible = !!e?.isIntersecting; if (visible && !still) start(); else cancelAnimationFrame(raf); });
    if (io) io.observe(canvas); else if (!still) start();
    return () => {
      cancelAnimationFrame(raf); ro?.disconnect(); io?.disconnect();
      canvas.removeEventListener('wheel', wheel); canvas.removeEventListener('dblclick', dbl);
      canvas.removeEventListener('pointerdown', down); canvas.removeEventListener('pointermove', move);
      canvas.removeEventListener('pointerup', up); canvas.removeEventListener('pointercancel', up);
    };
  }, []);

  return (
    <div className={`globe-box ${className}`}>
      <canvas ref={ref} className="globe"
        role="img" aria-label={`A 3D globe showing where Click. is live: ${CITIES.map((c) => c.name).join(' and ')}. Drag to turn it; use the buttons to zoom.`} />
      <div className="globe-zoom" role="group" aria-label="Zoom the globe">
        <button type="button" onClick={() => zoomBy.current(1.35)} aria-label="Zoom in" disabled={zoomPct >= 340}>+</button>
        <button type="button" onClick={() => zoomBy.current(1 / 1.35)} aria-label="Zoom out" disabled={zoomPct <= 80}>−</button>
        <button type="button" onClick={() => zoomBy.current('reset')} aria-label="Back to India" className="globe-zoom__home">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3" /></svg>
        </button>
      </div>
    </div>
  );
}
