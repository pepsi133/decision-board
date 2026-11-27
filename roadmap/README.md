# Roadmap

Ideas for the decision board, one file per idea.

```
roadmap/
├── backlog/        ideas that nobody builds now
├── in-progress/    someone builds this now
└── done/           built and merged
```

The folder is the status. Move a file with `git mv` to change its status, and record the status in
no other place. A folder exists only while it holds a file.

The file name is the subject and nothing else. An idea keeps its name for its whole life.

Each file starts with this frontmatter, and `scripts/validate-plugin.py` checks it:

```yaml
---
type: plugin
proposed_by: username
created: YYYY-MM-DD
---
```

Delete a file from `done/` when the plugin ships what it describes. The plugin is the documentation.
