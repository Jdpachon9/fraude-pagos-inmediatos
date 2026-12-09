/* Mini librería de gráficos en SVG, sin dependencias (funciona sin internet).
   Reglas de diseño: marcas delgadas, rejilla tenue, leyenda con 2+ series, etiquetas directas selectivas,
   tooltip en cada marca, colores en orden fijo y una tabla con los datos detrás de cada gráfico. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const color = (i) => css(`--serie-${(i % 8) + 1}`);

  function el(tag, attrs = {}, padre) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) e.setAttribute(k, v);
    if (padre) padre.appendChild(e);
    return e;
  }
  function texto(padre, x, y, t, attrs = {}) {
    const e = el("text", { x, y, ...attrs }, padre);
    e.textContent = t;
    return e;
  }

  // ---------- formato ----------
  const nf = (d) => new Intl.NumberFormat("es-CO", { minimumFractionDigits: d, maximumFractionDigits: d });
  const formatos = {
    pct: (v, d = 1) => (v == null || isNaN(v) ? "—" : nf(d).format(v * 100) + " %"),
    num: (v, d = 0) => (v == null || isNaN(v) ? "—" : nf(d).format(v)),
    millones: (v) => (v == null ? "—" : "$" + nf(0).format(v) + " M"),
    milesMillones: (v) => (v == null ? "—" : "$" + nf(1).format(v / 1e9) + " mil M"),
    veces: (v) => (v == null ? "—" : nf(2).format(v) + "×"),
  };
  function fmt(f, v) {
    if (typeof f === "function") return f(v);
    const [tipo, dec] = (f || "num").split(":");
    return formatos[tipo](v, dec !== undefined ? +dec : undefined);
  }

  function ticks(min, max, n = 5) {
    if (max === min) max = min + 1;
    const paso0 = (max - min) / n;
    const mag = Math.pow(10, Math.floor(Math.log10(paso0)));
    const paso = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((p) => p >= paso0) || paso0;
    const ini = Math.floor(min / paso) * paso, fin = Math.ceil(max / paso) * paso;
    const out = [];
    for (let v = ini; v <= fin + paso / 2; v += paso) out.push(+v.toFixed(10));
    return out;
  }

  // ---------- tooltip único ----------
  let tip;
  function tooltip() {
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "tooltip";
      tip.setAttribute("role", "status");
      document.body.appendChild(tip);
    }
    return tip;
  }
  function mostrarTip(evento, titulo, filas) {
    const t = tooltip();
    t.replaceChildren();
    const h = document.createElement("div");
    h.className = "tooltip-titulo";
    h.textContent = titulo;
    t.appendChild(h);
    for (const f of filas) {
      const r = document.createElement("div");
      r.className = "tooltip-fila";
      if (f.color) {
        const k = document.createElement("span");
        k.className = "tooltip-clave";
        k.style.background = f.color;
        r.appendChild(k);
      }
      const v = document.createElement("strong");
      v.textContent = f.valor;
      r.appendChild(v);
      const n = document.createElement("span");
      n.className = "tooltip-nombre";
      n.textContent = f.nombre || "";
      r.appendChild(n);
      t.appendChild(r);
    }
    t.style.opacity = "1";
    const x = evento.clientX, y = evento.clientY, w = t.offsetWidth, hh = t.offsetHeight;
    t.style.left = Math.min(window.innerWidth - w - 8, x + 14) + "px";
    t.style.top = Math.max(8, y - hh - 12) + "px";
  }
  function ocultarTip() { if (tip) tip.style.opacity = "0"; }

  // ---------- leyenda ----------
  function leyenda(cont, series, tipo = "linea") {
    if (series.length < 2) return;
    const l = document.createElement("div");
    l.className = "leyenda";
    series.forEach((s, i) => {
      const it = document.createElement("span");
      it.className = "leyenda-item";
      const k = document.createElement("span");
      k.className = tipo === "linea" ? "clave-linea" : "clave-caja";
      k.style.background = s.color || color(s.indice ?? i);
      it.appendChild(k);
      it.appendChild(document.createTextNode(s.nombre));
      l.appendChild(it);
    });
    cont.appendChild(l);
  }

  function lienzo(cont, alto) {
    cont.replaceChildren();
    const ancho = Math.max(280, cont.clientWidth || 600);
    const svg = el("svg", { width: ancho, height: alto, viewBox: `0 0 ${ancho} ${alto}`, role: "img" });
    cont.appendChild(svg);
    return { svg, ancho };
  }

  // ---------- líneas ----------
  function lineas(cont, op) {
    const alto = op.alto || 260;
    const series = op.series.map((s, i) => ({ ...s, color: s.color || color(s.indice ?? i) }));
    const { svg, ancho } = lienzo(cont, alto);
    if (op.descripcion) svg.setAttribute("aria-label", op.descripcion);
    const xs = op.x;
    const valores = series.flatMap((s) => s.valores.filter((v) => v != null));
    const yMin = op.yMin ?? Math.min(0, ...valores), yMax = op.yMax ?? Math.max(...valores);
    const ty = ticks(yMin, yMax, 4);
    const y0 = ty[0], y1 = ty[ty.length - 1];
    let etiquetaFinal = series.length <= 4 && op.etiquetasFinales !== false;
    if (etiquetaFinal) {   // si dos etiquetas finales quedarían encimadas, se deja solo la leyenda
      const finales = series.map((s) => s.valores.filter((v) => v != null).pop()).map((v) => (v - y0) / (y1 - y0) * (alto - 44));
      for (let i = 0; i < finales.length; i++) for (let j = i + 1; j < finales.length; j++)
        if (Math.abs(finales[i] - finales[j]) < 14) etiquetaFinal = false;
    }
    const anchoTick = Math.max(...ty.map((t) => String(fmt(op.formatoEje || op.formato, t)).length)) * 6.6 + 14;
    const m = { t: 14, r: etiquetaFinal ? 92 : 24, b: 30, l: Math.max(44, anchoTick) };
    const w = ancho - m.l - m.r, h = alto - m.t - m.b;
    const X = (i) => m.l + (xs.length === 1 ? w / 2 : (i * w) / (xs.length - 1));
    const Y = (v) => m.t + h - ((v - y0) / (y1 - y0)) * h;
    const g = el("g", {}, svg);
    ty.forEach((t) => {
      el("line", { x1: m.l, x2: m.l + w, y1: Y(t), y2: Y(t), class: t === 0 ? "eje" : "rejilla" }, g);
      texto(g, m.l - 8, Y(t) + 4, fmt(op.formatoEje || op.formato, t), { class: "tick", "text-anchor": "end" });
    });
    const cada = Math.max(1, Math.ceil(xs.length / Math.floor(w / 64)));
    xs.forEach((x, i) => {
      if (i % cada === 0 || i === xs.length - 1) {
        if (i !== xs.length - 1 && xs.length - 1 - i < cada) return;
        const ancla = i === xs.length - 1 && xs.length > 2 ? "end" : (i === 0 && xs.length > 2 ? "start" : "middle");
        texto(g, X(i), alto - 8, op.etiquetaX ? op.etiquetaX(x) : x, { class: "tick", "text-anchor": ancla });
      }
    });
    (op.marcas || []).forEach((mk) => {
      const i = xs.indexOf(mk.x);
      if (i < 0) return;
      el("line", { x1: X(i), x2: X(i), y1: m.t, y2: m.t + h, class: "marca-vertical" }, g);
      const alFinal = i > xs.length * 0.8;
      texto(g, X(i) + (alFinal ? -4 : 4), m.t + 10, mk.texto, { class: "tick tick-marca", "text-anchor": alFinal ? "end" : "start" });
    });
    series.forEach((s) => {
      let d = "", abierto = false;
      s.valores.forEach((v, i) => {
        if (v == null) { abierto = false; return; }
        d += (abierto ? "L" : "M") + X(i).toFixed(1) + "," + Y(v).toFixed(1);
        abierto = true;
      });
      if (s.area) el("path", { d: d + `L${X(s.valores.length - 1)},${Y(y0)}L${X(0)},${Y(y0)}Z`, fill: s.color, opacity: 0.1 }, g);
      el("path", { d, fill: "none", stroke: s.color, "stroke-width": s.grueso || 2, "stroke-linejoin": "round",
                   "stroke-linecap": "round", opacity: s.tenue ? 0.45 : 1, "stroke-dasharray": s.discontinua ? "5 5" : null }, g);
      if (op.puntos) s.valores.forEach((v, i) => v != null && el("circle", { cx: X(i), cy: Y(v), r: 4, fill: s.color, class: "punto" }, g));
      const ult = s.valores.map((v, i) => [v, i]).filter(([v]) => v != null).pop();
      if (ult && !s.sinPuntoFinal) {
        el("circle", { cx: X(ult[1]), cy: Y(ult[0]), r: 4, fill: s.color, class: "punto" }, g);
        if (etiquetaFinal) texto(g, X(ult[1]) + 8, Y(ult[0]) + 4, `${fmt(op.formato, ult[0])} ${s.corto || ""}`.trim(), { class: "etiqueta" });
      }
    });
    // Mira vertical que busca la X más cercana y lista todas las series
    const guia = el("line", { y1: m.t, y2: m.t + h, class: "guia", opacity: 0 }, g);
    const zona = el("rect", { x: m.l, y: m.t, width: w, height: h, fill: "transparent", tabindex: 0 }, svg);
    const mover = (ev) => {
      const r = svg.getBoundingClientRect();
      const px = (ev.clientX ?? r.left + m.l + w) - r.left;
      const i = Math.max(0, Math.min(xs.length - 1, Math.round(((px - m.l) / w) * (xs.length - 1))));
      guia.setAttribute("x1", X(i)); guia.setAttribute("x2", X(i)); guia.setAttribute("opacity", 1);
      mostrarTip(ev, op.etiquetaX ? op.etiquetaX(xs[i]) : xs[i],
        series.filter((s) => s.valores[i] != null).map((s) => ({ color: s.color, valor: fmt(op.formato, s.valores[i]), nombre: s.nombre })));
    };
    zona.addEventListener("pointermove", mover);
    zona.addEventListener("focus", (ev) => mover({ clientX: undefined, clientY: svg.getBoundingClientRect().top + 20 }));
    zona.addEventListener("pointerleave", () => { guia.setAttribute("opacity", 0); ocultarTip(); });
    zona.addEventListener("blur", () => { guia.setAttribute("opacity", 0); ocultarTip(); });
    leyenda(cont, series.filter((s) => s.leyenda !== false), "linea");
  }

  // ---------- barras agrupadas (verticales u horizontales) ----------
  function barras(cont, op) {
    const series = op.series.map((s, i) => ({ ...s, color: s.color || color(s.indice ?? i) }));
    const cats = op.categorias;
    const horizontal = !!op.horizontal;
    const alto = op.alto || (horizontal ? Math.max(160, cats.length * (series.length * 18 + 18) + 40) : 260);
    const { svg, ancho } = lienzo(cont, alto);
    if (op.descripcion) svg.setAttribute("aria-label", op.descripcion);
    const valores = series.flatMap((s) => s.valores.filter((v) => v != null));
    const anchoTick = Math.max(...valores.map((v) => String(fmt(op.formatoEje || op.formato, v)).length)) * 6.6 + 14;
    const m = horizontal ? { t: 8, r: 64, b: 24, l: op.margenIzq || 150 } : { t: 22, r: 12, b: 34, l: Math.max(44, anchoTick) };
    const w = ancho - m.l - m.r, h = alto - m.t - m.b;
    const ty = ticks(Math.min(0, ...valores), Math.max(...valores), 4);
    const v0 = ty[0], v1 = ty[ty.length - 1];
    const banda = (horizontal ? h : w) / cats.length;
    const grosor = Math.min(24, (banda * 0.7) / series.length);
    const g = el("g", {}, svg);
    const escala = (v) => ((v - v0) / (v1 - v0)) * (horizontal ? w : h);
    ty.forEach((t) => {
      if (horizontal) {
        const x = m.l + escala(t);
        el("line", { x1: x, x2: x, y1: m.t, y2: m.t + h, class: t === 0 ? "eje" : "rejilla" }, g);
        texto(g, x, alto - 6, fmt(op.formatoEje || op.formato, t), { class: "tick", "text-anchor": "middle" });
      } else {
        const y = m.t + h - escala(t);
        el("line", { x1: m.l, x2: m.l + w, y1: y, y2: y, class: t === 0 ? "eje" : "rejilla" }, g);
        texto(g, m.l - 8, y + 4, fmt(op.formatoEje || op.formato, t), { class: "tick", "text-anchor": "end" });
      }
    });
    const cero = escala(0);
    cats.forEach((c, ci) => {
      const centro = (horizontal ? m.t : m.l) + banda * ci + banda / 2;
      const inicio = centro - (grosor * series.length + 2 * (series.length - 1)) / 2;
      if (horizontal) texto(g, m.l - 8, centro + 4, c, { class: "tick", "text-anchor": "end" });
      else texto(g, centro, alto - 12, c, { class: "tick", "text-anchor": "middle" });
      series.forEach((s, si) => {
        const v = s.valores[ci];
        if (v == null) return;
        const pos = inicio + si * (grosor + 2);
        const largo = Math.abs(escala(v) - cero);
        const desde = Math.min(escala(v), cero);
        const r = Math.min(4, largo / 2);
        let d;
        if (horizontal) {
          const x0 = m.l + desde, y = pos, L = largo, H = grosor;
          d = v >= 0 ? `M${x0},${y}h${L - r}q${r},0 ${r},${r}v${H - 2 * r}q0,${r} ${-r},${r}h${-(L - r)}Z`
                     : `M${x0 + L},${y}h${-(L - r)}q${-r},0 ${-r},${r}v${H - 2 * r}q0,${r} ${r},${r}h${L - r}Z`;
        } else {
          const x = pos, yb = m.t + h - desde, L = largo, W = grosor;
          d = v >= 0 ? `M${x},${yb}v${-(L - r)}q0,${-r} ${r},${-r}h${W - 2 * r}q${r},0 ${r},${r}v${L - r}Z`
                     : `M${x},${yb - L}v${L - r}q0,${r} ${r},${r}h${W - 2 * r}q${r},0 ${r},${-r}v${-(L - r)}Z`;
        }
        const barra = el("path", { d, fill: s.color, class: "barra", tabindex: 0,
                                   opacity: s.resaltar && !s.resaltar.includes(ci) ? 0.35 : 1 }, g);
        const info = (ev) => mostrarTip(ev, c, series.map((ss) => ({ color: ss.color, valor: fmt(op.formato, ss.valores[ci]), nombre: ss.nombre })));
        barra.addEventListener("pointermove", info);
        barra.addEventListener("focus", (ev) => { const b = barra.getBoundingClientRect(); info({ clientX: b.right, clientY: b.top }); });
        barra.addEventListener("pointerleave", ocultarTip);
        barra.addEventListener("blur", ocultarTip);
        if (op.valores !== false && (cats.length * series.length <= 14)) {
          if (horizontal) texto(g, m.l + Math.max(escala(v), cero) + 6, pos + grosor / 2 + 4, fmt(op.formato, v), { class: "etiqueta" });
          else texto(g, pos + grosor / 2, m.t + h - Math.max(escala(v), cero) - 6, fmt(op.formato, v), { class: "etiqueta", "text-anchor": "middle" });
        }
      });
    });
    leyenda(cont, series, "caja");
  }

  // ---------- mapa de calor ----------
  function calor(cont, op) {
    const filas = op.filas, cols = op.columnas, M = op.valores;
    const celda = 40;
    const ml = op.margenIzq || 90, mt = 46;
    const alto = mt + filas.length * celda + 10;
    const { svg, ancho } = lienzo(cont, alto);
    if (op.descripcion) svg.setAttribute("aria-label", op.descripcion);
    const anchoCelda = Math.min(92, (ancho - ml - 8) / cols.length);
    const rampa = [1, 2, 3, 4, 5, 6, 7].map((i) => css(`--secuencial-${i}`));
    const todos = M.flat().filter((v) => v != null);
    const vmax = op.max ?? Math.max(...todos);
    const g = el("g", {}, svg);
    cols.forEach((c, j) => texto(g, ml + anchoCelda * j + anchoCelda / 2, mt - 10, c, { class: "tick", "text-anchor": "middle" }));
    if (op.tituloColumnas) texto(g, ml, 14, op.tituloColumnas, { class: "tick tick-marca" });
    filas.forEach((f, i) => {
      texto(g, ml - 8, mt + celda * i + celda / 2 + 4, f, { class: "tick", "text-anchor": "end" });
      cols.forEach((c, j) => {
        const v = M[i][j];
        const k = v == null ? -1 : Math.min(6, Math.floor((v / vmax) * 6.999));
        const x = ml + anchoCelda * j, y = mt + celda * i;
        const r = el("rect", { x: x + 1, y: y + 1, width: anchoCelda - 2, height: celda - 2, rx: 4,
                               fill: v == null ? css("--superficie-2") : rampa[k], class: "celda", tabindex: 0 }, g);
        if (v != null && anchoCelda > 44) {
          const claro = k >= 4;
          texto(g, x + anchoCelda / 2, y + celda / 2 + 4, fmt(op.formato, v),
                { class: "etiqueta-celda", "text-anchor": "middle", fill: claro ? "#ffffff" : css("--texto") });
        }
        const info = (ev) => mostrarTip(ev, `${op.tituloFilas || ""} ${f} → ${c}`.trim(), [{ valor: fmt(op.formato, v), nombre: op.nombreValor || "" }]);
        r.addEventListener("pointermove", info);
        r.addEventListener("focus", (ev) => { const b = r.getBoundingClientRect(); info({ clientX: b.right, clientY: b.top }); });
        r.addEventListener("pointerleave", ocultarTip);
        r.addEventListener("blur", ocultarTip);
      });
    });
  }

  // ---------- red (nodos y enlaces con posiciones precalculadas) ----------
  function red(cont, op) {
    const alto = op.alto || 360;
    const { svg, ancho } = lienzo(cont, alto);
    if (op.descripcion) svg.setAttribute("aria-label", op.descripcion);
    const X = (x) => 16 + x * (ancho - 32), Y = (y) => 16 + y * (alto - 32);
    const pos = Object.fromEntries(op.nodos.map((n) => [n.id, n]));
    const g = el("g", {}, svg);
    op.enlaces.forEach((e) => {
      const a = pos[e.a], b = pos[e.b];
      if (a && b) el("line", { x1: X(a.x), y1: Y(a.y), x2: X(b.x), y2: Y(b.y), class: "enlace", "stroke-width": e.grosor || 1 }, g);
    });
    op.nodos.forEach((n) => {
      const relleno = op.colores ? css(op.colores[n.grupo || 0]) : color(n.grupo || 0);
      const c = el("circle", { cx: X(n.x), cy: Y(n.y), r: n.r || 5, fill: relleno, class: "nodo", tabindex: 0 }, g);
      const info = (ev) => mostrarTip(ev, n.titulo || n.id, (n.detalle || []).map((d) => ({ valor: d.valor, nombre: d.nombre })));
      c.addEventListener("pointermove", info);
      c.addEventListener("focus", (ev) => { const b = c.getBoundingClientRect(); info({ clientX: b.right, clientY: b.top }); });
      c.addEventListener("pointerleave", ocultarTip);
      c.addEventListener("blur", ocultarTip);
      if (n.etiqueta) texto(g, X(n.x) + (n.r || 5) + 4, Y(n.y) + 4, n.etiqueta, { class: "etiqueta" });
    });
    if (op.leyenda) leyenda(cont, op.leyenda.map((nombre, i) => ({ nombre, indice: i, color: op.colores ? css(op.colores[i]) : undefined })), "caja");
  }

  // ---------- tabla accesible ----------
  function tabla(cont, columnas, filas) {
    cont.replaceChildren();
    const t = document.createElement("table");
    t.className = "tabla-datos";
    const th = t.createTHead().insertRow();
    columnas.forEach((c) => { const x = document.createElement("th"); x.textContent = c; th.appendChild(x); });
    const tb = t.createTBody();
    filas.forEach((f) => { const r = tb.insertRow(); f.forEach((v) => { r.insertCell().textContent = v; }); });
    cont.appendChild(t);
  }

  window.Graficos = { lineas, barras, calor, red, tabla, fmt, formatos, mostrarTip, ocultarTip, css };
})();
