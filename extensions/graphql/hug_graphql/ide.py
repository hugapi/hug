"""Self-contained query editor without external assets or saved credentials."""

HTML = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Hug · GraphQL</title><style>
body{font:16px system-ui;background:#102233;color:#ebf6ff;margin:5vw}h1{font-weight:500}
button,input,textarea,pre{box-sizing:border-box;background:#19344c;color:inherit;border:1px solid #6b889c;border-radius:6px;padding:12px;font:16px monospace}
textarea,input,pre{width:100%;margin:8px 0 18px}button{background:#78ebbd;color:#102233;cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:24px}
</style><h1>Hug / GraphQL</h1><main><form>
<label>Operation<textarea rows=10 id=q>{ __typename }</textarea></label>
<label>Variables<textarea rows=3 id=v>{}</textarea></label>
<label>Authorization<input type=password autocomplete=off id=a></label>
<button>Run operation</button> Ctrl + Enter</form><section>Response<pre aria-live=polite id=result>Ready</pre></section></main>
<script>const form=document.querySelector('form');
form.onkeydown=e=>{if(e.ctrlKey&&e.key==='Enter'){e.preventDefault();form.requestSubmit()}};
form.onsubmit=async e=>{e.preventDefault();const button=form.querySelector('button');if(button.disabled)return;
button.disabled=true;try{const headers={'Content-Type':'application/json'};if(a.value)headers.Authorization=a.value;
const response=await fetch(location.pathname,{method:'POST',headers,body:JSON.stringify({query:q.value,variables:JSON.parse(v.value)})});
result.textContent=JSON.stringify(await response.json(),null,2)}catch{result.textContent='Check variables and connection before trying again.'}finally{button.disabled=false}}</script></html>"""
