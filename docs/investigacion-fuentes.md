# Fuentes de datos: viviendas turísticas en València

Investigación del 25/11/2026.

## 1. Registro de Turismo de la Comunitat Valenciana (GVA): fuente principal

- Catálogo: https://dadesobertes.gva.es/es/dataset/tur-gestur-vt
- API CKAN: `https://dadesobertes.gva.es/api/3/action/package_show?id=tur-gestur-vt`
- Formatos: CSV (separador `;`, UTF-8), JSON y XML.
- Actualización: diaria (el último recurso es del 25/11/2026).
- Licencia: CC BY (hay que citar a la Generalitat Valenciana).
- Contenido: solo viviendas **en alta**. No trae fecha de baja ni estado.

Columnas: `cod_municipio; cod_provincia; cp; direccion; dormit_totales; estudio; fecha_alta; habdoble; habindi; municipio; nombre; numplazasdoble; numplazasindi; plazas_totales; provincia; ref_catastral; rural; signatura; superficie; web`

Cifras de la descarga del 25/11/2026:

| | |
|---|---|
| Registros en toda la Comunitat | 89.986 |
| Ciudad de València (`cod_provincia=46`, `cod_municipio=250`) | 5.688 |
| Con referencia catastral de 20 caracteres | 5.081 (89 %) |
| Sin referencia catastral | 602 (casi todas altas de 2023-2026) |
| Referencias de 18 o 19 caracteres (mal escritas) | 5 |
| Signaturas repetidas | 0 |
| Referencias catastrales repetidas | 39 |

- `signatura`: identificador único, con formato `CV-VUT0052177-V`.
- `direccion`: sigue el estilo del Catastro, por ejemplo `CL CUENCA, 51, Pl:00 Pt:01` o `C LIRIO, 32 Bl:A Pl:B Pt:4`. El formato varía entre registros (`CL` frente a `C`, con o sin coma, `Es:T Pl:OD Pt:OS` cuando no hay escalera, planta ni puerta).

Hay un dataset antiguo con histórico de altas y bajas, `dades-turisme-habitatges-comunitat-valenciana-2025`. Tiene columnas `Estado` y `Fecha baja` y direcciones desglosadas (Via, Número, Piso, Puerta), pero está congelado en enero de 2025.

## 2. Registro Único de Arrendamientos (Ministerio de Vivienda): no sirve como fuente

- Lo creó el RD 1312/2024 y funcionó desde el 1/7/2025, con el número NRUA.
- El Tribunal Supremo lo anuló parcialmente en mayo de 2026 (STS 620/2026, a recurso de la Generalitat Valenciana), por invadir competencias autonómicas. Según las fuentes consultadas, el NRUA desaparece.
- Nunca se publicó como datos abiertos ni ofreció una consulta masiva por dirección.
- Conclusión: el registro oficial que hay que consultar es el autonómico (punto 1).
- Pendiente: confirmar el fallo exacto en CENDOJ o el BOE (8/6/2026).

## 3. Catastro: clave común y normalización de direcciones

Servicio JSON gratuito, sin clave de acceso. Probado con éxito:

- Referencia → dirección: `https://ovc.catastro.meh.es/OVCServWeb/OVCWcfCallejero/COVCCallejero.svc/json/Consulta_DNPRC?RefCat=<RC>`
  - Devuelve vía (código y nombre), número, escalera, planta, puerta, uso, superficie y año.
- Dirección → referencia: `Consulta_DNPLOC` (provincia, municipio, sigla, calle, número, y opcionalmente bloque, escalera, planta y puerta).
- Callejero oficial: `ConsultaVia` / `ConsultaMunicipio`, para autocompletar calles.
- Descarga masiva: INSPIRE (direcciones y parcelas en GML/WFS) por municipio.

Ojo: en el Catastro València tiene el código de municipio **900**, mientras que el INE y la GVA usan el **250**.

## 4. Ayuntamiento de València: complementaria

- Censo de Alojamientos Turísticos (CATAV): se difunde por el geoportal, pero su capa pública debe ir anonimizada o agregada. No aparece en el catálogo de datos abiertos (opendata.vlci.valencia.es).
- Útil más adelante: capas de zonificación urbanística (dónde se permite el uso turístico) y moratoria de licencias.

## 4b. Marco legal: qué significa estar o no estar en el registro

Fuente principal: las [preguntas frecuentes oficiales de la Dirección General de Turismo, versión del 02/07/2026](https://cindi.gva.es/es/web/turisme/habitatges-dus-turistic), que citan esta normativa:
- Ley 15/2018 de turismo, ocio y hospitalidad.
- Decreto 10/2021 de alojamiento turístico.
- Decreto 1/2022 del Registro de Turismo.
- Decreto-ley 9/2024.
- Ley 6/2024 de simplificación administrativa.

- **Qué es una vivienda turística (VUT):** el inmueble completo, cedido con fines turísticos por 10 noches o menos al mismo inquilino, con informe municipal favorable de compatibilidad urbanística y, en su caso, título habilitante municipal (pregunta 1).
- **La inscripción es previa y obligatoria:** para dedicar una vivienda a uso turístico hay que presentar declaración responsable y obtener el número de inscripción (preguntas 6 y 7). Toda publicidad debe incluir ese número y la localización exacta (pregunta 27).
- **Alquiler por habitaciones:** prohibido como VUT; es infracción muy grave (pregunta 5).
- **Más de 10 noches:** es otro tipo de arrendamiento (de temporada, regulado por la LAU) y no requiere inscripción turística. Pero si se hace dentro del periodo declarado como turístico sin comunicarlo, es causa de baja (preguntas 2 a 4).
- **Periodo de funcionamiento:** obligatorio desde el Decreto-ley 9/2024. Solo se puede comercializar turísticamente en el periodo declarado. Este dato **no aparece en los datos abiertos**.
- **Validez de 5 años:** pasado el plazo sin renovar, la vivienda se da de baja (preguntas 8 a 14). Las inscritas antes del 8/8/2024 renuevan el 8/8/2029.
- **Referencia catastral:** obligatoria, única e individualizada. Mientras se tramita una división horizontal se admite el código registral único (CRU) durante un año como máximo. Las inscritas antes debían comunicarla hasta el 31/12/2024; si no, se abre expediente de baja (preguntas 1, 15 y 16). Varias viviendas no pueden compartir referencia; deben reclasificarse como bloque o conjunto.
- **Registro Único estatal (NRUA):** no es exigible desde el 21/5/2026 por la STS 620/2026. Solo es obligatoria la inscripción en el Registro de Turismo de la Comunitat Valenciana (pregunta 32).

**Conclusión:**
- Una vivienda que se alquila como turística (10 noches o menos, entera) y no está en el registro no tiene título para esa actividad.
- Pero "no está en el dataset" no prueba que sea ilegal, por varias razones:
  1. Puede ser otra modalidad registrada en otro conjunto de datos: bloques o conjuntos de viviendas turísticas (24 bloques en València en enero de 2025), apartamentos turísticos u hoteles.
  2. Puede alquilarse de forma legal sin ser turística: temporada (más de 10 noches) o vivienda habitual.
  3. Puede haber retraso entre la inscripción y su publicación, o un trámite en subsanación.
  4. Puede haber errores de cruce: sin referencia catastral, dirección mal escrita o referencia mal copiada.
- A la inversa, estar registrada tampoco prueba que sea legal hoy:
  1. Puede carecer de título municipal; hay campaña de depuración de informes de compatibilidad (caso Patraix, 24 bajos dados de baja tras presión vecinal).
  2. Puede alquilarse fuera del periodo declarado.
  3. Puede tener la inscripción caducada pero pendiente de baja.
- No existe cifra oficial del porcentaje de viviendas turísticas legales presentes en los datos abiertos. Por definición legal deberían estar todas las VUT inscritas, salvo el retraso de publicación. Con las descargas diarias podremos medir ese retraso nosotros mismos.

## 4c. Histórico congelado de 2025

- Dataset: `dades-turisme-habitatges-comunitat-valenciana-2025`, recurso `listaviviendas_19600101.csv`, en latin-1. Es el listado de **todas** las inscripciones desde el inicio del registro, con estado y fecha de baja. Se dejó de actualizar en enero de 2025.
- València: 8.926 inscripciones:
  - unidades de alojamiento: 6.065 en alta y 2.832 de baja;
  - 24 bloques en alta;
  - 2 conjuntos en alta y 3 de baja.
- Bajas por año: 286 (2018), 275 (2019), 107 (2020), 215 (2021), 283 (2022), 344 (2023), 468 (2024).
- Formato de signatura antiguo `VT-52177-V`; el nuevo es `CV-VUT0052177-V` (mismo número, con ceros a la izquierda).
- Cruce con hoy:
  - de las 6.065 unidades en alta en enero de 2025, 4.687 siguen y **1.378 han desaparecido**;
  - hay 988 nuevas;
  - 13 que estaban de baja vuelven a estar en alta.

## 4d. Referencia catastral

- 20 caracteres.
- Urbana: 7 de finca o parcela + 7 de hoja del plano catastral (cuadrícula UTM) + 4 del inmueble dentro de la parcela (`0001`, `0002`…) + 2 de control.
  - Los 14 primeros son el edificio o parcela; todos los pisos de un edificio los comparten.
- Rústica: provincia (2) + municipio (3) + sector (1) + polígono (3) + parcela (5) + inmueble (4) + control (2).
- Todo inmueble inscrito en el Catastro tiene una. Puede faltar en el registro si:
  - es una obra nueva o una división horizontal aún no dada de alta en el Catastro (en ese caso va el CRU);
  - o el titular no la comunicó.

## 4e. Descarga masiva del Catastro

- "Descarga masiva de información catastral alfanumérica" en formato CAT, por municipio: gratuita, actualización semestral, todos los datos excepto titularidad y valor ([datos.gob.es](https://datos.gob.es/catalogo/e05250001-descarga-masiva-de-informacion-catastral-alfanumerica)).
- Acceso: https://www.sedecatastro.gob.es/Accesos/SECAccDescargaDatos.aspx. **Por confirmar:** si exige identificarse con certificado digital o Cl@ve, y el detalle del registro de inmueble (tipo 15: referencia de 20 caracteres con escalera, planta y puerta). Especificación: https://www.catastro.hacienda.gob.es/documentos/formatos_intercambio/catastro_fin_cat_2006.pdf
- Permite tener todos los inmuebles de València en local y no llamar al Catastro en cada búsqueda.

## 4f. Otras modalidades en datos abiertos (comprobado el 28/11/2026)

- Datasets `tur-gestur-*`, diarios y con el mismo estilo de esquema:
  - `vt`: viviendas de uso turístico;
  - `alb`: albergues;
  - `ca`: campings;
  - `cr`: casas rurales;
  - `ap`: áreas de pernocta;
  - `afp`: acampadas en finca particular;
  - `agv`: agencias de viajes.
- **No hay dataset vigente de bloques ni de conjuntos de viviendas turísticas.** Solo aparecen en el histórico congelado de enero de 2025, con signatura `BL…`: 24 bloques y 2 conjuntos en alta en València.
- Hoteles: `dades-turisme-hotels-comunitat-valenciana`, actualizado por última vez en junio de 2026. Parece congelado como el histórico.
- **Pendiente:** decidir si se cargan los bloques y conjuntos del histórico como referencia aproximada. También se podría pedir a la Generalitat que publique su dataset diario.
- **Hora de publicación:** el CSV de `tur-gestur-vt` se ha publicado a las 15:27 UTC (25/11) y a las 18:25 UTC (27/11). No es fija; la tarea diaria debería ejecutarse por la noche (≈ 21:00 UTC), no a las 17:00.

## 5. Para fases posteriores

- Inside Airbnb (anuncios con número de licencia), para cruzar con el registro.

## Normalización propuesta

1. Clave principal de la vivienda: **referencia catastral de 20 caracteres**. Los primeros 14 identifican la parcela o edificio, y del 15 al 18 el inmueble.
2. Para registros sin referencia o con referencia inválida: separar con una expresión regular `direccion` en sigla, vía, número, bloque, escalera, planta y puerta, y resolverla con `Consulta_DNPLOC`.
3. Normalizar las búsquedas de los usuarios igual: texto → calle del callejero del Catastro → número → lista de inmuebles del edificio (planta y puerta).
4. Validar el dígito de control de la referencia catastral.
5. Guardar instantáneas diarias del CSV de la GVA. Así se detectan las **bajas** (viviendas que desaparecen), algo que el dataset vigente no informa.
