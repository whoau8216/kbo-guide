# ⚾ KBO 가이드 웹앱 — GitHub Pages 배포 가이드 (3분 완료)

PC·태블릿·스마트폰 어디서나 무료로 접속하고, 매일 밤 GitHub Actions가 최신 KBO 순위를 자동 업데이트하도록 배포하는 방법입니다.

---

## 1단계: GitHub에 새 저장소 만들기
1. [https://github.com/new](https://github.com/new) 에 접속합니다.
2. **Repository name**: `kbo-guide` 입력
3. 공개 설정: **Public** 선택 *(GitHub Pages 무료 사용을 위해 Public 필요)*
4. 아래 `Create repository` 클릭 → 생성된 저장소 주소(`https://github.com/<내아이디>/kbo-guide.git`)를 복사합니다.

---

## 2단계: 프로젝트 파일 올리기 (Push)
PowerShell에서 아래 명령어를 한 줄씩 입력하거나, 채팅창에 위 저장소 주소를 알려주시면 바로 올려드릴 수 있습니다.

```powershell
cd C:\Antigravity\kbo-guide
git remote add origin https://github.com/<내아이디>/kbo-guide.git
git branch -M main
git push -u origin main
```

---

## 3단계: GitHub Pages 켜기 (딱 1번)
1. GitHub 저장소 상단 탭에서 **Settings** → 왼쪽 메뉴 **Pages** 클릭
2. **Build and deployment → Source**: `Deploy from a branch` 선택
3. **Branch**: `main` / `/ (root)` 선택 후 **Save** 클릭
4. 1~2분 뒤 화면 상단에 표시되는 주소로 PC·모바일 어디서든 접속할 수 있습니다!
   - 접속 주소: `https://<내아이디>.github.io/kbo-guide/`

---

## 4단계: 스마트폰 홈 화면에 앱처럼 추가 (PWA)
- **아이폰 / 아이패드 (Safari)**: 공유 버튼(**□↑**) → **「홈 화면에 추가」**
- **갤럭시 / 안드로이드 (Chrome)**: 우측 상단 **⋮** → **「앱 설치」** 또는 **「홈 화면에 추가」**

---

## 자동 업데이트 확인 (GitHub Actions)
- 저장소 상단 **Actions** 탭 → **「KBO 최신 순위 자동 업데이트」**에서 매일 밤 23:30 KST 자동 실행 기록을 볼 수 있습니다.
- 시즌 중 바로 갱신하고 싶을 때는 **Run workflow** 버튼을 누르면 즉시 최신 순위가 반영됩니다.
