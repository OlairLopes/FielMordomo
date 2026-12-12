"""Gatilho diario dos parabens por WhatsApp: uma thread em segundo plano dentro do proprio servidor.

Sem servico extra e sem custo: nada de cron pago nem worker separado. Ela acorda a cada poucos
minutos e, se a igreja ligou o envio e estamos na janela do dia (hora de inicio ate 20h), chama
utils.whatsapp_aniversarios.executar_envio, que respeita limite diario, pausas e "1 vez por ano".

Limites desse jeito (de proposito):
- so roda enquanto o servico do Render estiver ligado (no plano Starter fica sempre ligado; em plano
  gratuito que "dorme" sem acessos, o envio acontece quando o servico acordar dentro da janela);
- se o servidor reiniciar, a thread sobe de novo e continua de onde parou: o banco impede repetir mensagens;
- mesmo com 2 processos rodando, a reserva no banco garante que ninguem recebe duas vezes.

Desligar tudo sem mexer em codigo: ANIVERSARIOS_AGENDADOR=0.
"""
import logging
import os
import threading

from data import repo_aniversarios as repo
from utils import whatsapp_aniversarios as wa
from utils.evolution import config_do_ambiente

LOGGER = logging.getLogger(__name__)

INTERVALO_S = 300
_iniciado = False
_trava = threading.Lock()
_concluidos = set()  # (slug, data) sem nada mais a fazer hoje: evita reler o banco a cada ciclo


def rodar_ciclo(agora=None, **kwargs):
    """Uma passada por todas as igrejas. Devolve {slug: resumo} das que tentaram enviar."""
    fixo = agora  # so os testes passam a hora; em producao cada envio usa a hora real
    agora = agora or wa.agora_local()
    resultados = {}
    for slug in repo.listar_slugs_ativos():
        chave = (slug, agora.date())
        if chave in _concluidos:
            continue
        try:
            cfg = wa.ler_config(slug)
            if not cfg["ativo"] or not (cfg["hora_inicio"] <= agora.hour < wa.HORA_FIM):
                continue
            resumo = wa.executar_envio(slug, agora=fixo, **kwargs)
        except Exception:
            LOGGER.exception("Agendador de aniversarios: erro na igreja %s.", slug)
            continue
        resultados[slug] = resumo
        if resumo["restantes"] == 0 and not resumo["parada"]:
            _concluidos.add(chave)
    return resultados


def _laco(intervalo):
    import time

    while True:
        try:
            rodar_ciclo()
        except Exception:
            LOGGER.exception("Agendador de aniversarios: ciclo falhou.")
        time.sleep(intervalo)


def iniciar(intervalo=INTERVALO_S):
    """Sobe a thread uma unica vez por processo. Devolve True se subiu agora."""
    global _iniciado
    if os.environ.get("ANIVERSARIOS_AGENDADOR", "1").strip() == "0":
        return False
    if not config_do_ambiente().configurada:
        LOGGER.info("Agendador de aniversarios: Evolution nao configurada (EVOLUTION_*), nao iniciado.")
        return False
    with _trava:
        if _iniciado:
            return False
        _iniciado = True
    threading.Thread(target=_laco, args=(intervalo,), name="agendador-aniversarios", daemon=True).start()
    LOGGER.info("Agendador de aniversarios iniciado (a cada %s s).", intervalo)
    return True
