"""Chaves de API por igreja, com escopo.

Formato: fm_<slug>.<segredo>. O segredo nunca fica em texto: so o hash PBKDF2
(mesmo esquema das senhas), na configuracao da igreja.

Escopos:
  leitura       -> membros e aniversariantes (sem telefone)
  aniversarios  -> leitura + telefones dos aniversariantes e envio de mensagens
  biometria     -> agente de reconhecimento facial da entrada: consentimentos vigentes,
                   eventos em andamento e registro de presenca. Sem dado biometrico.
"""
import secrets
import sys

from data import repo_base as base

PREFIXO = "fm_"
ESCOPOS = {
    "leitura": "api_chave_hash",
    "aniversarios": "api_chave_aniversarios_hash",
    "biometria": "api_chave_biometria_hash",
}


def gerar_chave(slug: str, escopo: str = "leitura") -> str:
    """Cria (ou substitui) a chave do escopo. Devolve a chave completa uma unica vez."""
    if escopo not in ESCOPOS:
        raise ValueError(f"Escopo invalido: {escopo}")
    slug = base._validar_slug(slug)
    if not base.buscar_igreja_por_slug(slug):
        raise ValueError("Igreja nao encontrada ou inativa.")
    segredo = secrets.token_urlsafe(32)
    base.salvar_config_igreja(slug, ESCOPOS[escopo], base.hash_senha(segredo))
    return f"{PREFIXO}{slug}.{segredo}"


def slug_da_chave(chave: str):
    if not chave or not chave.startswith(PREFIXO) or "." not in chave:
        return None
    slug = chave[len(PREFIXO):].split(".", 1)[0]
    try:
        return base._validar_slug(slug)
    except ValueError:
        return None


def verificar_chave(chave: str):
    """Devolve (slug, escopo) se a chave for valida e a igreja estiver ativa; senao None."""
    slug = slug_da_chave(chave)
    if slug is None or not base.buscar_igreja_por_slug(slug):
        return None
    segredo = chave.split(".", 1)[1]
    for escopo, config in ESCOPOS.items():
        hash_salvo = base.obter_config_igreja(slug, config, "")
        if hash_salvo and base._verificar_senha(segredo, hash_salvo)[0]:
            return slug, escopo
    return None


if __name__ == "__main__":
    # Uso: python -m api.chaves gerar <slug> [--escopo leitura|aniversarios|biometria]
    argumentos = sys.argv[1:]
    escopo = "leitura"
    if "--escopo" in argumentos:
        i = argumentos.index("--escopo")
        escopo = argumentos[i + 1] if i + 1 < len(argumentos) else ""
        argumentos = argumentos[:i] + argumentos[i + 2:]
    if len(argumentos) == 2 and argumentos[0] == "gerar":
        try:
            print(gerar_chave(argumentos[1], escopo))
        except ValueError as ex:
            print(f"Erro: {ex}", file=sys.stderr)
            sys.exit(1)
    else:
        print("Uso: python -m api.chaves gerar <slug> [--escopo leitura|aniversarios|biometria]", file=sys.stderr)
        sys.exit(2)
