# Running the demo

End to end on your machine. No AWS, no Pinecone, no paid API.

## 1. Prerequisites

1. Poppler must be installed, with its `bin` folder on PATH, so that
   `pdftotext` is available. Windows builds:
   https://github.com/oschwartz10612/poppler-windows/releases

## 2. Install

```bash
cd ingestion
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
```

## 3. Get a free API key

Sign up at console.groq.com. No card required.

Copy `.env.example` to `.env` and fill in `GROQ_API_KEY`.

## 4. Build the index

```bash
python parse_fsanz.py ../data/raw/food_standards_code.pdf data/processed/chunks.json
python build_index.py data/processed/chunks.json index
```

The first run downloads the embedding model, about 130MB. Indexing takes a few
minutes.

**Expected parse output**, so you can tell whether it worked: 100% of chunks
carrying a Standard or Schedule, and a section number figure well above zero,
typically between 37 and 38 percent (not every chunk falls inside a numbered
clause). Do not expect an exact chunk count: it depends on which Poppler
build's `pdftotext` is on PATH, since different builds space the two-space
gap between a clause number and its title differently, which is what
`SECTION_RE` keys off. The exact extractor version used is recorded in
`data/processed/chunks.manifest.json`, and carried through into
`index/manifest.json`, so an index can always say which tool built it.

**Watch the token report.** It prints how many chunks exceed the model's limit.
If that number is not near zero, chunk size needs reducing, because anything
over the limit is silently truncated when embedded.

## 5. Check retrieval on its own

```bash
python retriever.py "Can I add potassium sorbate to a fruit juice?"
```

This needs no API key. If the results look sensible, retrieval is working and
any later problem is in generation rather than search.

## 6. Run a question end to end, without the API or frontend

```bash
python ask.py "What must appear in a nutrition information panel?"
```

This needs a Groq key (step 3), since it calls the LLM to generate the answer.
`--raw`, `--expand` and `--rewrite` also exist: `--raw` prints the model's
unparsed reply before the USED line is stripped out, and `--expand`
(cross reference resolution) and `--rewrite` (query rewriting) are both off
by default pending the evaluation harness that will confirm they help before
they are turned on everywhere.

## 7. Start the API

```bash
uvicorn server:app --reload --port 8000
```

Check it: http://localhost:8000/api/health

## 8. Start the frontend

```bash
cd ../frontend
npm run dev
```

Open http://localhost:5173, sign in, and ask a question.

Vite proxies `/api` to port 8000, so no CORS configuration is needed in
development.

## What to show

Ask something the regulation covers, for example whether potassium sorbate is
permitted in a fruit juice. The answer comes back with the Standard and section
it was drawn from.

Then ask something it does not cover. The system says so instead of inventing an
answer.

Both behaviours are the point. Phase one could do neither: it had no clause
level metadata to cite from, and its prompt allowed the model to answer from its
own knowledge when retrieval came up short.

The footer under each answer shows the model used and the tokens consumed, which
is where the cost per question figure comes from.

## Notes

`server.py` is a development API. No authentication, no quota enforcement, no
database. Those belong in the production backend. When it is ready, the
retrieval and generation modules move across unchanged and this file is deleted.
