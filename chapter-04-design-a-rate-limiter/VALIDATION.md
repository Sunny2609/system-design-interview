# Expanded edition — validation and scope

This revision keeps the same chapter folder name and extends the original learning material. It does not modify the repository root or other chapters.

## Checked in the creation environment

- All 16 original Python unit tests passed (algorithm behavior, clock regression, numeric assumptions, retry handling and concurrency).
- All 8 new HTTP integration tests passed on a loopback server.
- The Python demo, capacity calculator and retry simulator completed successfully.
- All four Redis Lua examples passed a local Lua syntax-load check.
- Local Markdown link targets and pairs of fenced blocks were checked.
- ZIP integrity was checked before delivery.

## Not yet verified

- No Redis server or Docker runtime was available, so the Lua scripts were not executed against a real Redis instance. Syntax validity does not imply Redis runtime correctness.
- Mermaid rendering was not available locally. Diagram sources are embedded in Markdown; check previews on GitHub.
- No actual cloud resources, Kubernetes cluster, production load or external upstream were used. All capacity estimates and incident exercises are illustrative, and the HTTP lab is deliberately local and synthetic.
- Interview exercises are independently authored; they are not confirmed questions from specific companies.
- Advanced multi-region design and distributed correctness are introduced where necessary, but a full treatment is planned for the next study checkpoint.
