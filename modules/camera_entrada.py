"""Aba Camera do Monitoramento Geo: endereco da camera do reconhecimento facial.

O site nao alcanca a camera (rede da igreja). O agente no computador da entrada
busca estes dados pela API e informa se esta recebendo imagem."""
import datetime
import logging

import streamlit as st

from data.repository import obter_camera_entrada, obter_status_camera, salvar_camera_entrada

LOGGER = logging.getLogger(__name__)
MINUTOS_SEM_CONTATO = 10


def _quando(iso):
    """(texto em horario de Brasilia, minutos passados)."""
    momento = datetime.datetime.fromisoformat(iso)
    minutos = (datetime.datetime.now(datetime.timezone.utc) - momento).total_seconds() / 60
    local = momento.astimezone(datetime.timezone(datetime.timedelta(hours=-3)))
    return local.strftime("%d/%m/%Y às %H:%M"), minutos


def _mostrar_status(camera, status):
    if not status:
        st.info("O agente facial do computador da igreja ainda não se comunicou com o site.")
        return
    quando, minutos = _quando(status["em"])
    if minutos > MINUTOS_SEM_CONTATO:
        st.warning(f"Sem contato com o agente facial desde {quando}. Confira se o computador da "
                   "entrada está ligado e com internet.")
        return
    situacao = status.get("situacao")
    if situacao == "falta_chave":
        st.warning("O agente recebeu esta câmera, mas não tem a chave de acesso dela. No computador "
                   "da igreja, abra configurar_camera.bat, digite a chave, teste e salve. Até lá, "
                   "ele continua com a câmera anterior.")
    elif situacao == "erro":
        st.error("O agente não conseguiu usar estes dados. Confira os endereços. No RTMP, confira "
                 "também se o MediaMTX está instalado no computador da igreja.")
    elif camera and camera.get("versao") != status.get("versao"):
        st.info("Alteração salva. O agente aplica em até 2 minutos.")
    elif situacao == "ok":
        st.success(f"Câmera {status.get('ip', '')} funcionando. Último contato em {quando}.")
    elif situacao == "sem_imagem":
        st.error(f"O agente está ligado, mas não recebe imagem da câmera {status.get('ip', '')}. "
                 f"Último contato em {quando}.")
    else:
        st.info("O agente está conectando à câmera.")


def render_aba(slug):
    st.markdown("### 📷 Câmera da entrada")
    st.caption(
        "Endereço da câmera do reconhecimento facial na rede da igreja. A chave de acesso não é "
        "pedida aqui: por segurança, ela fica só no computador da entrada."
    )
    try:
        camera, status = obter_camera_entrada(slug), obter_status_camera(slug)
    except Exception:
        LOGGER.exception("Falha ao carregar a camera da entrada.")
        st.error("Não foi possível carregar os dados da câmera.")
        return

    if st.session_state.pop("camera_entrada_salva", False):
        st.success("Dados da câmera salvos.")
    _mostrar_status(camera, status)
    st.button("Atualizar situação", key="camera_entrada_atualizar")

    # Sem cadastro no site, sugere a camera que o agente ja usa.
    base = camera or status or {}
    tipo = st.radio(
        "Tipo de conexão",
        ["RTSP: o computador busca a imagem na câmera", "RTMP: a câmera envia a imagem ao computador"],
        index=1 if camera.get("rtmp") else 0, key="camera_entrada_tipo",
    )
    rtmp = tipo.startswith("RTMP")
    with st.form("form_camera_entrada"):
        c1, c2 = st.columns(2)
        ip = c1.text_input("IP da câmera", value=base.get("ip", ""), placeholder="192.168.1.103", max_chars=15)
        mac = c2.text_input("MAC da câmera", value=base.get("mac", ""), placeholder="0A:1B:2C:3D:4E:5F", max_chars=17)
        porta, alta, ip_computador = "", False, ""
        if rtmp:
            ip_computador = st.text_input(
                "IP do computador que recebe as imagens", value=camera.get("ip_computador", ""),
                placeholder="192.168.1.108", max_chars=15)
        else:
            porta = st.text_input("Porta RTSP", value=str(camera.get("porta") or 554), max_chars=5)
            alta = st.checkbox("Alta resolução (use se os rostos ficarem pequenos)",
                               value=bool(camera.get("alta_resolucao")))
        if st.form_submit_button("Salvar câmera", type="primary"):
            try:
                salvar_camera_entrada(slug, ip, mac, rtmp, porta, alta, ip_computador)
            except ValueError as ex:
                st.error(str(ex))
            except Exception:
                LOGGER.exception("Falha ao salvar a camera da entrada.")
                st.error("Não foi possível salvar os dados da câmera. Tente novamente.")
            else:
                st.session_state["camera_entrada_salva"] = True
                st.rerun()
    if rtmp and camera.get("rtmp"):
        st.caption("Endereço para digitar na câmera, no app Mibo, em RTMP > Custom:")
        st.code(f"rtmp://{camera['ip_computador']}:1935/entrada", language=None)
