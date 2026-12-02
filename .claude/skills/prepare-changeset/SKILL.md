---
name: prepare-changeset
description: "Use when I ask you to prepare changeset"
model: Sonnet
---

When I ask to prepare a changeset, produce new rows for [changeset.md](../../../docs/contracts/changeset.md).

## Steps

### 1. Find the cutoff date
Read [changeset.md](../../../docs/contracts/changeset.md). Find the latest date in the `Date` column (format `DD.MM.YYYY`).  
Convert it to `YYYY-MM-DD` for git queries.

### 2. Get commits
Run:
```
git log --after="YYYY-MM-DD" --name-status --pretty=format:"%ad|%s" --date=short -- contracts/ ":(exclude)contracts/changeset.md"
```
This returns commits strictly after the cutoff that touched any contract file except `changeset.md`.  
If no commits are found — report "No changes since <date>" and stop.

### 3. Diff each changed file per commit
For each `(commit_hash, file)` pair, run:
```
git diff <commit>^..<commit> -- <file>
```
Analyse the diff: identify every parameter (table row, YAML key, or section heading) that was **added** (`+`), **removed** (`-`), or **updated** (line changed).  
Skip pure formatting/whitespace changes and TOC updates.

### 4. Format output
Produce rows ready to append to the changeset table. Use `DD.MM.YYYY` date format, the file's relative path from repo root as the document link:

```
| DD.MM.YYYY | [filename](filename) | <parameter name> | added / removed / updated: <brief description> |
```

One row per changed parameter. List rows in chronological order (oldest first).

### 5. Deliver
Append the new rows to [changeset.md](../../../docs/contracts/changeset.md) — insert them before the trailing empty rows, preserving the existing table structure.  
Then confirm how many rows were added.