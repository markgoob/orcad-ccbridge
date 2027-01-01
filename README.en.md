# orcad-ccbridge

[繁體中文](README.md) · English (the pages linked from here are in Traditional Chinese)

Let Claude Code read and operate the OrCAD Capture running on your computer. Ask it how many capacitors are on a power net, have it build a full page of decoupling capacitors, or have it delete unwanted pages from a design.

It is for engineers who draw schematics in OrCAD Capture and use Claude Code. You need Windows, OrCAD Capture and Python. The tested environment is Capture 17.2 with Python 3.13.

![Claude Code sends Tcl through mcp_server.py into the running OrCAD Capture](guide/images/overview.en.svg)

Capture has a built-in official Tcl socket server from Cadence. `capbridge.tcl` (the bridge) uses it to receive commands. `mcp_server.py` is an MCP server, the interface Claude Code uses to call external tools.

## What you can do

| What you want to do | What to use |
|---|---|
| Find how many parts of a given package are on a net | `capture_netparts` |
| Read parts, pins, connections and pages | `capture_inspect` |
| Build a full page of decoupling capacitors, numbered automatically and connected to power and ground | [`::ccbp::caparray`](guide/caparray.md) |
| Delete pages in a batch by page name, then save and check the result by rereading it from disk | [`standalone/page-tool/`](standalone/page-tool/README.md) (Python); there is also a [VB.NET version](standalone/page-tool-vbnet/README.md) |
| Look up Capture's Tcl commands and parameters | [Reference for 220 commands](guide/commands/README.md) (in Chinese); for database methods, `capture_api` and `capture_doc` (do installation step 5 first) |
| Generate a complete design and BOM from a Python spec (Capture 17.2), and export a PDF (also needs 25.1) | [`skills/orcad-schematic-gen/`](skills/orcad-schematic-gen/SKILL.md). ⚠ The flow force-quits every running Capture 17.2, without asking and without saving |

There are 11 tools. Ask Claude for what you want in one sentence; you do not need to memorize the names. The full list is in [Tools](guide/tools.md).

### Build a full page of decoupling capacitors

![From one spec, generate a SUMMARY page and a capacitor page for each power net](guide/images/caparray.en.svg)

The positions, numbering and text in the figure are the generator's actual output on an offline stand-in. The part symbols are illustrative. For the spec format and limits, see [Capacitor page generator](guide/caparray.md).

### Delete pages in a batch

![The seven steps of the page deletion tool: if any step before the save fails, the tool does not overwrite the original file on disk](guide/images/page-tool.en.svg)

⚠ This tool changes real designs. If the computer does not have the autoload file yet, even a dry run first writes to the Cadence installation directory, without asking you. Without `--keep-open`, the tool also closes the Capture it connected to when it finishes, even one you already had open. Read [its documentation](standalone/page-tool/README.md) before you use it.

## Four things to know before you use it

1. **Port 9925 has no authentication at all.** While the bridge is open, any program on the same computer can run Tcl in Capture as you, regardless of Windows account. Do not open it on a computer shared by several people. When you are done, run `::ccb::stop` in Capture's Command Window. See [Trust boundary](guide/security.md#信任邊界port-9925-沒有任何認證).
2. **Changing a design with the MCP tools has no protection at all.** There is no dry-run, rollback or confirmation step. Whether Capture's Undo can revert the changes has not been measured yet. Save and back up your `.DSN` before you start.
3. **Design content is sent to the model.** Tool replies include design paths, page names, parts, nets and dialog box content. When Capture has no dialog box open, `capture_dialog` reads dialog boxes from other programs on the desktop. The manual lookup tools also send original text from the Cadence manuals. If you have confidentiality requirements, first read [What is sent to the model](guide/security.md#會送進模型的內容).
4. **Autoload writes to the Cadence installation directory** and takes effect for Capture started by every user on this computer. If you only want to try the bridge, use the manual load below.

## Installation

This is the shortest path. The [full installation guide](guide/install.md) covers changing the port, autoload and common reasons for getting stuck.

### 1. Get the repo

```bash
git clone https://github.com/markgoob/orcad-ccbridge.git
```

Below, replace `<repo>` with the location of your clone. Always use forward slashes in paths, for example `<your user folder>/mcp/orcad-ccbridge`. Clone it under your own user folder. Any account that can change these files can run code as you, and by default other accounts on the same PC can modify a new folder created at the root of a drive. The code uses only the Python standard library, so there are no packages to install.

### 2. Register the MCP server

Create `.mcp.json` in the folder where you start Claude Code, then restart Claude Code. For `<python>`, enter the full path of the interpreter, for example `C:/Python313/python.exe`:

```json
{
  "mcpServers": {
    "capture": {
      "command": "<python>",
      "args": ["<repo>/mcp_server.py"]
    }
  }
}
```

### 3. Load the bridge in Capture

Paste this line into Capture's Command Window (`View > Toolbar > Command Window`). Paste it again every time you restart Capture:

```tcl
source {<repo>/capbridge.tcl}
```

### 4. Confirm the connection

Say to Claude: "Check the connection with capture_status, then read the summary with capture_inspect."

`lib_version` must be `capbridge_lib/4`, and `cleanup_commands_missing` must be `none`. If not, do not continue yet. If you cannot connect or get no reply, see [Three reasons the bridge does not reply](guide/gotchas.md#動手之前要知道的六件事).

### 5. Local Cadence material (optional)

This repo does not include Cadence documents. To use all the features of `capture_api`, `capture_doc`, `capture_guide` and `capture_command`, first run these commands in the repo root, in this order:

```bash
python appnote_convert.py
python indexer.py --stats
```

The first command converts the Tcl application note PDF that ships with Capture to Markdown; the second builds the index. If more than one version of Capture is installed, specify it in the second command, for example with `--release 17.2`. Restart Claude Code afterwards.

The files you generate contain Cadence content. You must not commit or distribute them. For instructions, see [installation step 5](guide/install.md#5-本機的-cadence-材料).

## What has been verified

These were run on Capture 17.2, and the results were read back and checked:

- Reading: `capture_netparts` (on one real design of about a hundred pages), and 8 views of `capture_inspect`. These 8 were compared by eye. The code has changed twice since then, and they have not been rerun.
- Writing: drawing wires, placing parts, placing ports, creating pages and saving. The capacitor page generator was also verified, but with an earlier layout.
- Deleting pages: both versions of the page deletion tool, checked by rereading from disk after the save.

### Not verified yet

- The `nets`, `hier`, `selection` and `props` views of `capture_inspect`. `ports` has only been used when verifying multi-section connectors.
- Designs with repeated hierarchical blocks. The output may be wrong without any warning.
- Actually loading this MCP server in Claude Code. So far this has only been simulated with a test program.
- An independent security audit.

For the environment, methods and full list, see [Verification status](guide/verification.md).

## Documentation

| Page | Contents |
|---|---|
| [Installation](guide/install.md) | Full steps, changing the port, autoload, options for building the index |
| [Tools](guide/tools.md) | The 11 tools, return formats, what `modules/` is for |
| [Command reference](guide/commands/README.md) | Syntax, purpose and examples for 220 user-action Tcl commands (in Chinese) |
| [Capacitor page generator](guide/caparray.md) | Spec and rules for `::ccbp::caparray` |
| [Known problems and limits](guide/gotchas.md) | Six things to know before you start, and what to do when the bridge does not reply |
| [Security and data](guide/security.md) | Risks of port 9925, which files must not be distributed, what content is sent to the model |
| [Verification status](guide/verification.md) | What was verified, how it was verified, what is still missing |
| [Protocol and index](guide/internals.md) | wire protocol v2, where `api_index.json` comes from |
| [Testing](guide/testing.md) | How to run the offline tests, what to watch for before you run them |
| [Files](guide/files.md) | The purpose of each file and folder, and what it touches |

## License

Released under the Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). The license does not cover files derived from Cadence that you generate on your computer. See [Cadence content and design data](guide/security.md#cadence-內容與設計資料).

This project has no relationship with Cadence Design Systems, Inc., and is not sponsored or endorsed by it.
