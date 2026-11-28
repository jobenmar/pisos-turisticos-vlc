# Buscador de viviendas turísticas de València: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Construir un portal web público, móvil y en castellano. Debe decir si un inmueble de la ciudad de València consta en el Registro de Turismo de la Comunitat Valenciana (RTCV), alimentado por una ingesta diaria y por los datos del Catastro.

**Architecture:**
- Un paquete Python `vutvlc` con:
  - fuentes: RTCV diario, histórico de 2025, fichero CAT del Catastro;
  - normalización: referencia catastral y direcciones;
  - ingesta: altas, bajas e historial;
  - búsqueda: autocompletado y consulta.
- Sobre el paquete, una CLI (para GitHub Actions) y una app FastAPI con plantillas HTML.
- PostgreSQL + PostGIS + `pg_trgm` + `unaccent`: en local con Docker; en producción, Supabase.

**Tech Stack:** Python 3.12, uv, httpx, psycopg 3, FastAPI, Jinja2, slowapi, pytest, Docker (`postgis/postgis:16-3.4`), GitHub Actions, Render.

**Spec:** `docs/superpowers/specs/2026-11-25-pisos-turisticos-valencia-design.md` (investigación: `docs/investigacion-fuentes.md`)

**Nota sobre carpetas:** el usuario definirá la estructura de carpetas cuando cree las cuentas en la nube. La que sigue es una propuesta para poder planificar. Si el usuario la cambia, se renombran las rutas sin tocar las interfaces.

## Global Constraints

- Ámbito del buscador: solo València ciudad (INE `cod_provincia=46`, `cod_municipio=250`; Catastro municipio `900`). La ingesta RTCV guarda toda la Comunitat.
- Fuente RTCV: CKAN `https://dadesobertes.gva.es/api/3/action/package_show?id=tur-gestur-vt`, recurso CSV, separador `;`, UTF-8. Una descarga al día como máximo.
- Histórico: dataset `dades-turisme-habitatges-comunitat-valenciana-2025`, recurso `listaviviendas_19600101.csv`, latin-1, separador `;`.
- Las búsquedas nunca llaman al Catastro en directo. Los datos del Catastro vienen del fichero CAT semestral.
- Estados visibles: `registrada`, `baja`, `no_consta`. Tipos de coincidencia: `exacta_rc`, `por_direccion`, `parcial`. Nunca se usan las palabras "legal" o "ilegal" sobre un inmueble.
- Validación de ingesta: filas totales ≥ 90 % y filas de València ≥ 90 % de la última ingesta `ok`. Si no se cumple, `abortada` sin tocar estados, salvo `force=True`.
- Aviso de datos desactualizados: más de 3 días desde la última ingesta RTCV `ok`.
- Atribución literal en todas las páginas: "Fuente: Registro de Turismo de la Comunitat Valenciana, Generalitat Valenciana (CC BY 4.0) y Dirección General del Catastro."
- Textos en castellano. Diseño móvil primero.
- Cron diario: `0 17 * * *` (UTC).

## Review Focus

1. **Plantas y puertas escritas de distintas formas** ("BJ", "B0", "BO", "00", "OD"/"OS" = sin dato). Se espera que equivalgan al cruzar registro y Catastro. Test en la Task 2.
2. **Nombres en valenciano o con sigla larga** ("Plaça", "PLAZA", "PZ", "Avinguda", "AV", "Calle", "C"). Se espera que el autocompletado los encuentre igual. Test en la Task 7.
3. **Referencia tecleada por el usuario** con espacios, minúsculas, 18 caracteres o control erróneo. Se espera que se limpie, y si es inválida, un mensaje de "referencia no válida", nunca `no_consta`. Test en la Task 9.
4. **La ingesta se ejecuta dos veces el mismo día con el mismo fichero.** Se espera `sin_cambios` sin eventos duplicados. Test en la Task 4.
5. **CSV del RTCV con BOM o con columnas reordenadas.** Se espera que se lea por nombre de cabecera. Test en la Task 3.

---

### Task 1: Esqueleto del proyecto y esquema de base de datos

**Files:**
- Create: `pyproject.toml`, `docker-compose.yml`, `.env.example`, `vutvlc/__init__.py`, `vutvlc/db.py`, `migrations/001_schema.sql`, `tests/conftest.py`, `tests/test_schema.py`

**Interfaces:**
- Produces:
  - `vutvlc.db.connect(dsn: str | None = None) -> psycopg.Connection`. Lee `DATABASE_URL` si no se pasa `dsn`.
  - `vutvlc.db.apply_migrations(conn) -> list[str]`. Aplica en orden los `migrations/*.sql` pendientes, los registra en `schema_migrations` y devuelve los aplicados.
  - Fixture pytest `db`: conexión a `TEST_DATABASE_URL` con el esquema migrado. Trunca las tablas tras cada test.

- [ ] **Step 1:** Crear `docker-compose.yml` con el servicio `db` (`postgis/postgis:16-3.4`, puerto 5432) y `pyproject.toml` (uv). Dependencias: httpx, psycopg[binary], fastapi, uvicorn, jinja2, slowapi. Desarrollo: pytest, pytest-httpx.
- [ ] **Step 2: Test que falla:** `test_schema_tables_exist`.
  - Comprueba que tras `apply_migrations` existen las tablas `vivienda_turistica`, `vivienda_evento`, `ingesta`, `catastro_inmueble`, `direccion_busqueda` y `schema_migrations`.
  - Comprueba que existen las extensiones `postgis`, `pg_trgm` y `unaccent`.
  - `test_migrations_idempotent`: la segunda llamada devuelve `[]`.
- [ ] **Step 3:** Ejecutar `docker compose up -d db && uv run pytest tests/test_schema.py -v`. Resultado esperado: FAIL.
- [ ] **Step 4:** Escribir `migrations/001_schema.sql` con las tablas del spec ("Modelo de datos").
  - `vivienda_turistica.signatura` TEXT PK.
  - `signatura_num` INT con índice.
  - `estado` CHECK `alta|baja`.
  - `fecha_baja_precision` CHECK `exacta_gva|dia_detectado|intervalo`.
  - `rc_origen` CHECK `gva|cruce_direccion`.
  - `geom geometry(Point,4326)`.
  - `catastro_inmueble`: PK `rc20`, más `rc14`, `cod_via`, `via_sigla`, `via_nombre`, `via_nombre_norm`, `numero`, `escalera`, `planta`, `puerta`, `uso`, `superficie`, `fecha_carga`.
  - `direccion_busqueda`: `id`, `texto_norm`, `texto_mostrar`, `origen` CHECK `rtcv|catastro`, `rc14`, `rc20`, `signatura`, e índice GIN `gin_trgm_ops` sobre `texto_norm`.
  - `ingesta`: `fuente` CHECK `rtcv|rtcv_historico|catastro_cat`, `resultado` CHECK `ok|abortada|sin_cambios`, `filas_total`, `filas_valencia`, `altas`, `bajas`, `cambios`, `last_modified`, `hash`, `motivo`, `creada_en`.
- [ ] **Step 5:** Implementar `db.py`. Ejecutar los tests: PASS.
- [ ] **Step 6:** Commit `feat: esqueleto y esquema de base de datos`.

### Task 2: Normalización de referencia catastral y direcciones

**Files:**
- Create: `vutvlc/normalize/__init__.py`, `vutvlc/normalize/refcat.py`, `vutvlc/normalize/address.py`, `tests/test_refcat.py`, `tests/test_address.py`, `tests/fixtures/direcciones_valencia.txt` (300 direcciones reales del CSV de València, una por línea)

**Interfaces:**
- Produces:
  - `clean_rc(s: str | None) -> str | None`: mayúsculas, sin espacios ni guiones; `None` si queda vacía.
  - `rc_control(rc18: str) -> str`: los 2 caracteres de control.
  - `is_valid_rc(rc: str) -> bool`: 20 caracteres y control correcto.
  - `rc14(rc: str) -> str`.
  - `normalize_text(s: str) -> str`: mayúsculas, sin tildes (Ñ→N, Ç→C, À→A…), sin signos, espacios simples.
  - `normalize_sigla(s: str) -> str`: tabla de sinónimos hacia la sigla del Catastro. `CALLE|C|CARRER→CL`, `AVENIDA|AVINGUDA|AVDA→AV`, `PLAZA|PLAÇA|PL→PZ`, `PASEO|PASSEIG→PS`, `GRAN VIA→GV`, `CAMINO|CAMI→CM`, `PASAJE|PASSATGE→PJ`, `CARRETERA→CR`, `BARRIO→BR`.
  - `normalize_planta(s: str | None) -> str | None` y `normalize_puerta(s: str | None) -> str | None`:
    - `OD`, `OS`, `T`, vacío → `None`;
    - `BJ`, `B0`, `BO`, `00`, `0` → `"00"`;
    - números de planta con dos dígitos (`"1"` → `"01"`);
    - el resto, tal cual tras `normalize_text`.
  - `@dataclass(frozen=True) ParsedAddress(sigla: str | None, via: str, via_norm: str, numero: str | None, bloque: str | None, escalera: str | None, planta: str | None, puerta: str | None, resto: str | None)`.
  - `parse_rtcv_address(raw: str) -> ParsedAddress`.

- [ ] **Step 1: Tests que fallan, `tests/test_refcat.py`:**

```python
@pytest.mark.parametrize("rc", ["4818501YJ2741H0052FX", "7439912YJ4073N0001TY", "7240801YJ4074S0070YP", "002100400YJ40F0001BL"])
def test_valid_real_rcs(rc): assert is_valid_rc(rc)
def test_bad_control(): assert not is_valid_rc("4818501YJ2741H0052FA")
def test_short(): assert not is_valid_rc("4818501YJ2741H0052")
def test_clean(): assert clean_rc(" 4818501 yj2741h 0052 fx ") == "4818501YJ2741H0052FX"
def test_rc14(): assert rc14("4818501YJ2741H0052FX") == "4818501YJ2741H"
```

- [ ] **Step 2: Implementar `rc_control`.** Algoritmo comprobado contra el 99,99 % de las 89.208 referencias del RTCV:

```python
PESOS = [13, 15, 12, 5, 4, 17, 9, 21, 3, 7, 1]
LETRAS = "MQWERTYUIOPASDFGHJKLBZX"
def _valor(c):  # dígito = su valor; letra = posición en el alfabeto español (A=1 … N=14, Ñ=15, O=16 … Z=27)
    return int(c) if c.isdigit() else ord(c) - 64 + (1 if c > "N" else 0)
def rc_control(rc18):
    return "".join(LETRAS[sum(_valor(c) * PESOS[i] for i, c in enumerate(cad)) % 23]
                   for cad in (rc18[0:7] + rc18[14:18], rc18[7:14] + rc18[14:18]))
```

- [ ] **Step 3:** Ejecutar `uv run pytest tests/test_refcat.py -v`. Resultado esperado: PASS.
- [ ] **Step 4: Tests que fallan, `tests/test_address.py`.** Son casos reales:

```python
CASES = {
 "CL CUENCA, 51, Pl:00 Pt:01": ("CL", "CUENCA", "51", None, None, "00", "01"),
 "C LIRIO, 32 Bl:A Pl:B Pt:4": ("CL", "LIRIO", "32", "A", None, "B", "4"),
 "CL NAVELLOS, 10, Es:T Pl:OD Pt:OS": ("CL", "NAVELLOS", "10", None, None, None, None),
 "CL SENECA, 12, Es:1 Pl:B0 Pt:I4": ("CL", "SENECA", "12", None, "1", "00", "I4"),
 "DS GOLA DEL PUCHOL, 1A, Es:5 Pl:01 Pt:03": ("DS", "GOLA DEL PUCHOL", "1A", None, "5", "01", "03"),
 "PZ SAINETERO ARNICHES 3 ESC: 1 PL: BJ PTA: 4": ("PZ", "SAINETERO ARNICHES", "3", None, "1", "00", "4"),
 "PZ EQUIP CRONICA 4 Pl:00 Pt:A2 AP:5": ("PZ", "EQUIP CRONICA", "4", None, None, "00", "A2"),
 "CL SOLLANA 28 Es:1 Pl:BO Pt:4A1 TRASERA HERMANOS MARISTAS": ("CL", "SOLLANA", "28", None, "1", "00", "4A1"),
 "AV HERMANOS MARISTAS, 24 Pl:BJ Pt:B4": ("AV", "HERMANOS MARISTAS", "24", None, None, "00", "B4"),
}
@pytest.mark.parametrize("raw,exp", CASES.items())
def test_parse_cases(raw, exp):
    p = parse_rtcv_address(raw)
    assert (p.sigla, p.via, p.numero, p.bloque, p.escalera, p.planta, p.puerta) == exp
def test_unstructured_keeps_resto(): # "CL MARINO ALBESA 19 BJ IZQ 4"
    p = parse_rtcv_address("CL MARINO ALBESA 19 BJ IZQ 4"); assert (p.via, p.numero) == ("MARINO ALBESA", "19") and p.resto == "BJ IZQ 4"
def test_parse_rate_on_real_sample():
    lines = Path("tests/fixtures/direcciones_valencia.txt").read_text("utf-8").splitlines()
    ok = sum(1 for l in lines if (p := parse_rtcv_address(l)).via and p.numero)
    assert ok / len(lines) >= 0.97
def test_planta_equivalences():
    assert {normalize_planta(x) for x in ["BJ", "B0", "BO", "00", "0"]} == {"00"}
    assert normalize_planta("OD") is None and normalize_puerta("OS") is None and normalize_planta("1") == "01"
def test_sigla_synonyms():
    assert {normalize_sigla(x) for x in ["CALLE", "C", "Calle", "CARRER", "CL"]} == {"CL"}
    assert normalize_sigla("PLAÇA") == "PZ" and normalize_sigla("AVINGUDA") == "AV"
```

- [ ] **Step 5:** Ejecutar los tests. Resultado esperado: FAIL.
- [ ] **Step 6: Implementar `parse_rtcv_address`.**
  - Separar la primera palabra como sigla y normalizarla.
  - Vía hasta el primer número (`\d+[A-Z]?`), con o sin coma.
  - Etiquetas, sin distinguir mayúsculas y con espacio opcional tras `:`: `Bl:` → bloque; `Es:|ESC:` → escalera; `Pl:|PL:` → planta; `Pt:|PTA:` → puerta.
  - Lo no reconocido va a `resto`.
- [ ] **Step 7:** Ejecutar los tests: PASS.
- [ ] **Step 8:** Commit `feat: normalización de referencia catastral y direcciones`.

### Task 3: Fuente RTCV (descarga, lectura y validación)

**Files:**
- Create: `vutvlc/sources/__init__.py`, `vutvlc/sources/rtcv.py`, `tests/test_rtcv_source.py`, `tests/fixtures/rtcv_small.csv` (unas 20 filas reales: 12 de València y 8 de otros municipios, incluidas una sin `ref_catastral` y dos con la misma)

**Interfaces:**
- Consumes: `clean_rc` (Task 2).
- Produces:
  - `RTCV_DATASETS: list[str] = ["tur-gestur-vt"]`.
  - `@dataclass ResourceMeta(dataset: str, url: str, last_modified: str)`.
  - `fetch_metadata(client: httpx.Client, dataset: str) -> ResourceMeta`: el primer recurso con `format == "CSV"`.
  - `download(client, url) -> bytes`.
  - `@dataclass RtcvRow(signatura, ref_catastral, direccion, cp, cod_provincia, cod_municipio, municipio, nombre, web, plazas_totales: int | None, dormitorios: int | None, superficie: float | None, rural: bool, estudio: bool, fecha_alta: date | None)`.
  - `parse_rtcv_csv(data: bytes) -> list[RtcvRow]`.
  - `@dataclass ValidationResult(ok: bool, motivo: str | None, filas_total: int, filas_valencia: int)`.
  - `validate(rows, prev_total: int | None, prev_valencia: int | None) -> ValidationResult`.

- [ ] **Step 1: Tests que fallan.**
  - `test_parse_by_header_name`: el fixture con columnas reordenadas y con BOM `﻿` da las mismas filas que el original.
  - `test_parse_types`: `fecha_alta` `"28/01/2025"` → `date(2025,1,28)`; `superficie` `"222.00"` → `222.0`; `ref_catastral` vacía → `None`.
  - `test_fetch_metadata`: con `pytest-httpx` simula `package_show` y devuelve la URL del CSV.
  - `test_validate_drop`: `prev_total=100`, 89 filas → `ok=False`, motivo con "90%".
  - `test_validate_first_run`: `prev=None` → `ok=True`.
  - `test_validate_missing_header`: falta la columna `signatura` → `ok=False`.
- [ ] **Step 2:** Ejecutar `uv run pytest tests/test_rtcv_source.py -v`. Resultado esperado: FAIL.
- [ ] **Step 3:** Implementar con `csv.DictReader` sobre `data.decode("utf-8-sig")`, `delimiter=";"`.
- [ ] **Step 4:** Ejecutar los tests: PASS.
- [ ] **Step 5: Investigar bloques y conjuntos.**
  - Buscar en CKAN (`package_search?q=bloques viviendas turisticas` y `q=apartaments turistics`) un dataset vigente de bloques o conjuntos de viviendas turísticas.
  - Si existe con el mismo esquema, añadir su id a `RTCV_DATASETS` y un test con un fixture suyo.
  - Si tiene otro esquema, anotarlo en `docs/investigacion-fuentes.md` como pendiente y seguir.
- [ ] **Step 6:** Commit `feat: fuente RTCV`.

### Task 4: Ingesta diaria del RTCV (altas, bajas, historial)

**Files:**
- Create: `vutvlc/ingest/__init__.py`, `vutvlc/ingest/rtcv_ingest.py`, `tests/test_rtcv_ingest.py`

**Interfaces:**
- Consumes:
  - `RtcvRow`, `validate`, `ResourceMeta` (Task 3);
  - `parse_rtcv_address`, `clean_rc`, `is_valid_rc`, `rc14` (Task 2);
  - fixture `db` (Task 1).
- Produces:
  - `@dataclass IngestResult(resultado: Literal["ok","abortada","sin_cambios"], altas: int, bajas: int, reactivaciones: int, cambios: int, motivo: str | None)`.
  - `ingest_rtcv(conn, rows: list[RtcvRow], *, meta: ResourceMeta, file_hash: str, today: date, force: bool = False) -> IngestResult`.
  - `signatura_num(s: str) -> int`: dígitos de la signatura como entero (`"CV-VUT0052177-V"` → `52177`, `"VT-52177-V"` → `52177`).

- [ ] **Step 1: Tests que fallan.** Usar el fixture `db` y filas construidas en el test.
  - `test_first_ingest_inserts`:
    - todas en `alta`;
    - `primera_vez_visto` y `ultima_vez_visto` = `today`;
    - un evento `alta` por fila;
    - una fila en `ingesta` con `ok`.
  - `test_missing_row_becomes_baja`:
    - el día 2 falta una signatura → `estado='baja'`;
    - `fecha_baja` = día 2 y `fecha_baja_precision='dia_detectado'`;
    - evento `baja`.
  - `test_reappearing_row_reactivates`: el día 3 vuelve → `alta`, `fecha_baja` NULL, evento `reactivacion`.
  - `test_changed_field_records_cambio`: cambian las plazas → evento `cambio` con `{"plazas_totales": [4, 6]}`.
  - `test_same_hash_is_sin_cambios`: mismo `file_hash` que la última `ok` → `sin_cambios` y ningún evento nuevo (Review Focus 4).
  - `test_abort_does_not_touch_state`: con el 50 % de filas → `abortada`, ningún cambio de estado, fila en `ingesta` con motivo.
  - `test_force_bypasses_validation`: el mismo caso con `force=True` → `ok` y las bajas aplicadas.
  - `test_rc_fields`:
    - referencia válida → `rc_valida=True`, `rc14` relleno, `rc_origen='gva'`;
    - inválida → `rc_valida=False` y la referencia se conserva tal cual.
- [ ] **Step 2:** Ejecutar `uv run pytest tests/test_rtcv_ingest.py -v`. Resultado esperado: FAIL.
- [ ] **Step 3:** Implementar en una sola transacción:
  - validación;
  - upsert por `signatura` con comparación de campos;
  - las que están en alta y no llegan pasan a baja;
  - eventos;
  - fila en `ingesta`.
- [ ] **Step 4:** Ejecutar los tests: PASS.
- [ ] **Step 5:** Commit `feat: ingesta diaria RTCV con historial`.

### Task 5: Carga inicial con el histórico de 2025

**Files:**
- Create: `vutvlc/sources/rtcv_historico.py`, `vutvlc/ingest/initial_load.py`, `tests/test_historico.py`, `tests/fixtures/historico_small.csv` (latin-1)

**Interfaces:**
- Consumes: `signatura_num`, `ingest_rtcv` (Task 4); `parse_rtcv_address` (Task 2).
- Produces:
  - `parse_historico_csv(data: bytes) -> list[HistRow]`.
    - `HistRow(signatura_num: int, signatura_antigua: str, tipo: str, estado: Literal["ALTA","BAJA"], direccion: str, cod_provincia: str, cod_municipio: str, plazas: int | None, fecha_alta: date | None, fecha_baja: date | None)`.
  - `import_historico(conn, rows: list[HistRow]) -> int`:
    - inserta las bajas del histórico que no existen como `vivienda_turistica`, con `estado='baja'`, `fecha_baja_precision='exacta_gva'` y `signatura` en formato nuevo `f"CV-VUT{num:07d}-{sufijo}"`;
    - registra una ingesta `rtcv_historico`.
  - `mark_interval_bajas(conn, hist_rows, first_ingest_date: date) -> int`: las `ALTA` del histórico ausentes de la primera ingesta actual pasan a baja con `fecha_baja=first_ingest_date` y `fecha_baja_precision='intervalo'`.

- [ ] **Step 1: Tests que fallan.**
  - `test_parse_latin1`: lee `Dirección` y `Fecha baja` correctamente.
  - `test_old_new_link`: `VT-52177-V` del histórico y `CV-VUT0052177-V` de la actual son la misma vivienda; no hay duplicado.
  - `test_hist_baja_imported`: tiene precisión `exacta_gva` y la fecha del histórico.
  - `test_interval_baja`: un alta del histórico ausente hoy → `intervalo`.
  - `test_hist_baja_now_alta`: una baja del histórico presente hoy queda en `alta`, con evento `reactivacion` fechado en la primera ingesta.
- [ ] **Step 2:** Ejecutar los tests. Resultado esperado: FAIL.
- [ ] **Step 3:** Implementar. El sufijo de la signatura nueva es la letra de provincia del final de la antigua (`-V`, `-A`, `-C`).
- [ ] **Step 4:** Ejecutar los tests: PASS.
- [ ] **Step 5:** Commit `feat: carga inicial con histórico 2025`.

### Task 6: Carga del fichero CAT del Catastro y cruce de viviendas sin referencia

**Files:**
- Create: `vutvlc/sources/catastro_cat.py`, `vutvlc/ingest/catastro_load.py`, `tests/test_catastro_cat.py`, `tests/fixtures/catastro_small.cat`

**Interfaces:**
- Consumes: `normalize_text`, `normalize_sigla`, `normalize_planta`, `normalize_puerta`, `is_valid_rc` (Task 2).
- Produces:
  - `@dataclass CatastroInmueble(rc20, rc14, cod_via, via_sigla, via_nombre, numero, escalera, planta, puerta, uso, superficie: int | None)`.
  - `parse_cat(path: Path) -> Iterator[CatastroInmueble]`: solo los registros de inmueble (tipo 15) del municipio 900.
  - `load_catastro(conn, inmuebles: Iterable[CatastroInmueble], fecha: date) -> int`: reemplazo completo en una transacción, más una ingesta `catastro_cat`.
  - `resolve_missing_rc(conn) -> int`: viviendas de València con `rc_valida=False` o sin referencia, cruzadas por `via_nombre_norm`, `numero`, `planta` y `puerta` con un único inmueble del Catastro. Pone `ref_catastral`, `rc14`, `rc_origen='cruce_direccion'` y devuelve cuántas resolvió.

- [ ] **Step 1: Confirmar el formato.**
  - Descargar la especificación `https://www.catastro.hacienda.gob.es/documentos/formatos_intercambio/catastro_fin_cat_2006.pdf`.
  - Anotar en un comentario al inicio de `catastro_cat.py` las posiciones del registro tipo 15: referencia (parcela, cargo, control), código y nombre de vía, número, escalera, planta, puerta, uso y superficie.
  - Pedir al usuario que descargue el fichero CAT de València desde `https://www.sedecatastro.gob.es/Accesos/SECAccDescargaDatos.aspx`, porque puede exigir certificado o Cl@ve. **El fichero se guarda fuera del repositorio.**
  - Si el tipo 15 no trae planta y puerta: parar y avisar. El plan B es un lote nocturno con `Consulta_DNPLOC` y requiere una tarea nueva.
- [ ] **Step 2:** Construir `catastro_small.cat` con 6 a 10 registros tipo 15 copiados del fichero real (datos no protegidos), entre ellos un portal con varios pisos.
- [ ] **Step 3: Tests que fallan.**
  - `test_parse_type15_fields`: los campos de un registro concreto del fixture coinciden con lo que da la sede para esa referencia.
  - `test_all_rcs_valid`: todas las referencias del fixture pasan `is_valid_rc`.
  - `test_load_replaces`: una segunda carga con menos inmuebles deja solo los nuevos.
  - `test_resolve_missing_rc`: una vivienda sin referencia con la misma vía, número, planta y puerta que un inmueble queda con esa referencia y `cruce_direccion`.
  - `test_resolve_ambiguous_skips`: con dos candidatos no se asigna.
- [ ] **Step 4:** Ejecutar los tests. Resultado esperado: FAIL.
- [ ] **Step 5:** Implementar con lectura de ancho fijo y la codificación de la especificación.
- [ ] **Step 6:** Ejecutar los tests: PASS.
- [ ] **Step 7:** Commit `feat: carga del Catastro (CAT) y cruce de viviendas sin referencia`.

### Task 7: Índice y autocompletado

**Files:**
- Create: `vutvlc/search/__init__.py`, `vutvlc/search/index.py`, `tests/test_autocomplete.py`

**Interfaces:**
- Consumes: tablas de las Tasks 4 a 6; `normalize_text` y `normalize_sigla` (Task 2).
- Produces:
  - `rebuild_index(conn) -> int`:
    - reconstruye `direccion_busqueda` desde `direccion_raw` del RTCV (solo València, `origen='rtcv'`);
    - y desde el Catastro (`origen='catastro'`): una fila por portal (`"CL CUENCA 51"`, `rc14`) y una por inmueble (`"CL CUENCA 51 ES 1 PL 01 PT 02"`, `rc20`).
  - `@dataclass Suggestion(texto: str, origen: str, rc14: str | None, rc20: str | None, signatura: str | None)`.
  - `autocomplete(conn, q: str, limit: int = 10) -> list[Suggestion]`:
    - normaliza `q` igual que el índice y aplica `normalize_sigla` a la primera palabra;
    - ordena por `similarity` de `pg_trgm` descendente; si hay empate, `origen='rtcv'` primero;
    - solo devuelve coincidencias por encima del umbral; si `len(q) < 3`, devuelve `[]`.

- [ ] **Step 1: Tests que fallan.**
  - Con datos sembrados: vivienda `CL CUENCA, 51, Pl:00 Pt:01` e inmuebles del Catastro en `CL CUENCA 51` y `PZ AJUNTAMENT 1`.
  - `test_raw_text_match`: `"cuenca 51"` → la primera sugerencia es la de origen `rtcv` con su signatura.
  - `test_catastro_only_address`: `"plaza ajuntament 1"` y `"plaça ajuntament 1"` devuelven la sugerencia del Catastro (Review Focus 2).
  - `test_accents`: `"cuénca"` equivale a `"cuenca"`.
  - `test_short_query`: `"cu"` → `[]`.
  - `test_rebuild_idempotent`: dos reconstrucciones dejan el mismo número de filas.
- [ ] **Step 2:** Ejecutar los tests. Resultado esperado: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Ejecutar los tests: PASS.
- [ ] **Step 5:** Commit `feat: índice y autocompletado`.

### Task 8: Consulta de edificio e inmueble

**Files:**
- Create: `vutvlc/search/lookup.py`, `tests/test_lookup.py`

**Interfaces:**
- Consumes: tablas; `normalize_planta` y `normalize_puerta` (Task 2).
- Produces:
  - `@dataclass Registro(signatura, estado: Literal["alta","baja"], fecha_alta, fecha_baja, fecha_baja_precision, plazas_totales)`.
  - `@dataclass UnitResult(rc20: str | None, planta, puerta, escalera, estado: Literal["registrada","baja","no_consta"], coincidencia: Literal["exacta_rc","por_direccion","parcial"] | None, registros: list[Registro])`.
  - `@dataclass BuildingResult(rc14: str, direccion: str, unidades: list[UnitResult], sin_piso: list[Registro], n_registradas: int, n_bajas: int)`.
  - `building(conn, rc14: str) -> BuildingResult | None`.
  - `unit(conn, rc20: str) -> UnitResult | None`.

**Reglas:**
- Un inmueble con algún registro en alta → `registrada`. Si solo tiene bajas → `baja`. Sin registros → `no_consta`.
- Coincidencia:
  - `exacta_rc` si la referencia viene de la GVA;
  - `por_direccion` si viene de `cruce_direccion` o del cruce en vivo por dirección normalizada;
  - las viviendas del edificio sin planta ni puerta van a `sin_piso` con coincidencia `parcial`.
- `building` devuelve `None` si el `rc14` no existe ni en el Catastro ni en el RTCV.

- [ ] **Step 1: Tests que fallan.**
  - `test_building_statuses`: un edificio con 4 inmuebles (uno registrado por referencia, uno de baja, uno por dirección y uno sin registro) → estados y coincidencias esperados; `n_registradas=2`, `n_bajas=1`.
  - `test_duplicate_rc_lists_all`: dos signaturas con la misma referencia → `registros` tiene 2 elementos.
  - `test_parcial`: una vivienda sin planta ni puerta aparece en `sin_piso`.
  - `test_unknown_rc14_none`.
- [ ] **Step 2:** Ejecutar los tests. Resultado esperado: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Ejecutar los tests: PASS.
- [ ] **Step 5:** Commit `feat: consulta de edificio e inmueble`.

### Task 9: API y web móvil

**Files:**
- Create: `vutvlc/api/__init__.py`, `vutvlc/api/app.py`, `vutvlc/api/templates/base.html`, `vutvlc/api/templates/index.html`, `vutvlc/api/templates/edificio.html`, `vutvlc/api/static/app.js`, `vutvlc/api/static/app.css`, `tests/test_api.py`

**Interfaces:**
- Consumes: `autocomplete` (Task 7); `building` y `unit` (Task 8); `clean_rc`, `is_valid_rc`, `rc14` (Task 2).
- Produces la app FastAPI `vutvlc.api.app:app`:
  - `GET /api/autocompletar?q=` → `list[Suggestion]`.
  - `GET /api/edificio/{rc14}` → `BuildingResult` (404 si no existe).
  - `GET /api/inmueble/{rc}`:
    - limpia con `clean_rc`;
    - 14 caracteres → redirige a `/api/edificio/{rc}`;
    - 20 válidos → `UnitResult`;
    - inválida → 422 con `{"error": "referencia_no_valida"}`.
  - `GET /api/estado` → `{ultima_ingesta_ok: date, desactualizado: bool, totales: {...}}`.
  - Páginas: `GET /` (barra de búsqueda única con autocompletado) y `GET /edificio/{rc14}` (resultado con el piso destacado vía `?rc20=`).
  - Límite por IP con slowapi: `60/minute` en `/api/*`.

- [ ] **Step 1: Tests que fallan (TestClient con BD sembrada).**
  - `test_autocomplete_endpoint`.
  - `test_inmueble_dirty_input`: `"4818501 yj2741h 0052 fx"` → 200.
  - `test_inmueble_invalid`: control erróneo → 422 `referencia_no_valida`, nunca `no_consta` (Review Focus 3).
  - `test_rc14_redirects`.
  - `test_estado_stale`: última ingesta `ok` hace 4 días → `desactualizado=True`.
  - `test_pages_have_attribution`: `/` y `/edificio/...` contienen la atribución literal de Global Constraints.
  - `test_no_legal_words`: el HTML de `/edificio/...` no contiene `ilegal` ni `legal ` como calificativo del inmueble.
  - `test_stale_banner`: con datos de 4 días se muestra "Los datos pueden no estar actualizados".
- [ ] **Step 2:** Ejecutar `uv run pytest tests/test_api.py -v`. Resultado esperado: FAIL.
- [ ] **Step 3: Implementar.**
  - Plantillas Jinja2, móvil primero.
  - `app.js` con autocompletado: espera 250 ms tras teclear; al elegir, navega a `/edificio/{rc14}?rc20=`.
  - Textos fijos (en `index.html` y `edificio.html`):
    - **Registrada:** "Esta vivienda consta en el Registro de Turismo de la Comunitat Valenciana. Estar registrada no garantiza que tenga licencia municipal ni que se alquile en el periodo declarado."
    - **Dada de baja:** "Esta vivienda estuvo registrada y fue dada de baja."
    - **No consta:** "No consta como vivienda de uso turístico en el registro. Puede deberse a que pertenezca a otra modalidad (bloque, apartamento turístico, hotel), a que se alquile por temporada (más de 10 noches), a un retraso en la publicación o a un error en los datos."
    - **Posible coincidencia:** "Posible coincidencia por dirección: el registro no indica la referencia catastral."
- [ ] **Step 4:** Ejecutar los tests: PASS.
- [ ] **Step 5:** Ejecutar `uv run uvicorn vutvlc.api.app:app` y comprobar en el navegador, con vista móvil de 375 px, que el autocompletado y la página de edificio funcionan con la BD local cargada.
- [ ] **Step 6:** Commit `feat: API y web móvil`.

### Task 10: CLI y tarea programada

**Files:**
- Create: `vutvlc/cli.py`, `vutvlc/storage.py`, `.github/workflows/ingest.yml`, `tests/test_cli.py`

**Interfaces:**
- Consumes: Tasks 3 a 7.
- Produces:
  - Comandos, con `python -m vutvlc.cli <comando>`:
    - `migrate`;
    - `ingest-rtcv [--force]`: metadata → descarga → validación → `ingest_rtcv` → `resolve_missing_rc` → `rebuild_index` → `archive`. Devuelve código 1 si `abortada`;
    - `initial-load`: histórico + primera ingesta + `mark_interval_bajas` + índice;
    - `load-catastro PATH`.
  - `archive(data: bytes, name: str) -> None` en `storage.py`: sube el gzip a Supabase Storage con httpx, en el bucket `SUPABASE_BUCKET`, y borra los ficheros de más de 90 días. Si no hay `SUPABASE_URL`, no hace nada.

- [ ] **Step 1: Tests que fallan.**
  - `test_ingest_cli_abort_exit_code`: CKAN y CSV simulados con caída de filas → código de salida 1.
  - `test_ingest_cli_force`: con `--force` → 0.
  - `test_archive_noop_without_env`.
- [ ] **Step 2:** Ejecutar los tests. Resultado esperado: FAIL.
- [ ] **Step 3:** Implementar la CLI con `argparse`.
- [ ] **Step 4:** Crear `ingest.yml`:
  - `schedule: cron "0 17 * * *"`;
  - `workflow_dispatch` con input booleano `forzar`;
  - secretos `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET`;
  - ejecuta `uv run python -m vutvlc.cli ingest-rtcv ${{ inputs.forzar && '--force' || '' }}`.
- [ ] **Step 5:** Ejecutar los tests: PASS.
- [ ] **Step 6:** Commit `feat: CLI y workflow diario`.

### Task 11: Despliegue (requiere las cuentas del usuario)

**Files:**
- Create: `render.yaml`, `docs/despliegue.md`

- [ ] **Step 1:** El usuario crea el proyecto en Supabase y activa las extensiones `postgis`, `pg_trgm` y `unaccent`. Crea también el bucket `rtcv-raw` y guarda los secretos en GitHub.
- [ ] **Step 2:** Ejecutar en local contra Supabase: `migrate`, `initial-load` y `load-catastro <ruta al CAT>`. Resultado esperado:
  - `ingesta` con filas `ok`;
  - unas 5.688 viviendas en alta en València;
  - porcentaje con referencia válida > 95 %.
- [ ] **Step 3:** Crear `render.yaml`: servicio web Python con `uv sync` y `uvicorn vutvlc.api.app:app --host 0.0.0.0 --port $PORT`, y env `DATABASE_URL`. Desplegar.
- [ ] **Step 4:** Lanzar a mano el workflow `ingest` desde GitHub. Resultado esperado: `sin_cambios` u `ok`.
- [ ] **Step 5:** Prueba de humo contra la URL pública:
  - `/api/estado` → `desactualizado=false`;
  - `/api/autocompletar?q=cuenca 51` → hay sugerencias.
- [ ] **Step 6:** `docs/despliegue.md` con los pasos, los secretos y la recarga semestral del CAT.
- [ ] **Step 7:** Commit `chore: despliegue`.
