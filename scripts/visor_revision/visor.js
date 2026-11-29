"use strict";

const byId = (id) => document.getElementById(id);
const label = (value) => ({ si: "Sí", no: "No", abstencion: "Abstención",
  vigencia_actual: "Vigencia actual" }[value] ||
  value.replaceAll("_", " ").replace(/^./, (first) => first.toUpperCase()));
const names = { estado_revision: "Estado", referencia_fuente: "Archivo y página",
  justificacion: "Justificación", observaciones: "Observaciones" };
const textFields = { referencia_fuente: "source", justificacion: "reason", observaciones: "notes" };
const selects = {};
let session;
let current;
let dirty = false;
let timer;
let saving;
let busy = false;
let suggested = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "No se pudo completar la operación.");
  return data;
}

function message(text, error = false) {
  byId("message").textContent = text;
  byId("message").classList.toggle("error", error);
}

function status() {
  const completed = Object.values(session.estados).filter((value) => value !== "pendiente").length;
  byId("count").textContent = completed + " confirmadas · " + (session.ids.length - completed) + " pendientes";
  byId("progress").value = completed;
  byId("case-select").querySelectorAll("option").forEach((option, index) => {
    const id = option.value;
    const difference = session.discrepancias?.includes(id) ? " · discrepancia" : "";
    const edit = session.ediciones.includes(id) ? " · borrador" : "";
    option.textContent = (index + 1) + " / " + session.ids.length + " · " +
      label(session.estados[id]) + difference + edit;
  });
  const state = session.estados[current.id];
  byId("status").textContent = current.borrador_guardado
    ? (state === "pendiente" ? "Borrador guardado" : "Cambios por confirmar") : label(state);
  byId("status").classList.toggle("done", state !== "pendiente");
  for (const link of byId("reports").querySelectorAll('a[href*="finales"], a[href*="articulo"]')) {
    link.hidden = completed !== session.ids.length;
  }
}

function pageLink(card, source) {
  const title = [source.archivo_pdf, source.pagina_pdf ? "p. " + source.pagina_pdf : null]
    .filter(Boolean).join(" · ") || "Fuente sin página registrada";
  const pdf = card.pdfs.find((file) => file.archivo === source.archivo_pdf &&
    file.pagina === source.pagina_pdf);
  if (!pdf) return element("b", title);
  const link = element("a", title);
  link.href = pdf.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function showEvidence(card) {
  const clips = byId("chunks");
  clips.replaceChildren(...card.contexto.map((clip, index) => {
    const block = element("div", "", "chunk");
    block.append(element("span", "Pasaje " + (index + 1) + " · ", "hint"),
      pageLink(card, clip), element("p", clip.texto || ""));
    return block;
  }));
  if (!card.contexto.length) clips.append(element("p", "La traza no registra fragmentos admitidos.", "hint"));
  const reference = byId("reference");
  reference.replaceChildren(element("p", card.referencia || "El lote no registra una respuesta de referencia."));
  reference.append(...card.fuentes.map((source) => pageLink(card, source)));
}

function showComparison(card) {
  if (!card.autores) return;
  const first = card.autores[0];
  const second = card.autores[1];
  const table = document.createElement("table");
  const headers = table.createTHead().insertRow();
  for (const name of ["Criterio", "Autor 1", "Autor 2"]) headers.append(element("th", name));
  const body = table.createTBody();
  for (const key of ["estado_revision", ...Object.keys(session.campos), ...Object.keys(textFields)]) {
    const row = body.insertRow();
    if (first[key] !== second[key] && !(key in textFields)) row.className = "difference";
    row.append(element("th", names[key] || session.campos[key][0]));
    for (const author of card.autores) {
      row.append(element("td", key in textFields ? author[key] : label(author[key])));
    }
  }
  byId("author-values").replaceChildren(table);
}

function copyAgreed() {
  if (busy || !current.autores) return;
  const [first, second] = current.autores;
  for (const [key, select] of Object.entries(selects)) {
    if (first[key] === second[key]) select.value = first[key];
  }
  if (first.estado_revision === second.estado_revision) {
    byId("unavailable").checked = first.estado_revision === "no_evaluable";
  }
  updateControls();
  changed();
}

function updateControls() {
  const index = session.ids.indexOf(current.id);
  const unavailable = byId("unavailable").checked;
  byId("case-select").disabled = busy;
  byId("previous").disabled = busy || index === 0;
  byId("next").disabled = busy || index + 1 === session.ids.length;
  byId("confirm").disabled = busy;
  byId("use-agreed").disabled = busy;
  byId("show-suggestions").disabled = busy;
  byId("unavailable").disabled = busy || current.salida === null;
  for (const select of Object.values(selects)) select.disabled = busy || unavailable;
  for (const id of Object.values(textFields)) byId(id).disabled = busy;
}

function display(card) {
  current = card;
  suggested = false;
  byId("assistance").hidden = !card.tiene_sugerencia;
  byId("suggestions").hidden = true;
  byId("suggestions").replaceChildren();
  byId("show-suggestions").textContent = "Mostrar sugerencias";
  byId("show-suggestions").setAttribute("aria-expanded", "false");
  byId("case-select").value = card.id;
  byId("case-id").textContent = card.id;
  byId("question").textContent = card.pregunta;
  byId("question-type").hidden = !card.tipo_consulta;
  byId("question-type").textContent = label(card.tipo_consulta || "");
  byId("answer").textContent = card.salida === null ? "Salida no registrada en el expediente." : card.salida;
  showEvidence(card);
  showComparison(card);
  const saved = card.etiquetas;
  for (const [key, select] of Object.entries(selects)) select.value = saved[key];
  for (const [key, id] of Object.entries(textFields)) byId(id).value = saved[key];
  byId("unavailable").checked = card.salida === null || saved.evidencia_disponible === "sin_verificar";
  updateControls();
  status();
}

function draft() {
  const unavailable = byId("unavailable").checked;
  const fields = { estado_revision: unavailable ? "no_evaluable" : "pendiente" };
  for (const [key, select] of Object.entries(selects)) {
    fields[key] = unavailable ? (key === "evidencia_disponible" ? "sin_verificar" : "") : select.value;
  }
  for (const [key, id] of Object.entries(textFields)) fields[key] = byId(id).value;
  return fields;
}

async function write(confirm) {
  const result = await request("/api/guardar", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Revision-Token": session.token },
    body: JSON.stringify({ id: current.id, revision: current.revision, fields: draft(), confirmar: confirm })
  });
  current.revision = result.revision;
  current.borrador_guardado = result.borrador_guardado === true;
  session.estados[current.id] = result.estado_confirmado ?? result.etiquetas.estado_revision;
  session.ediciones = session.ediciones.filter((id) => id !== current.id);
  if (result.borrador_guardado) session.ediciones.push(current.id);
  status();
  message(confirm ? "Ficha confirmada y guardada." : "Borrador guardado.");
}

async function flush() {
  clearTimeout(timer);
  if (saving) await saving;
  if (!dirty) return;
  dirty = false;
  saving = write(false);
  try {
    await saving;
  } catch (error) {
    dirty = true;
    throw error;
  } finally {
    saving = undefined;
  }
}

function changed() {
  dirty = true;
  message("Guardando…");
  clearTimeout(timer);
  timer = setTimeout(() => flush().catch((error) => message(error.message, true)), 350);
}

async function move(key) {
  if (busy || !key || key === current.id) return;
  busy = true;
  updateControls();
  try {
    await flush();
    display(await request("/api/ficha/" + key));
    message("");
  } catch (error) {
    byId("case-select").value = current.id;
    message(error.message, true);
  } finally {
    busy = false;
    updateControls();
  }
}

async function confirm(event) {
  event.preventDefault();
  if (busy) return;
  busy = true;
  updateControls();
  try {
    await flush();
    await write(true);
    const i = session.ids.indexOf(current.id);
    const next = [...session.ids.slice(i + 1), ...session.ids.slice(0, i)].find(
      (id) => session.estados[id] === "pendiente");
    if (next) display(await request("/api/ficha/" + next));
  } catch (error) {
    message(error.message, true);
  } finally {
    busy = false;
    updateControls();
  }
}

async function toggleSuggestions() {
  if (busy) return;
  const button = byId("show-suggestions");
  const panel = byId("suggestions");
  if (!panel.hidden) {
    panel.hidden = true;
    button.textContent = "Mostrar sugerencias";
    button.setAttribute("aria-expanded", "false");
    return;
  }
  busy = true;
  updateControls();
  try {
    if (!suggested) {
      const entry = await request("/api/sugerencias/" + current.id);
      panel.append(element("p", "Propuesta automática. Comprueba cada etiqueta antes de confirmar.", "hint"));
      if (entry.atencion.length) {
        const alerts = element("ul", "", "attention");
        for (const note of entry.atencion) alerts.append(element("li", note));
        panel.append(alerts);
      }
      const criteria = document.createElement("dl");
      for (const [key, [title]] of Object.entries(session.campos)) {
        criteria.append(element("dt", title + " · " + label(entry.campos[key] || "no_aplica")),
          element("dd", entry.motivos[key]));
      }
      panel.append(criteria);
      if (session.estados[current.id] === "pendiente" && !byId("unavailable").checked) {
        for (const [key, select] of Object.entries(selects)) {
          if (!select.value) select.value = entry.campos[key];
        }
        for (const [key, id] of Object.entries(textFields)) {
          if (!byId(id).value) byId(id).value = entry.campos[key];
        }
      }
      suggested = true;
    }
    panel.hidden = false;
    button.textContent = "Ocultar sugerencias";
    button.setAttribute("aria-expanded", "true");
  } catch (error) {
    message(error.message, true);
  } finally {
    busy = false;
    updateControls();
  }
}

function fields() {
  for (const [key, [title, options]] of Object.entries(session.campos)) {
    const field = element("div", "", "field");
    const name = element("label", title);
    name.htmlFor = key;
    const select = document.createElement("select");
    select.id = key;
    select.append(new Option("Seleccionar…", ""));
    for (const value of options) select.append(new Option(label(value), value));
    field.append(name, select);
    byId("fields").append(field);
    selects[key] = select;
  }
}

async function start() {
  session = await request("/api/estado");
  session.ediciones = Array.isArray(session.ediciones) ? session.ediciones : [];
  session.campos = Object.fromEntries(session.campos.map(([key, title, options]) => [key, [title, options]]));
  byId("reviewer").textContent = session.modo === "consenso" ? "Consolidación" : label(session.autor);
  byId("reports").hidden = session.modo !== "consenso";
  byId("comparison").hidden = session.modo !== "consenso";
  byId("rubric").textContent = session.rubrica;
  byId("progress").max = session.ids.length;
  for (const id of session.ids) byId("case-select").append(new Option("", id));
  fields();
  const first = session.posicion || session.ids[0];
  display(await request("/api/ficha/" + first));
  byId("loading").hidden = true;
  byId("viewer").hidden = false;
  byId("case-select").addEventListener("change", (event) => move(event.target.value));
  byId("previous").addEventListener("click", () => move(session.ids[session.ids.indexOf(current.id) - 1]));
  byId("next").addEventListener("click", () => move(session.ids[session.ids.indexOf(current.id) + 1]));
  byId("annotation").addEventListener("input", changed);
  byId("unavailable").addEventListener("change", () => {
    if (byId("unavailable").checked) for (const select of Object.values(selects)) select.value = "";
    else if (selects.evidencia_disponible.value === "sin_verificar") selects.evidencia_disponible.value = "";
    updateControls();
  });
  selects.evidencia_disponible.addEventListener("change", () => {
    if (selects.evidencia_disponible.value === "sin_verificar") {
      byId("unavailable").checked = true;
      updateControls();
    }
  });
  byId("annotation").addEventListener("submit", confirm);
  byId("show-suggestions").addEventListener("click", toggleSuggestions);
  byId("use-agreed").addEventListener("click", copyAgreed);
  for (const link of document.querySelectorAll("footer a[download]")) {
    link.addEventListener("click", async (event) => {
      event.preventDefault();
      try {
        if (busy) return;
        busy = true;
        updateControls();
        await flush();
        const response = await fetch(link.href);
        if (!response.ok) throw new Error((await response.json()).error);
        const filename = response.headers.get("Content-Disposition").split('"')[1];
        const url = URL.createObjectURL(await response.blob());
        const download = document.createElement("a");
        download.href = url;
        download.download = filename;
        download.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (error) {
        message(error.message, true);
      } finally {
        busy = false;
        updateControls();
      }
    });
  }
  window.addEventListener("beforeunload", (event) => {
    if (dirty || saving) event.preventDefault();
  });
}

start().catch((error) => {
  byId("loading").textContent = error.message;
  byId("loading").classList.add("error");
});
