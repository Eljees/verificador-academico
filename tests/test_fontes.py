"""Testes da identificação de autoria das fontes e da conferência das citações."""

import tempfile
import unittest
from pathlib import Path

from verificador.bibliografia import citacao_da_frase, extrair_referencias
from verificador.fontes import (InfoFonte, conferir, identificar_local, info_de_obra, ligar_obra_online,
                                sobrenome)
from verificador.parafrase import detectar_parafrases
from verificador.plagio import comparar

FONTE = ("A fotossíntese é o processo pelo qual as plantas convertem energia luminosa em energia química, "
         "produzindo glicose e liberando oxigênio para a atmosfera terrestre.")
COPIA = ("a fotossíntese é o processo pelo qual as plantas convertem energia luminosa em energia química, "
         "produzindo glicose e liberando oxigênio")
OBRA = {
    "id": "https://openalex.org/W1", "doi": "https://doi.org/10.1234/abc", "display_name": "Fotossíntese hoje:",
    "publication_year": 2021,
    "authorships": [{"author": {"display_name": "Fábio do Vale"}}, {"author": {"display_name": "José Santos Neto"}}],
    "primary_location": {"source": {"display_name": "Revista de Biologia"}},
    "biblio": {"volume": "14", "issue": "3", "first_page": "88", "last_page": "96"},
}


class TestNomes(unittest.TestCase):
    def test_sobrenome(self):
        self.assertEqual(sobrenome("Fábio do Vale"), "Vale")
        self.assertEqual(sobrenome("José Santos Neto"), "Santos Neto")
        self.assertEqual(sobrenome("Silva, João"), "Silva")


class TestInfoFonte(unittest.TestCase):
    def test_citacao_e_referencia_abnt(self):
        info = info_de_obra(OBRA)
        self.assertEqual(info.citacao_abnt(), "(VALE; SANTOS NETO, 2021)")
        self.assertEqual(info.referencia_abnt(),
                         "VALE, Fábio do; SANTOS NETO, José. Fotossíntese hoje. Revista de Biologia, v. 14, n. 3, "
                         "p. 88-96, 2021. DOI: 10.1234/abc.")

    def test_et_al_com_quatro_autores(self):
        info = InfoFonte(autores=["Ana Lima", "B Souza", "C Dias", "D Reis"], ano="2020", titulo="T")
        self.assertEqual(info.citacao_abnt(), "(LIMA et al., 2020)")

    def test_ligada_a_referencia_do_trabalho(self):
        refs = extrair_referencias("VALE, F.; SANTOS NETO, J. Fotossíntese hoje. Rev., 2021. DOI 10.1234/abc.")
        info = ligar_obra_online(OBRA, FONTE, refs)
        self.assertTrue(conferir(info, None).ja_nas_referencias)
        self.assertEqual(info.referencia_abnt(), refs[0].texto)


class TestConferencia(unittest.TestCase):
    def setUp(self):
        self.info = InfoFonte(autores=["Fábio do Vale"], ano="2021", titulo="T")

    def cit(self, texto):
        return citacao_da_frase(texto + " fim.", 0, 0)

    def test_confere(self):
        self.assertTrue(conferir(self.info, self.cit("(VALE, 2021, p. 3)")).confere)

    def test_autor_errado(self):
        self.assertFalse(conferir(self.info, self.cit("(SOUZA, 2021)")).confere)

    def test_ano_errado(self):
        self.assertFalse(conferir(self.info, self.cit("(VALE, 2019)")).confere)

    def test_autoria_desconhecida(self):
        self.assertIsNone(conferir(InfoFonte(), self.cit("(VALE, 2021)")).confere)

    def test_numerica(self):
        info = InfoFonte(autores=["X"], ano="2020", referencia_numero=3)
        self.assertTrue(conferir(info, self.cit("[2, 3]")).confere)
        self.assertFalse(conferir(info, self.cit("[4]")).confere)


class TestComparacaoComAutoria(unittest.TestCase):
    AUTORIAS = {"f": InfoFonte(autores=["Fábio do Vale"], ano="2021", titulo="Fotossíntese")}

    def trecho(self, texto, fontes=None, autorias=None):
        r = comparar(texto, fontes or {"f": FONTE}, autorias=autorias or self.AUTORIAS)
        return r, r.fontes[0].trechos[0]

    def test_citacao_divergente(self):
        r, t = self.trecho(f"Sabe-se que {COPIA} (SOUZA, 2020).")
        self.assertEqual(t.situacao, "citacao_divergente")
        self.assertEqual(t.citacao_sugerida, "(VALE, 2021)")
        self.assertGreater(r.percentual_sem_citacao, 0)

    def test_citacao_correta(self):
        _, t = self.trecho(f"Sabe-se que \"{COPIA}\" (VALE, 2021, p. 2).")
        self.assertEqual(t.situacao, "citacao_direta")
        self.assertTrue(t.confere)

    def test_sem_citacao_sugere_fonte(self):
        _, t = self.trecho(f"Sabe-se que {COPIA}.")
        self.assertEqual(t.situacao, "sem_citacao")
        self.assertEqual(t.fonte_correta, "Vale (2021)")
        self.assertEqual(t.citacao_sugerida, "(VALE, 2021)")

    def test_mesmo_texto_em_duas_fontes_basta_conferir_com_uma(self):
        autorias = {"a": InfoFonte(autores=["Ana Lima"], ano="2010"),
                    "b": InfoFonte(autores=["Fábio do Vale"], ano="2021")}
        r = comparar(f"Sabe-se que {COPIA} (VALE, 2021).", {"a": FONTE, "b": FONTE}, autorias=autorias)
        self.assertEqual({t.situacao for f in r.fontes for t in f.trechos}, {"sem_aspas_com_fonte"})
        self.assertEqual(r.percentual_sem_citacao, 0)

    def test_frase_seguinte_nao_conta(self):
        _, t = self.trecho(f"Sabe-se que {COPIA}. Outra frase qualquer aqui (VALE, 2021).")
        self.assertIsNone(t.citacao)

    def test_parafrase_com_citacao_errada(self):
        fonte = ("Escolas que contam com laboratórios equipados nem sempre apresentam ganhos de desempenho, pois a "
                 "infraestrutura sozinha não modifica as práticas de ensino adotadas pelos docentes.")
        texto = ("Nem sempre as escolas com laboratórios bem equipados mostram ganhos no desempenho dos alunos, "
                 "já que somente a infraestrutura não altera as práticas de ensino dos docentes (LIMA, 2022).")
        achados = detectar_parafrases(texto, {"f": fonte + " Outra frase sobre merenda e transporte escolar."},
                                      autorias=self.AUTORIAS)
        self.assertEqual(achados[0].situacao, "parafrase_citacao_divergente")
        self.assertEqual(achados[0].citacao_sugerida, "(VALE, 2021)")


class TestIdentificacaoLocal(unittest.TestCase):
    def arquivo(self, d, nome, conteudo="texto"):
        p = Path(d) / nome
        p.write_text(conteudo, encoding="utf-8")
        return str(p)

    def test_nome_do_arquivo(self):
        with tempfile.TemporaryDirectory() as d:
            info = identificar_local(self.arquivo(d, "Silva e Souza (2019) - titulo.txt"), "texto", [])
            self.assertEqual(info.sobrenomes, ["Silva", "Souza"])
            self.assertEqual(info.ano, "2019")
            info = identificar_local(self.arquivo(d, "Rocha_2018.txt"), "texto", [])
            self.assertEqual(info.citacao_abnt(), "(ROCHA, 2018)")
            self.assertFalse(identificar_local(self.arquivo(d, "artigo_2020.txt"), "texto", []).identificada)
            self.assertFalse(identificar_local(self.arquivo(d, "material.txt"), "texto", []).identificada)

    def test_pelo_titulo_nas_referencias(self):
        refs = extrair_referencias("BARBOSA, Rui; COSTA, Lia. Formação docente e tecnologias. Rev., v. 1, 2021.")
        with tempfile.TemporaryDirectory() as d:
            caminho = self.arquivo(d, "relatorio.txt")
            info = identificar_local(caminho, "FORMAÇÃO DOCENTE E TECNOLOGIAS\nResumo: ...", refs)
        self.assertEqual(info.citacao_abnt(), "(BARBOSA; COSTA, 2021)")
        self.assertEqual(info.origem, "referência do trabalho")

    def test_pelo_doi_nas_referencias(self):
        refs = extrair_referencias("LIMA, Ana. Outro título. 2015. DOI 10.5555/xyz.")
        with tempfile.TemporaryDirectory() as d:
            info = identificar_local(self.arquivo(d, "x.txt"), "Artigo... https://doi.org/10.5555/xyz ...", refs)
        self.assertEqual(info.citacao_abnt(), "(LIMA, 2015)")


if __name__ == "__main__":
    unittest.main()
