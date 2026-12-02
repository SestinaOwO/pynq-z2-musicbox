"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const key = new URLSearchParams(location.hash.slice(1)).get("key") || sessionStorage.getItem("musicboxKey") || "";
  if (key) sessionStorage.setItem("musicboxKey", key);
  history.replaceState(null, "", location.pathname);
  const client = crypto.randomUUID(); // A fresh page owns its own lease.
  let state = null, timeline = {id: 0, events: [], end_ms: 0}, timelineLoading = 0;
  let files = [], selected = -1, parsing = false, pending = false, online = true;
  let selectedServerId = 0, previewStart = null, previewing = false;
  let pendingImport = null;
  let anchor = 0, anchorAt = performance.now(), lastMode = "", lastLogs = 0, errorTimer;
  let pollIssued = 0, pollApplied = 0;
  const laneCount = 8;
  const lookAheadMs = 2400;
  const lengths = [100, 90, 80, 70, 60, 51, 42, 33];
  let previewGeneration = 0, visualIndex = 0, visualElapsed = -1, visualKey = "";
  let pitchGroups = [], chartEvents = [];
  const sounding = Array.from({length: laneCount}, () => new Map());
  const visibleNotes = new Map();
  const tines = [];
  const lanes = [];
  for (let i = 0; i < laneCount; i++) {
    const lane = document.createElement("div");
    lane.className = "note-lane";
    lane.style.setProperty("--lane-color", `var(--pitch-${i + 1})`);
    $("noteRoll").append(lane);
    lanes.push(lane);
    const wrap = document.createElement("div"); wrap.className = "tine-wrap";
    const glow = document.createElement("div"); glow.className = "tine-glow";
    const tine = document.createElement("div"); tine.className = "tine";
    tine.style.setProperty("--height", lengths[i] + "%");
    const note = document.createElement("div"); note.className = "tine-note"; note.textContent = "—";
    const range = document.createElement("span"); range.className = "tine-range";
    wrap.append(glow, tine, note, range); $("tines").append(wrap);
    tines.push({tine, note, glow, range});
  }
  const statusNames = {disconnected:"等待连接", connecting:"正在连接", connected:"已连接", uploading:"静音上传中", ready:"可以播放", starting:"准备播放", playing:"正在播放", demo:"板载演示中", stopping:"正在停止", finished:"播放完成", error:"需要检查"};
  function toast(message, error=false) {
    clearTimeout(errorTimer); $("toast").textContent = message;
    $("toast").classList.toggle("error", error); $("toast").hidden = false;
    errorTimer = setTimeout(() => $("toast").hidden = true, error ? 8000 : 4500);
  }
  async function api(path, options={}) {
    const response = await fetch(path, {...options, headers:{"X-Musicbox-Key":key,"X-Client-Id":client, ...options.headers}, signal:AbortSignal.timeout(path.startsWith("/api/audio") ? 120000 : 10000)});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "操作未完成");
    return data;
  }
  async function action(name, args={}) {
    if (pending) return;
    pending = true; render();
    try {
      await api("/api/action", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({action:name,args})});
      await pollOnce();
    } catch (error) { toast(error.message, true); }
    finally {pending=false; render();}
  }
  function confirm(title, message, accept="继续") {
    return new Promise(resolve => {
      $("confirmTitle").textContent=title; $("confirmText").textContent=message; $("confirmAccept").textContent=accept;
      const dialog=$("confirmDialog");
      const done = value => {dialog.close(); dialog.oncancel=null; resolve(value);};
      $("confirmCancel").onclick=()=>done(false); $("confirmAccept").onclick=()=>done(true);
      dialog.oncancel=event=>{event.preventDefault(); done(false);};
      dialog.showModal();
    });
  }
  function timeLabel(ms) {const s=Math.max(0,Math.floor(ms/1000)); return `${String(Math.floor(s/60)).padStart(2,"0")}:${String(s%60).padStart(2,"0")}`;}
  function options() {
    return {
      speed: Number($("speedSelect").value), transpose: Number($("transposeSelect").value),
      max_strength: Number($("strengthSelect").value), decay: Number($("decaySelect").value),
      audio_start: Number($("audioStart").value), audio_seconds: Number($("audioSeconds").value),
      audio_arrangement: $("arrangementSelect").value
    };
  }
  function friendlyName(name) {return name.replace(/\.(midi?|wav|flac|ogg|mp3)$/i, "").replace(/[_-]+/g," ");}
  function currentMatches() {return !!state?.score && selectedServerId===state.score.id;}
  function unsafeBusy() {return state?.playing || state?.mode === "demo" || state?.uploading || state?.busy || state?.import?.active || pending || parsing;}
  function renderLibrary() {
    $("libraryCount").textContent=String(files.length).padStart(2,"0");
    $("library").replaceChildren();
    files.forEach((file,index)=>{
      const button=document.createElement("button"); button.className="library-item"+(selected===index?" selected":"");
      const number=document.createElement("span");number.className="track-number";number.textContent=String(index+1).padStart(2,"0");
      const title=document.createElement("span");title.className="item-title";title.textContent=friendlyName(file.name);
      const detail=document.createElement("span");detail.className="item-detail";detail.textContent=file.name.split(".").at(-1).toUpperCase()+" · 本地文件";
      title.append(detail);button.append(number,title);button.onclick=()=>loadFile(index);$("library").append(button);
    });
  }
  async function addFiles(incoming) {
    if (unsafeBusy()) return toast("请先停止当前操作，再导入曲目。",true);
    const list=[...incoming].filter(f=>/\.(midi?|wav|flac|ogg|mp3)$/i.test(f.name));
    if (!list.length) return toast("请选择 MIDI、WAV、FLAC、OGG 或 MP3 文件。",true);
    let first=-1;
    for(const file of list) {
      const limit = /\.midi?$/i.test(file.name) ? 16 : 256;
      if(file.size>limit*1024*1024) {toast(`${file.name} 超过 ${limit} MiB 限制`,true);continue;}
      let index=files.findIndex(f=>f.name===file.name&&f.size===file.size&&f.lastModified===file.lastModified);
      if(index<0){files.push(file);index=files.length-1;} if(first<0)first=index;
    }
    renderLibrary();if(first>=0)await loadFile(first);
  }
  async function loadFile(index) {
    if(unsafeBusy())return toast("请先停止当前操作，再切换或重新解析曲目。",true);
    parsing=true; stopPreview(); render();
    try {
      const file=files[index];
      const audio = !/\.midi?$/i.test(file.name);
      const path = audio ? "/api/audio" : "/api/midi";
      const result = await api(path+"?name="+encodeURIComponent(file.name),{method:"POST",headers:{"Content-Type":"application/octet-stream","X-Score-Options":JSON.stringify(options())},body:file});
      if (audio) {
        pendingImport = {id: result.import_id, index};
        await pollOnce();
        return;
      }
      await pollOnce(); selected=index;selectedServerId=state.score.id;
      renderLibrary();toast("曲目已解析，尚未播放。可先预览动效。");
    } catch(error){toast(error.message,true);}
    finally{parsing=!!pendingImport;render();}
  }
  async function refreshPorts() {
    try {const data=await api("/api/ports");const value=$("portSelect").value;$("portSelect").replaceChildren();
      if(!data.ports.length){const option=new Option("未发现串口","");$("portSelect").add(option);}
      for(const port of data.ports)$("portSelect").add(new Option(port,port));
      if(data.ports.includes(value))$("portSelect").value=value;
      else if(data.ports.includes("COM15"))$("portSelect").value="COM15";
    }catch(error){toast(error.message,true);}
  }
  function render() {
    const s=state, score=s?.score, converting=!!s?.import?.active;
    const locked=!online||pending||parsing||converting||s?.other_owner;
    $("conversionPanel").hidden = !converting;
    $("conversionMessage").textContent = s?.import?.message || "正在准备转换…";
    $("conversionProgress").value = s?.import?.percent || 0;
    $("cancelConversion").disabled = !converting || pending || s?.other_owner;
    const demo = s?.mode === "demo";
    const idle=s?.connected&&s.verified&&!s.busy&&!s.uploading&&!locked&&!demo;
    const matched=currentMatches();
    $("chooseButton").disabled=!!(locked||s?.playing||s?.uploading||s?.busy||demo);
    $("uploadButton").disabled=!(idle&&score&&matched);
    $("playButton").disabled=!(idle&&s.uploaded&&matched&&!s.playing);
    $("restartButton").disabled=!(idle&&s.uploaded&&matched);
    $("stopButton").disabled=!(online&&s?.connected&&!s.other_owner);
    $("logStopButton").disabled = $("stopButton").disabled;
    $("downloadMidi").disabled = !(score && currentMatches() && !locked);
    $("previewButton").disabled=!(score&&matched&&!s?.playing&&!s?.uploading&&!s?.busy&&!locked&&!demo);
    $("previewButton").textContent=previewing?"停止预览 ×":"预览动效 ↗";
    $("applyOptions").disabled=!(selected>=0&&!unsafeBusy()&&!s?.other_owner&&online);
    for(const id of ["applyGain","volumeUp","volumeDown"])$(id).disabled=!idle;
    for(const id of ["queryButton","helpButton","melodyButton","chordButton","boardStatusButton"])$(id).disabled=!idle||s.playing;
    for(const id of ["speedSelect","transposeSelect","strengthSelect","decaySelect","audioStart","audioSeconds","arrangementSelect"])$(id).disabled=!!(locked||s?.playing||s?.uploading||s?.busy||demo);
    $("connectButton").textContent=s?.connected?"断开":"连接";
    $("connectButton").disabled=!!(locked||s?.mode==="connecting"||s?.mode==="stopping");
    $("portSelect").disabled=!!s?.connected;$("readyCheck").disabled=!!s?.connected;
    $("connectionLabel").textContent=s?.connected?`${s.port} · ${s.verified?"已连接":"待确认"}`:"开发板未连接";
    $("connectionDot").className="status-dot"+(s?.verified?" online":"");
    $("deviceSubtitle").textContent=s?.other_owner?"另一页面正在控制":"Zynq · 八声部金属泛音";
    $("statusTitle").textContent=!online?"后台连接中断":parsing?"正在解析曲目":previewing?"动效预览中":s?.other_owner?"另一页面正在控制":statusNames[s?.mode]||"准备就绪";
    $("statusMessage").textContent=!online?"未确认开发板已停音。请恢复后台连接，必要时检查板端状态。":converting?s.import.message:parsing?"正在解析曲目…":previewing?"正在预览音符轨道。":s?.message||"连接本地服务中…";
    $("playbackDot").className="status-dot"+(!online||s?.mode==="error"?" error":s?.playing||previewing?" live":s?.verified?" online":"");
    $("visualMode").textContent=s?.playing?"开发板播放中":previewing?"无声动效预览":demo?"板载演示":"待机";
    $("visualMode").className="mode-chip"+(s?.playing?" live":previewing?" preview":"");
    if(score){$("trackTitle").textContent=friendlyName(score.filename);$("trackKicker").textContent="NOW SELECTED / METAL TINES";
      $("formatChip").textContent = score.source?.format || "MIDI";
      $("trackDescription").textContent=`${score.count} 个音符 · ${timeLabel(score.end_ms)} · ${score.source?.arrangement_label ? score.source.arrangement_label + " · " : ""}速度 ${score.options.speed}× · ${score.options.transpose>0?"+":""}${score.options.transpose} 半音`;
      $("scoreSummary").textContent=score.summary;$("noteCount").textContent=score.count;
    }
    $("gainLabel").textContent=s?.gain_shift==null?"—":`x${2**s.gain_shift}`;
    $("hpLabel").textContent=s?.hp_db==null?"耳机音量：未读取":`耳机音量：${s.hp_db} dB`;
    $("uploadStatus").textContent=s?.uploading?`${Math.floor(s.upload_progress*100)}%`:s?.uploaded?"已校验 ✓":"尚未上传";
    $("uploadTrack").hidden=!s?.uploading;$("uploadProgress").style.width=`${(s?.upload_progress||0)*100}%`;
    $("clipBadge").textContent=s?.clip==null?"削顶 · 未读取":s.clip?"检测到削顶 · 请降低增益":"削顶 · 未检测到";
    $("clipBadge").className="quiet-badge"+(s?.clip==null?"":s.clip?" warn":" good");
    if (s?.logs?.length && s.logs.at(-1).id !== lastLogs) {
      const log = $("logText");
      const follow = lastLogs === 0 || log.scrollHeight - log.clientHeight - log.scrollTop < 24;
      lastLogs = s.logs.at(-1).id;
      log.textContent = s.logs.map(entry => `[${entry.time}] ${entry.text}`).join("\n");
      if (follow) log.scrollTop = log.scrollHeight;
    }
  }
  async function pollOnce() {
    const requestId = ++pollIssued;
    const next=await api("/api/state");
    if (requestId < pollApplied) return;
    pollApplied = requestId;
    const wasPlaying=state?.playing;
    const elapsed=next.elapsed_ms||0;
    // Never infer playback just because a UI button was pressed.
    if ((next.playing && !wasPlaying) || next.mode === "demo") stopPreview();
    state=next;anchor=elapsed;anchorAt=performance.now();online=true;
    if (pendingImport && state.import?.id === pendingImport.id && !state.import.active) {
      if (state.import.error) {
        toast(state.import.error, true);
      } else {
        selected = pendingImport.index;
        selectedServerId = state.score.id;
        renderLibrary();
        toast("含持续时间的乐谱已转换完成，可以上传播放。");
      }
      pendingImport = null;
      parsing = false;
    }
    if(state.score&&timeline.id!==state.score.id&&timelineLoading!==state.score.id){
      timelineLoading=state.score.id;
      try {
        const data = await api("/api/timeline");
        if (data.id === state.score?.id) setTimeline(data);
      } finally {
        timelineLoading=0;
      }
    }
    if(lastMode!==state.mode){lastMode=state.mode;if(state.mode==="error")toast(state.message,true);}
    render();
  }
  async function polling(){try{await pollOnce();}catch(error){if(online){toast(error.message,true);online=false;stopPreview();render();}}finally{setTimeout(polling,400);}}
  function stopPreview(){previewing=false;previewStart=null;}
  function noteName(n){return ["C","C♯","D","E♭","E","F","F♯","G","A♭","A","B♭","B"][n%12]+(Math.floor(n/12)-1);}

  function noteChip(pitch, className) {
    const chip = document.createElement("span");
    chip.className = className;
    chip.textContent = noteName(pitch);
    return chip;
  }

  function setTimeline(data) {
    timeline = data;
    const pitches = data.events.map(event => event[1]);
    const lowest = Math.min(...pitches);
    const highest = Math.max(...pitches);
    const span = Math.max(laneCount, highest - lowest + 1);
    const first = Math.min(lowest, 128 - span);
    pitchGroups = Array.from({length: laneCount}, (_, lane) => {
      const low = first + Math.ceil(lane * span / laneCount);
      const high = first + Math.ceil((lane + 1) * span / laneCount) - 1;
      tines[lane].range.textContent = low === high ? noteName(low) : `${noteName(low)}–${noteName(high)}`;
      return {low, high};
    });
    chartEvents = [];
    let previousTime = -1;
    const groupsAtTime = new Map();
    for (const [time, note, strength, decay, duration = 1000] of data.events) {
      if (time !== previousTime) {
        groupsAtTime.clear();
        previousTime = time;
      }
      const lane = Math.floor((note - first) * laneCount / span);
      let group = groupsAtTime.get(lane);
      if (!group) {
        group = {time, lane, notes: new Map()};
        groupsAtTime.set(lane, group);
        chartEvents.push(group);
      }
      // Stacked tracks may contain the same onset and pitch. Keep one label.
      const prior = group.notes.get(note);
      if (!prior || strength > prior.strength || (strength === prior.strength && decay > prior.decay)) {
      group.notes.set(note, {time, strength, decay, duration});
      }
    }
    $("pitchRange").textContent = `${noteName(lowest)}–${noteName(highest)} · MIDI ${lowest}–${highest}`;
  }
  function drawUpcoming(elapsed, nextIndex) {
    let end = nextIndex;
    // Keep the nearest notes if an unusually dense MIDI has thousands at once.
    while (end < chartEvents.length && end - nextIndex < 192 &&
           chartEvents[end].time <= elapsed + lookAheadMs) end++;
    for (const [index, block] of visibleNotes) {
      const group=chartEvents[index];
      const endTime=Math.max(...[...group.notes.values()].map(note=>group.time+note.duration));
      if (index<end && endTime>=elapsed) continue;
      block.remove();
      visibleNotes.delete(index);
    }
    for (let index = nextIndex; index < end; index++) {
      const group = chartEvents[index];
      let block = visibleNotes.get(index);
      if (!block) {
        const pitches = [...group.notes.keys()].sort((a, b) => a - b);
        block = document.createElement("span");
        if (pitches.length === 1) {
          block.className = "note-group";
          const {low, high} = pitchGroups[group.lane];
          const offset = high === low ? 0.5 : (pitches[0] - low) / (high - low);
          block.style.left = `${26 + offset * 48}%`;
        } else {
          block.className = "note-group note-group-multiple";
        }
        block.append(...pitches.map(pitch => noteChip(pitch, "note-block")));
        const rollHeight=$("noteRoll").clientHeight;
        [...block.children].forEach((chip,i)=>{
          chip.style.height=Math.max(15,group.notes.get(pitches[i]).duration/lookAheadMs*rollHeight)+"px";
        });
        lanes[group.lane].append(block);
        visibleNotes.set(index, block);
      }
      block.style.bottom = `${100 * (group.time - elapsed) / lookAheadMs}%`;
    }
    for(const [index,block] of visibleNotes){
      block.style.bottom=`${100*(chartEvents[index].time-elapsed)/lookAheadMs}%`;
    }
  }

  function updateTine(index, elapsed, now) {
    const display = tines[index];
    const {tine, glow, note} = display;
    const active = sounding[index];
    let energy = 0;
    for (const [pitch, event] of active) {
      const age = Math.max(0, elapsed - event.time);
      const tauMs = 1000 * 2 ** (event.decay + 1) / 48000;
      const heldAge=Math.min(age,event.duration);
      let amplitude=Math.min(1,event.strength/24576)*Math.max(0.25,Math.exp(-heldAge/tauMs));
      if(age>event.duration) amplitude*=Math.exp(-(age-event.duration)/(1000*2048/48000));
      // Give even a quiet onset a readable label.
      if (amplitude < 0.02 && age >= 180) {
        active.delete(pitch);
        continue;
      }
      energy = Math.max(energy, amplitude);
    }
    const pitches = [...active.keys()].sort((a, b) => a - b);
    const labelKey = pitches.join(",");
    if (display.labelKey !== labelKey) {
      display.labelKey = labelKey;
      note.textContent = pitches.length ? "" : "—";
      if (pitches.length) note.append(...pitches.map(pitch => noteChip(pitch, "tine-pitch")));
    }
    tine.style.setProperty("--energy", energy.toFixed(3));
    tine.style.setProperty("--wobble", Math.sin(now * 0.037 + index) * 1.7);
    glow.style.opacity = (energy * 0.85).toFixed(3);
  }

  function animate(now) {
    const playing = online && !!state?.playing;
    const duration = state?.score?.end_ms || 0;
    const running = playing || previewing;
    const elapsed = Math.min(duration, Math.max(0, playing
      ? anchor + (now - anchorAt)
      : previewing ? now - previewStart : state?.elapsed_ms || 0));
    const currentKey = previewing ? `preview:${previewGeneration}`
      : playing ? `board:${state.playback_id}` : "idle";
    const chartKey = `${timeline.id}:${currentKey}`;
    if (chartKey !== visualKey || elapsed < visualElapsed - 100) {
      visualKey = chartKey;
      visualIndex = 0;
      for (const active of sounding) active.clear();
      for (const block of visibleNotes.values()) block.remove();
      visibleNotes.clear();
    }
    if (timeline.id === state?.score?.id && state?.mode !== "demo") {
      if (running) {
        drawUpcoming(elapsed, visualIndex);
        while (visualIndex < chartEvents.length && chartEvents[visualIndex].time <= elapsed) {
          const group = chartEvents[visualIndex++];
          for (const [pitch, event] of group.notes) {
            sounding[group.lane].set(pitch, event);
          }
        }
      } else {
        while (visualIndex < chartEvents.length && chartEvents[visualIndex].time < elapsed) visualIndex++;
      }
      drawUpcoming(elapsed, visualIndex);
    } else {
      drawUpcoming(Infinity, chartEvents.length);
    }
    visualElapsed = elapsed;
    for (let i = 0; i < laneCount; i++) updateTine(i, elapsed, now);
    const value=duration?Math.min(100,elapsed/duration*100):0;
    $("playProgress").style.width=value+"%";document.querySelector(".timeline").setAttribute("aria-valuenow",Math.round(value));
    $("currentTime").textContent=timeLabel(elapsed);$("totalTime").textContent=timeLabel(duration);
    if (previewing && elapsed >= duration) {
      stopPreview();
      render();
    }
    requestAnimationFrame(animate);
  }
  $("chooseButton").onclick=()=>$("fileInput").click();
  $("fileInput").onchange=event=>{addFiles(event.target.files);event.target.value="";};
  for(const id of ["settingsButton","openSettings"])$(id).onclick=()=>{$("settingsDialog").showModal();refreshPorts();};
  $("closeSettings").onclick=()=>$("settingsDialog").close();$("refreshPorts").onclick=refreshPorts;
  $("connectButton").onclick=async()=>{
    if(state?.connected){if(await confirm("停止并断开连接", "将先请求开发板停止并静音，收到确认后释放串口。", "停止并断开"))await action("disconnect");}
    else await action("connect",{port:$("portSelect").value,ready_confirmed:$("readyCheck").checked});
  };
  $("uploadButton").onclick=()=>{stopPreview();action("upload");};
  $("playButton").onclick=()=>{stopPreview();action("play");};
  $("stopButton").onclick=()=>{stopPreview();action("stop");};
  $("restartButton").onclick=()=>{stopPreview();action("play");};
  $("previewButton").onclick=()=>{if(previewing)stopPreview();else{previewStart=performance.now();previewing=true;previewGeneration++;}render();};
  $("applyOptions").onclick=()=>loadFile(selected);
  $("applyGain").onclick=async()=>{const shift=Number($("gainSelect").value);if(shift>=2&&!await confirm("高增益可能削顶", "x4 / x8 会放大多声部混音，可能产生失真。建议先用 x1 或 x2。应用增益会停止旧音符。", "仍然应用"))return;await action("gain",{shift,confirmed:shift>=2});};
  $("volumeDown").onclick=()=>action("volume",{direction:"-"});$("volumeUp").onclick=()=>action("volume",{direction:"+"});
  $("queryButton").onclick=()=>action("query");
  $("cancelConversion").onclick = () => action("stop");
  $("downloadMidi").onclick = async () => {
    try {
      const response = await fetch("/api/midi", {headers: {"X-Musicbox-Key": key, "X-Client-Id": client}});
      if (!response.ok) throw new Error((await response.json()).error);
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = friendlyName(state.score.filename) + (state.score.source?.arrangement === "melody" ? "_melody_v2.mid" : state.score.source?.arrangement === "melody_strict" ? "_melody_strict.mid" : "_clean.mid");
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { toast(error.message, true); }
  };
  const demoButtons = {helpButton: "h", melodyButton: "d", chordButton: "c", boardStatusButton: "r"};
  for (const [id, key] of Object.entries(demoButtons)) {
    $(id).onclick = () => {
      stopPreview();
      return action("demo", {key});
    };
  }
  $("logStopButton").onclick = $("stopButton").onclick;
  $("openDiagnostics").onclick = () => {
    $("settingsDialog").close();
    $("diagnostics").open = true;
    $("diagnostics").scrollIntoView({block: "start"});
  };
  $("saveLog").onclick=async()=>{try{const data=await api("/api/logs");const url=URL.createObjectURL(new Blob([data.text],{type:"text/plain;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="musicbox_v8_log.txt";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){toast(error.message,true);}};
  document.addEventListener("dragover",event=>{event.preventDefault();document.body.classList.add("drop-active");});
  document.addEventListener("dragleave",event=>{if(!event.relatedTarget)document.body.classList.remove("drop-active");});
  document.addEventListener("drop",event=>{event.preventDefault();document.body.classList.remove("drop-active");addFiles(event.dataTransfer.files);});
  window.addEventListener("pagehide",()=>{if(state?.connected&&!state.other_owner)fetch("/api/action",{method:"POST",headers:{"Content-Type":"application/json","X-Musicbox-Key":key,"X-Client-Id":client},body:JSON.stringify({action:"disconnect",args:{}}),keepalive:true}).catch(()=>{});});
  render();polling();requestAnimationFrame(animate);
})();
