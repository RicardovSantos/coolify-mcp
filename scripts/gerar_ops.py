"""Gera app/coolify_ops.json a partir do openapi.json oficial do Coolify.

Uso: python scripts/gerar_ops.py caminho/openapi.json
Fonte: https://github.com/coollabsio/coolify/blob/main/openapi.json
"""
import json
import sys

MAX_SCHEMA = 4000


def resolver(spec, s, d=0):
    if d > 6:
        return s
    if isinstance(s, dict):
        if "$ref" in s:
            alvo = spec
            for p in s["$ref"][2:].split("/"):
                alvo = alvo.get(p, {})
            return resolver(spec, alvo, d + 1)
        return {k: resolver(spec, v, d + 1) for k, v in s.items() if k not in ("example", "examples")}
    if isinstance(s, list):
        return [resolver(spec, v, d + 1) for v in s]
    return s


def main(caminho):
    spec = json.load(open(caminho, encoding="utf-8"))
    ops = {}
    for path, metodos in spec["paths"].items():
        for metodo, o in metodos.items():
            if metodo not in ("get", "post", "put", "patch", "delete"):
                continue
            nome = o.get("operationId") or f"{metodo}{path}"
            params = {}
            for p in o.get("parameters", []):
                p = resolver(spec, p)
                sch = p.get("schema") or {}
                tipo = sch.get("type") or ("/".join(x.get("type", "?") for x in sch.get("oneOf", [])) or "string")
                params[p["name"]] = {"em": p.get("in"), "tipo": tipo, "obrigatorio": bool(p.get("required"))}
            corpo = (((o.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema")
            corpo = resolver(spec, corpo) if corpo else None
            if corpo and len(json.dumps(corpo)) > MAX_SCHEMA:
                corpo = {"type": "object", "required": corpo.get("required", []),
                         "campos": sorted((corpo.get("properties") or {}).keys())}
            ops[nome] = {"metodo": metodo, "caminho": path, "resumo": o.get("summary", ""),
                         "grupo": (o.get("tags") or [""])[0], "parametros": params, "corpo": corpo}
    saida = {"fonte": "coollabsio/coolify openapi.json", "total": len(ops), "operacoes": ops}
    json.dump(saida, open("app/coolify_ops.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(len(ops), "operações")


if __name__ == "__main__":
    main(sys.argv[1])
