package main

// 워크샵 화면용 대시보드. 외부 리소스(CDN, 폰트)를 전혀 쓰지 않습니다 → egress-less 환경, CSP 'self' 에서도 동작.
// 브라우저가 /api/chain 을 계속 호출하면서 "어느 버전/색상/태스크/AZ 가 응답했는지"를 실시간 분포로 그립니다.
// 블루/그린, 카나리(10%), 리니어(25%씩) 전환이 눈에 보입니다.
const dashboardHTML = `<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ECS Deep Dive · {{.Role}} {{.Version}}</title>
<style>
:root{--blue:#2563eb;--green:#16a34a;--bg:#0b1020;--card:#121a33;--muted:#8b95b7;--fg:#e6e9f5;--warn:#f59e0b;--bad:#ef4444}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Apple SD Gothic Neo","Noto Sans KR",sans-serif;background:var(--bg);color:var(--fg)}
header{padding:20px 28px;display:flex;align-items:center;gap:16px;border-bottom:1px solid #1f2a4d}
.badge{padding:4px 10px;border-radius:999px;font-weight:600;font-size:12px}
.color{width:18px;height:18px;border-radius:50%;display:inline-block;vertical-align:middle}
h1{font-size:20px;margin:0}main{padding:24px 28px;display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.card{background:var(--card);border:1px solid #1f2a4d;border-radius:12px;padding:16px 18px}
.card h2{font-size:13px;color:var(--muted);margin:0 0 10px;font-weight:600;letter-spacing:.02em;text-transform:uppercase}
table{width:100%;border-collapse:collapse}td{padding:4px 0;vertical-align:top}td:first-child{color:var(--muted);width:40%}
code{font:12px ui-monospace,SFMono-Regular,Menlo,monospace;word-break:break-all}
.ok{color:var(--green)}.no{color:var(--bad)}
.bar{display:flex;height:34px;border-radius:8px;overflow:hidden;margin:8px 0 12px;background:#0e1530}
.bar div{display:flex;align-items:center;justify-content:center;font-weight:700;font-size:12px;color:#fff;transition:width .4s}
.legend span{margin-right:14px}.wide{grid-column:1/-1}
#log{height:150px;overflow:auto;font:12px ui-monospace,Menlo,monospace;color:var(--muted)}
button{background:#1f2a4d;color:var(--fg);border:0;border-radius:8px;padding:6px 12px;cursor:pointer}
</style></head>
<body>
<header>
  <span class="color" style="background:{{if eq .Color "green"}}var(--green){{else}}var(--blue){{end}}"></span>
  <h1>ECS Deep Dive — {{.Role}}</h1>
  <span class="badge" style="background:#1f2a4d">version {{.Version}}</span>
  <span class="badge" style="background:{{if eq .Color "green"}}var(--green){{else}}var(--blue){{end}}">{{.Color}}</span>
  <span style="margin-left:auto;color:var(--muted)">served by task <code>{{.Meta.TaskID}}</code> · {{.Meta.AvailabilityZone}}</span>
</header>
<main>
  <section class="card wide">
    <h2>실시간 트래픽 분포 — 어떤 리비전이 응답하고 있나 (/api/chain)</h2>
    <div class="bar" id="bar"></div>
    <div class="legend" id="legend"></div>
    <div style="display:flex;gap:16px;color:var(--muted);margin-top:6px">
      <span>요청 <b id="total">0</b></span><span>오류 <b id="errors" class="no">0</b></span>
      <span>오류율 <b id="rate">0%</b></span><span>태스크 수(관측) <b id="tasks">0</b></span><span>AZ <b id="azs">-</b></span>
      <span style="margin-left:auto"><button id="toggle">일시정지</button> <button id="reset">초기화</button></span>
    </div>
  </section>
  <section class="card">
    <h2>이 태스크 (Task metadata v4)</h2>
    <table>
      <tr><td>Task ID</td><td><code>{{.Meta.TaskID}}</code></td></tr>
      <tr><td>Family:Revision</td><td><code>{{.Meta.Family}}:{{.Meta.Revision}}</code></td></tr>
      <tr><td>Launch type</td><td>{{.Meta.LaunchType}}</td></tr>
      <tr><td>AZ</td><td>{{.Meta.AvailabilityZone}}</td></tr>
      <tr><td>Image</td><td><code>{{.Meta.Image}}</code></td></tr>
      <tr><td>Image digest</td><td><code>{{.Meta.ImageDigest}}</code></td></tr>
      <tr><td>Started</td><td>{{.Started}}</td></tr>
    </table>
  </section>
  <section class="card">
    <h2>런타임 보안 상태 (Lab 02 / 03)</h2>
    <table>
      <tr><td>UID</td><td>{{.UID}} {{if eq .UID 0}}<span class="no">✗ root</span>{{else}}<span class="ok">✓ non-root</span>{{end}}</td></tr>
      <tr><td>Root FS</td><td>{{if .RootWritable}}<span class="no">✗ 쓰기 가능</span>{{else}}<span class="ok">✓ 읽기 전용</span>{{end}}</td></tr>
      <tr><td>Go / arch</td><td>{{.GoVersion}} / {{.Arch}}</td></tr>
      <tr><td>Upstream</td><td>{{if .Upstream}}backend (Service Connect){{else}}-{{end}}</td></tr>
    </table>
  </section>
  <section class="card wide">
    <h2>최근 응답</h2>
    <div id="log"></div>
  </section>
</main>
<script>
const palette={blue:'#2563eb',green:'#16a34a'};const extra=['#a855f7','#f59e0b','#06b6d4','#ec4899'];
let counts={},tasks=new Set(),azs=new Set(),total=0,errors=0,running=true;
function key(j){return (j.color||'?')+' · '+(j.version||'?')}
function colorOf(k,i){const c=k.split(' · ')[0];return palette[c]||extra[i%extra.length]}
function render(){const bar=document.getElementById('bar'),lg=document.getElementById('legend');bar.innerHTML='';lg.innerHTML='';
 const keys=Object.keys(counts).sort();const ok=keys.reduce((a,k)=>a+counts[k],0)||1;
 keys.forEach((k,i)=>{const pct=100*counts[k]/ok;const d=document.createElement('div');d.style.width=pct+'%';d.style.background=colorOf(k,i);d.textContent=pct>=8?k+' '+pct.toFixed(0)+'%':'';bar.appendChild(d);
  const s=document.createElement('span');s.innerHTML='<span class="color" style="width:10px;height:10px;background:'+colorOf(k,i)+'"></span> '+k+' — '+counts[k];lg.appendChild(s)});
 document.getElementById('total').textContent=total;document.getElementById('errors').textContent=errors;
 document.getElementById('rate').textContent=(total?100*errors/total:0).toFixed(1)+'%';document.getElementById('tasks').textContent=tasks.size;
 document.getElementById('azs').textContent=[...azs].sort().join(', ')||'-'}
function log(t){const l=document.getElementById('log');const p=document.createElement('div');p.textContent=new Date().toLocaleTimeString()+'  '+t;l.prepend(p);while(l.childNodes.length>200)l.removeChild(l.lastChild)}
async function tick(){if(!running)return;total++;try{const r=await fetch('/api/chain',{cache:'no-store'});const j=await r.json().catch(()=>({}));
 if(!r.ok){errors++;log('HTTP '+r.status+' '+(j.error||j.upstream_error||''));}else{const k=key(j);counts[k]=(counts[k]||0)+1;tasks.add(j.task_id);azs.add(j.az);
 const up=j.upstream&&j.upstream.body?' → backend '+(j.upstream.body.task&&j.upstream.body.task.task_id||'')+' ('+j.upstream.latency_ms+'ms)':'';log(k+'  task '+j.task_id+' '+j.az+up)}}
 catch(e){errors++;log('network error '+e)}render()}
setInterval(tick,250);
document.getElementById('toggle').onclick=e=>{running=!running;e.target.textContent=running?'일시정지':'재개'};
document.getElementById('reset').onclick=()=>{counts={};tasks=new Set();azs=new Set();total=0;errors=0;document.getElementById('log').innerHTML='';render()};
</script>
</body></html>`
