"""Independent review helper: parse + structurally validate docs/prototype/api/openapi.yaml.

Read-only. No network. Run from repo root:  python docs/prototype/review/checks/check_openapi.py
"""
import json
import re
import sys

import yaml

PATH = "docs/prototype/api/openapi.yaml"
METHODS = {"get", "post", "put", "delete", "patch", "options", "head"}
FORBIDDEN = [
    "score", "match_score", "compatibility", "fit_score", "complement_score",
    "similarity", "rank", "rank_key", "order_key", "weight", "percentage", "percent",
    "match_percent", "raw_answer", "selected_option_keys", "profile_confidence",
    "a7", "l7", "feature_snapshot", "feature_vector", "score_breakdown",
]
PUBLIC = [
    "RecommendationItem", "RecommendationsListResponse", "RecommendationDetail",
    "RecommendationReason", "ProfileSummary", "ProfileMeResponse", "MeResponse",
    "ConversationCard", "ConversationListResponse", "ConsentView", "TopicSuggestion",
    "TopicsResponse", "ContactsResponse", "FriendRequestView", "BlockedListResponse",
    "SafetyEventView",
]


def walk_refs(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "$ref":
                yield path, v
            else:
                yield from walk_refs(v, path + "/" + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_refs(v, path + "/" + str(i))


def resolve(doc, ref):
    cur = doc
    for part in ref[2:].split("/"):
        cur = cur[part.replace("~1", "/").replace("~0", "~")]
    return cur


def iter_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from iter_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_keys(v)


def main():
    text = open(PATH, encoding="utf-8").read()
    doc = yaml.safe_load(text)
    print("YAML parse OK | openapi=%s | paths=%d | schemas=%d" % (
        doc.get("openapi"), len(doc["paths"]), len(doc["components"]["schemas"])))

    refs = list(walk_refs(doc))
    bad = []
    for where, ref in refs:
        if not ref.startswith("#/"):
            bad.append((where, ref, "external ref"))
            continue
        try:
            resolve(doc, ref)
        except Exception as exc:  # noqa: BLE001
            bad.append((where, ref, str(exc)))
    print("refs=%d unresolved=%d" % (len(refs), len(bad)))
    for item in bad[:10]:
        print("  UNRESOLVED", item)

    def param_names(params):
        names = set()
        for p in params or []:
            if not isinstance(p, dict):
                continue
            if "$ref" in p:
                try:
                    p = resolve(doc, p["$ref"])
                except Exception:  # noqa: BLE001
                    continue
            if isinstance(p, dict) and p.get("in") == "path":
                names.add(p.get("name"))
        return names

    ops, seen_oid, dup = [], set(), []
    for path, item in doc["paths"].items():
        path_level = param_names(item.get("parameters", []))
        for m, op in item.items():
            if m not in METHODS:
                continue
            oid = op.get("operationId")
            ops.append((m.upper(), path, oid))
            if oid in seen_oid:
                dup.append(oid)
            seen_oid.add(oid)
            if not op.get("responses"):
                print("  NO RESPONSES:", m, path)
            declared = path_level | param_names(op.get("parameters", []))
            missing = [n for n in re.findall(r"\{([^}]+)\}", path) if n not in declared]
            if missing:
                print("  MISSING PATH PARAM:", m, path, missing)
    print("operations=%d duplicate operationIds=%s" % (len(ops), dup))

    codes = {}
    for m, path, oid in ops:
        for status in doc["paths"][path][m.lower()]["responses"]:
            codes[status] = codes.get(status, 0) + 1
    print("response status codes:", dict(sorted(codes.items())))

    S = doc["components"]["schemas"]
    hits = 0
    for name in PUBLIC:
        if name not in S:
            print("  MISSING public schema:", name)
            continue
        keys = {k.lower() for k in iter_keys(S[name])}
        found = [f for f in FORBIDDEN if f in keys]
        if found:
            hits += 1
            print("  FORBIDDEN KEY in", name, found)
    print("public DTO forbidden-key scan: %d schemas checked, %d hits" % (len(PUBLIC), hits))

    lower = text.lower()
    print("literal 'score' occurrences:", len(re.findall("score", lower)))
    print("literal 'confidence' occurrences:", len(re.findall("confidence", lower)))
    print("literal 'answer' occurrences:", len(re.findall("answer", lower)))


if __name__ == "__main__":
    sys.exit(main())
