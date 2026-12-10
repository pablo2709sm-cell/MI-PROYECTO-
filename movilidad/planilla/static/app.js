"use strict";
/* Planillas de Movilidad - interfaz (sin dependencias) */
const S = { yo: null, empresas: [], tope: 45 };
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const vista = $("#vista");
const GENERICOS = new Set(["movilidad", "taxi", "pasaje", "pasajes", "viaje", "viajes", "traslado", "traslados", "varios",
  "gestiones", "gestion", "diligencia", "diligencias", "trabajo", "oficina", "reunion", "visita", "-"]);

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const money = n => Number(n || 0).toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const corr = n => String(n).padStart(4, "0");
const hoy = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
function fechaTxt(iso) { if (!iso) return ""; const [y, m, d] = iso.split("-"); return `${d}-${m}-${y.slice(2)}`; }
function norm(s) { return (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\./g, " ").trim().replace(/\s+/g, " "); }
const esGenerico = m => { const n = norm(m); return n.length < 8 || GENERICOS.has(n); };

function toast(msg, error = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (error ? " error" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), error ? 6000 : 3000);
}

async function api(path, { method = "GET", json, form } = {}) {
  const opts = { method, headers: { "X-Mov": "1" }, credentials: "same-origin" };
  if (json !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(json); }
  if (form) opts.body = form;
  const r = await fetch(path, opts);
  if (r.status === 401 && !path.startsWith("/api/login")) { S.yo = null; location.hash = "#/login"; throw new Error("Debes iniciar sesión"); }
  const tipo = r.headers.get("content-type") || "";
  const data = tipo.includes("json") ? await r.json() : r;
  if (!r.ok) {
    let msg = data?.detail ?? `Error ${r.status}`;
    if (Array.isArray(msg)) msg = msg.map(e => `${(e.loc || []).slice(1).join(" › ")}: ${e.msg}`).join(" · ");
    throw new Error(msg);
  }
  return data;
}

async function descargar(url) {
  try {
    const r = await fetch(url, { credentials: "same-origin" });
    if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.detail || `Error ${r.status}`); }
    const nombre = (r.headers.get("content-disposition") || "").match(/filename="([^"]+)"/)?.[1] || "archivo";
    const blob = await r.blob();
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: nombre });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) { toast(e.message, true); }
}

function opcionesEmpresas(sel, soloActivas = true) {
  return S.empresas.filter(e => !soloActivas || e.activa || e.id === sel)
    .map(e => `<option value="${e.id}" ${e.id === sel ? "selected" : ""}>${esc(e.razon_social)} - ${esc(e.ruc)}</option>`).join("");
}

async function cargarSesion() {
  S.yo = await api("/api/yo");
  const [emp, aj] = await Promise.all([api("/api/empresas"), api("/api/ajustes")]);
  S.empresas = emp; S.tope = aj.tope_diario;
  $("#topbar").classList.remove("hidden");
  $("#quien").textContent = `${S.yo.nombres || S.yo.usuario} · ${S.yo.usuario}${S.yo.es_admin ? " · RRHH" : ""}`;
  $$(".solo-admin").forEach(el => el.classList.toggle("hidden", !S.yo.es_admin));
}

/* ------------------------------------------------------------------ router */
const rutas = [
  [/^#\/login$/, vLogin],
  [/^#\/planillas$/, vMisPlanillas],
  [/^#\/planilla\/nueva$/, () => vEditor(null)],
  [/^#\/planilla\/(\d+)$/, m => vEditor(Number(m[1]))],
  [/^#\/perfil$/, vPerfil],
  [/^#\/admin\/(planillas|usuarios|empresas|ajustes)$/, m => vAdmin(m[1])],
];

async function router() {
  const h = location.hash || "#/planillas";
  if (h !== "#/login" && !S.yo) {
    try { await cargarSesion(); } catch { location.hash = "#/login"; return; }
  }
  $$("#nav a").forEach(a => a.classList.toggle("activo", h.startsWith("#/" + a.dataset.r) ||
    (a.dataset.r === "planillas" && h.startsWith("#/planilla"))));
  for (const [re, fn] of rutas) {
    const m = h.match(re);
    if (m) { try { await fn(m); } catch (e) { if (e.message !== "Debes iniciar sesión") vista.innerHTML = `<div class="card">${esc(e.message)}</div>`; } return; }
  }
  location.hash = "#/planillas";
}
window.addEventListener("hashchange", router);
$("#btn-salir").onclick = async () => {
  await api("/api/logout", { method: "POST" }).catch(() => {});
  S.yo = null; $("#topbar").classList.add("hidden"); location.hash = "#/login";
};

/* ------------------------------------------------------------------ login / registro */
async function vLogin() {
  $("#topbar").classList.add("hidden");
  const est = await api("/api/estado");
  let modo = est.hay_usuarios ? "ingresar" : "registro";
  const pintar = () => {
    vista.innerHTML = `
    <div class="card login">
      <div class="brand" style="margin-bottom:14px"><div class="logo">M</div>
        <div><h1>Planillas de Movilidad</h1><p class="muted small">DS 159-2007-EF · Art. 37 inc. a1) LIR</p></div></div>
      ${est.registro_abierto && est.hay_usuarios ? `<div class="tabs">
        <a href="#" data-m="ingresar" class="${modo === "ingresar" ? "activo" : ""}">Ingresar</a>
        <a href="#" data-m="registro" class="${modo === "registro" ? "activo" : ""}">Crear cuenta</a></div>` : ""}
      ${!est.hay_usuarios ? `<p class="muted small">Primera vez: la cuenta que crees ahora será la de <b>administrador (RRHH)</b>.</p>` : ""}
      <form id="f">
        <label>Usuario<input name="usuario" autocomplete="username" required autofocus></label>
        <label>Contraseña<input name="password" type="password" autocomplete="${modo === "registro" ? "new-password" : "current-password"}" required ${modo === "registro" ? 'minlength="8"' : ""}></label>
        ${modo === "registro" ? `
          <label>Apellidos y nombres<input name="nombres" required minlength="3"></label>
          <label>DNI<input name="dni" inputmode="numeric" pattern="[0-9]{8,12}"></label>` : ""}
        <button class="btn primary" type="submit">${modo === "registro" ? "Crear cuenta" : "Ingresar"}</button>
        ${!est.registro_abierto && est.hay_usuarios ? `<p class="muted small">¿No tienes cuenta? Pídela a RRHH.</p>` : ""}
      </form>
    </div>`;
    $$(".tabs a").forEach(a => a.onclick = ev => { ev.preventDefault(); modo = a.dataset.m; pintar(); });
    $("#f").onsubmit = async ev => {
      ev.preventDefault();
      const datos = Object.fromEntries(new FormData(ev.target));
      try {
        await api(modo === "registro" ? "/api/registro" : "/api/login", { method: "POST", json: datos });
        await cargarSesion();
        location.hash = modo === "registro" ? "#/perfil" : "#/planillas";
        if (modo === "registro") toast("Cuenta creada. Completa tu CECO y sube tu firma.");
      } catch (e) { toast(e.message, true); }
    };
  };
  pintar();
}

/* ------------------------------------------------------------------ mis planillas */
function faltantesPerfil() {
  const f = [];
  if (!S.yo.nombres) f.push("apellidos y nombres");
  if (!S.yo.dni) f.push("DNI");
  if (!S.yo.ceco) f.push("CECO");
  if (!S.yo.tiene_firma) f.push("firma");
  return f;
}

async function vMisPlanillas() {
  const lista = await api("/api/planillas");
  const falta = faltantesPerfil();
  const total = lista.reduce((a, p) => a + p.total, 0);
  vista.innerHTML = `
    ${falta.length ? `<ul class="avisos"><li>Completa tu perfil (${esc(falta.join(", "))}) en <a href="#/perfil">Mi perfil</a> antes de emitir planillas.</li></ul>` : ""}
    <div class="card">
      <div class="fila entre" style="margin-bottom:12px">
        <div><h2 style="margin:0">Mis planillas</h2>
          <p class="muted small">Siguiente correlativo: <b>${corr(S.yo.siguiente_correlativo)}</b> · ${lista.length} planilla(s) · S/ ${money(total)}</p></div>
        <a class="btn primary" href="#/planilla/nueva">+ Nueva planilla</a>
      </div>
      ${lista.length ? `<div class="tabla-wrap"><table>
        <thead><tr><th>Correlativo</th><th>Emisión</th><th>Periodo</th><th>Empresa</th><th>CECO</th><th class="num">Viajes</th><th class="num">Total S/</th><th></th></tr></thead>
        <tbody>${lista.map(p => `<tr class="clic" data-id="${p.id}">
          <td class="mono">${p.correlativo_txt}</td><td>${fechaTxt(p.fecha_emision)}</td>
          <td>${fechaTxt(p.desde)}${p.hasta !== p.desde ? " al " + fechaTxt(p.hasta) : ""}</td>
          <td>${esc(p.empresa)}</td><td>${esc(p.ceco)}</td><td class="num">${p.lineas_count}</td>
          <td class="num mono">${money(p.total)}</td>
          <td class="num"><button class="btn chico" data-pdf="${p.id}">PDF</button> <button class="btn chico" data-xl="${p.id}">Excel</button></td>
        </tr>`).join("")}</tbody></table></div>`
      : `<div class="vacio">Aún no tienes planillas. Crea la primera con <b>+ Nueva planilla</b>.</div>`}
    </div>`;
  $$("tr.clic").forEach(tr => tr.onclick = ev => {
    if (ev.target.dataset.pdf) return descargar(`/api/planillas/${ev.target.dataset.pdf}/pdf`);
    if (ev.target.dataset.xl) return descargar(`/api/planillas/${ev.target.dataset.xl}/excel`);
    location.hash = `#/planilla/${tr.dataset.id}`;
  });
}

/* ------------------------------------------------------------------ editor de planilla */
async function vEditor(id) {
  const p = id ? await api(`/api/planillas/${id}`) : null;
  const propia = !p || p.usuario_id === S.yo.id;
  const ro = !propia;
  const tope = p ? p.tope_diario : S.tope;
  let lineas = p ? p.lineas.map(l => ({ ...l })) :
    [{ fecha: hoy(), motivo: "", origen: "", destino: "", monto: "" }];
  const cab = {
    empresa_id: p ? p.empresa_id : (S.yo.empresa_id || S.empresas[0]?.id),
    ceco: p ? p.ceco : S.yo.ceco,
    fecha_emision: p ? p.fecha_emision : hoy(),
  };
  const nombres = p ? p.nombres : S.yo.nombres, dni = p ? p.dni : S.yo.dni;
  const tieneFirma = p ? p.tiene_firma : S.yo.tiene_firma;

  vista.innerHTML = `
    <div class="fila entre">
      <a href="${ro ? "#/admin/planillas" : "#/planillas"}">← Volver</a>
      <div class="fila">
        ${p ? `<button class="btn" id="b-pdf" ${tieneFirma ? "" : "disabled title='Falta la firma'"}>Descargar PDF</button>
               <button class="btn" id="b-xl" ${tieneFirma ? "" : "disabled title='Falta la firma'"}>Descargar Excel</button>` : ""}
        ${!ro && p ? `<button class="btn peligro" id="b-del">Eliminar</button>` : ""}
        ${!ro ? `<button class="btn primary" id="b-save">${p ? "Guardar cambios" : "Guardar y asignar correlativo"}</button>` : ""}
      </div>
    </div>
    <div class="card">
      <div class="fila entre" style="margin-bottom:12px">
        <h2 style="margin:0">Planilla de gastos de movilidad por trabajador</h2>
        <div class="kpi" style="text-align:right"><div class="l">Correlativo</div>
          <div class="v">${p ? p.correlativo_txt : corr(S.yo.siguiente_correlativo)}</div>
          ${p ? "" : `<div class="muted small">se asigna al guardar</div>`}</div>
      </div>
      <div class="grid">
        <label>Apellidos y nombres<input value="${esc(nombres)}" readonly></label>
        <label>D.N.I.<input value="${esc(dni)}" readonly></label>
        <label>Empresa<select id="c-emp" ${ro ? "disabled" : ""}>${opcionesEmpresas(cab.empresa_id)}</select></label>
        <label>CECO<input id="c-ceco" value="${esc(cab.ceco)}" ${ro ? "readonly" : ""} required></label>
        <label>Fecha de emisión<input id="c-fe" type="date" value="${cab.fecha_emision}" ${ro ? "readonly" : ""}></label>
      </div>
      ${ro ? `<p class="muted small" style="margin-top:8px">Planilla de <b>${esc(p.usuario)}</b> (solo lectura).</p>` : ""}
    </div>
    <div class="card">
      <div class="fila entre" style="margin-bottom:8px">
        <h3 style="margin:0">Desplazamientos</h3>
        <span class="muted small">Tope diario: S/ ${money(tope)} (4% de la RMV)</span>
      </div>
      <div class="tabla-wrap"><table class="lineas">
        <thead><tr><th class="c-fecha">Fecha</th><th>Motivo</th><th>Origen</th><th>Destino</th>
          <th class="c-monto num">Viaje S/</th><th class="c-dia num">Total día</th>${ro ? "" : `<th class="c-acc"></th>`}</tr></thead>
        <tbody id="tb"></tbody>
        <tfoot><tr><td colspan="4" class="num">TOTAL S/.</td><td></td><td class="num" id="tot"></td>${ro ? "" : "<td></td>"}</tr></tfoot>
      </table></div>
      ${ro ? "" : `<div class="fila" style="margin-top:10px">
        <button class="btn" id="b-add">+ Agregar fila</button>
        <button class="btn" id="b-ret" title="Copia la última fila invirtiendo origen y destino">+ Agregar regreso</button>
      </div>`}
    </div>
    <div class="card"><h3>Revisión</h3><ul class="avisos" id="avisos"></ul></div>`;

  const tb = $("#tb");
  const pintarFilas = () => {
    tb.innerHTML = lineas.map((l, i) => ro ? `<tr data-i="${i}">
        <td>${fechaTxt(l.fecha)}</td><td>${esc(l.motivo)}</td><td>${esc(l.origen)}</td><td>${esc(l.destino)}</td>
        <td class="num">${money(l.monto)}</td><td class="num dia"></td></tr>` : `<tr data-i="${i}">
        <td><input type="date" data-k="fecha" value="${esc(l.fecha)}"></td>
        <td><input data-k="motivo" value="${esc(l.motivo)}" placeholder="Tarea realizada (ej. Cierre contable - salida 9 pm)"></td>
        <td><input data-k="origen" value="${esc(l.origen)}" placeholder="Lugar y dirección"></td>
        <td><input data-k="destino" value="${esc(l.destino)}" placeholder="Lugar y dirección"></td>
        <td><input data-k="monto" type="number" min="0" step="0.10" value="${esc(l.monto)}" style="text-align:right"></td>
        <td class="num dia"></td>
        <td class="num"><button class="btn chico" data-dup title="Duplicar">⧉</button> <button class="btn chico peligro" data-del title="Quitar">✕</button></td>
      </tr>`).join("");
    recalcular();
  };
  const recalcular = () => {
    const porDia = {};
    lineas.forEach(l => { if (l.fecha) porDia[l.fecha] = (porDia[l.fecha] || 0) + Number(l.monto || 0); });
    const ultimo = {};
    lineas.forEach((l, i) => { ultimo[l.fecha] = i; });
    $$("tr", tb).forEach(tr => {
      const i = Number(tr.dataset.i), l = lineas[i];
      const td = $(".dia", tr);
      // el total del día va en la última fila de cada fecha (orden de la planilla: por fecha)
      td.textContent = ultimo[l.fecha] === i && l.fecha ? money(porDia[l.fecha]) : "";
      tr.classList.toggle("excede", (porDia[l.fecha] || 0) > tope);
    });
    $("#tot").textContent = money(lineas.reduce((a, l) => a + Number(l.monto || 0), 0));
    const errs = [], avisos = [];
    if (!lineas.length) errs.push("Agrega al menos un desplazamiento.");
    lineas.forEach((l, i) => {
      const faltan = ["motivo", "origen", "destino"].filter(k => !String(l[k] || "").trim());
      if (!l.fecha) errs.push(`Fila ${i + 1}: falta la fecha.`);
      if (faltan.length) errs.push(`Fila ${i + 1}: falta ${faltan.join(", ")}.`);
      if (!(Number(l.monto) > 0)) errs.push(`Fila ${i + 1}: indica el importe del viaje.`);
      if (String(l.motivo || "").trim() && esGenerico(l.motivo)) avisos.push(`Fila ${i + 1}: el motivo "${l.motivo.trim()}" es muy genérico; detalla la tarea realizada.`);
    });
    Object.entries(porDia).sort().forEach(([d, t]) => {
      if (t > tope) avisos.push(`${fechaTxt(d)}: total del día S/ ${money(t)} supera el tope diario de S/ ${money(tope)} (el exceso no es deducible).`);
    });
    if (!tieneFirma) avisos.push(ro ? "El trabajador no tiene firma registrada." : "No tienes firma registrada: súbela en «Mi perfil» para poder descargar la planilla.");
    $("#avisos").innerHTML = errs.map(e => `<li class="error">${esc(e)}</li>`).join("") + avisos.map(a => `<li>${esc(a)}</li>`).join("")
      || `<li style="background:transparent;color:var(--ok)">✓ Todo en orden.</li>`;
    const b = $("#b-save"); if (b) b.disabled = errs.length > 0;
  };

  if (!ro) {
    tb.oninput = ev => {
      const k = ev.target.dataset.k; if (!k) return;
      lineas[Number(ev.target.closest("tr").dataset.i)][k] = ev.target.value;
      recalcular();
    };
    tb.onclick = ev => {
      const i = Number(ev.target.closest("tr")?.dataset.i);
      if (ev.target.hasAttribute("data-del")) { lineas.splice(i, 1); pintarFilas(); }
      if (ev.target.hasAttribute("data-dup")) { lineas.splice(i + 1, 0, { ...lineas[i] }); pintarFilas(); }
    };
    $("#b-add").onclick = () => {
      const u = lineas[lineas.length - 1];
      lineas.push({ fecha: u?.fecha || hoy(), motivo: u?.motivo || "", origen: "", destino: "", monto: "" });
      pintarFilas(); $$("input[data-k=origen]", tb).at(-1)?.focus();
    };
    $("#b-ret").onclick = () => {
      const u = lineas[lineas.length - 1];
      if (!u) return $("#b-add").click();
      lineas.push({ fecha: u.fecha, motivo: u.motivo, origen: u.destino, destino: u.origen, monto: u.monto });
      pintarFilas();
    };
    $("#b-save").onclick = async () => {
      const cuerpo = {
        empresa_id: Number($("#c-emp").value), ceco: $("#c-ceco").value, fecha_emision: $("#c-fe").value,
        lineas: lineas.map(l => ({ fecha: l.fecha, motivo: l.motivo, origen: l.origen, destino: l.destino, monto: Number(l.monto || 0) })),
      };
      try {
        const r = await api(p ? `/api/planillas/${p.id}` : "/api/planillas", { method: p ? "PUT" : "POST", json: cuerpo });
        if (!p) S.yo = await api("/api/yo");
        toast(p ? "Cambios guardados." : `Planilla ${r.correlativo_txt} creada.`);
        if (p) vEditor(p.id); else location.hash = `#/planilla/${r.id}`;
      } catch (e) { toast(e.message, true); }
    };
    if (p) $("#b-del").onclick = async () => {
      if (!confirm(`¿Eliminar la planilla ${p.correlativo_txt}? El correlativo no se volverá a usar.`)) return;
      try { await api(`/api/planillas/${p.id}`, { method: "DELETE" }); toast("Planilla eliminada."); location.hash = "#/planillas"; }
      catch (e) { toast(e.message, true); }
    };
  }
  if (p) {
    $("#b-pdf").onclick = () => descargar(`/api/planillas/${p.id}/pdf`);
    $("#b-xl").onclick = () => descargar(`/api/planillas/${p.id}/excel`);
  }
  pintarFilas();
}

/* ------------------------------------------------------------------ perfil */
async function vPerfil() {
  S.yo = await api("/api/yo");
  const y = S.yo;
  vista.innerHTML = `
    <div class="card">
      <h2>Mis datos</h2>
      <form id="f-datos" class="grid">
        <label>Apellidos y nombres<input name="nombres" value="${esc(y.nombres)}" required></label>
        <label>D.N.I.<input name="dni" value="${esc(y.dni)}" inputmode="numeric" pattern="[0-9]{8,12}"></label>
        <label>CECO (centro de costo)<input name="ceco" value="${esc(y.ceco)}"></label>
        <label>Empresa<select name="empresa_id">${opcionesEmpresas(y.empresa_id)}</select></label>
        <label>Siguiente correlativo<input name="siguiente_correlativo" type="number" min="1" value="${y.siguiente_correlativo}">
          <span class="muted small" style="font-weight:400">Si ya emitías planillas, pon el número que sigue (ej. 6 si la última fue 0005).</span></label>
        <div style="align-self:end"><button class="btn primary">Guardar datos</button></div>
      </form>
    </div>
    <div class="card">
      <div class="fila entre"><h2 style="margin:0">Mi firma</h2>
        <span class="chip ${y.tiene_firma ? "ok" : "no"}">${y.tiene_firma ? "Registrada" : "Sin firma"}</span></div>
      <p class="muted small" style="margin:6px 0 12px">Sube una foto o escaneo de tu firma (PNG o JPG) sobre fondo blanco. Se insertará en el PDF y en el Excel.</p>
      <div class="grid">
        <div class="firma-box">${y.tiene_firma ? `<img src="/api/yo/firma?t=${Date.now()}" alt="Firma">` : `<span class="muted">Sin firma</span>`}</div>
        <form id="f-firma" style="display:grid;gap:10px;align-content:start">
          <input type="file" name="archivo" accept="image/png,image/jpeg,image/webp" required>
          <label class="check"><input type="checkbox" name="quitar" checked> Quitar fondo blanco y recortar márgenes</label>
          <div class="fila"><button class="btn primary">Subir firma</button>
            ${y.tiene_firma ? `<button type="button" class="btn peligro" id="b-del-firma">Eliminar firma</button>` : ""}</div>
        </form>
      </div>
    </div>
    <div class="card">
      <h2>Cambiar contraseña</h2>
      <form id="f-pw" class="grid">
        <label>Contraseña actual<input name="actual" type="password" autocomplete="current-password" required></label>
        <label>Nueva contraseña<input name="nueva" type="password" minlength="8" autocomplete="new-password" required></label>
        <div style="align-self:end"><button class="btn">Cambiar contraseña</button></div>
      </form>
    </div>`;
  $("#f-datos").onsubmit = async ev => {
    ev.preventDefault();
    const d = Object.fromEntries(new FormData(ev.target));
    d.empresa_id = Number(d.empresa_id); d.siguiente_correlativo = Number(d.siguiente_correlativo);
    try { S.yo = await api("/api/yo", { method: "PATCH", json: d }); toast("Datos guardados."); cargarSesion(); vPerfil(); }
    catch (e) { toast(e.message, true); }
  };
  $("#f-firma").onsubmit = async ev => {
    ev.preventDefault();
    const fd = new FormData(); fd.append("archivo", ev.target.archivo.files[0]);
    try {
      S.yo = await api(`/api/yo/firma?quitar_fondo=${ev.target.quitar.checked}`, { method: "PUT", form: fd });
      toast("Firma guardada."); vPerfil();
    } catch (e) { toast(e.message, true); }
  };
  const bd = $("#b-del-firma");
  if (bd) bd.onclick = async () => {
    if (!confirm("¿Eliminar tu firma?")) return;
    S.yo = await api("/api/yo/firma", { method: "DELETE" }); vPerfil();
  };
  $("#f-pw").onsubmit = async ev => {
    ev.preventDefault();
    try { await api("/api/yo/password", { method: "POST", json: Object.fromEntries(new FormData(ev.target)) }); ev.target.reset(); toast("Contraseña actualizada."); }
    catch (e) { toast(e.message, true); }
  };
}

/* ------------------------------------------------------------------ administración (RRHH) */
async function vAdmin(tab) {
  if (!S.yo.es_admin) { location.hash = "#/planillas"; return; }
  S.empresas = await api("/api/empresas");
  vista.innerHTML = `<div class="tabs">
      ${[["planillas", "Planillas"], ["usuarios", "Usuarios"], ["empresas", "Empresas"], ["ajustes", "Tope diario"]]
        .map(([k, t]) => `<a href="#/admin/${k}" class="${tab === k ? "activo" : ""}">${t}</a>`).join("")}
    </div><div id="adm"></div>`;
  await ({ planillas: aPlanillas, usuarios: aUsuarios, empresas: aEmpresas, ajustes: aAjustes })[tab]($("#adm"));
}

const filtrosAdmin = { q: "", usuario_id: "", empresa_id: "", ceco: "", desde: "", hasta: "" };
async function aPlanillas(el) {
  const usuarios = await api("/api/admin/usuarios");
  el.innerHTML = `<div class="card">
      <form id="f-filtro" class="grid" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr))">
        <label>Buscar<input name="q" placeholder="Nombre, DNI o usuario" value="${esc(filtrosAdmin.q)}"></label>
        <label>Trabajador<select name="usuario_id"><option value="">Todos</option>${usuarios.map(u =>
          `<option value="${u.id}" ${String(u.id) === filtrosAdmin.usuario_id ? "selected" : ""}>${esc(u.nombres || u.usuario)}</option>`).join("")}</select></label>
        <label>Empresa<select name="empresa_id"><option value="">Todas</option>${S.empresas.map(e =>
          `<option value="${e.id}" ${String(e.id) === filtrosAdmin.empresa_id ? "selected" : ""}>${esc(e.razon_social)}</option>`).join("")}</select></label>
        <label>CECO<input name="ceco" value="${esc(filtrosAdmin.ceco)}"></label>
        <label>Emisión desde<input type="date" name="desde" value="${filtrosAdmin.desde}"></label>
        <label>Emisión hasta<input type="date" name="hasta" value="${filtrosAdmin.hasta}"></label>
      </form>
    </div>
    <div class="card" id="res"></div>`;
  const cargar = async () => {
    const qs = new URLSearchParams(Object.entries(filtrosAdmin).filter(([, v]) => v)).toString();
    const r = await api(`/api/admin/planillas?${qs}`);
    $("#res").innerHTML = `
      <div class="fila entre" style="margin-bottom:12px">
        <div class="kpis"><div class="kpi"><div class="l">Planillas</div><div class="v">${r.planillas.length}</div></div>
          <div class="kpi"><div class="l">Total</div><div class="v">S/ ${money(r.total)}</div></div></div>
        <button class="btn primary" id="b-cons">Exportar consolidado Excel</button>
      </div>
      ${r.planillas.length ? `<div class="tabla-wrap"><table><thead><tr><th>Trabajador</th><th>DNI</th><th>Correlativo</th><th>Emisión</th>
        <th>Periodo</th><th>Empresa</th><th>CECO</th><th class="num">Total S/</th><th>Firma</th><th></th></tr></thead><tbody>
        ${r.planillas.map(p => `<tr class="clic" data-id="${p.id}"><td>${esc(p.nombres)}<div class="muted small">${esc(p.usuario)}</div></td>
          <td>${esc(p.dni)}</td><td class="mono">${p.correlativo_txt}</td><td>${fechaTxt(p.fecha_emision)}</td>
          <td>${fechaTxt(p.desde)}${p.hasta !== p.desde ? " al " + fechaTxt(p.hasta) : ""}</td><td>${esc(p.empresa)}</td><td>${esc(p.ceco)}</td>
          <td class="num mono">${money(p.total)}</td><td><span class="chip ${p.tiene_firma ? "ok" : "no"}">${p.tiene_firma ? "Sí" : "No"}</span></td>
          <td class="num"><button class="btn chico" data-pdf="${p.id}">PDF</button> <button class="btn chico" data-xl="${p.id}">Excel</button></td></tr>`).join("")}
        </tbody></table></div>` : `<div class="vacio">No hay planillas con estos filtros.</div>`}`;
    $("#b-cons").onclick = () => descargar(`/api/admin/consolidado.xlsx?${qs}`);
    $$("#res tr.clic").forEach(tr => tr.onclick = ev => {
      if (ev.target.dataset.pdf) return descargar(`/api/planillas/${ev.target.dataset.pdf}/pdf`);
      if (ev.target.dataset.xl) return descargar(`/api/planillas/${ev.target.dataset.xl}/excel`);
      location.hash = `#/planilla/${tr.dataset.id}`;
    });
  };
  let t;
  $("#f-filtro").oninput = ev => {
    filtrosAdmin[ev.target.name] = ev.target.value;
    clearTimeout(t); t = setTimeout(cargar, 300);
  };
  $("#f-filtro").onsubmit = ev => ev.preventDefault();
  await cargar();
}

async function aUsuarios(el) {
  const usuarios = await api("/api/admin/usuarios");
  el.innerHTML = `<div class="card">
      <div class="fila entre" style="margin-bottom:12px"><h2 style="margin:0">Usuarios</h2>
        <button class="btn primary" id="b-nuevo">+ Nuevo usuario</button></div>
      <div id="form-u"></div>
      <div class="tabla-wrap"><table><thead><tr><th>Usuario</th><th>Apellidos y nombres</th><th>DNI</th><th>CECO</th>
        <th>Sig. correlativo</th><th class="num">Planillas</th><th>Firma</th><th>Rol</th><th>Estado</th></tr></thead><tbody>
        ${usuarios.map(u => `<tr class="clic" data-id="${u.id}"><td>${esc(u.usuario)}</td><td>${esc(u.nombres)}</td><td>${esc(u.dni)}</td>
          <td>${esc(u.ceco)}</td><td class="mono">${corr(u.siguiente_correlativo)}</td><td class="num">${u.planillas}</td>
          <td><span class="chip ${u.tiene_firma ? "ok" : "no"}">${u.tiene_firma ? "Sí" : "No"}</span></td>
          <td>${u.es_admin ? "RRHH" : "Trabajador"}</td><td><span class="chip ${u.activo ? "ok" : "no"}">${u.activo ? "Activo" : "Inactivo"}</span></td></tr>`).join("")}
      </tbody></table></div></div>`;
  const form = u => {
    const nuevo = !u; u = u || { usuario: "", nombres: "", dni: "", ceco: "", empresa_id: S.empresas[0]?.id, siguiente_correlativo: 1, es_admin: false, activo: true };
    $("#form-u").innerHTML = `<form id="f-u" class="card" style="margin-bottom:14px;display:grid;gap:12px">
      <h3 style="margin:0">${nuevo ? "Nuevo usuario" : "Editar " + esc(u.usuario)}</h3>
      <div class="grid">
        <label>Usuario<input name="usuario" value="${esc(u.usuario)}" ${nuevo ? "required" : "readonly"}></label>
        <label>Apellidos y nombres<input name="nombres" value="${esc(u.nombres)}" required></label>
        <label>DNI<input name="dni" value="${esc(u.dni)}" inputmode="numeric"></label>
        <label>CECO<input name="ceco" value="${esc(u.ceco)}"></label>
        <label>Empresa<select name="empresa_id">${opcionesEmpresas(u.empresa_id, false)}</select></label>
        <label>Siguiente correlativo<input name="siguiente_correlativo" type="number" min="1" value="${u.siguiente_correlativo}"></label>
        <label>${nuevo ? "Contraseña inicial" : "Nueva contraseña (opcional)"}<input name="password" type="text" minlength="8" ${nuevo ? "required" : ""} autocomplete="off"></label>
      </div>
      <div class="fila">
        <label class="check"><input type="checkbox" name="es_admin" ${u.es_admin ? "checked" : ""}> Administrador (RRHH)</label>
        <label class="check"><input type="checkbox" name="activo" ${u.activo ? "checked" : ""}> Activo</label>
      </div>
      <div class="fila"><button class="btn primary">${nuevo ? "Crear usuario" : "Guardar"}</button><button type="button" class="btn" id="b-cancel">Cancelar</button></div>
    </form>`;
    $("#b-cancel").onclick = () => { $("#form-u").innerHTML = ""; };
    $("#f-u").onsubmit = async ev => {
      ev.preventDefault();
      const f = ev.target, d = Object.fromEntries(new FormData(f));
      d.empresa_id = Number(d.empresa_id); d.siguiente_correlativo = Number(d.siguiente_correlativo);
      d.es_admin = f.es_admin.checked; d.activo = f.activo.checked;
      if (!d.password) delete d.password;
      if (!nuevo) delete d.usuario;
      try {
        await api(nuevo ? "/api/admin/usuarios" : `/api/admin/usuarios/${u.id}`, { method: nuevo ? "POST" : "PATCH", json: d });
        toast(nuevo ? "Usuario creado." : "Usuario actualizado."); aUsuarios(el);
      } catch (e) { toast(e.message, true); }
    };
    $("#form-u").scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  $("#b-nuevo").onclick = () => form(null);
  $$("tr.clic", el).forEach(tr => tr.onclick = () => form(usuarios.find(u => u.id === Number(tr.dataset.id))));
}

async function aEmpresas(el) {
  S.empresas = await api("/api/empresas");
  el.innerHTML = `<div class="card">
    <h2>Empresas</h2>
    <p class="muted small" style="margin-bottom:12px">El logo aparece en la esquina superior izquierda de la planilla (PDF y Excel).</p>
    <div class="tabla-wrap"><table><thead><tr><th>Logo</th><th>Razón social</th><th>RUC</th><th>Activa</th><th></th></tr></thead><tbody>
      ${S.empresas.map(e => `<tr data-id="${e.id}">
        <td>${e.tiene_logo ? `<img class="logo-mini" src="/api/empresas/${e.id}/logo?t=${Date.now()}" alt="">` : `<span class="muted small">—</span>`}</td>
        <td><input data-k="razon_social" value="${esc(e.razon_social)}"></td>
        <td><input data-k="ruc" value="${esc(e.ruc)}" maxlength="11" style="width:130px"></td>
        <td><input type="checkbox" data-k="activa" ${e.activa ? "checked" : ""}></td>
        <td class="num" style="white-space:nowrap">
          <button class="btn chico" data-guardar>Guardar</button>
          <label class="btn chico" style="display:inline-flex;color:inherit;font-weight:400">Logo<input type="file" accept="image/*" data-logo hidden></label>
          ${e.tiene_logo ? `<button class="btn chico peligro" data-sinlogo>Quitar logo</button>` : ""}
        </td></tr>`).join("")}
    </tbody></table></div>
    <h3 style="margin-top:18px">Agregar empresa</h3>
    <form id="f-emp" class="fila">
      <input name="razon_social" placeholder="Razón social" required style="max-width:340px">
      <input name="ruc" placeholder="RUC" maxlength="11" required style="max-width:150px">
      <button class="btn primary">Agregar</button>
    </form></div>`;
  $$("tr[data-id]", el).forEach(tr => {
    const id = tr.dataset.id;
    $("[data-guardar]", tr).onclick = async () => {
      try {
        await api(`/api/admin/empresas/${id}`, { method: "PATCH", json: {
          razon_social: $("[data-k=razon_social]", tr).value, ruc: $("[data-k=ruc]", tr).value, activa: $("[data-k=activa]", tr).checked } });
        toast("Empresa guardada."); aEmpresas(el);
      } catch (e) { toast(e.message, true); }
    };
    $("[data-logo]", tr).onchange = async ev => {
      const fd = new FormData(); fd.append("archivo", ev.target.files[0]);
      try { await api(`/api/admin/empresas/${id}/logo`, { method: "PUT", form: fd }); toast("Logo actualizado."); aEmpresas(el); }
      catch (e) { toast(e.message, true); }
    };
    const sl = $("[data-sinlogo]", tr);
    if (sl) sl.onclick = async () => { await api(`/api/admin/empresas/${id}/logo`, { method: "DELETE" }); aEmpresas(el); };
  });
  $("#f-emp").onsubmit = async ev => {
    ev.preventDefault();
    try { await api("/api/admin/empresas", { method: "POST", json: Object.fromEntries(new FormData(ev.target)) }); toast("Empresa agregada."); aEmpresas(el); }
    catch (e) { toast(e.message, true); }
  };
}

async function aAjustes(el) {
  const aj = await api("/api/ajustes");
  el.innerHTML = `<div class="card" style="max-width:560px">
    <h2>Tope diario de movilidad</h2>
    <p class="muted small" style="margin-bottom:12px">4% de la Remuneración Mínima Vital (RMV). Se guarda en cada planilla al crearla
      y se muestra en la observación. Actualízalo cuando cambie la RMV. Las planillas ya creadas conservan el tope con que se emitieron.</p>
    <form id="f-aj" class="fila">
      <label style="max-width:200px">Tope diario S/<input name="tope_diario" type="number" step="0.01" min="0.01" value="${aj.tope_diario.toFixed(2)}" required></label>
      <button class="btn primary" style="align-self:end">Guardar</button>
    </form></div>`;
  $("#f-aj").onsubmit = async ev => {
    ev.preventDefault();
    try {
      const r = await api("/api/admin/ajustes", { method: "PUT", json: { tope_diario: Number(ev.target.tope_diario.value) } });
      S.tope = r.tope_diario; toast("Tope actualizado.");
    } catch (e) { toast(e.message, true); }
  };
}

router();
