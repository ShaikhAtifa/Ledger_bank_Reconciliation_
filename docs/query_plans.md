# Query plans for fact_transactions

Plans from SQLite EXPLAIN QUERY PLAN, with and without the two secondary indexes.

## Orphaned refunds (join on the primary key)

Without secondary indexes:
- SEARCH r USING INDEX sqlite_autoindex_fact_transactions_1 (source=?)
- SEARCH p USING INDEX sqlite_autoindex_fact_transactions_1 (source=? AND source_id=?) LEFT-JOIN

With secondary indexes:
- SEARCH r USING INDEX sqlite_autoindex_fact_transactions_1 (source=?)
- SEARCH p USING INDEX sqlite_autoindex_fact_transactions_1 (source=? AND source_id=?) LEFT-JOIN

## Every refund of one payment (needs an index on original_id)

Without secondary indexes:
- SCAN fact_transactions

With secondary indexes:
- SEARCH fact_transactions USING INDEX ix_txn_original (original_id=?)

## Settlements in a date window (needs an index on txn_date)

Without secondary indexes:
- SEARCH fact_transactions USING INDEX sqlite_autoindex_fact_transactions_1 (source=?)

With secondary indexes:
- SEARCH fact_transactions USING INDEX sqlite_autoindex_fact_transactions_1 (source=?)

## What this shows

- The original_id lookup changes from a full table scan to an index search, so the index earns its place.
- The date-window query keeps using the primary key, because the planner filters on source first. The txn_date index only helps queries that do not filter on source.
- The orphaned-refund join already uses the primary key, so it needs no extra index.
