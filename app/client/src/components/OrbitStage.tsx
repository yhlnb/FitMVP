import { useEffect, useMemo, useRef, useState } from 'react';
import { validateImageFile } from '../lib/api';
import { getDraftLimitState, MAX_DRAFT_LENGTH } from '../lib/format';
import { pickPlacesForCount } from '../lib/orbitPlaces';
import type { Entrance, UploadedImage } from '../types';
import { IconArrowUp, IconClose, IconHelp, IconPlus } from './Icons';
import type { StageViewMode } from './Sidebar';

export type StagePhase = 'idle' | 'collecting' | 'waking' | 'done' | 'returning';

const DEFAULT_HINT = '点击卡片选一个场景，或直接说说你的想法';
const FLIGHT = 850;
const LAST = 1780;
const CUT = 2010;
const REVEAL = 2450;

const mix = (a: number, b: number, t: number) => a + (b - a) * t;
const cap = (n: number) => Math.max(0, Math.min(1, n));
const smooth = (n: number) => n * n * (3 - 2 * n);
const ramp = (lo: number, hi: number, t: number) =>
  smooth(cap((t - lo) / (hi - lo)));
const lerpPose = (a: Pose, b: Pose, t: number): Pose => [
  mix(a[0], b[0], t),
  mix(a[1], b[1], t),
  mix(a[2], b[2], t),
  mix(a[3], b[3], t),
  mix(a[4], b[4], t),
  mix(a[5], b[5], t),
  mix(a[6], b[6], t),
  mix(a[7], b[7], t),
];

type Pose = [
  x: number,
  y: number,
  s: number,
  rz: number,
  ry: number,
  rx: number,
  alpha: number,
  blur: number,
];

interface CardAnimState {
  hover: number;
  pose: Pose | null;
  last: Pose | null;
  start: Pose | null;
  near: number;
  delay: number;
  turn: number;
}

const VELOCITIES = Array.from({ length: 520 }, (_, i) => ({
  angle: i * 2.39996,
  phase: (i * 0.754877666) % 1,
  speed: 0.39 + 0.7 * ((i * 0.61803) % 1),
  length: 0.12 + 0.37 * ((i * 0.1277) % 1),
  power: 0.14 + 0.8 * ((i * 0.3455) % 1) ** 3,
}));

function createStarTrailCanvas(): HTMLCanvasElement | null {
  if (typeof document === 'undefined') return null;
  const strip = document.createElement('canvas');
  strip.width = 128;
  strip.height = 32;
  const ctx = strip.getContext('2d');
  if (!ctx) return null;
  ctx.scale(128, 32);
  const tint = ctx.createLinearGradient(0, 0, 1, 0);
  tint.addColorStop(0, '#e2e6ff00');
  tint.addColorStop(0.16, '#e2e6ff');
  tint.addColorStop(0.55, '#b2c0ff88');
  tint.addColorStop(1, '#a9b0ff00');
  ctx.fillStyle = tint;
  ctx.fillRect(0, 0, 1, 1);
  ctx.globalCompositeOperation = 'destination-in';
  const softness = ctx.createLinearGradient(0, 0, 0, 1);
  for (const d of [0, 0.25, 0.4, 0.5, 0.6, 0.75, 1]) {
    const offset = Math.abs(d - 0.5);
    const alpha =
      0.65 * Math.exp(-125 * offset ** 2) + 0.35 * Math.exp(-20 * offset ** 2);
    softness.addColorStop(d, `rgba(0,0,0,${alpha})`);
  }
  ctx.fillStyle = softness;
  ctx.fillRect(0, 0, 1, 1);
  return strip;
}

interface OrbitStageProps {
  stageRef: React.RefObject<HTMLDivElement | null>;
  entrances: Entrance[];
  viewMode: StageViewMode;
  phase: StagePhase;
  phaseStartedAt: number;
  dialogsOpen: boolean;
  draft: string;
  upload: UploadedImage | null;
  hintMessage: string | null;
  hintIsError?: boolean;
  submitting?: boolean;
  flashingCardId: string | null;
  ideaInputRef: React.RefObject<HTMLInputElement | null>;
  onDraftChange: (value: string) => void;
  onUploadChange: (image: UploadedImage | null) => void;
  onShowHint: (message: string, isError?: boolean) => void;
  onSelectEntrance: (entrance: Entrance) => void;
  onSubmit: () => void;
  onOpenHelp: () => void;
  onTransitionCut: (awaken: boolean) => void;
  onTransitionRevealed: () => void;
  onReturnComplete: () => void;
  children?: React.ReactNode;
}

export function OrbitStage({
  stageRef,
  entrances,
  viewMode,
  phase,
  phaseStartedAt,
  dialogsOpen,
  draft,
  upload,
  hintMessage,
  hintIsError = false,
  submitting = false,
  flashingCardId,
  ideaInputRef,
  onDraftChange,
  onUploadChange,
  onShowHint,
  onSelectEntrance,
  onSubmit,
  onOpenHelp,
  onTransitionCut,
  onTransitionRevealed,
  onReturnComplete,
  children,
}: OrbitStageProps) {
  const skyRef = useRef<HTMLCanvasElement>(null);
  const tunnelRef = useRef<HTMLCanvasElement>(null);
  const blinkRef = useRef<HTMLDivElement>(null);
  const fieldRef = useRef<HTMLDivElement>(null);
  const dockRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const cardElsRef = useRef<Array<HTMLButtonElement | null>>([]);
  const cardAnimRef = useRef<CardAnimState[]>([]);
  const trailRef = useRef<HTMLCanvasElement | null>(null);

  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const [brokenImages, setBrokenImages] = useState<Record<string, boolean>>({});
  const focusCardRef = useRef<number | null>(null);
  const activeIndexRef = useRef<number | null>(null);

  const places = useMemo(
    () => pickPlacesForCount(entrances.length),
    [entrances.length],
  );

  // Sync animation state array length with entrances
  if (cardAnimRef.current.length !== entrances.length) {
    cardAnimRef.current = entrances.map((_, i) => {
      const existing = cardAnimRef.current[i];
      return (
        existing ?? {
          hover: 0,
          pose: null,
          last: null,
          start: null,
          near: 0.5,
          delay: 0,
          turn: 1,
        }
      );
    });
  }

  const metricsRef = useRef({
    width: 1384,
    height: 900,
    scale: 1,
    mouth: 720,
    tick: 0,
    previous: 0,
    pointerX: 0,
    pointerY: 0,
    viewX: 0,
    viewY: 0,
    layoutActive: false,
    layoutStart: 0,
    reducedTrip: false,
    burstIndices: [] as number[],
  });

  const callbacksRef = useRef({
    onTransitionCut,
    onTransitionRevealed,
    onReturnComplete,
  });
  callbacksRef.current = {
    onTransitionCut,
    onTransitionRevealed,
    onReturnComplete,
  };

  const stateRef = useRef({
    phase,
    phaseStartedAt,
    viewMode,
    dialogsOpen,
    places,
  });
  stateRef.current = {
    phase,
    phaseStartedAt,
    viewMode,
    dialogsOpen,
    places,
  };

  const getReducedMotion = () =>
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const paintCard = (idx: number, pose: Pose, layer: number) => {
    const el = cardElsRef.current[idx];
    const anim = cardAnimRef.current[idx];
    if (!el || !anim) return;
    const [x, y, s, rz, ry, rx, alpha, blur] = pose;
    el.style.transform = `translate3d(${x - 90}px,${y - 114}px,0) perspective(750px) scale(${s}) rotateZ(${rz}deg) rotateY(${ry}deg) rotateX(${rx}deg)`;
    el.style.zIndex = String(layer);
    el.style.opacity = String(alpha);
    const filter = blur > 0.08 ? `blur(${blur.toFixed(1)}px)` : 'none';
    if (el.style.filter !== filter) el.style.filter = filter;
    anim.pose = pose;
  };

  const computeLayoutPose = (idx: number): Pose => {
    const m = metricsRef.current;
    const { viewMode: mode, places: curPlaces } = stateRef.current;
    const place = curPlaces[idx];
    if (!place) {
      return [m.width / 2, m.mouth * 0.5, 0.01, 0, 0, 0, 0, 0];
    }
    if (mode === 'space') {
      const [u, v, s, z, y, x] = place;
      const t = m.tick * 0.00033 + idx * 4.7;
      const a = getReducedMotion() ? 0 : 1;
      return [
        u * m.width + m.scale * (a * 17 * Math.sin(t) + m.viewX * 38 * (s - 0.4)),
        v * m.height + m.scale * (a * 13 * Math.cos(t * 1.34) + m.viewY * 29 * (s - 0.4)),
        s * m.scale,
        z + a * 4 * Math.sin(t * 0.95),
        y + a * 7 * Math.cos(t * 0.68) - m.viewX * 5,
        x + a * 4 * Math.sin(t) + m.viewY * 5,
        0.38 + 0.62 * cap((s - 0.28) / 0.56),
        Math.max(0, 0.52 - s) * 6 * m.scale,
      ];
    }
    const count = curPlaces.length;
    const columns = count <= 4 ? Math.max(1, count) : Math.min(8, Math.ceil(count / 2));
    const rows = count <= 4 ? 1 : 2;
    const step = Math.min(
      (m.width * 0.91) / columns,
      (m.mouth - m.height * 0.22) / (rows * 1.3),
      m.scale * 245,
    );
    const s = step / 206;
    const x = m.width * 0.5 + ((idx % columns) - (columns - 1) / 2) * step;
    const y = m.mouth * 0.52 + (Math.floor(idx / columns) - (rows - 1) / 2) * step * 1.32;
    return [x, y, s, 0, 0, 0, 1, 0];
  };

  // Draw static sky canvas on resize
  const drawSkyAndMeasure = () => {
    const stage = stageRef.current;
    if (!stage) return;
    const width = stage.clientWidth || 1384;
    const height = stage.clientHeight || 900;
    const scale = Math.min(width / 1390, height / 870);
    const mouth = dockRef.current?.offsetTop || height * 0.78;
    metricsRef.current.width = width;
    metricsRef.current.height = height;
    metricsRef.current.scale = scale;
    metricsRef.current.mouth = mouth;

    const sky = skyRef.current;
    const tunnel = tunnelRef.current;
    if (!sky || !tunnel) return;
    const ctx = sky.getContext('2d');
    const light = tunnel.getContext('2d');
    if (!ctx || !light) return;

    const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1;
    const ratio = Math.min(dpr, 1.6, 2600 / Math.max(1, width));
    const w = (sky.width = Math.max(1, Math.round(width * ratio)));
    const h = (sky.height = Math.max(1, Math.round(height * ratio)));
    tunnel.width = w;
    tunnel.height = h;
    light.setTransform(ratio, 0, 0, ratio, 0, 0);

    let seed = 192;
    const rand = () =>
      ((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296);

    ctx.fillStyle = '#07080e';
    ctx.fillRect(0, 0, w, h);
    ctx.save();
    ctx.scale(w, h);
    const skyLight = ctx.createRadialGradient(0.51, 0.5, 0.01, 0.51, 0.5, 0.63);
    skyLight.addColorStop(0, '#262842');
    skyLight.addColorStop(0.47, '#171929');
    skyLight.addColorStop(1, '#08090f');
    ctx.fillStyle = skyLight;
    ctx.fillRect(0, 0, 1, 1);
    ctx.restore();

    try {
      const layer = ctx.getImageData(0, 0, w, h);
      for (let p = 0; p < layer.data.length; p += 4) {
        const v = (rand() - 0.5) * 5;
        for (let j = 0; j < 3; j++) layer.data[p + j] += v;
      }
      ctx.putImageData(layer, 0, 0);
    } catch {
      // ignore if canvas imageData unavailable
    }

    for (let i = 0; i < 980; i++) {
      const x = rand() * w;
      const y = rand() * h;
      ctx.fillStyle = `rgba(222,228,255,${0.09 + rand() ** 3 * 0.75})`;
      ctx.beginPath();
      ctx.arc(x, y, ((0.32 + rand() ** 6 * 1.1) * w) / 1580, 0, 2 * Math.PI);
      ctx.fill();
      if (i % 131 === 0) {
        ctx.save();
        ctx.translate(x, y);
        ctx.scale(w / 1740, w / 1740);
        ctx.fillStyle = '#d9e1ffae';
        ctx.beginPath();
        ctx.moveTo(0, -5);
        ctx.quadraticCurveTo(0.5, 0, 4, 0);
        ctx.quadraticCurveTo(0, 0.5, 0, 5);
        ctx.quadraticCurveTo(-0.4, 0, -4, 0);
        ctx.quadraticCurveTo(0, -0.5, 0, -5);
        ctx.fill();
        ctx.restore();
      }
    }
  };

  // Trigger layout transition when viewMode changes
  useEffect(() => {
    for (let i = 0; i < entrances.length; i++) {
      const anim = cardAnimRef.current[i];
      if (!anim) continue;
      anim.last = anim.pose || computeLayoutPose(i);
    }
    metricsRef.current.layoutActive = !getReducedMotion();
    metricsRef.current.layoutStart = performance.now();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewMode, entrances.length]);

  // Prepare burst order when entering collecting or returning
  useEffect(() => {
    const m = metricsRef.current;
    if (phase === 'collecting' || phase === 'returning') {
      setActiveIndex(null);
      activeIndexRef.current = null;
      focusCardRef.current = null;
      m.reducedTrip = getReducedMotion();
      m.layoutActive = false;

      const indices = entrances.map((_, i) => i);
      indices.forEach((i) => {
        const anim = cardAnimRef.current[i];
        if (!anim.pose) {
          anim.pose = computeLayoutPose(i);
        }
      });
      // Farther (smaller scale) cards leave first
      indices.sort(
        (a, b) =>
          (cardAnimRef.current[a].pose?.[2] ?? 0) -
          (cardAnimRef.current[b].pose?.[2] ?? 0),
      );
      indices.forEach((idx, rankIdx) => {
        const anim = cardAnimRef.current[idx];
        const pose = anim.pose ?? computeLayoutPose(idx);
        const rank = indices.length <= 1 ? 1 : rankIdx / (indices.length - 1);
        anim.start = pose;
        anim.near = cap(pose[2] / Math.max(0.01, m.scale));
        anim.delay =
          LAST -
          FLIGHT -
          (1 - rank) ** 0.94 * Math.min(790, 100 * Math.max(0, indices.length - 1));
        anim.turn = pose[0] > m.width / 2 ? 1 : -1;
      });
      m.burstIndices = indices;

      if (dockRef.current) {
        dockRef.current.style.opacity = phase === 'returning' ? '0' : '1';
      }
    } else if (phase === 'idle' || phase === 'done') {
      if (dockRef.current) dockRef.current.removeAttribute('style');
      if (skyRef.current) skyRef.current.removeAttribute('style');
      if (blinkRef.current) blinkRef.current.removeAttribute('style');
      if (fieldRef.current) fieldRef.current.style.opacity = '';
      const light = tunnelRef.current?.getContext('2d');
      if (light) {
        light.clearRect(0, 0, m.width, m.height);
      }
      if (phase === 'idle') {
        for (let i = 0; i < entrances.length; i++) {
          const anim = cardAnimRef.current[i];
          if (anim) anim.hover = 0;
          const pose = computeLayoutPose(i);
          paintCard(i, pose, Math.round(pose[2] * 100));
        }
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, phaseStartedAt, entrances.length]);

  // Main animation loop + resize observer
  useEffect(() => {
    trailRef.current = createStarTrailCanvas();
    drawSkyAndMeasure();

    let resizeFrame = 0;
    const handleResize = () => {
      cancelAnimationFrame(resizeFrame);
      resizeFrame = requestAnimationFrame(drawSkyAndMeasure);
    };
    window.addEventListener('resize', handleResize);

    let rafId = 0;
    const render = () => {
      const now = performance.now();
      const m = metricsRef.current;
      const st = stateRef.current;
      const dt = Math.min(50, Math.max(0, now - (m.previous || now)));
      m.previous = now;
      const elapsed = Math.max(0, now - st.phaseStartedAt);
      const reduced = getReducedMotion();

      if (st.phase === 'done') {
        return;
      }

      if (st.phase === 'waking') {
        const sharp = ramp(CUT, REVEAL, elapsed);
        if (blinkRef.current) {
          blinkRef.current.style.opacity = String(1 - ramp(CUT, CUT + 130, elapsed));
        }
        const receipt = document.getElementById('receipt');
        if (receipt) {
          receipt.style.filter = `blur(${14 * (1 - sharp)}px)`;
          receipt.style.transform = `translate(-50%,-50%) scale(${1.12 - 0.12 * sharp})`;
        }
        if (elapsed >= REVEAL) {
          if (receipt) receipt.removeAttribute('style');
          callbacksRef.current.onTransitionRevealed();
          return;
        }
        rafId = requestAnimationFrame(render);
        return;
      }

      if (st.phase === 'collecting' || st.phase === 'returning') {
        const reverse = st.phase === 'returning';
        if (m.reducedTrip || reduced) {
          if (reverse) {
            callbacksRef.current.onReturnComplete();
            return;
          }
          const alpha = String(1 - cap(elapsed / 180));
          if (fieldRef.current) fieldRef.current.style.opacity = alpha;
          if (dockRef.current) dockRef.current.style.opacity = alpha;
          if (elapsed >= 180) {
            callbacksRef.current.onTransitionCut(false);
            return;
          }
          rafId = requestAnimationFrame(render);
          return;
        }

        const ms = reverse ? LAST - elapsed * 1.61 : elapsed;
        if (ms < 0) {
          callbacksRef.current.onReturnComplete();
          return;
        }
        if (!reverse && ms >= CUT) {
          callbacksRef.current.onTransitionCut(true);
          return;
        }

        const lift = ramp(45, 950, ms);
        const rush = ramp(1200, LAST, ms);
        const impact = ramp(LAST - 45, LAST + 115, ms);
        const breathe = ramp(0, 260, ms);
        const lens = {
          ms,
          rush,
          impact,
          breathe,
          x: m.width / 2,
          y: mix(m.mouth, m.height * 0.54, lift),
          force: ramp(130, 1030, ms) * (1 - ramp(1800, 1970, ms)),
          zoom: 1 + 0.28 * breathe + 0.3 * rush,
        };

        if (dockRef.current) {
          dockRef.current.style.opacity = String(1 - ramp(0, 340, ms));
        }
        if (skyRef.current) {
          skyRef.current.style.transformOrigin = `50% ${lens.y}px`;
          skyRef.current.style.transform = `scale(${lens.zoom + 0.23 * impact})`;
          skyRef.current.style.filter = `blur(${(lens.force * (0.8 + 0.65 * rush)).toFixed(2)}px)`;
        }

        const light = tunnelRef.current?.getContext('2d');
        if (light) {
          light.clearRect(0, 0, m.width, m.height);
          light.save();
          light.translate(lens.x, lens.y);
          if (lens.force > 0) {
            const dist = Math.hypot(m.width, m.height) * 0.65;
            const trail = trailRef.current;
            if (trail) {
              for (const v of VELOCITIES) {
                const r = (v.phase + (2 - ms / 1050) * v.speed + 1) % 1;
                const radius = (0.01 + r * r) * dist;
                const len = radius * lens.force * v.length * (0.28 + 1.15 * rush);
                const angle = v.angle + 0.14 * r;
                const edge = ramp(0.28, 0.85, r);
                const thickness = m.scale * (4 + 3 * v.power + edge * 7);
                light.globalAlpha =
                  v.power *
                  lens.force *
                  ramp(0.09, 0.27, r) *
                  (1 - ramp(0.48, 1, r)) *
                  (0.72 - 0.26 * edge);
                light.save();
                light.rotate(angle);
                light.drawImage(trail, radius, -thickness / 2, len, thickness);
                light.restore();
              }
            }
            // Single soft radial glow #BAC5F7D4 -> transparent
            const radius = m.scale * (355 + impact * 160);
            light.save();
            light.scale(1, 0.83);
            const halo = light.createRadialGradient(0, 0, 0, 0, 0, radius);
            halo.addColorStop(0, '#bac5f7d4');
            halo.addColorStop(0.055, '#a9b7f5a0');
            halo.addColorStop(0.15, '#919fea78');
            halo.addColorStop(0.34, '#7785d84a');
            halo.addColorStop(0.62, '#626ec022');
            halo.addColorStop(1, '#5864bc00');
            light.globalAlpha = lens.force * (0.84 + 0.13 * impact);
            light.fillStyle = halo;
            light.fillRect(-radius, -radius, 2 * radius, 2 * radius);
            light.restore();
          }
          light.restore();
        }
        if (blinkRef.current) {
          blinkRef.current.style.opacity = String(ramp(1860, 1980, ms));
        }

        for (const idx of m.burstIndices) {
          const anim = cardAnimRef.current[idx];
          if (!anim?.start) continue;
          const p = cap((ms - anim.delay) / FLIGHT);
          let pose: Pose;
          if (p === 1) {
            pose = [lens.x, lens.y, 0, 0, 0, 0, 0, 0];
          } else {
            const start = anim.start;
            const push = ramp(0, 0.32, p) * (1 - ramp(0.32, 0.78, p));
            const depth = 1 / (1 - push * (0.21 + 0.44 * anim.near) + p ** 5 * 4.1);
            const pull = 1 - ramp(0.18, 1, p);
            const delta = 1 - ramp(0.05, 0.85, p);
            const reach = pull * (1 + 0.1 * breathe) * Math.sqrt(depth);
            const spin = Math.sin(Math.PI * p);
            const arc = spin * (0.19 + 0.14 * anim.near) + 0.045 * breathe;
            const dx = start[0] - lens.x;
            const dy = start[1] - lens.y;
            const spread = spin * anim.turn * m.scale * 124;
            const x = lens.x + (dx * Math.cos(arc) - dy * Math.sin(arc) + spread) * reach;
            const y =
              lens.y +
              (dy * Math.cos(arc) + dx * Math.sin(arc) - m.scale * 54 * spin) * reach;
            const s =
              start[2] * depth * (1 + 0.14 * breathe) * (1 - ramp(0.48, 1, p));
            const roll =
              start[3] * delta + spin * (anim.turn * 42 + 28) + 6 * breathe * delta;
            const yaw =
              mix(start[4], -Math.sign(dx) * 56, spin) + anim.turn * spin * 10;
            const pitch = mix(start[5], 34, spin) + 76 * ramp(0.57, 1, p);
            const defocus = lens.force * push * anim.near;
            pose = [
              x,
              y,
              s,
              roll,
              yaw,
              pitch,
              mix(start[6], 1, ramp(0, 0.34, p)),
              start[7] * delta + defocus,
            ];
          }
          paintCard(idx, pose, Math.round(pose[2] * 100));
        }

        rafId = requestAnimationFrame(render);
        return;
      }

      // Idle mode
      const rest =
        reduced ||
        focusCardRef.current !== null ||
        st.dialogsOpen ||
        st.viewMode !== 'space';
      if (!rest) m.tick += dt;
      const ease = reduced ? 1 : 1 - Math.exp(-dt / 95);
      m.viewX = mix(m.viewX, rest ? 0 : m.pointerX, ease);
      m.viewY = mix(m.viewY, rest ? 0 : m.pointerY, ease);

      const transition =
        m.layoutActive && !reduced ? ramp(0, 560, now - m.layoutStart) : 1;

      for (let i = 0; i < st.places.length; i++) {
        const anim = cardAnimRef.current[i];
        if (!anim) continue;
        let pose = computeLayoutPose(i);
        const goal = activeIndexRef.current === i ? 1 : 0;
        anim.hover = mix(anim.hover, goal, ease);
        if (Math.abs(anim.hover - goal) <= 0.001) anim.hover = goal;
        if (anim.hover > 0 && pose[6]) {
          const k =
            st.viewMode === 'space'
              ? Math.min(Math.max(0.95, m.scale * 1.28), m.height / 315)
              : pose[2] * 1.1;
          const cx = Math.min(m.width - 108 * k, Math.max(108 * k, pose[0]));
          const cy = Math.min(m.mouth - 150 * k, Math.max(144 * k, pose[1]));
          pose = lerpPose(pose, [cx, cy, k, 0, 0, 0, 1, 0], anim.hover);
        }
        if (transition < 1 && anim.last) {
          pose = lerpPose(anim.last, pose, transition);
        }
        paintCard(i, pose, anim.hover > 0.05 ? 240 : Math.round(pose[2] * 100));
      }

      if (transition === 1) m.layoutActive = false;
      rafId = requestAnimationFrame(render);
    };

    rafId = requestAnimationFrame(render);
    return () => {
      cancelAnimationFrame(rafId);
      cancelAnimationFrame(resizeFrame);
      window.removeEventListener('resize', handleResize);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, phaseStartedAt, entrances.length]);

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const stage = stageRef.current;
    if (!stage) return;
    const rect = stage.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    metricsRef.current.pointerX = (2 * (e.clientX - rect.left)) / rect.width - 1;
    metricsRef.current.pointerY = (2 * (e.clientY - rect.top)) / rect.height - 1;
  };

  const handlePhotoChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const result = await validateImageFile(file);
    if (!result.ok) {
      onShowHint(result.error);
      return;
    }
    onUploadChange({ file, previewUrl: result.url });
  };

  const handleRemoveUpload = () => {
    onUploadChange(null);
  };

  const draftLimit = getDraftLimitState(draft);

  const handleFormSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (phase !== 'idle' || submitting) return;
    if (draftLimit.isOver) {
      ideaInputRef.current?.focus();
      onShowHint(`需求请控制在 ${MAX_DRAFT_LENGTH} 字以内。`, true);
      return;
    }
    if (!draft.trim() && !upload) {
      ideaInputRef.current?.focus();
      onShowHint('写下你的想法，或选一个场景卡片');
      return;
    }
    onSubmit();
  };

  const isLocked = phase !== 'idle';
  const cardsLocked = isLocked || submitting;
  const hideField = phase === 'waking' || phase === 'done';
  const isHomeSending = submitting && !isLocked;
  const effectiveHint = isHomeSending
    ? '正在发送…'
    : hintMessage || DEFAULT_HINT;
  const effectiveHintRole = isHomeSending
    ? 'status'
    : hintIsError
      ? 'alert'
      : hintMessage
        ? 'status'
        : undefined;

  return (
    <main
      id="world"
      ref={stageRef}
      onPointerMove={handlePointerMove}
    >
      <canvas id="sky" ref={skyRef} aria-hidden="true" />
      <canvas id="tunnel" ref={tunnelRef} aria-hidden="true" />

      <div
        id="field"
        ref={fieldRef}
        className={viewMode !== 'space' ? 'arranged' : undefined}
        hidden={hideField}
        aria-hidden={isLocked || undefined}
      >
        {entrances.map((entry, idx) => {
          const place = places[idx];
          const hasImage = Boolean(entry.image?.w480 && !brokenImages[entry.id]);
          const isActive = activeIndex === idx;
          const isFlashing = flashingCardId === entry.id;
          return (
            <button
              key={entry.id}
              ref={(el) => {
                cardElsRef.current[idx] = el;
              }}
              type="button"
              className={`card sceneOrbitCard${isActive ? ' active' : ''}${isFlashing ? ' flashing' : ''}`}
              aria-label={`${entry.title}，${entry.subtitle}`}
              disabled={cardsLocked}
              tabIndex={cardsLocked ? -1 : 0}
              style={
                {
                  '--angle': `${128 + (place ? place[3] : 0)}deg`,
                } as React.CSSProperties
              }
              onPointerEnter={() => {
                if (phase !== 'idle' || submitting) return;
                activeIndexRef.current = idx;
                setActiveIndex(idx);
              }}
              onPointerLeave={() => {
                if (activeIndexRef.current === idx) {
                  activeIndexRef.current = focusCardRef.current;
                  setActiveIndex(focusCardRef.current);
                }
              }}
              onFocus={(e) => {
                if (e.currentTarget.matches(':focus-visible')) {
                  focusCardRef.current = idx;
                  activeIndexRef.current = idx;
                  setActiveIndex(idx);
                }
              }}
              onBlur={() => {
                focusCardRef.current = null;
                if (activeIndexRef.current === idx) {
                  activeIndexRef.current = null;
                  setActiveIndex(null);
                }
              }}
              onClick={() => onSelectEntrance(entry)}
            >
              <span className="plaque scenePlaque">
                {hasImage ? (
                  <img
                    className="scenePhoto"
                    src={entry.image!.w480}
                    alt=""
                    draggable={false}
                    onError={() =>
                      setBrokenImages((prev) => ({ ...prev, [entry.id]: true }))
                    }
                  />
                ) : (
                  <span className="sceneCardTextOnly">
                    <strong>{entry.title}</strong>
                    <small>{entry.subtitle}</small>
                  </span>
                )}
              </span>
              <span className="label">
                <strong>{entry.title}</strong>
                <small>{entry.subtitle}</small>
              </span>
            </button>
          );
        })}
      </div>

      <div id="dock" ref={dockRef} aria-hidden={isLocked || undefined}>
        <div id="back" aria-hidden="true" />
        <div id="slot" aria-hidden="true" />
        <div id="lip" aria-hidden="true" />

        {upload && (
          <div id="picks">
            <button
              type="button"
              className="mini"
              aria-label="移除图片"
              title="移除图片"
              disabled={cardsLocked}
              tabIndex={cardsLocked ? -1 : 0}
              onClick={handleRemoveUpload}
            >
              <img src={upload.previewUrl} alt="" />
              <IconClose />
            </button>
          </div>
        )}

        <form id="box" onSubmit={handleFormSubmit}>
          <input
            ref={fileInputRef}
            id="photo"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            hidden
            onChange={handlePhotoChange}
          />
          <button
            id="add"
            type="button"
            aria-label="添加参考图"
            title="添加参考图"
            disabled={isLocked || submitting}
            tabIndex={isLocked ? -1 : 0}
            onClick={() => fileInputRef.current?.click()}
          >
            <IconPlus />
          </button>

          <input
            ref={ideaInputRef}
            id="idea"
            type="text"
            value={draft}
            disabled={isLocked || submitting}
            aria-invalid={draftLimit.isOver || undefined}
            tabIndex={isLocked ? -1 : 0}
            placeholder={upload ? '想怎么搭配？' : '今天想怎么穿？'}
            onChange={(e) => onDraftChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.nativeEvent.isComposing && draftLimit.isOver) {
                e.preventDefault();
                onShowHint(`需求请控制在 ${MAX_DRAFT_LENGTH} 字以内。`, true);
              }
            }}
          />

          <button
            id="send"
            type="submit"
            aria-label="发送需求"
            title="发送需求"
            disabled={isLocked || submitting || draftLimit.isOver}
            tabIndex={isLocked ? -1 : 0}
          >
            <IconArrowUp />
          </button>
        </form>

        <div className="dockMeta">
          <p
            id="hint"
            className={!isHomeSending && hintIsError ? 'error' : undefined}
            role={effectiveHintRole}
            aria-live="polite"
          >
            {effectiveHint}
          </p>
          {draftLimit.showCounter && (
            <span
              className={`charCount${draftLimit.isOver ? ' over' : ''}`}
              aria-live="polite"
            >
              {draftLimit.label}
            </span>
          )}
        </div>
      </div>

      <button
        id="help"
        type="button"
        className="round"
        aria-label="使用说明"
        title="使用说明"
        disabled={isLocked}
        tabIndex={isLocked ? -1 : 0}
        onClick={onOpenHelp}
      >
        <IconHelp />
      </button>

      <div id="blink" ref={blinkRef} aria-hidden="true" />
      {children}
    </main>
  );
}
