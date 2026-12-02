## Realtime Automatic Root Cause Analysis system

### Project Goal
Project goal is to build a realtime Root Cause Analysis (RCA) system with capabilities inspired by Datadog Watchdog and Dynatrace Davis AI, and other modern OpenSource RCA engine.
System should:

| What                                                                                     | How                                                                                                                                 |
|------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| Reduce Mean Time To Recovery - time SRE spends to detect problem location and root cause | By knowing observed system architecture (entities, relationships), runtime state and statistically correct behavior                 |
| Reduce configuration time SRE engineer spends on Observability platform configuration    | Automatic discovering of all observed system services, resources and business transactions and applying default monitoring patterns |

![domain-overview.drawio.png](docs/rca-engine-ru-slides/domain-overview.drawio.png)

Generic approach:
* We build a Digital Twin of observed system with all
* Continuously track main signals (RED, USE metrics) and changes being made
* Continuously learn solution behavior patterns - regular (correct) state and failed (malicious) cases
* Automatically detect anomalies in signals and relationships - deviations from expected behavior
* Perform Root Cause Analysis to detect what caused current problem and why, by using:
  * Relationships to determine possible cause directions
  * Long-term and short-term signals correlation patterns
  * Heuristical algorithms (incl. LLM-based) that makes and checks hypothesis

### Quick Start

**Prerequisites:**
- Windows 10/11 with Git Bash
- Python 3.12 (will be installed automatically if missing)

**Setup:**
```bash
# Clone the repository
git clone <repository-url> apm-research
cd apm-research

# Run setup script (Git Bash)
bash setup.sh
```

The setup script will:
1. Create `dependencies/` folder and clone RCAEval repository
2. Create Python 3.12 virtual environment at `.venv`
3. Install all dependencies (torch, numba, tigramite, scikit-network, etc.)
4. Register Jupyter kernel "Python 3.12 (APM Research)"
5. Configure IntelliJ IDEA project interpreter

**In IntelliJ IDEA:**
1. File → Invalidate Caches... → Invalidate and Restart
2. After restart, open any Python file or notebook (e.g. `code/notebooks/rca-notebook.ipynb`)
3. Click the interpreter selector in the **bottom-right status bar** → Select **"Python 3.12 (APM Research)"**

   *Alternative:* `Ctrl+Alt+S` → **Project: "APM Research" → Python Interpreter** → Select from dropdown
4. For notebooks: Kernel selector → pick **"Python 3.12 (APM Research)"**
5. Run cells

**Run the RCA notebook from the project root.** See the [Papermill guide](PAPERMILL.md) to select a dataset.
```bash
.venv/Scripts/python.exe -m papermill code/notebooks/rca-notebook.ipynb output.ipynb -k apm-research
```

**Re-run setup anytime:**
```bash
bash setup.sh
```

### Project Structure
See [table-of-contents.md](table-of-contents.md) for the full folder index. 

### Development Approach
Development is performed using Claude Code, so main project rules are described in [CLAUDE.md](AGENTS.md)