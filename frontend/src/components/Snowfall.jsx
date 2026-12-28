import { useEffect, useRef } from 'react';

const FLAKE_COUNT = 40;

function createFlake(width, height, randomY = true) {
  return {
    x: Math.random() * width,
    y: randomY ? Math.random() * height : -10 - Math.random() * 20,
    radius: 1.2 + Math.random() * 2.4,
    speedY: 22 + Math.random() * 34, // px per second
    swayAmp: 12 + Math.random() * 20,
    swaySpeed: 0.4 + Math.random() * 0.8,
    phase: Math.random() * Math.PI * 2,
    opacity: 0.22 + Math.random() * 0.45,
  };
}

export default function Snowfall() {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    const motionQuery = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    let rafId = null;
    let width = window.innerWidth;
    let height = window.innerHeight;
    let lastTime = performance.now();
    let flakes = [];

    const resize = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      if (flakes.length === 0) {
        flakes = Array.from({ length: FLAKE_COUNT }, () => createFlake(width, height, true));
      } else {
        flakes.forEach((f) => {
          if (f.x > width) f.x = Math.random() * width;
          if (f.y > height) f.y = Math.random() * height;
        });
      }
    };

    const draw = (now) => {
      const dt = Math.min((now - lastTime) / 1000, 0.05);
      lastTime = now;

      ctx.clearRect(0, 0, width, height);

      for (let i = 0; i < flakes.length; i += 1) {
        const f = flakes[i];
        f.y += f.speedY * dt;
        f.phase += f.swaySpeed * dt;
        const drawX = f.x + Math.sin(f.phase) * f.swayAmp;

        if (f.y - f.radius > height) {
          flakes[i] = createFlake(width, height, false);
          continue;
        }

        ctx.beginPath();
        ctx.arc(drawX, f.y, f.radius, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(249, 250, 251, ${f.opacity.toFixed(2)})`;
        ctx.fill();
      }

      rafId = window.requestAnimationFrame(draw);
    };

    const stop = () => {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      ctx.clearRect(0, 0, width, height);
    };

    const start = () => {
      if (rafId !== null || motionQuery?.matches) return;
      resize();
      lastTime = performance.now();
      rafId = window.requestAnimationFrame(draw);
    };

    const handleMotionChange = (e) => {
      if (e.matches) {
        stop();
      } else {
        start();
      }
    };

    start();

    window.addEventListener('resize', resize);
    if (motionQuery?.addEventListener) {
      motionQuery.addEventListener('change', handleMotionChange);
    }

    return () => {
      stop();
      window.removeEventListener('resize', resize);
      if (motionQuery?.removeEventListener) {
        motionQuery.removeEventListener('change', handleMotionChange);
      }
    };
  }, []);

  return <canvas ref={canvasRef} className="snowfall-canvas" aria-hidden="true" />;
}
