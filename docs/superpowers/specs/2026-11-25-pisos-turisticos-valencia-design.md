# Buscador de viviendas turísticas registradas en València: diseño

Fecha: 25/11/2026 · Estado: borrador para aprobación (revisión 3)
Investigación de fuentes y marco legal: [docs/investigacion-fuentes.md](../../investigacion-fuentes.md)

## Intención

Proyecto para ayudar a detectar pisos turísticos ilegales en la **ciudad de València**. La primera fase es un **portal web público**, en castellano y pensado para móvil, con un buscador. Quien sospeche de un piso concreto (vecinos, sobre todo) introduce una dirección o una referencia catastral. El portal responde si esa vivienda figura en el Registro de Turismo de la Comunitat Valenciana (RTCV).

Según la normativa vigente, el RTCV es el **único registro obligatorio** para alquilar una vivienda como turística: el Registro Único estatal se anuló el 21/5/2026. La inscripción es previa a la actividad.

Lo que diga el portal tiene que basarse en datos oficiales, estar al día (refresco diario) y poder comprobarse en la fuente.

Fases posteriores, fuera de este diseño: cruzar anuncios con el registro, mapa y zonificación urbanística, otros municipios.

## Objetivos

1. Base de datos propia alimentada con el RTCV (datos abiertos GVA, dataset `tur-gestur-vt`, diario, CC BY).
2. Actualización automática diaria mediante una tarea programada.
3. Historial de altas y bajas:
   - las bajas se deducen de una descarga a otra;
   - se carga el **histórico congelado de enero de 2025** para conocer las bajas anteriores (decisión mía);
   - las 1.378 viviendas que desaparecieron entre enero de 2025 y la primera descarga se marcan como "baja entre ene-2025 y nov-2026", sin fecha exacta.
4. Búsqueda por **dirección**, con autocompletado, o por **referencia catastral** (14 caracteres = edificio; 20 = inmueble).
5. **Llamadas externas mínimas** (decisión del usuario): una descarga diaria del RTCV. Para el Catastro se usa su descarga masiva semestral, así que las búsquedas no llaman nunca al Catastro en directo (ver "Datos del Catastro").
6. Servicio desplegado y accesible públicamente: API más web móvil.

## No objetivos (fase 1)

- Otros municipios. Se ingiere toda la Comunitat para conservar el historial, pero el buscador solo cubre València (INE 46/250, Catastro 900).
- Cruce con anuncios de plataformas.
- Mapa y zonificación urbanística. El esquema deja una columna geográfica preparada.
- Cuentas de usuario, formularios de denuncia, notificaciones.
- Licencias municipales del Ayuntamiento (su censo solo es público anonimizado).
- Versión en valenciano y versión de escritorio cuidada; se harán más adelante.

## Antiobjetivos (sería un fracaso aunque funcione)

- **Calificar una vivienda de "ilegal" o "legal".** El portal informa de lo que consta en el registro.
  - **"No consta"** puede deberse a:
    - otra modalidad turística (bloque, conjunto, apartamento turístico, hotel);
    - alquiler de temporada de más de 10 noches, legal sin inscripción turística;
    - retraso de publicación;
    - error de cruce.
  - **"Registrada"** tampoco garantiza legalidad:
    - puede faltarle el título municipal;
    - puede alquilarse fuera del periodo declarado, un dato que no se publica;
    - puede tener la inscripción caducada.
  - Los textos fijos de la web lo explican.
- **Marcar bajas falsas** por una descarga fallida, truncada o vacía.
- Publicar sin atribuir la fuente (CC BY) ni enlazar al original.

## Restricciones

- Coste cero o casi cero en el arranque (planes gratuitos).
- RTCV de hoy: unas 90.000 filas en la Comunitat y 5.688 en València.
  - CSV de unos 15 MB, separador `;`, UTF-8.
  - Se publica hacia las 15:30 UTC.
- Calidad de los datos de València:
  - el 89 % trae referencia catastral válida;
  - 602 no la traen, casi todas altas de 2023-2026;
  - 38 referencias se repiten, una de ellas en 40 inscripciones;
  - 5 referencias están mal escritas.
- El dataset no incluye el periodo de funcionamiento, el título municipal ni la fecha de caducidad de la inscripción.
- Las cuentas en la nube (GitHub, Supabase, Render) las creará el usuario. La **estructura de carpetas** se definirá cuando existan.

## Enfoques considerados

| | Enfoque | A favor | En contra |
|---|---|---|---|
| **A (elegido)** | PostgreSQL+PostGIS gestionado, ingesta en Python con GitHub Actions programado, API FastAPI | Python es cómodo para normalizar; SQL y PostGIS sirven para las fases siguientes | Tres servicios; arranque en frío en el plan gratuito |
| B | Cloudflare Workers + D1 + Cron | Una plataforma, gratis | TypeScript; sin funciones geográficas |
| C | SQLite estático generado cada día | Lo más simple | Hay que rehacerlo para crecer |

El usuario eligió la **A**.

## Arquitectura

```
GitHub Actions (cron diario) ──> ingest RTCV (Python, httpx) ──┐
Carga manual semestral ─────────> ingest Catastro (fichero CAT) ┼──> PostgreSQL + PostGIS (Supabase)
                                                                │            ▲
Usuario (móvil) ──> Web (HTML servido por FastAPI) ──> API FastAPI ──────────┘
```

- **Base de datos:** Supabase, plan gratuito, con PostGIS (decisión mía). La ingesta diaria evita que el plan gratuito pause el proyecto.
- **API y web:** FastAPI en Render, plan gratuito. Sirve la API JSON y las páginas HTML con plantillas, móvil primero, en castellano (decisiones mías, salvo móvil y castellano, que son del usuario).
- **Cliente HTTP:** `httpx` (el usuario pidió un cliente HTTP; la librería es decisión mía).
- **Tarea programada:** GitHub Actions `schedule`, diaria a las 17:00 UTC, más ejecución manual.

## Datos del Catastro

- **Fuente:** descarga masiva alfanumérica (formato CAT) del municipio de València. Es gratuita, se actualiza cada semestre e incluye todo salvo titularidad y valor.
- **Carga:** un script la carga en `catastro_inmueble` con la referencia de 20 caracteres, la vía (código y nombre), el número, la escalera, la planta, la puerta, el uso y la superficie.
- **Callejero:** se deriva de ese mismo fichero; no hay que llamar al callejero del Catastro.
- **Por qué:** cumple "una sola llamada" con creces (una descarga cada 6 meses). Las búsquedas no dependen de que el Catastro responda, y el cruce de las viviendas sin referencia se hace en local.
- **Pendiente de comprobar al construir:**
  1. Si la descarga exige identificarse con certificado digital o Cl@ve. Si es así, la hará el usuario a mano cada semestre y el script solo la carga.
  2. Que el registro de inmueble (tipo 15) trae escalera, planta y puerta. Si no, se usa como plan B el servicio JSON del Catastro (`Consulta_DNPLOC`) en un lote nocturno limitado, solo para edificios nuevos, y con caché permanente.
- Los inmuebles del Catastro de más de 6 meses se mantienen hasta la siguiente carga.

## Modelo de datos

**`vivienda_turistica`**: una fila por signatura del RTCV.
- `signatura` (PK, formato actual `CV-VUT0052177-V`)
- `signatura_num` (entero, para enlazar con el formato antiguo `VT-52177-V`)
- `ref_catastral` (nullable), `rc_parcela` (14), `rc_valida` (dígitos de control)
- `rc_origen`: `gva` | `cruce_direccion` | `null`
- `direccion_raw` (texto original, se usa en el autocompletado)
- Dirección separada: `via_sigla`, `via_nombre`, `via_nombre_norm`, `numero`, `bloque`, `escalera`, `planta`, `puerta`
- `cp`, `cod_provincia`, `cod_municipio_ine`, `municipio`
- `nombre`, `web`, `plazas_totales`, `dormitorios`, `superficie`, `rural`, `estudio`
- `fecha_alta` (de la GVA)
- `primera_vez_visto`, `ultima_vez_visto`
- `estado`: `alta` | `baja`
- `fecha_baja`, `fecha_baja_precision`: `exacta_gva` (histórico) | `dia_detectado` | `intervalo` (desaparecidas antes de la primera descarga)
- `geom` (nullable)

**`vivienda_evento`**: historial (signatura, fecha, `alta|baja|reactivacion|cambio`, cambios en JSON).

**`ingesta`**: una fila por ejecución: fuente (`rtcv` | `rtcv_historico` | `catastro_cat`), fecha, `last_modified`, hash, filas, altas, bajas, cambios, resultado y motivo.

**`catastro_inmueble`**: inmuebles de València del fichero CAT.

**`direccion_busqueda`**: índice del autocompletado, una fila por dirección buscable.
- Texto normalizado (mayúsculas, sin tildes, siglas unificadas), con trigramas (`pg_trgm`).
- Se alimenta de dos fuentes (decisión del usuario):
  - cada `direccion_raw` del RTCV;
  - cada portal (vía + número) e inmueble (planta y puerta) de `catastro_inmueble`.
- Columnas: `origen` (`rtcv` | `catastro`), `rc14` y, si aplica, `rc20` y `signatura`.
- Se regenera tras cada ingesta del RTCV y tras cada carga del Catastro.

**Descargas originales**: el CSV diario, comprimido, se guarda 90 días en Supabase Storage.

## Ingesta diaria del RTCV

1. **Comprobar si hay datos nuevos:** consultar CKAN (`package_show?id=tur-gestur-vt`). Si el `last_modified` y el hash no han cambiado, se registra `sin_cambios`. Es **una sola descarga al día**.
2. **Validar:** cabeceras esperadas, filas ≥ 90 % de la última ingesta correcta, y lo mismo para València. Si falla, se registra `abortada`, no se toca ningún estado y el workflow termina en error.
3. **Normalizar:**
   - referencia catastral en mayúsculas con validación de control;
   - parser tolerante de `direccion` (`CL`/`C`, `Es:T Pl:OD Pt:OS` = sin dato, `Bl:`, `Es:`, `Pl:`, `Pt:`);
   - nombre de vía normalizado.
4. **Filas de València sin referencia válida:** cruce local con `catastro_inmueble` por vía, número, planta y puerta. Queda `rc_origen=cruce_direccion`.
5. **Actualizar** en una sola transacción altas, cambios, bajas, reactivaciones, eventos e ingesta.
6. **Archivar:** subir el CSV comprimido.

**Forzar tras un aborto:** el workflow manual tiene una opción `forzar=true`. La web avisa si los datos tienen más de 3 días.

**Carga inicial, una sola vez:**
1. Histórico de enero de 2025 (latin-1; signatura antigua → `signatura_num`).
2. Primera descarga actual.
3. Las altas del histórico que no aparecen en la actual pasan a baja con `fecha_baja_precision=intervalo`.

## Búsqueda (API y web)

**Por dirección**
1. El usuario escribe en una sola barra.
2. El **autocompletado** busca por similitud de trigramas sobre el texto normalizado (decisiones del usuario):
   - sugiere coincidencias con el texto en crudo de `direccion_raw` del registro. Así "cuenca 51" encuentra `CL CUENCA, 51, Pl:00 Pt:01`;
   - sugiere también las direcciones del Catastro, para que cualquier portal de València sea buscable aunque no tenga ninguna inscripción;
   - si hay empate, aparecen antes las sugerencias del registro.
3. Al elegir una sugerencia se muestra el edificio:
   - todos los inmuebles del edificio según el Catastro;
   - cada uno con su estado en el RTCV;
   - el piso elegido, destacado.
4. Si el texto no coincide con ninguna dirección del registro ni del Catastro, se muestra "Dirección no encontrada" con sugerencias de cómo escribirla. Nunca se responde "no consta" sin haber identificado el inmueble.

**Por referencia catastral**
- 20 caracteres: el inmueble.
- 14 caracteres: el edificio.

**Respuesta por inmueble**
- Estado:
  - `registrada`, con signatura, fecha de alta y plazas;
  - `baja`, con fecha y precisión;
  - `no_consta`.
- Cómo se cruzó:
  - `exacta_rc`;
  - `por_direccion` ("posible coincidencia por dirección");
  - `parcial` (registro sin planta ni puerta, asociado al edificio).
- Si varias signaturas comparten referencia, se muestran todas.

**Resumen por edificio:** "Constan N viviendas turísticas registradas y M dadas de baja".

**Textos fijos**
- Qué significa cada estado, con los matices legales de los antiobjetivos.
- Fecha de datos.
- Atribución "Fuente: Registro de Turismo de la Comunitat Valenciana, Generalitat Valenciana (CC BY)" y Catastro.

**Endpoints orientativos**
- `GET /api/autocompletar?q=`
- `GET /api/edificio/{rc14}`
- `GET /api/inmueble/{rc20}`
- `GET /api/estado`

**Protección:** límite de peticiones por IP.

## Pendiente de investigar al construir

- Localizar el dataset vigente de **bloques y conjuntos de viviendas turísticas** (y, si existe, de apartamentos turísticos) de la GVA. El histórico de 2025 los incluía, pero `tur-gestur-vt` solo trae viviendas sueltas (`CV-VUT`). Si existe, se añade a la ingesta para que los pisos de un bloque registrado no salgan como "no consta".
- Las dos comprobaciones del fichero CAT (ver "Datos del Catastro").

## Calidad y pruebas

- Parser de direcciones con un catálogo de casos reales, con el porcentaje de filas que se separan bien.
- Altas, bajas, reactivaciones y aborto con CSV pequeños de ejemplo.
- Carga del histórico y enlace entre signaturas antigua y nueva.
- Autocompletado: casos reales con y sin tildes, con sigla abreviada o completa.
- API con base de datos de pruebas.
- Métrica: porcentaje de viviendas de València con referencia válida tras el cruce (objetivo > 95 %).

## Decisiones que quedan a quien lo construya

- Librerías concretas (acceso a PostgreSQL, migraciones) y estructura de carpetas (cuando existan las cuentas).
- Gramática exacta del parser.
- Diseño visual dentro de "móvil, castellano, sencillo".
- Valores de límite de peticiones y umbrales de similitud del autocompletado.
