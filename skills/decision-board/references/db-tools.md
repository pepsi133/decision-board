# Reading and writing through the database tools of a session

Read this when the session has no tool that writes the dump files and the reply lines by itself. `S`, `P2` to `P4`
and `URL` are as in `SKILL.md`.

The script reads the saved result of a read call as a dump file, so you build no dump file and no reply by hand. The
result carries its versions: when the dump holds `.txt` results, drop `--reply <file>` from each printed command.

## Platform execution notes

The tools are the database tools of the claude-artifacts server: `db_get`, `db_list`, `db_query`, `db_write`. `slug` is the UUID of the artifact.

- How to save a result, exactly as returned (summary, tag lines and reminder), one call, one file, nothing changed:
  a session that can run code on the tool result gets an object, not text: the summary fields, and the tag block and the
  reminder as separate parts. Its code writes the summary fields as one JSON line, then the tag block unchanged (the opening
  tag line, the document lines, the closing tag line), then the reminder line. A session that sees the result only as text must retype it, which costs the whole document once more in its
  output (thousands of tokens for the cards of a full board), and a typo inside the data is not detected. For `adopt`
  and for large writes prefer a session that has the `ArtifactData` tool.
- Save each result in the collection folder under the dump folder.
- `P2`: `db_list` with `collection` and `limit: 1000`, saved as `.board/dump/<collection>/page1.txt`. While `nextCursor` is not
  empty, call again with `cursor` and save the next page as `page2.txt`. One document: `db_get` with `path`, saved as `<id>.txt`
  (`main.txt` in `cards`; `config.txt`, `status.txt`, `wake.txt` or `board.txt` in `meta`; elsewhere the id or itemId that the document names). The script refuses another name.
- `ack` with `--result` needs the cards (P2) and the batch it names. A batch that is already handled is not in the P4 result:
  also save it, with `db_get` and `path: "batches/<id>"`, as `.board/dump/batches/<id>.txt`.
- `P4`: `db_query` with `collection: "batches"`, `where: [{"field": "status", "op": "==", "value": "sent"}]` and `limit: 1000`,
  saved as `.board/dump/batches/page1.txt`.
- `P3`: one `db_write` per printed array. Its `ops` are, for each write, `{op, path: "<collection>/<doc_id>", data: <the JSON in its
  file_path>, ifVersion: <if_version>}`; a `delete` has no `data`, and a create has no `ifVersion`. Wait 2 seconds before the next
  call. Nothing of its result is saved: once it succeeded, confirm.
- The script refuses a file that is cut off, has a tag that the summary does not name, holds a document nested deeper than 100 levels, or holds a document in parts or
  with `tooLarge`. A document that comes in parts or as `tooLarge` cannot be read here: switch to a session with `ArtifactData`.
- The watcher brief needs `ArtifactData`. Do not change `wake.mode`: the operator chooses the wake mode.
