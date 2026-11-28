import gzip
from datetime import date

import pytest

from vutvlc.ingest.catastro_load import load_catastro, resolve_missing_rc, resolve_missing_rc14
from vutvlc.normalize.refcat import is_valid_rc, rc_control
from vutvlc.sources.catastro_cat import CatastroInmueble, parse_cat

# Los registros de prueba son sintéticos: la licencia del Catastro no permite
# difundir sus datos originales, y el repositorio puede ser público.
PARCELA = "4818501YJ2741H"
FECHA = date(2026, 8, 14)


def rc(parcela: str, cargo: int) -> str:
    rc18 = f"{parcela}{cargo:04d}"
    return rc18 + rc_control(rc18)


def linea15(
    rc20: str, *, municipio="900", cod_via="00664", sigla="CL", via="CUENCA", numero="0051",
    letra=" ", bloque="", escalera="", planta="", puerta="", uso="V", superficie=62,
) -> str:
    """Construye un registro tipo 15 (inmueble) de 1000 caracteres."""
    campos = {  # posición inicial (1-based) → valor
        1: "15", 24: "46", 26: municipio, 29: "UR", 31: rc20[:14], 45: rc20[14:18],
        49: rc20[18:20], 93: "46", 95: "VALENCIA".ljust(25), 120: municipio, 123: "250",
        196: cod_via, 201: sigla.ljust(5), 206: via.ljust(25), 231: numero, 235: letra,
        246: bloque.ljust(4), 250: escalera.ljust(2), 252: planta.ljust(3), 255: puerta.ljust(3),
        283: "46007", 428: uso, 442: f"{superficie:010d}",
    }
    linea = [" "] * 1000
    for inicio, valor in campos.items():
        linea[inicio - 1 : inicio - 1 + len(valor)] = valor
    return "".join(linea)


def escribir_cat(tmp_path, lineas, comprimido=True):
    contenido = "\n".join(["01" + " " * 998, *lineas, "90" + " " * 998]).encode("latin-1")
    ruta = tmp_path / ("muestra.CAT.gz" if comprimido else "muestra.CAT")
    ruta.write_bytes(gzip.compress(contenido) if comprimido else contenido)
    return ruta


@pytest.fixture
def edificio(tmp_path):
    """CL CUENCA 51: dos pisos en la planta 1, uno en la 2 y un bajo."""
    return escribir_cat(
        tmp_path,
        [
            linea15(rc(PARCELA, 1), escalera="1", planta="00", puerta="01", uso="C"),
            linea15(rc(PARCELA, 2), escalera="1", planta="01", puerta="01"),
            linea15(rc(PARCELA, 3), escalera="1", planta="01", puerta="02"),
            linea15(rc(PARCELA, 4), escalera="1", planta="02", puerta="01"),
            linea15(rc("5227319YJ2752G", 1), cod_via="00899", via="FOYOS", numero="0008",
                    escalera="S", planta="UE", puerta="LO", uso="M", superficie=0),
            linea15(rc("5130618YJ2753A", 1), via="PINTOR ZARIÑENA", numero="0012", letra="B",
                    planta="BO", puerta="01", uso="A"),
            linea15(rc("1111111YJ1111A", 1), municipio="001"),  # otro municipio
        ],
    )


def test_parse_type15_fields(edificio):
    inmuebles = {i.rc20: i for i in parse_cat(edificio)}

    piso = inmuebles[rc(PARCELA, 3)]
    assert piso == CatastroInmueble(
        rc20=rc(PARCELA, 3), rc14=PARCELA, cod_via="00664", via_sigla="CL", via_nombre="CUENCA",
        numero="51", escalera="1", planta="01", puerta="02", uso="V", superficie=62,
    )


def test_parse_only_municipio_900(edificio):
    assert len(list(parse_cat(edificio))) == 6


def test_parse_number_letter_and_latin1(edificio):
    inmueble = next(i for i in parse_cat(edificio) if i.via_nombre == "PINTOR ZARIÑENA")

    assert (inmueble.numero, inmueble.planta) == ("12B", "00")


def test_parse_suelo_has_no_floor(edificio):
    solar = next(i for i in parse_cat(edificio) if i.via_nombre == "FOYOS")

    assert (solar.escalera, solar.planta, solar.puerta) == (None, None, None)


def test_parse_uncompressed(tmp_path):
    ruta = escribir_cat(tmp_path, [linea15(rc(PARCELA, 2), planta="01", puerta="01")], comprimido=False)

    assert [i.rc20 for i in parse_cat(ruta)] == [rc(PARCELA, 2)]


def test_all_rcs_valid(edificio):
    assert all(is_valid_rc(i.rc20) for i in parse_cat(edificio))


def test_load_replaces(db, edificio):
    load_catastro(db, parse_cat(edificio), FECHA)
    menos = [i for i in parse_cat(edificio) if i.rc14 == PARCELA]

    cargados = load_catastro(db, menos, FECHA)

    assert cargados == 4
    assert db.execute("SELECT count(*) FROM catastro_inmueble").fetchone()[0] == 4
    norm, fecha = db.execute(
        "SELECT via_nombre_norm, fecha_carga FROM catastro_inmueble WHERE rc20 = %s", (rc(PARCELA, 2),)
    ).fetchone()
    assert (norm, fecha) == ("CUENCA", FECHA)
    assert db.execute(
        "SELECT fuente, resultado, filas_total FROM ingesta ORDER BY id DESC LIMIT 1"
    ).fetchone() == ("catastro_cat", "ok", 4)


def insertar_vivienda(db, signatura, *, via="CUENCA", numero="51", escalera=None, planta="01",
                      puerta="02", ref=None, valida=False):
    db.execute(
        "INSERT INTO vivienda_turistica (signatura, signatura_num, ref_catastral, rc_valida,"
        " direccion_raw, via_nombre, via_nombre_norm, numero, escalera, planta, puerta,"
        " cod_provincia, cod_municipio_ine, estado)"
        " VALUES (%s, 1, %s, %s, 'x', %s, %s, %s, %s, %s, %s, '46', '250', 'alta')",
        (signatura, ref, valida, via, via, numero, escalera, planta, puerta),
    )


def rc_de(db, signatura):
    return db.execute(
        "SELECT ref_catastral, rc14, rc_valida, rc_origen FROM vivienda_turistica WHERE signatura = %s",
        (signatura,),
    ).fetchone()


def test_resolve_missing_rc(db, edificio):
    load_catastro(db, parse_cat(edificio), FECHA)
    insertar_vivienda(db, "CV-VUT0000001-V", escalera="1")
    insertar_vivienda(db, "CV-VUT0000002-V", planta="02", puerta="01", ref="4818501YJ2741H0004", valida=False)

    resueltas = resolve_missing_rc(db)

    assert resueltas == 2
    assert rc_de(db, "CV-VUT0000001-V") == (rc(PARCELA, 3), PARCELA, True, "cruce_direccion")
    assert rc_de(db, "CV-VUT0000002-V")[0] == rc(PARCELA, 4)


def test_resolve_ignores_missing_escalera_on_one_side(db, edificio):
    load_catastro(db, parse_cat(edificio), FECHA)
    insertar_vivienda(db, "CV-VUT0000001-V", escalera=None)  # el RTCV no trae escalera

    assert resolve_missing_rc(db) == 1


def test_resolve_ambiguous_skips(db, tmp_path):
    # Dos inmuebles con la misma vía, número, planta y puerta (distinta escalera).
    ruta = escribir_cat(tmp_path, [
        linea15(rc(PARCELA, 2), escalera="1", planta="01", puerta="02"),
        linea15(rc(PARCELA, 3), escalera="2", planta="01", puerta="02"),
    ])
    load_catastro(db, parse_cat(ruta), FECHA)
    insertar_vivienda(db, "CV-VUT0000001-V")  # sin escalera: no sabemos cuál es

    assert resolve_missing_rc(db) == 0
    assert rc_de(db, "CV-VUT0000001-V") == (None, None, False, None)


def test_resolve_rc14_building_only(db, edificio):
    # Vivienda sin planta ni puerta: no sabemos el piso, pero sí el edificio.
    load_catastro(db, parse_cat(edificio), FECHA)
    insertar_vivienda(db, "CV-VUT0000001-V", planta=None, puerta=None)

    assert resolve_missing_rc(db) == 0
    assert resolve_missing_rc14(db) == 1
    assert rc_de(db, "CV-VUT0000001-V") == (None, PARCELA, False, "cruce_direccion")


def test_resolve_rc14_ambiguous_skips(db, tmp_path):
    # Dos parcelas distintas con la misma calle y número.
    ruta = escribir_cat(tmp_path, [
        linea15(rc(PARCELA, 2), planta="01", puerta="01"),
        linea15(rc("5130618YJ2753A", 1), planta="01", puerta="01"),
    ])
    load_catastro(db, parse_cat(ruta), FECHA)
    insertar_vivienda(db, "CV-VUT0000001-V", planta=None, puerta=None)

    assert resolve_missing_rc14(db) == 0


def test_resolve_rc14_keeps_existing(db, edificio):
    load_catastro(db, parse_cat(edificio), FECHA)
    insertar_vivienda(db, "CV-VUT0000001-V", ref=rc(PARCELA, 2), valida=True)
    db.execute("UPDATE vivienda_turistica SET rc14 = %s", (PARCELA,))

    assert resolve_missing_rc14(db) == 0


def test_resolve_keeps_valid_rc(db, edificio):
    load_catastro(db, parse_cat(edificio), FECHA)
    insertar_vivienda(db, "CV-VUT0000001-V", ref=rc(PARCELA, 2), valida=True)

    assert resolve_missing_rc(db) == 0
    assert rc_de(db, "CV-VUT0000001-V")[0] == rc(PARCELA, 2)
