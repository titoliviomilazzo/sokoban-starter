# 오목 코드 대결: Claude Opus vs Gemini Neon

두 모델이 같은 문제지(`prompt.md`)를 받아 오목 AI를 한 번씩 작성하고, 그 코드끼리 대국합니다.

## 실행

```bash
cd omok/duel
python arena.py
```

- 시작 배치 10개를 흑백 바꿔 두어 총 20판입니다. `--openings N`으로 바꿀 수 있습니다.
- `--jobs 3`처럼 동시에 둘 수 있습니다. CPU 코어 수보다 작게 잡으세요.
- 리플레이는 `results/replay.html`에 저장되고 브라우저로 열립니다(`--no-visual`로 생략).

## 파일

- `prompt.md`: 문제지
- `entries/`: 제출 코드와 Gemini 응답 원문·메타데이터
- `generate_gemini.py`: Gemini 제출본 생성 (`GEMINI_API_KEY` 필요)
- `arena.py`, `worker.py`, `check.py`: 대국 진행, 프로세스 격리, 규칙 검사

## 결과를 읽을 때 주의

- **작성 조건이 완전히 같지는 않습니다.** Gemini는 API로 문제지만 받았습니다. Claude는 이 저장소를 읽고 문제지와 대국장을 만든 Claude Code 세션에서 작성했습니다.
- Claude 제출본은 Gemini 코드를 받기 전에 작성했고, 두 제출본 모두 결과를 보고 고치지 않았습니다.
- 모델당 코드 하나의 비교이므로, 판 수를 늘려도 모델 전체의 실력 차이로 일반화할 수 없습니다.
- 시간 제한이 있어 PC 성능과 부하에 따라 결과가 달라질 수 있습니다.
- `check.py`와 프로세스 분리는 완전한 보안 샌드박스가 아닙니다. 출처를 모르는 코드는 실행하지 마세요.
