from pathlib import Path

import pytest

from vutvlc.normalize.address import (
    normalize_planta,
    normalize_puerta,
    normalize_sigla,
    normalize_text,
    parse_rtcv_address,
)

FIXTURE = Path(__file__).parent / "fixtures" / "direcciones_valencia.txt"

# Casos reales del CSV del RTCV:
# (sigla, vía, número, bloque, escalera, planta, puerta)
CASES = {
    "CL CUENCA, 51, Pl:00 Pt:01": ("CL", "CUENCA", "51", None, None, "00", "01"),
    "C LIRIO, 32 Bl:A Pl:B Pt:4": ("CL", "LIRIO", "32", "A", None, "00", "04"),
    "CL NAVELLOS, 10, Es:T Pl:OD Pt:OS": ("CL", "NAVELLOS", "10", None, None, None, None),
    "CL SENECA, 12, Es:1 Pl:B0 Pt:I4": ("CL", "SENECA", "12", None, "1", "00", "I4"),
    "DS GOLA DEL PUCHOL, 1A, Es:5 Pl:01 Pt:03": ("DS", "GOLA DEL PUCHOL", "1A", None, "5", "01", "03"),
    "PZ SAINETERO ARNICHES 3 ESC: 1 PL: BJ PTA: 4": ("PZ", "SAINETERO ARNICHES", "3", None, "1", "00", "04"),
    "PZ EQUIP CRONICA 4 Pl:00 Pt:A2 AP:5": ("PZ", "EQUIP CRONICA", "4", None, None, "00", "A2"),
    "CL SOLLANA 28 Es:1 Pl:BO Pt:4A1 TRASERA HERMANOS MARISTAS": ("CL", "SOLLANA", "28", None, "1", "00", "4A1"),
    "AV HERMANOS MARISTAS, 24 Pl:BJ Pt:B4": ("AV", "HERMANOS MARISTAS", "24", None, None, "00", "B4"),
}


@pytest.mark.parametrize("raw,exp", CASES.items())
def test_parse_cases(raw, exp):
    p = parse_rtcv_address(raw)
    assert (p.sigla, p.via, p.numero, p.bloque, p.escalera, p.planta, p.puerta) == exp


def test_unstructured_keeps_resto():
    p = parse_rtcv_address("CL MARINO ALBESA 19 BJ IZQ 4")
    assert (p.via, p.numero) == ("MARINO ALBESA", "19")
    assert p.resto == "BJ IZQ 4"


def test_via_norm_has_no_accents():
    assert parse_rtcv_address("CL ALCALÁ GALIANO, 16").via_norm == "ALCALA GALIANO"


def test_parse_rate_on_real_sample():
    lines = FIXTURE.read_text("utf-8").splitlines()
    ok = sum(1 for line in lines if (p := parse_rtcv_address(line)).via and p.numero)
    assert ok / len(lines) >= 0.97


def test_puerta_numerica_con_dos_digitos():
    # El Catastro escribe "06"; el RTCV a veces "6".
    assert normalize_puerta("6") == "06"
    assert normalize_puerta("235") == "235"
    assert normalize_puerta("IZ2") == "IZ2"


def test_planta_equivalences():
    assert {normalize_planta(x) for x in ["BJ", "B0", "BO", "B", "00", "0"]} == {"00"}
    assert normalize_planta("OD") is None
    assert normalize_puerta("OS") is None
    assert normalize_planta("1") == "01"


def test_sigla_synonyms():
    assert {normalize_sigla(x) for x in ["CALLE", "C", "Calle", "CARRER", "CL"]} == {"CL"}
    assert normalize_sigla("PLAÇA") == "PZ"
    assert normalize_sigla("AVINGUDA") == "AV"


def test_normalize_text():
    assert normalize_text("  Plaça  de l'Ajuntament, 1 ") == "PLACA DE L AJUNTAMENT 1"
    assert normalize_text("Muñoz Degraín") == "MUNOZ DEGRAIN"
