import shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.app import memory_intelligence as mem   # noqa: E402
from backend.app.config import settings               # noqa: E402
from backend.app.database import get_projects        # noqa: E402


def _project(name):
    return next(p for p in get_projects() if p["name"] == name)


def test_embedding_is_normalised():
    assert abs((mem.embed("cache redis session") ** 2).sum() - 1) < 1e-4


def test_authsphere_redis_question_finds_cache_evidence():
    settings.llm_provider = "none"
    res = mem.retrieve_project_context(_project("AuthSphere Test")["id"], "Why was Redis caching added to UserService?")
    paths = [s["path"] for s in res["sources"]]
    assert res["mode"] == "retrieval_only" and any("cache" in p or "ARCHITECTURE" in p or "user_service" in p for p in paths)


def test_unrelated_question_does_not_invent_sources():
    settings.llm_provider = "none"
    res = mem.retrieve_project_context(_project("AuthSphere Test")["id"], "zzqx wwvv")
    assert res["sources"] == []


def test_llm_down_falls_back_gracefully():
    settings.llm_provider, settings.llm_base_url = "local", "http://127.0.0.1:9/v1"
    res = mem.retrieve_project_context(_project("AuthSphere Test")["id"], "how does login verify passwords in auth.py")
    assert res["mode"] == "retrieval_only" and "auth.py" in res["answer"]


def test_changed_files_accepts_real_dict_rows_and_legacy_strings():
    from backend.app.database import changed_paths
    assert changed_paths('[{"path": "a.py", "additions": 1}, "b.py"]') == ["a.py", "b.py"]
    assert changed_paths(None) == [] and changed_paths("not json") == []
