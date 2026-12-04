"""Repository test profile detection and qualified per-repo runtime image builder."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from factory.b0.errors import FactoryError, PathValidationError, SecurityPolicyError
from factory.b0.workspace import validate_relative_path
from factory.b2.policy import SandboxPolicy, qualify_policy

_UNSUPPORTED_MARKERS: tuple[tuple[str, str], ...] = (
    ("package.json", "Node.js / JavaScript"),
    ("go.mod", "Go"),
    ("Cargo.toml", "Rust"),
    ("pom.xml", "Java"),
    ("build.gradle", "Java / Gradle"),
    ("Gemfile", "Ruby"),
    ("composer.json", "PHP"),
)
_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "frontend", "dist", "build"}


@dataclass(frozen=True)
class RepoTestProfile:
    """Resolved execution profile and sandbox contract for a repository."""

    project_subdir: str
    requires_python: str
    has_external_deps: bool
    test_cmd: str
    ac_test_dir: str
    dep_hash: str
    test_workdir: str = "."
    language: str = "python"
    dependency_manager: str = "none"
    lockfile: str | None = None
    install_strategy: str = "none"
    test_framework: str = "pytest"
    test_result_format: str = "junit_xml"
    required_env_vars: tuple[str, ...] = ()
    required_services: tuple[str, ...] = ()
    sandbox_cpus: float = 2.0
    sandbox_memory_mb: int = 2048
    sandbox_pids_limit: int = 128
    sandbox_timeout_s: int = 300
    sandbox_env: tuple[tuple[str, str], ...] = ()
    sandbox_ro_files: tuple[tuple[str, str], ...] = ()


def _parse_python_version(repo_sub: Path, pyproject_data: dict, override: str | None = None) -> str:
    if override is not None:
        cleaned = override.strip()
        if not re.fullmatch(r"\d+\.\d+", cleaned):
            raise FactoryError(f"Invalid requires_python override: {override!r}")
        return cleaned
    py_ver_file = repo_sub / ".python-version"
    if py_ver_file.is_file() and not py_ver_file.is_symlink():
        try:
            raw = py_ver_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            raise FactoryError(f"Invalid .python-version: {exc}") from exc
        m = re.match(r"^(\d+\.\d+)", raw)
        if m:
            return m.group(1)
    req_py = str((pyproject_data.get("project") or {}).get("requires-python", ""))
    m = re.search(r"(\d+\.\d+)", req_py)
    if m:
        return m.group(1)
    return "3.12"


def _discover_python_subdirs(repo_dir: Path) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for base in (".", "backend", "server", "api", "app"):
        if base not in seen:
            seen.add(base)
            ordered.append(base)
    for depth1 in sorted(repo_dir.iterdir()):
        if not depth1.is_dir() or depth1.is_symlink() or depth1.name in _SKIP_DIRS or depth1.name.startswith("."):
            continue
        rel1 = depth1.name
        if rel1 not in seen:
            seen.add(rel1)
            ordered.append(rel1)
        for depth2 in sorted(depth1.iterdir()):
            if not depth2.is_dir() or depth2.is_symlink() or depth2.name in _SKIP_DIRS or depth2.name.startswith("."):
                continue
            rel2 = f"{rel1}/{depth2.name}"
            if rel2 not in seen:
                seen.add(rel2)
                ordered.append(rel2)
    return ordered


def _parse_env_vars(dirs: list[Path]) -> tuple[str, ...]:
    keys: list[str] = []
    seen: set[str] = set()
    for d in dirs:
        env_ex = d / ".env.example"
        if not env_ex.is_file() or env_ex.is_symlink():
            continue
        try:
            text = env_ex.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k = s.split("=", 1)[0].strip()
            if k and k not in seen:
                seen.add(k)
                keys.append(k)
    return tuple(keys)


def _parse_compose_services(dirs: list[Path]) -> tuple[str, ...]:
    services: list[str] = []
    seen: set[str] = set()
    for d in dirs:
        for fname in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
            cf = d / fname
            if not cf.is_file() or cf.is_symlink():
                continue
            try:
                lines = cf.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                continue
            in_services = False
            svc_indent: int | None = None
            for raw in lines:
                stripped = raw.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                indent = len(raw) - len(raw.lstrip(" "))
                if indent == 0:
                    in_services = stripped == "services:"
                    svc_indent = None
                    continue
                if in_services and stripped.endswith(":"):
                    if svc_indent is None:
                        svc_indent = indent
                    if indent == svc_indent:
                        name = stripped[:-1].strip()
                        if name and name not in seen:
                            seen.add(name)
                            services.append(name)
    return tuple(services)


def resolve_repo_profile(
    repo_dir: Path,
    *,
    project_subdir: str | None = None,
    test_cmd: str | None = None,
    requires_python: str | None = None,
) -> RepoTestProfile:
    """Detect Python execution profile, or apply validated explicit overrides."""
    if project_subdir is not None:
        cleaned_sub = project_subdir.strip().strip("/") or "."
        if cleaned_sub != ".":
            try:
                validate_relative_path(cleaned_sub, root=repo_dir)
            except PathValidationError as exc:
                raise FactoryError(f"Invalid project_subdir override: {exc}") from exc
        sub_dir = repo_dir if cleaned_sub == "." else (repo_dir / cleaned_sub)
        if not sub_dir.is_dir():
            raise FactoryError(f"project_subdir does not exist: {cleaned_sub!r}")
        chosen = cleaned_sub
    else:
        chosen = None
        candidates = _discover_python_subdirs(repo_dir)
        # Prefer subdirectories with both tests and Python manifests, then tests, then manifests.
        for require_tests, require_manifest in ((True, True), (True, False), (False, True)):
            for sub in candidates:
                sub_dir = repo_dir if sub == "." else (repo_dir / sub)
                if not sub_dir.is_dir():
                    continue
                has_tests = (sub_dir / "tests").is_dir() or any(sub_dir.glob("test_*.py"))
                has_py_manifest = (
                    (sub_dir / "pyproject.toml").is_file()
                    or (sub_dir / "requirements.txt").is_file()
                    or (sub_dir / "setup.py").is_file()
                )
                if (not require_tests or has_tests) and (not require_manifest or has_py_manifest):
                    chosen = sub
                    break
            if chosen is not None:
                break

    if chosen is None:
        for marker, stack in _UNSUPPORTED_MARKERS:
            if (repo_dir / marker).is_file():
                raise FactoryError(f"Unsupported language/stack: detected {stack} ({marker}); only Python + pytest is supported.")
        raise FactoryError("No Python project or pytest test directory found in repository.")

    sub_dir = repo_dir if chosen == "." else (repo_dir / chosen)
    pyproject_data: dict = {}
    pyproject_path = sub_dir / "pyproject.toml"
    if pyproject_path.is_file() and not pyproject_path.is_symlink():
        try:
            pyproject_data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError) as exc:
            raise FactoryError(f"Invalid pyproject.toml in {chosen}: {exc}") from exc

    resolved_python = _parse_python_version(sub_dir, pyproject_data, override=requires_python)
    proj_tbl = pyproject_data.get("project") or {}
    deps = list(proj_tbl.get("dependencies") or [])
    opt_deps = proj_tbl.get("optional-dependencies") or {}
    dep_groups = pyproject_data.get("dependency-groups") or {}
    test_deps: list[str] = []
    for grp_name in ("tests", "test"):
        for item in opt_deps.get(grp_name) or []:
            if isinstance(item, str):
                test_deps.append(item)
        for item in dep_groups.get(grp_name) or []:
            if isinstance(item, str):
                test_deps.append(item)
    req_txt = sub_dir / "requirements.txt"
    req_text = ""
    if req_txt.is_file() and not req_txt.is_symlink():
        try:
            req_text = req_txt.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise FactoryError(f"Invalid requirements.txt in {chosen}: {exc}") from exc

    has_poetry = (sub_dir / "poetry.lock").is_file() or bool((pyproject_data.get("tool") or {}).get("poetry"))
    has_pipenv = (sub_dir / "Pipfile.lock").is_file() or (sub_dir / "Pipfile").is_file()
    if (has_poetry or has_pipenv) and not deps and not req_text.strip():
        raise FactoryError(
            "Unsupported Python dependency manager: Poetry/Pipenv detected without [project.dependencies] or requirements.txt."
        )

    has_external_deps = bool(deps) or bool(test_deps) or bool(req_text.strip())
    lockfile: str | None = None
    for lf in ("uv.lock", "poetry.lock", "Pipfile.lock", "requirements.txt"):
        if (sub_dir / lf).is_file() and not (sub_dir / lf).is_symlink():
            lockfile = lf if chosen == "." else f"{chosen}/{lf}"
            break

    if (sub_dir / "uv.lock").is_file():
        dep_manager = "uv"
    elif has_poetry:
        dep_manager = "poetry"
    elif has_external_deps:
        dep_manager = "pip"
    else:
        dep_manager = "none"

    if req_text.strip():
        install_strategy = "pip_requirements"
    elif deps:
        install_strategy = "pyproject_deps"
    else:
        install_strategy = "none"

    if test_cmd is not None:
        cleaned_cmd = test_cmd.strip()
        if not cleaned_cmd or any(ch in cleaned_cmd for ch in ("\n", "\r", "\x00")):
            raise FactoryError("Invalid test_cmd override: must be a non-empty single-line command.")
        effective_test_cmd = cleaned_cmd
    else:
        pytest_base = 'PYTHONPATH=src:. pytest -o addopts="" -q -p no:cacheprovider --junitxml=/tmp/out/junit.xml'
        effective_test_cmd = pytest_base if chosen == "." else f"cd {chosen} && {pytest_base}"

    hasher = hashlib.sha256()
    hasher.update(resolved_python.encode("utf-8"))
    for fname in ("pyproject.toml", "requirements.txt", "requirements-test.txt", "uv.lock"):
        fpath = sub_dir / fname
        if fpath.is_file() and not fpath.is_symlink():
            hasher.update(fname.encode("utf-8"))
            hasher.update(fpath.read_bytes())
    hasher.update(b"v2-test-deps:")
    for td in sorted(test_deps):
        hasher.update(td.encode("utf-8"))
    dep_hash = hasher.hexdigest()[:12]

    ac_test_dir = "tests" if chosen == "." else f"{chosen}/tests"
    search_dirs = [sub_dir] if sub_dir == repo_dir else [sub_dir, repo_dir]

    sb_cpus = 2.0
    sb_mem = 2048
    sb_pids = 128
    sb_timeout = 300
    sb_env: tuple[tuple[str, str], ...] = ()
    sb_ro: tuple[tuple[str, str], ...] = ()
    ctf_prof = repo_dir / ".ctf" / "profile.json"
    if ctf_prof.is_file() and not ctf_prof.is_symlink():
        try:
            raw_prof = json.loads(ctf_prof.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FactoryError(f"Invalid .ctf/profile.json: {exc}") from exc
        if not isinstance(raw_prof, dict):
            raise FactoryError("Invalid .ctf/profile.json: root must be a JSON object")
        sb_cpus = float(raw_prof.get("sandbox_cpus", sb_cpus))
        sb_mem = int(raw_prof.get("sandbox_memory_mb", sb_mem))
        sb_pids = int(raw_prof.get("sandbox_pids_limit", sb_pids))
        sb_timeout = int(raw_prof.get("sandbox_timeout_s", sb_timeout))
        if sb_cpus > 4.0 or sb_mem > 4096 or sb_pids > 256 or not (1 <= sb_timeout <= 600):
            raise FactoryError("Invalid .ctf/profile.json: resource limits exceed allowed bounds")
        raw_env = raw_prof.get("env") or {}
        raw_ro = raw_prof.get("ro_files") or {}
        if not isinstance(raw_env, dict) or not isinstance(raw_ro, dict):
            raise FactoryError("Invalid .ctf/profile.json: env and ro_files must be objects")
        sb_env = tuple(sorted((str(k), str(v)) for k, v in raw_env.items()))
        sb_ro = tuple(sorted((str(k), str(v)) for k, v in raw_ro.items()))
        try:
            qualify_policy(
                SandboxPolicy(
                    cpus=sb_cpus,
                    memory_mb=sb_mem,
                    pids_limit=sb_pids,
                    env=sb_env,
                    ro_files=sb_ro,
                )
            )
        except SecurityPolicyError as exc:
            raise FactoryError(str(exc)) from exc

    return RepoTestProfile(
        project_subdir=chosen,
        test_workdir=chosen,
        language="python",
        requires_python=resolved_python,
        dependency_manager=dep_manager,
        lockfile=lockfile,
        install_strategy=install_strategy,
        has_external_deps=has_external_deps,
        test_framework="pytest",
        test_cmd=effective_test_cmd,
        ac_test_dir=ac_test_dir,
        test_result_format="junit_xml",
        required_env_vars=_parse_env_vars(search_dirs),
        required_services=_parse_compose_services(search_dirs),
        sandbox_cpus=sb_cpus,
        sandbox_memory_mb=sb_mem,
        sandbox_pids_limit=sb_pids,
        sandbox_timeout_s=sb_timeout,
        sandbox_env=sb_env,
        sandbox_ro_files=sb_ro,
        dep_hash=dep_hash,
    )


_HASH_TOKEN_RE = re.compile(r"^--hash=(sha256|sha384|sha512):[0-9a-fA-F]+$")
_LOCAL_PATH_RE = re.compile(r"^(\.|/|~)|(\.(whl|tar\.gz|tgz|zip))$", re.IGNORECASE)


def _validate_pip_requirement(spec: str) -> str:
    cleaned = spec.strip()
    if (
        not cleaned
        or cleaned.startswith("-")
        or "://" in cleaned
        or cleaned.startswith("git+")
        or _LOCAL_PATH_RE.search(cleaned)
    ):
        raise FactoryError(f"Unsafe or unsupported dependency specifier: {spec!r}")
    if any(ch in cleaned for ch in ("\n", "\r", "\x00")):
        raise FactoryError(f"Invalid dependency specifier: {spec!r}")
    return cleaned


def _validate_requirements_txt(text: str) -> list[str]:
    """Validate logical lines in requirements.txt, rejecting unsafe pip flags, VCS/URLs, and local paths."""
    sanitized: list[str] = []
    buf = ""
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith("\\"):
            buf += stripped[:-1].strip() + " "
            continue
        logical = (buf + stripped).strip()
        buf = ""
        tokens = logical.split()
        pkg_tokens: list[str] = []
        hash_tokens: list[str] = []
        for tok in tokens:
            if _HASH_TOKEN_RE.fullmatch(tok):
                hash_tokens.append(tok)
            elif tok.startswith("-") or "://" in tok or tok.startswith("git+") or _LOCAL_PATH_RE.search(tok):
                raise FactoryError(f"Unsafe or unsupported requirement token: {tok!r}")
            elif hash_tokens:
                raise FactoryError(f"Unexpected token after --hash: {tok!r}")
            else:
                pkg_tokens.append(tok)
        _validate_pip_requirement(" ".join(pkg_tokens))
        sanitized.append(" ".join([*pkg_tokens, *hash_tokens]))
    if buf.strip():
        raise FactoryError("Trailing line continuation in requirements.txt")
    return sanitized


def ensure_qualified_docker_image(repo_dir: Path, profile: RepoTestProfile, timeout_s: int = 300) -> str:
    """Build or reuse an immutable dependency-only Docker image for the pinned repo profile."""
    image_tag = f"ctf-repo-eval:{profile.dep_hash}"
    try:
        inspect_proc = subprocess.run(
            ["docker", "image", "inspect", image_tag],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FactoryError(f"Docker CLI unavailable or timed out ({image_tag}): {type(exc).__name__}") from exc
    if inspect_proc.returncode == 0:
        return image_tag

    sub_dir = repo_dir if profile.project_subdir == "." else (repo_dir / profile.project_subdir)
    req_txt = sub_dir / "requirements.txt"
    pyproject = sub_dir / "pyproject.toml"

    build_dir = Path(tempfile.mkdtemp(prefix=f"ctf-img-{profile.dep_hash}-"))
    try:
        install_lines: list[str] = []
        req_text = ""
        if req_txt.is_file() and not req_txt.is_symlink():
            try:
                req_text = req_txt.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise FactoryError(f"Invalid requirements.txt: {exc}") from exc
        if req_text.strip():
            sanitized_reqs = _validate_requirements_txt(req_text)
            (build_dir / "requirements.txt").write_text("\n".join(sanitized_reqs) + "\n", encoding="utf-8")
            install_lines.append("COPY requirements.txt /tmp/deps/requirements.txt")
            install_lines.append("RUN /opt/venv/bin/pip install --no-cache-dir -r /tmp/deps/requirements.txt")
        elif pyproject.is_file() and not pyproject.is_symlink():
            try:
                data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError) as exc:
                raise FactoryError(f"Invalid pyproject.toml: {exc}") from exc
            proj_tbl = data.get("project") or {}
            raw_deps = list(proj_tbl.get("dependencies") or [])
            opt_deps = proj_tbl.get("optional-dependencies") or {}
            dep_groups = data.get("dependency-groups") or {}
            for grp_name in ("tests", "test"):
                for item in opt_deps.get(grp_name) or []:
                    if isinstance(item, str):
                        raw_deps.append(item)
                for item in dep_groups.get(grp_name) or []:
                    if isinstance(item, str):
                        raw_deps.append(item)
            deps = [_validate_pip_requirement(str(d)) for d in raw_deps]
            if deps:
                (build_dir / "deps.txt").write_text("\n".join(deps) + "\n", encoding="utf-8")
                install_lines.append("COPY deps.txt /tmp/deps/deps.txt")
                install_lines.append("RUN /opt/venv/bin/pip install --no-cache-dir -r /tmp/deps/deps.txt")

        req_test_txt = sub_dir / "requirements-test.txt"
        if req_test_txt.is_file() and not req_test_txt.is_symlink():
            try:
                req_test_text = req_test_txt.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise FactoryError(f"Invalid requirements-test.txt: {exc}") from exc
            if req_test_text.strip():
                sanitized_test_reqs = _validate_requirements_txt(req_test_text)
                (build_dir / "requirements-test.txt").write_text("\n".join(sanitized_test_reqs) + "\n", encoding="utf-8")
                install_lines.append("COPY requirements-test.txt /tmp/deps/requirements-test.txt")
                install_lines.append("RUN /opt/venv/bin/pip install --no-cache-dir -r /tmp/deps/requirements-test.txt")

        dockerfile_lines = [
            f"FROM python:{profile.requires_python}-slim",
            "RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir pytest",
            *install_lines,
            "RUN mkdir -p /workspace /tmp/out /ctf-out && chmod 1777 /workspace /tmp/out /ctf-out",
            'ENV PATH="/opt/venv/bin:$PATH"',
            "WORKDIR /workspace",
        ]
        (build_dir / "Dockerfile").write_text("\n".join(dockerfile_lines) + "\n", encoding="utf-8")

        build_proc = subprocess.run(
            ["docker", "build", "-t", image_tag, str(build_dir)],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if build_proc.returncode != 0:
            err_tail = (build_proc.stderr or build_proc.stdout or "").strip()[-600:]
            raise FactoryError(f"Failed to build qualified runtime image ({image_tag}): {err_tail}")
        return image_tag
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FactoryError(f"Docker build failed or timed out ({image_tag}): {type(exc).__name__}") from exc
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)
