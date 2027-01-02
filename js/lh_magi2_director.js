import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const spec = {
    image: ["图片", "png jpg jpeg webp bmp gif"],
    video: ["视频", "mp4 mov mkv webm m4v avi"],
    audio: ["音频", "wav flac mp3 m4a ogg opus aac"],
};
const empty = () => ({assets: [], name:"新项目", prompt:"", seconds:10, font:18});
const round = n => Math.round(n * 10) / 10;

function mediaURL(path) {
    const parts = path.split("/");
    const params = new URLSearchParams({filename: parts.pop(), subfolder: parts.join("/"), type: "input"});
    return api.apiURL("/view?" + params);
}

async function library(payload) {
    const res = await api.fetchApi("/lh/minimax_h3_director/projects", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
    });
    const result = await res.json();
    if (!res.ok) throw Error(result.error || "读取共享素材库失败");
    return result;
}

function director(node, name) {
    const host = document.createElement("div");
    const root = host.attachShadow({mode: "open"});
    const $ = selector => root.querySelector(selector);

    root.innerHTML = `
    <link rel="stylesheet" href="${new URL("./lh_magi2.css", import.meta.url).href}">
    <main>
      <header><b>MAGI-2</b><span id="mode"></span><span id="format"></span>
        <label>字号 <select id="font"><option>16</option><option>18</option><option>20</option><option>22</option><option>24</option><option>28</option></select></label>
        <button id="open">★ 全局素材库</button><button id="expand">放大编辑</button>
      </header>
      <div class="workspace">
        <aside>
          <b>项目</b><input id="title" aria-label="项目名称">
          <div class="row"><button id="new">新建</button><button id="load">打开</button><button id="save">另存为</button></div>
          <small>项目随工作流保存。另存为可导出项目 JSON，素材保留在本机。</small>
          <b>素材预览</b><div id="preview"></div>
          <div id="inspector">
            <input id="alias" aria-label="素材别名" title="修改别名会同步替换提示词中的引用">
            <div class="row"><button id="insert">@ 插入</button><button id="pin">加入参考</button></div>
            <div class="row" id="images"><button id="first">设为首帧</button><button id="board">四宫格</button></div>
            <label id="sound"><input type="checkbox"> 使用视频原声</label>
            <small id="info"></small>
            <div class="row"><button id="store">存入全局库</button><button id="delete">移除</button></div>
          </div>
        </aside>
        <section>
          <header><b>成片时间线</b><strong id="frames"></strong>
          <button data-sec="5">5s</button><button data-sec="10">10s</button><button data-sec="15">15s</button><button data-sec="30">30s</button>
          <label><input id="duration" type="number" min="0.1" max="30" step="0.1"> 秒</label></header>
          <div class="timeline">
            <span>秒</span><div id="ruler"><span>0</span><span>5</span><span>10</span><span>15</span><span>20</span><span>25</span><span>30</span></div>
            <span>成片</span><div id="track"><div id="bar"></div><input id="slider" aria-label="生成总时长" type="range" min="0.1" max="30" step="0.1"></div>
            <span>图片</span><div class="lane" id="image"></div>
            <span>视频</span><div class="lane" id="video"></div>
            <span>音频</span><div class="lane" id="audio"></div>
          </div>
          <small>拖动成片右端调整总时长。下方素材用于整条视频，位置不代表出场时间。</small>
          <header><b>提示词</b><small id="count"></small><button id="at">＠ 引用素材</button><button id="compile">查看模型提示词</button></header>
          <div class="editor"><textarea id="prompt" spellcheck="false" placeholder="描述整条视频的内容、动作、对白和环境声。输入 @ 选择素材，或将右侧素材拖到这里。"></textarea><div id="mentions" hidden></div></div>
          <small id="status" role="status"></small>
        </section>
        <aside>
          <header><b>素材库</b><strong id="amount"></strong></header>
          <div class="row"><button data-add="image">＋ 图片</button><button data-add="video">＋ 视频</button><button data-add="audio">＋ 音频</button></div>
          <div class="row"><select id="filter"><option value="">全部素材</option><option value="image">图片</option><option value="video">视频</option><option value="audio">音频</option></select><input id="search" placeholder="搜索名称或文件"></div>
          <label>缩略图 <input id="zoom" type="range" min="105" max="250" value="150"></label>
          <div id="assets"></div>
          <small>拖入、粘贴或上传文件。点击预览，双击插入 @。仅入库的素材不参与生成。</small>
        </aside>
      </div>
      <div id="library" hidden><header><b>全局素材库</b><input id="query" placeholder="搜索名称、分组或标签"><button id="back">返回</button></header><div id="results"></div></div>
    </main>`;
    for (const evt of ["pointerdown","mousedown","dblclick","keydown","wheel","paste","copy","cut"]) host.addEventListener(evt,e=>e.stopPropagation());
    let data = empty(), selected, rows = [], compiled = false;
    let raw = JSON.stringify(data);
    const target = $("#prompt");
    const status = (msg="") => $("#status").textContent = msg || "输入 @ 自动引用素材。手动加入参考后，即使提示词未提及也会发送。";
    function commit() {
        const next = JSON.stringify(data);
        if (next === raw) return;
        const prev = raw;
        raw = next;
        node.onWidgetChanged?.(name, raw, prev, widget);
        node.graph?.change();
        node.setDirtyCanvas?.(true, false);
    }
    function change(fn) {
        node.graph?.beforeChange();
        try { fn(); commit(); }
        finally { node.graph?.afterChange(); }
    }
    function button(text, click, title = text) {
        const el = document.createElement("button");
        el.textContent = text;
        el.title = title;
        el.onclick = click;
        return el;
    }

    function pattern() {
        const names = data.assets.map(a=>a.name.replaceAll(".","\\.")).sort((a,b)=>b.length-a.length);
        return new RegExp("(?<![\\w.@])@("+names.join("|")+")(?![\\w-])","g");
    }
    function insert(ref) {
        if (compiled) togglePreview();
        const pos = target.selectionStart;
        target.setRangeText((pos && !/\s/.test(target.value[pos-1]) ? " " : "")+"@"+ref.name+" ",pos,target.selectionEnd,"end");
        target.focus();
        target.dispatchEvent(new Event("input"));
    }
    function preview(ref,thumb,large=false) {
        if (ref.type==="audio" && !large) return document.createTextNode("♫");
        const el=document.createElement(thumb || ref.type==="image" ? "img" : ref.type);
        el.draggable=false;
        if (el.tagName!=="IMG") {
            el.controls=large;
            el.muted=!large;
            el.preload="metadata";
        }
        el.src=mediaURL(thumb || ref.sourcePath);
        return el;
    }
    function addAsset({type,sourcePath,name}) {
        if (!spec[type]?.[1].split(" ").includes(sourcePath.split(".").pop().toLowerCase())) throw Error("MAGI-2 不支持该格式");
        const existing=data.assets.find(a=>a.sourcePath===sourcePath);
        if (existing) return select(existing);
        const base=name.replace(/[^\p{L}\p{N}_.-]/gu,"_") || spec[type][0];
        let alias=base;
        for(let i=2;data.assets.some(a=>a.name===alias);i++) alias=base+"_"+i;
        const asset={type,sourcePath,name:alias,role:"library"};
        change(()=>data.assets.push(asset));
        $("#filter").value=$("#search").value="";
        select(asset);
        $("#assets").scrollTop=$("#assets").scrollHeight;
        status("已入库。点击「@ 插入」或指定用途后参与生成。");
    }
    function select(asset,keepCards=false) {
        selected=asset;
        $("#preview").replaceChildren(asset ? preview(asset,null,true) : "选择右侧素材预览");
        $("#inspector").hidden=!asset;
        if(asset) {
            $("#alias").value=asset.name;
            $("#images").hidden=asset.type!=="image";
            $("#sound").hidden=asset.type!=="video";
            $("#sound input").checked=asset.sound!==false;
        }
        if(keepCards){
            for(const card of $("#assets").children)card.classList.toggle("selected",card.asset===asset);
            refresh();
        }else renderAssets();
    }
    function renderAssets() {
        const area=$("#assets"), q=$("#search").value.toLowerCase();
        area.replaceChildren();
        for(const a of data.assets) {
            if ($("#filter").value && $("#filter").value!==a.type || !(a.name+" "+a.sourcePath).toLowerCase().includes(q)) continue;
            const card=button("",()=>select(a,true),a.sourcePath);
            card.className=a===selected?"selected":"";
            card.draggable=true;
            card.ondragstart=e=>e.dataTransfer.setData("application/x-lh-magi",a.name);
            card.ondblclick=()=>insert(a);
            const caption=document.createElement("span");
            caption.textContent="@"+a.name;
            const badge=document.createElement("small");
            card.append(preview(a),caption,badge);
            card.asset=a;
            area.append(card);
        }
        if (!area.children.length) area.textContent=data.assets.length?"暂无匹配素材":"拖放文件到这里";
        refresh();
    }
    function refresh() {
        const used=new Set(Array.from(data.prompt.matchAll(pattern()),m=>m[1]));
        const labels=new Map(), aliases=new Map();
        let slot=1, first=false;
        for(const kind of Object.keys(spec)) {
            const lane=$("#"+kind);
            lane.replaceChildren();
            for(const a of data.assets) {
                if(a.type!==kind || a.role==="library" && !used.has(a.name)) continue;
                const opening=["first","board"].includes(a.role);
                first ||= opening;
                const refs=Array.from({length:a.role==="board"?3:opening?0:1},()=>"ref_"+slot++);
                const label=opening ? (refs.length?"四宫格 · "+refs[0]+"–"+refs[2]:"首帧") : refs[0];
                aliases.set(a.name,[...(opening?["the opening frame"]:[]),refs.join(", ")].filter(Boolean).join(" and "));
                labels.set(a,label);
                const chip=button(label+"  @"+a.name,()=>select(a));
                if(kind==="image") chip.prepend(preview(a));
                lane.append(chip);
            }
            if(!lane.children.length) lane.textContent=kind==="image"?"拖入图片作为参考":"拖入"+spec[kind][0]+" · 每段 2–30 秒，合计 ≤ 60 秒";
        }
        for(const card of $("#assets").children) {
            const a=card.asset, badge=card.querySelector("small");
            badge.textContent=labels.get(a)||"仅入库";
            badge.className=labels.has(a)?"used":"";
        }
        if(selected) {
            $("#pin").textContent=selected.role==="reference"?"取消固定":"加入参考";
            $("#first").textContent=selected.role==="first"?"取消首帧":"设为首帧";
            $("#board").textContent=selected.role==="board"?"取消四宫格":"四宫格";
            $("#info").textContent=selected.role==="board"?"左上为首帧，其他三格为参考。":selected.role==="first"?"锁定开场画面，可搭配其他参考。":selected.role==="reference"?"已固定为全片参考。":labels.has(selected)?"由提示词自动加入。":"仅保存在项目中。";
        }
        $("#mode").textContent=first?(slot>1?"首帧 + 参考":"首帧生视频"):slot>1?"参考生视频":"文生视频";
        $("#amount").textContent=labels.size+" / "+data.assets.length+" 份参与";
        $("#count").textContent=data.prompt.length+" 字符";
        if(compiled) target.value=data.prompt.replace(pattern(),(m,n)=>aliases.get(n)??m).trim();
    }
    function role(a,value) {
        change(()=>{
            if(["first","board"].includes(value)) for(const other of data.assets) {
                if(["first","board"].includes(other.role)) other.role="library";
            }
            a.role=value;
        });
        select(a);
        status();
    }
    for(const [id,value] of Object.entries({pin:"reference",first:"first",board:"board"}))
        $("#"+id).onclick=()=>role(selected,selected.role===value?"library":value);
    $("#sound input").onchange=e=>change(()=>selected.sound=e.target.checked);
    $("#alias").onchange=e=>{
        const name=e.target.value.trim().replace(/^@/,"");
        if(!/^[\p{L}\p{N}_.-]+$/u.test(name)||data.assets.some(a=>a!==selected&&a.name===name)){
            e.target.value=selected.name;
            return status("别名不能重复，只能包含文字、数字、点、横线和下划线。");
        }
        change(()=>{
            data.prompt=data.prompt.replace(pattern(),(m,n)=>n===selected.name?"@"+name:m);
            selected.name=name;
        });
        target.value=data.prompt;
        select(selected);
    };
    $("#delete").onclick=()=>{
        if(!confirm("从项目移除 @"+selected.name+"？保留原文件及提示词文字。")) return;
        change(()=>data.assets=data.assets.filter(a=>a!==selected));
        select(data.assets[0]);
        status("请检查提示词中的素材引用。");
    };
    $("#store").onclick=async()=>{
        try {
            const {name,type,sourcePath}=selected;
            await library({action:"library_save",ref:{name,type,sourcePath}});
            status("已保存到全局素材库");
        } catch(e){status(e.message);}
    };
    $("#filter").onchange=$("#search").oninput=renderAssets;
    $("#zoom").oninput=e=>$("#assets").style.setProperty("--size",e.target.value+"px");
    async function upload(files) {
        try {
            for (const file of files) {
                const type = Object.keys(spec).find(k => spec[k][1].split(" ").includes(file.name.split(".").pop().toLowerCase()));
                if (!type) throw Error("不支持的素材格式：" + file.name);
                status("正在导入 " + file.name);
                const form = new FormData();
                form.append("image", file, file.name);
                form.append("type", "input");
                form.append("overwrite", "false");
                const res = await api.fetchApi("/upload/image",{method:"POST",body:form});
                if (!res.ok) throw Error("素材上传失败：" + res.status);
                const info = await res.json();
                addAsset({type,sourcePath:[info.subfolder,info.name].filter(Boolean).join("/"),name:file.name.replace(/\.[^.]+$/,"")});
            }
        } catch (err) { status(err.message); }
    }
    for (const el of root.querySelectorAll("[data-add]")) el.onclick = () => {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = spec[el.dataset.add][1].split(" ").map(ext => "."+ext).join(",");
        input.multiple = true;
        input.onchange = () => upload(input.files);
        input.click();
    };
    host.ondragover = e => { e.preventDefault(); e.stopPropagation(); };
    host.ondrop = e => {
        e.stopPropagation(); e.preventDefault();
        if (e.dataTransfer.files.length) upload(e.dataTransfer.files);
    };

    function search() {
        const q = $("#query").value.trim().toLowerCase();
        const results = $("#results");
        results.replaceChildren();
        for (const row of rows) {
            const ref = row.ref;
            if (![ref.name,row.group,row.tags].join(" ").toLowerCase().includes(q)) continue;
            const hit = button(ref.name, () => {
                $("#library").hidden = true;
                try { addAsset(ref); } catch (err) { status(err.message); }
            });
            hit.prepend(preview(ref,row.thumbnail));
            results.append(hit);
        }
        if (!results.children.length) results.textContent = "暂无匹配素材";
    }
    $("#open").onclick = async () => {
        try {
            rows = await library({action:"library_list"});
            $("#library").hidden = false;
            search();
            $("#query").focus();
        } catch (err) { status(err.message); }
    };
    $("#query").oninput = search;
    $("#back").onclick = () => $("#library").hidden = true;

    host.onpaste=e=>{
        if(e.clipboardData.files.length){e.preventDefault();upload(e.clipboardData.files);}
    };
    for(const area of [target,...root.querySelectorAll(".lane")]) area.ondrop=e=>{
        const a=data.assets.find(a=>a.name===e.dataTransfer.getData("application/x-lh-magi"));
        if(!a)return;
        e.preventDefault();e.stopPropagation();
        if(area===target) insert(a);
        else role(a,"reference");
    };
    function togglePreview(){
        compiled=!compiled;
        target.readOnly=compiled;
        $("#compile").textContent=compiled?"返回编辑":"查看模型提示词";
        target.value=data.prompt;
        refresh();
    }
    $("#compile").onclick=togglePreview;
    target.onfocus=()=>node.graph?.beforeChange();
    target.onblur=()=>{$("#mentions").hidden=true;node.graph?.afterChange();};
    function choices(query) {
        const menu=$("#mentions");
        menu.replaceChildren();
        for(const a of data.assets) {
            if(query && !a.name.toLowerCase().includes(query.toLowerCase()))continue;
            const item=button("@"+a.name,()=>{
                if(query!==null)target.setSelectionRange(target.selectionStart-query.length-1,target.selectionStart);
                insert(a);
            });
            item.onmousedown=e=>e.preventDefault();
            menu.append(item);
        }
        menu.hidden=!menu.children.length;
    }
    $("#at").onclick=()=>{
        if(compiled)togglePreview();
        target.focus();
        choices(null);
        if(!data.assets.length)status("请先从右侧添加素材。");
    };
    target.oninput=()=>{
        const before=data.prompt;
        data.prompt=target.value;
        commit();
        const match=target.value.slice(0,target.selectionStart).match(/(?<![a-zA-Z0-9_.@])@([\p{L}\p{N}_.-]*)$/u);
        if(match)choices(match[1]);
        else $("#mentions").hidden=true;
        $("#count").textContent=data.prompt.length+" 字符";
        const re=pattern();
        if(String(before.match(re))!==String(data.prompt.match(re)))refresh();
    };
    target.onkeydown=e=>{if(e.key==="Escape")$("#mentions").hidden=true;};
    function format(){
        const dest=node.getOutputNodes?.(2)?.find(n=>n.comfyClass==="WFMAGI2Sampler");
        if(!dest)return;
        const field=k=>dest.widgets.find(w=>w.name===k);
        const fps=Number(field("fps").value);
        const label=field("width").value+" × "+field("height").value+"   ·   "+fps+" fps";
        if($("#format").textContent!==label)$("#format").textContent=label;
        const frames=Math.max(1,Math.floor(fps*data.seconds+0.5000001))+" 帧";
        if($("#frames").textContent!==frames)$("#frames").textContent=frames;
        if(field("seconds").value!==data.seconds)field("seconds").value=data.seconds;
    }
    function draw(seconds){
        $("#bar").style.width=seconds/30*100+"%";
        $("#bar").textContent=seconds.toFixed(1)+" s";
        $("#duration").value=$("#slider").value=seconds;
    }
    function duration(seconds){
        if(!Number.isFinite(seconds)||seconds<0.1||seconds>30){
            draw(data.seconds);
            return status("单次生成时长为 0.1–30 秒。");
        }
        change(()=>data.seconds=round(seconds));
        draw(data.seconds);
        format();
        status("已调整总时长。如提示词中写有具体秒数，请同步检查。");
    }
    $("#slider").oninput=e=>draw(+e.target.value);
    $("#slider").onchange=$("#duration").onchange=e=>duration(+e.target.value);
    for(const b of root.querySelectorAll("[data-sec]"))b.onclick=()=>duration(+b.dataset.sec);
    $("#font").onchange=e=>{
        change(()=>data.font=+e.target.value);
        $("main").style.fontSize=data.font+"px";
    };
    $("#title").onchange=e=>change(()=>data.name=e.target.value);
    $("#expand").onclick=()=>document.fullscreenElement?document.exitFullscreen():host.requestFullscreen();
    host.onfullscreenchange=()=>$("#expand").textContent=document.fullscreenElement?"退出全屏":"放大编辑";
    function restore(value){
        const next={...empty(),...JSON.parse(value||"{}")};
        if(next.segments){
            let start=0;
            for(const seg of next.segments){
                const end=round(start+seg.seconds);
                if(seg.text.trim())next.prompt+="\n\n"+start+"–"+end+" seconds:\n"+seg.text.trim();
                start=end;
            }
            next.seconds=start;
            for(const a of next.assets)a.role=a.type==="image" && next.assets.filter(r=>r.type==="image").length===1 ? next.mode : "reference";
            delete next.mode;
            delete next.segments;
        }
        const names=new Set();
        for(const a of next.assets){
            if(!Object.hasOwn(spec,a.type)||typeof a.sourcePath!=="string"||typeof a.name!=="string"||!/^([\p{L}\p{N}_.-]+)$/u.test(a.name)||names.has(a.name))throw Error("素材信息或别名无效");
            names.add(a.name);
        }
        if(typeof next.prompt!=="string"||!Number.isFinite(next.seconds)||next.seconds<0.1||next.seconds>30)throw Error("项目时长或提示词无效");
        data=next;
        compiled=target.readOnly=false;
        $("#compile").textContent="查看模型提示词";
        $("#mentions").hidden=true;
        raw=JSON.stringify(data);
        $("#filter").value=$("#search").value="";
        $("#title").value=data.name;
        $("main").style.fontSize=data.font+"px";
        $("#font").value=data.font;
        target.value=data.prompt;
        draw(data.seconds);
        select(data.assets[0]);
        status();
    }
    function replace(value){
        if(!confirm("替换当前项目？请先保存需要保留的内容。"))return;
        const prev=raw;
        change(()=>{restore(value);raw=prev;});
    }
    $("#new").onclick=()=>replace("{}");
    $("#save").onclick=()=>{
        const link=document.createElement("a");
        link.href=URL.createObjectURL(new Blob([raw],{type:"application/json"}));
        link.download=(data.name||"MAGI2")+".json";
        link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),1000);
    };
    $("#load").onclick=()=>{
        const input=document.createElement("input");
        input.type="file";input.accept=".json";
        input.onchange=async()=>{
            try{
                const value=await input.files[0].text();
                if(!Array.isArray(JSON.parse(value).assets)) throw Error("请选择 MAGI-2 项目 JSON");
                replace(value);
            }catch(e){status(e.message);}
        };
        input.click();
    };
    const widget=node.addDOMWidget(name,"lh_magi2_project",host,{
        serialize:true,hideOnZoom:false,getValue:()=>raw,setValue:restore,getMinHeight:()=>820,
    });
    const drawNode=node.onDrawForeground;
    node.onDrawForeground=function(...args){
        drawNode?.apply(this,args);
        format();
    };
    restore(raw);
    return widget;
}

app.registerExtension({
    name:"LH.MAGI2.Director",
    getCustomWidgets(){return {LH_MAGI2_PROJECT:director};},
    nodeCreated(node){
        if(node.comfyClass==="LHMAGI2Director")node.setSize([1780,1080]);
    },
});
