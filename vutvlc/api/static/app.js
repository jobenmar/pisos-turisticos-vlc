// Autocompletado de la barra de búsqueda.
// Espera 250 ms después de la última tecla antes de preguntar a la API, para
// no lanzar una petición por cada letra.

const ESPERA_MS = 250;
const RC = /^[0-9A-Z]{14}([0-9A-Z]{6})?$/; // referencia de edificio (14) o de inmueble (20)

const entrada = document.getElementById("busqueda");
const lista = document.getElementById("sugerencias");
const sinResultados = document.getElementById("sin-resultados");
let temporizador = null;
let sugerencias = [];
let seleccionada = -1;
let ultimaConsulta = "";

function limpiarRc(texto) {
  return texto.replace(/[\s-]/g, "").toUpperCase();
}

function destino(s) {
  if (s.referencia) return `/referencia?rc=${encodeURIComponent(s.referencia)}`;
  if (s.rc14) return `/edificio/${encodeURIComponent(s.rc14)}`;
  if (s.clave_portal) return `/portal?clave=${encodeURIComponent(s.clave_portal)}`;
  return null;
}

function cerrar() {
  lista.hidden = true;
  entrada.setAttribute("aria-expanded", "false");
  seleccionada = -1;
}

function pintar() {
  lista.replaceChildren();
  sugerencias.forEach((s, i) => {
    const li = document.createElement("li");
    li.id = `sugerencia-${i}`;
    li.setAttribute("role", "option");
    li.setAttribute("aria-selected", String(i === seleccionada));
    li.textContent = s.texto;
    const tipo = document.createElement("span");
    tipo.className = "tipo";
    tipo.textContent = s.referencia ? "Referencia catastral" : s.rc14 ? "Edificio" : "Dirección del registro";
    li.append(tipo);
    li.addEventListener("click", () => ir(s));
    lista.append(li);
  });
  lista.hidden = sugerencias.length === 0;
  entrada.setAttribute("aria-expanded", String(!lista.hidden));
  if (seleccionada >= 0) entrada.setAttribute("aria-activedescendant", `sugerencia-${seleccionada}`);
}

function ir(s) {
  const url = destino(s);
  if (url) window.location.href = url;
}

async function buscar(texto) {
  ultimaConsulta = texto;
  const rc = limpiarRc(texto);
  if (RC.test(rc)) {
    sugerencias = [{ texto: rc, referencia: rc }];
    sinResultados.hidden = true;
    seleccionada = 0;
    pintar();
    return;
  }
  if (texto.trim().length < 3) {
    sugerencias = [];
    sinResultados.hidden = true;
    cerrar();
    return;
  }
  try {
    const respuesta = await fetch(`/api/autocompletar?q=${encodeURIComponent(texto)}`);
    if (!respuesta.ok) return;
    const datos = await respuesta.json();
    if (texto !== ultimaConsulta) return; // llegó tarde: el usuario ya escribió otra cosa
    sugerencias = datos;
    seleccionada = -1;
    sinResultados.hidden = sugerencias.length > 0;
    pintar();
  } catch {
    // Sin conexión: no mostramos nada.
  }
}

entrada.addEventListener("input", () => {
  clearTimeout(temporizador);
  temporizador = setTimeout(() => buscar(entrada.value), ESPERA_MS);
});

entrada.addEventListener("keydown", (evento) => {
  if (evento.key === "ArrowDown" && sugerencias.length) {
    seleccionada = Math.min(seleccionada + 1, sugerencias.length - 1);
    pintar();
    evento.preventDefault();
  } else if (evento.key === "ArrowUp" && sugerencias.length) {
    seleccionada = Math.max(seleccionada - 1, 0);
    pintar();
    evento.preventDefault();
  } else if (evento.key === "Enter") {
    // Con una sugerencia marcada (o solo una), se va a ella; si no, el
    // formulario se envía a /referencia por si es una referencia catastral.
    const elegida = sugerencias[seleccionada >= 0 ? seleccionada : 0];
    if (elegida) {
      evento.preventDefault();
      ir(elegida);
    }
  } else if (evento.key === "Escape") {
    cerrar();
  }
});

document.addEventListener("click", (evento) => {
  if (!lista.contains(evento.target) && evento.target !== entrada) cerrar();
});
