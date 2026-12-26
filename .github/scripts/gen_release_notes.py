"""Render GitHub release notes from a `git-cliff --context` JSON dump.

git-cliff splits a commit range into a separate "release" chunk at every merge
commit (this repo's cascade-merge automation creates one on nearly every dev/main
sync), which produces duplicate category headers when using git-cliff's own Jinja
body template. This script flattens all commits across those chunks and does the
grouping/rendering itself instead, reusing the same `group` value that git-cliff's
[tool.git-cliff.git] commit_parsers (in pyproject.toml) already assigned to each
commit, so the category taxonomy stays defined in exactly one place.

Usage: python3 gen_release_notes.py <context.json> <git-range>
Requires GITHUB_REPOSITORY in the environment (set automatically by Actions).
"""

import json, os, subprocess, sys

# Keep in sync with pyproject.toml's [tool.git-cliff.git] commit_parsers order.
CATEGORY_ORDER = [
    "✨ Features",
    "🐛 Bug Fixes",
    "📚 Documentation",
    "♻️ Refactoring",
    "🧪 Tests",
    "⚡ Performance",
    "🔧 Chores",
    "📝 Changes",
]

context_path, revision_range = sys.argv[1:]
repo = os.environ["GITHUB_REPOSITORY"]

with open(context_path) as f:
    releases = json.load(f)

commits = {commit["id"]: commit for release in releases for commit in (release.get("commits") or []) if not commit.get("merge_commit")}

by_group = {}
for commit in commits.values():
    by_group.setdefault(commit["group"], []).append(commit)

for commits_in_group in by_group.values():
    commits_in_group.sort(key=lambda c: c["author"]["timestamp"], reverse=True)

order = [g for g in CATEGORY_ORDER if g in by_group]
order += [g for g in by_group if g not in order]

app_commits = set(
    subprocess.check_output(
        ["git", "log", "--format=%H", "--full-history", "--no-merges", revision_range, "--", "app/", "data/"],
        text=True,
    ).splitlines()
)


def summary(commit):
    message = commit["message"].strip().partition("\n")[0]
    return message[:1].upper() + message[1:] if message else "Update in " + commit["id"][:7]


ranked = [commit for group in order for commit in by_group[group]]
highlights = [commit for commit in ranked if commit["id"] in app_commits]
lines = ["## Site changes" if highlights else "## Project maintenance", ""]
for index, commit in enumerate((highlights or ranked)[:3], start=1):
    lines.append(f"{index}. {summary(commit)}")
if not ranked:
    lines = []
else:
    count = len(ranked)
    lines += ["", "<details>", f"<summary>Commit details ({count})</summary>", ""]

for group in order:
    title = group.partition(" ")[2] if group in CATEGORY_ORDER else (group or "Other changes")
    lines.append(f"### {title}")
    lines.append("")
    for commit in by_group[group]:
        short_sha = commit["id"][:7]

        github = commit.get("github") or {}
        username = github.get("username")
        pr_number = github.get("pr_number")
        if username:
            attribution = f"by @{username}"
            if pr_number:
                attribution += f" in #{pr_number}"
        else:
            attribution = f"by {commit['author']['name']}"

        lines.append(f"- {summary(commit)} {attribution} ([`{short_sha}`](https://github.com/{repo}/commit/{commit['id']}))")
    lines.append("")

if ranked:
    lines.append("</details>")
print("\n".join(lines))
