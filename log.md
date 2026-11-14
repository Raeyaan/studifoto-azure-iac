# Work Log

## 2026-11-12 21:45 -- Issue #1: Requirements, capacity estimation and Lab 1 HLD
- Goal:     Define functional/non-functional requirements, back-of-the-envelope estimation, and Lab 1 high-level design in docs/architecture.md
- AI:       Gemini -- "Format my requirements notes and back-of-the-envelope calculations into a clean Markdown document with a Mermaid diagram"
- Result:   docs/architecture.md, README.md, and .gitignore created
- Review:   Checked upload/read QPS math (1.2 writes/s, 580 reads/s, 500:1 ratio) and simplified README.md
- Decision: Start with a monolith (App + PostgreSQL in Docker Compose) on one Standard_B2s VM for Lab 1; accept single point of failure for now
- Problem:  Git on Windows warned about CRLF line endings -> added .gitattributes to enforce LF for scripts and config files
- MR:       !1
