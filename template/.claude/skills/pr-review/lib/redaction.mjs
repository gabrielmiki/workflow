// Canonical secret redactor for pr-review evidence in this harness.
//
// The upstream skill imported its host repository's TypeScript redactors; a harness project
// may have none, so the same two entry points live here. The token families mirror
// .harness/bin/review.py::SECRET_PATTERNS, so the shadow review and the cross-family review
// refuse the same credential shapes (private keys are redacted by the builder itself).

const TOKEN_RULES = [
  ["github_token", /\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})/g],
  ["anthropic_key", /\bsk-ant-[A-Za-z0-9_-]{20,}/g],
  ["api_secret_key", /\bsk-[A-Za-z0-9_-]{20,}/g],
  ["aws_access_key", /\bAKIA[0-9A-Z]{16}\b/g],
  ["google_api_key", /\bAIza[0-9A-Za-z_-]{35}\b/g],
  ["slack_token", /\bxox[abprs]-[A-Za-z0-9-]{10,}/g],
  ["service_account_json", /"type"\s*:\s*"service_account"/g],
];

const BEARER_HEADER = /\bAuthorization:\s*Bearer\s+[^\s"'`]+/gi;

/** Redacts known credential shapes. Returns `{ redacted, count }`. */
export function redactSecrets(text) {
  let count = 0;
  let redacted = String(text).replace(BEARER_HEADER, () => {
    count += 1;
    return "[REDACTED:authorization_header]";
  });
  for (const [label, pattern] of TOKEN_RULES) {
    redacted = redacted.replace(pattern, () => {
      count += 1;
      return `[REDACTED:${label}]`;
    });
  }
  return { redacted, count };
}

/** Redacts the value of every Authorization header, whatever its scheme. */
export function redactGithubSecrets(text) {
  return String(text).replace(/\b(Authorization:)[ \t]*(?!\*\*\*)[^\s"'`\n][^"'`\n]*/gi, "$1 ***");
}
