"""Vínculos entre atos: números e datas que a lei manda o sistema gerar ou herdar, nunca digitar livremente.

Relatório de chefia (06/12/2026), achados N1, N4, N5, N6 e N7 e seção 4:
- a data da protocolização do título de protesto é a data do sistema (Lei 9.492/1997, arts. 5º e 12) e não é editável;
- lavratura, pagamento, desistência e cancelamento do protesto escolhem o título apontado e herdam seus dados;
- registro e averbação no RI só citam prenotação existente, selada e vigente (LRP arts. 182, 186 e 205), de matrícula existente,
  e o registro de compra e venda só vale se o transmitente é o titular inscrito (LRP arts. 195 e 237);
- a validação ocorre no passo a passo e na conferência, não apenas na selagem.
"""
from __future__ import annotations

import json
from datetime import date

from . import validacao as v
from .db import todos, um

PROTESTO_DERIVADOS = ("PROT-LAV", "PROT-PAGO", "PROT-RET", "PROT-CANC")
# campos do título que o apontamento fixa e os atos seguintes herdam (não editáveis)
HERDADOS = {
    "PROT-LAV": ("especie", "numero_titulo", "valor_titulo", "vencimento", "credor", "credor_doc", "devedor_nome", "devedor_doc",
                 "devedor_endereco", "data_protocolo"),
    "PROT-PAGO": ("credor", "devedor_nome"),
    "PROT-RET": ("credor",),
    "PROT-CANC": ("devedor_nome", "devedor_doc", "credor_doc", "credor"),
}
FINAIS = ("PROT-LAV", "PROT-PAGO", "PROT-RET")


def automaticos(codigo: str) -> tuple[str, ...]:
    """Campos preenchidos pelo sistema para o tipo de ato (a tela mostra, mas não aceita digitação)."""
    base = HERDADOS.get(codigo, ())
    if codigo == "PROT-CANC":
        base += ("livro_ref",)
    if codigo == "PROT-APONT":
        base = ("data_protocolo",)
    from . import catalogo
    t = catalogo.tipo(codigo)
    if t and t.referencia == ("RI-PREN", "prenotacao"):
        base += ("prenotacao",)  # gerada pelo sistema na etapa 1 do fluxo
    return base


def _dados(r) -> dict:
    return json.loads(r["dados"] or "{}")


def apontamento(con, numero) -> object | None:
    n = str(numero or "").strip()
    if not n:
        return None
    return um(con, "SELECT * FROM atos WHERE tipo = 'PROT-APONT' AND numero_ato = ? AND situacao = 'selado' ORDER BY id DESC LIMIT 1", n)


def _ato_final(con, numero: str, tipos=FINAIS, excluir_id: int | None = None):
    marcas = ",".join("?" * len(tipos))
    for r in todos(con, f"SELECT * FROM atos WHERE tipo IN ({marcas}) AND situacao = 'selado' AND id != ?", *tipos, excluir_id or 0):
        if str(_dados(r).get("protocolo_titulo") or "").strip() == numero:
            return r
    return None


def prazo_apontamento(con, apont) -> date | None:
    """Último dia do prazo de 3 dias úteis (Lei 9.492/1997, art. 12), contado da protocolização gravada pelo sistema."""
    from .servicos import feriados_extras
    dp = v.ler_data(_dados(apont).get("data_protocolo", "")) or (date.fromisoformat(apont["concluido_em"][:10]) if apont["concluido_em"] else None)
    return v.somar_dias_uteis(dp, 3, feriados_extras(con)) if dp else None


def herdar(con, codigo: str, dados: dict) -> None:
    """Grava em `dados` os campos herdados do apontamento (substitui o que foi digitado)."""
    if codigo == "PROT-APONT":
        dados["data_protocolo"] = date.today().isoformat()
        return
    if codigo not in PROTESTO_DERIVADOS:
        return
    ap = apontamento(con, dados.get("protocolo_titulo"))
    if not ap:
        return
    da = _dados(ap)
    for c in HERDADOS[codigo]:
        if da.get(c) not in (None, ""):
            dados[c] = da[c]
    if codigo == "PROT-CANC":
        lav = _ato_final(con, str(dados["protocolo_titulo"]).strip(), ("PROT-LAV",))
        if lav:
            dados["livro_ref"] = f"Livro {lav['livro']}, folha {lav['folha']}, nº {lav['numero_ato']}"


def erros(con, codigo: str, dados: dict, ato_id: int | None = None) -> list[tuple[str, str]]:
    """[(campo, mensagem)] dos vínculos inválidos. Vazio quando tudo confere."""
    if codigo in PROTESTO_DERIVADOS:
        return _erros_protesto(con, codigo, dados, ato_id)
    if codigo in ("RI-REG-CV", "RI-AV", "RI-REG-OUT"):
        return _erros_ri(con, codigo, dados, ato_id)
    if codigo == "RI-NOTA":
        return _erros_prenotacao(con, dados, ato_id, exigir_vigente=False)
    if codigo == "RI-MAT":
        return _erros_matricula_nova(dados)
    return []


def _erros_protesto(con, codigo: str, dados: dict, ato_id: int | None) -> list[tuple[str, str]]:
    num = str(dados.get("protocolo_titulo") or "").strip()
    if not num:
        return []
    ap = apontamento(con, num)
    if not ap:
        return [("protocolo_titulo", f"Protocolo nº {num}: não há título apontado e selado com esse número. Escolha o título na lista de apontamentos.")]
    out: list[tuple[str, str]] = []
    final = _ato_final(con, num, FINAIS, ato_id)
    if codigo in FINAIS and final:
        quem = {"PROT-LAV": "protestado", "PROT-PAGO": "pago", "PROT-RET": "retirado"}[final["tipo"]]
        out.append(("protocolo_titulo", f"O título do protocolo nº {num} já foi {quem} (ato nº {final['numero_ato']}): não pode receber novo ato final."))
    if codigo == "PROT-CANC":
        if not _ato_final(con, num, ("PROT-LAV",)):
            out.append(("protocolo_titulo", f"O título do protocolo nº {num} não está protestado: só se cancela protesto lavrado."))
        elif _ato_final(con, num, ("PROT-CANC",), ato_id):
            out.append(("protocolo_titulo", f"O protesto do protocolo nº {num} já foi cancelado."))
    if codigo == "PROT-LAV":
        limite = prazo_apontamento(con, ap)
        if limite and date.today() <= limite:
            out.append(("data_protocolo", f"O prazo de 3 dias úteis do protocolo nº {num} termina em {limite.strftime('%d/%m/%Y')} (art. 12): aguarde para lavrar."))
        dp = v.ler_data(dados.get("data_protocolo", ""))
        di = v.ler_data(dados.get("data_intimacao", ""))
        if di and dp and di < dp:
            out.append(("data_intimacao", "A intimação não pode ser anterior à protocolização do título (art. 14)."))
        if di and di > date.today():
            out.append(("data_intimacao", "A data da intimação não pode ser futura."))
    if codigo in ("PROT-PAGO", "PROT-RET") and final is None:
        pass
    return out


def _digitos(s: str) -> str:
    return "".join(ch for ch in str(s or "") if ch.isdigit())


def _erros_prenotacao(con, dados: dict, ato_id: int | None, exigir_vigente: bool = True) -> list[tuple[str, str]]:
    num = str(dados.get("prenotacao") or "").strip()
    if not num:
        return []
    from .servicos import prazos_ri
    pren = um(con, "SELECT * FROM atos WHERE tipo = 'RI-PREN' AND numero_ato = ? AND situacao = 'selado' ORDER BY id DESC LIMIT 1", num)
    if not pren:
        return [("prenotacao", f"Prenotação nº {num}: não existe prenotação selada com esse número. Escolha uma prenotação do Livro 1.")]
    out = []
    pz = prazos_ri(pren, con)
    if exigir_vigente and pz and date.today() > pz["eficacia"]:
        out.append(("prenotacao", f"A prenotação nº {num} perdeu a eficácia em {pz['eficacia'].strftime('%d/%m/%Y')} (LRP, art. 205)."))
    return out


def _titular_ok(proprietarios: str, cpf_transmitente: str) -> bool | None:
    prop = _digitos(proprietarios)
    doc = _digitos(cpf_transmitente)
    if not doc:
        return None
    return doc in prop


def _erros_ri(con, codigo: str, dados: dict, ato_id: int | None) -> list[tuple[str, str]]:
    out = _erros_prenotacao(con, dados, ato_id)
    num = str(dados.get("prenotacao") or "").strip()
    if num and codigo == "RI-REG-CV" and not out:
        for r in todos(con, "SELECT * FROM atos WHERE tipo = 'RI-REG-CV' AND situacao = 'selado' AND id != ?", ato_id or 0):
            # RI-04: uma prenotação pode gerar vários registros (várias escrituras/herdeiros); só repetir a mesma matrícula é recusado
            if str(_dados(r).get("prenotacao") or "").strip() == num and _digitos(_dados(r).get("matricula")) == _digitos(dados.get("matricula")):
                out.append(("prenotacao", f"A prenotação nº {num} já gerou o registro nº {r['numero_ato']} na matrícula {_dados(r).get('matricula')}."))
                break
    mat_num = _digitos(dados.get("matricula"))
    if mat_num:
        mat = um(con, "SELECT * FROM matriculas WHERE numero = ?", int(mat_num))
        if not mat:
            out.append(("matricula", f"Matrícula nº {mat_num} não cadastrada. Abra a matrícula ou importe-a do acervo antes de registrar."))
        elif codigo == "RI-REG-CV" and dados.get("trans_cpf"):
            ok = _titular_ok(mat["proprietarios"], dados["trans_cpf"])
            if not _digitos(mat["proprietarios"]):
                out.append(("trans_cpf", f"A matrícula nº {mat_num} não tem CPF/CNPJ do proprietário cadastrado: complete a matrícula antes de verificar a continuidade."))
            elif ok is False:
                out.append(("trans_cpf", f"Quebra de continuidade (LRP, arts. 195 e 237): o transmitente não é o titular inscrito na matrícula nº {mat_num} ({mat['proprietarios']})."))
    return out


def _erros_matricula_nova(dados: dict) -> list[tuple[str, str]]:
    out = []
    desc = (dados.get("descricao_imovel") or "").strip()
    if desc and (len(desc) < 30 or not any(ch.isdigit() for ch in desc)):
        out.append(("descricao_imovel", "Descrição do imóvel insuficiente (LRP, art. 176, §1º, II, 3): informe localização, medidas, confrontações e área."))
    prop = dados.get("proprietarios") or ""
    if prop.strip():
        import re
        docs = re.findall(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}|\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", prop)
        if not any(v.cpf_valido(d) or v.cnpj_valido(d) for d in docs):
            out.append(("proprietarios", "Informe o nome e o CPF ou CNPJ válido de cada proprietário (LRP, art. 176, §1º, II, 4)."))
    return out
