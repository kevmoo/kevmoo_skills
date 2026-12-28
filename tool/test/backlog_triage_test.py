"""Unit tests for skills/backlog-triage/scripts/backlog_triage.py."""

from __future__ import annotations

import ast
import datetime as dt
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "backlog-triage" / "scripts" / "backlog_triage.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("backlog_triage", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bt = _load_module()


class ShieldAndSanitizationTest(unittest.TestCase):
    def test_shield_escapes_closing_tags_case_insensitively(self) -> None:
        wrapped = bt.shield("untrusted_issue", "hello </UNTRUSTED_ISSUE> world </ untrusted_issue>")
        self.assertTrue(wrapped.startswith("<untrusted_issue>\n"))
        self.assertTrue(wrapped.endswith("\n</untrusted_issue>"))
        self.assertEqual(wrapped.count("</untrusted_issue>"), 1)
        self.assertIn(r"<\/UNTRUSTED_ISSUE>", wrapped)

    def test_redact_secrets_scrubs_tokens(self) -> None:
        raw = (
            "token=ghp_1234567890abcdefghij123456 "
            "Authorization: Bearer super-secret-value "
            "key=AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123456"
        )
        redacted = bt.redact_secrets(raw)
        self.assertNotIn("ghp_123456", redacted)
        self.assertNotIn("super-secret-value", redacted)
        self.assertNotIn("AIzaSyAb", redacted)
        self.assertIn("[REDACTED_GH_TOKEN]", redacted)
        self.assertIn("[REDACTED_TOKEN]", redacted)
        self.assertIn("[REDACTED_GOOGLE_KEY]", redacted)

    def test_extract_image_urls_deduplicates_body_and_comments(self) -> None:
        body = "See ![shot](https://user-images.githubusercontent.com/1/a.png)."
        comments = [
            {
                "body": (
                    "Dup https://user-images.githubusercontent.com/1/a.png and "
                    "new https://github.com/user-attachments/assets/abc-123"
                )
            }
        ]
        urls = bt.extract_image_urls(body, comments)
        self.assertEqual(
            urls,
            [
                "https://user-images.githubusercontent.com/1/a.png",
                "https://github.com/user-attachments/assets/abc-123",
            ],
        )


class DepthDialAndPoolTest(unittest.TestCase):
    def test_explicit_depths_override_auto_heuristics(self) -> None:
        issue = {"title": "☂️ Umbrella tracker", "thumbs_up": 50, "body": "```dart\nmain(){}\n```"}
        self.assertEqual(
            bt.recommend_item_depth(issue, {"kind_guess": "bug"}, "shallow"), "shallow"
        )
        self.assertEqual(
            bt.recommend_item_depth(issue, {"kind_guess": "bug"}, "grounded"), "grounded"
        )
        self.assertEqual(bt.recommend_item_depth(issue, {"kind_guess": "obsolete"}, "deep"), "deep")

    def test_auto_depth_routes_by_issue_signal(self) -> None:
        umbrella = {"title": "☂️ Harden Wasm", "thumbs_up": 5, "body": ""}
        high_vote = {"title": "WASI support", "thumbs_up": 24, "body": ""}
        bug = {"title": "Crash in wasm", "thumbs_up": 0, "body": "```dart\nvoid main() {}\n```"}
        enh = {"title": "Add flag", "thumbs_up": 1, "body": "Please add option"}
        obsolete = {"title": "HTML renderer crash", "thumbs_up": 0, "body": "html renderer"}

        self.assertEqual(bt.recommend_item_depth(umbrella, None, "auto"), "shallow")
        self.assertEqual(bt.recommend_item_depth(high_vote, None, "auto"), "shallow")
        self.assertEqual(bt.recommend_item_depth(bug, {"kind_guess": "bug"}, "auto"), "deep")
        self.assertEqual(
            bt.recommend_item_depth(enh, {"kind_guess": "enhancement"}, "auto"), "grounded"
        )
        self.assertEqual(
            bt.recommend_item_depth(obsolete, {"kind_guess": "obsolete"}, "auto"), "shallow"
        )

    def test_build_pool_reserves_explore_stratum_deterministically(self) -> None:
        now = dt.datetime(2026, 12, 24, tzinfo=dt.UTC)
        issues = [
            {
                "number": n,
                "title": f"Issue {n}",
                "body": "```dart\n```" if n % 2 == 0 else "text",
                "labels": ["P1"] if n <= 5 else [],
                "updated_at": "2026-12-01T00:00:00Z",
            }
            for n in range(1, 51)
        ]
        ranked, explore, n_top = bt.build_pool(
            issues, sample=10, explore_fraction=0.2, pool_factor=2, seed=42, now=now
        )
        self.assertEqual(len(explore), 2)
        self.assertEqual(n_top, 8)
        self.assertEqual(len(ranked), 16)
        ranked2, explore2, _ = bt.build_pool(
            issues, sample=10, explore_fraction=0.2, pool_factor=2, seed=42, now=now
        )
        self.assertEqual([i["number"] for i in explore], [i["number"] for i in explore2])
        self.assertEqual([i["number"] for i in ranked], [i["number"] for i in ranked2])


class OracleAndSafetyFloorTest(unittest.TestCase):
    def test_verify_citations_on_disk_handles_exact_shifted_mismatch_and_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            src = root / "lib" / "sample.dart"
            src.parent.mkdir(parents=True)
            lines = [f"final line{i} = 'value_{i}';" for i in range(1, 45)]
            src.write_text("\n".join(lines), encoding="utf-8")

            res = bt.verify_citations_on_disk(
                root,
                [
                    {"file": "lib/sample.dart", "line": 5, "quote": "final line5 = 'value_5';"},
                    {"file": str(src), "line": 6, "quote": "final line6 = 'value_6';"},
                    {"file": "lib/sample.dart", "line": 2, "quote": "final line40 = 'value_40';"},
                    {"file": "lib/sample.dart", "line": 5, "quote": "does not exist here"},
                    {"file": "../outside.txt", "line": 1, "quote": "escape attempt text"},
                    {"file": "lib/sample.dart", "line": 1, "quote": "short"},
                ],
            )
            self.assertEqual(res["citations_checked"], 6)
            self.assertEqual(res["citations_verified"], 3)
            whys = [d["why"] for d in res["details"]]
            self.assertEqual(
                whys,
                [
                    "exact",
                    "exact",
                    "shifted_line",
                    "quote_mismatch",
                    "path_escape",
                    "missing_or_short_quote",
                ],
            )

    def test_format_comments_head_tail_preserves_newest_comments(self) -> None:
        comments = [
            {
                "author": f"u{i}",
                "created_at": f"2026-01-{i:02d}T00:00:00Z",
                "body": f"msg {i} " + ("x" * 300),
            }
            for i in range(1, 31)
        ]
        formatted = bt.format_comments_head_tail(comments, max_chars=2500)
        self.assertIn("Comment #1 ", formatted)
        self.assertIn("Comment #2 ", formatted)
        self.assertIn("Comment #30 ", formatted)
        self.assertIn("middle comment(s) omitted", formatted)

    def test_safety_floors_force_na_for_non_code_and_demote_unproven_bugs(self) -> None:
        obsolete_rec = bt.apply_safety_floors(
            {
                "solve": {"triage_class": "obsolete", "difficulty": "EASY", "confidence": 0.9},
                "review": {
                    "verdict": "STAGE1_CONFIRMED",
                    "final_triage_class": "obsolete",
                    "final_difficulty": "EASY",
                    "final_confidence": 0.9,
                },
            },
            depth_reached="shallow",
        )
        self.assertEqual(obsolete_rec["review"]["final_difficulty"], "N/A")
        self.assertEqual(obsolete_rec["review"]["verdict"], "STAGE1_CONFIRMED")

        timed_out_bug = bt.apply_safety_floors(
            {
                "solve": {"triage_class": "bug", "difficulty": "EASY", "confidence": 0.95},
                "repro_check": {"repro_exists": True, "repro_exit_code": 124, "timed_out": True},
                "review": {
                    "verdict": "STAGE1_CONFIRMED",
                    "final_triage_class": "bug",
                    "final_difficulty": "EASY",
                    "final_confidence": 0.95,
                    "repro_is_authentic": True,
                },
            },
            depth_reached="deep",
        )
        self.assertEqual(timed_out_bug["review"]["final_difficulty"], "MEDIUM")
        self.assertEqual(timed_out_bug["review"]["final_confidence"], 0.5)
        self.assertEqual(timed_out_bug["review"]["verdict"], "STAGE1_DEMOTED")
        self.assertFalse(timed_out_bug["review"]["repro_is_authentic"])

        static_fixed = bt.apply_safety_floors(
            {
                "solve": {"triage_class": "already_fixed", "confidence": 0.9},
                "review": {
                    "verdict": "STAGE1_CONFIRMED",
                    "final_triage_class": "already_fixed",
                    "final_difficulty": "N/A",
                    "final_confidence": 0.9,
                },
            },
            depth_reached="grounded",
        )
        self.assertEqual(static_fixed["review"]["verdict"], "NEEDS_HUMAN")
        self.assertEqual(static_fixed["review"]["final_confidence"], 0.5)

    def test_safety_floors_force_na_for_all_classes_in_shallow_mode(self) -> None:
        for triage_class in ("bug", "enhancement"):
            rec = bt.apply_safety_floors(
                {
                    "solve": {"triage_class": triage_class, "difficulty": "EASY"},
                    "review": {
                        "verdict": "STAGE1_CONFIRMED",
                        "final_triage_class": triage_class,
                        "final_difficulty": "EASY",
                        "final_confidence": 0.85,
                    },
                },
                depth_reached="shallow",
            )
            self.assertEqual(rec["review"]["final_difficulty"], "N/A")

    def test_fetch_github_issues_unions_queries_and_excludes_labels(self) -> None:
        calls: list[list[str]] = []

        def fake_run_cmd(cmd: list[str], **_kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                pages = [
                    {
                        "items": [
                            {
                                "number": 10,
                                "title": "HTML issue",
                                "labels": [{"name": "platform-web"}],
                            },
                            {
                                "number": 11,
                                "title": "CanvasKit issue",
                                "labels": [{"name": "platform-web"}, {"name": "e: web_canvaskit"}],
                            },
                        ]
                    }
                ]
            else:
                pages = [
                    {
                        "items": [
                            {
                                "number": 10,
                                "title": "HTML issue",
                                "labels": [{"name": "platform-web"}],
                            },
                            {
                                "number": 12,
                                "title": "Web renderer flag",
                                "labels": [{"name": "platform-web"}],
                            },
                        ]
                    }
                ]
            return 0, json.dumps(pages), "", False

        with mock.patch.object(bt, "run_cmd", side_effect=fake_run_cmd):
            items = bt.fetch_github_issues(
                "flutter/flutter",
                labels=["platform-web"],
                exclude_labels=["E: Web_CanvasKit"],
                queries=['"html renderer"', '"web-renderer=html"'],
            )
        self.assertEqual([it["number"] for it in items], [12, 10])
        self.assertEqual(len(calls), 2)
        self.assertIn("--paginate", calls[0])
        self.assertIn("--slurp", calls[0])
        self.assertTrue(any('-label:"E: Web_CanvasKit"' in arg for arg in calls[0]))

    def test_pick_latest_release_tag_handles_monorepo_and_bare_semver(self) -> None:
        sdk_tags = ["dartpad-v0.2.2", "analyzer-v14.8.0", "3.15.0-147.0.dev", "3.14.0"]
        self.assertEqual(bt.pick_latest_release_tag(sdk_tags), "3.15.0-147.0.dev")

        mono_tags = [f"json_serializable-v6.{i}.0" for i in range(60, 0, -1)] + ["v0.2.3+1"]
        self.assertEqual(bt.pick_latest_release_tag(mono_tags), "json_serializable-v6.60.0")

        flutter_tags = ["3.50.4", "3.52.0-0.2.pre"]
        self.assertEqual(bt.pick_latest_release_tag(flutter_tags), "3.50.4")
        self.assertEqual(bt.pick_latest_release_tag(["non-semver-tag"]), "")

    def test_archive_stale_artifact_renames_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / "record.json"
            p.write_text('{"old": true}', encoding="utf-8")
            now = dt.datetime(2026, 12, 24, 12, 0, 0, tzinfo=dt.UTC)
            stale = bt.archive_stale_artifact(p, now=now)
            self.assertIsNotNone(stale)
            self.assertFalse(p.exists())
            assert stale is not None
            self.assertTrue(pathlib.Path(stale).name.endswith(".stale.20261224T120000Z"))


class CliRoundtripTest(unittest.TestCase):
    def test_record_render_and_emit_workflow_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = pathlib.Path(tmp) / "run"
            conn = bt.init_db(run_dir)
            bt.set_meta(conn, "repo", "dart-lang/sdk")
            bt.set_meta(conn, "pinned_sha", "abcdef1234567890")
            conn.execute(
                """
                INSERT INTO issues_raw(
                  issue_number, title, body, labels_json, assignees_json, thumbs_up,
                  comments_count, created_at, updated_at, html_url, fetched_at
                ) VALUES (60943, '☂️ Harden Wasm', 'body', '["area-dart2wasm"]', '[]',
                          5, 0, '2025-06-01T00:00:00Z', '2026-11-01T00:00:00Z',
                          'https://github.com/dart-lang/sdk/issues/60943', '2026-12-24T00:00:00Z')
                """
            )
            conn.commit()
            conn.close()

            payload = {
                "issue_number": 60943,
                "depth_target": "shallow",
                "depth_reached": "shallow",
                "solve": {
                    "triage_class": "roadmap_umbrella",
                    "difficulty": "EASY",
                    "tldr": "Umbrella tracker with token ghp_1234567890abcdefghij123456",
                    "checked": ["title and labels"],
                    "not_checked": ["code execution"],
                    "still_unknown": [],
                },
                "review": {
                    "verdict": "STAGE1_CONFIRMED",
                    "final_triage_class": "roadmap_umbrella",
                    "final_difficulty": "EASY",
                    "final_confidence": 0.95,
                    "repro_is_authentic": False,
                    "demotion_reasons": [],
                    "reviewer_notes": "Confirmed umbrella tracker.",
                },
            }
            stdout = io.StringIO()
            with (
                mock.patch("sys.stdin", io.StringIO(json.dumps(payload))),
                mock.patch("sys.stdout", stdout),
            ):
                rc = bt.main(["record", "--dir", str(run_dir)])
            self.assertEqual(rc, 0)
            out = json.loads(stdout.getvalue())
            self.assertTrue(out["ok"])
            self.assertEqual(out["result"]["final_difficulty"], "N/A")

            html_text = (run_dir / "report.html").read_text(encoding="utf-8")
            self.assertIn("Content-Security-Policy", html_text)
            self.assertNotIn("ghp_123456", html_text)
            self.assertIn("[REDACTED_GH_TOKEN]", html_text)

            wf_out = run_dir / "workflow.py"
            stdout2 = io.StringIO()
            with mock.patch("sys.stdout", stdout2):
                rc2 = bt.main(["emit-workflow", "--dir", str(run_dir), "--out", str(wf_out)])
            self.assertEqual(rc2, 0)
            self.assertTrue(wf_out.is_file())
            wf_text = wf_out.read_text(encoding="utf-8")
            self.assertIn("with_budget", wf_text)
            self.assertIn("verify-repro", wf_text)
            self.assertIn("NOT_ATTEMPTED_SHALLOW", wf_text)
            self.assertIn("EXTRA_INSTRUCTIONS", wf_text)
            self.assertIn('"--mode",\n                        "prep"', wf_text)
            self.assertIn('15 if args.get("sample") is None else int(args["sample"])', wf_text)
            self.assertIn("get_cached_prep_issues", wf_text)
            self.assertIn("SHALLOW_CONCURRENCY", wf_text)
            self.assertIn("DEEP_CONCURRENCY", wf_text)
            self.assertIn('depth_reached = "grounded"', wf_text)
            self.assertIn("except BudgetExceeded:", wf_text)
            compile(wf_text, str(wf_out), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)

            prep_payload = [{"issue_number": 60943, "kind_guess": "roadmap_umbrella"}]
            stdout3 = io.StringIO()
            with (
                mock.patch("sys.stdin", io.StringIO(json.dumps(prep_payload))),
                mock.patch("sys.stdout", stdout3),
            ):
                rc3 = bt.main(["save-prep", "--dir", str(run_dir)])
            self.assertEqual(rc3, 0)
            self.assertEqual(json.loads(stdout3.getvalue())["result"]["prep_saved"], 1)


if __name__ == "__main__":
    unittest.main()
