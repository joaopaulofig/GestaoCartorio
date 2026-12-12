"""Linha de comando.

    python -m cartorio                 inicia o servidor (http://127.0.0.1:8000)
    python -m cartorio --demo          inicia com dados de demonstração
    python -m cartorio --host 0.0.0.0  aceita acessos da rede local (use HTTPS em produção)
    python -m cartorio backup          gera um backup (para agendar)
    python -m cartorio backup --copia-para D:\\copia --manter 30   copia para outro disco e guarda só os 30 mais recentes
    python -m cartorio restaurar arquivo.db   restaura um backup (com o sistema fechado; guarda cópia do banco atual)
    python -m cartorio verificar       confere a integridade da auditoria
    python -m cartorio redefinir-senha admin   gera nova senha provisória (esqueceu a senha)
    python -m cartorio importar-tabela tabela.pdf --versao TJRN-2027 --vigencia 2027-01-01
                                       instala uma nova tabela de custas do TJRN (PDF ou texto do pdftotext)
"""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cartorio", description="Sistema Cartorário RN")
    ap.add_argument("comando", nargs="?", default="servidor", choices=["servidor", "backup", "restaurar", "verificar", "redefinir-senha", "importar-tabela"])
    ap.add_argument("login", nargs="?", default="admin", help="usuário (redefinir-senha) ou arquivo da tabela (importar-tabela)")
    ap.add_argument("--copia-para", default="", help="com backup: pasta de outro disco/rede para onde copiar o backup")
    ap.add_argument("--manter", type=int, default=0, help="com backup: quantos backups manter na pasta (0 = todos)")
    ap.add_argument("--versao", default="", help="com importar-tabela: nome da versão (ex.: TJRN-2027)")
    ap.add_argument("--vigencia", default="", help="com importar-tabela: início da vigência (AAAA-MM-DD)")
    ap.add_argument("--zerar-mfa", action="store_true", help="com redefinir-senha: desativa o MFA (celular perdido)")
    ap.add_argument("--sem-navegador", action="store_true", help="não abre o navegador ao iniciar")
    ap.add_argument("--demo", action="store_true", help="cria usuários e dados fictícios para treinamento")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--porta", type=int, default=8000)
    a = ap.parse_args(argv)

    from .db import conectar
    from .semente import inicializar

    if a.comando == "backup":
        from .rotas.admin import gerar_backup
        con = conectar()
        inicializar(con)
        destino, sha = gerar_backup(con)
        print(f"Backup gerado: {destino}\nSHA-256: {sha}")
        from . import backup
        if a.copia_para:
            print(f"Cópia externa: {backup.copiar_externo(destino, a.copia_para)}")
        if a.manter:
            print(f"Backups antigos removidos: {backup.podar(destino.parent, a.manter)}")
        return 0
    if a.comando == "restaurar":
        from . import backup
        try:
            seguranca_copia = backup.restaurar(a.login)
        except backup.ErroRestauracao as e:
            print(f"Não foi possível restaurar: {e}")
            return 1
        print(f"Backup restaurado. O banco anterior foi guardado em: {seguranca_copia}")
        return 0
    if a.comando == "verificar":
        from .auditoria import verificar_cadeia
        con = conectar()
        ok, n, onde = verificar_cadeia(con)
        print(f"Auditoria íntegra: {n} eventos" if ok else f"CADEIA QUEBRADA no evento {onde}")
        return 0 if ok else 2

    if a.comando == "importar-tabela":
        import subprocess
        from datetime import date, timedelta
        from pathlib import Path

        from . import emolumentos, tabela_tjrn
        from .db import transacao
        arq = Path(a.login)
        if not arq.exists() or not a.versao or not a.vigencia:
            print("Uso: python -m cartorio importar-tabela arquivo.pdf --versao TJRN-2027 --vigencia 2027-01-01")
            return 1
        if arq.suffix.lower() == ".pdf":
            try:
                texto = subprocess.run(["pdftotext", "-layout", str(arq), "-"], capture_output=True, text=True, check=True).stdout
            except (OSError, subprocess.CalledProcessError):
                print("Não consegui ler o PDF: instale o pdftotext (poppler) ou gere o texto com 'pdftotext -layout arquivo.pdf tabela.txt'.")
                return 1
        else:
            texto = arq.read_text(encoding="utf-8", errors="replace")
        itens = tabela_tjrn.ler_texto(texto)
        if len(itens) < 500:
            print(f"Só {len(itens)} itens foram reconhecidos: confira se o arquivo é a tabela de custas do TJRN.")
            return 1
        con = conectar()
        inicializar(con)
        inicio = date.fromisoformat(a.vigencia)
        with transacao(con):
            con.execute("UPDATE tabela_emolumentos SET vigencia_fim = ? WHERE vigencia_fim IS NULL AND versao != ?",
                        ((inicio - timedelta(days=1)).isoformat(), a.versao))
            n = emolumentos.importar(con, itens, a.versao, a.vigencia, f"Tabela de Custas TJRN importada de {arq.name}")
        print(f"Tabela {a.versao} instalada com {n} itens, vigente a partir de {inicio:%d/%m/%Y}. Confira em Administração → Emolumentos.")
        return 0

    if a.comando == "redefinir-senha":
        from . import auditoria
        from .db import agora, transacao, um
        from .seguranca import hash_senha
        from .semente import senha_aleatoria
        con = conectar()
        inicializar(con)
        u = um(con, "SELECT id FROM usuarios WHERE login = ?", a.login)
        if not u:
            print(f"Usuário '{a.login}' não encontrado.")
            return 1
        nova = senha_aleatoria()
        with transacao(con):
            con.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = 1, tentativas = 0, bloqueado_ate = NULL, ativo = 1 WHERE id = ?",
                        (hash_senha(nova), u["id"]))
            if a.zerar_mfa:
                con.execute("UPDATE usuarios SET mfa_ativo = 0, mfa_segredo = NULL WHERE id = ?", (u["id"],))
            con.execute("DELETE FROM sessoes WHERE usuario_id = ?", (u["id"],))
            auditoria.registrar(con, "usuario.senha_redefinida_console", None, "usuario", u["id"],
                                {"login": a.login, "mfa_zerado": a.zerar_mfa, "em": agora()})
        print(f"Nova senha provisória de '{a.login}': {nova}\nA troca será exigida no próximo login.")
        return 0

    con = conectar()
    senha = inicializar(con, demo=a.demo)
    con.close()
    if senha:
        print("=" * 70)
        print("  PRIMEIRO ACESSO – usuário: admin   senha:", senha)
        if not a.demo:
            print("  Anote a senha: a troca e o MFA serão exigidos no primeiro login.")
        print("=" * 70)
    import uvicorn
    from .web import criar_app
    endereco = f"http://{'127.0.0.1' if a.host in ('0.0.0.0', '::') else a.host}:{a.porta}"
    print(f"Sistema disponível em {endereco}")
    print("Deixe esta janela aberta enquanto usa o sistema. Para encerrar, feche-a ou tecle Ctrl+C.")
    if not a.sem_navegador:
        import threading
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(endereco)).start()
    uvicorn.run(criar_app(), host=a.host, port=a.porta, log_level="warning", server_header=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
