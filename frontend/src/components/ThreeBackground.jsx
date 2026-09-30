import { useEffect, useRef } from "react";
import * as THREE from "three";

// Pure decorative accent (per explicit scope: one accent only, Login
// page). No React Three Fiber — this project is pinned to React 18,
// and R3F's current major requires React 19; raw three.js in a single
// useEffect is simpler anyway for one static scene. Fully torn down on
// unmount (geometry/material/renderer disposed, RAF cancelled) so it
// never leaks across route changes.
export default function ThreeBackground({ className = "" }) {
  const containerRef = useRef(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(60, container.clientWidth / container.clientHeight, 0.1, 100);
    camera.position.z = 8;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(container.clientWidth, container.clientHeight);
    container.appendChild(renderer.domElement);

    // Soft glowing orbs — brand blue + violet, matching tailwind.config.js.
    const orbColors = [0x2563eb, 0x7c3aed, 0x60a5fa];
    const orbs = orbColors.map((color, i) => {
      const geometry = new THREE.SphereGeometry(1.4 + i * 0.3, 32, 32);
      const material = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.16 });
      const mesh = new THREE.Mesh(geometry, material);
      mesh.position.set((i - 1) * 3.2, Math.sin(i) * 1.5, -i * 2);
      scene.add(mesh);
      return mesh;
    });

    // A slow-drifting particle field for depth.
    const particleCount = 220;
    const positions = new Float32Array(particleCount * 3);
    for (let i = 0; i < particleCount; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 20;
      positions[i * 3 + 1] = (Math.random() - 0.5) * 14;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 12;
    }
    const particleGeometry = new THREE.BufferGeometry();
    particleGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const particleMaterial = new THREE.PointsMaterial({ color: 0x2563eb, size: 0.035, transparent: true, opacity: 0.5 });
    const particles = new THREE.Points(particleGeometry, particleMaterial);
    scene.add(particles);

    let frameId;
    const clock = new THREE.Clock();

    function animate() {
      const t = clock.getElapsedTime();
      orbs.forEach((orb, i) => {
        orb.position.y += Math.sin(t * 0.3 + i) * 0.0015;
        orb.position.x += Math.cos(t * 0.2 + i) * 0.0012;
      });
      particles.rotation.y = t * 0.02;
      renderer.render(scene, camera);
      frameId = requestAnimationFrame(animate);
    }
    animate();

    function handleResize() {
      if (!container) return;
      camera.aspect = container.clientWidth / container.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(container.clientWidth, container.clientHeight);
    }
    window.addEventListener("resize", handleResize);

    return () => {
      cancelAnimationFrame(frameId);
      window.removeEventListener("resize", handleResize);
      orbs.forEach((orb) => {
        orb.geometry.dispose();
        orb.material.dispose();
      });
      particleGeometry.dispose();
      particleMaterial.dispose();
      renderer.dispose();
      if (container.contains(renderer.domElement)) container.removeChild(renderer.domElement);
    };
  }, []);

  return <div ref={containerRef} className={className} aria-hidden="true" />;
}
