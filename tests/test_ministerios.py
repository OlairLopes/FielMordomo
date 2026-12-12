"""Ministerios: sede e congregacoes, acesso da sede e plano por ministerio."""
import pytest

from data import repo_base
from data import repository as repo
from data.models import Igreja


@pytest.fixture
def banco(tmp_path, monkeypatch):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(repo_base, "DATA_DIR", dados)
    monkeypatch.setattr(repo_base, "MASTER_DB", dados / "master.db")
    monkeypatch.setattr(repo_base, "TENANTS_DIR", dados / "tenants")
    monkeypatch.setattr(repo_base, "LOGOS_DIR", dados / "logos")
    monkeypatch.setattr(repo_base, "BACKUP_DIR", dados / "backups")
    repo.inicializar_master()
    return dados


def _igreja(slug, plano="basico"):
    return repo.criar_igreja(Igreja(nome=f"Igreja {slug}", slug=slug, email_admin="a@exemplo.com",
                                    senha_hash=repo.hash_senha("senha-forte-123"), plano=plano))


def _id_padrao():
    mins = repo.listar_ministerios(incluir_inativos=True)
    return int(mins[mins["slug"] == repo_base.MINISTERIO_PADRAO_SLUG].iloc[0]["id"])


@pytest.fixture
def minacu(banco):
    """Ministerio com uma sede e duas congregacoes."""
    id_min = repo.criar_ministerio("Assembleia de Deus Minacu")
    sede = _igreja("ad-minacu-sede")
    c1 = _igreja("ad-minacu-vila")
    c2 = _igreja("ad-minacu-centro")
    repo.vincular_igreja_ministerio(id_min, sede, "sede")
    repo.vincular_igreja_ministerio(id_min, c1, "congregacao")
    repo.vincular_igreja_ministerio(id_min, c2, "congregacao")
    return {"id": id_min, "sede": sede, "c1": c1, "c2": c2}


def test_igreja_nova_entra_no_ministerio_principal_como_congregacao(banco):
    _igreja("avulsa")
    igrejas = repo.listar_igrejas_ministerio(_id_padrao())
    assert igrejas[igrejas["slug"] == "avulsa"].iloc[0]["tipo_unidade"] == "congregacao"


def test_ministerio_lista_sede_primeiro(minacu):
    igrejas = repo.listar_igrejas_ministerio(minacu["id"])
    assert list(igrejas["slug"])[0] == "ad-minacu-sede"
    assert len(igrejas) == 3


def test_ministerio_tem_uma_unica_sede(minacu):
    repo.vincular_igreja_ministerio(minacu["id"], minacu["c1"], "sede")
    igrejas = repo.listar_igrejas_ministerio(minacu["id"]).set_index("slug")
    assert igrejas.loc["ad-minacu-vila", "tipo_unidade"] == "sede"
    assert igrejas.loc["ad-minacu-sede", "tipo_unidade"] == "congregacao"


def test_ministerio_principal_nao_aceita_sede(banco):
    id_igreja = _igreja("avulsa")
    with pytest.raises(ValueError, match="nao tem sede"):
        repo.vincular_igreja_ministerio(_id_padrao(), id_igreja, "sede")


def test_ministerio_da_sede_so_para_a_sede(minacu):
    assert repo.ministerio_da_sede("ad-minacu-sede")["id"] == minacu["id"]
    assert repo.ministerio_da_sede("ad-minacu-vila") is None
    assert repo.ministerio_da_sede("nao-existe") is None


def test_sede_forcada_no_ministerio_principal_nao_ganha_acesso(banco):
    """Mesmo que o banco tenha uma 'sede' no Ministerio Principal, ela nao ve o painel."""
    _igreja("avulsa")
    with repo_base._conn(repo_base.MASTER_DB) as conn:
        conn.execute("UPDATE ministerio_igrejas SET tipo_unidade='sede'")
    assert repo.ministerio_da_sede("avulsa") is None


def test_ministerio_inativo_nao_da_acesso_a_sede(minacu):
    with repo_base._conn(repo_base.MASTER_DB) as conn:
        conn.execute("UPDATE ministerios SET ativo=0 WHERE id=?", (minacu["id"],))
    assert repo.ministerio_da_sede("ad-minacu-sede") is None


def test_desvincular_devolve_ao_ministerio_principal(minacu):
    repo.desvincular_igreja_ministerio(minacu["sede"])
    assert repo.ministerio_da_sede("ad-minacu-sede") is None
    igrejas = repo.listar_igrejas_ministerio(_id_padrao())
    assert igrejas[igrejas["slug"] == "ad-minacu-sede"].iloc[0]["tipo_unidade"] == "congregacao"


# ─── plano por ministerio (item 3) ────────────────────────────────────

def test_sem_plano_no_ministerio_cada_igreja_usa_o_proprio(minacu):
    assert repo.plano_efetivo("ad-minacu-vila") == "basico"


def test_plano_do_ministerio_vale_para_todas_as_igrejas(minacu):
    repo.definir_plano_ministerio(minacu["id"], "premium")
    for slug in ("ad-minacu-sede", "ad-minacu-vila", "ad-minacu-centro"):
        assert repo.plano_efetivo(slug) == "premium"


def test_plano_vazio_volta_ao_plano_de_cada_igreja(minacu):
    repo.definir_plano_ministerio(minacu["id"], "premium")
    repo.definir_plano_ministerio(minacu["id"], "")
    assert repo.plano_efetivo("ad-minacu-vila") == "basico"


def test_igreja_desvinculada_volta_ao_proprio_plano(minacu):
    repo.definir_plano_ministerio(minacu["id"], "premium")
    repo.desvincular_igreja_ministerio(minacu["c1"])
    assert repo.plano_efetivo("ad-minacu-vila") == "basico"


def test_plano_invalido_e_recusado(minacu):
    with pytest.raises(ValueError, match="Plano invalido"):
        repo.definir_plano_ministerio(minacu["id"], "ouro")


def test_ministerio_principal_nao_tem_plano(banco):
    with pytest.raises(ValueError, match="nao tem plano"):
        repo.definir_plano_ministerio(_id_padrao(), "premium")


def test_limite_de_membros_segue_o_plano_do_ministerio(minacu):
    antes = repo._limite_membros_da_igreja("ad-minacu-vila")
    repo.definir_plano_ministerio(minacu["id"], "premium")
    depois = repo._limite_membros_da_igreja("ad-minacu-vila")
    assert antes == 50
    assert depois is None  # premium: ilimitado


def test_listar_ministerios_traz_o_plano(minacu):
    repo.definir_plano_ministerio(minacu["id"], "profissional")
    mins = repo.listar_ministerios().set_index("id")
    assert mins.loc[minacu["id"], "plano"] == "profissional"


# ─── menu, sessao e painel da sede (itens 2 e 3) ──────────────────────

def test_menu_so_mostra_painel_do_ministerio_para_a_sede(minacu):
    import sistema as app
    assert "ministerio" in app._paginas_igreja({"slug": "ad-minacu-sede"})
    assert "ministerio" not in app._paginas_igreja({"slug": "ad-minacu-vila"})


def test_painel_do_ministerio_nao_e_liberavel_para_outros_usuarios():
    import sistema as app
    assert "ministerio" not in app.PAGINAS_LIBERAVEIS


def test_sessao_recebe_o_plano_do_ministerio(minacu):
    from modules.auth import _com_plano_efetivo
    repo.definir_plano_ministerio(minacu["id"], "premium")
    sessao = _com_plano_efetivo({"slug": "ad-minacu-vila", "plano": "basico"})
    assert sessao["plano"] == "premium"
    assert sessao["plano_proprio"] == "basico"


def _rodar_painel(slug):
    from streamlit.testing.v1 import AppTest

    def script(slug_logado):
        import streamlit as st
        from modules import painel_ministerio
        st.session_state["igreja"] = {"slug": slug_logado}
        painel_ministerio.render()

    return AppTest.from_function(script, args=(slug,), default_timeout=60).run()


def test_painel_recusa_congregacao(minacu):
    at = _rodar_painel("ad-minacu-vila")
    assert any("exclusivo da sede" in e.value for e in at.error)


def test_painel_da_sede_mostra_so_o_proprio_ministerio(minacu):
    at = _rodar_painel("ad-minacu-sede")
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    assert len(at.selectbox) == 0  # sem seletor de ministerio
    assert any("Assembleia de Deus Minacu" in m.value for m in at.markdown)


def test_aba_ministerios_do_admin_renderiza(minacu):
    from streamlit.testing.v1 import AppTest

    def script():
        from admin.ministerios import render_ministerios
        render_ministerios()

    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.exception, at.exception
    rotulos = at.selectbox(key="admin_ministerio_sel").options
    assert any("Minacu" in r for r in rotulos)
    assert any("Principal" in r for r in rotulos)

    # Seleciona o Ministerio Principal: sem sede nem plano.
    principal = next(r for r in rotulos if "Principal" in r)
    at.selectbox(key="admin_ministerio_sel").select(principal).run()
    assert not at.exception, at.exception
    assert any("não tem sede nem plano" in i.value for i in at.info)


def test_renomear_ministerio_mantem_slug_e_vinculos(minacu):
    novo = repo.renomear_ministerio(minacu["id"], "  AD Minaçu - Sede Campo  ")
    assert novo == "AD Minaçu - Sede Campo"
    mins = repo.listar_ministerios()
    linha = mins[mins["id"] == minacu["id"]].iloc[0]
    assert linha["nome"] == "AD Minaçu - Sede Campo"
    assert linha["slug"] == "assembleia-de-deus-minacu"
    assert repo.ministerio_da_sede("ad-minacu-sede")["nome"] == "AD Minaçu - Sede Campo"


def test_renomear_ministerio_recusa_vazio_e_repetido(minacu):
    repo.criar_ministerio("Outro Ministerio")
    with pytest.raises(ValueError):
        repo.renomear_ministerio(minacu["id"], "   ")
    with pytest.raises(ValueError):
        repo.renomear_ministerio(minacu["id"], "outro ministerio")
    with pytest.raises(ValueError):
        repo.renomear_ministerio(99999, "Qualquer")
