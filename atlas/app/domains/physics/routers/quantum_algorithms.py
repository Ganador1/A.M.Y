"""
Quantum Algorithms Router
========================

Router FastAPI para el servicio de algoritmos cuánticos híbridos.

Endpoints disponibles:
- POST /qaoa/optimize: Ejecutar optimización QAOA
- POST /vqe/ground-state: Calcular estado fundamental con VQE
- POST /quantum-advantage: Analizar ventaja cuántica
- GET /circuits: Listar circuitos disponibles
- GET /backends: Listar backends cuánticos
- GET /health: Estado del servicio
"""

from fastapi import APIRouter
from pydantic import BaseModel, Field
from typing import Dict, List, Any, Optional, Union, Literal
import math
import json
import time
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from ..quantum.input_contracts import http_pauli_terms
import logging
from datetime import datetime

from ..quantum.quantum_algorithms_service import QuantumAlgorithmsService

logger = logging.getLogger(__name__)

# Crear router
router = APIRouter(prefix="/quantum-algorithms", tags=["Quantum Algorithms"])

# Instancia del servicio
quantum_service = QuantumAlgorithmsService()


# Modelos Pydantic
class QAOARequest(BaseModel):
    """Request para optimización QAOA."""
    problem_type: str = Field(
        ...,
        description="Tipo de problema (max_cut, tsp, portfolio)",
        example="max_cut"
    )
    problem_data: Dict[str, Any] = Field(
        ...,
        description="Datos del problema específico",
        example={
            "graph": [[0, 1, 1], [1, 0, 1], [1, 1, 0]],
            "weights": [1.0, 1.0, 1.0]
        }
    )
    p_layers: int = Field(
        default=2,
        description="Número de capas QAOA",
        ge=1,
        le=10,
        strict=True,
        example=2
    )
    optimizer: str = Field(
        default="COBYLA",
        description="Optimizador clásico",
        example="COBYLA"
    )
    max_iterations: int = Field(
        default=100,
        description="Máximo número de iteraciones",
        ge=10,
        le=1000,
        strict=True,
        example=100
    )
    backend: str = Field(
        default="qasm_simulator",
        description="Backend cuántico",
        example="qasm_simulator"
    )
    shots: int = Field(
        default=1024,
        description="Número de shots",
        ge=100,
        le=10000,
        strict=True,
        example=1024
    )

class VQERequest(BaseModel):
    """Request para cálculo VQE."""
    hamiltonian: Dict[str, Any] = Field(
        ...,
        description="Hamiltoniano del sistema",
        example={
            "pauli_strings": ["ZZ", "XX", "YY"],
            "coefficients": [1.0, 0.5, 0.5]
        }
    )
    ansatz: str = Field(
        default="hardware_efficient",
        description="Tipo de ansatz",
        example="hardware_efficient"
    )
    optimizer: str = Field(
        default="COBYLA",
        description="Optimizador clásico",
        example="COBYLA"
    )
    max_iterations: int = Field(
        default=200,
        description="Máximo número de iteraciones",
        ge=50,
        le=1000,
        strict=True,
        example=200
    )
    backend: str = Field(
        default="qiskit",
        description="Backend cuántico",
        example="qiskit"
    )
    initial_point: Optional[List[float]] = Field(
        default=None,
        description="Punto inicial para optimización",
        example=None
    )

class QuantumAdvantageRequest(BaseModel):
    """Request para análisis de ventaja cuántica."""
    problem_size: int = Field(
        ...,
        description="Tamaño del problema",
        ge=2,
        le=20,
        strict=True,
        example=10
    )
    problem_type: str = Field(
        ...,
        description="Tipo de problema",
        example="optimization"
    )
    classical_methods: List[str] = Field(
        default=["brute_force", "simulated_annealing"],
        description="Métodos clásicos a comparar",
        example=["brute_force", "simulated_annealing"]
    )
    quantum_methods: List[str] = Field(
        default=["qaoa", "vqe"],
        description="Métodos cuánticos a evaluar",
        example=["qaoa", "vqe"]
    )
    metrics: List[str] = Field(
        default=["time", "accuracy", "resources"],
        description="Métricas a evaluar",
        example=["time", "accuracy", "resources"]
    )

class QAOAResponse(BaseModel):
    """Response de optimización QAOA."""
    success: bool = Field(description="Indica si la optimización fue exitosa")
    problem_type: str = Field(description="Tipo de problema resuelto")
    optimal_parameters: List[float] = Field(description="Parámetros óptimos encontrados")
    optimal_value: float = Field(description="Valor óptimo de la función objetivo")
    optimal_solution: List[int] = Field(description="Solución óptima encontrada")
    convergence_data: Dict[str, Any] = Field(description="Datos de convergencia")
    circuit_depth: int = Field(description="Profundidad del circuito")
    execution_time: float = Field(description="Tiempo de ejecución en segundos")
    backend_used: str = Field(description="Backend utilizado")
    shots_used: int = Field(description="Número de shots utilizados")
    error: Optional[str] = Field(default=None, description="Mensaje de error si aplica")

class VQEResponse(BaseModel):
    """Response de cálculo VQE."""
    energy_kind: str = "variational_estimate_not_certified_ground_state"
    success: bool = Field(description="Indica si el cálculo fue exitoso")
    ground_state_energy: float = Field(description="Energía del estado fundamental")
    optimal_parameters: List[float] = Field(description="Parámetros óptimos del ansatz")
    eigenstate: Optional[List[complex]] = Field(description="Vector de estado propio")
    convergence_data: Dict[str, Any] = Field(description="Datos de convergencia")
    hamiltonian_info: Dict[str, Any] = Field(description="Información del Hamiltoniano")
    ansatz_info: Dict[str, Any] = Field(description="Información del ansatz")
    execution_time: float = Field(description="Tiempo de ejecución en segundos")
    backend_used: str = Field(description="Backend utilizado")
    error: Optional[str] = Field(default=None, description="Mensaje de error si aplica")

class QuantumAdvantageResponse(BaseModel):
    """Response de análisis de ventaja cuántica."""
    success: bool = Field(description="Indica si el análisis fue exitoso")
    problem_size: int = Field(description="Tamaño del problema analizado")
    classical_results: Dict[str, Any] = Field(description="Resultados de métodos clásicos")
    quantum_results: Dict[str, Any] = Field(description="Resultados de métodos cuánticos")
    advantage_analysis: Dict[str, Any] = Field(description="Análisis de ventaja cuántica")
    recommendations: List[str] = Field(description="Recomendaciones basadas en el análisis")
    scalability_projection: Dict[str, Any] = Field(description="Proyección de escalabilidad")
    error: Optional[str] = Field(default=None, description="Mensaje de error si aplica")


# Endpoints
class UnavailableResponse(BaseModel):
    success: Literal[False] = False
    status: str = "unavailable"
    capability: str
    code: str
    error: str
    result: None = None
    scientific_result_produced: Literal[False] = False


def unavailable(capability, code, message, status_code=501):
    """An absent computation has no numeric placeholder result."""
    return JSONResponse(status_code=status_code, content={
        "success": False, "status": "unavailable", "capability": capability,
        "code": code, "error": message, "result": None,
        "scientific_result_produced": False})


def backend_metadata():
    return [{"name": name, "available": bool(quantum_service.available and handle is not None)}
            for name, handle in (("qiskit", quantum_service.qiskit_backend),
                                 ("pennylane", quantum_service.pennylane_device))]


@router.post("/qaoa/optimize", response_model=QAOAResponse, responses={501: {"model": UnavailableResponse}})
async def optimize_with_qaoa(request: QAOARequest):
    """The HTTP problem compiler and solution decoder are not implemented."""
    return unavailable("qaoa", "problem_adapter_not_implemented",
                       "QAOA problem_type/problem_data compilation and solution extraction are not implemented")

@router.post("/vqe/ground-state", response_model=VQEResponse, responses={code: {"model": UnavailableResponse} for code in (501, 502, 503)})
async def calculate_ground_state_vqe(request: VQERequest):
    """Adapt the implemented synchronous Qiskit solver without inventing outputs."""
    try:
        terms, n_qubits = http_pauli_terms(request.hamiltonian)
    except ValueError as exc:
        return unavailable("vqe", "invalid_hamiltonian", str(exc), 422)
    # The existing library ignores or substitutes unsupported choices. Do not do
    # that on behalf of an HTTP caller. Other backends remain library-level only.
    if request.backend != "qiskit" or request.ansatz != "hardware_efficient" or request.optimizer not in {"COBYLA", "SPSA", "L_BFGS_B"} or request.initial_point is not None:
        return unavailable("vqe", "unsupported_solver_options",
                           "Supported HTTP VQE: qiskit, hardware_efficient, COBYLA/SPSA/L_BFGS_B, no initial_point")
    if not quantum_service.available or quantum_service.qiskit_backend is None:
        return unavailable("vqe", "backend_unavailable", "The configured Qiskit backend is unavailable", 503)
    started = time.perf_counter()
    try:
        result = await run_in_threadpool(quantum_service.solve_vqe,
            molecular_hamiltonian=terms, num_qubits=n_qubits,
            ansatz_type=request.ansatz, optimizer=request.optimizer,
            max_iterations=request.max_iterations, backend="qiskit")
        if not isinstance(result, dict) or result.get("success") is not True:
            return unavailable("vqe", "solver_failed", "The backend did not produce a successful VQE result", 502)
        energy, params = result.get("ground_state_energy"), result.get("optimal_parameters")
        if type(energy) not in (int, float) or not math.isfinite(energy):
            raise ValueError("Nonfinite or missing variational energy")
        if not isinstance(params, list) or len(params) > 100000 or any(type(v) not in (int, float) or not math.isfinite(v) for v in params):
            raise ValueError("Invalid variational parameters")
        if result.get("backend") != "qiskit":
            raise ValueError("Backend identity mismatch")
        convergence = {key: result[key] for key in ("optimizer_evals", "energy_history") if key in result}
        response = VQEResponse(success=True, ground_state_energy=energy,
            optimal_parameters=params, eigenstate=None, convergence_data=convergence,
            hamiltonian_info={"num_qubits": n_qubits, "terms": terms, "wire_convention": "Qiskit Pauli labels"},
            ansatz_info=result.get("ansatz_info", {}), execution_time=time.perf_counter()-started,
            backend_used="qiskit", error=None)
        # Validate JSON serialization inside the error boundary. No missing
        # eigenstate or convergence data is fabricated to fill the old schema.
        json.dumps(response.model_dump(mode="python"), allow_nan=False)
        payload = response.model_dump(mode="json")
        return JSONResponse(content=payload)
    except Exception as exc:
        logger.warning("VQE backend/output failure: %s", type(exc).__name__)
        return unavailable("vqe", "solver_execution_failed",
                           "VQE execution or output validation failed; no usable result was produced", 502)

@router.post("/quantum-advantage", response_model=QuantumAdvantageResponse, responses={501: {"model": UnavailableResponse}})
async def analyze_quantum_advantage(request: QuantumAdvantageRequest):
    """Complexity heuristics do not implement the requested benchmark campaign."""
    return unavailable("quantum_advantage", "comparison_not_implemented",
                       "Matched classical/quantum benchmark orchestration and uncertainty analysis are not implemented")

@router.get("/circuits", responses={501: {"model": UnavailableResponse}})
async def get_available_circuits():
    """No circuit catalog is implemented by the current service."""
    return unavailable("circuits", "catalog_not_implemented", "No circuit catalog is implemented")

@router.get("/backends")
async def get_quantum_backends():
    """Report configured backend handles, without executing a scientific job."""
    backends = backend_metadata()
    return {"success": True, "backends": backends, "total": len(backends),
            "available_count": sum(item["available"] for item in backends),
            "availability_scope": "configured handles; no backend execution self-test"}

@router.get("/health")
async def health_check():
    """Separate router health, backend availability and unimplemented adapters."""
    backends = backend_metadata()
    available = any(item["available"] for item in backends)
    return {"success": True, "service": "quantum_algorithms", "status": "ok" if quantum_service.available and quantum_service.qiskit_backend is not None else "degraded",
            "backend_available": available, "backends": backends,
            "capabilities": {"qaoa_http": "not_implemented", "vqe_http": "qiskit_adapter",
                             "quantum_advantage_http": "not_implemented", "circuit_catalog": "not_implemented"},
            "vqe_http_available": bool(quantum_service.available and quantum_service.qiskit_backend is not None),
            "backend_self_tested": False, "timestamp": datetime.now().isoformat()}

@router.get("/examples")
async def get_usage_examples():
    """Proporciona ejemplos de uso para los endpoints."""
    return {
        "qaoa_example": {
            "problem_type": "max_cut",
            "problem_data": {
                "graph": [[0, 1, 1], [1, 0, 1], [1, 1, 0]],
                "weights": [1.0, 1.0, 1.0]
            },
            "p_layers": 2,
            "optimizer": "COBYLA",
            "max_iterations": 100
        },
        "vqe_example": {
            "hamiltonian": {
                "pauli_strings": ["ZZ", "XX", "YY"],
                "coefficients": [1.0, 0.5, 0.5]
            },
            "ansatz": "hardware_efficient",
            "optimizer": "COBYLA",
            "max_iterations": 200
        },
        "quantum_advantage_example": {
            "problem_size": 10,
            "problem_type": "optimization",
            "classical_methods": ["brute_force", "simulated_annealing"],
            "quantum_methods": ["qaoa", "vqe"],
            "metrics": ["time", "accuracy", "resources"]
        }
    }