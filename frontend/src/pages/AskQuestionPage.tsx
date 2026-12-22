import { useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { ApiError, askQuestion } from "../api/client";
import type { AnswerResult } from "../api/mappers";
import CitationList from "../components/CitationList";
import type { Jurisdiction } from "../types/api";

interface AskQuestionPageProps {
  jurisdiction: Jurisdiction;
}

const EXAMPLES = [
  "Can I add potassium sorbate to a fruit juice product?",
  "Which ingredients need an allergen declaration on a label?",
  "What warning statements are required on caffeinated beverages?",
  "When can a product be labelled as a good source of protein?",
];

export default function AskQuestionPage({ jurisdiction }: AskQuestionPageProps) {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AnswerResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  async function submit(text: string) {
    const trimmed = text.trim();
    if (trimmed.length < 3 || loading) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setResult(null);

    try {
      setResult(await askQuestion(trimmed, jurisdiction, controller.signal));
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reach the service. Check that the API is running."
      );
    } finally {
      setLoading(false);
    }
  }

  function useExample(example: string) {
    setQuestion(example);
    void submit(example);
  }

  return (
    <div className="page">
      <h1>Ask a question</h1>
      <p>
        Ask a plain-English question about food labelling regulations for{" "}
        <strong>{jurisdiction}</strong>. Answers are drawn from the regulation
        itself, with the clause they came from.
      </p>

      <div className="card">
        <label htmlFor="question-input">
          <strong>Question</strong>
        </label>
        <textarea
          id="question-input"
          rows={4}
          className="full-width"
          placeholder="Type your question here..."
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void submit(question);
          }}
          disabled={loading}
        />

        <div className="form-actions">
          <button
            type="button"
            className="btn-primary"
            onClick={() => void submit(question)}
            disabled={loading || question.trim().length < 3}
          >
            {loading ? "Searching the regulation..." : "Ask"}
          </button>
          {question && !loading && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setQuestion("");
                setResult(null);
                setError(null);
              }}
            >
              Clear
            </button>
          )}
        </div>
      </div>

      {!result && !loading && !error && (
        <div className="card">
          <strong>Example questions</strong>
          <div className="example-list">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                className="example-item"
                onClick={() => useExample(example)}
              >
                {example}
              </button>
            ))}
          </div>
        </div>
      )}

      {error && (
        <div className="card notice-error">
          <strong>Something went wrong</strong>
          <p>{error}</p>
        </div>
      )}

      {result && (
        <div className="card">
          {result.insufficientEvidence ? (
            <>
              <strong>Not covered</strong>
              <p>{result.answer}</p>
            </>
          ) : (
            <>
              <strong>Answer</strong>
              <div className="answer-text">
                <ReactMarkdown>{result.answer}</ReactMarkdown>
              </div>

              {result.citations.length > 0 && (
                <CitationList citations={result.citations} />
              )}
            </>
          )}

          <p className="usage-note">
            {result.plan} plan ·{" "}
            {result.remainingQueries === null
              ? "unlimited queries remaining"
              : `${result.remainingQueries} queries remaining`}
          </p>
        </div>
      )}
    </div>
  );
}
