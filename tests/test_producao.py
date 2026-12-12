"""Produção: anexos cifrados em repouso, HTTPS, retenção LGPD."""
from __future__ import annotations

from datetime import datetime, timedelta

from cartorio import cofre, retencao, tls
from cartorio.config import config
from cartorio.db import agora, conectar

PDF = b"%PDF-1.4\n%conteudo sigiloso\n%%EOF\n"


def test_cofre_cifra_em_disco_e_le_de_volta(ambiente):
    destino = config.banco.parent / "teste.bin"
    cofre.gravar(destino, PDF)
    bruto = destino.read_bytes()
    assert cofre.cifrado(bruto) and b"sigiloso" not in bruto
    assert cofre.ler(destino) == PDF


def test_cofre_le_arquivo_antigo_em_texto_claro_e_migra(ambiente):
    con = conectar(config.banco)
    pasta = config.banco.parent / "anexos"
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "antigo.pdf"
    arq.write_bytes(PDF)
    con.execute("INSERT INTO documentos(nome, sha256, tamanho, tipo, caminho, face, enviado_por, enviado_em) VALUES ('a','x',1,'application/pdf',?, 'unica', 1, ?)", (str(arq), agora()))
    assert cofre.ler(arq) == PDF
    r = cofre.criptografar_existentes(con)
    assert r["cifrados_agora"] == 1 and cofre.cifrado(arq.read_bytes()) and cofre.ler(arq) == PDF
    assert cofre.criptografar_existentes(con)["cifrados_agora"] == 0


def test_certificado_autoassinado_tem_san(tmp_path):
    from cryptography import x509
    cert, chave = tls.gerar_autoassinado("cartorio.local", pasta=tmp_path)
    c = x509.load_pem_x509_certificate(cert.read_bytes())
    san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "cartorio.local" in san.get_values_for_type(x509.DNSName) and chave.exists()


def test_retencao_elimina_contato_so_de_consentimento_revogado(ambiente):
    con = conectar(config.banco)
    antigo = (datetime.now() - timedelta(days=60)).isoformat(sep=" ", timespec="seconds")
    for nome, revogado in (("Revogou antigo", antigo), ("Revogou agora", agora()), ("Consentimento ativo", None)):
        pid = con.execute("INSERT INTO pessoas(tipo, nome, email, telefone, criado_em) VALUES ('PF', ?, 'a@b.c', '84999', ?)", (nome, agora())).lastrowid
        con.execute("INSERT INTO consentimentos(pessoa_id, finalidade, canal, concedido_em, revogado_em) VALUES (?, 'avisos', 'zap', ?, ?)", (pid, antigo, revogado))
    sem = con.execute("INSERT INTO pessoas(tipo, nome, email, criado_em) VALUES ('PF', 'Sem consentimento', 'x@y.z', ?)", (agora(),)).lastrowid
    prev = retencao.executar(con, aplicar=False)
    assert prev["contatos_a_eliminar"] == 1
    assert con.execute("SELECT email FROM pessoas WHERE nome = 'Revogou antigo'").fetchone()[0] == "a@b.c"  # simulação não altera
    assert retencao.executar(con, aplicar=True)["contatos_eliminados"] == 1
    assert con.execute("SELECT email FROM pessoas WHERE nome = 'Revogou antigo'").fetchone()[0] == ""
    assert con.execute("SELECT email FROM pessoas WHERE nome = 'Consentimento ativo'").fetchone()[0] == "a@b.c"
    assert con.execute("SELECT email FROM pessoas WHERE id = ?", (sem,)).fetchone()[0] == "x@y.z"


def test_ocr_extrai_ultima_linha_numerada_e_ausencia_do_tesseract_nao_quebra():
    from cartorio import ocr
    txt = "MATRÍCULA 123\n1 Imóvel...\n2. continua\n37) fim do ato\nrodapé 99999"
    assert ocr.ultima_linha_numerada(txt, 40) == 37
    assert ocr.ultima_linha_numerada("sem numeração", 40) is None and ocr.ultima_linha_numerada(None, 40) is None
    if not ocr.disponivel():
        assert ocr.texto(b"x", "application/pdf") is None
