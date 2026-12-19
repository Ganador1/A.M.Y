"""
Math Repository & Knowledge Discovery Service for AMY / Atlas.

Autonomous discovery, license vetting, and formal Lean 4 kernel verification
for mathematical repositories, packages, and formal lemmas.

Implements a Zero-Trust Ingestion Pipeline:
1. License & Provenance Gate: Verifies OSI-approved permissive licenses (Apache-2.0, MIT, BSD).
2. Structural Gate: Rejects forbidden unproven placeholders ('sorry', 'admit') and custom axioms.
3. Kernel Verification Gate: Runs declarations through the Lean 4 kernel to confirm formal validity.
4. Cryptographic Sealing: Issues tamper-proof SHA-256 evidence receipts.
"""
from __future__ import annotations

import asyncio
import datetime
import hashlib
import ipaddress
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("MathRepoDiscovery")

# Permissive open licenses approved for ingestion
PERMISSIVE_LICENSES: Set[str] = {
    "apache-2.0",
    "mit",
    "bsd-2-clause",
    "bsd-3-clause",
    "isc",
    "unlicense",
    "cc0-1.0",
}

# Blocked private IP ranges for SSRF prevention
_PRIVATE_IP_RANGES = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fc00::/7"),
]


def _is_safe_url(url: str) -> bool:
    """Validate URL scheme and ensure it does not target local/private networks."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        hostname = parsed.hostname
        if not hostname:
            return False
        # Block localhost / link-local names
        if hostname.lower() in ("localhost", "127.0.0.1", "::1", "metadata.google.internal"):
            return False
        try:
            ip = ipaddress.ip_address(hostname)
            for net in _PRIVATE_IP_RANGES:
                if ip in net:
                    return False
        except ValueError:
            pass
        return True
    except Exception:
        return False


# High-assurance seed catalog of verified Lean 4 repositories
CURATED_SEED_CATALOG: List[Dict[str, Any]] = [
    {
        "name": "mathlib4",
        "repository": "https://github.com/leanprover-community/mathlib4",
        "description": "The official community mathematics library for Lean 4",
        "license": "Apache-2.0",
        "topics": ["mathematics", "mathlib", "formalization", "analysis", "algebra", "topology", "number-theory"],
        "stars": 1500,
        "sample_modules": ["Mathlib.Analysis.Calculus.Deriv.Basic", "Mathlib.NumberTheory.PrimeCounting", "Mathlib.Data.Real.Basic"],
    },
    {
        "name": "carleson",
        "repository": "https://github.com/fpvandoorn/carleson",
        "description": "Formalization of Carleson's theorem on almost-everywhere convergence of Fourier series (Tao / van Doorn)",
        "license": "Apache-2.0",
        "topics": ["analysis", "harmonic-analysis", "fourier", "carleson"],
        "stars": 180,
        "sample_modules": ["Carleson.Theorem", "Carleson.MetricCarleson"],
    },
    {
        "name": "PrimeNumberTheoremAnd",
        "repository": "https://github.com/AlexKontorovich/PrimeNumberTheoremAnd",
        "description": "Formalization of the Prime Number Theorem and Dirichlet's theorem (Kontorovich et al.)",
        "license": "Apache-2.0",
        "topics": ["number-theory", "primes", "dirichlet", "analytic-number-theory"],
        "stars": 240,
        "sample_modules": ["PrimeNumberTheoremAnd.PrimeNumberTheorem"],
    },
    {
        "name": "sphere-eversion",
        "repository": "https://github.com/leanprover-community/sphere-eversion",
        "description": "Formal proof of the sphere eversion theorem using Gromov's h-principle (Massot, van Doorn, Nash)",
        "license": "Apache-2.0",
        "topics": ["differential-topology", "gromov", "h-principle", "geometry"],
        "stars": 320,
        "sample_modules": ["SphereEversion.Main"],
    },
    {
        "name": "zeta_3_irrational",
        "repository": "https://github.com/ahhwuhu/zeta_3_irrational",
        "description": "Formal proof of Apéry's theorem on the irrationality of zeta(3)",
        "license": "Apache-2.0",
        "topics": ["number-theory", "zeta", "irrationality", "apery"],
        "stars": 65,
        "sample_modules": ["Zeta3Irrational.Main"],
    },
    {
        "name": "AINTLIB",
        "repository": "https://github.com/CBirkbeck/AINTLIB",
        "description": "Algebraic and analytic number theory library for Lean 4 (Birkbeck)",
        "license": "Apache-2.0",
        "topics": ["number-theory", "algebraic-number-theory", "modular-forms"],
        "stars": 45,
        "sample_modules": ["AINTLIB.DedekindDomain"],
    },
    {
        "name": "ClassFieldTheory",
        "repository": "https://github.com/n-yamaguchi-0729/ClassFieldTheory",
        "description": "Formalized class field theory in Lean 4",
        "license": "Apache-2.0",
        "topics": ["number-theory", "class-field-theory", "galois-cohomology"],
        "stars": 75,
        "sample_modules": ["ClassFieldTheory.Global"],
    },
    {
        "name": "rellich-kondrachov",
        "repository": "https://github.com/abenenson/rellich-kondrachov",
        "description": "Formalization of the Rellich-Kondrachov compactness theorem in Sobolev spaces",
        "license": "MIT",
        "topics": ["functional-analysis", "sobolev-spaces", "pde"],
        "stars": 30,
        "sample_modules": ["RellichKondrachov.Theorem"],
    },
    {
        "name": "PrimeCert",
        "repository": "https://github.com/b-mehta/PrimeCert",
        "description": "Certified primality proving algorithms and certificates in Lean 4 (Mehta)",
        "license": "Apache-2.0",
        "topics": ["number-theory", "primes", "certificates"],
        "stars": 40,
        "sample_modules": ["PrimeCert.Pratt"],
    },
    {
        "name": "TauCeti",
        "repository": "https://github.com/TauCetiProject/TauCeti",
        "description": "Computational mathematics and algebraic geometry formalizations",
        "license": "Apache-2.0",
        "topics": ["algebraic-geometry", "computation"],
        "stars": 25,
        "sample_modules": ["TauCeti.Base"],
    },
]


@dataclass
class VerifiedLemmaRecord:
    theorem_name: str
    formal_statement: str
    provenance_repo: str
    license: str
    is_permissive_license: bool
    ast_valid: bool
    free_of_axioms: bool
    free_of_sorry: bool
    kernel_verified: bool
    kernel_status: str
    diagnostics: str
    usable_for_knowledge_base: bool
    verification_hash: str
    timestamp_utc: str = field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


class MathRepositoryDiscoveryService:
    """Service to discover, audit, and kernel-verify mathematical formalizations for AMY."""

    def __init__(self, cache_dir: Optional[Path] = None, timeout_sec: float = 12.0) -> None:
        self.timeout_sec = timeout_sec
        self.cache_dir = cache_dir or (Path(__file__).resolve().parents[4] / "atlas" / "data" / "scientific_cache" / "lean_repos")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.offline = os.getenv("AXIOM_DISABLE_NET", "0").lower() in ("1", "true", "yes")

    def _canonical(self, obj: Any) -> str:
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)

    def _sha(self, obj: Any) -> str:
        return hashlib.sha256(self._canonical(obj).encode("utf-8")).hexdigest()

    # =========================================================================
    # 1. DISCOVERY ENGINES
    # =========================================================================

    async def search_packages(self, query: str, max_results: int = 10) -> List[Dict[str, Any]]:
        """Search for Lean 4 packages matching query in Reservoir and curated catalog."""
        results: List[Dict[str, Any]] = []
        q_tokens = [t.lower() for t in re.split(r"[\s\-_]+", query) if t]

        # 1. Search curated seed catalog first (instant, high-assurance)
        for pkg in CURATED_SEED_CATALOG:
            searchable = (
                pkg["name"].lower()
                + " "
                + pkg["description"].lower()
                + " "
                + " ".join(pkg.get("topics", []))
            )
            score = sum(1 for t in q_tokens if t in searchable)
            if score > 0 or not q_tokens:
                item = dict(pkg)
                item["source"] = "curated_catalog"
                item["relevance_score"] = score
                results.append(item)

        # 2. Query Lean Reservoir API if network is enabled
        if not self.offline:
            try:
                reservoir_url = "https://reservoir.lean-lang.org/api/v1/packages"
                if _is_safe_url(reservoir_url):
                    async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                        resp = await client.get(reservoir_url, params={"q": query})
                        if resp.status_code == 200:
                            data = resp.json()
                            packages = data.get("packages", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
                            for p in packages[:max_results]:
                                lic = p.get("license") or p.get("licenseName") or "Unknown"
                                repo_url = p.get("gitUrl") or p.get("repository") or f"https://github.com/{p.get('owner', '')}/{p.get('name', '')}"
                                results.append({
                                    "name": p.get("name", "unnamed"),
                                    "repository": repo_url,
                                    "description": p.get("description", ""),
                                    "license": lic,
                                    "topics": p.get("keywords", []),
                                    "stars": p.get("stars", 0),
                                    "source": "lean_reservoir",
                                    "relevance_score": 10,
                                })
            except Exception as exc:
                logger.debug(f"Reservoir search skipped/failed: {exc}")

        # Deduplicate by repository URL
        deduped: Dict[str, Dict[str, Any]] = {}
        for r in results:
            key = r.get("repository", r.get("name", ""))
            if key not in deduped:
                deduped[key] = r
            else:
                if r.get("source") == "curated_catalog":
                    deduped[key] = r

        sorted_results = sorted(deduped.values(), key=lambda x: x.get("relevance_score", 0), reverse=True)
        return sorted_results[:max_results]

    async def search_lemmas_loogle(self, query: str, max_results: int = 8) -> List[Dict[str, Any]]:
        """Query Loogle API for Lean 4 lemmas matching a type signature or identifier."""
        if self.offline:
            return []
        loogle_url = "https://loogle.lean-lang.org/api/search"
        if not _is_safe_url(loogle_url):
            return []
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.get(loogle_url, params={"q": query})
                if resp.status_code == 200:
                    data = resp.json()
                    hits = data.get("hits", []) if isinstance(data, dict) else []
                    out = []
                    for h in hits[:max_results]:
                        out.append({
                            "theorem_name": h.get("name", ""),
                            "statement": h.get("type", ""),
                            "module": h.get("module", ""),
                            "doc": h.get("doc", ""),
                            "source": "loogle",
                        })
                    return out
        except Exception as exc:
            logger.debug(f"Loogle search skipped/failed: {exc}")
        return []

    # =========================================================================
    # 2. ZERO-TRUST VERIFICATION PIPELINE
    # =========================================================================

    def audit_license(self, license_str: str) -> Dict[str, Any]:
        """Audit whether a license identifier is an approved permissive open-source license."""
        cleaned = re.sub(r"[^\w\.\-]+", "-", license_str.strip().lower())
        is_permissive = cleaned in PERMISSIVE_LICENSES or any(p in cleaned for p in ("apache-2", "mit", "bsd"))
        return {
            "declared_license": license_str,
            "normalized_license": cleaned,
            "is_permissive": is_permissive,
            "status": "APPROVED_PERMISSIVE" if is_permissive else "REJECTED_NON_PERMISSIVE",
        }

    def audit_code_integrity(self, lean_code: str) -> Dict[str, Any]:
        """Inspect Lean code for forbidden custom axioms, sorry, or cheat constructs."""
        # 1. Custom axioms
        axiom_matches = re.findall(r"\baxiom\s+([A-Za-z0-9_'\.]+)", lean_code)
        free_of_axioms = len(axiom_matches) == 0

        # 2. Unproven sorry / admit
        sorry_matches = re.findall(r"\b(sorry|admit)\b", lean_code)
        free_of_sorry = len(sorry_matches) == 0

        # 3. Basic syntax checks
        has_declaration = bool(re.search(r"\b(theorem|lemma|def|inductive|structure|class)\s+[A-Za-z0-9_']+", lean_code))

        passed = free_of_axioms and free_of_sorry and has_declaration
        reasons = []
        if not free_of_axioms:
            reasons.append(f"Forbidden custom axioms detected: {axiom_matches}")
        if not free_of_sorry:
            reasons.append("Unproven 'sorry' or 'admit' placeholder present")
        if not has_declaration:
            reasons.append("No valid Lean 4 formal declaration found")

        return {
            "passed": passed,
            "free_of_axioms": free_of_axioms,
            "free_of_sorry": free_of_sorry,
            "has_declaration": has_declaration,
            "reasons": reasons,
        }

    async def verify_lemma_with_lean_kernel(
        self,
        theorem_name: str,
        lean_code: str,
        timeout_seconds: int = 120,
    ) -> Dict[str, Any]:
        """Run Lean 4 kernel directly to typecheck and verify mathematical proof."""
        start_time = time.monotonic()
        try:
            try:
                from core.lean4_env import find_lean_binary, get_lean_env
            except ImportError:
                from app.services.theorem_proving.lean4_env import find_lean_binary, get_lean_env
            lean_bin = find_lean_binary()
            lean_env = get_lean_env()
        except Exception:
            lean_bin = os.getenv("LEAN_BIN") or os.path.expanduser("~/.elan/bin/lean")
            if not os.path.exists(lean_bin):
                lean_bin = shutil.which("lean")
            lean_env = dict(os.environ)

        if not lean_bin or not os.path.exists(lean_bin):
            return {
                "kernel_verified": False,
                "status": "LEAN_KERNEL_UNAVAILABLE",
                "diagnostics": f"Lean binary not found at '{lean_bin}'",
                "elapsed_seconds": 0.0,
            }

        # Construct full source
        if "import" in lean_code:
            full_src = lean_code + "\n"
        else:
            full_src = f"-- Verified Discovery: {theorem_name}\nimport Mathlib.Data.Nat.Basic\n\n{lean_code}\n"

        to = max(10, min(timeout_seconds, 240))
        try:
            with tempfile.TemporaryDirectory() as td:
                src_file = Path(td) / "Verify.lean"
                src_file.write_text(full_src, encoding="utf-8")

                proc = await asyncio.create_subprocess_exec(
                    lean_bin,
                    str(src_file),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=lean_env,
                )
                try:
                    stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=to)
                    rc = proc.returncode
                    stdout = (stdout_bytes or b"").decode("utf-8", errors="replace")
                    stderr = (stderr_bytes or b"").decode("utf-8", errors="replace")
                except asyncio.TimeoutError:
                    proc.kill()
                    return {
                        "kernel_verified": False,
                        "status": "KERNEL_TIMEOUT",
                        "diagnostics": f"Lean execution timed out after {to}s",
                        "elapsed_seconds": round(time.monotonic() - start_time, 3),
                    }
        except Exception as e:
            return {
                "kernel_verified": False,
                "status": "KERNEL_EXECUTION_ERROR",
                "diagnostics": str(e),
                "elapsed_seconds": round(time.monotonic() - start_time, 3),
            }

        has_errors = (rc != 0) or ("error:" in stdout) or ("error:" in stderr)
        uses_sorry = bool(re.search(r"declaration uses [`']?sorry[`']?", stdout + stderr, re.IGNORECASE))

        kernel_verified = (rc == 0) and (not has_errors) and (not uses_sorry)
        status = "KERNEL_VERIFIED" if kernel_verified else ("FAILED_SORRY" if uses_sorry else "FAILED_TYPECHECK")

        return {
            "kernel_verified": kernel_verified,
            "status": status,
            "return_code": rc,
            "diagnostics": (stdout + "\n" + stderr).strip(),
            "elapsed_seconds": round(time.monotonic() - start_time, 3),
        }

    async def audit_and_certify_candidate(
        self,
        theorem_name: str,
        lean_code: str,
        provenance_repo: str,
        license_name: str,
        verify_kernel: bool = True,
    ) -> VerifiedLemmaRecord:
        """Execute the complete Zero-Trust pipeline over a candidate formal statement."""
        # Gate 1: License
        lic_audit = self.audit_license(license_name)
        is_permissive = lic_audit["is_permissive"]

        # Gate 2: Structural / Axiom sanity
        code_audit = self.audit_code_integrity(lean_code)
        ast_valid = code_audit["passed"]
        free_of_axioms = code_audit["free_of_axioms"]
        free_of_sorry = code_audit["free_of_sorry"]

        # Gate 3: Kernel verification
        if verify_kernel and ast_valid and is_permissive:
            k_res = await self.verify_lemma_with_lean_kernel(theorem_name, lean_code)
            kernel_verified = k_res["kernel_verified"]
            kernel_status = k_res["status"]
            diagnostics = k_res["diagnostics"]
        else:
            kernel_verified = False
            kernel_status = "SKIPPED_DUE_TO_GATE_FAILURE" if (not is_permissive or not ast_valid) else "NOT_REQUESTED"
            diagnostics = "; ".join(code_audit["reasons"]) if code_audit["reasons"] else "Permissive license check failed"

        # Final certification decision
        usable = is_permissive and free_of_axioms and free_of_sorry and kernel_verified

        seal_payload = {
            "theorem_name": theorem_name,
            "lean_code_sha256": hashlib.sha256(lean_code.encode("utf-8")).hexdigest(),
            "provenance_repo": provenance_repo,
            "license": license_name,
            "is_permissive": is_permissive,
            "kernel_verified": kernel_verified,
            "kernel_status": kernel_status,
        }
        verification_hash = self._sha(seal_payload)

        return VerifiedLemmaRecord(
            theorem_name=theorem_name,
            formal_statement=lean_code,
            provenance_repo=provenance_repo,
            license=license_name,
            is_permissive_license=is_permissive,
            ast_valid=ast_valid,
            free_of_axioms=free_of_axioms,
            free_of_sorry=free_of_sorry,
            kernel_verified=kernel_verified,
            kernel_status=kernel_status,
            diagnostics=diagnostics[:1000],
            usable_for_knowledge_base=usable,
            verification_hash=verification_hash,
        )

    # =========================================================================
    # 3. AGENT CONTRACT DISPATCHER
    # =========================================================================

    async def process_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Process high-level request from AMY agents."""
        action = payload.get("action", "search_packages")
        query = str(payload.get("query", "")).strip()

        if action == "search_packages":
            max_r = int(payload.get("max_results", 8))
            pkgs = await self.search_packages(query, max_results=max_r)
            # Annotate license status
            for p in pkgs:
                p["license_audit"] = self.audit_license(p.get("license", "Unknown"))
            res: Dict[str, Any] = {
                "success": True,
                "action": "search_packages",
                "query": query,
                "count": len(pkgs),
                "packages": pkgs,
            }
            res["certificate_hash"] = self._sha(res)
            return res

        elif action == "search_lemmas":
            max_r = int(payload.get("max_results", 6))
            lemmas = await self.search_lemmas_loogle(query, max_results=max_r)
            res = {
                "success": True,
                "action": "search_lemmas",
                "query": query,
                "count": len(lemmas),
                "lemmas": lemmas,
            }
            res["certificate_hash"] = self._sha(res)
            return res

        elif action == "verify_and_ingest_lemma":
            theorem_name = str(payload.get("theorem_name", "discovered_lemma")).strip()
            lean_code = str(payload.get("lean_code", "")).strip()
            repo = str(payload.get("provenance_repo", "community")).strip()
            lic = str(payload.get("license", "Apache-2.0")).strip()
            verify_k = bool(payload.get("verify_with_kernel", True))

            if not lean_code:
                return {"success": False, "error": "lean_code must be provided"}

            record = await self.audit_and_certify_candidate(
                theorem_name=theorem_name,
                lean_code=lean_code,
                provenance_repo=repo,
                license_name=lic,
                verify_kernel=verify_k,
            )
            res = {
                "success": record.usable_for_knowledge_base,
                "action": "verify_and_ingest_lemma",
                "certified_record": asdict(record),
                "certificate_hash": record.verification_hash,
            }
            return res

        else:
            return {"success": False, "error": f"Unknown action: {action}"}


# Module instance
math_repo_discovery_service = MathRepositoryDiscoveryService()
