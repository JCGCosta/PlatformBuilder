# Platform Builder – Quick Start

Platform Builder is a desktop IDE that turns your own Python code into a web platform. You describe functions as *concepts* (a `.ttl` ontology plus a `.py` file), connect them on a canvas, and the IDE generates and runs a REST API and a web UI for the resulting pipelines.

## 1. Install

| System | File | Steps |
|--------|------|-------|
| **Windows** (x64) | `PlatformBuilder-Setup.exe` | Run it and follow the wizard (no administrator rights needed). If SmartScreen warns about an unsigned app: *More info → Run anyway*. |
| **Linux** | `PlatformBuilder-linux.tar.gz` | `tar xzf PlatformBuilder-linux.tar.gz && cd PlatformBuilder && ./Installer/install.sh` |

An internet connection is required during installation: Python 3.10+ and Node.js are installed if missing, and the Python requirements go into a private virtual environment. Start the app from the Start menu / desktop shortcut (Windows) or the application menu / `platformbuilder` command (Linux).

## 2. Create or open a project

Use the toolbar buttons **new-project**, **load-project** and **save-project**. The app remembers the last project you opened.

## 3. Bring in your code (Admin panel)

Import an existing package folder, or create a **package → folder → concept**. Each concept is a pair of files with the same name:

- `Name.ttl`: declares the inputs (`bm:hasParameter`), the outputs (`bm:hasOutputMetadata`) and where the code is (`excode:hasPythonFile`, `excode:hasFunction`).
- `Name.py`: the function, for example:

```python
async def RunGreeter(data):
    name = data.params.get("Name")
    if name is None:
        return {"status": "ERROR", "desc": "Name is required."}
    return {"status": "OK", "desc": "Executed successfully.", "result": f"Hello, {name}!"}
```

Creating the concept from the IDE fills in a correct `.ttl` template for you.

## 4. Compose on the canvas (User panel)

1. Drag concepts from the toolbox onto the canvas.
2. Connect an output port to an input port. Ports are colour-coded by type and incompatible links are refused.
3. Optionally connect outputs to the **Graph**, **Table**, **Text** or **Image** objects to choose how results are shown.

Each connected set of concepts becomes a pipeline, executed in dependency order. Inputs that no connection feeds are asked from the user in the generated UI.

## 5. Run

Save the project, click **Run** and choose the hosts and ports (defaults: API `127.0.0.1:5000`, UI `127.0.0.1:3000`).

- Web UI: `http://127.0.0.1:3000`. Pick a pipeline, fill in the inputs, run it and inspect the results.
- API docs (Swagger): `http://127.0.0.1:5000/docs`

Click **Stop** to shut both down.

## Troubleshooting

- **Windows: the app flashes a window and closes.** Open `%LOCALAPPDATA%\PlatformBuilder\install.log` (installation problems) and `run.log` (startup errors).
- **Running from source:** `cd src && python main.py`.
- More help: see the project [README](https://github.com/JCGCosta/PlatformBuilder#readme) and the wiki pages in `Documentation/PlatformBuilder.wiki`.
