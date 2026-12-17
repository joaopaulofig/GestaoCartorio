"""Balcão de firmas e autenticações: do cliente às etiquetas com selo."""
import json
import re

from cartorio.config import config
from cartorio.db import conectar, todos, um
from cartorio.integracoes import siex

SELO = r"RN\d{4}[01]\d{13}[A-Z]{3}"


def _cpf(base: int) -> str:
    n = [int(c) for c in f"{base:09d}"]
    for _ in range(2):
        s = sum(d * p for d, p in zip(n, range(len(n) + 1, 1, -1)))
        n.append(0 if s % 11 < 2 else 11 - s % 11)
    d = "".join(map(str, n))
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def _atendimento(cliente, cpf="123.456.789-09"):
    r = cliente.get(f"/balcao?q={cpf}")
    assert "Nenhum cliente encontrado" in r.text and "Cadastrar novo cliente" in r.text
    r = cliente.get(f"/balcao/cliente?q={cpf}")
    assert cpf in r.text
    # sem os dados da nota fiscal não abre
    r = cliente.post("/balcao/cliente", {"tipo": "PF", "documento": cpf, "nome": "Cliente Balcão"})
    assert r.status_code == 422 and "Informe: CEP" in r.text and "Informe: Bairro" in r.text
    r = cliente.post("/balcao/cliente", {"tipo": "PF", "documento": cpf, "nome": "Cliente Balcão", "cep": "59000000", "logradouro": "Rua A",
                                         "numero_end": "10", "bairro": "Centro", "municipio": "Natal", "uf": "RN"})
    assert "Atendimento aberto" in r.text, r.text[-800:]
    aid = int(re.search(r"/balcao/(\d+)", str(r.url)).group(1))
    # o mesmo cliente agora é encontrado pelo nome, com os dados puxados do cadastro
    r = cliente.get("/balcao?q=Cliente Bal")
    assert "Iniciar atendimento" in r.text
    return aid


def _pessoa(cliente, aid, nome, cpf):
    """Consulta o cadastro na prévia e inclui a pessoa pelo CPF (não encontrada)."""
    r = cliente.get(f"/balcao/{aid}?sq={cpf}")
    assert "Ninguém encontrado" in r.text
    r = cliente.post(f"/balcao/{aid}/signatario", {"nome": nome, "documento": cpf})
    assert "Pessoa incluída" in r.text and "sem cartão: conta como abertura de firma" in r.text


def _cartao(cliente, aid, nome, cpf, especie="semelhanca"):
    con = conectar(config.banco)
    pid = um(con, "SELECT id FROM pessoas WHERE documento = ?", cpf)["id"]
    r = cliente.get(f"/balcao/{aid}/cartao/novo?pessoa_id={pid}")
    assert nome in r.text
    dados = {"nome": nome, "documento": cpf, "nascimento": "1980-05-10", "estado_civil": "Casado(a)", "filiacao_pai": "José da Silva", "filiacao_mae": "Maria da Silva",
             "nacionalidade": "Brasileira", "profissao": "Comerciante", "doc_tipo": "RG", "rg": "123456", "rg_orgao": "SSP/RN",
             "rg_emissao": "2010-01-01", "logradouro": "Rua B, 20", "municipio": "Natal", "uf": "RN"}
    dados["pessoa_id"] = str(pid)
    foto = {"foto": ("foto.jpg", b"\xff\xd8\xff foto", "image/jpeg")}
    r = cliente.post(f"/balcao/{aid}/cartao/novo", dados, files=foto)
    assert r.status_code == 422 and "Requisitos do cartão pendentes" in r.text
    ok = {**dados, "req_doc_original": "1", "req_duas_assinaturas": "1", "req_dados_conferidos": "1"}
    r = cliente.post(f"/balcao/{aid}/cartao/novo", ok)
    assert r.status_code == 422 and "foto da pessoa é obrigatória" in r.text
    r = cliente.post(f"/balcao/{aid}/cartao/novo", ok, files=foto)
    assert "Gerar cartão para imprimir" in r.text, r.text[-800:]
    con = conectar(config.banco)
    c = um(con, "SELECT c.id, c.situacao FROM cartoes_autografo c JOIN pessoas p ON p.id = c.pessoa_id WHERE p.documento = ?", cpf)
    assert c["situacao"] == "aguardando_assinatura"
    # sem o digitalizado o cartão não vale, não vincula firma, não encerra e não gera selo
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": pid, "especie": especie, "confronto": "1"})
    assert "não foi assinado e digitalizado" in r.text, re.findall(r"aviso[^<]*<[^>]*>[^<]*", r.text)[:3]
    r = cliente.post(f"/balcao/cartoes/{c['id']}/digitalizar", {})
    assert "digitalização do cartão assinado é obrigatória" in r.text
    r = cliente.post(f"/balcao/{aid}/encerrar", {})
    assert "aguarda a assinatura e a digitalização" in r.text
    m = cliente.get(f"/balcao/cartoes/{c['id']}/modelo")
    assert nome in m.text and "1ª assinatura" in m.text
    cliente.post(f"/balcao/cartoes/{c['id']}/digitalizar", {}, files={"digitalizacao": ("cartao.png", b"\x89PNG\r\n\x1a\nfake", "image/png")})
    assert um(con, "SELECT situacao FROM cartoes_autografo WHERE id = ?", c["id"])["situacao"] == "ativo"
    return c["id"]


def test_balcao_completo(cliente):
    cliente.entrar("oficial")
    aid = _atendimento(cliente)
    # 2. consulta de cadastro: quem não tem cartão conta como abertura de firma, automaticamente
    a1, a2, a3, a4 = (_cpf(111222330 + i) for i in range(4))
    for nome, cpf in (("Ana Signatária", a1), ("Bruno Signatário", a2), ("Carla Vendedora", a3), ("Davi Comprador", a4)):
        _pessoa(cliente, aid, nome, cpf)
    r = cliente.get(f"/balcao/{aid}?sq=Ana")
    assert "Incluir no atendimento" not in r.text  # já está na lista
    # a quantidade de aberturas não se digita: o que for enviado é ignorado
    r = cliente.post(f"/balcao/{aid}/previa", {"qtd_semelhanca": "2", "qtd_autenticidade": "1", "qtd_veiculo": "2", "qtd_autenticacao": "3",
                                               "qtd_ficha": "9"})
    assert "Prévia dos valores" in r.text and "Total previsto" in r.text and "Abertura de firma" in r.text
    r = cliente.post(f"/balcao/{aid}/confirmar", {"qtd_semelhanca": "2"})
    assert "Marque que o cliente" in r.text
    r = cliente.post(f"/balcao/{aid}/confirmar", {"qtd_semelhanca": "2", "qtd_autenticidade": "1", "qtd_veiculo": "2", "qtd_autenticacao": "3",
                                                  "qtd_ficha": "9", "cliente_confirmou": "1"})
    assert "Prévia confirmada" in r.text and "Pessoas do atendimento" in r.text
    assert json.loads(um(conectar(config.banco), "SELECT pedido FROM atendimentos WHERE id = ?", aid)["pedido"])["ficha"] == 4
    assert "Autenticação de cópias" in r.text
    r = cliente.post(f"/balcao/{aid}/signatario", {"nome": "Eva Outra", "documento": _cpf(5)})
    assert "prévia já foi confirmada" in r.text

    # 3. quem não tem cartão começa pelo cadastro; sem cartão não há botão de reconhecer
    assert "Cadastrar cartão de autógrafo" in r.text and "Reconhecimento de firma por semelhança" not in r.text.split("Pessoas do atendimento")[1].split("Serviços do atendimento")[0]
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": "1", "especie": "semelhanca", "confronto": "1"})
    assert "não está na prévia" in r.text
    c1 = _cartao(cliente, aid, "Ana Signatária", a1)
    p1 = um(conectar(config.banco), "SELECT pessoa_id FROM cartoes_autografo WHERE id = ?", c1)["pessoa_id"]
    r = cliente.get(f"/balcao/{aid}")
    assert "cartão nº" in r.text and "Foto de Ana" in r.text and "Reconhecimento de firma por semelhança" in r.text
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p1, "especie": "semelhanca"})
    assert "Confirme a conferência da assinatura" in r.text
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p1, "especie": "semelhanca", "confronto": "1"})
    assert "Selo em montagem" in r.text
    r = cliente.post(f"/balcao/cartoes/{c1}/foto?volta=1", {}, files={"foto": ("foto2.jpg", b"\xff\xd8\xff outra", "image/jpeg")})
    assert "Foto da pessoa registrada" in r.text
    c2 = _cartao(cliente, aid, "Bruno Signatário", a2)
    p2 = um(conectar(config.banco), "SELECT pessoa_id FROM cartoes_autografo WHERE id = ?", c2)["pessoa_id"]
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p2, "especie": "autenticidade", "confronto": "1"})
    assert "outra espécie em andamento" in r.text
    cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p2, "especie": "semelhanca", "confronto": "1"})
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p1, "especie": "semelhanca", "confronto": "1"})
    assert "O selo admite até 2" in r.text or "não prevê mais" in r.text
    r = cliente.post(f"/balcao/{aid}/reconhecimento/concluir", {"documento": "Contrato de locação", "solicitante_nome": "Cliente Balcão",
                                                                 "solicitante_cpf": "000.000.000-00"})
    assert "informe o nome e um CPF válido do solicitante" in r.text
    r = cliente.post(f"/balcao/{aid}/reconhecimento/concluir", {"documento": "Contrato de locação", "solicitante_nome": "Cliente Balcão",
                                                                 "solicitante_cpf": "123.456.789-09"})
    assert "selado e incluído na lista de serviços" in r.text and "Ana Signatária; Bruno Signatário" in r.text and "Imprimir etiqueta" in r.text
    # o selo sai na hora, antes do pagamento, com a etiqueta pronta
    con = conectar(config.banco)
    sem = um(con, "SELECT * FROM atos WHERE tipo = 'BAL-RF-SEM' ORDER BY id DESC")
    assert sem["situacao"] == "selado"
    r = cliente.get(f"/balcao/{aid}/etiquetas?ato={sem['id']}")
    assert len(set(re.findall(SELO, r.text))) == 1 and "SEMELHANÇA" in r.text

    # autenticidade: exige o termo assinado e a digitalização do documento
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p1, "especie": "autenticidade", "confronto": "1"})
    assert "Imprima o termo de comparecimento" in r.text
    r = cliente.post(f"/balcao/{aid}/reconhecimento/concluir", {"documento": "Procuração particular"})
    assert "Termo de comparecimento ainda não assinado por: Ana Signatária" in r.text
    con = conectar(config.banco)
    termo = um(con, "SELECT * FROM termos_comparecimento WHERE atendimento_id = ? ORDER BY id DESC", aid)
    r = cliente.get(f"/balcao/termos/{termo['id']}")
    assert "TERMO DE COMPARECIMENTO" in r.text and "AUTENTICIDADE" in r.text and "Ana Signatária" in r.text
    cliente.post(f"/balcao/{aid}/termo/{termo['id']}/assinado")
    r = cliente.post(f"/balcao/{aid}/reconhecimento/concluir", {"documento": "Procuração particular"})
    assert "incluído na lista de serviços" in r.text and "Digitalização dos documentos (etapa final)" in r.text

    # ATPV-e com duas partes: cada uma assina o seu termo
    c3 = _cartao(cliente, aid, "Carla Vendedora", a3, "veiculo")
    p3 = um(con, "SELECT pessoa_id FROM cartoes_autografo WHERE id = ?", c3)["pessoa_id"]
    cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p3, "especie": "veiculo", "confronto": "1"})
    c4 = _cartao(cliente, aid, "Davi Comprador", a4, "veiculo")
    p4 = um(con, "SELECT pessoa_id FROM cartoes_autografo WHERE id = ?", c4)["pessoa_id"]
    r = cliente.post(f"/balcao/{aid}/reconhecer", {"pessoa_id": p4, "especie": "veiculo", "confronto": "1"})
    for t in todos(con, "SELECT * FROM termos_comparecimento WHERE atendimento_id = ? AND situacao = 'aguardando_assinatura'", aid):
        cliente.post(f"/balcao/{aid}/termo/{t['id']}/assinado")
    r = cliente.post(f"/balcao/{aid}/reconhecimento/concluir", {"documento": "ATPV-e", "placa": "ABC1D23", "renavam": "12345678901"})
    assert "Informe o nº do CRLV/ATPV-e" in r.text
    r = cliente.post(f"/balcao/{aid}/reconhecimento/concluir", {"documento": "ATPV-e", "placa": "ABC1D23", "renavam": "12345678901",
                                                                 "crlv": "998877"})
    assert "incluído na lista de serviços" in r.text
    # BA-08: os dados do veículo ficam gravados no ato
    dv = json.loads(um(con, "SELECT dados FROM atos WHERE tipo = 'BAL-RF-VEI' ORDER BY id DESC LIMIT 1")["dados"])
    assert "ABC1D23" in json.dumps(dv) and "12345678901" in json.dumps(dv) and "998877" in json.dumps(dv), dv

    # autenticações sem nome do requerente
    r = cliente.post(f"/balcao/{aid}/autenticar", {"quantidade": "4", "faces": "1", "especie_aut": "Cópia de documento físico"})
    assert "prévia prevê mais 3" in r.text
    r = cliente.post(f"/balcao/{aid}/autenticar", {"quantidade": "3", "faces": "1", "especie_aut": "Cópia de documento físico"})
    assert "3 autenticação(ões)" in r.text and "Todas as autenticações da prévia foram realizadas" in r.text

    # digitalização só no final: sem ela o atendimento não encerra
    r = cliente.post(f"/balcao/{aid}/encerrar")
    assert "Digitalize os documentos reconhecidos antes de encerrar" in r.text
    for ato in todos(con, "SELECT id FROM atos WHERE tipo IN ('BAL-RF-AUT','BAL-RF-VEI') AND protocolo_id = (SELECT protocolo_id FROM atendimentos WHERE id = ?)", aid):
        r = cliente.post(f"/balcao/{aid}/item/{ato['id']}/digitalizar", {})
        assert "Anexe o PDF ou a imagem" in r.text
        r = cliente.post(f"/balcao/{aid}/item/{ato['id']}/digitalizar", {}, files={"digitalizacao": ("doc.pdf", b"%PDF-1.4 teste", "application/pdf")})
        assert "Documento digitalizado" in r.text
    # 4. encerramento: uma cobrança por serviço, no protocolo do atendimento
    r = cliente.post(f"/balcao/{aid}/encerrar")
    assert "Atendimento encerrado" in r.text
    a = um(con, "SELECT * FROM atendimentos WHERE id = ?", aid)
    cobs = todos(con, "SELECT * FROM cobrancas WHERE protocolo_id = ?", a["protocolo_id"])
    atos = todos(con, "SELECT * FROM atos WHERE protocolo_id = ? AND situacao != 'cancelado'", a["protocolo_id"])
    assert len(cobs) == len(atos) == 8  # 4 cartões + semelhança + autenticidade + veículo + autenticações
    total = sum(c["valor"] for c in cobs)
    assert all(x["situacao"] == "selado" for x in atos)
    assert um(con, "SELECT situacao FROM atendimentos WHERE id = ?", aid)["situacao"] == "encerrado"
    # 5. caixa no próprio balcão
    cliente.post("/caixa/abrir", {"saldo_inicial": "0,00"})
    r = cliente.get(f"/balcao/{aid}")
    assert "Receber aqui" in r.text
    r = cliente.post(f"/balcao/{aid}/receber", {"valor": f"{total / 100:.2f}".replace(".", ","), "meio": "dinheiro", "comprovante": ""})
    assert "Atendimento concluído e pago" in r.text
    # 6. etiquetas de todos os selos
    r = cliente.get(f"/balcao/{aid}/etiquetas")
    codigos = set(re.findall(SELO, r.text))
    # 4 cartões + 1 semelhança (2 firmas) + 2 autenticidade + 2 veículo + 3 autenticações = 12 selos
    assert len(codigos) == 12, len(codigos)
    assert um(con, "SELECT situacao FROM atendimentos WHERE id = ?", aid)["situacao"] == "concluido"
    for s in todos(con, "SELECT * FROM selos WHERE protocolo_id = ?", a["protocolo_id"]):
        carga = json.loads(s["lancamentos"])
        assert siex.validar(carga) == [], (s["servico"], siex.validar(carga))
        l = carga["lancamentos"][0]
        if s["servico"] == "2200569" and "semelhança" in carga["objeto"]:
            assert l["quantidade"] == 2 and len(l["partes"].split(",")) == 2
        if s["servico"] == "2200577":
            assert l["quantidade"] == 2 and l["crlv"] == "998877"
        if s["servico"] == "2200570":
            assert "Cliente" not in carga["objeto"] and l["quantidade"] == 1
    assert {s["servico"] for s in todos(con, "SELECT servico FROM selos WHERE protocolo_id = ?", a["protocolo_id"])} == \
        {"2200568", "2200569", "2200576", "2200577", "2200570"}
    assert um(con, "SELECT COUNT(*) n FROM digitalizacoes WHERE atendimento_id = ? AND finalidade = 'documento_reconhecido'", aid)["n"] == 2


def test_balcao_encerrar_vazio_e_retirar_servico(cliente):
    cliente.entrar("oficial")
    aid = _atendimento(cliente, "987.654.321-00")
    cliente.post(f"/balcao/{aid}/confirmar", {"qtd_autenticacao": "2", "cliente_confirmou": "1"})
    cliente.post(f"/balcao/{aid}/autenticar", {"quantidade": "2", "faces": "3"})
    con = conectar(config.banco)
    ato = um(con, "SELECT * FROM atos WHERE tipo = 'BAL-AUT' ORDER BY id DESC")
    m = json.loads(ato["memoria"])
    assert len(m["lancamentos"]) == 2 and all(l["quantidade"] == 3 for l in m["lancamentos"])
    selos_ato = todos(con, "SELECT * FROM selos WHERE ato_id = ?", ato["id"])
    assert len(selos_ato) == 2
    r = cliente.post(f"/balcao/{aid}/item/{ato['id']}/remover")
    assert "informe o motivo da retirada" in r.text
    r = cliente.post(f"/balcao/{aid}/item/{ato['id']}/remover", {"motivo": "Cliente desistiu das cópias"})
    assert "Serviço retirado" in r.text
    assert {x["situacao"] for x in todos(con, "SELECT situacao FROM selos WHERE ato_id = ?", ato["id"])} == {"cancelado"}
    r = cliente.post(f"/balcao/{aid}/encerrar")
    assert "encerrado sem serviços" in r.text
    # o tipo do balcão não pode ser aberto pelo passo a passo
    r = cliente.post("/protocolos/novo", {"atribuicao": "notas", "tipo": "BAL-RF-SEM", "apresentante_id": "1", "descricao": "x"})
    assert "Balcão de firmas" in r.text


def test_demonstracao_traz_cartoes_de_exemplo_com_foto(cliente):
    cliente.entrar("oficial")
    aid = _atendimento(cliente, "987.654.321-00")
    r = cliente.get(f"/balcao/{aid}?sq=Maria Souza")
    assert "Incluir no atendimento" in r.text
    con = conectar(config.banco)
    pid = um(con, "SELECT id FROM pessoas WHERE documento = '111.444.777-35'")["id"]
    r = cliente.post(f"/balcao/{aid}/signatario", {"pessoa_id": pid})
    assert "cartão nº" in r.text and "sem cartão" not in r.text.split("Quem vai assinar")[1].split("Quais serviços")[0]
    r = cliente.post(f"/balcao/{aid}/confirmar", {"qtd_semelhanca": "1", "cliente_confirmou": "1"})
    assert "Foto de Maria Souza" in r.text and "Cartão de autógrafo assinado" in r.text and "restam 1" in r.text
    assert "ficha" not in json.loads(um(con, "SELECT pedido FROM atendimentos WHERE id = ?", aid)["pedido"])


def test_previa_sem_pessoas_volta_com_aviso(cliente):
    cliente.entrar("oficial")
    aid = _atendimento(cliente, "987.654.321-00")
    r = cliente.post(f"/balcao/{aid}/previa", {"qtd_semelhanca": "1"})
    assert "Informe as pessoas que vão assinar" in r.text and "Consulta do cadastro" in r.text
    r = cliente.post(f"/balcao/{aid}/confirmar", {"qtd_semelhanca": "1", "cliente_confirmou": "1"})
    assert "Informe as pessoas que vão assinar" in r.text and "Consulta do cadastro" in r.text
    assert cliente.get(f"/balcao/{aid}/previa").status_code == 200
