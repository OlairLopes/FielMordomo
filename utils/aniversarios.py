"""Calculo de aniversariantes sem dependencia de interface (usado pela tela e pela API)."""
import datetime

import pandas as pd

FORMATOS_DATA = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")


def _parse_data_nascimento(valor):
    texto = str(valor or "").strip()
    if not texto:
        return None
    for formato in FORMATOS_DATA:
        try:
            return datetime.datetime.strptime(texto, formato).date()
        except ValueError:
            continue  # formato nao bate: tenta o proximo (esperado)
    try:
        return datetime.date.fromisoformat(texto)
    except ValueError:
        return None


def preparar_df_aniv(df_cad):
    """Filtra membros com data de nascimento valida e calcula dia, mes e idade."""
    if df_cad.empty or "data_nascimento" not in df_cad.columns or "tipo_cadastro" not in df_cad.columns:
        return pd.DataFrame()

    df = df_cad[df_cad["tipo_cadastro"].fillna("").astype(str).str.upper() == "MEMBRO"].copy()
    df = df[df["data_nascimento"].fillna("").astype(str).str.strip() != ""]
    if df.empty:
        return df

    df["dt_nasc"] = df["data_nascimento"].apply(_parse_data_nascimento)
    df = df[df["dt_nasc"].notna()].copy()
    if df.empty:
        return df

    hoje = datetime.date.today()
    df["dia_aniv"] = df["dt_nasc"].apply(lambda d: d.day)
    df["mes_aniv"] = df["dt_nasc"].apply(lambda d: d.month)
    df["idade"] = df["dt_nasc"].apply(
        lambda d: hoje.year - d.year - ((hoje.month, hoje.day) < (d.month, d.day))
    )
    df["aniv_str"] = df["dt_nasc"].apply(lambda d: d.strftime("%d/%m"))
    for coluna in ("sexo", "telefone", "nome"):
        if coluna not in df.columns:
            df[coluna] = ""
    return df


def aniversariantes_do_mes(df_aniv, mes):
    """Lista de aniversariantes de um mes (1-12), ordenada por dia e nome."""
    if df_aniv.empty:
        return df_aniv
    return df_aniv[df_aniv["mes_aniv"] == mes].sort_values(["dia_aniv", "nome"])


def aniversariantes_de_hoje(df_aniv):
    hoje = datetime.date.today()
    if df_aniv.empty:
        return df_aniv
    return df_aniv[(df_aniv["dia_aniv"] == hoje.day) & (df_aniv["mes_aniv"] == hoje.month)].sort_values("nome")


ASSINATURA_PADRAO = "Equipe pastoral"


def tratamento_por_sexo(sexo):
    sexo_up = str(sexo or "").strip().upper()
    if sexo_up.startswith("M"):
        return "irmão"
    if sexo_up.startswith("F"):
        return "irmã"
    return "irmão(ã)"


def montar_mensagem_aniversario(nome, nome_igreja, sexo="", assinatura=ASSINATURA_PADRAO):
    """Mensagem de aniversario. A assinatura vem da configuracao de cada igreja."""
    tratamento = tratamento_por_sexo(sexo)
    return (
        f"A paz do Senhor, {tratamento} {nome}!\n\n"
        f"Neste dia especial, a família {nome_igreja} se alegra por sua vida "
        f"e deseja a você um feliz aniversário.\n\n"
        f"Nossa oração é que Deus continue conduzindo seus passos, "
        f"fortalecendo sua fé e concedendo saúde, paz e alegria.\n\n"
        f"Parabéns por mais um ano de vida!\n\n"
        f"{assinatura}."
    )


def normalizar_telefone(telefone):
    """Mantem so os digitos. Devolve None se nao parecer um telefone com DDD."""
    digitos = "".join(c for c in str(telefone or "") if c.isdigit())
    if digitos.startswith("55") and len(digitos) >= 12:
        digitos = digitos[2:]
    return digitos if 10 <= len(digitos) <= 11 else None
