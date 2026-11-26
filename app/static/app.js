"use strict";
const $ = (s) => document.querySelector(s);
const state = { facturas: [], actual: null };

const fmtMoney = (v, m = "PEN") =>
  v == null ? "—" : (m === "USD" ? "US$ " : m === "EUR" ? "€ " : "S/ ") +
    Number(v).toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtDate = (d) => (d ? d.split("-").reverse().join("/") : "—");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function toast(msg, error = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (error ? " error" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), 4500);
}

async function api(url, opts = {}) {
  const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.status === 204 ? null : r.json();
}

function filtros() {
  const p = new URLSearchParams();
  for (const [k, id] of [["q", "#f-q"], ["estado", "#f-estado"], ["moneda", "#f-moneda"], ["desde", "#f-desde"], ["hasta", "#f-hasta"]]) {
    const v = $(id).value.trim();
    if (v) p.set(k, v);
  }
  return p;
}

// ------------------------------------------------------------ carga
async function cargar() {
  const p = filtros();
  $("#btn-export").href = "/api/exportar.csv?" + p;
  const rango = new URLSearchParams();
  if (p.get("desde")) rango.set("desde", p.get("desde"));
  if (p.get("hasta")) rango.set("hasta", p.get("hasta"));
  const [facturas, resumen] = await Promise.all([api("/api/facturas?" + p), api("/api/resumen?" + rango)]);
  state.facturas = facturas;
  pintarTabla();
  pintarResumen(resumen);
}

function pintarTabla() {
  const tb = $("#tabla");
  $("#vacio").classList.toggle("hidden", state.facturas.length > 0);
  tb.innerHTML = state.facturas.map((f) => `
    <tr data-id="${f.id}">
      <td><b>${esc(f.numero_completo || "(sin número)")}</b><br><small class="muted">${esc(f.tipo)}</small></td>
      <td>${fmtDate(f.fecha_emision)}</td>
      <td>${fmtDate(f.fecha_vencimiento)}</td>
      <td class="cliente">${esc(f.cliente_nombre || "—")}<small>${esc(f.cliente_ruc || "")}${f.orden_compra ? " · OC " + esc(f.orden_compra) : ""}</small></td>
      <td class="num">${f.tipo === "nota de crédito" ? "−" : ""}${fmtMoney(f.total, f.moneda)}</td>
      <td class="num">${fmtMoney(f.a_cobrar, f.moneda)}${f.detraccion ? `<br><small class="muted">detr. ${fmtMoney(f.detraccion, f.moneda)}</small>` : ""}</td>
      <td><span class="chip ${f.estado_efectivo}">${f.estado_efectivo}</span>${f.estado_lectura === "revisar" ? '<span class="chip revisar" title="Faltan datos: revisa y completa">revisar</span>' : ""}</td>
      <td>${f.archivos.filter((a) => a.tipo === "pdf").slice(0, 1).map((a) => `<a href="/api/archivos/${a.id}" target="_blank" onclick="event.stopPropagation()">PDF</a>`).join("")}</td>
    </tr>`).join("");
}

function sumaMonedas(totales, campo) {
  const partes = Object.entries(totales).filter(([, v]) => v[campo]).map(([m, v]) => fmtMoney(v[campo], m));
  return partes.length ? partes : [fmtMoney(0)];
}

function pintarResumen(r) {
  const c = r.conteo || {};
  const kpi = (label, campo, sub, cls, filtro) => {
    const [main, ...resto] = sumaMonedas(r.totales, campo);
    return `<div class="kpi ${cls}" data-filtro="${filtro}"><div class="label">${label}</div><div class="value">${main}</div>
      <div class="sub">${[...resto, sub].filter(Boolean).join(" · ")}</div></div>`;
  };
  $("#kpis").innerHTML =
    kpi("Facturado", "facturado", `${r.cantidad} comprobantes` + (r.totales.PEN?.detraccion ? ` · detracciones ${fmtMoney(r.totales.PEN.detraccion)}` : ""), "", "") +
    kpi("Cobrado", "cobrado", `${c.pagada || 0} pagadas`, "ok", "pagada") +
    kpi("Por cobrar", "por_cobrar", `${(c.pendiente || 0) + (c.vencida || 0)} pendientes`, "", "pendiente") +
    kpi("Vencido", "vencido", `${c.vencida || 0} vencidas`, c.vencida ? "danger" : "", "vencida") +
    `<div class="kpi" data-filtro="revisar"><div class="label">Por revisar</div><div class="value">${c.revisar || 0}</div><div class="sub">datos incompletos</div></div>`;

  const meses = r.por_mes;
  const max = Math.max(1, ...meses.map((m) => m.PEN || 0));
  const nombres = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"];
  $("#chart").innerHTML = meses.length
    ? meses.map((m) => {
        const [y, mm] = m.mes.split("-");
        const pen = m.PEN || 0;
        return `<div class="bar" title="${nombres[+mm - 1]} ${y}: ${fmtMoney(pen)}${m.USD ? " · " + fmtMoney(m.USD, "USD") : ""}">
          <div class="fill" style="height:${Math.max(0, (pen / max) * 100)}%"></div><span class="m">${nombres[+mm - 1]}</span></div>`;
      }).join("")
    : '<p class="muted">Sin datos todavía.</p>';

  $("#top-clientes").innerHTML = r.top_clientes.length
    ? "<tr><th>Cliente</th><th class='num'>Facturado</th><th class='num'>Pendiente</th></tr>" +
      r.top_clientes.map((t) => `<tr><td class="cliente">${esc(t.nombre || t.clave)}</td><td class="num">${fmtMoney(t.total)}</td><td class="num">${fmtMoney(t.pendiente)}</td></tr>`).join("")
    : "<tr><td class='muted'>Sin datos todavía.</td></tr>";
}

// ------------------------------------------------------------ panel
const CAMPOS = ["tipo", "estado", "serie", "numero", "fecha_emision", "fecha_vencimiento", "fecha_pago", "moneda",
  "cliente_nombre", "cliente_ruc", "emisor_ruc", "emisor_nombre", "subtotal", "igv", "total", "detraccion", "monto_neto",
  "orden_compra", "notas"];

function abrirPanel(f) {
  state.actual = f;
  const form = $("#form");
  for (const c of CAMPOS) form.elements[c].value = f?.[c] ?? (c === "estado" ? "pendiente" : c === "tipo" ? "factura" : c === "moneda" ? "PEN" : "");
  $("#panel-titulo").textContent = f ? (f.numero_completo || "Factura sin número") : "Nueva factura";
  $("#panel-archivos").innerHTML = (f?.archivos || []).map((a) =>
    `<a class="btn ghost" href="/api/archivos/${a.id}" target="_blank">📄 ${esc(a.nombre)}</a>${a.error ? `<span class="err">${esc(a.error)}</span>` : ""}`).join("");
  $("#panel-editados").textContent = f?.campos_editados?.length
    ? "Editado a mano (la sincronización no lo sobrescribe): " + f.campos_editados.join(", ") : "";
  $("#btn-eliminar").classList.toggle("hidden", !f);
  $(".quick").classList.toggle("hidden", !f);
  $("#panel").classList.remove("hidden");
  $("#overlay").classList.remove("hidden");
}
function cerrarPanel() {
  $("#panel").classList.add("hidden");
  $("#overlay").classList.add("hidden");
  state.actual = null;
}

function datosForm() {
  const form = $("#form");
  const out = {};
  for (const c of CAMPOS) {
    let v = form.elements[c].value.trim();
    if (["subtotal", "igv", "total", "detraccion", "monto_neto"].includes(c)) v = v === "" ? null : Number(v);
    else if (v === "") v = null;
    const prev = state.actual ? state.actual[c] ?? null : undefined;
    if (!state.actual || v !== prev) out[c] = v;
  }
  return out;
}

async function guardar(extra = {}) {
  const body = { ...datosForm(), ...extra };
  try {
    if (state.actual) await api(`/api/facturas/${state.actual.id}`, { method: "PATCH", body: JSON.stringify(body) });
    else await api("/api/facturas", { method: "POST", body: JSON.stringify(body) });
    toast("Guardado");
    cerrarPanel();
    await cargar();
  } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------ sincronización
async function estadoSync() {
  try {
    const s = await api("/api/sync/estado");
    const u = s.ultima;
    const cuando = u?.fin ? new Date(u.fin).toLocaleString("es-PE") : "nunca";
    const origen = s.origen === "onedrive" ? "OneDrive" : "Carpeta";
    let txt = `${origen}: ${s.carpeta} · Última sincronización: ${cuando}`;
    if (u && u.mensaje && u.mensaje !== "OK") txt += ` · ⚠ ${u.mensaje}`;
    if (s.intervalo_minutos > 0) txt += ` · automática cada ${s.intervalo_minutos} min`;
    $("#sync-info").textContent = txt;
    if (s.origen === "onedrive") await estadoOneDrive();
  } catch (e) { $("#sync-info").textContent = e.message; }
}

async function estadoOneDrive() {
  const b = $("#btn-onedrive");
  try {
    const o = await api("/api/onedrive/estado");
    if (!o.habilitado) return;
    b.classList.remove("hidden");
    b.textContent = o.conectado ? `OneDrive: ${o.cuenta}` : o.login_en_curso ? `Código: ${o.codigo}` : "Conectar OneDrive";
    b.dataset.conectado = o.conectado ? "1" : "";
    if (o.error) toast("OneDrive: " + o.error, true);
  } catch (e) { b.classList.remove("hidden"); b.textContent = "OneDrive: configurar"; b.title = e.message; }
}

async function sincronizar() {
  const b = $("#btn-sync");
  b.disabled = true; b.textContent = "Sincronizando…";
  try {
    const r = await api("/api/sync", { method: "POST" });
    toast(`Revisados ${r.revisados} · nuevas ${r.nuevos} · actualizadas ${r.actualizados}` + (r.errores ? ` · errores ${r.errores}` : "") + (r.mensaje !== "OK" ? ` — ${r.mensaje}` : ""), r.errores > 0);
    await Promise.all([cargar(), estadoSync()]);
  } catch (e) { toast(e.message, true); }
  finally { b.disabled = false; b.textContent = "⟳ Sincronizar"; }
}

// ------------------------------------------------------------ eventos
$("#tabla").addEventListener("click", async (e) => {
  const tr = e.target.closest("tr[data-id]");
  if (tr) abrirPanel(await api(`/api/facturas/${tr.dataset.id}`));
});
$("#kpis").addEventListener("click", (e) => {
  const k = e.target.closest(".kpi");
  if (!k) return;
  $("#f-estado").value = k.dataset.filtro;
  cargar();
});
$("#panel-cerrar").onclick = cerrarPanel;
$("#overlay").onclick = cerrarPanel;
document.addEventListener("keydown", (e) => e.key === "Escape" && cerrarPanel());
$("#form").addEventListener("submit", (e) => { e.preventDefault(); guardar(); });
document.querySelectorAll(".quick [data-estado]").forEach((b) => (b.onclick = () => {
  const extra = { estado: b.dataset.estado };
  if (b.dataset.estado === "pagada" && !$("#form").elements.fecha_pago.value) extra.fecha_pago = new Date().toISOString().slice(0, 10);
  guardar(extra);
}));
$("#btn-eliminar").onclick = async () => {
  if (!state.actual || !confirm("¿Eliminar esta factura de la plataforma? (El archivo en OneDrive no se borra)")) return;
  try { await api(`/api/facturas/${state.actual.id}`, { method: "DELETE" }); cerrarPanel(); cargar(); toast("Eliminada"); }
  catch (e) { toast(e.message, true); }
};
$("#btn-nueva").onclick = () => abrirPanel(null);
$("#btn-sync").onclick = sincronizar;
$("#btn-onedrive").onclick = async () => {
  const b = $("#btn-onedrive");
  try {
    if (b.dataset.conectado) {
      if (confirm("¿Desconectar la cuenta de OneDrive?")) await api("/api/onedrive/desconectar", { method: "POST" });
    } else {
      const r = await api("/api/onedrive/conectar", { method: "POST" });
      window.open(r.verification_uri, "_blank");
      alert(`Ingresa este código en la página de Microsoft que se abrió:\n\n${r.user_code}\n\nLuego vuelve aquí y pulsa Sincronizar.`);
      const poll = setInterval(async () => { await estadoOneDrive(); if ($("#btn-onedrive").dataset.conectado) clearInterval(poll); }, 4000);
    }
  } catch (e) { toast(e.message, true); }
  estadoOneDrive();
};
$("#input-subir").addEventListener("change", async (e) => {
  const fd = new FormData();
  for (const f of e.target.files) fd.append("archivos", f);
  e.target.value = "";
  try {
    const r = await fetch("/api/subir", { method: "POST", body: fd }).then((x) => x.json());
    const errores = r.filter((x) => x.error);
    toast(errores.length ? errores.map((x) => `${x.nombre}: ${x.error}`).join(" · ") : `${r.length} archivo(s) cargados`, errores.length > 0);
    cargar();
  } catch (err) { toast(err.message, true); }
});
let debounce;
for (const id of ["#f-q", "#f-estado", "#f-moneda", "#f-desde", "#f-hasta"]) {
  $(id).addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(cargar, 250); });
}

cargar().catch((e) => toast(e.message, true));
estadoSync();
setInterval(() => { estadoSync(); if (!state.actual) cargar(); }, 60000);
