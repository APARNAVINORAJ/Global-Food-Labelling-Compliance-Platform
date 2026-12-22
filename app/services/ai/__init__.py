"""
Real AI pipeline behind ComplianceAiService: retrieval, grounded checking and
answering, and label photo transcription.

Nothing in this package talks to AWS or Pinecone at import time. Everything
that does is built lazily (see service.py), so importing this package is
always safe, including in a test run with no credentials configured.
"""
