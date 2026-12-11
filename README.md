<p align="center"><img src="docs/images/banner.svg" alt="coolify-mcp" width="100%"></p>

<p align="center">
  <a href="https://github.com/RicardovSantos/coolify-mcp/actions/workflows/ci.yml"><img src="https://github.com/RicardovSantos/coolify-mcp/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.12-3776ab" alt="Python 3.12">
  <img src="https://img.shields.io/badge/licen%C3%A7a-MIT-green" alt="MIT">
</p>

Servidor [MCP](https://modelcontextprotocol.io) para o Claude (ou qualquer cliente MCP) acompanhar e operar um [Coolify](https://coolify.io) v4: aplicações, serviços, bancos, logs, variáveis, deploys, rollback e as demais operações da API.

**Leitura livre. Toda mudança passa por prévia + código + confirmação.**

<p align="center"><img src="docs/images/fluxo-confirmacao.svg" alt="Nenhuma mudança sai sem prévia, código e confirmação" width="90%"></p>

> **Atenção:** este servidor pode parar, reiniciar e **apagar** recursos do seu Coolify. Leia o [SECURITY.md](SECURITY.md), principalmente a seção sobre a confirmação ser uma convenção, e use um token com o menor poder que resolva o seu caso.

## Por que eu fiz este MCP

| Problema | Solução |
|---|---|
| Os sites dos meus clientes ficam num servidor separado. Conferir se estavam no ar, ler logs ou voltar uma versão era manual, e um erro derruba o site de um cliente que paga. | Visão geral com checagem de HTTP e SSL, logs e rollback pela conversa. Toda mudança tem prévia dizendo qual site será afetado. |

## Ferramentas

Leitura (sem confirmação):

| Ferramenta | O que faz |
|---|---|
| `visao_geral` | Panorama de aplicações, serviços e bancos |
| `servidores` | Servidores conectados ao Coolify |
| `inspecionar` | Detalhes de um recurso (por nome ou uuid) |
| `ver_logs` | Logs de uma aplicação |
| `ver_env` | Variáveis de ambiente, com valores mascarados |
| `historico_deploys` / `versoes_rollback` | Deploys e versões disponíveis para voltar |
| `checar_sites` | Testa se os sites respondem |
| `listar_operacoes` / `descrever_operacao` / `ler_api` | Acesso genérico de leitura a toda a API |
| `historico_acoes` | Trilha de auditoria local |

Escrita (duas etapas: prepara, depois confirma):

| Ferramenta | O que faz |
|---|---|
| `preparar_recurso` | Iniciar, parar, reiniciar, fazer deploy de um recurso |
| `preparar_rollback` | Voltar para uma versão anterior |
| `preparar_env` | Criar, alterar ou apagar variáveis (recusa se mudaram desde a prévia) |
| `preparar_operacao` | Qualquer outra operação da API, incluindo as que apagam |
| `confirmar_acao` / `cancelar_acao` / `acoes_pendentes` | Executa, descarta ou lista o que está esperando |

Ações irreversíveis exigem ainda `confirmo_irreversivel=true`.

## Como instalar

1. **Token no Coolify:** *Keys & Tokens → API tokens*. Para só **consultar**, crie um token somente leitura. Para operar, um token com escrita.
2. **Configure** copiando `.env.example` para `.env`:

| Variável | O que é | Onde o segredo vai |
|---|---|---|
| `COOLIFY_URL` | Endereço do seu painel | não é segredo |
| `COOLIFY_TOKEN` | Token da API do Coolify | **só no `.env` ou no painel de segredos do host, nunca no Git** |
| `MCP_SECRET` | Senha do endpoint (24+ caracteres) | idem. Gere com `python -c "import secrets;print(secrets.token_urlsafe(32))"` |
| `AUDITORIA_ARQUIVO` | Onde gravar a trilha de auditoria | padrão `/data/auditoria.jsonl` |
| `VALIDADE_CONFIRMACAO_S` | Validade do código de confirmação | padrão 900 s |
| `LOG_LEVEL`, `PORT` | Log e porta | padrão `INFO` e `8000` |

3. **Suba:**

```bash
docker compose up -d --build
```

O endpoint é `https://SEU-DOMINIO/<MCP_SECRET>/mcp` (ou `Authorization: Bearer <MCP_SECRET>` na raiz do domínio, se o cliente permitir). `/health` responde sem senha; qualquer outro caminho devolve 404. Publique atrás de um proxy reverso com HTTPS: o servidor não tem TLS.

4. **Conecte no Claude** como *conector personalizado* com a URL do endpoint.

## Sem Docker

```bash
pip install -r requirements.txt
cp .env.example .env   # preencha
set -a; . ./.env; set +a
python -m app.server
```

## Testes

```bash
pip install -r requirements.txt pytest
python -m pytest -q
```

Os testes não falam com a rede: usam um Coolify falso.

## Atualizando a lista de operações

`app/coolify_ops.json` é gerado a partir do `openapi.json` público do Coolify:

```bash
python scripts/gerar_ops.py
```

## Licença

MIT. Veja [LICENSE](LICENSE).
