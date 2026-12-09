/* MaintPro — graphiques du tableau de bord et des indicateurs (Chart.js). Données lues dans #dash-data (json_script). */
(function () {
  "use strict";
  if (typeof Chart === "undefined") return;
  var css = getComputedStyle(document.documentElement);
  var C = function (n) { return css.getPropertyValue("--" + n).trim(); };
  var P = { brand: C("brand"), info: C("info"), teal: C("teal"), ok: C("ok"), warn: C("warn"), bad: C("bad"),
            violet: C("violet"), slate: C("slate"), grid: "#edf0f5" };
  var nf0 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
  var nf1 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
  var usd = function (v) { return nf0.format(v) + " $"; };
  Chart.defaults.font.family = css.getPropertyValue("--font") || "system-ui, sans-serif";
  Chart.defaults.font.size = 12;
  Chart.defaults.color = C("muted");
  Chart.defaults.borderColor = P.grid;
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.animation.duration = 700;
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.plugins.legend.labels.boxWidth = 8;
  Chart.defaults.plugins.legend.labels.boxHeight = 8;
  Chart.defaults.plugins.tooltip.backgroundColor = "#101a30";
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 8;
  Chart.defaults.plugins.tooltip.titleFont = { weight: "700" };
  Chart.defaults.datasets.bar.borderRadius = 5;
  Chart.defaults.datasets.bar.maxBarThickness = 38;

  /* Texte au centre des anneaux */
  var centre = {
    id: "centre",
    afterDraw: function (chart, args, opts) {
      if (!opts || opts.texte === undefined) return;
      var a = chart.chartArea, ctx = chart.ctx, x = (a.left + a.right) / 2, y = (a.top + a.bottom) / 2;
      ctx.save(); ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillStyle = C("ink"); ctx.font = "750 28px " + Chart.defaults.font.family; ctx.fillText(opts.texte, x, y - 8);
      ctx.fillStyle = C("muted"); ctx.font = "12px " + Chart.defaults.font.family; ctx.fillText(opts.sous || "", x, y + 16);
      ctx.restore();
    }
  };
  Chart.register(centre);

  function creer(id, config) {
    var canvas = document.getElementById(id);
    if (!canvas) return null;
    return new Chart(canvas.getContext("2d"), config);
  }
  function vide(id, estVide) {
    var c = document.getElementById(id);
    if (c && c.parentElement) c.parentElement.classList.toggle("vide", !!estVide);
  }
  var somme = function (t) { return (t || []).reduce(function (a, b) { return a + (b || 0); }, 0); };
  var axeY = function (titre, extra) {
    return Object.assign({ beginAtZero: true, grid: { color: P.grid }, border: { display: false },
      title: titre ? { display: true, text: titre } : undefined }, extra || {});
  };
  var axeX = { grid: { display: false }, border: { display: false } };

  var el = document.getElementById("dash-data");
  if (!el) { initTableChart(); return; }
  var D = JSON.parse(el.textContent);
  var charts = {};

  function construire() {
    var g = D.graphiques;

    /* 1. Pannes par mois + MTTR (courbe, axe de droite) */
    vide("c-pannes", somme(g.pannes) === 0);
    charts.pannes = creer("c-pannes", {
      data: { labels: g.mois, datasets: [
        { type: "bar", label: "Pannes", data: g.pannes, backgroundColor: P.brand + "dd", hoverBackgroundColor: P.brand, order: 2, yAxisID: "y" },
        { type: "line", label: "MTTR (h)", data: g.mttr, borderColor: P.info, backgroundColor: P.info, borderWidth: 2.5,
          tension: .35, pointRadius: 4, pointHoverRadius: 6, pointBackgroundColor: "#fff", pointBorderWidth: 2, spanGaps: true, order: 1, yAxisID: "y1" }] },
      options: { interaction: { mode: "index", intersect: false }, plugins: { legend: { position: "bottom" },
        tooltip: { callbacks: { label: function (c) { return c.dataset.label + " : " + nf1.format(c.parsed.y) + (c.dataset.yAxisID === "y1" ? " h" : ""); } } } },
        scales: { x: axeX, y: axeY("Nombre de pannes", { ticks: { precision: 0 } }),
          y1: axeY("MTTR (heures)", { position: "right", grid: { drawOnChartArea: false } }) } }
    });

    /* 2. Répartition préventif / correctif / inspection */
    var rep = g.repartition, totalRep = somme(rep.valeurs);
    vide("c-repartition", totalRep === 0);
    charts.rep = creer("c-repartition", {
      type: "doughnut",
      data: { labels: rep.labels, datasets: [{ data: rep.valeurs, backgroundColor: [P.teal, P.bad, P.violet], borderWidth: 3, borderColor: "#fff", hoverOffset: 6 }] },
      options: { cutout: "68%", plugins: { legend: { position: "bottom" }, centre: { texte: String(totalRep), sous: "interventions" },
        tooltip: { callbacks: { label: function (c) { var t = somme(c.dataset.data); return " " + c.label + " : " + c.parsed + " (" + (t ? nf0.format(c.parsed / t * 100) : 0) + " %)"; } } } } }
    });

    /* 3. Dépenses mensuelles empilées + budget mensuel */
    var ds = [
      { type: "bar", label: "Main-d'œuvre", data: g.dep_mo, backgroundColor: P.info, stack: "d", order: 2 },
      { type: "bar", label: "Pièces", data: g.dep_pieces, backgroundColor: P.brand, stack: "d", order: 2 },
      { type: "bar", label: "Sous-traitance", data: g.dep_ext, backgroundColor: P.slate, stack: "d", order: 2 }];
    if (g.budget_mensuel) {
      ds.push({ type: "line", label: "Budget mensuel", data: g.mois.map(function () { return g.budget_mensuel; }),
        borderColor: P.bad, borderDash: [7, 5], borderWidth: 2, pointRadius: 0, order: 1 });
    }
    vide("c-depenses", somme(g.depenses) === 0);
    charts.dep = creer("c-depenses", {
      data: { labels: g.mois, datasets: ds },
      options: { interaction: { mode: "index", intersect: false }, plugins: { legend: { position: "bottom" },
        tooltip: { callbacks: { label: function (c) { return c.dataset.label + " : " + usd(c.parsed.y); },
          footer: function (items) { var t = items.filter(function (i) { return i.dataset.type === "bar"; }).reduce(function (a, i) { return a + i.parsed.y; }, 0); return "Total : " + usd(t); } } } },
        scales: { x: Object.assign({ stacked: true }, axeX), y: axeY("USD", { stacked: true, ticks: { callback: function (v) { return nf0.format(v); } } }) } }
    });

    /* 4. État du parc */
    var st = g.statuts, couleurs = { actif: P.ok, maintenance: P.warn, panne: P.bad, hors_service: P.slate, reforme: "#a8b2c1" };
    vide("c-statuts", somme(st.valeurs) === 0);
    charts.st = creer("c-statuts", {
      type: "doughnut",
      data: { labels: st.labels, datasets: [{ data: st.valeurs, backgroundColor: st.cles.map(function (k) { return couleurs[k]; }), borderWidth: 3, borderColor: "#fff", hoverOffset: 6 }] },
      options: { cutout: "68%", plugins: { legend: { position: "bottom" }, centre: { texte: String(somme(st.valeurs)), sous: "équipements" } } }
    });

    /* 5. Coût par équipement */
    var ce = g.cout_equip;
    vide("c-cout-equip", !ce.valeurs.length);
    charts.ce = creer("c-cout-equip", {
      type: "bar",
      data: { labels: ce.labels, datasets: [{ label: "Coût de maintenance", data: ce.valeurs, backgroundColor: P.brand + "dd", hoverBackgroundColor: P.brand }] },
      options: { indexAxis: "y", plugins: { legend: { display: false }, tooltip: { callbacks: {
        title: function (i) { return ce.labels[i[0].dataIndex] + " — " + ce.noms[i[0].dataIndex]; },
        label: function (c) { return usd(c.parsed.x); } } } },
        scales: { x: axeY("USD", { ticks: { callback: function (v) { return nf0.format(v); } } }), y: { grid: { display: false }, border: { display: false } } } }
    });

    /* 6. Disponibilité des équipements */
    var dp = g.dispo, col = function (v) { return v >= 90 ? P.ok : (v >= 75 ? P.warn : P.bad); };
    vide("c-dispo", !dp.valeurs.length);
    charts.dp = creer("c-dispo", {
      type: "bar",
      data: { labels: dp.labels, datasets: [{ label: "Disponibilité", data: dp.valeurs, backgroundColor: dp.valeurs.map(col) }] },
      options: { indexAxis: "y", plugins: { legend: { display: false }, tooltip: { callbacks: {
        title: function (i) { return dp.labels[i[0].dataIndex] + " — " + dp.noms[i[0].dataIndex]; },
        label: function (c) { return nf1.format(c.parsed.x) + " %"; } } } },
        scales: { x: axeY("%", { min: Math.max(0, Math.min.apply(null, dp.valeurs.concat([100])) - 10), max: 100 }), y: { grid: { display: false }, border: { display: false } } } }
    });

    /* 7. Performance des techniciens */
    var pf = g.perf;
    vide("c-perf", !pf.labels.length);
    charts.pf = creer("c-perf", {
      data: { labels: pf.labels, datasets: [
        { type: "bar", label: "Interventions terminées", data: pf.terminees, backgroundColor: P.brand + "dd", yAxisID: "y", order: 2 },
        { type: "bar", label: "Heures travaillées", data: pf.heures, backgroundColor: P.info + "99", yAxisID: "y", order: 2 },
        { type: "line", label: "Ponctualité (%)", data: pf.ponctualite, borderColor: P.teal, backgroundColor: P.teal, borderWidth: 2.5, tension: .3,
          pointRadius: 5, pointBackgroundColor: "#fff", pointBorderWidth: 2, yAxisID: "y1", order: 1, spanGaps: true }] },
      options: { interaction: { mode: "index", intersect: false }, plugins: { legend: { position: "bottom" } },
        scales: { x: axeX, y: axeY("Interventions / heures"), y1: axeY("Ponctualité (%)", { position: "right", min: 0, max: 100, grid: { drawOnChartArea: false } }) } }
    });

    /* 8. Jauge de disponibilité globale */
    var dg = D.kpi.dispo, jauge = document.getElementById("c-gauge");
    if (jauge) {
      var v = dg == null ? 0 : Math.max(0, Math.min(100, dg));
      charts.gauge = creer("c-gauge", {
        type: "doughnut",
        data: { datasets: [{ data: [v, 100 - v], backgroundColor: [col(dg == null ? 0 : dg), "#e9edf3"], borderWidth: 0, borderRadius: 6 }] },
        options: { rotation: -90, circumference: 180, cutout: "76%", plugins: { legend: { display: false }, tooltip: { enabled: false } } }
      });
    }
  }

  function majTextes() {
    var par = function (chemin) { return chemin.split(".").reduce(function (o, k) { return o == null ? o : o[k]; }, D); };
    var formats = {
      int: function (v) { return nf0.format(v); }, pct: function (v) { return nf1.format(v) + " %"; },
      h: function (v) { return nf1.format(v) + " h"; }, usd: usd
    };
    Array.prototype.forEach.call(document.querySelectorAll("[data-k]"), function (n) {
      var v = par(n.dataset.k);
      n.textContent = (v === null || v === undefined) ? "—" : (formats[n.dataset.fmt || "int"] || formats.int)(v);
    });
    var maj = document.getElementById("maj");
    if (maj) maj.textContent = "Actualisé à " + new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  }

  construire();
  majTextes();

  /* Actualisation périodique depuis la base de données (toutes les 60 s) */
  var url = el.dataset.url;
  if (url) {
    setInterval(function () {
      if (document.hidden) return;
      fetch(url + "?annee=" + D.annee, { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          if (!j) return;
          D = j;
          Object.keys(charts).forEach(function (k) { if (charts[k]) charts[k].destroy(); });
          charts = {};
          construire(); majTextes();
        }).catch(function () { /* hors ligne */ });
    }, 60000);
  }

  /* Graphique construit à partir d'un tableau HTML (page des indicateurs) */
  function initTableChart() {
    var canvas = document.getElementById("c-kpi-dispo");
    if (!canvas) return;
    var lignes = Array.prototype.slice.call(document.querySelectorAll("#kpi-table tbody tr[data-dispo]"));
    var labels = lignes.map(function (r) { return r.dataset.code; });
    var vals = lignes.map(function (r) { return parseFloat(r.dataset.dispo); });
    var col = function (v) { return v >= 90 ? P.ok : (v >= 75 ? P.warn : P.bad); };
    new Chart(canvas.getContext("2d"), {
      type: "bar",
      data: { labels: labels, datasets: [{ label: "Disponibilité", data: vals, backgroundColor: vals.map(col) }] },
      options: { plugins: { legend: { display: false }, tooltip: { callbacks: { label: function (c) { return nf1.format(c.parsed.y) + " %"; } } } },
        scales: { x: axeX, y: axeY("%", { min: Math.max(0, Math.min.apply(null, vals.concat([100])) - 10), max: 100 }) } }
    });
  }
  initTableChart();
})();
