import asyncio
import json
import os
import tempfile

import httpx
import pytest

os.environ.setdefault("COOLIFY_URL", "https://coolify.teste")
os.environ.setdefault("COOLIFY_TOKEN", "tok-coolify")
os.environ.setdefault("MCP_SECRET", "s" * 32)
os.environ["AUDITORIA_ARQUIVO"] = os.path.join(tempfile.mkdtemp(), "aud.jsonl")

from app import server  # noqa: E402
from app.coolify import Coolify  # noqa: E402

APP = {"uuid": "app1", "name": "lp-cliente-a", "status": "running:healthy",
       "fqdn": "https://cliente-a.com.br,https://www.cliente-a.com.br"}


class Coolfake:
    def __init__(self, metodo_antigo=False):
        self.envs = [
            {"uuid": "e1", "key": "PORT", "value": "3000", "is_preview": False},
            {"uuid": "e2", "key": "SMTP_PASSWORD", "value": "senhaSMTP123", "is_preview": False},
            {"uuid": "e3", "key": "SMTP_PASSWORD", "value": "outraPreview", "is_preview": True},
        ]
        self.escritas = []
        self.metodo_antigo = metodo_antigo  # simula Coolify < 4.2 (ações só por GET)

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer tok-coolify"
        p = req.url.path.removeprefix("/api/v1")
        acao = p.endswith(("/start", "/stop", "/restart")) or p == "/deploy"
        if req.method == "GET" and not acao:
            if p == "/applications":
                return httpx.Response(200, json=[APP])
            if p in ("/services", "/databases"):
                return httpx.Response(200, json=[])
            if p == "/applications/app1":
                return httpx.Response(200, json={**APP, "git_repository": "x/y", "manual_webhook_secret_github": "whsec123"})
            if p == "/applications/app1/envs":
                return httpx.Response(200, json=self.envs)
            if p == "/applications/app1/logs":
                return httpx.Response(200, json={"logs": "boot ok\nconectando smtp://user:SenhaLog@mail:587\nerro X"})
            return httpx.Response(404, json={"message": "Not found"})
        if self.metodo_antigo and acao and req.method == "POST":
            return httpx.Response(405, json={"message": "Method not allowed"})
        corpo = json.loads(req.content) if req.content else None
        self.escritas.append((req.method, p, dict(req.url.params), corpo))
        if p == "/applications/app1/envs" and req.method == "PATCH":
            for e in self.envs:
                if e["key"] == corpo["key"] and not e["is_preview"]:
                    e["value"] = corpo["value"]
        if p == "/applications/app1/envs" and req.method == "POST":
            self.envs.append({"uuid": "novo", "key": corpo["key"], "value": corpo["value"], "is_preview": False})
        if req.method == "DELETE":
            self.envs = [e for e in self.envs if e["uuid"] != p.rsplit("/", 1)[1]]
        return httpx.Response(200, json={"message": "ok"})


def usar(fake):
    c = Coolify("https://coolify.teste", "tok-coolify")
    c._http = httpx.AsyncClient(base_url="https://coolify.teste/api/v1", transport=httpx.MockTransport(fake.handler),
                                headers={"Authorization": "Bearer tok-coolify"})
    server.cf = c
    server.pendencias._acoes.clear()
    return fake


@pytest.fixture
def fake():
    return usar(Coolfake())


def run(c):
    return asyncio.run(c)


def codigo(previa):
    return previa.split("Código: ")[1].split()[0]


def test_ler_api_recusa_acao_e_escrita(fake):
    assert "confirmação" in run(server.ler_api("start-application-by-uuid", {"uuid": "app1"}))
    assert "confirmação" in run(server.ler_api("delete-application-by-uuid", {"uuid": "app1"}))
    assert not fake.escritas


def test_ler_api_monta_caminho(fake):
    r = run(server.ler_api("get-application-by-uuid", {"uuid": "app1"}))
    assert "lp-cliente-a" in r and "whsec123" not in r


def test_caminho_nao_aceita_injecao(fake):
    assert "inválido" in run(server.ler_api("get-application-by-uuid", {"uuid": "../servers"}))


def test_resolve_por_nome_e_mascara_env(fake):
    r = run(server.ver_env("lp-cliente-a"))
    assert "senhaSMTP123" not in r and "PORT=3000" in r and "SMTP_PASSWORD" in r
    r = run(server.ver_env("app1", revelar=["SMTP_PASSWORD"]))
    assert "SMTP_PASSWORD=senhaSMTP123" in r


def test_logs_mascarados(fake):
    r = run(server.ver_logs("lp-cliente-a", filtro="smtp"))
    assert "SenhaLog" not in r and "boot ok" not in r and "smtp" in r


def test_recurso_so_executa_com_confirmacao(fake):
    prev = run(server.preparar_recurso("lp-cliente-a", "reiniciar"))
    assert "PRÉVIA" in prev and "cliente-a.com.br" in prev and not fake.escritas
    assert run(server.confirmar_acao(codigo(prev))).startswith("Feito")
    assert fake.escritas == [("POST", "/applications/app1/restart", {}, None)]
    assert "inválido" in run(server.confirmar_acao(codigo(prev)))


def test_deploy_com_force(fake):
    prev = run(server.preparar_recurso("app1", "deploy", forcar_rebuild=True))
    run(server.confirmar_acao(codigo(prev)))
    assert fake.escritas[0][:3] == ("POST", "/deploy", {"uuid": "app1", "force": "true"})


def test_coolify_antigo_cai_para_get():
    f = usar(Coolfake(metodo_antigo=True))
    prev = run(server.preparar_recurso("app1", "parar"))
    assert run(server.confirmar_acao(codigo(prev))).startswith("Feito")
    assert f.escritas[-1][:2] == ("GET", "/applications/app1/stop")


def test_env_altera_cria_remove_so_producao(fake):
    prev = run(server.preparar_env("lp-cliente-a", definir={"SMTP_PASSWORD": "nova999", "NOVA": "1"}, remover=["PORT"]))
    assert "nova999" not in prev and not fake.escritas
    run(server.confirmar_acao(codigo(prev)))
    metodos = [(m, p) for m, p, _, _ in fake.escritas]
    assert metodos == [("PATCH", "/applications/app1/envs"), ("POST", "/applications/app1/envs"),
                       ("DELETE", "/applications/app1/envs/e1")]
    preview = [e for e in fake.envs if e["is_preview"]][0]
    assert preview["value"] == "outraPreview"


def test_env_recusa_se_mudou(fake):
    prev = run(server.preparar_env("app1", definir={"X": "1"}))
    fake.envs.append({"uuid": "e9", "key": "OUTRA", "value": "z", "is_preview": False})
    assert "mudaram depois da prévia" in run(server.confirmar_acao(codigo(prev)))
    assert not fake.escritas


def test_irreversivel(fake):
    prev = run(server.preparar_operacao("delete-application-by-uuid", {"uuid": "app1"}))
    assert "IRREVERSÍVEL" in prev
    assert "irreversível" in run(server.confirmar_acao(codigo(prev)))
    assert not fake.escritas
    assert run(server.confirmar_acao(codigo(prev), confirmo_irreversivel=True)).startswith("Feito")
    assert fake.escritas[0][:2] == ("DELETE", "/applications/app1")


def test_visao_geral(fake):
    r = run(server.visao_geral())
    assert "lp-cliente-a" in r and "cliente-a.com.br" in r


def test_auditoria_sem_segredo(fake):
    prev = run(server.preparar_env("app1", definir={"API_KEY": "valorSecretoXYZ"}))
    run(server.confirmar_acao(codigo(prev)))
    assert "valorSecretoXYZ" not in open(os.environ["AUDITORIA_ARQUIVO"]).read()


def test_http_exige_segredo():
    app = server.criar_app()

    async def req(m, path):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x") as c:
            return await c.request(m, path)

    assert run(req("POST", "/mcp")).status_code == 404
    assert run(req("GET", "/health")).text == "ok"


def test_codigo_expira():
    from app.seguranca import Pendencias

    async def nada():
        return "ok"

    p = Pendencias(validade_s=900)
    acao = p.criar("teste", {}, nada)
    acao.criada_em -= 901
    assert p.retirar(acao.codigo) is None


def test_cancelar_descarta(fake):
    prev = run(server.preparar_recurso("app1", "reiniciar"))
    assert run(server.cancelar_acao(codigo(prev))) == "Cancelada."
    assert "inválido" in run(server.confirmar_acao(codigo(prev)))
    assert not fake.escritas


def test_bearer_errado_404_e_certo_passa():
    app = server.criar_app()

    async def req(path, cab=None):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x") as c:
            return await c.request("POST", path, headers=cab or {})

    assert run(req("/mcp", {"Authorization": "Bearer errado"})).status_code == 404
    assert run(req("/" + "y" * 32 + "/mcp")).status_code == 404
