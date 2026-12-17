"use strict";

const main = document.querySelector("#main");
const notice = document.querySelector("#notice");
const kinds = {tool:"저작도구", tool_manual:"저작도구 설명서", model:"AI 모델", model_manual:"AI 모델 설명서", video:"교육 영상", document:"기타 문서"};
const statuses = {queued:"대기 중", running:"실행 중", done:"완료", failed:"실패", interrupted:"중단"};
const tabs = {files:"학습 파일", resources:"부속 자료", sections:"공개 설명"};
let version = 0;
let paneVersion = 0;
let previewVersion = 0;
let lastCatalog = "#/catalog";
let detail = null;
let timer = null;
let indexTimer = null;
let indexVersion = 0;
let toastTimer = null;
let catalogFilter = new URLSearchParams();

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[char]));
}

function publicLink(value) {
  if (!value) return "";
  try {
    const url = new URL(value);
    return ["https:","http:"].includes(url.protocol) ? url.href : "";
  } catch { return ""; }
}

function date(value) {
  if (!value) return "미조회";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? String(value) : parsed.toLocaleString("ko-KR", {dateStyle:"short", timeStyle:"short"});
}

function bytes(value) {
  if (value == null || !Number.isFinite(Number(value))) return "미확인";
  let size = Number(value), unit = 0;
  const units = ["B","KB","MB","GB","TB","PB"];
  while (size >= 1000 && unit < units.length - 1) { size /= 1000; unit++; }
  return size.toLocaleString("ko-KR", {maximumFractionDigits:2}) + " " + units[unit];
}

function sizeLabel(item) {
  if (item.size_status === "exact") return "서버 확인 · " + bytes(item.size_bytes);
  if (item.display_size || item.size_status === "estimate") return "추정 · " + (item.display_size || bytes(item.size_bytes));
  return "크기 미확인";
}

function showNotice(message) {
  clearTimeout(toastTimer);
  notice.textContent = message;
  notice.hidden = !message;
  if (message) toastTimer = setTimeout(() => { notice.hidden = true; }, 6000);
}

async function api(path, data) {
  const opts = data === undefined ? {} : {
    method:"POST",
    headers:{"Content-Type":"application/json", "X-Requested-With":"AIHubDesk"},
    body:JSON.stringify(data)
  };
  const response = await fetch(path, {cache:"no-store", credentials:"same-origin", ...opts});
  if (!response.ok) {
    const err = await response.json().catch(() => null);
    throw new Error(typeof err?.detail === "string" ? err.detail : "요청을 처리하지 못했습니다 (HTTP " + response.status + ").");
  }
  return response.json();
}

function dsPath(action = "") {
  return "/api/datasets/" + encodeURIComponent(detail.key) + (action ? "/" + action : "");
}

function count(number) { return Number(number ?? 0).toLocaleString("ko-KR"); }
function warning(text) { return text ? '<p class="msg" role="alert">' + esc(text) + '</p>' : ""; }
function waiting(text) { return '<p class="empty" role="status">' + esc(text) + '</p>'; }
function external(url, text) {
  const address = publicLink(url);
  return address ? '<a href="' + esc(address) + '" target="_blank" rel="noreferrer noopener">' + esc(text) + '</a>' : "";
}

function catalogHash(query, kind, page) {
  const params = new URLSearchParams();
  if (query) params.set("q",query);
  if (kind) params.set("kind",kind);
  if (page > 1) params.set("page",String(page));
  return "#/catalog" + (params.size ? "?" + params : "");
}

function currentNav(id) {
  for (const a of document.querySelectorAll("nav a")) {
    if (a.id === id) a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  }
}
async function route() {
  const stamp = ++version;
  ++paneVersion;
  ++previewVersion;
  clearTimeout(timer);
  clearTimeout(indexTimer);
  ++indexVersion;
  showNotice("");
  detail = null;
  const [pathname, search] = (location.hash.slice(1) || "/catalog").split("?");
  const params = new URLSearchParams(search);
  main.setAttribute("aria-busy","true");
  try {
    if (pathname === "/jobs") {
      currentNav("nav-jobs");
      await jobsView(stamp);
    } else if (/^\/datasets\/\d+$/.test(pathname)) {
      currentNav("nav-catalog");
      await detailView(pathname.split("/")[2], stamp);
    } else {
      currentNav("nav-catalog");
      catalogFilter = params;
      lastCatalog = catalogHash(params.get("q"),params.get("kind"),Number(params.get("page")));
      await catalogView(params, stamp);
    }
  } catch (err) {
    if (stamp === version) main.innerHTML = warning(err.message) + '<button data-act="reload">다시 시도</button>';
  } finally {
    if (stamp === version) main.removeAttribute("aria-busy");
  }
}

async function catalogView(params, stamp) {
  const q = params.get("q") || "";
  const kind = params.get("kind") || "";
  const page = Math.max(1,parseInt(params.get("page"),10) || 1);
  document.title = "데이터셋 · AI Hub 탐색기";
  main.innerHTML = `<section class="hero" aria-labelledby="catalog-title">
    <div class="topline"><h1 id="catalog-title">데이터셋 탐색</h1><div class="actions">
      <button data-act="sync">목록 갱신</button><button data-act="index" title="미조회 상세 페이지를 최대 20개 확인합니다">부속 자료 색인</button></div></div>
    <form id="search-form" role="search"><label class="searchbox"><span class="magnify" aria-hidden="true"></span>
      <span class="sr">데이터셋 이름 또는 번호</span><input type="search" name="q" placeholder="데이터셋 이름 또는 번호 검색" value="${esc(q)}"></label>
      <label class="sr" for="kind">부속 자료 필터</label><select id="kind" name="kind"><option value="">모든 부속 자료</option>
      ${Object.entries(kinds).map(([key,label]) => '<option value="'+key+'" '+(kind===key?'selected':'')+'>'+label+' 있음</option>').join("")}
      </select><button class="primary" type="submit">검색</button></form>
    <div class="stamp" id="sync-date"></div><div class="stamp" id="index-status" role="status"></div></section>
    <section class="panel" id="results" aria-label="검색 결과">${waiting("데이터셋 목록을 읽는 중…")}</section>`;
  await refreshCatalogResults(q, kind, page, stamp);
  if (stamp === version) watchIndex(stamp);
}

async function refreshCatalogResults(q, kind, page, stamp) {
  const data = await api("/api/datasets?" + new URLSearchParams({q, kind, page:String(page)}));
  if (stamp !== version) return;
  const synced = data.synced_at ? "마지막 목록 갱신  " + date(data.synced_at) : "기본 목록 사용 중";
  const coverage = data.active_total != null ? " · 부속 자료 색인 " + count(data.indexed) + " / " + count(data.active_total) + "개" : "";
  document.querySelector("#sync-date").textContent = synced + coverage;
  const pages = Math.max(1, Number(data.pages) || 1);
  const active = Number(data.page) || page;
  const tbody = (data.items || []).map(d => `<tr>
    <td><span class="key">${esc(d.key)}</span></td>
    <td><a class="dataset-link" href="#/datasets/${encodeURIComponent(d.key)}">${esc(d.name)}</a></td>
    <td class="indexed sub">${d.resources_error ? "조회 실패" : d.resources_at ? esc(date(d.resources_at)) : "미조회"}</td></tr>`).join("");
  document.querySelector("#results").innerHTML = `<div class="panel-head"><h2>검색 결과 <small>${count(data.total)}개</small></h2>
    ${kind ? '<span class="dim">조회한 부속 자료 기준</span>' : ""}</div>
    ${tbody ? '<table class="table"><thead><tr><th scope="col">번호</th><th scope="col">데이터셋 이름</th><th scope="col" class="indexed">부속 자료 확인</th></tr></thead><tbody>'+tbody+'</tbody></table>' : waiting(kind ? "확인된 부속 자료 중 조건에 맞는 데이터셋이 없습니다." : "일치하는 데이터셋이 없습니다.")}
    <div class="foot"><span>${count(active)} / ${count(pages)} 페이지</span><div class="actions">
    <button data-page="${active-1}" ${active<=1?"disabled":""}>이전</button><button data-page="${active+1}" ${active>=pages?"disabled":""}>다음</button></div></div>`;
}

async function watchIndex(stamp, wasRunning = false) {
  clearTimeout(indexTimer);
  const check = ++indexVersion;
  try {
    const state = await api("/api/index");
    if (version !== stamp || check !== indexVersion) return;
    const button = main.querySelector('[data-act="index"]');
    const output = document.querySelector("#index-status");
    button.disabled = state.running;
    if (state.running || wasRunning) {
      output.textContent = (state.running ? "색인 진행 중" : "색인 완료") + " · " + count(state.processed) + " / " + count(state.total) + "개 · 실패 " + count(state.failed) + "개";
    }
    if (state.running) indexTimer = setTimeout(() => watchIndex(stamp,true),1600);
    else if (wasRunning) {
      await refreshCatalogResults(catalogFilter.get("q") || "",catalogFilter.get("kind") || "",catalogFilter.get("page") || 1,stamp);
    }
  } catch (err) {
    if (stamp !== version || check !== indexVersion) return;
    main.querySelector('[data-act="index"]').disabled = false;
    if (wasRunning) document.querySelector("#index-status").textContent = "색인 상태 조회 실패 · " + err.message;
  }
}

async function detailView(key, stamp) {
  main.innerHTML = waiting("데이터셋 정보를 읽는 중…");
  const data = await api("/api/datasets/" + encodeURIComponent(key));
  if (version !== stamp) return;
  detail = {
    ...data, key, tab:"files", files:null, resources:null, sections:data.sections || [],
    selected:{files:new Set(), resources:new Set()}, groups:[], whole:false, cap:"", preview:null
  };
  document.title = data.name + " · AI Hub 탐색기";
  main.innerHTML = `<div class="crumb"><a href="${esc(lastCatalog)}">데이터셋 목록</a></div>
    <header class="detail-head"><span class="key">데이터셋 ${esc(key)}</span>
    <h1>${esc(data.name)}</h1>${data.synthetic ? '<p class="synthetic-note">'+esc(data.notice)+'</p>' : external(data.url,"AI Hub 공식 상세 페이지")}</header>
    <div class="tabbar" role="group" aria-label="상세 정보 종류">
    ${Object.entries(tabs).map(([tab,title]) => '<button data-tab="'+tab+'" aria-pressed="'+(tab==="files")+'">'+title+'</button>').join("")}</div>
    <section id="pane" aria-label="선택한 상세 정보"></section><section id="preview" aria-live="polite"></section>`;
  await loadPane("files");
}

async function loadPane(tab, options={}) {
  const state = detail;
  if (!state) return;
  const stamp = ++paneVersion;
  invalidatePreview();
  state.tab = tab;
  for (const el of main.querySelectorAll("[data-tab]")) el.setAttribute("aria-pressed", String(el.dataset.tab === tab));
  const pane = document.querySelector("#pane");
  pane.innerHTML = waiting((options.check ? "첨부 크기를 확인하는" : "자료를 읽는") + " 중…");
  const section = tab === "sections" ? "resources" : tab;
  try {
    if (!state[section] || options.refresh || options.check) {
      const params = new URLSearchParams();
      if (options.refresh) params.set("refresh","true");
      if (options.check) params.set("check_size","true");
      const data = await api(dsPath(section) + (params.size ? "?" + params : ""));
      if (state !== detail || stamp !== paneVersion) return;
      state[section] = data;
      if (section === "resources" && data.sections) state.sections = data.sections;
      if (tab === "sections" && !data.sections) {
        const updated = await api(dsPath());
        if (state !== detail || stamp !== paneVersion) return;
        state.sections = updated.sections || [];
      }
      const ids = new Set((data.items || []).map(i => String(i.id)));
      for (const id of state.selected[section]) if (!ids.has(id)) state.selected[section].delete(id);
      if (section === "files" && state.whole) state.selected.files = ids;
    }
    if (state !== detail || stamp !== paneVersion) return;
    if (tab === "sections") renderSections();
    else renderItems(tab);
  } catch (err) {
    if (state !== detail || stamp !== paneVersion) return;
    pane.innerHTML = warning(err.message) + '<button data-act="refresh">다시 조회</button>';
  }
}
function renderSections() {
  const sections = detail.sections;
  document.querySelector("#pane").innerHTML = `<div class="panel"><div class="panel-head">
    <h2>공개 설명</h2><button data-act="refresh">새로 조회</button></div>
    ${warning(detail.resources?.warning)}<div class="sections pad">
    ${sections.length ? sections.map((s,i) => '<details '+(i===0?'open':'')+'><summary>'+esc(s.title)+'</summary><div class="section-body">'+s.html+'</div></details>').join("") : waiting("표시할 공개 설명이 없습니다.")}
    </div></div>`;
}

function buildTree(items) {
  const root = {dirs:new Map(), files:[]};
  for (const item of items) {
    const parts = String(item.path).split("/").filter(Boolean);
    const name = parts.pop() || String(item.id);
    let parent = root;
    for (const piece of parts) {
      if (!parent.dirs.has(piece)) parent.dirs.set(piece,{dirs:new Map(),files:[]});
      parent = parent.dirs.get(piece);
    }
    parent.files.push({item,name});
  }
  detail.groups = [];
  function branches(node) {
    const ids = [];
    const lines = [];
    for (const [name, child] of node.dirs) {
      const {html, members} = branches(child);
      const group = detail.groups.push(members)-1;
      for (const id of members) ids.push(id);
      lines.push(`<li><div class="tree-row"><button class="tree-toggle" data-toggle="${group}" aria-label="${esc(name)} 폴더 접기 또는 열기" aria-expanded="true" aria-controls="branch-${group}">▾</button>
        <label><input type="checkbox" data-group="${group}" aria-label="${esc(name)} 폴더 선택"><strong>${esc(name)}</strong></label></div>
        <ul id="branch-${group}">${html}</ul></li>`);
    }
    for (const {item,name} of node.files) {
      ids.push(String(item.id));
      lines.push(`<li class="tree-row"><span class="leaf" aria-hidden="true"></span><label>
        <input type="checkbox" data-file="${esc(item.id)}"><span>${esc(name)} <span class="key">#${esc(item.id)}</span></span></label>
        <span class="dim">${esc(sizeLabel(item))}</span></li>`);
    }
    return {html:lines.join(""),members:ids};
  }
  return '<ul>' + branches(root).html + '</ul>';
}

function resourceRows(items) {
  return items.map(item => {
    const title = esc(item.title || kinds[item.kind] || item.kind);
    const video = item.method === "video" || item.kind === "video";
    const label = video ? external(item.url,item.title || "교육 영상 보기") || title :
      '<label><input type="checkbox" data-file="'+esc(item.id)+'"><span>'+title+'</span></label>';
    const type = kinds[item.kind] || item.kind;
    let info = video ? "영상 링크" : sizeLabel(item);
    const access = {login_required:"로그인 필요",denied:"접근 거절",forbidden:"접근 거절",restricted:"접근 제한"};
    if (!video && item.access) info += " · " + (access[item.access] || item.access);
    if (item.checked_at) info += " · " + date(item.checked_at);
    return `<div class="resrow">${label}<span class="dim">${esc(type)} · ${esc(info)}</span></div>`;
  }).join("");
}

function renderItems(tab) {
  const {items = [],checked_at,warning:message} = detail[tab];
  const files = tab === "files";
  const selection = files ? buildTree(items) : resourceRows(items);
  const selectable = files ? items.length : items.filter(i=>i.method!=="video" && i.kind!=="video").length;
  document.querySelector("#pane").innerHTML = `<section class="panel"><div class="panel-head">
      <h2>${tabs[tab]} <small>${count(items.length)}개</small></h2><div class="actions">
      ${!files && selectable ? '<button data-act="size">크기 확인</button>' : ""}
      <button data-act="refresh">새로 조회</button></div></div>
      ${message ? '<div class="pad">'+warning(message)+'</div>' : ""}
      <div class="tools">${files && selectable ? '<label class="inline"><input type="checkbox" id="all"> 전체 데이터셋 선택</label>' : '<span class="sub">자료별 선택</span>'}
        <span class="stamp">확인 시간　${esc(date(checked_at))}</span></div>
      ${items.length ? '<div class="'+(files?"tree":"reslist")+'">'+selection+'</div>' : waiting(files?"표시할 학습 파일이 없습니다.":"페이지에서 제공되는 부속 자료를 찾지 못했습니다.")}
      ${selectable ? '<div class="checkbar"><div class="actions"><strong id="chosen"></strong>'+
        (files?'':'<label class="inline">파일당 상한 <input id="cap" type="text" value="'+esc(detail.cap)+'" placeholder="예: 1GB" maxlength="24"></label>')+
        '</div><button class="primary" data-act="preview">다운로드 미리보기</button></div>':""}
      ${!files && detail?.synthetic ? '<p class="pad sub">합성 데이터는 클릭형 첨부를 보류하고, 로그인 필요 첨부는 전송 실패(HTTP 403)와 재시도를 재현합니다.</p>' : ""}
      ${!files && !detail?.synthetic && items.some(i=>i.method==="button" || i.access==="login_required") ? '<p class="pad sub">로그인이 필요한 첨부는 서버 터미널에서 <code>aihub login</code>을 실행해 AI Hub 계정으로 로그인하세요.</p>':""}</section>`;
  syncSelection();
}

function syncSelection() {
  const sel = detail.selected[detail.tab];
  if (!sel) return;
  for (const el of main.querySelectorAll("[data-file]")) el.checked = sel.has(el.dataset.file);
  for (const el of main.querySelectorAll("[data-group]")) {
    const ids = detail.groups[Number(el.dataset.group)];
    const count = ids.reduce((n,id)=>n+Number(sel.has(id)),0);
    el.checked = count === ids.length && count > 0;
    el.indeterminate = count > 0 && count < ids.length;
  }
  const all = document.querySelector("#all");
  if (all) { all.checked=detail.whole; all.indeterminate=!detail.whole && sel.size>0; }
  const chosen = document.querySelector("#chosen");
  if (chosen) chosen.textContent = "선택 " + count(sel.size) + "개";
  const preview = main.querySelector('[data-act="preview"]');
  if (preview) preview.disabled = !sel.size;
}

function invalidatePreview() {
  ++previewVersion;
  if (detail) detail.preview = null;
  const out = document.querySelector("#preview");
  if (out) out.innerHTML = "";
}

async function previewDownload() {
  const state = detail;
  const resources = state.tab === "resources";
  const payload = {
    files:resources || state.whole ? [] : Array.from(state.selected.files),
    resources:resources ? Array.from(state.selected.resources) : [],
    all:!resources && state.whole,
    max_file_size:resources && state.cap.trim() ? state.cap.trim() : null
  };
  const stamp = ++previewVersion;
  const out = document.querySelector("#preview");
  out.innerHTML = waiting("선택한 파일의 용량과 저장 공간을 확인하는 중…");
  try {
    const data = await api(dsPath("preview"),payload);
    if (stamp !== previewVersion || state !== detail) return;
    const held = data.held || [];
    const accepted = (data.items || []).map(item => String(item.id));
    state.preview = {payload:{
      files:resources ? [] : accepted, resources:resources ? accepted : [],
      all:false, max_file_size:payload.max_file_size
    },stamp};
    const metric = (label,val) => '<div><dt>'+esc(label)+'</dt><dd>'+esc(val)+'</dd></div>';
    out.innerHTML = `<div class="preview" tabindex="-1"><div class="summary"><h2>다운로드 미리보기</h2>
      <span>${count((data.items || []).length)}개 전송 · ${count(held.length)}개 보류</span></div>
      <dl class="metrics">${metric("서버 확인 용량",bytes(data.confirmed_bytes))}${metric("추정 용량",bytes(data.estimated_bytes))}
      ${metric("크기 미확인",count(data.unknown_count)+"개")}${metric("여유 공간",bytes(data.free_bytes))}
      ${metric("예상 작업 공간",bytes(data.required_bytes)+(data.unknown_transfer_count ? " + 미확인분" : ""))}</dl><div>저장 위치　<code>${esc(data.output)}</code></div>
      ${resources ? "" : '<p class="sub">공식 셸의 병합·압축 해제를 위해 표시 용량의 2~3배 공간을 권장합니다.</p>'}
      ${(data.items || []).length ? '<details><summary>전송할 파일</summary><ul>'+data.items.map(it=>'<li>'+esc(it.path || it.title || it.id)+' · '+esc(sizeLabel(it))+'</li>').join("")+'</ul></details>' : ""}
      ${held.length?'<details open><summary>보류된 파일</summary><ul>'+held.map(it=>'<li>'+esc(it.title || it.id)+' · '+esc(it.reason)+'</li>').join("")+'</ul></details>':""}
      ${warning(data.warning)}${warning(data.reason)}<div class="actions"><button class="primary" data-act="download" ${data.can_start?"":"disabled"}>다운로드 시작</button>
      <button data-act="close-preview">선택 다시 보기</button></div></div>`;
    out.firstElementChild.focus({preventScroll:true});
    out.scrollIntoView({block:"nearest"});
  } catch (err) {
    if (stamp === previewVersion && detail === state) out.innerHTML = warning(err.message);
  }
}

async function jobsView(stamp) {
  document.title = "작업 내역 · AI Hub 탐색기";
  main.innerHTML = `<section class="hero"><div class="topline"><h1>작업 내역</h1><button data-act="reload">새로 고침</button></div></section>
   <section id="jobs" aria-label="다운로드 작업">${waiting("작업 목록을 읽는 중…")}</section>`;
  await updateJobs(stamp);
}

async function updateJobs(stamp) {
  try {
    const data = await api("/api/jobs");
    if (version !== stamp) return;
    const jobs = data.items || [];
    document.querySelector("#jobs").innerHTML = jobs.length ? jobs.map(job => {
      const ongoing = ["running","queued"].includes(job.status);
      const files = job.results || [];
      return `<article class="job"><div class="line">
        <span class="badge ${esc(job.status)}">${esc(statuses[job.status] || job.status)}</span>
        <h2><a class="dataset-link" href="#/datasets/${encodeURIComponent(job.dataset_key)}">데이터셋 ${esc(job.dataset_key)}</a></h2>
        <span class="stamp">${esc(date(job.updated_at))}</span></div>
        <div class="sub">작업 ${esc(job.id)}${job.stage ? ' · '+esc(job.stage):''} · 수신 ${bytes(job.received)}${job.status==="running" && job.speed_bps ? ' · '+bytes(job.speed_bps)+'/s' : ''}</div>
        ${job.output?'<p>저장 위치　<code>'+esc(job.output)+'</code></p>':""}
        ${warning(job.error)}
        ${files.length ? '<details><summary>결과 파일 '+count(files.length)+'개</summary><ul>'+files.map(f=>'<li>'+esc(typeof f==="string"?f:f.path || f.name || f.id)+'</li>').join("")+'</ul></details>':""}
        ${!ongoing && ["failed","interrupted"].includes(job.status)?'<button data-retry="'+esc(job.id)+'">다시 시도</button>':""}</article>`;
    }).join("") : '<div class="panel empty">아직 다운로드 작업이 없습니다. <a href="#/catalog">데이터셋 찾기</a></div>';
    if (jobs.some(j => ["queued","running"].includes(j.status))) timer = setTimeout(()=>updateJobs(stamp),2000);
  } catch (err) {
    if (version===stamp) document.querySelector("#jobs").innerHTML = warning(err.message)+'<button data-act="reload">다시 조회</button>';
  }
}
main.addEventListener("submit", e => {
  if (e.target.id !== "search-form") return;
  e.preventDefault();
  const form = new FormData(e.target);
  const next = catalogHash(String(form.get("q")).trim(),form.get("kind"),1);
  if (location.hash === next) route(); else location.hash = next;
});

main.addEventListener("change", e => {
  const el = e.target;
  if (el.id === "kind") { el.form.requestSubmit(); return; }
  if (!detail || !["files","resources"].includes(detail.tab)) return;
  if (el.id !== "all" && !el.hasAttribute("data-file") && !el.hasAttribute("data-group")) return;
  const sel = detail.selected[detail.tab];
  let ids;
  if (el.hasAttribute("data-file")) ids = [el.dataset.file];
  else if (el.hasAttribute("data-group")) ids = detail.groups[Number(el.dataset.group)];
  else ids = detail.files.items.map(item => String(item.id));
  for (const id of ids) { if (el.checked) sel.add(id); else sel.delete(id); }
  if (detail.tab === "files") detail.whole = el.id === "all" && el.checked;
  invalidatePreview();
  syncSelection();
});

main.addEventListener("input", e => {
  if (detail && e.target.id === "cap") {
    detail.cap = e.target.value;
    invalidatePreview();
  }
});

main.addEventListener("click", async e => {
  const btn = e.target.closest("button");
  if (!btn || btn.disabled) return;
  if (btn.hasAttribute("data-page")) {
    location.hash = catalogHash(catalogFilter.get("q"),catalogFilter.get("kind"),Number(btn.dataset.page));
    window.scrollTo({top:0});
    return;
  }
  if (btn.hasAttribute("data-tab")) { await loadPane(btn.dataset.tab); return; }
  if (btn.hasAttribute("data-toggle")) {
    const branch = document.querySelector("#branch-" + btn.dataset.toggle);
    branch.hidden = !branch.hidden;
    btn.setAttribute("aria-expanded",String(!branch.hidden));
    btn.textContent = branch.hidden ? "▸" : "▾";
    return;
  }
  const action = btn.dataset.act;
  const stamp = version;
  btn.disabled = true;
  try {
    if (btn.hasAttribute("data-retry")) {
      await api("/api/jobs/"+encodeURIComponent(btn.dataset.retry)+"/retry",{});
      if (version===stamp) await route();
    } else if (action === "sync") {
      btn.textContent = "갱신 중…";
      await api("/api/sync",{});
      if (version===stamp) { await route(); showNotice("데이터셋 목록을 갱신했습니다."); }
    } else if (action === "index") {
      clearTimeout(indexTimer);
      ++indexVersion;
      const result = await api("/api/index",{});
      if (version===stamp) {
        document.querySelector("#index-status").textContent = result.started ? "색인 시작 · " + count(result.count) + "개" : "색인할 대상을 확인했습니다.";
        await watchIndex(stamp,true);
      }
    } else if (action === "reload") await route();
    else if (action === "refresh") await loadPane(detail.tab,{refresh:true});
    else if (action === "size") await loadPane("resources",{check:true});
    else if (action === "preview") await previewDownload();
    else if (action === "close-preview") {
      invalidatePreview();
      main.querySelector('[data-act="preview"]')?.focus();
    } else if (action === "download" && detail?.preview) {
      await api(dsPath("download"),detail.preview.payload);
      if (version===stamp) location.hash = "#/jobs";
    }
  } catch (err) {
    if (stamp===version) {
      if (action === "index") btn.disabled = false;
      showNotice(err.message);
    }
  } finally {
    if (btn.isConnected) {
      if (action === "sync") btn.textContent = "목록 갱신";
      if (action !== "index") btn.disabled = false;
      if (action === "preview" && detail) syncSelection();
    }
  }
});

document.querySelector(".skip").addEventListener("click",e => {
  e.preventDefault();
  main.focus();
});
window.addEventListener("hashchange",()=>{window.scrollTo({top:0});route();});

async function showMode() {
  try {
    const state = await api("/api/status");
    const banner = document.querySelector("#mode-banner");
    if (!state.synthetic || !banner) return;
    banner.innerHTML = '<div class="wrap"><strong>합성 데이터 모드</strong> · 실제 AI Hub 데이터가 아닌 시연용 생성 자료입니다. 계정·API 키 없이 전체 흐름을 체험할 수 있습니다. · 저장 위치 <code>' +
      esc(state.output) + '</code></div>';
    banner.hidden = false;
  } catch { /* 상태 표시는 부가 정보이므로 본 화면 동작을 막지 않는다. */ }
}
showMode();
route();
