"""Cliente da API do Coolify v4 (/api/v1).

As operações vêm de app/coolify_ops.json, gerado do openapi.json oficial.

Leitura x ação: o Coolify até a v4.1 usava GET em start/stop/restart/deploy; a v4.2
passou para POST. Por isso a classificação NÃO confia só no método HTTP: qualquer
rota de ação (start, stop, restart, deploy, cancel, execute, rollback, validate...)
é sempre tratada como escrita, mesmo que o spec ou a instância usem GET.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

log = logging.getLogger("coolify-mcp")

ROTA_DE_ACAO = re.compile(
    r"/(start|stop|restart|deploy|cancel|execute|rollback|validate|reboot|enable|disable|"
    r"build|redeploy|backup|restore|import|cleanup|move|clone)(/|$)",
    re.IGNORECASE,
)


class ErroCoolify(Exception):
    """Mensagem já segura para mostrar (sem token, sem corpo cru)."""


@dataclass
class Operacao:
    nome: str
    metodo: str
    caminho: str
    resumo: str
    grupo: str
    parametros: dict
    corpo: Any

    @property
    def leitura(self) -> bool:
        return self.metodo == "get" and not ROTA_DE_ACAO.search(self.caminho)


def carregar_operacoes() -> dict[str, Operacao]:
    arq = os.path.join(os.path.dirname(__file__), "coolify_ops.json")
    dados = json.load(open(arq, encoding="utf-8"))
    return {
        n: Operacao(n, o["metodo"], o["caminho"], o.get("resumo", ""), o.get("grupo", ""),
                    o.get("parametros") or {}, o.get("corpo"))
        for n, o in dados["operacoes"].items()
    }


class Coolify:
    def __init__(self, url: str, token: str, timeout: float = 30.0):
        self.url = url.rstrip("/")
        self._http = httpx.AsyncClient(
            base_url=f"{self.url}/api/v1",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=timeout,
        )
        self.ops = carregar_operacoes()
        self._ops_min = {k.lower(): k for k in self.ops}

    async def fechar(self) -> None:
        await self._http.aclose()

    def operacao(self, nome: str) -> Operacao:
        real = self._ops_min.get((nome or "").strip().lower())
        if not real:
            raise ErroCoolify(f"A operação '{nome}' não existe. Use listar_operacoes para ver os nomes.")
        return self.ops[real]

    # ------------------------------------------------------------ montagem
    @staticmethod
    def montar(op: Operacao, parametros: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
        """Substitui {parametros} do caminho e devolve (caminho, query)."""
        parametros = {k: v for k, v in (parametros or {}).items() if v is not None}
        caminho = op.caminho
        for nome in re.findall(r"{([^}]+)}", op.caminho):
            if nome not in parametros:
                raise ErroCoolify(f"Falta o parâmetro '{nome}' para {op.nome}.")
            valor = str(parametros.pop(nome))
            if not re.fullmatch(r"[A-Za-z0-9._@:-]{1,200}", valor):
                raise ErroCoolify(f"Valor inválido para '{nome}'.")
            caminho = caminho.replace("{" + nome + "}", quote(valor, safe=""))
        query = {}
        for k, v in parametros.items():
            query[k] = ("true" if v else "false") if isinstance(v, bool) else str(v)
        return caminho, query

    # ------------------------------------------------------------ chamadas
    async def ler(self, nome: str, parametros: dict[str, Any] | None = None) -> Any:
        op = self.operacao(nome)
        if not op.leitura:
            raise ErroCoolify(f"'{op.nome}' muda algo no Coolify; ela precisa passar por confirmação.")
        caminho, query = self.montar(op, parametros)
        return self._tratar(await self._http.get(caminho, params=query), op.nome)

    async def get(self, caminho: str, query: dict | None = None) -> Any:
        """Leitura direta usada pelas ferramentas prontas. Rotas de ação são recusadas."""
        if ROTA_DE_ACAO.search(caminho):
            raise ErroCoolify("Rota de ação não pode ser chamada como leitura.")
        return self._tratar(await self._http.get(caminho, params=query or {}), caminho)

    async def escrever(self, nome: str, parametros: dict[str, Any] | None = None,
                       corpo: dict[str, Any] | None = None) -> Any:
        """Escrita. Só deve ser chamada a partir de confirmar_acao."""
        op = self.operacao(nome)
        if op.leitura:
            raise ErroCoolify(f"'{op.nome}' é leitura; use ler_api.")
        caminho, query = self.montar(op, parametros)
        metodo = op.metodo.upper()
        kwargs: dict[str, Any] = {"params": query}
        if corpo is not None and metodo != "GET":
            kwargs["json"] = corpo
        r = await self._http.request(metodo, caminho, **kwargs)
        # Coolify < 4.2 usava GET nas ações; 405 (ou 404 do roteador) vem antes de executar.
        if r.status_code in (404, 405) and metodo == "POST" and ROTA_DE_ACAO.search(caminho):
            g = await self._http.get(caminho, params=query)
            if g.status_code < 400 or r.status_code == 405:
                r = g
        return self._tratar(r, op.nome)

    def _tratar(self, r: httpx.Response, nome: str) -> Any:
        try:
            dados = r.json() if r.content else None
        except ValueError:
            dados = r.text
        if r.status_code >= 400:
            msg = ""
            if isinstance(dados, dict):
                msg = str(dados.get("message") or "")
                if isinstance(dados.get("errors"), dict):
                    msg += " | " + json.dumps(dados["errors"], ensure_ascii=False)
            dica = ""
            if r.status_code == 401:
                dica = (" Token recusado. Confira COOLIFY_TOKEN: copie o token inteiro, incluindo o número e a barra do começo (ex.: 3|abc...), sem a palavra Bearer, sem aspas e sem espaços; ele precisa ser deste mesmo Coolify.")
            elif r.status_code == 403:
                dica = " O token não tem permissão para isso (token de Member é só leitura; use um token com permissão de escrita)."
            log.info("erro %s em %s", r.status_code, nome)
            raise ErroCoolify(f"O Coolify respondeu {r.status_code} em {nome}.{dica} {msg[:500]}".strip())
        return dados

    # ------------------------------------------------------------ recursos
    async def recursos(self) -> list[dict]:
        """Aplicações, serviços e bancos num formato só, com o tipo marcado."""
        saida, erros = [], []
        for tipo, caminho in (("aplicacao", "/applications"), ("servico", "/services"), ("banco", "/databases")):
            try:
                itens = await self.get(caminho)
            except ErroCoolify as e:
                # Token recusado ou sem permissão: não fingir que a lista está vazia.
                if " 401 " in str(e) or " 403 " in str(e):
                    raise
                erros.append(str(e))
                itens = []
            for i in itens or []:
                if isinstance(i, dict):
                    i = dict(i)
                    i["_tipo"] = tipo
                    saida.append(i)
        if len(erros) == 3:
            raise ErroCoolify("Não consegui listar nenhum recurso. " + erros[0])
        return saida

    async def achar(self, nome_ou_uuid: str) -> dict:
        alvo = (nome_ou_uuid or "").strip()
        if not alvo:
            raise ErroCoolify("Informe o nome ou o uuid do recurso.")
        todos = await self.recursos()
        por_uuid = [r for r in todos if r.get("uuid") == alvo]
        if por_uuid:
            return por_uuid[0]
        por_nome = [r for r in todos if (r.get("name") or "").lower() == alvo.lower()]
        if len(por_nome) == 1:
            return por_nome[0]
        if len(por_nome) > 1:
            opcoes = ", ".join(f"{r.get('name')} ({r['_tipo']}, {r.get('uuid')})" for r in por_nome)
            raise ErroCoolify(f"Mais de um recurso com esse nome: {opcoes}. Use o uuid.")
        parecidos = [r.get("name") for r in todos if alvo.lower() in (r.get("name") or "").lower()][:10]
        extra = f" Parecidos: {', '.join(parecidos)}." if parecidos else ""
        raise ErroCoolify(f"Não achei '{alvo}' no Coolify.{extra}")
