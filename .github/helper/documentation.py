"""Fail a `feat:` PR whose description has no documentation link.

Adapted from frappe/frappe .github/helper/documentation.py, but reads the
repo from GITHUB_REPOSITORY and the allowed hosts from DOCS_DOMAINS.
Skip with the `no-docs` label, or by writing `no-docs` in the PR body.
"""

import os
import re
import sys
from urllib.parse import urlparse

import requests

REPO = os.environ["GITHUB_REPOSITORY"]
TOKEN = os.environ.get("GITHUB_TOKEN")
DOCUMENTATION_DOMAINS = {
	d.strip() for d in os.environ.get("DOCS_DOMAINS", "").split(",") if d.strip()
}


def is_documentation_link(word: str) -> bool:
	if not word.startswith("http"):
		return False
	parts = urlparse(word)
	return bool(parts.scheme and parts.netloc and parts.path) and parts.netloc in DOCUMENTATION_DOMAINS


def contains_documentation_link(body: str) -> bool:
	# split on markdown punctuation too, so `[docs](https://...)` is seen as a link
	return any(is_documentation_link(word) for word in re.split(r"[\s()\[\]<>,]+", body))


def check_pull_request(number: str) -> "tuple[int, str]":
	headers = {"Accept": "application/vnd.github+json"}
	if TOKEN:
		headers["Authorization"] = f"Bearer {TOKEN}"
	response = requests.get(f"https://api.github.com/repos/{REPO}/pulls/{number}", headers=headers, timeout=30)
	if not response.ok:
		return 0, "Pull Request Not Found! ⚠️"

	payload = response.json()
	title = (payload.get("title") or "").lower().strip()
	body = (payload.get("body") or "").lower()
	labels = {label["name"] for label in payload.get("labels") or []}

	if not title.startswith("feat") or "no-docs" in labels or "no-docs" in body or "backport" in body:
		return 0, "Skipping documentation checks... 🏃"

	if contains_documentation_link(body):
		return 0, "Documentation Link Found. You're Awesome! 🎉"

	return 1, "Documentation Link Not Found! ⚠️ Add a docs link to the PR description, or the `no-docs` label."


if __name__ == "__main__":
	exit_code, message = check_pull_request(sys.argv[1])
	print(message)
	sys.exit(exit_code)
