"""Token optimization: estimation, duplicate-context removal, relevant-file retrieval, budget fitting
and conversation summarization. Lossy steps only touch content marked compressible; file contents
an agent may rewrite are never silently shortened (they are marked truncated instead, which also
makes them non-rewritable under the workspace safety rules)."""
import hashlib
import json
import re

MIN_DEDUPE_CHARS = 200


def estimate_tokens(text: str) -> int:
    # ponytail: chars/4 heuristic, always labelled ESTIMATED where stored; plug a tokenizer in here if needed
    return len(text) // 4 + 1


def messages_tokens(messages: list[dict]) -> int:
    return estimate_tokens(json.dumps(messages, separators=(",", ":")))


def dedupe(obj, _seen: dict | None = None, _path: str = "$"):
    """Replace repeated long strings with a reference to their first occurrence."""
    seen = {} if _seen is None else _seen
    if isinstance(obj, str) and len(obj) >= MIN_DEDUPE_CHARS:
        h = hashlib.sha1(obj.encode()).hexdigest()
        if h in seen:
            return f"<<duplicate of {seen[h]}>>"
        seen[h] = _path
        return obj
    if isinstance(obj, dict):
        return {k: dedupe(v, seen, f"{_path}.{k}") for k, v in obj.items()}
    if isinstance(obj, list):
        return [dedupe(v, seen, f"{_path}[{i}]") for i, v in enumerate(obj)]
    return obj


_WORD = re.compile(r"[a-z][a-z0-9]{2,}")
_STOP = {"the", "and", "for", "with", "that", "this", "from", "into", "should", "must", "when", "add",
         "use", "are", "not", "all", "any", "can", "new", "file", "files", "code", "test", "tests"}


def _terms(text: str) -> set[str]:
    words = set()
    for w in _WORD.findall(re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()):
        if w not in _STOP:
            words.add(w)
    return words


def relevant_files(query: str, paths: list[str], read, k: int = 3, exclude=()) -> list[str]:
    """Lexical retrieval: rank repository files by overlap with the task text (path hits weigh more).
    `read(path) -> str|None` supplies content. Only files with a positive score are returned."""
    q = _terms(query)
    if not q:
        return []
    scored = []
    for p in paths:
        if p in exclude:
            continue
        path_terms = _terms(p.replace("/", " ").replace("_", " ").replace(".", " "))
        score = 3 * len(q & path_terms)
        content = read(p)
        if content:
            score += len(q & _terms(content[:20_000]))
        if score > 0:
            scored.append((score, p))
    return [p for _, p in sorted(scored, key=lambda x: (-x[0], x[1]))[:k]]


def compress_text(text: str, max_tokens: int) -> str:
    """Lossy head+tail compression for compressible context (never for rewritable file contents)."""
    if estimate_tokens(text) <= max_tokens:
        return text
    keep = max(max_tokens * 4 - 60, 40)
    head, tail = text[: keep * 2 // 3], text[-(keep // 3):]
    return f"{head}\n…[{len(text) - len(head) - len(tail)} chars omitted to fit the context budget]…\n{tail}"


def fit_context(context: dict, budget_tokens: int, compressible: tuple[str, ...]) -> tuple[dict, list[str]]:
    """Shrink `compressible` top-level keys (largest first) until the JSON fits budget_tokens.
    Returns (context, notes). Never touches other keys."""
    ctx, notes = dict(context), []

    def size():
        return estimate_tokens(json.dumps(ctx, separators=(",", ":")))

    for _ in range(4):
        over = size() - budget_tokens
        if over <= 0:
            break
        keys = sorted((k for k in compressible if k in ctx),
                      key=lambda k: -len(json.dumps(ctx[k], separators=(",", ":"))))
        if not keys:
            break
        k = keys[0]
        current = estimate_tokens(json.dumps(ctx[k], separators=(",", ":")))
        target = max(current - over - 50, 64)
        ctx[k] = compress_text(json.dumps(ctx[k], separators=(",", ":")) if not isinstance(ctx[k], str)
                               else ctx[k], target)
        notes.append(f"compressed '{k}' from ~{current} to ~{target} tokens")
    return ctx, notes


async def summarize_messages(messages: list[dict], budget_tokens: int, summarize) -> list[dict]:
    """Conversation summarization: keep the system prompt and the latest turn verbatim, replace the
    middle turns with a summary produced by `summarize(text) -> str` (a cheap SIMPLE-complexity call)."""
    if messages_tokens(messages) <= budget_tokens or len(messages) <= 2:
        return messages
    head, middle, last = messages[:1], messages[1:-1], messages[-1:]
    transcript = "\n\n".join(f"{m['role'].upper()}: {m['content']}" for m in middle)
    summary = await summarize(transcript)
    return head + [{"role": "user", "content": f"Summary of earlier conversation:\n{summary}"}] + last
