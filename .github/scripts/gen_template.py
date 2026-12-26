"""Build a concise PR description from changed files and non-merge commits."""

import html, json, os, re, subprocess, sys
from pathlib import Path

TOPICS = (
    ("Prices", ("app/prices.py", "app/estimates.py"), "Check a restaurant's estimate and its Check price button."),
    ("Website", ("app/static/",), "Open the site and try the filters and paging."),
    ("Restaurant data", ("data/", "scripts/build_dataset.py"), "Check the restaurant count and a few listings."),
    ("API", ("app/",), "Try the affected endpoint from /docs."),
    ("GitHub automation", (".github/",), "Review the affected workflow run."),
    ("Documentation", ("README.md",), "Check that the updated instructions match the app."),
    ("Tests", ("tests/",), "Run the affected tests."),
    ("Maintenance", (), "Review the changed files and related checks."),
)
HIGHLIGHT_VERBS = ("Add ", "Allow ", "Fix ", "Implement ", "Support ")


def git(*args):
    return subprocess.check_output(["git", *args], text=True)


def clean(subject):
    subject = re.sub(r"^[a-z]+(?:\([^)]+\))?!?:\s+", "", subject.strip(), flags=re.IGNORECASE)
    return subject[:1].upper() + subject[1:]


def markdown(subject):
    return re.sub(r"([\\\x60*_\[\]~])", r"\\\1", html.escape(subject, quote=False))


def matches_topic(paths, prefixes):
    return any(path.startswith(prefix) if prefix.endswith(("/", "-", "_")) else path == prefix for path in paths for prefix in prefixes)


def topic_for(paths):
    return next((name for name, prefixes, _ in TOPICS if matches_topic(paths, prefixes)), "Maintenance")


def highlight_priority(subject):
    # Longer subjects say more: "Add font" is rarely the point of a PR.
    return not subject.startswith(HIGHLIGHT_VERBS), -len(subject)


base_sha, head_sha, metadata_path = sys.argv[1:]
template_path = Path(__file__).resolve().parents[1] / "PULL_REQUEST_TEMPLATE.md"
template = template_path.read_text(encoding="utf-8")
metadata = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
body = (metadata.get("body") or "").replace("\r\n", "\n").strip()
if body and body != template.strip():
    sys.exit(0)

base = git("merge-base", base_sha, head_sha).strip()
commits = git("log", "--no-merges", "--format=%H%x09%s", f"{base}..{head_sha}").splitlines()
by_topic = {}
subjects = []
for commit in reversed(commits):
    sha, subject = commit.split("\t", 1)
    subject = clean(subject)
    if not subject:
        continue
    subjects.append(subject)
    paths = git("diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z", sha).split("\0")
    topic = topic_for(paths)
    group = by_topic.setdefault(topic, [])
    if subject not in group:
        group.append(subject)

details_label = "Commit details"
if not by_topic:
    details_label = "Changed files"
    paths = git("diff", "--name-only", "-z", base, head_sha).split("\0")
    for path in filter(None, paths):
        by_topic.setdefault(topic_for((path,)), []).append(f"Updated {path}")
    if not by_topic:
        print("No file changes to describe.")
        sys.exit(0)

sections = [(name, by_topic[name], check) for name, _, check in TOPICS if name in by_topic]
featured = sections[:3]
if len(sections) == 1:
    items = featured[0][1]
    subjects_to_show = sorted(items, key=highlight_priority)[:3]
    highlights = [markdown(subject) for subject in subjects_to_show]
else:
    highlights = [f"**{topic}** — {markdown(min(items, key=highlight_priority))}" for topic, items, _ in featured]

title = min(featured[0][1], key=highlight_priority)[:70]
summary = "\n".join(f"{index}. {line}" for index, line in enumerate(highlights, start=1))
review_steps = "\n".join(f"{index}. {check}" for index, (_, _, check) in enumerate(featured, start=1))
lines = ["<details>", f"<summary>{details_label}</summary>", ""]
for name, items, _ in sections:
    lines.extend([f"### {name}", ""])
    lines.extend(f"- {markdown(subject)}" for subject in items)
    lines.append("")
lines.append("</details>")

current_title = (metadata.get("title") or "").strip()
branch = os.environ.get("HEAD_REF", "")
generated_titles = {subject.casefold() for subject in [*subjects, branch, re.sub("[-_]", " ", branch)]}
Path("/tmp/pr_title.txt").write_text(title if not current_title or clean(current_title).casefold() in generated_titles else "", encoding="utf-8")
body = (
    template.replace("<!-- Describe the outcome in up to three short points. -->", summary)
    .replace("<!-- Give steps a reviewer can follow. Name the page, endpoint, or workflow to check. -->", review_steps)
    .replace("<!-- Commit details go here when the workflow fills this out. -->", "\n".join(lines))
)
Path("/tmp/pr_body.txt").write_text(body, encoding="utf-8")
if output := os.environ.get("GITHUB_OUTPUT"):
    with Path(output).open("a", encoding="utf-8") as file:
        file.write("generated=true\n")
