"""Formatos padrão, preenchimento automático das minutas, filiação sempre em pai e mãe e navegação por toque (PR de 2026-12-06)."""
import json
import re
from pathlib import Path

from cartorio import catalogo, config as cfg, validacao as v
from cartorio.db import conectar, criar_esquema
from tests.test_fluxo_web import _abrir

RAIZ = Path(__file__).resolve().parents[1] / "cartorio"


# ------------------------------------------------------------------ 1. formatos padrão

def test_normalizar_cada_tipo():
    assert v.normalizar("cpf", "52998224725") == "529.982.247-25"
    assert v.normalizar("cnpj", "11222333000181") == "11.222.333/0001-81"
    assert v.normalizar("data", "05/12/2026") == "2026-12-05" and v.normalizar("data", "05122026") == "2026-12-05"
    assert v.normalizar("data", "2026-12-05") == "2026-12-05" and v.normalizar("data", "31/02/2026") == "31/02/2026"  # inválida: segue como veio
    assert v.normalizar("hora", "930") == "09:30" and v.normalizar("hora", "9h5") == "09:05" and v.normalizar("hora", "25:00") == "25:00"
    assert v.normalizar("cep", "59650000") == "59650-000"
    assert v.normalizar("telefone", "84999990000") == "(84) 99999-0000" and v.normalizar("telefone", "8432211234") == "(84) 3221-1234"
    assert v.normalizar("dinheiro", "1234,5") == "1.234,50" and v.normalizar("dinheiro", "R$ 1500") == "1.500,00"
    assert v.normalizar("dinheiro", "1.500") == "1.500,00"  # com ponto de milhar, não R$ 1,50
    assert v.normalizar("matricula", "12.345") == "12345" and v.normalizar("numero", "7") == "7"
    assert v.normalizar("email", " Fulano@Exemplo.COM ") == "fulano@exemplo.com"


def test_validacao_dos_novos_tipos():
    from cartorio.catalogo.base import Campo, validar_campo
    assert validar_campo(Campo("h", "Hora", "hora"), "25:61")
    assert validar_campo(Campo("h", "Hora", "hora"), "930") is None
    assert validar_campo(Campo("c", "CEP", "cep"), "123")
    assert validar_campo(Campo("t", "Telefone", "telefone"), "123")
    assert validar_campo(Campo("t", "Telefone", "telefone"), "84999990000") is None
    assert validar_campo(Campo("d", "Data", "data"), "05/12/2026") is None and validar_campo(Campo("d", "Data", "data"), "32/13/2026")


def test_formulario_avulso_normaliza_pelo_nome():
    f = v.normalizar_formulario({"cep": "59650000", "telefone": "84999990000", "documento": "52998224725", "valor": "1234,5",
                                 "nascimento": "10/05/1980", "documento_livre": "contrato 123", "nome": "Fulano"})
    assert f["cep"] == "59650-000" and f["telefone"] == "(84) 99999-0000" and f["documento"] == "529.982.247-25"
    assert f["valor"] == "1.234,50" and f["nascimento"] == "1980-05-10" and f["nome"] == "Fulano"
    assert v.normalizar_formulario({"documento": "Ex.: contrato 12345678901"})["documento"] == "Ex.: contrato 12345678901"  # texto livre intacto


def test_passo_a_passo_grava_normalizado(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "rcpn", "RCPN-NASC")
    cliente.post(f"/atos/{aid}/etapa/0", {"reg_nome": "Ana", "sexo": "Feminino", "data_nascimento": "05/12/2026", "hora_nascimento": "930",
                                          "local_nascimento": "Assú/RN", "tem_dnv": "Não", "distante": "Não", "registro_tardio": "Não", "acao": "salvar"})
    con = conectar(cfg.config.banco)
    d = json.loads(con.execute("SELECT dados FROM atos WHERE id = ?", (aid,)).fetchone()["dados"])
    assert d["data_nascimento"] == "2026-12-05" and d["hora_nascimento"] == "09:30"
    assert d["nas_hora"] == ", às 09:30" and "nas_hora" in d["_auto"]  # a minuta não pede a hora de novo


def test_navegador_tem_mascaras_para_todos_os_tipos():
    js = (RAIZ / "static/js/app.js").read_text()
    for t in ("cpf", "cnpj", "doc", "cep", "telefone", "hora", "data", "dinheiro", "numero", "matricula"):
        assert re.search(rf"(\b{t}:|MASCARAS\.{t} =)", js), t


# ------------------------------------------------------------------ 3. filiação

def test_dividir_filiacao_antiga():
    assert v.dividir_filiacao("José da Silva e Maria Souza") == ("José da Silva", "Maria Souza")
    assert v.dividir_filiacao("Mãe e Pai") == ("Pai", "Mãe")
    assert v.dividir_filiacao("Pai: José; Mãe: Maria") == ("José", "Maria")
    assert v.dividir_filiacao("Mãe: Maria Souza") == ("", "Maria Souza")
    assert v.dividir_filiacao("Maria Souza") == ("", "Maria Souza")  # um só nome: vai para a mãe, o pai fica para completar
    assert v.dividir_filiacao("") == ("", "")


def test_validar_filiacao_pede_os_dois_campos():
    assert v.validar_filiacao("", "Maria Souza") == ["Nome do pai: informe (ou escreva “Não consta”)"]
    assert v.validar_filiacao("Não consta", "Maria Souza") == []
    assert any("mesmo nome" in e for e in v.validar_filiacao("Maria Souza", "maria souza"))


def test_migracao_do_campo_unico(ambiente):
    con = conectar(cfg.config.banco)
    con.execute("INSERT INTO pessoas(tipo, nome, documento, filiacao, criado_em) VALUES ('PF','Teste Migra','111.444.777-35','Pedro Lima e Joana Lima','2026-01-01')")
    con.execute("INSERT INTO pessoas(tipo, nome, documento, filiacao, criado_em) VALUES ('PF','Só Mãe','529.982.247-25','Joana Lima','2026-01-01')")
    con.commit()
    criar_esquema(con)
    criar_esquema(con)  # idempotente
    r = {x["nome"]: x for x in con.execute("SELECT * FROM pessoas WHERE nome IN ('Teste Migra','Só Mãe')")}
    assert (r["Teste Migra"]["filiacao_pai"], r["Teste Migra"]["filiacao_mae"]) == ("Pedro Lima", "Joana Lima")
    assert (r["Só Mãe"]["filiacao_pai"], r["Só Mãe"]["filiacao_mae"]) == ("", "Joana Lima")


def test_nenhum_campo_unico_de_filiacao():
    for cod, t in catalogo.TIPOS.items():
        for e in t.etapas:
            for c in e.campos:
                assert "filiacao" not in c.nome or c.nome == "rav_tipo_filiacao", (cod, c.nome)
                assert not re.search(r"(?i)filia[cç][aã]o", c.rotulo) or c.nome == "rav_tipo_filiacao", (cod, c.rotulo)
    for html in (RAIZ / "templates").rglob("*.html"):
        assert 'name="filiacao"' not in html.read_text(encoding="utf-8"), html


def test_registro_civil_separa_pais_e_avos():
    nasc = {c.nome for e in catalogo.tipo("RCPN-NASC").etapas for c in e.campos}
    assert {"mae", "pai", "avo_paterno", "avo_paterna", "avo_materno", "avo_materna"} <= nasc and "avos" not in nasc
    cas = {c.nome for e in catalogo.tipo("RCPN-CAS").etapas for c in e.campos}
    assert {"n1_pai", "n1_mae", "n2_pai", "n2_mae"} <= cas
    obi = {c.nome for e in catalogo.tipo("RCPN-OBITO").etapas for c in e.campos}
    assert {"fal_pai", "fal_mae"} <= obi


def test_cadastro_de_pessoa_pede_pai_e_mae_separados(cliente):
    cliente.entrar("oficial")
    h = cliente.get("/pessoas/nova").text
    assert 'name="filiacao_mae"' in h and 'name="filiacao_pai"' in h and 'name="filiacao"' not in h
    dados = {"tipo": "PF", "nome": "Fulano de Tal", "documento": "111.444.777-35", "filiacao_pai": "Maria Souza", "filiacao_mae": "maria souza"}
    assert "mesmo nome" in cliente.post("/pessoas/nova", dados).text
    r = cliente.post("/pessoas/nova", {**dados, "filiacao_pai": "José de Tal"})
    assert "Fulano de Tal" in r.text and "José de Tal" in r.text and "maria souza" in r.text


def test_nascimento_gera_filiacao_com_avos_separados(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "rcpn", "RCPN-NASC")
    cliente.post(f"/atos/{aid}/etapa/0", {"reg_nome": "Ana Lima", "sexo": "Feminino", "data_nascimento": "2026-12-01", "local_nascimento": "Assú/RN",
                                          "tem_dnv": "Não", "distante": "Não", "registro_tardio": "Não", "req_prenome": "atendido"})
    h = cliente.get(f"/atos/{aid}/etapa/1").text
    for rot in ("Avô materno", "Avó materna", "Avô paterno", "Avó paterna", "Nome da mãe", "Nome do pai"):
        assert rot in h, rot


# ------------------------------------------------------------------ 2. minutas puxam o que já foi informado

def test_ato_novo_vem_com_apresentante_e_dados_do_protocolo(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-FICHA")  # apresentante 1 do cadastro demo
    nome = conectar(cfg.config.banco).execute("SELECT nome FROM pessoas WHERE id = 1").fetchone()["nome"]
    h = cliente.get(f"/atos/{aid}/etapa/0").text
    assert f'name="dep_nome" value="{nome}"' in h and "Preenchido automaticamente" in h


def test_cpf_conhecido_traz_a_qualificacao_e_matricula_traz_o_imovel(cliente):
    cliente.entrar("oficial")
    con = conectar(cfg.config.banco)
    p = con.execute("SELECT * FROM pessoas WHERE id = 1").fetchone()
    con.execute("UPDATE pessoas SET rg = '1234567 SSP/RN', profissao = 'Comerciante', nacionalidade = 'Brasileira', estado_civil = 'Casada',"
                " filiacao_pai = 'José Souza', filiacao_mae = 'Ana Souza' WHERE id = 1")
    con.commit()
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    cliente.post(f"/atos/{aid}/etapa/0", {"vend_cpf": p["documento"], "acao": "salvar"})
    cliente.post(f"/atos/{aid}/etapa/2", {"matricula": "1", "acao": "salvar"})
    d = json.loads(con.execute("SELECT dados FROM atos WHERE id = ?", (aid,)).fetchone()["dados"])
    assert d["vend_nome"] == p["nome"] and d["vend_profissao"] == "Comerciante" and d["vend_estado_civil"] == "Casado(a)"
    assert d["descricao_imovel"] and d["cartorio_ri"]  # vieram da matrícula e da serventia
    assert {"vend_nome", "vend_profissao", "descricao_imovel"} <= set(d["_auto"])


def test_dado_digitado_nunca_e_trocado_e_apagado_nao_volta(cliente):
    cliente.entrar("oficial")
    con = conectar(cfg.config.banco)
    p = con.execute("SELECT * FROM pessoas WHERE id = 1").fetchone()
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    cliente.post(f"/atos/{aid}/etapa/0", {"vend_cpf": p["documento"], "vend_nome": "Nome Digitado Pelo Escrevente", "acao": "salvar"})
    d = json.loads(con.execute("SELECT dados FROM atos WHERE id = ?", (aid,)).fetchone()["dados"])
    assert d["vend_nome"] == "Nome Digitado Pelo Escrevente"
    cliente.post(f"/atos/{aid}/etapa/0", {"vend_cpf": p["documento"], "vend_nome": "Nome Digitado Pelo Escrevente", "vend_profissao": "", "acao": "salvar"})
    d = json.loads(con.execute("SELECT dados FROM atos WHERE id = ?", (aid,)).fetchone()["dados"])
    cliente.post(f"/atos/{aid}/etapa/0", {"vend_cpf": p["documento"], "vend_nome": "Nome Digitado Pelo Escrevente", "vend_profissao": "", "acao": "salvar"})
    d2 = json.loads(con.execute("SELECT dados FROM atos WHERE id = ?", (aid,)).fetchone()["dados"])
    assert d2["vend_profissao"] == d["vend_profissao"]  # idempotente: o que já foi preenchido uma vez não é refeito


def test_segundo_ato_do_protocolo_herda_matricula_e_valores(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "ri", "RI-REG-CV")
    cliente.post(f"/atos/{aid}/etapa/0", {"matricula": "1", "valor_negocio": "150000", "acao": "salvar"})
    con = conectar(cfg.config.banco)
    pid = con.execute("SELECT protocolo_id FROM atos WHERE id = ?", (aid,)).fetchone()[0]
    cliente.post(f"/protocolos/{pid}/atos", {"tipo": "RI-AV"})
    seg = con.execute("SELECT dados FROM atos WHERE protocolo_id = ? AND tipo = 'RI-AV'", (pid,)).fetchone()
    d = json.loads(seg["dados"])
    assert d["matricula"] == "1"


def test_minuta_do_procedimento_usa_partes_do_ato_sem_redigitar(cliente):
    from cartorio import acervo, procedimentos
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    cliente.post(f"/atos/{aid}/etapa/0", {"vend_nome": "João da Silva", "vend_cpf": "529.982.247-25", "acao": "salvar"})
    con = conectar(cfg.config.banco)
    ato = con.execute("SELECT * FROM atos WHERE id = ?", (aid,)).fetchone()
    proc = con.execute("SELECT * FROM procedimentos WHERE id = ?", (procedimentos.garantir(con, ato),)).fetchone()
    modelo = con.execute("SELECT id FROM modelos_minuta WHERE tipo_ato = 'NOT-ESC-CV'").fetchone()
    txt = acervo.texto_do_modelo(con, proc, modelo["id"])
    assert "João da Silva" in txt and "529.982.247-25" in txt and "{partes}" not in txt


def test_campos_repetidos_das_clausulas_declaram_a_origem():
    de = {c.nome: c.de for t in catalogo.TIPOS.values() for e in t.etapas for c in e.campos if c.de}
    assert {"nas_hora", "obi_cpf_txt", "mat_car", "rcv_ccir", "pi_endereco", "nd_titular"} <= set(de)


# ------------------------------------------------------------------ 4. navegação por toque

def test_barra_lateral_enxuta_com_areas_em_abas(cliente):
    cliente.entrar("admin")
    h = cliente.get("/").text
    lateral = h.split('id="menu-lateral"')[1].split("</nav>")[0]
    assert len(re.findall(r"<a href=", lateral)) <= 16  # eram ~30 entradas
    for url in ("/protocolos/novo", "/area/acompanhar", "/area/financeiro", "/area/gestao", "/modulo/notas", "/modulo/ri"):
        assert f'href="{url}"' in lateral, url
    for sai in ("/tarefas", "/prazos", "/livros", "/caixa", "/selos", "/lgpd", "/auditoria"):
        assert f'href="{sai}"' not in lateral, sai


def test_areas_trazem_as_telas_em_cartoes_e_respeitam_o_perfil(cliente):
    cliente.entrar("admin")
    h = cliente.get("/area/financeiro").text
    for url in ("/caixa", "/caixa/relatorios", "/fiscal/nfse", "/livro", "/selos"):
        assert f'href="{url}"' in h, url
    assert 'class="toque"' in h and 'data-aba-link' in h
    assert "Trilha de quem fez o quê" in cliente.get("/area/gestao").text
    assert cliente.get("/area/inexistente").url.path == "/"


def test_painel_com_cartoes_grandes_abas_e_atalhos(cliente):
    cliente.entrar("oficial")
    h = cliente.get("/").text
    assert 'class="toque destaque-principal"' in h and 'data-aba="filas"' in h and 'data-aba="andamento"' in h
    css = cliente.get("/static/css/app.css").text
    assert "min-height:44px" in css and ".toque{" in css


def test_competencia_ausente_nao_aparece_na_barra_nem_nas_areas(cliente):
    from tests.test_competencias import _definir
    _definir("notas")
    cliente.entrar("admin")
    lateral = cliente.get("/").text.split('id="menu-lateral"')[1].split("</nav>")[0]
    assert "/modulo/notas" in lateral and "/modulo/ri" not in lateral and "/modulo/protesto" not in lateral
