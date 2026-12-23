"""Unit tests for tools/scripts/compare_api_breakage.py pure helpers."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPOSITORY_ROOT / "tools" / "scripts" / "compare_api_breakage.py"


@pytest.fixture(scope="module")
def cab():
    spec = importlib.util.spec_from_file_location("compare_api_breakage", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestNormalizeVersion:
    def test_metadata_local_version_unchanged(self, cab):
        assert cab._normalize_version("0.43.5.post30.dev0+g382857f") == (
            "0.43.5.post30.dev0+g382857f"
        )

    def test_wheel_filename_local_version_decoded(self, cab):
        assert cab._normalize_version("0.43.5.post30.dev0_g382857f") == (
            "0.43.5.post30.dev0+g382857f"
        )

    def test_wheel_filename_local_dots_become_underscores(self, cab):
        assert cab._normalize_version("1.0.0_abc_def") == "1.0.0+abc.def"

    def test_release_version_unchanged(self, cab):
        assert cab._normalize_version("0.43.5") == "0.43.5"

    def test_versions_equal_across_encodings(self, cab):
        assert cab._versions_equal(
            "0.43.5.post30.dev0_g382857f",
            "0.43.5.post30.dev0+g382857f",
        )


class TestDownloadReleaseWheelSelection:
    def test_post_release_wheel_is_accepted(self, cab, tmp_path, monkeypatch):
        version = "0.43.5.post1"
        wheel = tmp_path / f"alpaca_py-{version}-py3-none-any.whl"
        wheel.write_bytes(b"")

        def fake_pip(python, *args, verbose=True):
            return None

        monkeypatch.setattr(cab, "_pip", fake_pip)
        selected = cab._download_release_wheel(
            tmp_path / "python", version, tmp_path, verbose=False
        )
        assert selected == wheel

    def test_release_wheel_is_accepted(self, cab, tmp_path, monkeypatch):
        version = "0.43.5"
        wheel = tmp_path / f"alpaca_py-{version}-py3-none-any.whl"
        wheel.write_bytes(b"")

        monkeypatch.setattr(cab, "_pip", lambda *args, **kwargs: None)
        selected = cab._download_release_wheel(
            tmp_path / "python", version, tmp_path, verbose=False
        )
        assert selected == wheel


class TestBuildRefWheel:
    def test_reuses_cached_wheel_without_building(self, cab, tmp_path, monkeypatch):
        sha = "a" * 40
        cache_root = tmp_path / "baseline"
        wheel_dir = cache_root / sha
        wheel_dir.mkdir(parents=True)
        wheel = wheel_dir / "alpaca_py-0.0.0-py3-none-any.whl"
        wheel.write_bytes(b"")

        monkeypatch.setattr(cab.shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(cab, "_resolve_ref", lambda git, ref, verbose=True: sha)

        def fail_run(cmd, **kwargs):
            raise AssertionError(f"should not run commands: {cmd}")

        monkeypatch.setattr(cab, "_run", fail_run)
        selected = cab._build_ref_wheel("master", cache_root, verbose=False)
        assert selected == wheel

    def test_builds_wheel_in_detached_worktree(self, cab, tmp_path, monkeypatch):
        sha = "b" * 40
        cache_root = tmp_path / "baseline"
        calls: list[list[str]] = []

        monkeypatch.setattr(cab.shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(cab, "_resolve_ref", lambda git, ref, verbose=True: sha)

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if len(cmd) > 1 and cmd[1] == "build":
                out_dir = Path(cmd[cmd.index("-o") + 1])
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "alpaca_py-0.0.0-py3-none-any.whl").write_bytes(b"")
            return None

        monkeypatch.setattr(cab, "_run", fake_run)
        selected = cab._build_ref_wheel("master", cache_root, verbose=False)

        assert selected == cache_root / sha / "alpaca_py-0.0.0-py3-none-any.whl"
        # worktree is added detached, used to build, then removed -- in that order.
        add_idx = next(
            i for i, c in enumerate(calls) if c[1] == "worktree" and c[2] == "add"
        )
        build_idx = next(i for i, c in enumerate(calls) if c[1] == "build")
        remove_idx = next(
            i for i, c in enumerate(calls) if c[1] == "worktree" and c[2] == "remove"
        )
        assert add_idx < build_idx < remove_idx
        assert calls[add_idx][3:5] == ["--force", "--detach"]
        assert calls[add_idx][-1] == sha
        assert "--force" in calls[remove_idx]
        assert not any(c[1:3] == ["worktree", "prune"] for c in calls)

    def test_removes_worktree_and_skips_cache_when_build_fails(
        self, cab, tmp_path, monkeypatch
    ):
        sha = "c" * 40
        cache_root = tmp_path / "baseline"
        calls: list[list[str]] = []

        monkeypatch.setattr(cab.shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(cab, "_resolve_ref", lambda git, ref, verbose=True: sha)

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if len(cmd) > 1 and cmd[1] == "build":
                raise cab.ToolError("build failed")

        monkeypatch.setattr(cab, "_run", fake_run)
        with pytest.raises(cab.ToolError, match="build failed"):
            cab._build_ref_wheel("master", cache_root, verbose=False)

        build_idx = next(i for i, c in enumerate(calls) if c[1] == "build")
        remove_idx = next(
            i for i, c in enumerate(calls) if c[1:3] == ["worktree", "remove"]
        )
        assert build_idx < remove_idx
        assert not list((cache_root / sha).glob("*.whl"))

    def test_raises_without_git(self, cab, tmp_path, monkeypatch):
        monkeypatch.setattr(
            cab.shutil, "which", lambda name: None if name == "git" else "/x"
        )
        with pytest.raises(cab.ToolError, match="git is required"):
            cab._build_ref_wheel("master", tmp_path, verbose=False)


class TestCompareEnums:
    def test_removed_member_is_breaking(self, cab):
        old = {
            "enums": {
                "alpaca.trading.OrderSide": {
                    "target": "alpaca.trading.enums.OrderSide",
                    "members": {"BUY": "'buy'", "SELL": "'sell'"},
                }
            }
        }
        new = {
            "enums": {
                "alpaca.trading.OrderSide": {
                    "target": "alpaca.trading.enums.OrderSide",
                    "members": {"BUY": "'buy'"},
                }
            }
        }
        breaking, additive = cab._compare_enums(old, new)
        assert any("SELL removed" in msg for msg, _ in breaking)
        assert additive == []

    def test_value_change_is_breaking(self, cab):
        old = {
            "enums": {
                "alpaca.trading.OrderSide": {
                    "target": "alpaca.trading.enums.OrderSide",
                    "members": {"BUY": "'buy'"},
                }
            }
        }
        new = {
            "enums": {
                "alpaca.trading.OrderSide": {
                    "target": "alpaca.trading.enums.OrderSide",
                    "members": {"BUY": "'BUY'"},
                }
            }
        }
        breaking, _ = cab._compare_enums(old, new)
        assert any("value changed" in msg for msg, _ in breaking)

    def test_added_member_is_additive(self, cab):
        old = {
            "enums": {
                "alpaca.trading.OrderSide": {
                    "target": "alpaca.trading.enums.OrderSide",
                    "members": {"BUY": "'buy'"},
                }
            }
        }
        new = {
            "enums": {
                "alpaca.trading.OrderSide": {
                    "target": "alpaca.trading.enums.OrderSide",
                    "members": {"BUY": "'buy'", "SELL": "'sell'"},
                }
            }
        }
        breaking, additive = cab._compare_enums(old, new)
        assert breaking == []
        assert any("SELL added" in msg for msg, _ in additive)

    def test_target_identity_swap_is_breaking_even_with_same_members(self, cab):
        old = {
            "enums": {
                "alpaca.trading.AccountStatus": {
                    "target": "alpaca.trading.enums.AccountStatus",
                    "members": {"ACTIVE": "'ACTIVE'"},
                }
            }
        }
        new = {
            "enums": {
                "alpaca.trading.AccountStatus": {
                    "target": "alpaca.trading._generated.enums.AccountStatus",
                    "members": {"ACTIVE": "'ACTIVE'"},
                }
            }
        }
        breaking, additive = cab._compare_enums(old, new)
        assert any("target changed" in msg for msg, _ in breaking)
        assert additive == []

    def test_removed_export_is_breaking(self, cab):
        old = {
            "enums": {
                "alpaca.trading.OrderSide": {
                    "target": "alpaca.trading.enums.OrderSide",
                    "members": {"BUY": "'buy'"},
                }
            }
        }
        new = {"enums": {}}
        breaking, _ = cab._compare_enums(old, new)
        assert any("no longer exported" in msg for msg, _ in breaking)


class TestCompareModels:
    def _model(self, target: str, fields: dict) -> dict:
        return {"target": target, "fields": fields}

    def test_removed_field_is_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "id": {
                            "type": "UUID",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                        "symbol": {
                            "type": "str",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "id": {
                            "type": "UUID",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        breaking, additive = cab._compare_models(old, new)
        assert any("symbol removed" in msg for msg, _ in breaking)
        assert additive == []

    def test_optional_field_added_is_additive(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "id": {
                            "type": "UUID",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "id": {
                            "type": "UUID",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                        "note": {
                            "type": "str | None",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        breaking, additive = cab._compare_models(old, new)
        assert breaking == []
        assert any("note added" in msg for msg, _ in additive)

    def test_required_field_added_is_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "id": {
                            "type": "UUID",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "id": {
                            "type": "UUID",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                        "symbol": {
                            "type": "str",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert any("required field symbol added" in msg for msg, _ in breaking)

    def test_requiredness_tightening_is_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "symbol": {
                            "type": "str | None",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "symbol": {
                            "type": "str",
                            "required": True,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert any("became required" in msg for msg, _ in breaking)

    def test_type_change_is_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "qty": {
                            "type": "str | None",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "qty": {
                            "type": "int | None",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert any("type changed" in msg for msg, _ in breaking)

    def test_union_member_reorder_is_not_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "qty": {
                            "type": "Union[str, float, NoneType]",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "qty": {
                            "type": "Union[float, str, NoneType]",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                        },
                    },
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert breaking == []

    def test_left_to_right_union_reorder_is_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "group_role": {
                            "type": "Union[alpaca.trading.enums.OrderGroupRole, str, NoneType]",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                            "union_mode": "left_to_right",
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "group_role": {
                            "type": "Union[str, alpaca.trading.enums.OrderGroupRole, NoneType]",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                            "union_mode": "left_to_right",
                        },
                    },
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert any("group_role type changed" in msg for msg, _ in breaking)

    def test_non_left_to_right_union_reorder_is_not_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "qty": {
                            "type": "Union[str, float, NoneType]",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                            "union_mode": None,
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order",
                    {
                        "qty": {
                            "type": "Union[float, str, NoneType]",
                            "required": False,
                            "validation_aliases": [],
                            "serialization_alias": None,
                            "union_mode": None,
                        },
                    },
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert breaking == []

    def test_validation_alias_change_is_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.Asset": self._model(
                    "alpaca.trading.models.Asset",
                    {
                        "asset_class": {
                            "type": "AssetClass",
                            "required": True,
                            "validation_aliases": ["class"],
                            "serialization_alias": "class",
                        },
                    },
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Asset": self._model(
                    "alpaca.trading.models.Asset",
                    {
                        "asset_class": {
                            "type": "AssetClass",
                            "required": True,
                            "validation_aliases": ["class", "asset_class"],
                            "serialization_alias": "class",
                        },
                    },
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert any("validation_aliases changed" in msg for msg, _ in breaking)

    def test_target_identity_swap_is_breaking(self, cab):
        field = {
            "id": {
                "type": "UUID",
                "required": True,
                "validation_aliases": [],
                "serialization_alias": None,
            }
        }
        old = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading.models.Order", field
                )
            }
        }
        new = {
            "models": {
                "alpaca.trading.Order": self._model(
                    "alpaca.trading._generated.models.Order", field
                )
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert any("target changed" in msg for msg, _ in breaking)


class TestSummarizeAndTopBreaking:
    def test_summarize_counts_ranks(self, cab, tmp_path):
        changes = tmp_path / "changes.json"
        changes.write_text(
            '{"entries": {'
            '"a": {"rank": 60},'
            '"b": {"rank": 0},'
            '"c": {"rank": -1},'
            '"d": {"rank": {"rank": 80}}'
            "}}"
        )
        assert cab._summarize_changes(changes) == (2, 1, 1)

    def test_top_breaking_entries_sorted_by_rank(self, cab, tmp_path):
        changes = tmp_path / "changes.json"
        changes.write_text(
            '{"entries": {'
            '"low": {"rank": 20, "message": "low"},'
            '"high": {"rank": 80, "message": "high"},'
            '"compat": {"rank": 0, "message": "ok"},'
            '"unknown": {"rank": -1, "message": "unk"}'
            "}}"
        )
        top = cab._top_breaking_entries(changes, limit=5)
        assert [e["message"] for e in top] == ["high", "low"]

    def test_top_breaking_entries_limit_none_returns_all(self, cab, tmp_path):
        changes = tmp_path / "changes.json"
        # 3 breakings so a default cap of 20 is irrelevant; assert no slicing when limit=None
        entries = {f"e{i}": {"rank": 10 + i, "message": f"m{i}"} for i in range(3)}
        changes.write_text(json.dumps({"entries": entries}))
        all_breaking = cab._top_breaking_entries(changes, limit=None)
        assert [e["message"] for e in all_breaking] == ["m2", "m1", "m0"]

    def test_top_breaking_entries_default_limit_still_caps(self, cab, tmp_path):
        changes = tmp_path / "changes.json"
        entries = {f"e{i}": {"rank": i + 1, "message": f"m{i:02d}"} for i in range(25)}
        changes.write_text(json.dumps({"entries": entries}))
        top = cab._top_breaking_entries(changes)
        assert len(top) == cab.TOP_BREAKING_LIMIT
        assert top[0]["message"] == "m24"

    def test_optional_parameter_on_method_is_compatible(self, cab, tmp_path):
        changes = tmp_path / "changes.json"
        changes.write_text(
            json.dumps(
                {
                    "entries": {
                        "opt": {
                            "kind": "AddOptionalParameter",
                            "rank": 60,
                            "message": "Add PositionalOrKeyword parameter: page.",
                        },
                        "req": {
                            "kind": "AddRequiredParameter",
                            "rank": 100,
                            "message": "Add required parameter: id.",
                        },
                    }
                }
            )
        )

        assert cab._summarize_changes(changes) == (1, 1, 0)
        assert [e["message"] for e in cab._top_breaking_entries(changes)] == [
            "Add required parameter: id."
        ]
        assert cab._caller_compatible_entries(changes) == [
            {"rank": 60, "message": "Add PositionalOrKeyword parameter: page."}
        ]

    def test_unknown_entries_lists_negative_ranks(self, cab, tmp_path):
        changes = tmp_path / "changes.json"
        changes.write_text(
            '{"entries": {'
            '"a": {"rank": 60, "message": "break"},'
            '"b": {"rank": 0, "message": "ok"},'
            '"c": {"rank": -1, "message": "unk-b"},'
            '"d": {"rank": -2, "message": "unk-a"}'
            "}}"
        )
        unknown = cab._unknown_entries(changes)
        assert [e["message"] for e in unknown] == ["unk-a", "unk-b"]


class TestDumpErrors:
    def test_require_no_dump_errors_raises(self, cab):
        with pytest.raises(cab.ToolError, match="dump import errors"):
            cab._require_no_dump_errors(
                {"errors": {"alpaca.trading.enums": "ImportError: boom"}}
            )

    def test_require_no_dump_errors_ok_when_empty(self, cab):
        cab._require_no_dump_errors({"errors": {}})


class TestSnapshotImportGuards:
    def test_require_snapshot_location_accepts_site_packages_path(self, cab, tmp_path):
        site_packages = tmp_path / "site-packages"
        location = site_packages / "alpaca" / "__init__.py"
        location.parent.mkdir(parents=True)
        location.touch()
        cab._require_snapshot_location(str(location), site_packages)

    def test_require_snapshot_location_rejects_checkout_path(self, cab, tmp_path):
        site_packages = tmp_path / "venv" / "lib" / "site-packages"
        checkout = tmp_path / "src" / "alpaca" / "__init__.py"
        checkout.parent.mkdir(parents=True)
        checkout.touch()
        with pytest.raises(cab.ToolError, match="expected installed package"):
            cab._require_snapshot_location(str(checkout), site_packages)

    def test_require_snapshot_location_rejects_missing_location(self, cab, tmp_path):
        with pytest.raises(cab.ToolError, match="missing import location"):
            cab._require_snapshot_location(None, tmp_path)

    def test_dump_public_api_uses_isolated_mode_and_empty_run_dir(
        self, cab, tmp_path, monkeypatch
    ):
        calls: list[tuple[list[str], dict]] = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))

            class Result:
                stdout = json.dumps(
                    {
                        "version": "1.0.0",
                        "location": str(
                            tmp_path / "site-packages" / "alpaca" / "__init__.py"
                        ),
                        "enums": {},
                        "models": {},
                        "errors": {},
                    }
                )
                stderr = ""
                returncode = 0

            return Result()

        site_packages = tmp_path / "site-packages"
        (site_packages / "alpaca").mkdir(parents=True)
        (site_packages / "alpaca" / "__init__.py").touch()

        monkeypatch.setattr(cab, "_run", fake_run)
        monkeypatch.setattr(
            cab,
            "_venv_site_packages",
            lambda python, verbose=True: site_packages,
        )

        python = tmp_path / "bin" / "python"
        python.parent.mkdir(parents=True)
        workdir = tmp_path / "work"
        workdir.mkdir()
        (workdir / "alpaca").mkdir()

        cab._dump_public_api(
            python,
            tmp_path / "public.json",
            workdir,
            "1.0.0",
            verbose=False,
        )

        assert len(calls) == 1
        cmd, kwargs = calls[0]
        assert cmd[:3] == [str(python), "-I", "-c"]
        assert kwargs["cwd"] == workdir / ".snapshot_run"
        assert "PYTHONPATH" not in kwargs["env"]
        assert "PYTHONSAFEPATH" not in kwargs["env"]


def _callable(annotation):
    return {"returnAnnotation": annotation, "private": False}


def _change_return(function_id, rank=None):
    """One AexPy ``ChangeReturnType`` entry. Omit ``rank`` to leave it unset."""
    entry = {
        "kind": "ChangeReturnType",
        "message": f"Change return type ({function_id}): old => new",
        "old": {"id": function_id},
        "new": {"id": function_id},
    }
    if rank is not None:
        entry["rank"] = rank
    return entry


_ACCOUNT_EXTENDED_MRO = [
    "alpaca.broker.models.accounts.AccountExtended",
    "alpaca.broker.models.accounts.Account",
    "pydantic.main.BaseModel",
    "builtins.object",
]


def _classes(mro):
    """AexPy ``classes`` entry for ``mro[0]``, shaped like ``api.json``."""
    return {mro[0]: {"id": mro[0], "mros": mro}}


class TestNormalizeTypeAnnotation:
    def test_typing_list_matches_builtin_list(self, cab):
        assert cab._normalize_type_annotation(
            "typing.List[int]"
        ) == cab._normalize_type_annotation("list[int]")

    def test_optional_matches_union_with_none(self, cab):
        assert cab._normalize_type_annotation("typing.Optional[str]") == "None | str"
        assert cab._normalize_type_annotation("Optional[str]") == "None | str"
        assert cab._normalize_type_annotation("str | None") == "None | str"
        assert cab._normalize_type_annotation("typing.Union[str, None]") == "None | str"

    def test_union_order_is_ignored(self, cab):
        assert cab._normalize_type_annotation(
            "B | A"
        ) == cab._normalize_type_annotation("A | B")

    def test_dict_any_alias(self, cab):
        assert cab._normalize_type_annotation(
            "typing.Dict[str, typing.Any]"
        ) == cab._normalize_type_annotation("dict[str, Any]")

    def test_nested_union_inside_tuple(self, cab):
        assert (
            cab._normalize_type_annotation("typing.Tuple[str | None, int]")
            == "tuple[None | str, int]"
        )

    def test_unparseable_text_falls_back_to_collapsed_whitespace(self, cab):
        assert cab._normalize_type_annotation("Literal[1]  extra") == "Literal[1] extra"

    def test_object_address_is_ignored(self, cab):
        assert cab._normalize_type_annotation(
            "<function BaseDataSet.dict at 0x10abf8250>"
        ) == cab._normalize_type_annotation(
            "<function BaseDataSet.dict at 0x10b02eda0>"
        )

    def test_class_repr_unwraps_to_qualified_name(self, cab):
        assert (
            cab._normalize_type_annotation("<class 'alpaca.trading.models.Clock'>")
            == "alpaca.trading.models.Clock"
        )
        assert cab._normalize_type_annotation("<class 'int'>") == "int"
        assert cab._normalize_type_annotation("<class 'NoneType'>") == "None"

    def test_class_repr_matches_union_member(self, cab):
        assert cab._normalize_type_annotation(
            "<class 'alpaca.broker.models.accounts.Account'> | None"
        ) == cab._normalize_type_annotation(
            "alpaca.broker.models.accounts.Account | None"
        )

    def test_preserve_union_order_keeps_declaration_order(self, cab):
        assert (
            cab._normalize_type_annotation("B | A", preserve_union_order=True)
            == "B | A"
        )
        assert (
            cab._normalize_type_annotation("A | B", preserve_union_order=True)
            == "A | B"
        )
        assert cab._normalize_type_annotation(
            "B | A", preserve_union_order=True
        ) != cab._normalize_type_annotation("A | B", preserve_union_order=True)

    def test_preserve_union_order_applies_inside_generics(self, cab):
        assert (
            cab._normalize_type_annotation(
                "typing.Tuple[str | int, int]", preserve_union_order=True
            )
            == "tuple[str | int, int]"
        )
        assert (
            cab._normalize_type_annotation(
                "typing.Tuple[int | str, int]", preserve_union_order=True
            )
            == "tuple[int | str, int]"
        )


class TestCompareReturnAnnotations:
    def test_rebalancing_page_returns_are_breaking(self, cab):
        old = {
            "functions": {
                "alpaca.broker.client.BrokerClient.get_all_subscriptions": _callable(
                    "typing.List[alpaca.broker.models.rebalancing.Subscription]"
                    " | typing.List[typing.Dict[str, typing.Any]]"
                ),
                "alpaca.broker.client.BrokerClient.get_all_runs": _callable(
                    "typing.List[alpaca.broker.models.rebalancing.RebalancingRun]"
                    " | typing.List[typing.Dict[str, typing.Any]]"
                ),
            }
        }
        new = {
            "functions": {
                "alpaca.broker.client.BrokerClient.get_all_subscriptions": _callable(
                    "typing.List[alpaca.broker.models.rebalancing.Subscription]"
                    " | alpaca.broker.models.rebalancing.SubscriptionPage"
                    " | typing.Dict[str, typing.Any]"
                ),
                "alpaca.broker.client.BrokerClient.get_all_runs": _callable(
                    "typing.List[alpaca.broker.models.rebalancing.RebalancingRun]"
                    " | alpaca.broker.models.rebalancing.RebalancingRunPage"
                    " | typing.Dict[str, typing.Any]"
                ),
            }
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        messages = [message for message, _ in breaking]
        assert narrowed == []
        assert any(
            "get_all_subscriptions return type changed" in message
            for message in messages
        )
        assert any(
            "get_all_runs return type changed" in message for message in messages
        )
        assert any("SubscriptionPage" in message for message in messages)
        assert any("RebalancingRunPage" in message for message in messages)

    def test_equivalent_spellings_are_not_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_clock"
        old = {"functions": {function_id: _callable("typing.Optional[str]")}}
        new = {"functions": {function_id: _callable("str | None")}}
        assert cab._compare_return_annotations(old, new) == ([], [])

    def test_private_and_newly_annotated_callables_are_ignored(self, cab):
        old = {
            "functions": {
                "alpaca.broker.client.BrokerClient._iterate_over_pages": _callable(
                    "typing.Iterator[int]"
                ),
                "alpaca.broker.client.BrokerClient.create_account": _callable(""),
            }
        }
        new = {
            "functions": {
                "alpaca.broker.client.BrokerClient._iterate_over_pages": _callable(
                    "typing.Iterator[str]"
                ),
                "alpaca.broker.client.BrokerClient.create_account": _callable(
                    "alpaca.broker.models.accounts.Account"
                ),
            }
        }
        assert cab._compare_return_annotations(old, new) == ([], [])

    def test_removed_annotation_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_clock"
        old = {"functions": {function_id: _callable("Clock")}}
        new = {"functions": {function_id: _callable("")}}
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert breaking == [
            (
                "get_clock return type changed: Clock -> <unannotated>",
                [function_id],
            )
        ]

    def test_dropping_none_is_narrowed_not_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_account"
        old = {
            "functions": {
                function_id: _callable(
                    "alpaca.broker.models.accounts.Account"
                    " | typing.Dict[str, typing.Any] | None"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "alpaca.broker.models.accounts.Account | typing.Dict[str, typing.Any]"
                )
            }
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert narrowed == [
            (
                "get_account return type narrowed: "
                "None | alpaca.broker.models.accounts.Account | dict[str, Any] "
                "-> alpaca.broker.models.accounts.Account | dict[str, Any]",
                [function_id],
            )
        ]

    def test_dropping_none_from_class_repr_is_narrowed(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_clock"
        old = {
            "functions": {function_id: _callable("alpaca.broker.models.Clock | None")}
        }
        new = {
            "functions": {
                function_id: _callable("<class 'alpaca.broker.models.Clock'>")
            }
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert narrowed == [
            (
                "get_clock return type narrowed: "
                "None | alpaca.broker.models.Clock -> alpaca.broker.models.Clock",
                [function_id],
            )
        ]

    def test_dropping_list_raw_data_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_all_subscriptions"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.rebalancing.Subscription]"
                    " | typing.List[typing.Dict[str, typing.Any]]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.rebalancing.Subscription]"
                )
            }
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert breaking == [
            (
                "get_all_subscriptions return type changed: "
                "list[alpaca.broker.models.rebalancing.Subscription]"
                " | list[dict[str, Any]]"
                " -> list[alpaca.broker.models.rebalancing.Subscription]",
                [function_id],
            )
        ]

    def test_dropping_none_keeps_list_raw_data_narrowed(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_all_subscriptions"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.rebalancing.Subscription]"
                    " | typing.List[typing.Dict[str, typing.Any]] | None"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.rebalancing.Subscription]"
                    " | typing.List[typing.Dict[str, typing.Any]]"
                )
            }
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert narrowed == [
            (
                "get_all_subscriptions return type narrowed: "
                "None | list[alpaca.broker.models.rebalancing.Subscription]"
                " | list[dict[str, Any]]"
                " -> list[alpaca.broker.models.rebalancing.Subscription]"
                " | list[dict[str, Any]]",
                [function_id],
            )
        ]

    def test_dropping_raw_data_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_account"
        old = {
            "functions": {
                function_id: _callable(
                    "alpaca.broker.models.accounts.Account"
                    " | typing.Dict[str, typing.Any] | None"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable("alpaca.broker.models.accounts.Account | None")
            }
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert breaking == [
            (
                "get_account return type changed: "
                "None | alpaca.broker.models.accounts.Account | dict[str, Any] "
                "-> None | alpaca.broker.models.accounts.Account",
                [function_id],
            )
        ]

    def test_subclass_return_is_narrowed(self, cab):
        get_id = "alpaca.broker.client.BrokerClient.get_account_by_id"
        list_id = "alpaca.broker.client.BrokerClient.list_accounts"
        old = {
            "functions": {
                get_id: _callable(
                    "alpaca.broker.models.accounts.Account"
                    " | typing.Dict[str, typing.Any]"
                ),
                list_id: _callable(
                    "typing.List[alpaca.broker.models.accounts.Account]"
                    " | typing.Dict[str, typing.Any]"
                ),
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                get_id: _callable(
                    "alpaca.broker.models.accounts.AccountExtended"
                    " | typing.Dict[str, typing.Any]"
                ),
                list_id: _callable(
                    "typing.List[alpaca.broker.models.accounts.AccountExtended]"
                    " | typing.Dict[str, typing.Any]"
                ),
            },
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert narrowed == [
            (
                "get_account_by_id return type narrowed: "
                "alpaca.broker.models.accounts.Account | dict[str, Any] "
                "-> alpaca.broker.models.accounts.AccountExtended | dict[str, Any]",
                [get_id],
            ),
            (
                "list_accounts return type narrowed: "
                "dict[str, Any] | list[alpaca.broker.models.accounts.Account] "
                "-> dict[str, Any] | list[alpaca.broker.models.accounts.AccountExtended]",
                [list_id],
            ),
        ]

    def test_superclass_return_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_account_by_id"
        old = {
            "functions": {
                function_id: _callable("alpaca.broker.models.accounts.AccountExtended")
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                function_id: _callable("alpaca.broker.models.accounts.Account")
            },
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert [message for message, _ in breaking] == [
            "get_account_by_id return type changed: "
            "alpaca.broker.models.accounts.AccountExtended "
            "-> alpaca.broker.models.accounts.Account"
        ]

    def test_unrelated_class_return_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.list_accounts"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.accounts.Account]"
                )
            }
        }
        new = {
            "classes": _classes(["alpaca.broker.models.accounts.TradeAccount"]),
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.accounts.TradeAccount]"
                )
            },
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert len(breaking) == 1

    def test_subclass_does_not_hide_dropped_raw_data(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_account_by_id"
        old = {
            "functions": {
                function_id: _callable(
                    "alpaca.broker.models.accounts.Account"
                    " | typing.Dict[str, typing.Any]"
                )
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                function_id: _callable("alpaca.broker.models.accounts.AccountExtended")
            },
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert len(breaking) == 1

    def test_mapping_key_narrowing_is_breaking(self, cab):
        mapping_id = "alpaca.broker.client.BrokerClient.get_by_account"
        dict_id = "alpaca.broker.client.BrokerClient.get_dict_by_account"
        old = {
            "functions": {
                mapping_id: _callable(
                    "typing.Mapping[alpaca.broker.models.accounts.Account, str]"
                ),
                dict_id: _callable(
                    "typing.Dict[alpaca.broker.models.accounts.Account, str]"
                ),
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                mapping_id: _callable(
                    "typing.Mapping["
                    "alpaca.broker.models.accounts.AccountExtended, str]"
                ),
                dict_id: _callable(
                    "typing.Dict[alpaca.broker.models.accounts.AccountExtended, str]"
                ),
            },
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert breaking == [
            (
                "get_by_account return type changed: "
                "collections.abc.Mapping[alpaca.broker.models.accounts.Account, str] "
                "-> collections.abc.Mapping["
                "alpaca.broker.models.accounts.AccountExtended, str]",
                [mapping_id],
            ),
            (
                "get_dict_by_account return type changed: "
                "dict[alpaca.broker.models.accounts.Account, str] "
                "-> dict[alpaca.broker.models.accounts.AccountExtended, str]",
                [dict_id],
            ),
        ]

    def test_mapping_value_narrowing_is_compatible(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_by_account"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Mapping[str, alpaca.broker.models.accounts.Account]"
                )
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                function_id: _callable(
                    "typing.Mapping[str, alpaca.broker.models.accounts.AccountExtended]"
                )
            },
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert narrowed == [
            (
                "get_by_account return type narrowed: "
                "collections.abc.Mapping[str, alpaca.broker.models.accounts.Account] "
                "-> collections.abc.Mapping["
                "str, alpaca.broker.models.accounts.AccountExtended]",
                [function_id],
            )
        ]

    def test_callable_parameters_are_not_covariant(self, cab):
        function_id = "alpaca.data.live.stock.StockDataStream.get_handler"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Callable[[alpaca.broker.models.accounts.Account], None]"
                )
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                function_id: _callable(
                    "typing.Callable"
                    "[[alpaca.broker.models.accounts.AccountExtended], None]"
                )
            },
        }
        breaking, narrowed = cab._compare_return_annotations(old, new)
        assert narrowed == []
        assert len(breaking) == 1

    @pytest.mark.parametrize(
        "old_return, new_return, compatible",
        [
            ("Iterator", "Generator[str, None, None]", True),
            ("Iterator[Any]", "Generator[str, None, None]", True),
            ("Iterator[int | str]", "Generator[str, None, None]", True),
            ("Iterator[int]", "Generator[str, None, None]", False),
            ("Iterator[dict[str, Any] | str]", "Generator[str, None, None]", False),
        ],
    )
    def test_generator_return_replacing_iterator(
        self, cab, old_return, new_return, compatible
    ):
        function_id = "alpaca.broker.client.BrokerClient.get_trade_events"
        old = {"functions": {function_id: _callable(old_return)}}
        new = {"functions": {function_id: _callable(new_return)}}

        breaking, narrowed = cab._compare_return_annotations(old, new)

        assert len(breaking) == (0 if compatible else 1)
        assert len(narrowed) == (1 if compatible else 0)

    @pytest.mark.parametrize("aexpy_compatible", [False, True])
    @pytest.mark.parametrize(
        "raw_origin, new_return, drops_raw_data",
        [
            ("Iterator", "Generator[str, None, None]", True),
            ("Iterator", "Generator[str, None, dict[str, Any]]", True),
            (
                "Iterator",
                "Iterator[str] | Generator[dict[str, Any], None, None]",
                False,
            ),
            ("Iterable", "Generator[str, None, None]", True),
            ("Iterable", "Generator[str, dict[str, Any], dict[str, Any]]", True),
            ("Iterable", "Iterator[str]", True),
            (
                "Iterable",
                "Iterable[dict[str, Any]] | Generator[str, None, None]",
                False,
            ),
        ],
    )
    def test_raw_data_across_iteration_alternatives(
        self, cab, aexpy_compatible, raw_origin, new_return, drops_raw_data
    ):
        function_id = "alpaca.broker.client.BrokerClient.get_trade_events"
        old_return = f"{raw_origin}[dict[str, Any]] | Iterator[str]"
        old = {"functions": {function_id: _callable(old_return)}}
        new = {"functions": {function_id: _callable(new_return)}}
        compatible_ids = {function_id} if aexpy_compatible else set()

        breaking, _ = cab._compare_return_annotations(
            old, new, already_reported=compatible_ids, aexpy_compatible=compatible_ids
        )

        assert bool(breaking) == drops_raw_data

    def test_generator_send_type_is_not_covariant(self, cab):
        function_id = "alpaca.data.live.stock.StockDataStream.stream"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Generator[int, alpaca.broker.models.accounts.Account, None]"
                )
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                function_id: _callable(
                    "typing.Generator"
                    "[int, alpaca.broker.models.accounts.AccountExtended, None]"
                )
            },
        }
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert compatible == []
        assert len(breaking) == 1

    def test_any_return_becoming_concrete_is_narrowed(self, cab):
        function_id = "alpaca.trading.client.TradingClient.get_clock"
        old = {"functions": {function_id: _callable("typing.Any")}}
        new = {"functions": {function_id: _callable("alpaca.trading.models.Clock")}}
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert compatible == [
            (
                "get_clock return type narrowed: Any -> alpaca.trading.models.Clock",
                [function_id],
            )
        ]

    def test_dropping_raw_data_list_inside_iterator_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_runs"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Iterator[typing.List[typing.Dict[str, typing.Any]]"
                    " | typing.List[alpaca.broker.models.rebalancing.RebalancingRun]]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.Iterator"
                    "[typing.List[alpaca.broker.models.rebalancing.RebalancingRun]]"
                )
            }
        }
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert compatible == []
        assert breaking == [
            (
                "get_runs return type changed: collections.abc.Iterator["
                "list[alpaca.broker.models.rebalancing.RebalancingRun]"
                " | list[dict[str, Any]]] -> collections.abc.Iterator["
                "list[alpaca.broker.models.rebalancing.RebalancingRun]]",
                [function_id],
            )
        ]

    def test_dropping_raw_data_inside_list_argument_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_runs"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.List[typing.Dict[str, typing.Any]"
                    " | alpaca.broker.models.rebalancing.RebalancingRun]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.rebalancing.RebalancingRun]"
                )
            }
        }
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert compatible == []
        assert len(breaking) == 1

    def test_dropping_none_inside_iterator_keeps_raw_data_narrowed(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_runs"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Iterator[typing.List[typing.Dict[str, typing.Any]]"
                    " | typing.List[alpaca.broker.models.rebalancing.RebalancingRun]"
                    " | None]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.Iterator[typing.List[typing.Dict[str, typing.Any]]"
                    " | typing.List[alpaca.broker.models.rebalancing.RebalancingRun]]"
                )
            }
        }
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert len(compatible) == 1

    def test_raw_data_value_type_change_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_account_by_id"
        old = {
            "functions": {
                function_id: _callable(
                    "alpaca.broker.models.accounts.Account"
                    " | typing.Dict[str, typing.Any]"
                )
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                function_id: _callable(
                    "alpaca.broker.models.accounts.Account"
                    " | typing.Dict[str, alpaca.broker.models.accounts.Account]"
                )
            },
        }
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert compatible == []
        assert len(breaking) == 1

    def test_none_return_gaining_a_value_is_compatible(self, cab):
        function_id = (
            "alpaca.broker.client.BrokerClient"
            ".exercise_options_position_for_account_by_id"
        )
        old = {"functions": {function_id: _callable("None")}}
        new = {
            "functions": {
                function_id: _callable(
                    "alpaca.broker.models.trading.OptionExerciseResponse"
                    " | typing.Dict[str, typing.Any] | None"
                )
            }
        }
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert breaking == []
        assert compatible == [
            (
                "exercise_options_position_for_account_by_id return type gained "
                "a value: None -> None"
                " | alpaca.broker.models.trading.OptionExerciseResponse"
                " | dict[str, Any]",
                [function_id],
            )
        ]

    def test_none_return_becoming_unannotated_is_breaking(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.cancel_run_by_id"
        old = {"functions": {function_id: _callable("None")}}
        new = {"functions": {function_id: _callable("")}}
        breaking, compatible = cab._compare_return_annotations(old, new)
        assert compatible == []
        assert breaking == [
            (
                "cancel_run_by_id return type changed: None -> <unannotated>",
                [function_id],
            )
        ]

    def test_already_reported_return_type_is_not_duplicated(self, cab):
        function_id = "alpaca.trading.client.TradingClient.get_clock"
        old = {"functions": {function_id: _callable("Clock")}}
        new = {"functions": {function_id: _callable("ExtendedClock")}}
        reported = cab._reported_return_type_ids(
            [
                {
                    "kind": "ChangeReturnType",
                    "message": f"Change return type ({function_id}): Clock => ExtendedClock",
                    "old": {"id": function_id},
                    "new": {"id": function_id},
                }
            ]
        )
        assert function_id in reported
        assert cab._compare_return_annotations(old, new, already_reported=reported) == (
            [],
            [],
        )

    def test_aexpy_compatible_subclass_is_not_duplicated(self, cab):
        """A rank-0 subclass return stays AexPy's finding, not a second one."""
        function_id = "alpaca.broker.client.BrokerClient.get_account_by_id"
        list_id = "alpaca.broker.client.BrokerClient.list_accounts"
        old = {
            "functions": {
                function_id: _callable("alpaca.broker.models.accounts.Account"),
                list_id: _callable(
                    "typing.List[alpaca.broker.models.accounts.Account]"
                ),
            }
        }
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {
                function_id: _callable("alpaca.broker.models.accounts.AccountExtended"),
                list_id: _callable(
                    "typing.List[alpaca.broker.models.accounts.AccountExtended]"
                ),
            },
        }
        entries = [
            _change_return(function_id, rank=0),
            _change_return(list_id, rank=0),
        ]
        reported = cab._reported_return_type_ids(entries)
        assert cab._compare_return_annotations(
            old,
            new,
            already_reported=reported,
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        ) == ([], [])

    def test_aexpy_compatible_dropped_raw_data_is_breaking(self, cab):
        """A rank-0 return that drops RawData still fails the build.

        AexPy ranks ``Model | RawData`` -> ``Model`` compatible because the new
        return is assignable to the old one. ``raw_data=True`` is a client
        constructor argument, so that ranking is not enough.
        """
        account_id = "alpaca.broker.client.BrokerClient.get_account"
        runs_id = "alpaca.broker.client.BrokerClient.get_runs"
        old = {
            "functions": {
                account_id: _callable(
                    "alpaca.broker.models.accounts.Account"
                    " | typing.Dict[str, typing.Any]"
                ),
                runs_id: _callable(
                    "typing.Iterator[typing.List[typing.Dict[str, typing.Any]]"
                    " | typing.List[alpaca.broker.models.rebalancing.RebalancingRun]]"
                ),
            }
        }
        new = {
            "functions": {
                account_id: _callable("alpaca.broker.models.accounts.Account"),
                runs_id: _callable(
                    "typing.Iterator"
                    "[typing.List[alpaca.broker.models.rebalancing.RebalancingRun]]"
                ),
            }
        }
        entries = [
            _change_return(account_id, rank=0),
            _change_return(runs_id, rank=0),
        ]
        breaking, compatible = cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        )
        assert compatible == []
        assert breaking == [
            (
                "get_account return type dropped RawData: "
                "alpaca.broker.models.accounts.Account | dict[str, Any] "
                "-> alpaca.broker.models.accounts.Account",
                [account_id],
            ),
            (
                "get_runs return type dropped RawData: collections.abc.Iterator["
                "list[alpaca.broker.models.rebalancing.RebalancingRun]"
                " | list[dict[str, Any]]] -> collections.abc.Iterator["
                "list[alpaca.broker.models.rebalancing.RebalancingRun]]",
                [runs_id],
            ),
        ]

    def test_aexpy_compatible_dropped_raw_data_in_shared_origin_group(self, cab):
        """Two ``list[...]`` arms on each side still catch a dropped RawData.

        ``list[RebalancingRun | dict[str, Any]] | list[int]`` narrows to
        ``list[RebalancingRun] | list[int]``: both unions put two members in
        the ``list`` group, so a check that only compares a single old/new
        pair per origin would skip the group entirely and miss the dropped
        ``dict[str, Any]`` arm.
        """
        function_id = "alpaca.broker.client.BrokerClient.get_runs"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.rebalancing.RebalancingRun"
                    " | typing.Dict[str, typing.Any]] | typing.List[int]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.List[alpaca.broker.models.rebalancing.RebalancingRun]"
                    " | typing.List[int]"
                )
            }
        }
        entries = [_change_return(function_id, rank=0)]
        breaking, compatible = cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        )
        assert compatible == []
        assert breaking == [
            (
                "get_runs return type dropped RawData: "
                "list[alpaca.broker.models.rebalancing.RebalancingRun"
                " | dict[str, Any]] | list[int] -> "
                "list[alpaca.broker.models.rebalancing.RebalancingRun] | list[int]",
                [function_id],
            )
        ]

    def test_aexpy_compatible_mapping_key_narrowing_is_breaking(self, cab):
        mapping_id = "alpaca.broker.client.BrokerClient.get_by_account"
        nested_id = "alpaca.broker.client.BrokerClient.list_by_account"
        mutable_id = "alpaca.broker.client.BrokerClient.get_mutable_by_account"
        old = {
            "functions": {
                mapping_id: _callable(
                    "typing.Mapping[alpaca.broker.models.accounts.Account, str]"
                ),
                nested_id: _callable(
                    "typing.List[typing.Dict["
                    "alpaca.broker.models.accounts.Account, str]]"
                ),
                mutable_id: _callable(
                    "typing.MutableMapping["
                    "alpaca.broker.models.accounts.Account, str]"
                ),
            }
        }
        new = {
            "functions": {
                mapping_id: _callable(
                    "typing.Mapping["
                    "alpaca.broker.models.accounts.AccountExtended, str]"
                ),
                nested_id: _callable(
                    "typing.List[typing.Dict["
                    "alpaca.broker.models.accounts.AccountExtended, str]]"
                ),
                mutable_id: _callable(
                    "typing.MutableMapping["
                    "alpaca.broker.models.accounts.AccountExtended, str]"
                ),
            }
        }
        entries = [
            _change_return(mapping_id, rank=0),
            _change_return(nested_id, rank=0),
            _change_return(mutable_id, rank=0),
        ]
        breaking, compatible = cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        )
        assert compatible == []
        assert breaking == [
            (
                "get_by_account return type changed a mapping key: "
                "collections.abc.Mapping[alpaca.broker.models.accounts.Account, str] "
                "-> collections.abc.Mapping["
                "alpaca.broker.models.accounts.AccountExtended, str]",
                [mapping_id],
            ),
            (
                "get_mutable_by_account return type changed a mapping key: "
                "collections.abc.MutableMapping["
                "alpaca.broker.models.accounts.Account, str] "
                "-> collections.abc.MutableMapping["
                "alpaca.broker.models.accounts.AccountExtended, str]",
                [mutable_id],
            ),
            (
                "list_by_account return type changed a mapping key: "
                "list[dict[alpaca.broker.models.accounts.Account, str]] "
                "-> list[dict[alpaca.broker.models.accounts.AccountExtended, str]]",
                [nested_id],
            ),
        ]

    @pytest.mark.parametrize(
        "wrapper",
        ["list[{}]", "dict[str, {}]", "typing.Callable[[{}], None]"],
    )
    @pytest.mark.parametrize("keep_compatible_arm", [False, True])
    def test_aexpy_mapping_key_change_with_unrelated_union_arm(
        self, cab, wrapper, keep_compatible_arm
    ):
        function_id = "alpaca.broker.client.BrokerClient.get_by_account"
        old_mapping = wrapper.format("typing.Mapping[Base, str]")
        new_mapping = wrapper.format("typing.Mapping[Sub, str]")
        old_annotation = f"{old_mapping} | {wrapper.format('int')}"
        if keep_compatible_arm:
            old_annotation += f" | {new_mapping}"
        old = {"functions": {function_id: _callable(old_annotation)}}
        new = {"functions": {function_id: _callable(new_mapping)}}
        entries = [_change_return(function_id, rank=0)]

        breaking, compatible = cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        )

        assert compatible == []
        if keep_compatible_arm:
            assert breaking == []
        else:
            assert breaking == [
                (
                    "get_by_account return type changed a mapping key: "
                    f"{cab._normalize_type_annotation(old_annotation)} "
                    f"-> {cab._normalize_type_annotation(new_mapping)}",
                    [function_id],
                )
            ]

    def test_aexpy_mapping_key_matches_object_value_arm(self, cab):
        """An ``object``-valued old union arm accepts the narrowed new value.

        ``Mapping[Base, str] | Mapping[Sub, object]`` -> ``Mapping[Sub, str]``
        fits the second old arm: the key matches and ``object`` accepts any
        narrowed value. The mapping-key veto must not treat ``str`` vs.
        ``object`` as an unrelated mismatch and report a break from the first
        (non-matching) arm instead.
        """
        function_id = "alpaca.broker.client.BrokerClient.get_by_account"
        old_annotation = "typing.Mapping[Base, str] | typing.Mapping[Sub, object]"
        new_annotation = "typing.Mapping[Sub, str]"
        old = {"functions": {function_id: _callable(old_annotation)}}
        new = {"functions": {function_id: _callable(new_annotation)}}
        entries = [_change_return(function_id, rank=0)]

        breaking, compatible = cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        )

        assert breaking == []

    @pytest.mark.parametrize("wrapper", ["{}", "list[{}]"])
    @pytest.mark.parametrize("keep_compatible_arm", [False, True])
    def test_aexpy_mapping_union_with_subclass_value(
        self, cab, wrapper, keep_compatible_arm
    ):
        function_id = "alpaca.broker.client.BrokerClient.get_by_account"
        base, sub = _ACCOUNT_EXTENDED_MRO[1], _ACCOUNT_EXTENDED_MRO[0]
        old_annotation = f"typing.Mapping[{base}, {base}]"
        if keep_compatible_arm:
            old_annotation += f" | typing.Mapping[{sub}, {base}]"
        new_annotation = f"typing.Mapping[{sub}, {sub}]"
        old = {"functions": {function_id: _callable(wrapper.format(old_annotation))}}
        new = {
            "classes": _classes(_ACCOUNT_EXTENDED_MRO),
            "functions": {function_id: _callable(wrapper.format(new_annotation))},
        }
        entries = [_change_return(function_id, rank=0)]

        breaking, compatible = cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        )

        assert compatible == []
        if keep_compatible_arm:
            assert breaking == []
        else:
            assert len(breaking) == 1
            assert breaking[0][1] == [function_id]

    def test_aexpy_compatible_mapping_value_is_not_duplicated(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_by_account"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Mapping[str, alpaca.broker.models.accounts.Account]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.Mapping[str, alpaca.broker.models.accounts.AccountExtended]"
                )
            }
        }
        entries = [_change_return(function_id, rank=0)]
        assert cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        ) == ([], [])

    def test_aexpy_compatible_callable_widening_is_not_overridden(self, cab):
        """Parameter widening is compatible. The key veto must not reject it."""
        function_id = "alpaca.data.live.stock.StockDataStream.get_handler"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Callable"
                    "[[alpaca.broker.models.accounts.AccountExtended], None]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.Callable[[alpaca.broker.models.accounts.Account], None]"
                )
            }
        }
        entries = [_change_return(function_id, rank=0)]
        assert cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        ) == ([], [])

    def test_aexpy_breaking_mapping_key_is_not_duplicated(self, cab):
        function_id = "alpaca.broker.client.BrokerClient.get_by_account"
        old = {
            "functions": {
                function_id: _callable(
                    "typing.Mapping[alpaca.broker.models.accounts.Account, str]"
                )
            }
        }
        new = {
            "functions": {
                function_id: _callable(
                    "typing.Mapping["
                    "alpaca.broker.models.accounts.AccountExtended, str]"
                )
            }
        }
        entries = [_change_return(function_id, rank=60)]
        assert cab._aexpy_compatible_return_ids(entries) == set()
        assert cab._compare_return_annotations(
            old,
            new,
            already_reported=cab._reported_return_type_ids(entries),
            aexpy_compatible=cab._aexpy_compatible_return_ids(entries),
        ) == ([], [])


def _param(kind="POSITIONAL_OR_KEYWORD", required=False, annotation=None):
    param = {"kind": kind, "required": required}
    if annotation is not None:
        param["annotation"] = annotation
    return param


_SET = "alpaca.data.models.bars.BarSet | dict[str, typing.Any]"
_PAGES = "Iterator[alpaca.data.models.bars.BarSet | dict[str, typing.Any]]"
_BARS_ID = "alpaca.data.historical.stock.StockHistoricalDataClient.get_stock_bars"


def _stub(params, returns):
    return {"params": params, "return": returns}


def _bars_old():
    return {
        "params": {"request_params": _param(required=True)},
        "return": _SET,
    }


def _bars_new(stubs, returns=None):
    return {
        "params": {
            "request_params": _param(required=True),
            "handle_pagination": _param(),
        },
        "return": returns or f"{_SET} | {_PAGES}",
        "overloads": stubs,
    }


def _paged_stubs():
    """The three stubs get_stock_bars declares, in declaration order."""
    return [
        _stub(
            {
                "request_params": _param(required=True),
                "handle_pagination": _param(required=True),
            },
            _PAGES,
        ),
        _stub(
            {"request_params": _param(required=True), "handle_pagination": _param()},
            _SET,
        ),
        _stub(
            {"request_params": _param(required=True), "handle_pagination": _param()},
            f"{_SET} | {_PAGES}",
        ),
    ]


def _breaking_finding():
    message = f"get_stock_bars return type changed: {_SET} -> {_SET} | {_PAGES}"
    return [(message, [_BARS_ID])]


class TestOverloadContracts:
    def test_default_call_keeping_old_return_is_not_a_break(self, cab):
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new(_paged_stubs())}}

        still_breaking, kept = cab._apply_overload_contracts(
            _breaking_finding(), old, new
        )

        assert still_breaking == []
        assert [path for _, paths in kept for path in paths] == [_BARS_ID]
        assert "kept for existing calls by @overload" in kept[0][0]

    def test_aexpy_return_entry_kept_by_overload_is_dropped(self, cab):
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new(_paged_stubs())}}
        aexpy_return = {
            "kind": "ChangeReturnType",
            "rank": 50,
            "message": f"Change return type ({_BARS_ID}): {_SET} -> object",
        }
        other = {"kind": "RemoveFunction", "rank": 100, "message": "removed"}

        remaining, kept = cab._apply_overload_contracts_to_entries(
            [aexpy_return, other], old, new
        )

        assert remaining == [other]
        assert [path for _, paths in kept for path in paths] == [_BARS_ID]
        assert cab._summarize_changes(remaining) == (1, 0, 0)

    def test_aexpy_return_entry_without_overload_stays_breaking(self, cab):
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new([])}}
        aexpy_return = {
            "kind": "ChangeReturnType",
            "rank": 50,
            "message": f"Change return type ({_BARS_ID}): {_SET} -> object",
        }

        remaining, kept = cab._apply_overload_contracts_to_entries(
            [aexpy_return], old, new
        )

        assert remaining == [aexpy_return]
        assert kept == []

    def test_stub_requiring_a_new_parameter_is_skipped(self, cab):
        # Only the iterator stub and the wide fallback remain: a baseline call
        # lands on the fallback, whose return type changed.
        stubs = [_paged_stubs()[0], _paged_stubs()[2]]
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new(stubs)}}

        still_breaking, kept = cab._apply_overload_contracts(
            _breaking_finding(), old, new
        )

        assert still_breaking == _breaking_finding()
        assert kept == []

    def test_stub_order_decides_which_return_type_wins(self, cab):
        stubs = list(reversed(_paged_stubs()))
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new(stubs)}}

        still_breaking, kept = cab._apply_overload_contracts(
            _breaking_finding(), old, new
        )

        assert still_breaking == _breaking_finding()
        assert kept == []

    def test_changed_default_return_stays_a_break(self, cab):
        stubs = _paged_stubs()
        stubs[1] = _stub(stubs[1]["params"], "alpaca.data.models.bars.BarSet")
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new(stubs)}}

        still_breaking, kept = cab._apply_overload_contracts(
            _breaking_finding(), old, new
        )

        assert still_breaking == _breaking_finding()
        assert kept == []

    def test_union_order_and_spelling_do_not_matter(self, cab):
        stubs = _paged_stubs()
        stubs[1] = _stub(
            stubs[1]["params"], "dict[str, typing.Any] | alpaca.data.models.bars.BarSet"
        )
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new(stubs)}}

        still_breaking, kept = cab._apply_overload_contracts(
            _breaking_finding(), old, new
        )

        assert still_breaking == []
        assert len(kept) == 1

    def test_callable_without_overloads_stays_a_break(self, cab):
        new_entry = _bars_new([])
        del new_entry["overloads"]
        old = {"callables": {_BARS_ID: _bars_old()}}
        new = {"callables": {_BARS_ID: new_entry}}

        still_breaking, kept = cab._apply_overload_contracts(
            _breaking_finding(), old, new
        )

        assert still_breaking == _breaking_finding()
        assert kept == []

    def test_missing_callable_snapshot_stays_a_break(self, cab):
        still_breaking, kept = cab._apply_overload_contracts(
            _breaking_finding(), {}, {}
        )

        assert still_breaking == _breaking_finding()
        assert kept == []

    def test_only_the_overloaded_ids_of_a_finding_are_dropped(self, cab):
        other_id = "alpaca.data.historical.stock.StockHistoricalDataClient.get_other"
        finding = [("shared message", [_BARS_ID, other_id])]
        old = {"callables": {_BARS_ID: _bars_old(), other_id: _bars_old()}}
        new = {"callables": {_BARS_ID: _bars_new(_paged_stubs())}}

        still_breaking, kept = cab._apply_overload_contracts(finding, old, new)

        assert still_breaking == [("shared message", [other_id])]
        assert [path for _, paths in kept for path in paths] == [_BARS_ID]

    def test_stub_dropping_a_baseline_parameter_does_not_match(self, cab):
        old_entry = {
            "params": {
                "request_params": _param(required=True),
                "feed": _param(),
            },
            "return": _SET,
        }
        stub = _stub({"request_params": _param(required=True)}, _SET)

        assert cab._baseline_overload_return(old_entry, {"overloads": [stub]}) is None

    def test_keyword_only_stub_does_not_match_a_positional_baseline_call(self, cab):
        old_entry = {
            "params": {
                "request_params": _param(required=True),
                "feed": _param(),
            },
            "return": _SET,
        }
        stub = _stub(
            {
                "request_params": _param(required=True),
                "feed": _param("KEYWORD_ONLY"),
            },
            _SET,
        )

        assert cab._baseline_overload_return(old_entry, {"overloads": [stub]}) is None

    def test_baseline_keyword_only_parameter_may_become_positional(self, cab):
        old_entry = {
            "params": {
                "request_params": _param(required=True),
                "feed": _param("KEYWORD_ONLY"),
            },
            "return": _SET,
        }
        stub = _stub({"request_params": _param(required=True), "feed": _param()}, _SET)

        assert cab._baseline_overload_return(old_entry, {"overloads": [stub]}) == _SET

    def test_stub_requiring_a_formerly_optional_parameter_does_not_match(self, cab):
        # Baseline ``f(x=0)``: calls omitting ``x`` cannot match ``f(x)``.
        old_entry = {"params": {"x": _param()}, "return": _SET}
        stub = _stub({"x": _param(required=True)}, _SET)

        assert cab._baseline_overload_return(old_entry, {"overloads": [stub]}) is None

    def test_overload_with_disjoint_parameter_type_does_not_widen_the_return(self, cab):
        # Baseline ``f(x: int = 0) -> int``. ``f(x: str) -> str`` matches no
        # baseline input, so it must not add ``str`` to the return.
        old_entry = {"params": {"x": _param(annotation="int")}, "return": "int"}
        stubs = [
            _stub({"x": _param(required=True, annotation="str")}, "str"),
            _stub({"x": _param(annotation="int")}, "int"),
        ]

        result = cab._baseline_overload_return(old_entry, {"overloads": stubs})

        assert result == "int"

    def test_disjoint_optional_overload_still_counts_for_omitted_argument(self, cab):
        # Baseline ``f(x: int = 0) -> int``. ``f()`` now selects the first stub,
        # ``f(x: str = "") -> str``, so its return must not be dropped.
        old_entry = {"params": {"x": _param(annotation="int")}, "return": "int"}
        stubs = [
            _stub({"x": _param(annotation="str")}, "str"),
            _stub({"x": _param(annotation="int")}, "int"),
        ]

        result = cab._baseline_overload_return(old_entry, {"overloads": stubs})

        assert result is not None
        assert set(cab._split_top_level_union(result)) == {"int", "str"}

    def test_overload_with_overlapping_parameter_type_still_counts(self, cab):
        old_entry = {"params": {"x": _param(annotation="int")}, "return": "int"}
        stubs = [
            _stub({"x": _param(required=True, annotation="float")}, "str"),
            _stub({"x": _param(annotation="int")}, "int"),
        ]

        result = cab._baseline_overload_return(old_entry, {"overloads": stubs})

        assert set(cab._split_top_level_union(result)) == {"int", "str"}

    def test_omitted_argument_falls_through_to_the_wider_overload(self, cab):
        old_id = "pkg.Client.f"
        old = {"callables": {old_id: {"params": {"x": _param()}, "return": _SET}}}
        stubs = [
            _stub({"x": _param(required=True)}, _SET),
            _stub({"x": _param()}, f"{_SET} | {_PAGES}"),
        ]
        new = {
            "callables": {
                old_id: {
                    "params": {"x": _param()},
                    "return": f"{_SET} | {_PAGES}",
                    "overloads": stubs,
                }
            }
        }
        finding = [("f return type changed", [old_id])]

        still_breaking, kept = cab._apply_overload_contracts(finding, old, new)

        assert still_breaking == finding
        assert kept == []

    def test_supplied_argument_overload_still_counts_toward_the_return(self, cab):
        # Baseline ``f(x=0) -> SET``. ``f(1)`` now selects the first stub, so
        # its changed return must not be hidden by the fallback stub.
        old_entry = {"params": {"x": _param()}, "return": _SET}
        stubs = [
            _stub({"x": _param(required=True)}, _PAGES),
            _stub({"x": _param()}, _SET),
        ]

        result = cab._baseline_overload_return(old_entry, {"overloads": stubs})

        assert result is not None
        assert result != cab._normalize_type_annotation(_SET)
        assert set(cab._split_top_level_union(result)) == set(
            cab._split_top_level_union(
                cab._normalize_type_annotation(f"{_PAGES} | {_SET}")
            )
        )

        old_id = "pkg.Client.f"
        old = {"callables": {old_id: {"params": {"x": _param()}, "return": _SET}}}
        new = {
            "callables": {
                old_id: {
                    "params": {"x": _param()},
                    "return": f"{_SET} | {_PAGES}",
                    "overloads": stubs,
                }
            }
        }
        finding = [("f return type changed", [old_id])]

        still_breaking, kept = cab._apply_overload_contracts(finding, old, new)

        assert still_breaking == finding
        assert kept == []

    def test_crypto_style_stubs_with_a_leading_feed_parameter(self, cab):
        crypto_id = (
            "alpaca.data.historical.crypto.CryptoHistoricalDataClient.get_crypto_bars"
        )
        request = _param(required=True)
        old_entry = {
            "params": {"request_params": request, "feed": _param()},
            "return": _SET,
        }
        stubs = [
            _stub(
                {
                    "request_params": request,
                    "feed": _param(required=True),
                    "handle_pagination": _param(required=True),
                },
                _PAGES,
            ),
            _stub(
                {
                    "request_params": request,
                    "feed": _param("KEYWORD_ONLY"),
                    "handle_pagination": _param("KEYWORD_ONLY", required=True),
                },
                _PAGES,
            ),
            _stub(
                {
                    "request_params": request,
                    "feed": _param(),
                    "handle_pagination": _param(),
                },
                _SET,
            ),
        ]
        new_entry = {"params": {}, "return": f"{_SET} | {_PAGES}", "overloads": stubs}
        finding = [("get_crypto_bars return type changed", [crypto_id])]

        still_breaking, kept = cab._apply_overload_contracts(
            finding,
            {"callables": {crypto_id: old_entry}},
            {"callables": {crypto_id: new_entry}},
        )

        assert still_breaking == []
        assert len(kept) == 1


class TestOverloadParameterTypes:
    """Stubs that only accept some of the old inputs must not hide a break."""

    _ID = "pkg.Client.f"

    @staticmethod
    def _typed(annotation, required=True):
        return {
            "kind": "POSITIONAL_OR_KEYWORD",
            "required": required,
            "annotation": annotation,
        }

    def _run(self, cab, stubs, old_param="bool"):
        old = {
            "callables": {
                self._ID: {"params": {"flag": self._typed(old_param)}, "return": _SET}
            }
        }
        new = {
            "callables": {
                self._ID: {
                    "params": {"flag": self._typed(old_param)},
                    "return": f"{_SET} | {_PAGES}",
                    "overloads": stubs,
                }
            }
        }
        finding = [("f return type changed", [self._ID])]
        return cab._apply_overload_contracts(finding, old, new), finding

    def test_narrow_first_stub_does_not_hide_wider_fallback(self, cab):
        stubs = [
            _stub({"flag": self._typed("Literal[True]")}, _SET),
            _stub({"flag": self._typed("bool")}, f"{_SET} | {_PAGES}"),
        ]

        (still_breaking, kept), finding = self._run(cab, stubs)

        assert still_breaking == finding
        assert kept == []

    def test_narrow_stub_without_covering_fallback_stays_a_break(self, cab):
        stubs = [_stub({"flag": self._typed("Literal[True]")}, _SET)]

        (still_breaking, kept), finding = self._run(cab, stubs)

        assert still_breaking == finding
        assert kept == []

    def test_narrow_stubs_all_keeping_the_old_return_are_not_a_break(self, cab):
        stubs = [
            _stub({"flag": self._typed("Literal[True]")}, _SET),
            _stub({"flag": self._typed("bool")}, _SET),
        ]

        (still_breaking, kept), _ = self._run(cab, stubs)

        assert still_breaking == []
        assert len(kept) == 1

    def test_stub_with_wider_parameter_type_covers_the_old_input(self, cab):
        stubs = [_stub({"flag": self._typed("bool | None")}, _SET)]

        (still_breaking, kept), _ = self._run(cab, stubs)

        assert still_breaking == []
        assert len(kept) == 1

    def test_unannotated_old_parameter_needs_an_unannotated_stub(self, cab):
        narrow = [_stub({"flag": self._typed("int")}, _SET)]
        wide = [_stub({"flag": self._typed(None)}, _SET)]

        (still_breaking, _), finding = self._run(cab, narrow, old_param=None)
        assert still_breaking == finding

        (still_breaking, kept), _ = self._run(cab, wide, old_param=None)
        assert still_breaking == []
        assert len(kept) == 1


class TestCallableSnapshotSource:
    """Runs the snapshot source against a throwaway package."""

    @staticmethod
    def _dump(cab, tmp_path):
        import subprocess
        import sys
        import textwrap

        package = tmp_path / "overload_fixture"
        package.mkdir()
        (package / "__init__.py").write_text(textwrap.dedent("""
                from typing import Iterator, List, Literal, Optional, overload

                class Client:
                    @overload
                    def fetch(self, mode: Literal["iter"]) -> Iterator[int]: ...

                    @overload
                    def fetch(self, mode: Optional[Literal["all"]] = None) -> List[int]: ...

                    def fetch(self, mode=None):
                        return []

                    def plain(self, a: int, *, b: Optional[str] = None) -> int | None:
                        return None

                    def _private(self) -> None: ...

                def helper(x: int) -> str:
                    return ""
                """))
        (package / "_implementation.py").write_text(textwrap.dedent("""
                from pydantic import BaseModel

                class Model(BaseModel):
                    __module__ = "overload_fixture.models"

                    def __init__(self, **data):
                        super().__init__(**data)
                """))
        (package / "models.py").write_text(textwrap.dedent("""
                from . import _implementation
                from ._implementation import Model

                __file__ = _implementation.__file__
                """))
        source = cab._PUBLIC_DUMP_SOURCE.format(
            top_module="overload_fixture", package_name="pytest"
        )
        result = subprocess.run(
            [sys.executable, "-c", source],
            cwd=tmp_path,
            env={"PYTHONPATH": str(tmp_path), "PATH": ""},
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)

    def test_records_overload_stubs_in_declaration_order(self, cab, tmp_path):
        callables = self._dump(cab, tmp_path)["callables"]

        fetch = callables["overload_fixture.Client.fetch"]
        assert [stub["return"] for stub in fetch["overloads"]] == [
            "Iterator[int]",
            "list[int]",
        ]
        assert fetch["overloads"][0]["params"]["mode"]["required"] is True
        assert fetch["overloads"][1]["params"]["mode"]["required"] is False

    def test_records_plain_callables_without_overloads(self, cab, tmp_path):
        callables = self._dump(cab, tmp_path)["callables"]

        plain = callables["overload_fixture.Client.plain"]
        assert "overloads" not in plain
        assert plain["return"] == "int | None"
        assert plain["params"]["a"] == {
            "kind": "POSITIONAL_OR_KEYWORD",
            "required": True,
            "annotation": "int",
        }
        assert plain["params"]["b"] == {
            "kind": "KEYWORD_ONLY",
            "required": False,
            "annotation": "str | None",
        }
        assert callables["overload_fixture.helper"]["return"] == "str"
        assert "overload_fixture.Client._private" not in callables

    def test_records_runtime_binding_and_source_for_relocated_constructor(
        self, cab, tmp_path
    ):
        snapshot = self._dump(cab, tmp_path)
        alias = snapshot["callable_aliases"]["overload_fixture.models.Model.__init__"]

        assert alias["module"] == "overload_fixture._implementation"
        assert alias["qualname"] == "Model.__init__"
        assert alias["source"] == snapshot["module_sources"]["overload_fixture.models"]
        assert alias["signature"]["params"]["data"]["kind"] == "VAR_KEYWORD"

    @staticmethod
    def _dump_models(cab, root, field_types):
        """Snapshot a throwaway package with one model per field type."""
        import subprocess
        import sys
        import textwrap

        name = "model_fixture"
        package = root / name
        package.mkdir(parents=True)
        body = "\n".join(
            f"class M{index}(BaseModel):\n    f: {field_type}\n"
            for index, field_type in enumerate(field_types)
        )
        (package / "__init__.py").write_text(textwrap.dedent("""
                from typing import Iterable, Mapping, Optional, Sequence, Union

                from pydantic import BaseModel

                class A(BaseModel): ...

                class B(BaseModel): ...

                """) + body)
        source = cab._PUBLIC_DUMP_SOURCE.format(top_module=name, package_name="pytest")
        result = subprocess.run(
            [sys.executable, "-c", source],
            cwd=root,
            env={"PYTHONPATH": str(root), "PATH": ""},
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("Sequence[A]", "Sequence[Union[A, B]]"),
            ("Iterable[A]", "Iterable[Union[A, B]]"),
            ("Mapping[str, A]", "Mapping[str, Union[A, B]]"),
        ],
    )
    def test_widened_snapshot_container_is_additive(self, cab, tmp_path, old, new):
        # The snapshot writes bare ``Sequence[...]`` names, not hand-written
        # ``collections.abc.*`` ones, so run the real dump on both sides.
        old_snapshot = self._dump_models(cab, tmp_path / "old", [old])
        new_snapshot = self._dump_models(cab, tmp_path / "new", [new])
        old_type = old_snapshot["models"]["model_fixture.M0"]["fields"]["f"]["type"]
        assert old_type.startswith(old.split("[")[0] + "[")
        assert "collections.abc" not in old_type

        def retarget(snapshot):
            model = snapshot["models"]["model_fixture.M0"]
            model["target"] = "alpaca.trading.requests.M"
            return {"models": {"alpaca.trading.requests.M": model}}

        breaking, additive = cab._compare_models(
            retarget(old_snapshot), retarget(new_snapshot)
        )
        assert breaking == []
        assert len(additive) == 1


class TestEnumAliasSnapshotSource:
    @staticmethod
    def _dump_enum(cab, root, body):
        """Snapshot a throwaway package that defines one enum."""
        import subprocess
        import sys

        name = "enum_fixture"
        package = root / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(
            "from enum import Enum\n\n" "class JournalEntryType(str, Enum):\n" + body
        )
        source = cab._PUBLIC_DUMP_SOURCE.format(top_module=name, package_name="pytest")
        result = subprocess.run(
            [sys.executable, "-c", source],
            cwd=root,
            env={"PYTHONPATH": str(root), "PATH": ""},
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(result.stdout)

    CANONICAL = '    CASH = "JNLC"\n    SECURITY = "JNLS"\n'
    DEMOTED = (
        '    JNLC = "JNLC"\n    JNLS = "JNLS"\n'
        '    CASH = "JNLC"\n    SECURITY = "JNLS"\n'
    )
    REMOVE_CASH = {
        "rank": 100,
        "message": "Remove attribute (enum_fixture.JournalEntryType): CASH.",
    }

    def test_dump_records_aliases_with_their_canonical_name(self, cab, tmp_path):
        enum = self._dump_enum(cab, tmp_path, self.DEMOTED)["enums"][
            "enum_fixture.JournalEntryType"
        ]

        assert enum["aliases"] == {"CASH": "JNLC", "SECURITY": "JNLS"}
        # Aliases stay in members, which is what the value comparison reads.
        assert set(enum["members"]) == {"JNLC", "JNLS", "CASH", "SECURITY"}

    def test_dump_records_no_aliases_for_canonical_members(self, cab, tmp_path):
        enum = self._dump_enum(cab, tmp_path, self.CANONICAL)["enums"][
            "enum_fixture.JournalEntryType"
        ]

        assert enum["aliases"] == {}

    def test_demotion_between_real_dumps_stays_breaking(self, cab, tmp_path):
        old = self._dump_enum(cab, tmp_path / "old", self.CANONICAL)
        new = self._dump_enum(cab, tmp_path / "new", self.DEMOTED)

        marked = cab._mark_sdk_compatible_aexpy_entries([self.REMOVE_CASH], old, new)

        assert "_sdk_compatible" not in marked[0]
        assert cab._effective_rank(marked[0]) == 100

    def test_baseline_alias_between_real_dumps_is_compatible(self, cab, tmp_path):
        old = self._dump_enum(cab, tmp_path / "old", self.DEMOTED)
        new = self._dump_enum(cab, tmp_path / "new", self.DEMOTED)

        marked = cab._mark_sdk_compatible_aexpy_entries([self.REMOVE_CASH], old, new)

        assert marked[0]["_sdk_compatible"] is True
        assert cab._effective_rank(marked[0]) == 0

    def test_alias_is_found_through_the_defining_target(self, cab):
        # AexPy names the defining class, not the public re-export path.
        snapshot = {
            "enums": {
                "pkg.enums.E": {
                    "target": "pkg._generated.enums.E",
                    "members": {"A": "1", "B": "1"},
                    "aliases": {"B": "A"},
                }
            }
        }

        assert cab._was_enum_alias(snapshot, "pkg._generated.enums.E", "B")
        assert cab._was_enum_alias(snapshot, "pkg.enums.E", "B")
        assert not cab._was_enum_alias(snapshot, "pkg.enums.E", "A")
        assert not cab._was_enum_alias(snapshot, "pkg.enums.Other", "B")


def _field(type_: str) -> dict:
    return {
        "type": type_,
        "required": True,
        "validation_aliases": [],
        "serialization_alias": None,
    }


class TestMovedClasses:
    OLD = "alpaca.trading.enums.OrderType"
    NEW = "alpaca.trading._generated.enums.OrderType"

    def _enum_snapshots(self, *, new_bases=None, alias_kept=True):
        members = {"MARKET": "'market'"}
        old = {
            "enums": {
                "alpaca.trading.OrderType": {
                    "target": self.OLD,
                    "bases": ["builtins.str", "enum.Enum"],
                    "members": members,
                },
                self.OLD: {
                    "target": self.OLD,
                    "bases": ["builtins.str", "enum.Enum"],
                    "members": members,
                },
            }
        }
        new_enums = {
            "alpaca.trading.OrderType": {
                "target": self.NEW,
                "bases": new_bases or ["builtins.str", "enum.Enum"],
                "members": members,
            }
        }
        if alias_kept:
            new_enums[self.OLD] = dict(new_enums["alpaca.trading.OrderType"])
        return old, {"enums": new_enums}

    def test_enum_moved_behind_a_public_alias_is_not_breaking(self, cab):
        old, new = self._enum_snapshots()
        breaking, _ = cab._compare_enums(old, new)
        assert breaking == []

    def test_enum_move_with_different_bases_is_breaking(self, cab):
        old, new = self._enum_snapshots(new_bases=["enum.Enum"])
        breaking, _ = cab._compare_enums(old, new)
        assert any("target changed" in msg for msg, _ in breaking)

    def test_enum_move_without_old_path_is_breaking(self, cab):
        old, new = self._enum_snapshots(alias_kept=False)
        breaking, _ = cab._compare_enums(old, new)
        assert any("target changed" in msg for msg, _ in breaking)

    def test_moved_enum_in_model_field_is_not_breaking(self, cab):
        old_enums, new_enums = self._enum_snapshots()
        old = {
            **old_enums,
            "models": {
                "alpaca.trading.Order": {
                    "target": "alpaca.trading.models.Order",
                    "fields": {"type": _field(f"Optional[{self.OLD}]")},
                }
            },
        }
        new = {
            **new_enums,
            "models": {
                "alpaca.trading.Order": {
                    "target": "alpaca.trading.models.Order",
                    "fields": {"type": _field(f"Optional[{self.NEW}]")},
                }
            },
        }
        breaking, _ = cab._compare_models(old, new)
        assert breaking == []

    def test_moved_model_in_field_and_return_is_not_breaking(self, cab):
        old_target = "alpaca.trading.models.Order"
        new_target = "alpaca.trading._generated.models.Order"
        function_id = "alpaca.trading.client.TradingClient.get_order_by_id"
        bases = ["pydantic.main.BaseModel"]
        old = {
            "models": {
                "alpaca.trading.Order": {
                    "target": old_target,
                    "bases": bases,
                    "fields": {},
                },
                "alpaca.trading.Holder": {
                    "target": "alpaca.trading.models.Holder",
                    "bases": bases,
                    "fields": {"order": _field(old_target)},
                },
            },
            "functions": {
                function_id: _callable(f"Union[{old_target}, dict[str, Any]]")
            },
        }
        new = {
            "models": {
                "alpaca.trading.Order": {
                    "target": new_target,
                    "bases": bases,
                    "fields": {},
                },
                # The old import path still resolves to the moved class.
                old_target: {"target": new_target, "bases": bases, "fields": {}},
                "alpaca.trading.Holder": {
                    "target": "alpaca.trading.models.Holder",
                    "bases": bases,
                    "fields": {"order": _field(new_target)},
                },
            },
            "functions": {
                function_id: _callable(f"Union[{new_target}, dict[str, Any]]")
            },
        }

        model_breaking, _ = cab._compare_models(old, new)
        assert model_breaking == []

        # Without the verified move map the return annotation looks changed.
        unmapped, _ = cab._compare_return_annotations(old, new)
        assert any("return type changed" in msg for msg, _ in unmapped)

        moved = cab._moved_targets(old, new)
        assert moved == {old_target: new_target}
        assert cab._compare_return_annotations(old, new, moved=moved) == ([], [])

    def _widen(self, cab, target):
        old = {
            "models": {
                "alpaca.trading.M": {
                    "target": target,
                    "fields": {"f": _field("alpaca.trading.enums.A")},
                }
            }
        }
        new = {
            "models": {
                "alpaca.trading.M": {
                    "target": target,
                    "fields": {
                        "f": _field(
                            "Union[alpaca.trading.enums.A, alpaca.trading._generated.enums.B]"
                        )
                    },
                }
            }
        }
        return cab._compare_models(old, new)

    def test_widened_field_is_additive(self, cab):
        for target in ("alpaca.trading.requests.M", "alpaca.trading.models.M"):
            breaking, additive = self._widen(cab, target)
            assert breaking == []
            assert any("type changed" in msg for msg, _ in additive)

    @staticmethod
    def _compare_field(cab, old_type, new_type, **extra):
        def models(field_type):
            return {
                "models": {
                    "alpaca.trading.requests.M": {
                        "target": "alpaca.trading.requests.M",
                        "fields": {"f": {**_field(field_type), **extra}},
                    }
                }
            }

        return cab._compare_models(models(old_type), models(new_type))

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            # The reported case: Optional[list[A]] gains a member in the list.
            (
                "Union[list[a.Leg], NoneType]",
                "Union[list[Union[a.Leg, b.MLeg]], NoneType]",
            ),
            # Member order and typing-alias spelling do not matter.
            ("Union[list[a.Leg], NoneType]", "Optional[List[Union[b.MLeg, a.Leg]]]"),
            ("list[a.A]", "list[Union[a.A, b.B]]"),
            ("list[list[a.A]]", "list[list[Union[a.A, b.B]]]"),
            ("set[a.A]", "set[Union[a.A, b.B]]"),
            ("frozenset[a.A]", "frozenset[Union[a.A, b.B]]"),
            (
                "collections.abc.Sequence[a.A]",
                "collections.abc.Sequence[Union[a.A, b.B]]",
            ),
            (
                "collections.abc.Iterable[a.A]",
                "collections.abc.Iterable[Union[a.A, b.B]]",
            ),
            ("dict[str, a.A]", "dict[str, Union[a.A, b.B]]"),
            (
                "collections.abc.Mapping[str, a.A]",
                "collections.abc.Mapping[str, Union[a.A, b.B]]",
            ),
            ("dict[str, list[a.A]]", "dict[str, list[Union[a.A, b.B]]]"),
            # Nested and top-level widening in the same change.
            ("Optional[list[a.A]]", "Union[list[Union[a.A, b.B]], str, None]"),
            # Two old containers collapse into one wider container.
            ("Union[list[a.A], list[b.B]]", "list[Union[a.A, b.B]]"),
        ],
    )
    def test_widened_field_is_additive_only(self, cab, old, new):
        breaking, additive = self._compare_field(cab, old, new)
        assert breaking == []
        assert [msg for msg, _ in additive] == [f"M.f type changed: {old} -> {new}"]

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            # Narrowed or replaced element type.
            ("list[Union[a.A, b.B]]", "list[a.A]"),
            ("list[a.A]", "list[b.B]"),
            ("list[a.A]", "list[Union[b.B, c.C]]"),
            ("list[list[Union[a.A, b.B]]]", "list[list[a.A]]"),
            ("dict[str, Union[a.A, b.B]]", "dict[str, a.A]"),
            # A widened element must not hide a dropped sibling member.
            ("Optional[list[a.A]]", "list[Union[a.A, b.B]]"),
            ("Union[list[a.A], str]", "list[Union[a.A, b.B]]"),
            ("Union[list[a.A], str]", "Union[list[Union[a.A, b.B]], int]"),
            # Mapping keys are invariant.
            ("dict[str, a.A]", "dict[Union[str, int], a.A]"),
            ("dict[str, a.A]", "dict[int, a.A]"),
            # Strict str compares equal. Strict int/bool/float/bytes do not:
            # they reject values the lax type accepts.
            ("str", "Annotated[str, MinLen]"),
            ("str", "Annotated[str, Strict(strict=False)]"),
            ("int", "StrictInt"),
            ("int", "pydantic.types.StrictInt"),
            ("int", "Annotated[int, Strict(strict=True)]"),
            ("bool", "StrictBool"),
            ("float", "StrictFloat"),
            ("bytes", "StrictBytes"),
            (
                "collections.abc.Mapping[str, a.A]",
                "collections.abc.Mapping[Union[str, int], a.A]",
            ),
            # A different container is never a widening of the old one.
            ("list[a.A]", "tuple[Union[a.A, b.B], ...]"),
            ("list[a.A]", "set[Union[a.A, b.B]]"),
            ("set[a.A]", "list[Union[a.A, b.B]]"),
            ("dict[str, a.A]", "list[Union[a.A, b.B]]"),
            # Containers outside the safe set are compared exactly.
            ("tuple[a.A, ...]", "tuple[Union[a.A, b.B], ...]"),
            ("tuple[a.A, b.B]", "tuple[Union[a.A, c.C], b.B]"),
            ("type[a.A]", "type[Union[a.A, b.B]]"),
            # Different generic arity.
            ("dict[str, a.A]", "dict[str, Union[a.A, b.B], int]"),
            ("dict[str, a.A, int]", "dict[str, Union[a.A, b.B], int]"),
            ("list[a.A]", "list[Union[a.A, b.B], int]"),
            # A scalar change is not a widening.
            ("Union[str, NoneType]", "Union[float, NoneType]"),
            ("str", "list[str]"),
            ("list[str]", "str"),
            # Unparseable annotations fall back to an exact comparison.
            ("list[a.A", "list[Union[a.A, b.B]"),
        ],
    )
    def test_non_widening_field_change_is_breaking(self, cab, old, new):
        breaking, additive = self._compare_field(cab, old, new)
        assert [msg for msg, _ in breaking] == [f"M.f type changed: {old} -> {new}"]
        assert additive == []

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("list[a.A]", "list[Union[a.A, b.B]]"),
            ("Union[a.A, b.B]", "Union[a.A, b.B, c.C]"),
        ],
    )
    def test_widened_left_to_right_field_is_still_breaking(self, cab, old, new):
        breaking, additive = self._compare_field(
            cab, old, new, union_mode="left_to_right"
        )
        assert [msg for msg, _ in breaking] == [f"M.f type changed: {old} -> {new}"]
        assert additive == []

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("list[Union[a.A, b.B]]", "list[Union[b.B, a.A]]"),
            ("Optional[list[a.A]]", "Union[list[a.A], NoneType]"),
            (
                "Union[str, NoneType]",
                "Union[Annotated[str, Strict(strict=True)], NoneType]",
            ),
            ("list[str]", "list[Annotated[str, Strict(strict=True)]]"),
            ("str | None", "StrictStr | None"),
            ("str", "typing.Annotated[str, Strict(strict=True)]"),
        ],
    )
    def test_reordered_or_respelled_field_is_not_reported(self, cab, old, new):
        assert self._compare_field(cab, old, new) == ([], [])

    @pytest.mark.parametrize(
        ("old", "new", "expected"),
        [
            ("list[a.A]", "list[Union[a.A, b.B]]", True),
            ("list[a.A]", "list[a.A]", False),
            ("list[Union[a.A, b.B]]", "list[Union[b.B, a.A]]", False),
            ("list[Union[a.A, b.B]]", "list[a.A]", False),
            ("a.A", "Union[a.A, b.B]", True),
            ("Union[a.A, b.B]", "a.A", False),
        ],
    )
    def test_is_widening(self, cab, old, new, expected):
        assert cab._is_widening(old, new) is expected

    def test_narrowed_field_is_still_breaking(self, cab):
        old = {
            "models": {
                "alpaca.trading.requests.M": {
                    "target": "alpaca.trading.requests.M",
                    "fields": {"f": _field("Union[a.A, a.B]")},
                }
            }
        }
        new = {
            "models": {
                "alpaca.trading.requests.M": {
                    "target": "alpaca.trading.requests.M",
                    "fields": {"f": _field("a.A")},
                }
            }
        }
        breaking, _ = cab._compare_models(old, new)
        assert any("type changed" in msg for msg, _ in breaking)


class TestPrivateAexpyEntries:
    def _entry(self, api_id: str, rank: int = 30) -> dict:
        return {
            "kind": "ChangeParameterType",
            "rank": rank,
            "old": {"id": api_id},
            "new": {"id": api_id},
        }

    def test_private_function_change_is_not_breaking(self, cab):
        entry = self._entry("alpaca.trading.requests._helper")
        assert cab._effective_rank(entry) == 0

    def test_public_function_change_is_breaking(self, cab):
        entry = self._entry("alpaca.trading.requests.helper")
        assert cab._effective_rank(entry) == 30

    def test_dunder_method_change_is_still_breaking(self, cab):
        entry = self._entry("alpaca.broker.client.BrokerClient.__init__")
        assert cab._effective_rank(entry) == 30

    def test_annotate_helper_is_not_breaking(self, cab):
        entry = {
            "kind": "RemoveFunction",
            "rank": 100,
            "message": (
                "Remove function (alpaca.broker.models.accounts.Contact): "
                "__annotate__."
            ),
        }
        assert cab._effective_rank(entry) == 0
        assert cab._caller_compatible_entries([entry]) == [
            {"rank": 100, "message": entry["message"]}
        ]

    def test_removed_public_method_is_still_breaking(self, cab):
        entry = {
            "rank": 100,
            "message": (
                "Remove function (alpaca.broker.models.accounts.Contact): "
                "usa_state_has_value."
            ),
        }
        assert cab._effective_rank(entry) == 100

    def test_unknown_annotate_stays_unknown(self, cab):
        entry = {
            "rank": -1,
            "message": (
                "Remove function (alpaca.broker.models.accounts.Contact): "
                "__annotate__."
            ),
        }
        assert cab._effective_rank(entry) == -1
        assert cab._summarize_changes([entry]) == (0, 0, 1)
        assert cab._caller_compatible_entries([entry]) == []


class TestAexpySnapshotFalsePositives:
    @pytest.mark.parametrize(
        "change",
        [
            "restored",
            "replacement metaclass",
            "different removed metaclass",
            "different model target",
            "different model bases",
            "different fields",
            "missing runtime evidence",
        ],
    )
    def test_private_metaclass_removal_requires_verified_restoration(self, cab, change):
        path = "alpaca.trading.models.Clock"
        shim = "alpaca.common._legacy_models._SharedModelMeta"
        pydantic_meta = "pydantic._internal._model_construction.ModelMetaclass"
        original = {
            "target": path,
            "bases": ["alpaca.common.models.ValidateBaseModel"],
            "fields": {"is_open": {"type": "bool", "required": True}},
            "metaclass": {
                "target": shim,
                "bases": [pydantic_meta],
                "pydantic_default": False,
            },
        }
        updated = {
            **original,
            "metaclass": {"target": pydantic_meta, "pydantic_default": True},
        }
        entry = {
            "kind": "RemoveAlias",
            "rank": 100,
            "old": {"id": path},
            "new": {"id": path},
            "data": {"name": "__class__", "target": shim},
        }
        if change == "replacement metaclass":
            updated["metaclass"] = {
                "target": "alpaca.common._legacy_models._ReplacementMeta",
                "bases": [pydantic_meta],
                "pydantic_default": False,
            }
        elif change == "different removed metaclass":
            original["metaclass"]["target"] = "alpaca.common._models._OtherMeta"
            entry["data"]["target"] = original["metaclass"]["target"]
        elif change == "different model target":
            updated["target"] = "alpaca.trading.models.NewClock"
        elif change == "different model bases":
            updated["bases"] = ["alpaca.common.models.ModelWithID"]
        elif change == "different fields":
            updated["fields"] = {}
        elif change == "missing runtime evidence":
            updated.pop("metaclass")

        old = {"models": {path: original}}
        new = {"models": {path: updated}}
        marked = cab._mark_sdk_compatible_aexpy_entries([entry], old, new)
        if change == "restored":
            assert cab._summarize_changes(marked) == (0, 1, 0)
            # Reintroducing the custom metaclass narrows subclassing even
            # when AexPy only reports an additive __class__ alias.
            breaking, _ = cab._compare_models(new, old)
            assert any("metaclass changed" in message for message, _ in breaking)
            assert cab._compare_models(old, new) == ([], [])
        else:
            assert cab._summarize_changes(marked) == (1, 0, 0)
            if change != "missing runtime evidence":
                breaking, _ = cab._compare_models(old, new)
                assert any("metaclass changed" in message for message, _ in breaking)

    def _journal(self, members: dict, aliases: dict | None = None) -> dict:
        entry = {
            "target": "alpaca.broker.enums.JournalEntryType",
            "bases": ["builtins.str", "enum.Enum"],
            "members": members,
        }
        if aliases is not None:
            entry["aliases"] = aliases
        return {"enums": {"alpaca.broker.enums.JournalEntryType": entry}}

    def test_enum_alias_removal_is_not_breaking(self, cab):
        # The baseline already had CASH as an alias of JNLC.
        members = {"JNLC": "'JNLC'", "CASH": "'JNLC'"}
        aliases = {"CASH": "JNLC"}
        entry = {
            "kind": "RemoveAttribute",
            "rank": 100,
            "message": "Remove attribute (alpaca.broker.enums.JournalEntryType): CASH.",
        }
        marked = cab._mark_sdk_compatible_aexpy_entries(
            [entry],
            self._journal(members, aliases),
            self._journal(members, aliases),
        )
        assert marked[0]["_sdk_compatible"] is True
        assert cab._effective_rank(marked[0]) == 0
        assert cab._summarize_changes(marked) == (0, 1, 0)

    def test_canonical_member_demoted_to_alias_stays_breaking(self, cab):
        # CASH was canonical in the baseline. It is an alias now, so .name,
        # str() and iteration return JNLC and AexPy's removal report is right.
        entry = {
            "kind": "RemoveAttribute",
            "rank": 100,
            "message": "Remove attribute (alpaca.broker.enums.JournalEntryType): CASH.",
        }
        marked = cab._mark_sdk_compatible_aexpy_entries(
            [entry],
            self._journal({"CASH": "'JNLC'", "SECURITY": "'JNLS'"}, {}),
            self._journal(
                {
                    "JNLC": "'JNLC'",
                    "JNLS": "'JNLS'",
                    "CASH": "'JNLC'",
                    "SECURITY": "'JNLS'",
                },
                {"CASH": "JNLC", "SECURITY": "JNLS"},
            ),
        )
        assert "_sdk_compatible" not in marked[0]
        assert cab._effective_rank(marked[0]) == 100
        assert cab._summarize_changes(marked) == (1, 0, 0)

    def test_baseline_without_alias_data_stays_breaking(self, cab):
        # A snapshot that predates alias recording must not make a removal
        # compatible.
        members = {"JNLC": "'JNLC'", "CASH": "'JNLC'"}
        entry = {
            "rank": 100,
            "message": "Remove attribute (alpaca.broker.enums.JournalEntryType): CASH.",
        }
        marked = cab._mark_sdk_compatible_aexpy_entries(
            [entry],
            self._journal(members),
            self._journal(members, {"CASH": "JNLC"}),
        )
        assert "_sdk_compatible" not in marked[0]
        assert cab._effective_rank(marked[0]) == 100

    def test_removed_enum_member_stays_breaking(self, cab):
        entry = {
            "rank": 100,
            "message": "Remove attribute (alpaca.broker.enums.JournalEntryType): CASH.",
        }
        marked = cab._mark_sdk_compatible_aexpy_entries(
            [entry],
            self._journal({"CASH": "'JNLC'"}),
            self._journal({"JNLC": "'JNLC'"}),
        )
        assert "_sdk_compatible" not in marked[0]
        assert cab._effective_rank(marked[0]) == 100

    def test_enum_member_value_change_is_not_treated_as_present(self, cab):
        entry = {
            "rank": 100,
            "message": "Remove attribute (alpaca.broker.enums.JournalEntryType): CASH.",
        }
        marked = cab._mark_sdk_compatible_aexpy_entries(
            [entry],
            self._journal({"JNLC": "'JNLC'", "CASH": "'JNLC'"}, {"CASH": "JNLC"}),
            self._journal({"JNLC": "'JNLC'", "CASH": "'CASH'"}, {}),
        )
        assert cab._effective_rank(marked[0]) == 100

    def test_unknown_rank_alias_stays_unknown(self, cab):
        members = {"JNLC": "'JNLC'", "CASH": "'JNLC'"}
        aliases = {"CASH": "JNLC"}
        entry = {
            "rank": -1,
            "message": "Remove attribute (alpaca.broker.enums.JournalEntryType): CASH.",
        }
        marked = cab._mark_sdk_compatible_aexpy_entries(
            [entry],
            self._journal(members, aliases),
            self._journal(members, aliases),
        )
        assert "_sdk_compatible" not in marked[0]
        assert cab._effective_rank(marked[0]) == -1
        assert cab._summarize_changes(marked) == (0, 0, 1)
        assert cab._caller_compatible_entries(marked) == []

    @pytest.mark.parametrize(
        ("change", "compatible"),
        [
            ("source relocation", True),
            ("retired private module", True),
            ("unrelated module", False),
            ("different callable", False),
            ("different signature", False),
            ("missing runtime binding", False),
        ],
    )
    def test_unknown_callable_alias_requires_verified_relocation(
        self, cab, change, compatible
    ):
        module = "alpaca.trading.models"
        implementation = "alpaca.trading._legacy_models"
        owner = f"{module}.Calendar"
        name = "__init__"
        path = f"{owner}.{name}"
        before = {
            "module": module,
            "qualname": f"Calendar.{name}",
            "source": "/old/alpaca/trading/models.py",
            "binding": "function",
            "signature": {"params": {}, "return": None},
        }
        after = {
            **before,
            "module": implementation,
            "source": "/new/alpaca/trading/_legacy_models.py",
        }
        old = {
            "callable_aliases": {path: before},
            "module_sources": {module: before["source"]},
        }
        new = {
            "callable_aliases": {path: after},
            "module_sources": {module: after["source"]},
        }
        if change == "retired private module":
            before["module"] = "alpaca.trading._old_implementation"
        elif change == "unrelated module":
            new["module_sources"][module] = "/new/alpaca/trading/models.py"
        elif change == "different callable":
            after["qualname"] = "OtherCalendar.__init__"
        elif change == "different signature":
            after["signature"] = {"params": {}, "return": "str"}
        elif change == "missing runtime binding":
            new["callable_aliases"].clear()

        entry = {
            "kind": "ChangeAlias",
            "rank": -1,
            "old": {"id": owner},
            "new": {"id": owner},
            "data": {
                "name": name,
                "old": f"{before['module']}.{before['qualname']}",
                "new": f"{implementation}.{after['qualname']}",
            },
        }
        marked = cab._mark_sdk_compatible_aexpy_entries([entry], old, new)
        assert cab._summarize_changes(marked) == (
            (0, 1, 0) if compatible else (0, 0, 1)
        )
        assert bool(cab._unknown_entries(marked)) is not compatible

    def _moved_enum(self):
        bases = ["builtins.str", "enum.Enum"]
        members = {"ACH": "'ach'", "WIRE": "'wire'"}
        old_target = "alpaca.broker.enums.TransferType"
        new_target = "alpaca.broker._generated.enums.TransferType"
        old = {
            "enums": {
                old_target: {
                    "target": old_target,
                    "bases": bases,
                    "members": members,
                }
            }
        }
        new = {
            "enums": {
                old_target: {
                    "target": new_target,
                    "bases": bases,
                    "members": members,
                }
            }
        }
        return old, new, old_target, new_target

    def test_parameter_type_move_is_not_breaking(self, cab):
        old, new, old_target, new_target = self._moved_enum()
        entry = {
            "kind": "ChangeParameterType",
            "rank": 60,
            "message": (
                "Change parameter type "
                "(alpaca.broker.requests.CreateACHTransferRequest.transfer_type_must_be_ach): "
                f"value: {old_target} => {new_target}"
            ),
        }
        marked = cab._mark_sdk_compatible_aexpy_entries([entry], old, new)
        assert cab._effective_rank(marked[0]) == 0

    def test_return_type_move_is_not_breaking(self, cab):
        old, new, old_target, new_target = self._moved_enum()
        entry = {
            "rank": 60,
            "message": (
                "Change return type "
                "(alpaca.broker.client.BrokerClient.get_ach_relationships_for_account): "
                f"[builtins.list<{old_target}> | none] => "
                f"[builtins.list<{new_target}> | none]"
            ),
        }
        marked = cab._mark_sdk_compatible_aexpy_entries([entry], old, new)
        assert cab._summarize_changes(marked) == (0, 1, 0)

    def test_parameter_type_move_with_a_real_change_stays_breaking(self, cab):
        old, new, old_target, new_target = self._moved_enum()
        entry = {
            "rank": 60,
            "message": (
                "Change parameter type "
                "(alpaca.broker.requests.CreateACHTransferRequest.transfer_type_must_be_ach): "
                f"value: builtins.list<{old_target}> => {new_target}"
            ),
        }
        marked = cab._mark_sdk_compatible_aexpy_entries([entry], old, new)
        assert cab._effective_rank(marked[0]) == 60
