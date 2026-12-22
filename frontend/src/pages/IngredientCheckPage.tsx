import { useRef, useState } from "react";
import { ApiError, checkIngredients, type IngredientsFields } from "../api/client";
import type { ComplianceResult as ComplianceResultData } from "../api/mappers";
import ComplianceResult from "../components/ComplianceResult";
import type { Jurisdiction } from "../types/api";

interface IngredientCheckPageProps {
  jurisdiction: Jurisdiction;
}

const EMPTY_FIELDS: IngredientsFields = {
  ingredient_list: "",
  product_name: "",
  allergen_declaration: "",
};

// Contains an E number (E202) and a compound ingredient (chocolate chips
// with its own sub-ingredients) to demonstrate both normalisation paths, plus
// the two optional fields so percentage_labelling and allergen_declarations
// are judged rather than reported as needing more information.
const EXAMPLE_INGREDIENTS: IngredientsFields = {
  product_name: "Choc Chip Muesli Bars",
  ingredient_list:
    "Rolled oats, wheat flour, sugar, chocolate chips (cocoa mass, sugar, cocoa " +
    "butter, soy lecithin), vegetable oil, honey, salt, potassium sorbate (E202), " +
    "natural flavor",
  allergen_declaration: "Contains wheat, soy. May contain traces of peanut and tree nut.",
};

export default function IngredientCheckPage({ jurisdiction }: IngredientCheckPageProps) {
  const [fields, setFields] = useState<IngredientsFields>(EMPTY_FIELDS);
  const [result, setResult] = useState<ComplianceResultData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  function setField(key: keyof IngredientsFields, value: string) {
    setFields((prev) => ({ ...prev, [key]: value }));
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
      setResult(await checkIngredients(fields, jurisdiction, controller.signal));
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
    setFields(EXAMPLE_INGREDIENTS);
    setResult(null);
    setError(null);
  }

  function clear() {
    setFields(EMPTY_FIELDS);
    setResult(null);
    setError(null);
  }

  const hasAnyValue =
    fields.ingredient_list.trim().length > 0 ||
    fields.product_name.trim().length > 0 ||
    fields.allergen_declaration.trim().length > 0;

  return (
    <div className="page">
      <header className="page-header">
        <h1>Ingredient check</h1>
        <p className="page-description">
          Check whether a product&apos;s ingredient list complies with{" "}
          <strong>{jurisdiction}</strong> regulations. Checks apply to the
          statement of ingredients as a whole, not to individual items.
          Product name and allergen declaration are optional, but without
          them percentage labelling and allergen declarations can&apos;t be
          judged.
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
            <label htmlFor="ingredient-product-name">Product name (optional)</label>
            <input
              id="ingredient-product-name"
              type="text"
              className="full-width"
              value={fields.product_name}
              onChange={(e) => setField("product_name", e.target.value)}
              disabled={loading}
            />
          </div>

          <div className="field">
            <label htmlFor="ingredient-allergen-declaration">Allergen declaration (optional)</label>
            <input
              id="ingredient-allergen-declaration"
              type="text"
              className="full-width"
              value={fields.allergen_declaration}
              onChange={(e) => setField("allergen_declaration", e.target.value)}
              disabled={loading}
            />
          </div>
        </div>

        <div className="field">
          <label htmlFor="ingredient-input">Ingredient list</label>
          <textarea
            id="ingredient-input"
            rows={6}
            className="full-width"
            placeholder="Paste an ingredient list, separated by commas…"
            value={fields.ingredient_list}
            onChange={(e) => setField("ingredient_list", e.target.value)}
            disabled={loading}
          />
        </div>

        <div className="form-actions">
          <button
            type="button"
            className="btn-primary"
            onClick={() => void submit()}
            disabled={loading}
          >
            {loading
              ? "Checking the ingredient list against the regulation, this can take a little while..."
              : "Check ingredients"}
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
