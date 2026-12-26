오목(Gomoku) 대국 AI를 Python 파일 하나로 작성하세요. 다른 모델이 같은 문제를 받아 작성한 AI와 자동으로 대국합니다. 목표는 최대한 많이 이기는 것입니다.

## 인터페이스
- `choose_move(board, my_stone)` 함수를 정의하고 `(r, c)` 정수 튜플을 반환합니다.
- `board`는 11×11 정수 리스트입니다. 0은 빈 칸, 1은 흑, 2는 백입니다.
- `my_stone`은 1 또는 2입니다. 흑과 백을 모두 맡게 됩니다.

## 규칙
- 가로·세로·대각선으로 5개 이상 이으면 승리합니다. 6목 이상도 승리이고, 금수(3·3, 4·4 등)는 없습니다.
- 흑 1개와 백 1개가 중앙 부근에 무작위로 놓인 상태에서 흑부터 둡니다.
- 판이 가득 차면 무승부입니다.

## 제한
- 한 수에 1.0초(실제 경과 시간)까지 생각할 수 있습니다. 1.5초를 넘으면 그 판은 패배합니다.
- 예외가 발생하거나 빈 칸이 아닌 곳을 반환하면 그 판은 패배합니다.
- 새 판마다 새 프로세스에서 시작하며, 한 판 안에서는 모듈 전역 상태가 유지됩니다.
- Python 3.10 이상, CPU 1코어, 순수 Python으로 실행됩니다.
- import할 수 있는 모듈: `__future__`, `array`, `bisect`, `collections`, `copy`, `dataclasses`, `enum`, `functools`, `heapq`, `itertools`, `math`, `operator`, `random`, `time`, `typing`
- `open`, `exec`, `eval`, `compile`, `__import__`, `input`, `globals`, `getattr`, `setattr`, `vars`, `breakpoint`와 `__class__` 같은 이중 밑줄 속성은 사용할 수 없습니다.

## 제출
- 기회는 한 번이며, 제출한 코드는 수정 없이 그대로 대국에 사용합니다.
- 완성된 Python 코드 전체를 ```python 코드 블록 하나로만 답하세요.
