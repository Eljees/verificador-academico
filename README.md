# Verificador Acadêmico

[![testes](../../actions/workflows/testes.yml/badge.svg)](../../actions/workflows/testes.yml)
[![licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg)](LICENSE)

Ferramenta gratuita e de código aberto para estudantes que escrevem **artigos, TCCs, monografias, dissertações e
relatórios**. Ela faz duas verificações antes da entrega:

1. **Plágio / similaridade**: compara o seu trabalho com as fontes (um acervo seu e/ou uma busca on-line em mais de
   250 milhões de obras acadêmicas). Encontra cópias literais, paráfrases e traduções e, para cada trecho, **diz de
   qual obra ele veio, confere se a citação usada aponta para essa obra e mostra como citá-la corretamente**.
2. **Coerência bibliográfica**: confere se cada citação no texto tem a referência correspondente (e vice-versa),
   se os anos batem e se a lista de referências segue as regras básicas da ABNT.

Por padrão, tudo roda **no seu computador**. Só as opções `--online` e `--doi` acessam a internet, e mesmo assim
o texto completo do trabalho nunca é enviado (veja [Privacidade](#privacidade)).

---

## O que é verificado

### Similaridade (plágio)
- **Cópia literal**: trechos idênticos ou quase idênticos às fontes. Maiúsculas, acentos e pontuação são ignorados,
  então trocar vírgulas ou acentos não esconde a cópia.
- **Classificação de cada trecho copiado**. É o que diferencia plágio de citação correta:

  | Situação | Significado |
  |---|---|
  | 🔴 sem aspas e sem citação | cópia sem indicar a fonte: **o caso grave** |
  | 🔴 a citação aponta para outra obra | ex.: citou (SOUZA, 2020), mas o texto é de VALE (2021) |
  | 🟡 com citação, mas sem aspas/recuo | a fonte foi indicada, mas cópia literal exige aspas ou recuo de 4 cm |
  | 🟡 entre aspas, mas sem fonte | faltou o (AUTOR, ano, p. X) |
  | 🟢 citação direta correta | aspas ou recuo **e** a fonte certa indicada |

  O número principal do relatório é o **percentual de cópia sem citação da fonte correta**: baixo (< 5%),
  moderado (5–15%) ou alto (> 15%). A similaridade total também aparece, mas é normal que ela seja alta num trabalho
  com muitas citações corretas.
- **Fonte correta e como citar**: para cada trecho copiado ou parafraseado, o relatório mostra a autoria da obra de
  origem, a citação no formato ABNT, por exemplo `(VALE, 2021)`, e diz se a obra já está nas suas referências.
  Quando não está, sugere a referência completa. A autoria é descoberta assim:
  1. pela **sua lista de referências**: o DOI ou o título da referência aparece no texto da fonte;
  2. pelo **OpenAlex**: fontes achadas na busca on-line, ou arquivos locais que trazem um DOI;
  3. pelos **metadados do PDF** (autor e título);
  4. pelo **nome do arquivo**: `Silva_2020.pdf`, `Silva e Souza (2019) - título.pdf`.
- **Citações longas com recuo** (ABNT: mais de 3 linhas, recuo de 4 cm, sem aspas): em arquivos **.docx** e **.odt**,
  parágrafos com recuo de 2 cm ou mais, ou com estilo "Citação", são reconhecidos como citação direta.
- **Paráfrases**: frases reescritas com o mesmo conteúdo de uma fonte, com troca de ordem, de palavras ou de tempo
  verbal. Paráfrase **com** citação é citação indireta (permitida); **sem** citação, é apontada.
- **Traduções e reescritas profundas** (modo semântico, ligado por padrão): um modelo de IA multilíngue, que roda
  no seu computador, compara o **significado** das frases. Ele encontra, por exemplo, um trecho traduzido de um
  artigo em inglês. Use `--sem-semantico` para uma análise mais rápida.
- **Busca on-line** (opcional, `--online`): busca no [OpenAlex](https://openalex.org) (1) as obras das suas
  referências e (2) trechos do seu texto, para achar fontes que você **não** citou. Os textos completos de acesso
  aberto são baixados; quando não estão disponíveis, é usado o resumo.
- Modo `comparar`: compara vários trabalhos entre si (útil para professores e grupos).

### Citações × referências (autor-data ABNT/APA e sistema numérico)
| Gravidade | Verificação |
|---|---|
| Erro | Citação sem referência correspondente, inclusive `[n]` sem a referência de número n |
| Erro | Ano divergente, como `(SILVA, 2019)` no texto e `2020` na lista |
| Erro | Sufixo divergente, como `2020` × `2020a` |
| Erro | Seção de referências não encontrada |
| Aviso | Referência listada mas nunca citada |
| Aviso | `et al.` usado para obra com até 3 autores, ou autores omitidos sem `et al.` |
| Aviso | Referências fora de ordem alfabética (autor-data) |
| Aviso | Referência duplicada; mesmo autor e ano sem `a`/`b`; número repetido (sistema numérico) |
| Aviso | Documento on-line sem `Disponível em:` ou `Acesso em:` |
| Aviso | Referência sem ano; ano de citação no futuro |
| Info | Sem ponto final, sobrenome fora de maiúsculas, `s.d.`, mistura ABNT/APA, mistura `(SILVA, 2020)` × `(Silva, 2020)`, numeração fora da ordem de citação |
| Erro/Aviso | Com `--doi`: DOI inexistente, ou ano/autor diferente do registrado no Crossref |

Citações reconhecidas: `(SILVA, 2020)`, `(SILVA, 2020, p. 15)`, `(SILVA; SOUZA, 2020)`, `(SILVA, 2018, 2020)`,
`(SILVA et al., 2020; LIMA, 2019a)`, `(FREIRE, 1996 apud MARTINS, 2015)`, `Silva (2020)`, `Silva e Souza (2020)`,
`Lima et al. (2019)`, `(Fonte: IBGE, 2022)`, `[1]`, `[2, 5]`, `[3-6]`.
Em citações com **apud**, só a obra consultada (depois do *apud*) precisa estar nas referências.

---

## Instalação

É preciso ter o [Python 3.10 ou mais novo](https://www.python.org/downloads/). No Windows, marque
*"Add Python to PATH"* na instalação.

```bash
pip install verificador-academico
```

Ou, para a versão em desenvolvimento:

```bash
git clone https://github.com/Liada1/verificador-academico
cd verificador-academico
pip install .
```

A instalação inclui a leitura de PDF e o modo semântico. Ela baixa cerca de 1 GB, somando as bibliotecas e o
modelo de IA, que só é baixado na primeira análise.

Formatos aceitos: **.docx** (Word), **.odt** (LibreOffice), **.pdf**, **.txt** e **.md**.
Prefira **.docx/.odt**: só neles é possível reconhecer as citações longas com recuo.

---

## Como usar

### Pela interface (sem terminal)

```bash
verificador-app
```

O navegador abre com a tela do verificador. Arraste o trabalho e, se quiser, os PDFs das fontes, marque as
opções e clique em **Verificar trabalho**. O relatório aparece na mesma tela e pode ser baixado. A interface
funciona só no seu computador (endereço `127.0.0.1`), e os arquivos enviados ficam numa pasta temporária,
apagada quando você fecha a janela do programa.

### Pelo terminal

```bash
# Verificação mais completa: busca on-line + acervo próprio + relatório visual
verificador completo meu_tcc.docx --online --corpus minhas_fontes/ --html relatorio.html

# Mais rápida, sem o modo semântico
verificador completo meu_tcc.docx --online --sem-semantico

# Só citações e referências (com conferência dos DOIs)
verificador referencias meu_artigo.docx --doi

# Só plágio, com um acervo próprio
verificador plagio meu_tcc.docx --corpus minhas_fontes/ outro_artigo.pdf

# Comparar os trabalhos de uma turma entre si
verificador comparar trabalhos_da_turma/ --limite 20
```

Para testar com os exemplos incluídos:

```bash
verificador completo exemplos/trabalho_exemplo.txt --corpus exemplos/fontes --html relatorio.html
```

Opções:
- `--html ARQUIVO` gera o relatório visual, com cores por gravidade no texto e a fonte ao lado.
- `--json ARQUIVO` salva o resultado para uso em outros programas.
- `--online` busca fontes no OpenAlex. Com `--max-frases 20` você escolhe quantos trechos do texto pesquisar, e com
  `--cache PASTA` onde guardar os textos baixados (padrão: `~/.verificador-academico/cache`).
- O modo semântico (paráfrase profunda e tradução) é usado sempre que estiver instalado. `--sem-semantico` o
  desliga, e `--semantico` faz a análise falhar se ele não estiver disponível.
- `-n 5` define o tamanho das sequências de palavras comparadas, e `--min-palavras 8` o tamanho mínimo de um trecho.
- `--incluir-referencias` inclui a lista de referências na verificação de plágio.

### Chave gratuita do OpenAlex (recomendado para `--online`)
Sem chave, o OpenAlex oferece uma cota diária pequena, **compartilhada por todos no mesmo IP** (numa
universidade, por exemplo, ela pode acabar rápido). Crie uma chave gratuita em <https://openalex.org/settings/api>
e defina a variável de ambiente:

```bash
# Windows (PowerShell)
setx OPENALEX_API_KEY "sua-chave"
# Linux / macOS
export OPENALEX_API_KEY="sua-chave"
```

### Montando um acervo próprio (`--corpus`)
A busca on-line só alcança textos de **acesso aberto**. Para fontes pagas, livros e materiais de aula:
- coloque numa pasta os **PDFs dos artigos e livros que você leu ou citou**;
- inclua trabalhos anteriores seus, para detectar autoplágio, e os de colegas, para trabalhos em grupo;
- PDFs escaneados (imagem) não têm texto e precisam passar por OCR antes.

### Para o título da seção de referências ser encontrado
O título precisa estar **sozinho em uma linha**: `REFERÊNCIAS`, `REFERÊNCIAS BIBLIOGRÁFICAS`, `BIBLIOGRAFIA`
ou `REFERENCES`, numerado ou não (ex.: `7 REFERÊNCIAS`). A seção termina no próximo `APÊNDICE`, `ANEXO` ou
`GLOSSÁRIO`.

---

## Privacidade
- Sem `--online`/`--doi`, **nada sai do seu computador**.
- Com `--online`, são enviados ao OpenAlex os **títulos/DOIs das referências** e **trechos curtos (~10 palavras)**
  de até `--max-frases` frases. O texto completo do trabalho não é enviado nem armazenado por terceiros.
- Com `--doi`, são enviados ao Crossref apenas os DOIs.
- O modo semântico roda **localmente**: o modelo é baixado uma vez e o texto não é enviado.

---

## Alcance e limites (leia antes de confiar no resultado)
O relatório tem uma seção **"O que foi verificado"** que diz exatamente o que foi coberto em cada análise: quantas
referências foram localizadas on-line, quantos textos completos foram obtidos, se o recuo pôde ser lido etc.

O que ainda **não** é possível garantir:
- **Fontes fechadas**: livros e artigos pagos só são comparados se você os colocar no `--corpus`. Sites comuns
  (blogs, Wikipédia, sites de trabalhos prontos) não estão no OpenAlex. Ferramentas institucionais como Turnitin
  e CopySpider têm bases maiores; esta é um complemento gratuito e transparente.
- **Paráfrase**: nenhum método detecta 100% das paráfrases. Sem o modo semântico, só reescritas leves e moderadas
  são encontradas.
- **Fonte correta**: só é possível conferir a citação quando a autoria da fonte é identificada. O relatório lista as
  fontes sem autoria identificada; nomeie esses arquivos como `Sobrenome_ano.pdf`. Se a mesma passagem aparece em
  várias obras (uma citando a outra), basta a citação conferir com uma delas.
- **Citações**: a leitura usa regras de texto. Formatos muito fora do padrão e citações em notas de rodapé podem
  não ser reconhecidos.
- Um percentual baixo não garante ausência de plágio, e um alto não prova má-fé. **Revise cada apontamento.**

---

## Desenvolvimento

```bash
python -m unittest discover -s tests      # roda os testes (não acessam a internet)
python -m verificador --help              # sem instalar: defina PYTHONPATH=src
```

Estrutura:
```
src/verificador/
  leitor.py        leitura de .docx/.odt/.pdf/.txt e detecção de recuo de citação
  texto.py         normalização e tokenização
  plagio.py        cópia literal (n-gramas) e classificação dos trechos
  parafrase.py     paráfrase: lexical (TF-IDF de radicais) e semântica (embeddings multilíngues)
  busca.py         busca de fontes on-line no OpenAlex
  fontes.py        autoria das fontes, conferência das citações e referência ABNT sugerida
  bibliografia.py  citações/referências (autor-data e numérico) e verificações ABNT
  doi.py           conferência de DOIs no Crossref
  analise.py       orquestra a análise e registra o que foi coberto
  relatorio.py     saída no terminal, JSON e HTML
  cli.py           comandos de linha de comando
  interface.py     interface gráfica no navegador (servidor local)
tests/             testes automatizados
exemplos/          trabalho e fontes fictícios para experimentar
```

## Contribuindo
Contribuições são muito bem-vindas! Leia o [guia de contribuição](CONTRIBUTING.md) e o
[código de conduta](CODE_OF_CONDUCT.md). Problemas de segurança ou privacidade: veja [SECURITY.md](SECURITY.md).

Ideias para contribuir:
- instalador para Windows (.exe) que dispense instalar o Python;
- citações em notas de rodapé;
- outras bases abertas (CORE, SciELO);
- referências sugeridas também em APA;
- verificação de formatação de páginas e margens (NBR 14724).

## Licença
[MIT](LICENSE): use, modifique e distribua à vontade, inclusive em projetos comerciais.
