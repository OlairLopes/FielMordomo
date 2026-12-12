# Parabéns de aniversário por WhatsApp (Evolution API)

O sistema envia, no dia do aniversário, uma mensagem de parabéns aos membros ativos, pelo WhatsApp conectado
na Evolution API. Sem serviço novo, sem banco novo e sem custo extra: roda dentro do mesmo servidor do Render
e grava no mesmo banco SQLite de cada igreja.

## O que Olair precisa configurar no Render (Environment)

Só os **nomes** estão aqui; os valores ficam apenas no painel do Render.

| Variável | O que é |
| --- | --- |
| `EVOLUTION_URL` | endereço do servidor Evolution |
| `EVOLUTION_API_KEY` | chave da API da Evolution |
| `EVOLUTION_INSTANCIA` | nome da instância conectada ao WhatsApp da igreja |
| `ANIVERSARIOS_AGENDADOR` | opcional. `0` desliga o envio automático diário (padrão: ligado, se as 3 acima existirem) |
| `FIELMORDOMO_TZ` | opcional. Fuso do envio (padrão `America/Sao_Paulo`) |

Depois de salvar as variáveis, o Render reinicia o serviço sozinho.

## Como usar (login da igreja → Aniversários → "📲 Parabéns automáticos")

1. Conferir o status ("Servidor Evolution configurado") e clicar em **Verificar conexão do WhatsApp**.
2. Revisar o **texto da mensagem**. Variáveis: `{nome}`, `{primeiro_nome}`, `{tratamento}` (irmão/irmã), `{igreja}`, `{assinatura}`.
   A assinatura é a mesma já usada pela API (`assinatura_mensagens`).
3. Ajustar **limite por dia** (padrão 50) e **hora de início** (padrão 9h) e salvar.
4. Ligar **Envio automático ligado** (vem DESLIGADO) e salvar.
5. A **Prévia de hoje** mostra quem receberia e como a mensagem chega. **Enviar agora** dispara na hora, em segundo plano.

## Regras de segurança (para não banir o número)

- Desligado por padrão, por igreja. Só o login principal da igreja liga/desliga e muda o texto.
- Só membros **ativos**, que **não pediram para sair** (opt-out) e com **celular válido** (fixo e número inválido são ignorados).
  Números são normalizados para `55DDD9NNNNNNNN`.
- **Uma mensagem por membro por ano**. O registro é gravado no banco (tabela `whatsapp_aniversarios`) **antes** de enviar:
  reiniciar o servidor, clicar duas vezes ou ter dois processos nunca repete a mensagem.
- **Pausa aleatória de 20 a 60 s** entre uma pessoa e outra e **limite diário** configurável.
- Falha de rede/Evolution: até 3 tentativas por membro, com 1 hora entre elas. **3 falhas seguidas**, WhatsApp
  desconectado ou chave inválida (401/403/404) param o envio.
- Quem faz aniversário em 29/02 recebe em 28/02 nos anos comuns.
- Quem ficou pendente **ontem** (limite diário ou servidor fora do ar) ainda recebe hoje; mais antigo que isso, não.
- O log mostra só os 4 últimos dígitos do celular e nunca a chave.

## Como o envio diário funciona (e a troca)

Uma thread em segundo plano, iniciada uma única vez junto com o servidor (`app.py`), acorda a cada 5 minutos.
Se a igreja ligou o envio e a hora está entre o início configurado e 20h, ela envia os pendentes do dia.

- Vantagem: nada extra para pagar ou manter.
- Limite: só roda enquanto o serviço do Render estiver ligado. No plano Starter o serviço fica sempre ligado.
  Se o serviço reiniciar, a thread volta sozinha e o banco impede repetir mensagens.
- Se um dia quiser algo mais robusto (cron externo, fila), a função `utils.whatsapp_aniversarios.executar_envio` já é independente da tela.

## Para desfazer

- Desligar numa igreja: desmarcar "Envio automático ligado".
- Desligar o gatilho no servidor todo: `ANIVERSARIOS_AGENDADOR=0`.
- Remover as variáveis `EVOLUTION_*`: nada é enviado.
