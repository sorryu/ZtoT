# backend — Rust 메인 서버

Actix-web 기반 공개 REST API 서버. 입력 한도·시간 제한, Python 모듈(`../compute`) 호출, 표본 추출, 평균 에너지 검증, DB 접근(sqlx), 인증을 맡는다.

- `src/` — 서버 코드
- `migrations/` — DB 마이그레이션
- `tests/` — proptest 속성 기반 테스트

실행 방법은 [루트 README](../README.md)의 "로컬 실행"을 따른다. 코드는 후속 Task에서 채운다.
