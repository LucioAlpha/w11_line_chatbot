---
name: commit
description: 指導 AI 執行標準化的 git commit 與 push 流程。涵蓋 Conventional Commits 規範、.gitignore 檢查、commit 訊息格式、分支策略與常見錯誤排除。當使用者需要提交程式碼、推送分支或整理 git 歷史時，使用此技能。
license: Apache-2.0
metadata:
  author: antigravity
  version: "1.0"
---

# Git Commit & Push 技能（commit Skill）

## Overview

此技能指導 AI agent 協助使用者執行符合業界規範的 git commit 與 push 流程。採用 **Conventional Commits** 規範撰寫 commit 訊息，確保版本歷史清晰可讀、支援自動化 Changelog 產生。

---

## 1. 執行前安全檢查（Pre-flight Checklist）

**每次 commit 前，必須依序確認以下項目：**

### 1.1 確認 .gitignore 已保護敏感檔案

```bash
# 確認 .gitignore 存在且包含關鍵規則
cat .gitignore
```

**最低必須包含（Python 專案）：**

```gitignore
# 環境變數（絕對不可 commit）
.env
*.env
.env.local
.env.*.local

# Python
__pycache__/
*.py[cod]
*.pyo
.venv/
venv/
env/
*.egg-info/
dist/
build/

# IDE
.vscode/
.idea/
*.swp

# OS
.DS_Store
Thumbs.db

# 日誌
*.log
logs/
```

### 1.2 掃描是否有敏感資料即將被 commit

```bash
# 確認暫存區不含 .env 或金鑰檔案
git diff --cached --name-only

# 若有誤加，立即移出暫存區
git restore --staged .env
```

### 1.3 確認目前狀態

```bash
git status          # 查看工作區狀態
git diff --cached   # 查看暫存區差異（即將 commit 的內容）
```

---

## 2. Conventional Commits 規範

### 2.1 格式

```
<type>(<scope>): <subject>

[body]          ← 選填，詳細說明
[footer]        ← 選填，關聯 issue 或 BREAKING CHANGE
```

### 2.2 Type 對照表

| Type | 用途 | 範例 |
|------|------|------|
| `feat` | 新功能 | `feat(stock): add yfinance query support` |
| `fix` | 修正 bug | `fix(webhook): handle invalid signature correctly` |
| `docs` | 文件更新 | `docs: add architecture design document` |
| `style` | 格式調整（不影響邏輯） | `style: reformat imports with isort` |
| `refactor` | 重構（非 bug 修復、非新功能） | `refactor(gemini): extract chat service` |
| `test` | 新增或修正測試 | `test: add unit tests for stock service` |
| `chore` | 建置流程、依賴更新等 | `chore: update requirements.txt` |
| `perf` | 效能改善 | `perf(memory): use deque for O(1) pop` |
| `ci` | CI/CD 設定 | `ci: add GitHub Actions deploy workflow` |
| `revert` | 還原 commit | `revert: feat(stock): add yfinance query support` |

### 2.3 Scope 建議（依本專案）

| Scope | 對應模組 |
|-------|---------|
| `webhook` | Webhook 路由與簽章驗證 |
| `gemini` | Gemini AI 對話服務 |
| `stock` | 股票查詢服務 |
| `memory` | 對話記憶管理 |
| `line` | LINE Reply API 封裝 |
| `config` | 環境變數與設定 |
| `docs` | 文件（PRD、架構設計等） |
| `deps` | 依賴套件 |

### 2.4 Subject 撰寫規則

- 使用**祈使語氣**（imperative mood）：`add`、`fix`、`update`，而非 `added`、`fixed`
- 首字**小寫**，結尾**不加句號**
- 長度不超過 **72 字元**
- 中英文皆可，但同一專案保持一致

### 2.5 完整範例

```
feat(stock): support Taiwan stock query with .TW suffix

- Auto-append .TW for numeric symbols (e.g., 2330 → 2330.TW)
- Format output with price, change, volume, and timestamp
- Return friendly error message for invalid symbols

Closes #12
```

---

## 3. 標準 Commit & Push 流程

### 3.1 單一功能提交

```bash
# Step 1: 查看狀態
git status

# Step 2: 加入變更（精確加入，避免用 git add .）
git add app.py requirements.txt .env.example

# Step 3: 確認暫存內容
git diff --cached --stat

# Step 4: 提交（使用 Conventional Commits）
git commit -m "feat(webhook): integrate LINE Bot SDK v3 with FastAPI"

# Step 5: 推送
git push origin main
```

### 3.2 多個功能分批提交

```bash
# 先 commit 文件
git add docs/PRD.md docs/architecture.md
git commit -m "docs: add PRD and architecture design documents"

# 再 commit 核心程式碼
git add app.py
git commit -m "feat: implement LINE Bot with Gemini AI and stock query"

# 最後 commit 設定檔
git add requirements.txt .env.example .gitignore
git commit -m "chore: add dependencies and environment configuration"

# 一次推送所有 commits
git push origin main
```

### 3.3 首次推送新分支

```bash
# 建立並切換到新分支
git checkout -b feature/stock-query

# ... 開發與 commit ...

# 首次推送並設定 upstream
git push -u origin feature/stock-query
```

---

## 4. 分支策略（Branch Strategy）

採用簡化的 **GitHub Flow**：

```
main ─────────────────────────────────────────► 正式版本
       │                           │
       └─ feature/xxx ─ PR/MR ────┘
       └─ fix/xxx     ─ PR/MR ────┘
```

| 分支命名 | 用途 | 範例 |
|---------|------|------|
| `main` | 主線，隨時可部署 | — |
| `feature/<name>` | 新功能開發 | `feature/gemini-chat` |
| `fix/<name>` | Bug 修復 | `fix/reply-token-expire` |
| `docs/<name>` | 文件更新 | `docs/update-readme` |
| `chore/<name>` | 維護性工作 | `chore/update-deps` |

---

## 5. .gitignore 自動建立指令

```bash
# 若尚未建立 .gitignore，使用以下指令產生 Python 專案標準範本
# （需要網路連線）
curl -o .gitignore https://www.toptal.com/developers/gitignore/api/python,visualstudiocode,windows,macos

# 再手動補上 .env 規則
echo "" >> .gitignore
echo "# 環境變數（絕對不可 commit）" >> .gitignore
echo ".env" >> .gitignore
echo "*.env" >> .gitignore
```

---

## 6. 常見錯誤與排除

### 錯誤 1：不小心 commit 了 .env

```bash
# 立即從歷史中移除（未推送時）
git rm --cached .env
echo ".env" >> .gitignore
git commit -m "chore: remove .env from tracking and update .gitignore"

# 若已推送，需重寫歷史（危險！需與團隊溝通）
git filter-branch --force --index-filter \
  "git rm --cached --ignore-unmatch .env" \
  --prune-empty --tag-name-filter cat -- --all
git push --force-with-lease origin main
# 同時立即更換所有洩漏的 API Key！
```

### 錯誤 2：push 被拒絕（遠端有新 commits）

```bash
# 先拉取遠端變更
git pull --rebase origin main

# 解決衝突後繼續
git rebase --continue

# 再推送
git push origin main
```

### 錯誤 3：commit 訊息寫錯（尚未推送）

```bash
# 修改最後一筆 commit 訊息
git commit --amend -m "fix(gemini): handle API timeout gracefully"
```

### 錯誤 4：暫存了不該 commit 的檔案

```bash
# 移出暫存區（保留工作區變更）
git restore --staged <file>

# 移出所有暫存
git restore --staged .
```

### 錯誤 5：想撤銷最後一次 commit（保留變更）

```bash
# 撤銷 commit，變更回到工作區
git reset --soft HEAD~1
```

---

## 7. AI 執行 Commit 的標準作業程序（SOP）

當 AI agent 需要代為執行 git commit 時，依照以下順序操作：

```bash
# 1. 確認無敏感檔案
git diff --cached --name-only

# 2. 若發現 .env 或金鑰檔案，立即移出並停止
git restore --staged .env

# 3. 確認 .gitignore 已包含 .env
grep ".env" .gitignore || echo ".env" >> .gitignore

# 4. 執行 commit（依 Conventional Commits）
git add <明確列出的檔案>
git commit -m "<type>(<scope>): <subject>"

# 5. 推送
git push origin <branch>

# 6. 確認推送結果
git log --oneline -5
```

> **重要**：AI 絕對不可在未確認 .gitignore 的情況下執行 `git add .`（全部加入），必須明確指定要加入的檔案。

---

## 8. 本專案推薦的初始 Commit 序列

針對 `w11_line_chatbot` 專案，建議依以下順序分批提交：

```bash
# Commit 1：專案初始化與設定
git add .gitignore .env.example requirements.txt
git commit -m "chore: initialize project with dependencies and env template"

# Commit 2：文件
git add docs/PRD.md docs/architecture.md
git commit -m "docs: add PRD and system architecture design documents"

# Commit 3：LINE Bot Skill
git add .agent/skills/linebot-dev/SKILL.md
git commit -m "docs(skill): add linebot-dev skill for LINE Bot development"

# Commit 4：核心應用程式
git add app.py
git commit -m "feat: implement LINE Bot with Gemini AI chat and stock query"

# 推送
git push -u origin main
```
