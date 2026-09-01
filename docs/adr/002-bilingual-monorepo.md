# ADR-002: 이중 언어 모노레포 (web=TypeScript, server=Python)

- Status: Accepted

## 결정

UI는 Next.js 15 + TypeScript + Tailwind, 서버는 Python 3.13 + FastAPI 단일 코드베이스로 구성한다.

## 이유

A2A 공식 SDK와 샘플이 Python에 가장 성숙하다. 채팅·대시보드 UI는 Next.js가 가장 빠르다.

## 트레이드오프

런타임이 2개다. 배포 단순화([ADR-007](007-single-server-container.md))로 완화한다.
