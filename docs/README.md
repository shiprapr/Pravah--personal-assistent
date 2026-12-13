# Building Pravah, step by step

This folder is the build journal. Each step has one document with the same shape:

1. **Goal**: what works at the end of the step.
2. **Theory**: the ideas you need, explained from scratch.
3. **Choices**: which tool was picked, why, and what the alternatives were.
4. **Code walkthrough**: what changed and why each line is there.
5. **Run it**: exact commands for Windows.
6. **Checkpoint**: how you know it works, before moving on.

| Step | Document | You learn |
|---|---|---|
| 1 | [step-1-foundation.md](step-1-foundation.md) | Voice pipelines, LiveKit rooms and agents, cleaning a template repo |
| 2 | step-2-function-tools.md | How an LLM calls code (function calling), writing your own tool |
| 3 | step-3-mcp-browser.md | What MCP is, clients vs servers, Playwright MCP for browsing |
| 4 | step-4-mcp-notion.md | Connecting a second MCP server, auth tokens, safe write actions |
| 5 | step-5-memory.md | Long-term memory with Mem0, what to store and what not to |
| 6 | step-6-polish.md | Tests, a demo, and how to describe this on a resume |

## Is this the right direction? (the honest version)

Yes, with one caveat.

**Why it is right.** "Voice in, actions out" is exactly where assistants are heading, and MCP (Model Context Protocol) is now the standard way to plug tools into an LLM. OpenAI, Anthropic, Google and Microsoft all support it, and LiveKit Agents has MCP built in. Learning it means your assistant can reuse hundreds of existing servers (browser, Notion, Gmail, calendar, GitHub) instead of you writing an integration for each one. On a resume, "voice agent that drives a browser and Notion through MCP, with long-term memory" reads as current, practical AI engineering.

**The caveat.** "Everything Google Assistant does" is too big for one person. The skill that impresses is not the number of features; it is doing a few actions *reliably*: the agent confirms before writing, recovers when a page fails, and keeps answers short enough to listen to. So v1 is deliberately small: browse, Notion notes, memory. Add more MCP servers later, once the pattern is solid.

**Why we do function tools (Step 2) before MCP (Step 3).** MCP is function calling with a standard plug. If you have written one tool by hand, MCP stops being magic: you will see it is the same loop, with the tool list coming from another program.
