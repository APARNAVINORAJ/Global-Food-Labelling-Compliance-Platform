import { useRef, useState } from "react";
import { ApiError, checkClaims, type ClaimsFields } from "../api/client";
import type { ComplianceResult as ComplianceResultData } from "../api/mappers";
import ComplianceResult from "../components/ComplianceResult";
import type { Jurisdiction } from "../types/api";

interface NutritionClaimsPageProps {
  jurisdiction: Jurisdiction;
}

// Matches claims_check.CLAIMS in the backend, in the same order.
const CLAIM_OPTIONS: { key: string; label: string }[] = [
  { key: "low_fat", label: "Low fat" },
  { key: "reduced_fat", label: "Reduced fat" },
  { key: "fat_free", label: "Fat free" },
  { key: "low_sugar", label: "Low sugar" },
  { key: "no_added_sugar", label: "No added sugar" },
  { key: "good_source_of_protein", label: "Good source of protein" },
  { key: "high_in_fibre", label: "High in fibre" },
  { key: "low_sodium", label: "Low sodium" },
  { key: "gluten_free", label: "Gluten free" },
  { key: "light", label: "Light" },
];

const EMPTY_FIELDS: ClaimsFields = {
  product_name: "",
  product_type: "",
  nutrition_info: "",
  claims: [],
};

const EXAMPLE_CLAIMS: ClaimsFields = {
  product_name: "Choc Chip Muesli Bars",
  product_type: "Cereal bar",
  nutrition_info:
    "Per 100g: Energy 1850kJ, Protein 6.2g, Fat 14.1g, Saturated Fat 5.3g, " +
    "Carbohydrate 58.4g, Sugars 22.1g, Dietary Fibre 7.5g, Sodium 180mg",
  claims: ["low_fat", "reduced_fat", "good_source_of_protein", "high_in_fibre", "gluten_free"],
};

export default function NutritionClaimsPage({ jurisdiction }: NutritionClaimsPageProps) {
  const [fields, setFields] = useState<ClaimsFields>(EMPTY_FIELDS);
  const [result, setResult] = useState<ComplianceResultData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  function setField(key: "product_name" | "product_type" | "nutrition_info", value: string) {
    setFields((prev) => ({ ...prev, [key]: value }));
  }

  function toggleClaim(key: string) {
    setFields((prev) => ({
      ...prev,
      claims: prev.claims.includes(key)
        ? prev.claims.filter((c) => c !== key)
        : [...prev.claims, key],
    }));
  }

  async function submit() {
    if (loading) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setResult(null);

    try {
      setResult(await checkClaims(fields, jurisdiction, controller.signal));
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

  function fillExample() {
    setFields(EXAMPLE_CLAIMS);
    setResult(null);
    setError(null);
  }

  function clear() {
    setFields(EMPTY_FIELDS);
    setResult(null);
    setError(null);
  }

  const hasAnyValue =
    fields.product_name.trim().length > 0 ||
    fields.product_type.trim().length > 0 ||
    fields.nutrition_info.trim().length > 0 ||
    fields.claims.length > 0;

  return (
    <div className="page">
      <header className="page-header">
        <h1>Nutrition claims</h1>
        <p className="page-description">
          Verify nutrition content claims against{" "}
          <strong>{jurisdiction}</strong> requirements, using the declared
          nutrition information panel.
        </p>
      </header>

      <div className="card">
        <div className="form-actions label-check-actions">
          <button type="button" className="btn-secondary" onClick={fillExample} disabled={loading}>
            Fill with an example
          </button>
          {hasAnyValue && !loading && (
            <button type="button" className="btn-secondary" onClick={clear}>
              Clear
            </button>
          )}
        </div>

        <div className="label-field-grid">
          <div className="field">
            <label htmlFor="claims-product-name">Product name</label>
            <input
              id="claims-product-name"
              type="text"
              className="full-width"
              value={fields.product_name}
              onChange={(e) => setField("product_name", e.target.value)}
              disabled={loading}
            />
          </div>

          <div className="field">
            <label htmlFor="claims-product-type">Product type</label>
            <input
              id="claims-product-type"
              type="text"
              className="full-width"
              value={fields.product_type}
              onChange={(e) => setField("product_type", e.target.value)}
              disabled={loading}
            />
          </div>

          <div className="field">
            <label htmlFor="claims-nutrition-info">Nutrition information panel</label>
            <textarea
              id="claims-nutrition-info"
              rows={3}
              className="full-width"
              value={fields.nutrition_info}
              onChange={(e) => setField("nutrition_info", e.target.value)}
              disabled={loading}
            />
          </div>
        </div>

        <div className="field">
          <label>Claims made on the label</label>
          <div className="claim-checkbox-grid">
            {CLAIM_OPTIONS.map(({ key, label }) => (
              <label className="claim-checkbox" key={key}>
                <input
                  type="checkbox"
                  checked={fields.claims.includes(key)}
                  onChange={() => toggleClaim(key)}
                  disabled={loading}
                />
                {label}
              </label>
            ))}
          </div>
        </div>

        <div className="form-actions">
          <button
            type="button"
            className="btn-primary"
            onClick={() => void submit()}
            disabled={loading}
          >
            {loading
              ? "Checking the claims against the regulation, this can take a little while..."
              : "Check claims"}
          </button>
        </div>
      </div>

      {error && (
        <div className="card notice-error">
          <strong>Something went wrong</strong>
          <p>{error}</p>
        </div>
      )}

      {result && <ComplianceResult result={result} />}
    </div>
  );
}
