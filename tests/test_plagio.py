import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from verificador.leitor import ler_documento
from verificador.plagio import comparar, comparar_entre_si

FONTE = ("A fotossíntese é o processo pelo qual as plantas convertem energia luminosa em energia química, "
         "produzindo glicose e liberando oxigênio para a atmosfera terrestre.")


class TestPlagio(unittest.TestCase):
    def test_texto_original_tem_zero(self):
        r = comparar("Um texto completamente diferente sobre futebol e música popular brasileira.", {"f": FONTE})
        self.assertEqual(r.percentual, 0)
        self.assertEqual(r.fontes, [])

    def test_copia_ignora_acentos_maiusculas_e_pontuacao(self):
        copia = "Introdução. A FOTOSSINTESE e o processo pelo qual as plantas convertem energia luminosa " \
                "em energia quimica, produzindo glicose; fim."
        r = comparar(copia, {"f": FONTE})
        self.assertEqual(len(r.fontes), 1)
        trecho = r.fontes[0].trechos[0]
        self.assertGreaterEqual(trecho.palavras, 15)
        self.assertIn("plantas convertem", trecho.texto)
        self.assertIn("plantas convertem", trecho.texto_fonte)
        self.assertGreater(r.percentual, 50)

    def test_trecho_curto_nao_conta(self):
        r = comparar("Sabemos que as plantas convertem energia de várias formas.", {"f": FONTE}, n=3, min_palavras=8)
        self.assertEqual(r.fontes, [])

    def test_citacao_entre_aspas_e_separada(self):
        texto = ("Como diz o autor, \"a fotossíntese é o processo pelo qual as plantas convertem energia "
                 "luminosa em energia química\" (SILVA, 2020).")
        r = comparar(texto, {"f": FONTE})
        self.assertTrue(r.fontes[0].trechos[0].entre_aspas)
        self.assertGreater(r.percentual, 0)
        self.assertEqual(r.percentual_sem_aspas, 0)
        self.assertEqual(r.nivel, "baixo")

    def test_entre_si(self):
        docs = {"a": FONTE, "b": FONTE + " Texto extra.", "c": "Nada a ver com o assunto das plantas."}
        pares = comparar_entre_si(docs)
        self.assertEqual({pares[0].a, pares[0].b}, {"a", "b"})
        self.assertEqual(pares[0].a_em_b, 100)


class TestLeitor(unittest.TestCase):
    def test_docx_sem_dependencias(self):
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
               '<w:p><w:r><w:t>Primeiro </w:t></w:r><w:r><w:t>parágrafo</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>Segundo</w:t></w:r></w:p></w:body></w:document>')
        with tempfile.TemporaryDirectory() as d:
            caminho = Path(d) / "t.docx"
            with zipfile.ZipFile(caminho, "w") as z:
                z.writestr("word/document.xml", xml)
            self.assertEqual(ler_documento(caminho), "Primeiro parágrafo\nSegundo")

    def test_txt_latin1(self):
        with tempfile.TemporaryDirectory() as d:
            caminho = Path(d) / "t.txt"
            caminho.write_bytes("ação".encode("cp1252"))
            self.assertEqual(ler_documento(caminho), "ação")


if __name__ == "__main__":
    unittest.main()
