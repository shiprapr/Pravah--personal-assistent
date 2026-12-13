# Step 1 cleanup: removes the LiveKit template scaffolding that is not Pravah's code.
# Run from the repo root (D:\livekit_agents\pravah_agent):
#   powershell -ExecutionPolicy Bypass -File scripts\step1_cleanup.ps1
# It only stages deletions with git; nothing is committed or pushed.
# Read docs\step-1-foundation.md ("What the cleanup removes") to see why each item goes.

$ErrorActionPreference = "Stop"

if (-not (Test-Path ".git")) {
    Write-Error "Run this from the repo root (the folder that contains .git)."
}

# 1. Template-only files: AI-editor skills, template CI, task runner, lock files.
$templateFiles = @(
    ".agents",
    ".claude",
    ".gemini",
    ".mcp.json",
    "AGENTS.md",
    "CLAUDE.md",
    "requirements.txt",
    "skills-lock.json",
    "taskfile.yaml",
    ".github/assets",
    ".github/workflows/tag-version.yml",
    ".github/workflows/template-check.yml",
    "src/tools.py"
)
foreach ($f in $templateFiles) {
    if (Test-Path $f) {
        git rm -r --quiet -- $f
        Write-Host "removed  $f"
    }
}

# 2. Voiceprints are biometric data: stop tracking them, but keep your local copy.
#    (.gitignore now lists src/speakers.json so it is never added again.)
git rm --cached --quiet --ignore-unmatch -- src/speakers.json
Write-Host "untracked src/speakers.json (local file kept)"

# 3. Build leftovers from the template's old package name (not tracked by git).
if (Test-Path "src/agent_starter_python.egg-info") {
    Remove-Item -Recurse -Force "src/agent_starter_python.egg-info"
    Write-Host "deleted  src/agent_starter_python.egg-info"
}

Write-Host ""
Write-Host "Done. Next: uv sync, then follow docs\step-1-foundation.md."
git status --short
