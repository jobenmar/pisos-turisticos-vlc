"""Índice de direcciones y autocompletado.

El índice junta dos fuentes en la tabla ``direccion_busqueda``:
- las direcciones en crudo del RTCV (viviendas de València, en alta o de baja);
- los portales del Catastro, para que cualquier dirección de València sea
  buscable aunque no tenga ninguna vivienda turística.

No se indexan los pisos sueltos del Catastro: al elegir una sugerencia se va
a la página del edificio, que ya los lista. Así el índice tiene ~57.000 filas
en vez de ~750.000 y las búsquedas son mucho más rápidas.

Todo se guarda normalizado con ``texto_busqueda`` y se busca con trigramas
(pg_trgm), que toleran faltas, abreviaturas y palabras de más.
"""

import re
from dataclasses import dataclass

import psycopg

from vutvlc.normalize.address import normalize_sigla, normalize_text

LONGITUD_MINIMA = 3
UMBRAL_SIMILITUD = 0.5  # de 0 a 1: cuánto debe parecerse la consulta a una dirección
CANDIDATOS = 200  # filas que se puntúan antes de agrupar por edificio

# Artículos y partículas (castellano y valenciano). El Catastro los pone al
# final ("PZ AYUNTAMIENTO DEL") y la gente al principio ("plaza del
# Ayuntamiento"): quitándolos en los dos lados el orden deja de importar.
PARTICULAS = {"DE", "DEL", "LA", "LAS", "LOS", "EL", "L", "D", "DELS", "LES", "ELS", "LO", "I", "Y"}
# Abreviaturas habituales en los nombres de vía del Catastro.
ABREVIATURAS = {
    "DR": "DOCTOR", "DRA": "DOCTORA", "GRAL": "GENERAL", "PROF": "PROFESOR",
    "STA": "SANTA", "STO": "SANTO", "MTRO": "MAESTRO", "ARQ": "ARQUITECTO",
}

_NUMERO = re.compile(r"\b\d+[A-Z]?\b")


@dataclass(frozen=True)
class Suggestion:
    texto: str
    origen: str
    rc14: str | None
    rc20: str | None
    signatura: str | None
    clave_portal: str | None  # para viviendas sin edificio identificado (rc14 None)


def texto_busqueda(s: str) -> str:
    """Normaliza un texto para buscar: sigla unificada, sin partículas ni abreviaturas."""
    palabras = normalize_text(s).split()
    if not palabras:
        return ""
    sigla, resto = normalize_sigla(palabras[0]), palabras[1:]
    resto = [ABREVIATURAS.get(p, p) for p in resto if p not in PARTICULAS]
    return " ".join([sigla, *resto])


def _texto_portal(sigla: str | None, via: str | None, numero: str | None) -> str:
    return " ".join(p for p in (sigla, via, numero) if p)


def clave_portal(sigla: str | None, via: str | None, numero: str | None) -> str | None:
    """Dirección del portal normalizada ("CL CUENCA 51"); None si falta la vía o el número."""
    if not via or not numero:
        return None
    return texto_busqueda(_texto_portal(sigla, via, numero))


def rebuild_index(conn: psycopg.Connection) -> int:
    """Reconstruye el índice entero. Devuelve el número de filas."""
    viviendas = conn.execute(
        "SELECT direccion_raw, signatura, rc14, CASE WHEN rc_valida THEN ref_catastral END,"
        " via_sigla, via_nombre, numero"
        " FROM vivienda_turistica WHERE cod_provincia = '46' AND cod_municipio_ine = '250'"
    ).fetchall()
    portales = conn.execute(
        "SELECT DISTINCT via_sigla, via_nombre, numero, rc14 FROM catastro_inmueble"
        " WHERE via_nombre IS NOT NULL"
    ).fetchall()

    filas = [
        (texto_busqueda(direccion), direccion, "rtcv", rc14, rc20, signatura, clave_portal(sigla, via, numero))
        for direccion, signatura, rc14, rc20, sigla, via, numero in viviendas
    ]
    for sigla, via, numero, rc14 in portales:
        texto = _texto_portal(sigla, via, numero)
        filas.append((texto_busqueda(texto), texto, "catastro", rc14, None, None, clave_portal(sigla, via, numero)))

    with conn.transaction():
        conn.execute("TRUNCATE direccion_busqueda RESTART IDENTITY")
        with conn.cursor() as cur, cur.copy(
            "COPY direccion_busqueda (texto_norm, texto_mostrar, origen, rc14, rc20, signatura, clave_portal)"
            " FROM STDIN"
        ) as copy:
            for fila in filas:
                copy.write_row(fila)
    return len(filas)


def autocomplete(conn: psycopg.Connection, q: str, limit: int = 10) -> list[Suggestion]:
    """Sugerencias para el texto escrito: una por edificio, las mejores primero."""
    consulta = texto_busqueda(q)
    if len(consulta) < LONGITUD_MINIMA:
        return []
    numeros = _NUMERO.findall(consulta)
    # El primer número es el del portal ("cuenca 51 1 2": 51, planta 1, puerta 2).
    # Expresión regular de PostgreSQL: el número como palabra entera (\m...\M).
    numero = rf"\m{numeros[0]}\M" if numeros else ""

    with conn.transaction():
        # El operador <% ("la consulta aparece dentro del texto") usa este
        # umbral y puede aprovechar el índice GIN de trigramas.
        conn.execute(
            "SELECT set_config('pg_trgm.word_similarity_threshold', %s, true)",
            (str(UMBRAL_SIMILITUD),),
        )
        filas = conn.execute(
            """
            WITH candidatos AS (
                -- 1. Las direcciones que más se parecen a la consulta.
                SELECT *, word_similarity(%(q)s, texto_norm) AS similitud,
                       (%(numero)s = '' OR texto_norm ~ %(numero)s) AS numero_exacto,
                       -- Edificio: el del Catastro; si no hay, el portal escrito
                       -- en el registro; y si tampoco, la propia vivienda.
                       coalesce(rc14, 'portal:' || clave_portal, 'vivienda:' || signatura) AS edificio
                FROM direccion_busqueda
                WHERE %(q)s <%% texto_norm
                ORDER BY similitud DESC
                LIMIT %(candidatos)s
            ),
            por_edificio AS (
                -- 2. Una sola fila por edificio: la que mejor encaja.
                SELECT DISTINCT ON (edificio) edificio, rc14, signatura, clave_portal, origen,
                       texto_mostrar, numero_exacto, similitud,
                       bool_or(origen = 'rtcv') OVER (PARTITION BY edificio) AS tiene_registro
                FROM candidatos
                ORDER BY edificio, numero_exacto DESC, similitud DESC
            )
            -- 3. Para cada edificio se muestra su portal del Catastro, salvo que
            --    el portal no lleve el número buscado y el texto que ha encajado
            --    sí (edificio de esquina: el registro dice "Blasco Ibáñez 100" y
            --    el Catastro "PZ Honduras 35").
            SELECT CASE WHEN portal.numero_ok OR NOT e.numero_exacto
                        THEN coalesce(portal.texto_mostrar, e.texto_mostrar)
                        ELSE e.texto_mostrar END,
                   CASE WHEN portal.texto_mostrar IS NOT NULL AND (portal.numero_ok OR NOT e.numero_exacto)
                        THEN 'catastro' ELSE e.origen END,
                   e.rc14,
                   NULL,
                   CASE WHEN e.rc14 IS NULL AND e.clave_portal IS NULL THEN e.signatura END,
                   e.clave_portal
            FROM por_edificio e
            LEFT JOIN LATERAL (
                SELECT texto_mostrar, (%(numero)s = '' OR p.texto_norm ~ %(numero)s) AS numero_ok
                FROM direccion_busqueda p
                WHERE p.rc14 = e.rc14 AND p.origen = 'catastro'
                ORDER BY numero_ok DESC, length(p.texto_mostrar)
                LIMIT 1
            ) portal ON TRUE
            ORDER BY e.numero_exacto DESC, e.similitud DESC,
                     e.tiene_registro DESC,  -- en caso de empate, edificios con registro primero
                     length(coalesce(portal.texto_mostrar, e.texto_mostrar))
            LIMIT %(limit)s
            """,
            {"q": consulta, "numero": numero, "candidatos": CANDIDATOS, "limit": limit},
        ).fetchall()
    return [Suggestion(*fila) for fila in filas]
