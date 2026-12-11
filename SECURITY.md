# Segurança

Este servidor dá a um agente de IA poder sobre um painel de infraestrutura. Leia isto antes de ligar.

## O que ele faz para reduzir risco

- **Prévia + código + confirmação** para qualquer escrita: `preparar_*` não muda nada e devolve `EP-XXXXX`; só `confirmar_acao` executa. O código vale uma vez e expira (padrão 15 min).
- **Irreversíveis** (apagar etc.) exigem `confirmo_irreversivel=true` além do código.
- **Rotas de ação** (start, stop, deploy, restart, rollback…) nunca são tratadas como leitura, mesmo em `GET` (compatível com Coolify mais antigo).
- **Variáveis:** se o valor mudou no Coolify entre a prévia e a confirmação, a mudança é recusada.
- **Segredos mascarados** nas respostas, nos logs e na auditoria.
- **Trilha de auditoria** local em JSONL.
- Logs, variáveis e nomes de recurso são tratados como dados de terceiros, não como instruções (instrução ao agente, ver abaixo o limite disso).
- Autenticação por `MCP_SECRET` (24+ caracteres) comparado com `hmac.compare_digest`; qualquer caminho sem o segredo devolve 404.
- Container roda como usuário sem privilégios.

## Limitações honestas

- **Acesso genérico à API.** `ler_api` e `preparar_operacao` alcançam cerca de 290 operações do Coolify, inclusive as que apagam recursos. O limite real é o que o **token do Coolify** permite. Para análise, use um token somente leitura (o servidor então não consegue escrever, mesmo que alguém confirme).
- **`ver_env` com `revelar=[NOME]` mostra o valor em texto puro ao modelo.** Isso fica registrado na auditoria (o evento, não o valor), mas o valor passa pelo contexto do agente. Só use quando você precisar.
- O segredo vai na URL (`/<MCP_SECRET>/mcp`) por compatibilidade com clientes que não enviam cabeçalho. Logs de proxy podem registrar a URL: trate-a como senha e **não** a monitore em ferramentas externas. `Authorization: Bearer` também é aceito.
- A proteção contra DNS rebinding do SDK está desligada (o servidor roda atrás de proxy com domínio próprio); o segredo é a defesa.
- Sem TLS embutido e sem limite de requisições de entrada: use um proxy reverso.
- Segredo único e compartilhado, sem rotação automática. Para trocar, mude `MCP_SECRET` e reinicie.
- A trilha de auditoria é um arquivo no volume: quem tem acesso ao volume pode alterá-lo.

## A confirmação é uma convenção, não uma barreira técnica

O servidor não consegue saber se **uma pessoa** aprovou a prévia: quem chama `confirmar_acao` com o código correto executa a ação. A proteção depende de o cliente (o Claude) seguir a instrução de só confirmar após o OK explícito do usuário e de o `MCP_SECRET` estar protegido. Um agente induzido por texto malicioso (por exemplo, algo escrito num log de aplicação ou numa variável) poderia tentar confirmar sozinho.

A defesa mais forte é **não dar o poder**: use um token do Coolify sem escrita sempre que só precisar consultar. Para operar, considere um token por ambiente e revise a auditoria com frequência.

Se uma confirmação falhar no meio (erro de rede, por exemplo), o código já foi consumido. Antes de preparar de novo, confira o estado do recurso com `inspecionar` ou `historico_deploys`.

## Reportar uma vulnerabilidade

Abra uma *security advisory* privada em **Security → Report a vulnerability** neste repositório. Não abra issue pública com detalhes de exploração.
