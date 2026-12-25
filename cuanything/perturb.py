"""Renamed task variants (anti-memorization).

For every tasks/<id>/task.json, write tasks_renamed/<id>/task.json with external company
names, person names, email local-part name pieces, external email domains and record IDs
replaced by one deterministic per-task mapping (saved as mapping.json). Dates, times,
numbers, our own domain (company.example.com) and service domains are never touched.

Every rewrite is validated: each assertion must evaluate to the same True/False on the
renamed initial world as the original does on the original initial world. A task that
fails validation is copied unchanged and marked renamed=false with the reason.

    python -m cuanything.perturb            # all tasks
    python -m cuanything.perturb --task sales-0519 --show
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any

import automationbench.rubric.assertions  # noqa: F401  (register handlers)
from automationbench.rubric.registry import AssertionRegistry
from automationbench.schema.world import WorldState

from cuanything import TASKS_DIR, TASKS_RENAMED_DIR

# ---------------------------------------------------------------- vocab / rules
PERSON_KEYS = {"first_name", "last_name", "firstname", "lastname", "given_name", "family_name"}
FULLNAME_KEYS = {
    "full_name",
    "real_name",
    "display_name",
    "contact_name",
    "customer_name",
    "sender_name",
    "from_name",
    "owner_name",
    "assignee_name",
    "requester_name",
    "rep_name",
    "analyst_name",
    "referrer_name",
    "referee_name",
    "partner_contact",
    "user_name",
}
COMPANY_KEYS = {
    "company",
    "company_name",
    "account_name",
    "organization",
    "organization_name",
    "vendor_name",
    "partner_name",
    "customer_company",
    "employer",
}
COMPANY_COLLECTIONS = {
    "accounts",
    "companies",
    "organizations",
    "orgs",
    "vendors",
    "customers",
    "partners",
}
PERSON_COLLECTIONS = {
    "contacts",
    "leads",
    "users",
    "people",
    "employees",
    "candidates",
    "members",
    "customers",
}
COMPANY_SUFFIX = {
    "inc",
    "llc",
    "ltd",
    "corp",
    "corporation",
    "co",
    "labs",
    "lab",
    "group",
    "partners",
    "holdings",
    "solutions",
    "systems",
    "technologies",
    "tech",
    "industries",
    "global",
    "international",
    "company",
    "the",
    "and",
    "of",
    "gmbh",
    "plc",
    "sa",
    "ag",
    "dr",
    "mr",
    "mrs",
    "ms",
    "jr",
    "sr",
    "ii",
    "iii",
    "analytics",
    "consulting",
    "digital",
    "financial",
    "insurance",
    "media",
    "capital",
    "software",
    "services",
    "health",
    "healthcare",
    "medical",
    "logistics",
    "energy",
    "ventures",
    "networks",
    "network",
    "data",
    "cloud",
    "bank",
    "foods",
    "retail",
    "manufacturing",
    "pharma",
    "bio",
    "biotech",
    "dynamics",
    "enterprises",
    "studio",
    "studios",
    "design",
    "marketing",
    "agency",
    "associates",
    "advisors",
    "capital",
    "realty",
    "properties",
    "construction",
    "engineering",
    "motors",
    "airlines",
    "hotels",
    "university",
    "college",
    "school",
    "hospital",
    "clinic",
    "foundation",
    "institute",
    "trust",
    "fund",
    "investments",
    "security",
    "communications",
    "telecom",
    "electric",
    "power",
    "water",
    "supply",
    "partners",
    "consultants",
    "innovations",
    "labs",
    "works",
    "research",
}
COMMON = set(
    """
a an the and or of for to in on at by with from as is are be this that these those it its we our you your
he she they them his her their not no yes new old all any each per via re fw fwd hi hello dear thanks thank
team sales marketing operations support finance hr admin office manager director head chief officer lead
vice president ceo cfo cto coo vp senior junior assistant account accounts customer client partner vendor
north south east west central global united american national first second third general standard default
demo quick sync strategic premium enterprise basic pro plus gold silver bronze platinum
will grant may mark bill rose chase hope joy faith grace june april august summer winter autumn spring
january february march july september october november december monday tuesday wednesday thursday friday
saturday sunday today tomorrow yesterday morning afternoon evening week month year quarter
open closed pending won lost active inactive new urgent high medium low normal critical
meeting call email message note task event project report invoice order payment contract deal lead
contact opportunity case ticket campaign budget review update request policy summary status
""".split()
)
OWN_DOMAIN_LABELS = {
    "company",
    "meet",
    "zoom",
    "calendly",
    "docusign",
    "slack",
    "google",
    "salesforce",
    "hubspot",
    "jira",
    "asana",
    "zendesk",
    "intercom",
    "mail",
    "email",
    "example",
    "www",
    "noreply",
    "no-reply",
    "calendar",
    "drive",
    "docs",
    "sheets",
}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
HOST_RE = re.compile(r"(?<![A-Za-z0-9@.-])[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.example\.(?:com|org|net)\b")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
ID_KEY_RE = re.compile(r"(^id$|_id$|_ids$|Id$|Ids$)")
WORD_RE = re.compile(r"[A-Z][a-zA-Z']*[a-z][a-zA-Z]*")

SYL = [
    "ba",
    "be",
    "bo",
    "da",
    "de",
    "do",
    "fa",
    "fe",
    "ga",
    "ka",
    "ke",
    "ko",
    "la",
    "le",
    "lo",
    "ma",
    "me",
    "mo",
    "na",
    "ne",
    "no",
    "pa",
    "pe",
    "ra",
    "re",
    "ro",
    "sa",
    "se",
    "so",
    "ta",
    "te",
    "to",
    "va",
    "ve",
    "vo",
    "za",
    "ri",
    "li",
    "ni",
    "mi",
    "vi",
    "ti",
    "lu",
    "ru",
    "nu",
    "mu",
]
CODA = ["", "", "n", "r", "l", "s", "t", "m", "x", "nd", "rt", "ll", "sh"]


# ---------------------------------------------------------------- helpers
def walk(obj, fn, path=()):
    """Visit every (key, value) pair; fn(path, key, value, parent_dict)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            fn(path, k, v, obj)
            walk(v, fn, path + (k,))
    elif isinstance(obj, list):
        for v in obj:
            walk(v, fn, path)


def all_keys(obj) -> set[str]:
    out: set[str] = set()
    walk(obj, lambda p, k, v, d: out.add(str(k)))
    return out


def all_strings(obj) -> list[str]:
    out: list[str] = []

    def rec(o):
        if isinstance(o, str):
            out.append(o)
        elif isinstance(o, dict):
            for v in o.values():
                rec(v)
        elif isinstance(o, list):
            for v in o:
                rec(v)

    rec(obj)
    return out


def all_numbers(obj) -> set[str]:
    out: set[str] = set()

    def rec(o):
        if isinstance(o, bool):
            return
        if isinstance(o, (int, float)):
            out.add(str(o))
        elif isinstance(o, dict):
            for v in o.values():
                rec(v)
        elif isinstance(o, list):
            for v in o:
                rec(v)

    rec(obj)
    return out


def lev1(a: str, b: str) -> bool:
    """True if edit distance between a and b is <= 1."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la > lb:
        a, b, la, lb = b, a, lb, la
    i = j = diff = 0
    while i < la and j < lb:
        if a[i] != b[j]:
            diff += 1
            if diff > 1:
                return False
            if la == lb:
                i += 1
            j += 1
        else:
            i += 1
            j += 1
    return diff + (lb - j) + (la - i) <= 1


def pseudo_word(rng: random.Random, length: int) -> str:
    w = ""
    target = max(4, min(length + rng.randint(-1, 2), 11))
    while len(w) < target - 1:
        w += rng.choice(SYL)
    w += rng.choice(CODA)
    return w.capitalize()


def match_case(src: str, new: str) -> str:
    if src.isupper():
        return new.upper()
    if src.islower():
        return new.lower()
    return new[0].upper() + new[1:].lower()


# ---------------------------------------------------------------- mapping
class Mapping:
    def __init__(self):
        self.tokens: dict[str, str] = {}  # Title-case name token -> new token
        self.ids: dict[str, str] = {}
        self.domains: dict[str, str] = {}  # full host -> new host
        self.emails: dict[str, str] = {}
        self.skipped: dict[str, str] = {}
        self._compiled = None

    def to_json(self) -> dict:
        return {
            "tokens": self.tokens,
            "ids": self.ids,
            "domains": self.domains,
            "emails": self.emails,
            "skipped": self.skipped,
        }

    @classmethod
    def from_json(cls, d: dict) -> "Mapping":
        m = cls()
        m.tokens, m.ids, m.domains, m.emails = d["tokens"], d["ids"], d["domains"], d["emails"]
        m.skipped = d.get("skipped", {})
        return m

    # -- string substitution ------------------------------------------------
    def _compile(self):
        if self._compiled is None:
            frozen = sorted(set(self.emails) | set(self.ids) | set(self.domains), key=len, reverse=True)
            fz = None
            if frozen:
                fz = re.compile(
                    "(?<![A-Za-z0-9_.@-])("
                    + "|".join(map(re.escape, frozen))
                    + ")(?![A-Za-z0-9_@-]|\\.[A-Za-z0-9])",
                    re.I,
                )
            names = {}
            for k, v in self.tokens.items():
                names[k] = v
                names[k.upper()] = v.upper()
            nz = None
            if names:
                nz = re.compile(
                    r"\b(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")\b"
                )
            lower = {
                k.lower(): v
                for k, v in list(self.emails.items())
                + list(self.ids.items())
                + list(self.domains.items())
            }
            self._compiled = (fz, nz, names, lower)
        return self._compiled

    def sub(self, s: str) -> str:
        fz, nz, names, lower = self._compile()
        held: list[str] = []
        if fz:

            def hold(m):
                src = m.group(1)
                new = lower[src.lower()]
                if src in self.ids:
                    new = self.ids[src]
                elif src.lower() != src and src.lower() in lower:
                    new = new  # emails/domains are case-insensitive; emit mapped lowercase
                held.append(new)
                return f"\x00{len(held) - 1}\x00"

            s = fz.sub(hold, s)
        if nz:
            s = nz.sub(lambda m: names[m.group(1)], s)
        if held:
            s = re.sub("\x00(\\d+)\x00", lambda m: held[int(m.group(1))], s)
        return s

    def apply(self, obj: Any) -> Any:
        """Apply to all string VALUES (dict keys are never renamed)."""
        if isinstance(obj, str):
            return self.sub(obj)
        if isinstance(obj, dict):
            return {k: self.apply(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.apply(v) for v in obj]
        return obj


def build_mapping(task: dict) -> Mapping:
    tid = task["id"]
    rng = random.Random("cuanything-perturb-v1:" + tid)
    scope = {
        "instruction": task["instruction"],
        "initial_state": task["initial_state"],
        "assertions": task["assertions"],
    }
    blob = json.dumps(scope)
    blob_l = blob.lower()
    keys = all_keys(scope)
    key_words = {w.lower() for k in keys for w in re.split(r"[^A-Za-z0-9]+", k) if w}
    keys_l = {k.lower() for k in keys}
    numbers = all_numbers(scope)
    m = Mapping()

    # ---- collect name tokens -------------------------------------------------
    person: set[str] = set()
    company: set[str] = set()

    def words(v: str) -> list[str]:
        return WORD_RE.findall(v)

    def visit(path, k, v, d):
        if not isinstance(v, str) or not v.strip():
            return
        coll = path[-1] if path else ""
        kl = str(k).lower()
        if kl in PERSON_KEYS:
            person.update(words(v))
        elif kl in FULLNAME_KEYS:
            person.update(words(v))
        elif kl in COMPANY_KEYS:
            company.update(words(v))
        elif kl == "name" and isinstance(coll, str):
            if coll in COMPANY_COLLECTIONS:
                company.update(words(v))
            elif coll in PERSON_COLLECTIONS and ("email" in d or "first_name" in d):
                person.update(words(v))
        if kl in ("from_", "from", "to", "cc", "reply_to"):
            for dn in re.findall(r"([A-Z][a-z]+(?: [A-Z][a-z]+)+)\s*<", v):
                person.update(dn.split())

    walk(task["initial_state"], visit)
    cands = {
        t
        for t in person | company
        if len(t) >= 3
        and t.lower() not in COMMON
        and t.lower() not in COMPANY_SUFFIX
        and t.lower() not in key_words
        and t.lower() not in keys_l
        and "'" not in t
    }
    # near-duplicate traps (Sara/Sarah, Jon/John): leave both unchanged
    lc = sorted({t.lower() for t in cands})
    dup = set()
    for i, a in enumerate(lc):
        for b in lc[i + 1 :]:
            if lev1(a, b):
                dup.update((a, b))
    for t in sorted(cands):
        if t.lower() in dup:
            m.skipped[t] = "near-duplicate name pair"
            continue
        for _ in range(50):
            new = pseudo_word(rng, len(t))
            nl = new.lower()
            if (
                nl in blob_l
                or nl in {x.lower() for x in m.tokens.values()}
                or any(lev1(nl, x) for x in lc)
            ):
                continue
            m.tokens[t] = new
            break

    tok_l = {k.lower(): v.lower() for k, v in m.tokens.items()}

    # ---- domains -----------------------------------------------------------------
    hosts: set[str] = set()
    for s in all_strings(scope):
        for e in EMAIL_RE.findall(s):
            hosts.add(e.split("@", 1)[1].lower())
        for h in HOST_RE.findall(s):
            hosts.add(h.lower())
    used_labels = set()
    for h in sorted(hosts):
        parts = h.split(".")
        if not (h.endswith(".example.com") or h.endswith(".example.org") or h.endswith(".example.net")):
            continue
        label = parts[0] if len(parts) > 3 else parts[0]
        if label in OWN_DOMAIN_LABELS or len(parts) < 3:
            continue
        new_label = None
        for t in sorted(tok_l, key=len, reverse=True):
            if label.startswith(t):
                new_label = tok_l[t] + label[len(t) :]
                break
        if new_label is None:
            for _ in range(50):
                cand = pseudo_word(rng, len(label)).lower()
                if cand not in blob_l and cand not in used_labels:
                    new_label = cand
                    break
        if not new_label or new_label in used_labels or new_label in blob_l:
            m.skipped[h] = "no collision-free domain"
            continue
        used_labels.add(new_label)
        m.domains[h] = ".".join([new_label] + parts[1:])

    # ---- emails ------------------------------------------------------------------
    for s in all_strings(scope):
        for e in EMAIL_RE.findall(s):
            el = e.lower()
            if el in m.emails:
                continue
            local, host = el.split("@", 1)
            new_host = m.domains.get(host, host)
            pieces = re.split(r"([._+-])", local)
            new_local = "".join(tok_l.get(p, p) for p in pieces)
            if new_host != host or new_local != local:
                m.emails[el] = new_local + "@" + new_host

    # ---- ids ---------------------------------------------------------------------
    raw_ids: set[str] = set()

    def visit_id(path, k, v, d):
        if not ID_KEY_RE.search(str(k)):
            return
        vals = v if isinstance(v, list) else [v]
        for x in vals:
            if isinstance(x, str):
                raw_ids.add(x)

    walk(scope, visit_id)
    existing = set(all_strings(scope))
    for i in sorted(raw_ids):
        reason = None
        if not (re.search(r"\d", i) or "_" in i or "-" in i):
            reason = "plain word"
        elif DATE_RE.match(i) or "@" in i or " " in i or "/" in i or ":" in i:
            reason = "not an id-like token"
        elif i in keys or i.lower() in keys_l:
            reason = "also a dict key"
        elif i.isdigit() and (len(i) < 6 or i in numbers or i.lstrip("0") in numbers):
            reason = "short or numeric id that could be an amount"
        if reason:
            m.skipped[i] = reason
            continue
        msep = max(i.rfind("_"), i.rfind("-"))
        if msep >= 0:
            prefix, tail = i[: msep + 1], i[msep + 1 :]
        else:
            prefix, tail = i[:3], i[3:]
        if not tail:
            m.skipped[i] = "no randomizable segment"
            continue
        new = None
        for _ in range(100):
            t = "".join(
                rng.choice("0123456789")
                if c.isdigit()
                else rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ")
                if c.isupper()
                else rng.choice("abcdefghjkmnpqrstuvwxyz")
                if c.islower()
                else c
                for c in tail
            )
            cand = prefix + t
            if (
                cand != i
                and cand not in existing
                and cand.lower() not in blob_l
                and cand not in m.ids.values()
            ):
                new = cand
                break
        if new is None:
            m.skipped[i] = "no collision-free id"
            continue
        m.ids[i] = new
    return m


# ---------------------------------------------------------------- validation
def _check_all(state: dict, assertions: list[dict]) -> list[str]:
    w = WorldState(**json.loads(json.dumps(state)))
    # A broken source assertion must never compare equal to a broken rewrite.
    # A failure on the source propagates. Only failures on a rewrite may fall back.
    return ["T" if AssertionRegistry.check(w, a) else "F" for a in assertions]


def rename_task(task: dict) -> tuple[dict, dict, str | None]:
    m = build_mapping(task)
    new = dict(task)
    new["instruction"] = m.sub(task["instruction"])
    new["initial_state"] = m.apply(task["initial_state"])
    new["assertions"] = m.apply(task["assertions"])
    new["variant"] = "renamed"
    if not (m.tokens or m.ids or m.domains or m.emails):
        return task, m.to_json(), "nothing to rename"
    orig = _check_all(task["initial_state"], task["assertions"])
    try:
        ren = _check_all(new["initial_state"], new["assertions"])
    except Exception as e:
        return task, m.to_json(), f"world does not validate: {type(e).__name__}: {str(e)[:120]}"
    bad = [i for i, (a, b) in enumerate(zip(orig, ren, strict=True)) if a != b]
    if bad:
        return (
            task,
            m.to_json(),
            f"assertion {bad[0]} ({task['assertions'][bad[0]]['type']}) changed {orig[bad[0]]}->{ren[bad[0]]}",
        )
    return new, m.to_json(), None


def load_mapping(task_id: str) -> Mapping:
    return Mapping.from_json(json.loads((TASKS_RENAMED_DIR / task_id / "mapping.json").read_text()))


def build_variant(task: dict) -> tuple[dict, dict, str | None]:
    """Return exactly the task and mapping written by the exporter."""
    new, mapping, reason = rename_task(task)
    if reason:
        new = dict(task, variant="renamed", renamed=False, rename_fallback=reason)
        mapping = {
            "tokens": {},
            "ids": {},
            "domains": {},
            "emails": {},
            "skipped": {},
            "fallback": reason,
        }
    else:
        new["renamed"] = True
    return new, mapping, reason


def export(out: Path, *, task_id: str | None = None, show: bool = False):
    """Build a fresh variant set. Leave previously generated files untouched."""
    index = json.loads((TASKS_DIR / "index.json").read_text())
    if task_id and task_id not in {item["id"] for item in index}:
        raise ValueError("Task is absent from the source index")
    ids = [task_id] if task_id else [item["id"] for item in index]
    out.mkdir(parents=True, exist_ok=False)
    out_index, reasons = [], Counter()
    for tid in ids:
        task = json.loads((TASKS_DIR / tid / "task.json").read_text())
        new, mapping, reason = build_variant(task)
        d = out / tid
        d.mkdir(exist_ok=False)
        if reason:
            reasons[
                reason.split(" (")[0] if reason.startswith("assertion") else reason.split(":")[0]
            ] += 1
        (d / "task.json").write_text(json.dumps(new, indent=1, default=str))
        (d / "mapping.json").write_text(json.dumps(mapping, indent=1))
        out_index.append(
            {
                "id": tid,
                "domain": task["domain"],
                "scored": task["scored"],
                "apps": task["apps"],
                "renamed": not reason,
                **({"reason": reason} if reason else {}),
            }
        )
        if show:
            print(json.dumps(mapping, indent=1)[:3000])
            print("fallback:", reason)
    (out / "index.json").write_text(json.dumps(out_index, indent=1))
    n = sum(item["renamed"] for item in out_index)
    print(f"Renamed {n}/{len(out_index)} tasks. Unchanged variants: {len(out_index) - n}.")
    for reason, count in reasons.most_common():
        print(f"  {count:4d}  {reason}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--task", help="Select one task. Without --output this previews the mapping.")
    ap.add_argument("--show", action="store_true", help="Print the mapping and fallback reason.")
    ap.add_argument("--output", type=Path, help="Use a new directory for the generated tasks.")
    args = ap.parse_args(argv)
    if args.task and not args.output:
        index = json.loads((TASKS_DIR / "index.json").read_text())
        if args.task not in {t["id"] for t in index}:
            ap.error("Task is absent from the source index")
        task = json.loads((TASKS_DIR / args.task / "task.json").read_text())
        _, mapping, reason = build_variant(task)
        print(json.dumps(mapping, indent=1))
        print("Fallback:", reason)
        return
    out = args.output or TASKS_RENAMED_DIR
    if out.exists():
        ap.error("Output directory already exists. Pick a fresh directory with --output.")
    export(out, task_id=args.task, show=args.show)


if __name__ == "__main__":
    main()
