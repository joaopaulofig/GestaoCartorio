"""Notas: importação do cadastro no assistente, livro de notas (folhas), traslados e documentos do protocolo."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .. import catalogo, notas, preenchimento, servicos
from .. import validacao as v
from ..db import todos, um
from ..web import con_de, exigir, form_de, ip_de, pagina, voltar

router = APIRouter()


@router.get("/api/pessoas/{pid}/campos")
def pessoa_campos(request: Request, pid: int):
    con = con_de(request)
    exigir(request, "ato.editar")
    p = um(con, "SELECT * FROM pessoas WHERE id = ? AND anonimizada = 0", pid)
    if not p:
        return JSONResponse({"erro": "Pessoa não encontrada"}, status_code=404)
    rot = {"nome": "nome", "cpf": "CPF", "rg": "identidade", "nacionalidade": "nacionalidade", "estado_civil": "estado civil",
           "profissao": "profissão", "endereco": "endereço"}
    faltando = [rot[k] for k, val in notas.pessoa_para_campos(p).items() if not val]
    return JSONResponse({"campos": notas.pessoa_para_campos(p), "faltando": faltando})


@router.get("/api/pessoas-por-documento")
def pessoa_por_documento(request: Request):
    """CPF/CNPJ digitado no passo a passo: devolve a qualificação do cadastro para preencher os campos vazios da parte."""
    con = con_de(request)
    exigir(request, "ato.editar")
    doc = (request.query_params.get("doc") or "").strip()
    if not (v.cpf_valido(doc) or v.cnpj_valido(doc)):
        return JSONResponse({"campos": None})
    p = um(con, "SELECT * FROM pessoas WHERE documento = ? AND anonimizada = 0", v.formatar_documento(doc))
    return JSONResponse({"campos": preenchimento.campos_da_pessoa(p) if p else None})


@router.get("/api/matriculas")
def matriculas_buscar(request: Request):
    con = con_de(request)
    exigir(request, "ato.editar")
    q = (request.query_params.get("q") or "").strip()
    if not q:
        return JSONResponse([])
    dig = v.so_digitos(q)
    if dig and dig == q:
        rows = todos(con, "SELECT * FROM matriculas WHERE CAST(numero AS TEXT) LIKE ? ORDER BY numero LIMIT 10", f"{dig}%")
    else:
        rows = todos(con, "SELECT * FROM matriculas WHERE descricao_imovel LIKE ? OR proprietarios LIKE ? ORDER BY numero LIMIT 10", f"%{q}%", f"%{q}%")
    return JSONResponse([{"numero": r["numero"], "resumo": r["descricao_imovel"][:90], "situacao": r["situacao"],
                          "campos": notas.matricula_para_campos(con, r)} for r in rows])


def _ato(request, aid):
    con = con_de(request)
    a = servicos.ler_ato(con, aid)
    if not a or not notas.aplica(a["tipo"]):
        return con, None, None
    u = exigir(request, "protocolo.ver", a["atribuicao"])
    return con, u, a


@router.get("/notas/atos/{aid}/livro")
def folhas_livro(request: Request, aid: int):
    con, u, a = _ato(request, aid)
    lav = notas.lavratura(con, aid) if a else None
    if not lav:
        return voltar(f"/atos/{aid}/revisao", erro="O ato ainda não foi lavrado no livro.")
    t = catalogo.tipo(a["tipo"])
    selos_ = todos(con, "SELECT * FROM selos WHERE ato_id = ? ORDER BY ordem, id", aid)
    return pagina(request, "notas/folhas.html", a=a, t=t, lav=lav, paginas=notas.paginar(lav["texto"], lav["folha_inicial"], lav["folha_final"]),
                  partes=notas.partes_para_assinar(a), selos=selos_, p=um(con, "SELECT * FROM protocolos WHERE id = ?", a["protocolo_id"]))


@router.post("/notas/atos/{aid}/traslado")
async def traslado_emitir(request: Request, aid: int):
    con = con_de(request)
    u = exigir(request, "ato.editar")
    f = await form_de(request)
    try:
        tid = notas.emitir_traslado(con, u, aid, f.get("tipo", ""), f.get("entregue_a", ""), ip_de(request))
    except notas.PedirCertidao as pc:
        return voltar(f"/atos/{pc.ato_id}/etapa/0", ok="O 2º traslado/certidão é cobrado pela Tabela TJRN e recebe selo próprio: "
                      "confira os dados já preenchidos, informe o CPF do requerente e siga para a conferência e o caixa.")
    except ValueError as e:
        return voltar(f"/atos/{aid}/revisao", erro=str(e))
    return voltar(f"/notas/traslados/{tid}", ok="Traslado emitido e registrado.")


@router.get("/notas/traslados/{tid}")
def traslado_ver(request: Request, tid: int):
    con = con_de(request)
    tr = um(con, "SELECT * FROM notas_traslados WHERE id = ?", tid)
    if not tr:
        return voltar("/notas/livro", erro="Traslado não encontrado.")
    con, u, a = _ato(request, tr["ato_id"])
    lav = notas.lavratura(con, a["id"])
    integro = notas.hashlib.sha256(lav["texto"].encode("utf-8")).hexdigest() == tr["sha256_texto"]
    return pagina(request, "notas/traslado.html", tr=tr, a=a, t=catalogo.tipo(a["tipo"]), lav=lav, integro=integro,
                  TIPOS=notas.TIPOS_TRASLADO, selos=todos(con, "SELECT * FROM selos WHERE ato_id = ? ORDER BY ordem, id", a["id"]),
                  p=um(con, "SELECT * FROM protocolos WHERE id = ?", a["protocolo_id"]),
                  emissor=um(con, "SELECT nome FROM usuarios WHERE id = ?", tr["usuario_id"]))


@router.get("/notas/livro")
def livro_indice(request: Request):
    con = con_de(request)
    exigir(request, "protocolo.ver", "notas")
    chave = request.query_params.get("livro") or None
    return pagina(request, "notas/livro.html", lavraturas=notas.livro_indice(con, chave), chave=chave,
                  LIVROS={"NOT-LIVRO-NOTAS": "Livro de Notas (escrituras)", "NOT-LIVRO-PROC": "Livro de Procurações"},
                  nome_tipo=lambda c: catalogo.tipo(c).nome)
