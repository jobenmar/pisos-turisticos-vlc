from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from vutvlc.ingest.initial_load import import_historico, initial_load
from vutvlc.sources.rtcv import ResourceMeta, RtcvRow
from vutvlc.sources.rtcv_historico import nueva_signatura, parse_historico_csv

FIXTURE = Path(__file__).parent / "fixtures" / "historico_small.csv"
META = ResourceMeta("tur-gestur-vt", "https://x/lista.csv", "2026-11-25T15:27:11")
PRIMERA = date(2026, 11, 25)

# Filas reales del histórico (enero de 2025) que hay en el fixture:
#   VT-51813V   ALTA  y sigue hoy     → la ingesta actual la deja en alta
#   VT-41595V   ALTA  y no está hoy   → baja con precisión "intervalo"
#   VT-32872V   BAJA  y está hoy      → reactivación
#   VT-30752V   BAJA  y no está hoy   → baja con la fecha exacta del histórico
#   BL000005V   bloque: otra modalidad, no se importa
#   VT-322156BM BAJA  serie de Benidorm, integrada en la serie A
SIGUE_HOY = "CV-VUT0051813-V"
REACTIVADA = "CV-VUT0032872-V"


def fila_actual(signatura: str) -> RtcvRow:
    return RtcvRow(
        signatura=signatura, ref_catastral=None, direccion="CL BOLSERIA, 2, Pl:02 Pt:2",
        cp="46001", cod_provincia="46", cod_municipio="250", municipio="VALÈNCIA",
        nombre=None, web=None, plazas_totales=2, dormitorios=1, superficie=50.0,
        rural=False, estudio=False, fecha_alta=date(2012, 4, 4),
    )


def vivienda(db, signatura):
    cur = db.execute(
        "SELECT estado, fecha_baja, fecha_baja_precision, via_nombre, numero, planta, puerta"
        " FROM vivienda_turistica WHERE signatura = %s",
        (signatura,),
    )
    fila = cur.fetchone()
    return dict(zip([c.name for c in cur.description], fila)) if fila else None


@pytest.fixture
def hist():
    return parse_historico_csv(FIXTURE.read_bytes())


def test_parse_latin1(hist):
    baja = next(f for f in hist if f.signatura_antigua == "VT-30752V")

    assert baja.direccion == "AVENIDA  DEL CID, 86, PISO 8, PUERTA 32"  # tal cual, con doble espacio
    assert baja.fecha_baja == date(2008, 2, 6)
    assert baja.fecha_alta == date(2006, 6, 22)
    assert (baja.estado, baja.via, baja.numero, baja.piso, baja.puerta) == ("BAJA", "DEL CID", "86", "8", "32")
    assert baja.municipio == "VALÈNCIA"


@pytest.mark.parametrize(
    "antigua,nueva",
    [
        ("VT-52177V", "CV-VUT0052177-V"),
        ("VT-514102A", "CV-VUT0514102-A"),
        ("VT-12345CS", "CV-VUT0012345-CS"),
        ("VT-322156BM", "CV-VUT0322156-A"),  # Benidorm pasó a la serie A
        ("BL000005V", None),  # bloque: no es una vivienda suelta
    ],
)
def test_nueva_signatura(antigua, nueva):
    assert nueva_signatura(antigua) == nueva


def test_hist_baja_imported(db, hist):
    insertadas = import_historico(db, hist)

    assert insertadas == 3  # VT-32872V, VT-30752V y VT-322156BM
    v = vivienda(db, "CV-VUT0030752-V")
    assert (v["estado"], v["fecha_baja"], v["fecha_baja_precision"]) == ("baja", date(2008, 2, 6), "exacta_gva")
    assert (v["via_nombre"], v["numero"], v["planta"], v["puerta"]) == ("DEL CID", "86", "08", "32")
    assert vivienda(db, "CV-VUT0322156-A")["estado"] == "baja"
    fuente, resultado = db.execute("SELECT fuente, resultado FROM ingesta").fetchone()
    assert (fuente, resultado) == ("rtcv_historico", "ok")


def test_bloques_not_imported(db, hist):
    initial_load(db, hist, [fila_actual(SIGUE_HOY)], meta=META, file_hash="h", today=PRIMERA)

    assert db.execute("SELECT count(*) FROM vivienda_turistica WHERE direccion_raw LIKE '%%BARRACA%%'").fetchone()[0] == 0


def test_old_new_link(db, hist):
    initial_load(db, hist, [fila_actual(SIGUE_HOY), fila_actual(REACTIVADA)], meta=META, file_hash="h", today=PRIMERA)

    assert db.execute("SELECT count(*) FROM vivienda_turistica WHERE signatura_num = 51813").fetchone()[0] == 1
    assert vivienda(db, SIGUE_HOY)["estado"] == "alta"


def test_interval_baja(db, hist):
    initial_load(db, hist, [fila_actual(SIGUE_HOY)], meta=META, file_hash="h", today=PRIMERA)

    v = vivienda(db, "CV-VUT0041595-V")
    assert (v["estado"], v["fecha_baja"], v["fecha_baja_precision"]) == ("baja", PRIMERA, "intervalo")
    eventos = db.execute(
        "SELECT fecha, tipo FROM vivienda_evento WHERE signatura = 'CV-VUT0041595-V'"
    ).fetchall()
    assert eventos == [(PRIMERA, "baja")]


def test_hist_baja_now_alta(db, hist):
    initial_load(db, hist, [fila_actual(SIGUE_HOY), fila_actual(REACTIVADA)], meta=META, file_hash="h", today=PRIMERA)

    v = vivienda(db, REACTIVADA)
    assert (v["estado"], v["fecha_baja"], v["fecha_baja_precision"]) == ("alta", None, None)
    eventos = db.execute(
        "SELECT fecha, tipo FROM vivienda_evento WHERE signatura = %s ORDER BY id", (REACTIVADA,)
    ).fetchall()
    assert (PRIMERA, "reactivacion") in eventos


def test_initial_load_result(db, hist):
    resultado = initial_load(db, hist, [fila_actual(SIGUE_HOY)], meta=META, file_hash="h", today=PRIMERA)

    assert (resultado.bajas_historicas, resultado.bajas_intervalo, resultado.ingesta.resultado) == (3, 1, "ok")


def test_baja_without_date_has_no_precision(db, hist):
    sin_fecha = [replace(f, fecha_baja=None) for f in hist if f.signatura_antigua == "VT-30752V"]

    import_historico(db, sin_fecha)

    v = vivienda(db, "CV-VUT0030752-V")
    assert (v["estado"], v["fecha_baja"], v["fecha_baja_precision"]) == ("baja", None, None)
