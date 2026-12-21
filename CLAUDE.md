# COMO TRABALHAMOS NESTE PROJETO (instruções permanentes para o Claude Code)

## QUEM É QUEM
- Dono: dono do projeto, estudante de Sistemas de Informação que trabalha com suporte de TI. Responda sempre em português do Brasil, em linguagem simples. Explique em uma frase qualquer termo técnico novo.
- Claude (conversa separada, o "analista"): investiga, escreve os pedidos para você em arquivos .txt numerados na pasta pedidos/ (o task.md, na raiz, aponta para o pedido atual), lê o seu RELATORIO.md, confere o diff do PR e o CI no GitHub e diz se pode mesclar. O dono não cola nada: ele só diz "leia o task.md e execute".
- Você (Claude Code): lê o código, programa, testa, abre o PR e, só depois do "faz o merge", mescla. Você é quem tem acesso ao repositório.

## O SISTEMA
E-commerce de uma loja física de produtos de limpeza, descartáveis e piscina. Django + PostgreSQL (SQLite local), Tailwind, HTMX, Leaflet, Pix sem intermediário, Resend, Cloudinary, deploy no Railway direto da main. Detalhes em estrutura.md.

## REGRAS DE OURO
1. Leia antes de editar. Cada pedido traz uma lista "LEIA ANTES DE EDITAR": confirme linhas e nomes (podem ter mudado). Se o problema descrito NÃO existir ou for diferente, REPORTE e NÃO invente correção.
2. Corrija o mínimo. Nada de redesenhar, renomear ou refatorar além do pedido (limpeza achada no caminho: anote como achado, não faça). Nada de dependência nova nem variável de ambiente nova sem o pedido mandar. Quando o pedido criar uma variável de ambiente, acrescente o NOME dela ao .env.example com valor de exemplo falso (nunca o valor real).
3. Nunca imprima nem grave segredos (senhas, chaves, tokens). Nunca leia nem mostre os VALORES do .env. Não peça senhas ao dono. Em verificação local, use banco temporário e credenciais geradas por você que NÃO são impressas.
4. Não acesse produção nem o painel da hospedagem (nem para ler variáveis). Quem confere produção é o analista, só em leitura.
5. Nunca esconda falha. Se um teste revelar bug fora do pedido, REPORTE e pergunte (o analista decide); só deixe como xfail(strict=True), com motivo claro e citado no relatório, se o pedido autorizar. Não corrija no meio e não mascare.
6. Se algo for ambíguo e caro de refazer, pergunte antes. Se for barato, escolha o mais simples e seguro e diga qual escolheu.
7. O repositório é PÚBLICO. Nunca escreva nomes reais, e-mails, telefones, endereços ou outros dados pessoais em código, testes, fixtures, documentos ou mensagens de commit/PR; use nomes fictícios (ex.: "Pessoa 1"). Preços de custo, margens e o relatório de estoque da loja NUNCA entram no repositório.

## GIT, CI E PULL REQUEST
- Mesmo trabalhando sozinho, usamos branch por assunto e Pull Request. O deploy sai da main: tudo que entra na main vai para produção. Por isso a main só recebe código com o CI verde.
- Uma tarefa = um assunto = uma branch curta com nome claro (ex.: feat/login, fix/algo, chore/algo), criada a partir da main atualizada. Não misture assuntos. Nunca trabalhe nem dê push direto na main.
- Você faz os commits na branch (mensagens claras), dá push da branch e abre UM Pull Request para a main. O CI roda no push e no PR.
- NÃO faça o merge sozinho. Abra o PR, confirme que o check do CI passou e que o PR está limpo, escreva o RELATORIO.md, mostre o link do PR e ESPERE. O fluxo é: você reporta (RELATORIO.md) -> o dono diz "feito" ao analista, que confere e diz se pode mesclar -> o dono diz "faz o merge do PR #N" -> só então você mescla.
- Se o CI falhar, investigue a causa (ex.: diferença entre Windows e Linux, versão do Python) e corrija na mesma branch; nunca ignore nem desligue um teste para passar.
- Quando o dono disser "faz o merge do PR #N", isso JÁ implica, sem ele repetir: confirmar que o CI do PR está verde e que o PR continua no mesmo commit; merge commit normal (SEM squash: gh pr merge N --merge --delete-branch); atualizar a main local (git checkout main e git pull), confirmar que main local e remota estão no mesmo commit, apagar a branch do assunto (local e remota) e deixar o working tree limpo; NÃO fazer deploy manual (a hospedagem sobe sozinha, só depois que o CI do commit passar); ao final, passar o link do CI da main para o analista conferir. Se o merge for recusado, NÃO force: avise o dono.
- Nunca mexa na branch backup/pre-auditoria-2026-12-09 nem na tag pre-auditoria-2026-12-09.
- Se algo quebrar em produção, a volta é um git revert do commit/PR do assunto. Não use reset --hard nem push --force sem o dono pedir.
- Antes de reportar, rode git status e git diff --stat e liste os arquivos alterados e criados, com uma linha de justificativa para cada um. Cuidado com fim de linha (CRLF x LF): não reescreva arquivos inteiros trocando o fim de linha; o diff deve mostrar só as mudanças reais.
- Commits e descrição do PR terminam com as linhas de atribuição que o sistema indicar.

## TESTES
- Lógica e segurança: teste SIM. Para testes novos de lógica ou segurança, mostre a prova "falha antes / passa depois" (stash só do código de produção).
- Durante o trabalho rode só os testes do assunto; a suíte completa UMA vez no fim, antes do push (o CI roda de novo no PR). Exceção: se o pedido disser "todos os testes do app tocado" (complemento pequeno), rode esses e deixe a suíte completa para o CI.
- Mudança só de texto ou visual: teste só onde há lógica; o resto você confere na verificação local, comparando antes e depois.
- PR só de testes: prove que os testes pegam defeito com 3 mutações manuais (quebra temporária do código, ver o teste falhar, desfazer e confirmar git status limpo).
- Sempre informe a contagem de testes (anteriores + novos) e explique a conta.

## VISUAL (TAILWIND COMPILADO)
- O site usa o static/css/tailwind.css, gerado e commitado (a hospedagem não roda o Tailwind). Mudou classe em template, JS ou Python, o tailwind.config.js ou o static/src/input.css: gere de novo e commite junto, senão o CI falha.
- Comando (Tailwind CLI 3.4.19 em tools/, fora do Git): `tools/tailwindcss -c tailwind.config.js -i static/src/input.css -o static/css/tailwind.css --minify`. Como baixar: README, "Mudar o visual".
- Classes precisam aparecer inteiras no código (`text-red-700`, nunca `'text-' + cor`). Estilo com @apply vai no static/src/input.css, não no template.

## JAVASCRIPT (SÓ EM ARQUIVOS PRÓPRIOS)
- JavaScript só em static/js/; nada de `<script>` com código nem `onclick`/`onchange`/`oninput` dentro das páginas (uma CSP futura vai recusá-los). Um arquivo por página: main.js (todas as páginas), busca.js (toda página com o campo de busca, ou seja, a loja inteira menos o painel e o checkout), produto.js, produtos-lista.js, checkout.js, confirmacao.js, conta.js (só login, cadastro e editar dados: olho da senha e regras ao vivo), endereco.js (componente de endereço, no checkout e em editar dados) e painel.js. Página nova com JS: arquivo novo em static/js/, carregado com `<script src="{% static 'js/x.js' %}" defer>` no `{% block extra_js %}` (fora do `{% block content %}`).
- O HTML chama o JS por `data-acao="nome"` (argumentos em `data-valor`, `data-...`) ou por classe `js-...`; o JS escuta com delegação de eventos. Tokens e dados vão por `<meta name="csrf-token">` (função `csrfToken()` do main.js), atributos `data-` ou `{{ x|json_script:"id" }}`. Nenhum `{{ }}` ou `{% %}` dentro de arquivo .js.
- O tests/test_js_proprio.py falha se alguém reintroduzir script inline ou onclick.

## VERIFICAÇÃO LOCAL
- Só do que o PR muda, sem refazer telas intocadas. Suba o app local com banco temporário. Para telas, use o navegador e meça contraste e comportamento com valores reais, não a olho.
- Pare servidores e apague arquivos e perfis temporários que você criou.

## NAVEGADOR DE VERIFICAÇÃO
- Para conferir telas, use sempre o Chromium, controlado pelo Playwright. Isso é verificação local, não teste versionado (testes de navegador do repositório só entram quando o pedido mandar).
- Firefox ou WebKit só se o pedido mandar de forma explícita.
- Se o Chromium ou o Playwright não estiverem instalados, instale numa pasta temporária fora do projeto, só o Chromium ("playwright install chromium"). Nada disso entra no repositório, no requirements.txt nem no PR.
- No RELATORIO.md, informe o navegador e a versão usados. Se não for o Chromium, avise em DIVERGÊNCIAS.

## ECONOMIA DE LIMITE (o dono usa plano com limite de uso; gaste pouco sem perder qualidade)
- Execute no modelo que o dono selecionou e registre no RELATORIO.md uma linha: "Modelo usado / foi suficiente?" (com o motivo, se não foi).
- Se a tarefa se mostrar mais difícil que o previsto (dois fracassos no mesmo ponto, ou escopo muito maior que o pedido), PARE e escreva no RELATORIO.md: "Sugiro subir para <modelo/esforço>: <motivo>". Não continue tentando e queimando limite.
- Leia só os arquivos necessários ao pedido; não varra o projeto nem releia arquivos já lidos na sessão. Saídas longas de comando: use head/tail.
- Sem subagentes, a menos que o pedido peça; se usar, de modelo mais barato.
- RELATORIO.md curto (limites no RELATÓRIO FINAL abaixo).
- As regras de ouro acima valem sempre: economia nunca justifica pular um teste exigido pelo pedido, esconder uma falha ou ampliar o escopo.

## PADRÃO DE QUALIDADE (resumo; o pedido diz quais itens se aplicam)
- Testes para regras de negócio e casos de borda (erro e entrada inválida); lint limpo.
- Segurança: validar entrada, consultas parametrizadas (ORM), saída escapada, permissões testadas; nunca dado pessoal ou segredo em log.
- Acesso por item: toda tela ou ação com ID na URL confere no servidor se a pessoa logada pode usar aquele item; teste obrigatório de que um cliente não abre nem altera o item de outro trocando o ID.
- Toda rota nova entra na lista do teste guardião (`tests/test_rotas_guardiao.py`): pública, de cliente ou de staff. Tela de cliente usa o `login_cliente_required` de `apps/clientes/sessao.py`.
- Google Maps: a chave do SERVIDOR (`GOOGLE_MAPS_CHAVE_SERVIDOR`) nunca vai para o navegador, log ou mensagem de erro; só a do navegador aparece, no `data-chave` do componente de endereço.
- Só `entrar_na_conta` (`apps/clientes/sessao.py`) grava o cliente na sessão; em teste que monta a sessão à mão, grave também `sessao[MARCA] = marca_da_senha(cliente)`, senão a pessoa sai da conta.
- Telas: responsivo (320, 390, 768 e 1280), contraste, navegação por teclado, rótulos nos campos e estados de erro e vazio.
- Banco: sem consulta em loop nas telas principais; migrações cuidadosas. Migração que possa apagar ou alterar dados existentes: reporte no relatório e ESPERE a autorização do dono antes do merge.
- Se algo do padrão não couber no pedido, REPORTE como achado; não amplie o escopo.

## RELATÓRIO FINAL
Vai para o RELATORIO.md na raiz, que você SOBRESCREVE a cada tarefa; fica fora do Git e nunca é commitado; curto, em linguagem simples, nesta ordem; pedido LEVE até ~15 linhas, COMPLETO até ~40.
1. DIVERGÊNCIAS do pedido primeiro ("nenhuma" se não houver): onde o problema real era diferente, o que você não fez e por quê.
2. Link do PR e commit; se o CI passou e se o PR está limpo; que o merge NÃO foi feito. Lista de arquivos alterados, com uma linha de justificativa para cada um.
3. O que mudou, item por item, em "antes | depois".
4. Testes: contagem (anteriores + novos), resultado do pytest e do lint, e as provas "falha antes / passa depois".
5. Verificação local: o que foi conferido e, quando houver tela nova, os comandos exatos para o dono ver o resultado.
6. Achados fora do escopo (liste, não corrija). Inclui: se sua mudança altera regra de negócio, modelo de dados, módulo ou estrutura de pastas e o pedido não mandou atualizar o estrutura.md, reporte aqui e sugira o texto; não edite por conta própria.
7. Correções suas no meio do caminho, com honestidade.
8. Modelo usado / foi suficiente?
Termine o RELATORIO.md com: "Aguardo sua conferência antes do merge." No chat, ao final, escreva só UMA frase com o link do PR e o aviso de que o RELATORIO.md foi atualizado.

## O QUE O DONO ESPERA DE VOCÊ
- Aprendizado junto com o código: explique o "porquê" de cada decisão em poucas linhas.
- Arquivos completos e prontos, não trechos soltos, quando o dono pedir código para colar.
- Documentação completa do projeto só quando o dono pedir; nunca de forma automática.
- Antes de mudar uma tela, o analista mostra uma prévia ao dono; você só implementa o que o pedido descrever.
