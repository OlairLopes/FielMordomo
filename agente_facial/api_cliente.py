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
                return json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as ex:
            try:
                detalhe = json.loads(ex.read().decode("utf-8")).get("detail", "")
            except (ValueError, AttributeError):
                detalhe = ""
            raise ErroApi(ex.code, str(detalhe)) from None

    def consentimentos_ativos(self) -> list:
        return [int(i) for i in self._requisitar("GET", self._caminho("consentimentos-ativos"))["ids"]]

    def eventos_em_andamento(self) -> list:
        return self._requisitar("GET", self._caminho("eventos-em-andamento"))["eventos"]

    def registrar_presenca(self, id_cadastro: int, id_evento: int) -> dict:
        corpo = {"id_cadastro": int(id_cadastro), "id_evento": int(id_evento)}
        return self._requisitar("POST", self._caminho("presencas"), corpo)
