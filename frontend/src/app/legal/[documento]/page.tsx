import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";
import { whatsappBusiness } from "@/components/landing/landing-data";
import { SolarIcon } from "@/components/ui/solar-icon";

const documents = {
  privacidad: {
    title: "Privacidad de la demo",
    sections: [
      {
        title: "Datos de tu solicitud",
        text: "Los datos que ingresas en el formulario se usan para preparar un mensaje en WhatsApp. Puedes revisar el mensaje y decidir si lo envías. Si lo envías, KÓRTEX recibe tu nombre, empresa, ERP y teléfono para responder a la solicitud y coordinar la demostración.",
      },
      {
        title: "Panel y agente de ejemplo",
        text: "Las vistas interactivas de esta página usan datos ficticios. Probarlas no requiere credenciales ni una conexión con tu ERP.",
      },
    ],
  },
  terminos: {
    title: "Términos de uso de la demo",
    sections: [
      {
        title: "Alcance de la demostración",
        text: "El panel y el Agente Estratega muestran funciones del producto con datos ficticios. Los indicadores y los archivos de ejemplo sirven para explorar la experiencia.",
      },
      {
        title: "Planes e implementación",
        text: "Las tarifas publicadas se expresan en dólares estadounidenses. La implementación se cotiza según el ERP y la complejidad de la conexión. Solicitar una demostración no activa una suscripción ni genera un cobro.",
      },
    ],
  },
};

type LegalPageProps = { params: Promise<{ documento: string }> };

function getDocument(key: string) {
  if (key === "privacidad" || key === "terminos") return documents[key];
  notFound();
}

export function generateStaticParams() {
  return Object.keys(documents).map((documento) => ({ documento }));
}

export async function generateMetadata({ params }: LegalPageProps): Promise<Metadata> {
  return { title: `${getDocument((await params).documento).title} · KÓRTEX` };
}

export default async function LegalPage({ params }: LegalPageProps) {
  const document = getDocument((await params).documento);
  return (
    <main className="min-h-screen bg-canvas px-5 py-8 text-navy sm:py-14">
      <div className="mx-auto max-w-2xl">
        <Link href="/" aria-label="Inicio de KÓRTEX" className="inline-block rounded-lg">
          <Image src="/images/kortex-logo.png" alt="" width={96} height={96} />
        </Link>
        <article className="mt-7 rounded-2xl border border-line bg-white p-6 sm:p-10">
          <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">{document.title}</h1>
          {document.sections.map(({ title, text }) => (
            <section key={title} className="mt-6">
              <h2 className="text-lg font-semibold">{title}</h2>
              <p className="mt-2 leading-relaxed text-muted">{text}</p>
            </section>
          ))}
          <a className="mt-7 inline-flex items-center gap-2 font-semibold text-primary hover:underline"
            href={`https://wa.me/${whatsappBusiness}`} target="_blank" rel="noreferrer">
            Contactar a KÓRTEX por WhatsApp <SolarIcon name="arrow-right-up" size={17} />
          </a>
        </article>
        <Link href="/" className="mt-5 inline-flex font-semibold text-primary hover:underline">Volver al inicio</Link>
      </div>
    </main>
  );
}
