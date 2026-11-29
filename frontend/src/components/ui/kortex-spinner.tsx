export function KortexSpinner({ label = "Sincronizando datos..." }: { label?: string }) {
  return <div role="status" className="flex flex-col items-center gap-3 text-center">
    <div className="relative grid size-14 place-items-center" aria-hidden="true">
      <span className="absolute inset-0 rounded-full border border-primary/25 motion-safe:animate-ping [animation-duration:2s]" />
      <svg className="relative size-8" viewBox="15 2 162 188" fill="none">
        <path fill="#0F4C81" d="M18 50 96 5l78 45-100 58V60L54 71v47l-36 21Z" />
        <path fill="#0B132B" d="M174 50v99l-71-41 46-26-17-9ZM97 163l33-19 22 12-55 30Z" />
        <path className="motion-safe:animate-pulse" fill="#0D9488" d="m18 139 36-21 20 12v-22l56 36-33 19v23Z" />
      </svg>
    </div>
    <span className="text-xs font-medium text-muted">{label}</span>
  </div>;
}
