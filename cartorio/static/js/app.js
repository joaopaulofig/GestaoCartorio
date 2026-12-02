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
                oculto.value = p.id; escolhido.textContent = "Selecionado: " + p.nome + " (" + (p.documento || "-") + ")";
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
