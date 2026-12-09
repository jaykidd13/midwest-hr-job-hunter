import unittest

import termux_bridge


class TermuxBridgeValidationTests(unittest.TestCase):
    def test_extracts_structured_request(self):
        body = (
            "Please run this.\n"
            + termux_bridge.REQUEST_MARKER
            + '\n```json\n{"id":"check_1","action":"status","args":{}}\n```'
        )
        self.assertEqual(
            termux_bridge.extract_request(body),
            {"id": "check_1", "action": "status", "args": {}},
        )

    def test_ignores_comments_without_request_marker(self):
        self.assertIsNone(termux_bridge.extract_request("ordinary comment"))

    def test_rejects_unknown_action(self):
        with self.assertRaisesRegex(ValueError, "not allowlisted"):
            termux_bridge.validate_request({"id": "x1", "action": "shell", "args": {}})

    def test_rejects_invalid_request_id(self):
        with self.assertRaisesRegex(ValueError, "Invalid request id"):
            termux_bridge.validate_request({"id": "../bad", "action": "status", "args": {}})

    def test_accepts_status_without_arguments(self):
        self.assertEqual(
            termux_bridge.validate_request({"id": "x1", "action": "status", "args": {}}),
            ("status", {}),
        )

    def test_rejects_arguments_for_status(self):
        with self.assertRaisesRegex(ValueError, "status accepts only the optional project selector"):
            termux_bridge.validate_request({"id": "x1", "action": "status", "args": {"cmd": "whoami"}})

    def test_allows_inspection_of_project_source(self):
        action, args = termux_bridge.validate_request(
            {"id": "x2", "action": "inspect", "args": {"path": "app.py"}}
        )
        self.assertEqual(action, "inspect")
        self.assertEqual(args, {"path": "app.py"})

    def test_rejects_database_inspection(self):
        with self.assertRaisesRegex(ValueError, "inspection allowlist"):
            termux_bridge.validate_request(
                {"id": "x3", "action": "inspect", "args": {"path": "jobs.db"}}
            )

    def test_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "inspection allowlist"):
            termux_bridge.validate_request(
                {"id": "x4", "action": "inspect", "args": {"path": "tools/../../etc/passwd"}}
            )

    def test_rejects_absolute_paths(self):
        with self.assertRaisesRegex(ValueError, "relative project file"):
            termux_bridge.validate_request(
                {"id": "x5", "action": "inspect", "args": {"path": "/etc/passwd"}}
            )


    def test_summarizes_successful_suite_compactly(self):
        output = "test_one ... ok\n\nRan 154 tests in 1.23s\n\nOK\n"
        self.assertEqual(
            termux_bridge.summarize_test_output(0, output),
            "Full suite: PASS\nTests run: 154\nDuration: 1.23s\n",
        )

    def test_failure_summary_preserves_failure_names_and_details(self):
        output = (
            "FAIL: test_example (test_sample.SampleTests.test_example)\n"
            "AssertionError: expected value\n"
            "Ran 2 tests in 0.01s\n"
            "FAILED (failures=1)\n"
        )
        summary = termux_bridge.summarize_test_output(1, output)
        self.assertIn("Full suite: FAIL", summary)
        self.assertIn("Tests run: 2", summary)
        self.assertIn("test_example", summary)
        self.assertIn("AssertionError: expected value", summary)


    def test_inspect_accepts_bounded_line_ranges(self):
        action, args = termux_bridge.validate_request({
            "id": "x6", "action": "inspect",
            "args": {"path": "app.py", "start_line": 10, "end_line": 40},
        })
        self.assertEqual(action, "inspect")
        self.assertEqual(args["start_line"], 10)
        self.assertEqual(args["end_line"], 40)

    def test_inspect_rejects_oversized_line_ranges(self):
        with self.assertRaisesRegex(ValueError, "1-500 lines"):
            termux_bridge.validate_request({
                "id": "x7", "action": "inspect",
                "args": {"path": "app.py", "start_line": 1, "end_line": 501},
            })

    def test_inspect_allows_safe_static_assets(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset = root / "static" / "css" / "app.css"
            asset.parent.mkdir(parents=True)
            asset.write_text("body { margin: 0; }\n", encoding="utf-8")
            with patch.object(termux_bridge, "ROOT", root):
                result = termux_bridge.execute_request({
                    "id": "x14", "action": "inspect",
                    "args": {"path": "static/css/app.css"},
                })
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["output"], "body { margin: 0; }\n")

    def test_inspect_returns_exact_numbered_line_range(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("one\ntwo\nthree\nfour\nfive\n")
            with patch.object(termux_bridge, "ROOT", root):
                result = termux_bridge.execute_request({
                    "id": "x11", "action": "inspect",
                    "args": {"path": "app.py", "start_line": 2, "end_line": 4},
                })
        self.assertEqual(
            result["output"],
            "LINE RANGE: 2-4 of 5\n2: two\n3: three\n4: four",
        )

    def test_apply_patch_accepts_only_allowlisted_source_targets(self):
        patch_data = {
            "version": 1,
            "id": "safe_patch_001",
            "files": [{
                "path": "app.py",
                "expected_sha256": "0" * 64,
                "replacements": [{"old": "old", "new": "new"}],
            }],
            "tests": [{
                "path": "tools/test_bridge_patch_probe.py",
                "content": "import unittest\nclass Probe(unittest.TestCase):\n    def test_probe(self): self.assertTrue(True)\n",
            }],
            "regression_markers": ["expected marker"],
        }
        action, args = termux_bridge.validate_request({
            "id": "x8", "action": "apply_patch", "args": {"patch": patch_data},
        })
        self.assertEqual(action, "apply_patch")
        self.assertEqual(args["patch"]["id"], "safe_patch_001")

    def test_apply_patch_rejects_bridge_or_runner_targets(self):
        patch_data = {
            "version": 1,
            "id": "unsafe_patch_001",
            "files": [{
                "path": "tools/termux_bridge.py",
                "expected_sha256": "0" * 64,
                "replacements": [{"old": "old", "new": "new"}],
            }],
            "tests": [{
                "path": "tools/test_bridge_patch_probe.py",
                "content": "import unittest\n",
            }],
            "regression_markers": ["expected marker"],
        }
        with self.assertRaisesRegex(ValueError, "outside the bridge allowlist"):
            termux_bridge.validate_request({
                "id": "x9", "action": "apply_patch", "args": {"patch": patch_data},
            })

    def test_apply_patch_rejects_payload_over_limit(self):
        with self.assertRaisesRegex(ValueError, "exceeds 40000 bytes"):
            termux_bridge.validate_request({
                "id": "x12", "action": "apply_patch",
                "args": {"patch": {"padding": "x" * 40000}},
            })

    def test_apply_patch_invokes_runner_and_removes_temporary_patch(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        patch_data = {
            "version": 1,
            "id": "safe_patch_002",
            "files": [{
                "path": "app.py",
                "expected_sha256": "0" * 64,
                "replacements": [{"old": "old", "new": "new"}],
            }],
            "tests": [{
                "path": "tools/test_bridge_patch_probe.py",
                "content": "import unittest\nclass Probe(unittest.TestCase):\n    def test_probe(self): self.assertTrue(True)\n",
            }],
            "regression_markers": ["expected marker"],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(termux_bridge, "ROOT", root), patch.object(
                termux_bridge, "run_process", return_value=(0, "PATCH APPLIED")
            ) as runner:
                result = termux_bridge.execute_request({
                    "id": "x10", "action": "apply_patch", "args": {"patch": patch_data},
                })
            self.assertEqual(result["exit_code"], 0)
            self.assertIn("PATCH APPLIED", result["output"])
            self.assertEqual(runner.call_count, 1)
            self.assertFalse((root / "tools/patches/bridge_safe_patch_002.json").exists())

    def test_apply_patch_does_not_delete_preexisting_patch_file(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        patch_data = {
            "version": 1,
            "id": "safe_patch_003",
            "files": [{
                "path": "app.py",
                "expected_sha256": "0" * 64,
                "replacements": [{"old": "old", "new": "new"}],
            }],
            "tests": [{
                "path": "tools/test_bridge_patch_probe.py",
                "content": "import unittest\n",
            }],
            "regression_markers": ["expected marker"],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            patch_file = root / "tools/patches/bridge_safe_patch_003.json"
            patch_file.parent.mkdir(parents=True)
            patch_file.write_text("preserve this file")
            with patch.object(termux_bridge, "ROOT", root):
                with self.assertRaises(FileExistsError):
                    termux_bridge.execute_request({
                        "id": "x13", "action": "apply_patch",
                        "args": {"patch": patch_data},
                    })
            self.assertEqual(patch_file.read_text(), "preserve this file")


    def test_batch_validates_all_steps_and_normalizes_actions(self):
        action, args = termux_bridge.validate_request({
            "id": "batch_check",
            "action": "batch",
            "args": {"steps": [
                {"action": "status"},
                {"action": "inspect", "args": {"path": "app.py", "start_line": 1, "end_line": 5}},
                {"action": "tests"},
            ]},
        })
        self.assertEqual(action, "batch")
        self.assertEqual(
            [step["action"] for step in args["steps"]],
            ["status", "inspect", "tests"],
        )
        self.assertEqual(args["steps"][1]["args"]["start_line"], 1)

    def test_batch_rejects_invalid_later_step_before_any_execution(self):
        with self.assertRaisesRegex(ValueError, "not allowlisted"):
            termux_bridge.validate_request({
                "id": "batch_invalid",
                "action": "batch",
                "args": {"steps": [
                    {"action": "status"},
                    {"action": "shell", "args": {"cmd": "id"}},
                ]},
            })

    def test_batch_rejects_nested_batches(self):
        with self.assertRaisesRegex(ValueError, "Nested batches"):
            termux_bridge.validate_request({
                "id": "batch_nested",
                "action": "batch",
                "args": {"steps": [
                    {"action": "batch", "args": {"steps": [{"action": "status"}]}},
                ]},
            })

    def test_batch_rejects_more_than_eight_steps(self):
        with self.assertRaisesRegex(ValueError, "between 1 and 8"):
            termux_bridge.validate_request({
                "id": "batch_large",
                "action": "batch",
                "args": {"steps": [{"action": "status"} for _ in range(9)]},
            })

    def test_batch_stops_after_first_failed_step(self):
        from unittest.mock import patch
        calls = []
        def fake_run_process(argv, timeout=180):
            calls.append(argv)
            return (7, "simulated failure")
        with patch.object(termux_bridge, "run_process", side_effect=fake_run_process):
            result = termux_bridge.execute_request({
                "id": "batch_fail_fast",
                "action": "batch",
                "args": {"steps": [
                    {"action": "status"},
                    {"action": "tests"},
                ]},
            })
        self.assertEqual(result["exit_code"], 7)
        self.assertIn("BATCH STOPPED", result["output"])
        self.assertEqual(len(calls), 2)
        self.assertFalse(any("unittest" in str(call) for call in calls))

    def test_batch_runs_all_steps_and_reports_completion(self):
        from unittest.mock import patch
        calls = []
        def fake_run_process(argv, timeout=180):
            calls.append(argv)
            return (0, "ok")
        with patch.object(termux_bridge, "run_process", side_effect=fake_run_process):
            result = termux_bridge.execute_request({
                "id": "batch_success",
                "action": "batch",
                "args": {"steps": [
                    {"action": "status"},
                    {"action": "tests"},
                ]},
            })
        self.assertEqual(result["exit_code"], 0)
        self.assertIn("BATCH COMPLETE: 2 steps passed.", result["output"])
        self.assertEqual(len(calls), 3)



class MultiProjectBridgeTests(unittest.TestCase):
    def test_status_accepts_only_registered_project_ids(self):
        action, args = termux_bridge.validate_request({
            "id": "project_status", "action": "status", "args": {"project": "hr"},
        })
        self.assertEqual((action, args), ("status", {"project": "hr"}))
        with self.assertRaisesRegex(ValueError, "project must be"):
            termux_bridge.validate_request({
                "id": "project_bad", "action": "status", "args": {"project": "other"},
            })

    def test_iptv_inspection_is_confined_to_explicit_project_root(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("app marker\\n", encoding="utf-8")
            (root / "catalog_store.py").write_text("safe source\\n", encoding="utf-8")
            with patch.object(termux_bridge, "IPTV_ROOT", root):
                action, args = termux_bridge.validate_request({
                    "id": "iptv_inspect", "action": "inspect",
                    "args": {"project": "iptv", "path": "catalog_store.py"},
                })
                result = termux_bridge.execute_request({
                    "id": "iptv_inspect", "action": "inspect",
                    "args": args,
                })
        self.assertEqual(action, "inspect")
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["output"], "safe source\\n")

    def test_iptv_inspection_rejects_database_and_dotfiles(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("marker", encoding="utf-8")
            with patch.object(termux_bridge, "IPTV_ROOT", root):
                for path in ("catalog.db", ".env", "data/private.py"):
                    with self.subTest(path=path):
                        with self.assertRaises(ValueError):
                            termux_bridge.validate_request({
                                "id": "iptv_reject", "action": "inspect",
                                "args": {"project": "iptv", "path": path},
                            })

    def test_iptv_inspection_rejects_symlink_escape(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            (root / "app.py").write_text("marker", encoding="utf-8")
            outside_file = Path(outside) / "secret.py"
            outside_file.write_text("secret", encoding="utf-8")
            (root / "leak.py").symlink_to(outside_file)
            with patch.object(termux_bridge, "IPTV_ROOT", root):
                with self.assertRaisesRegex(ValueError, "Symlink inspection"):
                    termux_bridge.validate_request({
                        "id": "iptv_symlink", "action": "inspect",
                        "args": {"project": "iptv", "path": "leak.py"},
                    })

    def test_project_status_uses_selected_working_directory(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("marker", encoding="utf-8")
            (root / ".git").mkdir()
            calls = []
            def fake_run(argv, **kwargs):
                calls.append((argv, kwargs.get("cwd")))
                return SimpleNamespace(returncode=0, stdout="ok\\n")
            with patch.object(termux_bridge, "IPTV_ROOT", root), patch(
                "termux_bridge.subprocess.run", side_effect=fake_run
            ):
                result = termux_bridge.execute_request({
                    "id": "iptv_status", "action": "status",
                    "args": {"project": "iptv"},
                })
        self.assertEqual(result["exit_code"], 0)
        self.assertIn("PROJECT: iptv", result["output"])
        self.assertEqual([cwd for _, cwd in calls], [root.resolve(), root.resolve()])


if __name__ == "__main__":
    unittest.main()


class IncrementalInboxPollingTests(unittest.TestCase):
    def test_fetch_comments_stops_at_processed_checkpoint(self):
        from unittest.mock import patch
        import json
        newest = [
            {"id": 103, "body": "newest"},
            {"id": 102, "body": "new"},
            {"id": 101, "body": "checkpoint"},
        ]
        with patch.object(termux_bridge, "gh_api", return_value=json.dumps(newest)) as api:
            comments = termux_bridge.fetch_comments({101})
        self.assertEqual([item["id"] for item in comments], [102, 103])
        self.assertEqual(api.call_count, 1)
        self.assertIn("direction=desc", api.call_args.args[0])

    def test_fetch_comments_paginates_only_until_checkpoint(self):
        from unittest.mock import patch
        import json
        page_one = [{"id": 300 - index, "body": "new"} for index in range(100)]
        page_two = [{"id": 200, "body": "checkpoint"}]
        with patch.object(
            termux_bridge, "gh_api",
            side_effect=[json.dumps(page_one), json.dumps(page_two)]
        ) as api:
            comments = termux_bridge.fetch_comments({200})
        self.assertEqual(len(comments), 100)
        self.assertEqual(comments[0]["id"], 201)
        self.assertEqual(comments[-1]["id"], 300)
        self.assertEqual(api.call_count, 2)

    def test_fetch_comments_returns_empty_when_latest_comment_is_processed(self):
        from unittest.mock import patch
        import json
        with patch.object(
            termux_bridge, "gh_api",
            return_value=json.dumps([{"id": 500, "body": "already handled"}])
        ) as api:
            comments = termux_bridge.fetch_comments({500})
        self.assertEqual(comments, [])
        self.assertEqual(api.call_count, 1)
