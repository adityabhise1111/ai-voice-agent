# Jarvis — Personal Windows AI Voice Agent

Local-first, approval-gated desktop voice agent for Windows.

## Quick Start

1. Install Python dependencies:
   ```powershell
   pip install -e .[dev,voice]
   ```
2. Install pinned `agent-browser`:
   ```powershell
   npm install
   ```
3. Copy `config/config.example.toml` to `config/config.toml` and `config/policy.example.toml` to `config/policy.toml`.
4. Add your API keys to `.env` (see `.env.example`).
5. Run diagnostics:
   ```powershell
   python -m jarvis doctor
   ```

## Documentation

See [docs/](docs/) for the full architecture, contracts, security rules, and validation reports.
