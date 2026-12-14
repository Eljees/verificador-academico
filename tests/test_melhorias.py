"""Testes de: recuo de citação longa, classificação dos trechos, paráfrase, sistema numérico e busca on-line."""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from verificador.bibliografia import analisar_bibliografia, citacao_proxima, extrair_citacoes_numericas
from verificador.busca import _reconstruir_resumo, buscar_fontes, escolher_frases, titulo_da_referencia
from verificador.bibliografia import extrair_referencias
from verificador.leitor import ler_documento_detalhado
from verificador.parafrase import detectar_lexical, detectar_parafrases, detectar_semantico
from verificador.plagio import comparar

FONTE = ("A fotossíntese é o processo pelo qual as plantas convertem energia luminosa em energia química, "
         "produzindo glicose e liberando oxigênio para a atmosfera terrestre.")
COPIA = ("a fotossíntese é o processo pelo qual as plantas convertem energia luminosa em energia química, "
         "produzindo glicose e liberando oxigênio")

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _docx(caminho: Path, paragrafos: list[tuple[str, str]], estilos: str = "") -> None:
    corpo = "".join(f"<w:p>{ppr}<w:r><w:t>{t}</w:t></w:r></w:p>" for t, ppr in paragrafos)
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("word/document.xml", f"<w:document {_W}><w:body>{corpo}</w:body></w:document>")
        if estilos:
            z.writestr("word/styles.xml", f"<w:styles {_W}>{estilos}</w:styles>")


class TestClassificacao(unittest.TestCase):
    def situacoes(self, texto, recuos=None):
        r = comparar(texto, {"f": FONTE}, recuos=recuos)
        return [t.situacao for f in r.fontes for t in f.trechos], r

    def test_sem_citacao(self):
        s, r = self.situacoes(f"Sabe-se que {COPIA}. Outra frase aqui (SILVA, 2020).")
        self.assertEqual(s, ["sem_citacao"])
        self.assertGreater(r.percentual_sem_citacao, 0)

    def test_com_citacao_sem_aspas(self):
        s, r = self.situacoes(f"Sabe-se que {COPIA} (SILVA, 2020, p. 3).")
        self.assertEqual(s, ["sem_aspas_com_fonte"])
        self.assertEqual(r.percentual_sem_citacao, 0)

    def test_citacao_narrativa_antes(self):
        s, _ = self.situacoes(f"Para Silva et al. (2020, p. 3), {COPIA}.")
        self.assertEqual(s, ["sem_aspas_com_fonte"])

    def test_citacao_direta_correta(self):
        s, _ = self.situacoes(f"Segundo o autor, \"{COPIA}\" (SILVA, 2020, p. 3).")
        self.assertEqual(s, ["citacao_direta"])

    def test_aspas_sem_fonte(self):
        s, _ = self.situacoes(f"Dizem que \"{COPIA}\". Fim.")
        self.assertEqual(s, ["aspas_sem_fonte"])

    def test_citacao_de_outra_frase_nao_conta(self):
        s, _ = self.situacoes(f"Em Campo Grande, MS. {COPIA}, MS. Outra coisa (SILVA, 2020).")
        self.assertEqual(s, ["sem_citacao"])

    def test_recuo_conta_como_citacao_direta(self):
        texto = f"Introdução.\n{COPIA}. (SILVA, 2020, p. 3)\nFim."
        ini = texto.index(COPIA)
        s, _ = self.situacoes(texto, recuos=[(ini, texto.index("\nFim"))])
        self.assertEqual(s, ["citacao_direta"])


class TestCitacaoProxima(unittest.TestCase):
    def test_abreviaturas_nao_encerram_frase(self):
        texto = "copiado aqui e ali conforme et al. (SILVA et al., 2020, p. 5)."
        self.assertEqual(citacao_proxima(texto, 0, 13), "SILVA et al., 2020")

    def test_numerica(self):
        texto = "trecho copiado de algum lugar [3]. Outra frase [4]."
        self.assertEqual(citacao_proxima(texto, 0, 29), "[3]")


class TestDocx(unittest.TestCase):
    def test_recuo_direto_e_por_estilo(self):
        estilos = ('<w:style w:styleId="Citacao"><w:name w:val="Citação longa"/></w:style>'
                   '<w:style w:styleId="Recuado"><w:name w:val="X"/><w:pPr><w:ind w:left="2268"/></w:pPr></w:style>')
        with tempfile.TemporaryDirectory() as d:
            caminho = Path(d) / "t.docx"
            _docx(caminho, [
                ("Normal", ""),
                ("Recuo direto", '<w:pPr><w:ind w:left="2268"/></w:pPr>'),
                ("Recuo pequeno", '<w:pPr><w:ind w:left="567"/></w:pPr>'),
                ("Estilo citação", '<w:pPr><w:pStyle w:val="Citacao"/></w:pPr>'),
                ("Estilo recuado", '<w:pPr><w:pStyle w:val="Recuado"/></w:pPr>'),
                ("Lista", '<w:pPr><w:numPr/><w:ind w:left="2268"/></w:pPr>'),
            ], estilos)
            doc = ler_documento_detalhado(caminho)
        recuados = [doc.texto[a:b] for a, b in doc.recuos]
        self.assertEqual(recuados, ["Recuo direto", "Estilo citação", "Estilo recuado"])


class TestParafrase(unittest.TestCase):
    FONTE = ("Escolas que contam com laboratórios equipados nem sempre apresentam ganhos de desempenho, pois a "
             "infraestrutura sozinha não modifica as práticas de ensino adotadas pelos docentes.")

    def test_reescrita_detectada(self):
        texto = ("Nem sempre as escolas com laboratórios bem equipados mostram ganhos no desempenho dos alunos, "
                 "já que somente a infraestrutura não altera as práticas de ensino dos docentes.")
        achados = detectar_lexical(texto, {"f": self.FONTE + " Outra frase sobre merenda escolar e transporte."})
        self.assertEqual(len(achados), 1)
        self.assertIsNone(achados[0].citacao)

    def test_frase_de_outro_assunto_nao_e_parafrase(self):
        texto = "O futebol brasileiro conquistou cinco títulos mundiais graças a gerações talentosas de jogadores."
        self.assertEqual(detectar_lexical(texto, {"f": self.FONTE}), [])

    def test_ignora_frase_ja_apontada_como_copia(self):
        self.assertEqual(detectar_lexical(self.FONTE, {"f": self.FONTE}, ignorar=[(0, len(self.FONTE))]), [])

    def test_semantico_com_codificador_falso(self):
        import numpy  # noqa: F401  (o modo semântico depende do numpy)

        def codificador(frases):
            # "traduções" recebem o mesmo vetor: simula um modelo multilíngue
            return [[1.0, 0.0] if ("photosynthesis" in f.lower() or "fotossíntese" in f.lower()) else [0.0, 1.0]
                    for f in frases]

        texto = "A fotossíntese transforma luz em energia química nas folhas das plantas verdes."
        fontes = {"en": "Photosynthesis turns light into chemical energy in the leaves of green plants."}
        achados = detectar_semantico(texto, fontes, codificador=codificador)
        self.assertEqual(len(achados), 1)
        self.assertEqual(achados[0].metodo, "semântico")


try:
    import numpy  # noqa: F401
except ImportError:
    TestParafrase.test_semantico_com_codificador_falso = unittest.skip("numpy não instalado")(
        TestParafrase.test_semantico_com_codificador_falso)


class TestNumerico(unittest.TestCase):
    def test_extrai_faixas(self):
        nums = extrair_citacoes_numericas("a [1] b [2, 4] c [5-7]")
        self.assertEqual(sorted(nums), [1, 2, 4, 5, 6, 7])

    def test_verificacoes(self):
        texto = ("Texto [1] e [3]. Depois [2] e [4].\nREFERÊNCIAS\n"
                 "1. SILVA, A. Obra. 2020.\n2. LIMA, B. Obra. 2019.\n3. DIAS, C. Obra. 2018.\n"
                 "5. ALVES, D. Obra. 2017.\n")
        tipos = {p.tipo for p in analisar_bibliografia(texto).problemas}
        self.assertIn("citacao-sem-referencia", tipos)   # [4]
        self.assertIn("referencia-nao-citada", tipos)    # 5
        self.assertIn("ordem-numerica", tipos)           # [3] aparece antes de [2]
        self.assertNotIn("ordem-alfabetica", tipos)


class TestBusca(unittest.TestCase):
    def test_resumo_invertido(self):
        self.assertEqual(_reconstruir_resumo({"mundo": [1], "olá": [0]}), "olá mundo")

    def test_titulo_da_referencia(self):
        refs = extrair_referencias("SILVA, João. Educação e tecnologia: desafios. São Paulo: Atlas, 2020.\n"
                                   "Silva, J. (2020). Learning online today. Journal, 2(1), 1-9.")
        self.assertEqual(titulo_da_referencia(refs[0]), "Educação e tecnologia")
        self.assertEqual(titulo_da_referencia(refs[1]), "Learning online today")

    def test_escolhe_frases_sem_citacao_primeiro(self):
        texto = ("Esta primeira frase é bem longa e fala sobre educação digital nas escolas públicas do interior "
                 "do país (SILVA, 2020). Esta segunda frase também é longa e trata das políticas públicas de "
                 "formação de professores no estado inteiro.")
        frases = escolher_frases(texto, 1)
        self.assertEqual(len(frases), 1)
        self.assertIn("formação", frases[0])

    def test_busca_completa_sem_rede(self):
        indice = {}
        for i, w in enumerate(FONTE.split()):
            indice.setdefault(w, []).append(i)
        obra = {"id": "https://openalex.org/W1", "doi": "https://doi.org/10.1234/x", "display_name": "Fotossíntese",
                "publication_year": 2020, "authorships": [{"author": {"display_name": "Ana Souza"}}],
                "abstract_inverted_index": indice}

        def falso_api(self, caminho, params=None):
            return obra if caminho.startswith("/works/doi:") else {"results": []}

        refs = extrair_referencias("SOUZA, Ana. Fotossíntese. 2020. DOI 10.1234/x.")
        with tempfile.TemporaryDirectory() as d, mock.patch("verificador.busca.BuscaOnline._api", falso_api):
            fontes, st, obras = buscar_fontes("Texto curto.", refs, d, log=lambda *_: None)
        self.assertEqual(st.referencias_localizadas, 1)
        self.assertEqual(st.so_resumo, 1)
        (nome, texto), = fontes.items()
        self.assertIn("Souza (2020)", nome)
        self.assertEqual(texto, FONTE)


if __name__ == "__main__":
    unittest.main()
