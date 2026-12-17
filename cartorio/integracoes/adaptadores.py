"""Adaptadores das centrais: ficha técnica, configuração por central e modo simulado/homologação/produção.

Cada central tem uma `Ficha` (o que se sabe da especificação técnica, com fonte e data de conferência) e um
adaptador que sabe montar a requisição no formato da central. O adaptador NUNCA envia nada em modo simulado.
Em homologação ou produção ele exige as credenciais da central, lidas de variáveis de ambiente:

    CARTORIO_<PREFIXO>_<CAMPO>            credencial de produção
    CARTORIO_<PREFIXO>_HML_<CAMPO>        credencial de homologação (se ausente, usa a de produção)
    CARTORIO_<PREFIXO>_URL / _HML_URL     substitui o endereço da ficha (útil quando a central muda o host)

Certificados ICP-Brasil A1 são informados como caminho de arquivo .pfx/.p12 (campo CERTIFICADO) e senha
(campo CERTIFICADO_SENHA). Certificado A3 (token/cartão) não é lido pelo servidor: nessas centrais o envio é
feito no portal, com a pessoa autenticada, e o sistema registra o recibo (adaptador "portal").

Tipos de especificação (campo `especificacao` da ficha):
- "publica":  manual técnico público; o adaptador monta a requisição completa conforme o manual;
- "restrita": há API/webservice, mas o manual é entregue só após credenciamento; o adaptador tem a interface
              pronta e o mapeamento do leiaute fica em `mapear()` para completar com o manual recebido;
- "portal":   a central não oferece integração por sistema ao cartório (apenas portal web); o sistema gera
              o conteúdo, o prazo e o checklist, e registra o recibo do envio manual.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import ssl
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field

AMBIENTES = ("simulado", "homologacao", "producao")
TIMEOUT = 40


@dataclass(frozen=True)
class Ficha:
    sigla: str
    nome: str
    finalidade: str
    gestor: str
    protocolo: str                     # REST/JSON, SOAP/XML, arquivo JSON, portal
    autenticacao: str
    especificacao: str                 # publica | restrita | portal
    prefixo: str                       # prefixo das variáveis de ambiente
    campos: tuple[str, ...]            # credenciais exigidas fora do modo simulado
    endpoints: dict = field(default_factory=dict)  # {"homologacao": url, "producao": url}
    operacoes: tuple[str, ...] = ()
    manual: str = ""
    como_obter: str = ""
    pedir_a: str = ""                  # o que falta pedir e a quem (quando a especificação não é pública)
    conferido_em: str = "2026-12-04"


@dataclass
class Requisicao:
    metodo: str
    url: str
    cabecalhos: dict
    corpo: bytes = b""


@dataclass
class Resultado:
    situacao: str          # simulado | enviado | erro | aguardando_manual
    resposta: str
    protocolo_externo: str = ""


class ErroConfiguracao(Exception):
    pass


def armazenada(sigla: str, campo: str) -> str:
    """Credencial cadastrada na tela Administração > Centrais (cifrada com a chave local). As variáveis de ambiente têm prioridade."""
    try:
        from ..db import conectar
        from .siex import decifrar_senha
        con = conectar()
        try:
            r = con.execute("SELECT valor FROM credenciais_centrais WHERE sigla = ? AND campo = ?", (sigla, campo)).fetchone()
        finally:
            con.close()
        return decifrar_senha(r["valor"]) if r and r["valor"] else ""
    except Exception:
        return ""


# =============================================================================== base

class Adaptador:
    ficha: Ficha

    def __init__(self, ficha: Ficha):
        self.ficha = ficha

    # ---- configuração
    def _var(self, campo: str, ambiente: str) -> str:
        p = self.ficha.prefixo
        if ambiente == "homologacao":
            v = os.environ.get(f"CARTORIO_{p}_HML_{campo}")
            if v:
                return v
        v = os.environ.get(f"CARTORIO_{p}_{campo}", "")
        return v or armazenada(self.ficha.sigla, ("HML_" if ambiente == "homologacao" else "") + campo) or (
            armazenada(self.ficha.sigla, campo) if ambiente == "homologacao" else "")

    def credenciais(self, ambiente: str) -> dict:
        return {c: self._var(c, ambiente) for c in self.ficha.campos}

    def faltando(self, ambiente: str) -> list[str]:
        if ambiente == "simulado":
            return []
        sufixo = "HML_" if ambiente == "homologacao" else ""
        falta = [f"CARTORIO_{self.ficha.prefixo}_{sufixo}{c}" for c, v in self.credenciais(ambiente).items() if not v]
        if not self.so_portal() and not self.url_base(ambiente):
            falta.append(f"CARTORIO_{self.ficha.prefixo}_{sufixo}URL")
        return falta

    def so_portal(self) -> bool:
        return isinstance(self, AdaptadorPortal)

    def url_base(self, ambiente: str) -> str:
        return self._var("URL", ambiente) or self.ficha.endpoints.get(ambiente, "")

    # ---- leiaute
    def mapear(self, operacao: str, payload: dict) -> dict:
        """Converte o payload interno no leiaute da central. Sobrescreva por central quando o manual chegar."""
        return payload

    def montar(self, operacao: str, payload: dict, ambiente: str) -> Requisicao:
        raise NotImplementedError

    # ---- envio
    def enviar(self, operacao: str, payload: dict, ambiente: str, transporte=None) -> Resultado:
        if ambiente not in AMBIENTES:
            raise ErroConfiguracao(f"Ambiente inválido: {ambiente}")
        operacao = resolver_operacao(self.ficha.sigla, operacao)
        if operacao not in self.ficha.operacoes:
            return Resultado("erro", f"Operação '{operacao}' não prevista para {self.ficha.sigla}. Previstas: {', '.join(self.ficha.operacoes)}")
        if ambiente == "simulado":
            req = self._montar_seguro(operacao, payload, "homologacao")
            return Resultado("simulado", f"MODO SIMULADO: nada foi enviado a {self.ficha.sigla}. Requisição que seria feita: {req}")
        falta = self.faltando(ambiente)
        if falta:
            return Resultado("erro", "Credenciais ausentes: configure " + ", ".join(falta))
        if self.so_portal():
            return self._portal(operacao, payload, ambiente)
        req = self.montar(operacao, payload, ambiente)
        try:
            status, corpo = (transporte or self._transporte)(req, ambiente)
        except Exception as e:  # rede, TLS, certificado
            return Resultado("erro", f"Falha de comunicação com {self.ficha.sigla}: {e}")
        return self.interpretar(status, corpo)

    def _montar_seguro(self, operacao, payload, ambiente) -> str:
        if self.so_portal():
            return f"envio manual no portal {self.ficha.endpoints.get('producao', '')}"
        try:
            r = self.montar(operacao, payload, ambiente)
            return f"{r.metodo} {r.url} ({len(r.corpo)} bytes)"
        except Exception as e:
            return f"(não montada: {e})"

    def _portal(self, operacao, payload, ambiente) -> Resultado:
        url = self.url_base(ambiente) or self.ficha.endpoints.get("producao", "")
        return Resultado("aguardando_manual",
                         f"{self.ficha.sigla} não oferece integração por sistema ao cartório. Faça '{operacao}' em {url} "
                         f"({self.ficha.autenticacao}) e registre o número do recibo na fila.")

    def interpretar(self, status: int, corpo: bytes) -> Resultado:
        texto = corpo.decode("utf-8", "replace")[:2000]
        if 200 <= status < 300:
            protocolo = ""
            try:
                d = json.loads(texto)
                protocolo = str(d.get("protocoloEnvio") or d.get("protocolo") or d.get("id") or "")
            except Exception:
                pass
            return Resultado("enviado", texto, protocolo)
        return Resultado("erro", f"HTTP {status}: {texto}")

    # ---- transporte HTTP com certificado A1 opcional (mTLS)
    def _contexto_tls(self, ambiente: str):
        ctx = ssl.create_default_context()
        pfx = self._var("CERTIFICADO", ambiente)
        if pfx:
            from .certificado import carregar_pfx_em_contexto
            carregar_pfx_em_contexto(ctx, pfx, self._var("CERTIFICADO_SENHA", ambiente))
        return ctx

    def _transporte(self, req: Requisicao, ambiente: str):
        r = urllib.request.Request(req.url, data=req.corpo or None, headers=req.cabecalhos, method=req.metodo)
        try:
            with urllib.request.urlopen(r, timeout=TIMEOUT, context=self._contexto_tls(ambiente)) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()


class AdaptadorRestJson(Adaptador):
    """REST/JSON com Bearer token (ONRTDPJ, CENPROT, CONECTA+RN, e-Notariado)."""
    rotas: dict = {}

    def montar(self, operacao, payload, ambiente) -> Requisicao:
        metodo, caminho = self.rotas[operacao]
        corpo = json.dumps(self.mapear(operacao, payload), ensure_ascii=False, default=str).encode()
        cab = {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
               "X-Correlation-Id": str(uuid.uuid4())}
        token = self._var("TOKEN", ambiente)
        if token:
            cab["Authorization"] = f"Bearer {token}"
        elif "USUARIO" in self.ficha.campos:  # CONECTA+RN: login com usuário e senha
            import base64
            cab["Authorization"] = "Basic " + base64.b64encode(f"{self._var('USUARIO', ambiente)}:{self._var('SENHA', ambiente)}".encode()).decode()
        if metodo == "POST":
            cab["Idempotency-Key"] = hashlib.sha256(corpo).hexdigest()
        return Requisicao(metodo, self.url_base(ambiente).rstrip("/") + caminho.format(**payload), cab, corpo if metodo != "GET" else b"")


class AdaptadorSoap(Adaptador):
    """SOAP/XML (ONR WS Ofício, CRC Nacional). O corpo de cada operação vem de `mapear()` como XML."""
    namespace = ""
    servicos: dict = {}   # operacao -> (caminho, SOAPAction)

    def envelope(self, operacao, payload, ambiente) -> str:
        from xml.sax.saxutils import escape
        campos = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in self.mapear(operacao, payload).items())
        return (f'<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
                f'<soap:Body><{operacao} xmlns="{self.namespace}">{campos}</{operacao}></soap:Body></soap:Envelope>')

    def montar(self, operacao, payload, ambiente) -> Requisicao:
        caminho, acao = self.servicos[operacao]
        corpo = self.envelope(operacao, payload, ambiente).encode()
        return Requisicao("POST", self.url_base(ambiente).rstrip("/") + caminho,
                          {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": acao}, corpo)

    def interpretar(self, status, corpo):
        texto = corpo.decode("utf-8", "replace")
        if 200 <= status < 300 and "Fault>" not in texto:
            return Resultado("enviado", texto[:2000])
        return Resultado("erro", f"HTTP {status}: {texto[:2000]}")


class AdaptadorPortal(Adaptador):
    def montar(self, operacao, payload, ambiente):
        raise ErroConfiguracao("Central sem integração por sistema: use o portal.")


# =============================================================================== adaptadores específicos

class ONRTDPJ(AdaptadorRestJson):
    rotas = {"enviar_indice_rtd": ("POST", "/indices/api/v1/rtd/atos"),
             "enviar_indice_rcpj": ("POST", "/indices/api/v1/rcpj/atos"),
             "consultar_indice": ("GET", "/indices/api/v1/atos/{protocoloEnvio}"),
             "dominios": ("GET", "/indices/api/v1/dominios/{tabela}")}


class CENPROT(AdaptadorRestJson):
    # Caminhos provisórios: o Anexo VIII do Prov. CNJ 225/2026 define o dicionário de dados, não as rotas.
    rotas = {"enviar_lote_protestos": ("POST", "/lotes/protestos"),
             "enviar_lote_cancelamentos": ("POST", "/lotes/cancelamentos"),
             "receber_ordens_judiciais": ("GET", "/ordens-judiciais?cns={cns}"),
             "responder_ordem_judicial": ("POST", "/ordens-judiciais/{id_ordem_judicial}/respostas")}

    def mapear(self, operacao, payload):
        # Regras do Anexo VIII: UTF-8, datas ISO 8601, valores com 2 casas decimais.
        def norm(v):
            if isinstance(v, float):
                return round(v, 2)
            if isinstance(v, dict):
                return {k: norm(x) for k, x in v.items()}
            if isinstance(v, list):
                return [norm(x) for x in v]
            return v
        return norm(payload)


class CONECTA(AdaptadorRestJson):
    rotas = {"receber_pedidos": ("GET", "/pedidos?situacao=novo"),
             "responder_pedido": ("POST", "/pedidos/{id}/resposta")}


class ENotariado(AdaptadorRestJson):
    rotas = {"enviar_ato": ("POST", "/atos"), "consultar_ato": ("GET", "/atos/{id}"),
             "solicitar_assinatura": ("POST", "/assinaturas")}


class CENSEC(AdaptadorRestJson):
    rotas = {"comunicar_cep": ("POST", "/cep/atos"), "comunicar_rcto": ("POST", "/rcto/testamentos"),
             "comunicar_cesdi": ("POST", "/cesdi/atos"), "consultar": ("GET", "/consultas/{cpf_cnpj}")}


class ONRWSOficio(AdaptadorSoap):
    """WS Ofício do SAEC: login devolve token de 6 caracteres (uso único, 8 h); cada chamada leva SHA-1(chave+token)."""
    namespace = "http://tempuri.org/WSOficio"
    servicos = {op: ("/WSOficio.asmx", f"http://tempuri.org/WSOficio/{op}") for op in (
        "Login", "ObterXMLSolicitacoes_v4", "DevolverCertidao", "EnviarAnexoCertidao_DocID", "FinalizarRespostaCertidao",
        "InformarCustasCertidao")}

    def login(self, ambiente: str, transporte=None) -> str:
        """Chama o serviço Login com a chave do cartório e devolve o token de 6 caracteres."""
        import re as _re
        req = self.montar("Login", {"Chave": self._var("CHAVE", ambiente)}, ambiente)
        status, corpo = (transporte or self._transporte)(req, ambiente)
        texto = corpo.decode("utf-8", "replace")
        m = _re.search(r"<(?:\w+:)?(?:LoginResult|Token)>\s*([A-Za-z0-9]{6})\s*<", texto)
        if status >= 300 or not m:
            raise ErroConfiguracao(f"Login no ONR falhou (HTTP {status}): {texto[:300]}")
        return m.group(1)

    def enviar(self, operacao, payload, ambiente, transporte=None):
        if ambiente != "simulado" and operacao != "Login" and not self.faltando(ambiente):
            try:
                payload = {**payload, "_token": self.login(ambiente, transporte), "_ambiente": ambiente}
            except Exception as e:
                return Resultado("erro", str(e))
        return super().enviar(operacao, payload, ambiente, transporte)

    def hash_acesso(self, token: str, ambiente: str) -> str:
        return hashlib.sha1((self._var("CHAVE", ambiente) + token).encode("utf-8")).hexdigest()

    def mapear(self, operacao, payload):
        dados = dict(payload)
        token = dados.pop("_token", "")
        if token:
            dados = {"Hash": self.hash_acesso(token, dados.pop("_ambiente", "producao")), **dados}
        dados.pop("_ambiente", None)
        return dados


class CRC(AdaptadorSoap):
    """CRC Nacional (Arpen-Brasil): SOAP, mensagem em XML assinado e codificada em Base64."""
    namespace = "http://ws.registrocivil.org.br/"
    servicos = {"enviarCertidao": ("/enviarCertidao.cfc", "enviarCertidao"),
                "obter2aViaCertidaoPendente": ("/obter2aViaCertidaoPendente.cfc", "obter2aViaCertidaoPendente"),
                "carga_registro": ("/cargaRegistros.cfc", "carga")}

    def mapear(self, operacao, payload):
        xml = payload.get("xml_assinado") or json.dumps(payload, ensure_ascii=False)
        return {"xml": base64.b64encode(xml.encode()).decode()}


# =============================================================================== fichas

FICHAS: dict[str, Ficha] = {f.sigla: f for f in [
    Ficha("SIEX", "SIEX – Selo Digital do TJRN", "Retirada, utilização, consulta e cancelamento de selos digitais",
          "Corregedoria-Geral de Justiça do TJRN", "SOAP/XML (LoteDeSelos)", "Login e senha do SIEX na header SOAP (senha em Base64)",
          "publica", "SIEX", ("LOGIN", "SENHA"),
          {"homologacao": "http://siex.homologacao.tjrn.jus.br/webservice/LoteDeSelos",
           "producao": "http://selodigital.tjrn.jus.br/webservice/LoteDeSelos"},
          ("gerarLote", "transmitirLote", "consultarSelos", "cancelarLote"),
          "Manual de Integração SIEX v2.7 (fornecido pelo TJRN)",
          "Abrir chamado no Agile da CGJ/TJRN pedindo login e senha de webservice para homologação e, após teste, produção.",
          "Já implementado em integracoes/siex.py; só falta a credencial."),
    Ficha("CONECTA+RN", "CONECTA+RN", "Pedidos eletrônicos dos cartórios do RN (CN TJRN, arts. 60-L a 60-Q)",
          "Corregedoria-Geral de Justiça do TJRN", "Não publicado (REST/JSON presumido)", "Não publicada",
          "restrita", "CONECTA", ("USUARIO", "SENHA"), {}, ("receber_pedidos", "responder_pedido"), "",
          "Ofício à CGJ/TJRN pedindo a especificação técnica da CONECTA+RN e credencial de homologação.",
          "CGJ/TJRN: manual da API, URLs de homologação e produção, forma de autenticação e quais pedidos chegam por ela (PEN-15)."),
    Ficha("ONR", "ONR – SAEC (WS Ofício / certidões e títulos)", "Pedidos de certidão, títulos eletrônicos e respostas do RI",
          "Operador Nacional do Registro Eletrônico de Imóveis", "SOAP/XML (WSOficio)",
          "Chave do cartório + token de login (6 caracteres, uso único, 8 h); hash SHA-1; acesso restrito por IP",
          "restrita", "ONR", ("CHAVE",), {}, tuple(ONRWSOficio.servicos),
          "Integração da Certidão Automática (ONR, e-book) – onr.org.br",
          "Pedir a chave de integração e a liberação do IP fixo do servidor por e-mail a oficioeletronico@onr.org.br; "
          "assinatura dos anexos com certificado ICP-Brasil.",
          "ONR: WSDL e URLs de homologação e produção, liberação de IP, manual do e-Protocolo (títulos) e do SREI."),
    Ficha("CNIB", "CNIB 2.0 – Indisponibilidade de Bens", "Consulta de indisponibilidade antes de alienação/oneração",
          "ONR (Prov. CNJ 39/2014 e CNN)", "Portal web", "Certificado ICP-Brasil A3 (ou em nuvem)",
          "portal", "CNIB", (), {"producao": "https://indisponibilidade.onr.org.br"}, ("consultar_indisponibilidade",),
          "Manual CNIB 2.0 (ONR/TJBA, v1.0)", "Primeiro acesso no portal com o certificado do oficial; cadastrar prepostos.",
          "ONR: se existe API de consulta para serventias na CNIB 2.0 e como se habilitar."),
    Ficha("CENSEC", "CENSEC – CEP, RCTO e CESDI", "Comunicação de escrituras, procurações, testamentos, separações e inventários",
          "Colégio Notarial do Brasil – Conselho Federal", "Webservice (manual restrito)", "Credencial de empresa de software + certificado ICP-Brasil",
          "restrita", "CENSEC", ("TOKEN",), {}, ("comunicar_cep", "comunicar_rcto", "comunicar_cesdi", "consultar"),
          "suporte.notariado.org.br (base de soluções para integradores)",
          "O desenvolvedor preenche o formulário 'Integração Empresas de Software' do CNB-CF (CNPJ, representante, Acordo de "
          "Cooperação Técnica assinado em PDF/A) e recebe o ambiente de homologação; o tabelião pede acesso no formulário de Tabelião/Oficial.",
          "CNB-CF: manual de integração CENSEC, URLs e credenciais de homologação."),
    Ficha("e-Notariado", "e-Notariado", "Atos notariais eletrônicos, videoconferência e assinatura",
          "Colégio Notarial do Brasil – Conselho Federal", "API (manual restrito)", "Credencial de integrador + certificado notarizado/ICP-Brasil",
          "restrita", "ENOTARIADO", ("TOKEN",), {}, ("enviar_ato", "consultar_ato", "solicitar_assinatura"),
          "suporte.notariado.org.br", "Mesmo formulário de integração do CNB-CF usado para a CENSEC.",
          "CNB-CF: especificação da API e-Notariado e ambiente de homologação."),
    Ficha("DOI", "DOI – Declaração sobre Operações Imobiliárias", "Declaração mensal das operações imobiliárias à Receita Federal",
          "Receita Federal do Brasil", "Arquivo JSON importado no DOI-Web (JSON Schema 2020-12)",
          "gov.br prata/ouro + certificado do titular ou procurador (procuração digital e-CAC)",
          "portal", "DOI", (), {"producao": "https://doi.rfb.gov.br/"}, ("gerar_arquivo_doi",),
          "Manual DOI – Importação (RFB) e leiaute em doi.rfb.gov.br/api/layout-doiweb.json",
          "Titular entra no DOI-Web com gov.br e certificado; prepostos recebem procuração digital no e-CAC "
          "('Cadastrar Autorização de Acesso'). O sistema gera o JSON no leiaute e a pessoa importa e transmite. Prazo: último dia útil do mês seguinte.",
          "Nada a pedir: não há webservice; dúvidas em doi.df.cocad@rfb.gov.br."),
    Ficha("CRC", "CRC Nacional / ON-RCPN", "Certidões, comunicações, anotações e cargas entre cartórios de registro civil",
          "Arpen-Brasil / ON-RCPN", "SOAP/XML (mensagem assinada em Base64)", "XML assinado com certificado ICP-Brasil + usuário da CRC",
          "publica", "CRC", ("USUARIO", "SENHA", "CERTIFICADO", "CERTIFICADO_SENHA"),
          {"homologacao": "https://wsh.registrocivil.org.br", "producao": "https://ws.registrocivil.org.br"},
          tuple(CRC.servicos), "Manual de Webservices da CRC Nacional (Arpen-Brasil, dez/2017) e manual de cargas",
          "Cadastro da serventia na CRC (registrocivil.org.br) com certificado do oficial; pedir à Arpen-Brasil/TI o acesso ao webservice de homologação.",
          "Arpen-Brasil: versão vigente dos manuais (pós Prov. 149/2023) e credencial de homologação."),
    Ficha("SIRC", "SIRC – Sistema Nacional de Informações de Registro Civil", "Envio de nascimentos, casamentos, óbitos e natimortos",
          "Ministério da Previdência / INSS / Dataprev", "Portal web e webservice com certificado", "Certificado ICP-Brasil do cartório",
          "restrita", "SIRC", ("CERTIFICADO", "CERTIFICADO_SENHA"), {}, ("enviar_registros",),
          "sirc.gov.br (área do cartório)", "Cadastro da serventia no SIRC com certificado do oficial; prazo de envio de 1 dia útil (Lei 8.212/1991, art. 68).",
          "Dataprev/SIRC: manual do webservice de envio em lote e endereço de homologação. Alternativa: envio via CRC, que repassa ao SIRC."),
    Ficha("CENPROT", "CENPROT – Central Nacional de Protesto", "Protestos, cancelamentos e ordens judiciais (Prov. CNJ 225/2026)",
          "IEPTB-Brasil", "REST/JSON em lotes (XML subsidiário), UTF-8, ISO 8601", "Autenticação forte (mecanismo definido pela central)",
          "restrita", "CENPROT", ("TOKEN",), {}, tuple(CENPROT.rotas),
          "Provimento CNJ 225/2026, Anexo VIII (dicionário de dados)",
          "Credenciamento do tabelionato no IEPTB e pedido de acesso à API homologada.",
          "IEPTB-Brasil: rotas da API, endereço de homologação e emissão do token. O caminho das rotas no adaptador é provisório."),
    Ficha("ONRTDPJ", "ON-RTDPJ – API de Índices de RTD e RCPJ", "Envio dos índices dos atos de RTD e RCPJ",
          "Operador Nacional do RTDPJ", "REST/JSON (erros RFC 9457, Idempotency-Key, If-Match)",
          "Bearer token do Autenticador API ONRTDPJ (o CNS vem do token)", "publica", "ONRTDPJ", ("TOKEN",),
          {"homologacao": "https://indices.fpsti.com.br", "producao": "https://indices.rtdbrasil.org.br"}, tuple(ONRTDPJ.rotas),
          "API de Índices de Atos de RTD e RCPJ (nov/2026) – irtdpjbrasil.org.br",
          "Cartório habilitado na central ON-RTDPJ obtém o token no Autenticador API (manual da API para os cartórios).",
          "ON-RTDPJ: manual do Autenticador e API de pedidos eletrônicos (além dos índices)."),
    Ficha("Receita Federal", "Receita Federal – CPF no registro civil", "Inscrição de CPF no nascimento e atualização no casamento/óbito",
          "Receita Federal via convênio com a Arpen-Brasil", "Via CRC Nacional", "Mesma credencial da CRC",
          "restrita", "RFB", (), {}, ("inscrever_cpf",), "Convênio RFB × Arpen-Brasil",
          "Não há credencial direta: o CPF é emitido pela CRC no ato do registro. Basta a serventia estar integrada à CRC.",
          "Arpen-Brasil: operação de CPF no webservice da CRC. CNPJ (RCPJ) segue pela REDESIM/convênio estadual."),
    Ficha("COAF", "COAF – Siscoaf", "Comunicações de operações suspeitas e em espécie (Prov. CNJ 149/2023, PLD/FTP)",
          "Conselho de Controle de Atividades Financeiras", "Portal web (Siscoaf)", "gov.br com certificado digital (obrigatório desde 18/09/2023)",
          "portal", "COAF", (), {"producao": "https://siscoaf.coaf.gov.br"}, ("comunicar_operacao",),
          "Comunicado Siscoaf 88 (COAF, 16/06/2023)", "Habilitar a serventia no Siscoaf pelo gov.br com certificado do oficial e cadastrar o responsável por PLD.",
          "Nada a pedir: o Siscoaf não oferece webservice a notários e registradores."),
]}

CLASSES = {"ONRTDPJ": ONRTDPJ, "CENPROT": CENPROT, "CONECTA+RN": CONECTA, "e-Notariado": ENotariado, "CENSEC": CENSEC,
           "ONR": ONRWSOficio, "CRC": CRC}


def adaptador(sigla: str) -> Adaptador:
    ficha = FICHAS[sigla]
    if ficha.especificacao == "portal":
        return AdaptadorPortal(ficha)
    return CLASSES.get(sigla, AdaptadorPortal)(ficha)


# Descrição usada no catálogo de atos (catalogo/*.py) → operação técnica do adaptador.
ROTEAMENTO = [
    ("CENSEC", "rcto", "comunicar_rcto"), ("CENSEC", "consulta", "consultar"), ("CENSEC", "cesdi", "comunicar_cesdi"),
    ("CENSEC", "", "comunicar_cep"),
    ("ONR", "saec", "ObterXMLSolicitacoes_v4"), ("ONR", "srei", "FinalizarRespostaCertidao"), ("ONR", "", "ObterXMLSolicitacoes_v4"),
    ("CRC", "certid", "obter2aViaCertidaoPendente"), ("CRC", "", "carga_registro"),
    ("ONRTDPJ", "", "enviar_indice_rtd"), ("CENPROT", "", "enviar_lote_protestos"),
    ("CNIB", "", "consultar_indisponibilidade"), ("DOI", "", "gerar_arquivo_doi"), ("SIRC", "", "enviar_registros"),
    ("Receita Federal", "", "inscrever_cpf"), ("COAF", "", "comunicar_operacao"), ("e-Notariado", "", "enviar_ato"),
    ("CONECTA+RN", "", "receber_pedidos"),
]


def resolver_operacao(sigla: str, operacao: str) -> str:
    ficha = FICHAS.get(sigla)
    if ficha is None or operacao in ficha.operacoes:
        return operacao
    texto = operacao.lower()
    for s, chave, op in ROTEAMENTO:
        if s == sigla and chave in texto:
            return op
    return operacao
