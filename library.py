"""The metric library as the documentation presents it: one entry per metric_id, grouped by domain."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from definitions import MetricDefinition, load_definitions

VENDOR_SUFFIX = re.compile(r" \([^()]*\)$")
# the tool named at the end of a file name, as its vendor writes it
TOOL_NAMES = {
    "aikido": "Aikido",
    "cloudflare": "Cloudflare",
    "cortex": "Cortex Cloud",
    "crowdstrike": "CrowdStrike",
    "cyberark": "CyberArk",
    "defender_for_cloud": "Defender for Cloud",
    "dependency_track": "Dependency-Track",
    "dnsimple": "DNSimple",
    "docker": "Docker Hub",
    "drata": "Drata",
    "duo": "Duo",
    "entra": "Entra",
    "github": "GitHub",
    "google_workspace": "Google Workspace",
    "healthchecks": "Healthchecks",
    "http": "HTTP",
    "intune": "Intune",
    "jamf": "Jamf",
    "jfrog": "JFrog",
    "kandji": "Kandji",
    "knowbe4": "KnowBe4",
    "mailgun": "Mailgun",
    "mde": "MDE",
    "miro": "Miro",
    "okta": "Okta",
    "phriendly": "Phriendly Phishing",
    "qualys": "Qualys",
    "runzero": "runZero",
    "sailpoint": "SailPoint",
    "salesforce": "Salesforce",
    "securityscorecard": "SecurityScorecard",
    "sentinelone": "SentinelOne",
    "slack": "Slack",
    "snyk": "Snyk",
    "sonarcloud": "SonarCloud",
    "teams": "Microsoft Teams",
    "tenable": "Tenable",
    "upguard": "UpGuard",
    "uptimerobot": "UptimeRobot",
    "whistic": "Whistic",
    "wiz": "Wiz",
    "workspaceone": "Workspace ONE",
}


def tool_name(definition: MetricDefinition) -> str:
    """The tool a metric file reads from, or "" for a file that names none."""
    suffix = definition.name.removeprefix(definition.metric_id).lstrip("_")
    return TOOL_NAMES.get(suffix, suffix)


def load_library(root: Path) -> dict[str, list[dict[str, Any]]]:
    """{domain: [entry]}, where an entry holds its per-vendor variants."""
    grouped: dict[str, list] = {}
    for definition in load_definitions(root / "metrics"):
        grouped.setdefault(definition.metric_id, []).append(definition)

    library: dict[str, list[dict[str, Any]]] = {}
    for metric_id, variants in grouped.items():
        first = variants[0]
        library.setdefault(first.domain, []).append(
            {
                "metric_id": metric_id,
                "title": VENDOR_SUFFIX.sub("", first.title),
                "domain": first.domain,
                "type": first.type,
                "description": first.description,
                "slo_min": first.slo_min,
                "slo": first.slo,
                "weight": first.weight,
                "variants": variants,
                "tools": {v.filename: tool_name(v) for v in variants},
                "measured": any(v.query for v in variants),
            }
        )
    return dict(sorted(library.items()))
