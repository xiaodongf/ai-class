const v="https://cdn.jsdelivr.net/pyodide/v0.27.5/full/",A=`${v}pyodide.mjs`;let i=null,d=null,_=null,w=null,x=0,y=null;function a(r){self.postMessage(r)}function h(r){y&&a({type:"output",id:y,output:r})}function T(r){if(!_||!w)throw new Error("Interactive input() requires Cross-Origin Isolation (SharedArrayBuffer). Reload the page once or serve over localhost/HTTPS.");for(Atomics.store(_,0,1),Atomics.store(_,1,0),a({type:"stdin_request",prompt:r||""});Atomics.load(_,0)===1;)if(Atomics.wait(_,0,1,200),d&&Atomics.load(d,0)===2)throw Atomics.store(_,0,0),a({type:"stdin_done"}),new Error("__STUDIO_KEYBOARD_INTERRUPT__");const e=Atomics.load(_,0),t=Atomics.load(_,1);if(Atomics.store(_,0,0),a({type:"stdin_done"}),e===3)throw new Error("__STUDIO_KEYBOARD_INTERRUPT__");const s=new Uint8Array(t);return s.set(w.subarray(0,t)),new TextDecoder().decode(s)}const O=`
import ast
import base64
import builtins
import importlib
import io
import json
import os
import sys
import time
import traceback
import unittest

if '/workspace' not in sys.path:
    sys.path.insert(0, '/workspace')

__studio_ns__ = {"__name__": "__main__", "__doc__": None}

_ERROR_HINTS = {
    "SyntaxError": "Check for missing colons (:), unclosed quotes, or mismatched parentheses.",
    "IndentationError": "Make sure all lines in the same block use consistent spaces (4 spaces per level).",
    "NameError": "That variable or function hasn't been defined yet—check spelling or run earlier cells first.",
    "TypeError": "You combined incompatible types (for example, adding a string and a number without int() or str()).",
    "IndexError": "You tried to access a list or string index that is out of range (remember indexing starts at 0).",
    "KeyError": "That key isn't in the dictionary. Use dict.get(key, default) to look up safely.",
    "ValueError": "The function got the right type, but an invalid value (e.g., int('abc')).",
    "ZeroDivisionError": "Check that the denominator isn't 0 before dividing.",
    "ModuleNotFoundError": "Install the package with %pip install <package> or check your local .py filename.",
    "RecursionError": "A function called itself too many times—check your base case.",
}

class _StreamProxy:
    def __init__(self, stream_name):
        self.stream_name = stream_name
    def write(self, text):
        if text:
            __js_emit_output__(json.dumps({
                "output_type": "stream",
                "name": self.stream_name,
                "text": str(text)
            }))
        return len(text)
    def flush(self):
        pass

def _format_rich_data(obj):
    data = {}
    if hasattr(obj, "_repr_html_"):
        try:
            html = obj._repr_html_()
            if isinstance(html, str):
                data["text/html"] = html
        except Exception:
            pass
    if hasattr(obj, "_repr_svg_"):
        try:
            svg = obj._repr_svg_()
            if isinstance(svg, str):
                data["image/svg+xml"] = svg
        except Exception:
            pass
    if hasattr(obj, "_repr_png_"):
        try:
            png = obj._repr_png_()
            if isinstance(png, bytes):
                data["image/png"] = base64.b64encode(png).decode("ascii")
            elif isinstance(png, str):
                data["image/png"] = png
        except Exception:
            pass
    try:
        data["text/plain"] = repr(obj)
    except Exception:
        data["text/plain"] = str(obj)
    return data

def display(*objs):
    for obj in objs:
        data = _format_rich_data(obj)
        __js_emit_output__(json.dumps({
            "output_type": "display_data",
            "data": data,
            "metadata": {}
        }))

__studio_ns__["display"] = display

def _studio_input(prompt=""):
    if prompt:
        sys.stdout.write(str(prompt))
    try:
        val = __js_read_stdin__(str(prompt))
    except Exception as exc:
        if "__STUDIO_KEYBOARD_INTERRUPT__" in str(exc):
            raise KeyboardInterrupt("Input cancelled")
        raise RuntimeError(str(exc))
    sys.stdout.write(str(val) + "\\n")
    return val

builtins.input = _studio_input

def _flush_matplotlib():
    if "matplotlib.pyplot" not in sys.modules:
        return
    try:
        plt = sys.modules["matplotlib.pyplot"]
        fignums = plt.get_fignums()
        for num in list(fignums):
            fig = plt.figure(num)
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
            buf.seek(0)
            b64 = base64.b64encode(buf.read()).decode("ascii")
            __js_emit_output__(json.dumps({
                "output_type": "display_data",
                "data": {"image/png": b64},
                "metadata": {}
            }))
            plt.close(fig)
    except Exception:
        pass

def _patch_matplotlib_if_loaded():
    if "matplotlib" in sys.modules:
        try:
            import matplotlib
            matplotlib.use("Agg", force=False)
        except Exception:
            pass
    if "matplotlib.pyplot" in sys.modules:
        plt = sys.modules["matplotlib.pyplot"]
        if not getattr(plt, "_studio_patched", False):
            plt.show = lambda *a, **kw: _flush_matplotlib()
            plt._studio_patched = True

def __studio_invalidate_modules__(changed_paths):
    changed_norm = set(os.path.normpath(os.path.join('/workspace', p)) for p in changed_paths)
    to_remove = []
    for name, mod in list(sys.modules.items()):
        mod_file = getattr(mod, "__file__", None)
        if not mod_file:
            continue
        norm_file = os.path.normpath(mod_file)
        if norm_file.startswith("/workspace"):
            if not changed_norm or norm_file in changed_norm or any(
                os.path.dirname(p).startswith(os.path.dirname(norm_file)) for p in changed_norm
            ):
                to_remove.append(name)
    for name in to_remove:
        sys.modules.pop(name, None)
    importlib.invalidate_caches()

def _clean_traceback(exc):
    tb_lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
    cleaned = []
    for line in tb_lines:
        if "studio_exec" in line or "_pyodide" in line or "pyodide/_base" in line:
            continue
        cleaned.append(line.rstrip("\\n"))
    if not cleaned:
        cleaned = [f"{type(exc).__name__}: {exc}"]
    return cleaned

def __studio_run_cell__(source, exec_count):
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout = _StreamProxy("stdout")
    sys.stderr = _StreamProxy("stderr")
    _patch_matplotlib_if_loaded()
    t0 = time.perf_counter()
    ok = True
    try:
        # Handle simple line magics
        lines = source.splitlines()
        cleaned_lines = []
        time_cell = False
        for line in lines:
            stripped = line.strip()
            if stripped == "%time" or stripped == "%%time":
                time_cell = True
                continue
            if stripped == "%who" or stripped == "%whos":
                names = [k for k in __studio_ns__ if not k.startswith("_") and k != "display"]
                print("Variables:", ", ".join(names) if names else "(none)")
                continue
            if stripped.startswith("!ls"):
                target = stripped[3:].strip() or "."
                full = os.path.join("/workspace", target)
                if os.path.isdir(full):
                    print("\\n".join(sorted(os.listdir(full))))
                else:
                    print(f"Directory not found: {target}")
                continue
            if stripped.startswith("!cat "):
                target = stripped[5:].strip()
                full = os.path.join("/workspace", target)
                if os.path.isfile(full):
                    with open(full, "r", encoding="utf-8", errors="replace") as f:
                        print(f.read())
                else:
                    print(f"File not found: {target}")
                continue
            cleaned_lines.append(line)

        code_to_run = "\\n".join(cleaned_lines)
        if code_to_run.strip():
            tree = ast.parse(code_to_run, filename=f"<cell [{exec_count}]>", mode="exec")
            last_expr = None
            if tree.body and isinstance(tree.body[-1], ast.Expr):
                last_expr = ast.Expression(body=tree.body.pop().value)
                ast.fix_missing_locations(last_expr)

            if tree.body:
                compiled_stmt = compile(tree, filename=f"<cell [{exec_count}]>", mode="exec")
                exec(compiled_stmt, __studio_ns__, __studio_ns__)

            _patch_matplotlib_if_loaded()

            if last_expr is not None:
                compiled_expr = compile(last_expr, filename=f"<cell [{exec_count}]>", mode="eval")
                result = eval(compiled_expr, __studio_ns__, __studio_ns__)
                _patch_matplotlib_if_loaded()
                if result is not None:
                    __js_emit_output__(json.dumps({
                        "output_type": "execute_result",
                        "execution_count": exec_count,
                        "data": _format_rich_data(result),
                        "metadata": {}
                    }))

        _flush_matplotlib()
        if time_cell:
            elapsed = (time.perf_counter() - t0) * 1000
            print(f"Wall time: {elapsed:.1f} ms")
    except BaseException as exc:
        ok = False
        ename = type(exc).__name__
        evalue = str(exc)
        __js_emit_output__(json.dumps({
            "output_type": "error",
            "ename": ename,
            "evalue": evalue,
            "traceback": _clean_traceback(exc),
            "hint": _ERROR_HINTS.get(ename)
        }))
    finally:
        sys.stdout = old_out
        sys.stderr = old_err

    return json.dumps({
        "ok": ok,
        "durationMs": round((time.perf_counter() - t0) * 1000, 1)
    })

def __studio_list_variables__():
    items = []
    skip_types = {"module"}
    for name, val in __studio_ns__.items():
        if name.startswith("_") or name == "display":
            continue
        tname = type(val).__name__
        if tname in skip_types:
            continue
        summary = ""
        if hasattr(val, "shape"):
            try:
                summary = f"shape={tuple(val.shape)}"
            except Exception:
                pass
        elif isinstance(val, (list, tuple, set, dict, str)):
            summary = f"len={len(val)}"
        try:
            preview = repr(val)
            if len(preview) > 90:
                preview = preview[:87] + "..."
        except Exception:
            preview = f"<{tname}>"
        items.append({
            "name": name,
            "type": tname,
            "summary": summary,
            "preview": preview
        })
    items.sort(key=lambda x: x["name"].lower())
    return json.dumps(items)

def __studio_run_tests__(test_dir="tests"):
    t0 = time.perf_counter()
    __studio_invalidate_modules__([])
    target_dir = os.path.join("/workspace", test_dir)
    cases = []
    raw_lines = []

    if not os.path.isdir(target_dir):
        return json.dumps({
            "passed": 0, "failed": 0, "errors": 0, "total": 0,
            "durationMs": 0, "cases": [],
            "rawOutput": f"No '{test_dir}/' folder found in this workspace."
        })

    test_files = []
    for root, _, files in os.walk(target_dir):
        for fn in sorted(files):
            if fn.startswith("test_") and fn.endswith(".py"):
                test_files.append(os.path.join(root, fn))

    if not test_files:
        return json.dumps({
            "passed": 0, "failed": 0, "errors": 0, "total": 0,
            "durationMs": 0, "cases": [],
            "rawOutput": f"No test_*.py files found under '{test_dir}/'."
        })

    for filepath in test_files:
        rel = os.path.relpath(filepath, "/workspace")
        mod_name = "_studio_test_" + rel.replace("/", "_").replace(".", "_")
        try:
            spec = importlib.util.spec_from_file_location(mod_name, filepath)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception as exc:
            msg = "\\n".join(_clean_traceback(exc))
            cases.append({
                "name": f"import {rel}",
                "file": rel,
                "status": "error",
                "durationMs": 0,
                "message": msg
            })
            raw_lines.append(f"ERROR collecting {rel}: {exc}")
            continue

        # 1) Plain pytest-style def test_*() functions
        for attr_name in sorted(dir(mod)):
            obj = getattr(mod, attr_name)
            if attr_name.startswith("test_") and callable(obj):
                ct0 = time.perf_counter()
                try:
                    obj()
                    dt = round((time.perf_counter() - ct0) * 1000, 1)
                    cases.append({"name": attr_name, "file": rel, "status": "passed", "durationMs": dt})
                    raw_lines.append(f"PASS {rel}::{attr_name} ({dt}ms)")
                except AssertionError as exc:
                    dt = round((time.perf_counter() - ct0) * 1000, 1)
                    tb = "\\n".join(_clean_traceback(exc))
                    cases.append({"name": attr_name, "file": rel, "status": "failed", "durationMs": dt, "message": tb})
                    raw_lines.append(f"FAIL {rel}::{attr_name}: {exc}")
                except Exception as exc:
                    dt = round((time.perf_counter() - ct0) * 1000, 1)
                    tb = "\\n".join(_clean_traceback(exc))
                    cases.append({"name": attr_name, "file": rel, "status": "error", "durationMs": dt, "message": tb})
                    raw_lines.append(f"ERROR {rel}::{attr_name}: {exc}")

            # 2) unittest.TestCase subclasses
            elif isinstance(obj, type) and issubclass(obj, unittest.TestCase) and obj is not unittest.TestCase:
                loader = unittest.TestLoader()
                for test_name in loader.getTestCaseNames(obj):
                    ct0 = time.perf_counter()
                    inst = obj(methodName=test_name)
                    res = unittest.TestResult()
                    inst.run(res)
                    dt = round((time.perf_counter() - ct0) * 1000, 1)
                    label = f"{attr_name}.{test_name}"
                    if res.wasSuccessful():
                        cases.append({"name": label, "file": rel, "status": "passed", "durationMs": dt})
                        raw_lines.append(f"PASS {rel}::{label}")
                    elif res.failures:
                        cases.append({"name": label, "file": rel, "status": "failed", "durationMs": dt, "message": res.failures[0][1]})
                        raw_lines.append(f"FAIL {rel}::{label}")
                    elif res.errors:
                        cases.append({"name": label, "file": rel, "status": "error", "durationMs": dt, "message": res.errors[0][1]})
                        raw_lines.append(f"ERROR {rel}::{label}")

    passed = sum(1 for c in cases if c["status"] == "passed")
    failed = sum(1 for c in cases if c["status"] == "failed")
    errors = sum(1 for c in cases if c["status"] == "error")
    total = len(cases)
    duration = round((time.perf_counter() - t0) * 1000, 1)
    raw_lines.append(f"\\nSummary: {passed} passed, {failed} failed, {errors} errors in {duration}ms")

    return json.dumps({
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "total": total,
        "durationMs": duration,
        "cases": cases,
        "rawOutput": "\\n".join(raw_lines)
    })
`;function E(r,e){if(r.analyzePath(e).exists)for(const t of r.readdir(e)){if(t==="."||t==="..")continue;const s=`${e}/${t}`,n=r.stat(s);r.isDir(n.mode)?(E(r,s),r.rmdir(s)):r.unlink(s)}}function k(r,e){if(!i)return;const t=i.FS;t.mkdirTree("/workspace"),e||E(t,"/workspace");for(const[n,o]of Object.entries(r)){const l=n.replace(/^\/+/,"");if(!l)continue;const p=`/workspace/${l}`,b=p.slice(0,p.lastIndexOf("/"));if(b&&t.mkdirTree(b),o.encoding==="base64"){const m=atob(o.content),f=new Uint8Array(m.length);for(let u=0;u<m.length;u++)f[u]=m.charCodeAt(u);t.writeFile(p,f)}else t.writeFile(p,o.content)}const s=i.globals.get("__studio_invalidate_modules__");s&&s(e??[])}async function g(r){if(!i||r.length===0)return{installed:[],failed:[]};const e=[],t=[],s=Array.from(new Set(r.map(o=>o.trim()).filter(Boolean)));if(s.length===0)return{installed:e,failed:t};a({type:"status",status:"loading",detail:`Loading packages: ${s.join(", ")}...`});let n=!1;for(const o of s)try{await i.loadPackage(o),e.push(o)}catch{try{n||(await i.loadPackage("micropip"),n=!0),await i.pyimport("micropip").install(o),e.push(o)}catch{t.push(o)}}return a({type:"status",status:"ready"}),{installed:e,failed:t}}function I(r){const e=[],t=[];for(const s of r.split(`
`)){const n=s.trim().match(/^[%!]pip\s+install\s+(.+)$/);if(n){const o=n[1].split(/\s+/).filter(l=>l&&!l.startsWith("-"));e.push(...o)}else t.push(s)}return{packages:e,strippedCode:t.join(`
`)}}async function j(r,e){if(r&&(d=new Int32Array(r)),e&&(_=new Int32Array(e,0,2),w=new Uint8Array(e,8)),i)return;a({type:"status",status:"loading",detail:"Loading Python 3.12 (Pyodide WASM)..."}),i=await(await import(A)).loadPyodide({indexURL:v}),d&&i.setInterruptBuffer&&i.setInterruptBuffer(d),i.FS.mkdirTree("/workspace"),i.FS.chdir("/workspace"),i.globals.set("__js_emit_output__",s=>{try{h(JSON.parse(s))}catch{}}),i.globals.set("__js_read_stdin__",s=>T(s)),i.runPython(O),a({type:"status",status:"ready"})}self.onmessage=async r=>{const e=r.data,t=String(e.id??""),s=String(e.type??"");try{if(s==="init"){await j(e.interruptBuffer,e.stdinBuffer),e.files&&k(e.files),Array.isArray(e.packages)&&e.packages.length>0&&await g(e.packages),a({type:"response",id:t,ok:!0});return}if(await j(),!i)throw new Error("Pyodide failed to initialize");if(s==="sync_files"){k(e.files,e.changedPaths),a({type:"response",id:t,ok:!0});return}if(s==="install_packages"){const n=await g(e.packages);a({type:"response",id:t,ok:!0,result:n});return}if(s==="execute"){d&&Atomics.store(d,0,0),x+=1,y=t,a({type:"status",status:"running"});const n=String(e.code??""),{packages:o,strippedCode:l}=I(n);if(o.length>0){h({output_type:"stream",name:"stdout",text:`Installing packages: ${o.join(", ")}...
`});const c=await g(o);c.installed.length>0&&h({output_type:"stream",name:"stdout",text:`Installed: ${c.installed.join(", ")}
`}),c.failed.length>0&&h({output_type:"stream",name:"stderr",text:`Could not install: ${c.failed.join(", ")}
`}),a({type:"status",status:"running"})}const p=[];if(/\b(import|from)\s+matplotlib\b/.test(l)&&p.push("matplotlib"),/\b(import|from)\s+numpy\b/.test(l)&&p.push("numpy"),/\b(import|from)\s+pandas\b/.test(l)&&p.push("pandas"),p.length>0){const c=p.filter(R=>{try{return!i.runPython(`"${R}" in sys.modules`)}catch{return!0}});c.length>0&&(await g(c),a({type:"status",status:"running"}))}const m=i.globals.get("__studio_run_cell__")(l,x),f=JSON.parse(m),u=i.globals.get("__studio_list_variables__"),S=JSON.parse(u());y=null,a({type:"status",status:"ready"}),a({type:"response",id:t,ok:!0,result:{ok:f.ok,executionCount:x,durationMs:f.durationMs,variables:S}});return}if(s==="list_variables"){const n=i.globals.get("__studio_list_variables__"),o=JSON.parse(n());a({type:"response",id:t,ok:!0,result:o});return}if(s==="run_tests"){a({type:"status",status:"running",detail:"Running tests..."});const n=i.globals.get("__studio_run_tests__"),o=JSON.parse(n(String(e.testDir??"tests")));a({type:"status",status:"ready"}),a({type:"response",id:t,ok:!0,result:o});return}if(s==="run_json_rpc"){d&&Atomics.store(d,0,0),a({type:"status",status:"running",detail:"Running strategy..."}),i.globals.set("__rpc_code__",String(e.code??"")),i.globals.set("__rpc_payload_json__",JSON.stringify(e.payload??null));const n=i.runPython(`
import json as _rpc_json
_rpc_ns = {"__rpc_payload__": _rpc_json.loads(__rpc_payload_json__)}
exec(__rpc_code__, _rpc_ns, _rpc_ns)
_rpc_json.dumps(_rpc_ns.get("__rpc_result__", None))
`);a({type:"status",status:"ready"}),a({type:"response",id:t,ok:!0,result:JSON.parse(n)});return}}catch(n){y=null,a({type:"status",status:"error",detail:String(n)}),a({type:"response",id:t,ok:!1,error:n instanceof Error?n.message:String(n)})}};
