import { execFileSync } from "node:child_process";
import { realpathSync } from "node:fs";
import path from "node:path";

/** Identifies the serialized code-quality evidence contract. */
export const CODE_QUALITY_SCHEMA_VERSION = "code-quality-v1";
const SUPPRESSION_PATHS = ["eslint-suppressions.json", "frontend/eslint-suppressions.json"];
const LARGE_COMMENT_BLOCK_LINES = 8;
const GIT_TIMEOUT_MS = 10_000;
// Keep peak blob retention independent of the total number of changed source files.
const SOURCE_BATCH_MAX_FILES = 64;
const SOURCE_BATCH_MAX_BYTES = 8 * 1024 * 1024;
const SOURCE_BATCH_MAX_BUFFER_BYTES = SOURCE_BATCH_MAX_BYTES + (1024 * 1024);
const SOURCE_LOOKUP_MAX_BUFFER_BYTES = 1024 * 1024;
const SOURCE_MAX_LINES = 100_000;
const FUNCTION_SIGNATURE_MAX_CHARS = 64 * 1024;
const CONCISE_EXPRESSION_MAX_CHARS = 64 * 1024;
const FUNCTION_ANNOTATION_SCAN_BUDGET_FACTOR = 2;
const CONCISE_EXPRESSION_SCAN_BUDGET_FACTOR = 8;
const SOURCE_STRUCTURE_INDEX_MAX_ENTRIES = 250_000;
const FUNCTION_RANGES_MAX_PER_FILE = 10_000;
const FUNCTION_RANGES_MAX_TOTAL = 20_000;
const EMITTED_SIGNALS_MAX_TOTAL = 15_000;

// Limits bound PR-controlled input; breaching one omits that file's evidence
// instead of blocking review of the rest of the diff.
class EvidenceLimitError extends Error {}

function git(args) {
  return execFileSync("git", args, {
    encoding: "utf8",
    timeout: GIT_TIMEOUT_MS,
    maxBuffer: SOURCE_BATCH_MAX_BUFFER_BYTES,
  });
}

function normalizeRepositoryPath(repositoryRoot, candidate, repositoryPaths) {
  if (typeof candidate !== "string" || candidate.includes("\0")) return null;
  const slashPath = candidate.replaceAll("\\", "/");
  if (slashPath.split("/").includes("..")) return null;
  const candidateIsAbsolute = path.isAbsolute(candidate);
  let absolutePath = path.isAbsolute(candidate) ? path.resolve(candidate) : path.resolve(repositoryRoot, candidate);
  try {
    absolutePath = realpathSync(absolutePath);
  } catch {
    // ESLint normally reports existing files. Keeping lexical normalization
    // here lets the builder reject malformed fixture/provider records without
    // turning a missing file into a filesystem lookup failure.
  }
  const relativePath = path.relative(repositoryRoot, absolutePath).replaceAll(path.sep, "/");
  if (
    relativePath !== ""
    && !relativePath.startsWith("../")
    && !path.isAbsolute(relativePath)
  ) return relativePath;
  if (!candidateIsAbsolute) return null;
  const lexicalRelativePath = path.relative(repositoryRoot, path.resolve(candidate));
  if (
    lexicalRelativePath === ""
    || (!lexicalRelativePath.startsWith(`..${path.sep}`) && !path.isAbsolute(lexicalRelativePath))
  ) return null;
  return [...repositoryPaths]
    .filter((repositoryPath) => slashPath.endsWith(`/${repositoryPath}`))
    .sort((left, right) => right.length - left.length || (left < right ? -1 : left > right ? 1 : 0))[0] ?? null;
}

function addedLineMap(indexedFiles) {
  const byPath = new Map();
  for (const file of indexedFiles) {
    const lineToHunk = new Map();
    for (const hunk of file.hunks) {
      if (!hunk.header || hunk.newRange.start === null) continue;
      let newLine = hunk.newRange.start;
      for (const line of hunk.text.split("\n").slice(1)) {
        if (line.startsWith("+")) {
          lineToHunk.set(newLine, hunk.id);
          newLine += 1;
        } else if (!line.startsWith("-") && !line.startsWith("\\ No newline")) {
          newLine += 1;
        }
      }
    }
    byPath.set(file.path, lineToHunk);
  }
  return byPath;
}

function inspectCommitFiles(commitSha, filePaths, { enforceSizeLimit = true } = {}) {
  const uniquePaths = [...new Set(filePaths)];
  const requestedPaths = uniquePaths.filter((filePath) => !filePath.includes("\0"));
  if (requestedPaths.length === 0) {
    return uniquePaths.map((filePath) => ({ filePath, size: null }));
  }
  const objectNames = requestedPaths.map((filePath) => `${commitSha}:${filePath}`);
  const lookup = execFileSync("git", ["cat-file", "--batch-check", "-Z"], {
    input: Buffer.from(`${objectNames.join("\0")}\0`),
    timeout: GIT_TIMEOUT_MS,
    maxBuffer: SOURCE_LOOKUP_MAX_BUFFER_BYTES,
  }).toString("utf8");
  const records = lookup.split("\0");
  if (records.at(-1) === "") records.pop();
  if (records.length !== requestedPaths.length) {
    throw new Error("git cat-file returned an incomplete batch-check result");
  }
  const inspectedByPath = new Map();
  for (const [index, filePath] of requestedPaths.entries()) {
    const record = records[index];
    if (record === `${objectNames[index]} missing`) {
      inspectedByPath.set(filePath, { filePath, size: null });
      continue;
    }
    const match = /^[0-9a-f]+ blob (\d+)$/.exec(record);
    const size = Number(match?.[1]);
    if (!match || !Number.isSafeInteger(size) || size < 0) {
      throw new Error(`git cat-file returned an unexpected batch-check result: ${record}`);
    }
    if (enforceSizeLimit && size > SOURCE_BATCH_MAX_BYTES) {
      throw new Error(`commit blob exceeds the ${SOURCE_BATCH_MAX_BYTES}-byte evidence limit: ${filePath}`);
    }
    inspectedByPath.set(filePath, { filePath, size });
  }
  return uniquePaths.map((filePath) => (
    inspectedByPath.get(filePath) ?? { filePath, size: null }
  ));
}

function readCommitFile(commitSha, filePath) {
  const [inspected] = inspectCommitFiles(commitSha, [filePath]);
  if (inspected.size === null) return null;
  return git(["show", `${commitSha}:${filePath}`]);
}

function readCommitFileBatch(commitSha, inspectedFiles) {
  const output = execFileSync("git", ["cat-file", "--batch", "-Z"], {
    input: Buffer.from(inspectedFiles.map(({ filePath }) => `${commitSha}:${filePath}\0`).join("")),
    timeout: GIT_TIMEOUT_MS,
    maxBuffer: SOURCE_BATCH_MAX_BUFFER_BYTES,
  });
  const contents = new Map();
  let offset = 0;
  for (const { filePath, size: inspectedSize } of inspectedFiles) {
    const headerEnd = output.indexOf(0, offset);
    if (headerEnd === -1) throw new Error("git cat-file returned a truncated batch header");
    const header = output.subarray(offset, headerEnd).toString("utf8");
    offset = headerEnd + 1;
    const headerMatch = /^[0-9a-f]+ blob (\d+)$/.exec(header);
    const contentSize = Number(headerMatch?.[1]);
    if (!headerMatch || contentSize !== inspectedSize) {
      throw new Error(`git cat-file returned an unexpected batch header: ${header}`);
    }
    const contentEnd = offset + contentSize;
    if (output[contentEnd] !== 0) throw new Error("git cat-file returned a truncated batch body");
    contents.set(filePath, output.subarray(offset, contentEnd).toString("utf8"));
    offset = contentEnd + 1;
  }
  if (offset !== output.length) throw new Error("git cat-file returned unexpected trailing batch data");
  return contents;
}

function* readCommitFilesInBoundedBatches(commitSha, filePaths) {
  let batch = [];
  let batchBytes = 0;
  const flush = function* flushBatch() {
    if (batch.length === 0) return;
    const contents = readCommitFileBatch(commitSha, batch);
    for (const { filePath } of batch) yield [filePath, contents.get(filePath)];
    batch = [];
    batchBytes = 0;
  };

  for (const inspected of inspectCommitFiles(commitSha, filePaths, { enforceSizeLimit: false })) {
    if (inspected.size === null) {
      yield* flush();
      yield [inspected.filePath, null];
      continue;
    }
    if (inspected.size > SOURCE_BATCH_MAX_BYTES) {
      yield [inspected.filePath, new EvidenceLimitError(
        `commit blob exceeds the ${SOURCE_BATCH_MAX_BYTES}-byte evidence limit`,
      )];
      continue;
    }
    if (
      batch.length >= SOURCE_BATCH_MAX_FILES
      || (batch.length > 0 && batchBytes + inspected.size > SOURCE_BATCH_MAX_BYTES)
    ) yield* flush();
    batch.push(inspected);
    batchBytes += inspected.size;
  }
  yield* flush();
}

function isObjectRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function parseSuppressionBaseline(value, suppressionPath, commitSha) {
  let parsed;
  try {
    parsed = JSON.parse(value);
  } catch (error) {
    throw new Error(
      `Invalid ESLint suppression baseline ${suppressionPath} at ${commitSha}: malformed JSON (${error.message})`,
    );
  }
  if (!isObjectRecord(parsed)) {
    throw new Error(
      `Invalid ESLint suppression baseline ${suppressionPath} at ${commitSha}: expected a top-level object`,
    );
  }
  for (const [filePath, rules] of Object.entries(parsed)) {
    if (!isObjectRecord(rules)) {
      throw new Error(
        `Invalid ESLint suppression baseline ${suppressionPath} at ${commitSha}: expected an object of rules for ${filePath}`,
      );
    }
    for (const [ruleId, entry] of Object.entries(rules)) {
      if (!isObjectRecord(entry) || !Number.isSafeInteger(entry.count) || entry.count < 0) {
        throw new Error(
          `Invalid ESLint suppression baseline ${suppressionPath} at ${commitSha}: expected a non-negative safe integer count for ${filePath}/${ruleId}`,
        );
      }
    }
  }
  return parsed;
}

function suppressionCounts(commitSha) {
  const counts = new Map();
  for (const suppressionPath of SUPPRESSION_PATHS) {
    const content = readCommitFile(commitSha, suppressionPath);
    if (content === null) continue;
    for (const rules of Object.values(parseSuppressionBaseline(content, suppressionPath, commitSha))) {
      for (const [ruleId, entry] of Object.entries(rules)) {
        const count = (counts.get(ruleId) ?? 0) + entry.count;
        if (!Number.isSafeInteger(count)) {
          throw new Error(`ESLint suppression count exceeds the safe integer range for ${ruleId} at ${commitSha}`);
        }
        counts.set(ruleId, count);
      }
    }
  }
  return counts;
}

function suppressionDelta(baseSha, headSha, addedLinesByPath) {
  if (baseSha === headSha) {
    return { before: 0, after: 0, added: 0, removed: 0, net: 0, byRule: [], locations: [] };
  }
  const baseCounts = suppressionCounts(baseSha);
  const headCounts = suppressionCounts(headSha);
  const ruleIds = [...new Set([...baseCounts.keys(), ...headCounts.keys()])].sort();
  const byRule = ruleIds.flatMap((ruleId) => {
    const before = baseCounts.get(ruleId) ?? 0;
    const after = headCounts.get(ruleId) ?? 0;
    return before === after ? [] : [{ ruleId, before, after, delta: after - before }];
  });
  const totalCounts = (counts, commitSha) => {
    let total = 0;
    for (const count of counts.values()) {
      total += count;
      if (!Number.isSafeInteger(total)) {
        throw new Error(`ESLint suppression total exceeds the safe integer range at ${commitSha}`);
      }
    }
    return total;
  };
  const before = totalCounts(baseCounts, baseSha);
  const after = totalCounts(headCounts, headSha);
  const locations = SUPPRESSION_PATHS.flatMap((suppressionPath) => {
    const lineMap = addedLinesByPath.get(suppressionPath);
    if (!lineMap || lineMap.size === 0) return [];
    const [line, hunkId] = [...lineMap.entries()].sort(([left], [right]) => left - right)[0];
    return [{ path: suppressionPath, line, hunkId }];
  });
  return {
    before,
    after,
    added: byRule.filter((entry) => entry.delta > 0).reduce((sum, entry) => sum + entry.delta, 0),
    removed: Math.abs(byRule.filter((entry) => entry.delta < 0).reduce((sum, entry) => sum + entry.delta, 0)),
    net: after - before,
    byRule,
    locations,
  };
}

const REGEX_PREFIX_KEYWORDS = new Set([
  "await", "case", "delete", "do", "else", "in", "instanceof", "new", "of", "return", "throw", "typeof", "void", "yield",
]);
const REGEX_CONTROL_KEYWORDS = new Set(["catch", "for", "if", "switch", "while", "with"]);
const REGEX_PREFIX_PUNCTUATION = new Set([
  // `<` is absent because `</` closes a JSX element far more often than it
  // compares against a regex literal.
  "[", "(", "{", ":", ";", ",", "=", "!", "?", "&", "|", "+", "-", "*", "%", "^", "~", ">", "/",
]);

function startsRegexLiteral(next, previousToken) {
  if (next === "/" || next === "*" || next === "=") return false;
  if (previousToken === null || previousToken.kind === "control-close") return true;
  if (previousToken.kind === "punctuation") return REGEX_PREFIX_PUNCTUATION.has(previousToken.value);
  return previousToken.kind === "word" && REGEX_PREFIX_KEYWORDS.has(previousToken.value);
}

function tokenCanEndExpression(token) {
  if (token === null) return false;
  if (token.kind === "value") return true;
  if (token.kind === "word") return !REGEX_PREFIX_KEYWORDS.has(token.value);
  return token.kind === "punctuation" && [")", "]"].includes(token.value);
}

function maskSource(sourceText) {
  let result = "";
  let state = "code";
  let previousToken = null;
  const parenthesisContexts = [];
  const templateContexts = [];
  for (let index = 0; index < sourceText.length; index += 1) {
    const character = sourceText[index];
    const next = sourceText[index + 1];
    if (state === "line-comment") {
      if (character === "\n") {
        state = "code";
        result += character;
      } else result += " ";
      continue;
    }
    if (state === "block-comment") {
      if (character === "*" && next === "/") {
        result += "  ";
        index += 1;
        state = "code";
      } else result += character === "\n" ? "\n" : " ";
      continue;
    }
    if (state === "regex" || state === "regex-class") {
      if (character === "\\") {
        result += " ";
        if (next !== undefined) {
          result += next === "\n" ? "\n" : " ";
          index += 1;
        }
      } else if (character === "\n") {
        result += "\n";
        state = "code";
      } else if (state === "regex" && character === "[") {
        result += " ";
        state = "regex-class";
      } else if (state === "regex-class" && character === "]") {
        result += " ";
        state = "regex";
      } else if (state === "regex" && character === "/") {
        result += " ";
        state = "code";
        previousToken = { kind: "value", value: "regex" };
      } else result += " ";
      continue;
    }
    if (["single", "double"].includes(state)) {
      const terminator = state === "single" ? "'" : '"';
      if (character === "\\") {
        result += " ";
        if (next !== undefined) {
          result += next === "\n" ? "\n" : " ";
          index += 1;
        }
      } else if (character === "\n") {
        result += "\n";
        state = "code";
        previousToken = null;
      } else if (character === terminator) {
        const literalKind = state;
        result += " ";
        state = "code";
        previousToken = { kind: "value", value: literalKind };
      } else result += character === "\n" ? "\n" : " ";
      continue;
    }
    // Preserve interpolation as executable code while masking template text;
    // the stack keeps nested templates paired with their own interpolation.
    if (state === "template") {
      if (character === "\\") {
        result += " ";
        if (next !== undefined) {
          result += next === "\n" ? "\n" : " ";
          index += 1;
        }
      } else if (character === "$" && next === "{") {
        result += " {";
        index += 1;
        templateContexts.at(-1).interpolationDepth = 1;
        state = "code";
        previousToken = { kind: "punctuation", value: "{" };
      } else if (character === "`") {
        result += " ";
        templateContexts.pop();
        state = "code";
        previousToken = { kind: "value", value: "template" };
      } else result += character === "\n" ? "\n" : " ";
      continue;
    }
    if (/[A-Za-z_$]/.test(character)) {
      let wordEnd = index + 1;
      while (wordEnd < sourceText.length && /[A-Za-z0-9_$]/.test(sourceText[wordEnd])) wordEnd += 1;
      const word = sourceText.slice(index, wordEnd);
      result += word;
      previousToken = { kind: "word", value: word };
      index = wordEnd - 1;
    } else if (character === "/" && next === "/") {
      result += "  ";
      index += 1;
      state = "line-comment";
    } else if (character === "/" && next === "*") {
      result += "  ";
      index += 1;
      state = "block-comment";
    } else if ((character === "+" || character === "-") && next === character) {
      result += `${character}${next}`;
      index += 1;
      previousToken = tokenCanEndExpression(previousToken)
        ? { kind: "value", value: "postfix-update" }
        : { kind: "punctuation", value: `${character}${next}` };
    } else if (character === "/" && startsRegexLiteral(next, previousToken)) {
      result += " ";
      state = "regex";
    } else if (character === "'") {
      result += " ";
      state = "single";
    } else if (character === '"') {
      result += " ";
      state = "double";
    } else if (character === "`") {
      result += " ";
      templateContexts.push({ interpolationDepth: null });
      state = "template";
    } else if (character === "{" && templateContexts.at(-1)?.interpolationDepth) {
      templateContexts.at(-1).interpolationDepth += 1;
      result += character;
      previousToken = { kind: "punctuation", value: character };
    } else if (character === "}" && templateContexts.at(-1)?.interpolationDepth) {
      const templateContext = templateContexts.at(-1);
      templateContext.interpolationDepth -= 1;
      result += character;
      previousToken = { kind: "punctuation", value: character };
      if (templateContext.interpolationDepth === 0) {
        templateContext.interpolationDepth = null;
        state = "template";
      }
    } else if (character === "(") {
      parenthesisContexts.push(previousToken?.kind === "word" && REGEX_CONTROL_KEYWORDS.has(previousToken.value));
      result += character;
      previousToken = { kind: "punctuation", value: character };
    } else if (character === ")") {
      const closesControl = parenthesisContexts.pop() ?? false;
      result += character;
      previousToken = closesControl
        ? { kind: "control-close", value: character }
        : { kind: "punctuation", value: character };
    } else {
      result += character;
      if (!/\s/.test(character)) previousToken = { kind: "punctuation", value: character };
    }
  }
  return result;
}

function sourceStructureIndex(sourceText) {
  const lineStarts = [0];
  const openBraces = [];
  const openParentheses = [];
  const openAngles = [];
  const closingBraceByOpening = new Map();
  const closingParenthesisByOpening = new Map();
  const closingAngleByOpening = new Map();
  let indexedEntries = 1;
  const reserveEntry = () => {
    if (indexedEntries >= SOURCE_STRUCTURE_INDEX_MAX_ENTRIES) {
      throw new EvidenceLimitError(
        `source structure index exceeds the ${SOURCE_STRUCTURE_INDEX_MAX_ENTRIES}-entry evidence limit`,
      );
    }
    indexedEntries += 1;
  };
  // Bound retained offsets independently of source bytes: punctuation-dense
  // input can otherwise multiply the index's memory cost.
  // One source pass then makes each function boundary lookup logarithmic or constant-time.
  for (let offset = 0; offset < sourceText.length; offset += 1) {
    if (sourceText[offset] === "\n") {
      reserveEntry();
      lineStarts.push(offset + 1);
    } else if (sourceText[offset] === "<") {
      reserveEntry();
      openAngles.push(offset);
    } else if (sourceText[offset] === ">" && sourceText[offset - 1] !== "=") {
      const openOffset = openAngles.pop();
      if (openOffset !== undefined) closingAngleByOpening.set(openOffset, offset);
    } else if (sourceText[offset] === "(") {
      reserveEntry();
      openParentheses.push(offset);
    } else if (sourceText[offset] === ")") {
      const openOffset = openParentheses.pop();
      if (openOffset !== undefined) closingParenthesisByOpening.set(openOffset, offset);
    } else if (sourceText[offset] === "{") {
      reserveEntry();
      openBraces.push(offset);
    } else if (sourceText[offset] === "}") {
      const openOffset = openBraces.pop();
      if (openOffset !== undefined) closingBraceByOpening.set(openOffset, offset);
    }
  }
  return { lineStarts, closingBraceByOpening, closingParenthesisByOpening, closingAngleByOpening };
}

function lineAtOffset(lineStarts, offset) {
  let lower = 0;
  let upper = lineStarts.length;
  while (lower < upper) {
    const middle = Math.floor((lower + upper) / 2);
    if (lineStarts[middle] <= offset) lower = middle + 1;
    else upper = middle;
  }
  return lower;
}

function functionRanges(maskedSource, rangeBudget) {
  const ranges = [];
  const seenOpenOffsets = new Set();
  let annotationScanBudget = maskedSource.length * FUNCTION_ANNOTATION_SCAN_BUDGET_FACTOR;
  let conciseExpressionScanBudget = maskedSource.length * CONCISE_EXPRESSION_SCAN_BUDGET_FACTOR;
  const {
    lineStarts,
    closingBraceByOpening,
    closingParenthesisByOpening,
    closingAngleByOpening,
  } = sourceStructureIndex(maskedSource);
  const skipWhitespace = (offset) => {
    while (offset < maskedSource.length && /\s/.test(maskedSource[offset])) offset += 1;
    return offset;
  };
  const identifierEnd = (offset) => {
    while (offset < maskedSource.length && /[A-Za-z0-9_$]/.test(maskedSource[offset])) offset += 1;
    return offset;
  };
  const skipTypeParameters = (offset) => {
    if (maskedSource[offset] !== "<") return offset;
    const closeOffset = closingAngleByOpening.get(offset);
    return closeOffset === undefined ? -1 : skipWhitespace(closeOffset + 1);
  };
  // Return annotations stay untrusted text. Depth tracking distinguishes type
  // literals from the body without loading or executing a PR-owned parser.
  const findBodyOpen = (closeParenthesis) => {
    let cursor = skipWhitespace(closeParenthesis + 1);
    if (maskedSource[cursor] !== ":") return cursor;
    const scanLimit = Math.min(maskedSource.length, cursor + FUNCTION_SIGNATURE_MAX_CHARS);
    const consumeScanBudget = (characters) => {
      annotationScanBudget -= characters;
      if (annotationScanBudget < 0) {
        throw new EvidenceLimitError(
          `aggregate function-annotation scan exceeds the ${FUNCTION_ANNOTATION_SCAN_BUDGET_FACTOR}x source-length evidence limit`,
        );
      }
    };
    cursor += 1;
    let angleDepth = 0;
    let parenthesisDepth = 0;
    let bracketDepth = 0;
    let typeBraceDepth = 0;
    let expectsTypeOperand = true;
    while (cursor < scanLimit) {
      const character = maskedSource[cursor];
      if (/\s/.test(character)) {
        consumeScanBudget(1);
        cursor += 1;
        continue;
      }
      if (/[A-Za-z_$]/.test(character)) {
        let wordEnd = cursor + 1;
        while (wordEnd < scanLimit && /[A-Za-z0-9_$]/.test(maskedSource[wordEnd])) wordEnd += 1;
        consumeScanBudget(wordEnd - cursor);
        const word = maskedSource.slice(cursor, wordEnd);
        expectsTypeOperand = ["extends", "infer", "keyof", "new", "readonly", "typeof"].includes(word);
        cursor = wordEnd;
        continue;
      }
      if (cursor + 1 < scanLimit && character === "=" && maskedSource[cursor + 1] === ">") {
        consumeScanBudget(2);
        expectsTypeOperand = true;
        cursor += 2;
        continue;
      }
      consumeScanBudget(1);
      if (
        angleDepth === 0
        && parenthesisDepth === 0
        && bracketDepth === 0
        && typeBraceDepth === 0
        && [";", ","].includes(character)
      ) return -1;
      if (character === "<") angleDepth += 1;
      else if (character === ">") angleDepth = Math.max(0, angleDepth - 1);
      else if (character === "(") parenthesisDepth += 1;
      else if (character === ")") {
        if (parenthesisDepth === 0) return -1;
        parenthesisDepth -= 1;
      } else if (character === "[") bracketDepth += 1;
      else if (character === "]") bracketDepth = Math.max(0, bracketDepth - 1);
      else if (character === "{") {
        if (
          angleDepth === 0
          && parenthesisDepth === 0
          && bracketDepth === 0
          && typeBraceDepth === 0
          && !expectsTypeOperand
        ) return cursor;
        typeBraceDepth += 1;
        expectsTypeOperand = false;
      } else if (character === "}") {
        if (typeBraceDepth === 0) return -1;
        typeBraceDepth -= 1;
        expectsTypeOperand = false;
      } else if (
        angleDepth === 0
        && parenthesisDepth === 0
        && bracketDepth === 0
        && typeBraceDepth === 0
        && ["|", "&", "?", ":"].includes(character)
      ) expectsTypeOperand = true;
      else if (!/[.*]/.test(character)) expectsTypeOperand = false;
      cursor += 1;
    }
    if (scanLimit < maskedSource.length) {
      throw new EvidenceLimitError(
        `function signature exceeds the ${FUNCTION_SIGNATURE_MAX_CHARS}-character evidence limit`,
      );
    }
    return -1;
  };
  // Concise bodies have no closing brace, so stop only at a delimiter outside
  // nested expressions and cap scans because the source is PR-controlled.
  const findConciseBodyClose = (expressionStart) => {
    const scanLimit = Math.min(maskedSource.length, expressionStart + CONCISE_EXPRESSION_MAX_CHARS);
    let parenthesisDepth = 0;
    let bracketDepth = 0;
    let braceDepth = 0;
    let lastContentOffset = expressionStart;
    for (let cursor = expressionStart; cursor < scanLimit; cursor += 1) {
      conciseExpressionScanBudget -= 1;
      if (conciseExpressionScanBudget < 0) {
        throw new EvidenceLimitError(
          `aggregate concise-expression scan exceeds the ${CONCISE_EXPRESSION_SCAN_BUDGET_FACTOR}x source-length evidence limit`,
        );
      }
      const character = maskedSource[cursor];
      if (!/\s/.test(character)) lastContentOffset = cursor;
      if (character === "(") parenthesisDepth += 1;
      else if (character === "[") bracketDepth += 1;
      else if (character === "{") braceDepth += 1;
      else if (character === ")") {
        if (parenthesisDepth === 0) return Math.max(expressionStart, cursor - 1);
        parenthesisDepth -= 1;
      } else if (character === "]") {
        if (bracketDepth === 0) return Math.max(expressionStart, cursor - 1);
        bracketDepth -= 1;
      } else if (character === "}") {
        if (braceDepth === 0) return Math.max(expressionStart, cursor - 1);
        braceDepth -= 1;
      } else if (
        parenthesisDepth === 0
        && bracketDepth === 0
        && braceDepth === 0
        && [";", ","].includes(character)
      ) return Math.max(expressionStart, cursor - 1);
    }
    if (scanLimit < maskedSource.length) {
      throw new EvidenceLimitError(
        `concise arrow expression exceeds the ${CONCISE_EXPRESSION_MAX_CHARS}-character evidence limit`,
      );
    }
    return lastContentOffset;
  };
  const addRange = (identityOffset, startOffset, closeOffset, name) => {
    if (seenOpenOffsets.has(identityOffset)) return;
    if (ranges.length >= FUNCTION_RANGES_MAX_PER_FILE) {
      throw new EvidenceLimitError(
        `function ranges exceed the ${FUNCTION_RANGES_MAX_PER_FILE}-range per-file evidence limit`,
      );
    }
    if (rangeBudget.remaining <= 0) {
      throw new EvidenceLimitError(`function ranges exceed the ${FUNCTION_RANGES_MAX_TOTAL}-range aggregate evidence limit`);
    }
    seenOpenOffsets.add(identityOffset);
    rangeBudget.remaining -= 1;
    ranges.push({
      name,
      start: lineAtOffset(lineStarts, startOffset),
      end: lineAtOffset(lineStarts, closeOffset),
    });
  };

  let previousToken = null;
  for (let offset = 0; offset < maskedSource.length; offset += 1) {
    const character = maskedSource[offset];
    if (/\s/.test(character)) continue;
    if (/[A-Za-z_$]/.test(character)) {
      const wordEnd = identifierEnd(offset + 1);
      const word = maskedSource.slice(offset, wordEnd);
      let openParenthesis = skipWhitespace(wordEnd);

      if (word === "function") {
        let cursor = openParenthesis;
        if (maskedSource[cursor] === "*") cursor = skipWhitespace(cursor + 1);
        let name = "<anonymous>";
        if (/[A-Za-z_$]/.test(maskedSource[cursor] ?? "")) {
          const nameEnd = identifierEnd(cursor + 1);
          name = maskedSource.slice(cursor, nameEnd);
          cursor = skipWhitespace(nameEnd);
        }
        openParenthesis = skipTypeParameters(cursor);
        const closeParenthesis = closingParenthesisByOpening.get(openParenthesis);
        const openBrace = closeParenthesis === undefined ? -1 : findBodyOpen(closeParenthesis);
        if (maskedSource[openParenthesis] === "(" && maskedSource[openBrace] === "{") {
          const startOffset = previousToken?.kind === "word" && previousToken.value === "async"
            ? previousToken.offset
            : offset;
          addRange(
            openBrace,
            startOffset,
            closingBraceByOpening.get(openBrace) ?? maskedSource.length - 1,
            name,
          );
        }
      } else if (!REGEX_CONTROL_KEYWORDS.has(word) && previousToken?.value !== "function") {
        openParenthesis = skipTypeParameters(openParenthesis);
        const closeParenthesis = closingParenthesisByOpening.get(openParenthesis);
        const openBrace = closeParenthesis === undefined ? -1 : findBodyOpen(closeParenthesis);
        if (maskedSource[openParenthesis] === "(" && maskedSource[openBrace] === "{") {
          addRange(
            openBrace,
            offset,
            closingBraceByOpening.get(openBrace) ?? maskedSource.length - 1,
            word,
          );
        }
      }

      previousToken = { kind: "word", value: word, offset };
      offset = wordEnd - 1;
      continue;
    }
    if (character === "=" && maskedSource[offset + 1] === ">") {
      const expressionStart = skipWhitespace(offset + 2);
      if (maskedSource[expressionStart] === "{") {
        addRange(
          expressionStart,
          offset,
          closingBraceByOpening.get(expressionStart) ?? maskedSource.length - 1,
          "<anonymous>",
        );
      } else {
        addRange(offset, offset, findConciseBodyClose(expressionStart), "<anonymous>");
      }
      previousToken = { kind: "punctuation", value: "=>", offset };
      offset += 1;
      continue;
    }
    previousToken = { kind: "punctuation", value: character, offset };
  }
  return ranges;
}

function assertionCount(line) {
  const asAssertions = (line.match(/\bas\s+(?!const\b)/g) ?? []).length;
  const nonNullAssertions = (line.match(/[A-Za-z0-9_$)\]]!\s*(?:[.;,?()[\]]|$)/g) ?? []).length;
  return asAssertions + nonNullAssertions;
}

function assertionCountsByLine(lines) {
  const counts = new Uint32Array(lines.length);
  // Named import/export aliases can span lines; only scan code after the
  // clause closes so `as` aliases never become assertion evidence.
  let insideAliasClause = false;
  for (const [lineIndex, line] of lines.entries()) {
    let assertionText = line;
    if (insideAliasClause) {
      const closeBrace = line.indexOf("}");
      if (closeBrace === -1) {
        assertionText = "";
      } else {
        assertionText = line.slice(closeBrace + 1);
        insideAliasClause = false;
      }
    } else {
      const aliasStart = line.match(
        /^\s*(?:import(?:\s+type)?|export(?:\s+type)?)\s*(?:\*|\{)/,
      );
      if (aliasStart) {
        const openBrace = line.indexOf("{", aliasStart.index);
        if (openBrace === -1) {
          assertionText = "";
        } else {
          const closeBrace = line.indexOf("}", openBrace + 1);
          assertionText = closeBrace === -1 ? "" : line.slice(closeBrace + 1);
          insideAliasClause = closeBrace === -1;
        }
      }
    }
    counts[lineIndex] = assertionCount(assertionText);
  }
  return counts;
}

function controlBraceKinds(line, carriedControls) {
  // The source is already masked, so lexical classification cannot be
  // confused by control-like text inside comments or literals.
  const parenthesizedControls = new Set(["catch", "for", "if", "switch", "while"]);
  const kinds = [];
  const parenthesisKinds = [];
  let remainingCarriedControls = carriedControls;
  let awaitsControlParenthesis = false;
  let awaitsBareControlBrace = false;
  let followsControlParenthesis = false;
  for (let offset = 0; offset < line.length; offset += 1) {
    const character = line[offset];
    if (/\s/.test(character)) continue;
    if (/[A-Za-z_$]/.test(character)) {
      let wordEnd = offset + 1;
      while (wordEnd < line.length && /[A-Za-z0-9_$]/.test(line[wordEnd])) wordEnd += 1;
      const word = line.slice(offset, wordEnd);
      if (parenthesizedControls.has(word)) {
        awaitsControlParenthesis = true;
        awaitsBareControlBrace = word === "catch";
      } else if (!(word === "await" && awaitsControlParenthesis)) {
        awaitsControlParenthesis = false;
        awaitsBareControlBrace = ["do", "else", "finally", "try"].includes(word);
      }
      followsControlParenthesis = false;
      offset = wordEnd - 1;
      continue;
    }
    if (character === "(") {
      parenthesisKinds.push(awaitsControlParenthesis);
      awaitsControlParenthesis = false;
      awaitsBareControlBrace = false;
      followsControlParenthesis = false;
      continue;
    }
    if (character === ")") {
      followsControlParenthesis = parenthesisKinds.pop() ?? false;
      awaitsControlParenthesis = false;
      awaitsBareControlBrace = false;
      continue;
    }
    if (character === "{") {
      const isControl = remainingCarriedControls > 0
        || awaitsBareControlBrace
        || followsControlParenthesis;
      if (remainingCarriedControls > 0) remainingCarriedControls -= 1;
      kinds.push(isControl);
      awaitsControlParenthesis = false;
      awaitsBareControlBrace = false;
      followsControlParenthesis = false;
      continue;
    }
    if (character !== "}") {
      awaitsControlParenthesis = false;
      awaitsBareControlBrace = false;
      followsControlParenthesis = false;
    }
  }
  return kinds;
}

function buildFunctionMetricsIndex(maskedLines) {
  const prefixKeys = [
    "codeLoc",
    "conditionalObjectCompositions",
    "inlineCallbacks",
    "assertions",
    "unknownUsages",
  ];
  const prefixes = Object.fromEntries(
    prefixKeys.map((key) => [key, new Uint32Array(maskedLines.length + 1)]),
  );
  const nestingPeaks = new Uint32Array(maskedLines.length);
  const nestingBaselines = new Uint32Array(maskedLines.length);
  const assertionsByLine = assertionCountsByLine(maskedLines);
  let nesting = 0;
  let pendingControls = 0;
  // Preserve every brace's kind so callback or object closures cannot reduce
  // the surrounding control-flow nesting.
  const braceKinds = [];
  for (const [lineIndex, line] of maskedLines.entries()) {
    const leadingClosings = line.match(/^\s*}+/)?.[0].match(/}/g)?.length ?? 0;
    for (let count = 0; count < leadingClosings; count += 1) {
      if (braceKinds.pop()) nesting = Math.max(0, nesting - 1);
    }
    const primaryControls = (line.match(/\b(?:if|for|while|switch|try|catch)\b/g) ?? []).length;
    const continuationControls = (line.match(/\b(?:else(?!\s+if\b)|finally|do)\b/g) ?? []).length;
    const controlStatements = primaryControls + continuationControls;
    const ternaries = (line.match(/\?[^:\n]+:/g) ?? []).length;
    const controls = controlStatements + ternaries;
    nestingBaselines[lineIndex] = nesting + pendingControls;
    nestingPeaks[lineIndex] = nesting + pendingControls + controls;
    const openingKinds = controlBraceKinds(line, pendingControls);
    const openedControlBlocks = openingKinds.filter(Boolean).length;
    let openingIndex = 0;
    let skippedLeadingClosings = 0;
    for (const character of line) {
      if (character === "{") {
        const isControl = openingKinds[openingIndex] ?? false;
        openingIndex += 1;
        braceKinds.push(isControl);
        if (isControl) nesting += 1;
      } else if (character === "}") {
        if (skippedLeadingClosings < leadingClosings) {
          skippedLeadingClosings += 1;
        } else if (braceKinds.pop()) nesting = Math.max(0, nesting - 1);
      }
    }
    const pendingAfterOpenings = Math.max(0, pendingControls + controlStatements - openedControlBlocks);
    const endsWithControlHeader = /(?:\b(?:if|for|while|switch|catch)\s*\([^)]*\)|\b(?:try|else|finally|do))\s*$/.test(line);
    pendingControls = endsWithControlHeader ? pendingAfterOpenings : 0;

    const values = {
      codeLoc: line.trim() === "" ? 0 : 1,
      conditionalObjectCompositions: (line.match(/\.\.\.\s*\([^?]+\?[^:]+:[^)]+\)|\?\s*\{/g) ?? []).length,
      inlineCallbacks: (line.match(/=>/g) ?? []).length,
      assertions: assertionsByLine[lineIndex],
      unknownUsages: (line.match(/\bunknown\b/g) ?? []).length,
    };
    for (const key of prefixKeys) {
      prefixes[key][lineIndex + 1] = prefixes[key][lineIndex] + values[key];
    }
  }

  const blockSize = 128;
  const blockCount = Math.ceil(nestingPeaks.length / blockSize);
  let treeBase = 1;
  while (treeBase < blockCount) treeBase *= 2;
  const blockTree = new Uint32Array(treeBase * 2);
  for (let block = 0; block < blockCount; block += 1) {
    let maximum = 0;
    const blockEnd = Math.min(nestingPeaks.length, (block + 1) * blockSize);
    for (let index = block * blockSize; index < blockEnd; index += 1) {
      maximum = Math.max(maximum, nestingPeaks[index]);
    }
    blockTree[treeBase + block] = maximum;
  }
  for (let index = treeBase - 1; index > 0; index -= 1) {
    blockTree[index] = Math.max(blockTree[index * 2], blockTree[(index * 2) + 1]);
  }
  return { prefixes, nestingPeaks, nestingBaselines, blockSize, blockTree, treeBase };
}

function maximumNestingInRange(index, start, end) {
  const { nestingPeaks, blockSize, blockTree, treeBase } = index;
  let left = start;
  let right = end;
  let maximum = 0;
  while (left <= right && left % blockSize !== 0) maximum = Math.max(maximum, nestingPeaks[left++]);
  while (left <= right && (right + 1) % blockSize !== 0) maximum = Math.max(maximum, nestingPeaks[right--]);
  if (left <= right) {
    let leftBlock = treeBase + (left / blockSize);
    let rightBlock = treeBase + Math.floor(right / blockSize);
    while (leftBlock <= rightBlock) {
      if (leftBlock % 2 === 1) maximum = Math.max(maximum, blockTree[leftBlock++]);
      if (rightBlock % 2 === 0) maximum = Math.max(maximum, blockTree[rightBlock--]);
      leftBlock = Math.floor(leftBlock / 2);
      rightBlock = Math.floor(rightBlock / 2);
    }
  }
  return Math.max(0, maximum - index.nestingBaselines[start]);
}

function metricCountInRange(metricsIndex, key, range) {
  const start = range.start - 1;
  const end = range.end - 1;
  return metricsIndex.prefixes[key][end + 1] - metricsIndex.prefixes[key][start];
}

function functionMetrics(metricsIndex, range) {
  const start = range.start - 1;
  const end = range.end - 1;
  return {
    codeLoc: metricCountInRange(metricsIndex, "codeLoc", range),
    maxNesting: maximumNestingInRange(metricsIndex, start, end),
    conditionalObjectCompositions: metricCountInRange(metricsIndex, "conditionalObjectCompositions", range),
    inlineCallbacks: metricCountInRange(metricsIndex, "inlineCallbacks", range),
    assertions: metricCountInRange(metricsIndex, "assertions", range),
    unknownUsages: metricCountInRange(metricsIndex, "unknownUsages", range),
  };
}

function firstChangedLineInRange(changedLines, start, end) {
  let lower = 0;
  let upper = changedLines.length;
  while (lower < upper) {
    const middle = Math.floor((lower + upper) / 2);
    if (changedLines[middle] < start) lower = middle + 1;
    else upper = middle;
  }
  return changedLines[lower] <= end ? changedLines[lower] : undefined;
}

function commentLineSet(sourceText) {
  const commentLines = new Set();
  let inBlock = false;
  for (const [index, rawLine] of sourceText.split("\n").entries()) {
    const lineNumber = index + 1;
    const trimmed = rawLine.trim();
    if (inBlock) {
      commentLines.add(lineNumber);
      if (trimmed.includes("*/")) inBlock = false;
      continue;
    }
    if (trimmed.startsWith("//")) {
      commentLines.add(lineNumber);
      continue;
    }
    const blockStart = trimmed.indexOf("/*");
    if (blockStart !== -1 && (blockStart === 0 || trimmed.slice(0, blockStart).trim() === "")) {
      commentLines.add(lineNumber);
      inBlock = !trimmed.slice(blockStart + 2).includes("*/");
    }
  }
  return commentLines;
}

function largeChangedCommentBlocks(commentLines, sortedChangedLines) {
  const blocks = [];
  let current = [];
  for (const line of sortedChangedLines) {
    if (!commentLines.has(line)) {
      if (current.length >= LARGE_COMMENT_BLOCK_LINES) blocks.push(current);
      current = [];
      continue;
    }
    if (current.length > 0 && line !== current.at(-1) + 1) {
      if (current.length >= LARGE_COMMENT_BLOCK_LINES) blocks.push(current);
      current = [];
    }
    current.push(line);
  }
  if (current.length >= LARGE_COMMENT_BLOCK_LINES) blocks.push(current);
  return blocks;
}

function enforceSourceLineLimit(sourceText) {
  let lineCount = 1;
  for (let offset = 0; offset < sourceText.length; offset += 1) {
    if (sourceText[offset] !== "\n") continue;
    lineCount += 1;
    if (lineCount > SOURCE_MAX_LINES) {
      throw new EvidenceLimitError(`source exceeds the ${SOURCE_MAX_LINES}-line evidence limit`);
    }
  }
}

function consumeSignalBudget(signalBudget) {
  if (signalBudget.remaining <= 0) {
    throw new EvidenceLimitError(
      `code-quality signals exceed the ${EMITTED_SIGNALS_MAX_TOTAL}-signal aggregate evidence limit`,
    );
  }
  signalBudget.remaining -= 1;
}

function fileStructuralEvidence(filePath, sourceText, lineMap, rangeBudget, signalBudget) {
  const signals = [];
  enforceSourceLineLimit(sourceText);
  const maskedSource = maskSource(sourceText);
  const maskedLines = maskedSource.split("\n");
  const assertionsByLine = assertionCountsByLine(maskedLines);
  const sourceLines = sourceText.split("\n");
  const changedLines = new Set(lineMap.keys());
  const sortedChangedLines = [...changedLines].sort((left, right) => left - right);
  const comments = commentLineSet(sourceText);
  const commentLines = sortedChangedLines.filter((line) => comments.has(line)).length;
  const addedCodeLines = sortedChangedLines.filter((line) => {
    const text = sourceLines[line - 1]?.trim() ?? "";
    return text !== "" && !comments.has(line);
  }).length;

  for (const line of sortedChangedLines) {
    const code = maskedLines[line - 1] ?? "";
    const assertions = assertionsByLine[line - 1];
    const unknownUsages = (code.match(/\bunknown\b/g) ?? []).length;
    if (assertions > 0 || unknownUsages > 0) {
      consumeSignalBudget(signalBudget);
      signals.push({
        kind: "changed-line-type-risk",
        path: filePath,
        line,
        hunkId: lineMap.get(line),
        assertions,
        unknownUsages,
      });
    }
  }

  for (const block of largeChangedCommentBlocks(comments, sortedChangedLines)) {
    consumeSignalBudget(signalBudget);
    signals.push({
      kind: "large-comment-block",
      path: filePath,
      line: block[0],
      hunkId: lineMap.get(block[0]),
      lines: block.length,
    });
  }

  const ranges = functionRanges(maskedSource, rangeBudget);
  const metricsIndex = ranges.length > 0 ? buildFunctionMetricsIndex(maskedLines) : null;
  const touchedRanges = [];
  for (const range of ranges) {
    const touchedLine = firstChangedLineInRange(sortedChangedLines, range.start, range.end);
    if (touchedLine !== undefined) {
      touchedRanges.push(range);
      consumeSignalBudget(signalBudget);
      signals.push({
        kind: "touched-function",
        path: filePath,
        line: touchedLine,
        hunkId: lineMap.get(touchedLine),
        name: range.name,
        ...functionMetrics(metricsIndex, range),
      });
    }
  }
  const mergedTouchedRanges = [];
  for (const range of touchedRanges.sort((left, right) => left.start - right.start || left.end - right.end)) {
    const previous = mergedTouchedRanges.at(-1);
    if (!previous || range.start > previous.end + 1) {
      mergedTouchedRanges.push({ start: range.start, end: range.end });
    } else {
      previous.end = Math.max(previous.end, range.end);
    }
  }
  const summaryMetrics = { conditionalObjectCompositions: 0, inlineCallbacks: 0 };
  for (const range of mergedTouchedRanges) {
    summaryMetrics.conditionalObjectCompositions += metricCountInRange(
      metricsIndex,
      "conditionalObjectCompositions",
      range,
    );
    summaryMetrics.inlineCallbacks += metricCountInRange(metricsIndex, "inlineCallbacks", range);
  }
  return { signals, commentLines, addedCodeLines, summaryMetrics };
}

function collectWithinLimits(filePath, budgets, truncatedFiles, collect) {
  const remaining = budgets.map((budget) => budget.remaining);
  try {
    return collect();
  } catch (error) {
    if (!(error instanceof EvidenceLimitError)) throw error;
    // A skipped file contributes no evidence, so it must not spend budget
    // that later files in the same diff could use.
    for (const [index, budget] of budgets.entries()) budget.remaining = remaining[index];
    truncatedFiles.push({ path: filePath, reason: error.message });
    return null;
  }
}

function structuralSignals(
  indexedFiles,
  headSha,
  addedLinesByPath,
  missingHeadPaths,
  truncatedFiles,
  rangeBudget,
  signalBudget,
) {
  const signals = [];
  const summaryMetrics = { conditionalObjectCompositions: 0, inlineCallbacks: 0 };
  let commentLines = 0;
  let addedCodeLines = 0;
  const codeFiles = indexedFiles.filter((file) => {
    if (!/\.[cm]?[jt]sx?$/i.test(file.path)) return false;
    const lineMap = addedLinesByPath.get(file.path);
    return lineMap && lineMap.size > 0;
  });
  for (const [filePath, sourceText] of readCommitFilesInBoundedBatches(
    headSha,
    codeFiles.map((file) => file.path),
  )) {
    if (sourceText === null) {
      missingHeadPaths.add(filePath);
      continue;
    }
    const evidence = collectWithinLimits(filePath, [rangeBudget, signalBudget], truncatedFiles, () => {
      if (sourceText instanceof EvidenceLimitError) throw sourceText;
      return fileStructuralEvidence(filePath, sourceText, addedLinesByPath.get(filePath), rangeBudget, signalBudget);
    });
    if (evidence === null) continue;
    signals.push(...evidence.signals);
    commentLines += evidence.commentLines;
    addedCodeLines += evidence.addedCodeLines;
    summaryMetrics.conditionalObjectCompositions += evidence.summaryMetrics.conditionalObjectCompositions;
    summaryMetrics.inlineCallbacks += evidence.summaryMetrics.inlineCallbacks;
  }
  return { signals, commentLines, addedCodeLines, summaryMetrics };
}

function normalizeLintResults(
  lintResults,
  repositoryRoot,
  headSha,
  addedLinesByPath,
  discarded,
  missingHeadPaths,
  truncatedFiles,
  signalBudget,
) {
  const signals = [];
  const normalizedResults = [];
  for (const result of lintResults) {
    if (!result || typeof result !== "object") {
      discarded.malformed += 1;
      continue;
    }
    if (!Array.isArray(result.messages)) {
      discarded.malformed += 1;
      continue;
    }
    const filePath = normalizeRepositoryPath(repositoryRoot, result.filePath, addedLinesByPath.keys());
    if (!filePath || !addedLinesByPath.has(filePath)) {
      discarded.invalidPath += 1;
      continue;
    }
    normalizedResults.push({ filePath, messages: result.messages });
  }
  const headFiles = new Map(inspectCommitFiles(
    headSha,
    normalizedResults.map(({ filePath }) => filePath),
    { enforceSizeLimit: false },
  ).map((file) => [file.filePath, file]));
  for (const { filePath, messages } of normalizedResults) {
    const headFile = headFiles.get(filePath);
    if (!headFile || headFile.size === null) {
      missingHeadPaths.add(filePath);
      continue;
    }
    const lineMap = addedLinesByPath.get(filePath);
    const fileDiscarded = { malformed: 0, outOfRange: 0, nonAddedLine: 0 };
    const fileSignals = collectWithinLimits(filePath, [signalBudget], truncatedFiles, () => {
      const collected = [];
      for (const message of messages) {
        if (!message || typeof message !== "object" || Array.isArray(message)) {
          fileDiscarded.malformed += 1;
          continue;
        }
        if (message.severity !== 1 && message.severity !== 2) {
          fileDiscarded.malformed += 1;
          continue;
        }
        if (!Number.isInteger(message.line) || message.line < 1) {
          fileDiscarded.outOfRange += 1;
          continue;
        }
        const hunkId = lineMap.get(message.line);
        if (!hunkId) {
          fileDiscarded.nonAddedLine += 1;
          continue;
        }
        consumeSignalBudget(signalBudget);
        collected.push({
          kind: "lint-finding",
          path: filePath,
          line: message.line,
          hunkId,
          ruleId: typeof message.ruleId === "string" && message.ruleId !== "" ? message.ruleId : "eslint/parse-or-config",
          severity: message.severity === 2 ? "error" : "warning",
        });
      }
      return collected;
    });
    if (fileSignals === null) continue;
    signals.push(...fileSignals);
    for (const [key, count] of Object.entries(fileDiscarded)) discarded[key] += count;
  }
  return signals;
}

function sanitizeContextValue(value, redact) {
  if (typeof value !== "string") return "";
  return redact(value)
    .replaceAll("<!--", "< !--")
    .replaceAll("-->", "-- >")
    .replace(/pr-review:/gi, "pr-review\u200b:")
    .replace(/\s+/g, " ")
    .replace(/([\\`*_[\]<>])/g, "\\$1")
    .trim()
    .slice(0, 2_000);
}

function summarize(signals, commentLines, addedCodeLines, structuralSummaryMetrics) {
  const touchedFunctions = signals.filter((signal) => signal.kind === "touched-function");
  const changedTypeRisks = signals.filter((signal) => signal.kind === "changed-line-type-risk");
  const totalCommentAndCodeLines = commentLines + addedCodeLines;
  let maxTouchedFunctionCodeLoc = 0;
  let maxNesting = 0;
  for (const signal of touchedFunctions) {
    maxTouchedFunctionCodeLoc = Math.max(maxTouchedFunctionCodeLoc, signal.codeLoc);
    maxNesting = Math.max(maxNesting, signal.maxNesting);
  }
  return {
    lintFindings: signals.filter((signal) => signal.kind === "lint-finding").length,
    touchedFunctions: touchedFunctions.length,
    maxTouchedFunctionCodeLoc,
    maxNesting,
    conditionalObjectCompositions: structuralSummaryMetrics.conditionalObjectCompositions,
    inlineCallbacks: structuralSummaryMetrics.inlineCallbacks,
    commentLines,
    addedCodeLines,
    commentRatio: totalCommentAndCodeLines === 0 ? 0 : Number((commentLines / totalCommentAndCodeLines).toFixed(4)),
    largeCommentBlocks: signals.filter((signal) => signal.kind === "large-comment-block").length,
    assertions: changedTypeRisks.reduce((sum, signal) => sum + signal.assertions, 0),
    unknownUsages: changedTypeRisks.reduce((sum, signal) => sum + signal.unknownUsages, 0),
  };
}

/**
 * Builds informational code-quality evidence for added lines in a frozen diff.
 * Lint records contribute only when they identify an enabled warning or error
 * on an added line in the frozen head. A file whose source or signals exceed
 * an evidence bound is listed in `truncatedFiles` and contributes no signals.
 *
 * @param {object} options - Frozen diff, commit, lint-provenance, and redaction inputs.
 * @returns {object} The versioned evidence payload; it never supplies a review verdict.
 * @throws {Error} If commit data or the suppression baseline is unreadable, oversized, or malformed.
 */
export function collectCodeQuality({
  indexedFiles,
  baseSha,
  headSha,
  lintResults = [],
  lintArtifacts = [],
  repositoryRoot,
  prContext = {},
  redact,
}) {
  const addedLinesByPath = addedLineMap(indexedFiles);
  const discarded = { invalidPath: 0, outOfRange: 0, nonAddedLine: 0, malformed: 0, missingHeadFile: 0 };
  const missingHeadPaths = new Set();
  const truncatedFiles = [];
  const rangeBudget = { remaining: FUNCTION_RANGES_MAX_TOTAL };
  const signalBudget = { remaining: EMITTED_SIGNALS_MAX_TOTAL };
  const structural = baseSha === headSha
    ? {
      signals: [],
      commentLines: 0,
      addedCodeLines: 0,
      summaryMetrics: { conditionalObjectCompositions: 0, inlineCallbacks: 0 },
    }
    : structuralSignals(
      indexedFiles,
      headSha,
      addedLinesByPath,
      missingHeadPaths,
      truncatedFiles,
      rangeBudget,
      signalBudget,
    );
  const lintSignals = normalizeLintResults(
    lintResults,
    repositoryRoot,
    headSha,
    addedLinesByPath,
    discarded,
    missingHeadPaths,
    truncatedFiles,
    signalBudget,
  );
  discarded.missingHeadFile = missingHeadPaths.size;
  const compareText = (left, right) => (left < right ? -1 : left > right ? 1 : 0);
  const signals = [...structural.signals, ...lintSignals].sort((left, right) => (
    compareText(left.path, right.path)
    || left.line - right.line
    || compareText(left.kind, right.kind)
    || compareText(String(left.ruleId ?? ""), String(right.ruleId ?? ""))
  ));
  const changeSize = {
    files: indexedFiles.length,
    hunks: indexedFiles.reduce((sum, file) => sum + file.hunks.length, 0),
    additions: indexedFiles.flatMap((file) => file.hunks).reduce((sum, hunk) => sum + hunk.additions, 0),
    deletions: indexedFiles.flatMap((file) => file.hunks).reduce((sum, hunk) => sum + hunk.deletions, 0),
  };
  return {
    schemaVersion: CODE_QUALITY_SCHEMA_VERSION,
    semantics: "evidence-only",
    source: {
      baseSha,
      headSha,
      lintStatus: lintArtifacts.length > 0 ? "trusted-artifact" : "not-collected",
      lintArtifacts,
    },
    changeSize,
    suppressionDelta: suppressionDelta(baseSha, headSha, addedLinesByPath),
    summary: summarize(signals, structural.commentLines, structural.addedCodeLines, structural.summaryMetrics),
    signals,
    discarded,
    truncatedFiles: truncatedFiles.sort((left, right) => (
      compareText(left.path, right.path) || compareText(left.reason, right.reason)
    )),
    largeChangeContext: {
      rationale: sanitizeContextValue(prContext.rationale, redact),
      teamAcknowledgement: sanitizeContextValue(prContext.teamAcknowledgement, redact),
    },
  };
}

/**
 * Renders a code-quality evidence payload for publication in the review summary.
 *
 * @param {object} payload - A payload returned by {@link collectCodeQuality}.
 * @returns {string} Markdown that explicitly preserves the evidence-only semantics.
 */
export function renderCodeQualitySummary(payload) {
  const {
    source,
    changeSize,
    summary,
    suppressionDelta: suppressions,
    truncatedFiles,
    largeChangeContext,
  } = payload;
  const rationale = largeChangeContext.rationale || "Not provided.";
  const acknowledgement = largeChangeContext.teamAcknowledgement || "Not provided.";
  const lintSummary = source.lintStatus === "trusted-artifact"
    ? `${summary.lintFindings} mapped finding(s) from trusted artifact`
    : "not collected (no trusted artifact)";
  return [
    "### Code-quality evidence",
    "",
    "> Informational evidence only. It does not create findings, blockers, score penalties, thresholds, or a verdict.",
    "",
    `- Change size: ${changeSize.files} files, ${changeSize.hunks} hunks, +${changeSize.additions}/-${changeSize.deletions}.`,
    `- Lint: ${lintSummary}; suppression baseline ${suppressions.net >= 0 ? "+" : ""}${suppressions.net}.`,
    `- Structure: ${summary.touchedFunctions} touched function(s), max ${summary.maxTouchedFunctionCodeLoc} code LOC / nesting ${summary.maxNesting}, ${summary.conditionalObjectCompositions} conditional object composition(s), ${summary.inlineCallbacks} inline callback(s).`,
    `- Comments and types: ${(summary.commentRatio * 100).toFixed(1)}% comment ratio, ${summary.largeCommentBlocks} large block(s), ${summary.assertions} assertion(s), ${summary.unknownUsages} unknown usage(s).`,
    `- Evidence limits: ${truncatedFiles.length} file(s) omitted after exceeding a scan or size limit.`,
    `- Large-change rationale: ${rationale}`,
    `- Team acknowledgement: ${acknowledgement}`,
  ].join("\n");
}
