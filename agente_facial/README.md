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

Confirme no manual da iM7+ 3MP o endereço do stream RTSP (formato, porta, usuário e senha) e se o RTSP está habilitado no aplicativo Mibo. Teste antes de tudo. O formato usado pelas Mibo está em "Operação em produção", abaixo.

## 3. Chave da API

A chave é gerada no ambiente de produção (onde fica a base da igreja), por quem administra o servidor:

```
python -m api.chaves gerar <slug-da-igreja> --escopo biometria
```

A chave aparece uma única vez. Guarde-a com segurança. Em produção, veja o passo a passo em "Operação em produção", abaixo.

## 4. Configuração

```
copy agente_facial\config.exemplo.json agente_facial\config.json
```

Preencha `slug`, `api_url`, `chave` e `rtsp_url`. Este arquivo tem a chave da API e a senha da câmera: não compartilhe nem versione.

### Trocar a câmera pela tela

Dê dois cliques em `agente_facial\configurar_camera.bat`. A janela permite informar o IP, o MAC, a porta RTSP e a chave de acesso da câmera, testar a imagem e salvar no `config.json`, sem alterar os demais campos.

- **Localizar pelo MAC:** encontra o IP atual da câmera se ele mudou.
- **Porta RTSP:** costuma ser 554. O número certo aparece no app Mibo em Configurações > Avançado (ou Mais) > Redes > Configurações avançadas.
- **Testar câmera:** mostra uma imagem, que não é gravada, e avisa se o IP for de um aparelho com outro MAC.
- **Copiar link para o VLC:** copia o endereço da câmera sem a chave. O VLC pede o usuário (`admin`) e a chave ao abrir.
- **RTSP ou RTMP:** use RTSP sempre que a câmera tiver. No RTMP, informe também o **IP deste computador**, que recebe as imagens (veja abaixo).
- O MAC serve só para localizar e conferir a câmera; a tela não altera o MAC nem o IP do aparelho.
- Depois de salvar, o agente que estiver rodando passa a usar a nova câmera em até 2 minutos.

### Trocar a câmera pelo site

O login da igreja vê a aba **Câmera** em Monitoramento Geo, com IP, MAC, porta e tipo de conexão. O agente busca essas alterações a cada 2 minutos e informa ao site se está recebendo imagem.

- A chave de acesso **não** vai para o site. Se o MAC for o mesmo, o agente mantém a chave e só troca o endereço.
- Se for outra câmera, a aba avisa que falta a chave: digite-a pela tela, neste computador. Até lá, o agente continua com a câmera anterior.

### Câmera sem RTSP (RTMP)

A câmera envia o vídeo a este computador e o programa gratuito MediaMTX o repassa ao agente. O vídeo não sai da rede local.

1. Baixe o MediaMTX para Windows (amd64) em https://github.com/bluenviron/mediamtx/releases e extraia em `C:\mediamtx`.
2. Na tela da câmera, escolha **RTMP**, confira o IP da câmera e o IP deste computador e clique em **Salvar**. Isso configura o MediaMTX para aceitar vídeo só dessa câmera.
3. Libere a porta no PowerShell **como administrador**, trocando o IP pelo da câmera:

```
New-NetFirewallRule -DisplayName "Camera RTMP" -Direction Inbound -Protocol TCP -LocalPort 1935 -RemoteAddress IP_DA_CAMERA -Action Allow
```

4. Abra `C:\mediamtx\mediamtx.exe`. Ele precisa ficar aberto enquanto o agente roda.
5. Clique em **Copiar endereço para a câmera** e use-o no app Mibo, em RTMP > Custom. Nunca use o endereço de um serviço externo, como o YouTube.
6. Clique em **Testar câmera**.

Reserve no roteador o IP da câmera e o deste computador. Se algum mudar, a imagem deixa de chegar.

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

## Operação em produção

### Endereço da API (`api_url`)

```
"api_url": "https://fielmordomo.com.br"
```

A API roda **no mesmo serviço do sistema no Render** (`servidor.py`), no caminho `/v1`. Não existe serviço separado nem custo a mais: ela lê e grava o mesmo banco do sistema, no mesmo disco. Tudo que não começa com `/v1` continua sendo o sistema de sempre.

Para conferir se está no ar, abra no navegador:

```
https://fielmordomo.com.br/v1/saude
```

Tem que aparecer `{"ok":true}`. Se aparecer a tela do sistema, a versão com a API ainda não foi publicada.

### Gerar a chave do agente (escopo `biometria`)

A chave precisa ser gerada **onde está o banco de produção**, ou seja, dentro do serviço no Render:

1. Render > serviço `fielmordomo` > aba **Shell**. O plano atual (Starter, pago) tem Shell; o plano Free não tem Shell nem disco. Use a Shell normal do serviço (que entra na instância que está rodando, com o disco montado), e não uma "ephemeral shell", que não é a instância do disco.
2. Rodar, trocando pelo identificador (slug) da igreja:
   ```
   python -m api.chaves gerar <slug-da-igreja> --escopo biometria
   ```
3. A chave (`fm_<slug>.<segredo>`) aparece uma única vez. Copie direto para o `config.json` do PC da entrada. Não mande por WhatsApp nem e-mail.
4. Gerar de novo **substitui** a chave anterior: o agente com a chave antiga para de funcionar até receber a nova.

Se um dia não houver Shell (por exemplo, se o serviço mudar para o plano Free), a alternativa é um botão "Gerar chave do agente facial" no painel do administrador, que mostra a chave uma vez só. Isso ainda não existe; é uma melhoria a combinar.

### URL RTSP da câmera Intelbras iM7+ (Mibo)

```
rtsp://admin:CHAVE_DE_ACESSO@IP_DA_CAMERA:554/cam/realmonitor?channel=1&subtype=0
```

- `CHAVE_DE_ACESSO`: a senha da câmera (chave de acesso da etiqueta ou a definida no app Mibo).
- `subtype=0`: stream principal (2304×1296). `subtype=1`: stream secundário, mais leve. Comece com `subtype=1` se o PC for fraco ou a rede for ruim; use `subtype=0` se os rostos estiverem pequenos demais na imagem.
- Se a senha tiver caracteres especiais, troque por códigos de URL (`@` vira `%40`, `#` vira `%23`, `:` vira `%3A`).
- Fixe o IP da câmera (desligue o DHCP no app Mibo ou reserve o IP no roteador). Se o IP mudar, o agente perde a câmera.
- Teste a URL antes no VLC (Mídia > Abrir fluxo de rede) no próprio PC da entrada.

### Termo de consentimento

O termo em uso é o "Termo de Ciência e Consentimento para Captação de Imagens e Tratamento de Dados Biométricos Faciais", versão `VERSAO_TERMO_BIOMETRIA` em `data/repo_biometria.py` (hoje `v1-2026-12`). O texto é montado por `montar_termo_biometria` com os dados da igreja e do responsável legal, cadastrados em **Minha Conta → Dados institucionais** (CNPJ, endereço, responsável, cargo e e-mail ou telefone).

Para registrar o consentimento na ficha do membro (aba Biometria):

1. Preencha os dados institucionais. Sem eles, o botão fica travado e a ficha avisa o que falta.
2. Baixe o termo em PDF ("Baixar termo para assinatura"), imprima e colha a assinatura, com AUTORIZO marcado.
3. Marque AUTORIZO e a confirmação de que o membro leu e assinou, e clique em "Registrar consentimento". Guarde a via assinada.

Se o membro marcar NÃO AUTORIZO, nada é registrado. Sem consentimento vigente, o agente não cadastra rosto nem registra presença. Se a versão voltar a começar com `rascunho`, o registro fica travado de novo.

### Checklist do PC da entrada

- [ ] Windows ligado durante os cultos, entrando sozinho no usuário que instalou a tarefa (sem suspensão/hibernação nesse horário).
- [ ] Na mesma rede da câmera (de preferência por cabo) e com internet.
- [ ] Python 3.11 e Git instalados; repositório clonado; `pip install -r requirements.txt` sem erro.
- [ ] Primeira execução com internet, para baixar os modelos faciais (~39 MB).
- [ ] URL RTSP testada no VLC nesse PC.
- [ ] `https://fielmordomo.com.br/v1/saude` mostra `{"ok":true}`.
- [ ] `agente_facial\config.json` preenchido: `slug`, `api_url`, `chave` (escopo biometria), `rtsp_url`. Arquivo fora do Git e sem compartilhar.
- [ ] Termo aprovado e consentimento registrado na ficha de cada membro (aba Biometria).
- [ ] Rostos cadastrados (`cadastrar --id N --camera` ou `--foto`).
- [ ] Teste no terminal (`executar`) com um evento aberto: a presença aparece em Eventos > Presentes e ausentes, com "Reconhecimento facial".
- [ ] Tarefa do Windows instalada (`instalar_tarefa.ps1`) e conferida depois de reiniciar o PC.
- [ ] Teste controlado com algumas pessoas (acertos, rostos não reconhecidos, falsos positivos) e ajuste de posição/zoom da câmera antes de usar na porta.
- [ ] Backup do `agente_facial\vetores.db` combinado (é dado biométrico: guardar com o mesmo cuidado).
