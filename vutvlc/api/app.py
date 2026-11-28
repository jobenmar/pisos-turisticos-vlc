"""Aplicación web: API JSON (/api/...) y páginas HTML para móvil."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from vutvlc.db import connect
from vutvlc.normalize.refcat import clean_rc, is_valid_rc, rc14
from vutvlc.search.index import autocomplete
from vutvlc.search.lookup import BuildingResult, building, portal, unit

ATRIBUCION = (
    "Fuente: Registro de Turismo de la Comunitat Valenciana, Generalitat Valenciana (CC BY 4.0)"
    " y Dirección General del Catastro."
)
DIAS_DESACTUALIZADO = 3
LIMITE_API = "60/minute"
CARPETA = Path(__file__).parent

app = FastAPI(title="Buscador de viviendas turísticas registradas en València")
app.mount("/static", StaticFiles(directory=CARPETA / "static"), name="static")
templates = Jinja2Templates(directory=CARPETA / "templates")

# Límite de peticiones por IP en la API: frena a quien quiera descargarse
# todo a base de consultas (y protege la licencia del Catastro).
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


def get_conn() -> Iterator[psycopg.Connection]:
    """Una conexión por petición. En los tests se sustituye por la de pruebas."""
    with connect() as conn:
        yield conn


# --- Estado de los datos -----------------------------------------------------

def estado_datos(conn: psycopg.Connection) -> dict:
    ultima_rtcv = conn.execute(
        "SELECT max(creada_en) FROM ingesta WHERE fuente = 'rtcv' AND resultado = 'ok'"
    ).fetchone()[0]
    catastro_carga = conn.execute(
        "SELECT max(creada_en) FROM ingesta WHERE fuente = 'catastro_cat' AND resultado = 'ok'"
    ).fetchone()[0]
    catastro_datos = conn.execute("SELECT max(fecha_carga) FROM catastro_inmueble").fetchone()[0]
    registradas, bajas = conn.execute(
        "SELECT count(*) FILTER (WHERE estado = 'alta'), count(*) FILTER (WHERE estado = 'baja')"
        " FROM vivienda_turistica WHERE cod_provincia = '46' AND cod_municipio_ine = '250'"
    ).fetchone()
    ultima = ultima_rtcv.date() if ultima_rtcv else None
    return {
        "ultima_ingesta_ok": ultima,
        "desactualizado": ultima is None or date.today() - ultima > timedelta(days=DIAS_DESACTUALIZADO),
        "catastro_fecha_datos": catastro_datos,
        "catastro_fecha_acceso": catastro_carga.date() if catastro_carga else None,
        "totales": {"registradas": registradas, "bajas": bajas},
    }


# --- API JSON -----------------------------------------------------------------

def _no_encontrado() -> JSONResponse:
    return JSONResponse({"error": "no_encontrado"}, status_code=404)


@app.get("/api/autocompletar")
@limiter.limit(LIMITE_API)
def api_autocompletar(request: Request, q: str = "", conn=Depends(get_conn)):
    return autocomplete(conn, q)


@app.get("/api/edificio/{rc14_edificio}")
@limiter.limit(LIMITE_API)
def api_edificio(request: Request, rc14_edificio: str, conn=Depends(get_conn)):
    return building(conn, clean_rc(rc14_edificio) or "") or _no_encontrado()


@app.get("/api/inmueble/{referencia}")
@limiter.limit(LIMITE_API)
def api_inmueble(request: Request, referencia: str, conn=Depends(get_conn)):
    rc = clean_rc(referencia) or ""
    if len(rc) == 14:
        return RedirectResponse(f"/api/edificio/{rc}", status_code=307)
    if not is_valid_rc(rc):
        # Nunca "no_consta": una referencia mal escrita no dice nada del piso.
        return JSONResponse({"error": "referencia_no_valida"}, status_code=422)
    return unit(conn, rc) or _no_encontrado()


@app.get("/api/portal")
@limiter.limit(LIMITE_API)
def api_portal(request: Request, clave: str, conn=Depends(get_conn)):
    return portal(conn, clave) or _no_encontrado()


@app.get("/api/estado")
@limiter.limit(LIMITE_API)
def api_estado(request: Request, conn=Depends(get_conn)):
    return estado_datos(conn)


# --- Páginas HTML -------------------------------------------------------------

def _fecha(valor: date | datetime | None) -> str:
    return valor.strftime("%d/%m/%Y") if valor else ""


def _enlace_catastro(rc14_edificio: str) -> str:
    """Ficha del edificio en la Sede Electrónica del Catastro."""
    return (
        "https://www1.sedecatastro.gob.es/CYCBienInmueble/OVCListaBienes.aspx"
        f"?rc1={rc14_edificio[:7]}&rc2={rc14_edificio[7:14]}"
    )


templates.env.filters["fecha"] = _fecha
templates.env.globals["ATRIBUCION"] = ATRIBUCION


def _pagina(request: Request, conn, plantilla: str, status_code: int = 200, **contexto) -> HTMLResponse:
    return templates.TemplateResponse(
        request, plantilla, {"estado": estado_datos(conn), **contexto}, status_code=status_code
    )


def _pagina_edificio(request: Request, conn, resultado: BuildingResult, rc20: str | None):
    con_registro = [u for u in resultado.unidades if u.registros or u.rc20 == rc20]
    sin_registro = [u for u in resultado.unidades if not (u.registros or u.rc20 == rc20)]
    return _pagina(
        request, conn, "edificio.html",
        edificio=resultado,
        con_registro=con_registro,
        sin_registro=sin_registro,
        destacado=rc20,
        enlace_catastro=_enlace_catastro(resultado.rc14) if resultado.rc14 else None,
    )


@app.get("/", response_class=HTMLResponse)
def pagina_inicio(request: Request, conn=Depends(get_conn)):
    return _pagina(request, conn, "index.html")


@app.get("/edificio/{rc14_edificio}", response_class=HTMLResponse)
def pagina_edificio(request: Request, rc14_edificio: str, rc20: str | None = None, conn=Depends(get_conn)):
    resultado = building(conn, clean_rc(rc14_edificio) or "")
    if resultado is None:
        return _pagina(request, conn, "no_encontrado.html", status_code=404)
    return _pagina_edificio(request, conn, resultado, clean_rc(rc20))


@app.get("/portal", response_class=HTMLResponse)
def pagina_portal(request: Request, clave: str, conn=Depends(get_conn)):
    resultado = portal(conn, clave)
    if resultado is None:
        return _pagina(request, conn, "no_encontrado.html", status_code=404)
    return _pagina_edificio(request, conn, resultado, None)


@app.get("/referencia", response_class=HTMLResponse)
def pagina_referencia(request: Request, rc: str = "", conn=Depends(get_conn)):
    referencia = clean_rc(rc) or ""
    if len(referencia) == 14:
        return RedirectResponse(f"/edificio/{referencia}", status_code=303)
    if not is_valid_rc(referencia):
        return _pagina(request, conn, "no_encontrado.html", status_code=422, referencia_invalida=rc)
    return RedirectResponse(f"/edificio/{rc14(referencia)}?rc20={quote(referencia)}", status_code=303)
