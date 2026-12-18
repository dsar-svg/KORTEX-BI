"use client";
import { useEffect, useRef, useState, type ReactNode, type FormEvent } from "react";
import { enhanceLanding } from "./enhance-landing";
import { whatsappBusiness } from "./landing-data";

export function LandingShell({ children }: { children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [request, setRequest] = useState({ subject: "de KÓRTEX ERP", summary: "" });
  const [destination, setDestination] = useState("");
  useEffect(() => enhanceLanding(root.current!), []);

  function openDemo(button: HTMLElement) {
    const { demo, period, summary = "" } = button.dataset;
    const subject = demo ? "del plan " + demo + " con pago " + period : "de KÓRTEX ERP";
    setRequest({ subject, summary });
    setDestination("");
    const modal = dialog.current!;
    const form = modal.querySelector("form")!;
    form.reset();
    form.querySelectorAll("input").forEach((input) => input.setCustomValidity(""));
    modal.showModal();
    form.querySelector("input")?.focus();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const read = (name: string) => String(fields.get(name) ?? "").trim();
    const phone = read("phone");
    const number = form.elements.namedItem("phone") as HTMLInputElement;
    if (!/^[+\d\s().-]+$/.test(phone) || !/^\d{7,15}$/.test(phone.replace(/\D/g, ""))) {
      number.setCustomValidity("Ingresa un teléfono con código de país de 7 a 15 dígitos.");
      number.reportValidity();
      return;
    }
    const message = [
      "Hola, soy " +
        read("persona") +
        " de " +
        read("negocio") +
        ". Quisiera coordinar una demo " +
        request.subject +
        ".",
      request.summary,
      "Sistema actual: " + read("erp"),
      "WhatsApp: " + phone,
      "¿Qué horarios tienen disponibles?",
    ]
      .filter(Boolean)
      .join("\n");
    const url = "https://wa.me/" + whatsappBusiness + "?text=" + encodeURIComponent(message);
    setDestination(url);
    window.open(url, "_blank", "noopener,noreferrer");
  }

  return (
    <div
      className="kortex-home"
      id="inicio"
      ref={root}
      onClick={(event) => {
        const button = (event.target as Element).closest<HTMLElement>("[data-demo]");
        if (button) openDemo(button);
      }}
    >
      {children}
      <dialog
        id="demo"
        ref={dialog}
        aria-labelledby="demoTitle"
        aria-describedby="subject"
        onClick={(event) => {
          const modal = event.currentTarget;
          if (event.target !== modal) return;
          const box = modal.getBoundingClientRect();
          if (
            event.clientX < box.left ||
            event.clientX > box.right ||
            event.clientY < box.top ||
            event.clientY > box.bottom
          )
            modal.close();
        }}
      >
        <div className="top">
          <h3 id="demoTitle">Pide tu demo</h3>
          <button onClick={() => dialog.current?.close()} className="close" aria-label="Cerrar">
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="m5 5 14 14M5 19 19 5" />
            </svg>
          </button>
        </div>
        <p id="subject">Coordina una demostración {request.subject} por WhatsApp.</p>
        <form
          onSubmit={submit}
          onInput={(event) => {
            if (event.target instanceof HTMLInputElement) event.target.setCustomValidity("");
            setDestination("");
          }}
        >
          <label>
            Tu nombre
            <input
              name="persona"
              required
              pattern=".*\S.*"
              maxLength={80}
              autoComplete="name"
              placeholder="Nombre"
            />
          </label>
          <label>
            Tu negocio
            <input
              name="negocio"
              required
              pattern=".*\S.*"
              maxLength={100}
              autoComplete="organization"
              placeholder="Nombre de la empresa"
            />
          </label>
          <label>
            ¿Qué sistema usas hoy?
            <select name="erp" defaultValue="" required>
              <option value="" disabled>
                Selecciona una opción
              </option>
              <option>Odoo</option>
              <option>Profit Plus</option>
              <option>Saint</option>
              <option>Excel o Google Sheets</option>
              <option>Otro</option>
              <option>No uso un sistema</option>
            </select>
          </label>
          <label>
            Teléfono WhatsApp
            <input
              name="phone"
              type="tel"
              autoComplete="tel"
              placeholder="+58 412 123 4567"
              maxLength={25}
              required
            />
          </label>
          <button type="submit" className="btn">
            Continuar a WhatsApp{" "}
            <svg className="ic" aria-hidden="true" viewBox="0 0 24 24">
              <path d="M4 12h16m-7-7 7 7-7 7" />
            </svg>
          </button>
        </form>
        {destination && (
          <p id="message">
            <a target="_blank" href={destination} rel="noreferrer">
              Volver a abrir el mensaje en WhatsApp
            </a>
          </p>
        )}
        <small>
          Revisa y confirma el envío en WhatsApp.{" "}
          <a href="/legal/privacidad" target="_blank" rel="noopener">
            Privacidad
          </a>
        </small>
      </dialog>
    </div>
  );
}
