"""Carga de inmuebles del Catastro y cruce con las viviendas sin referencia."""

from collections.abc import Iterable
from datetime import date

import psycopg

from vutvlc.normalize.address import normalize_text
from vutvlc.sources.catastro_cat import CatastroInmueble

COLUMNAS = (
    "rc20", "rc14", "cod_via", "via_sigla", "via_nombre", "via_nombre_norm",
    "numero", "escalera", "planta", "puerta", "uso", "superficie", "fecha_carga",
)


def load_catastro(conn: psycopg.Connection, inmuebles: Iterable[CatastroInmueble], fecha: date) -> int:
    """Sustituye por completo los inmuebles cargados. Devuelve cuántos hay."""
    cargados = 0
    with conn.transaction():
        conn.execute("TRUNCATE catastro_inmueble")
        # COPY es la forma más rápida de meter muchas filas en PostgreSQL:
        # envía los datos en bloque en vez de una sentencia INSERT por fila.
        with conn.cursor() as cur, cur.copy(f"COPY catastro_inmueble ({', '.join(COLUMNAS)}) FROM STDIN") as copy:
            for i in inmuebles:
                copy.write_row((
                    i.rc20, i.rc14, i.cod_via, i.via_sigla, i.via_nombre,
                    normalize_text(i.via_nombre) if i.via_nombre else None,
                    i.numero, i.escalera, i.planta, i.puerta, i.uso, i.superficie, fecha,
                ))
                cargados += 1
        conn.execute(
            "INSERT INTO ingesta (fuente, resultado, filas_total) VALUES ('catastro_cat', 'ok', %s)",
            (cargados,),
        )
    return cargados


def resolve_missing_rc(conn: psycopg.Connection) -> int:
    """Rellena la referencia de las viviendas de València que no la tienen válida.

    Cruza por vía normalizada, número, planta y puerta con el Catastro. La
    escalera solo se exige si las dos fuentes la indican. Solo se asigna si
    hay exactamente un inmueble candidato: ante la duda, no se asigna.
    """
    with conn.transaction():
        resultado = conn.execute(
            """
            WITH candidatos AS (
                SELECT v.signatura, min(c.rc20) AS rc20, count(*) AS n
                FROM vivienda_turistica v
                JOIN catastro_inmueble c
                  ON c.via_nombre_norm = v.via_nombre_norm
                 AND c.numero = v.numero
                 AND c.planta = v.planta
                 AND c.puerta = v.puerta
                 AND (v.escalera IS NULL OR c.escalera IS NULL OR c.escalera = v.escalera)
                WHERE v.cod_provincia = '46' AND v.cod_municipio_ine = '250'
                  AND NOT v.rc_valida
                  AND v.planta IS NOT NULL AND v.puerta IS NOT NULL
                GROUP BY v.signatura
            )
            UPDATE vivienda_turistica v
               SET ref_catastral = c.rc20, rc14 = left(c.rc20, 14),
                   rc_valida = TRUE, rc_origen = 'cruce_direccion'
              FROM candidatos c
             WHERE c.signatura = v.signatura AND c.n = 1
            """
        )
        return resultado.rowcount


def resolve_missing_rc14(conn: psycopg.Connection) -> int:
    """Asigna el edificio (rc14) a las viviendas de València que siguen sin él.

    Para las viviendas sin planta ni puerta (o sin un piso que case) no
    podemos saber el inmueble exacto, pero si la calle y el número llevan a
    una única parcela del Catastro, sí sabemos en qué edificio están. En la
    búsqueda aparecerán como "registro sin piso concreto en este edificio".
    """
    with conn.transaction():
        resultado = conn.execute(
            """
            WITH candidatos AS (
                SELECT v.signatura, min(c.rc14) AS rc14, count(DISTINCT c.rc14) AS n
                FROM vivienda_turistica v
                JOIN catastro_inmueble c
                  ON c.via_nombre_norm = v.via_nombre_norm AND c.numero = v.numero
                WHERE v.cod_provincia = '46' AND v.cod_municipio_ine = '250'
                  AND v.rc14 IS NULL
                GROUP BY v.signatura
            )
            UPDATE vivienda_turistica v
               SET rc14 = c.rc14, rc_origen = 'cruce_direccion'
              FROM candidatos c
             WHERE c.signatura = v.signatura AND c.n = 1
            """
        )
        return resultado.rowcount
