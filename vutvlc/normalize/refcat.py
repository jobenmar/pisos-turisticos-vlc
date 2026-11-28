"""Referencia catastral: limpieza y validación de los caracteres de control.

Una referencia de inmueble tiene 20 caracteres:
- urbana:  7 de parcela + 7 de hoja del plano + 4 de inmueble + 2 de control
- rústica: provincia (2) + municipio (3) + sector (1) + polígono (3)
           + parcela (5) + 4 de inmueble + 2 de control
Los 14 primeros identifican la parcela o edificio.
"""

import re

PESOS = [13, 15, 12, 5, 4, 17, 9, 21, 3, 7, 1]
LETRAS = "MQWERTYUIOPASDFGHJKLBZX"


def clean_rc(s: str | None) -> str | None:
    """Pasa a mayúsculas y quita espacios y guiones. Devuelve None si queda vacía."""
    if s is None:
        return None
    limpia = re.sub(r"[\s-]", "", s).upper()
    return limpia or None


def _valor(c: str) -> int:
    # Dígito = su valor. Letra = posición en el alfabeto español, que incluye
    # la Ñ: A=1 … N=14, Ñ=15, O=16 … Z=27. Por eso las letras posteriores
    # a la N suman uno.
    return int(c) if c.isdigit() else ord(c) - 64 + (1 if c > "N" else 0)


def rc_control(rc18: str) -> str:
    """Calcula los 2 caracteres de control a partir de los 18 primeros.

    El primero se calcula con parcela (0-7) + inmueble (14-18); el segundo,
    con hoja (7-14) + inmueble (14-18).
    """
    return "".join(
        LETRAS[sum(_valor(c) * PESOS[i] for i, c in enumerate(cadena)) % 23]
        for cadena in (rc18[0:7] + rc18[14:18], rc18[7:14] + rc18[14:18])
    )


def is_valid_rc(rc: str) -> bool:
    """True si tiene 20 caracteres alfanuméricos y el control cuadra."""
    if not re.fullmatch(r"[0-9A-Z]{20}", rc):
        return False
    return rc_control(rc[:18]) == rc[18:]


def rc14(rc: str) -> str:
    """Los 14 primeros caracteres: la parcela o edificio."""
    return rc[:14]
