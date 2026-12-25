"use strict";
const runtime = new URL("runtime/", self.location.href).href;
const ready = (async () => {
  importScripts(runtime + "pyodide.js");
  const py = await loadPyodide({indexURL: runtime});
  await py.loadPackage("sqlite3");
  for (const [name,url] of [["verify_eval_contract.py","../verify_eval_contract.py"],["engine.py","engine.py"]]) {
    const response = await fetch(url);
    if (!response.ok) throw new Error("Could not load " + name);
    py.FS.writeFile("/home/pyodide/" + name, await response.text());
  }
  await py.runPythonAsync("import sys\nsys.path.insert(0, '/home/pyodide')\nfrom engine import dispatch");
  return py;
})();
ready.then(() => postMessage({type:"ready"})).catch(err => postMessage({type:"fatal",error:String(err)}));
self.onmessage = async ({data}) => {
  try {
    const py = await ready;
    py.globals.set("request_json",JSON.stringify({action:data.action,args:data.args}));
    const output = await py.runPythonAsync("dispatch(request_json)");
    postMessage({id:data.id,result:JSON.parse(output)});
  } catch (error) {
    postMessage({id:data.id,error:String(error).split("\n").filter(Boolean).at(-1)});
  }
};
