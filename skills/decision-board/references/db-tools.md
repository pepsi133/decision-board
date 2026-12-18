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
- With the hook on, the reads are already saved: run the read tools, then the script. The plugin's `PostToolUse` hook (`hooks/save-dump.mjs`) saves the
  result of `db_get`, `db_list` and `db_query` of this board, unchanged, under `.board/dump/` with the names below, and prints nothing. It is on only
  when `dump_hook` is `true` in `.board/config.json` or `.board/config.local.json` and the state records the slug of this artifact: run
  `node S check --slug <UUID>` once, with the `slug` that the publish result (or `get_artifact`) shows; the link holds only a short id. The hook compares `tool_input.slug`
  with that recorded slug and nothing else. `check` says `dump hook: on`, `off`, or that it is on but has no slug and the command to run. It saves a result of another artifact never, and a result that is cut off or not text never. When it cannot save a read of this board that it should save (a result that is not text, cut off or over 8 MiB, or a failed write), it adds one line to `.board/dump/hook-skipped.txt`, and every command that reads the dump refuses it with that line until the read is done again or saved by hand and the marker is deleted; `rm -rf .board/dump` clears it. `check` also warns when the state is over the 32 MiB that the hook reads. A list or query
  call without `cursor` is saved as `page1.txt` and removes the older `pageN.txt` of that collection; a call with `cursor` takes the next free `pageN.txt`. Still run `rm -rf .board/dump`
  first, as each step says. When `check` says `off`, or a file is missing, save the result as below. When the hook does not run in a session (another working folder, another harness), nothing is saved and nothing warns: save the dump the normal way.
  The hook saves only a plain read: `db_get` with `path`, and `db_list` or `db_query` with `collection`, `limit` (1 to 1000) and `cursor` only. A call with `where`, `orderBy`, `asLevel` or any other argument is not saved, because its result is not the whole collection. On a collection other than the batches it leaves no marker; on the batches it leaves one marker line ("this read is not saved") for any read that the save rule does not take (an extra argument or filter, a limit outside 1 to 1000 or not an integer, a bad cursor), and the script refuses the dump until `rm -rf .board/dump` and a read of the batches with the plain list. `P4` is that plain list (`db_list`, `collection: "batches"`, `limit: 1000`, and the next pages): `read` and `ack` take the waiting batches and the batches handled elsewhere from it, and the handled batches in it are the same documents a `db_get` would save. When a `db_get` result and a list page hold one document, `readDump` keeps the higher version and refuses one version with two different data; two list pages with one document are always an error.
- Save each result in the collection folder under the dump folder.
- `P2`: `db_list` with `collection` and `limit: 1000`, saved as `.board/dump/<collection>/page1.txt`. While `nextCursor` is not
  empty, call again with `cursor` and save the next page as `page2.txt`. One document: `db_get` with `path`, saved as `<id>.txt`
  (`main.txt` in `cards`; `config.txt`, `status.txt`, `board.txt` or an ignored `wake.txt` in `meta`; elsewhere the id or itemId that the document names). The script refuses another name.
- `ack` with `--result` needs the cards (P2) and the batch it names; the P4 list holds it, handled or not.
- `P4`: `db_list` with `collection: "batches"` and `limit: 1000`, saved as `.board/dump/batches/page1.txt` (the next pages as `page2.txt`). It is the plain list of all batches, the same as `P2` batches: `read` finds the waiting ones and the batches handled elsewhere in it. A filtered query never returns a handled batch, so it cannot show one, and the hook does not save it. Call again with the cursor until `nextCursor` is empty; the script refuses saved pages whose last page still has a cursor or whose numbers have a gap. An empty collection is a saved `page1.txt` here: no `--none`.
- A reply in the object form (a `--reply` file) is checked for the cut as well: a list object with a non-empty `next_cursor` as the last of its collection is refused. Call again with that cursor, save that page and put its reply after the first one in the same file. Files with one document each carry no cursor, so the script cannot tell a cut list there. The refusal also offers to read the list again with a larger limit. A saved folder and the paths of the reply are compared as real paths, so a dump folder reached through a link matches the paths that the data tool saved. The check reads only an object of this dump (its `saved` paths lie in the dump folder, or it has none), and it cannot see a page that was never fetched when the last reply looks last.
- An empty list is saved too, as its summary `{"docs":[],"nextCursor":""}` in `page1.txt`, so the folder exists and `read` needs no `--none`. With no saved file a missing folder is refused until the command gets `--none <collection>`, the agent's statement that the read ran and returned no documents (the script cannot verify it), or the read is made again.
- `P3`: one `db_write` per printed array. Its `ops` are, for each write, `{op, path: "<collection>/<doc_id>", data: <the JSON in its
  file_path>, ifVersion: <if_version>}`; a `delete` has no `data`, and a create has no `ifVersion`. Wait 2 seconds before the next
  call. Nothing of its result is saved: once it succeeded, confirm.
- The script refuses a file that is cut off, has a tag that the summary does not name, holds a document nested deeper than 100 levels, or holds a document in parts or
  with `tooLarge`. A document that comes in parts or as `tooLarge` cannot be read here: switch to a session with `ArtifactData`.
- The watcher brief needs `ArtifactData`. Do not change `wake.mode`: the operator chooses the wake mode.
