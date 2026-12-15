from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
from itertools import count
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unicodedata import category, east_asian_width
import unittest
from unittest.mock import patch

import main


ENTRY = Path(__file__).resolve().parents[1] / "main.py"


def diamond() -> tuple[main.Repository, str, str, str, str]:
    repository = main.Repository("Alice Kim")
    root = repository.commit("Initial commit")
    repository.branch("feature")
    repository.switch("feature")
    feature = repository.commit("Add login")
    repository.switch("main")
    tip = repository.commit("Add payment")
    merge = repository.merge("feature")
    return repository, root.hash, feature.hash, tip.hash, merge.hash


class GraphTests(unittest.TestCase):
    def test_commit_moves_only_current_branch_and_keeps_metadata(self) -> None:
        repo = main.Repository("김 코디")
        self.assertIsNone(repo.head)
        root = repo.commit("첫 기록")
        repo.branch("feature")
        repo.switch("feature")
        child = repo.commit("Add login")

        self.assertEqual(root.parents, ())
        self.assertEqual(child.parents, (root.hash,))
        self.assertIs(repo.commits[child.hash], child)
        self.assertEqual(child.author, "김 코디")
        self.assertEqual(child.message, "Add login")
        self.assertEqual(child.timestamp.utcoffset().total_seconds(), 0)
        self.assertEqual(repo.branches, {"main": root.hash, "feature": child.hash})
        self.assertEqual(repo.head, child.hash)
        repo.switch("main")
        self.assertEqual(repo.head, root.hash)

    def test_log_emits_each_parent_before_child_across_all_branches(self) -> None:
        repo, root, feature, tip, merge = diamond()
        order = [item.hash for item in repo.topological_log()]
        positions = {item: index for index, item in enumerate(order)}

        self.assertEqual(len(order), 4)
        self.assertCountEqual(order, [root, feature, tip, merge])
        for item in repo.commits.values():
            for parent in item.parents:
                self.assertLess(positions[parent], positions[item.hash])

    def test_path_uses_undirected_edges_and_lexical_tiebreak(self) -> None:
        repo, root, feature, tip, merge = diamond()
        self.assertEqual(repo.commits[merge].parents, (tip, feature))
        self.assertEqual(repo.path(merge, root), [merge, feature, root])
        self.assertEqual(repo.path(root, merge), [root, feature, merge])
        self.assertEqual(repo.path(feature, tip), [feature, root, tip])
        self.assertEqual(repo.path(feature, feature), [feature])

    def test_empty_branch_can_form_a_disconnected_root(self) -> None:
        repo = main.Repository("Alice")
        repo.branch("independent")
        first = repo.commit("One")
        repo.switch("independent")
        second = repo.commit("Two")

        self.assertIsNone(repo.path(first.hash, second.hash))
        self.assertEqual(list(repo.ancestors(second.hash)), [])
        self.assertCountEqual(repo.topological_log(), [first, second])
        with self.assertRaisesRegex(main.CommandError, "^Unknown commit: missing$"):
            repo.path(first.hash, "missing")

    def test_ancestors_show_shared_history_once_in_hash_order(self) -> None:
        repo, root, feature, tip, merge = diamond()
        self.assertEqual(list(repo.ancestors(merge)), [root, feature, tip])
        self.assertEqual(list(repo.ancestors(root)), [])

    def test_ancestors_compare_hex_strings_when_hash_width_grows(self) -> None:
        with patch("main.count", return_value=count(0xfffffffe)):
            repo = main.Repository("Alice")
        hashes = [repo.commit("Note").hash for _ in range(4)]
        self.assertEqual(hashes, ["fffffffe", "ffffffff", "100000000", "100000001"])
        self.assertEqual(list(repo.ancestors(hashes[-1])), ["100000000", "fffffffe", "ffffffff"])

    def test_deep_history_has_unique_hashes_and_iterative_traversal(self) -> None:
        repo = main.Repository("Alice")
        hashes = [repo.commit("Note").hash for _ in range(1_600)]
        self.assertEqual(len(set(hashes)), 1_600)
        self.assertEqual(repo.path(hashes[0], hashes[-1]), hashes)
        self.assertEqual(list(repo.ancestors(hashes[-1])), hashes[:-1])
        self.assertEqual([item.hash for item in repo.topological_log()], hashes)

    def test_merge_records_two_tips_and_updates_index(self) -> None:
        repo, _, feature, tip, merged = diamond()
        self.assertEqual(repo.branches, {"main": merged, "feature": feature})
        self.assertEqual(repo.commits[merged].parents, (tip, feature))
        self.assertEqual(list(repo.index.find_keyword("Merge branch")), [merged])
        self.assertIn(merged, repo.index.find_author("Alice Kim"))

    def test_invalid_merge_does_not_move_branches_or_add_commits(self) -> None:
        repo = main.Repository("Alice")
        repo.branch("empty")
        with self.assertRaisesRegex(main.CommandError, "both branches need a commit"):
            repo.merge("empty")
        tip = repo.commit("First")
        repo.branch("same")
        with self.assertRaisesRegex(main.CommandError, "branch tips are identical"):
            repo.merge("same")
        with self.assertRaisesRegex(main.CommandError, "Unknown branch: missing"):
            repo.merge("missing")
        self.assertEqual(repo.head, tip.hash)
        self.assertEqual(len(repo.commits), 1)


class AlgorithmTests(unittest.TestCase):
    def test_walk_graph_switches_frontier_strategy_and_visits_once(self) -> None:
        graph = {"a": ("b", "c"), "b": ("e",), "c": ("d",), "d": ("e",), "e": ("a",)}
        self.assertEqual(main.walk_graph("a", graph.__getitem__), {"a": 0, "b": 1, "c": 1, "d": 2, "e": 2})
        self.assertEqual(main.walk_graph("a", graph.__getitem__, depth_first=True),
                         {"a": 0, "b": 1, "c": 1, "d": 2, "e": 3})
        self.assertEqual(main.walk_graph("a", graph.__getitem__, stop_at="b"), {"a": 0, "b": 1, "c": 1})

    def test_index_keeps_word_boundaries_and_phrase_order(self) -> None:
        repo = main.Repository("Alice Kim")
        match = repo.commit("Fix   LOGIN   Login")
        reversed_words = repo.commit("Login fix")
        repo.commit("Login! Loginless")
        repo.author = "홍 길동"
        other_author = repo.commit("Fix export")

        self.assertEqual(list(repo.index.find_keyword("LOGIN")), [match.hash, reversed_words.hash])
        self.assertEqual(list(repo.index.find_keyword("fix login")), [match.hash])
        self.assertEqual(list(repo.index.find_keyword("login login")), [match.hash])
        self.assertEqual(list(repo.index.find_keyword("nonexistent login")), [])
        self.assertEqual(list(repo.index.find_author("홍 길동")), [other_author.hash])
        self.assertEqual(list(repo.index.find_author("alice kim")), [])

    def test_both_sorts_keep_equal_keys_in_input_order(self) -> None:
        records = [(1, "a"), (0, "b"), (1, "c"), (-1, "d"), (0, "e")]
        want = [(-1, "d"), (0, "b"), (0, "e"), (1, "a"), (1, "c")]
        for algorithm in (main.merge_sort, main.insertion_sort):
            with self.subTest(algorithm=algorithm.__name__):
                self.assertEqual(algorithm(iter(records), key=lambda row: row[0]), want)
                self.assertEqual(algorithm([], key=int), [])
                self.assertEqual(algorithm([42], key=int), [42])
        self.assertEqual(records, [(1, "a"), (0, "b"), (1, "c"), (-1, "d"), (0, "e")])

    def test_diff_marks_common_removed_and_added_lines_in_order(self) -> None:
        before = ["first", "remove", "same", "same"]
        after = ["first", "same", "add", "same"]
        self.assertEqual(list(main.line_diff(before, after)), [
            (" ", "first"), ("-", "remove"), (" ", "same"), ("+", "add"), (" ", "same"),
        ])
        self.assertEqual(list(main.line_diff([], ["new"])), [("+", "new")])
        self.assertEqual(list(main.line_diff(["old"], [])), [("-", "old")])
        self.assertEqual(list(main.line_diff([], [])), [])


class ReplTests(unittest.TestCase):
    def run_cli(self, commands: str, *args: str, columns: int | None = None) -> str:
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        if columns is not None:
            environment["COLUMNS"] = str(columns)
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-X", "utf8", str(ENTRY), *args],
            cwd=ENTRY.parent, input=commands, encoding="utf-8", capture_output=True,
            env=environment, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_entrypoint_runs_workflow_with_mixed_case_and_quoted_arguments(self) -> None:
        output = self.run_cli(
            'iNiT "김 코디"\n'
            'COMMIT "First note"\n'
            'BRANCH feature\nSWITCH feature\n'
            'COMMIT "Add 로그인 기능"\nSWITCH main\n'
            'COMMIT "Add payment"\nMERGE feature\n'
            'SEARCH "로그인 기능"\nSEARCH --author="김 코디"\n'
            'LOG\nPATH 00000004 00000001\nANCESTORS 00000004\nQUIT\n'
            'COMMIT "after quit"\n'
        )
        for text in (
            "mini-git> Initialized repository.", "Current branch: main", "Current user: 김 코디",
            "[main 00000001] First note", "Created branch: feature", "Switched to branch: feature",
            "[feature 00000002] Add 로그인 기능", "[main 00000004] Merge branch feature",
            "Parents: 00000003 00000002", "Found 1 commit(s)\n  00000002: Add 로그인 기능",
            "Found 4 commit(s)", "commit 00000001 (김 코디,", "  First note",
            "Path: 00000004 -> 00000002 -> 00000001", "Ancestors: 00000001 00000002 00000003",
        ):
            self.assertIn(text, output)
        self.assertNotIn("after quit", output)

    def test_compact_history_and_search_wrap_mixed_width_text(self) -> None:
        word = "한글긴메시지" * 8
        message = f"검색 Cafe\u0301 {word}"
        output = self.run_cli(
            f'INIT "김 코디"\nCOMMIT "{message}"\nLOG\nSEARCH 검색\nQUIT\n',
            "--view", "compact", columns=40,
        )
        history, search = output.split("mini-git> Commit history\n", 1)[1].split("mini-git> Found 1 commit(s)\n")
        search = search.split("mini-git> ", 1)[0]
        self.assertIn("00000001\n", history)
        self.assertIn("  김 코디 / ", history)
        self.assertIn("  Root commit\n", history)
        self.assertIn("  00000001\n", search)
        self.assertIn("Cafe\u0301", search)
        self.assertIn(word, "".join(search.split()))
        for line in (history + search).splitlines():
            columns = sum(
                2 if east_asian_width(character) in ("F", "W") else 1
                for character in line if not category(character).startswith("M")
            )
            self.assertLessEqual(columns, 40, line)

    def test_compact_paths_and_ancestors_keep_entire_hashes(self) -> None:
        output = self.run_cli(
            "INIT Alex\n" + "COMMIT note\n" * 6
            + "PATH 00000001 00000006\nANCESTORS 00000006\nQUIT\n",
            "--view", "compact", columns=28,
        )
        route, ancestors = output.split("mini-git> Path:\n", 1)[1].split("mini-git> Ancestors:\n")
        ancestors = ancestors.split("mini-git> ", 1)[0]
        expected = [f"{number:08x}" for number in range(1, 7)]
        self.assertEqual(route.replace("->", "").split(), expected)
        self.assertEqual(ancestors.split(), expected[:-1])
        self.assertLessEqual(max(map(len, (route + ancestors).splitlines())), 28)

    def test_errors_are_consistent_and_preserve_the_session(self) -> None:
        output = self.run_cli(
            'COMMIT before\nINIT "Alice\nINIT "Alice Kim"\nINIT Bob\n'
            'SWITCH missing\nPATH absent also-absent\nSEARCH --author=\n'
            'LOG --sort-by name\nSEARCH too many\nWHAT\nLOG\n'
            'BRANCH other\nCOMMIT First\nSWITCH other\nCOMMIT Second\n'
            'PATH 00000001 00000002\nANCESTORS 00000002\n'
            'SEARCH absent\nEXIT\nCOMMIT "after exit"\n'
        )
        for text in (
            "Repository not initialized", "Repository already initialized",
            "Unknown branch: missing", "Unknown commit: absent", "Unknown command: WHAT",
            "No commits", "No path", "No ancestors", "Found 0 commit(s)",
            "[main 00000001] First", "[other 00000002] Second",
        ):
            self.assertIn(text, output)
        self.assertEqual(output.count("Invalid args"), 4)
        self.assertNotIn("after exit", output)

    def test_log_options_use_date_and_author_keys(self) -> None:
        shell = main.MiniGitShell()
        shell.repository = repo = main.Repository("Zoe")
        later = datetime(2026, 2, 1, tzinfo=timezone.utc)
        earlier = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with patch("main.datetime") as clock:
            clock.now.side_effect = [later, later, earlier]
            first = repo.commit("First")
            repo.author = "Alice"
            second = repo.commit("Second")
            repo.author = "Zoe"
            third = repo.commit("Third")

        cases = {
            "log": [first.hash, second.hash, third.hash],
            "log --sort-by=date": [third.hash, first.hash, second.hash],
            "log --sort-by=author": [second.hash, first.hash, third.hash],
        }
        for command, wanted in cases.items():
            with self.subTest(command=command):
                output = io.StringIO()
                with redirect_stdout(output):
                    shell.execute(command)
                hashes = [line.split()[1] for line in output.getvalue().splitlines()
                          if line.startswith("commit ")]
                self.assertEqual(hashes, wanted)

    def test_search_reads_only_indexed_commits(self) -> None:
        class NoFullScan(dict):
            def __iter__(self):
                raise AssertionError("SEARCH iterated all commits")

            items = keys = values = __iter__

        shell = main.MiniGitShell()
        shell.repository = repo = main.Repository("Alice Kim")
        hit = repo.commit("Fix export")
        repo.author = "Bob"
        repo.commit("Other work")
        repo.commits = NoFullScan(repo.commits)
        for command in ('search "fix export"', 'search --author="Alice Kim"'):
            with self.subTest(command=command):
                output = io.StringIO()
                with redirect_stdout(output):
                    shell.execute(command)
                self.assertEqual(output.getvalue(), f"Found 1 commit(s)\n  {hit.hash}: Fix export\n")

    def test_diff_reads_quoted_utf8_files_and_handles_invalid_input(self) -> None:
        with TemporaryDirectory() as directory:
            before = Path(directory) / "before text.txt"
            after = Path(directory) / "after text.txt"
            invalid = Path(directory) / "invalid text.txt"
            missing = Path(directory) / "missing text.txt"
            before.write_bytes("공통\r\n삭제\r\n".encode("utf-8-sig"))
            after.write_bytes("공통\n추가".encode("utf-8"))
            invalid.write_bytes(b"\xff")
            output = self.run_cli(
                f'diff "{before.as_posix()}" "{after.as_posix()}"\n'
                f'diff "{invalid.as_posix()}" "{after.as_posix()}"\n'
                f'diff "{before.as_posix()}" "{missing.as_posix()}"\nquit\n'
            )
        self.assertIn("  공통\n- 삭제\n+ 추가", output)
        self.assertIn("Invalid UTF-8:", output)
        self.assertIn("Cannot read file:", output)

    def test_benchmark_prints_two_nonnegative_measures_for_three_sizes(self) -> None:
        output = self.run_cli("benchmark\nexit\n")
        self.assertIn("Merge sort    Insertion sort (ms)", output)
        rows = [line.split() for line in output.splitlines() if line.lstrip()[:1].isdigit()]
        self.assertEqual([int(row[0]) for row in rows], [256, 1024, 4096])
        for row in rows:
            self.assertEqual(len(row), 3)
            self.assertTrue(all(float(measure) >= 0 for measure in row[1:]))


if __name__ == "__main__":
    unittest.main()
