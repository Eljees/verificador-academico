# Como contribuir

Obrigado pelo interesse! O Verificador Acadêmico é feito para estudantes e professores, e toda ajuda é
bem-vinda: código, testes, documentação, exemplos de formatos de citação que não são reconhecidos e relatos de
falsos positivos.

## Reportando problemas
Abra uma *issue* com:
- o comando que você rodou e a versão (`verificador --version`);
- o que aconteceu e o que você esperava;
- se possível, um **trecho mínimo** de texto que reproduza o problema.

**Não anexe o seu trabalho inteiro nem textos de terceiros protegidos por direitos autorais.** Um parágrafo
inventado com a mesma estrutura costuma bastar.

## Preparando o ambiente
```bash
git clone <url-do-repositorio>
cd verificador-academico
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e .
python -m unittest discover -s tests
```

Os testes não acessam a internet nem baixam o modelo de IA: a busca on-line e o modo semântico são testados
com substitutos (*mocks*).

## Enviando mudanças
1. Crie um branch a partir de `main`.
2. Para cada correção ou recurso, **adicione um teste** em `tests/`. Isso vale principalmente para novos formatos de
   citação/referência: inclua o exemplo real (anonimizado) que motivou a mudança.
3. Rode `python -m unittest discover -s tests` e confira se tudo passa.
4. Abra um *pull request* explicando o problema e a solução.

## Diretrizes
- O código, as mensagens e a documentação são em **português do Brasil**.
- A ferramenta aponta **indícios**, não veredictos: as mensagens devem orientar o estudante (o que está errado e
  como corrigir), sem acusar.
- **Privacidade em primeiro lugar**: nenhuma funcionalidade pode enviar o texto completo do trabalho para
  serviços externos. Novas integrações on-line devem ser opcionais e documentadas na seção de privacidade do README.
- Dependências novas precisam de boa justificativa.

## Ideias de contribuição
Veja as *issues* marcadas como `good first issue` e a lista de ideias no final do README.
