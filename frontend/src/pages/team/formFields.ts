// Helpers for building intake forms. The backend (app/teams/forms.py) refuses properties a
// field type doesn't have, so cleanField keeps exactly the ones each type allows.
import type { FieldType, FormField } from './types'

const KEY_RE = /^[a-z][a-z0-9_]{0,39}$/

export function isValidKey(key: string): boolean {
  return KEY_RE.test(key)
}

/** "Start date?" -> "start_date", made unique among `taken`. */
export function keyFromLabel(label: string, taken: string[]): string {
  let base = label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 36)
  if (!base) base = 'field'
  if (!/^[a-z]/.test(base)) base = `f_${base}`.slice(0, 36)
  let key = base
  for (let n = 2; taken.includes(key); n += 1) key = `${base}_${n}`
  return key
}

export function newField(type: FieldType): FormField {
  const field: FormField = { key: '', label: '', type, required: false, help_text: '' }
  return withTypeDefaults(field)
}

/** Fill in the settings a type needs (keeping any already set). */
export function withTypeDefaults(field: FormField): FormField {
  switch (field.type) {
    case 'short_text':
      return { ...field, max_length: field.max_length ?? 200 }
    case 'long_text':
      return { ...field, max_length: field.max_length ?? 5000 }
    case 'dropdown':
    case 'checkboxes':
      return { ...field, options: field.options ?? [] }
    case 'number':
      return { ...field, min: field.min ?? null, max: field.max ?? null, integer: field.integer ?? false }
    case 'file':
      return { ...field, max_files: field.max_files ?? 5, max_size_mb: field.max_size_mb ?? 10 }
    default:
      return field
  }
}

export function cleanField(field: FormField): FormField {
  const base = { key: field.key, label: field.label.trim(), type: field.type, required: field.required, help_text: field.help_text.trim() }
  switch (field.type) {
    case 'short_text':
    case 'long_text':
      return { ...base, max_length: field.max_length }
    case 'dropdown':
    case 'checkboxes':
      return { ...base, options: (field.options ?? []).map((o) => o.trim()).filter(Boolean) }
    case 'number':
      return { ...base, min: field.min ?? null, max: field.max ?? null, integer: field.integer ?? false }
    case 'file':
      return { ...base, max_files: field.max_files, max_size_mb: field.max_size_mb }
    default:
      return base
  }
}

/** Problems to fix before a field can be saved (the backend checks everything again). */
export function fieldProblems(field: FormField, otherKeys: string[]): string[] {
  const problems: string[] = []
  if (!field.label.trim()) problems.push('Give the field a label.')
  if (!isValidKey(field.key)) problems.push('The key must start with a letter and use only a–z, 0–9 and _.')
  if (otherKeys.includes(field.key)) problems.push('Another field already uses this key.')
  if (field.type === 'dropdown' || field.type === 'checkboxes') {
    const options = (field.options ?? []).map((o) => o.trim().toLowerCase()).filter(Boolean)
    if (options.length === 0) problems.push('Add at least one option.')
    if (new Set(options).size !== options.length) problems.push('Options must be unique.')
  }
  if (field.type === 'number' && field.min != null && field.max != null && field.min > field.max) {
    problems.push('The minimum is larger than the maximum.')
  }
  return problems
}
