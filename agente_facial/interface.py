"""Janela para trocar a camera do agente (IP, MAC e chave de acesso).

Roda no computador da entrada. A chave fica so no config.json local e a imagem
do teste aparece na tela, sem ser gravada."""
import base64
import threading
import tkinter as tk
from tkinter import ttk

from agente_facial import camera

AZUL, VERDE, VERMELHO, LARANJA = "#185FA5", "#1D7A55", "#B91C1C", "#B45309"
LARGURA_PREVIA = 480


def testar(ip, porta, mac, url):
    """(mensagem, cor, imagem, mac_encontrado). Nao mostra a URL, que contem a chave."""
    responde = camera.porta_responde(ip, porta)
    encontrado = camera.tabela_arp().get(ip, "")
    if not responde and encontrado:
        return (f"O aparelho está na rede (MAC {encontrado}), mas não responde na porta RTSP {porta}. "
                "No app Mibo, abra Configurações > Avançado (ou Mais) > Redes > Configurações avançadas "
                "e confira a Porta RTSP. Se houver a opção ONVIF em Avançado, ative-a.",
                VERMELHO, None, encontrado)
    if not responde:
        return ("Nenhum aparelho respondeu nesse IP. Confira se a câmera está ligada e na mesma "
                "rede. Se o IP mudou, use \"Localizar pelo MAC\".", VERMELHO, None, "")
    imagem = camera.capturar_imagem(url)
    if imagem is None:
        texto = ("A câmera respondeu, mas não enviou imagem. Digite de novo a chave de acesso "
                 "desta câmera.")
        if mac and encontrado and mac != encontrado:
            texto += f" Atenção: o MAC deste IP é {encontrado}, diferente do informado."
        return texto, VERMELHO, None, encontrado
    if mac and encontrado and mac != encontrado:
        return (f"A imagem abriu, mas esse IP é de outro aparelho (MAC {encontrado}). "
                "Confira se é a câmera certa.", LARANJA, imagem, encontrado)
    return "Câmera funcionando. Confira a imagem e clique em Salvar.", VERDE, imagem, encontrado


def testar_rtmp(ip_camera):
    """Como testar(), para a camera que envia o video a este computador."""
    if not camera.porta_responde("127.0.0.1", camera.PORTA_LOCAL, limite_s=2):
        return ("O programa que recebe as imagens está fechado. Abra "
                f"{camera.PASTA_MEDIAMTX / 'mediamtx.exe'} e teste de novo.", VERMELHO, None, "")
    encontrado = camera.tabela_arp().get(ip_camera, "")
    imagem = camera.capturar_imagem(camera.URL_LOCAL_RTMP)
    if imagem is None:
        return ("Nenhuma imagem chegou a este computador. Clique em Salvar, confira o endereço "
                "RTMP (Custom) na câmera e se o firewall do Windows libera a porta "
                f"{camera.PORTA_RTMP} para o IP {ip_camera}.", VERMELHO, None, encontrado)
    return "Câmera funcionando. Confira a imagem e clique em Salvar.", VERDE, imagem, encontrado


class JanelaCamera:
    def __init__(self, raiz, caminho_config):
        self.raiz, self.caminho = raiz, caminho_config
        self.ip_localizado = ""
        self.atual = camera.dados_da_camera(camera.ler_config(caminho_config))
        raiz.title("FielMordomo - Câmera do agente facial")
        raiz.resizable(False, False)

        self.ip = tk.StringVar(value=self.atual["ip"])
        self.mac = tk.StringVar(value=self.atual["mac"])
        self.porta = tk.StringVar(value=str(self.atual["porta"]))
        self.chave = tk.StringVar()
        self.alta = tk.BooleanVar(value=self.atual["alta_resolucao"])
        self.rtmp = tk.BooleanVar(value=self.atual["rtmp"])
        self.ip_computador = tk.StringVar(
            value=self.atual["ip_computador"] or camera.sugerir_ip_computador(self.atual["ip"]))

        quadro = ttk.Frame(raiz, padding=16)
        quadro.grid()
        ttk.Label(quadro, text="Câmera da entrada", font=("Segoe UI", 14, "bold")).grid(
            columnspan=2, sticky="w", pady=(0, 10))
        dica = "em branco = manter a atual" if self.atual["chave"] else "etiqueta da câmera ou app Mibo"
        for linha, (texto, valor) in enumerate((
            ("RTSP: o computador busca a imagem na câmera", False),
            ("RTMP: a câmera envia a imagem ao computador", True),
        ), start=1):
            ttk.Radiobutton(
                quadro, text=texto, value=valor, variable=self.rtmp, command=self._ajustar_campos,
            ).grid(row=linha, columnspan=2, sticky="w")
        self.so_rtsp, self.so_rtmp = [], []
        for linha, (rotulo, variavel, oculto, grupo) in enumerate((
            ("IP da câmera", self.ip, "", None),
            ("MAC da câmera", self.mac, "", None),
            ("Porta RTSP (padrão 554)", self.porta, "", self.so_rtsp),
            (f"Chave de acesso ({dica})", self.chave, "•", self.so_rtsp),
            ("IP deste computador (recebe as imagens)", self.ip_computador, "", self.so_rtmp),
        ), start=3):
            nome = ttk.Label(quadro, text=rotulo)
            nome.grid(row=linha, column=0, sticky="w", pady=4, padx=(0, 12))
            entrada = ttk.Entry(quadro, textvariable=variavel, width=30, show=oculto)
            entrada.grid(row=linha, column=1, sticky="we")
            if grupo is not None:
                grupo += [nome, entrada]
            if variavel is self.chave:
                campo_chave = entrada
        self.ver_chave = tk.BooleanVar(value=False)
        mostrar = ttk.Checkbutton(
            quadro, text="Mostrar a chave digitada", variable=self.ver_chave,
            command=lambda: campo_chave.config(show="" if self.ver_chave.get() else "•"))
        mostrar.grid(row=9, columnspan=2, sticky="w")
        self.so_rtsp.append(mostrar)
        alta = ttk.Checkbutton(
            quadro, text="Alta resolução (use se os rostos ficarem pequenos)", variable=self.alta)
        alta.grid(row=8, columnspan=2, sticky="w", pady=6)
        self.so_rtsp.append(alta)

        barra = ttk.Frame(quadro)
        barra.grid(row=10, columnspan=2, sticky="w", pady=6)
        self.botoes = [
            ttk.Button(barra, text="Localizar pelo MAC", command=self.localizar),
            ttk.Button(barra, text="Testar câmera", command=self.testar),
            ttk.Button(barra, text="Copiar link para o VLC", command=self.copiar_link),
            ttk.Button(barra, text="Salvar", command=self.salvar),
        ]
        for coluna, botao in enumerate(self.botoes):
            botao.grid(row=0, column=coluna, padx=(0, 8))

        self.mensagem = tk.Label(quadro, wraplength=LARGURA_PREVIA, justify="left", anchor="w")
        self.mensagem.grid(row=11, columnspan=2, sticky="w", pady=6)
        self.previa = tk.Label(quadro)
        self.previa.grid(row=12, columnspan=2)
        self._ajustar_campos()

    def _ajustar_campos(self):
        mostrar, esconder = (
            (self.so_rtmp, self.so_rtsp) if self.rtmp.get() else (self.so_rtsp, self.so_rtmp))
        for item in esconder:
            item.grid_remove()
        for item in mostrar:
            item.grid()
        self.botoes[2].config(
            text="Copiar endereço para a câmera" if self.rtmp.get() else "Copiar link para o VLC")
        self.avisar("")

    def _campos_rtmp(self):
        ip, mac = camera.validar_ip(self.ip.get()), camera.normalizar_mac(self.mac.get())
        return ip, mac, camera.validar_ip_computador(self.ip_computador.get(), ip)

    def avisar(self, texto, cor=AZUL):
        self.mensagem.config(text=texto, fg=cor)

    def _campos(self):
        ip, mac = camera.validar_ip(self.ip.get()), camera.normalizar_mac(self.mac.get())
        porta = camera.validar_porta(self.porta.get())
        chave = self.chave.get().strip()
        if not chave and self.atual["chave"]:
            # A chave salva so serve para a mesma camera: mesmo IP, ou IP novo achado pelo MAC.
            if ip not in (self.atual["ip"], self.ip_localizado):
                raise ValueError(
                    f"A chave salva é da câmera {self.atual['ip']}. Digite a chave de acesso "
                    f"da câmera {ip}.")
            chave = self.atual["chave"]
        url = camera.montar_url(
            ip, chave, self.alta.get(),
            self.atual["usuario"], porta,
        )
        return ip, porta, mac, url

    def _em_segundo_plano(self, tarefa, ao_terminar):
        for botao in self.botoes:
            botao.state(["disabled"])
        saida = {}

        def rodar():
            try:
                saida["valor"] = tarefa()
            except Exception as ex:
                saida["erro"] = type(ex).__name__

        linha = threading.Thread(target=rodar, daemon=True)
        linha.start()

        def verificar():
            if linha.is_alive():
                self.raiz.after(100, verificar)
                return
            for botao in self.botoes:
                botao.state(["!disabled"])
            if "erro" in saida:
                self.avisar(f"Não foi possível concluir ({saida['erro']}).", VERMELHO)
            else:
                ao_terminar(saida["valor"])

        verificar()

    def localizar(self):
        try:
            mac = camera.normalizar_mac(self.mac.get())
            if not mac:
                raise ValueError("Informe o endereço MAC para procurar a câmera.")
        except ValueError as ex:
            self.avisar(str(ex), VERMELHO)
            return
        ip = self.ip.get()
        self.avisar("Procurando a câmera na rede...")

        def terminar(encontrado):
            if encontrado:
                self.ip.set(encontrado)
                self.ip_localizado = encontrado if mac == self.atual["mac"] else ""
                self.avisar(f"Câmera encontrada no IP {encontrado}. Teste antes de salvar.", VERDE)
            else:
                self.avisar("Nenhum aparelho com esse MAC foi encontrado. Confira se a câmera "
                            "está ligada e na mesma rede.", VERMELHO)

        self._em_segundo_plano(lambda: camera.localizar_por_mac(mac, ip), terminar)

    def testar(self):
        try:
            if self.rtmp.get():
                ip, mac, _ = self._campos_rtmp()
            else:
                ip, porta, mac, url = self._campos()
        except ValueError as ex:
            self.avisar(str(ex), VERMELHO)
            return
        self._mostrar(None)
        self.avisar("Testando a câmera...")

        def terminar(resultado):
            texto, cor, imagem, encontrado = resultado
            if imagem is not None and not mac and encontrado:
                self.mac.set(encontrado)
            self._mostrar(imagem)
            self.avisar(texto, cor)

        if self.rtmp.get():
            self._em_segundo_plano(lambda: testar_rtmp(ip), terminar)
        else:
            self._em_segundo_plano(lambda: testar(ip, porta, mac, url), terminar)

    def copiar_link(self):
        try:
            if self.rtmp.get():
                endereco = camera.endereco_rtmp(self._campos_rtmp()[2])
                self.raiz.clipboard_clear()
                self.raiz.clipboard_append(endereco)
                self.avisar(
                    f"Endereço copiado:\n{endereco}\nNo app Mibo, abra Configurações > Avançado > "
                    "Redes > RTMP, escolha Custom e use esse endereço.", VERDE)
                return
            link = camera.link_vlc(
                self.ip.get(), self.alta.get(), camera.validar_porta(self.porta.get()))
        except ValueError as ex:
            self.avisar(str(ex), VERMELHO)
            return
        self.raiz.clipboard_clear()
        self.raiz.clipboard_append(link)
        self.avisar(
            f"Link copiado, sem a chave:\n{link}\nNo VLC, abra Mídia > Abrir fluxo de rede e cole. "
            f"Quando ele pedir o login, use o usuário {self.atual['usuario']} e a chave de acesso.", VERDE)

    def _mostrar(self, imagem):
        self.foto = None
        if imagem is not None:
            import cv2

            altura = max(1, round(imagem.shape[0] * LARGURA_PREVIA / imagem.shape[1]))
            ok, png = cv2.imencode(".png", cv2.resize(imagem, (LARGURA_PREVIA, altura)))
            if ok:
                self.foto = tk.PhotoImage(master=self.raiz, data=base64.b64encode(png.tobytes()))
        self.previa.config(image=self.foto or "")

    def salvar(self):
        try:
            instalado = True
            if self.rtmp.get():
                ip, mac, ip_computador = self._campos_rtmp()
                instalado = camera.configurar_mediamtx(ip)
                camera.salvar_camera(self.caminho, camera.URL_LOCAL_RTMP, mac, ip, ip_computador)
            else:
                ip, _, mac, url = self._campos()
                camera.salvar_camera(self.caminho, url, mac, ip)
        except ValueError as ex:
            self.avisar(str(ex), VERMELHO)
            return
        except OSError as ex:
            self.avisar(f"Não foi possível gravar a configuração ({type(ex).__name__}).", VERMELHO)
            return
        self.atual = camera.dados_da_camera(camera.ler_config(self.caminho))
        self.chave.set("")
        self.mac.set(mac)
        if not instalado:
            self.avisar("Configuração salva, mas falta instalar neste computador o programa que "
                        f"recebe as imagens (MediaMTX), em {camera.PASTA_MEDIAMTX}. "
                        "Veja o README do agente.", LARANJA)
            return
        self.avisar("Configuração salva. Se o agente facial estiver rodando, ele passa a usar "
                    "esta câmera em até 2 minutos.", VERDE)


def abrir(caminho_config) -> None:
    raiz = tk.Tk()
    JanelaCamera(raiz, caminho_config)
    raiz.mainloop()
