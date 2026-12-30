"""The private numbers of a suggestion and the limited readings available for older drafts."""

import json
import re

from factory.drafts import ReviewMeasure


def recorded(raw: str) -> tuple[list[str], list[str]]:
    """Show each aim in order, even when two fixes share a name or a number is zero."""
    items = [ReviewMeasure.model_validate(item) for item in json.loads(raw)]
    lines, gaps = [], []
    for index, item in enumerate(items or [ReviewMeasure()], 1):
        fields = {
            "measure": item.measure, "unit": item.unit, "baseline": item.baseline,
            "denominator or time window": item.basis, "target": item.target,
        }
        missing = [name for name, value in fields.items() if value is None]
        label = item.measure or "Measure unknown"
        if missing:
            which = f"measure {index} ({label}) " if len(items) > 1 else ""
            gaps.append(f"{which}missing {', '.join(missing)}")
        unit = item.unit or "(unit unknown)"
        baseline = f"{item.baseline} {unit}" if item.baseline is not None else "unknown"
        op = "" if item.operator == "=" else item.operator + " "
        target = f"{op}{item.target} {unit}" if item.target is not None else "unknown"
        basis = item.basis or "denominator or time window unknown"
        lines.append(f"{label} — baseline {baseline}, target {target}, {basis}")
    return lines, gaps


# For older drafts without a private record, only carry recognizable report terms and
# quantities, never arbitrary text that happened to precede a colon (or a log excerpt).
_WORDS = set("""
    agent agents approval approvals attempt attempts average build builds cache cached change changes
    check checks command commands completion conflict conflicts count counts coverage delay delays duration
    elapsed engine error errors failed failing failure failures first flaky follow-up follow-ups gap gaps
    hold holds incomplete input job jobs later limit limits local machine machines main median merge merges
    missing output owner pipeline pipelines question questions queue queued rate read reads reason reasons
    baseline baselines comparison comparisons measure measures shipped cost costs cancelled cancellation cancellations
    repeated report reports rerun reruns restart restarts retries retry review reviews round rounds runner
    run runs session sessions slow start starts stop stops suggestion suggestions test tests ticket tickets
    time timeout timeouts token tokens total turn turns uncovered unexplained unknown usage wait waiting waits
    work working write writes in on per to for with without no
""".split())
_SECTION = re.compile(r"^(what we saw|why|proposed change|expected effect|safety floor|baselines?)\b:?(.*)$", re.I)
_NUMBER = r"[0-9]{1,8}(?:\.[0-9]{1,3})?"
_DURATION = rf"{_NUMBER} *(?:hours?|minutes?|seconds?|hrs?|mins?|secs?|[dhms])"
_AMOUNT = rf"(?:{_DURATION}(?: +{_DURATION}){{0,2}}|{_NUMBER})"
_UNIT = (
    r"(?:tickets?|(?:check )?runs?|turns?|sessions?|checks?|jobs?|changes?|reviews?|"
    r"suggestions?|starts?|attempts?|rounds?)"
)
_BASE = rf"(?: */ *| (?:of|out of|in|over|across|for|per) )(?:{_NUMBER} {_UNIT}|{_AMOUNT})"
_VALUE = re.compile(rf"(?P<amount>{_AMOUNT})(?P<base>{_BASE})?", re.I)
_COUNT = re.compile(rf"({_NUMBER}) ([a-z -]+?)({_BASE})", re.I)
_FAILED = re.compile(rf"({_NUMBER} (?:out )?of {_NUMBER}) ({_UNIT}) failed", re.I)


def _observation(line: str, observed: bool) -> tuple[str, str] | None:
    """Accept labelled readings and simple counts, e.g. '3 retries in 12 runs'."""
    explicit = line.lower().startswith("measure:")
    if explicit:
        line = line.split(":", 1)[1].strip()
    elif not observed:
        return None
    line = re.sub(r" +\(T-\d+(?:, T-\d+)*\)$", "", line)
    if observed and (count := _COUNT.fullmatch(line)):
        return count[2], count[1] + count[3]
    if observed and (failed := _FAILED.fullmatch(line)):
        return f"failed {failed[2]}", failed[1] + " " + failed[2]
    line, labelled = re.subn(r" *[;,] *baseline:", ":", line, flags=re.I)
    name, sep, value = line.partition(":")
    if not sep and not explicit:
        return None
    return name.strip(), value.strip() if observed or labelled else ""


def summary(wanted: str, done_when: str) -> list[str]:
    """Use observed values only. A target in Expected effect is never a starting value."""
    found: dict[str, str] = {}
    for text in (wanted, done_when):
        observed = False
        pending = ""
        fenced = False
        for raw in text.splitlines():
            line = raw.strip()
            if line.startswith(("```", "~~~")):
                fenced = not fenced
                continue
            if fenced or not line:
                continue
            line = re.sub(r"^(?:#+|[-*+]|[0-9]+[.)]) +", "", line).replace("**", "")
            line = " ".join(line.split()).rstrip(".")
            if section := _SECTION.fullmatch(line):
                observed = section[1].lower() in ("what we saw", "baseline", "baselines")
                line = section[2].strip()
                if section[1].lower() == "baseline" and pending:
                    line = f"{pending}: {line}"
            elif raw.lstrip().startswith("#"):
                observed = False
            pending = ""
            if pair := _observation(line, observed):
                name, value = pair
                name = name.lower()
                if not (1 <= len(name.split()) <= 6 and set(name.split()) <= _WORDS):
                    continue
                pending = name if not value else ""
                found.setdefault(name, "unknown")
                if match := _VALUE.fullmatch(value):
                    found[name] = match[0] if match["base"] else f"{match['amount']} (denominator unknown)"
    if not found:
        return ["Measure and baseline unknown"]
    lines = [f"{name.capitalize()} — baseline {value}" for name, value in list(found.items())[:10]]
    if len(found) > 10:
        lines.append(f"{len(found) - 10} more measures omitted")
    return lines
