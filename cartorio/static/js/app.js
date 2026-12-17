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

  // Máscaras: o campo se ajusta ao formato padrão enquanto se digita (data-mascara="cpf|cnpj|doc|cep|telefone|hora|data|dinheiro|numero")
  // O servidor aplica a mesma normalização (cartorio/validacao.py: normalizar) e é quem vale.
  function so(d) { return String(d || "").replace(/\D/g, ""); }
  var MASCARAS = {
    cpf: function (v) { return so(v).slice(0, 11).replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d{1,2})$/, "$1-$2"); },
    cnpj: function (v) { return so(v).slice(0, 14).replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1/$2").replace(/(\d{4})(\d)/, "$1-$2"); },
    doc: function (v) { return so(v).length <= 11 ? MASCARAS.cpf(v) : MASCARAS.cnpj(v); },
    cep: function (v) { return so(v).slice(0, 8).replace(/(\d{5})(\d)/, "$1-$2"); },
    telefone: function (v) {
      var d = so(v).slice(0, 11);
      if (d.length > 10) { return d.replace(/(\d{2})(\d{5})(\d{1,4})/, "($1) $2-$3"); }
      if (d.length > 6) { return d.replace(/(\d{2})(\d{4})(\d{1,4})/, "($1) $2-$3"); }
      if (d.length > 2) { return d.replace(/(\d{2})(\d+)/, "($1) $2"); }
      return d;
    },
    hora: function (v) { var d = so(v).slice(0, 4); return d.length > 2 ? d.slice(0, 2) + ":" + d.slice(2) : d; },
    data: function (v) { var d = so(v).slice(0, 8); return d.length > 4 ? d.slice(0, 2) + "/" + d.slice(2, 4) + "/" + d.slice(4) : d.length > 2 ? d.slice(0, 2) + "/" + d.slice(2) : d; },
    numero: function (v) { return so(v); },
    dinheiro: function (v) { return String(v || "").replace(/[^\d.,]/g, ""); }
  };
  MASCARAS.matricula = MASCARAS.numero;
  var AO_SAIR = {
    hora: function (v) {
      var d = so(v); if (!d) { return ""; }
      var h, m;
      if (d.length <= 2) { h = +d; m = 0; } else { h = +d.slice(0, d.length - 2); m = +d.slice(-2); }
      return h < 24 && m < 60 ? ("0" + h).slice(-2) + ":" + ("0" + m).slice(-2) : v;
    },
    dinheiro: function (v) {
      var s = String(v || "").replace(/\s/g, ""); if (!s) { return ""; }
      if (s.indexOf(",") < 0 && /^\d{1,3}(\.\d{3})+$/.test(s)) { s = s.replace(/\./g, ""); }
      else if (s.indexOf(",") >= 0) { s = s.replace(/\./g, "").replace(",", "."); }
      var n = parseFloat(s); if (isNaN(n)) { return v; }
      return n.toFixed(2).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    },
    numero: function (v) { return so(v); }
  };
  AO_SAIR.matricula = AO_SAIR.numero;
  document.addEventListener("input", function (e) {
    var t = e.target;
    if (!t.dataset || !t.dataset.mascara || e.isComposing) return;
    var f = MASCARAS[t.dataset.mascara];
    if (f) { var novo = f(t.value); if (novo !== t.value) { t.value = novo; } }
  });
  document.addEventListener("focusout", function (e) {
    var t = e.target;
    if (!t.dataset || !t.dataset.mascara) return;
    var f = AO_SAIR[t.dataset.mascara];
    if (f && t.value) { t.value = f(t.value); }
  });
  // Campos de formulários avulsos ganham a máscara pelo nome (mesmo critério de validacao.tipo_pelo_nome)
  function tipoPeloNome(n) {
    n = (n || "").toLowerCase();
    if (n === "cep" || /_cep$/.test(n)) return "cep";
    if (/^(telefone|celular|whatsapp)$/.test(n) || /_telefone$/.test(n)) return "telefone";
    if (n === "cpf" || /_cpf$/.test(n)) return "cpf";
    if (n === "cpf_cnpj") return "doc";
    if (n === "cnpj" || /_cnpj$/.test(n)) return "cnpj";
    if (n === "hora" || /^hora_/.test(n)) return "hora";
    if (n === "valor" || n === "troco" || n === "recebido" || /^valor_/.test(n) || /_valor$/.test(n)) return "dinheiro";
    return null;
  }
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("input[name]:not([data-mascara]):not([type=hidden]):not([type=date]):not([type=password]):not([type=file]):not([type=checkbox]):not([type=radio])").forEach(function (t) {
      var tipo = tipoPeloNome(t.name);
      if (!tipo || t.dataset.livre !== undefined) return;
      t.dataset.mascara = tipo;
      if (tipo === "telefone") { t.type = "tel"; t.inputMode = "tel"; } else if (tipo === "dinheiro") { t.inputMode = "decimal"; } else { t.inputMode = "numeric"; }
    });
  });
  // Campos já preenchidos (edição) também entram no formato padrão ao abrir a página
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-mascara]").forEach(function (t) {
      var f = MASCARAS[t.dataset.mascara];
      if (f && t.value && t.type !== "date") { t.value = f(t.value); }
    });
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

  // Preenche só os campos vazios (o que o escrevente já digitou nunca é trocado) e marca o que veio do cadastro
  function preencherVazios(prefixo, campos) {
    Object.keys(campos).forEach(function (k) {
      var val = campos[k];
      var el = document.getElementById("f_" + prefixo + k) || (k === "nome" && prefixo.slice(-1) === "_" ? document.getElementById("f_" + prefixo.slice(0, -1)) : null);
      if (!el || el.disabled || val === "" || val === null || el.value) { return; }
      el.value = val;
      el.dispatchEvent(new Event("change", { bubbles: true }));
      el.classList.add("importado");
      var caixa = el.closest(".campo");
      if (caixa && !caixa.querySelector(".auto")) { caixa.insertAdjacentHTML("beforeend", '<small class="auto fraco">Preenchido automaticamente com dados já cadastrados: confira.</small>'); }
    });
  }
  // Passo a passo do ato: CPF/CNPJ conhecido traz a qualificação; nº de matrícula conhecido traz o imóvel
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (!t.name || !t.closest('form[action*="/etapa/"]')) return;
    if (/_(cpf|cnpj)$/.test(t.name) && t.value) {
      var pref = t.name.replace(/(cpf|cnpj)$/, "");
      fetch("/api/pessoas-por-documento?doc=" + encodeURIComponent(t.value), { credentials: "same-origin" })
        .then(function (r) { return r.json(); }).then(function (j) { if (j.campos) { preencherVazios(pref, j.campos); } });
    }
    if (t.name === "matricula" && t.value) {
      fetch("/api/matriculas?q=" + encodeURIComponent(t.value), { credentials: "same-origin" })
        .then(function (r) { return r.json(); })
        .then(function (itens) { var m = itens.filter(function (x) { return String(x.numero) === t.value; })[0]; if (m) { preencherVazios("", m.campos); } });
    }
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
    var pr = e.target.closest("[data-preencher]");
    if (pr) {
      var alvo = pr.closest("form").querySelector('[name="' + pr.dataset.preencher + '"]');
      if (alvo) { alvo.value = pr.dataset.valor; alvo.dispatchEvent(new Event("change", { bubbles: true })); }
    }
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
    return sec ? sec.dataset.aba : (secoes.some(s => s.dataset.aba === "resumo") ? "resumo" : secoes[0].dataset.aba);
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

/* Novo atendimento (toque): os cartões de ato acompanham a competência escolhida */
document.addEventListener("DOMContentLoaded", () => {
  const radios = document.querySelectorAll("input[data-filtra-atos-tiles]");
  if (!radios.length) return;
  const aplicar = () => {
    const atual = (document.querySelector("input[data-filtra-atos-tiles]:checked") || {}).value;
    document.querySelectorAll("#atos-tiles [data-atr]").forEach(l => {
      const ok = l.dataset.atr === atual;
      l.hidden = !ok;
      const r = l.querySelector("input");
      r.disabled = !ok;
      if (!ok && r.checked) { document.querySelector('#atos-tiles input[value=""]').checked = true; }
    });
  };
  radios.forEach(r => r.addEventListener("change", aplicar));
  aplicar();
});

// Acessibilidade (relatório de chefia, D1): todo campo ganha o rótulo associado (for/id), mesmo nas telas antigas.
document.addEventListener("DOMContentLoaded", () => {
  let n = 0;
  const controles = "input:not([type=hidden]):not([type=radio]):not([type=checkbox]), select, textarea";
  document.querySelectorAll("label").forEach(l => {
    if (l.htmlFor || l.querySelector(controles)) return;
    let alvo = l.nextElementSibling && l.nextElementSibling.matches(controles) ? l.nextElementSibling : null;
    if (!alvo) {
      const pai = l.parentElement;
      alvo = pai ? [...pai.querySelectorAll(controles)].find(c => !c.labels || !c.labels.length) : null;
    }
    if (!alvo) return;
    if (!alvo.id) alvo.id = "auto_" + (++n);
    l.htmlFor = alvo.id;
  });
  document.querySelectorAll(controles).forEach(c => {
    if ((!c.labels || !c.labels.length) && !c.getAttribute("aria-label")) {
      const nome = c.getAttribute("placeholder") || c.getAttribute("title") || c.name;
      if (nome) c.setAttribute("aria-label", nome);
    }
  });
});

// Entrada: se o servidor recusar, devolve o que foi digitado em vez de abrir o formulário vazio.
document.addEventListener("DOMContentLoaded", function () {
  if (location.pathname.indexOf("/entrada/") !== 0) { // LGPD: CPF e contato não ficam guardados depois que a entrada passa
    Object.keys(sessionStorage).forEach(function (k) { if (k.indexOf("entrada:") === 0) sessionStorage.removeItem(k); });
    return;
  }
  var campo = document.querySelector('[name="apresentante_nome"]');
  if (!campo || !campo.form) return;
  var form = campo.form, chave = "entrada:" + location.pathname;
  if (location.search.indexOf("erro=") > -1) {
    JSON.parse(sessionStorage.getItem(chave) || "[]").forEach(function (par) {
      var el = form.elements[par[0]];
      if (el && par[0] !== "csrf" && par[0] !== "tipo") el.value = par[1];
    });
  }
  sessionStorage.removeItem(chave);
  form.addEventListener("submit", function () {
    sessionStorage.setItem(chave, JSON.stringify(Array.from(new FormData(form).entries())));
  });
});
