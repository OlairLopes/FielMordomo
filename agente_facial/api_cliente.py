"""Cliente HTTP da API do FielMordomo (escopo biometria)."""
import json
import urllib.error
import urllib.parse
import urllib.request


class ErroApi(Exception):
    def __init__(self, status: int, detalhe: str):
        super().__init__(f"HTTP {status}: {detalhe}")
        self.status = status
        self.detalhe = detalhe


class RespostaInvalida(ErroApi):
    """A resposta veio, mas nao e da API (ex.: pagina HTML do site, JSON inesperado).

    E um ErroApi para que quem ja trata ErroApi nao caia; o loop do agente
    trata este caso a parte, com espera antes de tentar de novo.
    """

    def __init__(self, detalhe: str):
        super().__init__(0, detalhe)

    def __str__(self) -> str:
        return self.detalhe


class ClienteApi:
    def __init__(self, base_url: str, chave: str, slug: str, timeout: float = 10.0):
        self._base = base_url.rstrip("/")
        self._chave = chave
        self._slug = slug
        self._timeout = timeout

    def _caminho(self, sufixo: str) -> str:
        return f"{self._base}/v1/igrejas/{urllib.parse.quote(self._slug)}/biometria/{sufixo}"

    def _requisitar(self, metodo: str, url: str, corpo=None):
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        req = urllib.request.Request(url, data=dados, method=metodo)
        req.add_header("X-API-Key", self._chave)
        if dados is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                bruto = resp.read()
                tipo = (resp.headers.get("Content-Type", "") if resp.headers else "") or ""
        except urllib.error.HTTPError as ex:
            try:
                detalhe = json.loads(ex.read().decode("utf-8")).get("detail", "")
            except (ValueError, AttributeError):
                detalhe = ""
            raise ErroApi(ex.code, str(detalhe)) from None
        try:
            texto = bruto.decode("utf-8")
            dados_resp = json.loads(texto) if texto.strip() else {}
        except (ValueError, UnicodeDecodeError):
            raise RespostaInvalida(
                f"Resposta que nao e da API do FielMordomo ({url}; tipo: {tipo or 'desconhecido'}). "
                "Confira se api_url aponta para a API."
            ) from None
        if not isinstance(dados_resp, dict):
            raise RespostaInvalida(f"Resposta inesperada da API ({url}): era esperado um objeto JSON.")
        return dados_resp

    def _campo(self, dados_resp: dict, campo: str, url: str):
        if campo not in dados_resp:
            raise RespostaInvalida(f"Resposta inesperada da API ({url}): falta o campo '{campo}'.")
        return dados_resp[campo]

    def consentimentos_ativos(self) -> list:
        url = self._caminho("consentimentos-ativos")
        try:
            return [int(i) for i in self._campo(self._requisitar("GET", url), "ids", url)]
        except (TypeError, ValueError):
            raise RespostaInvalida(f"Resposta inesperada da API ({url}): lista de ids invalida.") from None

    def eventos_em_andamento(self) -> list:
        url = self._caminho("eventos-em-andamento")
        eventos = self._campo(self._requisitar("GET", url), "eventos", url)
        if not isinstance(eventos, list):
            raise RespostaInvalida(f"Resposta inesperada da API ({url}): 'eventos' nao e uma lista.")
        return eventos

    def registrar_presenca(self, id_cadastro: int, id_evento: int) -> dict:
        corpo = {"id_cadastro": int(id_cadastro), "id_evento": int(id_evento)}
        return self._requisitar("POST", self._caminho("presencas"), corpo)

    def camera(self) -> dict:
        """Endereco da camera cadastrado no site ({} se nao houver)."""
        url = self._caminho("camera")
        dados = self._campo(self._requisitar("GET", url), "camera", url)
        if not isinstance(dados, dict):
            raise RespostaInvalida(f"Resposta inesperada da API ({url}): 'camera' nao e um objeto.")
        return dados

    def informar_camera(self, situacao: str, versao: str, ip: str, mac: str) -> None:
        corpo = {"situacao": situacao, "versao": versao, "ip": ip, "mac": mac}
        self._requisitar("POST", self._caminho("camera/status"), corpo)
