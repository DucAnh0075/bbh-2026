"""Workflows je Fallart (Spec §3.6, §6). Jedes Modul heißt wie seine Fallart (R47)."""
import importlib
from types import ModuleType


def fuer(fallart: str) -> ModuleType:
    """Workflow-Modul der Fallart; gibt es keins, `sonstiges`."""
    name = f"pipeline.workflows.{fallart}"
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as fehler:
        if fehler.name != name:
            raise
        return importlib.import_module("pipeline.workflows.sonstiges")
