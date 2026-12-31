"""O leitor do .docx: regras que separam as questões e a fidelidade do texto.

As variações testadas aqui saíram dos simulados reais da equipe (05, 03 e
"Camada N"), medidos antes de o importador existir.
"""

import pytest

from app.errors import RegraDeNegocio
from app.leitor_docx import ParteDaQuestao, ler_docx, separar_questoes
from tests.docx_de_teste import corrida, docx, figura, p, questao, tabela


def _ler(*blocos, **kwargs):
    documento = ler_docx(docx(*blocos, **kwargs))
    return documento, separar_questoes(documento.blocos)


def test_separa_questoes_nos_dois_formatos_de_gabarito():
    _, leitura = _ler(
        p("SIMULADO 07"),
        *questao(1, "Qual o reagente?", "B", ["a) Errada: não reage.", "1. Metanol: combustível."]),
        *questao(2, "Qual a cadeia?", "C", ["Normal e saturada."], marcador="LETRA "),
    )

    assert leitura.titulo == "SIMULADO 07"
    assert [(q.numero, q.gabarito, q.completa) for q in leitura.questoes] == [(1, "B", True), (2, "C", True)]
    primeira = leitura.questoes[0].como_entrada()
    assert primeira["alternativas"]["E"] == "alternativa e da 1"
    # O que parece alternativa ou questão numerada dentro da resolução continua resolução.
    assert "a) Errada" in primeira["resolucao_comentada"].replace("\\", "")
    assert "Metanol" in primeira["resolucao_comentada"]


def test_alternativas_em_figura_e_figura_no_enunciado():
    documento, leitura = _ler(
        p("01. Observe a estrutura:"), p(figura()),
        *questao(1, "", "E", ["A E é aldeído."], figuras_nas_alternativas=True)[1:],
    )

    q = leitura.questoes[0]
    assert q.completa
    assert q.como_entrada()["alternativas"]["A"] == "![](figura:f1)"
    assert q.figuras["f1"] == ParteDaQuestao.ENUNCIADO, "a primeira aparição decide a parte"
    assert len(documento.figuras) == 1, "a mesma mídia usada várias vezes vira uma figura só"


def test_indice_e_expoente_viram_unicode_e_o_que_nao_cabe_vira_latex():
    documento, _ = _ler(p("CO", corrida("3", "subscript"), corrida("2-", "superscript"),
                          corrida("(aq)", "subscript"), " e ", corrida("99m", "superscript"), "Tc"))

    texto = documento.blocos[0].texto
    assert texto.startswith("CO₃²⁻")
    assert "$_{\\text{(aq)}}$" in texto, "o 'q' não tem índice em Unicode"
    assert "⁹⁹ᵐTc" in texto


def test_equacao_do_word_vira_latex():
    equacao = (
        "<m:oMath><m:sPre><m:sub><m:r><m:t>42</m:t></m:r></m:sub>"
        "<m:sup><m:r><m:t>99</m:t></m:r></m:sup><m:e><m:r><m:t>Mo</m:t></m:r></m:e></m:sPre>"
        "<m:r><m:t>​→</m:t></m:r>"
        "<m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f>"
        "</m:oMath>"
    )
    documento, _ = _ler(f"<w:p>{equacao}</w:p>")

    assert documento.blocos[0].texto == "${}_{42}^{99}{\\text{Mo}}\\rightarrow \\frac{1}{2}$"


def test_tabela_vira_markdown_e_texto_do_word_nao_vira_marcacao():
    documento, _ = _ler(tabela(("Íon", "mg/L"), ("Na*", "1,20 | 2")), p("R$ 5 e 2_3"))

    assert documento.blocos[0].texto.splitlines() == [
        "| Íon | mg/L |", "| --- | --- |", "| Na\\* | 1,20 \\| 2 |"
    ]
    assert documento.blocos[1].texto == "R\\$ 5 e 2\\_3"


def test_questao_que_para_na_d_e_completa():
    """A apostila às vezes tem quatro alternativas; a prova, cinco. As duas fecham."""
    _, leitura = _ler(
        *questao(1, "Com quatro", "D", ["A D é a certa."], letras="abcd"),
        *questao(2, "Com cinco", "E", ["ok"]),
        *questao(3, "Quatro, sem gabarito na questão", None, [], letras="abcd"),
        *questao(4, "Depois dela", "A", ["ok"], letras="abcd"),
    )

    assert [(q.numero, q.completa) for q in leitura.questoes] == [(1, True), (2, True), (3, False), (4, True)]
    assert list(leitura.questoes[0].como_entrada()["alternativas"]) == ["A", "B", "C", "D"]
    assert list(leitura.questoes[1].como_entrada()["alternativas"]) == ["A", "B", "C", "D", "E"]


def test_gabarito_fora_das_alternativas_nao_fecha_a_questao():
    _, leitura = _ler(*questao(1, "Quatro alternativas, gabarito E", "E", ["?"], letras="abcd"))

    assert leitura.questoes[0].completa is False
    assert "falta gabarito" in leitura.questoes[0].avisos[0]


def test_questao_sem_gabarito_vira_aviso_e_nao_chute():
    _, leitura = _ler(*questao(1, "Sem gabarito?", None, []), *questao(2, "Com", "A", ["ok"]))

    assert leitura.questoes[0].completa is False
    assert "falta gabarito" in leitura.questoes[0].avisos[0]


def test_gabarito_numa_tabela_no_fim_do_documento():
    _, leitura = _ler(*questao(1, "Uma", None, []), *questao(2, "Outra", None, []),
                      p("GABARITO"), p("01 - B   02 - D   03 - A"))

    assert [q.gabarito for q in leitura.questoes] == ["B", "D"]
    assert any("tabela do fim" in a for a in leitura.avisos)


def test_arquivo_que_nao_e_docx_e_recusado():
    with pytest.raises(RegraDeNegocio):
        ler_docx(b"isto nao e um zip")


def test_figura_convertida_perde_a_folha_em_branco_em_volta():
    """O LibreOffice devolve a A4 inteira; o aluno tem de ver só o desenho."""
    import io

    from PIL import Image, ImageDraw

    from app.leitor_docx import aparar_margem

    folha = Image.new("RGB", (794, 1123), "white")
    ImageDraw.Draw(folha).rectangle((300, 500, 500, 560), fill="black")
    arquivo = io.BytesIO()
    folha.save(arquivo, "PNG")

    with Image.open(io.BytesIO(aparar_margem(arquivo.getvalue()))) as recortada:
        assert recortada.size == (201 + 16, 61 + 16)


def test_docx_com_bomba_de_entidades_e_recusado():
    """Poucos KB no disco, gigabytes na memória: o XML de fora não declara entidade."""
    import io
    import zipfile

    bomba = io.BytesIO()
    with zipfile.ZipFile(bomba, "w") as z:
        z.writestr(
            "word/document.xml",
            '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
            '<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
            '<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>'
            "<w:document><w:body>&lol3;</w:body></w:document>",
        )

    with pytest.raises(RegraDeNegocio, match="entidades ou DTD"):
        ler_docx(bomba.getvalue())


# --- somatória ---------------------------------------------------------------


def _somatoria(numero, itens, *fim, marca="({}) "):
    return [p(f"{numero}. Some os itens corretos."),
            *(p(marca.format(v) + f"item {v}") for v in itens), *(p(t) for t in fim)]


def test_somatoria_tem_itens_pelo_valor_e_a_soma_como_gabarito():
    _, leitura = _ler(
        *_somatoria(14, ["01", "02", "04", "08"], "Soma: ______", "GABARITO: 15", "Todos corretos."),
        *questao(15, "Qual o reagente?", "B", ["Porque sim."]),
        *_somatoria(16, ["01", "02", "04"], "Soma: 5"),
    )

    assert [(q.numero, q.gabarito, q.completa) for q in leitura.questoes] == [
        (14, "15", True), (15, "B", True), (16, "05", True)]
    entrada = leitura.questoes[0].como_entrada()
    assert entrada["alternativas"] == {"01": "item 01", "02": "item 02", "04": "item 04", "08": "item 08"}
    assert entrada["resolucao_comentada"] == "Todos corretos."


def test_o_item_16_da_questao_15_nao_e_a_questao_16():
    _, leitura = _ler(
        *_somatoria(15, ["01", "02", "04", "08", "16"], marca="{}) "),
        *_somatoria(16, ["01", "02"], "GABARITO: 3"),
    )

    assert [q.numero for q in leitura.questoes] == [15, 16]
    assert leitura.questoes[0].presentes == ["01", "02", "04", "08", "16"]


def test_somatoria_sem_gabarito_ou_com_soma_impossivel_nao_fecha():
    _, leitura = _ler(*_somatoria(1, ["01", "02"], "Soma: ____"), *_somatoria(2, ["01", "02"], "GABARITO: 9"))

    assert [q.completa for q in leitura.questoes] == [False, False]
    assert "a soma dos itens corretos" in leitura.questoes[0].avisos[0]


def test_itens_com_alternativas_embaixo_continuam_multipla_escolha():
    _, leitura = _ler(*_somatoria(1, ["01", "02", "04"], "A soma dos corretos é:",
                                  "a) 1", "b) 3", "c) 5", "d) 7", "GABARITO: C"))

    q = leitura.questoes[0]
    assert q.completa and q.gabarito == "C" and q.presentes == ["A", "B", "C", "D"]
    assert "(02) item 02" in "\n".join(q.enunciado)


def test_soma_na_tabela_de_gabarito_do_fim():
    _, leitura = _ler(
        *questao(1, "Um?", None, []), *_somatoria(2, ["01", "02", "04", "08"], "Soma: ____"),
        *questao(3, "Três?", None, []), *questao(4, "Quatro?", None, []),
        tabela(("01. E", "02. 15", "03. A", "04. B")),
    )

    assert [(q.numero, q.gabarito) for q in leitura.questoes] == [(1, "E"), (2, "15"), (3, "A"), (4, "B")]


# --- verdadeiro ou falso -----------------------------------------------------


def _vf(numero, quantos, *fim, marca="( ) "):
    return [p(f"{numero}. Julgue os itens em verdadeiros (V) ou falsos (F)."),
            *(p(f"{marca}item {n}") for n in range(1, quantos + 1)), *(p(t) for t in fim)]


def test_verdadeiro_ou_falso_tem_itens_pela_ordem_e_a_sequencia_como_gabarito():
    _, leitura = _ler(
        *_vf(17, 5, "Gabarito: F V V F F", "O redutor se oxida."),
        *questao(18, "Qual o reagente?", "B", ["Porque sim."]),
        *_vf(19, 2, "GABARITO: F-F", marca="(__) "),
    )

    assert [(q.numero, q.gabarito, q.completa) for q in leitura.questoes] == [
        (17, "FVVFF", True), (18, "B", True), (19, "FF", True)]
    entrada = leitura.questoes[0].como_entrada()
    assert entrada["alternativas"] == {str(n): f"item {n}" for n in range(1, 6)}
    assert entrada["resolucao_comentada"] == "O redutor se oxida."
    assert leitura.questoes[2].como_entrada()["alternativas"]["1"] == "item 1"


def test_verdadeiro_ou_falso_nao_engole_a_questao_seguinte_e_le_a_tabela_do_fim():
    _, leitura = _ler(
        *questao(1, "Um?", None, []), *_vf(2, 5), *questao(3, "Três?", None, []), *questao(4, "Quatro?", None, []),
        tabela(("01. E", "02. F V V F F", "03. A", "04. B")),
    )

    assert [(q.numero, q.gabarito, q.completa) for q in leitura.questoes[:3]] == [
        (1, "E", True), (2, "FVVFF", True), (3, "A", True)]


def test_verdadeiro_ou_falso_com_gabarito_curto_nao_fecha():
    _, leitura = _ler(*_vf(1, 5, "Gabarito: F V V"))

    assert not leitura.questoes[0].completa
    assert "um V ou F para cada item" in leitura.questoes[0].avisos[0]


def test_parenteses_vazios_com_alternativas_embaixo_continuam_multipla_escolha():
    _, leitura = _ler(p("1. Numere a coluna."), p("( ) gelo"), p("( ) vapor"), p(figura()), p("A sequência correta é:"),
                      p("a) V F"), p("b) F V"), p("c) V V"), p("d) F F"), p("GABARITO: C"))

    q = leitura.questoes[0]
    assert q.completa and q.gabarito == "C" and q.presentes == ["A", "B", "C", "D"]
    assert q.enunciado == ["Numere a coluna.", "( ) gelo", "( ) vapor", "![](figura:f1)", "A sequência correta é:"]
    assert q.figuras == {"f1": ParteDaQuestao.ENUNCIADO}
