"""Política de retenção (LGPD art. 15, 16 e 18). Executada à mão ou agendada: `python -m cartorio retencao [--aplicar]`.

Nunca apaga atos, livros, selos, auditoria nem documentos de atos: são permanentes (Lei 8.935/94, art. 46;
LGPD art. 16, I). O que a rotina elimina:
- sessões de login expiradas;
- e-mail e telefone de quem revogou todos os consentimentos há mais de `dias` dias (padrão 30) e não
  tem nenhum consentimento ativo (o contato só existia com base no consentimento).
Sem `--aplicar` apenas informa o que seria eliminado.
"""
from __future__ import annotations

from . import auditoria
from .db import agora, todos, transacao


def candidatos_contato(con, dias: int = 30) -> list:
    return todos(con, """
        SELECT p.id, p.nome FROM pessoas p
        WHERE (p.email != '' OR p.telefone != '') AND p.anonimizada = 0
          AND EXISTS (SELECT 1 FROM consentimentos c WHERE c.pessoa_id = p.id)
          AND NOT EXISTS (SELECT 1 FROM consentimentos c WHERE c.pessoa_id = p.id AND c.revogado_em IS NULL)
          AND (SELECT MAX(c.revogado_em) FROM consentimentos c WHERE c.pessoa_id = p.id) < datetime('now', ?)
    """, f"-{int(dias)} days")


def executar(con, aplicar: bool = False, dias: int = 30) -> dict:
    sessoes = con.execute("SELECT COUNT(*) FROM sessoes WHERE expira_em < ?", (agora(),)).fetchone()[0]
    cands = candidatos_contato(con, dias)
    if aplicar:
        with transacao(con):
            con.execute("DELETE FROM sessoes WHERE expira_em < ?", (agora(),))
            for p in cands:
                con.execute("UPDATE pessoas SET email = '', telefone = '' WHERE id = ?", (p["id"],))
                auditoria.registrar(con, "lgpd.retencao_contato", None, "pessoa", p["id"], {"motivo": f"consentimento revogado há mais de {dias} dias"})
    return {"sessoes_expiradas": sessoes, "contatos_eliminados" if aplicar else "contatos_a_eliminar": len(cands), "aplicado": aplicar}
