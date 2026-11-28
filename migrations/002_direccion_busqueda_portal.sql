-- Autocompletado: agrupar por portal y mostrar el texto del portal deprisa.

-- Dirección del portal normalizada ("CL CUENCA 51"). Agrupa las viviendas del
-- RTCV que no tienen edificio identificado en el Catastro.
ALTER TABLE direccion_busqueda ADD COLUMN clave_portal TEXT;

CREATE INDEX direccion_busqueda_rc14_idx ON direccion_busqueda (rc14);
CREATE INDEX direccion_busqueda_clave_portal_idx ON direccion_busqueda (clave_portal);
