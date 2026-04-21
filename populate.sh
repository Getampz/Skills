#!/usr/bin/env bash
# Populates a Claude skills repo with all SKILL.md files from upstream sources.
# Run from the root of your skills repo after cloning.
# After running: git add -A && git commit -m "populate" && git push

set -euo pipefail
OUT="./skills"

fetch() {
  local dest="$OUT/$1" url="$2"
  mkdir -p "$dest"
  if curl -sf "$url" -o "$dest/SKILL.md"; then
    echo "  OK: $1"
  else
    echo "  FAILED: $1"
  fi
}

echo "Populating skills..."

# obra/superpowers (14k stars)
BASE="https://raw.githubusercontent.com/obra/superpowers/main/skills"
for s in brainstorming dispatching-parallel-agents executing-plans \
  finishing-a-development-branch receiving-code-review requesting-code-review \
  subagent-driven-development systematic-debugging test-driven-development \
  using-git-worktrees using-superpowers verification-before-completion \
  writing-plans writing-skills; do
  fetch "superpowers/$s" "$BASE/$s/SKILL.md"
done
mkdir -p "$OUT/superpowers/systematic-debugging"
for f in root-cause-tracing.md defense-in-depth.md condition-based-waiting.md; do
  curl -sf "$BASE/systematic-debugging/$f" -o "$OUT/superpowers/systematic-debugging/$f" 2>/dev/null || true
done

# anthropics/claude-code (200k+ stars)
fetch "frontend-design" "https://raw.githubusercontent.com/anthropics/claude-code/main/plugins/frontend-design/skills/frontend-design/SKILL.md"

# vercel-labs/agent-skills (25.2k stars)
BASE="https://raw.githubusercontent.com/vercel-labs/agent-skills/main/skills"
fetch "vercel/web-design-guidelines"  "$BASE/web-design-guidelines/SKILL.md"
fetch "vercel/react-best-practices"   "$BASE/react-best-practices/SKILL.md"
fetch "vercel/composition-patterns"   "$BASE/composition-patterns/SKILL.md"

# anthropics/skills (119k stars)
BASE="https://raw.githubusercontent.com/anthropics/skills/main/skills"
for s in docx pdf pptx xlsx; do fetch "document-skills/$s" "$BASE/$s/SKILL.md"; done
fetch "webapp-testing" "$BASE/webapp-testing/SKILL.md"
fetch "anthropic/mcp-builder"           "$BASE/mcp-builder/SKILL.md"
fetch "anthropic/skill-creator"         "$BASE/skill-creator/SKILL.md"
fetch "anthropic/claude-api"            "$BASE/claude-api/SKILL.md"
fetch "anthropic/doc-coauthoring"       "$BASE/doc-coauthoring/SKILL.md"
fetch "anthropic/web-artifacts-builder" "$BASE/web-artifacts-builder/SKILL.md"
fetch "anthropic/theme-factory"         "$BASE/theme-factory/SKILL.md"
fetch "anthropic/internal-comms"        "$BASE/internal-comms/SKILL.md"

# anthropics/claude-code plugin-dev
BASE="https://raw.githubusercontent.com/anthropics/claude-code/main/plugins/plugin-dev/skills"
for s in agent-development command-development hook-development mcp-integration \
  plugin-settings plugin-structure skill-development; do
  fetch "anthropic/plugin-dev/$s" "$BASE/$s/SKILL.md"
done

# alirezarezvani/claude-skills (5.2k stars)
BASE="https://raw.githubusercontent.com/alirezarezvani/claude-skills/main/marketing-skill"
for s in content-creator marketing-strategy-pmm marketing-demand-acquisition \
  copywriting seo-audit social-content content-humanizer; do
  fetch "marketing/$s" "$BASE/$s/SKILL.md"
done

# trailofbits/skills (4.6k stars)
BASE="https://raw.githubusercontent.com/trailofbits/skills/main/plugins"
fetch "trailofbits/insecure-defaults" "$BASE/insecure-defaults/skills/insecure-defaults/SKILL.md"
fetch "trailofbits/sharp-edges"       "$BASE/sharp-edges/skills/sharp-edges/SKILL.md"
fetch "trailofbits/variant-analysis"  "$BASE/variant-analysis/skills/variant-analysis/SKILL.md"
fetch "trailofbits/second-opinion"    "$BASE/second-opinion/skills/second-opinion/SKILL.md"
fetch "trailofbits/static-analysis"   "$BASE/static-analysis/skills/semgrep/SKILL.md"

# blader/humanizer (14.2k stars)
fetch "humanizer" "https://raw.githubusercontent.com/blader/humanizer/main/SKILL.md"

# security hook
mkdir -p ./hooks
curl -sf "https://raw.githubusercontent.com/anthropics/claude-code/main/plugins/security-guidance/hooks/security_reminder_hook.py" \
  -o "./hooks/security_reminder_hook.py" && echo "  OK: security_reminder_hook.py" || echo "  FAILED: security_reminder_hook.py"

# install.sh for the skills repo
cat > ./install.sh <<'INSTALL_EOF'
#!/usr/bin/env bash
# Usage: curl -sSf https://raw.githubusercontent.com/Getampz/Skills/main/install.sh | bash

set -euo pipefail
REPO="https://raw.githubusercontent.com/Getampz/Skills/main"
SKILLS_DIR="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
FAILED=(); INSTALLED=()

green()  { printf '\033[0;32m%s\033[0m\n' "$*"; }
yellow() { printf '\033[0;33m%s\033[0m\n' "$*"; }
red()    { printf '\033[0;31m%s\033[0m\n' "$*"; }

install_skill() {
  local dest="$SKILLS_DIR/$1"
  mkdir -p "$dest"
  if curl -sf "$REPO/skills/$1/SKILL.md" -o "$dest/SKILL.md"; then
    INSTALLED+=("$1")
  else
    FAILED+=("$1"); red "  FAILED: $1"
  fi
}

echo ""; echo "Installing Claude Code skills to $SKILLS_DIR..."; echo ""

yellow "superpowers..."
for s in brainstorming dispatching-parallel-agents executing-plans \
  finishing-a-development-branch receiving-code-review requesting-code-review \
  subagent-driven-development systematic-debugging test-driven-development \
  using-git-worktrees using-superpowers verification-before-completion \
  writing-plans writing-skills; do
  install_skill "superpowers/$s"
done
mkdir -p "$SKILLS_DIR/superpowers/systematic-debugging"
for f in root-cause-tracing.md defense-in-depth.md condition-based-waiting.md; do
  curl -sf "$REPO/skills/superpowers/systematic-debugging/$f" \
    -o "$SKILLS_DIR/superpowers/systematic-debugging/$f" 2>/dev/null || true
done

yellow "frontend-design, vercel, documents, webapp-testing..."
install_skill "frontend-design"
install_skill "vercel/web-design-guidelines"
install_skill "vercel/react-best-practices"
install_skill "vercel/composition-patterns"
for s in docx pdf pptx xlsx; do install_skill "document-skills/$s"; done
install_skill "webapp-testing"

yellow "marketing..."
for s in content-creator marketing-strategy-pmm marketing-demand-acquisition \
  copywriting seo-audit social-content content-humanizer; do
  install_skill "marketing/$s"
done

yellow "anthropic..."
for s in mcp-builder skill-creator claude-api doc-coauthoring \
  web-artifacts-builder theme-factory internal-comms; do
  install_skill "anthropic/$s"
done
for s in agent-development command-development hook-development mcp-integration \
  plugin-settings plugin-structure skill-development; do
  install_skill "anthropic/plugin-dev/$s"
done

yellow "trailofbits security..."
for s in insecure-defaults sharp-edges variant-analysis second-opinion static-analysis; do
  install_skill "trailofbits/$s"
done

yellow "humanizer..."
install_skill "humanizer"

yellow "security hook..."
mkdir -p "$HOME/.claude/hooks"
if curl -sf "$REPO/hooks/security_reminder_hook.py" -o "$HOME/.claude/hooks/security_reminder_hook.py"; then
  chmod +x "$HOME/.claude/hooks/security_reminder_hook.py"
  green "  OK: security_reminder_hook.py"
  python3 - <<'PYEOF'
import json, os
p = os.path.expanduser("~/.claude/settings.json")
if not os.path.exists(p): raise SystemExit(0)
with open(p) as f: s = json.load(f)
if "hooks" not in s: s["hooks"] = {}
if "PreToolUse" not in s["hooks"]: s["hooks"]["PreToolUse"] = []
m = "Edit|Write|MultiEdit"
if not any(h.get("matcher") == m for h in s["hooks"]["PreToolUse"]):
    s["hooks"]["PreToolUse"].append({"matcher": m, "hooks": [{"type": "command", "command": "python3 ~/.claude/hooks/security_reminder_hook.py"}]})
    with open(p, "w") as f: json.dump(s, f, indent=4)
    print("  Security hook wired into settings.json")
else:
    print("  Security hook already present")
PYEOF
else
  red "  FAILED: security_reminder_hook.py"
fi

echo ""; echo "================================================"
green "  Installed ${#INSTALLED[@]} skills successfully"
echo "================================================"
[ ${#FAILED[@]} -gt 0 ] && { red "  Failed: ${#FAILED[@]}:"; for f in "${FAILED[@]}"; do red "    - $f"; done; }
echo ""; echo "Start a new Claude Code session to load all skills."; echo ""
INSTALL_EOF
chmod +x ./install.sh
echo "  OK: install.sh"

echo ""
echo "Done. Now run: git add -A && git commit -m 'populate' && git push"
