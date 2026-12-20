"""Focused Atlas imports must not initialize unrelated AI models or services."""
import json
from pathlib import Path
import subprocess
import sys
import textwrap


ROOT = Path(__file__).resolve().parents[1]


def test_calculus_package_import_does_not_load_optional_service_instances():
    script = textwrap.dedent('''
        import importlib.abc
        import json
        import sys
        sys.path.insert(0, "atlas")
        attempted = []
        class RejectOptionalService(importlib.abc.MetaPathFinder):
            def find_spec(self, fullname, path=None, target=None):
                if fullname == "app.domains.mathematics.services.arithmetic_service":
                    attempted.append(fullname)
                    raise ImportError("optional service blocked by offline regression")
        sys.meta_path.insert(0, RejectOptionalService())
        from app.domains.mathematics.services.calculus_service import CalculusService
        import app.domains.mathematics.services as services
        print(json.dumps({"attempted": attempted, "class_name": CalculusService.__name__,
                          "facade": type(services.computation).__name__}))
    ''')
    result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    data = json.loads(result.stdout.splitlines()[-1])
    assert data["attempted"] == [], "importing calculus eagerly loaded optional services"
    assert data["class_name"] == "CalculusService"
    assert data["facade"] == "ComputationFacade"


def test_lazy_service_compatibility_exports_and_instance_cache():
    script = textwrap.dedent('''
        import importlib.abc
        import importlib.util
        import json
        import sys
        sys.path.insert(0, "atlas")
        import app.domains.mathematics.services as services
        name = "app.domains.mathematics.services.arithmetic_service"
        class ArithmeticService:
            pass
        class FakeServiceLoader(importlib.abc.Loader):
            def create_module(self, spec):
                return None
            def exec_module(self, module):
                module.ArithmeticService = ArithmeticService
        class FakeServiceFinder(importlib.abc.MetaPathFinder):
            def find_spec(self, fullname, path=None, target=None):
                if fullname == name:
                    return importlib.util.spec_from_loader(fullname, FakeServiceLoader())
        sys.meta_path.insert(0, FakeServiceFinder())
        from app.domains.mathematics.services import ArithmeticService as Exported
        from app.domains.mathematics.services import arithmetic_service
        assert Exported is ArithmeticService
        assert isinstance(arithmetic_service, ArithmeticService)
        assert services.arithmetic_service is arithmetic_service
        print(json.dumps({"exports_preserved": True}))
    ''')
    result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr[-2000:]
    assert json.loads(result.stdout.splitlines()[-1])["exports_preserved"]
