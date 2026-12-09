/* MaintPro — comportements communs : menu mobile, fenêtres de confirmation, notifications, filtres. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  /* ----- Installation PWA ----- */
  var workerMeta = $('meta[name="service-worker"]');
  if ("serviceWorker" in navigator && workerMeta) {
    navigator.serviceWorker.register(workerMeta.content).catch(function (error) {
      console.error("Impossible d'enregistrer le service worker :", error);
    });
  }
  var installButton = $("#pwa-install"), installPrompt = null;
  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    installPrompt = event;
    if (installButton) installButton.classList.remove("hide");
  });
  if (installButton) {
    installButton.addEventListener("click", function () {
      if (!installPrompt) return;
      installPrompt.prompt();
      installPrompt.userChoice.then(function () {
        installPrompt = null;
        installButton.classList.add("hide");
      }).catch(function (error) {
        console.error("Impossible de démarrer l'installation PWA :", error);
      });
    });
    window.addEventListener("appinstalled", function () {
      installButton.classList.add("hide");
      installPrompt = null;
    });
  }

  /* ----- Menu latéral (mobile) ----- */
  var side = $(".side"), burger = $(".burger");
  if (burger && side) {
    burger.addEventListener("click", function () { side.classList.toggle("open"); });
    document.addEventListener("click", function (e) {
      if (side.classList.contains("open") && !side.contains(e.target) && !burger.contains(e.target)) side.classList.remove("open");
    });
  }

  /* ----- Notifications visuelles (toasts) ----- */
  var zone = $(".msgs");
  function toast(titre, message, type, lien) {
    if (!zone) return;
    var d = document.createElement("div");
    d.className = "toast " + (type || "info");
    var corps = document.createElement("div");
    corps.className = "t";
    var b = document.createElement("b");
    b.textContent = titre;
    corps.appendChild(b);
    if (message) { var s = document.createElement("span"); s.className = "muted small"; s.textContent = message; corps.appendChild(s); }
    if (lien) { var a = document.createElement("a"); a.href = lien; a.textContent = " Ouvrir"; a.className = "small"; corps.appendChild(a); }
    var x = document.createElement("button");
    x.className = "x"; x.type = "button"; x.setAttribute("aria-label", "Fermer"); x.textContent = "✕";
    x.addEventListener("click", function () { fermer(d); });
    d.appendChild(corps); d.appendChild(x); zone.appendChild(d);
    setTimeout(function () { fermer(d); }, type === "error" ? 9000 : 6000);
  }
  function fermer(d) { d.classList.add("out"); setTimeout(function () { d.remove(); }, 320); }
  $$(".toast").forEach(function (d) {
    d.querySelector(".x").addEventListener("click", function () { fermer(d); });
    setTimeout(function () { fermer(d); }, d.classList.contains("error") ? 9000 : 6000);
  });
  window.gmaoToast = toast;

  /* ----- Fenêtre de confirmation / saisie ----- */
  var fond = document.createElement("div");
  fond.className = "modal-bg";
  fond.innerHTML = '<div class="modal" role="dialog" aria-modal="true"><h3><span class="ic"></span><span class="ti"></span></h3>' +
    '<p class="msg"></p><div class="champ field hide"><label></label><textarea class="form-input" rows="3"></textarea></div>' +
    '<div class="actions"><button type="button" class="btn sec non">Annuler</button><button type="button" class="btn oui">Confirmer</button></div></div>';
  document.body.appendChild(fond);
  var suite = null;
  function ouvrir(opts, ok) {
    $(".ti", fond).textContent = opts.titre || "Confirmation";
    $(".msg", fond).textContent = opts.message || "";
    var oui = $(".oui", fond);
    oui.textContent = opts.bouton || "Confirmer";
    oui.className = "btn oui" + (opts.danger ? " red" : "");
    var champ = $(".champ", fond), ta = $("textarea", fond);
    champ.classList.toggle("hide", !opts.saisie);
    if (opts.saisie) { $("label", champ).textContent = opts.saisie; ta.value = ""; }
    suite = ok;
    fond.classList.add("open");
    (opts.saisie ? ta : oui).focus();
  }
  function fin() { fond.classList.remove("open"); suite = null; }
  $(".non", fond).addEventListener("click", fin);
  fond.addEventListener("click", function (e) { if (e.target === fond) fin(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && fond.classList.contains("open")) fin(); });
  $(".oui", fond).addEventListener("click", function () {
    var champ = $(".champ", fond), ta = $("textarea", fond);
    var valeur = ta.value.trim();
    if (!champ.classList.contains("hide") && champ.dataset.requis === "1" && !valeur) { ta.focus(); ta.style.borderColor = "var(--bad)"; return; }
    var f = suite; fin(); if (f) f(valeur);
  });
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.dataset || (!form.dataset.confirm && !form.dataset.prompt) || form.dataset.ok === "1") return;
    e.preventDefault();
    var d = form.dataset;
    $(".champ", fond).dataset.requis = d.promptRequired === "1" ? "1" : "0";
    ouvrir({ titre: d.confirmTitle, message: d.confirm, bouton: d.confirmBtn, danger: d.danger !== undefined,
             saisie: d.prompt ? (d.promptLabel || "Commentaire") : null }, function (valeur) {
      if (d.prompt) {
        var h = form.querySelector('input[name="' + d.prompt + '"]');
        if (!h) { h = document.createElement("input"); h.type = "hidden"; h.name = d.prompt; form.appendChild(h); }
        h.value = valeur;
      }
      form.dataset.ok = "1"; form.submit();
    });
  });

  /* ----- Filtres : soumission automatique des listes déroulantes ----- */
  $$("form.filters select, form.filters input[type=date], form.filters input[type=checkbox]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  /* ----- Cloche de notifications (interrogation toutes les 30 s) ----- */
  var cloche = $("#notif-dot");
  if (cloche) {
    var cle = "gmao_notif_vu", dernier = 0;
    try { dernier = parseInt(sessionStorage.getItem(cle) || "0", 10) || parseInt(cloche.dataset.last || "0", 10); } catch (e) { dernier = parseInt(cloche.dataset.last || "0", 10); }
    var majCloche = function (n) { cloche.textContent = n > 99 ? "99+" : n; cloche.classList.toggle("zero", !n);
      var badge = $("#nav-notif-count"); if (badge) { badge.textContent = n; badge.classList.toggle("hide", !n); } };
    var interroger = function () {
      fetch(cloche.dataset.url + "?apres=" + dernier, { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          if (!j) return;
          majCloche(j.n);
          j.nouvelles.forEach(function (n) { toast(n.titre, n.message, n.type === "retard" || n.type === "stock" ? "warning" : "info", n.lien); });
          if (j.nouvelles.length) { dernier = j.nouvelles[j.nouvelles.length - 1].id; }
          else if (!dernier) { dernier = j.dernier_id; }
          try { sessionStorage.setItem(cle, String(dernier)); } catch (e) { /* stockage indisponible */ }
        }).catch(function () { /* hors ligne : on réessaiera */ });
    };
    setInterval(interroger, 30000);
    if (!dernier) { dernier = parseInt(cloche.dataset.last || "0", 10); }
  }

  /* ----- Impression ----- */
  $$("[data-print]").forEach(function (b) { b.addEventListener("click", function () { window.print(); }); });

  /* ----- Confirmation avant de quitter un formulaire modifié ----- */
  $$("form[data-warn-leave]").forEach(function (f) {
    var modifie = false;
    f.addEventListener("input", function () { modifie = true; });
    f.addEventListener("submit", function () { modifie = false; });
    window.addEventListener("beforeunload", function (e) { if (modifie) { e.preventDefault(); e.returnValue = ""; } });
  });
})();
