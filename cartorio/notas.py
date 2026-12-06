"""Escrituras e procurações: verificação da minuta, lavratura no livro (folhas), impressão do livro e traslados.

Fluxo (docs 05-notas.md e 16-checklists-qualificacao.md):
1. assistente do ato, com importação das partes do cadastro de pessoas e do imóvel do cadastro de matrículas;
2. documentos das partes digitalizados e guardados com o ato/protocolo (SHA-256);
3. verificação da minuta: localiza erros (bloqueiam o envio à conferência) e alertas (exigem atenção do conferente);
4. guia de exame (check-list de qualificação, cartorio/qualificacao.py) e conferência;
5. lavratura: ao selar, o texto é congelado no livro com folha inicial e final, conforme o tamanho do ato;
6. impressão das folhas do livro (para assinatura das partes e do tabelião) e dos traslados/certidões, todos guardados.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

from . import auditoria, catalogo
from . import validacao as v
from .catalogo.base import preencher_modelo
from . import numeracao
from .db import agora, proximo_numero, todos, transacao, um

TIPOS = {"NOT-ESC-CV", "NOT-ESC-DOA", "NOT-PROC"}
# partes de cada tipo: prefixo -> (papel, etapa do assistente)
PARTES = {
    "NOT-ESC-CV": {"vend": "vendedor(a)", "comp": "comprador(a)"},
    "NOT-ESC-DOA": {"vend": "doador(a)", "comp": "donatário(a)"},
    "NOT-PROC": {"out": "outorgante", "oud": "outorgado(a)"},
}
CARACTERES_POR_FOLHA = 3200  # folha com frente e verso; parâmetro de diagramação, não norma
TIPOS_TRASLADO = {"primeiro": "Primeiro traslado", "segundo": "Segundo traslado", "certidao": "Certidão"}


def aplica(tipo: str) -> bool:
    return tipo in TIPOS


# ------------------------------------------------------------------ importação do cadastro

def pessoa_para_campos(p) -> dict:
    """Converte uma pessoa do cadastro nos sufixos dos campos do assistente (prefixo_nome, prefixo_cpf...)."""
    est = p["estado_civil"] or ""
    mapa_ec = {"solteir": "Solteiro(a)", "casad": "Casado(a)", "uni": "União estável", "divorciad": "Divorciado(a)",
               "separad": "Separado(a) judicialmente", "vi": "Viúvo(a)"}
    ec = next((n for k, n in mapa_ec.items() if est.lower().startswith(k)), est)
    return {"nome": p["nome"], "cpf": p["documento"], "rg": p["rg"], "nacionalidade": p["nacionalidade"], "estado_civil": ec,
            "profissao": p["profissao"], "endereco": p["endereco"]}


def matricula_para_campos(con, m) -> dict:
    serv = um(con, "SELECT nome FROM serventia WHERE id = 1")
    zona = "Rural" if (m["ccir"] or "").strip() else "Urbano"
    return {"matricula": str(m["numero"]), "descricao_imovel": m["descricao_imovel"], "cartorio_ri": serv["nome"] if serv else "",
            "zona": zona, "inscricao": m["inscricao_municipal"], "ccir": m["ccir"], "car": m["car"], "proprietarios": m["proprietarios"]}


# ------------------------------------------------------------------ verificação da minuta

def _achado(lista, nivel, msg, etapa=None):
    lista.append({"nivel": nivel, "msg": msg, "etapa": etapa})


def _etapa_de(t, campo: str):
    for i, e in enumerate(t.etapas):
        if any(c.nome == campo for c in e.campos):
            return i
    return None


# ------------------------------------------------------------------ redação: valores, extenso e concordância

_UNI = ["", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze", "catorze",
        "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CEM = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos", "novecentos"]


def _ate_999(n: int) -> str:
    if n == 100:
        return "cem"
    c, r = divmod(n, 100)
    partes = [_CEM[c]] if c else []
    if r < 20:
        if r:
            partes.append(_UNI[r])
    else:
        d, u = divmod(r, 10)
        partes.append(_DEZ[d] + (f" e {_UNI[u]}" if u else ""))
    return " e ".join(partes)


def _inteiro_extenso(n: int) -> str:
    if n == 0:
        return "zero"
    escalas = [("", ""), ("mil", "mil"), ("milhão", "milhões"), ("bilhão", "bilhões")]
    grupos = []
    i = 0
    while n:
        n, g = divmod(n, 1000)
        grupos.append((i, g))
        i += 1
    textos = []
    for i, g in reversed(grupos):
        if not g:
            continue
        sing, plur = escalas[i]
        if i == 1:
            textos.append("mil" if g == 1 else f"{_ate_999(g)} mil")
        elif i:
            textos.append(f"{_ate_999(g)} {sing if g == 1 else plur}")
        else:
            textos.append(_ate_999(g))
    if len(textos) == 1:
        return textos[0]
    ultimo = grupos[0][1]  # grupo das unidades (0 a 999)
    if ultimo and (ultimo < 100 or ultimo % 100 == 0):
        return ", ".join(textos[:-1]) + " e " + textos[-1]
    if not ultimo and len(textos) == 2 and grupos[1][1] and (grupos[1][1] < 100 or grupos[1][1] % 100 == 0):
        return " e ".join(textos)  # ex.: um milhão e quinhentos mil
    return ", ".join(textos)


def valor_extenso(centavos: int) -> str:
    """350000,00 -> 'trezentos e cinquenta mil reais'."""
    reais, cent = divmod(int(centavos), 100)
    partes = []
    if reais:
        txt = _inteiro_extenso(reais)
        de = " de" if reais % 1_000_000 == 0 else ""
        partes.append(f"{txt}{de} {'real' if reais == 1 else 'reais'}")
    if cent:
        partes.append(f"{_inteiro_extenso(cent)} {'centavo' if cent == 1 else 'centavos'}")
    return " e ".join(partes) if partes else "zero real"


def valor_por_extenso(valor) -> str:
    """'350000,00' -> '350.000,00 (trezentos e cinquenta mil reais)'. Valor inválido volta como veio."""
    try:
        c = v.para_centavos(valor)
    except ValueError:
        return str(valor)
    inteiro = f"{c // 100:,}".replace(",", ".")
    return f"{inteiro},{c % 100:02d} ({valor_extenso(c)})"


_ESTADO_CIVIL = {"Solteiro(a)": ("solteiro", "solteira"), "Casado(a)": ("casado", "casada"), "União estável": ("convivente em união estável",) * 2,
                 "Divorciado(a)": ("divorciado", "divorciada"), "Separado(a) judicialmente": ("separado judicialmente", "separada judicialmente"),
                 "Viúvo(a)": ("viúvo", "viúva")}
CAMPOS_VALOR = ("valor_negocio", "valor_venal", "itbi_valor", "valor_financiado", "valor_causa_propria")
# chaves geradas na redação: não são lacunas do formulário
DERIVADOS = {"vendedor_rotulo", "comprador_rotulo", "outorgante_rotulo", "poderes_clausulas", "substabelecimento_clausula", "prazo_clausula",
             "doador_rotulo", "donatario_rotulo", "doacao_clausulas"}


def redigir(d: dict, codigo: str = "") -> dict:
    """Ajusta os dados para o texto lavrado: valores com milhar e extenso, estado civil e papéis concordando com o gênero."""
    d = dict(d)
    for k in CAMPOS_VALOR:
        if str(d.get(k) or "").strip():
            d[k] = valor_por_extenso(d[k])
    for pref, (rotulo_m, rotulo_f, chave) in {"vend": ("VENDEDOR", "VENDEDORA", "vendedor_rotulo"), "comp": ("COMPRADOR", "COMPRADORA", "comprador_rotulo"),
                                               "out": ("OUTORGANTE", "OUTORGANTE", "outorgante_rotulo")}.items():
        g = d.get(f"{pref}_genero", "")
        fem = g == "Feminino"
        d[chave] = (rotulo_f if fem else rotulo_m) if g else {"vend": "VENDEDOR(A)", "comp": "COMPRADOR(A)", "out": "OUTORGANTE"}[pref]
        ec = d.get(f"{pref}_estado_civil", "")
        if g and ec in _ESTADO_CIVIL:
            d[f"{pref}_estado_civil"] = _ESTADO_CIVIL[ec][1 if fem else 0]
    for k in ("descricao_imovel", "forma_pagamento", "poderes"):
        if isinstance(d.get(k), str):
            d[k] = d[k].strip().rstrip(".;,").strip()
    if codigo == "NOT-PROC":  # procuração: cláusulas geradas a partir dos poderes marcados
        d["poderes_clausulas"] = catalogo.notas.clausulas_poderes(d)
        d["substabelecimento_clausula"] = ("Pode substabelecer, no todo ou em parte, com ou sem reserva de iguais poderes."
                                           if d.get("substabelecimento") == "Sim" else "Vedado o substabelecimento.")
        prazo = str(d.get("prazo_validade") or "").strip().rstrip(".")
        d["prazo_clausula"] = f"Este mandato vigorará por {prazo}." if prazo else ""
    if codigo == "NOT-ESC-DOA":
        fem = {p: d.get(f"{p}_genero") == "Feminino" for p in ("vend", "comp")}
        d["doador_rotulo"] = "DOADORA" if fem["vend"] else ("DOADOR" if d.get("vend_genero") else "DOADOR(A)")
        d["donatario_rotulo"] = "DONATÁRIA" if fem["comp"] else ("DONATÁRIO" if d.get("comp_genero") else "DONATÁRIO(A)")
        d["doacao_clausulas"] = catalogo.notas.clausulas_doacao(d)
    return d


def _limpar_pontuacao(texto: str) -> str:
    texto = re.sub(r"\.\s*,", ",", texto)        # "80 m².," -> "80 m²,"
    texto = re.sub(r"\.\s*\.", ".", texto)       # ".." -> "."
    texto = re.sub(r"\s+([,.;])", r"\1", texto)   # espaço antes de pontuação
    return re.sub(r"[ \t]{2,}", " ", texto).strip()


def texto_minuta(con, ato, dados: dict | None = None) -> str:
    from . import certidoes, servicos
    t = catalogo.tipo(ato["tipo"])
    d = dict(dados if dados is not None else servicos.dados_de(ato))
    texto = preencher_modelo(certidoes.modelo(t.codigo, d, t.documento), certidoes.preparar_dados(redigir(d, t.codigo), servicos.serventia(con)))
    return _limpar_pontuacao(texto) if aplica(t.codigo) else texto


def verificar(con, ato) -> list[dict]:
    """Localiza erros e inconsistências da minuta. nivel 'erro' bloqueia o envio; 'alerta' é para o conferente avaliar."""
    from . import servicos
    t = catalogo.tipo(ato["tipo"])
    d = servicos.dados_de(ato)
    out: list[dict] = []
    if not aplica(t.codigo):
        return out
    # 1. campos sem preenchimento que aparecem na minuta (exceto livro/folha, atribuídos na lavratura)
    prov = dict(d, livro=d.get("livro") or "{livro}", folha=d.get("folha") or "{folha}", clausulas=d.get("clausulas", ""))
    texto = texto_minuta(con, ato, prov)
    for chave in sorted(set(re.findall(r"\{(\w+)\}", t.documento)) - {"livro", "folha", "clausulas"} - DERIVADOS):
        if not str(d.get(chave) or "").strip():
            campo = next((c for e in t.etapas for c in e.campos if c.nome == chave), None)
            _achado(out, "erro", f"A minuta tem lacuna: “{campo.rotulo if campo else chave}” não foi preenchido.", _etapa_de(t, chave))
    if "________" in texto:
        _achado(out, "erro", "A minuta ainda tem espaços em branco (________).")
    # 2. partes: CPF, duplicidade, cadastro e documentos digitalizados
    anexos = todos(con, "SELECT item FROM anexos WHERE ato_id = ?", ato["id"])
    cpfs = {}
    for pref, papel in PARTES[t.codigo].items():
        cpf = d.get(f"{pref}_cpf", "")
        nome = (d.get(f"{pref}_nome") or "").strip()
        et = _etapa_de(t, f"{pref}_cpf")
        if cpf and not v.cpf_valido(cpf):
            _achado(out, "erro", f"CPF do(a) {papel} inválido ({cpf}).", et)
        if cpf and v.so_digitos(cpf) in cpfs:
            _achado(out, "erro", f"O(a) {papel} tem o mesmo CPF do(a) {cpfs[v.so_digitos(cpf)]}: as partes devem ser pessoas diferentes.", et)
        cpfs[v.so_digitos(cpf)] = papel
        if nome and nome.upper() != nome and len(nome.split()) < 2:
            _achado(out, "alerta", f"Nome do(a) {papel} parece incompleto (“{nome}”).", et)
        p = um(con, "SELECT * FROM pessoas WHERE documento = ? AND anonimizada = 0", v.formatar_documento(v.so_digitos(cpf))) if cpf else None
        if cpf and not p:
            _achado(out, "alerta", f"{papel.capitalize()} não está no cadastro de pessoas: cadastre-a para reaproveitar nos próximos atos.", et)
        elif p:
            for suf, rot in (("nome", "nome"), ("estado_civil", "estado civil"), ("endereco", "endereço")):
                cad = pessoa_para_campos(p)[suf]
                val = (d.get(f"{pref}_{suf}") or "").strip()
                if cad and val and _norm(cad) != _norm(val):
                    _achado(out, "erro" if suf == "nome" else "alerta",
                            f"{rot.capitalize()} do(a) {papel} diverge do cadastro (minuta: “{val}”; cadastro: “{cad}”).", et)
        etapa_tit = t.etapas[et].titulo if et is not None else ""
        if not any(a["item"] == etapa_tit for a in anexos):
            _achado(out, "erro", f"Digitalize o documento de identificação do(a) {papel} (etapa “{etapa_tit}”): ele fica guardado com o protocolo.", et)
        if d.get(f"{pref}_estado_civil") in ("Casado(a)", "União estável") and not (d.get(f"{pref}_conjuge") or "").strip():
            _achado(out, "erro", f"{papel.capitalize()} casado(a)/em união estável sem cônjuge qualificado.", et)
    # 3. regras do tipo
    if t.codigo in ("NOT-ESC-CV", "NOT-ESC-DOA"):
        _verificar_escritura(con, t, d, out, anexos)
    else:
        _verificar_procuracao(t, d, out)
    return out


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s or "").strip().lower()


def _verificar_escritura(con, t, d, out, anexos):
    et_im = _etapa_de(t, "matricula")
    et_ng = _etapa_de(t, "valor_negocio")
    try:
        valor = v.para_centavos(d.get("valor_negocio") or "0")
        venal = v.para_centavos(d.get("valor_venal") or "0")
        itbi = v.para_centavos(d.get("itbi_valor") or "0")
    except ValueError:
        _achado(out, "erro", "Valores do negócio em formato inválido.", et_ng)
        return
    if valor <= 0:
        _achado(out, "erro", "Valor do negócio não informado.", et_ng)
    if venal and valor < venal and not (d.get("justif_valor") or "").strip():
        _achado(out, "erro", "Preço menor que o valor venal/de referência sem justificativa.", et_ng)
    doacao = t.codigo == "NOT-ESC-DOA"
    imposto = "ITCD" if doacao else "ITBI"
    if itbi <= 0 and not (d.get("itbi_guia") or "").strip():
        _achado(out, "erro", f"{imposto} sem guia nem valor recolhido (ou imunidade/isenção declarada).", et_ng)
    elif itbi and valor and itbi > valor:
        _achado(out, "erro", f"Valor do {imposto} maior que o valor do negócio: confira os valores.", et_ng)
    if not doacao and len((d.get("forma_pagamento") or "").strip()) < 10:
        _achado(out, "erro", "Descreva a forma e os meios de pagamento (CNN, art. 165-A).", et_ng)
    m = um(con, "SELECT * FROM matriculas WHERE numero = ?", int(v.so_digitos(str(d.get("matricula") or "")) or 0))
    if not m:
        _achado(out, "alerta", f"Matrícula {d.get('matricula') or '?'} não está no cadastro desta serventia: confira com a certidão apresentada.", et_im)
    else:
        if m["situacao"] != "ativa":
            _achado(out, "erro", f"Matrícula {m['numero']} está {m['situacao']}.", et_im)
        if _norm(m["descricao_imovel"]) != _norm(d.get("descricao_imovel", "")):
            _achado(out, "alerta", "A descrição do imóvel difere da matrícula cadastrada: use “Importar imóvel” ou justifique.", et_im)
        prop = _norm(m["proprietarios"])
        if prop and _norm(d.get("vend_nome", "")) and _norm(d.get("vend_nome", "")) not in prop:
            _achado(out, "erro", f"O {'doador' if doacao else 'vendedor'} não consta como proprietário na matrícula {m['numero']} (continuidade, LRP art. 195).", et_im)
        onus = um(con, "SELECT COUNT(*) n FROM matricula_lancamentos WHERE matricula_id = ? AND tipo = 'R' AND "
                       "(texto LIKE '%hipoteca%' OR texto LIKE '%fiduci%' OR texto LIKE '%penhora%')", m["id"])
        if onus and onus["n"]:
            _achado(out, "alerta", f"A matrícula {m['numero']} tem ônus registrado(s): consigne na escritura.", et_im)
    if not any(a["item"] == t.etapas[et_im].titulo for a in anexos):
        _achado(out, "erro", "Digitalize a certidão da matrícula (etapa “Imóvel”).", et_im)


def _verificar_procuracao(t, d, out):
    et = _etapa_de(t, "poderes")
    poderes = catalogo.notas.clausulas_poderes(d)
    if "________" in poderes:
        _achado(out, "erro", "Preencha os dados de cada poder marcado (há cláusula com lacuna).", et)
    if len(poderes) < 20:
        _achado(out, "erro", "Poderes outorgados descritos de forma insuficiente.", et)
    fin = d.get("finalidade", "")
    if fin == "Ad negotia – imóvel específico" and not re.search(r"matr[ií]cula|im[óo]vel", poderes, re.I):
        _achado(out, "erro", "Procuração para imóvel específico sem identificação do imóvel/matrícula nos poderes.", et)
    if re.search(r"\b(vender|alienar|hipotecar|doar|onerar)\b", poderes, re.I) and "especia" not in poderes.lower():
        _achado(out, "alerta", "Poderes de alienar/onerar devem ser especiais e expressos (CC, art. 661, §1º).", et)
    if d.get("em_causa_propria") == "Sim" and not (d.get("valor_causa_propria") or "").strip():
        _achado(out, "erro", "Procuração em causa própria sem valor do negócio.", et)


def erros(con, ato) -> list[str]:
    return [a["msg"] for a in verificar(con, ato) if a["nivel"] == "erro"]


# ------------------------------------------------------------------ lavratura e livro

def chave_folhas(livro: str) -> str:
    return f"{livro}:folhas"


def lavrar(con, usuario, ato, dados: dict, folhas_por_livro: int) -> tuple[str, str, str]:
    """Numera o ato no livro reservando as folhas que o texto ocupa. Roda dentro da transação da selagem."""
    t = catalogo.tipo(ato["tipo"])
    numero = proximo_numero(con, t.livro)
    rascunho = texto_minuta(con, ato, dict(dados, livro="000", folha="000 a 000", numero_ato=str(numero)))
    n_folhas = max(1, math.ceil(len(rascunho) / CARACTERES_POR_FOLHA))
    chave = chave_folhas(t.livro)
    con.execute("INSERT INTO numeracao(chave, valor) VALUES (?, 0) ON CONFLICT(chave) DO NOTHING", (chave,))
    usadas = um(con, "SELECT valor FROM numeracao WHERE chave = ?", chave)["valor"]
    volume, ocupadas = usadas // folhas_por_livro + 1, usadas % folhas_por_livro
    if ocupadas + n_folhas > folhas_por_livro:  # o ato não se divide entre volumes
        volume, ocupadas = volume + 1, 0
    ini, fim = ocupadas + 1, ocupadas + n_folhas
    con.execute("UPDATE numeracao SET valor = ? WHERE chave = ?", ((volume - 1) * folhas_por_livro + fim, chave))
    folha = str(ini) if ini == fim else f"{ini} a {fim}"
    texto = texto_minuta(con, ato, dict(dados, livro=str(volume), folha=folha, numero_ato=str(numero)))
    sha = hashlib.sha256(texto.encode("utf-8")).hexdigest()
    con.execute("INSERT INTO notas_lavraturas(ato_id, livro_chave, volume, folha_inicial, folha_final, numero, texto, sha256, lavrado_em, usuario_id)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)", (ato["id"], t.livro, volume, ini, fim, numero, texto, sha, agora(), usuario["id"] if usuario else None))
    auditoria.registrar(con, "notas.lavratura", usuario, "ato", ato["id"], {"livro": t.livro, "volume": volume, "folhas": folha, "sha256": sha})
    return str(volume), folha, str(numero)


def lavratura(con, ato_id: int):
    return um(con, "SELECT * FROM notas_lavraturas WHERE ato_id = ?", ato_id)


def paginar(texto: str, ini: int, fim: int) -> list[dict]:
    """Divide o texto lavrado pelas folhas reservadas, sem cortar palavras."""
    n = fim - ini + 1
    palavras = texto.split(" ")
    alvo = math.ceil(len(texto) / n) if n else len(texto)
    paginas, atual = [], []
    for w in palavras:
        atual.append(w)
        if len(" ".join(atual)) >= alvo and len(paginas) < n - 1:
            paginas.append(" ".join(atual))
            atual = []
    paginas.append(" ".join(atual))
    while len(paginas) < n:
        paginas.append("")
    return [{"folha": ini + i, "texto": p} for i, p in enumerate(paginas)]


def partes_para_assinar(ato) -> list[dict]:
    d = json.loads(ato["dados"] or "{}")
    return [{"papel": papel, "nome": d.get(f"{pref}_nome", ""), "cpf": d.get(f"{pref}_cpf", "")} for pref, papel in PARTES.get(ato["tipo"], {}).items()]


def livro_indice(con, chave: str | None = None) -> list:
    sql = ("SELECT l.*, a.tipo, a.protocolo_id, p.numero AS protocolo FROM notas_lavraturas l JOIN atos a ON a.id = l.ato_id"
           " JOIN protocolos p ON p.id = a.protocolo_id")
    if chave:
        return todos(con, sql + " WHERE l.livro_chave = ? ORDER BY l.volume DESC, l.folha_inicial DESC", chave)
    return todos(con, sql + " ORDER BY l.id DESC LIMIT 200")


# ------------------------------------------------------------------ traslados

def emitir_traslado(con, usuario, ato_id: int, tipo: str, entregue_a: str, ip: str = "") -> int:
    ato = um(con, "SELECT * FROM atos WHERE id = ?", ato_id)
    if not ato or not aplica(ato["tipo"]):
        raise ValueError("Ato não encontrado ou não é escritura/procuração.")
    if ato["situacao"] != "selado" or not lavratura(con, ato_id):
        raise ValueError("O traslado só sai depois da lavratura no livro e do selo.")
    if tipo not in TIPOS_TRASLADO:
        raise ValueError("Tipo de traslado inválido.")
    if tipo == "primeiro" and um(con, "SELECT 1 FROM notas_traslados WHERE ato_id = ? AND tipo = 'primeiro'", ato_id):
        raise ValueError("O primeiro traslado já foi emitido: emita segundo traslado ou certidão.")
    if len(entregue_a.strip()) < 3:
        raise ValueError("Informe a quem o traslado é entregue.")
    from . import qualificacao
    if tipo != "primeiro" and qualificacao.parametro(con, "par_traslado") == "tabela":
        raise PedirCertidao(_pedir_certidao(con, usuario, ato, tipo, entregue_a.strip(), ip))
    with transacao(con):  # numeração do traslado na mesma transação do registro (sem número repetido)
        n = numeracao.proximo_filho(con, "notas_traslados", ato_id)
        lav = lavratura(con, ato_id)
        cur = con.execute("INSERT INTO notas_traslados(ato_id, numero, tipo, entregue_a, sha256_texto, emitido_em, usuario_id) VALUES (?,?,?,?,?,?,?)",
                          (ato_id, n, tipo, entregue_a.strip()[:120], lav["sha256"], agora(), usuario["id"]))
        con.execute("INSERT INTO ato_eventos(ato_id, evento, detalhes, usuario_id, quando) VALUES (?,?,?,?,?)",
                    (ato_id, "traslado", f"{TIPOS_TRASLADO[tipo]} nº {n} entregue a {entregue_a.strip()[:60]}", usuario["id"], agora()))
        auditoria.registrar(con, "notas.traslado", usuario, "ato", ato_id, {"tipo": tipo, "numero": n}, ip)
        return cur.lastrowid


class PedirCertidao(Exception):
    """O 2º traslado/certidão virou ato próprio (cobrado e selado): carrega o id do novo ato."""

    def __init__(self, ato_id: int):
        super().__init__(ato_id)
        self.ato_id = ato_id


def _pedir_certidao(con, usuario, ato, tipo: str, entregue_a: str, ip: str = "") -> int:
    """Abre, no mesmo protocolo, o ato NOT-CERT já preenchido. Ele passa por conferência, caixa (Tabela TJRN 2200553,
    2200554 ou 2200563) e selo próprio, como qualquer certidão. O 1º traslado continua incluído no ato lavrado."""
    from . import servicos
    lav = lavratura(con, ato["id"])
    d_orig = json.loads(ato["dados"] or "{}")
    if tipo == "certidao":
        especie = "Certidão resumida de escritura ou contrato"
    elif ato["tipo"] == "NOT-PROC":
        especie = "Certidão de procuração (segundo traslado)"
    else:
        especie = "Certidão em inteiro teor / segundo traslado de escritura"
    partes = "; ".join(f"{p['nome']} ({p['papel']})" for p in partes_para_assinar(ato) if p["nome"])
    folha = str(lav["folha_inicial"]) if lav["folha_inicial"] == lav["folha_final"] else f"{lav['folha_inicial']} a {lav['folha_final']}"
    dados = {"livro_ref": str(lav["volume"]), "folha_ref": folha, "natureza": catalogo.tipo(ato["tipo"]).nome.lower(),
             "requerente": entregue_a, "tipo_certidao": especie, "e_testamento": "Não", "partes_ato": partes,
             "anotacoes": "", "conteudo": lav["texto"] if tipo != "certidao" else (d_orig.get("descricao_imovel") or partes),
             "ato_origem_id": str(ato["id"])}
    novo = servicos.criar_ato(con, usuario, ato["protocolo_id"], "NOT-CERT", ip)
    con.execute("UPDATE atos SET dados = ? WHERE id = ?", (json.dumps(dados, ensure_ascii=False), novo))
    con.execute("INSERT INTO ato_eventos(ato_id, evento, detalhes, usuario_id, quando) VALUES (?,?,?,?,?)",
                (ato["id"], "traslado_pedido", f"{TIPOS_TRASLADO[tipo]} pedido por {entregue_a[:60]}: ato próprio nº {novo} (cobrança e selo próprios)",
                 usuario["id"], agora()))
    con.commit()
    return novo
