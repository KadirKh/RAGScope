from __future__ import annotations

import pytest
from app.main import app
from app.persistence import DocumentRepository


@pytest.fixture(autouse=True)
def isolate_application_storage(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep endpoint tests away from the developer's configured data directory."""
    import app.main as main_module

    isolated_data_dir = tmp_path_factory.mktemp("ragscope-storage")
    isolated_database_path = isolated_data_dir / "ragscope.sqlite3"
    isolated_documents_dir = isolated_data_dir / "documents"
    previous_repository = app.state.persistence
    previous_status = app.state.document_status

    monkeypatch.setattr(main_module, "DATA_DIR", isolated_data_dir)
    monkeypatch.setattr(main_module, "DATABASE_PATH", isolated_database_path)
    monkeypatch.setattr(main_module, "DOCUMENTS_DIR", isolated_documents_dir)
    monkeypatch.setattr(
        main_module,
        "EVALUATION_METRICS_PATH",
        isolated_data_dir / "evaluation" / "metrics.json",
    )
    app.state.persistence = DocumentRepository(isolated_database_path)
    app.state.document_status = {}

    assert app.state.persistence.database_path != main_module.SETTINGS.resolved_database_path
    assert isolated_data_dir != main_module.SETTINGS.data_dir

    try:
        yield
    finally:
        app.state.persistence = previous_repository
        app.state.document_status = previous_status
