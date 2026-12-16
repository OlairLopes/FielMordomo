"""CLI do agente.

  python -m agente_facial --config agente_facial/config.json executar
  python -m agente_facial --config agente_facial/config.json --log agente_facial/agente.log executar
  python -m agente_facial --config agente_facial/config.json sincronizar
  python -m agente_facial --config agente_facial/config.json cadastrar --id 12 --foto foto.jpg
  python -m agente_facial --config agente_facial/config.json cadastrar --id 12 --camera
  python -m agente_facial --config agente_facial/config.json camera   (tela para trocar a camera)
"""
import argparse
import logging
import logging.handlers
import sys

import cv2

from agente_facial import config as cfg_mod
from agente_facial.api_cliente import ClienteApi, ErroApi
from agente_facial.banco_local import BancoVetores
from agente_facial.executar import abrir_camera, executar, sincronizar
from utils.reconhecimento_facial_modelo import decodificar_imagem, extrair_vetor


def _capturar_da_camera(url: str):
    cap = abrir_camera(url)
    if cap is None:
        raise SystemExit("Camera indisponivel para a captura.")
    try:
        for _ in range(15):  # descarta frames antigos do buffer
            ok, frame = cap.read()
        if not ok or frame is None:
            raise SystemExit("Nao foi possivel ler um frame da camera.")
        return frame
    finally:
        cap.release()


def _cadastrar(cfg, api, banco, id_cadastro: int, imagem) -> None:
    if id_cadastro not in api.consentimentos_ativos():
        raise SystemExit(f"Membro {id_cadastro} sem consentimento vigente. Registre o consentimento antes.")
    vetor = extrair_vetor(imagem)
    if vetor is None:
        raise SystemExit("Foi preciso exatamente um rosto na imagem. Tente outra foto.")
    banco.salvar(id_cadastro, vetor)
    print(f"Rosto do membro {id_cadastro} cadastrado neste computador.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="agente_facial")
    parser.add_argument("--config", required=True, help="caminho do config.json")
    parser.add_argument("--log", help="arquivo de log (rotativo, 5 MB x 3). Sem ele, so no terminal.")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("executar", help="roda o reconhecimento continuo na entrada")
    sub.add_parser("sincronizar", help="apaga vetores de consentimentos revogados")
    sub.add_parser("camera", help="abre a tela para trocar IP, MAC e chave da camera")
    cad = sub.add_parser("cadastrar", help="cadastra o rosto de um membro")
    cad.add_argument("--id", type=int, required=True, help="id_cadastro do membro")
    origem = cad.add_mutually_exclusive_group(required=True)
    origem.add_argument("--foto", help="arquivo de imagem com um unico rosto")
    origem.add_argument("--camera", action="store_true", help="captura um frame da camera")
    args = parser.parse_args(argv)

    if args.comando == "camera":  # antes de carregar: serve tambem para a primeira configuracao
        from agente_facial.interface import abrir

        try:
            abrir(args.config)
        except (OSError, ValueError) as ex:
            print(f"Erro na configuracao: {ex}", file=sys.stderr)
            return 2
        return 0

    handlers = [logging.StreamHandler()]
    if args.log:
        handlers.append(logging.handlers.RotatingFileHandler(
            args.log, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    try:
        cfg = cfg_mod.carregar(args.config)
    except (OSError, ValueError) as ex:
        print(f"Erro na configuracao: {ex}", file=sys.stderr)
        return 2

    banco = BancoVetores(cfg.banco_local)
    api = ClienteApi(cfg.api_url, cfg.chave, cfg.slug)

    if args.comando == "executar":
        executar(cfg, banco, api)
    elif args.comando == "sincronizar":
        sincronizar(cfg, banco, api)
    elif args.comando == "cadastrar":
        if args.camera:
            imagem = _capturar_da_camera(cfg.rtsp_url)
        else:
            with open(args.foto, "rb") as f:
                imagem = decodificar_imagem(f.read())
            if imagem is None:
                raise SystemExit("Nao foi possivel ler a imagem.")
        try:
            _cadastrar(cfg, api, banco, args.id, imagem)
        except ErroApi as ex:
            raise SystemExit(f"Erro da API: {ex}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
