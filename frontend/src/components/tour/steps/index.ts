/** Un paso del recorrido guiado. Sin `text` ni `selector`, la tarjeta sale al centro de la pantalla. */
export type TourStep = {
  title: string;
  body: string;
  /** Texto visible con que empieza el botón, título, etiqueta o columna que se resalta (sin distinguir mayúsculas). */
  text?: string;
  /** Selector CSS, cuando el elemento no tiene un texto propio (por ejemplo un campo de búsqueda). */
  selector?: string;
  /** Resalta la tarjeta, formulario o tabla que contiene al elemento, en vez del elemento solo. */
  area?: boolean;
};

import { analysis } from "./analysis";
import { billing } from "./billing";
import { finance } from "./finance";
import { stock } from "./stock";

/** Recorridos por ruta: la clave es la ruta exacta de la pantalla. */
export const tours: Record<string, TourStep[]> = { ...analysis, ...billing, ...stock, ...finance };
