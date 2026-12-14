#!/usr/bin/env python3
"""
extract_schema.py - Schema-ONLY report from a MySQL/MariaDB .sql dump.

PRIVACY GUARANTEE (by design):
  * Reads the file locally. Makes no network calls.
  * Parses CREATE TABLE / ALTER TABLE / CREATE VIEW / INSERT headers only.
  * For INSERT statements it records ONLY the table name and a statement count.
    Row values are never stored, printed or written.
  * Output is a Markdown report you can review, then share.

Usage:
    python extract_schema.py path/to/dump.sql              # prints report
    python extract_schema.py path/to/dump.sql -o schema.md # writes report

Standard library only (Python 3.8+).
"""
import argparse
import re
import sys
from collections import OrderedDict

# --------------------------------------------------------------------------
# Low-level helpers
# --------------------------------------------------------------------------

def strip_comments(sql: str) -> str:
    """Remove -- , # and /* */ comments (but not inside quoted strings)."""
    out, i, n = [], 0, len(sql)
    quote = None
    while i < n:
        c = sql[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(sql[i + 1]); i += 2; continue
            if c == quote:
                quote = None
            i += 1; continue
        if c in ("'", '"', "`"):
            quote = c; out.append(c); i += 1; continue
        if sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            i = n if j == -1 else j + 2
            out.append(" "); continue
        if sql.startswith("--", i) and (i + 2 >= n or sql[i + 2] in " \t\r\n"):
            j = sql.find("\n", i)
            i = n if j == -1 else j; continue
        if c == "#":
            j = sql.find("\n", i)
            i = n if j == -1 else j; continue
        out.append(c); i += 1
    return "".join(out)


def split_statements(sql: str):
    """Split on ';' that are outside quotes."""
    stmts, buf, quote, i, n = [], [], None, 0, len(sql)
    while i < n:
        c = sql[i]
        if quote:
            buf.append(c)
            if c == "\\" and i + 1 < n:
                buf.append(sql[i + 1]); i += 2; continue
            if c == quote:
                quote = None
        else:
            if c in ("'", '"', "`"):
                quote = c; buf.append(c)
            elif c == ";":
                s = "".join(buf).strip()
                if s:
                    stmts.append(s)
                buf = []
            else:
                buf.append(c)
        i += 1
    s = "".join(buf).strip()
    if s:
        stmts.append(s)
    return stmts


def split_top_level(body: str):
    """Split on commas not inside quotes or parentheses."""
    parts, buf, depth, quote, i, n = [], [], 0, None, 0, len(body)
    while i < n:
        c = body[i]
        if quote:
            buf.append(c)
            if c == "\\" and i + 1 < n:
                buf.append(body[i + 1]); i += 2; continue
            if c == quote:
                quote = None
        else:
            if c in ("'", '"', "`"):
                quote = c; buf.append(c)
            elif c == "(":
                depth += 1; buf.append(c)
            elif c == ")":
                depth -= 1; buf.append(c)
            elif c == "," and depth == 0:
                parts.append("".join(buf).strip()); buf = []
            else:
                buf.append(c)
        i += 1
    last = "".join(buf).strip()
    if last:
        parts.append(last)
    return parts


def unquote(name: str) -> str:
    return name.strip().strip("`\"' ")


def col_list(text: str):
    """'(`a`, `b`(10))' -> ['a', 'b']"""
    inner = text.strip()
    if inner.startswith("("):
        inner = inner[1:]
    if inner.endswith(")"):
        inner = inner[:-1]
    cols = []
    for p in split_top_level(inner):
        m = re.match(r"\s*[`\"]?([^`\"\s(]+)[`\"]?", p)
        if m:
            cols.append(m.group(1))
    return cols


def table_name(raw: str) -> str:
    """Handle db.table and quoting; return table only."""
    raw = raw.strip()
    parts = re.findall(r"`([^`]+)`|([A-Za-z0-9_$]+)", raw)
    names = [a or b for a, b in parts]
    return names[-1] if names else unquote(raw)


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

FK_RE = re.compile(
    r"(?:CONSTRAINT\s+(?P<cname>`[^`]+`|\w+)\s+)?FOREIGN\s+KEY\s*(?:`?\w+`?\s*)?"
    r"(?P<cols>\([^)]*\))\s*REFERENCES\s+(?P<rt>(?:`[^`]+`|\w+)(?:\.(?:`[^`]+`|\w+))?)\s*"
    r"(?P<rcols>\([^)]*\))(?P<rest>.*)",
    re.I | re.S,
)


def new_table(name):
    return {
        "name": name, "columns": OrderedDict(), "pk": [], "fks": [],
        "indexes": [], "options": "", "inserts": 0,
    }


def parse_column(item: str):
    m = re.match(r"(`[^`]+`|\"[^\"]+\"|\w+)\s+(.*)", item, re.S)
    if not m:
        return None
    name = unquote(m.group(1))
    rest = m.group(2).strip()
    tm = re.match(r"([A-Za-z]+(?:\s*\([^)]*\))?(?:\s+(?:unsigned|zerofill))*)", rest, re.I)
    ctype = tm.group(1).strip() if tm else rest.split()[0]
    flags = rest[len(ctype):]
    up = flags.upper()
    comment = re.search(r"COMMENT\s+'((?:[^'\\]|\\.|'')*)'", flags, re.I)
    default = re.search(r"DEFAULT\s+('(?:[^'\\]|\\.|'')*'|[^\s,]+)", flags, re.I)
    return {
        "name": name,
        "type": re.sub(r"\s+", " ", ctype),
        "nullable": "NOT NULL" not in up,
        "auto_increment": "AUTO_INCREMENT" in up,
        "default": default.group(1) if default else None,
        "comment": comment.group(1) if comment else None,
        "inline_pk": "PRIMARY KEY" in up,
        "inline_unique": bool(re.search(r"\bUNIQUE\b", up)),
    }


def apply_constraint(tbl, item: str):
    """Apply a table-level item (PK / FK / index). Returns True if handled."""
    s = item.strip()
    up = s.upper()
    m = re.match(r"(?:CONSTRAINT\s+(?:`[^`]+`|\w+)\s+)?PRIMARY\s+KEY\s*(\([^)]*\))", s, re.I)
    if m:
        tbl["pk"] = col_list(m.group(1)); return True
    m = FK_RE.match(s)
    if m:
        rest = m.group("rest")
        od = re.search(r"ON\s+DELETE\s+(RESTRICT|CASCADE|SET\s+NULL|NO\s+ACTION|SET\s+DEFAULT)", rest, re.I)
        ou = re.search(r"ON\s+UPDATE\s+(RESTRICT|CASCADE|SET\s+NULL|NO\s+ACTION|SET\s+DEFAULT)", rest, re.I)
        tbl["fks"].append({
            "name": unquote(m.group("cname")) if m.group("cname") else None,
            "cols": col_list(m.group("cols")),
            "ref_table": table_name(m.group("rt")),
            "ref_cols": col_list(m.group("rcols")),
            "on_delete": od.group(1).upper() if od else None,
            "on_update": ou.group(1).upper() if ou else None,
            "declared": True,
        })
        return True
    m = re.match(
        r"(?:(UNIQUE|FULLTEXT|SPATIAL)\s+)?(?:KEY|INDEX)\s*(`[^`]+`|\w+)?\s*(\([^)]*\))",
        s, re.I)
    if m:
        tbl["indexes"].append({
            "name": unquote(m.group(2)) if m.group(2) else None,
            "unique": (m.group(1) or "").upper() == "UNIQUE",
            "cols": col_list(m.group(3)),
        })
        return True
    m = re.match(r"UNIQUE\s*(`[^`]+`|\w+)?\s*(\([^)]*\))", s, re.I)
    if m:
        tbl["indexes"].append({"name": unquote(m.group(1)) if m.group(1) else None,
                               "unique": True, "cols": col_list(m.group(2))})
        return True
    if up.startswith("CHECK") or up.startswith("CONSTRAINT"):
        return True  # recorded nowhere; harmless
    return False


def parse_dump(sql: str):
    tables, views, routines, triggers = OrderedDict(), [], [], []
    for st in split_statements(strip_comments(sql)):
        head = st[:200]
        m = re.match(
            r"CREATE\s+(?:TEMPORARY\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
            r"((?:`[^`]+`|\w+)(?:\.(?:`[^`]+`|\w+))?)\s*\(", st, re.I)
        if m:
            name = table_name(m.group(1))
            start = m.end() - 1
            depth, quote, i = 0, None, start
            while i < len(st):
                c = st[i]
                if quote:
                    if c == "\\": i += 2; continue
                    if c == quote: quote = None
                elif c in ("'", '"', "`"):
                    quote = c
                elif c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            body, tail = st[start + 1:i], st[i + 1:]
            tbl = new_table(name)
            tbl["options"] = re.sub(r"\s+", " ", tail).strip()
            for item in split_top_level(body):
                if apply_constraint(tbl, item):
                    continue
                col = parse_column(item)
                if col:
                    tbl["columns"][col["name"]] = col
                    if col["inline_pk"]:
                        tbl["pk"] = [col["name"]]
            tables[name] = tbl
            continue
        m = re.match(r"ALTER\s+TABLE\s+((?:`[^`]+`|\w+)(?:\.(?:`[^`]+`|\w+))?)\s+(.*)", st, re.I | re.S)
        if m:
            name = table_name(m.group(1))
            tbl = tables.setdefault(name, new_table(name))
            for item in split_top_level(m.group(2)):
                add = re.match(r"ADD\s+(.*)", item.strip(), re.I | re.S)
                if add:
                    apply_constraint(tbl, add.group(1))
                mod = re.match(r"(?:MODIFY|CHANGE)\s+(?:COLUMN\s+)?(.*)", item.strip(), re.I | re.S)
                if mod and "AUTO_INCREMENT" in item.upper():
                    c = parse_column(mod.group(1))
                    if c and c["name"] in tbl["columns"]:
                        tbl["columns"][c["name"]]["auto_increment"] = True
            continue
        m = re.match(r"CREATE\s+(?:OR\s+REPLACE\s+)?(?:ALGORITHM\s*=\s*\w+\s+)?(?:DEFINER\s*=\s*\S+\s+)?"
                     r"(?:SQL\s+SECURITY\s+\w+\s+)?VIEW\s+((?:`[^`]+`|\w+)(?:\.(?:`[^`]+`|\w+))?)", st, re.I)
        if m:
            views.append(table_name(m.group(1))); continue
        m = re.match(r"CREATE\s+(?:DEFINER\s*=\s*\S+\s+)?(PROCEDURE|FUNCTION)\s+((?:`[^`]+`|\w+)(?:\.(?:`[^`]+`|\w+))?)", st, re.I)
        if m:
            routines.append((m.group(1).upper(), table_name(m.group(2)))); continue
        m = re.match(r"CREATE\s+(?:DEFINER\s*=\s*\S+\s+)?TRIGGER\s+(`[^`]+`|\w+)\s+(BEFORE|AFTER)\s+(INSERT|UPDATE|DELETE)\s+ON\s+((?:`[^`]+`|\w+))", st, re.I)
        if m:
            triggers.append((unquote(m.group(1)), f"{m.group(2)} {m.group(3)}".upper(), table_name(m.group(4)))); continue
        # INSERT: count only. Row values are deliberately never read.
        m = re.match(r"(?:INSERT|REPLACE)\s+(?:IGNORE\s+)?INTO\s+((?:`[^`]+`|\w+)(?:\.(?:`[^`]+`|\w+))?)", head, re.I)
        if m:
            name = table_name(m.group(1))
            tables.setdefault(name, new_table(name))["inserts"] += 1
    return tables, views, routines, triggers


# --------------------------------------------------------------------------
# Heuristics (clearly labelled as inferred in the report)
# --------------------------------------------------------------------------

ATT_TABLE_KW = ("attend", "punch", "swipe", "checkin", "check_in", "shift", "leave",
                "holiday", "roster", "biometric", "device", "overtime", "regulari", "timesheet")
ATT_COL_KW = ("in_time", "out_time", "punch", "check_in", "check_out", "clock",
              "status", "shift", "late", "early", "overtime", "working_hours",
              "work_hours", "present", "absent", "date", "half_day")


def singular_candidates(stem: str):
    c = {stem, stem + "s", stem + "es"}
    if stem.endswith("y"):
        c.add(stem[:-1] + "ies")
    return c


def infer_relationships(tables):
    declared = {(t["name"], tuple(f["cols"])) for t in tables.values() for f in t["fks"]}
    names = {n.lower(): n for n in tables}
    inferred = []
    for t in tables.values():
        for col in t["columns"]:
            if (t["name"], (col,)) in declared:
                continue
            low = col.lower()
            if t["pk"] == [col]:
                continue
            m = re.match(r"(.+?)_?id$", low)
            if not m or not m.group(1):
                continue
            for cand in singular_candidates(m.group(1)):
                if cand in names and names[cand] != t["name"]:
                    ref = tables[names[cand]]
                    inferred.append({"table": t["name"], "col": col,
                                     "ref_table": ref["name"],
                                     "ref_cols": ref["pk"] or ["?"]})
                    break
    return inferred


def attendance_candidates(tables):
    hits = []
    for t in tables.values():
        tl = t["name"].lower()
        t_hit = any(k in tl for k in ATT_TABLE_KW)
        cols = [c for c in t["columns"] if any(k in c.lower() for k in ATT_COL_KW)]
        if t_hit or len(cols) >= 3:
            hits.append((t["name"], t_hit, cols))
    return hits


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

def render(tables, views, routines, triggers):
    L = []
    w = L.append
    w("# Schema Report (schema only - no row data)\n")
    w(f"- Tables: **{len(tables)}**  |  Views: **{len(views)}**  |  "
      f"Routines: **{len(routines)}**  |  Triggers: **{len(triggers)}**\n")

    w("## 1. Table overview\n")
    w("| Table | Columns | Primary key | Declared FKs | INSERT statements in dump |")
    w("|---|---|---|---|---|")
    for t in tables.values():
        w(f"| {t['name']} | {len(t['columns'])} | {', '.join(t['pk']) or '**none**'} | "
          f"{len(t['fks'])} | {t['inserts']} |")
    w("")

    w("## 2. Table details\n")
    for t in tables.values():
        w(f"### {t['name']}\n")
        if t["options"]:
            w(f"_Options:_ `{t['options'][:160]}`\n")
        w("| Column | Type | Null | Auto-inc | Default | Comment |")
        w("|---|---|---|---|---|---|")
        for c in t["columns"].values():
            w(f"| {c['name']} | `{c['type']}` | {'Y' if c['nullable'] else 'N'} | "
              f"{'Y' if c['auto_increment'] else ''} | {c['default'] or ''} | {c['comment'] or ''} |")
        w("")
        if t["fks"]:
            w("**Foreign keys (declared):**")
            for f in t["fks"]:
                extra = " ".join(x for x in (f"ON DELETE {f['on_delete']}" if f["on_delete"] else "",
                                             f"ON UPDATE {f['on_update']}" if f["on_update"] else "") if x)
                w(f"- ({', '.join(f['cols'])}) -> {f['ref_table']}({', '.join(f['ref_cols'])}) {extra}".rstrip())
            w("")
        if t["indexes"]:
            w("**Indexes:**")
            for ix in t["indexes"]:
                w(f"- {'UNIQUE ' if ix['unique'] else ''}{ix['name'] or '(unnamed)'}: ({', '.join(ix['cols'])})")
            w("")

    w("## 3. Inferred relationships (NOT declared in the SQL - verify with the client)\n")
    inf = infer_relationships(tables)
    if inf:
        for r in inf:
            w(f"- {r['table']}.{r['col']} -> {r['ref_table']}({', '.join(r['ref_cols'])})  _(inferred from column name)_")
    else:
        w("_None found._")
    w("")

    w("## 4. Attendance-related candidates (keyword heuristic - verify)\n")
    cands = attendance_candidates(tables)
    if cands:
        for name, t_hit, cols in cands:
            w(f"- **{name}**{' (name match)' if t_hit else ''}: {', '.join(cols) or '-'}")
    else:
        w("_None found._")
    w("")

    w("## 5. Views, routines, triggers (names only; bodies not exported)\n")
    w("Views: " + (", ".join(views) or "none"))
    w("Routines: " + (", ".join(f"{k} {n}" for k, n in routines) or "none"))
    w("Triggers: " + (", ".join(f"{n} ({when} on {t})" for n, when, t in triggers) or "none"))
    w("")

    w("## 6. Data-quality flags\n")
    flags = []
    for t in tables.values():
        if not t["pk"]:
            flags.append(f"{t['name']}: no primary key")
        if not t["columns"] and t["inserts"]:
            flags.append(f"{t['name']}: INSERTs found but no CREATE TABLE in this file")
    flags += [f"{r['table']}.{r['col']}: looks like a key but has no declared FK" for r in inf]
    w("\n".join(f"- {f}" for f in flags) if flags else "_None._")
    w("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Schema-only report from a MySQL dump.")
    ap.add_argument("sql_file")
    ap.add_argument("-o", "--output")
    args = ap.parse_args(argv)
    with open(args.sql_file, "r", encoding="utf-8", errors="replace") as fh:
        sql = fh.read()
    report = render(*parse_dump(sql))
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(report)
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
