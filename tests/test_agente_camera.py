"""Troca da camera do agente facial: IP, MAC, chave e gravacao no config.json."""
import json

import pytest

from agente_facial import camera
from agente_facial import config as cfg_mod


@pytest.mark.parametrize("texto", ["0a:1b:2c:3d:4e:5f", "0A-1B-2C-3D-4E-5F", "0A1B2C3D4E5F", " 0a1b.2c3d.4e5f "])
def test_mac_aceita_formatos_comuns(texto):
    assert camera.normalizar_mac(texto) == "0A:1B:2C:3D:4E:5F"


@pytest.mark.parametrize("texto", ["0A:1B:2C", "ZZ:BA:D9:1C:14:B6", "0A:1B:2C:3D:4E:620A:1B:2C:3D:4E:61"])
def test_mac_invalido(texto):
    with pytest.raises(ValueError):
        camera.normalizar_mac(texto)


@pytest.mark.parametrize("ip", ["", "192.168.1", "192.168.1.102:554", "8.8.8.8", "127.0.0.1"])
def test_ip_precisa_ser_da_rede_local(ip):
    with pytest.raises(ValueError):
        camera.validar_ip(ip)


def test_url_protege_simbolos_e_volta_igual():
    url = camera.montar_url("192.168.1.102", "a@b#c/d:e", alta_resolucao=True)
    assert "a%40b%23c%2Fd%3Ae@192.168.1.102:554" in url and url.endswith("subtype=0")
    lido = camera.dados_da_camera({"rtsp_url": url, "camera_mac": "X"})
    assert (lido["ip"], lido["chave"], lido["alta_resolucao"]) == ("192.168.1.102", "a@b#c/d:e", True)


def test_porta_rtsp():
    assert camera.validar_porta("") == 554 and camera.validar_porta(" 8554 ") == 8554
    for ruim in ("0", "70000", "abc", "-1"):
        with pytest.raises(ValueError):
            camera.validar_porta(ruim)
    url = camera.montar_url("192.168.1.100", "x", porta=8554)
    assert camera.dados_da_camera({"rtsp_url": url})["porta"] == 8554


def test_chave_salva_nao_vai_para_outra_camera():
    from types import SimpleNamespace

    from agente_facial.interface import JanelaCamera

    def campo(valor):
        return SimpleNamespace(get=lambda: valor)

    def campos(ip, chave="", localizado=""):
        return JanelaCamera._campos(SimpleNamespace(
            ip=campo(ip), mac=campo(""), porta=campo("554"), chave=campo(chave), alta=campo(False),
            ip_localizado=localizado,
            atual={"ip": "192.168.1.100", "chave": "da-cem", "usuario": "admin", "porta": 554},
        ))[3]

    assert "da-cem@" in campos("192.168.1.100")
    assert "da-cem@" in campos("192.168.1.130", localizado="192.168.1.130")
    assert "da-103@" in campos("192.168.1.103", chave="da-103")
    with pytest.raises(ValueError, match="192.168.1.100"):
        campos("192.168.1.103")


def test_rtmp_ip_do_computador(monkeypatch):
    monkeypatch.setattr(camera.socket, "gethostbyname_ex",
                        lambda nome: (nome, [], ["8.8.4.4", "192.168.0.119", "192.168.1.108"]))
    assert camera.sugerir_ip_computador("192.168.1.100") == "192.168.1.108"
    assert camera.validar_ip_computador("192.168.1.108", "192.168.1.100") == "192.168.1.108"
    for ruim in ("8.8.8.8", "192.168.1.100", "192.168.1.50", ""):
        with pytest.raises(ValueError):
            camera.validar_ip_computador(ruim, "192.168.1.100")
    assert camera.endereco_rtmp("192.168.1.108") == "rtmp://192.168.1.108:1935/entrada"


def test_rtmp_salva_e_volta_igual(tmp_path):
    arquivo = tmp_path / "config.json"
    camera.salvar_camera(arquivo, camera.URL_LOCAL_RTMP, "0A:1B:2C:3D:4E:61", "192.168.1.100", "192.168.1.108")
    lido = camera.dados_da_camera(camera.ler_config(arquivo))
    assert lido["rtmp"] and lido["chave"] == ""
    assert (lido["ip"], lido["ip_computador"]) == ("192.168.1.100", "192.168.1.108")
    assert cfg_mod.carregar(str(arquivo)).rtsp_url == "rtsp://127.0.0.1:8554/entrada"


def test_mediamtx_aceita_so_a_camera(tmp_path):
    assert camera.configurar_mediamtx("192.168.1.100", tmp_path) is False
    (tmp_path / "mediamtx.exe").write_bytes(b"")
    assert camera.configurar_mediamtx("192.168.1.100", tmp_path) is True
    texto = (tmp_path / "mediamtx.yml").read_text(encoding="utf-8")
    assert "ips: ['192.168.1.100']" in texto and "{" not in texto


def test_link_do_vlc_nao_leva_a_chave():
    link = camera.link_vlc("192.168.1.102")
    assert link == "rtsp://192.168.1.102:554/cam/realmonitor?channel=1&subtype=1"
    assert camera.link_vlc("192.168.1.102", alta_resolucao=True).endswith("subtype=0")


def test_chave_do_exemplo_nao_conta_como_cadastrada():
    assert camera.dados_da_camera(camera.ler_config("nao-existe.json"))["chave"] == ""


def test_salvar_preserva_o_resto(tmp_path):
    arquivo = tmp_path / "config.json"
    arquivo.write_text(json.dumps({
        "slug": "igreja-a", "api_url": "https://x", "chave": "fm_a.b", "rtsp_url": "rtsp://antiga",
        "cooldown_min": 7,
    }), encoding="utf-8")
    url = camera.montar_url("192.168.1.102", "segredo")
    camera.salvar_camera(arquivo, url, "0A:1B:2C:3D:4E:5F")
    cfg = cfg_mod.carregar(str(arquivo))
    assert (cfg.slug, cfg.chave, cfg.cooldown_min, cfg.rtsp_url) == ("igreja-a", "fm_a.b", 7, url)
    assert json.loads(arquivo.read_text(encoding="utf-8"))["camera_mac"] == "0A:1B:2C:3D:4E:5F"
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]


def test_localiza_pelo_mac(monkeypatch):
    saida = "  192.168.1.1    0a-1b-2c-3d-4e-63  din\n  192.168.1.130  0a-1b-2c-3d-4e-5f  din\n"
    assert camera.interpretar_arp("? (10.0.0.5) at 0a:1b:2c:3d:4e:5f [ether]") == {"10.0.0.5": "0A:1B:2C:3D:4E:5F"}
    monkeypatch.setattr(camera, "_redes_locais", lambda ip: [])
    monkeypatch.setattr(camera, "tabela_arp", lambda: camera.interpretar_arp(saida))
    assert camera.localizar_por_mac("0A:1B:2C:3D:4E:5F", espera_s=0) == "192.168.1.130"
    assert camera.localizar_por_mac("0A:1B:2C:3D:4E:60", espera_s=0) == ""
