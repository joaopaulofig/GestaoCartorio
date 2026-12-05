"""Bloqueios transversais consultados antes da conferência e da selagem de um ato (ondas 2 a 6)."""
from __future__ import annotations

import json
from datetime import date

from .db import um


def verificar(con, ato, etapa: str = "selar") -> list[str]:
    """Lista de motivos que impedem a etapa. Vazia quando nada bloqueia."""
    from . import acervo, procedimentos as pr
    motivos: list[str] = []
    proc = um(con, "SELECT * FROM procedimentos WHERE ato_id = ?", ato["id"])
    if not proc:
        return motivos
    if proc["encerramento"]:
        motivos.append(f"Procedimento encerrado ({proc['encerramento']}).")
    if acervo.minuta_desatualizada(con, proc):
        motivos.append("A matrícula foi alterada depois da aprovação da minuta: revalide e aprove a minuta de novo.")
    sus = um(con, "SELECT 1 FROM sustacoes WHERE procedimento_id = ? AND fim IS NULL", proc["id"])
    if sus:
        motivos.append("Há sustação judicial em vigor: a lavratura está suspensa.")
    pld = um(con, "SELECT * FROM pld WHERE procedimento_id = ?", proc["id"])
    if pld and (pld["pep"] or pld["risco"] == "alto") and not pld["aprovado_em"]:
        motivos.append("PLD: pessoa exposta politicamente ou risco alto exige aprovação do tabelião.")
    if ato["tipo"] == "RCPN-CAS":
        d = json.loads(ato["dados"] or "{}")
        ref = (d.get("habilitacao") or d.get("habilitacao_numero") or "").strip()
        if ref:
            h = um(con, "SELECT h.*, p.numero_juridico FROM habilitacoes h JOIN procedimentos p ON p.id = h.procedimento_id WHERE p.numero_juridico = ?", ref)
            if not h:
                motivos.append(f"Habilitação {ref} não encontrada.")
            elif not h["valida_ate"] or h["valida_ate"] < date.today().isoformat():
                motivos.append(f"Habilitação {ref} sem certidão válida (vencida ou não emitida).")
    if ato["tipo"] == "RI-PREN" and etapa == "selar":
        hoje = date.today().isoformat()
        if um(con, "SELECT 1 FROM encerramentos_diarios WHERE livro = 'RI-LIVRO1' AND data = ?", hoje):
            motivos.append("O Livro 1 já foi encerrado hoje: a prenotação fica para o próximo dia útil.")
    from . import obrigacoes
    motivos += obrigacoes.bloqueios(con, ato, "selar")
    return motivos
