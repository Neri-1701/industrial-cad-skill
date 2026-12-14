# Industrial CAD

[Español](README.es.md) | [Apache 2.0](LICENSE)

An agent skill for converting technical drawings into 3D review models. The assistant interprets the drawing and prepares JSON. CadQuery generates geometry locally, reimports STEP, and creates a standalone HTML viewer.

## Get started with Claude, Gemini, or ChatGPT

Attach [INSTRUCTIONS.md](INSTRUCTIONS.md) along with the authorized PDF, or use the full package in an environment with file access and Python. If your agent recognizes `SKILL.md`, point it to the industrial-cad skill directory. In a text-only chat, paste the instructions and the JSON example for the selected component family. The agent should respond in your language unless you request otherwise.

> Use industrial-cad with this PDF. Review every sheet and create a preliminary model in mm. Deliver the JSON, dimensional evidence, STEP, HTML, and validation report. Identify typical and pending dimensions. If CadQuery is unavailable, return the JSON ready to run.

## Run locally

From the package root on macOS or Linux with Python 3.12:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
.venv/bin/python scripts/build.py examples/piping.json --out out/tubos
.venv/bin/python scripts/build.py examples/vessel.json --out out/equipo
.venv/bin/python scripts/build.py examples/piping-multi.json --out out/cabezal
.venv/bin/python scripts/selftest.py
```

Open `index.html` in each output folder. Drag to rotate and select a component to isolate it. Each folder includes `model.step`, `parts.csv`, `bom.csv`, `input.json`, and `validation.json`. Use a new output directory for each revision. To change a shared component family, edit `library` in the input and regenerate.

The examples are synthetic. The engine validates solids, centers, and volumes using STEP exchange tolerances of 0.01 mm and 0.001% relative volume error, and lists clashes between components. `selftest.py` builds the examples and sweeps threaded and welded elbows and tees through all tested orientations with a STEP round trip. Manufacturing details, bevels, threads, and mechanical calculations remain out of scope. Eccentric reducers, olets, short-radius elbows other than the specified radius, axial nozzles, and complex internals require additional templates.

Keep private inputs out of the repository. The viewer contains model geometry and text. Share each result only with authorized recipients. Geometric validation is not engineering approval.

## License

[Apache License 2.0](LICENSE).
