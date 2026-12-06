"""Saves from before logistics was removed still load."""

import io
import pickle

from game.persistency import MigrationUnpickler, RetiredObject


class _Ledger:
    """Stands in for the removed logistics ledger when the save is written."""

    def __init__(self) -> None:
        self.stock = {"Kutaisi": 3}


def test_a_saved_logistics_ledger_unpickles_as_a_retired_object() -> None:
    _Ledger.__module__ = "game.warehouse.state"
    _Ledger.__qualname__ = "WarehouseState"
    import sys
    import types

    module = types.ModuleType("game.warehouse.state")
    setattr(module, "WarehouseState", _Ledger)
    sys.modules["game.warehouse.state"] = module
    try:
        data = pickle.dumps({"warehouse_logistics": _Ledger(), "turn": 4})
    finally:
        del sys.modules["game.warehouse.state"]

    loaded = MigrationUnpickler(io.BytesIO(data)).load()

    assert loaded["turn"] == 4
    assert isinstance(loaded["warehouse_logistics"], RetiredObject)
