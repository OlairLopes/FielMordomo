"""Login do leitor da Biblia e a transicao para a tela de leitura."""

from modules import leitura_biblica


def _script():
    import streamlit as st
    from modules import leitura_biblica as lb
    st.session_state.setdefault("leitura_slug", "igreja-teste")
    lb.render_publico()


def _tem_css_transicao(at):
    return any("data-stale" in m.value for m in at.markdown)


def test_login_leva_a_leitura_e_esconde_restos_do_formulario(monkeypatch):
    from streamlit.testing.v1 import AppTest

    cadastro = {"nome": "Maria Leitora", "igreja_nome": "Igreja Teste",
                "origem": "leitor", "id_pessoa": 1}
    monkeypatch.setattr(leitura_biblica, "leitor_biblia_precisa_definir_senha",
                        lambda slug, tel: False)
    monkeypatch.setattr(leitura_biblica, "autenticar_leitor_biblia",
                        lambda slug, tel, senha: cadastro if senha == "certa" else None)
    monkeypatch.setattr(leitura_biblica, "listar_planos_leitura_biblica",
                        lambda: [{"id": leitura_biblica.PLANO_LEITURA_PADRAO,
                                  "nome": "Plano teste"}])
    monkeypatch.setattr(leitura_biblica, "obter_leitura_do_dia",
                        lambda dia, plano_id=None: None)

    at = AppTest.from_function(_script, default_timeout=60).run()
    assert not at.exception, at.exception
    assert not _tem_css_transicao(at)

    at.text_input[0].input("62985114235")
    at.text_input[1].input("errada")
    at.button[0].click().run()
    assert any("incorretos" in e.value for e in at.error)
    assert "leitura_cadastro" not in at.session_state
    assert not _tem_css_transicao(at)

    at.text_input[1].input("certa")
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert at.session_state["leitura_cadastro"]["nome"] == "Maria Leitora"
    assert any("Maria Leitora" in m.value for m in at.markdown)
    assert _tem_css_transicao(at)  # so na execucao logo apos o login

    assert leitura_biblica._CHAVE_TRANSICAO_LOGIN not in at.session_state

    # Execucao seguinte (leitor ja logado, sem transicao): sem o CSS. Usa um
    # AppTest novo porque o AppTest mantem os widgets do login na arvore e
    # falha ao reenviar o valor deles num novo run.
    at = AppTest.from_function(_script, default_timeout=60)
    at.session_state["leitura_cadastro"] = cadastro
    at.run()
    assert not at.exception, at.exception
    assert not _tem_css_transicao(at)
    assert len(at.text_input) == 0
    assert at.selectbox[0].value == "Plano teste"
