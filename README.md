# Mini Git

**파일이 언제 어떻게 바뀌었는지 기록하는 작은 프로그램 만들기**

터미널에서 커밋을 기록하고 브랜치를 나눈 뒤, 커밋 그래프의 조상과 최단 경로를 탐색합니다. 코디세이 자료구조와 알고리즘 미션의 Python 실습입니다.

`Python 3.10+` · 표준 라이브러리 · 세션 메모리

<!-- codyssey:toc:start -->
[빠른 시작](#빠른-시작) · [주요 기능](#주요-기능) · [보너스 미션 수행 결과](#보너스-미션-수행-결과) · [커밋 그래프와 알고리즘](#커밋-그래프와-알고리즘) · [정렬 성능](#정렬-성능) · [검증](#검증)
<!-- codyssey:toc:end -->

## 빠른 시작

```sh
python main.py
```

`mini-git>` 프롬프트에 한 줄씩 입력합니다. 명령어는 대소문자를 섞어 쓸 수 있습니다. 공백이 들어간 이름이나 메시지는 따옴표로 감쌉니다.

```text
init "Alice Kim"
commit "Initial commit"
branch feature
switch feature
commit "Add login feature"
switch main
commit "Add payment feature"
merge feature
path 00000004 00000001
search "LOGIN FEATURE"
```

위 순서로 실행했을 때의 출력 중 일부입니다.

```text
mini-git> [main 00000004] Merge branch feature
Parents: 00000003 00000002
mini-git> Path: 00000004 -> 00000002 -> 00000001
mini-git> Found 1 commit(s)
  00000002: Add login feature
```

`init`은 세션에서 한 번 실행합니다. `quit` 또는 `exit`로 종료하면 메모리에 있던 커밋과 브랜치 기록도 사라집니다.

## 주요 기능

| 작업 | 명령 | 동작 |
| --- | --- | --- |
| 초기화 및 기록 | `INIT "Alice Kim"` · `COMMIT "Add login feature"` | `main`을 만들고 커밋마다 전체 해시를 출력합니다. |
| 분기 및 전환 | `BRANCH feature` · `SWITCH feature` | 현재 커밋을 가리키는 브랜치를 만들고 작업 브랜치를 옮깁니다. |
| 로그 | `LOG` · `LOG --sort-by=date` · `LOG --sort-by=author` | 기본 로그는 부모를 먼저 보여 줍니다. 옵션을 쓰면 해당 기준의 오름차순으로 출력합니다. |
| 그래프 탐색 | `PATH 00000004 00000001` · `ANCESTORS 00000004` | 무방향 최단 경로 또는 중복 없는 모든 조상을 보여 줍니다. |
| 검색 | `SEARCH "login feature"` · `SEARCH --author="Alice Kim"` | 키워드와 작성자를 각 역색인에서 조회합니다. 작성자는 이름 전체와 대소문자가 일치해야 합니다. |

경로가 끊겨 있으면 `No path`가 나옵니다. 잘못된 문법, 브랜치, 커밋은 각각 `Invalid args`, `Unknown branch: <name>`, `Unknown commit: <hash>`로 표시합니다. 오류가 나도 프롬프트에서 계속 작업할 수 있습니다.

## 보너스 미션 수행 결과

- **파일 비교**는 `diff "before.txt" "after.txt"`로 실행합니다. UTF-8 텍스트의 공통 줄에는 공백, 빠진 줄에는 `-`, 새 줄에는 `+`를 붙입니다. [DIFF 테스트](tests/test_mini_git.py#L253)
- **브랜치 병합**은 `merge feature`로 실행합니다. 현재와 대상 브랜치의 팁을 순서대로 부모에 기록하고 현재 브랜치를 병합 커밋으로 이동합니다. [MERGE 테스트](tests/test_mini_git.py#L95)
- **정렬 성능 비교**는 프롬프트에서 `benchmark`를 실행합니다. 병합 정렬과 삽입 정렬의 결과가 일치하는지 확인하고 세 입력 크기의 실행 시간을 보여 줍니다. [BENCHMARK 테스트](tests/test_mini_git.py#L271)

<details>
<summary>코디세이 계약과 검증 근거</summary>

<!-- codyssey:bonus:start -->
| 보너스 과제 | 구현과 실행 | 검증과 상태 |
| --- | --- | --- |
| `G-001` 줄 단위 파일 비교 | Diff(간단 비교) 추가 diff &lt;file1&gt; &lt;file2&gt; 명령을 추가해 두 텍스트 파일을 줄 단위로 비교한다. 추가/삭제/공통 줄을 구분해 출력한다. · diff "before.txt" "after.txt" · [main.py](main.py) | VERIFIED · 공백 경로와 UTF-8 텍스트 비교 테스트 · 공통·삭제·추가 출력 단언 · R-021 VERIFIED · R-022 VERIFIED · [test_mini_git.py](tests/test_mini_git.py) · `E-e9454c15a9044e0b935f7d968f4431f2` |
| `G-002` 브랜치 병합 | Merge(브랜치 병합) 흉내내기 merge &lt;branch_name&gt; 명령을 추가한다. 부모가 2개인 merge commit을 생성한다(현재 브랜치의 HEAD와 대상 브랜치의 HEAD를 부모로). · merge feature · [main.py](main.py) | VERIFIED · 병합 명령과 새 팁 생성 테스트 · 부모 두 개와 대상 브랜치 팁 검사 · R-023 VERIFIED · R-024 VERIFIED · [test_mini_git.py](tests/test_mini_git.py) · `E-e9454c15a9044e0b935f7d968f4431f2` |
| `G-003` 정렬 성능 비교 | 정렬 알고리즘 성능 비교 서로 다른 정렬 알고리즘을 2개 이상 구현하고, 입력 크기에 따른 실행 시간을 비교한다. · benchmark · [main.py](main.py) | VERIFIED · 같은 난수 입력 3회 평균을 크기별 실측하고 두 정렬 결과 일치 검사 · R-025 VERIFIED · [test_mini_git.py](tests/test_mini_git.py) · `E-e9454c15a9044e0b935f7d968f4431f2` |
<!-- codyssey:bonus:end -->

</details>

## 커밋 그래프와 알고리즘

빠른 시작 예시의 커밋 그래프입니다. 화살표는 커밋에서 부모 커밋을 향합니다.

```mermaid
flowchart LR
    M["00000004 · main"] --> P["00000003 · payment"]
    M --> F["00000002 · feature"]
    P --> R["00000001 · initial"]
    F --> R
```

**DAG와 로그.** 각 커밋에는 해시, 메시지, 작성자, UTC 시간, 부모 해시를 기록합니다. 해시는 세션 내 증가 카운터를 16진수로 표현합니다. 새 커밋에서 이미 존재하는 커밋으로만 부모 간선을 만들기 때문에 순환이 생길 수 없습니다. 해시맵으로 커밋을 평균 `O(1)`에 찾습니다. 기본 로그는 Kahn 위상 정렬로 부모가 모두 출력된 커밋을 큐에 넣습니다. 커밋 수를 `V`, 간선 수를 `E`라 하면 `O(V + E)`입니다.

**최단 경로와 조상.** `PATH`는 부모와 자식 양쪽을 이웃으로 보며, 도착점에서 BFS로 거리를 기록합니다. 출발점에서는 거리가 1씩 줄어드는 이웃 중 가장 작은 해시를 선택합니다. 첫 번째로 달라지는 해시가 경로의 사전순을 결정하므로 같은 길이의 경로 중 가장 작은 경로가 됩니다. 전체 비용은 `O(V + E)`입니다. `ANCESTORS`는 부모 링크만 따라 DFS를 수행하고 방문 집합으로 공통 조상을 한 번만 출력합니다.

**역색인.** 메시지를 공백으로 나누고 소문자 토큰을 해당 커밋 해시에 연결합니다. 단일 토큰과 작성자 검색은 해시맵에서 곧바로 후보 목록을 찾아, 검색어 정규화를 제외하면 평균 `O(1 + k)`입니다. 여기서 `k`는 결과 수입니다. 따옴표로 묶은 여러 단어는 가장 짧은 후보 목록을 기준으로 교집합을 좁힌 뒤, 토큰이 순서대로 붙어 있는지 확인합니다. 전체 메시지를 차례로 읽는 비용을 후보 확인으로 줄입니다.

**파일 비교.** `DIFF`는 최장 공통 부분 수열을 찾아 공통 줄을 맞춥니다. 줄 수가 각각 `m`, `n`일 때 시간과 메모리가 `O(mn)`이므로 작은 텍스트 파일에 적합합니다.

## 정렬 성능

두 정렬은 동률인 항목의 입력 순서를 유지합니다. 날짜·작성자 로그에는 병합 정렬을 사용합니다.

| 알고리즘 | 평균 | 최악 | 안정 정렬 | 보조 공간 |
| --- | --- | --- | --- | --- |
| 병합 정렬 | `O(n log n)` | `O(n log n)` | 예 | `O(n)` |
| 삽입 정렬 | `O(n²)` | `O(n²)` | 예 | `O(n)` |

삽입 정렬의 정렬 루프는 배열 안에서 밀어 넣으며, 이 구현은 입력 보존과 비교 키 저장을 위해 별도 배열을 만듭니다. 두 알고리즘 모두 Python의 `sorted()`와 `list.sort()` 호출 없이 구현했습니다.

Windows 11과 Python 3.12.14에서 `BENCHMARK`로 측정했습니다. 고정 시드의 동일한 난수 목록을 크기마다 두 알고리즘에 입력했고, 비교 키를 만드는 시간까지 포함한 3회 평균을 표시했습니다.

| 입력 개수 | 병합 정렬 (ms) | 삽입 정렬 (ms) |
| ---: | ---: | ---: |
| 256 | 0.160 | 0.645 |
| 1,024 | 0.899 | 13.276 |
| 4,096 | 4.405 | 227.439 |

## 검증

```sh
python -m unittest discover -s tests -v
```

Python 3.12.14에서 자동 테스트 **17개를 통과**했습니다. 따옴표와 한글 입력, 분기와 병합, 최단 경로 동률과 단절, 안정 정렬, 역색인 검색, 세 보너스를 검증합니다.

- [main.py](main.py)에는 REPL, 커밋과 저장소, 탐색, 역색인, 정렬과 파일 비교가 있습니다.
- [tests/test_mini_git.py](tests/test_mini_git.py)에서 알고리즘 단언과 실제 REPL 실행 테스트를 확인할 수 있습니다.
