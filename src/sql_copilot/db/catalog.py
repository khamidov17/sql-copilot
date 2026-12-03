"""Schema catalog (table and column comments) used as the agent's schema docs."""

from __future__ import annotations

from dataclasses import dataclass, field

import psycopg


@dataclass
class Column:
    name: str
    type: str
    comment: str
    references: str | None = None


@dataclass
class Table:
    name: str
    comment: str
    columns: list[Column] = field(default_factory=list)


@dataclass
class Catalog:
    tables: dict[str, Table]

    @property
    def table_names(self) -> list[str]:
        return list(self.tables)

    def summary(self) -> str:
        """One block per table: name, comment, column names. Used for schema selection."""
        out = []
        for t in self.tables.values():
            cols = ", ".join(c.name for c in t.columns)
            out.append(f"- {t.name}: {t.comment}\n  columns: {cols}")
        return "\n".join(out)

    def detail(self, names: list[str] | None = None) -> str:
        """Full DDL-like description with types, comments and foreign keys."""
        out = []
        for t in self.tables.values():
            if names is not None and t.name not in names:
                continue
            lines = [f"TABLE app.{t.name}  -- {t.comment}"]
            for c in t.columns:
                ref = f" -> {c.references}" if c.references else ""
                lines.append(f"  {c.name} {c.type}{ref}  -- {c.comment}")
            out.append("\n".join(lines))
        return "\n\n".join(out)

    def to_json(self) -> list[dict]:
        return [
            {
                "name": t.name,
                "comment": t.comment,
                "columns": [
                    {
                        "name": c.name,
                        "type": c.type,
                        "comment": c.comment,
                        "references": c.references,
                    }
                    for c in t.columns
                ],
            }
            for t in self.tables.values()
        ]


_COLS = """
SELECT c.relname, coalesce(obj_description(c.oid, 'pg_class'), ''), a.attname,
       format_type(a.atttypid, a.atttypmod), coalesce(col_description(c.oid, a.attnum), '')
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'app'
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
WHERE c.relkind = 'r'
ORDER BY c.relname, a.attnum
"""
_FKS = """
SELECT c.relname, a.attname, rc.relname, ra.attname
FROM pg_constraint k
JOIN pg_class c ON c.oid = k.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'app'
JOIN pg_class rc ON rc.oid = k.confrelid
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.conkey[1]
JOIN pg_attribute ra ON ra.attrelid = rc.oid AND ra.attnum = k.confkey[1]
WHERE k.contype = 'f'
"""


def load_catalog(url: str) -> Catalog:
    tables: dict[str, Table] = {}
    with psycopg.connect(url) as conn:
        for rel, tcomment, col, typ, ccomment in conn.execute(_COLS).fetchall():
            t = tables.setdefault(rel, Table(rel, tcomment))
            t.columns.append(Column(col, typ, ccomment))
        for rel, col, rrel, rcol in conn.execute(_FKS).fetchall():
            for c in tables[rel].columns:
                if c.name == col:
                    c.references = f"{rrel}.{rcol}"
    return Catalog(tables)
