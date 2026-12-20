#!/bin/sh
# Tests an already running Compose deployment and requires real pgvector retrieval.
set -eu
EXPECT_POLICY_BACKEND=pgvector_fts python3 verify.py
