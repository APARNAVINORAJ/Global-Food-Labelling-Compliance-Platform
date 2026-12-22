import { useRef, useState } from "react";
import {
  ApiError,
  checkLabel,
  extractLabel,
  type LabelFields,
} from "../api/client";
import type { ComplianceResult as ComplianceResultData } from "../api/mappers";
import ComplianceResult from "../components/ComplianceResult";
import type { Jurisdiction } from "../types/api";

interface LabelCheckPageProps {
  jurisdiction: Jurisdiction;
}

interface FieldConfig {
  key: keyof LabelFields;
  label: string;
  multiline?: boolean;
}

// Order matches the API's declared field order.
const FIELDS: FieldConfig[] = [
  { key: "product_name", label: "Product name" },
  { key: "business_name_address", label: "Business name and address" },
  { key: "ingredient_list", label: "Ingredient list", multiline: true },
  { key: "allergen_declaration", label: "Allergen declaration", multiline: true },
  { key: "nutrition_information", label: "Nutrition information", multiline: true },
  { key: "country_of_origin", label: "Country of origin" },
  { key: "storage_instructions", label: "Storage instructions" },
  { key: "net_weight_volume", label: "Net weight or volume" },
  { key: "date_marking", label: "Date marking" },
  { key: "lot_identification", label: "Lot identification" },
];

const EMPTY_FIELDS: LabelFields = {
  product_name: "",
  business_name_address: "",
  ingredient_list: "",
  allergen_declaration: "",
  nutrition_information: "",
  country_of_origin: "",
  storage_instructions: "",
  net_weight_volume: "",
  date_marking: "",
  lot_identification: "",
};

const EXAMPLE_LABEL: LabelFields = {
  product_name: "Choc Chip Muesli Bars",
  business_name_address:
    "Sunrise Bakery Pty Ltd, 12 Miller Street, Auckland, New Zealand",
  ingredient_list:
    "Rolled oats, wheat flour, sugar, chocolate chips (cocoa mass, sugar, cocoa " +
    "butter, soy lecithin), vegetable oil, honey, salt",
  allergen_declaration:
    "Contains wheat, soy. May contain traces of peanut and tree nut.",
  nutrition_information:
    "Per 100g: Energy 1850kJ, Protein 6.2g, Fat 14.1g, Saturated Fat 5.3g, " +
    "Carbohydrate 58.4g, Sugars 22.1g, Sodium 180mg",
  country_of_origin:
    "Made in New Zealand from at least 70% New Zealand ingredients",
  storage_instructions:
    "Store in a cool, dry place. Once opened, consume within 2 weeks.",
  net_weight_volume: "180g",
  date_marking: "Best Before 12 03 2027",
  lot_identification: "LOT 24A118",
};

// Kept in step with the API, which rejects anything else with the same limits.
const ACCEPTED_IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_IMAGE_BYTES = 8 * 1024 * 1024;

// Errors worth offering a retry for: the service is temporarily down, not
// something wrong with the request itself.
const RETRYABLE_CODES = new Set([
  "MODEL_UNAVAILABLE",
  "RETRIEVAL_UNAVAILABLE",
  "DATABASE_UNAVAILABLE",
]);

export default function LabelCheckPage({ jurisdiction }: LabelCheckPageProps) {
  const [fields, setFields] = useState<LabelFields>(EMPTY_FIELDS);
  const [result, setResult] = useState<ComplianceResultData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  // Photo extraction state, kept separate from the check's own state. The
  // photograph produces values for the form and nothing else: it never
  // produces a result, and reading one never triggers a check.
  const [photo, setPhoto] = useState<File | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractError, setExtractError] = useState<string | null>(null);
  const [extracted, setExtracted] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const extractAbortRef = useRef<AbortController | null>(null);

  function setField(key: keyof LabelFields, value: string) {
    setFields((prev) => ({ ...prev, [key]: value }));
  }

  async function submit() {
    if (loading) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);
    setErrorCode(null);
    setResult(null);

    try {
      setResult(await checkLabel(fields, jurisdiction, controller.signal));
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (err instanceof ApiError) {
        setError(err.message);
        setErrorCode(err.code);
      } else {
        setError("Could not reach the service. Check that the API is running.");
        setErrorCode(null);
      }
    } finally {
      setLoading(false);
    }
  }

  function choosePhoto(file: File | null) {
    setPhoto(file);
    setExtractError(null);
  }

  async function readFromPhoto() {
    if (!photo || extracting || loading) return;

    if (!ACCEPTED_IMAGE_TYPES.includes(photo.type)) {
      setExtractError(
        "That file type is not supported. Choose a JPEG, PNG or WebP photograph."
      );
      return;
    }
    if (photo.size > MAX_IMAGE_BYTES) {
      setExtractError(
        `That photograph is ${(photo.size / 1_048_576).toFixed(1)}MB. The limit is 8MB.`
      );
      return;
    }

    extractAbortRef.current?.abort();
    const controller = new AbortController();
    extractAbortRef.current = controller;

    setExtracting(true);
    setExtractError(null);
    setExtracted(false);

    try {
      const label = await extractLabel(photo, controller.signal);
      // The values go into the form and stop there. The user reviews and
      // corrects them, then presses Check label themselves: a photograph
      // must never produce a compliance result on its own.
      setFields(label.fields);
      setResult(null);
      setError(null);
      setExtracted(true);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setExtractError(
        err instanceof ApiError
          ? err.message
          : "Could not reach the service. Check that the API is running."
      );
    } finally {
      setExtracting(false);
    }
  }

  function fillExample() {
    setFields(EXAMPLE_LABEL);
    setResult(null);
    setError(null);
    setErrorCode(null);
    setExtracted(false);
  }

  function clear() {
    setFields(EMPTY_FIELDS);
    setResult(null);
    setError(null);
    setErrorCode(null);
    setExtracted(false);
    setExtractError(null);
    setPhoto(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  const hasAnyValue = Object.values(fields).some((v) => v.trim().length > 0);

  return (
    <div className="page">
      <header className="page-header">
        <h1>Label check</h1>
        <p className="page-description">
          Check a product label against <strong>{jurisdiction}</strong>{" "}
          labelling requirements, field by field. Leave a field blank if it
          was not on the label, it will be reported as not provided.
        </p>
      </header>

      <div className="card photo-upload">
        <h2 className="photo-upload-title">Read the label from a photo</h2>
        <p className="photo-upload-description">
          Upload a photograph of the label and its printed text will be read
          into the fields below. The photograph is only transcribed, it is not
          assessed. Check the values, correct anything misread, then run the
          check yourself.
        </p>

        <div className="field">
          <label htmlFor="label-photo">Label photograph (JPEG, PNG or WebP, up to 8MB)</label>
          <input
            id="label-photo"
            ref={fileInputRef}
            type="file"
            accept={ACCEPTED_IMAGE_TYPES.join(",")}
            onChange={(e) => choosePhoto(e.target.files?.[0] ?? null)}
            disabled={extracting || loading}
          />
        </div>

        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void readFromPhoto()}
            disabled={!photo || extracting || loading}
          >
            {extracting ? "Reading the label from the photograph..." : "Read label from photo"}
          </button>
        </div>

        {extractError && (
          <div className="notice-error photo-upload-error">
            <strong>Could not read the label</strong>
            <p>{extractError}</p>
          </div>
        )}
      </div>

      {extracted && (
        <div className="card notice-info">
          <strong>These values were read from a photograph</strong>
          <p>
            They are a transcription, not a compliance result, and may be
            misread or incomplete. Check every field against the label and
            correct it before running the check.
          </p>
        </div>
      )}

      <div className="card">
        <div className="form-actions label-check-actions">
          <button type="button" className="btn-secondary" onClick={fillExample} disabled={loading}>
            Fill with an example label
          </button>
          {hasAnyValue && !loading && (
            <button type="button" className="btn-secondary" onClick={clear}>
              Clear
            </button>
          )}
        </div>

        <div className="label-field-grid">
          {FIELDS.map(({ key, label, multiline }) => (
            <div className="field" key={key}>
              <label htmlFor={`label-${key}`}>{label}</label>
              {multiline ? (
                <textarea
                  id={`label-${key}`}
                  rows={3}
                  className="full-width"
                  value={fields[key]}
                  onChange={(e) => setField(key, e.target.value)}
                  disabled={loading}
                />
              ) : (
                <input
                  id={`label-${key}`}
                  type="text"
                  className="full-width"
                  value={fields[key]}
                  onChange={(e) => setField(key, e.target.value)}
                  disabled={loading}
                />
              )}
            </div>
          ))}
        </div>

        <div className="form-actions">
          <button
            type="button"
            className="btn-primary"
            onClick={() => void submit()}
            disabled={loading}
          >
            {loading
              ? "Checking the label against the regulation, this can take a little while..."
              : "Check label"}
          </button>
        </div>
      </div>

      {error && (
        <div className="card notice-error">
          <strong>
            {errorCode === "QUOTA_EXCEEDED" ? "Query limit reached" : "Something went wrong"}
          </strong>
          <p>{error}</p>
          {errorCode && RETRYABLE_CODES.has(errorCode) && (
            <div className="form-actions">
              <button type="button" className="btn-secondary" onClick={() => void submit()}>
                Retry
              </button>
            </div>
          )}
        </div>
      )}

      {result && <ComplianceResult result={result} />}
    </div>
  );
}
