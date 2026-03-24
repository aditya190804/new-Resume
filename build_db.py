#!/usr/bin/env python3
"""
build_db.py — Ingests SAP O2C JSONL data into SQLite.
Run this once before starting the server.

Usage: python3 build_db.py [data_dir] [db_path]
  data_dir: path to sap-o2c-data/ (default: ./sap-o2c-data)
  db_path:  path for output DB (default: ./o2c.db)
"""

import sqlite3
import json
import glob
import sys
import os
from pathlib import Path

DATA_DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sap-o2c-data")
DB_PATH  = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("o2c.db")


def load_jsonl(pattern):
    rows = []
    for f in sorted(glob.glob(str(pattern))):
        with open(f) as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return rows


def flatten(d, prefix=""):
    """Flatten nested dicts. Stringify complex values. Simplify time objects."""
    out = {}
    for k, v in d.items():
        key = f"{prefix}_{k}" if prefix else k
        if isinstance(v, dict):
            # Collapse time objects like {hours:6, minutes:49, seconds:13} → "06:49:13"
            if set(v.keys()) <= {"hours", "minutes", "seconds"}:
                out[key] = f"{v.get('hours',0):02d}:{v.get('minutes',0):02d}:{v.get('seconds',0):02d}"
            else:
                out.update(flatten(v, key))
        elif v is None:
            out[key] = None
        elif isinstance(v, bool):
            out[key] = str(v)  # store as 'True'/'False' text
        elif isinstance(v, (int, float)):
            out[key] = str(v)
        else:
            out[key] = v
    return out


def create_and_load(conn, table, pattern, pk_fields=None):
    rows = load_jsonl(DATA_DIR / pattern)
    if not rows:
        print(f"  [SKIP] {table} — no data found at {DATA_DIR / pattern}")
        return 0

    flat_rows = [flatten(r) for r in rows]

    # Union of all column names (order-preserving)
    cols = list(dict.fromkeys(k for r in flat_rows for k in r))

    cur = conn.cursor()
    cur.execute(f"DROP TABLE IF EXISTS {table}")

    col_defs = ", ".join(f'"{c}" TEXT' for c in cols)
    if pk_fields:
        pk = ", ".join(f'"{p}"' for p in pk_fields)
        cur.execute(f'CREATE TABLE "{table}" ({col_defs}, PRIMARY KEY ({pk}))')
    else:
        cur.execute(f'CREATE TABLE "{table}" ({col_defs})')

    placeholders = ", ".join("?" for _ in cols)
    inserted = 0
    for r in flat_rows:
        vals = [r.get(c) for c in cols]
        try:
            cur.execute(f'INSERT OR IGNORE INTO "{table}" VALUES ({placeholders})', vals)
            inserted += 1
        except Exception:
            pass

    conn.commit()
    count = cur.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    print(f"  {table}: {count} rows, {len(cols)} columns")
    return count


def create_indexes(conn):
    """Create indexes on key join columns for query performance."""
    indexes = [
        ("idx_so_items_so",        "sales_order_items",         "salesOrder"),
        ("idx_so_items_material",  "sales_order_items",         "material"),
        ("idx_del_items_ref",      "outbound_delivery_items",   "referenceSdDocument"),
        ("idx_del_items_del",      "outbound_delivery_items",   "deliveryDocument"),
        ("idx_bill_items_ref",     "billing_document_items",    "referenceSdDocument"),
        ("idx_bill_items_bill",    "billing_document_items",    "billingDocument"),
        ("idx_bill_items_material","billing_document_items",    "material"),
        ("idx_je_ref",             "journal_entries",           "referenceDocument"),
        ("idx_je_acct",            "journal_entries",           "accountingDocument"),
        ("idx_pay_acct",           "payments",                  "accountingDocument"),
        ("idx_pay_clearing",       "payments",                  "clearingAccountingDocument"),
        ("idx_bp_partner",         "business_partners",         "businessPartner"),
        ("idx_prod_desc_prod",     "product_descriptions",      "product"),
        ("idx_bill_hdrs_acct",     "billing_document_headers",  "accountingDocument"),
        ("idx_bill_hdrs_party",    "billing_document_headers",  "soldToParty"),
        ("idx_so_hdrs_party",      "sales_order_headers",       "soldToParty"),
    ]
    cur = conn.cursor()
    for idx_name, table, col in indexes:
        try:
            cur.execute(f'CREATE INDEX IF NOT EXISTS {idx_name} ON "{table}" ("{col}")')
        except Exception as e:
            print(f"  [WARN] Index {idx_name}: {e}")
    conn.commit()
    print(f"  Created {len(indexes)} indexes")


def main():
    if not DATA_DIR.exists():
        print(f"Error: data directory '{DATA_DIR}' not found.")
        print("Usage: python3 build_db.py [path/to/sap-o2c-data]")
        sys.exit(1)

    print(f"Building database: {DB_PATH}")
    print(f"Data source: {DATA_DIR}")
    print()

    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    print("Loading tables...")
    create_and_load(conn, "sales_order_headers",
                    "sales_order_headers/*.jsonl",           ["salesOrder"])
    create_and_load(conn, "sales_order_items",
                    "sales_order_items/*.jsonl",              ["salesOrder", "salesOrderItem"])
    create_and_load(conn, "sales_order_schedule_lines",
                    "sales_order_schedule_lines/*.jsonl")
    create_and_load(conn, "outbound_delivery_headers",
                    "outbound_delivery_headers/*.jsonl",      ["deliveryDocument"])
    create_and_load(conn, "outbound_delivery_items",
                    "outbound_delivery_items/*.jsonl",        ["deliveryDocument", "deliveryDocumentItem"])
    create_and_load(conn, "billing_document_headers",
                    "billing_document_headers/*.jsonl",       ["billingDocument"])
    create_and_load(conn, "billing_document_items",
                    "billing_document_items/*.jsonl",         ["billingDocument", "billingDocumentItem"])
    create_and_load(conn, "billing_document_cancellations",
                    "billing_document_cancellations/*.jsonl", ["billingDocument"])
    create_and_load(conn, "journal_entries",
                    "journal_entry_items_accounts_receivable/*.jsonl",
                    ["accountingDocument", "accountingDocumentItem"])
    create_and_load(conn, "payments",
                    "payments_accounts_receivable/*.jsonl")
    create_and_load(conn, "business_partners",
                    "business_partners/*.jsonl",              ["businessPartner"])
    create_and_load(conn, "business_partner_addresses",
                    "business_partner_addresses/*.jsonl")
    create_and_load(conn, "products",
                    "products/*.jsonl",                       ["product"])
    create_and_load(conn, "product_descriptions",
                    "product_descriptions/*.jsonl",           ["product", "language"])
    create_and_load(conn, "plants",
                    "plants/*.jsonl",                         ["plant"])
    create_and_load(conn, "product_plants",
                    "product_plants/*.jsonl",                 ["product", "plant"])
    create_and_load(conn, "customer_company_assignments",
                    "customer_company_assignments/*.jsonl")
    create_and_load(conn, "customer_sales_area_assignments",
                    "customer_sales_area_assignments/*.jsonl")

    print()
    print("Creating indexes...")
    create_indexes(conn)

    print()
    print(f"Done! Database written to: {DB_PATH}")
    print(f"Size: {DB_PATH.stat().st_size / 1024:.1f} KB")
    conn.close()


if __name__ == "__main__":
    main()
