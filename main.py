"""In-memory commit history, branch management, and graph queries."""

import argparse
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from random import Random
import shlex
from shutil import get_terminal_size
from textwrap import wrap
from time import perf_counter_ns
from typing import Callable, Iterable, Iterator, Sequence, TypeVar
from unicodedata import category, east_asian_width


class CommandError(Exception):
    """An input or repository error the REPL can report and recover from."""


@dataclass(frozen=True)
class Commit:
    """Immutable metadata and edges from this commit to its parents."""

    hash: str
    message: str
    author: str
    timestamp: datetime
    parents: tuple[str, ...]


class InvertedIndex:
    """Ordered postings for exact authors, words, and contiguous phrases."""

    def __init__(self) -> None:
        self.by_author: dict[str, list[str]] = defaultdict(list)
        self.by_keyword: dict[str, dict[str, None]] = defaultdict(dict)
        self.tokens: dict[str, tuple[str, ...]] = {}

    def add(self, commit: Commit) -> None:
        words = tuple(commit.message.lower().split())
        self.tokens[commit.hash] = words
        self.by_author[commit.author].append(commit.hash)
        for word in dict.fromkeys(words):
            self.by_keyword[word][commit.hash] = None

    def find_author(self, author: str) -> Iterator[str]:
        yield from self.by_author.get(author, ())

    def find_keyword(self, keyword: str) -> Iterator[str]:
        phrase = tuple(keyword.lower().split())
        if not phrase:
            return
        if len(phrase) == 1:
            yield from self.by_keyword.get(phrase[0], {})
            return

        width = len(phrase)
        postings = [self.by_keyword.get(word, {}) for word in dict.fromkeys(phrase)]
        for commit_hash in min(postings, key=len):
            if all(commit_hash in matches for matches in postings):
                words = self.tokens[commit_hash]
                if any(words[i:i + width] == phrase for i in range(len(words) - width + 1)):
                    yield commit_hash


def walk_graph(
    start: str,
    neighbors: Callable[[str], Iterable[str]],
    *,
    depth_first: bool = False,
    stop_at: str | None = None,
) -> dict[str, int]:
    """Record discovery depths using a FIFO queue or a LIFO stack.

    Return once stop_at has been discovered if an end point is supplied.
    """
    depths = {start: 0}
    frontier = deque([start])
    take_next = frontier.pop if depth_first else frontier.popleft
    while frontier and (stop_at is None or stop_at not in depths):
        current = take_next()
        next_depth = depths[current] + 1
        for neighbor in neighbors(current):
            if neighbor not in depths:
                depths[neighbor] = next_depth
                frontier.append(neighbor)
    return depths


class Repository:
    """Keep branch tips, the commit DAG, and its search index in memory."""

    def __init__(self, author: str) -> None:
        self.author = author
        self.current_branch = "main"
        self.branches: dict[str, str | None] = {"main": None}
        self.commits: dict[str, Commit] = {}
        self.children: dict[str, list[str]] = {}
        self.index = InvertedIndex()
        self._numbers = count(1)

    @property
    def head(self) -> str | None:
        return self.branches[self.current_branch]

    def branch(self, name: str) -> None:
        if name in self.branches:
            raise CommandError(f"Branch already exists: {name}")
        self.branches[name] = self.head

    def _tip_of(self, name: str) -> str | None:
        if name not in self.branches:
            raise CommandError(f"Unknown branch: {name}")
        return self.branches[name]

    def switch(self, name: str) -> None:
        self._tip_of(name)
        self.current_branch = name

    def _record(self, message: str, parents: tuple[str, ...]) -> Commit:
        """Link only to existing commits, keeping all edges acyclic."""
        # Hex formatting pads small IDs and keeps every digit as the counter grows.
        commit_hash = f"{next(self._numbers):08x}"
        commit = Commit(commit_hash, message, self.author, datetime.now(timezone.utc), parents)
        self.commits[commit_hash] = commit
        self.children[commit_hash] = []
        for parent in parents:
            self.children[parent].append(commit_hash)
        self.index.add(commit)
        self.branches[self.current_branch] = commit_hash
        return commit

    def commit(self, message: str) -> Commit:
        head = self.head
        return self._record(message, () if head is None else (head,))

    def merge(self, name: str) -> Commit:
        """Advance the current branch with an edge to each distinct tip."""
        target = self._tip_of(name)
        head = self.head
        if target is None or head is None:
            raise CommandError("Cannot merge: both branches need a commit")
        if target == head:
            raise CommandError("Cannot merge: branch tips are identical")
        return self._record(f"Merge branch {name}", (head, target))

    def _require_commit(self, commit_hash: str) -> Commit:
        if commit_hash not in self.commits:
            raise CommandError(f"Unknown commit: {commit_hash}")
        return self.commits[commit_hash]

    def topological_log(self) -> Iterator[Commit]:
        """Visit all branches with Kahn's algorithm, emitting parents first."""
        outstanding = {item.hash: len(item.parents) for item in self.commits.values()}
        ready = deque(commit_hash for commit_hash, degree in outstanding.items() if degree == 0)
        while ready:
            commit_hash = ready.popleft()
            yield self.commits[commit_hash]
            for child in self.children[commit_hash]:
                outstanding[child] -= 1
                if outstanding[child] == 0:
                    ready.append(child)

    def _parents(self, commit_hash: str) -> tuple[str, ...]:
        return self.commits[commit_hash].parents

    def _neighbors(self, commit_hash: str) -> Iterator[str]:
        yield from self._parents(commit_hash)
        yield from self.children[commit_hash]

    def path(self, start: str, end: str) -> list[str] | None:
        """Find distance to the target by BFS, then take the least valid next hash."""
        self._require_commit(start)
        self._require_commit(end)
        distances = walk_graph(end, self._neighbors, stop_at=start)
        if start not in distances:
            return None

        route = [start]
        while route[-1] != end:
            current = route[-1]
            next_distance = distances[current] - 1
            route.append(min(n for n in self._neighbors(current) if distances.get(n) == next_distance))
        return route

    def ancestors(self, commit_hash: str) -> Iterator[str]:
        """Yield each proper ancestor once in ascending lexicographic hash order."""
        self._require_commit(commit_hash)
        reached = walk_graph(commit_hash, self._parents, depth_first=True)
        del reached[commit_hash]
        yield from merge_sort(reached, key=str)


Item = TypeVar("Item")
SortKey = int | str | datetime


def merge_sort(values: Iterable[Item], key: Callable[[Item], SortKey]) -> list[Item]:
    """Return a stable sort by merging adjacent runs of doubling width."""
    source = [(key(item), item) for item in values]
    target = source.copy()
    width = 1
    while width < len(source):
        for start in range(0, len(source), 2 * width):
            left = start
            middle = min(start + width, len(source))
            right = middle
            stop = min(start + 2 * width, len(source))
            for index in range(start, stop):
                if right < stop and (left == middle or source[right][0] < source[left][0]):
                    target[index] = source[right]
                    right += 1
                else:
                    target[index] = source[left]
                    left += 1
        source, target = target, source
        width *= 2
    return [item for _, item in source]


def insertion_sort(values: Iterable[Item], key: Callable[[Item], SortKey]) -> list[Item]:
    """Return a stable sort by shifting larger elements in the sorted prefix."""
    items = [(key(item), item) for item in values]
    for index in range(1, len(items)):
        current = items[index]
        position = index
        while position and current[0] < items[position - 1][0]:
            items[position] = items[position - 1]
            position -= 1
        items[position] = current
    return [item for _, item in items]


def line_diff(before: Sequence[str], after: Sequence[str]) -> Iterator[tuple[str, str]]:
    """Align a longest common subsequence of lines to mark additions and deletions."""
    lengths = [[0] * (len(after) + 1) for _ in range(len(before) + 1)]
    for i in range(len(before) - 1, -1, -1):
        for j in range(len(after) - 1, -1, -1):
            if before[i] == after[j]:
                lengths[i][j] = 1 + lengths[i + 1][j + 1]
            else:
                lengths[i][j] = max(lengths[i + 1][j], lengths[i][j + 1])

    i = j = 0
    while i < len(before) and j < len(after):
        if before[i] == after[j]:
            yield " ", before[i]
            i += 1
            j += 1
        elif lengths[i + 1][j] >= lengths[i][j + 1]:
            yield "-", before[i]
            i += 1
        else:
            yield "+", after[j]
            j += 1
    for line in before[i:]:
        yield "-", line
    for line in after[j:]:
        yield "+", line


def benchmark_sorts(
    sizes: Sequence[int] = (256, 1024, 4096), trials: int = 3,
) -> Iterator[tuple[int, float, float]]:
    """Measure mean milliseconds on identical seeded inputs, including key creation."""
    random = Random(42)
    for size in sizes:
        values = [random.randrange(size) for _ in range(size)]
        merge_ns = insertion_ns = 0
        for _ in range(trials):
            start = perf_counter_ns()
            merged = merge_sort(values, key=int)
            merge_ns += perf_counter_ns() - start

            start = perf_counter_ns()
            inserted = insertion_sort(values, key=int)
            insertion_ns += perf_counter_ns() - start
            if merged != inserted:
                raise RuntimeError("Sort results disagree")

        yield size, merge_ns / trials / 1_000_000, insertion_ns / trials / 1_000_000


def read_lines(filename: str) -> list[str]:
    """Read UTF-8 lines with universal newline handling for DIFF."""
    try:
        with Path(filename).open(encoding="utf-8-sig") as handle:
            return [line.removesuffix("\n") for line in handle]
    except UnicodeDecodeError as error:
        raise CommandError(f"Invalid UTF-8: {filename}") from error
    except (OSError, ValueError) as error:
        raise CommandError(f"Cannot read file: {filename}") from error


def require_args(args: list[str], amount: int) -> None:
    if len(args) != amount or any(not value.strip() for value in args):
        raise CommandError("Invalid args")


def text_lines(text: str, width: int) -> Iterator[str]:
    """Wrap terminal text by physical columns, using a space when one fits."""
    text = text.expandtabs(4).strip()
    start = end = columns = 0
    last_space = -1
    while end < len(text):
        character = text[end]
        kind = category(character)
        cells = 0 if kind.startswith("M") or kind == "Cf" else 1
        if cells and east_asian_width(character) in ("F", "W"):
            cells = 2
        if columns + cells > width and start < end:
            stop = last_space if last_space > start and not character.isspace() else end
            yield text[start:stop].rstrip()
            start = stop
            while start < len(text) and text[start].isspace():
                start += 1
            end = start
            columns = 0
            last_space = -1
            continue
        if character.isspace():
            last_space = end
        columns += cells
        end += 1
    if start < end:
        yield text[start:end]


def print_text(text: str, width: int, indent: str = "  ") -> None:
    for line in text_lines(text, max(1, width - len(indent))):
        print(f"{indent}{line}")


def print_hashes(label: str, hashes: Iterable[str], width: int | None, separator: str = " ") -> None:
    """Show graph results while keeping each hash intact at narrow widths."""
    values = separator.join(hashes)
    line = f"{label}: {values}"
    if width is None or len(line) <= width:
        print(line)
        return
    print(f"{label}:")
    for row in wrap(values, width=max(1, width - 2), break_long_words=False, break_on_hyphens=False):
        print(f"  {row}")


def print_log(commits: Iterable[Commit], compact_width: int | None = None) -> None:
    """Show each commit with its author, timestamp, and parent hashes."""
    printed = False
    for commit in commits:
        if compact_width is None:
            print(f"commit {commit.hash} ({commit.author}, {commit.timestamp.isoformat()})")
            print(f"  {commit.message}")
            if len(commit.parents) > 1:
                print(f"  Parents: {' '.join(commit.parents)}")
        else:
            print("" if printed else "Commit history")
            print(commit.hash)
            print_text(commit.message, compact_width)
            timestamp = commit.timestamp.isoformat(sep=" ", timespec="seconds").replace("+00:00", "Z")
            print_text(f"{commit.author} / {timestamp}", compact_width)
            if commit.parents:
                print_hashes("  Parents", commit.parents, compact_width)
            else:
                print("  Root commit")
        printed = True
    if not printed:
        print("No commits")


class MiniGitShell:
    """Parse one line and map REPL commands to the repository and algorithms."""

    def __init__(self, compact_width: int | None = None) -> None:
        self.repository: Repository | None = None
        self.compact_width = compact_width

    def execute(self, line: str) -> bool:
        """Run a command and return True only when the session should exit."""
        try:
            tokens = shlex.split(line)
        except ValueError as error:
            raise CommandError("Invalid args") from error
        if not tokens:
            return False

        command, *args = tokens
        command = command.upper()
        match command:
            case "EXIT" | "QUIT":
                require_args(args, 0)
                return True
            case "INIT":
                require_args(args, 1)
                if self.repository is not None:
                    raise CommandError("Repository already initialized")
                self.repository = Repository(args[0])
                print("Initialized repository.\nCurrent branch: main")
                print(f"Current user: {self.repository.author}")
            case "DIFF":
                require_args(args, 2)
                for marker, text in line_diff(read_lines(args[0]), read_lines(args[1])):
                    print(f"{marker} {text}")
            case "BENCHMARK":
                require_args(args, 0)
                print("Items    Merge sort    Insertion sort (ms)")
                for size, merge_ms, insertion_ms in benchmark_sorts():
                    print(f"{size:>5}  {merge_ms:>12.3f}  {insertion_ms:>16.3f}")
            case _:
                self._repository_command(command, args)
        return False

    def _repository_command(self, command: str, args: list[str]) -> None:
        count_by_command = {
            "BRANCH": 1, "SWITCH": 1, "COMMIT": 1, "MERGE": 1,
            "LOG": 0, "PATH": 2, "ANCESTORS": 1, "SEARCH": 1,
        }
        if command not in count_by_command:
            raise CommandError(f"Unknown command: {command}")
        expected = count_by_command[command]
        if command == "LOG" and args:
            if args not in (["--sort-by=date"], ["--sort-by=author"]):
                raise CommandError("Invalid args")
            expected = 1
        require_args(args, expected)

        repo = self.repository
        if repo is None:
            raise CommandError("Repository not initialized")
        match command:
            case "BRANCH":
                repo.branch(args[0])
                print(f"Created branch: {args[0]}")
            case "SWITCH":
                repo.switch(args[0])
                print(f"Switched to branch: {args[0]}")
            case "COMMIT" | "MERGE":
                commit = repo.commit(args[0]) if command == "COMMIT" else repo.merge(args[0])
                print(f"[{repo.current_branch} {commit.hash}] {commit.message}")
                if command == "MERGE":
                    print(f"Parents: {' '.join(commit.parents)}")
            case "LOG":
                commits: Iterable[Commit]
                if not args:
                    commits = repo.topological_log()
                elif args[0] == "--sort-by=date":
                    commits = merge_sort(repo.commits.values(), key=lambda item: item.timestamp)
                else:
                    commits = merge_sort(repo.commits.values(), key=lambda item: item.author)
                print_log(commits, self.compact_width)
            case "PATH":
                route = repo.path(*args)
                if route:
                    print_hashes("Path", route, self.compact_width, separator=" -> ")
                else:
                    print("No path")
            case "ANCESTORS":
                parents = list(repo.ancestors(args[0]))
                if parents:
                    print_hashes("Ancestors", parents, self.compact_width)
                else:
                    print("No ancestors")
            case "SEARCH":
                query = args[0]
                if query.startswith("--author="):
                    author = query.removeprefix("--author=")
                    require_args([author], 1)
                    matches = repo.index.find_author(author)
                elif query.startswith("--"):
                    raise CommandError("Invalid args")
                else:
                    matches = repo.index.find_keyword(query)
                hashes = list(matches)
                print(f"Found {len(hashes)} commit(s)")
                for commit_hash in hashes:
                    message = repo.commits[commit_hash].message
                    if self.compact_width is None:
                        print(f"  {commit_hash}: {message}")
                    else:
                        print(f"  {commit_hash}")
                        print_text(message, self.compact_width, indent="    ")


def main(argv: Sequence[str] | None = None) -> int:
    """Read commands until quit, exit, or end of input."""
    parser = argparse.ArgumentParser(description="Explore an in-memory commit history.")
    parser.add_argument(
        "--view", choices=("standard", "compact"), default="standard",
        help="presentation for history, search, and graph queries",
    )
    options = parser.parse_args(argv)
    compact_width = get_terminal_size().columns if options.view == "compact" else None
    shell = MiniGitShell(compact_width=compact_width)
    while True:
        try:
            if shell.execute(input("mini-git> ")):
                return 0
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print()
            return 130
        except CommandError as error:
            print(error)


if __name__ == "__main__":
    raise SystemExit(main())
