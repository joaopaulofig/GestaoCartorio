"""Escrituras e procurações: importação do cadastro, verificação da minuta, lavratura com folhas, livro e traslados."""
import re

from tests.test_fluxo_web import _abrir, _preencher_tudo, _qualificar


def test_api_importacao(cliente):
    cliente.entrar("oficial")
    p = cliente.get("/api/pessoas?q=Maria").json()[0]
    j = cliente.get(f"/api/pessoas/{p['id']}/campos").json()
    assert j["campos"]["nome"] == "Maria Souza" and "cpf" in j["campos"]
    m = cliente.get("/api/matriculas?q=1").json()
    assert m and "descricao_imovel" in m[0]["campos"]
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    assert "Importar do cadastro de pessoas" in cliente.get(f"/atos/{aid}/etapa/0").text


def test_verificacao_localiza_erros(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-PROC")
    _preencher_tudo(cliente, aid, "NOT-PROC", {1: {"oud_cpf": "529.982.247-25"}, 2: {"poderes": "vender"}})
    r = cliente.get(f"/atos/{aid}/revisao")
    assert "mesmo CPF" in r.text and "Poderes outorgados descritos de forma insuficiente" in r.text
    _qualificar(cliente, aid)
    r = cliente.post(f"/atos/{aid}/enviar")
    assert "Verificação da minuta encontrou erros" in r.text


def test_sem_documento_digitalizado_bloqueia(cliente, monkeypatch):
    import tests.test_fluxo_web as f
    monkeypatch.setattr(f, "digitalizar", lambda *a: None)
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-PROC")
    f._preencher_tudo(cliente, aid, "NOT-PROC")
    assert "Digitalize o documento de identificação do(a) outorgante" in cliente.get(f"/atos/{aid}/revisao").text


def _pagar_e_selar(c, aid):
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    cob = con.execute("SELECT * FROM cobrancas WHERE ato_id = ?", (aid,)).fetchone()
    con.close()
    c.post("/caixa/abrir", {"saldo_inicial": "0,00"})
    valor = f"{cob['valor'] // 100},{cob['valor'] % 100:02d}"
    c.post("/caixa/receber", {"protocolo_id": str(cob["protocolo_id"]), "valor": valor, "meio": "pix", "comprovante": "E2E123"})
    return c.post(f"/atos/{aid}/selar", {"leitura": "1"})


def test_lavratura_livro_e_traslado(cliente):
    cliente.entrar("oficial")
    longo = "Cláusula especial de teste. " * 200  # força mais de uma folha
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    _preencher_tudo(cliente, aid, "NOT-ESC-CV", {3: {"pld_suspeita": "Não", "valor_venal": "", "modalidade": "Presencial"}, 4: {"clausulas": longo}})
    _qualificar(cliente, aid)
    assert "Enviado para conferência" in cliente.post(f"/atos/{aid}/enviar").text
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    r = _pagar_e_selar(cliente, aid)
    assert "Ato selado" in r.text and "Lavratura no livro" in r.text
    m = re.search(r"Livro de Notas nº (\d+), folhas (\d+) a (\d+)", r.text)
    assert m and int(m.group(3)) > int(m.group(2))
    r = cliente.get(f"/notas/atos/{aid}/livro")
    assert r.text.count("folha-livro") == int(m.group(3)) - int(m.group(2)) + 1 and "COMPRADOR" in r.text and "continua na folha" in r.text
    r = cliente.post(f"/notas/atos/{aid}/traslado", {"tipo": "primeiro", "entregue_a": "Maria Souza"})
    assert "PRIMEIRO TRASLADO" in r.text.upper() and "reprodução fiel" in r.text
    r = cliente.post(f"/notas/atos/{aid}/traslado", {"tipo": "primeiro", "entregue_a": "Maria Souza"})
    assert "já foi emitido" in r.text
    r = cliente.post(f"/notas/atos/{aid}/traslado", {"tipo": "segundo", "entregue_a": "João da Silva"})
    assert "cobrado pela Tabela TJRN" in r.text and "Certidão / traslado de ato notarial" in r.text
    r = cliente.get("/notas/livro")
    assert "Escritura pública de compra e venda" in r.text
    # protocolo guarda os documentos digitalizados
    pid = re.search(r'href="/protocolos/(\d+)"', cliente.get(f"/atos/{aid}/revisao").text).group(1)
    r = cliente.get(f"/protocolos/{pid}")
    assert "Documentos digitalizados do protocolo" in r.text and r.text.count("doc.pdf") >= 3
    # o texto lavrado não se altera
    from cartorio.config import config
    from cartorio.db import conectar
    import pytest, sqlite3
    con = conectar(config.banco)
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE notas_lavraturas SET texto = 'x' WHERE ato_id = ?", (aid,))
    con.close()


def test_procuracao_no_livro_de_procuracoes(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-PROC")
    _preencher_tudo(cliente, aid, "NOT-PROC", {2: {"pld_suspeita": "Não", "em_causa_propria": "Não", "finalidade": "Ad judicia"}})
    _qualificar(cliente, aid)
    assert "Enviado para conferência" in cliente.post(f"/atos/{aid}/enviar").text
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    r = _pagar_e_selar(cliente, aid)
    assert "Livro de Procurações nº 1, folha 1" in r.text


def test_redacao_valores_genero_pontuacao():
    from cartorio import notas
    assert notas.valor_por_extenso("350000,00") == "350.000,00 (trezentos e cinquenta mil reais)"
    assert notas.valor_por_extenso("1500,50") == "1.500,50 (mil e quinhentos reais e cinquenta centavos)"
    d = notas.redigir({"vend_genero": "Feminino", "vend_estado_civil": "Solteiro(a)", "comp_genero": "Masculino",
                       "comp_estado_civil": "Casado(a)", "descricao_imovel": "Casa com 80 m².", "valor_negocio": "350000,00"})
    assert d["vend_estado_civil"] == "solteira" and d["vendedor_rotulo"] == "VENDEDORA"
    assert d["comp_estado_civil"] == "casado" and d["comprador_rotulo"] == "COMPRADOR"
    assert d["descricao_imovel"] == "Casa com 80 m²"
    assert notas._limpar_pontuacao("80 m²., matrícula") == "80 m², matrícula"


def test_selar_escritura_exige_leitura_e_segregacao(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    _preencher_tudo(cliente, aid, "NOT-ESC-CV", {3: {"pld_suspeita": "Não", "valor_venal": "", "modalidade": "Presencial"}})
    r = cliente.get(f"/atos/{aid}/revisao")
    assert "Abrir a guia de qualificação" in r.text
    assert "Ato lido às partes" not in cliente.get(f"/atos/{aid}/etapa/4").text
    _qualificar(cliente, aid)
    assert "Abrir a guia de qualificação" not in cliente.get(f"/atos/{aid}/revisao").text
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    pid = con.execute("SELECT id FROM procedimentos WHERE ato_id = ?", (aid,)).fetchone()["id"]
    con.close()
    assert "positiva" in cliente.get(f"/procedimentos/{pid}").text
    assert "Enviado para conferência" in cliente.post(f"/atos/{aid}/enviar").text
    # segregação ligada: quem redigiu não confere
    con = conectar(config.banco)
    con.execute("UPDATE serventia SET par_segregacao_funcoes = 'conferencia' WHERE id = 1")
    con.commit()
    con.close()
    assert "Segregação de funções ativa" in cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"}).text
    con = conectar(config.banco)
    con.execute("UPDATE serventia SET par_segregacao_funcoes = 'desligada' WHERE id = 1")
    con.commit()
    con.close()
    cliente.post(f"/atos/{aid}/conferir", {"confirmo": "1"})
    _pagar_sem_selar(cliente, aid)
    assert "lido às partes" in cliente.post(f"/atos/{aid}/selar").text
    r = cliente.post(f"/atos/{aid}/selar", {"leitura": "1"})
    assert "Ato selado" in r.text


def _pagar_sem_selar(c, aid):
    from cartorio.config import config
    from cartorio.db import conectar
    con = conectar(config.banco)
    cob = con.execute("SELECT * FROM cobrancas WHERE ato_id = ?", (aid,)).fetchone()
    con.close()
    c.post("/caixa/abrir", {"saldo_inicial": "0,00"})
    valor = f"{cob['valor'] // 100},{cob['valor'] % 100:02d}"
    c.post("/caixa/receber", {"protocolo_id": str(cob["protocolo_id"]), "valor": valor, "meio": "pix", "comprovante": "E2E124"})


def test_matricula_com_ponto_e_contagem_requisitos(cliente):
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-ESC-CV")
    _preencher_tudo(cliente, aid, "NOT-ESC-CV")
    r = cliente.get(f"/atos/{aid}/etapa/2")
    assert "4 requisito(s)" in r.text and "7 requisito(s)" not in r.text


def test_procuracao_gera_clausula_por_poder():
    from cartorio.catalogo import notas as cat
    d = {"pod_vender": "Sim", "pod_vender_imovel": "Casa na Rua A, 10, Natal/RN", "pod_vender_matricula": "123",
         "pod_vender_ri": "2º Ofício de Natal", "pod_veiculo": "Sim", "pod_veiculo_descricao": "Fiat Uno 2015",
         "pod_veiculo_placa": "ABC1D23", "pod_veiculo_renavam": "12345678901", "pod_bancario": "Não", "poderes": "Assinar o que for preciso."}
    txt = cat.clausulas_poderes(d)
    assert txt.startswith("1) com poderes especiais e expressos") and "matrícula nº 123 do 2º Ofício de Natal" in txt
    assert "pelo preço e condições que ajustar" in txt and "2) vender, ceder ou transferir o veículo Fiat Uno 2015, placa ABC1D23" in txt
    assert "3) Assinar o que for preciso." in txt and "movimentar" not in txt
    assert "________" in cat.clausulas_poderes({"pod_bancario": "Sim"})  # poder marcado sem os dados: a verificação acusa
    assert cat.clausulas_poderes({}) == ""


def test_doacao_cláusulas_e_minuta(cliente):
    from cartorio import notas
    from cartorio.catalogo import notas as cat
    txt = cat.clausulas_doacao({"doacao_adiantamento": "Sim", "doacao_reserva_usufruto": "Sim", "doacao_inalienabilidade": "Sim",
                                "doacao_justa_causa": "proteção do patrimônio familiar"})
    assert "adiantamento da legítima" in txt and "usufruto vitalício" in txt and "art. 1.848" in txt
    assert "dispensa de colação" in cat.clausulas_doacao({"doacao_adiantamento": "Não"})
    d = notas.redigir({"vend_genero": "Feminino", "comp_genero": "Masculino", "doacao_adiantamento": "Não"}, "NOT-ESC-DOA")
    assert d["doador_rotulo"] == "DOADORA" and d["donatario_rotulo"] == "DONATÁRIO"
    cliente.entrar("oficial")
    aid = _abrir(cliente, "notas", "NOT-ESC-DOA")
    _preencher_tudo(cliente, aid, "NOT-ESC-DOA", {3: {"pld_suspeita": "Não", "valor_venal": "", "modalidade": "Presencial",
                                                      "doacao_reserva_usufruto": "Sim"}})
    r = cliente.get(f"/atos/{aid}/revisao")
    assert "ESCRITURA PÚBLICA DE DOAÇÃO" in r.text and "usufruto vitalício" in r.text and "forma e os meios de pagamento" not in r.text
