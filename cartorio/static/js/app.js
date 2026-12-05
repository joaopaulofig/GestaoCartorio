// Comportamentos leves: campos condicionais, busca de pessoa, confirmação e impressão.
(function () {
  "use strict";

  // Campos e requisitos condicionais: data-quando="campo" data-valor="A|B"
  function aplicarCondicoes() {
    document.querySelectorAll("[data-quando]").forEach(function (el) {
      var campo = document.querySelector('[name="' + el.dataset.quando + '"]');
      if (!campo) return;
      var valores = el.dataset.valor.split("|");
      var atual = campo.type === "radio" ? (document.querySelector('[name="' + el.dataset.quando + '"]:checked') || {}).value : campo.value;
      el.hidden = valores.indexOf(atual || "") === -1;
    });
  }
  document.addEventListener("change", aplicarCondicoes);
  document.addEventListener("DOMContentLoaded", aplicarCondicoes);

  // Máscara simples de CPF/CNPJ
  document.addEventListener("input", function (e) {
    var t = e.target;
    if (!t.dataset || !t.dataset.mascara) return;
    var d = t.value.replace(/\D/g, "").slice(0, 14);
    if (t.dataset.mascara === "cpf" || (t.dataset.mascara === "doc" && d.length <= 11)) {
      d = d.slice(0, 11).replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d{1,2})$/, "$1-$2");
    } else if (t.dataset.mascara === "cnpj" || t.dataset.mascara === "doc") {
      d = d.replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1/$2").replace(/(\d{4})(\d)/, "$1-$2");
    }
    t.value = d;
  });

  // Busca de pessoa (apresentante) com resultado mascarado
  document.querySelectorAll("[data-busca-pessoa]").forEach(function (caixa) {
    var entrada = caixa.querySelector("input[type=search]");
    var lista = caixa.querySelector(".resultados");
    var oculto = caixa.querySelector("input[type=hidden]");
    var escolhido = caixa.querySelector(".escolhido");
    var tempo;
    entrada.addEventListener("input", function () {
      clearTimeout(tempo);
      var q = entrada.value.trim();
      if (q.length < 3) { lista.innerHTML = ""; return; }
      tempo = setTimeout(function () {
        fetch("/api/pessoas?q=" + encodeURIComponent(q), { credentials: "same-origin" })
          .then(function (r) { return r.json(); })
          .then(function (itens) {
            lista.innerHTML = "";
            if (!itens.length) { lista.innerHTML = '<p class="suave">Nenhuma pessoa encontrada. Cadastre abaixo.</p>'; return; }
            itens.forEach(function (p) {
              var b = document.createElement("button");
              b.type = "button"; b.className = "secundario pequeno";
              b.textContent = p.nome + " · " + (p.documento || "sem documento");
              b.addEventListener("click", function () {
                if (oculto) { oculto.value = p.id; }
                escolhido.textContent = "Selecionado: " + p.nome + " (" + (p.documento || "-") + ")";
                lista.innerHTML = "";
                if (caixa.dataset.importar) { importarPessoa(caixa, p.id); }
              });
              lista.appendChild(b);
            });
          });
      }, 250);
    });
  });

  // Assistente de escrituras/procurações: preenche os campos da parte a partir do cadastro
  function preencher(prefixo, campos) {
    Object.keys(campos).forEach(function (k) {
      var el = document.getElementById("f_" + prefixo + k);
      if (!el || el.disabled || campos[k] === "" || campos[k] === null) { return; }
      el.value = campos[k];
      el.dispatchEvent(new Event("change", { bubbles: true }));
      el.classList.add("importado");
    });
  }
  function importarPessoa(caixa, id) {
    var aviso = caixa.querySelector(".escolhido");
    fetch("/api/pessoas/" + id + "/campos", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j.campos) { return; }
        preencher(caixa.dataset.importar + "_", j.campos);
        if (j.faltando && j.faltando.length) {
          aviso.textContent += " · importado; complete no cadastro ou aqui: " + j.faltando.join(", ");
        } else { aviso.textContent += " · dados importados do cadastro"; }
      });
  }
  document.querySelectorAll("[data-busca-matricula]").forEach(function (caixa) {
    var entrada = caixa.querySelector("input[type=search]");
    var lista = caixa.querySelector(".resultados");
    var escolhido = caixa.querySelector(".escolhido");
    var tempo;
    entrada.addEventListener("input", function () {
      clearTimeout(tempo);
      var q = entrada.value.trim();
      if (!q) { lista.innerHTML = ""; return; }
      tempo = setTimeout(function () {
        fetch("/api/matriculas?q=" + encodeURIComponent(q), { credentials: "same-origin" })
          .then(function (r) { return r.json(); })
          .then(function (itens) {
            lista.innerHTML = "";
            if (!itens.length) { lista.innerHTML = '<p class="suave">Nenhuma matrícula encontrada nesta serventia. Preencha manualmente conforme a certidão.</p>'; return; }
            itens.forEach(function (m) {
              var b = document.createElement("button");
              b.type = "button"; b.className = "secundario pequeno";
              b.textContent = "Matrícula " + m.numero + " · " + m.resumo + (m.situacao !== "ativa" ? " (" + m.situacao + ")" : "");
              b.addEventListener("click", function () {
                preencher("", m.campos);
                escolhido.textContent = "Importada a matrícula " + m.numero + (m.campos.proprietarios ? " · proprietário(s): " + m.campos.proprietarios : "");
                lista.innerHTML = "";
              });
              lista.appendChild(b);
            });
          });
      }, 250);
    });
  });

  // Confirmação antes de ações sensíveis: data-confirmar="mensagem"
  document.addEventListener("submit", function (e) {
    var f = e.target;
    var btn = e.submitter;
    var msg = (btn && btn.dataset.confirmar) || f.dataset.confirmar;
    if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
    if (btn && !btn.dataset.semtrava) { setTimeout(function () { btn.disabled = true; }, 0); }
  });

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-imprimir]")) { window.print(); }
  });

  // Caixa: com pagamento em dinheiro, pede o valor entregue e mostra o troco
  function num(t) { var n = parseFloat(String(t || "").replace(/\./g, "").replace(",", ".")); return isNaN(n) ? 0 : n; }
  function atualizarTroco(form) {
    var meio = form.querySelector('[name="meio"]');
    var dinheiro = meio && meio.value === "dinheiro";
    form.querySelectorAll("[data-troco-campo]").forEach(function (c) { c.hidden = !dinheiro; });
    var rec = form.querySelector("[data-troco-recebido]");
    var saida = form.querySelector("[data-troco-saida]");
    if (!rec || !saida) return;
    var t = dinheiro ? Math.max(0, num(rec.value) - num(form.querySelector('[name="valor"]').value)) : 0;
    saida.textContent = "R$ " + t.toFixed(2).replace(".", ",");
  }
  document.querySelectorAll("form[data-troco]").forEach(function (f) {
    f.addEventListener("input", function () { atualizarTroco(f); });
    f.addEventListener("change", function () { atualizarTroco(f); });
    atualizarTroco(f);
  });
})();

/* Novo atendimento: a lista de atos acompanha a competência escolhida */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("select[data-filtra-atos]").forEach(sel => {
    const alvo = document.querySelector(`select[name="${sel.dataset.filtraAtos}"]`);
    if (!alvo) return;
    const aplicar = () => {
      alvo.querySelectorAll("optgroup").forEach(g => { const ok = g.dataset.atr === sel.value; g.hidden = !ok; g.disabled = !ok; });
      const atual = alvo.selectedOptions[0];
      if (atual && atual.dataset.atr && atual.dataset.atr !== sel.value) alvo.value = "";
    };
    sel.addEventListener("change", aplicar); aplicar();
  });
});

/* Menu recolhível em telas estreitas */
document.addEventListener("click", e => {
  const b = e.target.closest("[data-menu]");
  if (!b) return;
  const aberto = document.getElementById("menu-lateral").classList.toggle("aberto");
  b.setAttribute("aria-expanded", aberto);
});

/* Procedimento: uma aba por vez (as seções vêm marcadas com data-aba) */
document.addEventListener("DOMContentLoaded", () => {
  const secoes = [...document.querySelectorAll("section[data-aba]")];
  if (!secoes.length) return;
  const mostrar = chave => {
    secoes.forEach(s => { s.hidden = s.dataset.aba !== chave; });
    document.querySelectorAll("[data-aba-link]").forEach(a => {
      const ativa = a.dataset.abaLink === chave;
      a.classList.toggle("ativa", ativa);
      if (ativa) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
  };
  const doHash = () => {
    const h = decodeURIComponent(location.hash.slice(1));
    if (h.startsWith("aba-")) return h.slice(4);
    const alvo = h && document.getElementById(h);
    const sec = alvo && alvo.closest("section[data-aba]");
    return sec ? sec.dataset.aba : "resumo";
  };
  mostrar(doHash());
  window.addEventListener("hashchange", () => mostrar(doHash()));
  document.querySelectorAll("[data-aba-link]").forEach(a => a.addEventListener("click", e => {
    e.preventDefault(); history.replaceState(null, "", "#aba-" + a.dataset.abaLink); mostrar(a.dataset.abaLink);
  }));
});

/* Acessibilidade: campos de filtro sem rótulo ganham o nome do placeholder, do título ou da primeira opção */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("main input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=file]), main select, main textarea").forEach(el => {
    if (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby")) return;
    const id = el.id;
    if (el.closest("label") || (id && document.querySelector(`label[for="${id}"]`)) || el.closest(".campo, .importar")?.querySelector("label")) return;
    const nome = el.placeholder || el.title || (el.tagName === "SELECT" && el.options[0] ? el.options[0].text : "") || el.name;
    if (nome) el.setAttribute("aria-label", nome);
  });
});
