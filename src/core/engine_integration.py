import ast
import importlib.util
import json
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
from importlib import metadata
from pathlib import Path
from typing import Callable, List, Optional

from core.catalog import Concept, ComposedBusinessModel
from core.ui_generator import UIGenerator

PLATFORM_ROOT = Path(__file__).resolve().parents[2]
ENGINE_UI_DIR = PLATFORM_ROOT / "Engines" / "OntologyToUI"

# The UI runs in the browser at another origin and calls every endpoint of a pipeline from there, so the API allows it
RUN_API_TEMPLATE = '''
import uvicorn
from fastapi.middleware.cors import CORSMiddleware
from OntologyToAPI.core.APIGenerator import APIGenerator

if __name__ == "__main__":
    APIGen = APIGenerator(showLogs=True)
    APIGen.load_ontologies(paths={paths!r})
    APIGen.serialize_ontologies()
    api_app = APIGen.generate_api_routes()
    api_app.add_middleware(CORSMiddleware, allow_origins={origins!r}, allow_methods=["*"], allow_headers=["*"])
    uvicorn.run(api_app, host={host!r}, port={port})
'''

ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# Output patterns of the API/UI processes that deserve an explanation: (regex, hint). The first group may be used in the hint.
HINTS = [
    (re.compile(r"No module named '([\w.]+)'"),
     "The Python module '{0}' is not installed in this environment. Install it with pip, or with 'Add Addon' if it is your own package, then run again."),
    (re.compile(r"Cannot find module|ERR_MODULE_NOT_FOUND|Failed to resolve import|Could not resolve"),
     "A JavaScript package of the UI is missing. Stop and press RUN again: incomplete installs are repaired automatically. If it persists, delete the 'node_modules' folder of Engines/OntologyToUI and of src/generated/ui and run again."),
    (re.compile(r"EADDRINUSE|Port \d+ is already in use|address already in use|Errno 98|Errno 10048|\b10048\b"),
     "The port is already in use by another program. Pick another port in the RUN dialog or close the program using it."),
    (re.compile(r"npm (?:ERR!|error) (?:code )?(?:ENOTFOUND|ETIMEDOUT|ECONNRESET|EAI_AGAIN)"),
     "npm could not reach the internet to download the UI packages. Check the connection and run again."),
]


def npm_install_needed(package_dir: Path, check_mtime: bool = False) -> Optional[str]:
    """Why 'npm install' must run in package_dir (None if node_modules is complete). Checking only that node_modules exists is not
    enough: an install that was interrupted leaves the folder behind without all the packages."""
    modules = package_dir / "node_modules"
    package_json = package_dir / "package.json"
    marker = modules / ".package-lock.json"  # npm writes it when an install finishes
    if not modules.is_dir():
        return "packages not installed yet"
    if not marker.is_file():
        return "the previous install did not finish"
    if check_mtime and package_json.stat().st_mtime > marker.stat().st_mtime:  # only for folders this app writes itself
        return "package.json changed"
    try:
        wanted = json.loads(package_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for name in {**wanted.get("dependencies", {}), **wanted.get("devDependencies", {})}:
        if not (modules / name).is_dir():
            return f"package '{name}' is missing"
    return None


class EngineIntegration:
    def __init__(self, output_dir=PLATFORM_ROOT / "src" / "generated"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.api_process: Optional[subprocess.Popen] = None
        self.ui_process: Optional[subprocess.Popen] = None
        # Output of the API/UI processes, read by background threads and drained by the IDE (the console is not thread-safe)
        self._log_queue: "queue.Queue[str]" = queue.Queue()

    def drain_logs(self) -> List[str]:
        """The lines the API/UI processes wrote since the last call."""
        lines = []
        while True:
            try:
                lines.append(self._log_queue.get_nowait())
            except queue.Empty:
                return lines

    def _pump(self, process: subprocess.Popen, tag: str, copy_to: Optional[Path] = None):
        """Reads a process' output line by line into the log queue (and a file), explains known failures, and reports how it ended."""
        hinted = set()
        log_file = open(copy_to, "w", encoding="utf-8") if copy_to else None
        try:
            for raw in iter(process.stdout.readline, b""):
                line = ANSI_ESCAPE.sub("", raw.decode("utf-8", "replace")).rstrip()
                if log_file:
                    log_file.write(line + "\n")
                    log_file.flush()
                if not line.strip():
                    continue
                self._log_queue.put(f"[{tag}] {line}")
                for i, (pattern, hint) in enumerate(HINTS):
                    match = pattern.search(line)
                    if match and (i, match.group(0)) not in hinted:
                        hinted.add((i, match.group(0)))
                        groups = match.groups()
                        self._log_queue.put(f"[{tag}] >>> " + hint.format(*(g.split(".")[0] for g in groups)))
            code = process.wait()
        finally:
            if log_file:
                log_file.close()
        if getattr(process, "pb_stopped", False):
            self._log_queue.put(f"[{tag}] stopped.")
        elif code != 0:
            self._log_queue.put(f"[{tag}] >>> stopped unexpectedly (exit code {code}). Read the messages above for the reason.")
        else:
            self._log_queue.put(f"[{tag}] finished.")

    def _spawn(self, command, tag: str, copy_to: Optional[Path] = None, **kwargs) -> subprocess.Popen:
        """Starts a process with its output piped into the console."""
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", FORCE_COLOR="0", NO_COLOR="1")
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, **kwargs)
        threading.Thread(target=self._pump, args=(process, tag, copy_to), daemon=True).start()
        return process

    def _missing_imports(self, concept: Concept) -> List[str]:
        """Top-level modules imported by the concept's .py that are neither installed, standard library nor files next to it.
        Only a warning: the API will show the real error if it is wrong."""
        try:
            tree = ast.parse((self.output_dir / concept.python_file).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError) as e:
            return [f"(could not read the file: {e})"]
        local = {p.stem for p in Path(concept.package_dir).rglob("*.py")} | {p.name for p in Path(concept.package_dir).rglob("*") if p.is_dir()}
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
        missing = []
        for name in sorted(names - local - set(sys.stdlib_module_names)):
            try:
                if importlib.util.find_spec(name) is None:
                    missing.append(name)
            except (ImportError, ValueError):
                pass
        return missing

    @staticmethod
    def _alive(process: Optional[subprocess.Popen]) -> bool:
        return process is not None and process.poll() is None

    def is_running(self) -> bool:
        return self._alive(self.api_process) or self._alive(self.ui_process)

    @staticmethod
    def _terminate(process: Optional[subprocess.Popen]):
        if not EngineIntegration._alive(process):
            return
        process.pb_stopped = True  # so the log says "stopped" instead of "stopped unexpectedly"
        if os.name == "posix" and os.getpgid(process.pid) == process.pid:
            os.killpg(process.pid, signal.SIGTERM)  # the UI runs in its own session (a shell with npm and node under it)
        elif os.name == "posix":
            process.terminate()
        else:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        process.wait()

    def stop(self):
        self._terminate(self.api_process)
        self._terminate(self.ui_process)
        self.api_process = self.ui_process = None

    def _copy_concept_files(self, concept: Concept) -> str:
        """Copies the concept's .ttl and .py as they are into the output dir, keeping the paths the .ttl refers to
        (OntologyToAPI resolves hasPythonFile against the working directory). Returns the copied .ttl path (relative)."""
        package_dir = Path(concept.package_dir)
        python_rel = Path(concept.python_file)
        for base in (package_dir.parent, package_dir, Path(concept.ttl_path).parent):
            if (base / python_rel).is_file():
                dest = self.output_dir / python_rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(base / python_rel, dest)
                break
        else:
            raise FileNotFoundError(f"{concept.name}: python file '{concept.python_file}' not found")
        ttl_rel = Path(concept.ttl_path).relative_to(package_dir.parent)
        (self.output_dir / ttl_rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(concept.ttl_path, self.output_dir / ttl_rel)
        return f"./{ttl_rel.as_posix()}"

    def run_engines(self, business_models: List[ComposedBusinessModel], log_callback: Callable = print,
                    api_host: str = "127.0.0.1", api_port: int = 5000, ui_host: str = "127.0.0.1", ui_port: int = 3000,
                    ui_settings: Optional[dict] = None) -> bool:
        concepts = {c.key: c for bm in business_models for c in bm.concepts}
        if not concepts:
            log_callback("There are no concepts in the canvas.")
            return False

        # 1. OntologyToAPI: one endpoint per concept, straight from the package's own .ttl/.py
        try:
            ttl_paths = sorted({self._copy_concept_files(c) for c in concepts.values()})
        except FileNotFoundError as e:
            log_callback(str(e))
            return False
        log_callback(f"Python: {sys.executable}")
        for concept in concepts.values():
            missing = self._missing_imports(concept)
            if missing:
                log_callback(f"Warning: '{concept.name}' imports {', '.join(missing)}, which "
                             f"{'is' if len(missing) == 1 else 'are'} not installed here. Install {'it' if len(missing) == 1 else 'them'} "
                             "with pip (or 'Add Addon' for your own package) or the API will fail to load this concept.")
        run_api = self.output_dir / "runAPI.py"
        origins = sorted({f"http://{h}:{ui_port}" for h in (ui_host, "localhost", "127.0.0.1")})
        run_api.write_text(RUN_API_TEMPLATE.format(paths=ttl_paths, origins=origins, host=api_host, port=api_port))
        log_callback(f"API runner written to {run_api}")
        if importlib.util.find_spec("OntologyToAPI") is None:
            log_callback("The 'ontologytoapi' package is not installed (pip install ontologytoapi); run the runner manually after installing it.")
        else:
            self.stop()
            log_callback(f"Starting the API with ontologytoapi {metadata.version('ontologytoapi')}...")
            self.api_process = self._spawn([sys.executable, str(run_api)], "API", cwd=self.output_dir)
            log_callback(f"API starting at http://{api_host}:{api_port}/docs (its messages appear below)")

        # 2. OntologyToUI: one view per business model, run as a sequence of calls to the endpoints above
        api_url = f"http://{'127.0.0.1' if api_host in ('0.0.0.0', '') else api_host}:{api_port}"
        return self._run_ui(business_models, api_url, log_callback, ui_host, ui_port, ui_settings)

    def _run_ui(self, business_models: List[ComposedBusinessModel], api_url: str, log_callback: Callable,
                ui_host: str, ui_port: int, ui_settings: Optional[dict] = None) -> bool:
        ui_dir = self.output_dir / "ui"
        try:
            views = UIGenerator(ui_dir, ENGINE_UI_DIR).generate(business_models, api_url, ui_settings)
        except FileNotFoundError as e:
            log_callback(str(e))
            return False
        log_callback(f"UI generated at {ui_dir} with {len(views)} view(s): {', '.join(views)}")
        npm = shutil.which("npm")
        if npm is None:
            log_callback("npm was not found; install Node.js and run 'npm install && npm run dev' in the UI folder.")
            return True
        # npm install only runs when something is missing or incomplete, and in the background (the first run downloads packages)
        steps = []
        engine_reason = npm_install_needed(ENGINE_UI_DIR)
        if engine_reason:
            log_callback(f"Installing the OntologyToUI packages ({engine_reason}); the first time this can take a few minutes...")
            steps.append([npm, "--prefix", str(ENGINE_UI_DIR), "install", "--no-audit", "--no-fund"])
        ui_reason = npm_install_needed(ui_dir, check_mtime=True)
        if ui_reason:
            log_callback(f"Installing the generated UI packages ({ui_reason})...")
            steps.append([npm, "install", "--no-audit", "--no-fund"])
        steps.append([npm, "run", "dev", "--", "--host", ui_host, "--port", str(ui_port), "--strictPort"])
        command = " && ".join(shlex.join(step) if os.name == "posix" else subprocess.list2cmdline(step) for step in steps)
        self._terminate(self.ui_process)
        self.ui_process = self._spawn(command, "UI", copy_to=ui_dir / "ui.log", shell=True, cwd=ui_dir,
                                      start_new_session=os.name == "posix")
        log_callback(f"UI starting at http://{ui_host}:{ui_port} (npm messages appear below; also saved in {ui_dir / 'ui.log'})")
        return True
