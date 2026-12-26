"""Independent review helper: static checks on docs/prototype/data/schema.sql (no Postgres available).
Run from repo root:  python docs/prototype/review/checks/check_schema.py
"""
import re

PATH = "docs/prototype/data/schema.sql"
sql = open(PATH, encoding="utf-8").read()

tables = re.findall(r"CREATE TABLE\s+(\w+)", sql)
views = re.findall(r"CREATE VIEW\s+(\w+)", sql)
funcs = re.findall(r"CREATE (?:OR REPLACE )?FUNCTION\s+(\w+)", sql)
triggers = re.findall(r"CREATE TRIGGER\s+(\w+)", sql)
print("tables=%d views=%d functions=%d triggers=%d" % (
    len(tables), len(views), len(funcs), len(triggers)))

# foreign-key targets (single-column REFERENCES and composite FOREIGN KEY ... REFERENCES)
ref_targets = set(re.findall(r"REFERENCES\s+(\w+)\s*\(", sql))
missing = sorted(t for t in ref_targets if t not in tables)
print("FK target tables referenced=%d missing=%s" % (len(ref_targets), missing))

# trigger function references
tg_funcs = set(re.findall(r"EXECUTE FUNCTION\s+(\w+)\(", sql))
print("trigger functions missing:", sorted(f for f in tg_funcs if f not in funcs))

# key unique constraints / indexes claimed by data-model invariants
for name in [
    "match_consents_conversation_user_key",
    "conversation_daily_features_conversation_date_key",
    "conversations_pair_unique",
    "question_answers_user_question_key",
    "messages_client_idempotency_key",
    "job_runs_one_success_per_day_uq",
    "safety_events_active_block_uq",
    "dimension_defs_values_not_complementable",
    "conversation_dynamics_guard",
    "match_consents_freeze_dynamics",
    "profile_observations_validate_messages",
]:
    print("  %-55s %s" % (name, "OK" if name in sql else "MISSING"))

# forbidden answer/body columns in derived tables (heuristic)
for tbl in ["conversation_daily_features", "profile_observations", "conversation_dynamics"]:
    m = re.search(r"CREATE TABLE %s \((.*?)\n\);" % tbl, sql, re.S)
    body = m.group(1) if m else ""
    cols = [c.strip().split()[0] for c in body.splitlines() if c.strip() and not c.strip().startswith("--")]
    print("  %-30s body/text column in DDL: %s" % (tbl, any(c in ("body", "text", "message_text") for c in cols)))

# parenthesis balance
print("paren balance:", sql.count("(") - sql.count(")"))

# enum-ish checks of interest
for token in [
    "CHECK (family IN ('values', 'traits', 'interests', 'style', 'state'))",
    "CHECK (layer IN ('long', 'short'))",
    "question_type IN ('single_choice', 'multi_choice', 'likert', 'ranking', 'open_text')",
    "kind IN ('block', 'report', 'hide', 'end', 'restore')",
    "mode IN ('open', 'friend_only', 'romance_only')",
]:
    print("  found:", token[:70], "->", token in sql)
