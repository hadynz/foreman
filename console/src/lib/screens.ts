/** Descriptions from factory/screens.py. The values a form sends come only from the fields visible now. */
export type Values = Record<string, string>;

export type Field = {
  name: string; label: string; description: string;
  kind: "text" | "long_text" | "secret" | "choice" | "switch" | "number" | "patterns";
  when?: Values; optional?: boolean; placeholder?: string; default?: string;
  numbered?: boolean; warning?: string;
  options?: { label: string; value: string }[]; search?: string;
  numeric?: boolean; min?: number; max?: number; max_length?: number; rows?: number;
};

export type Screen = {
  title: string; description?: string; fields: Field[]; submit?: string; submitting?: string;
  note?: string; waiting?: string; empty?: string;
  alternative?: Screen;
};

/** A choice can select the next choice's options. Walk the fields in order, falling back to the
    first option when the old one no longer applies. */
export function resolve(fields: Field[], entered: Values) {
  const shown: Field[] = [];
  const values: Values = {};
  for (const field of fields) {
    if (field.when && !Object.entries(field.when).every(([key, value]) => values[key] === value)) continue;
    shown.push(field);
    const value = entered[field.name] ?? field.default ?? (field.kind === "switch" ? "false" : "");
    const choices = field.options;
    values[field.name] = choices?.length && !choices.some((option) => option.value === value) ? choices[0].value : value;
  }
  const missing = shown.some((field) => !field.optional && !values[field.name].trim());
  return { shown, values, missing };
}
