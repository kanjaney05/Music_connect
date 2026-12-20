const inappropriatePatterns = [
  /\basshole\b/i,
  /\bbastard\b/i,
  /\bbitch\b/i,
  /\bf[au]ck\w*/i,
  /\bshit\w*/i,
  /\bslut\b/i,
  /\bwhore\b/i,
  /\bdick\w*/i,
  /\bcock\w*/i,
  /\bpiss\w*/i,
  /\bcunt\b/i,
  /\bnigger\b/i,
  /\bfaggot\b/i,
]

export function containsInappropriateLanguage(value) {
  const normalized = String(value || '')
    .toLowerCase()
    .replace(/[@]/g, 'a')
    .replace(/[13!]/g, 'i')
    .replace(/[30]/g, 'e')
    .replace(/[$5]/g, 's')
    .replace(/7/g, 't')
  return inappropriatePatterns.some((pattern) => pattern.test(normalized))
}

export function containsInappropriateContent(values) {
  return Object.values(values || {}).some((value) => typeof value === 'string' && containsInappropriateLanguage(value))
}
