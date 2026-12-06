import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def ambiente(tmp_path, monkeypatch):
    from cartorio import config as cfg
    monkeypatch.setattr(cfg.config, "banco", tmp_path / "teste.db")
    monkeypatch.setattr(cfg.config, "pasta_backup", tmp_path / "backups")
    from cartorio.db import conectar
    from cartorio.semente import inicializar
    con = conectar(cfg.config.banco)
    inicializar(con, demo=True)
    # os testes antigos dirigem as telas antigas do ato; o fluxo obrigatório de 7 etapas é testado em test_fluxo_sete_etapas.py
    con.execute("UPDATE serventia SET par_fluxo_sete_etapas = 'orientado'")
    con.commit()
    con.close()
    return tmp_path


@pytest.fixture()
def app(ambiente):
    from cartorio.web import criar_app
    return criar_app()


class Cliente:
    def __init__(self, app):
        from fastapi.testclient import TestClient
        self.c = TestClient(app, follow_redirects=True)
        self.csrf = ""

    def entrar(self, login, senha="Demo@Cartorio2026"):
        r = self.c.post("/login", data={"login": login, "senha": senha, "proximo": "/"})
        self._csrf(r.text)
        return r

    def _csrf(self, html):
        m = re.search(r'name="csrf" value="([^"]+)"', html)
        if m:
            self.csrf = m.group(1)

    def get(self, url, **kw):
        r = self.c.get(url, **kw)
        self._csrf(r.text)
        return r

    def post(self, url, data=None, **kw):
        d = dict(data or {})
        d.setdefault("csrf", self.csrf)
        r = self.c.post(url, data=d, **kw)
        self._csrf(r.text)
        return r


@pytest.fixture()
def cliente(app):
    return Cliente(app)


@pytest.fixture()
def novo_cliente(app):
    return lambda: Cliente(app)
