import { useEffect, useRef } from "react";

export default function BinaryBackground({
  color = "#43d9bd",
  spacing = 30,
  radius = 150,
}) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas.getContext("2d");

    if (!context) return;

    const pointer = { x: -1000, y: -1000 };
    const reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;

    let characters = [];
    let width = 0;
    let height = 0;
    let animationId;

    function resize() {
      width = window.innerWidth;
      height = window.innerHeight;

      const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);

      canvas.width = Math.round(width * pixelRatio);
      canvas.height = Math.round(height * pixelRatio);

      context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);

      characters = [];

      for (let y = spacing / 2; y < height; y += spacing) {
        for (let x = spacing / 2; x < width; x += spacing) {
          characters.push({
            originX: x,
            originY: y,
            x,
            y,
            value: Math.random() > 0.5 ? "1" : "0",
          });
        }
      }
    }

    function handlePointerMove(event) {
      if (event.pointerType === "touch") return;

      pointer.x = event.clientX;
      pointer.y = event.clientY;
    }

    function resetPointer() {
      pointer.x = -1000;
      pointer.y = -1000;
    }

    function handlePointerOut(event) {
      if (!event.relatedTarget) resetPointer();
    }

    function draw() {
      context.clearRect(0, 0, width, height);
      context.font = "12px monospace";
      context.textAlign = "center";
      context.textBaseline = "middle";
      context.fillStyle = color;

      for (const character of characters) {
        const dx = character.originX - pointer.x;
        const dy = character.originY - pointer.y;
        const distance = Math.hypot(dx, dy);

        const influence = Math.max(0, 1 - distance / radius);
        const movement = reducedMotion ? 0 : influence * 14;
        const safeDistance = distance || 1;

        const targetX =
          character.originX + (dx / safeDistance) * movement;
        const targetY =
          character.originY + (dy / safeDistance) * movement;

        character.x += (targetX - character.x) * 0.08;
        character.y += (targetY - character.y) * 0.08;

        context.globalAlpha = 0.035 + influence * 0.5;
        context.fillText(character.value, character.x, character.y);
      }

      context.globalAlpha = 1;
      animationId = window.requestAnimationFrame(draw);
    }

    resize();
    draw();

    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerout", handlePointerOut);
    window.addEventListener("blur", resetPointer);

    return () => {
      window.cancelAnimationFrame(animationId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerout", handlePointerOut);
      window.removeEventListener("blur", resetPointer);
    };
  }, [color, spacing, radius]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 h-full w-full"
    />
  );
}