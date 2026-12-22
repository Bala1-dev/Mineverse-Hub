#!/usr/bin/env python3
# Copyright 2026 Emmanuel Bala
# SPDX-License-Identifier: Apache-2.0

"""Engine-free policy checks for the Mineverse Open Core public repository.

These checks enforce the invariants this repository already declares in
README.md, Docs/API_STABILITY.md and OPEN_CORE_SCOPE.md. They deliberately
require no Unreal Engine installation: they validate source hygiene, the
open-core boundary and documentation/descriptor consistency only. Real UE 5.6
compilation remains an external validation step (see Docs/ExternalValidation.md).

Usage:
    python3 Tools/check_open_core_policy.py [--repo-root PATH]

Exit code 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SPDX_LINE = "SPDX-License-Identifier: Apache-2.0"
SPDX_SCAN_LINES = 5
SOURCE_SUFFIXES = {".h", ".cpp", ".cs"}

PLUGIN_DIR = Path("MineverseOpenCore")
PUBLIC_DIR = PLUGIN_DIR / "Source" / "MineverseOpenCore" / "Public"
BUILD_CS = PLUGIN_DIR / "Source" / "MineverseOpenCore" / "MineverseOpenCore.Build.cs"
UPLUGIN = PLUGIN_DIR / "MineverseOpenCore.uplugin"
SELF_CONTAINMENT_DIR = (
    Path("Examples")
    / "ConsumerCompileTest"
    / "Source"
    / "MineverseOpenCoreConsumerTest"
    / "Private"
    / "HeaderSelfContainment"
)
API_STABILITY = Path("Docs") / "API_STABILITY.md"
CHANGELOG = Path("CHANGELOG.md")

# Binary content and private configuration must never land in the public repo.
FORBIDDEN_SUFFIXES = {".uasset", ".umap", ".pak", ".ubulk", ".uexp"}
FORBIDDEN_NAMES = {".env", "credentials.json", "secrets.json", "DefaultEngine.ini"}


class Report:
    """Collects failures so one run reports every problem, not just the first."""

    def __init__(self) -> None:
        self.failures: list[str] = []
        self.checks_run = 0

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks_run += 1
        if ok:
            print(f"  ok    {name}")
        else:
            print(f"  FAIL  {name}")
            if detail:
                for line in detail.rstrip().splitlines():
                    print(f"          {line}")
            self.failures.append(name)
        return ok


def tracked_files(root: Path) -> list[Path]:
    """Repository files, excluding .git. Paths are relative to the root."""
    return sorted(
        p.relative_to(root)
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.parts
    )


def check_spdx(root: Path, files: list[Path], report: Report) -> None:
    missing = []
    for rel in files:
        if rel.suffix not in SOURCE_SUFFIXES:
            continue
        head = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        if not any(SPDX_LINE in line for line in head[:SPDX_SCAN_LINES]):
            missing.append(str(rel))
    report.check(
        "every .h/.cpp/.cs carries the Apache-2.0 SPDX header",
        not missing,
        "missing SPDX header:\n" + "\n".join(missing),
    )


def check_header_test_parity(root: Path, report: Report) -> None:
    public_dir = root / PUBLIC_DIR
    test_dir = root / SELF_CONTAINMENT_DIR
    if not public_dir.is_dir() or not test_dir.is_dir():
        report.check(
            "public header and self-containment directories exist",
            False,
            f"expected {PUBLIC_DIR} and {SELF_CONTAINMENT_DIR}",
        )
        return

    headers = {p.stem for p in public_dir.glob("*.h")}
    tests = {
        p.name[: -len("SelfContainment.cpp")]
        for p in test_dir.glob("*SelfContainment.cpp")
    }

    untested = sorted(headers - tests)
    report.check(
        "every public header has a self-containment test",
        not untested,
        "no *SelfContainment.cpp for:\n" + "\n".join(untested),
    )

    orphaned = sorted(tests - headers)
    report.check(
        "every self-containment test maps to a public header",
        not orphaned,
        "test exists but header does not:\n" + "\n".join(orphaned),
    )


def declared_dependencies(root: Path) -> set[str] | None:
    """Module dependencies declared in Docs/API_STABILITY.md."""
    path = root / API_STABILITY
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if "module dependencies are" in line:
            found: set[str] = set()
            for follow in lines[index + 1 :]:
                stripped = follow.strip()
                if not stripped:
                    if found:
                        break
                    continue
                match = re.fullmatch(r"-\s+`([A-Za-z0-9_]+)`", stripped)
                if not match:
                    break
                found.add(match.group(1))
            return found or None
    return None


def build_cs_dependencies(root: Path) -> set[str] | None:
    """Modules passed to PublicDependencyModuleNames.AddRange in Build.cs."""
    path = root / BUILD_CS
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    match = re.search(
        r"PublicDependencyModuleNames\s*\.\s*AddRange\s*\((.*?)\)\s*;",
        text,
        re.DOTALL,
    )
    if not match:
        return None
    return set(re.findall(r'"([A-Za-z0-9_]+)"', match.group(1)))


def check_dependency_freeze(root: Path, report: Report) -> None:
    declared = declared_dependencies(root)
    actual = build_cs_dependencies(root)

    if declared is None:
        report.check(
            "Docs/API_STABILITY.md declares the frozen dependency set",
            False,
            "could not parse a '- `Module`' list after 'module dependencies are'",
        )
        return
    if actual is None:
        report.check(
            "Build.cs declares PublicDependencyModuleNames",
            False,
            f"could not parse an AddRange block in {BUILD_CS}",
        )
        return

    detail = ""
    if declared != actual:
        added = sorted(actual - declared)
        removed = sorted(declared - actual)
        if added:
            detail += f"in Build.cs but not frozen in the policy: {', '.join(added)}\n"
        if removed:
            detail += f"frozen in the policy but absent from Build.cs: {', '.join(removed)}\n"
        detail += (
            "the v0.1.x line forbids expanding module dependencies; update "
            "Docs/API_STABILITY.md only as part of a v0.2.0 review"
        )
    report.check(
        "Build.cs dependencies match the frozen set in Docs/API_STABILITY.md",
        declared == actual,
        detail,
    )


def latest_released_version(root: Path) -> str | None:
    path = root / CHANGELOG
    if not path.is_file():
        return None
    match = re.search(r"^##\s+v(\d+\.\d+\.\d+)", path.read_text(encoding="utf-8"), re.M)
    return match.group(1) if match else None


def check_plugin_descriptor(root: Path, report: Report) -> None:
    path = root / UPLUGIN
    if not path.is_file():
        report.check("plugin descriptor exists", False, f"missing {UPLUGIN}")
        return

    try:
        descriptor = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        report.check("plugin descriptor is valid JSON", False, str(exc))
        return
    report.check("plugin descriptor is valid JSON", True)

    report.check(
        "plugin declares CanContainContent false",
        descriptor.get("CanContainContent") is False,
        "the public open-core plugin must ship no content assets; "
        f"found CanContainContent={descriptor.get('CanContainContent')!r}",
    )

    modules = descriptor.get("Modules") or []
    names = [m.get("Name") for m in modules]
    report.check(
        "plugin declares exactly the MineverseOpenCore runtime module",
        names == ["MineverseOpenCore"]
        and modules[0].get("Type") == "Runtime",
        f"found modules={names!r}; module identity is part of the frozen v0.1 API",
    )

    released = latest_released_version(root)
    version_name = descriptor.get("VersionName")
    if released is None:
        report.check(
            "CHANGELOG.md records a released version",
            False,
            "no '## vX.Y.Z' heading found",
        )
    else:
        report.check(
            "plugin VersionName matches the latest CHANGELOG release",
            version_name == released,
            f"VersionName={version_name!r} but CHANGELOG latest release is v{released}",
        )


def check_no_restricted_files(root: Path, files: list[Path], report: Report) -> None:
    offenders = [
        str(rel)
        for rel in files
        if rel.suffix.lower() in FORBIDDEN_SUFFIXES or rel.name in FORBIDDEN_NAMES
    ]
    report.check(
        "no content assets or private configuration are committed",
        not offenders,
        "restricted files:\n" + "\n".join(offenders),
    )


def check_relative_links(root: Path, files: list[Path], report: Report) -> None:
    """Relative markdown links must resolve to something in the repository."""
    pattern = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    broken = []
    for rel in files:
        if rel.suffix != ".md":
            continue
        text = (root / rel).read_text(encoding="utf-8", errors="replace")
        for target in pattern.findall(text):
            target = target.strip()
            if not target or target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            path_part = target.split("#", 1)[0].split("?", 1)[0]
            if not path_part:
                continue
            if not (root / rel.parent / path_part).resolve().exists():
                broken.append(f"{rel}: {target}")
    report.check(
        "relative markdown links resolve",
        not broken,
        "broken links:\n" + "\n".join(broken),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        default=Path(__file__).resolve().parent.parent,
        type=Path,
        help="repository root (defaults to the parent of Tools/)",
    )
    args = parser.parse_args()
    root = args.repo_root.resolve()

    print(f"Mineverse Open Core policy checks ({root})")
    files = tracked_files(root)
    report = Report()

    print("\nSource hygiene")
    check_spdx(root, files, report)
    check_no_restricted_files(root, files, report)

    print("\nPublic API surface")
    check_header_test_parity(root, report)
    check_dependency_freeze(root, report)

    print("\nDescriptor and documentation consistency")
    check_plugin_descriptor(root, report)
    check_relative_links(root, files, report)

    print()
    if report.failures:
        print(f"{len(report.failures)} of {report.checks_run} checks failed:")
        for name in report.failures:
            print(f"  - {name}")
        return 1
    print(f"all {report.checks_run} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
