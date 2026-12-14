"""Testa a interface no navegador fazendo as mesmas chamadas que a página faz."""

import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from verificador.interface import Servidor, _nome_seguro

EXEMPLOS = Path(__file__).resolve().parent.parent / "exemplos"


class TestInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = Servidor(0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.srv.limpar()

    def chamar(self, caminho, corpo=None, token=True):
        req = urllib.request.Request(self.base + caminho, data=corpo, method="POST" if corpo is not None else "GET")
        if token:
            req.add_header("X-Token", self.srv.token)
        with urllib.request.urlopen(req, timeout=30) as r:
            dados = r.read()
            return json.loads(dados) if r.headers.get_content_type() == "application/json" else dados.decode()

    def test_exige_token(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.chamar("/", token=False)
        self.assertEqual(e.exception.code, 403)

    def test_pagina(self):
        self.assertIn("Verificador Acadêmico", self.chamar("/"))

    def test_rejeita_formato_desconhecido(self):
        job = self.chamar("/api/tarefa", b"")["job"]
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.chamar(f"/api/arquivo?job={job}&tipo=trabalho&nome=virus.exe", b"x")
        self.assertEqual(e.exception.code, 400)

    def test_fluxo_completo(self):
        job = self.chamar("/api/tarefa", b"")["job"]
        trabalho = EXEMPLOS / "trabalho_exemplo.txt"
        self.chamar(f"/api/arquivo?job={job}&tipo=trabalho&nome={trabalho.name}", trabalho.read_bytes())
        for f in (EXEMPLOS / "fontes").iterdir():
            nome = urllib.request.quote(f.name)
            self.chamar(f"/api/arquivo?job={job}&tipo=fonte&nome={nome}", f.read_bytes())
        self.chamar(f"/api/analisar?job={job}", json.dumps({"online": False, "semantico": False}).encode())
        for _ in range(60):
            s = self.chamar(f"/api/status?job={job}")
            if s["pronto"] or s["erro"]:
                break
            time.sleep(0.5)
        self.assertIsNone(s["erro"])
        self.assertGreater(s["resumo"]["plagio"]["sem_citacao"], 0)
        self.assertGreater(s["resumo"]["referencias"]["erro"], 0)
        relatorio = self.chamar(f"/relatorio?job={job}&t={self.srv.token}")
        self.assertIn("Rocha_2018 - metodologias ativas.txt", relatorio)
        self.assertNotIn(str(self.srv.temp), relatorio)   # não expõe o caminho temporário


class TestNomeSeguro(unittest.TestCase):
    def test_remove_pastas_e_caracteres(self):
        self.assertEqual(_nome_seguro("../../etc/passwd"), "passwd")
        self.assertEqual(_nome_seguro("C:\\Users\\x\\Silva_2020.pdf"), "Silva_2020.pdf")
        self.assertEqual(_nome_seguro("a<b>c.pdf"), "a_b_c.pdf")


if __name__ == "__main__":
    unittest.main()
