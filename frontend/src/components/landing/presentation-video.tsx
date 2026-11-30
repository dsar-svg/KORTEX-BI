"use client";

import { useRef, useState } from "react";
import { SolarIcon } from "@/components/ui/solar-icon";
import styles from "./landing.module.css";

const videoSource = "/videos/kortex-presentacion.mp4";

export function PresentationVideo() {
  const dialog = useRef<HTMLDialogElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [failed, setFailed] = useState(false);

  function open() {
    setFailed(false);
    dialog.current?.showModal();
    const player = video.current;
    if (player?.error) player.load();
    if (player) void player.play().catch(() => { if (player.error) setFailed(true); });
  }

  return (
    <>
      <button className={styles.videoTrigger} type="button" aria-haspopup="dialog" onClick={open}>
        <span className={styles.videoPlay}><SolarIcon name="play" size={19} /></span>
        <span>Ver presentación</span>
      </button>
      <dialog ref={dialog} className={`${styles.dialog} ${styles.videoDialog}`} aria-labelledby="presentation-title"
        onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close(); }}
        onClose={() => video.current?.pause()}>
        <div className={styles.videoDialogHeader}>
          <h2 id="presentation-title">Conoce KÓRTEX</h2>
          <button type="button" className={styles.dialogClose} onClick={() => dialog.current?.close()} aria-label="Cerrar video">
            <SolarIcon name="close-circle" size={25} />
          </button>
        </div>
        <video ref={video} src={videoSource} poster="/videos/kortex-presentacion.webp" preload="none" controls playsInline
          aria-label="Presentación de KÓRTEX" onError={() => setFailed(true)}>
          <track kind="captions" src="/videos/kortex-presentacion-es.vtt" srcLang="es" label="Español" default />
        </video>
        {failed && <p className={styles.videoError} role="status">No se pudo reproducir el video. <a href={videoSource}>Abrir archivo MP4</a></p>}
      </dialog>
    </>
  );
}
