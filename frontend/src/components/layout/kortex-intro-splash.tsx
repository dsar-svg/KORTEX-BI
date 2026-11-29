"use client";

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

const STORAGE_KEY = "kortex_intro_shown";
const PLAYBACK_LIMIT_MS = 3500;
const FADE_MS = 500;

let shownInDocument = false;

function claimIntro() {
  try {
    if (sessionStorage.getItem(STORAGE_KEY)) return false;
    sessionStorage.setItem(STORAGE_KEY, "1");
  } catch {
    // Si el navegador impide guardar la sesión, conserva la marca durante este documento.
    if (shownInDocument) return false;
  }
  shownInDocument = true;
  return true;
}

export function KortexIntroSplash({ children }: { children: ReactNode }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [phase, setPhase] = useState<"hidden" | "playing" | "fading">("hidden");
  const visible = phase !== "hidden";

  useLayoutEffect(() => {
    if (claimIntro() && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setPhase("playing");
    }
  }, []);

  useEffect(() => {
    if (phase === "hidden") return;
    const timer = window.setTimeout(
      () => setPhase(phase === "playing" ? "fading" : "hidden"),
      phase === "playing" ? PLAYBACK_LIMIT_MS : FADE_MS,
    );
    return () => window.clearTimeout(timer);
  }, [phase]);

  useEffect(() => {
    if (phase === "fading") videoRef.current?.pause();
  }, [phase]);

  function finish() {
    setPhase((current) => current === "playing" ? "fading" : current);
  }

  return <>
    <div inert={visible}>{children}</div>
    {visible && <div
      className={cn("fixed inset-0 z-50 flex items-center justify-center bg-[#FFFFFF] transition-opacity duration-500 motion-reduce:transition-none", phase === "fading" && "opacity-0")}
    >
      <span role="status" className="sr-only">Cargando KÓRTEX...</span>
      <video
        ref={videoRef}
        src="/videos/kortex-intro.mp4"
        autoPlay
        muted
        playsInline
        aria-hidden="true"
        className="max-h-dvh w-full max-w-[800px] object-contain [mask-image:radial-gradient(ellipse_closest-side,black_81%,transparent)]"
        onLoadedMetadata={() => {
          if (videoRef.current) videoRef.current.playbackRate = 1.6;
        }}
        onEnded={finish}
        onError={finish}
      />
    </div>}
  </>;
}
