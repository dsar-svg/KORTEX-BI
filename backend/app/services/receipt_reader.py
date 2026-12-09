"""Lee un comprobante de pago (captura de pago móvil, Zelle, transferencia o PDF) y propone los datos del cobro."""
import base64
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation

import openai

from app.core.config import settings

METHODS = ["Efectivo USD", "Zelle", "Pago móvil", "Transferencia Bs", "Punto de venta", "Efectivo Bs", "Otro"]
FILE_TYPES = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
MAX_BYTES = 5 * 1024 * 1024
FIELDS = {
    "amount": {"type": ["number", "null"], "description": "Monto pagado, sin símbolo de moneda"},
    "currency": {"type": ["string", "null"], "enum": ["USD", "VES", None]},
    "paid_date": {"type": ["string", "null"], "description": "Fecha del pago en formato AAAA-MM-DD"},
    "reference": {"type": ["string", "null"], "description": "Número de referencia, operación o confirmación"},
    "method": {"type": ["string", "null"], "enum": [*METHODS, None]},
    "bank": {"type": ["string", "null"], "description": "Banco que RECIBIÓ el dinero (destino), p. ej. Banesco o Mercantil; null si no aparece"},
    "payer": {"type": ["string", "null"], "description": "Nombre o cédula/RIF de quien paga"},
}
PROMPT = ("Extrae los datos de este comprobante de pago venezolano. Los montos en Bs usan punto para miles y coma para "
          "decimales. Pago móvil y transferencias en bolívares son VES; Zelle y efectivo en dólares son USD. "
          "Usa null para lo que no se lea con claridad; no inventes datos.")


class ReaderError(RuntimeError):
    pass


def normalize(raw: dict) -> dict:
    """Limpia lo que devuelve el modelo: monto positivo, fecha válida y textos cortos."""
    result = {}
    try:
        amount = Decimal(str(raw.get("amount"))).quantize(Decimal("0.01"))
        if amount > 0:
            result["amount"] = amount
    except (InvalidOperation, TypeError, ValueError):
        pass
    if raw.get("currency") in ("USD", "VES"):
        result["currency"] = raw["currency"]
    if raw.get("method") in METHODS:
        result["method"] = raw["method"]
    try:
        result["paid_date"] = date.fromisoformat(str(raw.get("paid_date")))
    except ValueError:
        pass
    for key, limit in (("reference", 80), ("bank", 80), ("payer", 120)):
        value = re.sub(r"\s+", " ", str(raw.get(key) or "")).strip()
        if value:
            result[key] = value[:limit]
    return result


async def read_receipt(content: bytes, content_type: str) -> dict:
    key = settings().openai_api_key.get_secret_value()
    if not key:
        raise ReaderError("La lectura automática aún no está activada en este servidor (falta la clave de IA). Llena los datos a mano.")
    encoded = base64.b64encode(content).decode()
    document = ({"type": "file", "file": {"filename": "comprobante.pdf", "file_data": f"data:application/pdf;base64,{encoded}"}}
                if content_type == "application/pdf" else
                {"type": "image_url", "image_url": {"url": f"data:{content_type};base64,{encoded}"}})
    try:
        async with openai.AsyncOpenAI(api_key=key, timeout=30, max_retries=1) as client:
            completion = await client.chat.completions.create(
                model=settings().openai_model, max_completion_tokens=300,
                messages=[{"role": "user", "content": [{"type": "text", "text": PROMPT}, document]}],
                response_format={"type": "json_schema", "json_schema": {"name": "comprobante", "strict": True, "schema": {
                    "type": "object", "additionalProperties": False, "required": list(FIELDS), "properties": FIELDS}}})
        return normalize(json.loads(completion.choices[0].message.content or "{}"))
    except (openai.OpenAIError, json.JSONDecodeError) as error:
        raise ReaderError("No se pudo leer el comprobante. Llena los datos a mano.") from error


if __name__ == "__main__":  # autoprueba de la limpieza
    out = normalize({"amount": 1500.5, "currency": "VES", "paid_date": "2026-12-09", "reference": " 0012  3456 ", "method": "Pago móvil",
                     "bank": None, "payer": "V-12.345.678"})
    assert out == {"amount": Decimal("1500.50"), "currency": "VES", "paid_date": date(2026, 12, 9), "reference": "0012 3456",
                   "method": "Pago móvil", "payer": "V-12.345.678"}, out
    assert normalize({"amount": -3, "currency": "EUR", "paid_date": "09/12/2026", "method": "Cheque"}) == {}
    print("ok")
