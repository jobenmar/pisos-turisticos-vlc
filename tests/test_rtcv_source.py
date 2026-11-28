import csv
import io
from datetime import date
from pathlib import Path

import httpx
import pytest

from vutvlc.sources.rtcv import (
    RtcvFormatError,
    fetch_metadata,
    parse_rtcv_csv,
    validate,
)

FIXTURE = Path(__file__).parent / "fixtures" / "rtcv_small.csv"
PACKAGE_SHOW = "https://dadesobertes.gva.es/api/3/action/package_show?id=tur-gestur-vt"


def _reordenar_con_bom(data: bytes) -> bytes:
    """Mismo CSV con las columnas en orden inverso y un BOM al principio."""
    filas = list(csv.reader(io.StringIO(data.decode("utf-8")), delimiter=";"))
    salida = io.StringIO()
    csv.writer(salida, delimiter=";", lineterminator="\n").writerows(
        list(reversed(fila)) for fila in filas
    )
    return ("﻿" + salida.getvalue()).encode("utf-8")


def _quitar_columna(data: bytes, columna: str) -> bytes:
    lector = csv.DictReader(io.StringIO(data.decode("utf-8")), delimiter=";")
    campos = [c for c in lector.fieldnames if c != columna]
    salida = io.StringIO()
    escritor = csv.DictWriter(salida, campos, delimiter=";", extrasaction="ignore", lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(lector)
    return salida.getvalue().encode("utf-8")


def test_parse_by_header_name():
    original = FIXTURE.read_bytes()

    assert parse_rtcv_csv(_reordenar_con_bom(original)) == parse_rtcv_csv(original)


def test_parse_types():
    filas = {f.signatura: f for f in parse_rtcv_csv(FIXTURE.read_bytes())}

    quart = filas["CV-VUT0048831-V"]
    assert quart.fecha_alta == date(2017, 1, 11)
    assert quart.superficie == 132.0
    assert quart.plazas_totales == 4
    assert quart.dormitorios == 2
    assert quart.rural is False and quart.estudio is False
    assert quart.ref_catastral == "5331221YJ2753A0003ZO"
    sin_rc = filas["CV-VUT0052177-V"]
    assert sin_rc.ref_catastral is None
    assert sin_rc.superficie is None
    assert sin_rc.cp is None


@pytest.mark.parametrize(
    "valor,esperado",
    [("132.00", 132.0), ("1.330.00", 1330.0), ("18.094.00", 18094.0), (".99", 0.99), ("", None)],
)
def test_parse_superficie_formats(valor, esperado):
    # Formatos reales del CSV: el último punto es el decimal y los
    # anteriores, separadores de miles.
    lector = csv.DictReader(io.StringIO(FIXTURE.read_text("utf-8")), delimiter=";")
    fila = next(lector)
    fila["superficie"] = valor
    salida = io.StringIO()
    escritor = csv.DictWriter(salida, lector.fieldnames, delimiter=";", lineterminator="\n")
    escritor.writeheader()
    escritor.writerow(fila)

    assert parse_rtcv_csv(salida.getvalue().encode("utf-8"))[0].superficie == esperado


def test_parse_counts_fixture():
    filas = parse_rtcv_csv(FIXTURE.read_bytes())

    assert len(filas) == 20
    assert sum(1 for f in filas if f.cod_provincia == "46" and f.cod_municipio == "250") == 12


def test_fetch_metadata(httpx_mock):
    httpx_mock.add_response(
        url=PACKAGE_SHOW,
        json={
            "success": True,
            "result": {
                "resources": [
                    {"format": "JSON", "url": "https://x/lista.json", "last_modified": "2026-11-25T15:28:06"},
                    {"format": "CSV", "url": "https://x/lista.csv", "last_modified": "2026-11-25T15:27:11"},
                ]
            },
        },
    )

    with httpx.Client() as client:
        meta = fetch_metadata(client, "tur-gestur-vt")

    assert meta.url == "https://x/lista.csv"
    assert meta.last_modified == "2026-11-25T15:27:11"
    assert meta.dataset == "tur-gestur-vt"


def test_validate_drop():
    filas = parse_rtcv_csv(FIXTURE.read_bytes())  # 20 filas, 12 de València

    resultado = validate(filas, prev_total=100, prev_valencia=12)

    assert resultado.ok is False
    assert "90%" in resultado.motivo
    assert (resultado.filas_total, resultado.filas_valencia) == (20, 12)


def test_validate_drop_valencia():
    filas = parse_rtcv_csv(FIXTURE.read_bytes())

    resultado = validate(filas, prev_total=20, prev_valencia=20)

    assert resultado.ok is False
    assert "València" in resultado.motivo


def test_validate_first_run():
    filas = parse_rtcv_csv(FIXTURE.read_bytes())

    assert validate(filas, prev_total=None, prev_valencia=None).ok is True


def test_validate_missing_header():
    sin_signatura = _quitar_columna(FIXTURE.read_bytes(), "signatura")

    with pytest.raises(RtcvFormatError, match="signatura"):
        parse_rtcv_csv(sin_signatura)
