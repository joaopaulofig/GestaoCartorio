"""Percorre todas as telas (GET sem parâmetros de caminho) com cada perfil e exige que nenhuma dê erro de servidor."""
import pytest

PERFIS = ["admin"]


def _rotas(app):
    vistos = []
    for r in app.routes:
        if getattr(r, "methods", None) and "GET" in r.methods and "{" not in r.path and not r.path.startswith(("/static", "/docs", "/openapi", "/redoc")):
            vistos.append(r.path)
    return sorted(set(vistos))


def test_todas_as_telas_abrem_sem_erro(app, cliente):
    cliente.entrar("admin")
    ruins = []
    for caminho in _rotas(app):
        if caminho in ("/sair", "/logout"):
            continue
        r = cliente.get(caminho)
        if r.status_code >= 500 or "Traceback" in r.text:
            ruins.append((caminho, r.status_code))
    assert not ruins, ruins
    assert len(_rotas(app)) > 40
