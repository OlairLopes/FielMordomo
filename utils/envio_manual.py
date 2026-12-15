"""Envio MANUAL de uma mensagem de WhatsApp, pela Evolution API ja usada no projeto.

So acontece quando alguem da igreja clica no botao de enviar, para uma pessoa por vez.
Nao ha fila, agendamento nem disparo automatico. Sem Evolution configurada, a tela
oferece apenas o link do WhatsApp (wa.me), que abre o WhatsApp de quem clicou.
O envio de aniversarios continua no seu proprio modulo e nao e alterado aqui.
"""
import logging
import urllib.parse

from utils.evolution import ClienteEvolution, config_do_ambiente
from utils.whatsapp_aniversarios import mascarar, normalizar_whatsapp_br

LOGGER = logging.getLogger(__name__)


def numero_whatsapp(telefone):
    """Numero no formato 55DDDNNNNNNNN ou '' se o telefone nao servir para WhatsApp."""
    return normalizar_whatsapp_br(telefone) or ""


def link_whatsapp(telefone, mensagem):
    numero = numero_whatsapp(telefone)
    if not numero:
        return ""
    return f"https://wa.me/{numero}?text={urllib.parse.quote(str(mensagem or ''))}"


def evolution_configurada(env=None):
    return config_do_ambiente(env).configurada


def enviar_whatsapp_manual(telefone, mensagem, env=None, cliente=None):
    """Envia UMA mensagem agora, a pedido de quem clicou. Devolve (ok, detalhe)."""
    numero = numero_whatsapp(telefone)
    if not numero:
        return False, "Telefone vazio ou inválido para WhatsApp."
    texto = str(mensagem or "").strip()
    if not texto:
        return False, "Mensagem vazia."
    cfg = config_do_ambiente(env)
    if not cfg.configurada:
        return False, "WhatsApp da igreja (Evolution) não configurado. Use o link do WhatsApp."
    cliente = cliente or ClienteEvolution(cfg)
    ok, detalhe, _fatal = cliente.enviar(numero, texto)
    if ok:
        LOGGER.info("Envio manual de WhatsApp para final %s concluído.", mascarar(numero))
        return True, "Mensagem enviada pelo WhatsApp da igreja."
    LOGGER.warning("Envio manual de WhatsApp para final %s falhou: %s", mascarar(numero), detalhe)
    return False, f"Não foi possível enviar ({detalhe})."
