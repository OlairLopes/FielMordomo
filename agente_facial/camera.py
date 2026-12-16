"""Configuracao da camera no config.json: validacao, endereco RTSP, busca pelo
MAC na rede local e teste de imagem. Sem interface (ver interface.py)."""
import ipaddress
import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

EXEMPLO = Path(__file__).with_name("config.exemplo.json")
CHAVE_EXEMPLO = "CHAVE_DE_ACESSO"
USUARIO = "admin"
PORTA = 554
TEMPO_LIMITE_MS = 10_000

# Cameras sem RTSP enviam o video por RTMP a este computador. O MediaMTX recebe
# e entrega ao agente em um endereco que so existe aqui dentro (127.0.0.1).
PASTA_MEDIAMTX = Path("C:/mediamtx")
PORTA_RTMP = 1935
PORTA_LOCAL = 8554
URL_LOCAL_RTMP = f"rtsp://127.0.0.1:{PORTA_LOCAL}/entrada"
MODELO_MEDIAMTX = """# Gerado pela tela de camera do agente facial (FielMordomo).
# Recebe o RTMP da camera e entrega RTSP so para este computador.
rtspAddress: 127.0.0.1:8554
rtspTransports: [tcp]
rtmpAddress: :1935
hls: no
webrtc: no
srt: no
moq: no
authInternalUsers:
  # so a camera envia o video
  - user: any
    ips: ['{ip_camera}']
    permissions:
      - action: publish
        path: entrada
  # so este computador assiste
  - user: any
    ips: ['127.0.0.1', '::1']
    permissions:
      - action: read
        path: entrada
paths:
  entrada:
"""


def validar_ip(texto: str) -> str:
    try:
        ip = ipaddress.IPv4Address(str(texto or "").strip())
    except ValueError:
        raise ValueError("IP inválido. Exemplo: 192.168.1.102") from None
    if not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError("Use o IP da câmera na rede local (por exemplo, 192.168.1.102).")
    return str(ip)


def validar_porta(texto) -> int:
    texto = str(texto or "").strip() or str(PORTA)
    if not (texto.isascii() and texto.isdigit() and 1 <= int(texto) <= 65535):
        raise ValueError("Porta RTSP inválida. O padrão é 554.")
    return int(texto)


def normalizar_mac(texto: str) -> str:
    """Devolve AA:BB:CC:DD:EE:FF, ou '' se o campo estiver vazio."""
    texto = str(texto or "").strip()
    if not texto:
        return ""
    if not re.fullmatch(r"[0-9A-Fa-f:.\- ]+", texto):
        raise ValueError("Endereço MAC inválido. Exemplo: 0A:1B:2C:3D:4E:5F")
    digitos = re.sub(r"[^0-9A-Fa-f]", "", texto).upper()
    if len(digitos) != 12:
        raise ValueError("O endereço MAC deve ter 12 caracteres. Exemplo: 0A:1B:2C:3D:4E:5F")
    return ":".join(digitos[i:i + 2] for i in range(0, 12, 2))


def montar_url(ip: str, chave: str, alta_resolucao=False, usuario=USUARIO, porta=PORTA) -> str:
    if not chave:
        raise ValueError("Informe a chave de acesso da câmera.")
    subtipo = 0 if alta_resolucao else 1
    return (
        f"rtsp://{quote(usuario, safe='')}:{quote(chave, safe='')}@{validar_ip(ip)}:{porta}"
        f"/cam/realmonitor?channel=1&subtype={subtipo}"
    )


def link_vlc(ip: str, alta_resolucao=False, porta=PORTA) -> str:
    """Endereco para abrir no VLC, sem usuario nem chave: o VLC pergunta ao abrir."""
    subtipo = 0 if alta_resolucao else 1
    return f"rtsp://{validar_ip(ip)}:{porta}/cam/realmonitor?channel=1&subtype={subtipo}"


def ips_deste_computador() -> list:
    """IPs deste computador na rede local."""
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    locais = []
    for ip in ips:
        try:
            locais.append(validar_ip(ip))
        except ValueError:
            continue
    return locais


def sugerir_ip_computador(ip_camera="") -> str:
    """O IP deste computador na mesma rede da camera, se houver."""
    ips = ips_deste_computador()
    rede = str(ip_camera).rpartition(".")[0]
    return next((ip for ip in ips if rede and ip.rpartition(".")[0] == rede), ips[0] if ips else "")


def validar_ip_computador(ip_computador: str, ip_camera: str) -> str:
    """O IP precisa ser deste computador: e aqui que o agente le a imagem."""
    try:
        ip = validar_ip(ip_computador)
    except ValueError:
        raise ValueError("IP do computador inválido. Use o IP dele na rede local, "
                         "por exemplo 192.168.1.108.") from None
    if ip == ip_camera:
        raise ValueError("O IP do computador não pode ser igual ao da câmera.")
    meus = ips_deste_computador()
    if meus and ip not in meus:
        raise ValueError(f"{ip} não é um IP deste computador. Use: {' ou '.join(meus)}.")
    return ip


def endereco_rtmp(ip_computador: str) -> str:
    """Endereco a digitar na camera (RTMP > Custom)."""
    return f"rtmp://{validar_ip(ip_computador)}:{PORTA_RTMP}/entrada"


def configurar_mediamtx(ip_camera: str, pasta=None) -> bool:
    """Deixa o MediaMTX aceitar video so desta camera. False se ele nao estiver instalado."""
    pasta = Path(pasta or PASTA_MEDIAMTX)
    if not (pasta / "mediamtx.exe").exists():
        return False
    (pasta / "mediamtx.yml").write_text(
        MODELO_MEDIAMTX.replace("{ip_camera}", validar_ip(ip_camera)), encoding="utf-8")
    return True


def ler_config(caminho) -> dict:
    """config.json atual ou, se ainda nao existe, o modelo de exemplo."""
    caminho = Path(caminho)
    with open(caminho if caminho.exists() else EXEMPLO, encoding="utf-8-sig") as f:
        return json.load(f)


def dados_da_camera(dados: dict) -> dict:
    """Campos da tela a partir do config.json."""
    vazio = {"ip": "", "chave": "", "alta_resolucao": False, "usuario": USUARIO, "porta": PORTA}
    try:
        partes = urlsplit(str(dados.get("rtsp_url") or ""))
        chave = unquote(partes.password or "")
        camera = {
            "ip": partes.hostname or "",
            "chave": "" if chave == CHAVE_EXEMPLO else chave,
            "alta_resolucao": parse_qs(partes.query).get("subtype", ["1"])[0] == "0",
            "usuario": unquote(partes.username or "") or USUARIO,
            "porta": partes.port or PORTA,
        }
    except ValueError:
        camera = vazio
    camera["rtmp"] = dados.get("rtsp_url") == URL_LOCAL_RTMP
    if camera["rtmp"]:
        camera.update(ip=str(dados.get("camera_ip") or ""), porta=PORTA, alta_resolucao=False)
    camera["ip_computador"] = str(dados.get("computador_ip") or "")
    camera["mac"] = str(dados.get("camera_mac") or "")
    return camera


def salvar_camera(caminho, url: str, mac: str, ip="", ip_computador="", versao=None) -> None:
    """Troca so os dados da camera; slug, chave da API e demais campos ficam."""
    caminho = Path(caminho)
    dados = ler_config(caminho)
    dados["rtsp_url"] = url
    dados["camera_mac"] = mac
    dados["camera_ip"] = ip
    dados["computador_ip"] = ip_computador
    if versao is not None:  # ultima alteracao do site aplicada aqui
        dados["camera_versao"] = versao
    temporario = caminho.with_name("config.json.tmp")
    try:
        temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporario, caminho)
    finally:
        temporario.unlink(missing_ok=True)


def interpretar_arp(saida: str) -> dict:
    """{ip: MAC} a partir da saida de `arp -a`."""
    tabela = {}
    for ip, mac in re.findall(
        r"(\d{1,3}(?:\.\d{1,3}){3})\)?\s+(?:\S+\s+)?((?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2})", saida
    ):
        tabela[ip] = normalizar_mac(mac)
    return tabela


def tabela_arp() -> dict:
    try:
        resultado = subprocess.run(
            ["arp", "-a"], capture_output=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    return interpretar_arp(resultado.stdout.decode("ascii", errors="ignore"))


def _redes_locais(ip_referencia: str):
    """Faixas /24 onde procurar: a do IP digitado e as deste computador."""
    ips = [ip_referencia]
    try:
        ips += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    redes = []
    for ip in ips:
        try:
            rede = ipaddress.ip_network(f"{validar_ip(ip)}/24", strict=False)
        except ValueError:
            continue
        if rede not in redes:
            redes.append(rede)
    return redes


def localizar_por_mac(mac: str, ip_referencia="", espera_s=3.0) -> str:
    """IP atual do aparelho com esse MAC, ou ''. Um pacote UDP vazio para cada
    endereco basta para o Windows descobrir quem esta na rede."""
    mac = normalizar_mac(mac)
    if not mac:
        raise ValueError("Informe o endereço MAC para procurar a câmera.")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for rede in _redes_locais(ip_referencia):
            for ip in rede.hosts():
                try:
                    s.sendto(b"", (str(ip), 9))
                except OSError:
                    continue
    time.sleep(espera_s)
    return next((ip for ip, m in tabela_arp().items() if m == mac), "")


def capturar_imagem(url: str):
    """Um frame da camera, ou None se ela nao abrir dentro do tempo limite."""
    import cv2

    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG, [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, TEMPO_LIMITE_MS,
        cv2.CAP_PROP_READ_TIMEOUT_MSEC, TEMPO_LIMITE_MS,
    ])
    try:
        if not cap.isOpened():
            return None
        ok, frame = cap.read()
        return frame if ok else None
    finally:
        cap.release()


def porta_responde(ip: str, porta=PORTA, limite_s=5.0) -> bool:
    try:
        with socket.create_connection((ip, porta), timeout=limite_s):
            return True
    except OSError:
        return False
