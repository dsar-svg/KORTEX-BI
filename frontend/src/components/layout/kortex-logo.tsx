import Image from "next/image";
import mark from "@/app/icon.png";

export const slogan = "Claridad en tus datos.";

export function KortexLogo({ showDescriptor = false }: { showDescriptor?: boolean }) {
  return <div className="flex items-center gap-2.5">
    <span className="relative grid size-9 shrink-0 place-items-center">
      <span aria-hidden="true" className="absolute inset-[32%_31%] bg-white" />
      <Image src={mark} alt="" width={36} height={36} loading="eager" className="relative" />
    </span>
    <div>
      <span className="block text-base leading-5 font-bold tracking-tight">KÓRTEX</span>
      {showDescriptor && <span className="block text-[11px] leading-4 font-medium text-sidebar/80">Analítica ERP</span>}
    </div>
  </div>;
}
