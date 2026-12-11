# Agente de reconhecimento facial da entrada

Roda no computador da entrada, na mesma rede da câmera Intelbras iM7+ 3MP.

- Lê o stream RTSP da câmera e reconhece rostos **localmente**.
- Os vetores faciais ficam só neste computador (`agente_facial/vetores.db`).
- A nuvem recebe apenas o id do membro e do evento, e só quando há consentimento vigente e evento aberto.
- Revogar o consentimento na ficha do membro faz o agente apagar o vetor na próxima sincronização (até 10 min).

## 1. Preparar o computador

1. Instalar Python 3.11 e o Git.
2. Clonar o repositório e instalar as dependências:
   ```
   git clone <repositorio> C:\FielMordomo
   cd C:\FielMordomo
   pip install -r requirements.txt
   ```
3. Os modelos faciais (~39 MB) são baixados na primeira execução. É preciso internet nessa primeira vez.

## 2. Câmera

Confirme no manual da iM7+ 3MP o endereço do stream RTSP (formato, porta, usuário e senha) e se o RTSP está habilitado no aplicativo Mibo. Teste antes de tudo.

## 3. Chave da API

A chave é gerada no ambiente de produção (onde fica a base da igreja), por quem administra o servidor:

```
python -m api.chaves gerar <slug-da-igreja> --escopo biometria
```

A chave aparece uma única vez. Guarde-a com segurança.

## 4. Configuração

```
copy agente_facial\config.exemplo.json agente_facial\config.json
```

Preencha `slug`, `api_url`, `chave` e `rtsp_url`. Este arquivo tem a chave da API e a senha da câmera: não compartilhe nem versione.

Opcional: `id_evento` fixa o evento em que o agente registra presença. Deixe `null` para o agente escolher sozinho (veja "Qual evento recebe a presença").

## 5. Cadastrar rostos

Antes, o membro precisa ter o termo aceito na ficha (aba Biometria).

```
python -m agente_facial --config agente_facial\config.json cadastrar --id 12 --camera
```

Use `--foto arquivo.jpg` se preferir uma foto. A imagem precisa ter exatamente um rosto. O agente recusa membros sem consentimento vigente.

## 6. Rodar na entrada

Para testar no terminal:

```
python -m agente_facial --config agente_facial\config.json executar
```

Para iniciar sozinho no logon do Windows, com reinício automático a cada 1 minuto se parar e log em `agente_facial\agente.log`:

```
powershell -ExecutionPolicy Bypass -File agente_facial\instalar_tarefa.ps1 -SomenteMostrar   # confere antes
powershell -ExecutionPolicy Bypass -File agente_facial\instalar_tarefa.ps1                   # instala
powershell -ExecutionPolicy Bypass -File agente_facial\instalar_tarefa.ps1 -Remover          # remove
```

A tarefa roda como o usuário que a instalou, então o computador precisa entrar nesse usuário ao ligar.

Enquanto roda, o agente:

- registra presença apenas com evento aberto (captura habilitada e dentro da janela de horário);
- registra cada pessoa no máximo uma vez a cada `cooldown_min` minutos por evento;
- tenta de novo no frame seguinte se a nuvem não responder;
- sincroniza os consentimentos a cada `intervalo_sincronizacao_min` minutos;
- reconecta sozinho se a câmera cair.

### Qual evento recebe a presença

- Com `id_evento` no config.json: sempre esse evento, se estiver aberto. Se estiver fechado, nada é registrado.
- Sem `id_evento`: o evento aberto que começou mais recentemente (maior hora de início). Eventos sem hora de início ficam por último.

### Desempenho de referência

Medido num Intel Core de 4ª geração (2013), com frames na resolução da iM7+ 3MP (2304×1296):

| Situação | Tempo por frame |
|---|---|
| Só detecção (frame sem rosto) | ~63 ms |
| Cada rosto reconhecido | +~98 ms |
| Frame com 5 rostos | ~550 ms |

O agente analisa 1 frame por segundo (`intervalo_amostragem_s`), então até essa máquina antiga sobra folga. Meça no computador da igreja antes de diminuir esse intervalo.

## Limites conhecidos

- A taxa de acerto e de falso positivo ainda não foi medida com muitas pessoas. Antes de usar na porta, faça um teste controlado.
- Os vetores estão em um único computador. Um backup desse arquivo também é dado biométrico: trate como tal.
