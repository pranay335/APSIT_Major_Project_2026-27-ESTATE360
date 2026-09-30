import { useEffect, useRef } from "react";
import {
  AmbientLight,
  BoxGeometry,
  BufferGeometry,
  CatmullRomCurve3,
  Color,
  DirectionalLight,
  EdgesGeometry,
  Group,
  Line,
  LineBasicMaterial,
  LineSegments,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  SphereGeometry,
  Vector3,
  WebGLRenderer,
} from "three";

// Landing-page-only 3D accent (lazy-loaded; never shipped to the dashboard).
// Abstract, not literal: translucent "towers" for real-estate inventory, and
// seven connected nodes above them for the Campaign → Booking pipeline, with
// a single pulse travelling the path. Slow by design; mouse parallax only.
// Rendering pauses when off-screen or the tab is hidden, and reduced-motion
// users get a single static frame.
const TOWERS = [
  [-1.8, -1.2, 1.2], [-0.6, -1.4, 2.1], [0.6, -1.1, 1.5], [1.8, -1.3, 2.6],
  [-1.2, 0.1, 1.8], [0, 0, 3.2], [1.2, 0.2, 1.4],
  [-0.6, 1.3, 1.1], [0.6, 1.2, 2.0],
];

export default function HeroScene({ className = "", onUnsupported }) {
  const containerRef = useRef(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer;
    try {
      renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    } catch {
      onUnsupported?.();
      return;
    }

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const dark = document.documentElement.classList.contains("dark");
    const width = () => container.clientWidth || 1;
    const height = () => container.clientHeight || 1;

    const scene = new Scene();
    const camera = new PerspectiveCamera(38, width() / height(), 0.1, 100);
    camera.position.set(0, 1.2, 13);
    camera.lookAt(0, 0.6, 0);

    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(width(), height());
    container.appendChild(renderer.domElement);

    scene.add(new AmbientLight(0xffffff, dark ? 0.5 : 0.9));
    const key = new DirectionalLight(0xffffff, 1.1);
    key.position.set(4, 8, 6);
    scene.add(key);

    const disposables = [];
    const track = (o) => (disposables.push(o), o);

    const world = new Group();
    world.rotation.set(0.42, -0.62, 0);
    scene.add(world);

    // --- Towers ------------------------------------------------------------
    const faceMat = track(
      new MeshStandardMaterial({ color: new Color("#6366F1"), transparent: true, opacity: dark ? 0.16 : 0.1, roughness: 0.4, metalness: 0.1 })
    );
    const edgeMat = track(new LineBasicMaterial({ color: new Color(dark ? "#818CF8" : "#4F46E5"), transparent: true, opacity: dark ? 0.55 : 0.45 }));
    const towers = TOWERS.map(([x, z, h], i) => {
      const geo = track(new BoxGeometry(0.82, h, 0.82));
      const mesh = new Mesh(geo, faceMat);
      const edges = new LineSegments(track(new EdgesGeometry(geo)), edgeMat);
      const g = new Group();
      g.add(mesh, edges);
      g.position.set(x, h / 2 - 1.6, z);
      g.userData = { baseY: h / 2 - 1.6, phase: i * 0.7 };
      world.add(g);
      return g;
    });

    // --- Pipeline nodes ----------------------------------------------------
    const nodePoints = Array.from({ length: 7 }, (_, i) => {
      const t = i / 6;
      return new Vector3(-3.2 + t * 6.4, 2.6 + Math.sin(t * Math.PI) * 1.1, -0.4 + Math.cos(t * Math.PI * 1.3) * 0.9);
    });
    const curve = new CatmullRomCurve3(nodePoints);
    const lineGeo = track(new BufferGeometry().setFromPoints(curve.getPoints(120)));
    const lineMat = track(new LineBasicMaterial({ color: new Color("#3B82F6"), transparent: true, opacity: 0.55 }));
    world.add(new Line(lineGeo, lineMat));

    const nodeGeo = track(new SphereGeometry(0.11, 24, 24));
    const haloGeo = track(new SphereGeometry(0.24, 24, 24));
    const nodeMat = track(new MeshBasicMaterial({ color: new Color("#2563EB") }));
    const haloMat = track(new MeshBasicMaterial({ color: new Color("#7C3AED"), transparent: true, opacity: 0.14 }));
    nodePoints.forEach((p) => {
      const node = new Mesh(nodeGeo, nodeMat);
      const halo = new Mesh(haloGeo, haloMat);
      node.position.copy(p);
      halo.position.copy(p);
      world.add(node, halo);
    });

    // Drop lines from a few nodes down toward the towers — "data grounded
    // in inventory".
    const dropMat = track(new LineBasicMaterial({ color: new Color("#94A3B8"), transparent: true, opacity: 0.25 }));
    [1, 3, 5].forEach((idx) => {
      const p = nodePoints[idx];
      const geo = track(new BufferGeometry().setFromPoints([p, new Vector3(p.x, 0.4, p.z)]));
      world.add(new Line(geo, dropMat));
    });

    const pulseGeo = track(new SphereGeometry(0.075, 16, 16));
    const pulseMat = track(new MeshBasicMaterial({ color: new Color("#A78BFA") }));
    const pulse = new Mesh(pulseGeo, pulseMat);
    world.add(pulse);

    // --- Interaction + loop -----------------------------------------------
    const target = { x: 0, y: 0 };
    const current = { x: 0, y: 0 };
    function onPointer(e) {
      const rect = container.getBoundingClientRect();
      target.x = ((e.clientX - rect.left) / rect.width - 0.5) * 0.35;
      target.y = ((e.clientY - rect.top) / rect.height - 0.5) * 0.2;
    }
    window.addEventListener("pointermove", onPointer, { passive: true });

    let frameId = null;
    let visible = true;
    const start = performance.now();

    function renderFrame(now) {
      // rAF timestamps can precede `start` by a fraction of a ms — clamp so
      // the curve parameter below is never negative.
      const t = Math.max(0, (now - start) / 1000);
      current.x += (target.x - current.x) * 0.04;
      current.y += (target.y - current.y) * 0.04;
      world.rotation.y = -0.62 + current.x + Math.sin(t * 0.12) * 0.06;
      world.rotation.x = 0.42 + current.y;
      world.position.y = Math.sin(t * 0.5) * 0.08;
      towers.forEach((g) => {
        g.position.y = g.userData.baseY + Math.sin(t * 0.6 + g.userData.phase) * 0.05;
      });
      pulse.position.copy(curve.getPointAt((t * 0.06) % 1));
      renderer.render(scene, camera);
    }

    function loop(now) {
      renderFrame(now);
      frameId = visible && !document.hidden ? requestAnimationFrame(loop) : null;
    }

    function resume() {
      if (reduceMotion || frameId !== null || !visible || document.hidden) return;
      frameId = requestAnimationFrame(loop);
    }

    if (reduceMotion) {
      pulse.position.copy(curve.getPointAt(0.4));
      renderFrame(start);
    } else {
      resume();
    }

    const io = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      resume();
    });
    io.observe(container);
    document.addEventListener("visibilitychange", resume);

    function handleResize() {
      camera.aspect = width() / height();
      camera.updateProjectionMatrix();
      renderer.setSize(width(), height());
      if (reduceMotion) renderFrame(performance.now());
    }
    const ro = new ResizeObserver(handleResize);
    ro.observe(container);

    return () => {
      if (frameId !== null) cancelAnimationFrame(frameId);
      io.disconnect();
      ro.disconnect();
      window.removeEventListener("pointermove", onPointer);
      document.removeEventListener("visibilitychange", resume);
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      if (container.contains(renderer.domElement)) container.removeChild(renderer.domElement);
    };
  }, [onUnsupported]);

  return <div ref={containerRef} className={className} aria-hidden="true" />;
}
