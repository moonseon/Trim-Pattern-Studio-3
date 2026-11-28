# Trim Pattern Studio

CATIA 등으로 설계된 3D 제품(자동차 시트, 소파 등)의 **STEP 파일**에서 외관 트림의 **2D 재단 패턴을 자동 생성**하는 프로그램입니다.
상용 플래트닝 엔진 없이 자체 ARAP 엔진(오픈소스 라이브러리 기반)으로 동작하며, **데스크톱 프로그램(Windows)** 과 **웹 버전(Streamlit)** 이 같은 엔진(`trimcore`)을 사용합니다.

| 데스크톱 (R4.0) | 웹 (Streamlit) |
|---|---|
| ![desktop](docs/desktop_3d_panels.png) | ![web](docs/web_app.png) |

## 처리 흐름

STEP 입력 → 트림 바디 자동 판정 → 보이는 면 / 뒷면 구분 → 패널 자동 제안 → 플래트닝(ARAP) → 시접·노치·식서 → 봉제선 길이 검증 → DXF / SVG / PDF / 리포트

## 주요 기능

- STEP 바디 분석, **트림/구조물 자동 판정** (규칙 기반, 사용자 확인·수정 가능)
- **3D 형상 표시** (바디 / 생성 후 패널별 색상)
- 패널 자동 제안: 이웃 CAD 면의 꺾임각과 펼친 뒤 변형률 기준으로 병합
- 자체 **ARAP 플래트닝 엔진** (원통·원뿔 0% 오차 검증)
- 시접(기본 10 mm), **매칭 노치**(N# 번호), 식서, 라벨
- **봉제선 길이 검증**: 맞닿는 패널의 봉제선 길이 비교, 1% 이상 차이 표시
- 출력: DXF(레이어 CUT/STITCH/NOTCH/GRAIN/TEXT), SVG, A0 실제 크기 PDF, 확인용 PDF, A4 분할 PDF, 그림 5종, JSON 리포트, 작업 이력
- 결과 보기(요약표·그림·PDF 쪽 넘김)와 **다운로드**(개별 파일 / 전체 ZIP)
- **예제 열기**: `examples/` 폴더의 STEP 파일(최대 10개)을 목록에서 바로 열기

## 1. 데스크톱 프로그램 (Windows)

1. Python 3.12 설치 (설치 시 "Add python.exe to PATH", "tcl/tk and IDLE" 체크)
2. 저장소를 내려받아 압축 해제 (GitHub: Code → Download ZIP)
3. **`run.bat`** 더블클릭
   - 처음 한 번: 폴더 안에 `.venv`를 만들고 `requirements-desktop.txt`의 라이브러리를 설치 (인터넷 필요)
   - 이후: 바로 실행. 새 버전으로 바꾸면 필요한 라이브러리를 자동으로 추가 설치
4. 오류 확인용: `run_debug.bat`

## 2. 웹 버전 (Streamlit)

### 로컬 실행
```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

### Streamlit Community Cloud 배포
1. 이 폴더를 GitHub 저장소로 올립니다
   ```bash
   git init
   git add .
   git commit -m "Trim Pattern Studio"
   git branch -M main
   git remote add origin https://github.com/<계정>/<저장소>.git
   git push -u origin main
   ```
2. https://share.streamlit.io → **Create app** → 저장소·브랜치 선택, Main file: `streamlit_app.py`
3. **Advanced settings → Python version: 3.12** 선택 후 Deploy
   - `requirements.txt`(Python 라이브러리)와 `packages.txt`(시스템 라이브러리 libGL 등)가 자동 설치됩니다
   - 첫 배포는 라이브러리 설치로 수 분 걸립니다

### 웹 버전 사용
화면은 윈도우 프로그램처럼 **한 화면**으로 구성되어 페이지 스크롤이 없습니다.
왼쪽 사이드바 = 입력·설정·**데이터 생성**·진행 로그, 오른쪽 = 화면 전환 **[3D 형상 / 바디] · [결과 보기]**.

1. 사이드바에서 STEP **파일 업로드** 또는 **예제 열기**
2. **3D 형상 / 바디**: 바디 목록에서 트림 체크·코드·이름 수정
   - 표 맨 앞 **강조** 칸을 체크하면 해당 트림이 **노란색으로 강조**, 나머지는 반투명 (위쪽 선택칸과 연동)
   - 패널 표시 상태에서는 체크한 바디의 패널들이 강조되고, 위 선택칸에서 패널을 개별 선택할 수도 있음
   - **선택만** 체크 시 선택 부분만 표시
3. 설정(시접, 노치, 병합 기준) 후 **데이터 생성** → 완료되면 자동으로 결과 보기로 전환
4. **결과 보기**: 왼쪽 파일 목록, 오른쪽 요약표 · 그림 · PDF(쪽 넘김) · **⬇ 다운로드**(선택 파일 / 전체 ZIP)

※ 3D·표·결과 칸 크기는 **브라우저 창 높이에 자동으로 맞춰지며**, 창 크기를 바꾸면 다시 맞춥니다.
   고정 크기를 원하면 *패널 병합 기준 · 정밀도 · 화면 → 화면 크기*에서 1080p / 900p / 768p 선택.

## 예제 데이터

`examples/` 폴더에 데모용 STEP 파일(.stp / .step)을 **최대 10개** 넣어 두면, 데스크톱의 **예제 열기…** 와 웹의 **예제 열기**에 목록으로 표시됩니다.
같은 이름의 `.txt` 파일을 두면 첫 줄이 설명으로 표시됩니다 (예: `seat_front.stp` + `seat_front.txt`).

> ⚠️ 공개 저장소에는 회사 기밀 CAD 데이터를 올리지 마세요. 공개 모델을 쓸 때는 각 모델의 라이선스를 확인하세요. GitHub는 100 MB 이상 파일을 받지 않습니다.

## 폴더 구성

```
streamlit_app.py          웹 버전 (Streamlit)
app.py                    데스크톱 GUI (tkinter)
viewer3d.py               데스크톱 3D 뷰어 (OpenGL)
results_view.py           데스크톱 결과 보기 탭 (그림·PDF·다운로드)
examples_dialog.py        데스크톱 예제 열기 창
run_cli.py                명령줄 실행: python run_cli.py model.stp output
trimcore/                 공통 엔진
  step_io.py              STEP 읽기·삼각분할 (OpenCASCADE)
  classify.py             트림 바디 판정, 면 구분 (레이 캐스팅)
  panels.py               패널 자동 제안
  flatten_core.py         자체 ARAP 플래트닝 엔진
  pattern.py              시접·노치·봉제선 검증
  sheets.py, pattern_io.py  DXF / SVG / PDF 출력
  figures.py              결과 그림
  pipeline.py             전체 처리 (analyze / generate)
examples/                 예제 STEP (사용자가 직접 넣음, 최대 10개)
docs/                     화면 캡처
requirements.txt          웹(Streamlit Cloud)용 라이브러리
requirements-desktop.txt  데스크톱용 라이브러리
packages.txt              Streamlit Cloud 시스템 라이브러리
.streamlit/config.toml    Streamlit 설정 (업로드 200 MB)
viewport/index.html       브라우저 창 높이 측정용 소형 컴포넌트 (화면 자동 맞춤)
run.bat, run_debug.bat    Windows 실행 파일
```

## 알려진 한계

- 봉제선 짝 찾기는 같은 바디 안에서만 (서로 다른 패드 사이는 다음 버전)
- 식서 방향은 패턴의 긴 방향으로 임시 표시 — 소재별 확인 필요
- 패널 합치기·나누기 화면(검토 모드)은 다음 버전
- PDF·DXF 라벨은 영문 (코드는 영문·숫자)
- 웹 버전은 서버 메모리를 사용하므로, 매우 큰 STEP(수십만 면)은 데스크톱 버전 권장

## 사용 라이브러리 (모두 오픈소스)

OpenCASCADE (cadquery-ocp, LGPL 2.1), libigl (MPL 2.0), trimesh / embreex, shapely, NumPy, SciPy, matplotlib,
PyOpenGL / pyopengltk (데스크톱), pypdfium2 (Apache-2.0 / BSD-3), Pillow, Streamlit, Plotly, pandas.
저장소 자체의 라이선스(LICENSE 파일)는 공개 범위에 맞게 정해서 추가하세요.
