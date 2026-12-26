"""Read-only: print parameters / responses / examples for selected OpenAPI operations."""
import json

import yaml

PATH = "docs/prototype/api/openapi.yaml"
TARGETS = [
    "/conversations",
    "/recommendations",
    "/conversations/{conversation_id}/match-consent",
    "/conversations/{conversation_id}/hide",
    "/conversations/{conversation_id}/end",
    "/conversations/{conversation_id}/restore",
    "/conversations/{conversation_id}/topics",
    "/admin/jobs/settlement",
    "/admin/time-travel",
    "/admin/seed",
]
METHODS = {"get", "post", "put", "delete"}


def main():
    doc = yaml.safe_load(open(PATH, encoding="utf-8"))
    comp_params = doc["components"].get("parameters", {})
    for path in TARGETS:
        item = doc["paths"][path]
        for method, op in item.items():
            if method not in METHODS:
                continue
            print("---", method.upper(), path, "|", op.get("summary"))
            params = []
            for p in op.get("parameters", []) or []:
                if "$ref" in p:
                    p = comp_params[p["$ref"].split("/")[-1]]
                params.append({
                    "name": p.get("name"),
                    "in": p.get("in"),
                    "required": p.get("required"),
                    "schema": p.get("schema"),
                })
            print("params:", json.dumps(params, ensure_ascii=False))
            print("responses:", list(op.get("responses", {}).keys()))
            desc = (op.get("description") or "").strip().splitlines()
            if desc:
                print("desc[0]:", desc[0][:160])


if __name__ == "__main__":
    main()
